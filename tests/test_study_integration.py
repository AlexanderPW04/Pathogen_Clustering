"""Saved studies end to end: source systems, filters, register mapping, settings, and export labeling.

Every case goes through the web routes with a signed-in test client and files (the batch form, its preview and
commit, the study, history, report and settings pages, the downloads); the command line is called through
manage_studies.main. Files are the invented ones in tests/fixtures (the input contract's Batch A and Batch B, and
a second, independent cohort) and variants of them built here. Expected numbers are written in the assertions
only. MAFFT is the project's stand-in (tests/fake_mafft.py) and GeoNames is switched off.
"""

import html
import io
import json
import os
import re
import sys
import unittest
import urllib.parse
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402
from surveillance_fixtures import (COHORT, CONTRACT_A, CONTRACT_B, GENOMES, POOLED_CALLS,  # noqa: E402
                                   POOLED_REGISTER, REFERENCE, REFERENCE_FASTA, SHEET, composition, edited, flat,
                                   summary_values, table_of, to_csv)
from test_studies import PASSWORD, StudyCase  # noqa: E402,F401
from test_study_corrections import fasta_of, records_of  # noqa: E402

import app as web  # noqa: E402
import manage_studies  # noqa: E402
import study_views  # noqa: E402
from genomics import report_exports  # noqa: E402
from genomics.surveillance_overview import provenance_lines  # noqa: E402
from studies import auth, reports  # noqa: E402
from studies.models import (Artifact, ImportBatch, Membership, Report, SourceMapping, Specimen, Study,  # noqa: E402
                            StudyChange, User)

SOURCE = "HARBOR-LIMS"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "surveillance"
COHORT_FILES = {"file_fasta": (GENOMES, "isolate_genomes.fasta"), "file_metadata": (SHEET, "isolate_sheet.csv"),
                "file_reference": (REFERENCE_FASTA, "ref_backbone.fasta")}
POOLED_FILES = {"file_snv": (POOLED_CALLS, "pool_calls.csv"), "file_reference": (REFERENCE_FASTA, "ref_backbone.fasta")}


def data(value):
    return value if isinstance(value, bytes) else value.encode("utf-8")


def register_of(text, specimens=None, **columns):
    """A register CSV with only these specimens (all when None), without its Snapshot_Date column (so it can be
    imported under any batch snapshot), and with whole columns set to one value ({column: value})."""

    table = table_of(text).drop(columns=["Snapshot_Date"])
    if specimens is not None:
        table = table[table["Specimen_ID"].isin(specimens)]
    for column, value in columns.items():
        table[column] = value
    return to_csv(table)


def sheet_of(accessions):
    """The sequence metadata rows of these accessions."""

    table = table_of(SHEET)
    return to_csv(table[table["Accession"].isin(accessions)])


def csv_table(content):
    """An overview CSV (bytes) as a table of text cells."""

    return pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)


def text_of(page):
    """The words a reader sees on a page: style sheet, scripts, tags and embedded images removed."""

    return flat(re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S))


def provenance(table):
    """{label: value} of the provenance block at the top of an overview CSV."""

    rows = table[table["Record_Type"].eq("provenance")]
    return dict(zip(rows["Metric"], rows["Value"]))


class WebCase(StudyCase):
    """A study with an owner, an uploader, a viewer and an outsider; batches go through the web form."""

    def setUp(self):
        super().setUp()
        with self.db.session() as session:
            uploader = User(username="uploader", password_hash=auth.hash_password(PASSWORD))
            session.add(uploader)
            session.flush()
            session.add(Membership(study_id=self.study_id, user_id=uploader.id, role="uploader"))
        patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": "", "NEXTSTRAIN_DATASET_URL": ""}),
                   patch("align_sequences.shutil.which", return_value="mafft"),
                   patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE))]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(web.STAGED.clear)
        self.client, self.token = self.login("owner")

    # -- the batch form ---------------------------------------------------------------------------

    def stage(self, key, snapshot, register=None, files=None, source=SOURCE, study_id=None, client=None, **fields):
        """POST the batch form; returns (preview page text, batch id). `files` is {field: (content, name)}."""

        client = client or self.client
        form = {"_csrf": self.token, "source_namespace": source, "batch_key": key, "source_snapshot": snapshot,
                "mode": "delta", **fields}
        if register is not None:
            form["register"] = (io.BytesIO(data(register)), "register.csv") if not isinstance(register, tuple) else (
                io.BytesIO(data(register[0])), register[1])
        for field, (content, name) in (files or {}).items():
            form[field] = (io.BytesIO(data(content)), name)
        response = client.post(f"/studies/{study_id or self.study_id}/batches/new", data=form,
                               content_type="multipart/form-data")
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:300])
        batch_id = int(response.headers["Location"].rsplit("/", 1)[1])
        return client.get(response.headers["Location"]).get_data(as_text=True), batch_id

    def commit(self, batch_id, study_id=None, client=None):
        """Press "Commit this batch"; returns the page the browser lands on (the study page after a commit)."""

        response = (client or self.client).post(f"/studies/{study_id or self.study_id}/batches/{batch_id}/commit",
                                                data={"_csrf": self.token}, follow_redirects=True)
        return response.get_data(as_text=True)

    def send(self, key, snapshot, register=None, files=None, **options):
        """Stage and commit through the web pages; returns the study page that follows the commit."""

        preview, batch_id = self.stage(key, snapshot, register, files, **options)
        if "Commit this batch" not in preview:
            self.fail("the batch was not accepted: " + text_of(preview)[:1200])
        page = self.commit(batch_id, options.get("study_id"), options.get("client"))
        self.assert_shown(text_of(page), "Revision ")
        return page

    def analyze(self, study_id=None):
        """Press "Run detailed analysis"; returns the study page that follows."""

        with redirect_stdout(io.StringIO()):
            response = self.client.post(f"/studies/{study_id or self.study_id}/analysis", data={"_csrf": self.token},
                                        follow_redirects=True)
        page = response.get_data(as_text=True)
        if "Detailed analysis completed" not in page:
            self.fail("the analysis did not complete: " + text_of(page)[:800])
        return page

    # -- reading pages and downloads ----------------------------------------------------------------

    def assert_shown(self, text, *expected):
        """Each expected sentence is in the text (a failure names the sentence, not the whole page)."""

        for sentence in expected:
            if sentence not in text:
                self.fail(f"not shown: {sentence!r}")

    def assert_not_shown(self, text, *unexpected):
        for sentence in unexpected:
            if sentence in text:
                where = text.index(sentence)
                self.fail(f"shown but should not be: {sentence!r} in ...{text[max(where - 80, 0):where + 120]}...")

    def study_page(self, query="", study_id=None, client=None):
        return (client or self.client).get(f"/studies/{study_id or self.study_id}{query}").get_data(as_text=True)

    def overview_link(self, page, label):
        """The address of one of the overview's export links on a page, by its label."""

        found = re.search(r'<a class="button-link" href="([^"]+)">' + re.escape(label) + "</a>", page)
        self.assertIsNotNone(found, f"no link labeled {label!r}")
        return found.group(1).replace("&amp;", "&")

    def overview_csv(self, page, label="Overview (CSV)"):
        response = self.client.get(self.overview_link(page, label))
        self.assertEqual(response.status_code, 200)
        return csv_table(response.data)

    def pdf_text(self, url):
        """The text a PDF export writes (its text lines are captured while the file is built or served)."""

        written = []
        real = report_exports.Page.write

        def capture(page, text, *args, **options):
            written.append(str(text))
            return real(page, text, *args, **options)

        with patch.object(report_exports.Page, "write", capture):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[:5], b"%PDF-")
        return " ".join(written)

    def reports(self, study_id=None):
        with self.db.session() as session:
            return session.scalars(select(Report).where(Report.study_id == (study_id or self.study_id))
                                   .order_by(Report.id)).all()

    def report_file(self, report_id, name):
        """The bytes of one file of a retained report, downloaded through the member-only file route."""

        with self.db.session() as session:
            artifact_id = session.scalars(select(Artifact.id).where(Artifact.report_id == report_id,
                                                                    Artifact.filename == name)).one()
        response = self.client.get(f"/studies/{self.study_id}/files/{artifact_id}")
        self.assertEqual(response.status_code, 200)
        return response.data


class ExportLabelingTest(WebCase):
    """Deliverable 5: one stakeholder export, the provenance block everywhere, truthful revision labels."""

    def test_the_overview_exports_of_a_revision_print_where_the_data_come_from(self):
        written = []
        real = report_exports.Page.write

        def capture(page, text, *args, **options):
            written.append(str(text))
            return real(page, text, *args, **options)

        with patch.object(report_exports.Page, "write", capture):  # the frozen PDF is built at the commit
            page = self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        table = self.overview_csv(page)
        facts = provenance(table)
        # FIX_PLAN_4 U1: a study without any analysis: no run-derived row or count in its overview-only report.
        self.assertFalse(table["Record_Type"].eq("analyzed_in_this_run").any())
        self.assertEqual(facts["Study"], "Contract study")
        self.assertEqual(facts["Data revision"], "1")
        self.assertEqual(facts["Data source"], "Retained study data")
        self.assertIn("cumulative data through revision 1 (8 specimen(s)); no detailed analysis yet", facts["Scope"])
        self.assertEqual(facts["Source snapshots"], "DEMO-LIMS: 2026-12-02")
        self.assertRegex(facts["Newest import"], r"^\d{4}-\d\d-\d\d \d\d:\d\d UTC \(batch batch-A, source DEMO-LIMS\)$")
        # The export is the retained overview-only report of revision 1 (FIX_PLAN_3 H2: as its page says).
        self.assertEqual(facts["Analysis run"], "No detailed analysis in this report")
        self.assertRegex(facts["Report made"], r"^\d{4}-\d\d-\d\d \d\d:\d\d UTC$")
        self.assertEqual(facts["Freshness"], "Overview includes revision 1; no detailed analysis has completed yet.")
        self.assertEqual(facts["Declared context"], "not specified")
        self.assertIn("laboratory-reported", facts["Outcome source"])
        # The compact PDF is the shared stakeholder export: the same block, then the same cards.
        text = " ".join(written)
        for expected in ["Compact stakeholder overview", "Study: Contract study", "Data revision: 1",
                         "Source snapshots: DEMO-LIMS: 2026-12-02", "Freshness: Overview includes revision 1",
                         "Specimens received: 8", "Genome recovery: 66.7%"]:
            self.assertIn(expected, text)
        self.assertNotIn("Uploaded", text)
        figure = self.client.get(self.overview_link(page, "Overview figure (PNG)"))
        self.assertEqual(figure.data[:8], b"\x89PNG\r\n\x1a\n")
        # The page shows the same block under "Data and methods".
        shown = text_of(page)
        self.assert_shown(shown, "Source snapshots DEMO-LIMS: 2026-12-02", "Data revision 1")
        # One freshness statement per page: the study header states it, so the block below does not repeat it.
        self.assertEqual(shown.count("no detailed analysis has completed yet"), 1)
        report = text_of(self.client.get(f"/studies/{self.study_id}/reports/{self.reports()[0].id}")
                         .get_data(as_text=True))
        self.assert_shown(report, "Freshness Overview includes revision 1; no detailed analysis has completed yet.",
                          "Analysis run No detailed analysis in this report")

    def test_report_pages_state_their_revision_and_whether_it_is_still_current(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        first = self.reports()[0].id
        page = text_of(self.client.get(f"/studies/{self.study_id}/reports/{first}").get_data(as_text=True))
        self.assert_shown(page, "Retained report of data revision 1", "Revision 1 is the study's current revision.",
                          "It holds the overview only")
        self.send("batch-B", "2026-12-09", CONTRACT_B, source="DEMO-LIMS")
        page = text_of(self.client.get(f"/studies/{self.study_id}/reports/{first}").get_data(as_text=True))
        self.assert_shown(page, "The study is now at revision 2", "Specimens received 8")  # it keeps its numbers
        second = self.reports()[1].id
        second_page = text_of(self.client.get(f"/studies/{self.study_id}/reports/{second}").get_data(as_text=True))
        self.assert_shown(second_page, "Revision 2 is the study's current revision.", "Specimens received 10")
        history = text_of(self.client.get(f"/studies/{self.study_id}/history").get_data(as_text=True))
        self.assert_shown(history, "overview of revision 2 (current revision)")
        self.assert_not_shown(history, "overview of revision 1 (current revision)")
        for text in (page, second_page, text_of(self.study_page())):  # nothing of a one-off run on retained pages
            self.assert_not_shown(text, "temporary", "10 minutes", "run the analysis again", "Uploaded snapshot")


class AnalysisLabelingTest(WebCase):
    """The files of a detailed analysis kept in a study name the study and the revision they describe."""

    def test_the_second_cohort_through_the_study_and_the_labels_of_its_analysis_files(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        page = self.analyze()
        # The second, independent cohort with its exact numbers, through the saved-study route.
        self.assert_shown(text_of(page), "Specimens received 11", "Specimens sequenced 7",
                          "Usable representative genomes 5", "Genome recovery 71.4%", "Group Kappa 3 / 5 (60.0%)",
                          "Cluster 72 1 / 5 (20.0%)", "Unassigned 1 / 5 (20.0%)", "Typing coverage 80.0% (4 assigned",
                          "5 linked to sequences analyzed in the detailed analysis of revision 1")
        table = self.overview_csv(page)
        self.assertEqual(summary_values(table), {
            "Specimens received": "11", "Specimens sequenced": "7", "Usable representative genomes": "5",
            "Genome recovery": "71.4%"})
        self.assertEqual(composition(table), {"Group Kappa": ("3", "5"), "Cluster 72": ("1", "5"),
                                              "Unassigned": ("1", "5")})
        self.assertIn("000417", GENOMES)  # the text identifier with leading zeros reached the analysis as text
        # The run's own files: this study and revision, never "Uploaded snapshot".
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        run_csv = csv_table(self.client.get(f"/results/{download_id}/surveillance_overview.csv").data)
        self.assertEqual(set(run_csv["Data_Source"]), {"Retained study data"})
        facts = provenance(run_csv)
        self.assertEqual((facts["Study"], facts["Data revision"]), ("Contract study", "1"))
        self.assertIn("(covers revision 1)", facts["Analysis run"])
        self.assertEqual(facts["Source snapshots"], f"{SOURCE}: 2027-03-01")
        self.assertIn("Study “Contract study”: cumulative data through revision 1 (11 specimen(s))", facts["Scope"])
        summary = json.loads(self.client.get(f"/results/{download_id}/analysis_summary.json").data)["surveillance"]
        self.assertEqual(summary["source_label"], "Retained study data")
        self.assertEqual((summary["provenance"]["study"], summary["provenance"]["revision"]), ("Contract study", 1))
        text = self.pdf_text(f"/results/{download_id}/analysis_report.pdf")
        self.assert_shown(text, "Study: Contract study", "Data revision: 1", "Nextstrain link: not configured.")
        self.assert_not_shown(text, "Uploaded snapshot", "Uploaded register", "NEXTSTRAIN_DATASET_URL")
        workbook = self.client.get(f"/results/{download_id}/analysis_results.xlsx")
        self.assertEqual(workbook.status_code, 200)
        sheet = pd.read_excel(io.BytesIO(workbook.data), sheet_name="Surveillance overview", dtype=str)
        self.assertEqual(set(sheet["Data_Source"]), {"Retained study data"})
        # The retained analysis report holds the same statements in every one of its files.
        report = self.reports()[-1]
        self.assertEqual(report.kind, "analysis")
        frozen = json.loads(self.report_file(report.id, "analysis_summary.json"))["surveillance"]
        self.assertEqual(frozen["provenance"]["study"], "Contract study")
        frozen_csv = provenance(csv_table(self.report_file(report.id, "surveillance_overview.csv")))
        self.assertEqual(frozen_csv["Freshness"],
                         "Overview includes revision 1; detailed analysis is up to date (revision 1).")
        report_page = text_of(self.client.get(f"/studies/{self.study_id}/reports/{report.id}").get_data(as_text=True))
        self.assert_shown(report_page, "It includes the detailed analysis of revision 1.")

    def test_exports_beside_the_overview_belong_to_the_revision_shown(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        self.analyze()
        update = "Specimen_ID,Sample_Kind,Sequenced,Received_Date\nKX-0200,individual,no,2027-03-04\n"
        page = self.send("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))
        shown = text_of(page)
        self.assert_shown(shown, "Overview includes revision 2; detailed analysis last completed for revision 1.",
                          "Specimens received 12")
        table = self.overview_csv(page)
        self.assertEqual(summary_values(table)["Specimens received"], "12")
        facts = provenance(table)
        self.assertEqual(facts["Data revision"], "2")
        # The export buttons give the retained overview-only report of revision 2 (FIX_PLAN_4 U1): it names the
        # detailed analysis its linked and analyzed counts come from, with the time the page itself shows.
        time = re.search(r"Analysis run (\d{4}-\d\d-\d\d \d\d:\d\d UTC) \(covers revision 1\)", shown).group(1)
        sentence = f"none for revision 2; linked and analyzed counts use the detailed analysis of revision 1 ({time})"
        self.assertEqual(facts["Analysis run"], sentence)
        self.assertEqual(facts["Freshness"],
                         "Overview includes revision 2; detailed analysis last completed for revision 1.")
        # The detailed files below are labeled with their own revision, on the page and inside the files.
        self.assert_shown(shown, "Detailed analysis of revision 1", "Older than the overview (revision 2)")
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        run_facts = provenance(csv_table(self.client.get(f"/results/{download_id}/surveillance_overview.csv").data))
        self.assertEqual(run_facts["Data revision"], "1")
        # A selection changes the overview only: the detailed sections say they are not filtered.
        filtered = text_of(self.study_page("?site=Riverside+Annex"))
        self.assert_shown(filtered, "Filtered view: site Riverside Annex.", "Specimens received 5",
                          "all analyzed data of revision 1 (not filtered)",
                          "From the detailed analysis of revision 1; not affected by overview filters.",
                          "2 linked to sequences analyzed in the detailed analysis of revision 1")
        # FIX_PLAN_2 E5: the retained overview-only report of revision 2 has no detailed sections and says so.
        kept = [item for item in self.reports() if item.kind == "overview"][-1]
        report_page = text_of(self.client.get(f"/studies/{self.study_id}/reports/{kept.id}").get_data(as_text=True))
        self.assert_shown(report_page, "It holds the overview only", "Analysis run " + sentence)
        self.assert_not_shown(report_page, "detailed sections use", "(covers revision",  # the disclosure too
                              "No detailed analysis in this report", "in this run")
        # The report's own CSV says the same (made from a copy; the stored overview is unchanged).
        frozen = csv_table(self.report_file(kept.id, "surveillance_overview.csv"))
        facts = provenance(frozen)
        self.assertEqual(facts["Analysis run"], sentence)
        self.assertNotIn("detailed sections use", facts["Scope"])
        everything = frozen.astype(str).to_csv()
        self.assertNotIn("detailed sections use", everything)
        self.assertNotIn("(covers revision", everything)
        self.assertNotIn("in this run", everything)
        counted = frozen[frozen["Record_Type"].eq("analyzed_in_this_run")]
        self.assertTrue(len(counted))
        self.assertEqual(set(counted["Detail"].str.contains("in the detailed analysis of revision 1")), {True})
        # The PNG and the PDF print the same provenance lines (one function makes the sentence).
        self.assertIn(("Analysis run", sentence), provenance_lines(reports.overview_only(kept.overview)))
        self.assertIn("detailed sections use the analysis of revision 1", kept.overview["scope"])
        analysed = [item for item in self.reports() if item.kind == "analysis"][-1]
        analysis_page = text_of(self.client.get(f"/studies/{self.study_id}/reports/{analysed.id}")
                                .get_data(as_text=True))
        self.assertRegex(analysis_page, r"Analysis run \d{4}-\d\d-\d\d \d\d:\d\d UTC \(covers revision 1\)")

    def assert_buttons_name_the_analysis_shown(self):
        """FIX_PLAN_5 A1/A7: at revision 2 with an analysis of revision 1 made after the commit, the export
        buttons build the overview now and print the analysis the page names; the frozen report keeps its files."""

        page = self.study_page()
        shown = text_of(page)
        time = re.search(r"Analysis run (\d{4}-\d\d-\d\d \d\d:\d\d UTC) \(covers revision 1\)", shown).group(1)
        links = [self.overview_link(page, label) for label in reports.OVERVIEW_FILES.values()]
        self.assertTrue(all(f"/studies/{self.study_id}/overview/" in url for url in links), links)
        self.assert_shown(shown, "The export buttons give the whole revision 2, built now with the detailed analysis "
                                 "shown here; the retained report of this revision was made before that analysis and "
                                 "is under History and reports.")
        self.assert_not_shown(shown, "The export buttons give the retained report", "with the current study settings")
        table = self.overview_csv(page)
        facts = provenance(table)
        self.assertEqual(facts["Data revision"], "2")
        self.assertEqual(facts["Analysis run"], f"{time} (covers revision 1)")  # the page's own words
        counted = table[table["Record_Type"].eq("analyzed_in_this_run")]
        self.assertTrue(len(counted))
        self.assertIn("uploaded sequence records in the detailed analysis of revision 1", set(counted["Detail"]))
        self.assertNotIn("in this run", table.astype(str).to_csv())
        written = self.pdf_text(links[2])
        self.assertIn(time, written)
        self.assertIn("in the detailed analysis of revision 1", written)
        kept = [item for item in self.reports() if item.kind == "overview"][-1]  # unchanged, with its own files
        frozen = provenance(csv_table(self.report_file(kept.id, "surveillance_overview.csv")))
        self.assertNotIn(time, frozen["Analysis run"])

    def test_a1_an_earlier_revision_analyzed_after_the_commit_changes_the_buttons_too(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        update = "Specimen_ID,Sample_Kind,Sequenced,Received_Date\nKX-0200,individual,no,2027-03-04\n"
        self.send("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))
        with redirect_stdout(io.StringIO()):
            study_views.run_detailed_analysis(self.study_id, self.owner_id, 1)
        self.assert_buttons_name_the_analysis_shown()

    def test_a1_a_second_analysis_of_an_earlier_revision_changes_the_buttons_too(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        self.analyze()
        update = "Specimen_ID,Sample_Kind,Sequenced,Received_Date\nKX-0200,individual,no,2027-03-04\n"
        page = self.send("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))
        self.assert_shown(text_of(page), "The export buttons give the retained report of the whole revision 2.")
        with redirect_stdout(io.StringIO()):
            study_views.run_detailed_analysis(self.study_id, self.owner_id, 1)
        with self.db.session() as session:  # a later minute, so the two analyses print different times
            run = session.scalars(select(study_views.AnalysisRun).order_by(study_views.AnalysisRun.id.desc())).first()
            run.finished_at = run.finished_at + timedelta(hours=2)
        self.assert_buttons_name_the_analysis_shown()

    def test_an_expired_study_link_says_to_reopen_the_study_page(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        page = self.analyze()
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        with web.RESULT_LOCK:  # the entry is too old to be served but nothing has evicted it yet
            created, files = web.RESULT_DOWNLOADS[download_id]
            web.RESULT_DOWNLOADS[download_id] = (created - web.RESULT_DOWNLOAD_SECONDS - 5, files)
        gone = self.client.get(f"/results/{download_id}/surveillance_overview.csv")
        self.assertEqual(gone.status_code, 404)
        self.assertIn(b"Reopen the study page", gone.data)
        self.assertNotIn(b"run the analysis again", gone.data)
        outsider, _ = self.login("outsider")  # a non-member learns nothing about the study
        self.assertIn(b"run the analysis again", outsider.get(f"/results/{download_id}/surveillance_overview.csv").data)
        self.study_page()  # reopening puts the files back
        self.assertEqual(self.client.get(f"/results/{download_id}/surveillance_overview.csv").status_code, 200)
        self.assertEqual(self.client.get(f"/results/{download_id}/analysis_report.pdf").data[:5], b"%PDF-")


class ContractTest(WebCase):
    """The input contract's Batch A and Batch B, verbatim, through the batch form."""

    def cards(self, page):
        return summary_values(self.overview_csv(page))

    def test_batch_a_then_batch_b_and_a_repeat(self):
        preview, batch_id = self.stage("batch-A", "2026-12-02", (CONTRACT_A, "register_2026-12-02.csv"),
                                       source="DEMO-LIMS")
        self.assert_shown(text_of(preview), "8 new specimens", "0 changed specimens")
        page_a = self.commit(batch_id)
        self.assert_shown(text_of(page_a), "Specimens received 8", "Specimens sequenced 6",
                          "Usable representative genomes 4", "Genome recovery 66.7%", "Genotype A 2 / 4 (50.0%)",
                          "Genotype B 1 / 4 (25.0%)", "Unassigned 1 / 4 (25.0%)", "Typing coverage 75.0% (3 assigned")
        table = self.overview_csv(page_a)
        self.assertEqual(summary_values(table), {"Specimens received": "8", "Specimens sequenced": "6",
                                                 "Usable representative genomes": "4", "Genome recovery": "66.7%"})
        weeks = table[table["Record_Type"].eq("genotype_by_collection_week") & table["Value"].ne("0")]
        self.assertEqual(sorted(zip(weeks["Period_Start"], weeks["Metric"], weeks["Numerator"], weeks["Denominator"])),
                         [("2026-11-23", "Genotype A", "1", "2"), ("2026-11-23", "Genotype B", "1", "2"),
                          ("2026-11-30", "Genotype A", "1", "2"), ("2026-11-30", "Unassigned", "1", "2")])
        report_a = self.reports()[0].id
        frozen_a = self.report_file(report_a, "surveillance_overview.csv")

        preview, batch_id = self.stage("batch-B", "2026-12-09", (CONTRACT_B, "register_2026-12-09.csv"),
                                       source="DEMO-LIMS")
        self.assert_shown(text_of(preview), "2 new specimens", "1 changed specimens", "DEMO-SP007",
                          "sequenced: no → yes")
        page_b = self.commit(batch_id)
        expected_b = ["Specimens received 10", "Specimens sequenced 8", "Usable representative genomes 6",
                      "Genome recovery 75.0%", "Genotype A 3 / 6 (50.0%)", "Genotype B 2 / 6 (33.3%)",
                      "Unassigned 1 / 6 (16.7%)", "Typing coverage 83.3% (5 assigned",
                      "Cumulative through revision 2 (10 specimen(s))"]
        self.assert_shown(text_of(page_b), *expected_b)
        table = self.overview_csv(page_b)
        self.assertEqual(composition(table), {"Genotype A": ("3", "6"), "Genotype B": ("2", "6"),
                                              "Unassigned": ("1", "6")})
        coverage = table[table["Metric"].eq("Typing coverage")].iloc[0]
        self.assertEqual((coverage["Numerator"], coverage["Denominator"]), ("5", "6"))
        statuses = dict(zip(table.loc[table["Record_Type"].eq("status"), "Metric"],
                            table.loc[table["Record_Type"].eq("status"), "Value"]))
        self.assertEqual((statuses["Not yet sequenced"], statuses["Sequenced without a usable genome (QC fail)"]),
                         ("2", "2"))
        self.assertEqual(provenance(table)["Source snapshots"], "DEMO-LIMS: 2026-12-09")

        # The same batch again, under its key and under a new key: nothing is counted twice.
        preview, repeat = self.stage("batch-B", "2026-12-09", (CONTRACT_B, "register_2026-12-09.csv"),
                                     source="DEMO-LIMS")
        self.assert_shown(text_of(preview), "Identical to batch batch-B", "committing it again changes nothing")
        self.assert_shown(text_of(self.commit(repeat)), "nothing changed")
        preview, again = self.stage("batch-B-resent", "2026-12-09", (CONTRACT_B, "resent.csv"), source="DEMO-LIMS")
        self.assert_shown(text_of(preview), "0 new specimens", "0 changed specimens", "3 unchanged")
        self.assert_shown(text_of(self.commit(again)), "Every record matches the study already; nothing changed.")
        self.assert_shown(text_of(self.study_page()), *expected_b)
        self.assertEqual((self.count(Specimen), len(self.reports())), (10, 2))

        # Batch A's report keeps 8 / 6 / 4 and 66.7%, also after a restart with an empty result cache.
        study_views.configure(self.url, self.folder / "artifacts")
        self.db, self.store = study_views.database(), study_views.artifact_store()
        with web.RESULT_LOCK:
            web.RESULT_DOWNLOADS.clear()
        self.assertEqual(self.report_file(report_a, "surveillance_overview.csv"), frozen_a)
        report = text_of(self.client.get(f"/studies/{self.study_id}/reports/{report_a}").get_data(as_text=True))
        self.assert_shown(report, "Specimens received 8", "Specimens sequenced 6", "Usable representative genomes 4",
                          "Genome recovery 66.7%", "The study is now at revision 2")
        self.assert_shown(text_of(self.study_page()), *expected_b)
        outsider, _ = self.login("outsider")
        self.assertEqual(outsider.get(f"/studies/{self.study_id}/reports/{report_a}").status_code, 404)


class SavedShapesTest(WebCase):
    """A retained report and a saved results page written by commit 108a410 still open (saved shapes rule)."""

    def test_a_report_overview_and_a_results_page_of_the_earlier_version_still_render(self):
        saved = json.loads((FIXTURES / "overview_saved_by_108a410.json").read_text(encoding="utf-8"))
        old_page = (FIXTURES / "results_page_saved_by_108a410.pickle").read_bytes()
        files = {**COHORT_FILES, "file_snv": (POOLED_CALLS, "pool_calls.csv")}
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), files)
        self.analyze()
        # Put the stored objects into the shape that commit wrote them in: the first report's overview JSON and
        # the saved results page of the run (the only rows this test writes directly).
        with self.db.session() as session:
            report = session.scalars(select(Report).order_by(Report.id)).first()
            report.overview = saved["report_overview"]
            report_id = report.id
            snapshot = session.scalars(select(Artifact).where(Artifact.kind == "analysis_snapshot")).one()
            snapshot.storage_key, snapshot.sha256, snapshot.size = self.store.put(old_page)
        with web.RESULT_LOCK:
            web.RESULT_DOWNLOADS.clear()
        response = self.client.get(f"/studies/{self.study_id}/reports/{report_id}")
        self.assertEqual(response.status_code, 200)
        shown = text_of(response.get_data(as_text=True))
        self.assert_shown(shown, "Specimens received 8", "Specimens sequenced 6", "Usable representative genomes 4",
                          "Genome recovery 66.7%", "Genotype A 2 / 4 (50.0%)", saved["report_overview"]["scope"],
                          "Provenance and declared context of the overview")
        # The study page: the live overview of the revision above the sections of the page saved by 108a410.
        response = self.client.get(f"/studies/{self.study_id}")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        shown = text_of(page)
        self.assert_shown(shown, "Specimens received 11", "Genome recovery 71.4%", "Main findings",
                          "Detailed analysis of revision 1", "Data and methods",
                          "5 linked to sequences analyzed in the detailed analysis of revision 1")
        for section in ['id="overview"', 'id="cross-source"', 'id="downloads"']:
            self.assertIn(section, page)
        # Its links carry the saved page's own result id; the retained files are served under it to members only.
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        self.assertEqual(self.client.get(f"/results/{download_id}/surveillance_overview.csv").status_code, 200)
        self.assertEqual(web.app.test_client().get(f"/results/{download_id}/surveillance_overview.csv").status_code,
                         404)
        # A selection, the history and a new batch all work on top of the earlier objects.
        self.assert_shown(text_of(self.study_page("?site=Riverside+Annex")), "Filtered view: site Riverside Annex.")
        self.assertEqual(self.client.get(f"/studies/{self.study_id}/history").status_code, 200)
        update = "\n".join(["Specimen_ID,Sample_Kind,Sequenced", "KX-0200,individual,no", ""])
        self.assert_shown(text_of(self.send("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))),
                          "Overview includes revision 2; detailed analysis last completed for revision 1.")


class SourceSystemTest(WebCase):
    """Deliverable 1: a specimen is its source system plus its ID, on every page and in every link."""

    def files_of(self, page):
        """{file name: artifact id} of the "earlier files" list on the batch form."""

        return {name: int(value) for value, name in re.findall(
            r'name="replaces" value="(\d+)"[^>]*>\s*<span>([^:<]+):', page)}

    def test_two_sources_sharing_a_specimen_id_stay_two_specimens_with_their_own_representatives(self):
        north = register_of(COHORT, ["000417", "KX-0103"])
        # Another laboratory uses the ID 000417 for a different specimen, represented by another sequence.
        south = register_of(edited(COHORT, {"KX-0102": {"Location_Name": "South Quay Clinic"}}),
                            ["KX-0102", "KX-0104"]).replace("KX-0102,", "000417,")
        self.send("north-1", "2027-03-01", (north, "north_accessions.csv"), COHORT_FILES, source="LAB-NORTH")
        page = self.send("south-1", "2027-03-04", (south, "south_accessions.csv"), source="LAB-SOUTH")
        shown = text_of(page)
        self.assert_shown(shown, "Cumulative through revision 2 (4 specimen(s))", "Specimens received 4",
                          "Usable representative genomes 4", "LAB-NORTH: 2027-03-01 · LAB-SOUTH: 2027-03-04",
                          "LAB-NORTH: 2 specimen(s); LAB-SOUTH: 2 specimen(s).",
                          "1 specimen ID(s) are used by more than one source and are counted as separate specimens",
                          "000417 (LAB-NORTH), 000417 (LAB-SOUTH)")
        table = self.overview_csv(page)
        self.assertEqual(summary_values(table)["Specimens received"], "4")
        facts = provenance(table)
        self.assertEqual(facts["Source snapshots"], "LAB-NORTH: 2027-03-01; LAB-SOUTH: 2027-03-04")
        sources = table[table["Record_Type"].eq("source_system")]
        self.assertEqual(dict(zip(sources["Metric"], sources["Value"])), {"LAB-NORTH": "2", "LAB-SOUTH": "2"})
        shared = table[table["Record_Type"].eq("specimen_id_in_several_sources")]
        self.assertEqual(list(shared["Metric"]), ["000417 (LAB-NORTH); 000417 (LAB-SOUTH)"])
        # History and the specimen pages keep the two apart.
        history = self.client.get(f"/studies/{self.study_id}/history?specimen=000417").get_data(as_text=True)
        self.assert_shown(text_of(history), "000417 (LAB-NORTH)", "000417 (LAB-SOUTH)")
        links = re.findall(r'href="(/studies/\d+/specimens/\d+)">000417</a> \(([A-Z-]+)\)', history)
        self.assertEqual(sorted(source for _, source in links), ["LAB-NORTH", "LAB-SOUTH"])
        for url, source in links:
            specimen = text_of(self.client.get(url).get_data(as_text=True))
            other = "LAB-SOUTH" if source == "LAB-NORTH" else "LAB-NORTH"
            self.assert_shown(specimen, f"000417 ({source}) is one of 2 specimens of this study with the ID 000417",
                              f"000417 ({other})", "never merged")
            sequence = "ISO-000417" if source == "LAB-NORTH" else "ISO-KX0102"
            self.assert_shown(specimen, f"representative sequence id: {sequence}")
        # Each specimen links to its own representative sequence in the detailed analysis.
        page = self.analyze()
        shown = text_of(page)
        self.assert_shown(shown, "4 linked to sequences analyzed in the detailed analysis of revision 2",
                          "4 of 4 representative sequence ID(s) match a sequence analyzed in the detailed analysis "
                          "of revision 2")
        self.assert_not_shown(shown, "Not linked, with the reason")

    def test_a_representative_that_cannot_be_linked_is_listed_with_its_reason(self):
        records = records_of(GENOMES)
        four = [name for name in records if name != "ISO-KX0104"]
        files = {"file_fasta": (fasta_of(records, four), "isolates_run1.fasta"),
                 "file_metadata": (sheet_of(four), "isolates_run1.csv"),
                 "file_reference": (REFERENCE_FASTA, "ref_backbone.fasta")}
        self.send("run-1", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), files)
        shown = text_of(self.analyze())
        self.assert_shown(shown, "4 of 5 representative sequence ID(s) match", "Not linked, with the reason (1",
                          "ISO-KX0104 (specimen KX-0104): no sequence with this ID has been imported into the study.",
                          "Usable representative genomes 5")  # the register outcome is still counted as reported
        # The sequence arrives in a later batch: until the analysis is run again, the page says exactly that.
        late = {"file_fasta": (fasta_of(records, ["ISO-KX0104"]), "isolates_run2.fasta"),
                "file_metadata": (sheet_of(["ISO-KX0104"]), "isolates_run2.csv")}
        page = self.send("run-2", "2027-03-03", files=late)
        self.assert_shown(text_of(page), "ISO-KX0104 (specimen KX-0104): its sequence was imported in revision 2, "
                                         "after the analyzed revision 1.")
        table = self.overview_csv(page)
        rows = table[table["Record_Type"].eq("representative_not_linked")]
        self.assertEqual(list(zip(rows["Metric"], rows["Value"])), [("KX-0104", "ISO-KX0104")])
        self.assertIn("imported in revision 2", rows["Detail"].iloc[0])
        shown = text_of(self.analyze())
        self.assert_shown(shown, "5 of 5 representative sequence ID(s) match")
        self.assert_not_shown(shown, "Not linked, with the reason")
        # The laboratory withdraws the second run's files: the record is superseded, and the page says so.
        form = self.client.get(f"/studies/{self.study_id}/batches/new").get_data(as_text=True)
        earlier = self.files_of(form)
        preview, batch_id = self.stage("withdraw-run-2", "2027-03-05", scientific_mode="replace",
                                       note="run 2 was contaminated",
                                       replaces=[earlier["isolates_run2.fasta"], earlier["isolates_run2.csv"]])
        self.assert_shown(text_of(preview), "names sequence ISO-KX0104 as its representative",
                          "no longer among the study's active sequences")
        self.commit(batch_id)
        shown = text_of(self.analyze())
        self.assert_shown(shown, "4 of 5 representative sequence ID(s) match",
                          "ISO-KX0104 (specimen KX-0104): its sequence record is no longer used: replaced as a whole: "
                          "run 2 was contaminated (batch withdraw-run-2, revision 3).")

    def test_pooled_libraries_link_within_the_source_system_that_imported_them(self):
        pooled = register_of(POOLED_REGISTER)
        self.send("pools-feb", "2027-03-01", (pooled, "harbor_pools.csv"), POOLED_FILES, source="HARBOR-LIMS")
        # A second laboratory registers its own pooled specimen under the ID PW-0901.
        self.send("river-pools", "2027-03-02", (register_of(POOLED_REGISTER, ["PW-0901"]), "river_pools.csv"),
                  source="RIVER-LIMS")
        page = self.analyze()
        shown = text_of(page)
        # Three libraries, two specimens: both are HARBOR-LIMS's own; RIVER-LIMS's PW-0901 is not linked.
        # FIX_PLAN_2 E3: a pooled-only page states the counts once, in the summary sentence.
        self.assert_shown(shown, "Pooled specimens in the register: 4 (3 sequenced), 2 linked to the pooled analysis.",
                          "3 libraries for 2 specimen(s) of the revision")
        self.assert_not_shown(shown, "Not linked, because several sources use the ID")
        table = self.overview_csv(page)
        linked = table[table["Metric"].eq("Pooled specimens linked to the pooled analysis")]
        self.assertEqual(list(linked["Value"]), ["2"])
        self.assertEqual(len(table[table["Record_Type"].eq("pooled_library_not_linked")]), 0)

    def test_a_pooled_link_that_two_sources_could_claim_is_reported_as_ambiguous(self):
        self.send("pools-feb", "2027-03-01", (register_of(POOLED_REGISTER), "harbor_pools.csv"), source="HARBOR-LIMS")
        self.send("river-pools", "2027-03-02", (register_of(POOLED_REGISTER, ["PW-0901"]), "river_pools.csv"),
                  source="RIVER-LIMS")
        # The variant table comes from a third system (the sequencing pipeline), which registers no specimens.
        self.send("pipeline-run-7", "2027-03-03", files=POOLED_FILES, source="SEQ-PIPELINE")
        page = self.analyze()
        shown = text_of(page)
        # PW-0902 exists once in the study and is linked; PW-0901 exists in two sources and is not guessed.
        self.assert_shown(shown, "Pooled specimens in the register: 4 (3 sequenced), 1 linked to the pooled analysis.",
                          "Not linked, because several sources use the ID and the importing source has none: "
                          "PL-0901-a names PW-0901, a pooled specimen of HARBOR-LIMS and RIVER-LIMS; "
                          "PL-0901-b names PW-0901, a pooled specimen of HARBOR-LIMS and RIVER-LIMS.")
        table = self.overview_csv(page)
        rows = table[table["Record_Type"].eq("pooled_library_not_linked")]
        self.assertEqual(list(zip(rows["Metric"], rows["Value"])), [("PL-0901-a", "PW-0901"), ("PL-0901-b", "PW-0901")])
        linked = table[table["Metric"].eq("Pooled specimens linked to the pooled analysis")]
        self.assertEqual(list(linked["Value"]), ["1"])
        self.assertIn("several sources use the ID", linked["Detail"].iloc[0])
        self.assert_run_files_agree(1)

    def assert_run_files_agree(self, linked):
        """Every file of the analysis report states the same pooled links and one analysis time (the run's finish)."""

        report = [item for item in self.reports() if item.kind == "analysis"][-1]
        self.assertEqual(report.overview["pooled"]["linked"], linked)
        summary = json.loads(self.report_file(report.id, report_exports.SUMMARY_NAME))["surveillance"]
        self.assertEqual(summary["pooled"]["linked"], linked)
        self.assertIn(f", {linked} linked to the pooled analysis.", summary["summary"])
        self.assertEqual(summary["analysis_time"], report.overview["analysis_time"])
        self.assertNotEqual(summary["analysis_time"], "Not yet run")
        sheet = pd.read_excel(io.BytesIO(self.report_file(report.id, report_exports.XLSX_NAME)),
                              sheet_name="Surveillance overview", dtype=object)
        row = sheet[sheet["Metric"].eq("Pooled specimens linked to the pooled analysis")]
        self.assertEqual([int(value) for value in row["Value"]], [linked])
        self.assertEqual(set(sheet["Analysis_Time"]), {report.overview["analysis_time"]})
        with self.db.session() as session:  # the run's own result file, as the results page downloads it
            artifact_id = session.scalars(select(Artifact.id).where(
                Artifact.analysis_run_id == report.analysis_run_id, Artifact.kind == "result_file",
                Artifact.filename == "surveillance_overview.csv")).one()
        result_csv = csv_table(self.client.get(f"/studies/{self.study_id}/files/{artifact_id}").data)
        row = result_csv[result_csv["Metric"].eq("Pooled specimens linked to the pooled analysis")]
        self.assertEqual(list(row["Value"]), [str(linked)])
        self.assertEqual(set(result_csv["Analysis_Time"]), {report.overview["analysis_time"]})

    def test_numbers_1_the_files_of_a_study_run_use_the_source_aware_pooled_links(self):
        self.send("pools-feb", "2027-03-01", (register_of(POOLED_REGISTER), "harbor_pools.csv"), POOLED_FILES,
                  source="HARBOR-LIMS")
        self.send("river-pools", "2027-03-02", (register_of(POOLED_REGISTER, ["PW-0901"]), "river_pools.csv"),
                  source="RIVER-LIMS")
        self.analyze()
        self.assert_run_files_agree(2)


class LongListsTest(unittest.TestCase):
    """numbers-5: the study CSV carries every listed row and the totals; only the page shows the first 50."""

    def test_numbers_5_the_study_csv_carries_every_unlinked_ambiguous_and_shared_row(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        from flask import render_template_string

        from genomics.surveillance_overview import build_overview
        from genomics.surveillance_register import parse_text
        from studies.reports import study_table
        from studies.state import add_sources, explain_unlinked, link_pooled

        header = ("Specimen_ID,Sample_Kind,Representative_Sequence_ID,Collection_Date,Received_Date,Sequenced,"
                  "Genome_QC_Status,Genome_QC_Rule\n")
        rows = [f"S{number:03d},individual,Q{number:03d},2027-01-05,2027-01-06,yes,pass,R" for number in range(120)]
        rows += [f"P{number:03d},pooled,,2027-01-05,2027-01-06,yes,," for number in range(60)]
        register = parse_text(header + "\n".join(rows) + "\n")
        table = register["table"]
        # Every specimen is registered by two sources (180 shared IDs); the pooled libraries name IDs of both.
        table = pd.concat([table.assign(Source_System="LAB-A"), table.assign(Source_System="LAB-B")],
                          ignore_index=True)
        table["Specimen_Key"] = table["Source_System"] + "|" + table["Specimen_ID"]
        table["Specimen_Label"] = table["Specimen_ID"] + " (" + table["Source_System"] + ")"
        register = {**register, "table": table}
        ids = {"sequences": {"Q000"}, "pooled_specimens": set(), "pooled_libraries": set(),
               "pooled_specimen_column": True}
        overview = build_overview({"individual": None, "pooled": None}, register, ids=ids,
                                  provenance={"sources": [{"source": "LAB-A", "snapshot": None},
                                                          {"source": "LAB-B", "snapshot": None}]})
        session = MagicMock()
        session.execute.return_value.all.return_value = []  # no sequence of the study was imported
        run = SimpleNamespace(study_id=1, input_manifest={"library_specimens": {
            f"LIB-{number:03d}": {"specimen": f"P{number:03d}", "source": "SEQ-PIPELINE"} for number in range(60)}})
        add_sources(overview, table)
        explain_unlinked(session, overview, table, run, 1)
        link_pooled(overview, table, table, run, ids)
        csv = study_table(overview)
        self.assertEqual(len(csv[csv["Record_Type"].eq("representative_not_linked")]), 238)  # 119 IDs x 2 sources
        self.assertEqual(len(csv[csv["Record_Type"].eq("pooled_library_not_linked")]), 60)
        self.assertEqual(len(csv[csv["Record_Type"].eq("specimen_id_in_several_sources")]), 180)
        totals = csv[csv["Record_Type"].eq("linkage")]
        totals = dict(zip(totals["Metric"], totals["Value"]))
        self.assertEqual(totals["Representative sequences linked to the analyzed sequences"], 1)
        self.assertEqual(totals["Representative sequences not linked"], 119)
        self.assertEqual(totals["Specimens whose representative sequence is not linked, with a reason"], 238)
        self.assertEqual(totals["Pooled libraries not linked (ambiguous)"], 60)
        self.assertEqual(totals["Specimen IDs used by more than one source"], 180)
        # The page names the first 50 and says how many more.
        with web.app.test_request_context("/"):
            block = flat(render_template_string(
                "{% from '_surveillance_overview.html' import register_checks %}{{ register_checks(sv) }}",
                sv=overview))
        self.assertEqual(block.count("no sequence with this ID has been imported"), 50)
        self.assertIn("… and 188 more (all are in the overview CSV).", block)


    def test_beyond_placeholder_library_entries_are_not_counted_as_libraries(self):
        from types import SimpleNamespace

        from studies.state import link_pooled

        table = pd.DataFrame({"Specimen_ID": ["PW-1", "PW-2"], "Source_System": ["LAB-A", "LAB-A"],
                              "Specimen_Key": ["LAB-A|PW-1", "LAB-A|PW-2"], "Sample_Kind": ["pooled", "pooled"]})
        ids = {"sequences": set(), "pooled_specimens": {"PW-1", "PW-2"}, "pooled_libraries": set(),
               "pooled_specimen_column": True}
        overview = {"pooled": {"linked": 2, "link_note": ""}, "gaps": []}
        link_pooled(overview, table, table, SimpleNamespace(input_manifest={}), ids)  # a run without the list
        pooled = overview["pooled"]
        self.assertEqual((pooled["linked"], pooled["libraries_linked"]), (2, 0))
        self.assertNotIn("libraries for", pooled["link_note"])
        self.assertIn("2 specimen(s) of the revision", pooled["link_note"])
        self.assertIn("this run did not record its library IDs", pooled["link_note"])

    def test_numbers_beyond_an_empty_selection_states_no_snapshot_of_sources_not_in_view(self):
        from studies.state import scope_snapshot

        snapshots = [{"source": "LAB-A", "snapshot": "2027-03-01"}, {"source": "LAB-B", "snapshot": "2027-03-04"}]
        table = pd.DataFrame({"Specimen_ID": ["S1"], "Source_System": ["LAB-B"]})
        self.assertEqual(scope_snapshot(snapshots, table), "2027-03-04")
        self.assertIsNone(scope_snapshot(snapshots, table.iloc[0:0]))  # nothing in view: no snapshot
        self.assertEqual(scope_snapshot(snapshots, pd.DataFrame({"Specimen_ID": ["S1"]})),
                         "per source: LAB-A 2027-03-01, LAB-B 2027-03-04")  # no source column: all, as before

    def test_numbers_3_an_ambiguous_placeholder_is_a_pooled_specimen_not_a_library(self):
        from types import SimpleNamespace

        from studies.reports import study_table
        from studies.state import link_pooled

        # PW-1 is a pooled specimen of two sources; the run did not record its library IDs (no list).
        table = pd.DataFrame({"Specimen_ID": ["PW-1", "PW-1", "PW-2"], "Source_System": ["LAB-A", "LAB-B", "LAB-A"],
                              "Specimen_Key": ["LAB-A|PW-1", "LAB-B|PW-1", "LAB-A|PW-2"],
                              "Sample_Kind": ["pooled", "pooled", "pooled"]})
        ids = {"sequences": set(), "pooled_specimens": {"PW-1", "PW-2"}, "pooled_libraries": set(),
               "pooled_specimen_column": True}
        overview = {"pooled": {"linked": 3, "link_note": "", "registered": 3, "sequenced": 3, "received": 3,
                               "sequencing_unknown": 0}, "gaps": [], "metrics": [], "run_counts": [],
                    "source_label": "x", "analysis_time": "t", "scope": "s", "provenance": {}}
        link_pooled(overview, table, table, SimpleNamespace(input_manifest={}), ids)
        pooled = overview["pooled"]
        self.assertEqual((pooled["linked"], pooled["ambiguous_count"]), (1, 0))
        # FIX_PLAN_4 U4: the note and the gap count the specimens behind the ID, so registered = linked + not linked.
        self.assertIn("Not linked: the 2 pooled specimens with the ID PW-1 (LAB-A, LAB-B), for which this run "
                      "recorded no library or source.", pooled["link_note"])
        self.assertEqual([gap["missing"] for gap in overview["gaps"]],
                         ["The library and source system of the pooled files for 2 pooled specimens whose ID "
                          "several sources registered (PW-1: LAB-A, LAB-B)"])
        self.assertEqual(pooled["unmatched_libraries"], 0)
        self.assertNotIn("not a pooled specimen", pooled["link_note"])
        texts = pooled["link_note"] + " " + json.dumps(overview["gaps"])
        for wrong in ["(library of", "pooled library", "the importing source has none"]:
            self.assertNotIn(wrong, texts)
        csv = study_table(overview)
        self.assertEqual(len(csv[csv["Record_Type"].eq("pooled_library_not_linked")]), 0)
        totals = csv[csv["Record_Type"].eq("linkage")]
        self.assertEqual(dict(zip(totals["Metric"], totals["Value"])).get("Pooled libraries not linked (ambiguous)"),
                         0)
        # A placeholder whose Specimen_ID is not registered (PW-9) is not called a library (verifier's h3_probe.py).
        ids["pooled_specimens"] = {"PW-1", "PW-2", "PW-9"}
        overview["pooled"].update(linked=3, link_note="")
        overview["gaps"] = []
        link_pooled(overview, table, table, SimpleNamespace(input_manifest={}), ids)
        pooled = overview["pooled"]
        self.assertEqual(pooled["unmatched_libraries"], 0)
        self.assertIn(" The pooled files name 1 Specimen_ID(s) that are not pooled specimens of this study.",
                      pooled["link_note"])
        self.assertNotIn("library names", pooled["link_note"])
        # A real library with an unknown Specimen_ID is still counted as a library.
        run = SimpleNamespace(input_manifest={"library_specimens": {"LIB-9": {"specimen": "PW-9", "source": "LAB-A"}}})
        ids.update(pooled_specimens={"PW-9"}, pooled_libraries={"LIB-9"})
        overview["pooled"].update(linked=3, link_note="")
        link_pooled(overview, table, table, run, ids)
        self.assertEqual(overview["pooled"]["unmatched_libraries"], 1)
        self.assertIn("1 library names a Specimen_ID that is not a pooled specimen of this study.",
                      overview["pooled"]["link_note"])


CONTEXT = {"pathogen": "Synthetic test virus", "genome_scope": "partial_region", "region": "VP1",
           "qc_policy": "TESTLAB-QC-r3", "qc_source": "imported", "typing_scheme": "TESTLAB-SCHEME",
           "typing_version": "r2", "typing_source": "reference laboratory", "receipt_by_contract": "on"}
DATASET = "https://nextstrain.example.org/groups/testlab/harbor"
BUILD = {"url": DATASET, "build_label": "2027-03 weekly build", "build_date": "2027-03-02",
         "source_revision": "revision 1 of this study"}
# The build's own list: a heading line, three genomes of the study, and one genome the study does not hold.
BUILD_LIST = "\n".join(["strain", "ISO-000417", "ISO-KX0102", "ISO-KX0103", "ISO-ELSEWHERE", ""])


class SettingsTest(WebCase):
    """Deliverable 4: owners declare the context and the Nextstrain connection; every change is recorded."""

    def save(self, section, client=None, token=None, files=None, **fields):
        """Submit one section of the settings form; returns the settings page that follows."""

        form = {"_csrf": token or self.token, "section": section, **fields}
        for name, (content, filename) in (files or {}).items():
            form[name] = (io.BytesIO(data(content)), filename)
        response = (client or self.client).post(f"/studies/{self.study_id}/settings", data=form,
                                                content_type="multipart/form-data", follow_redirects=True)
        return response

    def changes(self):
        with self.db.session() as session:
            return session.scalars(select(StudyChange).where(StudyChange.study_id == self.study_id)
                                   .order_by(StudyChange.id)).all()

    def test_p9_select_options_fit_a_phone_and_their_explanation_is_in_the_hint(self):
        """FIX_PLAN_3 P9: the closed select shows the whole option text at 320 px (about 28 characters)."""

        settings = self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
        batch = self.client.get(f"/studies/{self.study_id}/batches/new").get_data(as_text=True)
        expected_values = {"genome_scope": ["", "whole_genome", "partial_region", "segmented"],
                           "qc_source": ["", "imported", "computed"], "mode": ["delta", "snapshot"],
                           "scientific_mode": ["add", "correct", "replace"]}
        for name, values in expected_values.items():
            page = settings if name in ("genome_scope", "qc_source") else batch
            found = re.search(rf'<select name="{name}">(.*?)</select>\s*<span class="help">(.*?)</span>', page, re.S)
            self.assertIsNotNone(found, name)
            options = re.findall(r'<option value="([^"]*)"[^>]*>([^<]*)</option>', found.group(1))
            self.assertEqual([value for value, _ in options], values)  # stored values never change
            for _, label in options:
                self.assertLessEqual(len(html.unescape(label.strip())), 28, (name, label))
        hints = text_of(settings + batch)
        self.assert_shown(hints, "Partial region: for example one gene or amplicon.",
                          "Segmented: the segments are separate sequence records.",
                          "Imported: reported by the laboratory with the register.",
                          "Update: only new or changed records. Full snapshot: every record the source holds now.",
                          "New data: records the study does not hold yet.")
        # FIX_PLAN_4 Q5: the hint of the computed option does not repeat its label.
        self.assert_shown(hints, "Study's own QC pipeline: computed by this study's pipeline, not reported by a "
                                 "laboratory.")
        self.assert_not_shown(hints, "computed by the study's own pipeline")

    def test_only_an_owner_opens_or_changes_the_settings(self):
        url = f"/studies/{self.study_id}/settings"
        for name, expected in [("viewer", 403), ("uploader", 403), ("outsider", 404)]:
            client, token = self.login(name)
            self.assertEqual(client.get(url).status_code, expected, name)
            self.assertEqual(self.save("context", client, token, pathogen="Changed").status_code, expected, name)
            self.assertEqual(client.post(f"/studies/{self.study_id}/synthetic", data={"_csrf": token}).status_code,
                             expected, name)
        anonymous = web.app.test_client()
        self.assertEqual(anonymous.get(url).status_code, 302)  # to the sign-in page
        # A form without the token is refused, also for the owner.
        self.assertEqual(self.client.post(url, data={"section": "context", "pathogen": "No token"}).status_code, 400)
        self.assertEqual(self.changes(), [])
        with self.db.session() as session:
            study = session.get(Study, self.study_id)
            self.assertIsNone(study.context)
            self.assertFalse(study.synthetic)
        # Only the owner is offered the way to the settings.
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        self.assertIn(f'href="{url}">Study settings</a>', self.study_page())
        viewer, _ = self.login("viewer")
        self.assertNotIn(url, self.study_page(client=viewer))
        page = text_of(self.client.get(url).get_data(as_text=True))
        self.assert_shown(page, "Only owners of the study see this page.",
                          "No setting of this study has been changed yet.")
        for name in ["NEXTSTRAIN_DATASET_URL", "STUDY_RETENTION_DAYS", "STUDY_DATABASE_URL"]:
            self.assert_not_shown(page, name)

    def test_the_declared_context_is_shown_and_exported_and_earlier_reports_keep_theirs(self):
        page = self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        self.assert_shown(text_of(page), "Usable representative genomes 5", "Specimens received 11")
        first = self.reports()[0].id
        frozen_before = self.report_file(first, "surveillance_overview.csv")
        report_before = text_of(self.client.get(f"/studies/{self.study_id}/reports/{first}").get_data(as_text=True))
        self.assert_shown(report_before, "Declared context not specified", "Usable representative genomes 5")

        saved = text_of(self.save("context", **CONTEXT).get_data(as_text=True))
        self.assert_shown(saved, "The declared context was saved.", "pathogen: not specified → Synthetic test virus",
                          "genome scope: not specified → partial_region",
                          "receipt by contract: not specified → yes")
        self.assertIn('name="pathogen" maxlength="200" value="Synthetic test virus"',
                      self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True))
        declared = ("pathogen: Synthetic test virus; genome scope: partial region; region: VP1; QC policy: "
                    "TESTLAB-QC-r3; QC outcomes: imported; typing scheme: TESTLAB-SCHEME; typing version: r2; typing "
                    "source: reference laboratory; every specimen of the sources was received (source contract)")
        page = self.study_page()
        shown = text_of(page)
        self.assert_shown(shown, "Specimens received (per source contract) 11",
                          "Usable representative sequences (partial region: VP1) 5",
                          "Sequence recovery (partial region) 71.4%", "Declared context " + declared,
                          "typing source: reference laboratory", "not whole-genome recovery",
                          # the retained report of this revision predates the change, so the buttons build now
                          "The export buttons give the whole revision 1, built now with the current study settings")
        table = self.overview_csv(page)
        self.assertEqual(provenance(table)["Declared context"], declared)
        self.assertEqual(summary_values(table)["Usable representative sequences (partial region: VP1)"], "5")
        text = self.pdf_text(self.overview_link(page, "Overview (PDF)"))
        self.assert_shown(text, "Declared context: " + declared, "Sequence recovery (partial region): 71.4%")
        # The report frozen before the change keeps its text, on its page and in its files.
        self.assertEqual(self.report_file(first, "surveillance_overview.csv"), frozen_before)
        report_after = text_of(self.client.get(f"/studies/{self.study_id}/reports/{first}").get_data(as_text=True))
        self.assert_shown(report_after, "Declared context not specified", "Usable representative genomes 5")
        self.assert_not_shown(report_after, "partial region")
        # The next revision's retained report carries the context of its time.
        update = "\n".join(["Specimen_ID,Sample_Kind,Sequenced", "KX-0200,individual,no", ""])
        page = self.send("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))
        self.assertIn(f"/studies/{self.study_id}/files/", self.overview_link(page, "Overview (CSV)"))
        self.assertEqual(provenance(self.overview_csv(page))["Declared context"], declared)
        self.assertEqual(self.reports()[-1].overview["context"]["genome_scope"], "partial_region")
        # Saving the same values again records nothing; clearing a value returns it to "not specified".
        self.assert_shown(text_of(self.save("context", **CONTEXT).get_data(as_text=True)), "Nothing changed.")
        cleared = text_of(self.save("context", **{**CONTEXT, "region": ""}).get_data(as_text=True))
        self.assert_shown(cleared, "region: VP1 → not specified")
        self.assertEqual([change.kind for change in self.changes()], ["context", "context"])
        self.assertEqual(self.changes()[0].user_id, self.owner_id)

    def test_the_declared_typing_scheme_places_genomes_that_state_none(self):
        # One accepted genome states no typing scheme at all.
        register = edited(COHORT, {"KX-0105": {"Typing_Scheme": "", "Typing_Version": ""}})
        page = self.send("accessions-feb", "2027-03-01", (register, "lab_accessions_feb.csv"))
        # FIX_PLAN_2 E1: without a declaration it joins no denominator, also with one typing context only.
        first = text_of(page)
        self.assert_shown(first, "Group Kappa 3 / 4 (75.0%)", "Cluster 72 1 / 4 (25.0%)",
                          "Typed under any scheme: 4 of all 5 accepted genomes; 1 states no scheme.",
                          "declare the study's typing scheme in a saved study")
        self.assert_not_shown(first, "Unassigned 1 / 5", "assumes 1 genome")
        # Declared for the study: the genome belongs to that scheme's denominator, and nothing is assumed.
        self.save("context", typing_scheme="TESTLAB-SCHEME", typing_version="r2")
        shown = text_of(self.study_page())
        self.assert_shown(shown, "Unassigned 1 / 5 (20.0%)", "typing scheme: TESTLAB-SCHEME; typing version: r2")
        self.assert_not_shown(shown, "assumes 1 genome")
        # A declaration that fits no scheme in the data places it nowhere: it is outside the denominator.
        self.save("context", typing_scheme="ANOTHER-SCHEME", typing_version="v9")
        shown = text_of(self.study_page())
        self.assert_shown(shown, "Group Kappa 3 / 4 (75.0%)", "Cluster 72 1 / 4 (25.0%)")
        self.assert_not_shown(shown, "Unassigned 1 / 5")

    def test_the_nextstrain_connection_is_validated_shown_and_counted_against_usable_genomes(self):
        page = self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        shown = text_of(page)
        self.assert_shown(shown, "Nextstrain link: not configured.", "Connect a dataset in the study settings")
        viewer, _ = self.login("viewer")
        self.assert_not_shown(text_of(self.study_page(client=viewer)), "Connect a dataset in the study settings")
        for fields, problem in [
                ({"url": "http://nextstrain.example.org/groups/testlab/harbor"}, "must be a complete https:// address"),
                ({"url": "https://nextstrain.example.org/"}, "is a homepage, not a dataset"),
                ({"url": "", "build_label": "2027-03 weekly build"}, "Give the dataset address"),
                ({**BUILD, "build_date": "March 2nd"}, "The build date must be a calendar date")]:
            self.assert_shown(text_of(self.save("nextstrain", **fields).get_data(as_text=True)), "Not saved.", problem)
        self.assertEqual(self.changes(), [])
        saved = text_of(self.save("nextstrain", included_ids=BUILD_LIST, **BUILD).get_data(as_text=True))
        self.assert_shown(saved, "The Nextstrain connection was saved. It is a link: no data are sent to or fetched "
                                 "from the build.", "The stored list holds 4 genome ID(s)",
                          f"url: not specified → {DATASET}", "included count: not specified → 4")
        page = self.study_page()
        shown = text_of(page)
        self.assertIn(f'<a href="{DATASET}" target="_blank" rel="noopener noreferrer">', page)
        statement = ("Nextstrain build “2027-03 weekly build”: 3 of the 5 usable representative genome(s) in this "
                     "scope are in its list of 4 included genome(s), as supplied on")
        self.assert_shown(shown, "build “2027-03 weekly build”, dated 2027-03-02, made from revision 1 of this "
                                 "study.", statement,
                          "A build may be a filtered subset; it is not the laboratory denominator.",
                          "Change it in the study settings")
        self.assert_not_shown(shown, "synchronized", "live feed with")
        table = self.overview_csv(page)
        row = table[table["Record_Type"].eq("nextstrain")].iloc[0]
        self.assertEqual((row["Value"], row["Numerator"], row["Denominator"]), (DATASET, "3", "5"))
        text = self.pdf_text(self.overview_link(page, "Overview (PDF)"))
        self.assert_shown(text, "Nextstrain: " + DATASET, statement)
        # The count follows the scope that is shown: two usable genomes at this site, one of them in the build.
        filtered = text_of(self.study_page("?site=Riverside+Annex"))
        self.assert_shown(filtered, "1 of the 2 usable representative genome(s) in this scope are in its list of 4")
        # An uploaded one-column file replaces the list; the list can be removed while the link stays.
        self.save("nextstrain", files={"included_file": ("ISO-KX0105\nISO-ELSEWHERE\n", "build_genomes.txt")}, **BUILD)
        self.assert_shown(text_of(self.study_page()), "1 of the 5 usable representative genome(s) in this scope are in "
                                                      "its list of 2 included genome(s)")
        self.save("nextstrain", remove_list="on", **BUILD)
        shown = text_of(self.study_page())
        self.assert_shown(shown, "build “2027-03 weekly build”, dated 2027-03-02")
        self.assert_not_shown(shown, "usable representative genome(s) in this scope are in its list")
        # The history keeps what changed, without copying the list of IDs.
        changes = self.changes()
        self.assertEqual([change.kind for change in changes], ["nextstrain"] * 3)
        self.assertNotIn("included_ids", changes[0].after)
        self.assertEqual(changes[0].after["included_count"], 4)
        self.assertEqual(len(changes[0].after["included_list_checksum"]), 16)
        # A report made while the connection existed keeps it after the connection is removed.
        update = "\n".join(["Specimen_ID,Sample_Kind,Sequenced", "KX-0200,individual,no", ""])
        self.send("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))
        kept = self.reports()[-1].id
        removed = text_of(self.save("nextstrain", url="").get_data(as_text=True))
        self.assert_shown(removed, "The Nextstrain connection was removed.")
        self.assert_shown(text_of(self.study_page()), "Nextstrain link: not configured.")
        report = self.client.get(f"/studies/{self.study_id}/reports/{kept}").get_data(as_text=True)
        self.assertIn(f'href="{DATASET}"', report)
        self.assertEqual(self.reports()[-1].overview["nextstrain"]["build_label"], "2027-03 weekly build")

    def test_the_files_of_a_detailed_analysis_carry_the_studys_own_connection(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        self.save("nextstrain", included_ids=BUILD_LIST, **BUILD)
        with patch.dict(os.environ, {"NEXTSTRAIN_DATASET_URL": "https://nextstrain.example.org/server/wide"}):
            page = self.analyze()  # the server-wide link is for one-off pages, never for a study
            download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
            summary = json.loads(self.client.get(f"/results/{download_id}/analysis_summary.json").data)
            text = self.pdf_text(f"/results/{download_id}/analysis_report.pdf")
            shown = text_of(self.study_page())
        link = summary["surveillance"]["nextstrain"]
        self.assertEqual((link["url"], link["matched"], link["usable"]), (DATASET, 3, 5))
        self.assert_shown(text, "Nextstrain: " + DATASET)
        self.assert_not_shown(text, "server/wide")
        self.assert_not_shown(shown, "server/wide")

    def test_retention_is_a_recorded_policy_and_the_simulated_label_only_switches_on(self):
        for value in ["0", "ten", "99999999"]:
            refused = text_of(self.save("retention", retention_days=value).get_data(as_text=True))
            self.assert_shown(refused, "Not saved. The retention period is a whole number of days")
        saved = text_of(self.save("retention", retention_days="730").get_data(as_text=True))
        self.assert_shown(saved, "The retention period was recorded. Nothing is deleted automatically when it passes.",
                          "Retention period recorded for this study: 730 days.",
                          "retention days: not specified → 730")
        history = text_of(self.client.get(f"/studies/{self.study_id}/history").get_data(as_text=True))
        self.assert_shown(history, "730 days", "Nothing is deleted automatically")
        self.assert_shown(text_of(self.save("retention", retention_days="").get_data(as_text=True)),
                          "No retention period is recorded for this study.", "retention days: 730 → not specified")
        # The simulated-records label: one control, on only.
        settings = self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
        self.assertIn("Label as simulated records (cannot be undone)", settings)
        for _ in range(2):
            self.client.post(f"/studies/{self.study_id}/synthetic", data={"_csrf": self.token})
        settings = text_of(self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True))
        self.assert_shown(settings, "This study is labeled as holding simulated (synthetic) records.",
                          "The label cannot be removed", "synthetic: no → yes")
        self.assert_not_shown(settings, "Label as simulated records (cannot be undone)")
        self.assertEqual([change.kind for change in self.changes()], ["retention", "retention", "synthetic"])
        page = self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        self.assert_shown(text_of(page), "Simulated records")
        self.assertEqual(provenance(self.overview_csv(page))["Data source"],  # FIX_PLAN_2 E7: named once
                         "Simulated study records (not real surveillance data)")
        # An archived study is read-only: its settings no longer change.
        self.client.post(f"/studies/{self.study_id}/archive", data={"_csrf": self.token})
        archived = text_of(self.save("context", pathogen="Too late").get_data(as_text=True))
        self.assert_shown(archived, "The study is archived (read-only); its settings can no longer be changed.")
        with self.db.session() as session:
            self.assertIsNone(session.get(Study, self.study_id).context)


# The second cohort as a laboratory exports it: its own headers, two of them documented aliases, one extra column.
LAB_HEADERS = {"Specimen_ID": "Lab No", "Sample_Kind": "Material kind", "Representative_Sequence_ID": "Genome file ID",
               "Collection_Date": "Date Collected", "Location_Name": "Site", "Genome_QC_Status": "QC verdict"}
CHOICES = {"map_Specimen_ID": "Lab No", "map_Sample_Kind": "Material kind",
           "map_Representative_Sequence_ID": "Genome file ID", "map_Genome_QC_Status": "QC verdict"}


def lab_export(text=COHORT, **changes):
    table = table_of(text).rename(columns=LAB_HEADERS)
    table["Freezer box"] = "B7"
    for column, value in changes.items():
        table[column] = value
    return to_csv(table)


class MappingTest(WebCase):
    """Deliverable 3: a register with the laboratory's own headers is mapped in the preview, not guessed."""

    def mapping_form(self, page):
        """{select name: selected value} of the preview's column-mapping form, as pressing Apply would send it."""

        state = {}
        for name, body in re.findall(r'<select name="(map_[A-Za-z_]+)"[^>]*>(.*?)</select>', page, re.S):
            chosen = re.search(r'<option value="([^"]*)" selected', body)
            state[name] = html.unescape(chosen.group(1)) if chosen else ""
        return state

    def apply_mapping(self, page, batch_id, **choices):
        response = self.client.post(f"/studies/{self.study_id}/batches/{batch_id}/mapping",
                                    data={"_csrf": self.token, **self.mapping_form(page), **choices})
        self.assertEqual(response.status_code, 302)
        new_id = int(response.headers["Location"].rsplit("/", 1)[1])
        return self.client.get(response.headers["Location"]).get_data(as_text=True), new_id

    def batch_row(self, batch_id):
        with self.db.session() as session:
            return session.get(ImportBatch, batch_id)

    def test_laboratory_headers_go_through_preview_apply_commit_and_the_next_batch(self):
        preview, first = self.stage("lims-week-9", "2027-03-01", (lab_export(), "lims_export_2027w09.csv"))
        shown = text_of(preview)
        # The declared register is read as one; what cannot be matched by name or alias is asked, not guessed.
        self.assert_shown(shown, "Choose the column for Specimen_ID.", "Choose the column for Sample_Kind.",
                          "Collection_Date Date Collected header 'Date Collected' is a documented alias",
                          "Location_Name Site header 'Site' is a documented alias",
                          "Columns of the file that no field reads: Lab No, Material kind, Genome file ID, QC verdict, "
                          "Freezer box")
        self.assert_not_shown(shown, "not recognized as a supported input", "Commit this batch")
        self.assertEqual(self.batch_row(first).status, "rejected")
        form = self.mapping_form(preview)
        self.assertEqual(form["map_Collection_Date"], "Date Collected")
        self.assertEqual(form["map_Specimen_ID"], "(not used)")
        self.assertIn('<option value="Lab No">Lab No</option>', preview)
        # Apply mapping stages the stored file again: no second upload.
        uploads = self.count(Artifact)
        preview, second = self.apply_mapping(preview, first, **CHOICES)
        shown = text_of(preview)
        self.assert_shown(shown, "11 new specimens", "Specimen_ID (required) Lab No chosen for this batch",
                          "Sample_Kind (required) Material kind chosen for this batch",
                          "Columns of the file that no field reads: Freezer box", "Commit this batch")
        self.assertEqual(self.count(Artifact), uploads + 1)  # the new batch's own record of the same stored bytes
        self.assertEqual(self.batch_row(first).status, "rejected")  # the first attempt stays in the history
        stored = self.batch_row(second).summary["mapping"]
        self.assertEqual(stored["choices"]["Specimen_ID"], "Lab No")
        self.assertEqual(stored["origin"], "choice")
        page = self.commit(second)
        self.assert_shown(text_of(page), "Specimens received 11", "Specimens sequenced 7",
                          "Usable representative genomes 5", "Genome recovery 71.4%", "Group Kappa 3 / 5 (60.0%)")
        with self.db.session() as session:
            saved = session.scalars(select(SourceMapping)).one()
            self.assertEqual((saved.source_namespace, saved.mapping["Specimen_ID"], saved.mapping["Collection_Date"]),
                             (SOURCE, "Lab No", "Date Collected"))
            self.assertIn("Freezer box", saved.original_headers)
            leading_zeros = session.scalars(select(Specimen).where(Specimen.external_id == "000417")).one()
            self.assertEqual(leading_zeros.representative_sequence_id, "ISO-000417")
        # The next batch of this source: the confirmed mapping is proposed, and shown as a proposal.
        update = lab_export(edited(COHORT, {"KX-0108": {"Sequenced": "yes", "Genome_QC_Status": "fail",
                                                         "Genome_QC_Rule": "TESTLAB-QC-r3"}}),
                            Snapshot_Date="2027-03-08")
        preview, third = self.stage("lims-week-10", "2027-03-08", (update, "lims_export_2027w10.csv"))
        shown = text_of(preview)
        self.assert_shown(shown, "1 changed specimens", "Commit this batch",
                          "Specimen_ID (required) Lab No proposed from the mapping last confirmed for this source "
                          "system",
                          "The register columns were read with the mapping last confirmed for HARBOR-LIMS")
        self.assertEqual(self.batch_row(third).summary["mapping"]["origin"], "proposal")
        self.assert_shown(text_of(self.commit(third)), "Specimens sequenced 8", "Genome recovery 62.5%")
        # Another source system gets no proposal from this one.
        preview, other = self.stage("river-week-10", "2027-03-08", (lab_export(Snapshot_Date="2027-03-08"),
                                                                    "river_export.csv"), source="RIVER-LIMS")
        self.assert_shown(text_of(preview), "Choose the column for Specimen_ID.")
        self.assertEqual(self.batch_row(other).status, "rejected")

    def test_a_batch_is_committed_with_the_mapping_it_was_previewed_with(self):
        # Two exports of one source, staged one after the other with different columns chosen for the site.
        ward = lab_export(register_of(COHORT, ["KX-0102"]), Ward="Ward 4")
        preview, first = self.stage("week-9-a", "2027-03-01", (ward, "export_a.csv"))
        preview, first = self.apply_mapping(preview, first, **CHOICES)                      # the site from "Site"
        other = lab_export(register_of(COHORT, ["KX-0103"]), Ward="Ward 9")
        preview, second = self.stage("week-9-b", "2027-03-01", (other, "export_b.csv"))
        preview, second = self.apply_mapping(preview, second, map_Location_Name="Ward", **CHOICES)  # from "Ward"
        self.assert_shown(text_of(preview), "Location_Name Ward chosen for this batch")
        self.commit(second)
        self.commit(first)  # committed after the source's saved mapping changed: it still reads its own columns
        with self.db.session() as session:
            sites = dict(session.execute(select(Specimen.external_id, Specimen.location_name)).all())
        self.assertEqual(sites, {"KX-0102": "Harbor Clinic North", "KX-0103": "Ward 9"})

    def test_an_apply_with_every_field_blank_keeps_the_earlier_choices(self):
        preview, first = self.stage("lims-week-9", "2027-03-01", (lab_export(), "lims_export_2027w09.csv"))
        preview, second = self.apply_mapping(preview, first, **CHOICES)
        response = self.client.post(f"/studies/{self.study_id}/batches/{second}/mapping", data={"_csrf": self.token})
        self.assertEqual(response.status_code, 302)
        third = int(response.headers["Location"].rsplit("/", 1)[1])
        stored = self.batch_row(third).summary["mapping"]
        self.assertEqual((stored["choices"]["Specimen_ID"], stored["origin"]), ("Lab No", "choice"))
        self.assertIn("Commit this batch", self.client.get(response.headers["Location"]).get_data(as_text=True))

    def test_one_column_cannot_supply_two_fields_and_only_uploaders_apply_a_mapping(self):
        preview, first = self.stage("lims-week-9", "2027-03-01", (lab_export(), "lims_export_2027w09.csv"))
        preview, second = self.apply_mapping(preview, first, **{**CHOICES, "map_Sample_Kind": "Lab No"})
        self.assert_shown(text_of(preview), "Column 'Lab No' is chosen for both Specimen_ID and Sample_Kind; one "
                                            "column can supply only one field.")
        self.assert_not_shown(text_of(preview), "Commit this batch")
        url = f"/studies/{self.study_id}/batches/{second}/mapping"
        self.assertEqual(self.client.post(url, data=CHOICES).status_code, 400)  # no CSRF token
        viewer, token = self.login("viewer")
        self.assertEqual(viewer.post(url, data={"_csrf": token, **CHOICES}).status_code, 403)
        outsider, token = self.login("outsider")
        self.assertEqual(outsider.post(url, data={"_csrf": token, **CHOICES}).status_code, 404)
        uploader, token = self.login("uploader")
        response = uploader.post(url, data={"_csrf": token, **CHOICES})
        self.assertEqual(response.status_code, 302)
        self.assertIn("Commit this batch", uploader.get(response.headers["Location"]).get_data(as_text=True))

    def test_the_command_line_takes_the_mapping_and_says_which_columns_it_read(self):
        def main(*arguments):
            output = io.StringIO()
            with redirect_stdout(output):
                code = manage_studies.main(["--database-url", self.url, "--artifact-dir",
                                            str(self.folder / "artifacts"), *arguments])
            return code, output.getvalue()

        export = self.folder / "lims_export_2027w09.csv"
        export.write_text(lab_export(), encoding="utf-8")
        base = ["import-batch", str(self.study_id), "--user", "owner", "--source", SOURCE, "--snapshot", "2027-03-01",
                "--role", f"register={export}"]
        code, output = main(*base, "--key", "cli-1")
        self.assertEqual(code, 1)
        self.assertIn("Choose the column for Specimen_ID; Choose the column for Sample_Kind.", output)  # plan 5, B4
        maps = [option for field, header in CHOICES.items() for option in ("--map", f"{field[4:]}={header}")]
        code, output = main(*base, "--key", "cli-1", *maps[:-2], "--map", "Genome_QC_Status=QC result")
        self.assertEqual(code, 1)
        self.assertIn("reads Genome_QC_Status from “QC result”, but the register has no column with that name",
                      output)
        with self.assertRaises(SystemExit):
            main(*base, "--key", "cli-1", "--map", "Lab_Number=Lab No")  # not a register field
        code, output = main(*base, "--key", "cli-1", *maps)
        self.assertEqual(code, 0, output)
        self.assertIn("committed", output)
        self.assertIn("Register columns were read with the mapping given for this batch: Specimen_ID from “Lab No”",
                      output)
        self.db = study_views.database()
        self.assertEqual(self.numbers()[:4], (11, 7, 5, "71.4%"))
        # The next import of this source needs no --map: the confirmed mapping is proposed, and the command says so.
        export.write_text(lab_export(edited(COHORT, {"KX-0109": {"Sequenced": "yes"}}), Snapshot_Date="2027-03-08"),
                          encoding="utf-8")
        code, output = main(*[item.replace("2027-03-01", "2027-03-08") for item in base], "--key", "cli-2")
        self.assertEqual(code, 0, output)
        self.assertIn("Register columns were read with the mapping last confirmed for this source system", output)
        self.assertEqual(self.numbers()[:2], (11, 8))

    def test_d6_the_provenance_names_the_register_columns_per_source_system(self):
        # Review batch 2, row D6: a revision imported through a register mapping says so in its provenance.
        preview, first = self.stage("lims-week-9", "2027-03-01", (lab_export(), "lims_export_2027w09.csv"))
        preview, second = self.apply_mapping(preview, first, **CHOICES)
        self.commit(second)
        # A second source system with the standard headers adds no line.
        written = []
        real = report_exports.Page.write

        def capture(pdf, text, *args, **options):
            written.append(str(text))
            return real(pdf, text, *args, **options)

        with patch.object(report_exports.Page, "write", capture):  # the frozen PDF is built at the commit
            page = self.send("river-1", "2027-03-01", "Specimen_ID,Sample_Kind\nRV-1,individual\n",
                             source="RIVER-LIMS")
        expected = ("HARBOR-LIMS: Specimen_ID from 'Lab No'; Sample_Kind from 'Material kind'; "
                    "Representative_Sequence_ID from 'Genome file ID'; Collection_Date from 'Date Collected'; "
                    "Location_Name from 'Site'; Genome_QC_Status from 'QC verdict'")
        table = self.overview_csv(page)
        rows = table[table["Record_Type"].eq("provenance") & table["Metric"].eq("Register columns")]
        self.assertEqual(list(rows["Value"]), [expected])
        self.assert_shown(text_of(page), "Register columns " + expected)
        self.assertIn("Register columns: HARBOR-LIMS: Specimen_ID from 'Lab No'; Sample_Kind from 'Material kind'",
                      " ".join(written))
        report = text_of(self.client.get(f"/studies/{self.study_id}/reports/{self.reports()[-1].id}")
                         .get_data(as_text=True))
        self.assert_shown(report, "Register columns " + expected)
        self.assert_not_shown(text_of(page), "RIVER-LIMS: Specimen_ID")


class RegisterOnlyTest(WebCase):
    """Deliverable 6: a study with a specimen register and no scientific files is a normal state."""

    def test_an_early_register_gives_an_overview_and_names_the_files_that_enable_the_analysis(self):
        early = "\n".join(["Specimen_ID,Sample_Kind", "RX-001,individual", "RX-002,individual", "RX-003,pooled", ""])
        page = self.send("intake-1", "2027-04-02", (early, "intake_list.csv"))
        shown = text_of(page)
        self.assert_shown(shown, "Cumulative through revision 1 (3 specimen(s))", "Specimens registered 2",
                          "Pooled specimens are counted separately: 1 registered",
                          "The overview covers the specimen register alone: the specimens registered, received and "
                          "sequenced, and the QC outcomes and genotypes as the laboratory reported them.",
                          "To enable the detailed analysis, import individual sequences (FASTA, optionally with "
                          "their metadata) or a pooled variant table",
                          "Overview includes revision 1; no detailed analysis has completed yet.")
        self.assert_not_shown(shown, "Run detailed analysis", "failed", "pooled variant files give no Specimen_ID")
        self.assertNotIn('role="alert"', page)
        # Asking for the analysis anyway starts nothing and records no failure.
        response = self.client.post(f"/studies/{self.study_id}/analysis", data={"_csrf": self.token},
                                    follow_redirects=True)
        after = text_of(response.get_data(as_text=True))
        self.assert_shown(after, "nothing for the detailed analysis to read")
        self.assert_not_shown(after, "The detailed analysis failed", "The latest detailed analysis")
        self.assertEqual(self.count(study_views.AnalysisRun), 0)
        history = text_of(self.client.get(f"/studies/{self.study_id}/history").get_data(as_text=True))
        self.assert_shown(history, "No detailed analysis has been run.")

    def test_p6_the_next_input_sentence_is_its_own_constant_and_survives_a_reworded_first_sentence(self):
        from studies import assembly
        self.assertEqual(assembly.NO_INPUTS, assembly.NO_INPUTS_STATEMENT + " " + assembly.NO_INPUTS_NEXT_STEP)
        early = "\n".join(["Specimen_ID,Sample_Kind", "RX-001,individual", ""])
        self.send("intake-1", "2027-04-02", (early, "intake_list.csv"))
        # A reworded statement (no "To enable" in it any more) must not break the study page.
        with patch.object(study_views, "NO_INPUTS", "Reworded: nothing to analyze yet."):
            response = self.client.get(f"/studies/{self.study_id}")
        self.assertEqual(response.status_code, 200)
        self.assert_shown(text_of(response.get_data(as_text=True)), study_views.REGISTER_ONLY + " "
                          + assembly.NO_INPUTS_NEXT_STEP)

    def test_v_a1_the_upload_page_and_the_register_alone_message_lead_to_saved_studies(self):
        anonymous = web.app.test_client()
        upload_page = anonymous.get("/").get_data(as_text=True)
        self.assertIn('only a saved study keeps its records. <a href="/studies/">Open saved studies</a>.', upload_page)
        review = anonymous.post("/review", data={"intended_mode": "auto", "files": [
            (io.BytesIO(data(COHORT)), "lab_accessions_feb.csv")]}, content_type="multipart/form-data")
        review = review.get_data(as_text=True)
        # Rule V-A1 (2026-12-07): the register alone is ready (the overview only); the refusal became this note, and
        # the pointer to saved studies moved under the ready text.
        self.assert_shown(text_of(review), "Ready to analyze",
                          "lab_accessions_feb.csv (surveillance sample register): This register alone gives the "
                          "Surveillance overview only (specimen cards and charts).",
                          "To keep these specimen records between visits, use a saved study: Open saved studies")
        self.assert_not_shown(text_of(review), "cannot be analyzed")
        self.assertIn('<a href="/studies/">Open saved studies</a>', review)
        # The link leads a signed-in user to the list where a study is created (and anyone else to the sign-in).
        self.assertEqual(anonymous.get("/studies/").status_code, 302)
        studies = text_of(self.client.get("/studies/").get_data(as_text=True))
        self.assert_shown(studies, "Create a study", "Contract study")
        with patch("study_views.enabled", return_value=(False, "switched off for this test")):
            self.assertNotIn('href="/studies/"', anonymous.get("/").get_data(as_text=True))
            # FIX_PLAN_2 E9: a server without saved studies never points to them (rule V-A1: the same note).
            off = text_of(anonymous.post("/review", data={"intended_mode": "auto", "files": [
                (io.BytesIO(data(COHORT)), "lab_accessions_feb.csv")]}, content_type="multipart/form-data")
                .get_data(as_text=True))
            self.assert_shown(off, "Ready to analyze", "This register alone gives the Surveillance overview only")
            self.assert_not_shown(off, "saved study", "Open saved studies", "cannot be analyzed")


class FilterTest(WebCase):
    """Deliverable 2: one selection for the cards, the text, the charts and the on-demand exports."""

    def setUp(self):
        super().setUp()
        # The contract's Batch A (Site A and Site B) from one source, and part of the second cohort from another.
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        harbor = register_of(COHORT, ["000417", "KX-0102", "KX-0106"])
        self.page = self.send("harbor-1", "2027-03-01", (harbor, "harbor_accessions.csv"), source="HARBOR-LIMS")

    def view(self, query):
        """(page text, summary values of the page's CSV export, the CSV table) of the study page with a selection."""

        page = self.study_page(query)
        table = self.overview_csv(page, "Filtered view (CSV)")
        return text_of(page), summary_values(table), table, page

    def test_the_unfiltered_page_offers_the_filters_and_the_retained_report(self):
        shown = text_of(self.page)
        self.assert_shown(shown, "Specimens received 11", "Reporting scope: whole revision 2 (no filter).",
                          "The export buttons give the retained report of the whole revision 2.")
        for field in ['name="from"', 'name="to"', 'name="site"', 'name="source"', 'name="typing"']:
            self.assertIn(field, self.page)
        for option in ["Site A", "Site B", "Harbor Clinic North", "Riverside Annex", "DEMO-LIMS", "HARBOR-LIMS",
                       "DEMO-TYPING (DEMO-v1)", "TESTLAB-SCHEME (r2)"]:
            self.assertIn(f">{option}</option>", self.page)
        # Two typing schemes are never combined: no headline composition until one is chosen.
        self.assert_shown(shown, "Genotype composition: not available", "not combined")
        self.assertIn(f"/studies/{self.study_id}/files/", self.overview_link(self.page, "Overview (CSV)"))

    def test_numbers_9_the_snapshot_stated_is_that_of_the_sources_in_view(self):
        shown, _, table, _ = self.view("?source=DEMO-LIMS")
        self.assert_shown(shown, "Of 8 individual specimens received (snapshot 2026-12-02)")
        self.assert_not_shown(shown, "snapshot 2027-03-01")
        self.assertEqual(set(table["Snapshot_Date"].astype(str)), {"2026-12-02"})
        shown, _, table, _ = self.view("?site=Harbor+Clinic+North")  # only HARBOR-LIMS specimens are at this site
        self.assertEqual(set(table["Snapshot_Date"].astype(str)), {"2027-03-01"})
        # The whole revision has two sources: each is named with its own snapshot, never one date for all.
        whole = text_of(self.study_page())
        self.assert_shown(whole, "Of 11 individual specimens received (snapshot per source: DEMO-LIMS 2026-12-02, "
                                 "HARBOR-LIMS 2027-03-01)")
        table = self.overview_csv(self.page)
        self.assertEqual(set(table["Snapshot_Date"].astype(str)),
                         {"per source: DEMO-LIMS 2026-12-02, HARBOR-LIMS 2027-03-01"})

    def test_each_filter_selects_the_same_scope_for_the_page_and_its_exports(self):
        shown, values, table, page = self.view("?site=Site+A")
        self.assert_shown(shown, "Filtered view: site Site A.", "Specimens received 4", "Specimens sequenced 3",
                          "Usable representative genomes 3", "Genome recovery 100.0%",
                          "4 of 11 specimen(s) of the whole revision 2 are in this selection (left out: 7 at another "
                          "site).", "Whole revision 2: 11 individual specimen(s), 11 with a receipt date, 9 sequenced, "
                          "6 with a usable representative genome.",
                          "Cumulative through revision 2 (11 specimen(s))")  # the header stays whole-study
        self.assertEqual(values, {"Specimens received": "4", "Specimens sequenced": "3",
                                  "Usable representative genomes": "3", "Genome recovery": "100.0%"})
        self.assertEqual(composition(table), {"Genotype A": ("2", "3"), "Genotype B": ("1", "3"),
                                              "Unassigned": ("0", "3")})
        excluded = table[table["Record_Type"].eq("exclusion")]
        self.assertEqual(dict(zip(excluded["Metric"], excluded["Value"]))["Left out of the selection: at another site"],
                         "7")
        facts = provenance(table)
        self.assertEqual(facts["Selection"], "Filtered view: site Site A")
        self.assertIn("revision 2, filtered view: 4 of 11 specimen(s); site Site A", facts["Scope"])
        text = self.pdf_text(self.overview_link(page, "Filtered view (PDF)"))
        self.assert_shown(text, "revision 2 overview, filtered view", "Selection: Filtered view: site Site A",
                          "Specimens received: 4", "Genome recovery: 100.0%", "left out: 7 at another site")
        figure = self.client.get(self.overview_link(page, "Filtered view (PNG)"))
        self.assertEqual(figure.data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertIn("revision2_filtered", figure.headers["Content-Disposition"])
        # Dates filter on the collection date, and say so.
        shown, values, table, _ = self.view("?from=2026-11-30&to=2026-12-01")
        self.assert_shown(shown, "Filtered view: specimens collected 2026-11-30 to 2026-12-01.",
                          "Specimens received 5", "Genome recovery 66.7%", "6 collected outside the dates")
        self.assertEqual(values, {"Specimens received": "5", "Specimens sequenced": "3",
                                  "Usable representative genomes": "2", "Genome recovery": "66.7%"})
        self.assertEqual(composition(table), {"Genotype A": ("1", "2"), "Unassigned": ("1", "2")})
        # A source system.
        shown, values, table, _ = self.view("?source=HARBOR-LIMS")
        self.assert_shown(shown, "Filtered view: source HARBOR-LIMS.", "Specimens received 3",
                          "left out: 8 from another source")
        self.assertEqual(values["Usable representative genomes"], "2")
        self.assertEqual(composition(table), {"Group Kappa": ("2", "2"), "Unassigned": ("0", "2")})
        # A typing context is a choice of cohort, not a row filter: all 11 specimens stay in the cards.
        shown, values, table, _ = self.view("?typing=DEMO-TYPING%7CDEMO-v1")
        self.assert_shown(shown, "Specimens received 11", "Genotype A 2 / 4 (50.0%)", "Unassigned 1 / 4 (25.0%)")
        self.assert_not_shown(shown, "Filtered view: ")
        self.assertEqual(composition(table), {"Genotype A": ("2", "4"), "Genotype B": ("1", "4"),
                                              "Unassigned": ("1", "4")})

    def test_page_7_a_chosen_typing_context_is_named_in_the_scope_line_and_the_export_note(self):
        # FIX_PLAN_2 E4: never "(no filter)" beside "Filtered view (CSV)" while a typing context is chosen.
        shown, _, table, _ = self.view("?typing=TESTLAB-SCHEME%7Cr2")
        self.assert_shown(shown, "Reporting scope: whole revision 2; typing context TESTLAB-SCHEME (r2).",
                          "The export buttons give whole revision 2; typing context TESTLAB-SCHEME (r2), built now "
                          "and not kept.")
        self.assert_not_shown(shown, "(no filter)", "The export buttons give this selection")
        self.assertEqual(provenance(table)["Selection"], "Whole revision 2; typing context TESTLAB-SCHEME (r2)")
        both, _, table, _ = self.view("?site=Site+A&typing=DEMO-TYPING%7CDEMO-v1")
        self.assert_shown(both, "Filtered view: site Site A; typing context DEMO-TYPING (DEMO-v1).",
                          "The export buttons give this selection (typing context DEMO-TYPING (DEMO-v1)), built now "
                          "and not kept.")
        self.assertEqual(provenance(table)["Selection"], "Filtered view: site Site A; typing context DEMO-TYPING "
                                                         "(DEMO-v1)")

    def test_a3_typing_contexts_with_bars_and_percent_signs_round_trip_through_the_form_and_links(self):
        rows = [("PIPE-1", "G1", "A|B", "C"), ("PIPE-2", "G1", "A|B", "C"), ("PIPE-3", "G2", "A", "B|C"),
                ("PIPE-4", "G3", "P%7CQ", "v1")]
        table = table_of(CONTRACT_A).drop(columns=["Snapshot_Date"]).iloc[[0] * len(rows)].reset_index(drop=True)
        for index, (specimen, genotype, scheme, version) in enumerate(rows):
            table.loc[index, ["Specimen_ID", "Representative_Sequence_ID", "Genotype", "Typing_Scheme",
                              "Typing_Version"]] = [specimen, specimen + "-SEQ", genotype, scheme, version]
        page = self.send("pipes", "2026-12-03", (to_csv(table), "pipes.csv"), source="DEMO-LIMS")
        for key, name, genotype, count in [("A%7CB|C", "A|B (C)", "G1", 2), ("A|B%7CC", "A (B|C)", "G2", 1),
                                           ("P%257CQ|v1", "P%7CQ (v1)", "G3", 1)]:
            self.assertIn(f'<option value="{html.escape(key)}">', page)  # the form field sends the key as it is
            shown, _, exported, _ = self.view("?typing=" + urllib.parse.quote(key, safe=""))
            self.assert_shown(shown, f"Reporting scope: whole revision 3; typing context {name}.")
            self.assertEqual(provenance(exported)["Selection"], f"Whole revision 3; typing context {name}")
            weekly = exported[exported["Record_Type"].eq("genotype_by_collection_week")]
            counts = {metric: int(value) for metric, value in zip(weekly["Metric"], weekly["Numerator"])
                      if value not in ("", "0")}
            self.assertEqual(counts, {genotype: count})

    def test_page_2_a_selection_without_specimens_offers_no_export_of_it(self):
        # FIX_PLAN_2 E3: one sentence and the next step; the retained report of the whole revision stays offered.
        page = self.study_page("?from=2030-01-01")
        shown = text_of(page)
        self.assert_shown(shown, "No specimens match this selection; widen or clear the filter",
                          "Retained report of the whole revision 2:")
        self.assert_not_shown(shown, "No specimens in this scope", "Filtered view (CSV)", "Copy summary",
                              "The export buttons give this selection")
        # DESIGN simplify T3: the share row below the charts then holds only the export note, without the label
        # "Share this overview" or any export button; the retained report of the whole revision stays linked there.
        share = re.search(r'<div class="sv-share no-print"[^>]*>(.*?)</div>', page, re.S).group(1)
        self.assertNotIn("Share this overview", share)
        self.assertNotIn("button-link", share)
        self.assertNotIn('id="copy-overview"', share)
        self.assertIn('class="help sv-export-note no-print"', share)
        self.assert_shown(text_of(share), "Retained report of the whole revision 2:", "Dates select by collection date.")
        self.assertRegex(share, r'Retained report of the whole revision 2:\s*<a href="[^"]+">')

    def test_a_combination_narrows_step_by_step_and_states_every_exclusion(self):
        shown, values, table, page = self.view("?site=Site+B&from=2026-12-01&source=DEMO-LIMS")
        self.assert_shown(shown, "Filtered view: specimens collected on or after 2026-12-01; site Site B; source "
                                 "DEMO-LIMS.", "Specimens received 3", "Specimens sequenced 2",
                          "Usable representative genomes 1", "Genome recovery 50.0%",
                          "3 of 11 specimen(s) of the whole revision 2 are in this selection (left out: 3 from "
                          "another source; 4 at another site; 1 collected outside the dates).",
                          "The cards, charts, and overview exports describe this selection; the detailed sections "
                          "are not filtered.")
        self.assertEqual(values, {"Specimens received": "3", "Specimens sequenced": "2",
                                  "Usable representative genomes": "1", "Genome recovery": "50.0%"})
        excluded = table[table["Record_Type"].eq("exclusion")]
        counts = dict(zip(excluded["Metric"], excluded["Value"]))
        self.assertEqual((counts["Left out of the selection: from another source"],
                          counts["Left out of the selection: at another site"],
                          counts["Left out of the selection: collected outside the dates"]), ("3", "4", "1"))
        # The form shows what is selected, and Clear returns to the whole revision.
        self.assertIn('name="from" value="2026-12-01"', page)
        self.assertIn('<option value="Site B" selected>', page)
        self.assertIn('<option value="DEMO-LIMS" selected>', page)
        self.assertIn(f'href="/studies/{self.study_id}">Clear</a>', page)
        # The retained report of the whole revision stays one click away, labeled as such.
        self.assert_shown(shown, "Retained report of the whole revision 2:")
        whole = csv_table(self.client.get(re.search(
            r'Retained report of the whole revision 2:\s*<a href="([^"]+)"', page).group(1)).data)
        self.assertEqual(summary_values(whole)["Specimens received"], "11")

    def test_values_that_cannot_be_used_are_ignored_and_said(self):
        page = self.study_page("?from=last+week&to=2026-13-45&site=Nowhere&source=OTHER-LIMS&typing=none")
        shown = text_of(page)
        self.assert_shown(shown, "The start date “last week” is not a calendar date written as YYYY-MM-DD; it was "
                                 "ignored.", "The end date “2026-13-45” is not a calendar date",
                          "“Nowhere” is not a site of this revision; it was ignored.",
                          "“OTHER-LIMS” is not a source system of this revision; it was ignored.",
                          "“none” is not a typing context of this revision; it was ignored.",
                          "Specimens received 11", "Reporting scope: whole revision 2 (no filter).")
        self.assert_not_shown(shown, "Filtered view: ")
        self.assertIn(f"/studies/{self.study_id}/files/", self.overview_link(page, "Overview (CSV)"))
        reversed_range = text_of(self.study_page("?from=2026-12-05&to=2026-12-01&site=Site+A"))
        self.assert_shown(reversed_range, "The start date 2026-12-05 is after the end date 2026-12-01; both were "
                                          "ignored.", "Filtered view: site Site A.", "Specimens received 4")
        script = self.study_page("?site=%3Cscript%3Ealert(1)%3C/script%3E")  # shown as text, never as markup
        self.assertNotIn("<script>alert(1)", script)
        self.assertIn("&lt;script&gt;alert(1)", script)

    def test_a_selection_without_specimens_says_so_and_can_be_cleared(self):
        page = self.study_page("?from=2030-01-01")
        shown = text_of(page)
        self.assert_shown(shown, "Filtered view: specimens collected on or after 2030-01-01.",
                          "No specimens match this selection; widen or clear the filter to see the overview.",
                          "0 of 11 specimen(s) of the whole revision 2 are in this selection (left out: 11 collected "
                          "outside the dates).")
        self.assert_not_shown(shown, "Specimens received 0")
        self.assertIn(">Clear</a>", page)
        # FIX_PLAN_2 E3: the page offers no export of an empty selection; the address still answers if typed.
        self.assertNotIn("Filtered view (PDF)", page)
        text = self.pdf_text(f"/studies/{self.study_id}/overview/surveillance_overview.pdf?from=2030-01-01")
        self.assert_shown(text, "No specimens match this selection")

    def test_filtered_exports_are_member_only_and_never_become_the_retained_report(self):
        before = [(report.id, report.kind) for report in self.reports()]
        files_before = self.count(Artifact)
        url = f"/studies/{self.study_id}/overview/surveillance_overview.csv?site=Site+A"
        self.assertEqual(self.client.get(url).status_code, 200)
        viewer, _ = self.login("viewer")
        self.assertEqual(viewer.get(url).status_code, 200)
        outsider, _ = self.login("outsider")
        self.assertEqual(outsider.get(url).status_code, 404)
        self.assertEqual(outsider.get(f"/studies/{self.study_id}?site=Site+A").status_code, 404)
        self.assertEqual(web.app.test_client().get(url).status_code, 302)  # to the sign-in page
        self.assertEqual(self.client.get(f"/studies/{self.study_id}/overview/analysis_report.pdf").status_code, 404)
        self.assertEqual([(report.id, report.kind) for report in self.reports()], before)
        self.assertEqual(self.count(Artifact), files_before)
        frozen = csv_table(self.report_file(before[-1][0], "surveillance_overview.csv"))
        self.assertEqual(summary_values(frozen)["Specimens received"], "11")
        self.assertEqual(provenance(frozen)["Selection"], "Whole revision 2 (no filter)")


class ResultsPageStateTest(WebCase):
    """FIX_PLAN_2 area F1: what the study page says in states the six layout cases do not cover."""

    def test_f2_a_saved_results_page_that_cannot_be_rebuilt_is_not_called_shown_or_up_to_date(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        self.analyze()
        with self.db.session() as session:  # the saved page is damaged in the file store
            key = session.scalars(select(Artifact.storage_key).where(Artifact.kind == "analysis_snapshot")).one()
        self.store.path(key).write_bytes(b"damaged")
        page = self.study_page()
        shown = text_of(page)
        self.assert_shown(shown, "the saved results page of the detailed analysis of revision 1 could not be rebuilt",
                          "Run detailed analysis for revision 1", "Specimens received 11")
        self.assert_not_shown(shown, "Detailed analysis shown", "up to date",
                              "The detailed analyses appear here after a detailed analysis has run")
        self.assertIn('class="freshness warn" id="study-freshness"', page)
        self.assertEqual(shown.count("could not be rebuilt"), 1)  # said once, in the header
        # A member who may not run the analysis gets no button and is told who can.
        viewer, _ = self.login("viewer")
        seen = text_of(self.study_page(client=viewer))
        self.assert_not_shown(seen, "Run detailed analysis for revision 1", "up to date")
        self.assert_shown(seen, "an uploader or owner of the study can run the detailed analysis again")
        # Running it again rebuilds the page.
        rebuilt = text_of(self.analyze())
        self.assert_shown(rebuilt, "detailed analysis is up to date (revision 1)", "Detailed analysis shown")
        self.assert_not_shown(rebuilt, "could not be rebuilt")

    def test_p2_a_page_that_cannot_be_rebuilt_names_no_analysis_as_used_and_no_revision_as_run_again(self):
        """FIX_PLAN_3 P2: after a failed restore, Data and methods names no analysis run as shown; a newer revision
        that was never analyzed is not run "again"."""

        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        self.analyze()
        update = "Specimen_ID,Sample_Kind,Sequenced,Received_Date\nKX-0200,individual,no,2027-03-04\n"
        self.send("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))
        with self.db.session() as session:
            key = session.scalars(select(Artifact.storage_key).where(Artifact.kind == "analysis_snapshot")).one()
        self.store.path(key).write_bytes(b"damaged")
        page = self.study_page()
        methods = text_of(page[page.index('<section id="data-methods"'):])
        self.assert_not_shown(methods, "detailed sections use", "(covers revision")
        self.assert_shown(methods, "Analysis run No detailed analysis shown on this page")
        def next_step(shown_page):
            return text_of(re.search(r'<p class="statement" id="study-next-step">.*?</p>', shown_page, re.S).group(0))

        step = next_step(page)
        self.assert_shown(step, "running the detailed analysis for revision 2 shows them")
        self.assert_not_shown(step, "again")
        # FIX_PLAN_4 Q1: the uploader reads the owner's sentence; a viewer is told who can run revision 2.
        uploader, _ = self.login("uploader")
        step = next_step(self.study_page(client=uploader))
        self.assert_shown(step, "running the detailed analysis for revision 2 shows them")
        self.assert_not_shown(step, "again")
        viewer, _ = self.login("viewer")
        step = next_step(self.study_page(client=viewer))
        self.assert_shown(step, "The detailed analyses are not shown: an uploader or owner of the study can run the "
                                "detailed analysis of revision 2 to show them.")
        self.assert_not_shown(step, "again", "rebuild")

    def test_f3_a_study_without_register_cards_shows_the_labeled_counts_of_its_analysis(self):
        self.send("isolates-1", "2027-03-01", files=COHORT_FILES)  # scientific files, no specimen register
        page = self.analyze()
        overview = re.search(r'<section id="overview".*?</section>', page, re.S).group(0)
        self.assertNotIn('class="sv-cards"', overview)
        self.assertNotIn('id="run-counts"', overview)  # the compact line belongs beside the register cards
        self.assertIn('<div class="metric-row" role="group" aria-label="Records analyzed in the detailed analysis of revision 1">',
                      overview)
        self.assert_shown(text_of(overview), "Records analyzed in the detailed analysis of revision 1",
                          "sequences analyzed")
        # The same cards are not repeated under Data and methods.
        methods = page[page.index('<section id="downloads"'):]
        self.assertNotIn('class="metric-row"', methods)


if __name__ == "__main__":
    unittest.main()
