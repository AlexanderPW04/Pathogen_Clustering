"""Results page hierarchy, responsive layout and print rules (the one results page of every route).

Six page cases are rendered once, through the real routes, and every test reads those pages:

(a) a one-off run with a surveillance sample register     (b) a one-off run without a register
(c) a saved study with an up-to-date detailed analysis    (d) a register-only study
(e) a study whose overview is newer than its analysis     (f) a failed analysis (study and one-off)

MAFFT is the project's stand-in (tests/fake_mafft.py) and GeoNames is switched off: these tests check where the
page puts its blocks, not the external tools.
"""

import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402
from test_frontend_build_fresh import stylesheet_source  # noqa: E402
import pandas as pd  # noqa: E402
from sqlalchemy import select  # noqa: E402

import app as web  # noqa: E402
import study_views  # noqa: E402
from genomics.surveillance_overview import SIMULATED_STUDY, build_overview  # noqa: E402
from genomics.surveillance_register import parse_text  # noqa: E402
from studies import auth  # noqa: E402
from studies.ingest import import_batch  # noqa: E402
from studies.models import AnalysisRun, DatasetRevision, Membership, Report, Study, User  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTEGRATED = ROOT / "examples" / "integrated"
REGISTER = (ROOT / "examples" / "surveillance" / "synthetic_surveillance_register.csv").read_bytes()
SCIENTIFIC = ["synthetic_individual_sequences.fasta", "synthetic_individual_metadata.csv", "synthetic_reference.fasta",
              "synthetic_pooled_snvs.csv", "synthetic_pooled_base_counts.csv"]
REFERENCE = "".join((INTEGRATED / "synthetic_reference.fasta").read_text(encoding="utf-8").splitlines()[1:])
UPDATE = b"Specimen_ID,Sample_Kind,Sequenced,Received_Date\nSYN-SP009,individual,no,2026-04-02\n"
PASSWORD = "correct horse battery"
# Overview objects written by commit 108a410, before this work: the page must keep rendering them.
SAVED = json.loads((ROOT / "tests" / "fixtures" / "surveillance" / "overview_saved_by_108a410.json")
                   .read_text(encoding="utf-8"))
OVERVIEW_CHARTS = ["overview_outcomes", "overview_genotype_time"]
# Names of server settings that must never be printed on a page ordinary users read.
SERVER_VARIABLES = ["NEXTSTRAIN_DATASET_URL", "GEONAMES_USERNAME", "ANTHROPIC_API_KEY", "AI_ENRICHMENT_ENABLED",
                    "STUDY_DATABASE_URL", "STUDY_ARTIFACT_DIR", "STUDIES_ENABLED", "SECRET_KEY"]
# Sentences that are only true for a one-off run (nothing is kept): never on a retained study page.
ONE_OFF_WORDING = ["temporary", "10 minutes", "Uploaded files were deleted", "server memory", "Download soon",
                   "running the analysis again", "uploading a new register snapshot", "30 minutes"]
PAGES = {}
LONG_SERIES = {}  # the study page of a generated thirteen-week register (kept out of PAGES: not one of the cases)


def upload(names):
    return [(io.BytesIO((INTEGRATED / name).read_bytes()), name) for name in names]


def token_of(page):
    return re.search(r'name="token" value="([^"]+)"', page).group(1)


def one_off_pages(client):
    """(a) the bundled surveillance example (register + individual + pooled); (b) pooled files without a register;
    and the named-field route with a failing integrated analysis (f)."""

    review = client.post("/", data={"run_surveillance_example": "1"}).get_data(as_text=True)
    PAGES["a"] = client.post("/run", data={"token": token_of(review), "intended_mode": "auto"}).get_data(as_text=True)
    review = client.post("/review", data={"intended_mode": "auto", "files": upload(
        ["synthetic_pooled_snvs.csv", "synthetic_reference.fasta"])}, content_type="multipart/form-data")
    PAGES["b"] = client.post("/run", data={"token": token_of(review.get_data(as_text=True)),
                                           "intended_mode": "auto"}).get_data(as_text=True)
    with patch.object(web, "run_integrated_analysis", side_effect=ValueError("Synthetic failure.")):
        PAGES["f_one_off"] = client.post("/", data={
            "fasta_file": upload(SCIENTIFIC[:1])[0], "metadata_file": upload(SCIENTIFIC[1:2])[0],
            "reference_file": upload(SCIENTIFIC[2:3])[0]}, content_type="multipart/form-data").get_data(as_text=True)
    # The system-status panel after a check, on a server without a GeoNames account or AI settings.
    working = {"status": "Operational", "message": "ok"}
    with patch.dict(web.STATUS_CACHE, {"checked_at": 0.0, "results": None}),             patch("app.check_mafft", return_value=working), patch("app.check_pubtator", return_value=working),             patch.dict(os.environ, {"AI_ENRICHMENT_ENABLED": ""}), patch("literature.config.ENV_FILE", Path("missing.env")):
        PAGES["status"] = client.post("/system-status").get_data(as_text=True)


def study_pages(folder):
    """(c), (d), (e) and (f) on saved studies in a temporary database."""

    study_views.configure(f"sqlite:///{(folder / 'studies.db').as_posix()}", folder / "artifacts")
    db, store = study_views.database(), study_views.artifact_store()
    with db.session() as session:
        owner = User(username="owner", password_hash=auth.hash_password(PASSWORD))
        session.add(owner)
        full, register_only = Study(name="Layout study"), Study(name="Register-only study")
        session.add_all([full, register_only])
        session.flush()
        session.add_all([Membership(study_id=full.id, user_id=owner.id, role="owner"),
                         Membership(study_id=register_only.id, user_id=owner.id, role="owner")])
        full_id, register_id, owner_id = full.id, register_only.id, owner.id
    files = [(REGISTER, "register.csv")] + [((INTEGRATED / name).read_bytes(), name) for name in SCIENTIFIC]
    assert import_batch(db, store, full_id, owner_id, "SYN-LIMS", "files-1", "delta", "2026-03-30", files)[1] == "committed"
    assert import_batch(db, store, register_id, owner_id, "SYN-LIMS", "register-1", "delta", "2026-03-30",
                        [(REGISTER, "register.csv")])[1] == "committed"
    client = web.app.test_client()
    form = client.get("/studies/login").get_data(as_text=True)
    csrf = re.search(r'name="_csrf" value="([^"]+)"', form).group(1)
    client.post("/studies/login", data={"username": "owner", "password": PASSWORD, "_csrf": csrf})
    with web.app.test_request_context("/"):
        status, message = study_views.run_detailed_analysis(full_id, owner_id)
    assert status == "succeeded", message
    PAGES["c"] = client.get(f"/studies/{full_id}").get_data(as_text=True)
    PAGES["d"] = client.get(f"/studies/{register_id}").get_data(as_text=True)
    LONG_SERIES["page"] = long_series_page(db, store, client, owner_id)
    saved_shapes(client, full_id)
    with db.session() as session:
        report_id = session.scalars(select(Report.id).where(Report.study_id == full_id).order_by(Report.id.desc())).first()
    PAGES["report"] = client.get(f"/studies/{full_id}/reports/{report_id}").get_data(as_text=True)
    assert import_batch(db, store, full_id, owner_id, "SYN-LIMS", "files-2", "delta", "2026-04-03",
                        [(UPDATE, "register_update.csv")])[1] == "committed"
    PAGES["e"] = client.get(f"/studies/{full_id}").get_data(as_text=True)
    with db.session() as session:  # the newest detailed analysis failed; the earlier one stays on the page
        second = session.scalars(select(DatasetRevision).where(DatasetRevision.study_id == full_id)
                                 .order_by(DatasetRevision.number.desc())).first()
        session.add(AnalysisRun(study_id=full_id, revision_id=second.id, status="failed",
                                error="MAFFT was not found"))
    PAGES["f"] = client.get(f"/studies/{full_id}").get_data(as_text=True)
    PAGES["history"] = client.get(f"/studies/{full_id}/history").get_data(as_text=True)


def simulated_register(weeks):
    """A SIMULATED register: three individual specimens received in each of `weeks` consecutive weeks."""

    start = date(2026, 1, 5)  # a Monday
    rows = ["Specimen_ID,Sample_Kind,Representative_Sequence_ID,Collection_Date,Received_Date,Location_Name,Sequenced,"
            "Genome_QC_Status,Genome_QC_Rule,Genotype,Typing_Scheme,Typing_Version,Snapshot_Date"]
    for n in range(1, 3 * weeks + 1):
        week, k = divmod(n - 1, 3)
        collected = start + timedelta(days=7 * week + k)
        sequenced = "no" if n % 7 == 0 else "yes"
        qc = "fail" if n % 11 == 0 else ("pass" if sequenced == "yes" else "")
        genotype = ["Genotype A", "Genotype B", "Genotype C"][(week + k) % 3] if qc == "pass" else ""
        rows.append(f"SIM-{n:03d},individual,SIM-SEQ{n:03d},{collected},{collected + timedelta(days=1)},Site North,"
                    f"{sequenced},{qc},SIM-QC-v1 (simulated),{genotype},SIM-TYPING,sim-v1,{start + timedelta(weeks=weeks)}")
    return ("\n".join(rows) + "\n").encode("utf-8")


def long_series_page(db, store, client, owner_id):
    """The study page of a register with thirteen weekly bins (a long series: more than twelve)."""

    with db.session() as session:
        study = Study(name="Thirteen-week simulated series")
        session.add(study)
        session.flush()
        session.add(Membership(study_id=study.id, user_id=owner_id, role="owner"))
        study_id = study.id
    assert import_batch(db, store, study_id, owner_id, "SIM-LIMS", "weeks-13", "snapshot", "2026-04-06",
                        [(simulated_register(13), "register.csv")])[1] == "committed"
    return client.get(f"/studies/{study_id}").get_data(as_text=True)


def saved_shapes(client, study_id):
    """The study page fed with objects in the shape commit 108a410 wrote (saved shapes are an interface)."""

    # (1) the overview as a retained report stores it (Report.overview JSON, no "schema" key)
    with patch.object(study_views, "study_overview", return_value=dict(SAVED["report_overview"])):
        PAGES["saved_overview"] = client.get(f"/studies/{study_id}").get_data(as_text=True)
    # (2) a saved results page of that commit: no compact overview PDF, the last section called "Downloads", and
    # the overview's own charts still filed under "Additional figures" of Sequencing Evidence
    restore = study_views.restore_run_page

    def older_page(session, study, run):
        page, note = restore(session, study, run)
        dashboard = page["dashboard"]
        dashboard.pop("overview_pdf", None)
        for item in dashboard["categories"]:
            if item["id"] == "downloads":
                item["nav"] = item["title"] = "Downloads"
            if item["id"] == "quality":
                item["secondary"] = item["secondary"] + [dashboard["figure_views"][name] for name in OVERVIEW_CHARTS
                                                         if name in dashboard["figure_views"]]
        return page, note

    with patch.object(study_views, "restore_run_page", side_effect=older_page),             patch.object(study_views, "study_overview", return_value=dict(SAVED["one_off_overview"])):
        PAGES["saved_page"] = client.get(f"/studies/{study_id}").get_data(as_text=True)


def setUpModule():
    folder = Path(tempfile.mkdtemp())
    patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": "", "NEXTSTRAIN_DATASET_URL": ""}),
               patch("align_sequences.shutil.which", return_value="mafft"),
               patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE))]
    for item in patches:
        item.start()
    try:
        with redirect_stdout(io.StringIO()):
            one_off_pages(web.app.test_client())
            study_pages(folder)
    finally:
        for item in patches:
            item.stop()
        web.STAGED.clear()
        if study_views.STATE["db"] is not None:
            study_views.STATE["db"].dispose()
        study_views.STATE.update(db=None, store=None, settings=None)
        web.RESULT_OWNERS.clear()
        shutil.rmtree(folder, ignore_errors=True)


def text_of(html):
    """The words a reader sees: tags and embedded images removed, white space collapsed."""

    html = re.sub(r'src="data:[^"]*"', "", html)
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    return unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)))


def body_of(page):
    """The page without its style sheet and scripts (their comments are not page content)."""

    return re.sub(r"<(script|style)\b.*?</\1>", " ", re.sub(r'src="data:[^"]*"', "", page), flags=re.S)


def section(page, identifier):
    """One section of the page by its id (sections are never nested)."""

    found = re.search(rf'<section id="{identifier}"[^>]*>(.*?)</section>', body_of(page), re.S)
    return found.group(1) if found else ""


def result_sections(page):
    return re.findall(r'<section id="[a-z-]+" class="result-section[^"]*"[^>]*>.*?</section>', body_of(page), re.S)


class Disclosures(HTMLParser):
    """How many <details> each element with an id sits in, and the deepest nesting of <details>."""

    def __init__(self, html):
        super().__init__()
        self.depth, self.deepest, self.inside = 0, 0, {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "details":
            self.depth += 1
            self.deepest = max(self.deepest, self.depth)
        identifier = dict(attrs).get("id")
        if identifier:
            self.inside[identifier] = self.depth

    def handle_endtag(self, tag):
        if tag == "details":
            self.depth -= 1


class PanelGrid(HTMLParser):
    """The classes of the first div.sv-panels and the (tag, class) of each of its direct children."""

    VOID = {"img", "br", "input", "meta", "link", "hr", "source", "wbr"}

    def __init__(self, html):
        super().__init__()
        self.classes, self.children, self.depth = None, [], 0  # depth > 0: inside the grid
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        names = (dict(attrs).get("class") or "").split()
        if self.depth == 0 and self.classes is None and tag == "div" and "sv-panels" in names:
            self.classes, self.depth = names, 1
        elif self.depth > 0 and tag not in self.VOID:
            if self.depth == 1:
                self.children.append((tag, " ".join(names)))
            self.depth += 1

    def handle_endtag(self, tag):
        if self.depth > 0 and tag not in self.VOID:
            self.depth -= 1


class LayoutCase(unittest.TestCase):
    def in_order(self, text, markers):
        positions = []
        for marker in markers:
            self.assertIn(marker, text)
            positions.append(text.index(marker))
        self.assertEqual(positions, sorted(positions), list(zip(markers, positions)))

    def uploaded_names(self, page):
        """The file names of a one-off run (the toolbar carries them as hidden fields for "Back")."""

        return set(re.findall(r'name="previous_file" value="([^"]+)"', page))


class PageCasesTest(LayoutCase):
    def test_every_case_was_rendered(self):
        for name in ["a", "b", "c", "d", "e", "f", "f_one_off", "history", "report", "status", "saved_overview",
                     "saved_page"]:
            self.assertIn("Integrated Genomic Surveillance", PAGES[name], name)


class HierarchyTest(LayoutCase):
    """The seven-part order of the one results page (design D7) for each page case."""

    def test_a_one_off_run_with_a_register(self):
        body = body_of(PAGES["a"])
        self.in_order(body, [
            'id="overview-title"', "Temporary analysis", 'class="sv-cards"', 'class="sv-panels',
            'class="sv-panel sv-wide', 'id="sv-summary-box"', "Records analyzed in this run", 'id="main-findings"',
            'class="limits"', 'id="unavailable-analyses"', '<section id="cross-source"', '<section id="downloads"',
            "Data and methods</h2>", "Reports and downloads", 'id="input-files"', 'id="sv-provenance"',
            'id="sv-register-checks"', 'id="count-definitions"', 'id="methods-limitations"', 'id="run-details"'])
        overview = section(PAGES["a"], "overview")
        # One row of primary numbers: the register cards. The run's own cards are under Data and methods.
        self.assertEqual(overview.count('class="sv-cards"'), 1)
        self.assertNotIn('class="metric-row"', overview)
        self.assertIn('class="metric-row"', section(PAGES["a"], "downloads"))
        self.assertIn("5 sequences analyzed", text_of(overview[overview.index('id="run-counts"'):]))
        # Two panels side by side and the time panel on its own full row, outside that grid.
        panels = overview[overview.index('class="sv-panels'):overview.index('class="sv-panel sv-wide')]
        self.assertEqual(len(re.findall(r'class="sv-panel"', panels)), 2)
        self.assertEqual(overview.count('class="sv-panel sv-wide'), 1)

    def test_b_one_off_run_without_a_register(self):
        page = PAGES["b"]
        body = body_of(page)
        self.in_order(body, ['id="overview-title"', "Temporary analysis", 'id="sv-summary-text"',
                             'aria-label="Key numbers"', 'id="main-findings"', '<section id="downloads"',
                             "Data and methods</h2>", 'id="input-files"'])
        overview = section(page, "overview")
        for absent in ['class="sv-cards"', 'class="sv-panel', 'id="sv-summary-box"', 'id="sv-title"', "sv-gaps",
                       "Records analyzed in this run"]:
            self.assertNotIn(absent, overview)
        # One sentence and the next input needed: no empty cards, no list of gaps.
        self.assertIn("need the optional surveillance sample register", text_of(overview))
        self.assertIn("surveillance_register_template.csv", overview)
        self.assertEqual(overview.count('class="sv-summary"'), 1)

    def test_c_saved_study_with_an_up_to_date_analysis(self):
        page = PAGES["c"]
        body = body_of(page)
        self.in_order(body, ['class="study-header"', 'id="study-title"', "Cumulative through revision 1",
                             'id="study-freshness"', '<nav class="sections"', '<section id="overview"',
                             'class="sv-cards"', 'class="sv-panels', 'id="analysis-title"', 'id="run-counts"',
                             'id="main-findings"', 'class="limits"', '<section id="cross-source"',
                             '<section id="downloads"', "Data and methods</h2>", 'id="input-files"',
                             'id="sv-provenance"', "History and reports</a></p>"])
        text = text_of(page)
        self.assertEqual(text.count("detailed analysis is up to date (revision 1)"), 1)  # one freshness statement
        self.assertIn("Detailed analysis of revision 1:", text)
        self.assertIn("From the detailed analysis of revision 1; not affected by overview filters.", text)
        self.assertNotIn("stale-note", body)
        self.assertNotIn("Older than the overview", text)
        self.assertNotIn("Run detailed analysis", text)  # nothing to run: the analysis is current
        # The study's inputs (the run's manifest) are listed under Data and methods.
        self.assertIn("Inputs used:", text_of(section(page, "downloads")))

    def test_study_pages_have_no_one_off_workflow_parts(self):
        for name in ["c", "d", "e", "f"]:
            body = body_of(PAGES[name])
            for absent in ['class="steps progress"', 'class="toolbar"', "Back to file review", "How this works",
                           'id="status"', "Start new analysis"]:
                self.assertNotIn(absent, body, name)
            self.assertIn('aria-label="Studies"', body, name)
            self.assertEqual(body.count('id="study-freshness"'), 1, name)
            self.assertIn('class="results-page"', body, name)
        # The one-off workflow keeps them.
        one_off = body_of(PAGES["a"])
        for present in ['class="steps progress"', 'class="toolbar"', "How this works", 'id="status"']:
            self.assertIn(present, one_off)

    def test_d_register_only_study(self):
        page = PAGES["d"]
        body = body_of(page)
        self.in_order(body, ['class="study-header"', 'id="study-freshness"', '<section id="overview"',
                             'class="sv-cards"', 'class="sv-panels', 'id="study-next-step"',
                             '<section id="data-methods"', "Data and methods</h2>", 'id="sv-provenance"',
                             'class="help history-link"'])
        text = text_of(page)
        self.assertEqual(text.count("no detailed analysis has completed yet"), 1)
        # A normal state, not a failure: no run button, no empty sections, no navigation to sections that do not exist.
        for absent in ["Run detailed analysis", 'id="main-findings"', '<nav class="sections"', 'id="analysis-title"',
                       'role="alert"', "Records analyzed"]:
            self.assertNotIn(absent, body)
        overview = section(page, "overview")
        self.assertEqual(overview.count('class="statement"'), 1)
        self.assertIn("import individual sequences", text_of(overview))  # the next input needed
        self.assertNotIn("pooled variant files give no Specimen_ID", text)  # no claim about files that do not exist

    def test_e_overview_newer_than_the_analysis(self):
        page = PAGES["e"]
        body, text = body_of(page), text_of(page)
        sentence = "Overview includes revision 2; detailed analysis last completed for revision 1."
        self.assertEqual(text.count(sentence), 1)
        self.assertIn('class="freshness warn" id="study-freshness"', body)
        self.assertIn("Run detailed analysis for revision 2", text)
        self.assertIn("Cumulative through revision 2", text)
        self.in_order(body, ['id="study-freshness"', 'class="sv-cards"', 'id="analysis-title"', "stale-badge",
                             'id="main-findings"'])
        self.assertIn("Detailed analysis of revision 1:", text)
        self.assertIn("Older than the overview (revision 2)", text)
        self.assertIn("4 linked to sequences analyzed in the detailed analysis of revision 1", text)
        # Every detailed section says which revision it describes (a reader may jump straight to it).
        # FIX_PLAN_2 F1: "Data and methods" (reports and individual files) too, since its files are revision 1's.
        detailed = [part for part in result_sections(page) if 'id="overview"' not in part[:60]]
        self.assertGreaterEqual(len(detailed), 5)
        for part in detailed:
            self.assertIn("From the detailed analysis of revision 1; the overview at the top includes revision 2.",
                          text_of(part))
        downloads = section(page, "downloads")
        reports = text_of(downloads[downloads.index("Reports and downloads"):downloads.index('id="data-methods"')])
        self.assertTrue(reports.startswith("Reports and downloads From the detailed analysis of revision 1;"), reports[:120])
        # The run's own overview files sit beside an overview of revision 2: their labels name revision 1.
        files = re.findall(r'<a href="[^"]*/surveillance_overview\.(?:csv|png)"[^>]*>([^<]+)</a>', downloads)
        self.assertEqual(len(files), 2, files)
        for label in files:
            self.assertTrue(unescape(label).endswith(" of the detailed analysis of revision 1"), label)

    def test_f_failed_analysis(self):
        # A study whose newest analysis failed keeps the last good results and says so once, in the header.
        page = PAGES["f"]
        text = text_of(page)
        self.assertEqual(text.count("The latest detailed analysis (revision 2) failed: MAFFT was not found"), 1)
        self.assertIn('class="freshness warn" id="study-freshness"', body_of(page))
        self.assertIn('id="main-findings"', page)
        self.assertIn("Run detailed analysis for revision 2", text)
        # A one-off run whose integrated analysis failed: the failure is announced before anything else.
        one_off = body_of(PAGES["f_one_off"])
        self.in_order(one_off, ['class="toolbar"', '<section class="error" role="alert">', "Synthetic failure.",
                                "Notes from the sequence comparison", '<section id="relationships"'])
        self.assertIn("The integrated (reference-based) analysis could not be completed.", one_off)

    def test_main_findings_are_three_with_the_rest_one_click_away(self):
        for name in ["a", "c"]:
            overview = section(PAGES[name], "overview")
            start = overview.index('id="main-findings"')
            first = overview[start:overview.index("</ul>", start)]
            self.assertEqual(first.count("<li>"), 3, name)
            more = re.search(r'<details class="more" id="all-findings">\s*<summary>More findings \((\d+)\)</summary>(.*?)</details>',
                             overview, re.S)
            self.assertIsNotNone(more, name)
            self.assertEqual(more.group(2).count("<li>"), int(more.group(1)), name)
        # A run with a single finding has no empty disclosure.
        self.assertNotIn('id="all-findings"', section(PAGES["b"], "overview"))

    def test_disclosures_are_one_level_deep(self):
        for name in ["a", "b", "c", "d", "e", "f"]:
            parts = result_sections(PAGES[name])
            self.assertTrue(parts, name)
            for part in parts:
                self.assertLessEqual(Disclosures(part).deepest, 1, (name, part[:80]))
        header = re.search(r'<section class="study-header".*?</section>', body_of(PAGES["e"]), re.S).group(0)
        self.assertEqual(Disclosures(header).deepest, 0)


class DataAndMethodsTest(LayoutCase):
    def test_file_names_are_under_data_and_methods_and_not_above_the_overview(self):
        for name in ["a", "b"]:
            page = PAGES[name]
            names = self.uploaded_names(page)
            self.assertGreaterEqual(len(names), 2, name)
            body = body_of(page)
            above = text_of(body[:body.index("</section>", body.index('<section id="overview"'))])
            listed = text_of(re.search(r'<details class="more" id="input-files">.*?</details>', body, re.S).group(0))
            for file_name in names:
                self.assertNotIn(file_name, above, name)
                self.assertIn(file_name, listed, name)
            self.assertIn(f'<a href="#input-files">{len(names)} input file', body, name)
        # A study: the files of the analysis are in "Inputs used", not in the header or the overview.
        study = body_of(PAGES["c"])
        above = text_of(study[:study.index("</section>", study.index('<section id="overview"'))])
        listed = text_of(section(PAGES["c"], "downloads"))
        for file_name in SCIENTIFIC:
            self.assertNotIn(file_name, above)
            self.assertIn(file_name, listed)

    def test_summary_sentence_is_visible_without_a_register_and_in_its_disclosure_with_one(self):
        for name, depth in [("a", 1), ("b", 0), ("c", 1), ("d", 1)]:
            page = PAGES[name]
            self.assertEqual(page.count('id="sv-summary-text"'), 1, name)
            self.assertEqual(Disclosures(body_of(page)).inside["sv-summary-text"], depth, name)
            sentence = re.search(r'id="sv-summary-text">([^<]+)<', page)  # the sentence is the element's only text
            self.assertGreater(len(sentence.group(1).strip()), 40, name)
        with_cards = PAGES["a"]
        # FIX_PLAN_2 V12: the sentence repeats the printed cards, so its disclosure is screen-only.
        self.assertRegex(with_cards, r'<details class="more no-print" id="sv-summary-box">\s*<summary>[^<]+</summary>\s*'
                                     r'<p class="sv-summary" id="sv-summary-text">')
        self.assertIn('data-copy-target="sv-summary-text"', with_cards)
        self.assertIn('source.closest("details")', with_cards)  # "Copy summary" opens the disclosure

    def test_overview_figures_appear_exactly_once(self):
        for name in ["a", "c", "e", "saved_page"]:
            body = re.sub(r'src="data:[^"]*"', "", PAGES[name])
            self.assertEqual(body.count('alt="Sequencing outcomes by'), 1, name)
            self.assertEqual(body.count('alt="Genotype composition by'), 1, name)
            quality = section(PAGES[name], "quality")
            self.assertNotIn("Sequencing outcomes by", quality, name)
        # Each overview chart has its numbers in words and as a table, with the CSV named.
        overview = section(PAGES["a"], "overview")
        self.assertEqual(overview.count('class="chart-summary visually-hidden"'), 2)  # DESIGN simplify T4
        self.assertEqual(overview.count('<details class="more chart-data" data-print="skip">'), 2)
        self.assertIn("surveillance_overview.csv", overview)

    def test_provenance_mapping_and_checks_are_under_data_and_methods(self):
        for name, identifier in [("a", "downloads"), ("c", "downloads"), ("d", "data-methods")]:
            methods = section(PAGES[name], identifier)
            self.assertIn('id="sv-provenance"', methods, name)
            self.assertIn("Data source", methods, name)
            overview = section(PAGES[name], "overview")
            self.assertNotIn('id="sv-provenance"', overview, name)
            self.assertNotIn('id="sv-register-checks"', overview, name)
        self.assertIn('id="sv-register-checks"', section(PAGES["a"], "downloads"))
        self.assertIn("exact IDs only", text_of(section(PAGES["a"], "downloads")))  # linkage details
        # The retained report page still shows the checks inside the overview itself.
        self.assertIn('id="sv-register-checks"', PAGES["report"])

    def test_a_link_to_a_closed_disclosure_opens_it(self):
        page = PAGES["a"]
        self.assertIn('href="#input-files"', page)
        self.assertIn('window.addEventListener("hashchange", openTarget)', page)


class WordingTest(LayoutCase):
    def test_no_server_setting_is_named_on_any_page(self):
        for name, page in PAGES.items():
            for variable in SERVER_VARIABLES:
                self.assertNotIn(variable, page, (name, variable))
        # The states that used to name them still say what is missing, in plain words.
        self.assertIn("Nextstrain dataset: not configured.", text_of(PAGES["a"]))
        self.assertNotIn("on the server to link it", text_of(PAGES["a"]))
        status = text_of(PAGES["status"])
        self.assertIn("GeoNames: Not configured — no GeoNames account is configured on this server.", status)
        self.assertIn("Claude API configuration: Disabled — AI enrichment is off. No paid requests are possible.", status)

    def test_study_pages_are_free_of_one_off_wording(self):
        for name in ["c", "d", "e", "f", "report", "saved_overview", "saved_page"]:
            text = text_of(PAGES[name]).lower()
            for phrase in ONE_OFF_WORDING:
                self.assertNotIn(phrase.lower(), text, (name, phrase))
        retained = text_of(PAGES["c"])
        self.assertIn("These files are retained in the study", retained)
        self.assertIn("This overview changes only when a batch is committed to the study", retained)
        # A retained report is frozen: it does not say that it changes with later batches.
        self.assertNotIn("changes only when", text_of(PAGES["report"]))
        # A one-off run says once, near the top, that nothing is kept.
        one_off = text_of(PAGES["a"])
        self.assertIn("uploads stay on the server for 30 minutes", one_off)  # the working banner of an upload
        self.assertIn("Temporary analysis: results stay about 10 minutes", one_off)
        self.assertIn("Download soon", one_off)

    def test_back_to_file_review_is_truthful_for_bundled_examples(self):
        # A run of bundled example files has no upload to return to: the form says so with its example marker.
        form = re.search(r'<form[^>]*id="back-to-review".*?</form>', PAGES["a"], re.S).group(0)
        self.assertIn('name="example" value="1"', form)
        uploaded = re.search(r'<form[^>]*id="back-to-review".*?</form>', PAGES["b"], re.S).group(0)
        self.assertNotIn('name="example"', uploaded)


STYLESHEET_LINK = '<link rel="stylesheet" href="/static/app/app.css">'


def style_of(page):
    """The style sheet the page links (static/app/app.css), as its source text in frontend/src/styles/: the built
    file is reformatted, and tests/test_frontend_build_fresh.py ties it to this source."""

    if page.count(STYLESHEET_LINK) != 1:
        raise AssertionError("the page does not link static/app/app.css exactly once")
    return stylesheet_source()


class StylesheetLinkTest(LayoutCase):
    def test_every_page_links_the_built_stylesheet_and_favicon_and_has_no_style_block(self):
        client = web.app.test_client()
        pages = dict(PAGES, upload=client.get("/").get_data(as_text=True),
                     studies=client.get("/studies/login").get_data(as_text=True))
        for name, page in pages.items():
            self.assertEqual(page.count(STYLESHEET_LINK), 1, name)
            self.assertEqual(page.count('<link rel="icon" type="image/svg+xml" href="/static/app/favicon.svg">'), 1,
                             name)
            # The only <style> left is the upload page's noscript rule (templates/_upload.html).
            self.assertEqual(page.count("<style"), page.count("<noscript><style>"), name)
            self.assertNotIn(":root {", page, name)


class ResponsiveLayoutTest(LayoutCase):
    """What can be checked without a browser (design D8); widths and overflow were measured in a real browser."""

    def test_results_use_the_wide_workspace_and_forms_stay_narrow(self):
        for name in ["a", "b", "c", "d", "e"]:
            # Increment 2 of the frontend overhaul: <main> is also the target of the skip link (id, tabindex).
            self.assertIn('<main id="main" class="wide" tabindex="-1">', PAGES[name], name)
            self.assertIn('<body class="results-page">', PAGES[name], name)
        upload = web.app.test_client().get("/").get_data(as_text=True)
        self.assertIn('<main id="main" tabindex="-1">', upload)
        self.assertNotIn('class="results-page"', upload)
        css = style_of(PAGES["a"])
        self.assertRegex(css, r"main\.wide, \.header-inner\.wide \{ max-width: 1680px;")
        self.assertRegex(css, r"main \{[^}]*max-width: 1200px")
        # Prose keeps its own reading width inside the wide workspace.
        self.assertIn("--measure: 63ch", css)  # ruling F23 item 6 (was 70ch): the same line length in IBM Plex
        self.assertRegex(css, r"\.results-page :where\([^)]*\.result-section[^)]*\) :where\(p, li, dd, figcaption\) "
                              r"\{ max-width: var\(--measure\); \}")

    def test_width_rules_apply_to_screens_only(self):
        # A printed page is about 700 px wide: it must not pick up the phone or tablet rules by accident.
        css = style_of(PAGES["a"])
        self.assertEqual(re.findall(r"@media\s*\((?:max|min)-width", css), [])
        self.assertGreaterEqual(len(re.findall(r"@media screen and \((?:max|min)-width", css)), 8)

    def test_grids_cannot_be_wider_than_their_container(self):
        css = style_of(PAGES["a"])
        # every auto-fit grid caps its minimum at the container width; fixed column counts use minmax(0, 1fr)
        for rule in re.findall(r"repeat\(auto-fit, minmax\(([^,]+),", css):
            self.assertTrue(rule.startswith("min(100%"), rule)
        for selector in [".sv-cards", ".sv-panels", ".results-layout", ".findings-row"]:
            self.assertRegex(css, re.escape(selector) + r" \{[^}]*minmax\(0, 1fr\)", selector)
        for selector in [".sv-card", ".sv-panel", ".metric", ".results-main"]:
            self.assertRegex(css, re.escape(selector) + r" \{[^}]*min-width: 0", selector)

    def test_scroll_boxes_are_named_and_keyboard_reachable(self):
        for name in ["a", "b", "c", "d"]:
            body = body_of(PAGES[name])
            results = body[body.index('<section id="overview"'):]
            boxes = re.findall(r'<div class="(?:scroll[^"]*|sv-chart)"[^>]*>', results)
            self.assertTrue(boxes, name)
            for box in boxes:
                self.assertIn('role="region"', box, (name, box))
                self.assertRegex(box, r'aria-label="[^"]{8,}"', (name, box))
                self.assertIn('tabindex="0"', box, (name, box))
        # The section navigation is a named landmark whose links are reachable in order.
        self.assertIn('<nav class="sections" aria-label="Result categories">', PAGES["a"])

    def test_charts_follow_their_container(self):
        # The chart code lives in frontend/src/charts since build step 4: Plot.tsx draws every chart, ChartFrame.tsx
        # puts the sentence that says what a plot shows above it.
        charts = ROOT / "frontend" / "src" / "charts"
        plot = (charts / "Plot.tsx").read_text(encoding="utf-8")
        frame = (charts / "ChartFrame.tsx").read_text(encoding="utf-8")
        self.assertIn("new ResizeObserver", plot)
        self.assertIn("sizeWatcher.observe(plot)", plot)
        # The library's own resize handler removed the height of a chart: it stays off and is never called.
        self.assertIn("responsive: false", plot)
        for path in charts.rglob("*.ts*"):
            self.assertNotIn("Plots.resize(", path.read_text(encoding="utf-8"), path.name)
        # The plot element is described by the scope sentence: the plot carries aria-describedby with the id that
        # the frame gives the sentence.
        self.assertIn("aria-describedby={describedBy}", plot)
        self.assertIn("describedBy={scopeId}", frame)
        self.assertIn("id={scopeId}>{scope.text}</p>", frame)

    def test_long_names_wrap_instead_of_widening_the_page(self):
        css = style_of(PAGES["a"])
        self.assertRegex(css, r"section, \.card, \.panel \{[^}]*overflow-wrap: anywhere")
        self.assertRegex(css, r"\.sv-bar-head span, \.sv-contexts li, \.sv-selection \{ overflow-wrap: anywhere; \}")
        self.assertRegex(css, r"h2 \.badge, h3 \.badge[^{]*\{[^}]*white-space: normal")


class PrintTest(LayoutCase):
    """Print rules (design D8). The printed pages themselves were rendered and read as Letter and A4 PDFs."""

    def print_css(self):
        css = style_of(PAGES["a"])
        return css[css.index("@media print"):]

    def disclosures(self, page):
        """[(attributes, summary text)] of every disclosure of the results sections."""

        results = "".join(result_sections(page))
        return [(attributes, text_of(summary)) for attributes, summary in
                re.findall(r"<details([^>]*)>\s*<summary[^>]*>(.*?)</summary>", results, re.S)]

    def test_printing_does_not_depend_on_what_was_open(self):
        css = self.print_css()
        # Closed disclosures are no longer dropped from the print ...
        self.assertNotIn("details:not([open])", style_of(PAGES["a"]))
        # ... they print open: the script opens them before printing, and the style sheet does the same where
        # the browser can show a closed disclosure's content.
        page = PAGES["a"]
        self.assertIn('window.addEventListener("beforeprint"', page)
        self.assertIn('window.addEventListener("afterprint"', page)
        self.assertIn("""var left_out = '[data-print="skip"], .candidate-details, .no-print, .how, #status';""", page)
        self.assertIn('details:not([data-print="skip"], .candidate-details)::details-content '
                      '{ content-visibility: visible; display: block; }', css)
        # Bulk detail stays out, open or not, and prints one line saying where it is.
        skipped = ':is(details[data-print="skip"], details.candidate-details)'
        self.assertIn(skipped + " > :not(summary) { display: none !important; }", css)
        self.assertRegex(css, re.escape(skipped) + r' > summary::after \{ content: "[^"]*not printed[^"]*";')
        self.assertIn(".more-rows { display: none; }", css)

    def test_bulk_disclosures_are_marked_and_the_rest_print(self):
        skipped = ["Detailed tables (", "Additional figures (", "Run details and parameters", "Input completeness",
                   "About this chart", "Data table: ", "Show candidate pairs (", "Modeled mutations ("]
        printed = ["Unavailable analyses (", "Methods and limitations", "Counts and their definitions",
                   "Provenance and declared context", "More findings (", "Input files (",
                   "How the sources were connected", "Analyses in this run (", "What would complete this overview",
                   "How pooled rows are linked to the pooled analysis"]
        found = self.disclosures(PAGES["a"])
        for label in skipped + printed:
            matching = [attributes for attributes, summary in found if summary.startswith(label)]
            self.assertTrue(matching, label)
            for attributes in matching:
                marked = 'data-print="skip"' in attributes or 'class="candidate-details"' in attributes
                self.assertEqual(marked, label in skipped, (label, attributes))
        # FIX_PLAN_2 V12: the summary sentence repeats the printed cards and is not printed at all (no note).
        summary = [attributes for attributes, text in found if text.startswith("Summary sentence")]
        self.assertEqual(summary, [' class="more no-print" id="sv-summary-box"'])
        body = body_of(PAGES["a"])
        self.assertIn('<p class="print-only" id="print-note">', body)
        # A long table is one table: the rows after the first screenful are a second body that print leaves out,
        # with a line saying so.
        tall = re.findall(r'<div class="scroll tall".*?</table></div>\s*<p class="note print-only">Printed: the first '
                          r'(\d+) of (\d+) rows', body, re.S)
        self.assertTrue(tall)
        self.assertEqual(body.count('<tbody class="more-rows">'), len(tall))
        self.assertNotIn("more rows</summary>", body)

    def test_headings_figures_and_tables_break_sensibly(self):
        css = self.print_css()
        self.assertIn("h2 { break-after: avoid;", css)
        self.assertIn("h3, .figure-title { break-after: avoid;", css)
        self.assertRegex(css, r"h4, summary, [^{]*\{ break-after: avoid; \}")
        # A figure block may continue on the next page after its chart; the chart stays with its title and the
        # caption starts right under it.
        self.assertIn("figure, .story { break-inside: auto; }", css)
        self.assertRegex(css, r"figure > \.static-figure,[^{]*\{ break-inside: avoid; \}")
        self.assertIn("figcaption { break-before: avoid; }", css)
        self.assertIn("thead { display: table-header-group; }", css)
        # No whole section is kept in one piece.
        for rule in re.findall(r"([^{}]+)\{[^}]*break-inside: avoid[^}]*\}", css):
            selectors = [item.strip() for item in rule.split(",")]
            for selector in ["section", ".result-section", ".results-main", ".sv", "details"]:
                self.assertNotIn(selector, selectors, rule)

    def test_print_layout_does_not_depend_on_screen_widths(self):
        css = self.print_css()
        self.assertIn(".sv-cards { grid-template-columns: repeat(4, minmax(0, 1fr)); }", css)
        self.assertIn(".sv-panels { grid-template-columns: repeat(2, minmax(0, 1fr)); }", css)
        self.assertIn(".sv-wide, .sv-wide:not(.long-series) { display: block; }", css)  # the time panel: full width
        self.assertIn(".findings-row { display: block; }", css)
        self.assertIn("@page { margin:", style_of(PAGES["a"]))

    def test_charts_print_from_their_static_images(self):
        css = self.print_css()
        self.assertIn(".static-figure[hidden] { display: block !important; }", css)
        self.assertIn(".longitudinal-figure:first-child { display: block !important; }", css)
        page = PAGES["a"]
        # every interactive chart is screen-only and is followed directly by its static image
        charts = re.findall(r'<div class="ichart[^"]*no-print"[^>]*></div>\s*<div class="static-figure">', page)
        self.assertGreaterEqual(len(charts), 5)
        self.assertEqual(len(charts), page.count('data-chart="'))
        # controls and links that mean nothing on paper are left out
        for control in ['<div class="sv-actions no-print">', 'class="button-link primary-download no-print"',
                        '<p class="help sv-chart-hint no-print">']:
            self.assertIn(control, page)


class PageStructureTest(LayoutCase):
    """FIX_PLAN_2 area F1: links, headings, print script and scroll boxes."""

    def test_f5_the_toolbar_links_the_results_overview_only_where_the_page_has_one(self):
        for name, page in PAGES.items():
            if 'href="#overview">Results overview</a>' in page:
                self.assertIn('id="overview"', page, name)
        # the named-field run whose integrated analysis failed has no overview section, so no link to it
        self.assertNotIn('id="overview"', PAGES["f_one_off"])
        self.assertIn('class="toolbar"', PAGES["f_one_off"])
        self.assertIn('href="#overview">Results overview</a>', PAGES["a"])

    def test_f6_the_retained_report_opens_its_disclosures_for_printing_like_the_results_page(self):
        page = PAGES["report"]
        self.assertIn("<details", page)
        script = re.search(r'<script nonce="([^"]+)">(.*?)</script>', page, re.S)
        self.assertIsNotNone(script)
        self.assertIn('window.addEventListener("beforeprint"', script.group(2))
        self.assertIn('window.addEventListener("afterprint"', script.group(2))
        self.assertNotIn("onbeforeprint", page)
        # the same script as the results page
        results = re.search(r'(// Printing: every disclosure prints open.*?\}\)\(\);)', PAGES["a"], re.S).group(1)
        self.assertIn(results, script.group(2))

    def test_f7_tables_in_run_details_are_headed_below_its_subheadings(self):
        for name in ["a", "c"]:
            details = re.search(r'<details class="more" id="run-details".*?</details>', body_of(PAGES[name]), re.S)
            levels = [int(level) for level in re.findall(r"<h([1-6])[ >]", details.group(0))]
            self.assertIn(4, levels, name)
            self.assertNotIn(3, levels, name)  # a table title never climbs above the h4 it belongs to
            for before, after in zip(levels, levels[1:]):
                self.assertLessEqual(after - before, 1, (name, levels))

    def test_p3_every_heading_under_data_provenance_and_methods_stays_below_it(self):
        for name in ["a", "c"]:
            methods = section(PAGES[name], "downloads")
            headings = [(int(level), unescape(re.sub(r"<[^>]+>", "", title)).strip())
                        for level, title in re.findall(r"<h([1-6])[^>]*>(.*?)</h\1>", methods, re.S)]
            levels = [level for level, _ in headings]
            for before, after in zip(levels, levels[1:]):
                self.assertLessEqual(after - before, 1, (name, headings))
            start = [title for _, title in headings].index("Data, provenance, and methods")
            # Input completeness, the notes and the run details all belong to this h3: nothing climbs back to h3.
            self.assertTrue(all(level >= 4 for level, _ in headings[start + 1:]), (name, headings))

    def test_p5_the_time_figure_is_the_last_cell_of_the_panels_and_marks_a_short_series(self):
        for name in ["a", "c"]:
            grid = PanelGrid(section(PAGES[name], "overview"))
            self.assertTrue(grid.children, name)
            last_tag, last_class = grid.children[-1]
            self.assertEqual(last_tag, "figure", (name, grid.children))
            self.assertIn("sv-wide", last_class.split(), name)
            # The bundled register has a few weeks (at most twelve bins): the grid gives the time panel its column.
            self.assertNotIn("long-series", last_class.split(), name)
            self.assertIn("with-time", grid.classes, name)

    def test_q4_a_register_of_thirteen_weeks_gives_both_figures_the_whole_row(self):
        """FIX_PLAN_4 Q3/Q4: more than twelve weekly bins stack the panels; the outcomes figure and the time figure
        both carry the long-series class (no small chart beside an empty area)."""

        page = LONG_SERIES["page"]
        self.assertIn("Sequencing outcomes", text_of(page))
        grid = PanelGrid(section(page, "overview"))
        self.assertIn("stacked", grid.classes, grid.classes)
        self.assertNotIn("with-time", grid.classes, grid.classes)
        figures = [names.split() for tag, names in grid.children if tag == "figure"]
        self.assertEqual(len(figures), 2, grid.children)  # "Sequencing outcomes" and "Over time"
        self.assertTrue(all("long-series" in names for names in figures), figures)
        self.assertIn("sv-wide", figures[-1])

    def test_q2_the_phone_rule_for_an_open_picker_list_comes_after_the_base_rule(self):
        """FIX_PLAN_4 Q2: a media query adds no specificity, so the phone rule must follow the base rule with the same
        selector, or the list stays absolutely positioned and reaches past a 360 px page (measured in cont/final4/)."""

        css = style_of(PAGES["a"])
        base = css.index(".ichart-picker .picker-list { background:")
        self.assertIn("position: absolute;", css[base:css.index("}", base)])
        phone = re.search(r"@media screen and \(max-width: 520px\) \{[^@]*?\.ichart-picker \.picker-list \{([^}]*)\}",
                          css[base:])
        self.assertIsNotNone(phone, "no phone rule for the picker list after the base rule")
        self.assertIn("position: static;", phone.group(1))
        self.assertEqual(css.count(".ichart-picker .picker-list {"), 2)  # no earlier, overridden copy
        # FIX_PLAN_5 C3: the open picker takes its own row of the toolbar, in the same phone block.
        block = re.search(r"@media screen and \(max-width: 520px\) \{\n(.*?)\n  \}", css[base:], re.S).group(1)
        self.assertRegex(block, r"\.ichart-picker\[open\] \{[^}]*flex: 1 1 100%;[^}]*min-width: 0;")
        # FIX_PLAN_5 C1 (measured in cont/final5/): at 360 px with 200% text "All" and "None" stay whole, and the
        # boxes nested in the section give up their side space so an option label holds about ten characters per
        # line (a label is a flex box, so its text keeps the panels' overflow-wrap: anywhere and breaks inside a
        # word only when that word alone is wider than its line).
        self.assertRegex(block, r"\.ichart-picker \.picker-tools \{[^}]*flex-wrap: wrap;")
        self.assertRegex(block, r"\.ichart-picker \.picker-tools button \{[^}]*white-space: nowrap;")
        self.assertIn("padding: var(--space-1);", phone.group(1))
        self.assertRegex(block, r"\.longitudinal-panel, details\.ichart-settings \{[^}]*border-left: 0;[^}]*"
                                r"padding-left: 0;\s*padding-right: 0;")
        self.assertNotIn("break-word", block)
        self.assertRegex(css, r"section, \.card, \.panel \{[^}]*overflow-wrap: anywhere;")
        self.assertNotIn("picker", css[css.index("@media print"):])  # nothing changes in print

    def test_q5_the_header_links_grow_with_the_text_size(self):
        """FIX_PLAN_4 Q5: the body has a pixel font size, so the header links get a size relative to the root."""

        css = style_of(PAGES["c"])
        # Frontend increment 4: the sizes are tokens of the type scale, which are written in rem.
        self.assertRegex(css, r"\.study-nav \{[^}]*font-size: var\(--text-md\);")
        self.assertRegex(css, r"\.study-link \{[^}]*font-size: var\(--text-sm\);")
        self.assertRegex(css, r"--text-sm: 0\.875rem; --text-md: 1rem;")
        # FIX_PLAN_5 C3: no rule (in any media block) sets a pixel size on the links again.
        for selector in (r"\.study-nav a", r"\.study-link", r"\.study-nav"):
            for rule in re.findall(r"([^{}]*)\{([^{}]*)\}", css):
                if re.search(selector + r"(?![\w-])", rule[0]):
                    self.assertNotRegex(rule[1], r"font(-size)?:[^;]*\d+(\.\d+)?px", rule[0].strip())
        for page in [PAGES["c"], PAGES["history"]]:
            self.assertIn('<nav class="study-nav no-print" aria-label="Studies">', page)

    def test_p1_p8_chart_images_keep_to_their_column_and_a_long_series_uses_the_row(self):
        # Measured in a browser (cont/final3/); here the two rules that make it so are pinned.
        css = style_of(PAGES["a"])
        wide = css[css.index("@media screen and (min-width: 1500px)"):]
        self.assertIn(".sv-panels.with-time > .sv-wide .sv-chart img { max-width: 100%; }", wide[:wide.index("\n  }")])
        self.assertRegex(css, r"@media screen and \(min-width: 900px\) \{[^@]*\.long-series \.sv-chart img "
                              r"\{ max-height: none; max-width: 100%; width: 100%; \}")

    def test_p5_the_studies_layout_has_its_landmarks(self):
        source = (ROOT / "templates" / "studies" / "_layout.html").read_text(encoding="utf-8")
        self.assertIn('<main id="main" class="study-pages" tabindex="-1">', source)
        # Increment 2 of the frontend overhaul: the layout takes its header, and with it the study links, from
        # the shared header (templates/_header.html). The <nav> string is unchanged.
        self.assertIn('{% include "_header.html" %}', source)
        header = (ROOT / "templates" / "_header.html").read_text(encoding="utf-8")
        self.assertIn('<nav class="study-nav no-print" aria-label="Studies">', header)
        self.assertIn('<main id="main" class="study-pages" tabindex="-1">', PAGES["history"])
        self.assertRegex(PAGES["history"], r'<nav class="study-nav no-print" aria-label="Studies">')

    def test_p5_every_scroll_box_of_the_result_pages_is_named_and_keyboard_reachable(self):
        for name in ["a", "c"]:
            boxes = re.findall(r'<div class="(?:[^"]* )?(?:scroll|sv-chart|ichart-scroll)(?: [^"]*)?"[^>]*>',
                               body_of(PAGES[name]))
            self.assertTrue(any("sv-chart" in box for box in boxes), name)
            for box in boxes:
                self.assertIn('role="region"', box, (name, box))
                self.assertRegex(box, r'aria-label="[^"]{8,}"', (name, box))
                self.assertIn('tabindex="0"', box, (name, box))
        # The interactive charts build their scroll box in the browser (frontend/src/charts, since build step 4):
        # the chart code gives it the same three. The changes-over-time chart names its box (scrollLabel).
        charts = ROOT / "frontend" / "src" / "charts"
        script = "\n".join(path.read_text(encoding="utf-8") for path in sorted(charts.rglob("*.tsx"))
                           if ".test." not in path.name)
        created_boxes = re.findall(r'<div className="ichart-scroll"[^>]*>', script)
        self.assertTrue(created_boxes)
        self.assertEqual(len(created_boxes), script.count('"ichart-scroll"'))
        for created in created_boxes:
            self.assertIn('role="region"', created)
            self.assertIn("tabIndex={0}", created)
            self.assertRegex(created, r"aria-label=\{\w+\}")
        longitudinal = (charts / "longitudinal" / "LongitudinalChart.tsx").read_text(encoding="utf-8")
        self.assertRegex(longitudinal, r'scrollLabel="[^"]{8,}"')

    def test_p7_a_named_metric_row_is_a_group(self):
        source = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
        named = [row for row in re.findall(r'<div class="metric-row[^"]*"[^>]*>', source) if "aria-label=" in row]
        self.assertGreaterEqual(len(named), 3)
        for row in named:
            self.assertIn('role="group"', row, row)  # aria-label on a plain div is ignored without a role
        rows = re.findall(r'<div class="metric-row[^"]*"[^>]*aria-label=[^>]*>', body_of(PAGES["a"]))
        self.assertTrue(rows)
        self.assertTrue(all('role="group"' in row for row in rows), rows)

    def test_p4_no_page_skips_a_heading_level(self):
        for name in ["a", "c", "e", "f", "f_one_off"]:
            levels = [int(level) for level in re.findall(r"<h([1-6])[ >]", body_of(PAGES[name]))]
            for before, after in zip(levels, levels[1:]):
                self.assertLessEqual(after - before, 1, (name, levels))
        self.assertIn('<h3 class="as-h4">Alignment and geography details</h3>', PAGES["a"])

    def test_f9_scroll_boxes_of_the_upload_and_review_pages_are_named_and_keyboard_reachable(self):
        for template in ["index.html", "_review_import.html", "_upload.html"]:
            source = (ROOT / "templates" / template).read_text(encoding="utf-8")
            boxes = re.findall(r'<div class="scroll[^"]*"[^>]*>', source)
            self.assertTrue(boxes, template)
            for box in boxes:
                self.assertIn('role="region"', box, (template, box))
                self.assertIn('aria-label="', box, (template, box))
                self.assertIn('tabindex="0"', box, (template, box))
        client = web.app.test_client()
        upload = client.get("/").get_data(as_text=True)
        review = client.post("/", data={"run_surveillance_example": "1"}).get_data(as_text=True)
        web.STAGED.clear()
        for name, page in [("upload", upload), ("review", review)]:
            boxes = re.findall(r'<div class="scroll[^"]*"[^>]*>', body_of(page))
            self.assertTrue(boxes, name)
            for box in boxes:
                self.assertRegex(box, r'role="region" aria-label="[^"]{8,}" tabindex="0"', (name, box))


def overview_block(page):
    """The surveillance overview block (div.sv) of a page, from its opening tag to its footer line."""

    body = body_of(page)
    start = body.index('<div class="sv"')
    footer = body.index('class="help sv-footer"', start)
    return body[start:body.index("</p>", footer) + 4]


class SimplifiedOverviewTest(LayoutCase):
    """DESIGN simplify (approved 2026-12-06, T1-T6): one data line, the cards and one plain sentence, the charts,
    then the notes, a share row and the disclosures."""

    LEAD = ("Of 8 individual specimens received, 6 were sequenced and 4 yielded an accepted representative genome "
            "(genome recovery 4/6 = 66.7%). QC and genotype outcomes are as reported by the laboratory.")

    def test_reading_order_of_the_block(self):
        self.in_order(overview_block(PAGES["a"]), [
            'id="sv-title"', 'id="sv-data-line"', 'class="sv-cards"', 'id="sv-lead"', 'class="sv-panels',
            'id="sv-outcome-source"', 'class="help sv-pooled"', 'class="sv-share no-print"', 'id="sv-summary-box"',
            'class="more sv-gaps"', 'class="help sv-footer"'])
        # A saved study: its header states the data; the notes and the share row follow the charts likewise.
        self.in_order(overview_block(PAGES["c"]), [
            'id="sv-title"', 'class="sv-cards"', 'id="sv-lead"', 'class="sv-panels', 'id="sv-outcome-source"',
            'class="sv-share no-print"', 'id="sv-summary-box"', 'class="help sv-footer"'])

    def test_no_export_control_before_the_first_chart_and_all_of_them_in_the_share_row(self):
        for name, links in [("a", 3), ("c", 2)]:
            block = overview_block(PAGES[name])
            head = block[:block.index('class="sv-chart"')]
            for control in ['class="button-link"', 'id="copy-overview"', "sv-actions"]:
                self.assertNotIn(control, head, (name, control))
            share = block[block.index('class="sv-share no-print"'):block.index('id="sv-summary-box"')]
            self.assertIn("Share this overview", text_of(share), name)
            self.assertIn('id="copy-overview"', share, name)
            self.assertEqual(share.count('class="button-link"'), block.count('class="button-link"'), name)
            self.assertGreaterEqual(share.count('class="button-link"'), links, name)
        # A saved study: the sentence about what the export buttons give sits beside them.
        block = overview_block(PAGES["c"])
        self.assertEqual(block.count('sv-export-note'), 1)
        share = block[block.index('class="sv-share no-print"'):block.index('id="sv-summary-box"')]
        self.assertIn("The export buttons give", text_of(share))

    def test_one_data_line_above_the_cards(self):
        for name in ["a", "b", "report"]:
            self.assertNotIn('<dl class="sv-meta">', PAGES[name], name)  # the study header keeps its own dl
        line = text_of(re.search(r'<p class="sv-meta-line" id="sv-data-line">(.*?)</p>', PAGES["a"], re.S).group(1))
        self.assertEqual(line.strip(), "Synthetic example Simulated records · Uploaded register: 10 specimen(s) (8 "
                                       "individual, 2 pooled); detailed sections below use only the files analyzed "
                                       "in this run · Whole register (no filter) · Register snapshot 2026-03-30 · "
                                       "Temporary analysis: results stay about 10 minutes")
        self.assertEqual(line.lower().count("simulated"), 1)
        # The analysis time of a one-off run is under Data and methods (and in every export).
        provenance = re.search(r'<details class="more" id="sv-provenance">.*?</details>', section(PAGES["a"], "downloads"),
                               re.S).group(0)
        self.assertRegex(text_of(provenance), r"Analysis run \d{4}-\d\d-\d\d \d\d:\d\d UTC")
        # Without a register: the data source and the temporary note.
        empty = text_of(re.search(r'id="sv-data-line">(.*?)</p>', PAGES["b"], re.S).group(1))
        self.assertIn("Temporary analysis: results stay about 10 minutes", empty)
        self.assertNotIn("Register snapshot", empty)
        # A retained analysis report names its analysis run and the revision it covers; nothing is temporary.
        kept = text_of(re.search(r'id="sv-data-line">(.*?)</p>', PAGES["report"], re.S).group(1))
        self.assertRegex(kept, r" · Analysis run \d{4}-\d\d-\d\d \d\d:\d\d UTC \(covers revision 1\)$")
        self.assertIn("Register snapshot", kept)
        self.assertNotIn("Temporary", kept)
        # A saved-study page states its data in the study header instead.
        self.assertNotIn('id="sv-data-line"', PAGES["c"])

    def test_the_plain_sentence_under_the_cards(self):
        block = overview_block(PAGES["a"])
        lead = re.search(r'<p class="sv-lead" id="sv-lead">([^<]+)</p>', block).group(1)
        self.assertEqual(unescape(lead), self.LEAD)
        self.assertEqual(Disclosures(body_of(PAGES["a"])).inside["sv-lead"], 0)  # on screen and in print
        # The summary keeps its own wording: the same outcome sentence with the snapshot.
        summary = unescape(re.search(r'id="sv-summary-text">([^<]+)<', block).group(1))
        self.assertIn("Of 8 individual specimens received (snapshot 2026-03-30), 6 were sequenced and 4 yielded an "
                      "accepted representative genome (genome recovery 4/6 = 66.7%).", summary)
        self.assertIn('id="sv-lead"', overview_block(PAGES["c"]))

    def test_the_pooled_line_and_its_closed_reason(self):
        block = overview_block(PAGES["a"])
        line = re.search(r'<p class="help sv-pooled">([^<]+)</p>', block).group(1)
        self.assertEqual(unescape(line), "Pooled specimens are counted separately: 2 registered, 1 sequenced. Pooled "
                                         "data never give individual genotypes.")
        why = re.search(r'<details class="more sv-pooled-why">\s*<summary>([^<]+)</summary>(.*?)</details>', block,
                        re.S)
        self.assertEqual(why.group(1), "How pooled rows are linked to the pooled analysis")
        self.assertIn("The pooled variant files give no Specimen_ID, so pooled register rows are not linked to the "
                      "pooled analysis (library IDs are never treated as specimen IDs).", text_of(why.group(2)))

    def test_chart_numbers_are_out_of_view_but_printed_and_table_titles_carry_the_dates(self):
        block = overview_block(PAGES["a"])
        self.assertEqual(block.count('<p class="chart-summary visually-hidden">'), 2)
        css = style_of(PAGES["a"])
        self.assertRegex(css[css.index("@media print"):],
                         r"\.chart-summary\.visually-hidden \{[^}]*clip: auto;[^}]*position: static;")
        titles = re.findall(r'<details class="more chart-data" data-print="skip"><summary[^>]*>([^<]+)</summary>', block)
        self.assertEqual(titles, ["Data table: 4 weeks, 2026-03-02 to 2026-03-23"] * 2)
        from flask import render_template_string

        with web.app.test_request_context("/"):
            one = render_template_string(
                "{% from '_surveillance_overview.html' import outcome_data %}{{ outcome_data(outcomes, None) }}",
                outcomes={"bin": "week", "date_field": "received",
                          "weeks": [{"week": "2026-03-02", "registered": 2, "sequenced": 1, "usable": 1}]})
        self.assertRegex(one, r"<summary[^>]*>Data table: 1 week, 2026-03-02</summary>")

    def test_an_older_saved_overview_renders_without_the_new_keys(self):
        for name in ["saved_overview", "saved_page"]:
            block = overview_block(PAGES[name])
            self.assertIn('class="sv-cards"', block, name)
            self.assertNotIn('id="sv-lead"', block, name)

    # Repair of the verifiers' findings (.claude/specs/simplify/repair_progress.md).

    def test_a_register_without_a_snapshot_date_says_so_in_the_data_line(self):
        # M47: hard rule 2 (register snapshot date): a missing date is said, never left blank.
        table = pd.read_csv(CONTRACT_REGISTER, dtype=str, keep_default_na=False)
        table["Snapshot_Date"] = ""
        overview = build_overview(NO_RUN, parse_text(table.to_csv(index=False)))
        self.assertIsNone(overview.get("snapshot"))
        line = data_line(render_overview(overview))
        self.assertIn(" · Register snapshot not supplied · Temporary analysis: results stay about 10 minutes", line)

    def test_a_label_that_already_says_simulated_gets_no_badge(self):
        # M10 (DESIGN T5): a simulated saved study's label says "not real surveillance data" itself.
        overview = build_overview(NO_RUN, parse_text(CONTRACT_REGISTER.read_text(encoding="utf-8")), synthetic=True,
                                  provenance={"study": "Layout study", "revision": 1})
        self.assertEqual(overview["source_label"], SIMULATED_STUDY)
        line = data_line(render_overview(overview, retained="analysis", study={"role": "viewer"}, report=True))
        self.assertTrue(line.startswith(SIMULATED_STUDY + " · "), line)
        self.assertNotIn("Simulated records", line)
        self.assertEqual(line.lower().count("simulated"), 1)
        self.assertNotIn("Temporary", line)

    def test_the_printed_numbers_of_each_chart_in_words(self):
        # M31: the "In numbers" lines (out of view on screen, printed) keep their wording.
        block = overview_block(PAGES["a"])
        lines = [unescape(text) for text in re.findall(r'<p class="chart-summary visually-hidden">([^<]+)</p>', block)]
        self.assertEqual(lines, [
            "In numbers: 4 weeks (2026-03-02 to 2026-03-23); 8 specimen(s) received, 6 sequenced, 4 with a usable "
            "representative genome.",
            "In numbers: 4 weeks (2026-03-02 to 2026-03-23) with at least one usable genome; 4 dated genome(s) in 3 "
            "categories."])

    def test_the_share_row_is_a_labelled_group_and_the_two_data_tables_have_different_names(self):
        # review S2: the label names the group of export controls for assistive technology.
        block = overview_block(PAGES["a"])
        self.assertIn('<div class="sv-share no-print" role="group" aria-labelledby="sv-share-label">', block)
        self.assertIn('<p class="sv-share-label" id="sv-share-label">Share this overview</p>', block)
        # review S3: the two data-table disclosures are told apart by the chart they belong to.
        names = re.findall(r'<details class="more chart-data" data-print="skip"><summary aria-label="([^"]+)">', block)
        self.assertEqual(names, ["Sequencing outcomes by week. Data table: 4 weeks, 2026-03-02 to 2026-03-23",
                                 "Genotype composition by week. Data table: 4 weeks, 2026-03-02 to 2026-03-23"])

    def test_the_data_line_uses_the_block_width_and_the_lead_follows_the_text_size(self):
        # browser S1: the data line is short items, not prose: not held to the reading measure (it wrapped into a
        # narrow column). browser S2: the lead sentence grows with the browser's text size (rem, not the body's px).
        css = style_of(PAGES["a"])
        screen = css[:css.index("@media print")]
        self.assertRegex(screen, r"\n\s*\.sv-meta-line \{[^}]*max-width: none;")
        self.assertRegex(screen, r"\n\s*\.sv-lead \{[^}]*font-size: var\(--text-md\);")  # a token since increment 4
        self.assertRegex(screen, r"--text-md: 1rem;")
        self.assertRegex(css[css.index("@media print"):], r"\.sv-lead \{ font-size: inherit; \}")


CONTRACT_REGISTER = ROOT / "tests" / "fixtures" / "surveillance_contract_register.csv"
NO_RUN = {"individual": None, "pooled": None}


def render_overview(overview, retained=None, study=None, report=None):
    """The overview block alone, drawn by the macro the pages use (a one-off page unless `study` is given)."""

    from flask import render_template_string

    with web.app.test_request_context("/"):
        return render_template_string(
            "{% from '_surveillance_overview.html' import surveillance_overview with context %}"
            "{{ surveillance_overview(sv, None, {}, retained=retained) }}",
            sv=overview, retained=retained, study=study, report=report)


def data_line(html):
    return text_of(re.search(r'<p class="sv-meta-line" id="sv-data-line">(.*?)</p>', html, re.S).group(1)).strip()


class SavedShapesTest(LayoutCase):
    """Objects in the shape written before this work still render in the whole results page."""

    def test_a_report_overview_renders_in_the_study_page(self):
        page = PAGES["saved_overview"]
        text = text_of(section(page, "overview"))
        for expected in ["Specimens received 8", "Specimens sequenced 6", "Usable representative genomes 4",
                         "Genome recovery 66.7%", "Genotype A 2 / 4 (50.0%)", "Unassigned 1 / 4 (25.0%)"]:
            self.assertIn(expected, text)
        self.assertIn(SAVED["report_overview"]["summary"], text)
        methods = section(page, "downloads")
        self.assertIn('id="sv-provenance"', methods)
        self.assertIn(SAVED["report_overview"]["scope"], text_of(methods))
        self.assertNotIn("Filtered view", text)

    def test_a_results_page_saved_earlier_renders_with_the_current_structure(self):
        page = PAGES["saved_page"]
        body = body_of(page)
        self.in_order(body, ['class="study-header"', 'class="sv-cards"', 'id="main-findings"',
                             '<section id="downloads"', "Data and methods</h2>"])
        nav = body[body.index('<nav class="sections"'):body.index("</nav>", body.index('<nav class="sections"'))]
        self.assertIn(">Data and methods</a>", nav)
        self.assertNotIn(">Downloads</a>", nav)
        self.assertNotIn("Overview (PDF)", text_of(section(page, "downloads")))
        self.assertIn(SAVED["one_off_overview"]["summary"], text_of(section(page, "overview")))

    def test_the_macro_blocks_accept_saved_overviews(self):
        from flask import render_template_string

        for key in ("one_off_overview", "report_overview", "summary_section"):
            with web.app.test_request_context("/"):
                html = render_template_string(
                    "{% from '_surveillance_overview.html' import surveillance_overview, provenance_block, "
                    "register_checks with context %}{{ surveillance_overview(sv, None, {}, None, study_page=True, "
                    "details=False) }}{{ provenance_block(sv) }}{{ register_checks(sv) }}",
                    sv=SAVED[key], study=None, dashboard=None)
            text = text_of(html)
            self.assertIn("Specimens received 8", text, key)
            self.assertIn("Provenance and declared context of the overview", text, key)
            self.assertIn(SAVED[key]["scope"], text, key)
            self.assertNotIn("Declared context", text.replace("Provenance and declared context", ""), key)


if __name__ == "__main__":
    unittest.main()
