"""Render the real pages with Flask's test client and save them for the style checks (test tooling only).

Usage (Git Bash, from anywhere; MAFFT on PATH for the results pages):
    export PATH="/c/Tools/mafft-win:$PATH"
    .venv/Scripts/python.exe -B frontend/checks/render_pages.py <repository folder> <output folder>

It imports the application of <repository folder> read-only (through validation/local_ui_preview.py, which only
uses synthetic fixtures and never calls NCBI, PubTator, GeoNames or Claude). The application is never changed and
never imports this file. Everything it writes goes to <output folder>: pages/<name>.html, chartdata/<id>/<name>.json
(the chart files a results page fetches), pages/index.json, and tmp/ (the TEMP folder of this run, where the app
stages uploads). The saved-study pages use a temporary SQLite database in tmp/; the signing key is the app's own
random per-process key (SECRET_KEY is left unset), so it is never stored. The Google sign-in settings used for
the sign-in page are made-up test words, not real credentials; Google is never contacted. A local .env file is
never read (see below), and the environment is set as in .claude/specs/run_tests.sh.

Build step 3 added the other states of the pages it restyles (59 pages in all; pages/index.json says how each was
made): the upload page in each mode, with the info notice and with an error; review pages with problems, with a
missing file and with the server busy; the system status page (the diagnostics answer made-up results, nothing is
contacted); the publication review's cost confirmation, its running page (it refreshes itself; the run is never
started) and its applied state; a results page with the enrichment report; the legacy pages with an error and with
a result; sign-in with an error and inside the wait; my studies without a study; a saved study, a batch and the
history as a viewer and as an uploader. The two before/after tables of the publication review get one stress row
(a zero and missing values; see with_zero_and_missing), because no synthetic example changes a pair.

Group C (keeping a one-off analysis) added the results box in each state (ready, ready for the simulated example,
visitor, not uploaded by this account, after a publication review, files removed during the run) and the keep page
(the form, the simulated example, the list of the member's own studies, several snapshot dates, a refusal, gone);
see keep_pages. The "files removed during the run" state replaces the app's run_analyses with one that removes the
set at its end, as tests/test_keep_in_study.py does.

Group D (a saved study that reads its register from a file link) added 11 pages of a second, simulated study; see
source_pages: the study header's source lines not checked yet, after an import (with the button's sentence), the
same file again, a refused file, a file that could not be read, as a viewer, with a former owner, archived; the
settings form with the saved source; the batch page with "Read from"; History. The reader is replaced by a fake that
returns the repository's synthetic register (nothing is fetched; files.example.org is a made-up host).

Group D, second half (the collaborator's Nextstrain build) added 6 pages of a third simulated study; see build_pages:
the study page with the link saved and the box not ticked (no box), ticked and not read yet, the first read failed,
read (the closed box with the synthetic build's labels), read before and the last read failed, and the settings form
with the box ticked. The reader is replaced by a fake that returns tests/fixtures/nextstrain/synthetic_build.json
(nothing is fetched; nextstrain.example.org is a made-up host). A rendered page cannot show the box open: that is
a browser state.

Group D, files for the detailed analysis (step D3b) added 4 pages of a fourth simulated study; see files_pages: the
settings form with a register and two further file addresses saved (their block is closed until opened), the study
page after one check imported the synthetic pooled register with its variant and depth files, that batch's page,
and the study page after a check where one file could not be read. The reader is replaced by a fake that returns the
repository's synthetic files (nothing is fetched; the hosts are made-up example.org names).
"""
import io
import json
import os
import re
import sys
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

REPO = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
TMP = OUT / "tmp"
TMP.mkdir(parents=True, exist_ok=True)

# The environment of .claude/specs/run_tests.sh: keys blank, AI off, saved studies and Google sign-in unset.
os.environ.update(TEMP=str(TMP), TMP=str(TMP), TMPDIR=str(TMP), ANTHROPIC_API_KEY="", GEONAMES_USERNAME="",
                  AI_ENRICHMENT_ENABLED="false")
for name in ("STUDY_DATABASE_URL", "STUDY_ARTIFACT_DIR", "STUDIES_ENABLED", "RENDER", "NEXTSTRAIN_DATASET_URL",
             "SSO_GOOGLE_CLIENT_ID", "SSO_GOOGLE_CLIENT_SECRET", "SSO_REDIRECT_BASE", "SSO_INVITED_EMAILS",
             "PASSWORD_SIGN_IN", "SECRET_KEY"):
    os.environ.pop(name, None)
tempfile.tempdir = None  # read TEMP again
sys.path[:0] = [str(REPO), str(REPO / "validation"), str(REPO / "tests")]

import literature.config  # noqa: E402

# The app reads an optional local .env on demand (literature/config.py); a developer's settings must not reach
# these pages, so it is pointed at a file that does not exist.
literature.config.ENV_FILE = TMP / "no-local-settings.env"

import local_ui_preview as preview  # noqa: E402  (imports app.py)

web, app = preview.web, preview.app
PAGES = OUT / "pages"
PAGES.mkdir(parents=True, exist_ok=True)
INDEX = {}
GOOGLE_TEST_SETTINGS = {"SSO_GOOGLE_CLIENT_ID": "render-check-client", "SSO_GOOGLE_CLIENT_SECRET": "render-check",
                        "SSO_REDIRECT_BASE": "http://127.0.0.1:5058"}


def save(name, response, how, client=None):
    html = response.get_data(as_text=True)
    (PAGES / f"{name}.html").write_text(html, encoding="utf-8")
    INDEX[name] = {"how": how, "status": response.status_code, "bytes": len(html.encode()),
                   "chart_data": save_chart_data(html, client or app.test_client())}
    return html


def save_chart_data(html, client):
    """Every chart file a results page may fetch, saved under the app's own URL shape. A saved study's results
    are answered only to a member, so the page's own (signed-in) client fetches them."""
    saved = []
    for download_id in sorted(set(re.findall(r'data-results="([^"]+)"', html))):
        item = web.RESULT_DOWNLOADS.get(download_id)
        for stored in (item[1] if item else []):
            if stored.startswith(web.CHART_PREFIX) and stored.endswith(".json"):
                name = stored[len(web.CHART_PREFIX):]
                response = client.get(f"/results/{download_id}/chart-data/{name}")
                target = OUT / "chartdata" / download_id / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(response.get_data())
                saved.append(f"{download_id}/{name}:{response.status_code}")
    return saved


def quiet(call, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return call(*args, **kwargs)


def one_off_pages(client):
    save("upload", client.get("/"), "GET /")
    save("upload_pooled", quiet(client.post, "/back", data={"target": "upload", "intended_mode": "pooled"}),
         "POST /back target=upload intended_mode=pooled")
    for state in ("individual", "pooled", "combined", "auto"):
        _, folder, names, mode = preview.REVIEW_STATES[state]
        token = preview.stage(names, folder, enrich=False)
        save(f"review_{state}", quiet(client.post, "/review", data={"token": token, "intended_mode": mode}),
             f"POST /review with the preview's staged '{state}' files")
    for state in ("combined", "pooled", "individual", "sprint4"):
        save(f"results_{state}", quiet(client.get, f"/preview/results/{state}"),
             f"GET /preview/results/{state} (the real analysis of the synthetic example)")


# Build step 3 (increment 5): the other states of the upload and review steps and the system status page.
def more_workflow_pages(client):
    for mode in ("individual", "combined"):
        save(f"upload_{mode}", quiet(client.post, "/back", data={"target": "upload", "intended_mode": mode}),
             f"POST /back target=upload intended_mode={mode}")
    save("upload_info", quiet(client.post, "/back", data={"target": "review", "intended_mode": "auto",
                                                          "previous_file": ["synthetic_pooled_snvs.csv",
                                                                            "synthetic_reference.fasta"]}),
         "POST /back target=review with two previous_file names and no staged files (the info notice)")
    save("upload_error", quiet(client.post, "/review", data={"intended_mode": "auto"}),
         "POST /review without a file (the error box)")
    # A review with problems: one file the application does not recognize, and one mode that misses its files.
    odd = TMP / "odd_files"
    odd.mkdir(exist_ok=True)
    (odd / "freezer_inventory.csv").write_text("Box,Shelf,Comment\nA1,3,synthetic row\nA2,4,second row\n",
                                               encoding="utf-8")
    token = preview.stage(["freezer_inventory.csv"], odd, enrich=False)
    save("review_problems", quiet(client.post, "/review", data={"token": token, "intended_mode": "auto"}),
         "POST /review with one staged synthetic CSV that is no recognized input (freezer_inventory.csv)")
    token = preview.stage(["synthetic_individual_metadata.csv"], preview.INTEGRATED, enrich=False)
    save("review_missing", quiet(client.post, "/review", data={"token": token, "intended_mode": "individual"}),
         "POST /review intended_mode=individual with the metadata CSV alone (the FASTA is missing)")
    _, folder, names, mode = preview.REVIEW_STATES["combined"]
    token = preview.stage(names, folder, enrich=False)
    web.ANALYSIS_SLOT.acquire()  # another analysis "is running": POST /run answers with the review and a notice
    try:
        save("review_busy", quiet(client.post, "/run", data={"token": token, "intended_mode": mode}),
             "POST /run while the one analysis slot is taken (the server-busy notice on the review page)")
    finally:
        web.ANALYSIS_SLOT.release()
    # The system status page: the three diagnostics answer made-up results, so nothing is contacted.
    checked = {"mafft": {"status": "Available", "message": "MAFFT was found on this computer.",
                         "version": "v7.526 (synthetic check)"},
               "geonames": {"status": "Not configured", "message": "No GeoNames account is set up (synthetic check)."},
               "pubtator": {"status": "Reachable", "message": "PubTator3 answered (synthetic check)."}}
    with patch.object(web, "get_system_status", return_value=(checked, False)):
        save("system_status", client.post("/system-status"),
             "POST /system-status with the diagnostics replaced by made-up results (nothing contacted)")
        configured = {"status": "Configured", "message": "A key is set (synthetic check; no key is used)."}
        with patch.object(web, "ai_status", return_value=configured), \
                patch.object(web, "check_claude", return_value={"status": "Not checked",
                                                                "message": "Synthetic check: nothing was sent."}):
            save("system_status_claude", client.post("/system-status/claude", data={"access_code": ""}),
                 "POST /system-status/claude with Claude shown as configured and its check replaced (no request)")


def publication_pages(client):
    form = {"enrich": "on", "enrich_shown": "1", "intended_mode": "individual"}
    for state, action in (("before", "/review"), ("one-publication", "/enrich/start"),
                          ("no-publication", "/enrich/start"), ("eligible", "/enrich/start")):
        token = preview.stage(preview.FILES, preview.FIXTURES, enrich=True)
        preview.PREVIEW_TOKENS[token] = "one-publication" if state == "before" else state
        save(f"publication_{state.replace('-', '_')}", quiet(client.post, action, data={**form, "token": token}),
             f"POST {action} for the preview state '{state}' (invented articles, offline mock)")
    save("publication_proposals", quiet(client.get, "/preview/sprint4/eligible/proposals"),
         "GET /preview/sprint4/eligible/proposals (offline mock answers, no Claude call)")


def literature_token(page):
    return re.search(r'action="/literature/analyze"[^>]*>\s*<input type="hidden" name="token" value="([^"]+)"',
                     page).group(1)


def review_form(page):
    """The fields of the proposal form (#review-form) with every proposal approved where it can be."""
    form = re.search(r'<form method="post" id="review-form" action="([^"]+)">(.*?)</form>', page, re.S)
    data = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', form.group(2)))
    for name in set(re.findall(r'name="(review_[^"]+)"', form.group(2))):
        values = re.findall(rf'name="{re.escape(name)}" value="([^"]+)"', form.group(2))
        data[name] = "approve" if "approve" in values else values[0]
    return form.group(1), data


def with_zero_and_missing(real):
    """The real before/after screening table with its first row shown as changed and holding a zero and missing
    values: a stress input for the two tables that print them (a zero must print 0, a missing value the dash).
    The synthetic examples change no pair, so without this the tables would not be on any page."""
    def rescreen(*args, **kwargs):
        table, summary = real(*args, **kwargs)
        if len(table):
            table = table.astype(object)
            first = table.index[0]
            table.loc[first, ["Days_Apart_Before", "Km_Apart_Before"]] = [0, 0.0]
            table.loc[first, ["Km_Apart_After", "Same_Location_Before"]] = [None, None]
            table.loc[first, "Change"] = "Values changed; screening result unchanged"
        return table, summary
    return rescreen


# Build step 3 (increment 6): the cost confirmation, the page that refreshes itself while the publication
# analysis runs, the applied review and a results page with the enrichment report.
def more_publication_pages(client):
    import literature.preanalysis
    import literature.workflow
    form = {"enrich": "on", "enrich_shown": "1", "intended_mode": "individual"}
    token = preview.stage(preview.FILES, preview.FIXTURES, enrich=True)
    preview.PREVIEW_TOKENS[token] = "eligible"
    page = quiet(client.post, "/enrich/start", data={**form, "token": token}).get_data(as_text=True)
    lit = literature_token(page)
    save("publication_confirm", quiet(client.post, "/literature/analyze", data={"token": lit, "batch": "1"}),
         "POST /literature/analyze without confirm=1 for the preview state 'eligible' (the cost confirmation)")

    def started_only(session, provider, inline=False, batch=None):  # the run is shown as running, never run
        session["run"] = {"state": "running", "progress": "Reading passage 1 of 1 (synthetic)", "messages": []}

    with patch.object(web, "start", started_only):
        save("publication_running", quiet(client.post, "/literature/analyze", follow_redirects=True,
                                          data={"token": lit, "batch": "1", "confirm": "1"}),
             "POST /literature/analyze confirm=1 with the run start replaced, then GET /literature/session "
             "(running: the page refreshes itself)")
    with patch.object(literature.preanalysis, "rescreen", with_zero_and_missing(literature.preanalysis.rescreen)), \
            patch.object(literature.workflow, "rescreen", with_zero_and_missing(literature.workflow.rescreen)):
        # Before the analysis: approve every proposal and run (the results page with the enrichment report).
        token = preview.stage(preview.FILES, preview.FIXTURES, enrich=True)
        preview.PREVIEW_TOKENS[token] = "eligible"
        page = quiet(client.post, "/enrich/start", data={**form, "token": token}).get_data(as_text=True)
        page = proposals_after(client, literature_token(page))
        action, data = review_form(page)
        save("results_enriched", quiet(client.post, action, data=data),
             "POST /enrich/run with every proposal of the preview state 'eligible' approved; the before/after "
             "table has a zero and missing values in its first changed row (stress input)")
        # After an analysis: the synthetic literature example's own review, opened from its results page.
        preview.RESULT_CACHE.pop("sprint4", None)  # a fresh run: the app keeps a few publication reviews only
        results = quiet(client.get, "/preview/results/sprint4").get_data(as_text=True)
        found = re.search(r'action="/literature/find">\s*<input type="hidden" name="token" value="([^"]+)"',
                          results).group(1)
        page = quiet(client.post, "/literature/find", data={"token": found}).get_data(as_text=True)
        action, data = review_form(proposals_after(client, literature_token(page)))
        save("publication_applied", quiet(client.post, action, data=data),
             "POST /literature/apply with every proposal of the synthetic literature example approved, after "
             "its own search and offline mock review; the before/after table's first row is the stress input")


def proposals_after(client, lit):
    """Run the offline mock analysis of a publication review and return its finished page."""
    page = quiet(client.post, "/literature/analyze", data={"token": lit, "confirm": "1", "batch": "1"},
                 follow_redirects=True).get_data(as_text=True)
    for _ in range(80):
        if 'http-equiv="refresh"' not in page:
            break
        time.sleep(0.25)
        page = client.get("/literature/session").get_data(as_text=True)
    return page


def legacy_pages(client):
    for path in ("/environmental", "/wastewater", "/wastewater-data"):
        save("legacy_" + path.strip("/").replace("-", "_"), client.get(path), f"GET {path}")


# Build step 3: the legacy pages with an error and with a result (synthetic example files of the repository).
def more_legacy_pages(client):
    for path in ("/environmental", "/wastewater"):
        save("legacy_" + path.strip("/") + "_error", quiet(client.post, path, data={}),
             f"POST {path} without a file (the error)")
    save("legacy_environmental_result", quiet(client.post, "/environmental", data={"run_example": "yes"}),
         "POST /environmental run_example=yes (the bundled synthetic measurements)")
    save("legacy_wastewater_data_result", quiet(client.post, "/wastewater-data", data={"run_example": "yes"}),
         "POST /wastewater-data run_example=yes (the bundled synthetic measurements)")
    snvs = (preview.INTEGRATED / "synthetic_pooled_snvs.csv").read_bytes()
    save("legacy_wastewater_result", quiet(client.post, "/wastewater", content_type="multipart/form-data",
                                           data={"snv_file": (io.BytesIO(snvs), "synthetic_pooled_snvs.csv")}),
         "POST /wastewater with examples/integrated/synthetic_pooled_snvs.csv")


def study_pages():
    """Saved-study pages: temporary SQLite database, three test users, one study through the real web forms."""
    import study_views
    from fake_mafft import make_fake_mafft
    from studies import auth
    from studies.models import Membership, Report, Specimen, Study, User
    from surveillance_fixtures import COHORT, GENOMES, POOLED_CALLS, REFERENCE, REFERENCE_FASTA, SHEET

    with patch.dict(os.environ, {"STUDIES_ENABLED": "false"}):
        study_views.STATE.update(db=None, store=None, settings=None)
        save("studies_disabled", app.test_client().get("/studies/"), "GET /studies/ with STUDIES_ENABLED=false")
    folder = TMP / "studies"
    folder.mkdir(exist_ok=True)
    study_views.configure(f"sqlite:///{(folder / 'studies.db').as_posix()}", folder / "artifacts")
    password = "render-check-password"  # a test account in a throwaway database
    db = study_views.database()
    with db.session() as session:
        owner = User(username="owner", password_hash=auth.hash_password(password))
        session.add(owner)
        study = Study(name="Harbor surveillance (synthetic)")
        session.add(study)
        session.flush()
        session.add(Membership(study_id=study.id, user_id=owner.id, role="owner"))
        study_id = study.id
        # Build step 3: one test user per other role, and one without any study.
        for name, role in (("viewer", "viewer"), ("uploader", "uploader"), ("newcomer", None)):
            user = User(username=name, password_hash=auth.hash_password(password))
            session.add(user)
            session.flush()
            if role:
                session.add(Membership(study_id=study.id, user_id=user.id, role=role))

    save("login_password", app.test_client().get("/studies/login"), "GET /studies/login (password only)")
    with patch.dict(os.environ, GOOGLE_TEST_SETTINGS):
        save("login_google_and_password", app.test_client().get("/studies/login"),
             "GET /studies/login with Google sign-in on (made-up settings) and password sign-in on")
        with patch.dict(os.environ, {"PASSWORD_SIGN_IN": "off"}):
            save("login_google_only", app.test_client().get("/studies/login"),
                 "GET /studies/login with Google sign-in on and PASSWORD_SIGN_IN=off")

    client = app.test_client()
    token = re.search(r'name="_csrf" value="([^"]+)"', client.get("/studies/login").get_data(as_text=True)).group(1)
    client.post("/studies/login", data={"username": "owner", "password": password, "_csrf": token})
    token = re.search(r'name="_csrf" value="([^"]+)"', client.get("/studies/").get_data(as_text=True)).group(1)
    base = f"/studies/{study_id}"
    with patch("align_sequences.shutil.which", return_value="mafft"), \
            patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE)):
        save("studies_list", client.get("/studies/"), "GET /studies/ signed in as owner")
        save("study_batch_new", client.get(f"{base}/batches/new"), "GET /studies/<id>/batches/new")
        form = {"_csrf": token, "source_namespace": "HARBOR-LIMS", "batch_key": "accessions-feb",
                "source_snapshot": "2027-03-01", "mode": "delta",
                "register": (io.BytesIO(COHORT.encode()), "lab_accessions_feb.csv"),
                "file_fasta": (io.BytesIO(GENOMES.encode()), "isolate_genomes.fasta"),
                "file_metadata": (io.BytesIO(SHEET.encode()), "isolate_sheet.csv"),
                "file_reference": (io.BytesIO(REFERENCE_FASTA.encode()), "ref_backbone.fasta"),
                "file_snv": (io.BytesIO(POOLED_CALLS.encode()), "pool_calls.csv")}
        location = quiet(client.post, f"{base}/batches/new", data=form,
                         content_type="multipart/form-data").headers["Location"]
        batch_url = f"{base}/batches/{int(location.rsplit('/', 1)[1])}"
        save("study_batch_staged", client.get(batch_url), "GET the staged batch (synthetic harbor cohort)")
        quiet(client.post, f"{batch_url}/commit", data={"_csrf": token})
        save("study_batch_committed", client.get(batch_url), "GET the same batch after its commit")
        save("study_overview_only", client.get(base), "GET /studies/<id> after the commit (overview only)", client)
        quiet(client.post, f"{base}/analysis", data={"_csrf": token})
        save("study_results", quiet(client.get, base), "GET /studies/<id> after the detailed analysis (fake MAFFT)",
             client)
    with db.session() as session:
        report_id = session.query(Report).filter_by(study_id=study_id).order_by(Report.id).first().id
        specimen_id = session.query(Specimen).filter_by(study_id=study_id).order_by(Specimen.id).first().id
    save("study_history", client.get(f"{base}/history"), "GET /studies/<id>/history")
    save("study_specimen", client.get(f"{base}/specimens/{specimen_id}"), "GET /studies/<id>/specimens/<first>")
    save("study_report", client.get(f"{base}/reports/{report_id}"), "GET /studies/<id>/reports/<first>", client)
    save("study_settings", client.get(f"{base}/settings"), "GET /studies/<id>/settings")
    more_study_pages(base, batch_url, password)
    with patch("align_sequences.shutil.which", return_value="mafft"), \
            patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE)):
        keep_pages(study_id, password)
    source_pages(password)
    build_pages(password)
    files_pages(password)
    study_views.STATE["db"].dispose()


def signed_in(name, password):
    client = app.test_client()
    token = re.search(r'name="_csrf" value="([^"]+)"', client.get("/studies/login").get_data(as_text=True)).group(1)
    client.post("/studies/login", data={"username": name, "password": password, "_csrf": token})
    return client


# Build step 3 (increment 12): sign-in with an error and inside the wait, my studies without a study, and the
# saved study as a viewer and as an uploader (the owner's pages are above).
def more_study_pages(base, batch_url, password):
    from studies import auth
    client = app.test_client()
    token = re.search(r'name="_csrf" value="([^"]+)"', client.get("/studies/login").get_data(as_text=True)).group(1)
    save("login_error", client.post("/studies/login", data={"username": "owner", "password": "wrong",
                                                            "_csrf": token}),
         "POST /studies/login with a wrong password")
    with patch.object(auth, "clock", return_value=1_000_000.0):  # a fixed clock, so the wait is always the same
        for _ in range(auth.FREE_FAILURES + 1):
            client.post("/studies/login", data={"username": "nobody", "password": "x", "_csrf": token})
        save("login_wait", client.post("/studies/login", data={"username": "nobody", "password": "x",
                                                               "_csrf": token}),
             "POST /studies/login for an unknown name after four failures (HTTP 429, the wait sentence)")
    auth.clear_failures("nobody")
    save("studies_list_empty", signed_in("newcomer", password).get("/studies/"),
         "GET /studies/ signed in as a user without any study")
    for role in ("viewer", "uploader"):
        member = signed_in(role, password)
        save(f"study_results_{role}", quiet(member.get, base), f"GET /studies/<id> signed in as {role}", member)
        save(f"study_batch_{role}", member.get(batch_url), f"GET the committed batch signed in as {role}")
        save(f"study_history_{role}", member.get(f"{base}/history"), f"GET /studies/<id>/history as {role}")


# Group C: the box under the overview of a one-off analysis, in each state, and the keep page.
REGISTER = REPO / "examples" / "surveillance" / "synthetic_surveillance_register.csv"


def upload_and_run(client, files):
    """Upload `files` [(content, name)] and press Run on the review as shown: the results page's response."""
    page = quiet(client.post, "/review", content_type="multipart/form-data",
                 data={"files": [(io.BytesIO(content), name) for content, name in files]}).get_data(as_text=True)
    token = re.search(r'name="token" value="([^"]+)"', page).group(1)
    return quiet(client.post, "/run", data={"token": token}), token


def keep_link(html):
    return re.search(r'href="(/studies/keep/[^"]+)"', html).group(1)


def keep_pages(study_id, password):
    from studies.models import Membership, Study, User
    register = REGISTER.read_bytes()
    with study_views_session() as session:  # one study of the owner marked as simulated, for the list
        study = Study(name="Training study (simulated)", synthetic=True)
        session.add(study)
        session.flush()
        owner_id = session.query(User).filter_by(username="owner").one().id
        session.add(Membership(study_id=study.id, user_id=owner_id, role="owner"))
    owner = signed_in("owner", password)
    response, _ = upload_and_run(owner, [(register, "synthetic_surveillance_register.csv")])
    html = save("results_keep_ready", response, "POST /run of the synthetic register uploaded by the signed-in "
                "owner (the box with Keep this in my studies)", owner)
    save("keep_form", owner.get(keep_link(html)), "GET the keep page of that run (the form)")
    save("keep_refused", owner.post(keep_link(html), data={"_csrf": csrf(owner), "destination": "new",
                                                           "study_name": "Kept register", "source_namespace":
                                                           "LAB-LIMS", "source_snapshot": "2026-03-31"}),
         "POST the keep form with a snapshot date that differs from the register's (the refusal K7)")
    save("keep_existing_study", owner.post(keep_link(html), data={"_csrf": csrf(owner), "destination": str(study_id),
                                                                  "study_name": "", "source_namespace": "harbor-lims",
                                                                  "source_snapshot": "2026-03-30"}),
         "POST the keep form into the owner's harbor study with a near twin of its source system (refused)")
    save("keep_gone", owner.get("/studies/keep/one-off-20261217-093005-0123abcd"),
         "GET a keep page whose files are not on the server (the gone page)")
    html = save("results_keep_ready_simulated", quiet(owner.post, "/", data={"show_example_dashboard": "1"}),
                "POST / show_example_dashboard=1 signed in as owner (the box for simulated files)", owner)
    save("keep_form_simulated", owner.get(keep_link(html)), "GET the keep page of the simulated example")
    import pandas as pd
    table = pd.read_csv(io.BytesIO(register), dtype=str, keep_default_na=False)
    table.loc[table.index[-1], "Snapshot_Date"] = "2026-04-02"
    response, _ = upload_and_run(owner, [(table.to_csv(index=False).encode(), "two_snapshot_dates.csv")])
    save("keep_several_dates", owner.get(keep_link(response.get_data(as_text=True))),
         "GET the keep page of a register with two snapshot dates (K6, no form)")
    visitor = app.test_client()
    response, _ = upload_and_run(visitor, [(register, "synthetic_surveillance_register.csv")])
    save("results_keep_visitor", response, "POST /run of the synthetic register by a visitor (R1)", visitor)
    page = quiet(visitor.post, "/review", content_type="multipart/form-data",
                 data={"files": [(io.BytesIO(register), "synthetic_surveillance_register.csv")]}).get_data(as_text=True)
    token = re.search(r'name="token" value="([^"]+)"', page).group(1)
    sign_in(visitor, "owner", password)  # uploaded before signing in
    save("results_keep_not_yours", quiet(visitor.post, "/run", data={"token": token}),
         "POST /run, signed in as owner, of files uploaded before signing in (R3)", visitor)
    page = quiet(owner.post, "/", data={"run_integrated_example": "1", "enrich_example": "on"}).get_data(as_text=True)
    session_token = re.search(r'action="/enrich/run"[^>]*>\s*<input type="hidden" name="token" value="([^"]+)"',
                              page).group(1)
    save("results_keep_publications", quiet(owner.post, "/enrich/run", data={"token": session_token, "skip": "1"}),
         "POST /enrich/run skip=1 of the integrated example's publication review, signed in as owner (R4)", owner)
    real = web.run_analyses

    def removed_meanwhile(*args, **kwargs):  # the set is removed while the analysis runs (as in the tests)
        real(*args, **kwargs)
        with web.STAGED_LOCK:
            for token in [key for key, item in web.STAGED.items() if item.get("owner_id") and "keep" not in item]:
                web.remove_staged(token)
    with patch.object(web, "run_analyses", removed_meanwhile):
        response, _ = upload_and_run(owner, [(register, "synthetic_surveillance_register.csv")])
    save("results_keep_removed", response, "POST /run by the owner with the files removed during the run (R5)", owner)
    with web.STAGED_LOCK:
        for token in list(web.STAGED):
            web.remove_staged(token)


# Group D: a second, simulated study whose register is read from a file link, in each state of its header lines.
def source_pages(password):
    import hashlib
    from datetime import datetime, timezone
    from studies import sources
    from studies.fetch import Fetched, FetchRefused
    from studies.models import ImportBatch, Membership, Study, User
    from surveillance_fixtures import CONTRACT_A, edited
    with study_views_session() as session:
        study = Study(name="Harbor register from a file link (simulated)", synthetic=True)
        session.add(study)
        session.flush()
        users = {user.username: user.id for user in session.query(User)}
        for name, role in (("owner", "owner"), ("viewer", "viewer"), ("uploader", "uploader")):
            session.add(Membership(study_id=study.id, user_id=users[name], role=role))
        study_id, owner_id = study.id, users["owner"]
    base = f"/studies/{study_id}"
    owner = signed_in("owner", password)
    token = csrf(owner)
    owner.post(f"{base}/settings", data={"_csrf": token, "section": "source", "source_namespace": "HARBOR-LIMS",
                                         "source_address": "https://files.example.org/registers/harbor_register.csv",
                                         "source_mode": "delta"})
    save("study_source_not_checked", owner.get(base), "GET a study with a saved source that was not checked yet")
    refused = edited(CONTRACT_A, {"DEMO-SP001": {"Sample_Kind": "sludge"}})
    states = [("imported", CONTRACT_A, "after Check the source now imported the synthetic register"),
              ("same", CONTRACT_A, "after a second check found the same file"),
              ("refused", refused, "after a check found a value the register does not accept (not imported)"),
              ("unreadable", FetchRefused("files.example.org answered HTTP 404."),
               "after a check that could not read the file (the made-up host answered 404)")]
    for name, item, how in states:
        def fake(address, **options):  # nothing is fetched
            if isinstance(item, Exception):
                raise item
            content = item.encode()
            return Fetched(content, hashlib.sha256(content).hexdigest())
        with patch.object(sources, "fetch", fake):
            owner.post(f"{base}/source/check", data={"_csrf": token})
        save(f"study_source_{name}", owner.get(base), f"GET the study page {how}", owner)
        if name == "imported":
            with study_views_session() as session:
                batch_id = session.query(ImportBatch).filter_by(study_id=study_id).one().id
            save("study_source_batch", owner.get(f"{base}/batches/{batch_id}"),
                 "GET the batch that the check imported (Read from)")
            save("study_source_history", owner.get(f"{base}/history"), "GET the history with the (feed) batch")
    save("study_source_settings", owner.get(f"{base}/settings"), "GET the settings with the saved source")
    save("study_source_viewer", signed_in("viewer", password).get(base), "GET the study page as a viewer")
    with study_views_session() as session:  # the member who saved the source is no longer an owner
        session.query(Membership).filter_by(study_id=study_id, user_id=owner_id).one().role = "viewer"
    save("study_source_former_owner", signed_in("uploader", password).get(base),
         "GET the study page as uploader when the member who saved the source is no longer an owner")
    with study_views_session() as session:
        session.query(Membership).filter_by(study_id=study_id, user_id=owner_id).one().role = "owner"
        session.get(Study, study_id).archived_at = datetime.now(timezone.utc)
    save("study_source_archived", owner.get(base), "GET the study page after the study was archived")


def build_pages(password):
    from studies import sources
    from studies.fetch import Fetched, FetchRefused
    from studies.models import Membership, Study, User
    from surveillance_fixtures import CONTRACT_A
    build = (REPO / "tests" / "fixtures" / "nextstrain" / "synthetic_build.json").read_bytes()
    register = (CONTRACT_A.replace("DEMO-SEQ001", "IND_A").replace("DEMO-SEQ002", "IND_B")
                .replace("DEMO-SEQ003", "IND_C").replace("DEMO-SEQ004", "IND_D")
                .replace("DEMO-SEQ005", "SYN-FAILED-005"))
    with study_views_session() as session:
        study = Study(name="Harbor study with the collaborator's build (simulated)", synthetic=True)
        session.add(study)
        session.flush()
        users = {user.username: user.id for user in session.query(User)}
        for name, role in (("owner", "owner"), ("viewer", "viewer"), ("uploader", "uploader")):
            session.add(Membership(study_id=study.id, user_id=users[name], role=role))
        study_id = study.id
    base = f"/studies/{study_id}"
    owner = signed_in("owner", password)
    token = csrf(owner)
    response = owner.post(f"{base}/batches/new", content_type="multipart/form-data", data={
        "_csrf": token, "source_namespace": "HARBOR-LIMS", "batch_key": "harbor-1", "source_snapshot": "2026-12-02",
        "mode": "delta", "register": (io.BytesIO(register.encode()), "register.csv")})
    owner.post(f"{base}/batches/{response.headers['Location'].rsplit('/', 1)[1]}/commit", data={"_csrf": token})
    form = {"_csrf": token, "section": "nextstrain", "build_label": "synthetic weekly build",
            "url": "https://nextstrain.example.org/groups/synthetic-lab/harbor", "build_field": "clade_membership"}
    owner.post(f"{base}/settings", data=form)
    save("study_build_not_ticked", owner.get(base), "GET a study whose Nextstrain link is saved, box not ticked")
    owner.post(f"{base}/settings", data={**form, "read_build": "on"})
    save("study_build_not_read", owner.get(base), "GET the study page after the box was ticked, not read yet")
    save("study_build_settings", owner.get(f"{base}/settings"), "GET the settings with the box ticked")
    for name, item, how in [("failed", FetchRefused("nextstrain.example.org answered HTTP 404."),
                             "after the first read failed (the made-up host answered 404)"),
                            ("read", build, "after the synthetic build was read (the box is closed)"),
                            ("read_then_failed", FetchRefused("nextstrain.example.org did not send the file within "
                                                              "the time limit."),
                             "after an earlier read and a last read that failed")]:
        def fake(address, **options):  # nothing is fetched
            if isinstance(item, Exception):
                raise item
            return Fetched(item, "0" * 64)
        with patch.object(sources, "fetch", fake):
            owner.post(f"{base}/source/check", data={"_csrf": token})
        save(f"study_build_{name}", owner.get(base), f"GET the study page {how}", owner)


def files_pages(password):
    import hashlib
    from studies import sources
    from studies.fetch import Fetched, FetchRefused
    from studies.models import ImportBatch, Membership, Study, User
    from surveillance_fixtures import POOLED_CALLS, POOLED_REGISTER
    register = re.sub(r",2027-03-01$", ",2026-12-01", POOLED_REGISTER, flags=re.M)  # a past day: the feed's rule
    depth = ("Sample_ID,Reference_ID,Position,Depth\nPL-0901-a,TESTREF-HARBOR,21,400\n"
             "PL-0901-b,TESTREF-HARBOR,21,400\n")
    with study_views_session() as session:
        study = Study(name="Harbor pooled files from file links (simulated)", synthetic=True)
        session.add(study)
        session.flush()
        users = {user.username: user.id for user in session.query(User)}
        for name, role in (("owner", "owner"), ("viewer", "viewer"), ("uploader", "uploader")):
            session.add(Membership(study_id=study.id, user_id=users[name], role=role))
        study_id = study.id
    base = f"/studies/{study_id}"
    owner = signed_in("owner", password)
    token = csrf(owner)
    addresses = {"register": "https://files.example.org/registers/harbor_pooled_register.csv",
                 "snv": "https://calls.example.org/pooled/harbor_calls.csv",
                 "positions": "https://calls.example.org/pooled/harbor_depth.csv"}
    owner.post(f"{base}/settings", data={"_csrf": token, "section": "source", "source_namespace": "HARBOR-LIMS",
                                         "source_address": addresses["register"], "source_mode": "delta",
                                         "source_file_snv": addresses["snv"],
                                         "source_file_positions": addresses["positions"]})
    save("study_files_settings", owner.get(f"{base}/settings"), "GET the settings with two further file addresses")
    for name, served, how in [("imported", {"register": register, "snv": POOLED_CALLS, "positions": depth},
                               "after one check imported the register with its variant and depth files"),
                              ("unreadable", {"register": register, "snv": POOLED_CALLS + "\n",
                                              "positions": FetchRefused("calls.example.org answered HTTP 404.")},
                               "after a check where the depth file could not be read (nothing imported)")]:
        by_address = {addresses[role]: item for role, item in served.items()}

        def fake(address, **options):  # nothing is fetched
            item = by_address[address]
            if isinstance(item, Exception):
                raise item
            return Fetched(item.encode(), hashlib.sha256(item.encode()).hexdigest())
        with patch.object(sources, "fetch", fake):
            owner.post(f"{base}/source/check", data={"_csrf": token})
        save(f"study_files_{name}", owner.get(base), f"GET the study page {how}", owner)
        if name == "imported":
            with study_views_session() as session:
                batch_id = session.query(ImportBatch).filter_by(study_id=study_id).one().id
            save("study_files_batch", owner.get(f"{base}/batches/{batch_id}"),
                 "GET the batch that the check imported with its files")


def study_views_session():
    import study_views
    return study_views.database().session()


def csrf(client):
    return re.search(r'name="_csrf" value="([^"]+)"', client.get("/studies/").get_data(as_text=True)).group(1)


def sign_in(client, name, password):
    token = re.search(r'name="_csrf" value="([^"]+)"', client.get("/studies/login").get_data(as_text=True)).group(1)
    client.post("/studies/login", data={"username": name, "password": password, "_csrf": token})


started = time.time()
with app.test_client() as one_off:
    one_off_pages(one_off)
    publication_pages(one_off)
    legacy_pages(one_off)
    more_workflow_pages(one_off)
    more_publication_pages(one_off)
    more_legacy_pages(one_off)
study_pages()
INDEX["_run"] = {"repository": str(REPO), "seconds": round(time.time() - started, 1)}
(PAGES / "index.json").write_text(json.dumps(INDEX, indent=1), encoding="utf-8")
print(json.dumps({name: (item.get("status"), item.get("bytes")) for name, item in INDEX.items()}, indent=1))
