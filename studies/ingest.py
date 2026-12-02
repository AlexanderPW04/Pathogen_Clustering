"""Reusable batch import for persistent studies: stage -> preview -> commit.

The same functions serve the manual upload form, the command line (manage_studies.py import-batch), and a
future laboratory or pipeline connector: each supplies a study, a source namespace, a batch key, a source
snapshot date, an import mode, a register file, and optional scientific files.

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
  with different content is refused.
- A commit is one database transaction holding the study's lock: a failed or interrupted commit leaves the
  previous committed study unchanged, and two commits to one study never interleave. Uploaded files are
  written to the durable artifact store (and checked) before the batch is marked committed.
"""

import hashlib
import json
import re
import tempfile
from pathlib import Path

import pandas as pd
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from genomics.file_formats import EXCEL_KIND, TABLE_KIND
from genomics.input_inspection import apply_declared_role, inspect_file, read_raw_table, suggest_roles
from genomics.surveillance_register import COLUMNS, SQUASHED, parse_register, squash, text
from studies.models import (Artifact, DatasetRevision, ImportBatch, SequenceRecord, Specimen, SpecimenVersion,
                            Study, utc_now)
from studies.storage import ArtifactMissing, sha256

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLEAR = "clear"
# Register column -> specimen field.
FIELDS = {"Sample_Kind": "sample_kind", "Representative_Sequence_ID": "representative_sequence_id",
          "Collection_Date": "collection_date", "Received_Date": "received_date", "Location_Name": "location_name",
          "Sequenced": "sequenced", "Genome_QC_Status": "qc_status", "Genome_QC_Rule": "qc_rule",
          "Genotype": "genotype", "Typing_Scheme": "typing_scheme", "Typing_Version": "typing_version"}
LABELS = {field: column.replace("_", " ") for column, field in FIELDS.items()}
STATUS_FIELDS = {"sequenced", "qc_status"}  # cleared to "unknown", never to blank
DEFAULTS = {field: None for field in FIELDS.values()} | {"sequenced": "unknown", "qc_status": "unknown"}
SCIENTIFIC_ROLES = {"fasta", "metadata", "reference", "annotation", "snv", "pooled_metadata", "positions",
                    "masked_sites", "signatures"}
PREVIEW_LIMIT = 300  # rows listed per category on the preview page (counts are always complete)


class ImportRefused(Exception):
    pass


# ---------------------------------------------------------------------------------------------
# Reading the files of a batch
# ---------------------------------------------------------------------------------------------

def inspect_uploads(files):
    """[(content, filename[, declared role])] -> inspections with roles (the app's own file recognition).

    A declared role (for example "reference" from the form's reference field) is kept when the content fits it,
    exactly as on the normal upload page.
    """

    inspections = []
    with tempfile.TemporaryDirectory() as folder:
        for index, item in enumerate(files):
            content, name = item[0], item[1]
            path = Path(folder) / f"file_{index}{Path(name).suffix.lower() or '.txt'}"
            path.write_bytes(content)
            info = inspect_file(path, name)
            declared = item[2] if len(item) > 2 else None
            if info.get("candidates") != ["register"] and is_update_register(info, declared):
                # An update batch may list only the columns that change; Specimen_ID with Sample_Kind is enough
                # here (pooled metadata never has Sample_Kind, so it is still never taken for a register).
                info.update(candidates=["register"], problems=[], format="Surveillance sample register")
            info["_table"] = read_raw_table(path, info) if info.get("candidates") == ["register"] else None
            inspections.append(info)
    suggest_roles(inspections)
    for info, item in zip(inspections, files):
        if len(item) > 2 and item[2] and item[2] != "register":
            apply_declared_role(info, item[2])
    return inspections


def is_update_register(info, declared=None):
    """A table keyed by Specimen_ID and Sample_Kind is a register update inside a study batch."""

    names = {squash(column) for column in info.get("columns", [])}
    return info.get("kind") in {TABLE_KIND, EXCEL_KIND} and {squash("Specimen_ID"), squash("Sample_Kind")} <= names


def sequence_ids(inspections, roles):
    """Individual sequence record IDs and pooled library IDs in a batch's files (each once)."""

    found = {}
    for info, role in zip(inspections, roles):
        kind = {"fasta": "individual_sequence", "snv": "pooled_library"}.get(role)
        for record_id in (info.get("ids", []) if kind else []):
            found.setdefault((kind, str(record_id)), {"kind": kind, "id": str(record_id)})
    return list(found.values())


def register_records(table, snapshot, mode):
    """Parse a register for a study batch.

    Returns (records {Specimen_ID: {"values": {field: value}, "cleared": [fields], "row": n}}, problems, warnings).
    Only cells that hold a value (or CLEAR) are applied; blank cells keep the established value.
    """

    problems = []
    raw = table.copy()
    raw.columns = [str(column).strip() for column in raw.columns]
    clears, supplied = {}, {}
    for column in raw.columns:
        canonical = SQUASHED.get(squash(column))
        if canonical is None:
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
    parsed = parse_register(raw, cross_field_checks=False)
    problems += parsed["problems"]
    if parsed["table"] is None:
        return {}, problems, parsed["warnings"]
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
    return records, problems, parsed["warnings"] + parsed["notes"]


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


def plan_changes(session, study_id, namespace, records, snapshot, mode):
    """Compare incoming records with the current state; returns the preview (nothing is written)."""

    existing = {specimen.external_id: specimen for specimen in session.scalars(
        select(Specimen).where(Specimen.study_id == study_id, Specimen.source_namespace == namespace))}
    plan = {"new": [], "changed": [], "unchanged": [], "confirmed": [], "conflicts": [], "problems": [],
            "absent": 0}
    resulting = {}
    for specimen_id, record in records.items():
        current = existing.get(specimen_id)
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
                    f"({current.source_snapshot}); it would change " + ", ".join(LABELS[f] for f in changes) + ".")
                continue
            else:
                plan["changed"].append({"specimen": specimen_id, "changes": changes, "values": values,
                                        "cleared": record["cleared"]})
        resulting[specimen_id] = values
    for specimen_id, values in resulting.items():
        if values["qc_status"] in ("pass", "fail") and values["sequenced"] != "yes":
            plan["problems"].append(f"{specimen_id}: a genome-QC {values['qc_status']} needs Sequenced = yes.")
        if values["genotype"] and not values["typing_scheme"]:
            plan["problems"].append(f"{specimen_id}: a Genotype needs its Typing_Scheme.")
    # One representative genome per specimen across the whole study (all namespaces).
    others = {specimen.representative_sequence_id: (specimen.source_namespace, specimen.external_id)
              for specimen in session.scalars(select(Specimen).where(Specimen.study_id == study_id,
                                                                    Specimen.representative_sequence_id.isnot(None)))}
    for specimen_id, values in resulting.items():
        sequence = values["representative_sequence_id"]
        owner = others.get(sequence)
        if sequence and owner and owner != (namespace, specimen_id) and owner[1] not in resulting:
            plan["conflicts"].append(f"{specimen_id}: representative sequence {sequence} already represents "
                                     f"specimen {owner[1]} ({owner[0]}).")
    if mode == "snapshot":
        plan["absent"] = len(set(existing) - set(records))
    return plan


def batch_hash(namespace, mode, snapshot, file_hashes):
    payload = json.dumps([namespace, mode, snapshot, sorted(file_hashes)], separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


# ---------------------------------------------------------------------------------------------
# Stage, commit, discard
# ---------------------------------------------------------------------------------------------

def stage_batch(db, store, study_id, user_id, namespace, batch_key, mode, snapshot, files, channel="manual"):
    """Store the uploaded files durably, validate them, and save a staged batch with its preview.

    `files` is [(content, filename)]; exactly one may be a surveillance sample register. Returns the batch id.
    """

    namespace, batch_key = namespace.strip(), batch_key.strip()
    problems = []
    if not namespace or not batch_key:
        problems.append("A source system and a batch key are required.")
    if mode not in ("delta", "snapshot"):
        problems.append("Choose the import mode: update (delta) or full snapshot.")
    if not ISO_DATE.match(snapshot or ""):
        problems.append("The source snapshot date must be YYYY-MM-DD (when the source assessed these statuses).")
    if not files:
        problems.append("Add a surveillance sample register or scientific files to import.")
    inspections = inspect_uploads(files)
    registers = [info for info in inspections if info.get("candidates") == ["register"]]
    if len(registers) > 1:
        problems.append("A batch holds one surveillance sample register.")
    warnings, records = [], {}
    if registers and not problems:
        records, register_problems, warnings = register_records(registers[0]["_table"], snapshot, mode)
        problems += register_problems
    roles = []
    for info in inspections:
        role = info.get("suggested_role")
        if info.get("candidates") == ["register"]:
            role = "register"
        elif info["refused"] or role not in SCIENTIFIC_ROLES:
            problems.append(f"{info['name']}: not recognized as a supported input ("
                            + ("; ".join(info["problems"]) or info.get("role_evidence", "unknown type")) + ").")
            role = None
        roles.append(role)
    keys = [store.put(item[0]) for item in files]
    with db.session() as session:
        plan = (plan_changes(session, study_id, namespace, records, snapshot, mode) if records and not problems
                else {"new": [], "changed": [], "unchanged": [], "confirmed": [], "conflicts": [], "problems": [],
                      "absent": 0})
        problems += plan.pop("problems")
        batch = ImportBatch(study_id=study_id, source_namespace=namespace, batch_key=batch_key, mode=mode,
                            source_snapshot=snapshot or "", channel=channel, status="staged", created_by_id=user_id,
                            content_hash=batch_hash(namespace, mode, snapshot, [digest for _, digest, _ in keys]))
        session.add(batch)
        session.flush()
        for (content, name, *_), (key, digest, size), role, info in zip(files, keys, roles, inspections):
            session.add(Artifact(study_id=study_id, kind="upload", role=role, filename=Path(name).name,
                                 media_type="text/plain", sha256=digest, size=size, storage_key=key,
                                 batch_id=batch.id))
        sequences = sequence_ids(inspections, roles)
        batch.summary = preview_summary(plan, problems, warnings, sequences, roles, files)
        if problems or plan["conflicts"]:
            batch.status = "rejected"
            batch.message = "Not imported: fix the problems listed and stage the batch again."
        return batch.id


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

    `fail_after` is for tests: raise after that many specimens were written, to prove nothing partial commits.
    """

    try:
        with db.session() as session:
            batch = session.get(ImportBatch, batch_id)
            if batch is None or batch.status != "staged":
                return (batch.status if batch else "missing"), "This batch is not waiting to be committed."
            # The study row lock serializes commits (SQLite also holds its write lock from BEGIN IMMEDIATE).
            session.execute(update(Study).where(Study.id == batch.study_id)
                            .values(lock_version=Study.lock_version + 1))
            study = session.get(Study, batch.study_id)
            if study.archived_at is not None:
                return refuse(session, batch, "The study is archived; it no longer accepts imports.")
            earlier = session.scalars(select(ImportBatch).where(
                ImportBatch.study_id == batch.study_id, ImportBatch.source_namespace == batch.source_namespace,
                ImportBatch.batch_key == batch.batch_key, ImportBatch.status == "committed")).first()
            if earlier is not None:
                if earlier.content_hash == batch.content_hash:
                    batch.status, batch.message = "no-op", (f"Identical to batch {earlier.batch_key} committed "
                                                            f"{earlier.committed_at:%Y-%m-%d %H:%M}; nothing changed.")
                    return batch.status, batch.message
                return refuse(session, batch, f"Batch key {batch.batch_key} was already used for different content "
                                              f"from {batch.source_namespace}; use a new batch key.")
            try:
                files = batch_files(session, store, batch.id)
            except ArtifactMissing as error:
                batch.status, batch.message = "failed", f"A retained file could not be read back: {error}"
                return batch.status, batch.message
            register = [content for content, _, role in files if role == "register"]
            records, problems, _ = ({}, [], []) if not register else register_records(
                read_register(register[0], [name for _, name, role in files if role == "register"][0]),
                batch.source_snapshot, batch.mode)
            plan = plan_changes(session, batch.study_id, batch.source_namespace, records, batch.source_snapshot,
                                batch.mode)
            problems += plan["problems"]
            if problems or plan["conflicts"]:
                return refuse(session, batch, "Not imported: " + "; ".join((problems + plan["conflicts"])[:5]))
            known = set(session.execute(select(SequenceRecord.kind, SequenceRecord.record_id)
                                        .where(SequenceRecord.study_id == batch.study_id)).all())
            scientific_files = [(content, name, role) for content, name, role in files if role and role != "register"]
            new_sequences = [item for item in sequence_ids(inspect_uploads(scientific_files),
                                                           [role for _, _, role in scientific_files])
                             if (item["kind"], item["id"]) not in known]
            scientific = [role for _, _, role in files if role and role != "register"]
            if not (plan["new"] or plan["changed"] or new_sequences or new_scientific_files(session, batch, files)):
                if plan["confirmed"]:
                    confirm_snapshots(session, batch, plan["confirmed"])
                batch.status, batch.message = "no-op", "Every record matches the study already; nothing changed."
                return batch.status, batch.message
            number = (session.scalar(select(func.max(DatasetRevision.number))
                                     .where(DatasetRevision.study_id == batch.study_id)) or 0) + 1
            revision = DatasetRevision(study_id=batch.study_id, number=number, batch_id=batch.id)
            session.add(revision)
            session.flush()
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
            for item in new_sequences:
                session.add(SequenceRecord(study_id=batch.study_id, kind=item["kind"], record_id=item["id"],
                                           first_batch_id=batch.id))
            batch.status, batch.committed_at, batch.revision_id = "committed", utc_now(), revision.id
            batch.message = (f"Revision {number}: {len(plan['new'])} new and {len(plan['changed'])} changed "
                             f"specimen(s), {len(new_sequences)} new sequence record(s)"
                             + (f", {len(scientific)} scientific file(s)" if scientific else "") + ".")
            return batch.status, batch.message
    except IntegrityError:
        # A concurrent commit won the race (same batch key, same specimen, or the same revision number). Nothing
        # of this attempt was committed; record the outcome on the staged batch.
        with db.session() as session:
            batch = session.get(ImportBatch, batch_id)
            if batch.status == "staged":
                batch.status, batch.message = "failed", ("Another import to this study was committed at the same time; "
                                                         "stage this batch again to compare it with the new state.")
            return batch.status, batch.message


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


def new_scientific_files(session, batch, files):
    """True when the batch brings a scientific file whose bytes no committed batch of the study has."""

    digests = {sha256(content) for content, _, role in files if role and role != "register"}
    if not digests:
        return False
    committed = set(session.scalars(select(Artifact.sha256).join(ImportBatch, Artifact.batch_id == ImportBatch.id)
                                    .where(Artifact.study_id == batch.study_id, ImportBatch.status == "committed",
                                           Artifact.kind == "upload")))
    return bool(digests - committed)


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


def import_batch(db, store, study_id, user_id, namespace, batch_key, mode, snapshot, files, channel="cli"):
    """Stage and commit in one call (command line and future connectors). Returns (batch_id, status, message)."""

    batch_id = stage_batch(db, store, study_id, user_id, namespace, batch_key, mode, snapshot, files, channel)
    with db.session() as session:
        batch = session.get(ImportBatch, batch_id)
        if batch.status != "staged":
            summary = batch.summary
            return batch_id, batch.status, batch.message + " " + "; ".join(
                (summary.get("problems", []) + summary.get("conflicts", []))[:5])
    status, message = commit_batch(db, store, batch_id, user_id)
    return batch_id, status, message
