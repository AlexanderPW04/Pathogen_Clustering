"""Scientific inputs of a study as units, which of them are active at a revision, and what a batch would change.

A committed scientific file is never changed or deleted. Instead it is read as *units* that can be corrected one
at a time (docs: .claude/specs/DESIGN.md, D1):

    role                      unit                         unit key
    fasta                     one sequence record          the accession as the analysis identifies it
    metadata                  one row                      the same accession, from the ID column
    pooled_metadata           one row                      Sample_ID
    snv (plain long table)    one library (all its rows)   library ID
    snv (VCF, iVar without a sample column, workbook, wide or count layouts)
                              the whole file               file:<sha256> (its library IDs are listed)
    positions                 one library on one reference "Sample_ID|Reference_ID"
    reference                 the reference                *
    annotation, signatures, masked_sites: the whole file   *

Every unit has a content checksum, so "the same record again" (nothing changes, never counted twice) and "the
same ID with different content" (a correction or a naming collision: the user must say which) can be told apart.

The inputs of revision N are the units of the files committed up to N that no correction decision made up to N
has superseded (studies.models.InputSupersession). Decisions are rows tied to the revision that made them, so
the inputs of an earlier revision always resolve the same way.

This module has no Flask and writes nothing: study_state() reads, plan_inputs() compares, studies.ingest writes.
"""

import copy
import hashlib
import json
import tempfile
from pathlib import Path

from sqlalchemy import select

from genomics.column_detection import detect_columns
from genomics.file_formats import EXCEL_KIND, TABLE_KIND, VCF_KIND, file_stem
from genomics.input_inspection import (IVAR_TABLE_FORMAT, STANDARD_TABLE_FORMAT, inspect_file, ivar_sample_column,
                                       read_raw_table)
from genomics.references import load_reference_fasta
from genomics.table_layouts import LONG_LAYOUT
from studies.models import (SCIENTIFIC_MODES, Artifact, DatasetRevision, ImportBatch, InputSupersession, User,
                            stored)
from validate_inputs import load_fasta, normalize_accession

INDEX_VERSION = 2  # the rules that produced a stored unit index (a rule change needs a new number)
WHOLE = "*"
SINGLE_ROLES = ("reference", "annotation", "signatures", "masked_sites")  # one active file per study
# Files whose positions are coordinates on the study's reference.
COORDINATE_ROLES = ("snv", "positions", "annotation", "signatures", "masked_sites")
KEY_FIELD = {"metadata": "Accession", "pooled_metadata": "Sample_ID"}
UNIT_KIND = {"fasta": "record", "metadata": "record", "pooled_metadata": "record", "snv": "library",
             "positions": "library_reference", "reference": "reference"}
ROLE_WORDS = {"fasta": "sequence record", "metadata": "sequence metadata row",
              "pooled_metadata": "pooled-sample metadata row", "snv": "pooled library",
              "positions": "depth table (library|reference)", "reference": "reference genome",
              "annotation": "annotation file", "signatures": "variant profile table",
              "masked_sites": "masked-site list"}
MAX_KEY_LENGTH = 200  # as long as a stored sequence or library ID may be (unit keys: String(500))
SHOWN = 8  # identifiers named in one message (the count is always complete)
LIST_LIMIT = 200  # entries kept per list in a stored preview or manifest (counts are always complete)
RETIRED_REASON = "called against the earlier reference"
CALLED_AGAINST = "called against"  # kept_reference_reason's start for a file called against another reference


# ---------------------------------------------------------------------------------------------
# Checksums
# ---------------------------------------------------------------------------------------------

def text_hash(*parts):
    return hashlib.sha256("\x1f".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def cell(value):
    return "" if value is None else str(value).strip()


def row_hash(row):
    """Checksum of one table row: its non-blank cells by trimmed header, sorted by header.

    The same row gives the same checksum whatever the column order, line endings, byte-order mark, or file
    format (CSV or XLSX), because the cells come from the application's own table reader.
    """

    cells = sorted((str(header).strip(), cell(value)) for header, value in row.items() if cell(value))
    return hashlib.sha256(json.dumps(cells, ensure_ascii=False).encode("utf-8")).hexdigest()


def rows_hash(row_hashes):
    return hashlib.sha256("\n".join(sorted(row_hashes)).encode("ascii")).hexdigest()


def listing(values, limit=SHOWN):
    """Up to `limit` values, and how many more there are (never a silently shortened list)."""

    values = [str(value) for value in values]
    return ", ".join(values[:limit]) + (f" (+{len(values) - limit} more)" if len(values) > limit else "")


# ---------------------------------------------------------------------------------------------
# The units of one file
# ---------------------------------------------------------------------------------------------

def unit_index(role, content, filename, evidence=None):
    """The units of one scientific file (see index_path); used for files committed before indexes were stored."""

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"file{Path(filename).suffix.lower() or '.txt'}"
        path.write_bytes(content)
        return index_path(role, path, inspect_file(path, filename), hashlib.sha256(content).hexdigest(), evidence)


def index_path(role, path, info, digest, evidence=None):
    """{"kind", "key_column", "key_source", "units": {key: checksum}, "ids", "specimens", ...} of an inspected file.

    `evidence` = {"sequences": IDs, "libraries": IDs} already active in the study or present in the batch: an ID
    column that the headers leave open is chosen by matching its values with them, as the review does.
    "problem" (when set) is why a study could never analyze this file; staging rejects the batch with it.
    """

    index = {"version": INDEX_VERSION, "kind": "file", "key_column": None, "key_source": None, "units": {},
             "ids": [str(value) for value in info.get("ids", [])], "specimens": {},
             "reference_ids": [str(value) for value in info.get("reference_ids", [])], "problem": None}
    try:
        if role == "fasta":
            index_fasta(path, index)
        elif role == "reference":
            index_reference(path, index)
        elif role in KEY_FIELD:
            index_rows(role, path, info, index, evidence or {})
        elif role == "positions":
            index_positions(path, info, index)
        elif role == "snv":
            index_variants(path, info, index)
        else:
            index["units"] = {WHOLE: digest}
            if role in ("signatures", "masked_sites"):
                index_reference_column(path, info, role, index)
    except Exception as error:  # noqa: BLE001 - an unreadable file is a stated problem, not a crash
        index["problem"] = f"it could not be read as a {ROLE_WORDS.get(role, role)} ({error})"
    if not index["units"]:
        # Not readable unit by unit: one whole-file unit that matches no other file.
        index.update(kind="file", units={WHOLE if role in SINGLE_ROLES else f"file:{digest}": digest})
    long_keys = [key for key in index["units"] if len(key) > MAX_KEY_LENGTH]
    if long_keys and not index["problem"]:
        index["problem"] = (f"{len(long_keys)} identifier(s) are longer than {MAX_KEY_LENGTH} characters "
                            f"(for example {long_keys[0][:40]}...)")
    return index


def index_fasta(path, index):
    records = load_fasta(path).to_dict("records")
    units, exact, repeated = {}, {}, []
    for record in records:
        key = record["Normalized_Accession"]
        if key in units:
            repeated.append(record["Accession"])
        # The analysis reads the description too (genomic region, [key=value] annotations), so it is content.
        units[key] = text_hash(record["Description"], record["Sequence"])
        exact[key] = record["Accession"]
    index.update(kind="record", key_source="record_id", units=units, exact=exact, ids=list(exact.values()))
    if repeated:
        index["problem"] = (f"the sequence ID(s) {listing(repeated)} appear more than once in this file (records are "
                            "identified by their ID without a trailing version number)")


def index_reference(path, index):
    reference = load_reference_fasta(path)
    index.update(kind="reference", ids=[reference["Reference_ID"]], reference_ids=[reference["Reference_ID"]],
                 units={WHOLE: text_hash(reference["Reference_ID"], reference["Checksum"])},
                 reference={"id": reference["Reference_ID"], "checksum": reference["Checksum"],
                            "length": reference["Length"]})


def field_match(columns, role, field):
    return next(match for match in detect_columns(columns, role) if match["field"] == field)


def key_column(table, role, evidence):
    """(ID column, None) or (None, why not) for a metadata table, using the review's own column detection."""

    field = KEY_FIELD[role]
    match = field_match(table.columns, role, field)
    if match["status"] == "matched":
        return match["column"], None
    partner = "sequences (FASTA)" if role == "metadata" else "pooled variant files"
    if match["status"] == "missing":
        return None, f"no column was recognized as {field}; name the ID column {field}"
    targets = evidence.get("sequences" if role == "metadata" else "libraries", set())
    scores = {column: len({normalize_accession(value) for value in table[column].map(cell) if value} & targets)
              for column in match["candidates"]}
    best = max(scores.values())
    winners = [column for column, score in scores.items() if score == best and best > 0]
    if len(winners) == 1:
        return winners[0], None
    return None, ("several columns could hold the record ID (" + ", ".join(map(str, match["candidates"]))
                  + f") and their values do not settle it; name the ID column {field}, or include the {partner} "
                  "in the same batch")


def index_rows(role, path, info, index, evidence):
    """Individual metadata (one row per accession) and pooled metadata (one row per Sample_ID)."""

    table = read_raw_table(path, info)
    index["columns"] = sorted(str(column).strip() for column in table.columns)
    column, problem = key_column(table, role, evidence)
    if problem:
        index["problem"] = problem
        return
    keys = table[column].map(cell)
    exact_ids = keys.tolist()
    if role == "metadata":
        keys = keys.map(normalize_accession)
    if keys.eq("").any():
        index["problem"] = f"{int(keys.eq('').sum())} row(s) have no value in the ID column '{column}'"
        return
    hashes, exact = {}, {}
    for key, exact_id, row in zip(keys, exact_ids, table.to_dict("records")):
        hashes.setdefault(key, set()).add(row_hash(row))
        exact.setdefault(key, exact_id)
    differing = [exact[key] for key, found in hashes.items() if len(found) > 1]
    if differing:
        index["problem"] = f"the ID(s) {listing(differing)} have more than one row with different values"
        return
    specimen = field_match(table.columns, "pooled_metadata", "Specimen_ID") if role == "pooled_metadata" else None
    if specimen and specimen["status"] == "matched":
        index["specimens"] = {key: value for key, value in zip(keys, table[specimen["column"]].map(cell)) if value}
    index.update(kind="record", key_column=str(column), key_source="column", exact=exact, ids=list(exact.values()),
                 units={key: rows_hash(found) for key, found in hashes.items()})


def index_positions(path, info, index):
    """Depth or base-count rows: one unit per library on one reference (the analysis's own key)."""

    table = read_raw_table(path, info)
    index["columns"] = sorted(str(column).strip() for column in table.columns)
    sample = field_match(table.columns, "positions", "Sample_ID")
    reference = field_match(table.columns, "positions", "Reference_ID")
    if sample["status"] != "matched" or reference["status"] != "matched":
        index["problem"] = ("a study needs one recognized sample column and one reference column in a depth table; "
                            "name them Sample_ID and Reference_ID")
        return
    samples, references = table[sample["column"]].map(cell), table[reference["column"]].map(cell)
    groups = {}
    for library, label, row in zip(samples, references, table.to_dict("records")):
        groups.setdefault(f"{library}|{label}", []).append(row_hash(row))
    index.update(kind="library_reference", key_column=str(sample["column"]), key_source="column",
                 reference_column=str(reference["column"]), ids=sorted(set(samples)),
                 reference_ids=sorted(set(references)), units={key: rows_hash(found) for key, found in groups.items()})


def index_reference_column(path, info, role, index):
    """The reference names of a profile table or masked-site list (kept whole), from its Reference_ID column.

    A correction that keeps one reference keeps only the files that name it alone (kept_reference_reason). A table
    without a recognized reference column, or one that cannot be read here, records no name, as before.
    """

    try:
        table = read_raw_table(path, info)
    except Exception:  # noqa: BLE001 - the review and the analysis report an unreadable file themselves
        return
    reference = field_match(table.columns, role, "Reference_ID")
    if reference["status"] == "matched":
        index["reference_ids"] = sorted({value for value in table[reference["column"]].map(cell) if value})


def specimen_column(table, info):
    """The Specimen_ID column of a pooled variant table as the detailed analysis reads it, or None.

    A standard table is read through the column detection, which accepts the recognized forms of the header. An iVar
    table is passed to its reader as it is, and that reader takes the column only under the exact name Specimen_ID
    (wastewater/processed_snv.py). The index follows the reader, so it never records an ID the analysis does not use.
    """

    if table is None:
        return None
    if info.get("format") == IVAR_TABLE_FORMAT:
        return "Specimen_ID" if "Specimen_ID" in table.columns else None
    match = field_match(table.columns, "snv", "Specimen_ID")
    return match["column"] if match["status"] == "matched" else None


def index_variants(path, info, index):
    """Pooled variant calls: per library when the table can be filtered by its sample column, else one file."""

    column = table = None
    plain = info["kind"] in {TABLE_KIND, EXCEL_KIND} and info.get("layout") == LONG_LAYOUT
    if plain and info.get("format") == IVAR_TABLE_FORMAT:
        table = read_raw_table(path, info)
        column = ivar_sample_column(table.columns)
    elif plain and info.get("format") == STANDARD_TABLE_FORMAT:
        table = read_raw_table(path, info)
        match = field_match(table.columns, "snv", "Sample_ID")
        column = match["column"] if match["status"] == "matched" else None
    if column is None:
        # Kept whole: the library ID may come from the file name, or the rows cannot be filtered safely.
        from_name = index["ids"] == [file_stem(info["name"])]
        index["key_source"] = "file_name" if from_name else ("vcf_sample" if info["kind"] == VCF_KIND else "column")
        specimen = specimen_column(table, info)
        if specimen:
            # The analysis reads these Specimen_IDs too, so a correction checks them (ingest.pooled_id_conflicts).
            index["file_specimens"] = sorted({value for value in table[specimen].map(cell) if value})
        return
    libraries = table[column].map(cell)
    groups = {}
    for library, row in zip(libraries, table.to_dict("records")):
        groups.setdefault(library, []).append(row_hash(row))
    if "" in groups:
        index["problem"] = f"{len(groups[''])} row(s) have no value in the sample column '{column}'"
        return
    # Both formats as in the whole-kept branch: the analysis reads the Specimen_ID of an iVar table too.
    specimen = specimen_column(table, info)
    if specimen:
        index["specimens"] = {key: value for key, value in zip(libraries, table[specimen].map(cell)) if value}
    index.update(kind="library", key_column=str(column), key_source="column", ids=sorted(groups),
                 units={key: rows_hash(found) for key, found in groups.items()})


def read_table_bytes(content, filename):
    """A stored table file as the application's own reader gives it (text cells, trimmed headers)."""

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"file{Path(filename).suffix.lower() or '.txt'}"
        path.write_bytes(content)
        return read_raw_table(path, inspect_file(path, filename))


def evidence_of(pairs):
    """The sequence and library IDs of (role, index) pairs, as evidence for choosing ID columns."""

    evidence = {"sequences": set(), "libraries": set(), "references": set()}
    for role, index in pairs:
        target = {"fasta": "sequences", "snv": "libraries", "reference": "references"}.get(role)
        if target and index:
            evidence[target] |= {value if role == "reference" else normalize_accession(value)
                                 for value in index.get("ids", [])}
    return evidence


# ---------------------------------------------------------------------------------------------
# The state of a study's scientific inputs at a revision
# ---------------------------------------------------------------------------------------------

def study_state(session, store, study_id, number):
    """Every scientific file committed up to revision `number`, with its units and the decisions made up to it.

    Returns {"revision", "holders": [...], "declarations": [...]}; a holder is one file: its artifact, batch and
    revision, its unit index, the units still "active" and the ones "excluded" (with the deciding batch).
    """

    number = number or 0
    rows = session.execute(
        select(Artifact, DatasetRevision.number, ImportBatch)
        .join(ImportBatch, Artifact.batch_id == ImportBatch.id)
        .join(DatasetRevision, DatasetRevision.batch_id == ImportBatch.id)
        .where(Artifact.study_id == study_id, Artifact.kind == "upload", ImportBatch.status == "committed",
               DatasetRevision.number <= number, Artifact.role.isnot(None), Artifact.role != "register")
        .order_by(DatasetRevision.number, Artifact.id)).all()
    holders = [{"artifact_id": artifact.id, "role": artifact.role, "name": artifact.filename,
                "sha256": artifact.sha256, "storage_key": artifact.storage_key, "revision": revision,
                "batch_id": batch.id, "batch_key": batch.batch_key, "source": batch.source_namespace,
                "snapshot": batch.source_snapshot, "index": artifact.units} for artifact, revision, batch in rows]
    legacy_indexes(holders, store)
    decided = {}
    for row, revision, key in session.execute(
            select(InputSupersession, DatasetRevision.number, ImportBatch.batch_key)
            .join(DatasetRevision, InputSupersession.revision_id == DatasetRevision.id)
            .join(ImportBatch, InputSupersession.batch_id == ImportBatch.id)
            .where(InputSupersession.study_id == study_id, DatasetRevision.number <= number)).all():
        decided[(row.superseded_artifact_id, row.unit_key)] = {"reason": row.reason, "batch": key,
                                                               "revision": revision}
    for holder in holders:
        whole = decided.get((holder["artifact_id"], WHOLE))
        holder["active"], holder["excluded"] = {}, {}
        for key, checksum in holder["index"]["units"].items():
            decision = decided.get((holder["artifact_id"], key)) or whole
            if decision:
                holder["excluded"][key] = decision
            else:
                holder["active"][key] = checksum
    declarations = []
    for batch, revision, username in session.execute(
            select(ImportBatch, DatasetRevision.number, User.username)
            .join(DatasetRevision, DatasetRevision.batch_id == ImportBatch.id)
            .outerjoin(User, User.id == ImportBatch.created_by_id)
            .where(ImportBatch.study_id == study_id, ImportBatch.status == "committed",
                   DatasetRevision.number <= number, ImportBatch.scientific_mode.in_(("correct", "replace")))
            .order_by(DatasetRevision.number)).all():
        reference = (batch.summary or {}).get("scientific", {}).get("reference")
        if reference:
            declarations.append({**reference, "revision": revision, "batch": batch.batch_key, "user": username,
                                 "note": stored(batch.correction_note, "")})
    return {"revision": number, "holders": holders, "declarations": declarations}


LEGACY_INDEX = {}  # (artifact id, sha256) -> index of a file committed before indexes were stored (bytes never change)


def legacy_indexes(holders, store):
    """Fill the unit index of files committed before migration 0002 (computed now; the row is never rewritten)."""

    missing = [holder for holder in holders if holder["index"] is None]
    if not missing:
        return
    evidence = evidence_of((holder["role"], holder["index"]) for holder in holders)
    for holder in sorted(missing, key=lambda item: item["role"] in KEY_FIELD):  # sequences and libraries first
        cached = LEGACY_INDEX.get((holder["artifact_id"], holder["sha256"]))
        if cached is None:
            cached = unit_index(holder["role"], store.get(holder["storage_key"], holder["sha256"]), holder["name"],
                                evidence)
            if holder["role"] not in KEY_FIELD:  # an ID column chosen from evidence may differ at another revision
                LEGACY_INDEX[(holder["artifact_id"], holder["sha256"])] = cached
        holder["index"] = cached
        for target, values in evidence_of([(holder["role"], cached)]).items():
            evidence[target] |= values


def has_inputs(state):
    return any(holder["active"] for holder in state["holders"])


def state_evidence(state):
    return evidence_of((holder["role"], {"ids": holder_ids(holder)}) for holder in state["holders"])


def holder_ids(holder):
    """The record or library IDs a file still contributes."""

    index = holder["index"]
    if index["kind"] in ("file", "reference"):
        return list(index.get("ids", [])) if holder["active"] else []
    if index["kind"] == "library_reference":
        return sorted({key.rsplit("|", 1)[0] for key in holder["active"]})
    exact = index.get("exact") or {}
    return [exact.get(key, key) for key in holder["active"]]


def where(holder):
    """How a message names an earlier file."""

    if holder.get("revision") is None:
        return f"{holder['name']} (this batch)"
    return (f"{holder['name']} (batch {holder['batch_key']}, revision {holder['revision']}, "
            f"source {holder['source']})")


def used_units(state):
    """Which file supplies each active unit, and the conflicts that no decision has resolved.

    The same unit active in several files with the same content counts once (the first file, in commit order,
    supplies it). Different active content for one key can only come from data imported before corrections
    existed; it is reported with the two ways out. Returns ({role: {key: holder}}, problems).
    """

    used, clashes = {}, {}
    for holder in state["holders"]:
        chosen = used.setdefault(holder["role"], {})
        for key, checksum in holder["active"].items():
            first = chosen.setdefault(key, holder)
            if first is not holder and first["active"][key] != checksum:
                clashes.setdefault((holder["role"], first["artifact_id"], holder["artifact_id"]),
                                   (first, holder, []))[2].append(display_key(holder, key))
    problems = [f"{ROLE_WORDS[role].capitalize()} {listing(keys)}: two active versions with different content, in "
                f"{where(first)} and in {where(second)}. " + WAYS_OUT_OF_A_CLASH
                for (role, _, _), (first, second, keys) in clashes.items()]
    # One library in two variant files that are kept whole (or one whole and one per library).
    owners = {}
    for holder in state["holders"]:
        if holder["role"] == "snv" and holder["active"]:
            for library in holder_ids(holder):
                first = owners.setdefault(library, holder)
                different = first is not holder and (holder["index"]["kind"] == "file"
                                                     or first["index"]["kind"] == "file")
                if different and first["sha256"] != holder["sha256"]:
                    problems.append(f"Pooled library {library} is in two active variant files, {where(first)} and "
                                    f"{where(holder)}, and at least one of them can only be used whole. "
                                    "Withdraw one of the two files (replace it, with or without a new upload).")
    return used, sorted(set(problems))


WAYS_OUT_OF_A_CLASH = ("Stage one correction batch with the right version (it replaces every earlier version), or "
                       "withdraw one of the two files (a replacement batch with that file selected and no upload).")


def display_key(holder, key):
    """How a unit is named to a person: the record or library ID; a whole file by its name."""

    if holder["role"] == "reference" and holder["index"].get("reference"):
        return holder["index"]["reference"]["id"]
    if key == WHOLE or key.startswith("file:"):
        return holder["name"]
    return (holder["index"].get("exact") or {}).get(key, key)


# ---------------------------------------------------------------------------------------------
# Planning: what a batch's scientific files would change
# ---------------------------------------------------------------------------------------------

def plan_inputs(state, incoming, mode="add", replaces=(), reference_effect=None, snapshot="", note="",
                source=""):
    """Compare a batch's scientific files with the study's active units; nothing is written.

    `incoming` is [{"ref", "role", "name", "sha256", "index"}] (ref = the file's position in the batch, or its
    artifact id at commit). `mode`: "add" (new data), "correct" (record-level correction: every unit must
    correspond to an active one), "replace" (the earlier files listed in `replaces` are retired as a whole; the
    uploads are then new data). Returns the plan: counts and lists for the preview, "decisions" (the
    supersession rows a commit would write), "conflicts"/"problems" (either one rejects the batch), "changes"
    (False = nothing scientific would change) and a "fingerprint" that the commit compares with the preview.
    """

    plan = {"mode": mode, "based_on_revision": state["revision"], "replaces": sorted(replaces),
            "reference_effect": reference_effect, "new": [], "changed": [], "identical": 0, "retired": [],
            "conflicts": [], "problems": [], "notes": [], "decisions": [], "reference": None,
            "file_name_ids": [index_ids for item in incoming if item["index"].get("key_source") == "file_name"
                              for index_ids in item["index"]["ids"]]}
    if mode not in SCIENTIFIC_MODES:
        plan["problems"].append("Say what the scientific files are: new data, a correction, or a replacement.")
        plan["mode"] = mode = "add"
    if mode != "add" and not note.strip():
        plan["problems"].append("A correction or replacement needs a short note saying why (it is kept with the "
                                "study's history).")
    if replaces and mode != "replace":
        plan["problems"].append("Earlier files can be selected only when the batch replaces files.")
    if mode == "replace" and not replaces:
        plan["problems"].append("Select the earlier file(s) this batch replaces, or stage it as new data or as a "
                                "correction.")
    work = Working(state, plan, snapshot, note, source)
    stale = retire_selected(work, replaces if mode == "replace" else ())
    handled = plan_reference(work, incoming, mode, reference_effect)
    # After a retire, the batch's coordinate files are called against the new reference: they are new data even
    # in a correction (the files they would have corrected were just retired).
    moved = (plan["reference"] or {}).get("effect") == "retire"
    seen = {}
    for item in incoming:
        if item["ref"] in handled:
            continue
        for key, checksum in item["index"]["units"].items():
            earlier = seen.get((item["role"], key))
            if earlier is not None:
                if earlier[0] != checksum:
                    plan["problems"].append(f"{item['name']} and {earlier[1]} in this batch give different content "
                                            f"for {ROLE_WORDS[item['role']]} {display_key(item, key)}.")
                continue
            seen[(item["role"], key)] = (checksum, item["name"])
            classify(work, item, key, checksum, "add" if moved and item["role"] in COORDINATE_ROLES else mode)
    plan["problems"] += variant_files_overlap(incoming, handled)
    work.finish(incoming)
    if stale and plan["changes"]:
        plan["problems"].append("Selected file(s) that are not active in the study any more (already replaced or "
                                "withdrawn): artifact " + listing(stale) + ". Select from the current list.")
    plan["counts"] = {"new": len(plan["new"]), "changed": len(plan["changed"]), "identical": plan["identical"],
                      "retired": len(plan["retired"]), "withdrawn": len(plan["withdrawn"]),
                      "conflicts": len(plan["conflicts"])}
    return plan


class Working:
    """The active units while a plan is built: decisions remove units, so later steps see what remains."""

    def __init__(self, state, plan, snapshot, note, source):
        self.state, self.plan, self.snapshot, self.note, self.source = state, plan, snapshot, note, source
        self.shared = {}  # (role, other source system) -> identifiers repeated with identical content
        self.holders = {holder["artifact_id"]: holder for holder in state["holders"]}
        self.active = {holder["artifact_id"]: dict(holder["active"]) for holder in state["holders"]}
        self.clashes = {}  # (role, holder id) -> identifiers already active with different content
        self.unmatched = {}  # role -> identifiers a correction names that correspond to nothing
        self.other_labels = {}  # holder id -> (libraries, reference names) of depth rows sent under another name
        self.accepted = []  # (role, key, checksum) of incoming units that would be active

    def holders_of(self, role, key):
        return [(holder, self.active[holder_id][key]) for holder_id, holder in self.holders.items()
                if holder["role"] == role and key in self.active[holder_id]]

    def supersede(self, holder, key, reason, replacement=None, listed=True):
        """Decide that `key` of an earlier file (WHOLE = every unit of it) is no longer used."""

        if self.snapshot and holder["snapshot"] and self.snapshot < holder["snapshot"]:
            self.plan["conflicts"].append(
                f"This batch's source snapshot ({self.snapshot}) is older than the snapshot ({holder['snapshot']}) "
                f"of batch {holder['batch_key']}, which holds the active version in {holder['name']}; an older "
                "snapshot cannot replace newer data.")
        keys = list(self.active[holder["artifact_id"]]) if key == WHOLE else [key]
        checksums = [self.active[holder["artifact_id"]].pop(unit) for unit in keys]
        self.plan["decisions"].append({
            "role": holder["role"], "unit_key": key, "superseded_artifact_id": holder["artifact_id"],
            "unit_kind": "file" if key == WHOLE and holder["role"] != "reference" else holder["index"]["kind"],
            "superseded_hash": text_hash(*sorted(checksums)), "replacement": replacement, "reason": reason})
        if listed:
            self.plan["retired"] += [{"role": holder["role"], "unit": display_key(holder, unit), "file": holder["name"],
                                      "batch": holder["batch_key"], "revision": holder["revision"], "reason": reason}
                                     for unit in keys]

    def finish(self, incoming):
        """Conflict messages, what stops being active, whether anything changes, and the fingerprint."""

        plan = self.plan
        for (role, holder_id), keys in self.clashes.items():
            plan["conflicts"].append(
                f"{ROLE_WORDS[role].capitalize()} {listing(keys)}: already in the study with different content, in "
                f"{where(self.holders[holder_id])}. If this corrects the earlier record, stage these files again as "
                "a correction; if it is a different record that shares the ID, rename it.")
        for role, keys in self.unmatched.items():
            plan["conflicts"].append(
                f"{ROLE_WORDS[role].capitalize()} {listing(keys)}: these are new records, not corrections (nothing "
                "active in the study has this ID). Import them as new data, or replace the earlier file they "
                "belong to.")
        for holder_id, (libraries, labels) in self.other_labels.items():
            plan["conflicts"].append(
                f"Depth table (library|reference): the libraries {listing(libraries)} are active under the reference "
                f"name {listing(sorted(labels))} in {where(self.holders[holder_id])}; depth rows under another "
                + ("reference name are not a correction of them." if plan["mode"] == "correct" else
                   "reference name would hold the same libraries twice.")
                + " To use the new name, replace that file (a replacement batch with it selected and this table "
                "uploaded).")
        before = {(holder["role"], key, checksum) for holder in self.state["holders"]
                  for key, checksum in holder["active"].items()}
        after = {(self.holders[holder_id]["role"], key, checksum) for holder_id, units in self.active.items()
                 for key, checksum in units.items()} | set(self.accepted)
        still = {(role, key) for role, key, _ in after}
        names = {(holder["role"], key): display_key(holder, key) for holder in self.state["holders"]
                 for key in holder["active"]}
        gone = sorted({(role, names[(role, key)]) for role, key, _ in before if (role, key) not in still})
        plan["withdrawn"] = [{"role": role, "unit": unit} for role, unit in gone]
        for (role, source), keys in self.shared.items():
            plan["notes"].append(f"{ROLE_WORDS[role].capitalize()} {listing(keys)}: already imported from source "
                                 f"{source} with identical content; treated as the same record.")
        plan["changes"] = before != after
        plan["fingerprint"] = text_hash(json.dumps(
            [sorted((d["role"], d["unit_key"], d["superseded_artifact_id"], d["superseded_hash"])
                    for d in plan["decisions"]), sorted(self.accepted), sorted(plan["conflicts"]),
             sorted(plan["problems"])]))


def retire_selected(work, replaces):
    """Replace mode: every active unit of the selected earlier files stops being used. Returns stale selections."""

    stale = []
    for artifact_id in replaces:
        holder = work.holders.get(artifact_id)
        if holder is None or not work.active[artifact_id]:
            stale.append(artifact_id)
            continue
        work.supersede(holder, WHOLE, "replaced as a whole" + (f": {work.note}" if work.note else ""))
    return stale


def plan_reference(work, incoming, mode, effect):
    """The reference rules (identity = Reference_ID + sequence checksum). Returns the refs handled here.

    Data imported before corrections existed may hold several active references; a new reference supersedes
    every one of them (each as a relabel or a sequence change), so one correction batch settles that clash.
    """

    plan = work.plan
    references = [item for item in incoming if item["role"] == "reference" and item["index"].get("reference")]
    current = [holder for holder in work.state["holders"] if holder["role"] == "reference" and holder["active"]]
    if len(references) > 1:
        plan["problems"].append("A batch holds one reference genome.")
        return {item["ref"] for item in references}
    if not references or not current:
        withdrawn = current and not any(work.active[holder["artifact_id"]] for holder in current)
        if withdrawn and any(units for holder_id, units in work.active.items()
                             if work.holders[holder_id]["role"] in COORDINATE_ROLES):
            plan["problems"].append("The reference cannot be withdrawn while variant, depth, annotation, profile or "
                                    "masked-site files that use its coordinates are active: upload the reference "
                                    "that replaces it in the same batch.")
        return set()
    new, item = references[0]["index"]["reference"], references[0]
    olds = [(holder, holder["index"].get("reference") or {"id": holder["name"], "checksum": ""}) for holder in current]
    kept = any((new["id"], new["checksum"]) == (old["id"], old["checksum"]) for _, old in olds)
    if kept:
        # The same reference again (re-wrapped or re-described): the general rules call it a repeat. In a
        # correction that also settles other active references under other names, those are declared below like a
        # new reference (only the files called against their names are affected; the kept one's files stay).
        olds = [(holder, old) for holder, old in olds if old["id"] != new["id"]]
        if mode != "correct" or not olds:
            return set()
    old = olds[0][1]
    earlier = listing(dict.fromkeys(old["id"] for _, old in olds))  # the earlier reference name(s)
    same_sequence = all(new["checksum"] == old["checksum"] for _, old in olds)
    if mode == "add":
        plan["conflicts"].append(
            (f"The study's reference is the same sequence under the name {earlier}; to use the name {new['id']}, "
             "stage this batch as a correction." if same_sequence else
             f"The study's reference is {earlier}; {item['name']} holds a different sequence ({new['id']}). A "
             "different reference must be staged as a correction, and you must say what happens to the files called "
             f"against {earlier}. To analyze two references side by side, use two studies."))
        return {item["ref"]}
    plan["reference"] = {"change": "relabel" if same_sequence else "sequence", "effect": None,
                         "from": {"id": old["id"], "checksum": old["checksum"]},
                         "to": {"id": new["id"], "checksum": new["checksum"]}, "retired_files": [],
                         "earlier": earlier}  # every earlier reference name ("from" keeps the first one's shape)
    if same_sequence:
        plan["notes"].append(f"Reference relabel: the same sequence, now named {new['id']} (was {earlier}). Files "
                             "with positions on it stay active because the sequence is unchanged.")
    elif effect not in ("retire", "keep"):
        plan["problems"].append(
            f"{item['name']} is a different reference sequence ({new['id']}) than the study's ({earlier}). Say "
            "what happens to the files called against the earlier reference: retire them (results called against "
            "the new reference are imported in this or a later batch), or keep them (the earlier reference file "
            "was the wrong file).")
        return {item["ref"]}
    else:
        plan["reference"]["effect"] = effect
        batch_files = {entry["sha256"] for entry in incoming}
        earlier_names = {old["id"] for _, old in olds}
        if effect == "retire":
            retired = plan["reference"]["retired_files"]
            for holder in list(work.holders.values()):
                if (holder["role"] not in COORDINATE_ROLES or not work.active[holder["artifact_id"]]
                        or holder["sha256"] in batch_files):
                    continue
                reason = kept_reference_reason(holder, new["id"], earlier_names) if kept else None
                if reason == "kept":
                    continue
                retired.append({"file": holder["name"], "role": holder["role"], "batch": holder["batch_key"],
                                "revision": holder["revision"], "reason": reason})
                work.supersede(holder, WHOLE, retirement_reason(earlier, reason), listed=False)
            # The files and their reasons are listed once, under the notes (templates/studies/batch.html).
            plan["notes"].append(f"New reference {new['id']} (was {earlier}): {len(retired)} earlier file(s) "
                                 + (f"that cannot be shown to hold only positions on {new['id']} are retired "
                                    "(listed below). Send a file again with only those rows to keep using it."
                                    if kept and retired else
                                    "with positions on the earlier reference are retired.")
                                 + " Sequences and their metadata stay.")
        else:
            plan["notes"].append(f"New reference {new['id']} (was {earlier}); you declared that the existing "
                                 "variant, depth and annotation files were called against the new one, so they stay "
                                 "active. The analysis's own reference checks still apply.")
    for holder, held in olds:  # every active reference stops being used
        if work.active[holder["artifact_id"]]:
            work.supersede(holder, WHOLE, "relabeled" if new["checksum"] == held["checksum"]
                           else f"replaced by reference {new['id']}", replacement=item["ref"], listed=False)
    work.accepted.append(("reference", WHOLE, item["index"]["units"][WHOLE]))
    plan["changed"].append({"role": "reference", "unit": new["id"], "file": item["name"],
                            "replaces": [{"file": holder["name"], "batch": holder["batch_key"],
                                          "revision": holder["revision"], "unit": held["id"]}
                                         for holder, held in olds]})
    return {item["ref"]}


def kept_reference_reason(holder, kept_id, earlier_names):
    """Why an active coordinate file is retired when a correction keeps reference `kept_id`, or "kept".

    Only a file whose recorded reference names are all the kept one stays: a file that records no reference name
    cannot be shown to belong to it, and a file with rows on another reference is retired as a whole.
    """

    names = set(holder["index"].get("reference_ids") or [])
    if not names:
        return "records no reference name"
    other = sorted(names & earlier_names)
    if not other:
        return "kept"
    if kept_id in names:
        return f"also holds rows on {listing(other)}"
    return f"{CALLED_AGAINST} {listing(other)}"


def retirement_reason(earlier, reason):
    """The recorded reason (History, reports) for a file retired by a reference correction.

    `reason` is kept_reference_reason's (None when no reference is kept). A file really called against the earlier
    reference keeps the general text; any other retired file is recorded with its own reason, so the History does
    not say "called against" for a file that records no reference name.
    """

    if reason is None or reason.startswith(CALLED_AGAINST):
        return f"{RETIRED_REASON} {earlier}"
    return f"retired with the earlier reference {earlier}: {reason}"


def classify(work, item, key, checksum, mode):
    """One incoming unit against what is active: new, identical, changed, or a conflict."""

    plan, role = work.plan, item["role"]
    name = display_key(item, key)
    holders = work.holders_of(role, key)
    different = [holder for holder, held in holders if held != checksum]
    if not holders:
        blocking = whole_file_overlap(work, item, key)
        if blocking is not None:
            holder, ids = blocking
            plan["conflicts"].append(
                f"{ROLE_WORDS[role].capitalize()} {listing(ids)}: already held by {where(holder)}"
                + (", a file that can only be used whole" if holder["index"]["kind"] == "file" else "")
                + ". The only way to change it is a replacement batch with that earlier file selected.")
        elif role == "positions" and other_reference_name(work, key):
            # The library is active under another reference name (after a relabel): as new data the depth rows
            # would sit beside the old ones (the same library and position twice); as a correction they match
            # nothing. Either way the earlier depth file has to be replaced.
            holder, label = other_reference_name(work, key)
            libraries, labels = work.other_labels.setdefault(holder["artifact_id"], ([], set()))
            libraries.append(key.rsplit("|", 1)[0])
            labels.add(label)
        elif mode == "correct":
            work.unmatched.setdefault(role, []).append(name)
        else:
            plan["new"].append({"role": role, "unit": name, "file": item["name"]})
            work.accepted.append((role, key, checksum))
    elif not different:
        plan["identical"] += 1
        other = sorted({holder["source"] for holder, _ in holders} - {work.source})
        if other and work.source:  # the same record from another source system: said in the preview, not hidden
            work.shared.setdefault((role, other[0]), []).append(name)
    elif mode != "correct":
        work.clashes.setdefault((role, different[0]["artifact_id"]), []).append(name)
    else:
        for holder in different:
            work.supersede(holder, key, work.note or "corrected", replacement=item["ref"], listed=False)
        work.accepted.append((role, key, checksum))
        entry = {"role": role, "unit": name, "file": item["name"],
                 "replaces": [{"file": holder["name"], "batch": holder["batch_key"], "revision": holder["revision"],
                               "unit": display_key(holder, key)} for holder in different]}
        plan["changed"].append(entry)
        # Another accession version of the same record (SEQ.2 for SEQ.1): said with both IDs, never silent.
        # Only for record units (a whole file is named by its file name, which says nothing about a version).
        versions = [] if key == WHOLE or key.startswith("file:") else entry["replaces"]
        same_record = normalize_accession(name)
        for earlier in sorted({old["unit"] for old in versions
                               if old["unit"] != name and normalize_accession(old["unit"]) == same_record}):
            plan["notes"].append(f"{ROLE_WORDS[role].capitalize()} {name} replaces {earlier}: the two IDs differ only "
                                 "in the version suffix (a record is identified by its ID without a trailing version "
                                 "number).")


def other_reference_name(work, key):
    """(depth file, reference name) when a depth unit's library is active under another reference name, or None."""

    library = key.rsplit("|", 1)[0]
    for holder_id, units in work.active.items():
        if work.holders[holder_id]["role"] == "positions":
            for unit in units:
                if unit.rsplit("|", 1)[0] == library:
                    return work.holders[holder_id], unit.rsplit("|", 1)[1]
    return None


def variant_files_overlap(incoming, handled=()):
    """Problems for one library in two variant files of the same batch when one of them can only be used whole.

    A library would then be active twice (whole_file_overlap checks files already in the study).
    """

    files = [item for item in incoming if item["role"] == "snv" and item["ref"] not in handled]
    problems = []
    for position, first in enumerate(files):
        for second in files[position + 1:]:
            if first["sha256"] == second["sha256"] or "file" not in (first["index"]["kind"], second["index"]["kind"]):
                continue  # the same bytes twice, or two filterable tables (compared unit by unit)
            shared = sorted(library_ids(first) & library_ids(second))
            if shared:
                problems.append(f"Pooled library {listing(shared)} is in two variant files of this batch, "
                                f"{first['name']} and {second['name']}, and at least one of them can only be used "
                                "whole. Stage only one of the two files.")
    return problems


def library_ids(item):
    index = item["index"]
    return set(index["ids"]) if index["kind"] == "file" else set(index["units"])


def whole_file_overlap(work, item, key):
    """(earlier file, shared IDs) when an incoming unit and an active file share IDs across unit kinds.

    A file kept whole (a VCF, a workbook) cannot be corrected record by record, and a new whole file cannot
    overlap records that are already active: both need the earlier file to be replaced.
    """

    if item["role"] != "snv":
        return None
    incoming_ids = set(item["index"]["ids"]) if item["index"]["kind"] == "file" else {key}
    for holder_id, holder in work.holders.items():
        if holder["role"] != "snv" or not work.active[holder_id] or holder["sha256"] == item["sha256"]:
            continue
        if holder["index"]["kind"] != "file" and item["index"]["kind"] != "file":
            continue  # two filterable tables are compared unit by unit
        held = set(holder["index"]["ids"]) if holder["index"]["kind"] == "file" else set(work.active[holder_id])
        shared = sorted(incoming_ids & held)
        if shared:
            return holder, shared
    return None


def apply_plan(state, plan, incoming):
    """The state as it would be after the batch: decisions applied, the batch's files added (for the preview)."""

    after = {"revision": state["revision"], "declarations": state.get("declarations", []),
             "holders": [copy.copy(holder) for holder in state["holders"]]}
    decided = {(decision["superseded_artifact_id"], decision["unit_key"]) for decision in plan["decisions"]}
    for holder in after["holders"]:
        if (holder["artifact_id"], WHOLE) in decided:
            holder["active"] = {}
        else:
            holder["active"] = {key: checksum for key, checksum in holder["active"].items()
                                if (holder["artifact_id"], key) not in decided}
    for item in incoming:
        after["holders"].append({"artifact_id": f"batch:{item['ref']}", "role": item["role"], "name": item["name"],
                                 "sha256": item["sha256"], "storage_key": None, "revision": None, "batch_id": None,
                                 "batch_key": "this batch", "source": "", "snapshot": "", "index": item["index"],
                                 "active": dict(item["index"]["units"]), "excluded": {},
                                 "content": item.get("content")})
    return after


def preview_of(plan):
    """The plan as stored with a staged batch: complete counts, lists shortened to LIST_LIMIT, no row-level data."""

    kept = {key: plan[key] for key in ("mode", "based_on_revision", "replaces", "reference_effect", "identical",
                                       "conflicts", "problems", "reference", "counts", "changes", "fingerprint",
                                       "file_name_ids")}
    for key in ("new", "changed", "retired", "withdrawn", "notes"):
        kept[key] = plan[key][:LIST_LIMIT]
    return kept
