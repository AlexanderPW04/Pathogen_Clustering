"""Cumulative scientific inputs of a study revision, for one detailed analysis with the existing pipeline.

Every committed batch up to the revision contributes its scientific files (identical files count once):

- sequences (FASTA) and pooled variant tables: all files are used (the pipeline already combines several);
- reference genome, annotation, variant profiles, masked sites: one per study; a different file in a later
  batch is a conflict, never a silent replacement;
- individual metadata, pooled metadata, per-position tables: rows are combined (same columns required); exact
  repeats count once, and two different rows for one identifier are a conflict.

The combined files then go through the same review and validation as an upload.
"""

import hashlib
import io
from pathlib import Path

import pandas as pd
from sqlalchemy import select

from studies.models import Artifact, DatasetRevision, ImportBatch

MULTI = {"fasta", "snv"}
SINGLE = {"reference", "annotation", "signatures", "masked_sites"}
MERGED = {"metadata": "Accession", "pooled_metadata": "Sample_ID", "positions": None}


def committed_inputs(session, study_id, number):
    """[(artifact, revision number)] of the scientific files committed up to revision `number`."""

    return session.execute(
        select(Artifact, DatasetRevision.number)
        .join(ImportBatch, Artifact.batch_id == ImportBatch.id)
        .join(DatasetRevision, DatasetRevision.batch_id == ImportBatch.id)
        .where(Artifact.study_id == study_id, Artifact.kind == "upload", ImportBatch.status == "committed",
               DatasetRevision.number <= number, Artifact.role.isnot(None), Artifact.role != "register")
        .order_by(DatasetRevision.number, Artifact.id)).all()


def read_text_table(content, name):
    suffix = Path(name).suffix.lower()
    if suffix == ".xlsx":
        return pd.read_excel(io.BytesIO(content), dtype=str, keep_default_na=False)
    return pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False, sep="\t" if suffix in {".tsv", ".txt"}
                       else ",")


def assemble(session, store, study_id, number):
    """Returns (files [(content, filename, role)], problems)."""

    by_role, problems = {}, []
    for artifact, revision in committed_inputs(session, study_id, number):
        content = store.get(artifact.storage_key, artifact.sha256)
        entries = by_role.setdefault(artifact.role, {})
        entries.setdefault(artifact.sha256, (content, artifact.filename, revision))
    files = []
    for role, entries in by_role.items():
        items = list(entries.values())
        if role in MULTI or len(items) == 1:
            files += [(content, name, role) for content, name, _ in items]
        elif role in SINGLE:
            problems.append(f"Different {role.replace('_', ' ')} files were imported in revisions "
                            + ", ".join(str(revision) for _, _, revision in items)
                            + "; a study uses one. Import the intended file again in a new batch only if it is the same.")
        else:
            merged, problem = merge_tables(role, items)
            if problem:
                problems.append(problem)
            else:
                files.append((merged, f"{role}_combined.csv", role))
    return files, problems


def merge_tables(role, items):
    tables = [read_text_table(content, name) for content, name, _ in items]
    columns = [sorted(table.columns) for table in tables]
    if any(names != columns[0] for names in columns[1:]):
        return None, (f"The {role.replace('_', ' ')} files of different batches have different columns; use the same "
                      "columns in every batch so their rows can be combined.")
    combined = pd.concat([table[tables[0].columns] for table in tables], ignore_index=True).drop_duplicates()
    key = next((column for column in combined.columns if MERGED[role] and column.casefold() == MERGED[role].casefold()),
               None)
    if key is not None:
        repeated = combined[combined.duplicated(key, keep=False)][key].unique().tolist()
        if repeated:
            return None, (f"The {role.replace('_', ' ')} rows for {', '.join(map(str, repeated[:5]))} differ between "
                          "batches; correct them so each identifier has one row.")
    return combined.to_csv(index=False).encode("utf-8"), None


def inputs_digest(files):
    return hashlib.sha256(b"".join(sorted(hashlib.sha256(content).digest() for content, _, _ in files))).hexdigest()
