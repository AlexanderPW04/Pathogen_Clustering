"""Web pages for persistent studies (Flask blueprint "studies", under /studies).

Sign-in, the list of a user's studies, add/update batches (stage -> preview -> commit), the study's results page
(the existing results page with a study header and the overview of the current revision at the top), detailed
analysis runs, history, retained reports, retained files, and members. Every route checks the signed-in user's
membership of the study; anonymous one-off analyses and the public synthetic examples are unaffected.
"""

import io
import pickle
import subprocess
import zlib
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, select
from werkzeug.datastructures import FileStorage

from base64 import b64encode

from genomics.surveillance_overview import analyzed_ids, overview_charts
from studies import auth
from studies.assembly import assemble, inputs_digest
from studies.config import settings
from studies.db import Database
from studies.ingest import commit_batch, discard_batch, stage_batch
from studies.models import (AnalysisRun, Artifact, DatasetRevision, ImportBatch, Membership, Specimen, SpecimenVersion,
                            Study, User)
from studies.reports import create_overview_report, report_files, reports_of, save_artifact
from studies.state import (freshness, latest_revision, latest_successful_run, register_at, revision_snapshot,
                           run_revision_number, study_overview)
from studies.storage import ArtifactMissing, LocalArtifactStore

blueprint = Blueprint("studies", __name__, url_prefix="/studies")
STATE = {"db": None, "store": None, "settings": None}
SNAPSHOT_KEYS = ["dashboard", "analysis_complete", "summary", "clusters", "related_pair_count", "candidates",
                 "input_names", "input_notes", "interactive_figures", "downloads", "skipped_downloads", "download_id",
                 "notice", "error", "integrated_error", "analysis_plan", "import_details"]
MAX_BATCH_FILES = 20


# ---------------------------------------------------------------------------------------------
# Storage set-up (lazy, so importing the app never creates a database)
# ---------------------------------------------------------------------------------------------

def configure(database_url=None, artifact_dir=None):
    """Use these locations (tests, command line); otherwise settings() decide on first use."""

    if STATE["db"] is not None:
        STATE["db"].dispose()
    config = settings()
    STATE["settings"] = {**config, "enabled": True if database_url else config["enabled"]}
    STATE["db"] = Database(database_url or config["database_url"])
    STATE["store"] = LocalArtifactStore(artifact_dir or config["artifact_dir"])


def enabled():
    config = STATE["settings"] or settings()
    return config["enabled"], config["reason"]


def database():
    if STATE["db"] is None:
        configure()
    return STATE["db"]


def artifact_store():
    if STATE["store"] is None:
        configure()
    return STATE["store"]


def code_version():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5,
                              cwd=Path(__file__).resolve().parent).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


@blueprint.before_request
def studies_available():
    on, reason = enabled()
    if not on:
        return render_template("studies/disabled.html", reason=reason), 503


def membership_or_404(session, study_id, needed="viewer"):
    """The study and the user's role, or 404 for a non-member (a study's existence is not revealed)."""

    study = session.get(Study, study_id)
    role = auth.role_of(session, study_id) if study else None
    if study is None or role is None:
        abort(404)
    if not auth.allowed(role, needed):
        abort(403)
    return study, role


def can_view_study(study_id):
    """For the shared result-download routes: may the signed-in user open this study's results?"""

    if not getattr(current_user, "is_authenticated", False):
        return False
    with database().session() as session:
        return auth.allowed(auth.role_of(session, study_id), "viewer")


# ---------------------------------------------------------------------------------------------
# Sign-in
# ---------------------------------------------------------------------------------------------

@blueprint.route("/login", methods=["GET", "POST"])
@auth.csrf_protected
def login():
    error = None
    if request.method == "POST":
        with database().session() as session:
            user = auth.find_user(session, request.form.get("username", ""))
            if auth.password_matches(user, request.form.get("password", "")):
                login_user(user)
                target = request.args.get("next", "")
                return redirect(target if target.startswith("/studies") else url_for("studies.index"))
        error = "Unknown user name or wrong password."
    return render_template("studies/login.html", error=error)


@blueprint.route("/logout", methods=["POST"])
@auth.csrf_protected
def logout():
    logout_user()
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------------------------
# Studies
# ---------------------------------------------------------------------------------------------

@blueprint.route("/", methods=["GET", "POST"])
@login_required
@auth.csrf_protected
def index():
    with database().session() as session:
        if request.method == "POST":
            name = request.form.get("name", "").strip()[:200]
            if not name:
                flash("Name the study.")
            else:
                study = Study(name=name, description=request.form.get("description", "").strip()[:2000],
                              created_by_id=current_user.id, retention_days=settings()["default_retention_days"])
                session.add(study)
                session.flush()
                session.add(Membership(study_id=study.id, user_id=current_user.id, role="owner"))
                return redirect(url_for("studies.new_batch", study_id=study.id))
        rows = session.execute(
            select(Study, Membership.role).join(Membership, Membership.study_id == Study.id)
            .where(Membership.user_id == current_user.id).order_by(Study.created_at.desc())).all()
        studies = []
        for study, role in rows:
            revision = latest_revision(session, study.id)
            studies.append({"study": study, "role": role, "revision": revision.number if revision else None,
                            "updated": revision.created_at if revision else None})
        return render_template("studies/list.html", studies=studies)


def study_header(session, study, role, current):
    fresh = freshness(session, study.id, current.number if current else None)
    last = None
    if current is not None:
        last = session.get(ImportBatch, current.batch_id)
    run = fresh["run"]
    return {"id": study.id, "name": study.name, "role": role, "synthetic": study.synthetic,
            "archived": study.archived_at is not None, "revision": current.number if current else None,
            "snapshot": revision_snapshot(session, study.id, current.number) if current else None,
            "last_import": last, "freshness": fresh,
            "analysis_time": f"{run.finished_at:%Y-%m-%d %H:%M} UTC" if run and run.finished_at else None,
            "can_upload": auth.allowed(role, "uploader") and study.archived_at is None,
            "specimens": session.scalar(select(func.count(Specimen.id)).where(Specimen.study_id == study.id))}


@blueprint.route("/<int:study_id>")
@login_required
def study_page(study_id):
    """The study's results page: the existing page with the study header and the current overview first."""

    import app as web  # the web application module (imported here to avoid a circular import)

    with database().session() as session:
        study, role = membership_or_404(session, study_id)
        current = latest_revision(session, study_id)
        page = web.new_page()
        page.update(step=3, study=study_header(session, study, role, current))
        run = latest_successful_run(session, study_id)
        if run is not None:
            restored = restore_run_page(session, study_id, run)
            if restored is None:
                page["study"]["restore_note"] = ("The saved results page of this analysis could not be rebuilt by this "
                                                 "version of the application; its retained reports remain available.")
            else:
                page.update(restored)
        if current is not None:
            overview = study_overview(session, study, current.number, run)
            if page.get("dashboard"):
                page["dashboard"]["surveillance"] = overview
            page["study"].update(overview=overview, figure_views=overview_figure_views(overview),
                                 overview_links=overview_links(session, study_id, current.id))
    return web.render_page(web.default_values({}), page)


def overview_figure_views(overview):
    """The overview's small charts for the current revision, drawn now (each is a fraction of a second)."""

    views = {}
    for name, title, caption, draw in overview_charts(overview):
        views[name] = {"title": title, "caption": caption,
                       "data_uri": "data:image/png;base64," + b64encode(draw()).decode("ascii")}
    return views


def overview_links(session, study_id, revision_id):
    """Download links of the newest retained report of this revision (the same numbers as the page)."""

    from studies.models import Report

    report = session.scalars(select(Report).where(Report.study_id == study_id, Report.revision_id == revision_id)
                             .order_by(Report.id.desc())).first()
    if report is None:
        return None
    labels = {"surveillance_overview.csv": "Overview (CSV)", "surveillance_overview.png": "Overview figure (PNG)",
              "surveillance_overview.pdf": "Overview (PDF)"}
    return [(labels[item.filename], url_for("studies.artifact", study_id=study_id, artifact_id=item.id))
            for item in report_files(session, report.id) if item.filename in labels]


def restore_run_page(session, study_id, run):
    """The saved results page of a run, with its result files back in the download cache (owned by the study)."""

    import app as web

    snapshot = session.scalars(select(Artifact).where(Artifact.analysis_run_id == run.id,
                                                      Artifact.kind == "analysis_snapshot")).first()
    if snapshot is None:
        return None
    store = artifact_store()
    try:
        page = pickle.loads(store.get(snapshot.storage_key, snapshot.sha256))  # written by this server only
    except (ArtifactMissing, pickle.UnpicklingError, AttributeError, ImportError, EOFError):
        return None
    download_id = page.get("download_id")
    if download_id:
        with web.RESULT_LOCK:
            present = download_id in web.RESULT_DOWNLOADS
        if not present:
            files = {}
            for artifact in session.scalars(select(Artifact).where(Artifact.analysis_run_id == run.id,
                                                                   Artifact.kind == "result_file")):
                files[artifact.filename] = (store.get(artifact.storage_key, artifact.sha256), artifact.media_type)
            web.store_result_files(files, download_id=download_id, owner=study_id, packed_already=False)
        web.RESULT_OWNERS[download_id] = study_id
    return page


# ---------------------------------------------------------------------------------------------
# Add or update a batch
# ---------------------------------------------------------------------------------------------

@blueprint.route("/<int:study_id>/batches/new", methods=["GET", "POST"])
@login_required
@auth.csrf_protected
def new_batch(study_id):
    with database().session() as session:
        study, role = membership_or_404(session, study_id, "uploader")
        if study.archived_at is not None:
            abort(403)
        namespaces = sorted(set(session.scalars(select(ImportBatch.source_namespace)
                                                .where(ImportBatch.study_id == study_id))))
    if request.method == "GET":
        return render_template("studies/batch_new.html", study=study, namespaces=namespaces,
                               today=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    files = []
    for field, role_name in [("register", "register"), ("files", None), ("reference", "reference")]:
        for upload in request.files.getlist(field):
            if upload and upload.filename:
                files.append((upload.read(), Path(upload.filename).name, role_name))
    if len(files) > MAX_BATCH_FILES:
        abort(413)
    batch_id = stage_batch(database(), artifact_store(), study_id, current_user.id,
                           request.form.get("source_namespace", ""), request.form.get("batch_key", ""),
                           request.form.get("mode", "delta"), request.form.get("source_snapshot", "").strip(), files)
    return redirect(url_for("studies.batch", study_id=study_id, batch_id=batch_id))


def batch_or_404(session, study_id, batch_id):
    batch = session.get(ImportBatch, batch_id)
    if batch is None or batch.study_id != study_id:
        abort(404)
    return batch


@blueprint.route("/<int:study_id>/batches/<int:batch_id>")
@login_required
def batch(study_id, batch_id):
    with database().session() as session:
        study, role = membership_or_404(session, study_id)
        item = batch_or_404(session, study_id, batch_id)
        revision = session.get(DatasetRevision, item.revision_id) if item.revision_id else None
        return render_template("studies/batch.html", study=study, batch=item, role=role,
                               revision=revision.number if revision else None,
                               can_upload=auth.allowed(role, "uploader"))


@blueprint.route("/<int:study_id>/batches/<int:batch_id>/commit", methods=["POST"])
@login_required
@auth.csrf_protected
def commit(study_id, batch_id):
    with database().session() as session:
        membership_or_404(session, study_id, "uploader")
        batch_or_404(session, study_id, batch_id)
    status, message = commit_batch(database(), artifact_store(), batch_id, current_user.id)
    if status == "committed":
        refresh_overview_report(study_id)
        flash(message + " The overview is updated; the detailed analysis has not been run for this revision yet.")
        return redirect(url_for("studies.study_page", study_id=study_id))
    flash(message)
    return redirect(url_for("studies.batch", study_id=study_id, batch_id=batch_id))


@blueprint.route("/<int:study_id>/batches/<int:batch_id>/discard", methods=["POST"])
@login_required
@auth.csrf_protected
def discard(study_id, batch_id):
    with database().session() as session:
        membership_or_404(session, study_id, "uploader")
        batch_or_404(session, study_id, batch_id)
    discard_batch(database(), batch_id)
    return redirect(url_for("studies.history", study_id=study_id))


def refresh_overview_report(study_id):
    """Freeze the overview of the newest revision as a retained report (numbers never change afterwards)."""

    with database().session() as session:
        study = session.get(Study, study_id)
        current = latest_revision(session, study_id)
        run = latest_successful_run(session, study_id)
        create_overview_report(session, artifact_store(), study, current.number,
                               study_overview(session, study, current.number, run))


# ---------------------------------------------------------------------------------------------
# Detailed analysis of the current revision (the existing pipeline on the cumulative inputs)
# ---------------------------------------------------------------------------------------------

@blueprint.route("/<int:study_id>/analysis", methods=["POST"])
@login_required
@auth.csrf_protected
def analysis(study_id):
    with database().session() as session:
        membership_or_404(session, study_id, "uploader")
    status, message = run_detailed_analysis(study_id, current_user.id)
    flash(message)
    return redirect(url_for("studies.study_page", study_id=study_id))


def run_detailed_analysis(study_id, user_id):
    """Run the existing analysis on the study's cumulative inputs at its newest revision; returns (status, message).

    A failure is recorded on the run and leaves the last successful analysis (and its reports) in place.
    """

    import app as web

    db, store = database(), artifact_store()
    with db.session() as session:
        study = session.get(Study, study_id)
        revision = latest_revision(session, study_id)
        if revision is None:
            return "failed", "Import a batch before running the detailed analysis."
        files, problems = assemble(session, store, study_id, revision.number)
        register = register_at(session, study_id, revision.number)
        register["snapshot"] = revision_snapshot(session, study_id, revision.number)
        number, synthetic = revision.number, study.synthetic
        run = AnalysisRun(study_id=study_id, revision_id=revision.id, status="running", code_version=code_version(),
                          triggered_by_id=user_id, parameters={"settings": web.default_values({}),
                                                               "inputs_sha256": inputs_digest(files)})
        session.add(run)
        session.flush()
        run_id = run.id
    if not files:
        problems = problems or ["No sequences or pooled variant files have been imported yet; the overview is "
                                "available, the detailed analysis needs scientific files."]
    if problems:
        return finish_failed(run_id, "; ".join(problems))
    page, outcome = web.new_page(), {}
    try:
        uploads = [(FileStorage(stream=io.BytesIO(content), filename=name), role) for content, name, role in files]
        token = web.stage_uploads(uploads, synthetic="study" if synthetic else None)
        item = web.staged_item(token)
        try:
            review = web.review_dataset(item["files"], item["inspections"], {}, {}, {})
            if not review["ready"]:
                return finish_failed(run_id, "The combined inputs did not pass review: "
                                     + "; ".join(review["problems"][:5]))
            values = web.default_values({})
            thresholds, date_window, error = web.check_settings(values)
            with web.run_folder() as folder:
                paths, names = web.prepare_inputs(item["files"], review, folder, {})
                page.update(input_notes=names.pop("_notes", []), import_details=web.import_details(review, names),
                            synthetic_source=synthetic, register_override=register, analysis_plan=review["analyses"])
                web.run_analyses(paths, names, values, thresholds, date_window, folder, page, outcome=outcome)
        finally:
            with web.STAGED_LOCK:
                web.remove_staged(token)
    except Exception as error:  # noqa: BLE001 - recorded on the run; the earlier analysis stays in place
        return finish_failed(run_id, f"{type(error).__name__}: {error}")
    if page.get("server_busy"):
        return finish_failed(run_id, "Another analysis was running on this server; try again in a minute.")
    result = outcome.get("result")
    if not page.get("download_id") or not (page.get("dashboard") or page.get("analysis_complete")):
        return finish_failed(run_id, page.get("integrated_error") or page.get("error") or "The analysis produced no results.")
    return persist_run(study_id, run_id, number, page, result)


def finish_failed(run_id, message):
    with database().session() as session:
        run = session.get(AnalysisRun, run_id)
        run.status, run.error, run.finished_at = "failed", message[:4000], datetime.now(timezone.utc)
    return "failed", "The detailed analysis failed; the last successful analysis is still shown. " + message[:300]


def persist_run(study_id, run_id, number, page, result):
    """Keep the run's files, its results page, and a frozen report in durable storage."""

    import app as web
    from genomics.report_exports import PDF_NAME, SUMMARY_NAME, XLSX_NAME, build_from_stored

    with web.RESULT_LOCK:
        stored = dict(web.RESULT_DOWNLOADS[page["download_id"]][1])
    files = {name: zlib.decompress(content) for name, (content, _) in stored.items()}
    reports = {}
    if SUMMARY_NAME in files:
        for name in (PDF_NAME, XLSX_NAME):
            reports[name], _ = build_from_stored(name, files.get)
    web.RESULT_OWNERS[page["download_id"]] = study_id
    store = artifact_store()
    with database().session() as session:
        for name, content in files.items():
            save_artifact(session, store, study_id, name, content, "result_file", run_id=run_id)
        snapshot = pickle.dumps({key: page.get(key) for key in SNAPSHOT_KEYS}, protocol=pickle.HIGHEST_PROTOCOL)
        save_artifact(session, store, study_id, "results_page.pickle", snapshot, "analysis_snapshot", run_id=run_id)
        run = session.get(AnalysisRun, run_id)
        ids = analyzed_ids(result) if result else {"sequences": set(), "pooled_specimens": set(),
                                                   "pooled_libraries": set(), "pooled_specimen_column": False}
        run.analyzed = {key: sorted(value) if isinstance(value, set) else value for key, value in ids.items()}
        run.status, run.finished_at = "succeeded", datetime.now(timezone.utc)
        session.flush()
        study = session.get(Study, study_id)
        overview = study_overview(session, study, number, run)
        extra = dict(reports)
        if SUMMARY_NAME in files:
            extra[SUMMARY_NAME] = files[SUMMARY_NAME]
        create_overview_report(session, store, study, number, overview, run=run, extra_files=extra)
    return "succeeded", f"Detailed analysis completed for revision {number}."


# ---------------------------------------------------------------------------------------------
# History, specimens, reports, files, members
# ---------------------------------------------------------------------------------------------

@blueprint.route("/<int:study_id>/history")
@login_required
def history(study_id):
    with database().session() as session:
        study, role = membership_or_404(session, study_id)
        batches = session.scalars(select(ImportBatch).where(ImportBatch.study_id == study_id)
                                  .order_by(ImportBatch.id.desc())).all()
        revisions = {revision.id: revision.number for revision in session.scalars(
            select(DatasetRevision).where(DatasetRevision.study_id == study_id))}
        runs = session.scalars(select(AnalysisRun).where(AnalysisRun.study_id == study_id)
                               .order_by(AnalysisRun.id.desc())).all()
        members = session.execute(select(User.username, Membership.role).join(Membership, Membership.user_id == User.id)
                                  .where(Membership.study_id == study_id).order_by(User.username)).all()
        search = request.args.get("specimen", "").strip()
        found = session.scalars(select(Specimen).where(Specimen.study_id == study_id,
                                                       Specimen.external_id.contains(search))
                                .order_by(Specimen.external_id).limit(50)).all() if search else []
        return render_template("studies/history.html", study=study, role=role, batches=batches, revisions=revisions,
                               runs=runs, reports=reports_of(session, study_id), members=members, search=search,
                               found=found)


@blueprint.route("/<int:study_id>/specimens/<int:specimen_id>")
@login_required
def specimen(study_id, specimen_id):
    with database().session() as session:
        study, role = membership_or_404(session, study_id)
        item = session.get(Specimen, specimen_id)
        if item is None or item.study_id != study_id:
            abort(404)
        versions = session.execute(
            select(SpecimenVersion, DatasetRevision.number, ImportBatch)
            .join(DatasetRevision, SpecimenVersion.revision_id == DatasetRevision.id)
            .join(ImportBatch, SpecimenVersion.batch_id == ImportBatch.id)
            .where(SpecimenVersion.specimen_id == specimen_id).order_by(DatasetRevision.number)).all()
        return render_template("studies/specimen.html", study=study, specimen=item, versions=versions)


@blueprint.route("/<int:study_id>/reports/<int:report_id>")
@login_required
def report(study_id, report_id):
    from studies.models import Report

    with database().session() as session:
        study, role = membership_or_404(session, study_id)
        item = session.get(Report, report_id)
        if item is None or item.study_id != study_id:
            abort(404)
        number = session.scalar(select(DatasetRevision.number).where(DatasetRevision.id == item.revision_id))
        return render_template("studies/report.html", study=study, report=item, revision=number,
                               files=report_files(session, report_id))


@blueprint.route("/<int:study_id>/files/<int:artifact_id>")
@login_required
def artifact(study_id, artifact_id):
    with database().session() as session:
        membership_or_404(session, study_id)
        item = session.get(Artifact, artifact_id)
        if item is None or item.study_id != study_id or item.kind == "analysis_snapshot":
            abort(404)
        try:
            content = artifact_store().get(item.storage_key, item.sha256)
        except ArtifactMissing:
            abort(410, "This retained file is missing or damaged in the artifact store; restore it from a backup.")
        return send_file(io.BytesIO(content), mimetype=item.media_type, as_attachment=True,
                         download_name=Path(item.filename).name)


@blueprint.route("/<int:study_id>/members", methods=["POST"])
@login_required
@auth.csrf_protected
def members(study_id):
    with database().session() as session:
        membership_or_404(session, study_id, "owner")
        user = auth.find_user(session, request.form.get("username", ""))
        role = request.form.get("role", "viewer")
        if user is None or role not in auth.RANK:
            flash("Unknown user name or role. Accounts are created on the server (manage_studies.py create-user).")
        else:
            existing = session.scalars(select(Membership).where(Membership.study_id == study_id,
                                                                Membership.user_id == user.id)).first()
            if existing is None:
                session.add(Membership(study_id=study_id, user_id=user.id, role=role))
            else:
                existing.role = role
            flash(f"{user.username} is now {role} of this study.")
    return redirect(url_for("studies.history", study_id=study_id))


@blueprint.route("/<int:study_id>/archive", methods=["POST"])
@login_required
@auth.csrf_protected
def archive(study_id):
    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "owner")
        study.archived_at = datetime.now(timezone.utc)
    flash("The study is archived: it stays readable and accepts no more imports. Nothing was deleted.")
    return redirect(url_for("studies.study_page", study_id=study_id))

