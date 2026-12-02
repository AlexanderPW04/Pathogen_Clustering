"""Retained report snapshots for persistent studies.

A report is frozen when it is made: the overview object is saved as JSON and its files (overview CSV, overview
figure, a short PDF; after a detailed analysis also the full PDF report, workbook, and summary JSON) are saved in
the artifact store. Later imports or corrections never change an earlier report; they make new ones.
"""

import io
import json
from datetime import date

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import select  # noqa: E402

from genomics.report_exports import PAGE, Page, overview_section, page_frame  # noqa: E402
from genomics.spreadsheet_safety import safe_csv  # noqa: E402
from genomics.surveillance_overview import overview_figure, overview_table  # noqa: E402
from studies.models import Artifact, DatasetRevision, Report, Study  # noqa: E402

MEDIA = {".csv": "text/csv", ".png": "image/png", ".pdf": "application/pdf", ".json": "application/json",
         ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def plain_json(value):
    """The overview as plain JSON (dates and numbers as JSON values; nothing that only Python can read)."""

    return json.loads(json.dumps(value, default=str))


def overview_pdf(overview, figure_png, title):
    """A short PDF: the overview text section, then the overview figure on its own page."""

    buffer = io.BytesIO()
    with PdfPages(buffer) as pdf:
        page = Page(pdf, title)
        page.write(f"Created {date.today().isoformat()} by the integrated genomic surveillance application.", size=8)
        overview_section(page, overview)
        page.finish()
        with Image.open(io.BytesIO(figure_png)) as picture:
            image = np.asarray(picture.convert("RGB"))
        canvas = plt.figure(figsize=(PAGE[1], PAGE[0]))
        page_frame(canvas, "Surveillance overview", page.number + 1)
        axis = canvas.add_axes([0.05, 0.08, 0.9, 0.82])
        axis.imshow(image, interpolation="none")
        axis.axis("off")
        pdf.savefig(canvas)
        plt.close(canvas)
    return buffer.getvalue()


def save_artifact(session, store, study_id, filename, content, kind, report_id=None, run_id=None):
    key, digest, size = store.put(content)
    suffix = filename[filename.rfind("."):].lower() if "." in filename else ""
    artifact = Artifact(study_id=study_id, kind=kind, filename=filename, media_type=MEDIA.get(suffix, "text/plain"),
                        sha256=digest, size=size, storage_key=key, report_id=report_id, analysis_run_id=run_id)
    session.add(artifact)
    return artifact


def create_overview_report(session, store, study, revision_number, overview, run=None, extra_files=None):
    """Freeze one report: the overview JSON plus its CSV, figure, PDF (and `extra_files` {name: bytes})."""

    revision = session.scalars(select(DatasetRevision).where(DatasetRevision.study_id == study.id,
                                                             DatasetRevision.number == revision_number)).one()
    kind = "analysis" if run is not None else "overview"
    title = (f"{study.name}: revision {revision_number}" + (" with detailed analysis" if run is not None
                                                            else " overview"))
    report = Report(study_id=study.id, revision_id=revision.id, analysis_run_id=run.id if run else None, kind=kind,
                    title=title, overview=plain_json(overview))
    session.add(report)
    session.flush()
    figure = overview_figure(overview)
    files = {"surveillance_overview.csv": safe_csv(overview_table(overview)),
             "surveillance_overview.png": figure,
             "surveillance_overview.pdf": overview_pdf(overview, figure, title)}
    files.update(extra_files or {})
    for name, content in files.items():
        save_artifact(session, store, study.id, name, content, "report_file", report_id=report.id,
                      run_id=run.id if run else None)
    return report


def report_files(session, report_id):
    return session.scalars(select(Artifact).where(Artifact.report_id == report_id).order_by(Artifact.filename)).all()


def reports_of(session, study_id):
    return session.execute(select(Report, DatasetRevision.number).join(DatasetRevision,
                                                                       Report.revision_id == DatasetRevision.id)
                           .where(Report.study_id == study_id).order_by(Report.id.desc())).all()


def study_name(session, study_id):
    return session.get(Study, study_id).name
