"""Usability and performance pass (2026-11-30): file recognition, upload choices, chart text, downloads,
stage reporting, and the two measured speed-ups (worksheet reuse, batched heatmap cells).

The calculations are unchanged and tested elsewhere; these tests pin the new presentation rules and check
that the speed-ups return exactly what the slower code returned.
"""

import io
import os
import re
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

import numpy as np
import openpyxl
import pandas as pd

from app import STAGED, app, contents_summary, count_words, file_label, file_question
from genomics.file_formats import FASTA_KIND, TABLE_KIND
from genomics import excel_tables, figures, longitudinal_figures, progress
from genomics.report_exports import build_workbook

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
REFERENCE = EXAMPLES / "annotation" / "NC_045512.2.fasta"
METADATA = EXAMPLES / "integrated" / "synthetic_individual_metadata.csv"


def upload(client, data):
    return client.post("/review", data=data, content_type="multipart/form-data").get_data(as_text=True)


class FileRecognitionTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(STAGED.clear)
        self.client = app.test_client()

    def test_contents_summary_comes_from_the_file(self):
        self.assertEqual(contents_summary({"kind": TABLE_KIND, "records": 7973, "ids": ["S"] * 52}, "snv"),
                         "7,973 rows · 52 sample IDs")
        self.assertEqual(contents_summary({"kind": FASTA_KIND, "records": 1, "lengths": [29903]}, "reference"),
                         "1 sequence · 29,903 bases")
        self.assertEqual(contents_summary({"kind": FASTA_KIND, "records": 5, "lengths": [10] * 5}, "fasta"),
                         "5 sequences")

    def test_recognized_files_have_no_role_column_or_routine_dropdown(self):
        page = upload(self.client, {"intended_mode": "auto",
                                    "files": [(io.BytesIO((EXAMPLES / "integrated" / "synthetic_pooled_snvs.csv")
                                                          .read_bytes()), "synthetic_pooled_snvs.csv")]})
        self.assertIn("<th>File</th><th>Detected data</th><th>Contents</th>", page)
        self.assertNotIn("<th>Role</th>", page)
        self.assertNotIn("Your choice", page)
        self.assertNotIn("uploaded as:", page)
        self.assertIn("Pooled variant table", page)
        # The correction stays available inside the file's details.
        self.assertIn("Wrong type? Use this file as", page)

    def test_an_ambiguous_file_gets_a_specific_question_and_is_not_guessed(self):
        page = upload(self.client, {"intended_mode": "auto",
                                    "files": [(io.BytesIO(REFERENCE.read_bytes()), REFERENCE.name)]})
        self.assertIn("One sequence: is it the reference genome or one individual sequence?", page)
        self.assertIn('<option value="" selected>Choose…</option>', page)
        self.assertIn("Run analysis</button>", page)
        self.assertIn("disabled>Run analysis", page)

    def test_a_conflicting_upload_field_asks_in_plain_language(self):
        info = {"role_status": "conflict", "candidates": ["metadata"], "declared_role": "reference"}
        self.assertEqual(file_question(info, None), "Uploaded as reference genome, but the contents look like "
                                                    "sample metadata (individual sequences). What does it contain?")
        self.assertEqual(file_question({"role_status": "clear", "candidates": ["snv"]}, "snv"), "")


class UploadPageTest(unittest.TestCase):
    def test_one_compact_selector_with_auto_detect_first(self):
        page = app.test_client().get("/").get_data(as_text=True)
        self.assertIn("Upload your data", page)
        self.assertIn("We’ll identify your files and show which analyses they support.", page)
        for name in ["Auto-detect", "Individual sequences", "Pooled data", "Both"]:
            self.assertIn(f"<span>{name}</span>", page)
        self.assertIn('value="auto" checked', page)
        self.assertNotIn("mode-card", page)
        self.assertNotIn("mini-flow", page)
        self.assertIn("Up to 20 files, 10 MB in total.", page)
        # The storage sentence is true in both configurations (saved studies do keep records when enabled).
        with patch("study_views.enabled", return_value=(False, "switched off for this test")):
            without_studies = app.test_client().get("/").get_data(as_text=True)
        self.assertIn("Public or de-identified research data only. No accounts or permanent storage.", without_studies)
        with patch("study_views.enabled", return_value=(True, "")):
            with_studies = app.test_client().get("/").get_data(as_text=True)
        self.assertIn("Public or de-identified research data only. Analyses started on this page need no account and "
                      "have no permanent storage; only a saved study keeps its records.", with_studies)
        self.assertNotIn("No accounts or permanent storage.", with_studies)
        self.assertIn("Find missing sample dates and locations", page)
        self.assertIn("only after you approve its cost", page)
        self.assertIn("See an example dashboard", page)  # design A step 6 (was "Try an example")
        self.assertIn("Simulated data", page)

    def test_the_limit_line_follows_the_configuration(self):
        with patch.dict(app.config, {"MAX_CONTENT_LENGTH": 25 * 1024 * 1024}):
            page = app.test_client().get("/").get_data(as_text=True)
        self.assertIn("Up to 20 files, 25 MB in total.", page)


def limits_line(environment=None):
    """The text of the upload page's limits line, with the given environment variables."""

    with patch.dict(os.environ, environment or {}):
        if environment is None:
            os.environ.pop("RENDER", None)  # a local run (restored when the patch ends)
        page = app.test_client().get("/").get_data(as_text=True)
    return re.search(r'<p class="help upload-limits">([^<]*)</p>', page).group(1)


class LimitsLineTest(unittest.TestCase):
    """Design A step 7: one line of server limits, from the constants; the sleep sentence only on Render."""

    LOCAL = ("Up to 20 files, 10 MB in total. One analysis at a time; uploads kept up to 30 minutes, results "
             "up to 10 minutes, sometimes less.")
    SLEEP = " This free server sleeps when idle, so the first page can take about a minute."

    def test_the_limits_line_locally_has_no_sleep_sentence(self):
        self.assertEqual(limits_line(), self.LOCAL)

    def test_on_render_the_sleep_sentence_follows(self):
        # The same check studies/config.py uses for Render: the RENDER variable is set.
        self.assertEqual(limits_line({"RENDER": "true"}), self.LOCAL + self.SLEEP)
        self.assertEqual(limits_line({"RENDER": ""}), self.LOCAL)

    def test_the_minutes_follow_the_constants(self):
        import app as app_module
        with patch.object(app_module, "STAGED_SECONDS", 3600), patch.object(app_module, "RESULT_DOWNLOAD_SECONDS", 300):
            line = limits_line()
        self.assertIn("uploads kept up to 60 minutes, results up to 5 minutes, sometimes less.", line)

    def test_the_results_wording_is_the_results_page_wording(self):
        # Ruling (f): no third wording for how long results are kept.
        template = (Path(__file__).resolve().parent.parent / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertIn("results remain available for up to 10 minutes, sometimes less.", template)
        self.assertIn("results up to 10 minutes, sometimes less.", limits_line())


class UploadPageSafetyTest(unittest.TestCase):
    """Design A section 3: the upload page keeps its scripts, its policy header and its length."""

    # Measured on the tree before group A (2026-12-07): four <script nonce=...> tags and this policy.
    # Frontend increment 1c (2026-12-08) adds one, the appearance init script /static/app/theme-init.js: a file
    # of this application, first in <head>, with the nonce as its first attribute like the other four.
    # Frontend increment 1d (2026-12-08) adds one more, /static/app/app.js (type="module", in <head>, nonce
    # first): the application script that draws the appearance control in the header.
    SCRIPT_TAGS = 6
    POLICY = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' "
              "'nonce-X'; connect-src 'self'; form-action 'self'; base-uri 'none'; object-src 'none'; "
              "frame-ancestors 'none'")

    def test_no_new_script_no_inline_event_no_external_address_and_the_same_policy(self):
        response = app.test_client().get("/")
        page = response.get_data(as_text=True)
        self.assertEqual(len(re.findall(r"<script nonce=", page)), self.SCRIPT_TAGS)
        self.assertEqual(len(re.findall(r"<script", page)), self.SCRIPT_TAGS)
        self.assertIsNone(re.search(r"\son[a-z]+=", page))
        self.assertIsNone(re.search(r'(?:src|href|action)="(?:https?:)?//', page))
        policy = re.sub(r"'nonce-[^']+'", "'nonce-X'", response.headers["Content-Security-Policy"])
        self.assertEqual(policy, self.POLICY)

    def test_the_upload_page_is_not_longer_than_before_group_a(self):
        # Ruling (g): visible words of GET / (Auto-detect; a closed disclosure counts as its title only; hidden
        # elements, scripts and <noscript> do not count) were 218 on the tree before group A (2026-12-07).
        # Frontend increment 2 (2026-12-09; RULINGS F16 R4): the three ceilings of this class are each exactly
        # 3 higher than before (218, 198, 221). The three words are the skip link "Skip to content", the first
        # link of every page; the frontend overhaul adds no other word to this page. Measured before and after:
        # 206, 198, 221 and 209, 201, 224.
        self.assertLessEqual(upload_page_words(), 218 + 3)

    def test_on_render_the_upload_page_is_not_longer_than_before_group_a(self):
        # Repair review M-1: on Render the sleep sentence (ruling e) is shown, so it is measured there too. Measured
        # on the tree before group A with RENDER set: 195 words with saved studies off (as on a host where they are
        # not set up) and 218 with them on (no sentence there depended on RENDER).
        # Ruling (g) as amended by the coordinator on 2026-12-07: on Render the page may be 3 words longer than
        # before (198 and 221). It carries the 15-word sleep sentence and keeps the help "Select all files at
        # once.", which the repair had cut to pay for that sentence.
        with patch("study_views.enabled", return_value=(False, "not set up on this host")):
            self.assertLessEqual(upload_page_words({"RENDER": "true"}), 198 + 3)  # + "Skip to content"
        with patch("study_views.enabled", return_value=(True, None)):
            self.assertLessEqual(upload_page_words({"RENDER": "true"}), 221 + 3)  # + "Skip to content"

    def test_the_file_box_says_to_select_all_files_at_once(self):
        # A second choice in a browser's file box replaces the first, so the page says to choose them together.
        page = app.test_client().get("/").get_data(as_text=True)
        self.assertIn('<p class="help">Select all files at once.</p>', page)


def upload_page_words(environment=None):
    """Visible words of GET / (Auto-detect) with the given environment variables (none: RENDER unset)."""

    with patch.dict(os.environ, environment or {}):
        if environment is None:
            os.environ.pop("RENDER", None)
        page = app.test_client().get("/").get_data(as_text=True)
    counter = VisibleWords()
    counter.feed(page)
    return counter.words


class VisibleWords(HTMLParser):
    """Counts the words a reader sees: not in hidden elements, and inside a closed <details> only in its summary."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.stack, self.words = [], 0  # stack of (tag, hidden, closed details)

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            names = dict(attrs)
            hidden = tag in {"script", "style", "noscript", "template"} or "hidden" in names
            self.stack.append((tag, hidden, tag == "details" and "open" not in names))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        tags = [tag for tag, _, _ in self.stack]
        if any(hidden for _, hidden, _ in self.stack):
            return
        if any(closed and tags[index + 1:index + 2] != ["summary"] for index, (_, _, closed) in enumerate(self.stack)):
            return
        self.words += len(data.split())


class ChartTextTest(unittest.TestCase):
    ROW = {"Status": "Fitted", "Variant_Key": "NC_045512.2:14408:C>T", "Change_Category": "No supported change",
           "Slope_Log_Odds_Per_30_Days": 0.003, "Slope_CI_Lower": -0.821, "Slope_CI_Upper": 0.828,
           "Fitted_Change_Percentage_Points": 0.0, "Q_Value_BH": 0.993}

    def test_takeaway_and_reading_note(self):
        caption = longitudinal_figures.caption(self.ROW, None, unknown=True)
        self.assertEqual(caption, "14408:C>T: No statistically supported change over time (adjusted p = 0.993). "
                                  "Point bars show read-sampling uncertainty; shaded bands are model confidence "
                                  "bands. Crosses mean unknown, not 0%.")
        self.assertNotIn("Crosses", longitudinal_figures.caption(self.ROW, None, unknown=False))
        tiny = {**self.ROW, "Change_Category": "Decreasing", "Q_Value_BH": 1.12e-17}
        self.assertTrue(longitudinal_figures.caption(tiny, None).startswith(
            "14408:C>T: Statistically supported decrease over time (adjusted p < 0.001)."))

    def test_numbers_and_method_move_to_the_details(self):
        details = longitudinal_figures.caption_details(None, self.ROW)
        for text in ["Slope +0.003 log-odds per 30 days", "95% CI -0.821 to +0.828", "+0.0 percentage points",
                     "Benjamini-Hochberg", "drawn only within the observed dates"]:
            self.assertIn(text, details)
        self.assertNotIn("slope", longitudinal_figures.caption(self.ROW, None).lower())


class DownloadTest(unittest.TestCase):
    def test_labels_name_the_format(self):
        self.assertEqual(file_label("pooled_variants_with_qc.csv"), "Variants after quality control (CSV)")
        self.assertEqual(file_label("variant_positions.csv"), "Variant positions (CSV)")
        self.assertEqual(file_label("heatmap.png", {"heatmap.png": "Sample-by-variant heatmap"}),
                         "Sample-by-variant heatmap (PNG)")
        self.assertEqual(count_words(2), "two")

    def test_workbook_now_includes_the_changes_over_time_results(self):
        table = pd.DataFrame({"Variant_Key": ["R:1:A>G"], "Change_Category": ["No supported change"]})
        content, _ = build_workbook({"longitudinal_model_results.csv": table},
                                    {"findings": [], "notes": {}, "readiness": [], "labels": {}})
        self.assertIn("Changes over time", openpyxl.load_workbook(io.BytesIO(content), read_only=True).sheetnames)


class ProgressTest(unittest.TestCase):
    def test_stages_are_reported_for_a_tracked_run_only(self):
        progress.stage("ignored")  # no tracked run: nothing happens
        token = progress.track("test-progress-1")
        progress.stage("Fitting changes-over-time models")
        self.assertEqual(progress.snapshot("test-progress-1")["stage"], "Fitting changes-over-time models")
        progress.finish(token)
        self.assertTrue(progress.snapshot("test-progress-1")["done"])
        response = app.test_client().get("/progress/test-progress-1").get_json()
        self.assertTrue(response["done"])
        self.assertIsNone(app.test_client().get("/progress/unknown-id-123").get_json()["stage"])

    def test_example_run_reports_stages(self):
        seen = []
        original = progress.stage
        client = app.test_client()
        review = client.post("/", data={"run_longitudinal_example": "1"}).get_data(as_text=True)
        token = re.search(r'name="token" value="([^"]+)"', review).group(1)
        with patch.object(progress, "stage", side_effect=lambda text: (seen.append(text), original(text))):
            client.post("/run", data={"token": token, "intended_mode": "auto", "progress_id": "example-run-1"})
        self.assertIn("Fitting changes-over-time models", seen)
        self.assertTrue(progress.snapshot("example-run-1")["done"])


class WorksheetReuseTest(unittest.TestCase):
    def setUp(self):
        excel_tables.clear_sheet_cache()
        self.addCleanup(excel_tables.clear_sheet_cache)
        folder = tempfile.mkdtemp()
        self.path = os.path.join(folder, "table.xlsx")
        self.write([["Sample", "Position", "Ref", "Alt"], ["S1", 1, "A", "G"], ["S2", 2, "C", "T"]])

    def write(self, rows):
        book = openpyxl.Workbook()
        for row in rows:
            book.active.append(row)
        book.save(self.path)

    def test_a_second_read_returns_the_same_table_without_parsing_again(self):
        first = excel_tables.read_sheet(self.path)
        with patch.object(excel_tables, "read_worksheet", side_effect=AssertionError("parsed again")):
            second = excel_tables.read_sheet(self.path)
        pd.testing.assert_frame_equal(first, second)
        self.assertEqual(first.attrs, second.attrs)

    def test_changing_a_returned_table_never_changes_the_cached_parse(self):
        first = excel_tables.read_sheet(self.path)
        first.iloc[0, 0] = "changed"
        first.attrs["sheet"] = "changed"
        again = excel_tables.read_sheet(self.path)
        self.assertEqual(again.iloc[0, 0], "S1")
        self.assertNotEqual(again.attrs["sheet"], "changed")

    def test_a_changed_file_is_read_again(self):
        excel_tables.read_sheet(self.path)
        self.write([["Sample", "Position", "Ref", "Alt"], ["S9", 1, "A", "G"]])
        self.assertEqual(excel_tables.read_sheet(self.path).iloc[0, 0], "S9")


class HeatmapBatchTest(unittest.TestCase):
    def test_cell_path_draws_the_same_squares(self):
        path = figures.cell_path([(0, 0), (2, 3)])
        squares = path.vertices.reshape(-1, 5, 2)
        np.testing.assert_array_equal(squares[1], [[2, 3], [3, 3], [3, 4], [2, 4], [2, 3]])
        self.assertEqual(len(path.codes), 10)


if __name__ == "__main__":
    unittest.main()
