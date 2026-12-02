"""A study's specimens at any revision, and the surveillance overview built from them.

The state at revision N is each specimen's newest version whose revision number is at most N. Historical
revisions therefore keep their original values after later corrections. The overview is built with the same
function as the one-off results page (genomics.surveillance_overview.build_overview), so the two cannot differ.
"""

import pandas as pd
from sqlalchemy import func, select

from genomics.surveillance_overview import build_overview
from studies.ingest import FIELDS, ISO_DATE
from studies.models import AnalysisRun, DatasetRevision, ImportBatch, Specimen, SpecimenVersion

COLUMN_OF = {field: column for column, field in FIELDS.items()}
STUDY_SOURCE = "Retained study data"
SYNTHETIC_STUDY = "Synthetic example study (simulated data)"


def latest_revision(session, study_id):
    return session.scalars(select(DatasetRevision).where(DatasetRevision.study_id == study_id)
                           .order_by(DatasetRevision.number.desc())).first()


def revision_by_number(session, study_id, number):
    return session.scalars(select(DatasetRevision).where(DatasetRevision.study_id == study_id,
                                                         DatasetRevision.number == number)).first()


def specimens_at(session, study_id, number):
    """[(namespace, Specimen_ID, values)] at revision `number` (each specimen's newest version up to it)."""

    newest = (select(SpecimenVersion.specimen_id, func.max(DatasetRevision.number).label("number"))
              .join(DatasetRevision, SpecimenVersion.revision_id == DatasetRevision.id)
              .where(DatasetRevision.study_id == study_id, DatasetRevision.number <= number)
              .group_by(SpecimenVersion.specimen_id).subquery())
    rows = session.execute(
        select(Specimen.source_namespace, Specimen.external_id, SpecimenVersion.values)
        .join(SpecimenVersion, SpecimenVersion.specimen_id == Specimen.id)
        .join(DatasetRevision, SpecimenVersion.revision_id == DatasetRevision.id)
        .join(newest, (newest.c.specimen_id == SpecimenVersion.specimen_id) & (newest.c.number == DatasetRevision.number))
        .order_by(Specimen.source_namespace, Specimen.external_id)).all()
    return [(namespace, specimen_id, values) for namespace, specimen_id, values in rows]


def register_at(session, study_id, number):
    """The study state in the parsed-register shape that build_overview reads."""

    rows = []
    for namespace, specimen_id, values in specimens_at(session, study_id, number):
        row = {"Specimen_ID": specimen_id, "Source_Namespace": namespace}
        for field, column in COLUMN_OF.items():
            value = values.get(field)
            row[column] = "" if value is None else str(value)
        rows.append(row)
    columns = ["Specimen_ID", "Source_Namespace"] + list(FIELDS)
    table = pd.DataFrame(rows, columns=columns)
    for column in ["Collection_Date", "Received_Date"]:
        dates = table[column].where(table[column].str.match(ISO_DATE.pattern))
        table[column + "_Value"] = pd.to_datetime(dates, format="%Y-%m-%d", errors="coerce")
    table["Snapshot_Date"] = ""
    return {"table": table, "problems": [], "warnings": [], "notes": [], "columns_used": list(FIELDS), "snapshot": None}


def revision_snapshot(session, study_id, number):
    """The newest source snapshot date among the batches up to revision `number`."""

    return session.scalar(select(func.max(ImportBatch.source_snapshot))
                          .join(DatasetRevision, DatasetRevision.batch_id == ImportBatch.id)
                          .where(DatasetRevision.study_id == study_id, DatasetRevision.number <= number))


def latest_successful_run(session, study_id, up_to=None):
    query = (select(AnalysisRun).join(DatasetRevision, AnalysisRun.revision_id == DatasetRevision.id)
             .where(AnalysisRun.study_id == study_id, AnalysisRun.status == "succeeded"))
    if up_to is not None:
        query = query.where(DatasetRevision.number <= up_to)
    return session.scalars(query.order_by(DatasetRevision.number.desc(), AnalysisRun.id.desc())).first()


def analyzed_ids_of(run):
    if run is None or not run.analyzed:
        return {"sequences": set(), "pooled_specimens": set(), "pooled_libraries": set(),
                "pooled_specimen_column": False}
    return {"sequences": set(run.analyzed.get("sequences", [])),
            "pooled_specimens": set(run.analyzed.get("pooled_specimens", [])),
            "pooled_libraries": set(run.analyzed.get("pooled_libraries", [])),
            "pooled_specimen_column": bool(run.analyzed.get("pooled_specimen_column"))}


def study_overview(session, study, number, run=None):
    """The overview of a study at revision `number`, linked to the IDs of `run` (the detailed analysis)."""

    revision = revision_by_number(session, study.id, number)
    register = register_at(session, study.id, number)
    register["snapshot"] = revision_snapshot(session, study.id, number)
    ids = analyzed_ids_of(run)
    if run is not None:
        ids["label"] = f"the detailed analysis of revision {run_revision_number(session, run)}"
    overview = build_overview({"individual": None, "pooled": None}, register,
                              SYNTHETIC_STUDY if study.synthetic else STUDY_SOURCE,
                              analysis_time=f"{run.finished_at:%Y-%m-%d %H:%M} UTC" if run and run.finished_at
                              else "Not yet run", ids=ids, linked=run is not None)
    batch = revision and revision.batch_id
    overview["scope"] = (f"Study “{study.name}”: cumulative data through revision {number}"
                         + f" ({len(register['table']):,} specimen(s))"
                         + ("; detailed sections use the analysis of revision "
                            f"{run_revision_number(session, run)}" if run else "; no detailed analysis yet"))
    overview["revision"] = number
    overview["batch_id"] = batch
    return overview


def run_revision_number(session, run):
    return session.scalar(select(DatasetRevision.number).where(DatasetRevision.id == run.revision_id)) if run else None


def freshness(session, study_id, current_number):
    """Which revision the overview and the detailed analysis describe, and the newest run's outcome."""

    succeeded = latest_successful_run(session, study_id)
    newest = session.scalars(select(AnalysisRun).where(AnalysisRun.study_id == study_id)
                             .order_by(AnalysisRun.id.desc())).first()
    analysed = run_revision_number(session, succeeded)
    text = f"Overview includes revision {current_number}" if current_number else "No data imported yet"
    if succeeded is None:
        text += "; no detailed analysis has completed yet."
    elif analysed == current_number:
        text += f"; detailed analysis is up to date (revision {analysed})."
    else:
        text += f"; detailed analysis last completed for revision {analysed}."
    failed = newest if newest is not None and newest.status == "failed" else None
    if failed is not None:
        text += (f" The latest detailed analysis (revision {run_revision_number(session, failed)}) failed: "
                 f"{failed.error[:200]}")
    return {"text": text, "analysis_revision": analysed, "current": current_number,
            "stale": succeeded is not None and analysed != current_number, "failed": failed is not None,
            "run": succeeded}
