"""The scientific inputs of one study revision, written as files for one detailed analysis, with their manifest.

Built on studies.inputs: the inputs of revision N are the active units of the files committed up to N. Each unit
is taken from the first file (in commit order) that holds it, so an unchanged record repeated in a later file is
used once and a corrected record is used in its corrected version only.

- sequences: one FASTA of the active records (original IDs and descriptions, commit order);
- individual metadata, pooled metadata, depth tables: the active rows (the files must share their columns);
- pooled variant tables: each original file; a table that lost some libraries to a correction is written
  without them (its original rows and columns); a file that can only be used whole is used whole or not at all;
- reference, annotation, variant profiles, masked sites: the one active file.

A file whose units are all used is passed on byte for byte under its own name. The files then go through the
same review and validation as an ordinary upload. The manifest lists, per committed file, how many units were
used and why the others were not; `inputs_digest` is one checksum over the used units, so the same inputs give
the same digest however they were packaged into files.
"""

import hashlib
import io
import json
import tempfile
from pathlib import Path

import pandas as pd
from Bio import SeqIO

from genomics.input_inspection import apply_declared_role, inspect_file, review_dataset, suggest_roles
from studies.inputs import (KEY_FIELD, LIST_LIMIT, ROLE_WORDS, SINGLE_ROLES, cell, display_key, read_table_bytes,
                            study_state, used_units, where)
from validate_inputs import normalize_accession

ROLE_ORDER = ["fasta", "metadata", "reference", "annotation", "snv", "pooled_metadata", "positions", "masked_sites",
              "signatures"]
MERGED = ("metadata", "pooled_metadata", "positions")
# Two sentences: the statement, then the next input needed (the study page shows the second one on its own).
NO_INPUTS_STATEMENT = ("This study has no sequences or pooled variant files yet, so there is nothing for the detailed "
                       "analysis to read. The overview above needs none.")
NO_INPUTS_NEXT_STEP = ("To enable the detailed analysis, import individual sequences (FASTA, optionally with their "
                       "metadata) or a pooled variant table (optionally with the reference genome) in a batch.")
NO_INPUTS = NO_INPUTS_STATEMENT + " " + NO_INPUTS_NEXT_STEP


def assemble(session, store, study_id, number):
    """Returns (files [(content, filename, role)], problems, manifest) for revision `number`."""

    state = study_state(session, store, study_id, number)
    return build_inputs(state, lambda holder: store.get(holder["storage_key"], holder["sha256"]))


def build_inputs(state, read):
    """Assemble from a state (studies.inputs.study_state, or the would-be state of a preview).

    `read(holder)` returns the bytes of a committed file; a file of the batch being previewed carries its own.
    """

    def content_of(holder):
        return holder["content"] if holder.get("content") is not None else read(holder)

    used, problems = used_units(state)
    # Per file, the unit keys it supplies: a unit is read from the first file (in commit order) that holds it.
    contributions = {holder["artifact_id"]: [key for key in holder["active"] if used[holder["role"]][key] is holder]
                     for holder in state["holders"]}
    files = []
    for role in ROLE_ORDER:
        parts = [(holder, contributions[holder["artifact_id"]]) for holder in state["holders"]
                 if holder["role"] == role and contributions[holder["artifact_id"]]]
        if not parts:
            continue
        whole = [len(keys) == len(holder["index"]["units"]) for holder, keys in parts]
        if role in SINGLE_ROLES:
            if len(parts) == 1:  # two different active files are already listed in `problems`
                files.append((content_of(parts[0][0]), parts[0][0]["name"], role))
        elif role == "snv":
            for (holder, keys), complete in zip(parts, whole):
                files.append((content_of(holder), holder["name"], role) if complete
                             else filtered_table(holder, keys, content_of(holder)) + (role,))
        elif len(parts) == 1 and whole[0]:
            files.append((content_of(parts[0][0]), parts[0][0]["name"], role))
        elif role == "fasta":
            files.append((combined_fasta(parts, content_of), "sequences_combined.fasta", role))
        else:
            combined, problem = combined_table(role, parts, content_of)
            if problem:
                problems.append(problem)
            else:
                files.append((combined, f"{role}_combined.csv", role))
    return files, problems, manifest_of(state, used, contributions)


def combined_fasta(parts, content_of):
    """One FASTA of the used records, each written with its original ID, description and sequence."""

    lines = []
    for holder, keys in parts:
        wanted = set(keys)
        text = content_of(holder).decode("utf-8-sig", errors="replace")
        for record in SeqIO.parse(io.StringIO(text), "fasta"):
            if normalize_accession(record.id) in wanted:
                lines += [f">{record.description}", str(record.seq)]
    return ("\n".join(lines) + "\n").encode("utf-8")


def row_keys(holder, table):
    """The unit key of every row of a keyed table (the same rule as studies.inputs wrote into its index)."""

    index = holder["index"]
    keys = table[index["key_column"]].map(cell)
    if holder["role"] == "metadata":
        return keys.map(normalize_accession)
    if holder["role"] == "positions":
        return keys + "|" + table[index["reference_column"]].map(cell)
    return keys


def used_rows(holder, keys, content):
    table = read_table_bytes(content, holder["name"])
    return table[row_keys(holder, table).isin(set(keys))]


def filtered_table(holder, keys, content):
    """(bytes, name) of a variant table without its superseded libraries: original rows, columns and name."""

    tabbed = Path(holder["name"]).suffix.lower() in {".tsv", ".txt"}
    name = holder["name"] if tabbed or holder["name"].lower().endswith(".csv") else Path(holder["name"]).stem + ".csv"
    return used_rows(holder, keys, content).to_csv(index=False, sep="\t" if tabbed else ",").encode("utf-8"), name


def combined_table(role, parts, content_of):
    """(CSV bytes, None) of the used rows of several files, or (None, why they cannot be combined)."""

    label = ROLE_WORDS[role].split(" row")[0].split(" (")[0]
    whole_only = [holder for holder, _ in parts if holder["index"]["kind"] == "file"]
    if whole_only:
        return None, (f"The {label} file {where(whole_only[0])} has no ID column that is recognized without a choice, "
                      "so its rows cannot be combined with other files. Replace that earlier file (a replacement "
                      "batch with it selected).")
    columns = {tuple(holder["index"].get("columns", [])) for holder, _ in parts}
    key_columns = {holder["index"]["key_column"] for holder, _ in parts}
    if len(columns) > 1 or len(key_columns) > 1:
        return None, (f"The {label} files " + ", ".join(where(holder) for holder, _ in parts) + " have different "
                      "columns, so their rows cannot be combined. Use the same columns in every batch, or replace "
                      "the earlier file (a replacement batch with it selected).")
    tables = [used_rows(holder, keys, content_of(holder)) for holder, keys in parts]
    ordered = [tables[0]] + [table[tables[0].columns] for table in tables[1:]]
    return pd.concat(ordered, ignore_index=True).drop_duplicates().to_csv(index=False).encode("utf-8"), None


def manifest_of(state, used, contributions):
    """Which files and units a revision's analysis reads, and why the others are not read."""

    entries, units = [], []
    for holder in state["holders"]:
        keys = contributions.get(holder["artifact_id"], [])
        units += [[holder["role"], key, holder["active"][key]] for key in keys]
        excluded = [{"unit": display_key(holder, key), "reason": decision["reason"], "batch": decision["batch"],
                     "revision": decision["revision"]} for key, decision in holder["excluded"].items()]
        for key in holder["active"]:
            first = used[holder["role"]][key]
            if first is not holder:
                same = first["active"][key] == holder["active"][key]
                excluded.append({"unit": display_key(holder, key), "batch": first["batch_key"],
                                 "revision": first["revision"],
                                 "reason": (f"the same content is read from {first['name']}" if same else
                                            f"conflicts with {first['name']} (not resolved)")})
        entries.append({"artifact_id": holder["artifact_id"], "role": holder["role"], "name": holder["name"],
                        "sha256": holder["sha256"], "batch_key": holder["batch_key"], "source": holder["source"],
                        "revision": holder["revision"], "units": len(holder["index"]["units"]), "used": len(keys),
                        "unit_kind": holder["index"]["kind"], "key_column": holder["index"].get("key_column"),
                        "key_source": holder["index"].get("key_source"),
                        "excluded": excluded[:LIST_LIMIT], "excluded_count": len(excluded)})
    # Which pooled specimen each library says it belongs to (from the files in use; the variant table's own value
    # wins over the metadata row's, as in the analysis). Resolved against the register by the overview, per revision.
    links = {}
    for role in ("pooled_metadata", "snv"):
        for key, holder in used.get(role, {}).items():
            specimen = (holder["index"].get("specimens") or {}).get(key)
            if specimen:
                links[key] = {"specimen": specimen, "source": holder["source"]}
    reference = next((holder["index"].get("reference") for holder in used.get("reference", {}).values()), None)
    reference = {"id": reference["id"], "checksum": reference["checksum"]} if reference else None
    payload = json.dumps([sorted(units), reference["id"] if reference else None], separators=(",", ":"))
    return {"revision": state["revision"], "inputs_digest": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
            "reference": reference, "units_used": len(units), "files": entries,
            "key_columns": {role: next(iter(found.values()))["index"].get("key_column")
                            for role, found in used.items() if role in KEY_FIELD and found},
            "library_specimens": links, "reference_declarations": state.get("declarations", [])}


def key_choices(files, manifest):
    """{file position: {field: column}}: the ID column settled at import, for the review of the assembled files."""

    columns = manifest.get("key_columns", {})
    return {position: {KEY_FIELD[role]: columns[role]} for position, (_, _, role) in enumerate(files)
            if columns.get(role)}


def review_files(files, choices=None):
    """The application's review (no alignment, no analysis) of [(content, filename, role)].

    Used when a batch is staged: once on the batch's own files (what a study could never read is rejected) and
    once on the inputs as they would be after the batch (what the detailed analysis would refuse is shown).
    """

    with tempfile.TemporaryDirectory() as folder:
        staged, inspections = {}, []
        for position, (content, name, _) in enumerate(files):
            staged[position] = Path(folder) / f"file_{position}{Path(name).suffix.lower() or '.txt'}"
            staged[position].write_bytes(content)
            inspections.append(inspect_file(staged[position], name))
        suggest_roles(inspections)
        for info, (_, _, role) in zip(inspections, files):
            if role:
                apply_declared_role(info, role)
        return review_dataset(staged, inspections, {}, choices or {}, {})


def analysis_check(state, read):
    """What the detailed analysis would say about these inputs: {"ready", "problems", "more"} or None (no inputs)."""

    files, problems, manifest = build_inputs(state, read)
    if not files and not problems:
        return None
    if not problems:
        review = review_files(files, key_choices(files, manifest))
        problems = [] if review["ready"] else list(review["problems"])
    return {"ready": not problems, "problems": problems[:20], "more": max(len(problems) - 20, 0)}
