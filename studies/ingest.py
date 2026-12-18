"""Reusable batch import for persistent studies: stage -> preview -> commit.

The same functions serve the manual upload form, the command line (manage_studies.py import-batch), a one-off
analysis kept as a study (channel "one-off", study_views.keep) and a study's file link (channel "feed",
studies/sources.py): each supplies a study, a source namespace, a batch key, a source snapshot date, an import
mode, a register file, and optional scientific files.

Rules (docs/PERSISTENT_STUDIES.md):

- A specimen is (study, source namespace, Specimen_ID). Importing it again updates it; it never becomes a
  second specimen. A new library or sequence never creates a specimen.
- Row absence never deletes, in "delta" and in "snapshot" mode alike (snapshot mode reports the absent
  specimens; deletion would need its own explicit workflow).
- A blank cell keeps the established value. The word CLEAR in a cell clears that value on purpose; the
  clearing is recorded in the specimen's history.
- A batch whose source snapshot is older than a specimen's newest snapshot may not change that specimen
  (the batch is refused with the list of conflicts).
- A batch key is used once per study and source: the same key with the same content is a no-op; the same key
  with different content is a conflict that needs a new correction batch.
- Scientific files (sequences, metadata, variant and depth tables, reference, ...) are compared record by record
  with what the study already holds (studies/inputs.py). A batch says what its scientific files are: new data
  ("add"), a record-level correction ("correct"), or a replacement of earlier files chosen by the user
  ("replace"). The same record again changes nothing; the same ID with different content is refused as new data
  and accepted as a correction. Nothing committed is ever changed: a correction adds decision rows.
- The register's columns are matched by name, then by documented alias, then by the choices made for the batch
  (the preview's "Apply mapping", or --map on the command line). The mapping a batch was previewed with is kept
  on the batch and used again at its commit. The mapping of a source system's last committed batch is proposed
  for its next one and shown as a proposal; nothing is ever mapped by guessing.
- A commit is one database transaction holding the study's lock: a failed or interrupted commit leaves the
  previous committed study unchanged, and two commits to one study never interleave. Uploaded files are
  written to the durable artifact store (and checked) before the batch is marked committed. The commit plans
  the batch again; if its effect is no longer what the preview showed, nothing is applied.
"""

import hashlib
import json
import re
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from genomics.file_formats import EXCEL_KIND, MAX_DECOMPRESSED_BYTES, TABLE_KIND, plain_copy
from genomics.input_inspection import (apply_declared_role, choose, choose_metadata_role, inspect_file,
                                       read_raw_table, review_dataset, suggest_roles)
from genomics.label_spelling import label_key, near_misses
from genomics.surveillance_register import (COLUMNS, NO_SPECIMEN_ROWS, NOT_USED, map_register, mapping_problems,
                                            not_linked_text, parse_register, rows_text, squash, text)
from studies.assembly import analysis_check
from studies.inputs import (KEY_FIELD, apply_plan, display_key, evidence_of, index_path, listing, plan_inputs,
                            preview_of, state_evidence, study_state, unit_index)
from studies.models import (Artifact, DatasetRevision, ImportBatch, InputSupersession, SequenceRecord, SourceMapping,
                            Specimen, SpecimenVersion, Study, stored, utc_now)
from studies.storage import ArtifactMissing, sha256
from validate_inputs import normalize_accession

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
GZIP_START = bytes([0x1F, 0x8B])  # the first two bytes of every gzip file
GZIP_NAME = re.compile(r"\.gz(ip)?$", re.IGNORECASE)
BATCH_LIMIT_ADVICE = ("(the limit applies to all gzip files of one batch together); split the files over several "
                      "batches.")
CLEAR = "clear"
# Register column -> specimen field.
FIELDS = {"Sample_Kind": "sample_kind", "Representative_Sequence_ID": "representative_sequence_id",
          "Collection_Date": "collection_date", "Received_Date": "received_date", "Location_Name": "location_name",
          "Sequenced": "sequenced", "Genome_QC_Status": "qc_status", "Genome_QC_Rule": "qc_rule",
          "Genotype": "genotype", "Typing_Scheme": "typing_scheme", "Typing_Version": "typing_version"}
LABELS = {field: column.replace("_", " ") for column, field in FIELDS.items()}
COLUMN_OF = {field: column for column, field in FIELDS.items()}
STATUS_FIELDS = {"sequenced", "qc_status"}  # cleared to "unknown", never to blank
DEFAULTS = {field: None for field in FIELDS.values()} | {"sequenced": "unknown", "qc_status": "unknown"}
SCIENTIFIC_ROLES = {"fasta", "metadata", "reference", "annotation", "snv", "pooled_metadata", "positions",
                    "masked_sites", "signatures"}
PREVIEW_LIMIT = 300  # rows listed per category on the preview page (counts are always complete)
MESSAGE_LIMIT = 5  # problems named in a one-line refusal (the number left out is always stated)
# Column sizes of the tables (studies/models.py): checked here so every database answers the same way.
MAX_SOURCE, MAX_KEY, MAX_VALUE, MAX_FILE_NAME = 120, 200, 200, 255


class ImportRefused(Exception):
    pass


# ---------------------------------------------------------------------------------------------
# Reading the files of a batch
# ---------------------------------------------------------------------------------------------

def decompressed(files):
    """Gzip-compressed uploads as plain files, with the ordinary upload page's helper and size limit.

    Returns (files, problems, left out). A decompressed file loses its ".gz" ending and keeps its declared role;
    it is then stored, compared and checked exactly like the same file uploaded uncompressed. A file that cannot
    be decompressed is left out (its name is returned) and named in the problems, so the batch is rejected with
    the reason.
    """

    plain, problems, left_out, budget = [], [], [], MAX_DECOMPRESSED_BYTES
    with tempfile.TemporaryDirectory() as folder:
        for index, item in enumerate(files):
            content, name = item[0], item[1]
            if content[:2] != GZIP_START and not GZIP_NAME.search(name):
                plain.append(item)
                continue
            packed = Path(folder) / f"packed_{index}"
            packed.write_bytes(content)
            try:
                content = plain_copy(packed, Path(folder) / f"plain_{index}", name, limit=budget,
                                     limit_advice=BATCH_LIMIT_ADVICE).read_bytes()
            except ValueError as error:
                problems.append(str(error))
                left_out.append(Path(name).name)
                continue
            budget -= len(content)
            plain.append((content, GZIP_NAME.sub("", name) or name, *item[2:]))
    return plain, problems, left_out


def inspect_uploads(files, folder, evidence=None):
    """[(content, filename[, declared role])] -> (paths, inspections with roles), files written into `folder`.

    Roles come from the app's own file recognition. A declared role (a named field of the batch form, or
    --role on the command line) is kept when the content fits it, exactly as on the normal upload page.
    `evidence` (the study's active sequence, library and reference IDs) settles what the batch alone cannot:
    a one-record FASTA whose ID is a sequence of the study is a sequence, not a second reference.
    """

    paths, inspections = {}, []
    for index, item in enumerate(files):
        content, name = item[0], item[1]
        paths[index] = Path(folder) / f"file_{index}{Path(name).suffix.lower() or '.txt'}"
        paths[index].write_bytes(content)
        info = inspect_file(paths[index], name)
        declared = item[2] if len(item) > 2 else None
        if info.get("candidates") != ["register"] and is_update_register(info, declared):
            # An update batch may list only the columns that change; Specimen_ID with Sample_Kind is enough
            # here (pooled metadata never has Sample_Kind, so it is still never taken for a register). A table
            # the user declares as the register is one whatever its headers: its columns are then mapped.
            info.update(candidates=["register"], problems=[], format="Surveillance sample register")
        info["_table"] = read_raw_table(paths[index], info) if info.get("candidates") == ["register"] else None
        inspections.append(info)
    suggest_roles(inspections)
    if evidence:
        roles_from_study(inspections, evidence)
    for info, item in zip(inspections, files):
        if len(item) > 2 and item[2] and item[2] != "register":
            apply_declared_role(info, item[2])
    return paths, inspections


def roles_from_study(inspections, evidence):
    """Settle a role that the batch's own files leave open with the IDs the study already holds."""

    for info in inspections:
        if info.get("suggested_role") or info["refused"] or not info["candidates"]:
            continue
        if set(info["candidates"]) == {"reference", "fasta"}:
            record_id = info["ids"][0]
            if normalize_accession(record_id) in evidence["sequences"]:
                choose(info, "fasta", f"its ID {record_id} is a sequence record of this study")
            elif record_id in evidence["references"]:
                choose(info, "reference", f"its ID {record_id} is this study's reference")
        elif set(info["candidates"]) <= {"metadata", "pooled_metadata"}:
            choose_metadata_role(info, evidence["sequences"], evidence["libraries"])


def is_update_register(info, declared=None):
    """A table keyed by Specimen_ID and Sample_Kind, or declared as the register, is the batch's register."""

    if info.get("kind") not in {TABLE_KIND, EXCEL_KIND}:
        return False
    names = {squash(column) for column in info.get("columns", [])}
    return declared == "register" or {squash("Specimen_ID"), squash("Sample_Kind")} <= names


def sequence_ids(inspections, roles):
    """Individual sequence record IDs and pooled library IDs in a batch's files (each once)."""

    found = {}
    for info, role in zip(inspections, roles):
        kind = {"fasta": "individual_sequence", "snv": "pooled_library"}.get(role)
        for record_id in (info.get("ids", []) if kind else []):
            found.setdefault((kind, str(record_id)), {"kind": kind, "id": str(record_id)})
    return list(found.values())


PROPOSED = "proposed from the mapping last confirmed for this source system"


def register_mapping(table, choices=None, saved=None):
    """How the columns of a batch's register are read: the record kept on the batch (summary["mapping"]).

    `choices` ({field: column or NOT_USED}) are the user's own; without them the mapping last confirmed for
    the source system (`saved`) is proposed for the columns this file has. Returns the record plus "matches"
    (genomics.surveillance_register.map_register), which the parser reads and which is not stored.
    """

    headers = [str(column).strip() for column in table.columns]
    proposal = {field: column for field, column in ((saved or {}).get("mapping") or {}).items()
                if field in COLUMNS and (column in headers or column == NOT_USED)}
    chosen = proposal if choices is None else {field: column for field, column in choices.items() if column}
    problems = [f"The mapping names {field}, which is not a register field." for field in chosen
                if field not in COLUMNS]
    problems += [f"The mapping reads {field} from “{column}”, but the register has no column with that name."
                 for field, column in chosen.items() if column != NOT_USED and column not in headers]
    matches, unused = map_register(headers, chosen)
    # Did a choice (not a name or an alias) decide any field? Then say whose choice it was.
    decided = any("chosen by the user" in match["evidence"] or "'not used'" in match["evidence"] for match in matches)
    origin = None if not decided else "proposal" if choices is None else "choice"
    fields = []
    for match in matches:
        how = match["evidence"].replace("in the review", "for this batch")
        if "chosen by the user" in how:
            how = PROPOSED if origin == "proposal" else "chosen for this batch"
        fields.append({"field": match["field"], "required": match["required"], "column": match["column"],
                       "status": match["status"], "how": how})
    return {"choices": chosen, "origin": origin,
            "proposed_from": (saved or {}).get("updated") if origin == "proposal" else None,
            "fields": fields, "unused": unused, "headers": headers,
            "problems": problems + mapping_problems(matches), "matches": matches}


def saved_mapping(session, study_id, namespace):
    """The register mapping last confirmed for a source system: {"mapping", "updated"} or None."""

    row = session.scalars(select(SourceMapping).where(SourceMapping.study_id == study_id,
                                                      SourceMapping.source_namespace == namespace)).first()
    if row is None or not row.mapping:
        return None
    return {"mapping": dict(row.mapping), "updated": f"{row.updated_at:%Y-%m-%d}"}


def confirm_mapping(session, batch, table, choices, user_id):
    """A committed register confirms its mapping: keep it as the proposal for this source system's next batch."""

    record = register_mapping(table, choices)
    mapping = {item["field"]: item["column"] for item in record["fields"] if item["status"] == "matched"}
    mapping.update({field: column for field, column in record["choices"].items() if column == NOT_USED})
    row = session.scalars(select(SourceMapping).where(
        SourceMapping.study_id == batch.study_id, SourceMapping.source_namespace == batch.source_namespace)).first()
    if row is None:
        row = SourceMapping(study_id=batch.study_id, source_namespace=batch.source_namespace)
        session.add(row)
    row.mapping, row.original_headers = mapping, record["headers"]
    row.updated_at, row.updated_by_id = utc_now(), user_id


def register_records(table, snapshot, mode, matches=None):
    """Parse a register for a study batch.

    Returns (records {Specimen_ID: {"values": {field: value}, "cleared": [fields], "row": n}}, problems, warnings,
    id_warnings); id_warnings name IDs of the file that differ only in letter case or spaces (never merged).
    Only cells that hold a value (or CLEAR) are applied; blank cells keep the established value. `matches` says
    which column supplies each field (register_mapping); without it the columns are matched by name and alias.
    """

    problems = []
    raw = table.copy()
    raw.columns = [str(column).strip() for column in raw.columns]
    if matches is None:
        matches = map_register(raw.columns)[0]
    clears, supplied = {}, {}
    for match in matches:
        column, canonical = match["column"], match["field"]
        if match["status"] != "matched":
            continue
        cells = raw[column].map(text)
        marked = cells.str.casefold().eq(CLEAR)
        if marked.any() and canonical in ("Specimen_ID", "Sample_Kind"):
            problems.append(f"{canonical} cannot be cleared (rows {', '.join(str(i + 2) for i in raw.index[marked][:6])}).")
        for index in raw.index[marked]:
            clears.setdefault(index + 2, []).append(canonical)
        for index in raw.index[cells.ne("") & ~marked]:
            supplied.setdefault(index + 2, set()).add(canonical)
        raw.loc[marked, column] = ""
    parsed = parse_register(raw, cross_field_checks=False, mapping=matches)
    problems += parsed["problems"]
    if parsed["table"] is None:
        return {}, problems, parsed["warnings"], []
    records = {}
    for row in parsed["table"].to_dict("records"):
        values = {}
        for column, field in FIELDS.items():
            if column in supplied.get(row["Row"], set()) and text(row[column]):
                values[field] = text(row[column])
        stated = text(row["Snapshot_Date"])
        if stated and stated != snapshot:
            problems.append(f"Row {row['Row']}: Snapshot_Date {stated} differs from the batch's source snapshot "
                            f"{snapshot}; one batch is one snapshot.")
        records[row["Specimen_ID"]] = {"values": values, "row": row["Row"],
                                       "cleared": [FIELDS[c] for c in clears.get(row["Row"], []) if c in FIELDS]}
    return records, problems, parsed["warnings"] + parsed["notes"], parsed["id_warnings"]


# ---------------------------------------------------------------------------------------------
# Planning: what a batch would change in the current study state
# ---------------------------------------------------------------------------------------------

def specimen_values(specimen):
    return {field: getattr(specimen, field) for field in FIELDS.values()}


def merged(current, record):
    values = dict(current)
    values.update(record["values"])
    for field in record["cleared"]:
        values[field] = "unknown" if field in STATUS_FIELDS else None
    return values


RELABEL_ARROW = "->"
RELABEL_LIMIT = 20000  # characters of the form's "Specimen ID corrections" field in one batch
RELABEL_TOO_LONG = ("Specimen ID corrections: at most 20,000 characters in one batch; split the corrections over "
                    "several batches.")


def relabel_pairs(text):
    """The form's "Specimen ID corrections" (one `OLD_ID -> NEW_ID` per line) -> [[OLD, NEW], ...].

    A line without the arrow is kept as [line, None], so the preview names it (relabel_problems); a side left
    empty stays "" (refused as a missing ID). A field longer than RELABEL_LIMIT is never cut: it gives the one
    pair [None, None], which the preview refuses as a whole.
    """

    if len(text or "") > RELABEL_LIMIT:
        return [[None, None]]
    pairs = []
    for line in (text or "").splitlines():
        old, arrow, new = line.strip().partition(RELABEL_ARROW)
        if line.strip():
            pairs.append([old.strip(), new.strip()] if arrow else [line.strip(), None])
    return pairs


def relabel_text(pairs):
    return ", ".join(f"{old} {RELABEL_ARROW} {new}" for old, new in pairs)


def relabel_problems(relabels, records, has_register=True):
    """(problems, {NEW: OLD}) of a batch's explicit specimen ID corrections [[OLD, NEW], ...].

    These rules need only the batch itself; plan_changes checks the rest against the study. A new ID is never
    taken for a corrected one without this instruction (INPUT_CONTRACT section 6).
    """

    problems, corrections, named = [], {}, []
    for old, new in relabels:
        if old is None:
            problems.append(RELABEL_TOO_LONG)
            continue
        if new is None:
            problems.append(f"Specimen ID correction line “{old}” is not of the form OLD_ID {RELABEL_ARROW} NEW_ID.")
            continue
        if not old or not new:
            problems.append(f"Specimen ID correction: both IDs are required (OLD_ID {RELABEL_ARROW} NEW_ID).")
            continue
        start = f"Specimen ID correction {old} {RELABEL_ARROW} {new}: "
        named += [old, new]
        if old == new:
            problems.append(start + "the two IDs are the same.")
        elif records and new not in records:
            problems.append(start + f"this batch's register has no row {new}; the corrected specimen's row must be "
                                    "in the same batch.")
        elif old in records:
            problems.append(start + f"{old} is still a row of this register. Remove that row, or leave out the "
                                    "correction.")
        else:
            corrections[new] = old
    for repeated in sorted({value for value in named if named.count(value) > 1}):
        problems.append(f"Specimen ID {repeated} appears in more than one specimen ID correction; correct each "
                        "specimen once in a batch.")
    if relabels and not has_register:
        problems.append("Specimen ID corrections need the batch's surveillance sample register, with the row of each "
                        "new ID.")
    return problems, corrections


def plan_changes(session, study_id, namespace, records, snapshot, mode, relabels=None):
    """Compare incoming records with the current state; returns the preview (nothing is written).

    `relabels` ({NEW: OLD}) are the batch's explicit specimen ID corrections: the row of NEW is compared with
    the specimen registered as OLD, and its plan item carries "relabel_from".
    """

    existing = {specimen.external_id: specimen for specimen in session.scalars(
        select(Specimen).where(Specimen.study_id == study_id, Specimen.source_namespace == namespace))}
    plan = {"new": [], "changed": [], "unchanged": [], "confirmed": [], "conflicts": [], "problems": [],
            "absent": 0}
    relabels = relabels or {}
    if relabels:
        from studies.state import id_corrections  # studies.state imports this module

        done = {(old, new): number for number, source, old, new in id_corrections(session, study_id)
                if source == namespace}
    for new_id, old_id in relabels.items():
        start = f"Specimen ID correction {old_id} {RELABEL_ARROW} {new_id}: "
        if old_id not in existing and (old_id, new_id) in done:
            plan["conflicts"].append(start + f"{old_id} was already corrected to {new_id} in revision "
                                             f"{done[(old_id, new_id)]}; leave out the correction.")
        elif old_id not in existing:
            plan["conflicts"].append(start + f"{old_id} is not a specimen of {namespace} in this study, so there is "
                                             "nothing to correct.")
        elif new_id in existing:
            plan["conflicts"].append(start + f"{new_id} is already a specimen of {namespace}. Two registered "
                                             "specimens are never merged; nothing was changed.")
    if plan["conflicts"]:
        return plan
    resulting = {}
    for specimen_id, record in records.items():
        earlier = relabels.get(specimen_id)
        current = existing.get(earlier or specimen_id)
        if current is None:
            values = merged(DEFAULTS, record)
            if not values["sample_kind"]:
                plan["problems"].append(f"{specimen_id}: a new specimen needs its Sample_Kind.")
                continue
            plan["new"].append({"specimen": specimen_id, "values": values, "cleared": record["cleared"]})
        else:
            before = specimen_values(current)
            values = merged(before, record)
            changes = {field: [before[field], values[field]] for field in FIELDS.values() if before[field] != values[field]}
            if earlier:
                changes["external_id"] = [earlier, specimen_id]
            if not changes:
                plan["unchanged"].append(specimen_id)
                if snapshot > current.source_snapshot:
                    plan["confirmed"].append(specimen_id)
            elif "sample_kind" in changes:
                plan["conflicts"].append(f"{specimen_id}: Sample_Kind cannot change from {before['sample_kind']} to "
                                         f"{values['sample_kind']}.")
                continue
            elif snapshot < current.source_snapshot:
                plan["conflicts"].append(
                    f"{specimen_id}: this batch's snapshot ({snapshot}) is older than the specimen's newest data "
                    f"({current.source_snapshot}); it would change "
                    + ", ".join(LABELS.get(f, "Specimen ID") for f in changes) + ".")
                continue
            else:
                plan["changed"].append({"specimen": specimen_id, "changes": changes, "values": values,
                                        "cleared": record["cleared"], **({"relabel_from": earlier} if earlier else {})})
        resulting[specimen_id] = values
    for specimen_id, values in resulting.items():
        record = records[specimen_id]

        def held(field):
            """Says when the value that breaks the rule is the one the study already holds, not one in this row."""

            if field in record["values"] or field in record["cleared"]:
                return ""
            return (f" The study holds {COLUMN_OF[field]} = {values[field] or 'blank'} for this specimen and this "
                    "row does not change it.")

        if values["qc_status"] in ("pass", "fail") and values["sequenced"] != "yes":
            plan["problems"].append(f"Row {record['row']}, Genome_QC_Status ({specimen_id}): a genome-QC "
                                    f"{values['qc_status']} needs Sequenced = yes." + held("sequenced"))
        if values["genotype"] and not values["typing_scheme"]:
            plan["problems"].append(f"Row {record['row']}, Genotype ({specimen_id}): a Genotype needs its "
                                    "Typing_Scheme." + held("typing_scheme"))
    plan["conflicts"] += representative_clashes(session, study_id, namespace, records, resulting,
                                                set(relabels.values()))
    if mode == "snapshot":  # a corrected ID is not absent: its specimen is in the batch under the new ID
        plan["absent"] = len(set(existing) - set(records) - set(relabels.values()))
    return plan


def representative_clashes(session, study_id, namespace, records, resulting, renamed=()):
    """One representative sequence represents one specimen in a study: checked on the state after the batch.

    The owner of every representative ID is worked out as it would be once the batch is applied (specimens of
    any source system; a specimen listed in the batch counts with its resulting value, so one that keeps its
    sequence still owns it and one that gives it up does not). This is the same rule as the database's unique
    index, so the preview and the commit cannot disagree. `renamed`: this source's earlier IDs that the batch
    corrects; those specimens are in the batch under their new ID.
    """

    owners = {}
    for specimen in session.scalars(select(Specimen).where(Specimen.study_id == study_id,
                                                           Specimen.representative_sequence_id.isnot(None))):
        listed = specimen.external_id in resulting or specimen.external_id in renamed
        if not (specimen.source_namespace == namespace and listed):
            owners.setdefault(specimen.representative_sequence_id, []).append(
                (specimen.external_id, specimen.source_namespace, None))
    for specimen_id, values in resulting.items():
        if values["representative_sequence_id"]:
            # The row is named only where this batch states the ID (a blank cell just keeps the earlier value).
            stated = "representative_sequence_id" in records[specimen_id]["values"]
            owners.setdefault(values["representative_sequence_id"], []).append(
                (specimen_id, namespace, records[specimen_id]["row"] if stated else None))
    clashes = []
    for sequence, holders in owners.items():
        rows = [row for _, _, row in holders if row is not None]
        if len(holders) > 1 and rows:
            clashes.append(f"Row {rows[0]}, Representative_Sequence_ID: sequence {sequence} would represent "
                           + " and ".join(f"{specimen} ({source})" for specimen, source, _ in holders)
                           + "; one sequence represents one specimen in a study. Clear it on the specimen that "
                           "gives it up (CLEAR), or correct the ID.")
    return clashes


def batch_hash(namespace, mode, snapshot, file_hashes, scientific_mode="add", replaces=(), reference_effect=None,
               relabels=()):
    """One checksum of what a batch is. The scientific declaration counts only when it is not "add", and the
    specimen ID corrections only when there are some, so the checksums of earlier batches stay valid."""

    payload = [namespace, mode, snapshot, sorted(file_hashes)]
    if scientific_mode != "add":
        payload += [scientific_mode, sorted(replaces), reference_effect or ""]
    if relabels:
        payload += ["relabel", sorted([old or "", new or ""] for old, new in relabels)]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def shortened(messages, limit=MESSAGE_LIMIT):
    """Up to `limit` messages in one line; says how many more there are (never a silently shortened list).

    The messages are joined with "; " without their own final full stop, and the line ends with one.
    """

    if not messages:
        return ""
    joined = "; ".join(message[:-1] if message.endswith(".") else message for message in messages[:limit])
    return joined + (f" (+{len(messages) - limit} more)" if len(messages) > limit else "") + "."


def squashed_name(name):
    return "".join(str(name).split()).casefold()


def heading_problems(namespace, batch_key, mode, snapshot, files, known_sources, withdrawal=False):
    """(problems, warnings) of the batch's own fields, before any file is read.

    `withdrawal`: the batch selects earlier files to retire, so it may come without any upload.
    """

    problems, warnings = [], []
    if not namespace or not batch_key:
        problems.append("A source system and a batch key are required.")
    if len(namespace) > MAX_SOURCE or len(batch_key) > MAX_KEY:
        problems.append(f"The source system may have at most {MAX_SOURCE} characters and the batch key at most "
                        f"{MAX_KEY}.")
    twins = [name for name in known_sources if name != namespace and squashed_name(name) == squashed_name(namespace)]
    if twins:
        problems.append(f"Source system “{namespace}” differs from this study's “{twins[0]}” only by letter case or "
                        f"spaces. Use “{twins[0]}”: under another spelling every specimen would be counted a second "
                        "time.")
    if mode not in ("delta", "snapshot"):
        problems.append("Choose the import mode: update (delta) or full snapshot.")
    try:
        day = date.fromisoformat(snapshot) if ISO_DATE.match(snapshot) else None
    except ValueError:
        day = None
    if day is None:
        problems.append("The source snapshot date must be YYYY-MM-DD and a real calendar date (when the source "
                        "assessed these statuses).")
    elif day > datetime.now(timezone.utc).date():
        warnings.append(f"The source snapshot date {snapshot} is in the future. It is imported as written; check "
                        "it, because a later batch with an earlier date could not change these specimens.")
    if not files and not withdrawal:
        problems.append("Add a surveillance sample register or scientific files to import.")
    long_names = [Path(item[1]).name for item in files if len(Path(item[1]).name) > MAX_FILE_NAME]
    if long_names:
        problems.append(f"File names may have at most {MAX_FILE_NAME} characters ({long_names[0][:40]}...).")
    return problems, warnings


def length_problems(records):
    problems = []
    for specimen_id, record in records.items():
        if len(specimen_id) > MAX_VALUE or any(len(str(value)) > MAX_VALUE for value in record["values"].values()):
            problems.append(f"Row {record['row']}: a value is longer than {MAX_VALUE} characters.")
    return problems


def index_batch(files, paths, inspections, roles, state):
    """The units of every scientific file of a batch, and why a study could never analyze some of them.

    Returns (incoming [{"ref", "role", "name", "sha256", "index", "content"}], problems). A study's detailed
    analysis reviews its files without the choices of the review page, so a file that needs one (which column
    holds the ID, the frequency unit, a stated reference, a layout or worksheet) is refused here with the reason.
    """

    evidence = state_evidence(state)
    batch_ids = evidence_of((role, {"ids": info.get("ids", [])}) for role, info in zip(roles, inspections))
    for kind, values in batch_ids.items():
        evidence[kind] |= values
    incoming, problems, flagged = [], [], set()
    for position, (item, role, info) in enumerate(zip(files, roles, inspections)):
        if role in SCIENTIFIC_ROLES:
            index = index_path(role, paths[position], info, sha256(item[0]), evidence)
            problem = index.pop("problem", None)
            if problem:
                flagged.add(position)
                problems.append(f"{info['name']}: {problem}.")
            incoming.append({"ref": position, "role": role, "name": Path(item[1]).name, "sha256": sha256(item[0]),
                             "index": index, "content": item[0]})
    if incoming:
        choices = {entry["ref"]: {KEY_FIELD[entry["role"]]: entry["index"]["key_column"]} for entry in incoming
                   if entry["role"] in KEY_FIELD and entry["index"].get("key_column")}
        review = review_dataset(paths, inspections, {position: role if role in SCIENTIFIC_ROLES else "ignore"
                                                     for position, role in enumerate(roles)}, choices, {})
        for entry in review["files"]:
            if entry["role"] in SCIENTIFIC_ROLES and entry["index"] not in flagged:
                problems += [f"{entry['info']['name']}: a saved study reads its files without the choices of the "
                             f"review page, and the review would stop at this file: {problem}"
                             for problem in entry["problems"] + entry["info"]["problems"]]
    return incoming, problems


# ---------------------------------------------------------------------------------------------
# Stage, commit, discard
# ---------------------------------------------------------------------------------------------

# Two validation rules of the feed channel only (account group D, step D3b); batches made by hand keep today's rules.
# R3: a source file must not bring back a record that was taken out of use by hand (a file of the study holds it and
# no file has it in use: withdrawn alone, or left out of a replacement file); by hand it can be imported again.
# The name is compared exactly, as every ID of a study is: the same name in another letter case is another record.
FEED_WITHDRAWN = ("It holds record(s) that were taken out of use in this study by hand: {ids}. Take them out of the "
                  "source file, or import them by hand.")
# R4: by hand a pooled file without a sample name takes the name of the uploaded file; in the feed the file name is
# chosen by the server ("snv"), so the library would get a meaningless name.
FEED_NO_SAMPLE = "The pooled file names no sample. Add a sample column, or the sample's name in the VCF."


def feed_conflicts(state, incoming, science):
    """The conflicts of rules R3 and R4 for a batch read through the feed."""

    in_use = {(holder["role"], key) for holder in state["holders"] for key in holder["active"]}
    taken_out = {(holder["role"], key): display_key(holder, key) for holder in state["holders"]
                 for key in holder["index"]["units"] if (holder["role"], key) not in in_use}
    names = list(dict.fromkeys(taken_out[(item["role"], key)] for item in incoming for key in item["index"]["units"]
                               if (item["role"], key) in taken_out))
    conflicts = [FEED_WITHDRAWN.format(ids=listing(names, limit=6))] if names else []
    if science["file_name_ids"]:
        conflicts.append(FEED_NO_SAMPLE)
    return conflicts


def stage_batch(db, store, study_id, user_id, namespace, batch_key, mode, snapshot, files, channel="manual", *,
                scientific_mode="add", note="", replaces=(), reference_effect=None, mapping=None, relabels=()):
    """Store the uploaded files durably, validate them, and save a staged batch with its preview.

    `files` is [(content, filename[, declared role])]; exactly one may be a surveillance sample register.
    `scientific_mode` says what the scientific files are ("add", "correct", "replace"), `note` why (required
    for the last two), `replaces` which earlier files (artifact ids) a replacement retires, `reference_effect`
    ("retire" or "keep") what happens to coordinate-based files when the reference sequence changes.
    `relabels` ([[OLD, NEW], ...]) are explicit specimen ID corrections (relabel_pairs; kept in the summary).
    Returns the batch id; a batch with problems or conflicts is saved as rejected, with the reasons.
    """

    namespace, batch_key, note = (namespace or "").strip(), (batch_key or "").strip(), (note or "").strip()
    snapshot, reference_effect = (snapshot or "").strip(), reference_effect or None
    replaces = sorted({int(value) for value in replaces})
    relabels = [[None if value is None else str(value).strip() for value in pair] for pair in relabels or ()]
    with db.session() as session:  # what the study holds now (read only)
        current = session.scalar(select(func.max(DatasetRevision.number))
                                 .where(DatasetRevision.study_id == study_id)) or 0
        sources = set(session.scalars(select(ImportBatch.source_namespace).where(
            ImportBatch.study_id == study_id, ImportBatch.status == "committed")))
        earlier = committed_with_key(session, study_id, namespace, batch_key)
        earlier = earlier and (earlier.content_hash, earlier.committed_at)
        proposal = saved_mapping(session, study_id, namespace)
        try:
            state, unreadable = study_state(session, store, study_id, current), None
        except ArtifactMissing as error:
            state, unreadable = {"revision": current, "holders": [], "declarations": []}, str(error)
    files, unpacking_problems, left_out = decompressed(files)
    # An upload that could not be decompressed is named in its own problem, not as a batch without files.
    withdrawal = scientific_mode == "replace" and bool(replaces)
    problems, warnings = heading_problems(namespace, batch_key, mode, snapshot, files, sources,
                                          withdrawal=withdrawal or bool(left_out))
    problems += unpacking_problems
    records, check, columns, id_warnings = {}, None, None, []
    with tempfile.TemporaryDirectory() as folder:
        paths, inspections = inspect_uploads(files, folder, state_evidence(state))
        registers = [info for info in inspections if info.get("candidates") == ["register"]]
        if len(registers) > 1:
            problems.append("A batch holds one surveillance sample register.")
        if registers and not problems:
            columns = register_mapping(registers[0]["_table"], mapping, proposal)
            if columns["problems"]:  # a column must be chosen first: the preview offers the choices
                problems += columns["problems"]
            else:
                records, register_problems, notes, id_warnings = register_records(
                    registers[0]["_table"], snapshot, mode, columns["matches"])
                register_problems = [empty_register_text(registers[0]["name"], alone=len(inspections) == 1)
                                     if text == NO_SPECIMEN_ROWS else text for text in register_problems]
                problems += register_problems + length_problems(records)
                warnings += notes
            if columns["origin"] == "proposal":
                warnings.append("The register columns were read with the mapping last confirmed for "
                                f"{namespace} ({columns['proposed_from']}); check it in the preview before "
                                "committing.")
        roles = []
        for info in inspections:
            role = info.get("suggested_role")
            if info.get("candidates") == ["register"]:
                role = "register"
            elif info["refused"] or role not in SCIENTIFIC_ROLES:
                problems.append(f"{info['name']}: not recognized as a supported input ("
                                + ("; ".join(info["problems"]) or info.get("role_evidence", "unknown type"))
                                + "). If it is a scientific file, upload it in the field named for what it is.")
                role = None
            roles.append(role)
        relabel_issues, corrections = relabel_problems(relabels, records, bool(registers))
        problems += relabel_issues
        incoming, file_problems = index_batch(files, paths, inspections, roles, state)
        problems += file_problems
        with db.session() as session:  # a pooled specimen's correction is checked against the pooled files
            pooled_fix = corrects_pooled(session, study_id, namespace, corrections.values())
        if unreadable and (incoming or replaces or pooled_fix):
            problems.append(f"A retained scientific file of this study could not be read back ({unreadable}), so "
                            "new scientific files cannot be compared with it. Restore it from a backup first.")
        science = plan_inputs(state, incoming, scientific_mode, replaces, reference_effect, snapshot, note, namespace)
        clean = not (problems or science["problems"] or science["conflicts"])
        if channel in ("manual", "one-off") and clean and (incoming or science["decisions"]):
            check = preview_check(apply_plan(state, science, incoming), store)
    content_hash = batch_hash(namespace, mode, snapshot, [sha256(item[0]) for item in files],
                              science["mode"], replaces, reference_effect, relabels)
    conflicts = list(science["conflicts"])
    if channel == "feed":
        conflicts += feed_conflicts(state, incoming, science)
    if earlier and earlier[0] == content_hash:
        warnings.append(f"Identical to batch {batch_key} committed {earlier[1]:%Y-%m-%d %H:%M} UTC; committing it "
                        "again changes nothing.")
        corrections = {}  # its ID corrections are already applied: the rows now name existing specimens
    elif earlier:
        conflicts.append(f"Batch key {batch_key} was already used for different content from {namespace} "
                         f"(committed {earlier[1]:%Y-%m-%d %H:%M} UTC). Changed content is a correction: stage it "
                         "under a new batch key (a batch key is never reused).")
    keys = [store.put(item[0]) for item in files]
    indexes = {entry["ref"]: entry["index"] for entry in incoming}
    with db.session() as session:
        plan = (plan_changes(session, study_id, namespace, records, snapshot, mode, corrections)
                if records and not problems
                else {"new": [], "changed": [], "unchanged": [], "confirmed": [], "conflicts": [], "problems": [],
                      "absent": 0})
        problems += plan.pop("problems") + science["problems"]
        plan["conflicts"] += conflicts
        warnings += unlinked_representatives(session, study_id, science, namespace, plan)
        sequences = sequence_ids(inspections, roles)
        id_warnings += batch_id_warnings(session, study_id, namespace, records, plan, sequences)
        plan["conflicts"] += pooled_id_conflicts(session, study_id, namespace, apply_plan(state, science, incoming),
                                                 corrections)
        batch = ImportBatch(study_id=study_id, source_namespace=namespace[:MAX_SOURCE], batch_key=batch_key[:MAX_KEY],
                            mode=mode if mode in ("delta", "snapshot") else "delta",
                            source_snapshot=snapshot if ISO_DATE.match(snapshot) else "", channel=channel,
                            status="staged", created_by_id=user_id, content_hash=content_hash,
                            scientific_mode=science["mode"], correction_note=note)
        session.add(batch)
        session.flush()
        for position, ((content, name, *_), (key, digest, size), role) in enumerate(zip(files, keys, roles)):
            session.add(Artifact(study_id=study_id, kind="upload", role=role, filename=Path(name).name[:MAX_FILE_NAME],
                                 media_type="text/plain", sha256=digest, size=size, storage_key=key,
                                 batch_id=batch.id, units=indexes.get(position)))
        batch.summary = {**preview_summary(plan, problems, warnings, sequences, roles, files),
                         "id_warnings": id_warnings,  # look-alike IDs: never merged, never blocking
                         "scientific": preview_of(science), "analysis_check": check,
                         "based_on_revision": state["revision"],
                         "relabels": relabels,  # explicit specimen ID corrections, applied again at the commit
                         "repeated": bool(earlier and earlier[0] == content_hash),  # committing it changes nothing
                         "not_stored": left_out,  # uploads that could not be read, so "Stage again" cannot use them
                         # How the register's columns were read (used again at the commit); not the parser's data.
                         "mapping": columns and {key: value for key, value in columns.items() if key != "matches"}}
        if problems or plan["conflicts"]:
            batch.status = "rejected"
            batch.message = "Not imported: fix the problems listed and stage the batch again."
            if registers and problems == [empty_register_text(registers[0]["name"])] and not plan["conflicts"]:
                batch.message = "Nothing was imported."  # a register with headings only: nothing to fix
        return batch.id


def unlinked_representatives(session, study_id, science, namespace, plan):
    """Warnings for specimens whose representative sequence ID stops naming an active record after the batch.

    The register links a specimen to its sequence by the exact ID, so a withdrawn record, or a correction that
    arrives under another ID (a new accession version), leaves the specimen without a linked genome until the
    register is updated. Said in the preview; never repaired by guessing. A specimen whose representative ID
    this same batch's register changes is not listed.
    """

    replaced = {old["unit"]: item["unit"] for item in science["changed"] if item["role"] == "fasta"
                for old in item["replaces"] if old["unit"] != item["unit"]}
    gone = {item["unit"] for item in science["withdrawn"] if item["role"] == "fasta"} | set(replaced)
    if not gone:
        return []
    updated = {item.get("relabel_from", item["specimen"]) for item in plan["changed"]
               if "representative_sequence_id" in item["changes"]}
    return [f"Specimen {specimen.external_id} ({specimen.source_namespace}) names sequence "
            f"{specimen.representative_sequence_id} as its representative; after this batch that record is "
            + (f"replaced by {replaced[specimen.representative_sequence_id]}"
               if specimen.representative_sequence_id in replaced else "no longer among the study's active sequences")
            + ". Update the register, or this genome will be shown as not linked."
            for specimen in session.scalars(select(Specimen).where(
                Specimen.study_id == study_id, Specimen.representative_sequence_id.in_(sorted(gone)))
                .order_by(Specimen.source_namespace, Specimen.external_id))
            if not (specimen.source_namespace == namespace and specimen.external_id in updated)]


def batch_id_warnings(session, study_id, namespace, records, plan, sequences):
    """Warnings for IDs of a batch that differ only in letter case or spaces from IDs of the study (since 2026-12-04).

    IDs are never merged and these warnings never block: a look-alike specimen ID stays a separate specimen, and a
    representative ID links only to a sequence record with exactly that ID. Said in the preview (and, for a batch
    committed on the command line, in its message). Runs for every batch, also one without a register.
    """

    specimens = session.execute(select(Specimen.source_namespace, Specimen.external_id,
                                       Specimen.representative_sequence_id).where(Specimen.study_id == study_id)
                                .order_by(Specimen.source_namespace, Specimen.external_id)).all()
    study_records = set(session.scalars(select(SequenceRecord.record_id).where(
        SequenceRecord.study_id == study_id, SequenceRecord.kind == "individual_sequence")))
    batch_records = {item["id"] for item in sequences if item["kind"] == "individual_sequence"}
    renamed = {item["specimen"]: item["relabel_from"] for item in plan["changed"] if item.get("relabel_from")}
    stated = {record["values"]["representative_sequence_id"]: specimen for specimen, record in records.items()
              if record["values"].get("representative_sequence_id")}
    return (added_id_warnings(namespace, specimens, plan, renamed)
            + [not_linked_text(sequence, stated[sequence], found,
                               "in this batch" if found[0] in batch_records else "of this study",
                               " and stage the batch again")
               for sequence, found in near_misses(list(stated), study_records | batch_records)]
            + registered_representative_warnings(namespace, specimens, records, renamed, study_records, batch_records)
            + representative_lookalike_warnings(namespace, specimens, records, stated, renamed))


def added_id_warnings(namespace, specimens, plan, renamed):
    """A new specimen ID of the batch (or the new ID of a correction) that looks like a registered one of its source."""

    corrected = set(renamed.values())  # IDs this batch corrects away are no longer registered afterwards
    registered = [external for source, external, _ in specimens if source == namespace and external not in corrected]
    added = sorted([item["specimen"] for item in plan["new"]] + list(renamed))
    pairs = []
    for specimen_id in added:
        same = sorted(other for other in registered
                      if other != specimen_id and label_key(other) == label_key(specimen_id))
        if same:
            pairs.append(f"{specimen_id} (registered: {' / '.join(same)})")
    if not pairs:
        return []
    return [f"Specimen IDs of this batch that differ only in letter case or spaces from specimens of {namespace} "
            f"already in this study: {rows_text(pairs)}. They are counted as separate specimens and are never merged, "
            "also after a commit. If a pair is one specimen: before the batch is committed, write the ID as it is "
            "registered and stage the file again (or, if the registered ID is the mistyped one, stage the batch with "
            f"the Specimen ID correction “REGISTERED_ID {RELABEL_ARROW} NEW_ID”). If they are different specimens, "
            "nothing needs to change."]


def registered_representative_warnings(namespace, specimens, records, renamed, study_records, batch_records):
    """A sequence record of the batch that matches a registered representative ID only when letter case is ignored.

    Only representatives that this batch neither states again nor clears, and that no record has exactly (in the
    study or the batch), are compared, so the warning also reaches a batch of sequences without a register. A
    cleared representative is no longer linked after the batch, so advice about linking it would be wrong.
    """

    restated = {renamed.get(specimen, specimen) for specimen, record in records.items()
                if "representative_sequence_id" in record["values"]
                or "representative_sequence_id" in record["cleared"]}
    warnings = []
    for source, external, sequence in specimens:
        if (not sequence or (source == namespace and external in restated)
                or sequence in study_records or sequence in batch_records):
            continue
        found = sorted(record for record in batch_records if label_key(record) == label_key(sequence))
        if found:
            warnings.append(f"Sequence record {' / '.join(found)} of this batch matches the representative sequence ID "
                            f"{sequence} of specimen {external} ({source}) only when letter case is ignored. IDs are "
                            "matched exactly, so that specimen is NOT linked to this sequence. To link it, send a "
                            "register row for the specimen with Representative_Sequence_ID written exactly as the "
                            "record's ID, or import the sequence under the registered ID.")
    return warnings


def representative_lookalike_warnings(namespace, specimens, records, stated, renamed):
    """A representative ID the batch states that looks like the representative of another specimen of the study.

    Specimens whose representative this batch states or clears are left out: their registered representative is
    replaced, and a look-alike inside the file is named by the register check of the file. A specimen of the batch
    whose row leaves the representative blank keeps it, so it is compared.
    """

    replaced = {renamed.get(specimen, specimen) for specimen, record in records.items()
                if "representative_sequence_id" in record["values"]
                or "representative_sequence_id" in record["cleared"]}
    warnings = []
    for sequence, specimen in sorted(stated.items()):
        for source, external, other in specimens:
            if (other and other != sequence and label_key(other) == label_key(sequence)
                    and not (source == namespace and external in replaced)):
                warnings.append(f"Representative sequence ID {sequence} (specimen {specimen}) differs only in letter "
                                f"case from {other}, the representative sequence of specimen {external} ({source}) in "
                                "this study. They are read as different sequences and are never merged.")
    return warnings


def corrects_pooled(session, study_id, namespace, olds):
    """True when one of the corrected earlier IDs `olds` is a pooled specimen of this source system.

    Only such a correction is checked against the pooled files (pooled_id_conflicts), so only it needs the study's
    retained scientific files; a register-only correction of an individual specimen does not read them.
    """

    olds = [old for old in olds if old]
    return bool(olds) and session.scalar(select(func.count()).select_from(Specimen).where(
        Specimen.study_id == study_id, Specimen.source_namespace == namespace, Specimen.sample_kind == "pooled",
        Specimen.external_id.in_(olds))) > 0


def pooled_id_conflicts(session, study_id, namespace, after, corrections):
    """Conflicts for a correction OLD -> NEW of a pooled specimen while a pooled library would still name OLD.

    A pooled library links to its specimen by the Specimen_ID in the pooled file, so a correction is accepted
    only when the files and the register name the same ID afterwards. `after` is the study's scientific inputs
    as they would be after the batch (inputs.apply_plan: the earlier files' active units minus what this batch
    supersedes or withdraws, plus the batch's own files). A library counts when its file was imported by this
    source system, or by a source that has no pooled specimen OLD itself (resolve_pooled_links would link it
    here). The preview and the commit both call this, so they cannot disagree.
    """

    pooled = set(session.execute(select(Specimen.source_namespace, Specimen.external_id).where(
        Specimen.study_id == study_id, Specimen.sample_kind == "pooled")).all())
    earlier = {old: new for new, old in corrections.items() if (namespace, old) in pooled}
    named = {}  # {(earlier ID, file name): [libraries]}
    for holder in after["holders"] if earlier else []:
        source = holder["source"] or namespace  # this batch's own files carry no source yet
        index = holder["index"] or {}
        pairs = [(library, specimen_id) for library, specimen_id in (index.get("specimens") or {}).items()
                 if library in holder["active"]]
        if holder["active"]:  # a variant table kept whole: each of its libraries names each of its Specimen_IDs
            pairs += [(library, specimen_id) for specimen_id in index.get("file_specimens", [])
                      for library in index.get("ids", [])]
        for library, specimen_id in pairs:
            if specimen_id in earlier and (source == namespace or (source, specimen_id) not in pooled):
                named.setdefault((specimen_id, holder["name"]), []).append(library)
    return [f"Specimen ID correction {old} {RELABEL_ARROW} {earlier[old]}: pooled librar"
            + (f"y {libraries[0]} in {name} still names" if len(libraries) == 1 else
               f"ies {', '.join(sorted(libraries))} in {name} still name")
            + f" {old}. Send the corrected pooled file in this batch (as a correction or a replacement) or withdraw "
            "it, so that the pooled data and the register name the same ID."
            for (old, name), libraries in sorted(named.items())]


def preview_check(state, store):
    """The review of the inputs as they would be after the batch (a warning in the preview, never a refusal)."""

    try:
        return analysis_check(state, lambda holder: store.get(holder["storage_key"], holder["sha256"]))
    except Exception as error:  # noqa: BLE001 - the check is advice; the batch itself was already validated
        return {"ready": False, "more": 0,
                "problems": [f"The check of the combined inputs could not be run ({type(error).__name__}: {error})."]}


def committed_with_key(session, study_id, namespace, batch_key):
    return session.scalars(select(ImportBatch).where(
        ImportBatch.study_id == study_id, ImportBatch.source_namespace == namespace,
        ImportBatch.batch_key == batch_key, ImportBatch.status == "committed")).first()


def preview_summary(plan, problems, warnings, sequences, roles, files):
    return {"counts": {"new": len(plan["new"]), "changed": len(plan["changed"]), "unchanged": len(plan["unchanged"]),
                       "conflicts": len(plan["conflicts"]), "absent": plan["absent"], "sequences": len(sequences)},
            "new": plan["new"][:PREVIEW_LIMIT], "changed": plan["changed"][:PREVIEW_LIMIT],
            "unchanged": plan["unchanged"][:PREVIEW_LIMIT], "conflicts": plan["conflicts"], "problems": problems,
            "warnings": warnings, "sequences": sequences[:PREVIEW_LIMIT],
            "files": [{"name": Path(item[1]).name, "role": role} for item, role in zip(files, roles)]}


def batch_files(session, store, batch_id):
    """[(content, filename, role)] of a batch, each checked against its recorded checksum."""

    artifacts = session.scalars(select(Artifact).where(Artifact.batch_id == batch_id, Artifact.kind == "upload")
                                .order_by(Artifact.id)).all()
    return [(store.get(item.storage_key, item.sha256), item.filename, item.role) for item in artifacts]


def commit_batch(db, store, batch_id, user_id=None, fail_after=None):
    """Commit a staged batch in one transaction; returns (status, message).

    The batch is planned again against the study as it is now. A batch that is not waiting (already committed,
    rejected, discarded) returns the status "not-staged" and changes nothing, so a repeated request is harmless.
    `fail_after` is for tests: raise after that many specimens were written, to prove nothing partial commits.
    """

    seen = {"revision": None}  # the newest revision this attempt saw, to tell a real race from another refusal
    try:
        with db.session() as session:
            batch = session.get(ImportBatch, batch_id)
            if batch is None:
                return "missing", "This batch does not exist."
            # The study row lock serializes commits (SQLite also holds its write lock from BEGIN IMMEDIATE).
            session.execute(update(Study).where(Study.id == batch.study_id)
                            .values(lock_version=Study.lock_version + 1))
            session.refresh(batch)  # another request may have committed this very batch while we waited
            if batch.status != "staged":
                return "not-staged", f"This batch is not waiting to be committed (its status is {batch.status})."
            study = session.get(Study, batch.study_id)
            if study.archived_at is not None:
                return refuse(session, batch, "The study is archived; it no longer accepts imports.")
            earlier = committed_with_key(session, batch.study_id, batch.source_namespace, batch.batch_key)
            if earlier is not None:
                if earlier.content_hash == batch.content_hash:
                    batch.status, batch.message = "no-op", (f"Identical to batch {earlier.batch_key} committed "
                                                            f"{earlier.committed_at:%Y-%m-%d %H:%M}; nothing changed.")
                    return batch.status, batch.message
                return refuse(session, batch, f"Batch key {batch.batch_key} was already used for different content "
                                              f"from {batch.source_namespace}. Changed content is a correction: "
                                              "stage it under a new batch key.")
            current = session.scalar(select(func.max(DatasetRevision.number))
                                     .where(DatasetRevision.study_id == batch.study_id)) or 0
            seen["revision"] = current
            artifacts = session.scalars(select(Artifact).where(Artifact.batch_id == batch.id, Artifact.kind == "upload")
                                        .order_by(Artifact.id)).all()
            staged = (batch.summary or {}).get("scientific") or {}
            # Only a batch with scientific files or a replacement compares them with the study's retained files
            # (as at staging): a register-only batch is not held up by an unreadable earlier file it does not touch.
            # A correction of a pooled specimen's ID is checked against the pooled files, so it reads them too.
            scientific = (staged.get("replaces") or any(artifact.role in SCIENTIFIC_ROLES for artifact in artifacts)
                          or corrects_pooled(session, batch.study_id, batch.source_namespace,
                                             [old for old, _ in (batch.summary or {}).get("relabels") or []]))
            try:
                files = batch_files(session, store, batch.id)
                state = study_state(session, store, batch.study_id, current) if scientific else {
                    "revision": current, "holders": [], "declarations": []}
            except ArtifactMissing as error:
                batch.status, batch.message = "failed", f"A retained file could not be read back: {error}"
                return batch.status, batch.message
            register = [(content, name) for content, name, role in files if role == "register"]
            table = read_register(*register[0]) if register else None
            # The columns are read exactly as the preview read them: with the choices kept on the batch.
            choices = ((batch.summary or {}).get("mapping") or {}).get("choices") or {}
            columns = register_mapping(table, choices) if register else None
            if columns and columns["problems"]:
                return refuse(session, batch, "Not imported: " + shortened(columns["problems"]))
            records, problems, _, _ = ({}, [], [], []) if not register else register_records(
                table, batch.source_snapshot, batch.mode, columns["matches"])
            relabels = (batch.summary or {}).get("relabels") or []
            relabel_issues, corrections = relabel_problems(relabels, records, bool(register))
            problems += relabel_issues
            plan = plan_changes(session, batch.study_id, batch.source_namespace, records, batch.source_snapshot,
                                batch.mode, corrections)
            incoming = [{"ref": artifact.id, "role": artifact.role, "name": artifact.filename,
                         "sha256": artifact.sha256,
                         "index": artifact.units or unit_index(artifact.role, content, artifact.filename,
                                                               state_evidence(state))}
                        for artifact, (content, _, _) in zip(artifacts, files) if artifact.role in SCIENTIFIC_ROLES]
            # A batch staged before unit indexes were stored gets its index now, with the staging rules' check.
            unusable = [f"{entry['name']}: {entry['index']['problem']}." for entry in incoming
                        if entry["index"].get("problem")]
            if unusable:
                return refuse(session, batch, "Not imported: " + shortened(unusable))
            science = plan_inputs(state, incoming, stored(batch.scientific_mode, "add"), staged.get("replaces", ()),
                                  staged.get("reference_effect"), batch.source_snapshot,
                                  stored(batch.correction_note, ""), batch.source_namespace)
            problems += plan["problems"] + science["problems"]
            conflicts = plan["conflicts"] + science["conflicts"] + pooled_id_conflicts(
                session, batch.study_id, batch.source_namespace, apply_plan(state, science, incoming), corrections)
            if problems or conflicts:
                return refuse(session, batch, "Not imported: " + shortened(problems + conflicts))
            if not (plan["new"] or plan["changed"] or science["changes"]):
                if plan["confirmed"]:
                    confirm_snapshots(session, batch, plan["confirmed"])
                batch.status, batch.message = "no-op", "Every record matches the study already; nothing changed."
                return batch.status, batch.message
            if staged.get("fingerprint") and staged["fingerprint"] != science["fingerprint"]:
                # Another batch was committed in between and this one would now do something the user never saw.
                return refuse(session, batch, "The study changed after this preview (revision "
                                              f"{staged.get('based_on_revision')} → {current}). Stage the batch "
                                              "again to see its current effect.")
            number = current + 1
            revision = DatasetRevision(study_id=batch.study_id, number=number, batch_id=batch.id)
            session.add(revision)
            session.flush()
            # An explicit ID correction first: the same specimen row (same internal id) takes the new ID, so the
            # steps below find it under that ID. It is part of this one transaction like everything else.
            for item in plan["changed"]:
                if item.get("relabel_from"):
                    session.execute(update(Specimen).where(
                        Specimen.study_id == batch.study_id, Specimen.source_namespace == batch.source_namespace,
                        Specimen.external_id == item["relabel_from"]).values(external_id=item["specimen"]))
            # A specimen that gives up or changes its representative sequence releases it first, so a transfer
            # between two specimens of one batch never meets the one-sequence-one-specimen index half done.
            for item in plan["changed"]:
                if "representative_sequence_id" in item["changes"]:
                    session.execute(update(Specimen).where(
                        Specimen.study_id == batch.study_id, Specimen.source_namespace == batch.source_namespace,
                        Specimen.external_id == item["specimen"]).values(representative_sequence_id=None))
            written = 0
            for item in plan["new"]:
                specimen = Specimen(study_id=batch.study_id, source_namespace=batch.source_namespace,
                                    external_id=item["specimen"], source_snapshot=batch.source_snapshot,
                                    created_revision_id=revision.id, updated_revision_id=revision.id, **item["values"])
                session.add(specimen)
                session.flush()
                session.add(SpecimenVersion(specimen_id=specimen.id, revision_id=revision.id, batch_id=batch.id,
                                            values=item["values"], changed=sorted(k for k, v in item["values"].items() if v),
                                            cleared=item["cleared"]))
                written += 1
                if fail_after is not None and written >= fail_after:
                    raise RuntimeError("Simulated interruption during commit")
            for item in plan["changed"]:
                specimen = session.scalars(select(Specimen).where(
                    Specimen.study_id == batch.study_id, Specimen.source_namespace == batch.source_namespace,
                    Specimen.external_id == item["specimen"])).one()
                for field, value in item["values"].items():
                    setattr(specimen, field, value)
                specimen.source_snapshot = max(specimen.source_snapshot, batch.source_snapshot)
                specimen.updated_revision_id = revision.id
                session.add(SpecimenVersion(specimen_id=specimen.id, revision_id=revision.id, batch_id=batch.id,
                                            values=item["values"], changed=sorted(item["changes"]),
                                            cleared=item["cleared"]))
                written += 1
                if fail_after is not None and written >= fail_after:
                    raise RuntimeError("Simulated interruption during commit")
            confirm_snapshots(session, batch, plan["confirmed"])
            for decision in science["decisions"]:
                session.add(InputSupersession(
                    study_id=batch.study_id, revision_id=revision.id, batch_id=batch.id, role=decision["role"],
                    unit_kind=decision["unit_kind"], unit_key=decision["unit_key"], reason=decision["reason"],
                    superseded_artifact_id=decision["superseded_artifact_id"],
                    replacement_artifact_id=decision["replacement"]))
            new_sequences = new_sequence_records(session, batch, incoming)
            if register:
                confirm_mapping(session, batch, table, choices, user_id)
            batch.status, batch.committed_at, batch.revision_id = "committed", utc_now(), revision.id
            counts = science["counts"]
            batch.message = (f"Revision {number}: {len(plan['new'])} new and {len(plan['changed'])} changed "
                             f"specimen(s), {new_sequences} new sequence record(s)"
                             + (f", {len(incoming)} scientific file(s)" if incoming else "")
                             + (f"; {counts['changed']} corrected and {counts['withdrawn']} withdrawn scientific "
                                "record(s)" if counts["changed"] or counts["withdrawn"] else "") + "."
                             + relabel_message(corrections))
            return batch.status, batch.message
    except IntegrityError as error:
        return record_failure(db, batch_id, seen["revision"], error)
    except DBAPIError as error:  # for example a value the database cannot store; nothing was committed
        return record_failure(db, batch_id, None, error)


def relabel_message(corrections):
    """" 1 specimen ID corrected: OLD -> NEW (same specimen, history kept)." for a committed batch, or ""."""

    if not corrections:
        return ""
    pairs = relabel_text([old, new] for new, old in corrections.items())
    return (f" {len(corrections)} specimen ID{'' if len(corrections) == 1 else 's'} corrected: {pairs} (same "
            f"specimen{'' if len(corrections) == 1 else 's'}, history kept).")


def record_failure(db, batch_id, seen_revision, error):
    """A commit the database refused: nothing of it was committed; say truthfully why on the staged batch."""

    with db.session() as session:
        batch = session.get(ImportBatch, batch_id)
        current = session.scalar(select(func.max(DatasetRevision.number))
                                 .where(DatasetRevision.study_id == batch.study_id)) or 0
        if batch.status == "staged":
            raced = seen_revision is not None and current != seen_revision
            batch.status, batch.message = "failed", (
                "Another import to this study was committed at the same time; stage this batch again to compare it "
                "with the new state." if raced else
                "The database refused this batch and nothing was imported. This was not a concurrent import: a "
                "value broke a database rule that the preview did not catch ("
                + str(getattr(error, "orig", error))[:200] + "). Please report it with this message.")
        return batch.status, batch.message


def new_sequence_records(session, batch, incoming):
    """Record the sequence and library IDs this study sees for the first time; returns how many."""

    known = set(session.execute(select(SequenceRecord.kind, SequenceRecord.record_id)
                                .where(SequenceRecord.study_id == batch.study_id)).all())
    added = 0
    for entry in incoming:
        kind = {"fasta": "individual_sequence", "snv": "pooled_library"}.get(entry["role"])
        for record_id in (entry["index"].get("ids", []) if kind else []):
            if (kind, str(record_id)) not in known:
                known.add((kind, str(record_id)))
                session.add(SequenceRecord(study_id=batch.study_id, kind=kind, record_id=str(record_id),
                                           first_batch_id=batch.id))
                added += 1
    return added


def refuse(session, batch, message):
    batch.status, batch.message = "rejected", message
    return batch.status, batch.message


def confirm_snapshots(session, batch, specimen_ids):
    """Unchanged specimens confirmed by a newer snapshot: an older snapshot may then no longer change them."""

    if specimen_ids:
        session.execute(update(Specimen).where(
            Specimen.study_id == batch.study_id, Specimen.source_namespace == batch.source_namespace,
            Specimen.external_id.in_(specimen_ids), Specimen.source_snapshot < batch.source_snapshot)
            .values(source_snapshot=batch.source_snapshot))


def read_register(content, name):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"register{Path(name).suffix.lower() or '.csv'}"
        path.write_bytes(content)
        info = inspect_file(path, name)
        return read_raw_table(path, info)


def discard_batch(db, batch_id):
    with db.session() as session:
        batch = session.get(ImportBatch, batch_id)
        if batch is not None and batch.status == "staged":
            batch.status, batch.message = "discarded", "Discarded before commit; nothing was imported."


def restage_batch(db, store, batch_id, user_id, *, scientific_mode="add", note="", replaces=(), reference_effect=None,
                  channel=None, mapping=None, relabels=None):
    """"Stage these files again as ...": a new staged batch from the stored bytes of an earlier one.

    Nobody uploads twice to change a declaration or the register's column mapping. `mapping` ({field: column})
    are new column choices; without them the earlier batch's own choices are kept. `relabels` (specimen ID
    corrections) replace the earlier batch's; without them (None) those are kept. The earlier batch stays in
    the history as it was (a staged one is marked discarded). Returns the new batch id.
    """

    with db.session() as session:
        batch = session.get(ImportBatch, batch_id)
        if batch is None or batch.status == "committed":
            raise ImportRefused("A committed batch cannot be staged again; correct it with a new batch.")
        missing = (batch.summary or {}).get("not_stored")
        if missing:
            raise ImportRefused(not_stored_text(missing))
        files = batch_files(session, store, batch_id)
        values = (batch.study_id, user_id, batch.source_namespace, batch.batch_key, batch.mode, batch.source_snapshot)
        earlier = (batch.summary or {}).get("mapping") or {}
        if mapping is None and earlier.get("origin") == "choice":  # the user's own choices for these files
            mapping = earlier.get("choices")
        if relabels is None:
            relabels = (batch.summary or {}).get("relabels") or []
        if channel is None:  # a kept one-off analysis stays "(one-off)" in History after "Stage again"
            channel = "one-off" if batch.channel == "one-off" else "manual"
        if batch.status == "staged":
            batch.status, batch.message = "discarded", "Staged again with another declaration; nothing was imported."
    return stage_batch(db, store, *values, files, channel, scientific_mode=scientific_mode, note=note,
                       replaces=replaces, reference_effect=reference_effect, mapping=mapping, relabels=relabels)


def import_batch(db, store, study_id, user_id, namespace, batch_key, mode, snapshot, files, channel="cli", *,
                 scientific_mode="add", note="", replaces=(), reference_effect=None, mapping=None, relabels=()):
    """Stage and commit in one call (the command line and a study's file link). Returns (batch_id, status, message).

    A committed batch also gets its frozen overview report, as on the web page.
    """

    batch_id = stage_batch(db, store, study_id, user_id, namespace, batch_key, mode, snapshot, files, channel,
                           scientific_mode=scientific_mode, note=note, replaces=replaces,
                           reference_effect=reference_effect, mapping=mapping, relabels=relabels)
    with db.session() as session:
        batch = session.get(ImportBatch, batch_id)
        summary = batch.summary
        if batch.status != "staged":
            return batch_id, batch.status, batch.message + " " + shortened(
                summary.get("problems", []) + summary.get("conflicts", []))
    status, message = commit_batch(db, store, batch_id, user_id)
    if status == "committed":
        from studies.reports import freeze_overview_report  # reports reads the study state, which imports this module

        freeze_overview_report(db, store, study_id)
    # No preview was looked at on this channel, so a mapping that a choice or a proposal decided is said here, and so
    # are look-alike IDs (they stay separate specimens and sequences).
    looks_alike = summary.get("id_warnings") or []
    if status == "committed" and looks_alike:
        message += " Committed with look-alike IDs (they stay separate): " + shortened(looks_alike)
    return batch_id, status, message + mapping_note(summary.get("mapping"))


def empty_register_text(name, alone=True):
    """The problem of a register with headings and no rows; beside other files it also says the way out."""

    text = f"{name} has column headings but no rows, so it holds no specimen records to import."
    return text if alone else text + f" Stage the batch again without {name}, or with its rows."


def not_stored_text(missing):
    """Why a batch with uploads that could not be stored cannot be staged again, and what to do instead."""

    return (f"{', '.join(missing)} could not be read when this batch was staged, so it was not kept with the batch. "
            "Upload it again in a new batch, with the other files of this batch.")


def mapping_note(columns):
    """One sentence naming the register columns that were read under another header by a choice or a proposal."""

    if not columns or not columns.get("origin"):
        return ""
    renamed = [f"{item['field']} from “{item['column']}”" for item in columns["fields"]
               if item["column"] and item["column"] != item["field"]]
    how = ("the mapping last confirmed for this source system" if columns["origin"] == "proposal"
           else "the mapping given for this batch")
    return f" Register columns were read with {how}: " + ("; ".join(renamed) or "no column renamed") + "."
