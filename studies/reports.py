"""Retained report snapshots for persistent studies.

A report is frozen when it is made: the overview object is saved as JSON and its files (overview CSV, overview
figure, the compact overview PDF; after a detailed analysis also the full PDF report, workbook, and summary JSON)
are saved in the artifact store. Later imports or corrections never change an earlier report; they make new ones.

The three overview files are built by the same functions as on a one-off results page
(genomics.surveillance_overview and genomics.report_exports.overview_pdf), from the same overview object.
"""

import json

import pandas as pd
from sqlalchemy import select

from genomics.report_exports import OVERVIEW_PDF_NAME, overview_pdf
from genomics.spreadsheet_safety import safe_csv
from genomics.surveillance_overview import (FIGURE_NAME, TABLE_NAME, name_run_counts, overview_figure,
                                            overview_table)
from studies.models import Artifact, DatasetRevision, Report, Study
from studies.state import latest_revision, latest_successful_run, study_overview

MEDIA = {".csv": "text/csv", ".png": "image/png", ".pdf": "application/pdf", ".json": "application/json",
         ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
FIGURE_FILE = FIGURE_NAME + ".png"
# The overview's own exports: file name -> the label of its link on the page.
OVERVIEW_FILES = {TABLE_NAME: "Overview (CSV)", FIGURE_FILE: "Overview figure (PNG)",
                  OVERVIEW_PDF_NAME: "Overview (PDF)"}


def plain_json(value):
    """The overview as plain JSON (dates and numbers as JSON values; nothing that only Python can read)."""

    return json.loads(json.dumps(value, default=str))


def report_title(study_name, revision_number, detailed=False):
    return f"{study_name}: revision {revision_number}" + (" with detailed analysis" if detailed else " overview")


def overview_files(overview, title, names=tuple(OVERVIEW_FILES)):
    """{file name: bytes} of an overview's exports, all from the one object (page, CSV, figure and PDF agree).

    Used for the frozen report of a revision and for the on-demand export of a filtered view.
    """

    files = {}
    figure = overview_figure(overview) if {FIGURE_FILE, OVERVIEW_PDF_NAME} & set(names) else None
    if TABLE_NAME in names:
        files[TABLE_NAME] = safe_csv(study_table(overview))
    if FIGURE_FILE in names:
        files[FIGURE_FILE] = figure
    if OVERVIEW_PDF_NAME in names:
        files[OVERVIEW_PDF_NAME] = overview_pdf(overview, figure, title)
    return files


def study_table(overview):
    """The overview table plus the rows only a saved study has: its source systems, the specimen IDs that several
    sources use (shown as "ID (source)"), and every link to the detailed analysis that could not be made, with
    the reason. Every key is read with a default, so an overview saved by an earlier version exports as before.
    """

    table = overview_table(overview)
    blank = {**dict.fromkeys(table.columns, ""), "Data_Source": overview.get("source_label", ""),
             "Snapshot_Date": overview.get("snapshot") or "", "Analysis_Time": overview.get("analysis_time", ""),
             "Scope": overview.get("scope", "")}
    rows = []

    def add(record, name, value, detail, kind="", numerator="", denominator=""):
        rows.append({**blank, "Record_Type": record, "Sample_Kind": kind, "Metric": name, "Value": value,
                     "Numerator": numerator, "Denominator": denominator, "Detail": detail})

    linkage, pooled = overview.get("linkage") or {}, overview.get("pooled") or {}
    repeated = overview.get("repeated_ids") or {}
    # Totals of the lists below (each list is complete here; only the page shows the first 50).
    if linkage.get("unlinked_count") is not None:
        add("linkage", "Specimens whose representative sequence is not linked, with a reason", linkage["unlinked_count"],
            "Every one is listed below (representative_not_linked).", "individual")
    if pooled.get("ambiguous_count") is not None:
        add("linkage", "Pooled libraries not linked (ambiguous)", pooled["ambiguous_count"],
            "Every one is listed below (pooled_library_not_linked).", "pooled")
    if repeated:
        add("linkage", "Specimen IDs used by more than one source", repeated.get("count", 0),
            "Every one is listed below (specimen_id_in_several_sources).")
    for item in overview.get("sources") or []:
        add("source_system", item["source"], item["specimens"],
            f"{item['individual']} individual, {item['pooled']} pooled specimen(s) in the whole revision; newest "
            f"source snapshot {item.get('snapshot') or 'not stated'}")
    for item in repeated.get("listed", []):
        add("specimen_id_in_several_sources", "; ".join(f"{item['id']} ({source})" for source in item["sources"]),
            len(item["sources"]), "Different specimens that share an ID: counted separately, never merged.")
    for item in linkage.get("unlinked", []):
        add("representative_not_linked", item["specimen"], item["sequence"], item["reason"], "individual")
    for item in pooled.get("ambiguous", []):
        add("pooled_library_not_linked", item["library"], item["specimen"],
            "Ambiguous: pooled specimens with this ID exist in sources " + ", ".join(item["sources"])
            + " and the importing source has none.", "pooled")
    link = overview.get("nextstrain") or {}
    if link.get("source") == "study" and link.get("configured"):
        # With the build's supplied list: how many usable genomes of this scope are in it (never a denominator).
        counted = link.get("matched") is not None
        name = ("Nextstrain dataset (a link; its public file is read for the study page only)"
                if link.get("public_file_read") else "Nextstrain dataset (a link; no data exchange)")
        add("nextstrain", name, link["url"], link.get("details", ""),
            numerator=link["matched"] if counted else "", denominator=link["usable"] if counted else "")
    if not rows:
        return table
    return pd.concat([table, pd.DataFrame(rows, columns=table.columns)], ignore_index=True)


def save_artifact(session, store, study_id, filename, content, kind, report_id=None, run_id=None):
    key, digest, size = store.put(content)
    suffix = filename[filename.rfind("."):].lower() if "." in filename else ""
    artifact = Artifact(study_id=study_id, kind=kind, filename=filename, media_type=MEDIA.get(suffix, "text/plain"),
                        sha256=digest, size=size, storage_key=key, report_id=report_id, analysis_run_id=run_id)
    session.add(artifact)
    return artifact


NO_ANALYSIS = "No detailed analysis in this report"  # the words of the report page (retained='overview')


def analysis_run_text(overview):
    """The "Analysis run" words of an overview-only report, for its page and its CSV, PDF and PNG alike.

    The report holds no detailed analysis of its own revision N. When its linked and analyzed counts come from
    the detailed analysis of an earlier revision K, it says so with that run's time; without any analysis it
    says "No detailed analysis in this report". Returns (words, K or None).
    """

    record = overview.get("provenance") or {}
    time = str(overview.get("analysis_time") or "")
    if not time or time in ("Not yet run", NO_ANALYSIS):
        return NO_ANALYSIS, None
    earlier = record.get("analysis_revision")
    revision = record.get("revision", overview.get("revision"))
    if earlier is not None and earlier == revision:  # not expected for an overview-only report, but true if so
        return f"{time} (covers revision {earlier})", earlier
    used = f"the detailed analysis of revision {earlier}" if earlier is not None else "an earlier detailed analysis"
    none = f"none for revision {revision}" if revision is not None else "none for this revision"
    if (overview.get("pooled") or {}).get("link_blocked"):  # the stale-run guard: no pooled linked count
        return f"{none}; analyzed counts use {used} ({time}); pooled linkage is not shown", earlier
    return f"{none}; linked and analyzed counts use {used} ({time})", earlier


def overview_only(overview):
    """A copy of `overview` for an overview-only report (its page and its files): no detailed sections, so no
    analysis clause in the scope, and the "Analysis run" line of analysis_run_text. Run-count rows name the
    analysis they come from, not "this run". The shared object is not changed."""

    copy = json.loads(json.dumps(overview, default=str))
    copy["scope"] = str(copy.get("scope", "")).split("; detailed sections use")[0]
    copy["analysis_time"], earlier = analysis_run_text(overview)
    if copy["analysis_time"] == NO_ANALYSIS:
        copy["run_counts"] = []  # no analysis: no run-derived count
    used = (f"in the detailed analysis of revision {earlier}" if earlier is not None
            else "in an earlier detailed analysis")
    name_run_counts(copy.get("run_counts"), used)
    if copy.get("provenance"):
        copy["provenance"]["analysis_revision"] = None
    return copy


def create_overview_report(session, store, study, revision_number, overview, run=None, extra_files=None):
    """Freeze one report: the overview JSON plus its CSV, figure, PDF (and `extra_files` {name: bytes}).

    Without a run (an overview-only report) the files are built from `overview_only(overview)`; the JSON kept
    for the page is the whole overview (the report page shows `overview_only` of it, the same words)."""

    revision = session.scalars(select(DatasetRevision).where(DatasetRevision.study_id == study.id,
                                                             DatasetRevision.number == revision_number)).one()
    kind = "analysis" if run is not None else "overview"
    title = report_title(study.name, revision_number, detailed=run is not None)
    report = Report(study_id=study.id, revision_id=revision.id, analysis_run_id=run.id if run else None, kind=kind,
                    title=title, overview=plain_json(overview))
    session.add(report)
    session.flush()
    files = overview_files(overview if run is not None else overview_only(overview), title)
    files.update(extra_files or {})
    for name, content in files.items():
        save_artifact(session, store, study.id, name, content, "report_file", report_id=report.id,
                      run_id=run.id if run else None)
    return report


def freeze_overview_report(db, store, study_id):
    """Freeze the overview of the newest revision as a retained report: exactly one per committed revision.

    Called after every commit, whatever the channel (web page, command line, a connector). A repeated call
    (a second commit request, a manual refresh) finds the report and adds nothing. Returns the report id.
    """

    with db.session() as session:
        current = latest_revision(session, study_id)
        if current is None:
            return None
        existing = session.scalars(select(Report).where(Report.study_id == study_id, Report.kind == "overview",
                                                        Report.revision_id == current.id)).first()
        if existing is not None:
            return existing.id
        study = session.get(Study, study_id)
        overview = study_overview(session, study, current.number, latest_successful_run(session, study_id))
        return create_overview_report(session, store, study, current.number, overview).id


def report_files(session, report_id):
    return session.scalars(select(Artifact).where(Artifact.report_id == report_id).order_by(Artifact.filename)).all()


def reports_of(session, study_id):
    return session.execute(select(Report, DatasetRevision.number).join(DatasetRevision,
                                                                       Report.revision_id == DatasetRevision.id)
                           .where(Report.study_id == study_id).order_by(Report.id.desc())).all()


def study_name(session, study_id):
    return session.get(Study, study_id).name
