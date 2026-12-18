"""Generality and continuity checks that the other study and overview modules do not already make.

Written from the W5 coverage table (.claude/specs/reports/W5_coverage.md). Every case goes through the real
routes with a signed-in test client and files (the batch form, preview, commit, analysis button, study, report,
history, settings and download routes; the ordinary /review -> /run -> /results routes), or through
manage_studies.main for the command line. Files are the invented ones in tests/fixtures (see
tests/fixtures/surveillance/README.txt) and variants built here; expected numbers are written in the assertions
only. MAFFT is the project's stand-in (tests/fake_mafft.py) and GeoNames is switched off.
"""

import gzip
import io
import json
import os
import re
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from matplotlib.figure import Figure
from sqlalchemy import func, select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402
from surveillance_fixtures import (COHORT, POOLED_REGISTER, RouteCase, flat, pooled_files,  # noqa: E402
                                   summary_values)
from test_frontend_build_fresh import stylesheet_source  # noqa: E402
from test_studies import PASSWORD  # noqa: E402
from test_study_integration import (BUILD, COHORT_FILES, DATASET, SOURCE, WebCase, csv_table, data,  # noqa: E402
                                    provenance, register_of, text_of)

import app as web  # noqa: E402
import manage_studies  # noqa: E402
import study_views  # noqa: E402
from genomics import report_exports  # noqa: E402
from genomics.chart_data import CHART_PREFIX  # noqa: E402
from genomics.surveillance_overview import nextstrain_link  # noqa: E402
from studies import auth  # noqa: E402
from studies.models import AnalysisRun, Artifact, ImportBatch, Report, Specimen, Study, StudyChange  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def written_text(fetch):
    """(text written into PDFs and figures while `fetch()` runs, its result): PDF lines and figure texts."""

    written = []
    real_write, real_text = report_exports.Page.write, Figure.text

    def write(page, text, *args, **options):
        written.append(str(text))
        return real_write(page, text, *args, **options)

    def figure_text(figure, x, y, text, *args, **options):
        written.append(str(text))
        return real_text(figure, x, y, text, *args, **options)

    with patch.object(report_exports.Page, "write", write), patch.object(Figure, "text", figure_text):
        result = fetch()
    return re.sub(r"\s+", " ", " ".join(written)), result


def scroll_boxes(page):
    return re.findall(r'<div class="scroll[^"]*"[^>]*>', page)


# ---------------------------------------------------------------------------------------------
# Open items 1-7 (.claude/specs/reports/OPEN_ITEMS.md, owner "T")
# ---------------------------------------------------------------------------------------------

class OneOffNextstrainTest(RouteCase):
    """Open item 1: the "not configured" text of one-off exports names no server variable."""

    def test_one_off_exports_say_not_configured_without_a_variable_name(self):
        with patch.dict(os.environ, {"NEXTSTRAIN_DATASET_URL": ""}):
            self.assertEqual(nextstrain_link()["text"], "Collaborator's Nextstrain dataset: not configured.")

            def run_and_download():
                page = self.run_analysis(self.review(pooled_files(COHORT, "lab_accessions_feb.csv")))
                files = {name: self.download(page, name) for name in
                         ["surveillance_overview.pdf", "surveillance_overview.png", "analysis_report.pdf",
                          "analysis_summary.json", "surveillance_overview.csv"]}
                return page, files

            text, (page, files) = written_text(run_and_download)
        self.assertIn("Collaborator's Nextstrain dataset: not configured.", text)  # PDFs and the figure
        summary = files["analysis_summary.json"].get_data(as_text=True)
        self.assertIn("not configured", json.loads(summary)["surveillance"]["nextstrain"]["text"])
        for where, content in [("PDF and figure text", text), ("summary JSON", summary), ("page", page),
                               ("CSV", files["surveillance_overview.csv"].get_data(as_text=True))]:
            self.assertNotIn("NEXTSTRAIN_DATASET_URL", content, where)
            self.assertNotIn("on the server to link", content, where)


class OpenItemsTest(WebCase):
    """Open items 2, 3, 4 and 7 through the study routes."""

    def test_build_details_are_printed_wherever_the_link_is_printed(self):
        page = self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        response = self.client.post(f"/studies/{self.study_id}/settings", data={
            "_csrf": self.token, "section": "nextstrain", **BUILD}, follow_redirects=True)
        self.assertIn("The Nextstrain connection was saved", text_of(response.get_data(as_text=True)))
        page = self.study_page()
        details = (f"Nextstrain: {DATASET} (build “2027-03 weekly build”, dated 2027-03-02, made from revision 1 of "
                   "this study)")
        for label in ["Overview (PDF)", "Overview figure (PNG)"]:
            text, response = written_text(lambda: self.client.get(self.overview_link(page, label)))
            self.assertEqual(response.status_code, 200, label)
            self.assertIn(details, text, label)
        # The page and the CSV row keep stating them as before.
        self.assert_shown(text_of(page), "build “2027-03 weekly build”, dated 2027-03-02, made from revision 1")
        row = self.overview_csv(page)
        self.assertIn("2027-03 weekly build", row[row["Record_Type"].eq("nextstrain")].iloc[0]["Detail"])
        # A connection without build details prints the address alone.
        self.client.post(f"/studies/{self.study_id}/settings", data={"_csrf": self.token, "section": "nextstrain",
                                                                     "url": DATASET})
        text, _ = written_text(lambda: self.client.get(self.overview_link(self.study_page(), "Overview (PDF)")))
        self.assertIn(f"Nextstrain: {DATASET}", text)
        self.assertNotIn("weekly build", text)

    def test_an_archived_study_cannot_be_labeled_simulated(self):
        self.client.post(f"/studies/{self.study_id}/archive", data={"_csrf": self.token})
        response = self.client.post(f"/studies/{self.study_id}/synthetic", data={"_csrf": self.token},
                                    follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assert_shown(text_of(response.get_data(as_text=True)),
                          "The study is archived (read-only); its settings can no longer be changed.")
        with self.db.session() as session:
            self.assertFalse(session.get(Study, self.study_id).synthetic)
            self.assertEqual(session.scalar(select(func.count()).select_from(StudyChange)), 0)

    def test_an_expired_link_page_is_titled_as_a_download_not_a_failed_analysis(self):
        study_link = web.store_result_files({"table.csv": (b"a,b\n1,2\n", "text/csv")}, owner=self.study_id)
        one_off = web.store_result_files({"table.csv": (b"a,b\n1,2\n", "text/csv")})
        with web.RESULT_LOCK:  # both entries are too old to be served
            for download_id in (study_link, one_off):
                created, files = web.RESULT_DOWNLOADS[download_id]
                web.RESULT_DOWNLOADS[download_id] = (created - web.RESULT_DOWNLOAD_SECONDS - 5, files)
        for download_id, sentence in [(study_link, "Reopen the study page"), (one_off, "run the analysis again")]:
            gone = self.client.get(f"/results/{download_id}/table.csv")
            page = gone.get_data(as_text=True)
            self.assertEqual(gone.status_code, 404)
            self.assertIn("<h1>Result file not available</h1>", page)
            self.assertNotIn("Analysis could not be completed", page)
            self.assertIn(sentence, page)
        # A file nobody may see gets the same heading (nothing about the study is revealed).
        anonymous = web.app.test_client().get(f"/results/{study_link}/table.csv").get_data(as_text=True)
        self.assertIn("<h1>Result file not available</h1>", anonymous)
        self.assertIn("run the analysis again", anonymous)

    def test_compressed_files_in_a_batch_are_read_like_the_same_files_uncompressed(self):
        """Open item 7: the ordinary upload page's decompression helper is used for study batches too."""

        register = gzip.compress(data(register_of(COHORT)))
        files = {"file_fasta": (gzip.compress(data(COHORT_FILES["file_fasta"][0])), "isolate_genomes.fasta.gz"),
                 "file_metadata": (gzip.compress(data(COHORT_FILES["file_metadata"][0])), "isolate_sheet.csv.GZ"),
                 "file_reference": COHORT_FILES["file_reference"]}
        preview, batch_id = self.stage("packed-feb", "2027-03-01", (register, "lab_accessions_feb.csv.gz"), files)
        self.assertIn("Commit this batch", preview, text_of(preview)[:800])
        shown = text_of(preview)
        self.assert_shown(shown, "lab_accessions_feb.csv", "isolate_genomes.fasta", "isolate_sheet.csv")
        self.assert_not_shown(shown, ".gz", ".GZ")
        page = self.commit(batch_id)
        self.assert_shown(text_of(page), "Specimens received 11", "Usable representative genomes 5")
        with self.db.session() as session:  # the retained copy is the plain file, under the plain name
            stored = session.scalars(select(Artifact).where(Artifact.batch_id == batch_id,
                                                            Artifact.filename == "isolate_genomes.fasta")).one()
        retained = self.client.get(f"/studies/{self.study_id}/files/{stored.id}")
        self.assertEqual(retained.get_data(as_text=True), COHORT_FILES["file_fasta"][0])
        self.assertIn("5 linked to sequences analyzed in the detailed analysis of revision 1",
                      text_of(self.analyze()))
        # The same content sent again uncompressed under the same key is announced as identical (one revision).
        again, _ = self.stage("packed-feb", "2027-03-01", (register_of(COHORT), "lab_accessions_feb.csv"),
                              {**COHORT_FILES})
        self.assertIn("committing it again changes nothing", text_of(again))
        # A file that is not readable gzip data rejects the batch with the reason; nothing is imported.
        broken, _ = self.stage("broken-1", "2027-03-02", (b"\x1f\x8bnot really gzip", "late_list.csv.gz"))
        self.assert_shown(text_of(broken), "late_list.csv.gz is not a readable gzip file")
        self.assertNotIn("Commit this batch", broken)
        self.assertEqual(self.count(Specimen), 11)


class ScrollBoxTest(WebCase):
    """Open item 5: every scroll box of the study pages and the publication review is named and reachable."""

    def test_scroll_boxes_are_named_and_keyboard_reachable(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        update = "\n".join(["Specimen_ID,Sample_Kind,Sequenced", "KX-0108,individual,yes", ""])
        preview, _ = self.stage("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))
        with self.db.session() as session:
            specimen_id = session.scalars(select(Specimen.id).where(Specimen.external_id == "KX-0108")).one()
        pages = {"list": self.client.get("/studies/").get_data(as_text=True),
                 "history": self.client.get(f"/studies/{self.study_id}/history").get_data(as_text=True),
                 "specimen": self.client.get(f"/studies/{self.study_id}/specimens/{specimen_id}").get_data(as_text=True),
                 "batch preview": preview}
        for name, page in pages.items():
            boxes = scroll_boxes(page)
            self.assertTrue(boxes, name)
            for box in boxes:
                self.assertIn('role="region"', box, (name, box))
                self.assertRegex(box, r'aria-label="Table: [^"]{4,}"', (name, box))
                self.assertIn('tabindex="0"', box, (name, box))
        # The publication-review partial needs a literature run to render; its source is checked instead.
        for template in ["_literature.html", "studies/history.html", "studies/list.html", "studies/specimen.html",
                         "studies/batch.html"]:
            source = (ROOT / "templates" / template).read_text(encoding="utf-8")
            for box in scroll_boxes(source):
                self.assertRegex(box, r'role="region" aria-label="Table: [^"]+" tabindex="0"', (template, box))


# ---------------------------------------------------------------------------------------------
# The second cohort through both routes; renamed inputs and an added specimen through the study route
# ---------------------------------------------------------------------------------------------

STATEMENTS = ["Specimens received: 11", "Specimens sequenced: 7", "Usable representative genomes: 5",
              "Genome recovery: 71.4%", "Group Kappa: 3 / 5 (60.0%)", "Cluster 72: 1 / 5 (20.0%)",
              "Unassigned: 1 / 5 (20.0%)", "Typing coverage: 80.0%"]
CARDS = {"Specimens received": "11", "Specimens sequenced": "7", "Usable representative genomes": "5",
         "Genome recovery": "71.4%"}
SHARES = {"Group Kappa": ("3", "5"), "Cluster 72": ("1", "5"), "Unassigned": ("1", "5")}


def shares_of(table):
    """{genotype: (numerator, denominator)} of an overview CSV or workbook sheet (typing coverage left out)."""

    rows = table[table["Record_Type"].eq("genotype_composition") & table["Metric"].ne("Typing coverage")]
    return {row["Metric"]: (str(row["Numerator"]), str(row["Denominator"])) for row in rows.to_dict("records")}


def cards_of(table):
    return summary_values(table.astype(str))


def workbook_sheet(content):
    """The "Surveillance overview" sheet of a workbook as text cells (whole numbers without ".0")."""

    sheet = pd.read_excel(io.BytesIO(content), sheet_name="Surveillance overview", dtype=object).fillna("")
    return sheet.map(lambda value: f"{value:g}" if isinstance(value, float) else str(value))


class SecondCohortBothRoutesTest(WebCase):
    """The second cohort (11 / 7 / 5; 71.4%; 60/20/20; coverage 80%) gives the same numbers on the page and in
    the CSV, PDF, workbook and JSON of the ordinary route and of the saved-study route."""

    def one_off(self):
        """Upload -> review -> run -> downloads on the ordinary pages (anonymous, as a visitor would)."""

        from surveillance_fixtures import cohort_files, form_state

        visitor = web.app.test_client()
        review = visitor.post("/review", data={"intended_mode": "auto", "files": cohort_files()},
                              content_type="multipart/form-data").get_data(as_text=True)
        self.assertIn("Ready to analyze", review)

        def run():
            with redirect_stdout(io.StringIO()):
                page = visitor.post("/run", data=form_state(review)).get_data(as_text=True)
            download_id = re.search(r"/results/([A-Za-z0-9_-]+)/surveillance_overview\.csv", page).group(1)
            files = {name: visitor.get(f"/results/{download_id}/{name}").data for name in
                     ["surveillance_overview.csv", "analysis_summary.json", "analysis_results.xlsx",
                      "analysis_report.pdf", "surveillance_overview.pdf"]}
            return page, files

        text, (page, files) = written_text(run)
        return text, page, files

    def saved_study(self):
        """Batch form -> preview -> commit -> analysis button -> the study's downloads (signed in)."""

        committed_text, _ = written_text(lambda: self.send("accessions-feb", "2027-03-01",
                                                           (COHORT, "lab_accessions_feb.csv"), COHORT_FILES))
        analysis_text, page = written_text(self.analyze)
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        files = {name: self.client.get(f"/results/{download_id}/{name}").data for name in
                 ["surveillance_overview.csv", "analysis_summary.json", "analysis_results.xlsx"]}
        report_text = self.pdf_text(f"/results/{download_id}/analysis_report.pdf")
        retained = csv_table(self.report_file(self.reports()[0].id, "surveillance_overview.csv"))
        return committed_text + " " + analysis_text + " " + report_text, page, files, retained

    def assert_cohort(self, where, page, text, files):
        self.assert_shown(text_of(page), "Specimens received 11", "Specimens sequenced 7",
                          "Usable representative genomes 5", "Genome recovery 71.4%", "Group Kappa 3 / 5 (60.0%)",
                          "Cluster 72 1 / 5 (20.0%)", "Unassigned 1 / 5 (20.0%)", "Typing coverage 80.0%")
        for statement in STATEMENTS:
            self.assertIn(statement, text, f"{where} PDF: {statement}")
        table = csv_table(files["surveillance_overview.csv"])
        self.assertEqual((cards_of(table), shares_of(table)), (CARDS, SHARES), f"{where} CSV")
        sheet = workbook_sheet(files["analysis_results.xlsx"])
        self.assertEqual((cards_of(sheet), shares_of(sheet)), (CARDS, SHARES), f"{where} workbook")
        stored = json.loads(files["analysis_summary.json"])["surveillance"]
        self.assertEqual([card["display"] for card in stored["metrics"]], ["11", "7", "5", "71.4%"], where)
        self.assertEqual({row["genotype"]: row["display"] for row in stored["genotype"]["rows"]},
                         {"Group Kappa": "3 / 5 (60.0%)", "Cluster 72": "1 / 5 (20.0%)",
                          "Unassigned": "1 / 5 (20.0%)"}, where)
        self.assertEqual(stored["genotype"]["coverage"]["display"], "80.0%", where)
        self.assertEqual(stored["linkage"]["linked"], 5, where)
        return table, stored

    def test_page_csv_pdf_workbook_and_json_agree_within_and_across_the_two_routes(self):
        text, page, files = self.one_off()
        one_off_table, one_off_summary = self.assert_cohort("ordinary route", page, text, files)
        self.assertIn("5 linked to sequences analyzed in this run", text_of(page))
        self.assertTrue(files["surveillance_overview.pdf"].startswith(b"%PDF"))
        self.assertTrue(files["analysis_report.pdf"].startswith(b"%PDF"))
        text, page, files, retained = self.saved_study()
        study_table, study_summary = self.assert_cohort("saved-study route", page, text, files)
        self.assert_shown(text_of(page), "5 linked to sequences analyzed in the detailed analysis of revision 1")
        self.assertEqual((cards_of(retained), shares_of(retained)), (CARDS, SHARES), "retained overview report")
        # The two routes agree row by row on every number; only the stated source and scope differ.
        columns = ["Record_Type", "Metric", "Value", "Numerator", "Denominator", "Period_Start"]
        numbers = [frame[frame["Record_Type"].isin(["summary", "genotype_composition",
                                                   "genotype_by_collection_week"])][columns]
                   .sort_values(columns).reset_index(drop=True) for frame in (one_off_table, study_table)]
        pd.testing.assert_frame_equal(numbers[0], numbers[1])
        self.assertEqual(one_off_summary["statuses"], study_summary["statuses"])
        self.assertEqual((set(one_off_table["Data_Source"]), set(study_table["Data_Source"])),
                         ({"Uploaded snapshot"}, {"Retained study data"}))


class RenamedInputsStudyRouteTest(WebCase):
    def test_renamed_and_reordered_inputs_give_the_same_numbers_and_an_added_specimen_changes_them(self):
        """Files, specimen and sequence IDs, sites and genotype labels renamed, rows shuffled: the same numbers
        through the saved-study route; then one more accepted specimen changes them (12 / 8 / 6, 75.0%)."""

        from surveillance_fixtures import GENOMES, REFERENCE_FASTA, SHEET, table_of, to_csv

        table = table_of(COHORT).drop(columns=["Snapshot_Date"])
        table["Specimen_ID"] = "Z9/" + table["Specimen_ID"]
        table["Representative_Sequence_ID"] = table["Representative_Sequence_ID"].str.replace("ISO-", "GNM_")
        table["Location_Name"] = table["Location_Name"].replace({"Harbor Clinic North": "Unit 4 (east wing)",
                                                                 "Riverside Annex": "Ward B"})
        table["Genotype"] = table["Genotype"].replace({"Group Kappa": "clade-K", "Cluster 72": "X/11"})
        renamed = to_csv(table.iloc[[7, 2, 10, 0, 5, 3, 9, 1, 8, 4, 6]])
        files = {"file_fasta": (GENOMES.replace("ISO-", "GNM_"), "consensus_set.fa"),
                 "file_metadata": (SHEET.replace("ISO-", "GNM_"), "consensus_set_metadata.csv"),
                 "file_reference": (REFERENCE_FASTA, "backbone.fasta")}
        self.send("week09-all-sites", "2027-03-01", (renamed, "week09_all_sites.csv"), files, source="WARD-LIMS")
        page = self.analyze()
        self.assert_shown(text_of(page), "Specimens received 11", "Genome recovery 71.4%", "clade-K 3 / 5 (60.0%)",
                          "X/11 1 / 5 (20.0%)", "Unassigned 1 / 5 (20.0%)", "Typing coverage 80.0%",
                          "5 linked to sequences analyzed in the detailed analysis of revision 1")
        csv_rows = self.overview_csv(page)
        self.assertEqual(cards_of(csv_rows), CARDS)
        back = {"clade-K": "Group Kappa", "X/11": "Cluster 72", "Unassigned": "Unassigned"}
        self.assertEqual({back[name]: value for name, value in shares_of(csv_rows).items()}, SHARES)
        weeks = csv_rows[csv_rows["Record_Type"].eq("genotype_by_collection_week") & csv_rows["Value"].ne("0")]
        self.assertEqual(sorted(zip(weeks["Period_Start"], weeks["Metric"].map(back), weeks["Value"])),
                         [("2027-02-01", "Group Kappa", "2"), ("2027-02-08", "Cluster 72", "1"),
                          ("2027-02-08", "Group Kappa", "1"), ("2027-02-15", "Unassigned", "1")])
        # One more accepted specimen (a new unique ID) changes the numbers; sending the same batch again does not.
        added = "\n".join([",".join(["Specimen_ID", "Sample_Kind", "Representative_Sequence_ID", "Collection_Date",
                                     "Received_Date", "Location_Name", "Sequenced", "Genome_QC_Status",
                                     "Genome_QC_Rule", "Genotype", "Typing_Scheme", "Typing_Version"]),
                           "Z9/KX-0112,individual,GNM_KX0112,2027-02-25,2027-02-26,Ward B,yes,pass,TESTLAB-QC-r3,"
                           "X/11,TESTLAB-SCHEME,r2", ""])
        page = self.send("week10-additions", "2027-03-08", (added, "week10_additions.csv"), source="WARD-LIMS")
        self.assert_shown(text_of(page), "Specimens received 12", "Specimens sequenced 8",
                          "Usable representative genomes 6", "Genome recovery 75.0%", "clade-K 3 / 6 (50.0%)",
                          "X/11 2 / 6 (33.3%)", "Unassigned 1 / 6 (16.7%)")
        again, _ = self.stage("week10-additions", "2027-03-08", (added, "week10_additions.csv"), source="WARD-LIMS")
        self.assert_shown(text_of(again), "committing it again changes nothing")
        self.assertEqual(self.count(Specimen), 12)


# ---------------------------------------------------------------------------------------------
# Retained studies: scientific files without a register, pooled only, and combined evidence
# (register-only and register + individual are covered in test_study_integration)
# ---------------------------------------------------------------------------------------------

class RetainedCasesTest(WebCase):
    def test_scientific_files_without_a_register_keep_the_analysis_and_claim_no_laboratory_totals(self):
        page = self.send("sequences-feb", "2027-03-01", files=COHORT_FILES)
        self.assert_shown(text_of(page), "No specimens are registered in this scope yet; import a specimen register "
                                         "to fill the overview.", "Run detailed analysis")
        shown = text_of(self.analyze())
        self.assert_shown(shown, "No specimens are registered in this scope yet",
                          "Detailed analysis of revision 1", "5 sequences analyzed", "Unique samples analyzed: 5")
        self.assert_not_shown(shown, "Specimens received", "Genome recovery", "Typing coverage")
        table = self.overview_csv(self.study_page())
        self.assertEqual(cards_of(table), {})  # no laboratory card is invented without a register
        self.assertEqual(self.count(Specimen), 0)  # sequences never create specimens

    def test_a_pooled_only_study_keeps_specimens_and_libraries_apart_and_gives_no_genotypes(self):
        from surveillance_fixtures import POOLED_REGISTER
        from test_study_integration import POOLED_FILES

        self.send("pools-feb", "2027-03-01", (register_of(POOLED_REGISTER), "harbor_pools.csv"), POOLED_FILES)
        shown = text_of(self.analyze())
        self.assert_shown(shown, "This scope holds pooled specimens only",
                          # FIX_PLAN_2 E3: without cards the counts are stated once, in the summary sentence.
                          "Pooled specimens in the register: 3 (2 sequenced), 2 linked to the pooled analysis.",
                          "3 libraries for 2 specimen(s) of the revision", "3 pooled samples analyzed")
        self.assert_not_shown(shown, "Specimens received", "Group Kappa")
        table = self.overview_csv(self.study_page())
        self.assertEqual(list(table.loc[table["Record_Type"].eq("genotype_composition"), "Value"]), ["Not available"])
        pooled = table[table["Sample_Kind"].eq("pooled") & table["Record_Type"].eq("summary")]
        self.assertEqual(dict(zip(pooled["Metric"], pooled["Value"])),
                         {"Pooled specimens registered": "3", "Pooled specimens sequenced": "2",
                          "Pooled specimens linked to the pooled analysis": "2"})

    def test_combined_individual_and_pooled_evidence_through_the_batch_form_and_the_analysis_button(self):
        from surveillance_fixtures import POOLED_REGISTER, with_rows
        from test_study_integration import POOLED_FILES

        pooled_rows = table_of_text(POOLED_REGISTER)
        combined = register_of(with_rows(COHORT, pooled_rows))
        self.send("all-feb", "2027-03-01", (combined, "all_specimens_feb.csv"), {**COHORT_FILES, **POOLED_FILES})
        page = self.analyze()
        shown = text_of(page)
        self.assert_shown(shown, "Specimens received 11", "Genome recovery 71.4%", "Group Kappa 3 / 5 (60.0%)",
                          "5 linked to sequences analyzed in the detailed analysis of revision 1",
                          "Pooled specimens are counted separately: 3 registered, 2 sequenced, 2 linked to the pooled "
                          "analysis.")
        table = self.overview_csv(page)
        self.assertEqual((cards_of(table), shares_of(table)), (CARDS, SHARES))  # pooled rows never enter the cards
        self.assertEqual(self.count(Specimen), 14)
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        summary = json.loads(self.client.get(f"/results/{download_id}/analysis_summary.json").data)
        self.assertEqual(summary["surveillance"]["linkage"]["linked"], 5)
        self.assertEqual(summary["surveillance"]["pooled"]["linked"], 2)


def table_of_text(text):
    """The rows of a register CSV as dictionaries (for surveillance_fixtures.with_rows)."""

    from surveillance_fixtures import table_of

    return table_of(text).to_dict("records")


# ---------------------------------------------------------------------------------------------
# Access matrix over every study endpoint and the study-owned result routes
# ---------------------------------------------------------------------------------------------

ROLES = ["anonymous", "outsider", "viewer", "uploader", "owner"]
RANK = {"viewer": 2, "uploader": 3, "owner": 4}


class AccessMatrixTest(WebCase):
    def endpoints(self):
        """(method, address, least role, form) for every route of a study, filled with this study's own items."""

        page = self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        self.assertIn("Specimens received 11", text_of(page))
        page = self.analyze()
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        chart = next(name[len(CHART_PREFIX):] for name in web.RESULT_DOWNLOADS[download_id][1]
                     if name.startswith(CHART_PREFIX))
        update = "\n".join(["Specimen_ID,Sample_Kind,Sequenced", "KX-0200,individual,no", ""])
        _, staged = self.stage("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))
        with self.db.session() as session:
            report = session.scalars(select(Report).order_by(Report.id)).first()
            artifact = session.scalars(select(Artifact.id).where(Artifact.report_id == report.id)).first()
            upload = session.scalars(select(Artifact.id).where(Artifact.kind == "upload")).first()
            specimen = session.scalars(select(Specimen.id)).first()
        base = f"/studies/{self.study_id}"
        return [("GET", "/studies/", "signed in", {}),
                ("GET", base, "viewer", {}), ("GET", f"{base}/history", "viewer", {}),
                ("GET", f"{base}/history?specimen=KX", "viewer", {}),
                ("GET", f"{base}/specimens/{specimen}", "viewer", {}),
                ("GET", f"{base}/reports/{report.id}", "viewer", {}),
                ("GET", f"{base}/files/{artifact}", "viewer", {}), ("GET", f"{base}/files/{upload}", "viewer", {}),
                ("GET", f"{base}/overview/surveillance_overview.csv", "viewer", {}),
                ("GET", f"{base}/overview/surveillance_overview.pdf?site=Riverside+Annex", "viewer", {}),
                ("GET", f"{base}/batches/{staged}", "viewer", {}),
                ("GET", f"/results/{download_id}/surveillance_overview.csv", "viewer", {}),
                ("GET", f"/results/{download_id}/chart-data/{chart}", "viewer", {}),
                ("POST", f"/results/{download_id}/longitudinal/rerun", "viewer", None),
                ("GET", f"{base}/batches/new", "uploader", {}),
                ("POST", f"{base}/batches/new", "uploader", {"source_namespace": SOURCE, "batch_key": "x",
                                                            "source_snapshot": "2027-03-06", "mode": "delta"}),
                ("POST", f"{base}/batches/{staged}/mapping", "uploader", {"map_Specimen_ID": "Specimen_ID"}),
                ("POST", f"{base}/batches/{staged}/restage", "uploader", {"scientific_mode": "add"}),
                ("POST", f"{base}/batches/{staged}/discard", "uploader", {}),
                ("POST", f"{base}/batches/{staged}/commit", "uploader", {}),
                ("POST", f"{base}/analysis", "uploader", {}),
                ("GET", f"{base}/settings", "owner", {}),
                ("POST", f"{base}/settings", "owner", {"section": "retention", "retention_days": "400"}),
                ("POST", f"{base}/members", "owner", {"username": "nobody", "role": "viewer"}),
                ("POST", f"{base}/synthetic", "owner", {}),
                ("POST", f"{base}/archive", "owner", {})]

    def expected(self, role, least, address):
        """The status a role should get: sign-in redirect, hidden (404), forbidden (403), or allowed (None)."""

        if address.startswith("/results/"):  # a result link never redirects; it is simply not there
            return 404 if role in ("anonymous", "outsider") else None
        if role == "anonymous":
            return 302
        if least == "signed in":
            return None
        if role == "outsider":
            return 404
        return 403 if RANK[role] < RANK[least] else None

    def test_every_role_gets_exactly_what_its_role_allows_on_every_endpoint(self):
        endpoints = self.endpoints()
        clients = {"anonymous": (web.app.test_client(), "")}
        for name in ROLES[1:]:
            clients[name] = self.login(name)
        checked = 0
        # The analysis is not run again for each allowed role: this test is about who may start it.
        with patch("study_views.run_detailed_analysis", return_value=("not-run", "Not started by this test.")):
            for method, address, least, form in endpoints:
                for role in ROLES:
                    client, token = clients[role]
                    if method == "GET":
                        response = client.get(address)
                    elif form is None:  # a JSON request (the longitudinal re-run)
                        response = client.post(address, json={})
                    else:
                        response = client.post(address, data={"_csrf": token, **form})
                    expected = self.expected(role, least, address)
                    where = f"{role} {method} {address}"
                    if form is None:  # the re-run answers in JSON: a refusal reads exactly like a missing result
                        refused = response.get_json().get("error") == web.RESULTS_GONE
                        self.assertEqual(refused, expected is not None, where)
                    elif expected is None:
                        self.assertNotIn(response.status_code, (400, 403, 404, 500), where)
                        if address.startswith("/results/") and method == "GET":
                            self.assertEqual(response.status_code, 200, where)
                    else:
                        self.assertEqual(response.status_code, expected, where)
                        if expected == 302:
                            self.assertIn("/studies/login", response.headers["Location"], where)
                    checked += 1
            # Every form needs the sign-in form's token, also for the owner.
            owner, _ = clients["owner"]
            for method, address, least, form in endpoints:
                if method == "POST" and form is not None and address.startswith("/studies/"):
                    self.assertEqual(owner.post(address, data=form).status_code, 400, address)
        self.assertEqual(checked, len(endpoints) * len(ROLES))
        # The archive request ran last: an archived study refuses imports and analyses, and stays readable.
        uploader, token = clients["uploader"]
        self.assertEqual(uploader.get(f"/studies/{self.study_id}/batches/new").status_code, 403)
        self.assertEqual(uploader.post(f"/studies/{self.study_id}/analysis", data={"_csrf": token}).status_code, 403)
        self.assertEqual(clients["viewer"][0].get(f"/studies/{self.study_id}").status_code, 200)


# ---------------------------------------------------------------------------------------------
# Restart, cache expiry and reopening; backup and restore into a clean location, then reopening
# ---------------------------------------------------------------------------------------------

class RestartAndRestoreTest(WebCase):
    def restart(self, url, folder):
        """What a server restart leaves: the database and the file folder; no cache, no owners, new connections."""

        import study_views

        study_views.configure(url, folder)
        self.db, self.store = study_views.database(), study_views.artifact_store()
        with web.RESULT_LOCK:
            web.RESULT_DOWNLOADS.clear()
            web.RESULT_LAST_USED.clear()
        web.RESULT_OWNERS.clear()

    def reopen(self, client):
        """Open the study page, its newest analysis report, that report's overview CSV, and a result link."""

        page = client.get(f"/studies/{self.study_id}").get_data(as_text=True)
        shown = text_of(page)
        self.assert_shown(shown, "Cumulative through revision 2", "Specimens received 12",
                          "Overview includes revision 2; detailed analysis last completed for revision 1.",
                          "5 linked to sequences analyzed in the detailed analysis of revision 1")
        link = re.search(r'href="(/results/[A-Za-z0-9_-]+/surveillance_overview\.csv)"', page).group(1)
        self.assertEqual(client.get(link).status_code, 200)  # put back from the durable files
        self.assertEqual(web.app.test_client().get(link).status_code, 404)  # still member-only
        analysis = next(report for report in self.reports() if report.kind == "analysis")
        report_page = text_of(client.get(f"/studies/{self.study_id}/reports/{analysis.id}").get_data(as_text=True))
        self.assert_shown(report_page, "It includes the detailed analysis of revision 1.", "Specimens received 11")
        first = csv_table(self.report_file(self.reports()[0].id, "surveillance_overview.csv"))
        self.assertEqual(cards_of(first), CARDS)  # the revision 1 report keeps its numbers
        return page

    def test_restart_and_cache_expiry_then_restore_into_a_clean_location_and_reopen(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        self.analyze()
        update = "\n".join(["Specimen_ID,Sample_Kind,Sequenced,Received_Date", "KX-0200,individual,no,2027-03-04", ""])
        self.send("accessions-mar", "2027-03-05", (update, "lab_accessions_mar.csv"))
        # 1. A restart with an expired cache: a member signs in again and reopens everything.
        self.restart(self.url, self.folder / "artifacts")
        client, _ = self.login("viewer")
        self.client = client
        self.reopen(client)
        # 2. A backup through the command line, restored into a clean location, opened by the web routes.
        archive = self.folder / "backup.zip"
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(manage_studies.main(["--database-url", self.url, "--artifact-dir",
                                                  str(self.folder / "artifacts"), "backup", str(archive)]), 0)
        clean = self.folder / "clean-host"
        restored_url = f"sqlite:///{(clean / 'studies.db').as_posix()}"
        with redirect_stdout(output):
            self.assertEqual(manage_studies.main(["--database-url", restored_url, "--artifact-dir",
                                                  str(clean / "files"), "restore", str(archive)]), 0)
            self.assertEqual(manage_studies.main(["--database-url", restored_url, "--artifact-dir",
                                                  str(clean / "files"), "verify"]), 0)
        self.assertIn("problems: none", output.getvalue())
        (self.folder / "artifacts").rename(self.folder / "original-files-gone")  # nothing may come from there
        self.restart(restored_url, clean / "files")
        client, _ = self.login("viewer")
        self.client = client
        page = self.reopen(client)
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        self.assertTrue(client.get(f"/results/{download_id}/analysis_report.pdf").data.startswith(b"%PDF"))
        outsider, _ = self.login("outsider")
        self.assertEqual(outsider.get(f"/studies/{self.study_id}").status_code, 404)


# ---------------------------------------------------------------------------------------------
# Long names, a larger register, synthetic provenance
# ---------------------------------------------------------------------------------------------

def long_label(words, length):
    """A label of exactly `length` characters made of whole short words (no word longer than 34 characters)."""

    label = ((words + " ") * (length // len(words) + 2))[:length]
    return label if not label.endswith(" ") else label[:-1] + "Z"


SYNTHETIC_LABEL = "Simulated study records (not real surveillance data)"  # FIX_PLAN_2 E7 (was "Synthetic example study")


class CreatedStudyCase(WebCase):
    def create_study(self, name, **fields):
        """POST the "Create a study" form; returns the new study's id."""

        response = self.client.post("/studies/", data={"_csrf": self.token, "name": name, **fields})
        self.assertEqual(response.status_code, 302)
        return int(re.search(r"/studies/(\d+)/batches/new", response.headers["Location"]).group(1))

    def run_files(self, page):
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        files = {name: self.client.get(f"/results/{download_id}/{name}").data for name in
                 ["surveillance_overview.csv", "analysis_summary.json", "analysis_results.xlsx"]}
        return download_id, files


class LongNamesTest(CreatedStudyCase):
    def test_two_hundred_character_names_render_and_export_whole(self):
        study_name = long_label("Northern regional wastewater and clinical isolate surveillance programme", 200)
        site = long_label("Regional reference laboratory satellite collection point", 200)
        genotype = long_label("Recombinant lineage candidate provisional working designation", 200)
        source = long_label("Laboratory information management system export", 120)
        file_name = long_label("weekly_specimen_register_export_from_the_laboratory", 196) + ".csv"
        self.assertEqual([len(item) for item in (study_name, site, genotype, source, file_name)],
                         [200, 200, 200, 120, 200])
        study_id = self.create_study(study_name)
        text = register_of(COHORT).replace("Harbor Clinic North", site).replace("Cluster 72", genotype)
        committed, page = written_text(lambda: self.send("accessions-feb", "2027-03-01", (text, file_name),
                                                         COHORT_FILES, source=source, study_id=study_id))
        shown = text_of(page)
        self.assert_shown(shown, study_name, f"{genotype} 1 / 5 (20.0%)", "Specimens received 11")
        self.assertIn(f'<option value="{site}"', page.replace("&#39;", "'"))  # offered whole in the site filter
        for expected in [f"Study: {study_name}", genotype, source]:
            self.assertIn(expected, committed)  # the retained PDF and figure, written at the commit
        table = self.overview_csv(page)
        self.assertEqual(provenance(table)["Study"], study_name)
        self.assertIn(genotype, set(table["Metric"]))
        filtered = self.study_page(f"?site={site.replace(' ', '+')}", study_id=study_id)
        self.assert_shown(text_of(filtered), f"Filtered view: site {site}.")
        figure_text, response = written_text(lambda: self.client.get(self.overview_link(filtered,
                                                                                        "Filtered view (PNG)")))
        self.assertEqual(response.status_code, 200)
        self.assertIn(site, figure_text)
        page = self.analyze(study_id)
        download_id, files = self.run_files(page)
        self.assertIn(genotype, set(csv_table(files["surveillance_overview.csv"])["Metric"]))
        self.assertIn(genotype, set(workbook_sheet(files["analysis_results.xlsx"])["Metric"]))
        stored = json.loads(files["analysis_summary.json"])["surveillance"]
        self.assertIn(genotype, [row["genotype"] for row in stored["genotype"]["rows"]])
        self.assertIn(study_name, self.pdf_text(f"/results/{download_id}/analysis_report.pdf"))
        for address in [f"/studies/{study_id}/history", "/studies/"]:
            self.assertIn(study_name, text_of(self.client.get(address).get_data(as_text=True)), address)


class LargeRegisterTest(WebCase):
    def test_a_register_of_one_thousand_specimens_is_counted_completely(self):
        """1,000 specimens: 700 sequenced, 500 accepted, 200 failed, 300 pending; Type North 300, Type South 100,
        unassigned 100 of the 500 accepted (typing coverage 80%). The time of the import is printed."""

        header = ("Specimen_ID,Sample_Kind,Representative_Sequence_ID,Collection_Date,Received_Date,Location_Name,"
                  "Sequenced,Genome_QC_Status,Genome_QC_Rule,Genotype,Typing_Scheme,Typing_Version")
        rows, start = [header], datetime(2027, 1, 4)
        for number in range(1, 1001):
            day, kind = start + timedelta(days=number % 28), number % 10
            collected, received = f"{day:%Y-%m-%d}", f"{day + timedelta(days=1):%Y-%m-%d}"
            site = "East plant" if number % 2 else "West plant"
            if kind < 5:
                genotype = {0: "Type North", 1: "Type North", 2: "Type North", 3: "Type South", 4: ""}[kind]
                rows.append(f"LR-{number:04d},individual,LR-SEQ-{number:04d},{collected},{received},{site},yes,pass,"
                            f"QC-r1,{genotype},SCHEME-T,v1")
            elif kind < 7:
                rows.append(f"LR-{number:04d},individual,,{collected},{received},{site},yes,fail,QC-r1,,,")
            else:
                rows.append(f"LR-{number:04d},individual,,{collected},{received},{site},no,pending,,,,")
        register = "\n".join(rows) + "\n"
        started = datetime.now()
        preview, batch_id = self.stage("register-jan", "2027-02-02", (register, "lab_register_jan.csv"))
        staged = datetime.now()
        page = self.commit(batch_id)
        seconds = ((staged - started).total_seconds(), (datetime.now() - staged).total_seconds())
        print(f"\n[1,000-row register] preview {seconds[0]:.1f} s, commit and study page {seconds[1]:.1f} s",
              file=sys.stderr)
        self.assertRegex(text_of(preview), r"1,?000 new specimens")
        self.assertIn("Commit this batch", preview)
        self.assert_shown(text_of(page), "Specimens received 1,000", "Specimens sequenced 700",
                          "Usable representative genomes 500", "Genome recovery 71.4%",
                          "Type North 300 / 500 (60.0%)", "Type South 100 / 500 (20.0%)",
                          "Unassigned 100 / 500 (20.0%)", "Typing coverage 80.0%")
        table = self.overview_csv(page)
        # The CSV's Value column holds a count as a plain number (review finding numbers-8; the page keeps "1,000"),
        # a rate as its displayed text; the counts are complete.
        self.assertEqual(cards_of(table), {"Specimens received": "1000", "Specimens sequenced": "700",
                                           "Usable representative genomes": "500", "Genome recovery": "71.4%"})
        recovery = table[table["Metric"].eq("Genome recovery")].iloc[0]
        self.assertEqual((recovery["Numerator"], recovery["Denominator"]), ("500", "700"))
        self.assertEqual(self.count(Specimen), 1000)
        self.assertLess(sum(seconds), 300)  # a generous bound: the measured time is printed above


class SyntheticProvenanceTest(CreatedStudyCase):
    def test_a_simulated_study_is_labeled_from_creation_through_every_export(self):
        study_id = self.create_study("Simulated harbor cohort", synthetic="on")
        committed, page = written_text(lambda: self.send("accessions-feb", "2027-03-01",
                                                         (COHORT, "lab_accessions_feb.csv"), COHORT_FILES,
                                                         study_id=study_id))
        self.assert_shown(text_of(page), "Simulated records", SYNTHETIC_LABEL)
        self.assertIn("Simulated records for demonstration only.", committed)  # the retained figure
        self.assertIn(SYNTHETIC_LABEL, committed)  # the retained compact PDF
        self.assertEqual(set(self.overview_csv(page)["Data_Source"]), {SYNTHETIC_LABEL})
        filtered = self.study_page("?site=Riverside+Annex", study_id=study_id)
        on_demand, response = written_text(lambda: self.client.get(self.overview_link(filtered,
                                                                                      "Filtered view (PDF)")))
        self.assertEqual(response.status_code, 200)
        self.assertIn(SYNTHETIC_LABEL, on_demand)
        self.assertEqual(set(self.overview_csv(filtered, "Filtered view (CSV)")["Data_Source"]), {SYNTHETIC_LABEL})
        page = self.analyze(study_id)
        self.assert_shown(text_of(page), "Simulated records")
        download_id, files = self.run_files(page)
        self.assertEqual(set(csv_table(files["surveillance_overview.csv"])["Data_Source"]), {SYNTHETIC_LABEL})
        self.assertEqual(set(workbook_sheet(files["analysis_results.xlsx"])["Data_Source"]), {SYNTHETIC_LABEL})
        stored = json.loads(files["analysis_summary.json"])["surveillance"]
        self.assertTrue(stored["synthetic"])
        self.assertEqual(stored["source_label"], SYNTHETIC_LABEL)
        self.assertIn(SYNTHETIC_LABEL, self.pdf_text(f"/results/{download_id}/analysis_report.pdf"))
        # A study created without the label shows none of it.
        plain = text_of(self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv")))
        self.assert_not_shown(plain, "Simulated records", SYNTHETIC_LABEL)

    def test_d8_the_provenance_record_of_a_simulated_run_says_the_records_are_simulated(self):
        row = {"Category": "Data source", "Field": "Simulated records",
               "Value": "Simulated study records (not real surveillance data)"}
        for synthetic, name in ((True, "Simulated harbor cohort"), (False, "Real harbor cohort")):
            study_id = self.create_study(name, **({"synthetic": "on"} if synthetic else {}))
            self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES,
                      study_id=study_id)
            download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", self.analyze(study_id)).group(1)
            table = csv_table(self.client.get(f"/results/{download_id}/provenance.csv").data)
            self.assertEqual(list(table.columns), ["Category", "Field", "Value"])
            sheet = pd.read_excel(io.BytesIO(self.client.get(f"/results/{download_id}/analysis_results.xlsx").data),
                                  sheet_name="Provenance", dtype=str).fillna("")
            for rows in (table, sheet):
                found = rows[rows["Field"].eq("Simulated records")].to_dict("records")
                self.assertEqual(found, [row] if synthetic else [], name)


# ---------------------------------------------------------------------------------------------
# The command-line channel (manage_studies.py), including the read-only retention report (open item 6)
# ---------------------------------------------------------------------------------------------

class CommandLineTest(WebCase):
    def main(self, *arguments):
        output = io.StringIO()
        with redirect_stdout(output):
            code = manage_studies.main(["--database-url", self.url, "--artifact-dir", str(self.folder / "artifacts"),
                                        *arguments])
        return code, output.getvalue()

    def path(self, name, content):
        target = self.folder / name
        target.write_bytes(data(content))
        return str(target)

    def test_import_a_register_correction_a_repeat_and_verify_from_the_command_line(self):
        base = ["import-batch", str(self.study_id), "--user", "uploader", "--source", SOURCE]
        register = self.path("lab_accessions_feb.csv", register_of(COHORT))
        code, output = self.main(*base, "--key", "accessions-feb", "--snapshot", "2027-03-01", register,
                                 self.path("isolate_genomes.fasta", COHORT_FILES["file_fasta"][0]),
                                 self.path("isolate_sheet.csv", COHORT_FILES["file_metadata"][0]),
                                 "--role", "reference=" + self.path("ref_backbone.fasta",
                                                                     COHORT_FILES["file_reference"][0]))
        self.assertEqual(code, 0, output)
        self.assertIn("committed", output)
        # A correction of the register: one genotype cleared on purpose (CLEAR), one site corrected.
        fix = self.path("lab_fix.csv", "Specimen_ID,Sample_Kind,Genotype,Location_Name\n"
                                       "KX-0102,individual,CLEAR,Riverside Annex\n")
        code, output = self.main(*base, "--key", "fix-1", "--snapshot", "2027-03-02", fix)
        self.assertEqual(code, 0, output)
        code, output = self.main(*base, "--key", "fix-1", "--snapshot", "2027-03-02", fix)
        self.assertEqual(code, 0, output)
        self.assertIn("no-op", output)  # the same batch again changes nothing
        with self.assertRaises(SystemExit):  # a viewer may not import
            self.main("import-batch", str(self.study_id), "--user", "viewer", "--source", SOURCE, "--key", "v-1",
                      "--snapshot", "2027-03-03", fix)
        shown = text_of(self.study_page())
        self.assert_shown(shown, "Cumulative through revision 2", "Specimens received 11", "Group Kappa 2 / 5 (40.0%)",
                          "Unassigned 2 / 5 (40.0%)", "Typing coverage 60.0%")
        with self.db.session() as session:
            specimen = session.scalars(select(Specimen).where(Specimen.external_id == "KX-0102")).one()
        history = text_of(self.client.get(f"/studies/{self.study_id}/specimens/{specimen.id}").get_data(as_text=True))
        self.assert_shown(history, "Group Kappa", "Riverside Annex")  # the earlier value stays in the history
        # verify: clean, then a damaged retained file is named (and the exit code says so).
        code, output = self.main("verify")
        self.assertEqual(code, 0, output)
        self.assertIn("problems: none", output)
        with self.db.session() as session:
            stored = session.scalars(select(Artifact).where(Artifact.filename == "lab_fix.csv")).first()
        self.store.path(stored.storage_key).write_bytes(b"damaged")
        code, output = self.main("verify")
        self.assertEqual(code, 1)
        self.assertIn(stored.storage_key, output)

    def test_d4_a_viewer_who_runs_analyze_is_told_about_the_analysis(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        with self.assertRaises(SystemExit) as refused:
            self.main("analyze", str(self.study_id), "--user", "viewer")
        self.assertEqual(str(refused.exception.code),
                         f"viewer may not start a detailed analysis of study {self.study_id}.")
        with self.assertRaises(SystemExit) as refused:
            self.main("import-batch", str(self.study_id), "--user", "viewer", "--source", SOURCE, "--key", "v-1",
                      "--snapshot", "2027-03-03", self.path("x.csv", "Specimen_ID,Sample_Kind\nX-1,individual\n"))
        self.assertEqual(str(refused.exception.code), f"viewer may not import into study {self.study_id}.")

    def test_d5_a_register_with_headings_and_no_rows_says_so_on_both_channels(self):
        headings = "Specimen_ID,Sample_Kind,Sequenced,Genome_QC_Status\n"
        plain = ("Nothing was imported. empty_week.csv has column headings but no rows, so it holds no specimen "
                 "records to import.")
        code, output = self.main("import-batch", str(self.study_id), "--user", "uploader", "--source", SOURCE,
                                 "--key", "empty-1", "--snapshot", "2027-03-01", self.path("empty_week.csv", headings))
        self.assertEqual(code, 1)  # not committed, the exit status as before
        self.assertIn("rejected. " + plain, output)
        self.assertNotIn("fix the problems", output)
        preview, batch_id = self.stage("empty-2", "2027-03-01", (headings, "empty_week.csv"))
        self.assert_shown(text_of(preview), "Nothing was imported.", plain.split(". ", 1)[1])
        self.assert_not_shown(text_of(preview), "Commit this batch", "fix the problems listed")
        with self.db.session() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(ImportBatch)
                                            .where(ImportBatch.status == "committed")), 0)

    def test_retention_report_lists_what_a_decision_would_concern_and_changes_nothing(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        rejected, rejected_id = self.stage("bad-1", "not a date", ("Specimen_ID,Sample_Kind\nKX-9,individual\n",
                                                                   "late_list.csv"))
        self.assertNotIn("Commit this batch", rejected)
        code, output = self.main("retention-report")
        self.assertEqual(code, 0)
        self.assertIn("Retention report (read only; nothing was changed or deleted).", output)
        self.assertIn("Studies past their recorded retention period (age of the oldest committed import):\n  none",
                      output)
        self.assertRegex(output, rf"study {self.study_id}, batch {rejected_id} \(bad-1, {SOURCE}\): rejected since "
                                 r"\d{4}-\d\d-\d\d; 1 file\(s\), \d+ bytes")
        # A study whose oldest committed import is older than its recorded period is listed.
        self.client.post(f"/studies/{self.study_id}/settings", data={"_csrf": self.token, "section": "retention",
                                                                     "retention_days": "30"})
        with self.db.session() as session:  # imitate an import made 45 days ago
            batch = session.scalars(select(ImportBatch).where(ImportBatch.status == "committed")).one()
            batch.committed_at = datetime.now(timezone.utc) - timedelta(days=45)
            files_before = session.scalar(select(func.count()).select_from(Artifact))
        code, output = self.main("retention-report")
        self.assertIn(f"study {self.study_id} (Contract study): retention 30 day(s); oldest committed import", output)
        self.assertIn("(45 days ago)", output)
        self.assertIn("Deleting is an administrator's decision: make a backup first", output)
        with self.db.session() as session:  # nothing was deleted
            self.assertEqual(session.scalar(select(func.count()).select_from(Artifact)), files_before)
            self.assertEqual(session.get(ImportBatch, rejected_id).status, "rejected")
        self.assert_shown(text_of(self.study_page()), "Specimens received 11")
        # Reporting on a database that does not exist creates nothing.
        missing = self.folder / "elsewhere" / "studies.db"
        with self.assertRaises(SystemExit):
            manage_studies.main(["--database-url", f"sqlite:///{missing.as_posix()}", "retention-report"])
        self.assertFalse(missing.exists())


# ---------------------------------------------------------------------------------------------
# Review area B: access and robustness (.claude/specs/review/FIX_PLAN.md)
# ---------------------------------------------------------------------------------------------

class AccessRobustnessTest(WebCase):
    main = CommandLineTest.main
    path = CommandLineTest.path

    def settings(self, **fields):
        """Submit one section of the settings form; returns (status, page text after the redirect)."""

        response = self.client.post(f"/studies/{self.study_id}/settings", data={"_csrf": self.token, **fields},
                                    follow_redirects=True)
        return response.status_code, text_of(response.get_data(as_text=True))

    def test_an_archived_study_refuses_imports_and_analyses_on_the_web_and_the_command_line(self):
        """access-1: the command line follows the web pages; the shared analysis service refuses as well."""

        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        self.client.post(f"/studies/{self.study_id}/archive", data={"_csrf": self.token})
        batches, runs, reports = self.count(ImportBatch), self.count(AnalysisRun), self.count(Report)
        refused = self.client.post(f"/studies/{self.study_id}/analysis", data={"_csrf": self.token})
        self.assertEqual(refused.status_code, 403)
        self.assertIn(auth.ARCHIVED_REFUSAL, refused.get_data(as_text=True))
        form = self.client.get(f"/studies/{self.study_id}/batches/new")
        self.assertEqual(form.status_code, 403)
        self.assertIn(auth.ARCHIVED_REFUSAL, form.get_data(as_text=True))
        register = self.path("late_list.csv", register_of(COHORT, ["KX-0101"]))
        for arguments in (["analyze", str(self.study_id), "--user", "owner"],
                          ["import-batch", str(self.study_id), "--user", "owner", "--source", SOURCE, "--key",
                           "late-1", "--snapshot", "2027-03-05", register]):
            with self.assertRaises(SystemExit) as raised:
                self.main(*arguments)
            self.assertEqual(raised.exception.code, auth.ARCHIVED_REFUSAL, arguments[0])
        with web.app.test_request_context("/"):
            self.assertEqual(study_views.run_detailed_analysis(self.study_id, 1), ("not-run", auth.ARCHIVED_REFUSAL))
        self.assertEqual((self.count(ImportBatch), self.count(AnalysisRun), self.count(Report)),
                         (batches, runs, reports))

    def test_the_retention_field_takes_ascii_digits_only_and_never_fails_with_a_server_error(self):
        """access-2: a Unicode digit is a form message, not HTTP 500; the build date is checked the same way."""

        with self.db.session() as session:
            before = session.get(Study, self.study_id).retention_days
        for value in ["²", "٣", "1e3", "-5", "12.5", "0", "36501"]:
            status, page = self.settings(section="retention", retention_days=value)
            self.assertEqual(status, 200, value)
            self.assert_shown(page, "Not saved. The retention period is a whole number of days from 1 to 36,500")
        with self.db.session() as session:
            self.assertEqual(session.get(Study, self.study_id).retention_days, before)
        status, page = self.settings(section="nextstrain", url=DATASET, build_date="٢٠٢٧-٠٣-٠١")
        self.assertEqual(status, 200)
        self.assert_shown(page, "Not saved. The build date must be a calendar date written as YYYY-MM-DD.")
        self.assertEqual(self.settings(section="retention", retention_days=" 400 ")[0], 200)
        with self.db.session() as session:
            self.assertEqual(session.get(Study, self.study_id).retention_days, 400)

    def test_a_dataset_address_with_a_user_name_or_password_is_refused(self):
        """access-3: every member sees the address and the reports keep it, so no credentials in it."""

        for address in ["https://alice:s3cret@nextstrain.org/groups/lab/x", "https://alice@nextstrain.org/groups/lab/x",
                        "https://:token@nextstrain.org/groups/lab/x"]:
            status, page = self.settings(section="nextstrain", url=address)
            self.assertEqual(status, 200, address)
            self.assert_shown(page, "Not saved. The dataset address contains a user name or password.")
            self.assert_not_shown(page, "s3cret")
        with self.db.session() as session:
            self.assertIsNone(session.get(Study, self.study_id).nextstrain)
        self.assert_shown(self.settings(section="nextstrain", url=DATASET)[1], "The Nextstrain connection was saved")
        self.assert_shown(text_of(self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)),
                          "Do not paste an address that contains a password or an access token")

    def test_ids_too_large_for_the_database_are_not_found_on_every_study_route(self):
        """access-4: one shared guard, for members and outsiders alike."""

        big = "9" * 25
        outsider, outsider_token = self.login("outsider")
        for client, token in [(self.client, self.token), (outsider, outsider_token)]:
            for address in [f"/studies/{big}", f"/studies/{big}/history", f"/studies/{big}/settings",
                            f"/studies/{self.study_id}/files/{big}", f"/studies/{self.study_id}/reports/{big}",
                            f"/studies/{self.study_id}/batches/{big}", f"/studies/{self.study_id}/specimens/{big}"]:
                self.assertEqual(client.get(address).status_code, 404, address)
            for address in [f"/studies/{big}/analysis", f"/studies/{self.study_id}/batches/{big}/discard",
                            f"/studies/{self.study_id}/batches/{big}/commit"]:
                self.assertEqual(client.post(address, data={"_csrf": token}).status_code, 404, address)
        self.assertEqual(self.client.get(f"/studies/{self.study_id}").status_code, 200)

    def test_an_archived_study_refuses_discarding_a_batch_and_changing_members(self):
        """beyond: archived study. The study stays as it was; the message says that archiving is final."""

        _, staged = self.stage("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        self.client.post(f"/studies/{self.study_id}/archive", data={"_csrf": self.token})
        discard = self.client.post(f"/studies/{self.study_id}/batches/{staged}/discard", data={"_csrf": self.token},
                                   follow_redirects=True)
        self.assert_shown(text_of(discard.get_data(as_text=True)), auth.ARCHIVED_REFUSAL)
        members = self.client.post(f"/studies/{self.study_id}/members", follow_redirects=True,
                                   data={"_csrf": self.token, "username": "outsider", "role": "viewer"})
        self.assert_shown(text_of(members.get_data(as_text=True)), auth.ARCHIVED_REFUSAL)
        self.assertIn("cannot be un-archived", auth.ARCHIVED_REFUSAL)
        self.assertNotIn("Add or change member", members.get_data(as_text=True))
        with self.db.session() as session:
            self.assertEqual(session.get(ImportBatch, staged).status, "staged")
            self.assertIsNone(auth.role_of(session, self.study_id, auth.find_user(session, "outsider")))

    def test_the_last_owner_cannot_be_demoted(self):
        """beyond: last owner. Another member is made owner first; then the first owner may step down."""

        def change(name, role):
            response = self.client.post(f"/studies/{self.study_id}/members", follow_redirects=True,
                                        data={"_csrf": self.token, "username": name, "role": role})
            return text_of(response.get_data(as_text=True))

        def role(name):
            with self.db.session() as session:
                return auth.role_of(session, self.study_id, auth.find_user(session, name))

        for lower in ["uploader", "viewer"]:
            self.assert_shown(change("owner", lower), "owner is the only owner of this study")
            self.assertEqual(role("owner"), "owner")
        self.assert_shown(change("uploader", "owner"), "uploader is now owner of this study.")
        self.assert_shown(change("owner", "viewer"), "owner is now viewer of this study.")
        self.assertEqual((role("owner"), role("uploader")), ("viewer", "owner"))

    def test_a_too_large_batch_or_settings_upload_is_not_called_a_failed_analysis(self):
        with patch.dict(web.app.config, {"MAX_CONTENT_LENGTH": 1000}):
            for address in [f"/studies/{self.study_id}/batches/new", f"/studies/{self.study_id}/settings"]:
                response = self.client.post(address, data={"_csrf": self.token, "section": "nextstrain",
                                                           "included_file": (io.BytesIO(b"x" * 5000), "ids.txt")},
                                            content_type="multipart/form-data")
                page = response.get_data(as_text=True)
                self.assertEqual(response.status_code, 413, address)
                self.assertIn("<h1>Upload too large</h1>", page)
                self.assertNotIn("Analysis could not be completed", page)

    def test_the_batch_form_offers_gzip_files_and_the_settings_grid_cells_are_top_aligned(self):
        page = self.client.get(f"/studies/{self.study_id}/batches/new").get_data(as_text=True)
        accepts = re.findall(r'type="file"[^>]*accept="([^"]*)"', page)
        self.assertGreaterEqual(len(accepts), 11)
        for accept in accepts:
            self.assertIn(".gz", accept.split(","), accept)
        settings = self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
        self.assertIn('<link rel="stylesheet" href="/static/app/app.css">', settings)  # rules: frontend/src/styles/
        self.assertIn(".field-grid > label { align-content: start; }", stylesheet_source())


class CodeVersionTest(unittest.TestCase):
    """Review batch 2, row D7: the recorded code version says when the working tree differs from its commit."""

    def setUp(self):
        from studies import config
        self.config = config
        config.git_version.cache_clear()
        self.addCleanup(config.git_version.cache_clear)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in ("APP_VERSION", "RENDER_GIT_COMMIT", "SOURCE_COMMIT"):
            os.environ.pop(name, None)

    def git(self, status):
        """A stand-in for git: HEAD is 108a410 and `git status --porcelain` prints `status`."""

        calls = []

        def run(arguments, **options):
            calls.append(arguments)
            output = "108a410\n" if "rev-parse" in arguments else status
            return subprocess.CompletedProcess(arguments, 0, stdout=output, stderr="")

        return calls, patch("studies.config.subprocess.run", side_effect=run)

    def test_d7_a_modified_working_tree_is_marked_and_git_is_asked_once(self):
        calls, fake = self.git(" M app.py\n?? studies/inputs.py\n")
        with fake:
            self.assertEqual(self.config.code_version(), "108a410+uncommitted")
            self.assertEqual(self.config.code_version(), "108a410+uncommitted")
        self.assertEqual(len(calls), 2)  # rev-parse and status, once per process

    def test_g12_a_retention_default_that_is_not_a_whole_number_of_days_is_ignored_with_a_warning(self):
        for value, expected in [("400", 400), (" 30 ", 30), ("", None)]:
            with patch.dict(os.environ, {"STUDY_RETENTION_DAYS": value}):
                self.assertEqual(self.config.settings()["default_retention_days"], expected, value)
        for value in ["0", "²", "٣٠", "-5", "12.5", "ten"]:
            with patch.dict(os.environ, {"STUDY_RETENTION_DAYS": value}), \
                    self.assertLogs("studies.config", "WARNING") as logged:
                self.assertIsNone(self.config.settings()["default_retention_days"], value)
            self.assertIn("STUDY_RETENTION_DAYS", logged.output[0])

    def test_g2_git_takes_no_optional_lock_and_an_unchecked_tree_is_said(self):
        calls, fake = self.git("")
        with fake:
            self.config.code_version()
        self.assertTrue(all("--no-optional-locks" in arguments for arguments in calls), calls)
        for failure in (subprocess.TimeoutExpired("git", 10), OSError("git")):
            self.config.git_version.cache_clear()

            def run(arguments, failure=failure, **options):
                if "status" in arguments:
                    raise failure
                return subprocess.CompletedProcess(arguments, 0, stdout="108a410\n", stderr="")

            with patch("studies.config.subprocess.run", side_effect=run):
                self.assertEqual(self.config.code_version(), "108a410+unchecked")
        self.config.git_version.cache_clear()
        failed = subprocess.CompletedProcess(["git"], 128, stdout="", stderr="fatal")
        with patch("studies.config.subprocess.run", side_effect=lambda arguments, **options: (
                subprocess.CompletedProcess(arguments, 0, stdout="108a410\n", stderr="")
                if "rev-parse" in arguments else failed)):
            self.assertEqual(self.config.code_version(), "108a410+unchecked")

    def test_d7_a_clean_tree_a_missing_git_and_a_configured_version(self):
        with self.git("")[1]:
            self.assertEqual(self.config.code_version(), "108a410")
        self.config.git_version.cache_clear()
        with patch("studies.config.subprocess.run", side_effect=FileNotFoundError("git")):
            self.assertEqual(self.config.code_version(), "unknown")
        with patch.dict(os.environ, {"APP_VERSION": "release-7"}):
            self.assertEqual(self.config.code_version(), "release-7")


# ---------------------------------------------------------------------------------------------
# Verification round, area G: access and command line (.claude/specs/review/FIX_PLAN_3.md)
# ---------------------------------------------------------------------------------------------

class AccessRobustness3Test(WebCase):
    main = CommandLineTest.main
    path = CommandLineTest.path
    settings = AccessRobustnessTest.settings

    def test_g3_an_address_that_cannot_be_a_link_is_refused_by_one_rule_never_a_server_error(self):
        message = ("Not saved. The dataset address cannot be used as a link: it must be at most 500 characters, "
                   "without spaces, backslashes or control characters, and readable as an address.")
        hidden = ("Collaborator's Nextstrain dataset: the configured link cannot be used as an address (it is too long, "
                  "holds a space, a backslash or a control character, or cannot be read), so it is not shown.")
        for address in ["https://[abc/x", "https://evil.example\\.nextstrain.org/x", "https://nextstrain.org/a b",
                        "https://nextstrain.org/a\tb", "https://nextstrain.org/a\x07b", "https://nextstrain.org:x/a",
                        "https://nextstrain.org/" + "d" * 480]:
            status, page = self.settings(section="nextstrain", url=address)
            self.assertEqual(status, 200, address)
            self.assert_shown(page, message)
            with patch.dict(os.environ, {"NEXTSTRAIN_DATASET_URL": address}):
                self.assertEqual(nextstrain_link(), {"configured": False, "url": None, "text": hidden}, address)
        with self.db.session() as session:
            self.assertIsNone(session.get(Study, self.study_id).nextstrain)
        self.assert_shown(self.settings(section="nextstrain", url=DATASET)[1], "The Nextstrain connection was saved")

    def test_g7_a_saved_study_address_with_a_user_name_or_password_is_not_shown(self):
        from studies.state import study_nextstrain
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        with self.db.session() as session:  # saved before the rule existed
            session.get(Study, self.study_id).nextstrain = {"url": "https://alice:s3cret@nextstrain.org/groups/lab/x",
                                                            "updated_at": "2026-11-01T00:00:00+00:00"}
        with self.db.session() as session:
            link = study_nextstrain(session.get(Study, self.study_id), pd.DataFrame({"Sample_Kind": []}))
        self.assertEqual((link["configured"], link["url"]), (False, None))
        self.assertEqual(link["text"], "Study's Nextstrain dataset: the saved link contains a user name or password, "
                                       "so it is not shown. The study owner can replace it on the study's settings page.")
        self.assert_not_shown(text_of(self.study_page()), "s3cret")
        self.assert_shown(self.settings(section="nextstrain", url=DATASET)[1], "The Nextstrain connection was saved")
        with self.db.session() as session:
            self.assertEqual(session.get(Study, self.study_id).nextstrain["url"], DATASET)

    def test_g4_committing_on_an_archived_study_is_refused_before_the_import_and_the_batch_stays_staged(self):
        _, staged = self.stage("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        self.client.post(f"/studies/{self.study_id}/archive", data={"_csrf": self.token})
        self.assert_shown(text_of(self.commit(staged)), auth.ARCHIVED_REFUSAL)
        with self.db.session() as session:
            self.assertEqual(session.get(ImportBatch, staged).status, "staged")

    def test_g5_an_owner_whose_account_is_deactivated_does_not_count_as_another_owner(self):
        with self.db.session() as session:
            uploader = auth.find_user(session, "uploader")
            membership = session.scalars(select(auth.Membership).where(auth.Membership.user_id == uploader.id)).one()
            membership.role, uploader.active = "owner", False
        response = self.client.post(f"/studies/{self.study_id}/members", follow_redirects=True,
                                    data={"_csrf": self.token, "username": "owner", "role": "viewer"})
        self.assert_shown(text_of(response.get_data(as_text=True)), "owner is the only owner of this study")
        with self.db.session() as session:
            self.assertEqual(auth.role_of(session, self.study_id, auth.find_user(session, "owner")), "owner")

    def test_g6_archiving_an_archived_study_keeps_the_recorded_time(self):
        self.client.post(f"/studies/{self.study_id}/archive", data={"_csrf": self.token})
        with self.db.session() as session:
            first = session.get(Study, self.study_id).archived_at
        again = self.client.post(f"/studies/{self.study_id}/archive", data={"_csrf": self.token},
                                 follow_redirects=True)
        self.assert_shown(text_of(again.get_data(as_text=True)), "The study is already archived; nothing changed.")
        with self.db.session() as session:
            self.assertEqual(session.get(Study, self.study_id).archived_at, first)

    def test_g8_a_replaced_file_number_that_is_not_ascii_digits_is_ignored(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        for value in ["²", "١٢"]:
            form = {"_csrf": self.token, "source_namespace": SOURCE, "batch_key": f"swap-{len(value)}{ord(value[0])}",
                    "source_snapshot": "2027-03-02", "mode": "delta", "scientific_mode": "replace",
                    "note": "wrong file", "replaces": value,
                    "file_fasta": (io.BytesIO(data(COHORT_FILES["file_fasta"][0])), "isolates_v2.fasta")}
            response = self.client.post(f"/studies/{self.study_id}/batches/new", data=form, follow_redirects=True,
                                        content_type="multipart/form-data")
            page = text_of(response.get_data(as_text=True))
            self.assertEqual(response.status_code, 200, value)
            self.assert_not_shown(page, "invalid literal", "base 10")
            self.assert_shown(page, "Select the earlier file(s) this batch replaces")

    def refused(self, *arguments):
        """The sentence a command exits with (exit status 1: sys.exit with a text)."""

        with self.assertRaises(SystemExit) as raised:
            self.main(*arguments)
        self.assertIsInstance(raised.exception.code, str, arguments)
        return raised.exception.code

    def signs_in(self, name, password=None):
        client = web.app.test_client()
        page = client.get("/studies/login").get_data(as_text=True)
        token = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        return client.post("/studies/login", data={"username": name, "password": password or PASSWORD,
                                                   "_csrf": token}).status_code == 302

    def test_g10_command_line_mistakes_end_with_one_sentence_never_a_traceback(self):
        study, big = str(self.study_id), "9" * 20
        with patch("manage_studies.getpass.getpass", return_value="short"):
            self.assertEqual(self.refused("create-user", "newcomer"), "Use a password of at least 10 characters.")
        self.assertEqual(self.refused("create-user", "owner"), "A user named owner already exists.")
        self.assertEqual(self.refused("add-member", study, "viewer", "viewer"), f"viewer is already viewer of study {study}.")
        self.assertEqual(self.refused("add-member", study, "nobody", "viewer"), "No user named nobody.")
        self.assertEqual(self.refused("add-member", "999", "outsider", "viewer"), "No study numbered 999.")
        self.assertEqual(self.refused("add-member", big, "outsider", "viewer"), f"No study numbered {big}.")
        self.assertEqual(self.refused("inputs", big), f"No study numbered {big}.")
        self.assertEqual(self.refused("inputs", study, "--revision", big), f"Study {study} has no revision {big}.")
        self.assertEqual(self.refused("analyze", study, "--user", "owner", "--revision", big),
                         f"Study {study} has no revision {big}.")
        self.assertEqual(self.refused("analyze", big, "--user", "owner"), f"No study numbered {big}.")
        code, output = self.main("import-batch", study, "--user", "owner", "--source", SOURCE, "--key", "swap-1",
                                 "--snapshot", "2027-03-02", "--scientific-mode", "replace", "--note", "wrong file",
                                 "--replace", big, "--role", "fasta=" + self.path("one.fasta", ">S1\nACGT\n"))
        self.assertEqual(code, 1, output)  # a file number nothing holds: refused in the preview, as any other
        # The last owner rule of the web form.
        self.assertEqual(self.refused("add-member", study, "owner", "viewer"),
                         f"owner is the only owner of study {study}. Make another member owner first; a study always "
                         "keeps at least one owner.")
        self.assertEqual(self.main("add-member", study, "viewer", "uploader"),
                         (0, f"viewer is now uploader of study {study}.\n"))
        with self.db.session() as session:
            self.assertEqual(auth.role_of(session, self.study_id, auth.find_user(session, "viewer")), "uploader")

    def test_g10_deactivate_reactivate_and_set_password(self):
        study = str(self.study_id)
        self.assertEqual(self.refused("deactivate-user", "owner"),
                         f"owner is the only active owner of study {study}. Make another member owner first; a study "
                         "always keeps at least one owner.")
        self.assertEqual(self.refused("deactivate-user", "nobody"), "No user named nobody.")
        viewer, _ = self.login("viewer")
        self.assertEqual(viewer.get(f"/studies/{study}").status_code, 200)
        self.assertEqual(self.main("deactivate-user", "viewer"),
                         (0, "viewer is deactivated: the account can no longer sign in, and an open session ends at its "
                             "next request.\n"))
        self.assertFalse(self.signs_in("viewer"))
        self.assertNotEqual(viewer.get(f"/studies/{study}").status_code, 200)  # the open session ended
        self.assertEqual(self.main("deactivate-user", "viewer"), (0, "viewer is already deactivated; nothing changed.\n"))
        self.assertEqual(self.main("reactivate-user", "viewer"), (0, "viewer is active again and can sign in.\n"))
        self.assertTrue(self.signs_in("viewer"))
        with patch("manage_studies.getpass.getpass", return_value="tiny"):
            self.assertEqual(self.refused("set-password", "viewer"), "Use a password of at least 10 characters.")
        with patch("manage_studies.getpass.getpass", return_value="a-new-long-passphrase"):
            self.assertEqual(self.main("set-password", "viewer"),
                             (0, "The password of viewer was changed; every open sign-in of viewer has ended.\n"))
        self.assertFalse(self.signs_in("viewer"))
        self.assertTrue(self.signs_in("viewer", "a-new-long-passphrase"))
        # Once another member is owner, the first owner may be deactivated (an archived study does not count).
        self.main("add-member", study, "uploader", "owner")
        self.assertEqual(self.main("deactivate-user", "owner")[0], 0)


class AccessRobustness4Test(WebCase):
    """Fix plan 4, area T: access and command line (each test reproduces one finding)."""

    main = CommandLineTest.main
    path = CommandLineTest.path
    refused = AccessRobustness3Test.refused
    settings = AccessRobustnessTest.settings

    def count(self, model):
        with self.db.session() as session:
            return session.scalar(select(func.count()).select_from(model))

    def test_t4_a_retention_default_beyond_the_forms_maximum_is_ignored_and_create_study_works(self):
        for value in ["36501", "9" * 23]:
            with patch.dict(os.environ, {"STUDY_RETENTION_DAYS": value}), \
                    self.assertLogs("studies.config", "WARNING") as logged:
                code, output = self.main("create-study", "Long kept " + value[:3], "--owner", "owner")
            self.assertEqual(code, 0, output)
            self.assertIn("STUDY_RETENTION_DAYS", logged.output[0])
            self.assertIn("from 1 to 36,500", logged.output[0])
            study_id = int(re.search(r"Created study (\d+)", output).group(1))
            with self.db.session() as session:
                self.assertIsNone(session.get(Study, study_id).retention_days)
        with patch.dict(os.environ, {"STUDY_RETENTION_DAYS": "36500"}):
            code, output = self.main("create-study", "Longest kept", "--owner", "owner")
        with self.db.session() as session:
            self.assertEqual(session.get(Study, int(re.search(r"Created study (\d+)", output).group(1)))
                             .retention_days, 36500)

    def test_t5_a_deactivated_account_cannot_own_a_new_study_or_import(self):
        self.assertEqual(self.main("deactivate-user", "uploader")[0], 0)
        studies, batches = self.count(Study), self.count(ImportBatch)
        refusal = "uploader is deactivated; reactivate the account first."
        self.assertEqual(self.refused("create-study", "S4", "--owner", "uploader"), refusal)
        self.assertEqual(self.refused("import-batch", str(self.study_id), "--user", "uploader", "--source", SOURCE,
                                      "--key", "late-1", "--snapshot", "2027-03-02",
                                      self.path("week.csv", COHORT)), refusal)
        self.assertEqual((self.count(Study), self.count(ImportBatch)), (studies, batches))  # nothing written
        self.assertEqual(self.main("reactivate-user", "uploader")[0], 0)
        self.assertEqual(self.main("create-study", "S4", "--owner", "uploader")[0], 0)

    def test_t6_an_https_address_with_a_port_and_no_host_name_is_refused(self):
        status, page = self.settings(section="nextstrain", url="https://:443/x")
        self.assertEqual(status, 200)
        self.assert_shown(page, "The dataset address must be a complete https:// address.")
        with patch.dict(os.environ, {"NEXTSTRAIN_DATASET_URL": "https://:443/x"}):
            self.assertEqual(nextstrain_link()["url"], None)
        with self.db.session() as session:
            self.assertIsNone(session.get(Study, self.study_id).nextstrain)


class SimulatedDownloadNameTest(CreatedStudyCase):
    """G16: every file downloaded from a run of simulated records is named SIMULATED_ (content unchanged)."""

    def name_of(self, response):
        self.assertEqual(response.status_code, 200)
        return re.search(r"filename=\"?([^\";]+)", response.headers["Content-Disposition"]).group(1)

    def study_names(self, study_id):
        """Download names of the overview export, every retained result, report and input file, and a run's file."""

        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES, study_id=study_id)
        page = self.analyze(study_id)
        names = {"overview": self.name_of(self.client.get(self.overview_link(page, "Overview (CSV)")))}
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        for name in ("surveillance_overview.csv", "analysis_results.xlsx"):
            names[name] = self.name_of(self.client.get(f"/results/{download_id}/{name}"))
        with self.db.session() as session:
            artifacts = session.execute(select(Artifact.id, Artifact.kind, Artifact.filename)
                                        .where(Artifact.study_id == study_id, Artifact.kind != "analysis_snapshot")).all()
        for artifact_id, kind, filename in artifacts:
            got = self.name_of(self.client.get(f"/studies/{study_id}/files/{artifact_id}"))
            names.setdefault(kind, set()).add((Path(filename).name, got))
        return names

    def test_g16_a_simulated_study_names_its_result_report_and_overview_downloads(self):
        names = self.study_names(self.create_study("Simulated harbor cohort", synthetic="on"))
        self.assertEqual(names["overview"], "SIMULATED_surveillance_overview.csv")
        self.assertEqual(names["surveillance_overview.csv"], "SIMULATED_surveillance_overview.csv")
        self.assertEqual(names["analysis_results.xlsx"], "SIMULATED_analysis_results.xlsx")
        for kind in ("result_file", "report_file"):
            self.assertTrue(names[kind], kind)
            for filename, got in names[kind]:
                self.assertEqual(got, "SIMULATED_" + filename, kind)
        for filename, got in names["upload"]:  # the uploaded inputs keep their names
            self.assertEqual(got, filename)

    def test_g16_a_real_study_keeps_its_download_names(self):
        names = self.study_names(self.create_study("Real harbor cohort"))
        self.assertEqual(names["overview"], "surveillance_overview.csv")
        self.assertEqual(names["analysis_results.xlsx"], "analysis_results.xlsx")
        for kind in ("result_file", "report_file", "upload"):
            for filename, got in names[kind]:
                self.assertEqual(got, filename, kind)

    def test_t3_a_study_labeled_simulated_after_a_run_names_its_open_result_links_at_once(self):
        study_id = self.create_study("Real cohort labeled later")
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES, study_id=study_id)
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", self.analyze(study_id)).group(1)
        link = f"/results/{download_id}/surveillance_overview.csv"
        self.assertEqual(self.name_of(self.client.get(link)), "surveillance_overview.csv")
        self.assertEqual(self.client.post(f"/studies/{study_id}/synthetic", data={"_csrf": self.token}).status_code,
                         302)
        # No visit to the study page in between: the open links are renamed by the label itself.
        self.assertEqual(self.name_of(self.client.get(link)), "SIMULATED_surveillance_overview.csv")
        self.assertEqual(self.name_of(self.client.get(f"/results/{download_id}/analysis_report.pdf")),
                         "SIMULATED_analysis_report.pdf")

    def test_g16_a_one_off_run_of_the_synthetic_example_names_its_downloads(self):
        import test_surveillance_overview as overview_tests  # a module, so its test classes are not collected here
        client = web.app.test_client()
        aligner = patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(overview_tests.EXAMPLE_REFERENCE))
        with aligner, redirect_stdout(io.StringIO()):
            _, page = overview_tests.run_example(client, "run_surveillance_example")
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        for name in ("surveillance_overview.csv", "analysis_results.xlsx", "analysis_results.xlsx"):
            self.assertEqual(self.name_of(client.get(f"/results/{download_id}/{name}")), "SIMULATED_" + name)
        example = client.get("/examples/synthetic_pooled_snvs.csv")  # an input example keeps its name
        self.assertEqual(self.name_of(example), "synthetic_pooled_snvs.csv")

    def test_t7b_the_legacy_pages_name_the_download_of_the_bundled_example_simulated(self):
        client = web.app.test_client()
        for page, name in [("/environmental", "environmental_measurements_organized.csv"),
                           ("/wastewater-data", "wastewater_measurements_organized.csv")]:
            text = client.post(page, data={"run_example": "yes"}).get_data(as_text=True)
            link = re.search(r'href="([^"]*/download/[A-Za-z0-9_-]+)"', text).group(1)
            self.assertEqual(self.name_of(client.get(link)), "SIMULATED_" + name)
            upload = (io.BytesIO(web.SYNTHETIC_ENVIRONMENTAL_FILE.read_bytes()), "measurements.csv")
            text = client.post(page, data={"measurement_file": upload},
                               content_type="multipart/form-data").get_data(as_text=True)
            link = re.search(r'href="([^"]*/download/[A-Za-z0-9_-]+)"', text).group(1)
            self.assertEqual(self.name_of(client.get(link)), name)  # an uploaded file keeps the plain name

    def test_t7c_the_charts_of_a_simulated_run_save_their_images_under_a_simulated_name(self):
        import test_surveillance_overview as overview_tests
        client = web.app.test_client()
        aligner = patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(overview_tests.EXAMPLE_REFERENCE))
        with aligner, redirect_stdout(io.StringIO()):
            _, page = overview_tests.run_example(client, "run_surveillance_example")
        charts = re.findall(r'<div class="ichart[^"]*"[^>]*>', page)
        self.assertTrue(charts)
        for chart in charts:
            self.assertIn('data-simulated="yes"', chart)
        real = self.create_study("Real harbor cohort")
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES, study_id=real)
        self.assertNotIn("data-simulated", self.analyze(real))
        # The browser's chart downloads are named by frontend/src/charts/export.ts (since build step 4).
        export = (Path(web.__file__).parent / "frontend" / "src" / "charts" / "export.ts").read_text(encoding="utf-8")
        self.assertIn("document.querySelector('.ichart[data-simulated]') ? 'SIMULATED_' : ''", export)

    def test_t7a_the_enrichment_downloads_of_a_simulated_example_run_are_named_simulated(self):
        import literature_view
        import test_surveillance_overview as overview_tests
        client = web.app.test_client()
        literature_view.SESSIONS.clear()
        aligner = patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(overview_tests.EXAMPLE_REFERENCE))
        with aligner, redirect_stdout(io.StringIO()):
            overview_tests.run_example(client, "run_surveillance_example")  # not the literature example
        (token, session), = literature_view.SESSIONS.items()
        self.assertFalse(session["synthetic"])  # the enrichment page itself does not call it the literature example
        session["run"]["state"] = "finished"
        page = client.get(f"/literature/session/{token}").get_data(as_text=True)
        download_id, name = re.search(r"/results/([A-Za-z0-9_-]+)/(literature_[A-Za-z0-9_.-]+)", page).groups()
        self.assertEqual(self.name_of(client.get(f"/results/{download_id}/{name}")), "SIMULATED_" + name)


class AccessRobustness5Test(WebCase):
    """Fix plan 5, area B: a retention period with thousands of digits is an invalid value, not an exception."""

    main = CommandLineTest.main
    settings = AccessRobustnessTest.settings

    def test_b3_a_retention_period_of_5000_digits_is_ignored_or_refused_like_any_other(self):
        value = "9" * 5000
        with patch.dict(os.environ, {"STUDY_RETENTION_DAYS": value}), \
                self.assertLogs("studies.config", "WARNING") as logged:
            code, output = self.main("create-study", "Very long kept", "--owner", "owner")
        self.assertEqual(code, 0, output)
        self.assertIn("from 1 to 36,500", logged.output[0])
        with self.db.session() as session:
            before = session.get(Study, self.study_id).retention_days
        status, page = self.settings(section="retention", retention_days=value)
        self.assertEqual(status, 200)
        self.assert_shown(page, "Not saved. The retention period is a whole number of days from 1 to 36,500")
        with self.db.session() as session:
            self.assertEqual(session.get(Study, self.study_id).retention_days, before)


if __name__ == "__main__":
    unittest.main()
