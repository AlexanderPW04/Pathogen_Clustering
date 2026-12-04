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
        self.assertIn("Try an example", page)
        self.assertIn("Simulated data", page)

    def test_the_limit_line_follows_the_configuration(self):
        with patch.dict(app.config, {"MAX_CONTENT_LENGTH": 25 * 1024 * 1024}):
            page = app.test_client().get("/").get_data(as_text=True)
        self.assertIn("Up to 20 files, 25 MB in total.", page)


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
