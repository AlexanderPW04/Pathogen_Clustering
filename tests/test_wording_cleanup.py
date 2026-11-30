"""Wording cleanup (2026-11-29): short, result-first text that keeps its scientific qualifiers.

These tests pin the wording rules, not the calculations (those are unchanged and tested elsewhere):
unknown is never zero, "no supported change" is never "no change", findings keep their modeled
subset, exploratory and predicted results stay labeled, and only relevant limitations are listed.
"""

import unittest

import pandas as pd

from dashboard_guide import interpretation
from genomics import longitudinal_figures
from genomics.mutation_annotation import EXPLANATION, MISSING_ANNOTATION, SECTION_TITLE
from genomics.result_availability import enable_hint, headline_limitations, limitation_details
from genomics.surveillance_findings import _monitoring

POOLED = {"pooled": True, "coverage": False, "position_depth": False, "calibrated": False, "population": True,
          "population_paper_method": False, "grouping": True}


def pooled_result(reconstructed=True):
    return {"depth_aware": {"reconstructed_counts": 7970 if reconstructed else 0}, "analyses": [],
            "input_labels": {"snv": "mmc2.xlsx"}}


class LimitationWordingTest(unittest.TestCase):
    def test_the_screenshot_overview_gets_four_short_limitations(self):
        items = headline_limitations(pooled_result(), POOLED, "pooled")
        self.assertEqual(items, [
            "Genome coverage is unknown; unreported mutations are unknown, not 0%.",
            "Uncertainty intervals are approximate and cover read sampling only.",
            "Population patterns are exploratory; mutation-frequency grouping did not pass validation.",
            "Results do not confirm transmission, outbreaks, or lineages.",
        ])

    def test_the_longer_explanations_move_into_the_details(self):
        details = " ".join(limitation_details(pooled_result(), POOLED, "pooled"))
        for text in ["paper's >90% coverage filter", "unknown, not a verified 0%", "technical replicates",
                     "reconstructed from frequency x depth", "Yue–Clayton", "validation criteria"]:
            self.assertIn(text, details)

    def test_only_relevant_limitations_are_listed(self):
        complete = {**POOLED, "coverage": True, "position_depth": True, "calibrated": True, "population": True,
                    "population_paper_method": True, "grouping": False}
        items = headline_limitations(pooled_result(reconstructed=False), complete, "pooled")
        self.assertEqual(items, ["Results do not confirm transmission, outbreaks, or lineages."])
        coverage_only = {**complete, "coverage": False}
        self.assertIn("Genome coverage is unknown, so the paper's >90% coverage filter was not checked.",
                      headline_limitations(pooled_result(reconstructed=False), coverage_only, "pooled"))

    def test_unavailable_analyses_say_how_to_enable_them(self):
        self.assertEqual(enable_hint("Coverage-aware non-detection"),
                         "Upload per-position depth or A/C/G/T base counts.")
        self.assertIn("GenBank or GFF3", enable_hint("Mutation annotation and protein consequences"))
        self.assertEqual(enable_hint("Something new"), "")


class FindingWordingTest(unittest.TestCase):
    def summary(self, **categories):
        return {"fitted": 28, "mutations": 1057, "tests": 28, "categories": categories}

    def test_no_supported_change_keeps_the_modeled_subset_and_never_says_no_change(self):
        findings = []
        _monitoring(findings, self.summary(**{"No supported change": 28}), "Pooled samples", "mutations", "")
        self.assertEqual(findings[0]["Statement"],
                         "28 of 1,057 mutations with repeated observations were modeled. None showed a statistically "
                         "supported increase or decrease after multiple-testing correction.")
        # The exact threshold, correction, and slope units stay in the nearby details.
        self.assertIn("5% false discovery rate", findings[0]["Measurement"])
        self.assertIn("Benjamini-Hochberg", findings[0]["Measurement"])
        self.assertIn("log-odds per 30 days", findings[0]["Measurement"])
        self.assertEqual(findings[0]["Supporting_Table"], "longitudinal_model_results.csv")

    def test_supported_changes_are_counted_by_direction(self):
        findings = []
        _monitoring(findings, {"fitted": 5, "mutations": 5, "tests": 5, "categories": {
            "Increasing": 1, "Decreasing among known values": 1, "Site trajectories differ": 1}},
            "Pooled samples", "pooled mutations", "")
        statement = findings[0]["Statement"]
        self.assertIn("1 showed a statistically supported increase, 1 a decrease and 1 changed differently", statement)
        self.assertIn("2 showed no supported change", statement)


class ChartWordingTest(unittest.TestCase):
    def test_genome_position_takeaway_counts_samples_not_frequency(self):
        positions = pd.DataFrame({"Ref": ["C", "A"], "Alt": ["T", "G"], "Position": [241, 23403],
                                  "Pooled_Samples": [51, 40], "Individual_Carriers": [0, 0]})
        text = interpretation({"tables": {"variant_positions.csv": positions}, "summary": {}}, "genome_positions")
        self.assertEqual(text, "2 distinct variants. C>T at position 241 was the most widely reported, appearing in "
                               "51 pooled samples.")
        positions["Individual_Carriers"] = [2, 0]
        text = interpretation({"tables": {"variant_positions.csv": positions}, "summary": {}}, "genome_positions")
        self.assertTrue(text.endswith("appearing in 51 pooled samples and 2 individual sequences."))

    def test_annotation_panel_wording(self):
        self.assertEqual(SECTION_TITLE, "Genes and predicted protein changes")
        self.assertEqual(EXPLANATION, "Shows affected genes and predicted protein changes.")
        self.assertEqual(MISSING_ANNOTATION, "Protein effects unavailable. Upload a GenBank or GFF3 annotation "
                                             "matching your reference genome.")

    def test_trend_caption_leads_with_the_result_and_keeps_the_band_reason(self):
        row = {"Status": "Fitted", "Change_Category": "No supported change", "Slope_Log_Odds_Per_30_Days": 0.003,
               "Slope_CI_Lower": -0.821, "Slope_CI_Upper": 0.828, "Fitted_Change_Percentage_Points": 0.0,
               "Q_Value_BH": 0.993}
        band = {"low": None, "failures": 0, "rounds": 200, "time_limit": 60.0, "invalid_limit": False}
        caption = longitudinal_figures.caption(row, band)
        row["Variant_Key"] = "R:14408:C>T"
        caption = longitudinal_figures.caption(row, band)
        self.assertTrue(caption.startswith("14408:C>T: No statistically supported change over time (adjusted p = 0.993)."))
        self.assertIn("was not computed within this server's time limit (60 s", caption)
        self.assertIn("trend results are unchanged", caption)
        self.assertNotIn("Filled markers", caption)  # the marker legend is in the details
        details = longitudinal_figures.caption_details(band, row)
        self.assertIn("Slope +0.003 log-odds per 30 days", details)
        self.assertIn("A local run without the time limit computes the band.", details)


if __name__ == "__main__":
    unittest.main()
