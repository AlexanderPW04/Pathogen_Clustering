"""Web pages for persistent studies (Flask blueprint "studies", under /studies).

Sign-in, the list of a user's studies, add/update batches (stage -> preview -> commit), the study's results page
(the existing results page with a study header and the overview of the current revision at the top), detailed
analysis runs, history, retained reports, retained files, members, study settings, and a study's source file
("Check the source now"). Every route checks the signed-in user's membership of the study; anonymous one-off
analyses and the public synthetic examples are unaffected.
"""

import io
import json
import logging
import pickle
import threading
import zlib
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import pandas as pd
from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, session as cookie, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, or_, select
from werkzeug.datastructures import FileStorage

from base64 import b64encode

from genomics.input_inspection import ROLE_LABELS, ServerBusy
from genomics.label_spelling import matching
from genomics.surveillance_overview import (TABLE_NAME, analyzed_ids, export_summary, overview_charts,
                                            resolve_context, split_context)
from genomics.surveillance_register import COLUMNS as REGISTER_FIELDS, NOT_USED
from studies import auth, sources, sso, study_settings
from studies.assembly import NO_INPUTS, NO_INPUTS_NEXT_STEP, assemble, key_choices
from studies.config import (ANALYSIS_MAX_BYTES, ANALYSIS_MAX_FILES, BATCH_MAX_FILES, LARGEST_ID, code_version,
                            password_sign_in, settings, sso_settings)
from studies.db import Database
from studies.ingest import (SCIENTIFIC_ROLES, ImportRefused, commit_batch, discard_batch, heading_problems,
                            MAX_SOURCE, not_stored_text, relabel_pairs, restage_batch, shortened, stage_batch)
from studies.inputs import has_inputs, study_state
from studies.keep import NAME as KEPT_NAME
from studies.models import (AnalysisRun, Artifact, DatasetRevision, ImportBatch, Membership, Report, Specimen,
                            SpecimenVersion, Study, StudyChange, StudySource, User, stored)
from studies.reports import (FIGURE_FILE, MEDIA, OVERVIEW_FILES, create_overview_report, freeze_overview_report,
                             overview_files, overview_only, report_files, report_title, reports_of, save_artifact)
from studies.state import (build_ticked, earlier_ids, freshness, freshness_text, interrupt_stale_runs, latest_revision,
                           latest_successful_run, undone_corrections,
                           register_at, revision_by_number, revision_snapshot, scope_options, scope_snapshot,
                           source_snapshots, study_nextstrain, study_overview, study_provenance)
from studies.storage import ArtifactMissing, LocalArtifactStore

blueprint = Blueprint("studies", __name__, url_prefix="/studies")
LOGGER = logging.getLogger(__name__)
STATE = {"db": None, "store": None, "settings": None}
SNAPSHOT_KEYS = ["dashboard", "analysis_complete", "summary", "clusters", "related_pair_count", "candidates",
                 "input_names", "input_notes", "interactive_figures", "downloads", "skipped_downloads", "download_id",
                 "notice", "error", "integrated_error", "analysis_plan", "import_details"]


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


@blueprint.record_once
def secure_sign_in_cookie(state):
    """On a shared host the sign-in cookie travels over HTTPS only (studies.config), unless switched off."""

    if settings()["secure_cookie"]:
        state.app.config["SESSION_COOKIE_SECURE"] = True


@blueprint.before_request
def studies_available():
    on, reason = enabled()
    if not on:
        return render_template("studies/disabled.html", reason=reason), 503
    if getattr(current_user, "is_authenticated", False) and not current_user.is_active:
        logout_user()  # an account that was deactivated loses its open session at its next request
    if any(isinstance(value, int) and value > LARGEST_ID for value in (request.view_args or {}).values()):
        abort(404)  # a study, batch, file, report or specimen number the database cannot even hold does not exist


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

    if not getattr(current_user, "is_authenticated", False) or not current_user.is_active:
        return False
    with database().session() as session:
        return auth.allowed(auth.role_of(session, study_id), "viewer")


# ---------------------------------------------------------------------------------------------
# Sign-in
# ---------------------------------------------------------------------------------------------

def safe_next(target):
    """Where to go after sign-in: `target` only when it is exactly /studies or starts with /studies/ and holds no
    backslash, space or control character; anything else (another site, //host, /studies.evil) goes to My studies."""

    inside = target == "/studies" or target.startswith("/studies/")
    if not inside or any(character == "\\" or character.isspace() or not character.isprintable()
                         for character in target):
        return url_for("studies.index")
    return target


def sign_in(user):
    """Start a signed-in session: the whole cookie session is cleared first, so the CSRF value and every other
    key are new after sign-in (design B4: nothing set before sign-in carries over)."""

    cookie.clear()
    login_user(user)


def google_link():
    """The address of the "Sign in with Google" link, or None when Google sign-in is off (ruling (c))."""

    if not sso_settings()["google"]:
        return None
    return url_for("studies.sso_start", provider="google", next=request.args.get("next") or None)


def login_page(error=None, status=200):
    return render_template("studies/login.html", error=error, password_sign_in=password_sign_in(),
                           google_link=google_link()), status


@blueprint.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return login_page()
    if not password_sign_in():
        abort(404)  # PASSWORD_SIGN_IN=off: the password form does not exist on this server (critique S2)
    auth.check_csrf()
    name = request.form.get("username", "")
    wait = auth.start_attempt(name, auth.clock())  # counts this attempt as a failure until it succeeds
    if wait:
        return login_page(auth.wait_message(wait), 429)  # inside the wait the attempt is not checked at all
    with database().session() as session:
        user = auth.find_user(session, name)
        if auth.password_matches(user, request.form.get("password", "")):
            auth.clear_failures(name)
            sign_in(user)
            return redirect(safe_next(request.args.get("next", "")))
    return login_page("Unknown user name or wrong password.")


@blueprint.route("/logout", methods=["POST"])
@auth.csrf_protected
def logout():
    """Sign out: the account's counter goes up first (design B5), so every copy of this sign-in cookie, in this
    browser or any other, stops working too."""

    if getattr(current_user, "is_authenticated", False):
        user_id = current_user.id
        with database().session() as session:
            auth.end_every_sign_in(session, user_id)
    logout_user()
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------------------------
# Sign-in with Google for invited people (design B8b; the checks themselves are in studies/sso.py)
# ---------------------------------------------------------------------------------------------

LINK_EXPIRED = "This sign-in link expired or did not start on this page. Go back to the sign-in page and try again."
GOOGLE_CANCELLED = "Sign-in with Google was cancelled or refused. Nothing was changed."
GOOGLE_UNCONFIRMED = "Google could not confirm the sign-in just now. Try again in a minute."
GOOGLE_UNCHECKED = "Google's answer could not be checked, so you were not signed in."
GOOGLE_UNREACHABLE = "Google sign-in cannot be reached just now. Try again in a minute."
WRONG_ADDRESS = "Open this site at its public address, then sign in with Google again."


def google_settings_or_404(provider):
    """The settings, or 404 for any provider but Google and when Google sign-in is off (rulings (b) and (c))."""

    found = sso_settings()
    if provider != "google" or not found["google"]:
        abort(404)
    return found


@blueprint.route("/sso/<provider>")
def sso_start(provider):
    """The Google link (a GET link, no form): keep a pending sign-in in this browser's session and send the
    browser to Google. No CSRF token: it changes nothing but the visitor's own pending sign-in."""

    google = google_settings_or_404(provider)
    next_page = safe_next(request.args.get("next", ""))
    base = google["redirect_base"]
    if request.host.lower() != urlsplit(base).netloc:
        # The session cookie must live on the host Google returns to. Ruling (i): move there at most once, so a
        # proxy that hands this server another host name cannot make an endless redirect.
        if request.args.get("moved"):
            return login_page(WRONG_ADDRESS, 400)
        return redirect(base + url_for("studies.sso_start", provider=provider, next=next_page, moved=1))
    try:
        document = sso.discovery()
    except sso.GoogleUnavailable as problem:
        LOGGER.warning("Google sign-in could not start: the %s check failed.", problem.args[0])
        return login_page(GOOGLE_UNREACHABLE, 502)
    pending = sso.new_pending(provider, next_page)
    cookie["sso"] = pending
    return redirect(sso.authorization_address(document, google, pending))


@blueprint.route("/sso/<provider>/callback")
def sso_callback(provider):
    """Google sends the browser back here. The checks come in ruling (h)'s order. Google's error_description, the
    code, the state, the token and the e-mail address are never shown or logged."""

    google = google_settings_or_404(provider)
    pending = cookie.pop("sso", None)  # (1) a pending sign-in is used once, whatever happens next
    if not sso.pending_ok(pending, provider, request.args.get("state", ""), sso.seconds_now()):  # (2)
        return login_page(LINK_EXPIRED, 400)
    if "error" in request.args:  # (3) cancelled at Google, or Google refused
        return login_page(GOOGLE_CANCELLED, 400)
    code = request.args.get("code", "")
    if not code:  # (4)
        return login_page(LINK_EXPIRED, 400)
    try:
        claims = sso.exchange_code(sso.discovery(), google, code, pending["verifier"], pending["nonce"])
    except sso.GoogleUnavailable as problem:
        LOGGER.warning("Google sign-in stopped: the %s check failed.", problem.args[0])
        return login_page(GOOGLE_UNCONFIRMED, 502)
    except sso.AnswerRefused as problem:
        LOGGER.warning("Google sign-in refused: the %s check of the ID token failed.", problem.args[0])
        return login_page(GOOGLE_UNCHECKED, 400)
    decision = sso.sign_in_with_google(database(), sso.GOOGLE_ISSUER, claims["sub"], claims.get("email"),
                                       claims.get("email_verified"), google["invited_emails"])
    if decision.action == "refuse":
        return login_page(decision.message, 403)
    with database().session() as session:
        user = session.get(User, decision.user_id)
        if user is None or not user.active:  # changed by the administrator in the meantime
            return login_page(sso.SWITCHED_OFF, 403)
        sign_in(user)  # a new session, as after a password sign-in (B4)
    return redirect(safe_next(pending["next"]))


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
                              created_by_id=current_user.id, retention_days=settings()["default_retention_days"],
                              synthetic=request.form.get("synthetic") == "on")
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


OVERVIEW_SETTINGS = ("context", "nextstrain", "synthetic")  # the settings an overview prints
# A study that holds a specimen register and no scientific files is a normal state: say what its overview covers.
REGISTER_ONLY = ("The overview covers the specimen register alone: the specimens registered, received and sequenced, "
                 "and the QC outcomes and genotypes as the laboratory reported them.")


def can_analyze(session, study_id, current):
    """Does the study hold scientific files a detailed analysis could read? (A register-only study does not.)"""

    if current is None:
        return False
    try:
        return has_inputs(study_state(session, artifact_store(), study_id, current.number))
    except ArtifactMissing:
        return True  # a damaged file: the run itself then records and explains the failure


def study_header(session, study, role, current):
    fresh = freshness(session, study.id, current.number if current else None)
    last = None
    if current is not None:
        last = session.get(ImportBatch, current.batch_id)
    run = fresh["run"]
    return {"id": study.id, "name": study.name, "role": role, "synthetic": study.synthetic,
            "archived": study.archived_at is not None, "revision": current.number if current else None,
            "snapshot": revision_snapshot(session, study.id, current.number) if current else None,
            "sources": source_snapshots(session, study.id, current.number) if current else [],
            "last_import": last, "freshness": fresh,
            "analysis_time": f"{run.finished_at:%Y-%m-%d %H:%M} UTC" if run and run.finished_at else None,
            "can_upload": auth.allowed(role, "uploader") and study.archived_at is None,
            "can_analyze": can_analyze(session, study.id, current),
            # one statement, then the next input needed (FIX_PLAN_2 V9)
            "needs_inputs": REGISTER_ONLY + " " + NO_INPUTS_NEXT_STEP,
            "specimens": session.scalar(select(func.count(Specimen.id)).where(Specimen.study_id == study.id)),
            "source": sources.source_status(session, study),  # host only: every member sees it
            # "Check the source now": a source is read (the build alone only once the study has a revision)
            "can_check": sources.can_check(session, study, current is not None)}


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
            restored, note = restore_run_page(session, study_id, run)
            if restored is not None:
                page.update(restored)
                if note:
                    page["study"]["restore_note"] = note
            else:
                not_rebuilt(page["study"])
        if current is not None:
            register = register_at(session, study_id, current.number)
            options = scope_options(register)
            filters, ignored = read_filters(request.args, options)
            overview = study_overview(session, study, current.number, run, filters=filters, register=register)
            # The collaborator's build: its own closed box beside the overview, never part of it (account group D).
            page["study"]["build"] = sources.build_box(session, study, register)
            if page.get("dashboard"):
                # A run saved before 2026-12-04 keeps files that count each spelling of a label on its own: said
                # under its heading (index.html) before its overview is replaced by the current one.
                saved = page["dashboard"].get("surveillance") or {}
                page["study"]["run_predates_spelling"] = bool(saved.get("register")) and "label_spellings" not in saved
                page["dashboard"]["surveillance"] = overview
            frozen, outdated = overview_links(session, study_id, current.id, run)
            page["study"].update(
                overview=overview, figure_views=overview_figure_views(overview),
                # Beside the overview: the exports of exactly what is shown. A selection is built on demand and
                # never kept; the whole revision comes from its retained report (built now when that report is
                # missing, was made before a setting that the overview prints was changed, or was made with
                # another detailed analysis than the one the page uses, or before label spellings were counted
                # together).
                overview_links=frozen if frozen and not filters else export_links(study_id, filters),
                filters={"options": options, "selected": filter_query(filters), "ignored": ignored,
                         "chosen": bool(filters), "revision": current.number, "frozen": bool(frozen),
                         "report_predates_settings": outdated == "settings",
                         "report_predates_analysis": outdated == "analysis",
                         "report_predates_spelling": outdated == "spelling",
                         "frozen_links": frozen if filters else None})
    return web.render_page(web.default_values({}), page)


def not_rebuilt(header):
    """The header of a study whose newest successful analysis has a saved results page that cannot be rebuilt.

    Nothing of that analysis is shown, so the freshness sentence says so (never "up to date"), and the page
    offers the analysis again (study_header.html, index.html).
    """

    fresh = header["freshness"]
    analysed = fresh["analysis_revision"]
    before = freshness_text(fresh["current"], analysed)
    sentence = (f"Overview includes revision {fresh['current']}; the saved results page of the detailed analysis of "
                f"revision {analysed} could not be rebuilt by this version of the application (its retained reports "
                "remain available).")
    fresh["text"] = sentence + fresh["text"][len(before):] if fresh["text"].startswith(before) else fresh["text"]
    header["restore_failed"] = True


# ---------------------------------------------------------------------------------------------
# Selecting the scope of the overview (GET parameters from, to, site, source, typing)
# ---------------------------------------------------------------------------------------------

def read_filters(args, options):
    """The selection asked for in the address -> (filters for study_overview, sentences about ignored values).

    A value that is not a real date, or names a site, source system or typing context the revision does not
    have, is left out and said so on the page: the overview never silently shows something else. A site or a
    typing context written in another letter case or spacing is the revision's own (stored in its spelling).
    """

    filters, ignored = {}, []
    for name, key, word in [("from", "date_from", "start"), ("to", "date_to", "end")]:
        value = args.get(name, "").strip()
        if value and not study_settings.calendar_day(value):
            ignored.append(f"The {word} date “{value[:40]}” is not a calendar date written as YYYY-MM-DD; it was "
                           "ignored.")
        elif value:
            filters[key] = value
    if "date_from" in filters and "date_to" in filters and filters["date_from"] > filters["date_to"]:
        ignored.append(f"The start date {filters.pop('date_from')} is after the end date {filters.pop('date_to')}; "
                       "both were ignored.")
    for name, key, word in [("site", "sites", "site"), ("source", "sources", "source system")]:
        wanted = [value.strip() for value in args.getlist(name) if value.strip()]
        found = {value: known_option(value, options[key], key) for value in wanted}
        ignored += [f"“{value[:60]}” is not a {word} of this revision; it was ignored." for value in wanted
                    if found[value] is None]
        known = list(dict.fromkeys(option for option in found.values() if option is not None))
        if known:
            filters[key] = known
    typing = args.get("typing", "").strip()
    if typing:  # a context written in another spelling is the same context (letter case and spaces ignored)
        typing = resolve_context(typing, [split_context(context["key"]) for context in options["typing"]])
    if typing and typing not in {context["key"] for context in options["typing"]}:
        ignored.append(f"“{typing[:60]}” is not a typing context of this revision; it was ignored.")
    elif typing:
        filters["typing"] = typing
    return filters, ignored


def known_option(value, options, key):
    """The option of the revision that `value` asks for, or None.

    A site written in another spelling (letter case, spaces) is that site, named as the option names it (since
    2026-12-04); "Not stated" is matched only as written. A source system must match exactly (it is part of a
    specimen's identity).
    """

    if key == "sites":
        return matching(value, options, "Location_Name")
    return value if value in options else None


def filter_query(filters):
    """The validated selection as the address parameters that ask for it (for links and the form's values)."""

    names = {"date_from": "from", "date_to": "to", "sites": "site", "sources": "source", "typing": "typing"}
    return {names[key]: value for key, value in filters.items()}


def export_links(study_id, filters):
    """[(label, url)] of the overview's on-demand exports for a selection (or for the whole current revision)."""

    links = []
    for name, label in OVERVIEW_FILES.items():
        if filters:  # labeled as what it is: a filtered view, not the revision's retained report
            label = f"Filtered view ({name.rsplit('.', 1)[1].upper()})"
        links.append((label, url_for("studies.overview_export", study_id=study_id, name=name,
                                     **filter_query(filters))))
    return links


def simulated_name(name, simulated):
    """The download name of a file of a study: SIMULATED_<name> when the study holds simulated records."""

    import app as web

    return web.SIMULATED_PREFIX + name if simulated else name


@blueprint.route("/<int:study_id>/overview/<name>")
@login_required
def overview_export(study_id, name):
    """One export (CSV, figure or PDF) of the overview as selected in the address, built now from the same object
    as the page. It is a view of the current revision, labeled as such; it is never kept as a retained report.
    """

    if name not in OVERVIEW_FILES:
        abort(404)
    with database().session() as session:
        study, _ = membership_or_404(session, study_id)
        current = latest_revision(session, study_id)
        if current is None:
            abort(404)
        register = register_at(session, study_id, current.number)
        filters, _ = read_filters(request.args, scope_options(register))
        overview = study_overview(session, study, current.number, latest_successful_run(session, study_id),
                                  filters=filters, register=register)
        title = report_title(study.name, current.number) + (", filtered view" if filters else "")
        number, simulated = current.number, study.synthetic
    content = overview_files(overview, title, names=[name])[name]
    stem, suffix = name.rsplit(".", 1)
    download = f"{stem}_revision{number}_filtered.{suffix}" if filters else name
    return send_file(io.BytesIO(content), mimetype=MEDIA["." + suffix], as_attachment=True,
                     download_name=simulated_name(download, simulated))


def overview_figure_views(overview):
    """The overview's small charts for the current revision, drawn now (each is a fraction of a second)."""

    views = {}
    for name, title, caption, draw in overview_charts(overview):
        views[name] = {"title": title, "caption": caption,
                       "data_uri": "data:image/png;base64," + b64encode(draw()).decode("ascii")}
    return views


def saved_figure_views(overview):
    """The charts of a stored overview (a retained report). An object saved by an earlier version that the
    chart code cannot draw gives no charts; its numbers and files are still shown."""

    try:
        return overview_figure_views(overview)
    except (KeyError, TypeError, ValueError, AttributeError):
        return {}


def overview_links(session, study_id, revision_id, run=None):
    """Download links of the newest retained report of this revision -> (links, outdated).

    links: [(label, url)] in the order CSV, figure, PDF, or None when the revision has no retained report or the
    report no longer prints what the page shows now (it keeps the text of its time). outdated says why:
    "settings" when the study's settings (declared context, Nextstrain connection, simulated-records label)
    changed after it was made; "analysis" when the page uses another detailed analysis (`run`, the newest
    successful one) than the report was made with, e.g. an earlier revision analyzed after the commit;
    "spelling" when the report was made before label spellings that differ only in letter case or spaces were
    counted together (2026-12-04; its stored overview has no "label_spellings"), with or without a merge.
    """

    report = session.scalars(select(Report).where(Report.study_id == study_id, Report.revision_id == revision_id)
                             .order_by(Report.id.desc())).first()
    if report is None:
        return None, None
    changed = session.scalar(select(func.max(StudyChange.created_at)).where(
        StudyChange.study_id == study_id, StudyChange.kind.in_(OVERVIEW_SETTINGS)))
    if changed is not None and changed > report.created_at:
        return None, "settings"
    if report.analysis_run_id is not None:  # an analysis report names its run
        other_run = run is None or run.id != report.analysis_run_id
    else:  # an overview-only report used the newest analysis finished before it was made
        other_run = run is not None and run.finished_at is not None and run.finished_at > report.created_at
    if other_run:
        return None, "analysis"
    if "label_spellings" not in (report.overview or {}):  # made before spellings were counted together
        return None, "spelling"
    urls = {item.filename: url_for("studies.artifact", study_id=study_id, artifact_id=item.id)
            for item in report_files(session, report.id)}
    return [(label, urls[name]) for name, label in OVERVIEW_FILES.items() if name in urls], None


def restore_run_page(session, study_id, run):
    """The saved results page of a run, with its result files back in the download cache (owned by the study).

    Returns (page, note): page None when the saved page cannot be rebuilt; note says what could not be restored.
    A missing or damaged retained file never takes the study page down.
    """

    import app as web

    snapshot = session.scalars(select(Artifact).where(Artifact.analysis_run_id == run.id,
                                                      Artifact.kind == "analysis_snapshot")).first()
    store = artifact_store()
    unreadable = ("The saved results page of this analysis could not be rebuilt by this version of the application; "
                  "its retained reports remain available.")
    if snapshot is None:
        return None, unreadable
    try:
        page = pickle.loads(store.get(snapshot.storage_key, snapshot.sha256))  # written by this server only
    except (ArtifactMissing, pickle.UnpicklingError, AttributeError, ImportError, EOFError, TypeError):
        return None, unreadable
    download_id = page.get("download_id")
    if not download_id:
        return page, None
    with web.RESULT_LOCK:
        cached = web.RESULT_DOWNLOADS.get(download_id)
        # An entry near the end of its lifetime is put back too: the links on the page then work for the full
        # lifetime again. (An expired entry stays in the cache until something else evicts it.)
        fresh = cached is not None and monotonic() - cached[0] < web.RESULT_DOWNLOAD_SECONDS / 2
        web.RESULT_OWNERS[download_id] = study_id
        simulated = session.get(Study, study_id).synthetic  # the label may have been set after the run
        if simulated:
            web.SIMULATED_RESULTS.add(download_id)
    if fresh:
        return page, None
    files, damaged = {}, []
    for artifact in session.scalars(select(Artifact).where(Artifact.analysis_run_id == run.id,
                                                           Artifact.kind == "result_file")):
        try:
            files[artifact.filename] = (store.get(artifact.storage_key, artifact.sha256), artifact.media_type)
        except ArtifactMissing:
            damaged.append(artifact.filename)
    web.store_result_files(files, download_id=download_id, owner=study_id, packed_already=False, simulated=simulated)
    note = (f"{len(damaged)} retained result file(s) of this analysis are missing or damaged in the file store and "
            f"cannot be downloaded ({', '.join(damaged[:5])}{' …' if len(damaged) > 5 else ''}); restore them from a "
            "backup. Everything else is shown.") if damaged else None
    return page, note


# ---------------------------------------------------------------------------------------------
# Add or update a batch
# ---------------------------------------------------------------------------------------------

# The named file fields of the batch form: (role, label, accepted extensions, several files allowed).
TABLES = ".csv,.tsv,.txt,.xlsx"
ROLE_FIELDS = [("fasta", "Individual sequences (FASTA)", ".fasta,.fa,.fna", True),
               ("metadata", "Individual-sequence metadata", TABLES, True),
               ("reference", "Reference genome (one FASTA sequence)", ".fasta,.fa,.fna", False),
               ("snv", "Pooled variant calls (table, iVar, or VCF)", TABLES + ",.vcf", True),
               ("pooled_metadata", "Pooled-sample metadata", TABLES, True),
               ("positions", "Per-position depth or A/C/G/T counts", TABLES, True),
               ("annotation", "Genome annotation (GenBank or GFF3)", ".gb,.gbk,.genbank,.gff,.gff3", False),
               ("masked_sites", "Masked sites", TABLES, False),
               ("signatures", "Documented variant profiles", TABLES, False)]


def active_files(session, study_id):
    """The scientific files that still supply records to the study (what a replacement can select)."""

    current = latest_revision(session, study_id)
    if current is None:
        return []
    try:
        state = study_state(session, artifact_store(), study_id, current.number)
    except ArtifactMissing:
        return []
    return [{"id": holder["artifact_id"], "name": holder["name"], "label": ROLE_LABELS.get(holder["role"], holder["role"]),
             "batch": holder["batch_key"], "revision": holder["revision"], "active": len(holder["active"]),
             "units": len(holder["index"]["units"])} for holder in state["holders"] if holder["active"]]


def declaration(form):
    """What a batch's scientific files are, as the form states it (keyword arguments of stage_batch), plus its
    specimen ID corrections when the form has that field (otherwise a restaged batch keeps its own)."""

    stated = {"scientific_mode": form.get("scientific_mode", "add"), "note": form.get("note", "")[:500],
              # File numbers are ASCII digits only; anything else is ignored (the preview then says what is missing).
              "replaces": [int(value) for value in form.getlist("replaces")
                           if value.isascii() and value.isdigit()],
              "reference_effect": form.get("reference_effect") or None}
    if "specimen_relabels" in form:
        stated["relabels"] = relabel_pairs(form["specimen_relabels"])  # a longer field is refused, never cut
    return stated


def batch_limits():
    import app as web

    megabytes = web.app.config["MAX_CONTENT_LENGTH"] / (1024 * 1024)
    return {"files": BATCH_MAX_FILES, "megabytes": f"{megabytes:g}",
            "analysis_megabytes": ANALYSIS_MAX_BYTES // (1024 * 1024)}


@blueprint.route("/<int:study_id>/batches/new", methods=["GET", "POST"])
@login_required
@auth.csrf_protected
def new_batch(study_id):
    with database().session() as session:
        study, role = membership_or_404(session, study_id, "uploader")
        if study.archived_at is not None:
            abort(403, auth.ARCHIVED_REFUSAL)
        namespaces = sorted(set(session.scalars(select(ImportBatch.source_namespace).where(
            ImportBatch.study_id == study_id, ImportBatch.status == "committed"))))
        in_use = active_files(session, study_id) if request.method == "GET" else []
    if request.method == "GET":
        return render_template("studies/batch_new.html", study=study, namespaces=namespaces, active_files=in_use,
                               role_fields=ROLE_FIELDS, limits=batch_limits(),
                               today=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    files = []
    fields = [("register", "register"), ("files", None), ("reference", "reference")]
    for field, role_name in fields + [(f"file_{name}", name) for name, _, _, _ in ROLE_FIELDS]:
        for upload in request.files.getlist(field):
            if upload and upload.filename:
                files.append((upload.read(), Path(upload.filename).name, role_name))
    if len(files) > BATCH_MAX_FILES:
        flash(f"A batch holds at most {BATCH_MAX_FILES} files; this one had {len(files)}. Nothing was imported: "
              "split the files over several batches.")
        return redirect(url_for("studies.new_batch", study_id=study_id))
    try:
        batch_id = stage_batch(database(), artifact_store(), study_id, current_user.id,
                               request.form.get("source_namespace", ""), request.form.get("batch_key", ""),
                               request.form.get("mode", "delta"), request.form.get("source_snapshot", "").strip(),
                               files, **declaration(request.form))
    except ValueError as error:  # for example the server is busy reading another upload
        flash(f"The batch could not be checked: {error}")
        return redirect(url_for("studies.new_batch", study_id=study_id))
    return redirect(url_for("studies.batch", study_id=study_id, batch_id=batch_id))


# ---------------------------------------------------------------------------------------------
# Keep a one-off analysis (group C): its uploaded files become one staged batch of a new study
# ---------------------------------------------------------------------------------------------

KEEP_LOCK = threading.Lock()  # one copy at a time, taken without waiting, so no server thread waits (P5)
KEEP_BUSY = ("The server is copying files into a study just now, perhaps these. Try again in a minute: if these were "
             "copied, you will be taken to their import batch.")


def kept_batch(session, name):
    """The newest one-off batch called `name` in a study of which the signed-in user is a member, or None."""

    return session.scalars(select(ImportBatch).join(Membership, Membership.study_id == ImportBatch.study_id)
                           .where(ImportBatch.batch_key == name, ImportBatch.channel == "one-off",
                                  Membership.user_id == current_user.id)
                           .order_by(ImportBatch.id.desc())).first()


def already_copied(session, batch):
    study = session.get(Study, batch.study_id)
    flash(f"These files were already copied into {study.name}. This is their import batch.")
    return redirect(url_for("studies.batch", study_id=batch.study_id, batch_id=batch.id))


SIMULATED_ONLY = ("These are simulated example files. They can go only into a new study or into one marked as "
                  "simulated, so that real and simulated records are never mixed.")


def keep_choices(session, user_id, simulated):
    """The existing studies a kept analysis may go into (C2b), as [(id, name)], and their committed source systems:
    the user is an uploader or owner, the study is not archived, and simulated files go only into a study marked as
    simulated (real files may go into one, as with the batch form)."""

    studies = session.scalars(select(Study).join(Membership, Membership.study_id == Study.id)
                              .where(Membership.user_id == user_id, Membership.role.in_(("uploader", "owner")),
                                     Study.archived_at.is_(None)).order_by(Study.name)).all()
    choices = [(study.id, study.name) for study in studies if study.synthetic or not simulated]
    namespaces = sorted(set(session.scalars(select(ImportBatch.source_namespace).where(
        ImportBatch.study_id.in_([number for number, _ in choices]), ImportBatch.status == "committed"))))
    return choices, namespaces


def chosen_study(destination):
    """The existing study of the keep form's "Keep in" (C2b): its id, name, mark and committed source systems.

    Checked again at every POST, as the batch form does: a number that is not one of the user's studies is 404,
    a viewer or an archived study 403 (the list on the page is never trusted)."""

    if not (destination.isascii() and destination.isdigit() and len(destination) <= 10
            and int(destination) <= LARGEST_ID):  # the length first: int() refuses thousands of digits
        abort(404)
    with database().session() as session:
        study, _ = membership_or_404(session, int(destination), "uploader")
        if study.archived_at is not None:
            abort(403, auth.ARCHIVED_REFUSAL)
        known = set(session.scalars(select(ImportBatch.source_namespace).where(
            ImportBatch.study_id == study.id, ImportBatch.status == "committed")))
        return {"id": study.id, "name": study.name, "synthetic": study.synthetic, "sources": known}


def keep_form(record, values=None, problem=None, refused_field=None):
    """The keep page with its form; after a refusal with the typed values, the reason and the field it is about."""

    several = bool(record["snapshot"]) and " to " in record["snapshot"]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    default_name = (f"Simulated example, {today}" if record["simulated"]
                    else f"Analysis of {record['run_at']:%Y-%m-%d}")
    values = values or {"destination": "new", "study_name": default_name, "source_namespace": "",
                        "source_snapshot": record["snapshot"] if record["snapshot"] and not several else today}
    if several and problem is None:
        problem = several_dates(record["snapshot"])
    with database().session() as session:
        choices, namespaces = keep_choices(session, current_user.id, record["simulated"])
    return render_template("studies/keep.html", record=record, values=values, problem=problem, several=several,
                           role_labels=ROLE_LABELS, choices=choices, namespaces=namespaces,
                           refused_field=refused_field)


def several_dates(snapshot):
    return (f"The register has several snapshot dates ({snapshot}), and a study takes one snapshot date per batch. "
            "Nothing was copied. Split the register by Snapshot_Date and add each part to a study with “Add or "
            "update a batch”.")


def keep_gone():
    """The same page whether the files expired, were pushed out or replaced, or belong to another account."""

    return render_template("studies/keep.html", gone=True)


@blueprint.route("/keep/<name>", methods=["GET", "POST"])
@login_required
@auth.csrf_protected
def keep(name):
    """"Keep this in my studies": the files of a one-off analysis, uploaded by this member, into a new study or
    into one of the member's studies (C2b)."""

    import app as web

    if not KEPT_NAME.fullmatch(name):
        return keep_gone()  # no database or memory lookup for a name that cannot exist
    with database().session() as session:
        done = kept_batch(session, name)
        if done is not None:
            return already_copied(session, done)
    found = web.kept_upload(name, current_user.id)
    if found is None:
        return keep_gone()
    if request.method == "GET":
        return keep_form(found[1])
    if not KEEP_LOCK.acquire(blocking=False):
        return keep_form(found[1], dict(request.form), KEEP_BUSY)
    try:
        return copy_kept_files(web, name)
    finally:
        KEEP_LOCK.release()


def copy_kept_files(web, name):
    """The POST of the keep page, with KEEP_LOCK held: every check first, then the study (a new one only when
    "A new study" was chosen), then the batch."""

    with database().session() as session:  # a submit that waited behind the copy of these files
        done = kept_batch(session, name)
        if done is not None:
            return already_copied(session, done)
    found = web.kept_upload(name, current_user.id, with_bytes=True)
    if found is None:
        return keep_gone()
    token, record, contents = found
    values = {key: request.form.get(key, "").strip() for key in ("study_name", "source_namespace", "source_snapshot")}
    values["destination"] = request.form.get("destination", "new")
    study_name, source, snapshot = values["study_name"], values["source_namespace"], values["source_snapshot"]
    target = None if values["destination"] == "new" else chosen_study(values["destination"])
    if target and record["simulated"] and not target["synthetic"]:
        return keep_form(record, values, SIMULATED_ONLY, "destination")
    if record["snapshot"] and " to " in record["snapshot"]:
        return keep_form(record, values, several_dates(record["snapshot"]))
    if target is None and not study_name:
        return keep_form(record, values, "Name the study.", "study_name")
    if not source:
        return keep_form(record, values, "Enter the source system.", "source_namespace")
    if len(source) > MAX_SOURCE:  # said here: heading_problems' own sentence also names a batch key
        return keep_form(record, values, f"The source system may have at most {MAX_SOURCE} characters.",
                         "source_namespace")
    files = [(contents[index], file_name, role) for index, file_name, role in record["files"]]
    # Against an existing study, its committed source systems: "lab-lims" beside "LAB-LIMS" is refused here.
    problems, _ = heading_problems(source, name, "delta", snapshot, files, target["sources"] if target else set())
    if problems:
        return keep_form(record, values, " ".join(problems))
    if record["snapshot"] and snapshot != record["snapshot"]:
        return keep_form(record, values, f"The register's Snapshot_Date is {record['snapshot']}. Use "
                                         f"{record['snapshot']} as the source snapshot date.", "source_snapshot")
    if target is not None:
        study_id, study_name = target["id"], target["name"]
    else:
        study_id, study_name = new_kept_study(record, study_name)
    try:
        batch_id = stage_batch(database(), artifact_store(), study_id, current_user.id, source, name, "delta",
                               snapshot, files, channel="one-off", mapping=record["mapping"])
    except Exception as error:
        if target is None:  # a refusal creates nothing (P6); an existing study is never removed
            with database().session() as session:
                # The new study was already listed during the copy: one that got another batch meanwhile stays.
                if session.scalar(select(ImportBatch.id).where(ImportBatch.study_id == study_id).limit(1)) is None:
                    session.delete(session.get(Study, study_id))
        if isinstance(error, ServerBusy):
            return keep_form(record, values, "The server is busy reading another upload. Nothing was copied; try "
                                             "again in a minute.")
        if isinstance(error, ValueError):
            return keep_form(record, values, f"The files could not be checked: {error} Nothing was copied.")
        raise
    with web.STAGED_LOCK:
        web.remove_staged(token)  # copied: a re-run of these files that ends later finds them gone
    with database().session() as session:
        status = session.get(ImportBatch, batch_id).status
    if status == "staged":
        flash(f"The files were copied into {study_name}. Check the preview and press Commit to add their records.")
    else:
        flash(f"The files were copied into {study_name}, but their records cannot be added yet: see “Fix before "
              "importing”.")
    return redirect(url_for("studies.batch", study_id=study_id, batch_id=batch_id))


def new_kept_study(record, study_name):
    """Make the new study of a kept analysis, with the user as its owner: (id, name)."""

    with database().session() as session:  # as "Create a study" on My studies
        study = Study(name=study_name[:200], description=f"Kept from a one-off analysis of "
                                                          f"{record['run_at']:%Y-%m-%d %H:%M} UTC.",
                      created_by_id=current_user.id, retention_days=settings()["default_retention_days"],
                      synthetic=record["simulated"])  # from the staged files, never from the form (P7)
        session.add(study)
        session.flush()
        session.add(Membership(study_id=study.id, user_id=current_user.id, role="owner"))
        return study.id, study.name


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
        files = [{"id": artifact.id, "name": artifact.filename, "size": artifact.size, "sha256": artifact.sha256,
                  "scientific": artifact.role in SCIENTIFIC_ROLES,
                  "label": ROLE_LABELS.get(artifact.role, "not recognized")}
                 for artifact in session.scalars(select(Artifact).where(
                     Artifact.batch_id == batch_id, Artifact.kind == "upload").order_by(Artifact.id))]
        can_upload = auth.allowed(role, "uploader") and study.archived_at is None
        # An upload that could not be stored cannot be staged again from this batch (restage_batch refuses).
        not_stored = (item.summary or {}).get("not_stored")
        can_restage = (can_upload and item.status in ("staged", "rejected", "failed") and bool(files)
                       and not not_stored)
        feed = (item.summary or {}).get("feed")  # a batch read from the study's source file: its host only
        read_from = None
        if feed:
            name = session.scalar(select(User.username).where(User.id == item.created_by_id))
            read_from = f"{feed['host']}, by " + ("the fetch command" if feed["trigger"] == "command"
                                                  else name or "a member")
        return render_template("studies/batch.html", study=study, batch=item, role=role, files=files,
                               read_from=read_from,
                               not_stored=not_stored_text(not_stored) if not_stored else None,
                               revision=revision.number if revision else None, can_upload=can_upload,
                               can_restage=can_restage, scientific_mode=stored(item.scientific_mode, "add"),
                               active_files=active_files(session, study_id) if can_restage else [],
                               not_used=NOT_USED, corrections=[pair for pair in (item.summary or {}).get("relabels")
                                                               or [] if pair[0] and pair[1]])


@blueprint.route("/<int:study_id>/batches/<int:batch_id>/restage", methods=["POST"])
@login_required
@auth.csrf_protected
def restage(study_id, batch_id):
    """"Stage these files again as ...": a new staged batch from the stored files, with another declaration."""

    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "uploader")
        batch_or_404(session, study_id, batch_id)
        if study.archived_at is not None:
            abort(403, auth.ARCHIVED_REFUSAL)
    try:
        new_id = restage_batch(database(), artifact_store(), batch_id, current_user.id, **declaration(request.form))
    except (ImportRefused, ArtifactMissing, ValueError) as error:
        flash(f"These files could not be staged again: {error}")
        return redirect(url_for("studies.batch", study_id=study_id, batch_id=batch_id))
    return redirect(url_for("studies.batch", study_id=study_id, batch_id=new_id))


@blueprint.route("/<int:study_id>/batches/<int:batch_id>/mapping", methods=["POST"])
@login_required
@auth.csrf_protected
def apply_mapping(study_id, batch_id):
    """"Apply mapping": a new staged batch from the stored files, with the register columns the form chose.

    The batch keeps what it declared about its scientific files; only the reading of the register changes.
    """

    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "uploader")
        item = batch_or_404(session, study_id, batch_id)
        if study.archived_at is not None:
            abort(403, auth.ARCHIVED_REFUSAL)
        science = (item.summary or {}).get("scientific") or {}
        declared = {"scientific_mode": stored(item.scientific_mode, "add"), "note": stored(item.correction_note, ""),
                    "replaces": science.get("replaces") or (), "reference_effect": science.get("reference_effect")}
    choices = {field: request.form.get(f"map_{field}", "").strip() for field in REGISTER_FIELDS}
    # Every field left blank chooses nothing: the earlier choices (or the source's proposal) are kept, not dropped.
    mapping = {field: column for field, column in choices.items() if column} or None
    try:
        new_id = restage_batch(database(), artifact_store(), batch_id, current_user.id, **declared, mapping=mapping)
    except (ImportRefused, ArtifactMissing, ValueError) as error:
        flash(f"The mapping could not be applied: {error}")
        return redirect(url_for("studies.batch", study_id=study_id, batch_id=batch_id))
    return redirect(url_for("studies.batch", study_id=study_id, batch_id=new_id))


@blueprint.route("/<int:study_id>/batches/<int:batch_id>/commit", methods=["POST"])
@login_required
@auth.csrf_protected
def commit(study_id, batch_id):
    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "uploader")
        batch_or_404(session, study_id, batch_id)
        if study.archived_at is not None:  # refused before the import service: the batch stays staged
            flash(auth.ARCHIVED_REFUSAL)
            return redirect(url_for("studies.batch", study_id=study_id, batch_id=batch_id))
    status, message = commit_batch(database(), artifact_store(), batch_id, current_user.id)
    if status == "committed":
        refresh_overview_report(study_id)  # exactly one per revision: a repeated request adds none
        flash(message + " The overview is updated; the detailed analysis has not been run for this revision yet.")
        return redirect(url_for("studies.study_page", study_id=study_id))
    flash(message)
    return redirect(url_for("studies.batch", study_id=study_id, batch_id=batch_id))


@blueprint.route("/<int:study_id>/batches/<int:batch_id>/discard", methods=["POST"])
@login_required
@auth.csrf_protected
def discard(study_id, batch_id):
    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "uploader")
        batch_or_404(session, study_id, batch_id)
        archived = study.archived_at is not None
    if archived:
        flash(auth.ARCHIVED_REFUSAL)
        return redirect(url_for("studies.batch", study_id=study_id, batch_id=batch_id))
    discard_batch(database(), batch_id)
    return redirect(url_for("studies.history", study_id=study_id))


@blueprint.route("/<int:study_id>/source/check", methods=["POST"])
@login_required
@auth.csrf_protected
def check_source(study_id):
    """"Check the source now": read the study's register source once, then its ticked Nextstrain build (or the
    build alone when the study has no register source); account group D. It never starts the detailed analysis."""

    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "uploader")
        if study.archived_at is not None:
            abort(403, auth.ARCHIVED_REFUSAL)
    if not sources.SOURCE_LOCK.acquire(blocking=False):  # never waits: at most one server thread reads a source
        flash(sources.SERVER_READING)
        return redirect(url_for("studies.study_page", study_id=study_id))
    try:
        checked = sources.check_register(database(), artifact_store(), study_id, trigger="button",
                                         user_id=current_user.id, allowed_hosts=settings()["source_hosts"])
        # The build after the register, inside the same lock, with its own claim and time limit.
        built = sources.check_build(database(), study_id, trigger="button", user_id=current_user.id,
                                    allowed_hosts=settings()["source_hosts"])
    finally:
        sources.SOURCE_LOCK.release()
    if checked.result != "none" or built.result == "none":
        flash(checked.sentence)
    if built.result != "none":
        flash(built.sentence)
    return redirect(url_for("studies.study_page", study_id=study_id))


def refresh_overview_report(study_id):
    """Freeze the overview of the newest revision as a retained report, once (numbers never change afterwards)."""

    return freeze_overview_report(database(), artifact_store(), study_id)


# ---------------------------------------------------------------------------------------------
# Detailed analysis of one revision (the existing pipeline on that revision's active inputs)
# ---------------------------------------------------------------------------------------------

@blueprint.route("/<int:study_id>/analysis", methods=["POST"])
@login_required
@auth.csrf_protected
def analysis(study_id):
    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "uploader")
        if study.archived_at is not None:
            abort(403, auth.ARCHIVED_REFUSAL)
    status, message = run_detailed_analysis(study_id, current_user.id)
    flash(message)
    return redirect(url_for("studies.study_page", study_id=study_id))


def run_detailed_analysis(study_id, user_id, number=None):
    """Run the existing analysis on the active inputs of one revision; returns (status, message).

    `number` selects an earlier revision (tests and the command line; the page always runs the newest). A run of
    a revision that was analyzed before reuses that run's stored settings, so a re-run reads the same inputs
    with the same settings. Status "not-run" means nothing was started (no revision, or no scientific files:
    a register-only study is a normal state, not a failed analysis). Every failure after that is recorded on
    the run and leaves the last successful analysis (and its reports) in place.
    """

    import app as web

    db, store = database(), artifact_store()
    with db.session() as session:
        study = session.get(Study, study_id)
        if study.archived_at is not None:  # the web route and the command line both end here
            return "not-run", auth.ARCHIVED_REFUSAL
        revision = revision_by_number(session, study_id, number) if number else latest_revision(session, study_id)
        if revision is None:
            return "not-run", (f"This study has no revision {number}." if number
                               else "Import a batch before running the detailed analysis.")
        number, synthetic = revision.number, study.synthetic
        try:
            files, problems, manifest = assemble(session, store, study_id, number)
        except ArtifactMissing as error:
            files, manifest = [], None
            problems = [f"A retained input file could not be read back ({error}). Restore it from a backup."]
        except Exception as error:  # noqa: BLE001 - recorded on a failed run, never an error page
            files, manifest = [], None
            problems = [f"The inputs of revision {number} could not be put together ({type(error).__name__}: "
                        f"{error}). Nothing was analyzed; please report this message."]
        if manifest is not None and not manifest["units_used"] and not problems:
            return "not-run", NO_INPUTS
        earlier = [run.parameters.get("settings") for run in session.scalars(
            select(AnalysisRun).where(AnalysisRun.study_id == study_id, AnalysisRun.revision_id == revision.id)
            .order_by(AnalysisRun.id)) if (run.parameters or {}).get("settings")]
        values = earlier[0] if earlier else web.default_values({})
        register = register_at(session, study_id, number)
        register["snapshot"] = scope_snapshot(source_snapshots(session, study_id, number), register["table"])
        # What the run's own files (overview CSV and figure, summary JSON, PDF report, workbook) print about
        # where the data come from: this study and revision, not "an uploaded snapshot".
        provenance = study_provenance(session, study, number, number, len(register["table"]))
        provenance["nextstrain"] = study_nextstrain(study, register["table"], build_ticked(session, study_id))
        version = code_version()
        digest = manifest["inputs_digest"] if manifest else None
        if manifest is not None:
            manifest.update(settings=values, code_version=version)
        run = AnalysisRun(study_id=study_id, revision_id=revision.id, status="running", code_version=version,
                          triggered_by_id=user_id, parameters={"settings": values, "inputs_sha256": digest},
                          input_manifest=manifest, inputs_digest=digest)
        session.add(run)
        session.flush()
        run_id = run.id
    if problems:
        return finish_failed(run_id, shortened(problems))
    size = sum(len(content) for content, _, _ in files)
    if len(files) > ANALYSIS_MAX_FILES or size > ANALYSIS_MAX_BYTES:
        return finish_failed(run_id, f"The inputs of revision {number} ({len(files)} files, "
                             f"{size / 1024 / 1024:.1f} MB) are more than one detailed analysis reads on this server "
                             f"({ANALYSIS_MAX_FILES} files, {ANALYSIS_MAX_BYTES // 1024 // 1024} MB). Nothing is "
                             "wrong with the data; the overview is not affected.")
    page, outcome = web.new_page(), {}
    try:
        uploads = [(FileStorage(stream=io.BytesIO(content), filename=name), role) for content, name, role in files]
        token = web.stage_uploads(uploads, synthetic="study" if synthetic else None, max_files=ANALYSIS_MAX_FILES,
                                  max_bytes=ANALYSIS_MAX_BYTES)
        item = web.staged_item(token)
        try:
            review = web.review_dataset(item["files"], item["inspections"], {}, key_choices(files, manifest), {})
            if not review["ready"]:
                return finish_failed(run_id, "The combined inputs did not pass review: "
                                     + shortened(review["problems"]))
            thresholds, date_window, error = web.check_settings(values)
            if error:
                return finish_failed(run_id, f"The stored analysis settings were refused: {error}")
            with web.run_folder() as folder:
                paths, names = web.prepare_inputs(item["files"], review, folder, {})
                # result_owner: the result files belong to the study from the moment they are cached.
                page.update(input_notes=names.pop("_notes", []), import_details=web.import_details(review, names),
                            synthetic_source=synthetic, register_override=register, analysis_plan=review["analyses"],
                            result_owner=study_id, overview_provenance=provenance)
                web.run_analyses(paths, names, values, thresholds, date_window, folder, page, outcome=outcome)
        finally:
            with web.STAGED_LOCK:
                web.remove_staged(token)
        problem = run_problem(page, had_sequences="fasta" in paths)
        if problem:
            return finish_failed(run_id, problem)
        return persist_run(study_id, run_id, number, page, outcome.get("result"))
    except Exception as error:  # noqa: BLE001 - recorded on the run; the earlier analysis stays in place
        return finish_failed(run_id, f"{type(error).__name__}: {error}")


def run_problem(page, had_sequences):
    """Why a finished pipeline call counts as a failed run, or None.

    A run fails when the integrated analysis reported an error, or when sequences were among the inputs and their
    comparison did not complete. Optional steps that failed on their own do not fail the run (they are listed).
    """

    if page.get("server_busy"):
        return "Another analysis was running on this server; try again in a minute."
    if page.get("integrated_error"):
        return page["integrated_error"]
    if had_sequences and not page.get("analysis_complete"):
        return page.get("error") or "The comparison of the individual sequences did not complete."
    if not page.get("download_id") or not (page.get("dashboard") or page.get("analysis_complete")):
        return page.get("error") or "The analysis produced no results."
    return None


def finish_failed(run_id, message):
    with database().session() as session:
        run = session.get(AnalysisRun, run_id)
        run.status, run.error, run.finished_at = "failed", message[:4000], datetime.now(timezone.utc)
    return "failed", "The detailed analysis failed; the last successful analysis is still shown. " + message[:300]


def run_overview_files(files, overview, title):
    """{name: bytes}: the run's overview files rebuilt from the study overview `overview` (only names the run has).

    The pipeline wrote them from the register alone; a study links pooled specimens with their source system in
    view and states the run's finish time, so the run's CSV, figure and summary JSON (which the PDF report and
    the workbook read) are replaced by the study's version of the same overview.
    """

    from genomics.report_exports import SUMMARY_NAME, plain

    rebuilt = overview_files(overview, title, names=(TABLE_NAME, FIGURE_FILE))
    changed = {name: content for name, content in rebuilt.items() if name in files}
    if SUMMARY_NAME in files:
        summary = json.loads(files[SUMMARY_NAME].decode("utf-8"))
        if summary.get("surveillance"):
            summary["surveillance"] = export_summary(overview)
            changed[SUMMARY_NAME] = json.dumps(summary, default=plain, indent=1).encode("utf-8")
    return changed


SIMULATED_RECORDS = "Simulated study records (not real surveillance data)"


def simulated_provenance(content):
    """provenance.csv (bytes) with a first row saying that a simulated study's records are simulated."""

    table = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
    row = pd.DataFrame([{"Category": "Data source", "Field": "Simulated records", "Value": SIMULATED_RECORDS}])
    return pd.concat([row, table], ignore_index=True).to_csv(index=False).encode("utf-8")


def persist_run(study_id, run_id, number, page, result):
    """Keep the run's files, its results page, and a frozen report in durable storage."""

    import app as web
    from genomics.report_exports import PDF_NAME, SUMMARY_NAME, XLSX_NAME, build_from_stored

    with web.RESULT_LOCK:
        stored = dict(web.RESULT_DOWNLOADS[page["download_id"]][1])
    files = {name: zlib.decompress(content) for name, (content, _) in stored.items()}
    web.RESULT_OWNERS[page["download_id"]] = study_id
    store = artifact_store()
    with database().session() as session:
        run = session.get(AnalysisRun, run_id)
        ids = analyzed_ids(result) if result else {"sequences": set(), "pooled_specimens": set(),
                                                   "pooled_libraries": set(), "pooled_specimen_column": False}
        run.analyzed = {key: sorted(value) if isinstance(value, set) else value for key, value in ids.items()}
        # Optional steps that failed on their own: kept with the run and listed in the history.
        run.parameters = {**run.parameters, "failed_steps": list((result or {}).get("failed_steps", []))}
        run.status, run.finished_at = "succeeded", datetime.now(timezone.utc)
        session.flush()
        study = session.get(Study, study_id)
        overview = study_overview(session, study, number, run)
        # One report, one overview: the run's own overview files are replaced by the study overview (pooled links
        # resolved with their source system, the run's finish time), so every file of the report agrees.
        changed = run_overview_files(files, overview, report_title(study.name, number, detailed=True))
        if study.synthetic and "provenance.csv" in files:
            changed["provenance.csv"] = simulated_provenance(files["provenance.csv"])
        files.update(changed)
        web.store_result_files({name: (content, stored[name][1]) for name, content in files.items()},
                               download_id=page["download_id"], owner=study_id, simulated=study.synthetic)
        reports = {}
        if SUMMARY_NAME in files:
            for name in (PDF_NAME, XLSX_NAME):
                reports[name], _ = build_from_stored(name, files.get)
        for name, content in files.items():
            save_artifact(session, store, study_id, name, content, "result_file", run_id=run_id)
        snapshot = pickle.dumps({key: page.get(key) for key in SNAPSHOT_KEYS}, protocol=pickle.HIGHEST_PROTOCOL)
        save_artifact(session, store, study_id, "results_page.pickle", snapshot, "analysis_snapshot", run_id=run_id)
        extra = dict(reports)
        if SUMMARY_NAME in files:
            extra[SUMMARY_NAME] = files[SUMMARY_NAME]
        create_overview_report(session, store, study, number, overview, run=run, extra_files=extra)
    return "succeeded", f"Detailed analysis completed for revision {number}."


# ---------------------------------------------------------------------------------------------
# History, specimens, reports, files, members
# ---------------------------------------------------------------------------------------------

SEARCH_LIMIT = 50  # specimens listed by one history search (the page says when there are more)


@blueprint.route("/<int:study_id>/history")
@login_required
def history(study_id):
    with database().session() as session:
        study, role = membership_or_404(session, study_id)
        interrupt_stale_runs(session, study_id)
        batches = session.scalars(select(ImportBatch).where(ImportBatch.study_id == study_id)
                                  .order_by(ImportBatch.id.desc())).all()
        revisions = {revision.id: revision.number for revision in session.scalars(
            select(DatasetRevision).where(DatasetRevision.study_id == study_id))}
        runs = session.scalars(select(AnalysisRun).where(AnalysisRun.study_id == study_id)
                               .order_by(AnalysisRun.id.desc())).all()
        members = session.execute(select(User.username, Membership.role).join(Membership, Membership.user_id == User.id)
                                  .where(Membership.study_id == study_id).order_by(User.username)).all()
        search = request.args.get("specimen", "").strip()
        earlier = {}  # {specimen id: an earlier ID that matches the search} (a corrected specimen ID)
        for _, specimen_id, old in undone_corrections(session, study_id, 0)[1] if search else []:
            if search.casefold() in old.casefold():
                earlier.setdefault(specimen_id, old)
        # icontains: the database ignores letter case (ILIKE on PostgreSQL, lower() on both sides on SQLite), so
        # "sp01" finds SP01 on PostgreSQL too (its LIKE tells letter case apart; SQLite's does not for A to Z, so
        # nothing changes there).
        matching = select(Specimen).where(Specimen.study_id == study_id, or_(
            Specimen.external_id.icontains(search), Specimen.id.in_(sorted(earlier))))
        found = session.scalars(matching.order_by(Specimen.external_id).limit(SEARCH_LIMIT)).all() if search else []
        total = session.scalar(select(func.count()).select_from(matching.subquery())) if search else 0
        current = latest_revision(session, study_id)
        return render_template("studies/history.html", study=study, role=role, batches=batches, revisions=revisions,
                               runs=runs, reports=reports_of(session, study_id), members=members, search=search,
                               found=found, found_total=total, earlier=earlier, limits=batch_limits(),
                               analysis_files=ANALYSIS_MAX_FILES, current=current.number if current else None)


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
        # The same ID in another source system of the study is another specimen: named, so the two are not confused.
        twins = session.scalars(select(Specimen).where(
            Specimen.study_id == study_id, Specimen.external_id == item.external_id, Specimen.id != item.id)
            .order_by(Specimen.source_namespace)).all()
        return render_template("studies/specimen.html", study=study, specimen=item, versions=versions, twins=twins,
                               earlier_ids=earlier_ids(session, study_id, item.id))


@blueprint.route("/<int:study_id>/reports/<int:report_id>")
@login_required
def report(study_id, report_id):
    with database().session() as session:
        study, role = membership_or_404(session, study_id)
        item = session.get(Report, report_id)
        if item is None or item.study_id != study_id:
            abort(404)
        number = session.scalar(select(DatasetRevision.number).where(DatasetRevision.id == item.revision_id))
        run = session.get(AnalysisRun, item.analysis_run_id) if item.analysis_run_id else None
        current = latest_revision(session, study_id)
        return render_template("studies/report.html", study=study, report=item, revision=number, run=run,
                               files=report_files(session, report_id), current=current.number if current else None,
                               figure_views=saved_figure_views(item.overview),
                               # an overview-only report shows what its own files print (studies.reports)
                               overview=overview_only(item.overview) if item.kind == "overview" else item.overview)


@blueprint.route("/<int:study_id>/files/<int:artifact_id>")
@login_required
def artifact(study_id, artifact_id):
    with database().session() as session:
        study, _ = membership_or_404(session, study_id)
        item = session.get(Artifact, artifact_id)
        if item is None or item.study_id != study_id or item.kind == "analysis_snapshot":
            abort(404)
        try:
            content = artifact_store().get(item.storage_key, item.sha256)
        except ArtifactMissing:
            abort(410, "This retained file is missing or damaged in the artifact store; restore it from a backup.")
        # A result or report file of a study of simulated records is named SIMULATED_ (uploaded inputs keep theirs).
        name = Path(item.filename).name
        return send_file(io.BytesIO(content), mimetype=item.media_type, as_attachment=True,
                         download_name=simulated_name(name, study.synthetic and item.kind != "upload"))


@blueprint.route("/<int:study_id>/members", methods=["POST"])
@login_required
@auth.csrf_protected
def members(study_id):
    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "owner")
        user = auth.find_user(session, request.form.get("username", ""))
        role = request.form.get("role", "viewer")
        if study.archived_at is not None:
            flash(auth.ARCHIVED_REFUSAL)
        elif user is None or role not in auth.RANK:
            flash("Unknown user name or role. Accounts are created by the server administrator.")
        elif role != "owner" and auth.only_owner(session, study_id, user):
            flash(f"{user.username} is the only owner of this study. Make another member owner first; a study "
                  "always keeps at least one owner.")
        else:
            existing = session.scalars(select(Membership).where(Membership.study_id == study_id,
                                                                Membership.user_id == user.id)).first()
            if existing is None:
                session.add(Membership(study_id=study_id, user_id=user.id, role=role))
            else:
                existing.role = role
            flash(f"{user.username} is now {role} of this study.")
    return redirect(url_for("studies.history", study_id=study_id))


# ---------------------------------------------------------------------------------------------
# Study settings (owners): declared context, Nextstrain connection, register source file, simulated-records
# label, retention
# ---------------------------------------------------------------------------------------------

def record_change(session, study, kind, before, after):
    """Keep one row of the settings history: who changed what, from which value to which."""

    session.add(StudyChange(study_id=study.id, user_id=current_user.id, kind=kind, before=before, after=after))


def save_settings(session, study, form, upload):
    """Apply one section of the settings form; returns the sentence shown afterwards.

    Reports made earlier keep the values of their time (each stores its own overview); only the study page
    and the reports made from now on use the new values.
    """

    section = form.get("section")
    if section == "context":
        before, after = stored(study.context, {}), study_settings.context_from(form)
        if before == after:
            return "Nothing changed."
        study.context = after or None
        record_change(session, study, "context", before, after)
        return ("The declared context was saved. The study page and the reports made from now on use it; earlier "
                "reports keep the context of their time.")
    if section == "nextstrain":
        current = stored(study.nextstrain, {})
        text = upload.read().decode("utf-8-sig", errors="replace") if upload and upload.filename else ""
        connection, problem = study_settings.connection_from(form, text, current)
        if problem:
            return f"Not saved. {problem}"
        return save_nextstrain(session, study, form, current, connection)
    if section == "retention":
        days, problem = study_settings.retention_from(form)
        if problem:
            return f"Not saved. {problem}"
        if days == study.retention_days:
            return "Nothing changed."
        record_change(session, study, "retention", {"retention_days": study.retention_days}, {"retention_days": days})
        study.retention_days = days
        return "The retention period was recorded. Nothing is deleted automatically when it passes."
    if section == "source":
        return save_source(session, study, form)
    return "Nothing changed."


def save_nextstrain(session, study, form, current, connection):
    """The Nextstrain connection, and whether its build's public file is read (account group D, step D4b).

    Ticking the box makes the "nextstrain" source row; unticking it, or removing the connection, deletes it. The
    tick is recorded with the connection (kind "nextstrain": the overview then prints another sentence about the
    link); the label field as kind "nextstrain_label", which no overview prints. The date the owner supplied the
    build details changes only when those details change.
    """

    row = sources.source_row(session, study.id, "nextstrain")
    reading = connection is not None and form.get("read_build") == "on"
    old_field = (row.label_field or "") if row is not None else ""
    new_field = form.get("build_field", "").strip()[:study_settings.MAX_TEXT] if reading else ""
    old_link, new_link = study_settings.connection_summary(current), study_settings.connection_summary(connection)
    before = {**old_link, **({"read_public_file": True} if row is not None else {})}
    after = {**new_link, **({"read_public_file": True} if reading else {})}
    now = datetime.now(timezone.utc)
    # The build is read only while the member who keeps its row is an active owner. An owner who saves the ticked
    # form becomes that member in the same save, whatever else it changes: "read at the next check" is then true.
    takes_over = reading and row is not None and not sources.active_owner(session, study.id, row.updated_by_id)
    if takes_over:
        row.updated_by_id, row.updated_at = current_user.id, now
    if before == after and old_field == new_field:
        return sources.TAKEN_OVER if takes_over else "Nothing changed."
    if old_link != new_link:
        study.nextstrain = {**connection, "updated_at": now.isoformat(timespec="seconds")} if connection else None
    if before != after:
        record_change(session, study, "nextstrain", before, after)
    if old_field != new_field:
        record_change(session, study, "nextstrain_label", {"label_field": old_field} if old_field else {},
                      {"label_field": new_field} if new_field else {})
    if not reading:
        if row is not None:
            session.delete(row)
    elif row is None or row.address != connection["url"] or old_field != new_field:
        if row is None:
            row = StudySource(study_id=study.id, kind="nextstrain")
            session.add(row)
        row.address, row.label_field = connection["url"], new_field or None
        row.updated_by_id, row.updated_at = current_user.id, now
        sources.forget_checks(row)  # an earlier read, and a read still running, say nothing about the new values
    if connection is None:
        return "The Nextstrain connection was removed."
    if reading:
        return "The Nextstrain connection was saved. The build is read at the next check."
    return "The Nextstrain connection was saved. It is a link: no data are sent to or fetched from the build."


def save_source(session, study, form):
    """The register's file link (account group D). Recorded as kind "source", which no overview prints."""

    row = sources.source_row(session, study.id)
    values, problem = sources.source_from(form, settings()["source_hosts"],
                                          sources.committed_sources(session, study.id),
                                          [role for role, *_ in ROLE_FIELDS])
    if problem:
        return f"Not saved. {problem}"
    if values is None:
        if row is None:
            return "Nothing changed."
        record_change(session, study, "source", sources.source_summary(row), {})
        session.delete(row)
        return sources.REMOVED
    if row is not None and all(getattr(row, key) == value for key, value in values.items()):
        if sources.active_owner(session, study.id, row.updated_by_id):
            return "Nothing changed."
        row.updated_by_id, row.updated_at = current_user.id, datetime.now(timezone.utc)
        return sources.TAKEN_OVER
    before = sources.source_summary(row)
    if row is None:
        row = StudySource(study_id=study.id, kind="register")
        session.add(row)
    for key, value in values.items():
        setattr(row, key, value)
    row.updated_by_id, row.updated_at = current_user.id, datetime.now(timezone.utc)
    sources.forget_checks(row)  # a check that is still running writes nothing on the new values
    record_change(session, study, "source", before, sources.source_summary(row))
    return sources.SAVED


@blueprint.route("/<int:study_id>/settings", methods=["GET", "POST"])
@login_required
@auth.csrf_protected
def study_settings_page(study_id):
    """The owner's settings of one study, with the history of every change made to them."""

    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "owner")
        if request.method == "POST":
            if study.archived_at is not None:
                flash("The study is archived (read-only); its settings can no longer be changed.")
            else:
                flash(save_settings(session, study, request.form, request.files.get("included_file")))
            return redirect(url_for("studies.study_settings_page", study_id=study_id))
        rows = session.execute(select(StudyChange, User.username).outerjoin(User, User.id == StudyChange.user_id)
                               .where(StudyChange.study_id == study_id).order_by(StudyChange.id.desc())).all()
        changes = [{"when": change.created_at, "user": username or "unknown", "kind": change.kind,
                    "lines": study_settings.change_lines(change.before, change.after)} for change, username in rows]
        source = sources.source_row(session, study_id)
        files = {item["role"]: item["address"] for item in (source.files or [])} if source else {}
        return render_template("studies/settings.html", study=study, context=stored(study.context, {}),
                               link=stored(study.nextstrain, {}), changes=changes, options=study_settings,
                               source=source, source_host=sources.host_of(source.address) if source else None,
                               file_fields=ROLE_FIELDS, source_files=files,
                               file_hosts=sorted({sources.host_of(address) for address in files.values()}),
                               source_saved=sources.saved_by(session, source) if source else None,
                               build=sources.source_row(session, study_id, "nextstrain"))


@blueprint.route("/<int:study_id>/synthetic", methods=["POST"])
@login_required
@auth.csrf_protected
def mark_synthetic(study_id):
    """Label the study as holding simulated records. The label can be set, never removed: a study that holds
    simulated records must not be presentable as real data later."""

    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "owner")
        if study.archived_at is not None:  # the same rule as the settings form
            flash("The study is archived (read-only); its settings can no longer be changed.")
            return redirect(url_for("studies.study_settings_page", study_id=study_id))
        if not study.synthetic:
            study.synthetic = True
            record_change(session, study, "synthetic", {"synthetic": False}, {"synthetic": True})
    import app as web
    with web.RESULT_LOCK:  # the open result links of the study's runs are named SIMULATED_ from now on
        web.SIMULATED_RESULTS.update(key for key, owner in web.RESULT_OWNERS.items() if owner == study_id)
    flash("The study is now labeled as simulated records on its pages and in new reports. This label stays.")
    return redirect(url_for("studies.study_settings_page", study_id=study_id))


@blueprint.route("/<int:study_id>/archive", methods=["POST"])
@login_required
@auth.csrf_protected
def archive(study_id):
    with database().session() as session:
        study, _ = membership_or_404(session, study_id, "owner")
        if study.archived_at is not None:  # a second request (a stale page) keeps the recorded time
            flash("The study is already archived; nothing changed.")
            return redirect(url_for("studies.study_page", study_id=study_id))
        study.archived_at = datetime.now(timezone.utc)
    flash("The study is archived: it stays readable and accepts no more imports. Nothing was deleted.")
    return redirect(url_for("studies.study_page", study_id=study_id))

