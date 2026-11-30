"""Longitudinal Monitoring: model mathematics, eligibility, observation states, and the web workflow.

Reference values come from independent implementations, not from this
project's own equations:

- R 4.5.1 (validation/check_longitudinal_against_r.R): Williams' rho found
  with uniroot and a weighted glm(); nlme::lme REML growth curve. Recorded
  for tests/fixtures/longitudinal_six_sites.csv (six simulated sites).
- statsmodels.stats.multitest.multipletests for Benjamini-Hochberg.
- Closed-form checks (exact binomial data with no extra variation).
"""

import io
import re
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests

from genomics import longitudinal as L
from genomics.longitudinal_analysis import (biological_observations, finish_family, individual_carrier_counts,
                                            pooled_observations)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "longitudinal_six_sites.csv"
EXAMPLE = ROOT / "examples" / "longitudinal"
# Recorded from validation/check_longitudinal_against_r.R on the fixture (R 4.5.1, nlme 3.1).
R_WILLIAMS_RHO = 0.02272148
R_WILLIAMS_SLOPE = 0.4355354
R_WILLIAMS_SE = 0.0360855
R_LME_SLOPE = 0.4265302
R_LME_SE = 0.0717191
R_LME_SD_INTERCEPT = 0.381069
R_LME_SD_SLOPE = 0.1617897
R_LME_RESIDUAL_SD = 0.2776573


def exact_series(slope, baseline=-1.0, sites=1, dates=(0, 21, 50, 64, 100, 141), depth=10000):
    """Counts equal to their expectation (no sampling noise): the fit must return the true slope."""

    rows = []
    for site in range(sites):
        for day in dates:
            p = 1 / (1 + np.exp(-(baseline + 0.5 * site + slope * day / 30)))
            rows.append({"Location_Name": f"S{site}", "Days": float(day), "Usable_Depth": depth,
                         "Alt_Reads": round(depth * p)})
    return pd.DataFrame(rows)


class IndependentImplementationTest(unittest.TestCase):
    def test_count_model_matches_r_williams_and_glm(self):
        fit = L.fit_count_trend(pd.read_csv(FIXTURE))
        self.assertTrue(fit["fitted"])
        self.assertAlmostEqual(fit["rho"], R_WILLIAMS_RHO, places=6)
        self.assertAlmostEqual(fit["slope"], R_WILLIAMS_SLOPE, places=6)
        self.assertAlmostEqual(fit["slope_se"], R_WILLIAMS_SE, places=6)

    def test_mixed_model_matches_nlme(self):
        fit = L.fit_growth_curve(pd.read_csv(FIXTURE))
        self.assertTrue(fit["fitted"])
        self.assertTrue(fit["random_slope"])
        self.assertAlmostEqual(fit["slope"], R_LME_SLOPE, places=4)
        self.assertAlmostEqual(fit["sd_intercept"], R_LME_SD_INTERCEPT, places=3)
        self.assertAlmostEqual(fit["sd_slope"], R_LME_SD_SLOPE, places=3)
        self.assertAlmostEqual(fit["residual_sd"], R_LME_RESIDUAL_SD, places=4)
        # statsmodels and nlme differ slightly in the fixed-effect standard error (within 2%).
        self.assertLess(abs(fit["slope_se"] - R_LME_SE) / R_LME_SE, 0.02)

    def test_benjamini_hochberg_matches_statsmodels(self):
        p_values = [0.001, 0.2, np.nan, 0.03, 0.04, 0.9, 0.0001]
        ours = L.benjamini_hochberg(p_values)
        valid = [value for value in p_values if not np.isnan(value)]
        reference = multipletests(valid, method="fdr_bh")[1]
        np.testing.assert_allclose(ours[~np.isnan(ours)], reference)
        self.assertTrue(np.isnan(ours[2]))


class SlopeRecoveryTest(unittest.TestCase):
    def test_known_positive_negative_and_zero_slopes(self):
        for truth in (0.4, -0.3, 0.0):
            fit = L.fit_count_trend(exact_series(truth))
            if truth == 0.0:
                self.assertEqual(fit["reason"], "")
            self.assertTrue(fit["fitted"])
            self.assertAlmostEqual(fit["slope"], truth, places=3)
            self.assertEqual(fit["rho"], 0.0)  # no extra variation in exact counts
            self.assertLessEqual(fit["slope_low"], truth)
            self.assertGreaterEqual(fit["slope_high"], truth)

    def test_site_baselines_are_separate_from_the_slope(self):
        data = exact_series(0.3, sites=3)
        fit = L.fit_count_trend(data)
        self.assertAlmostEqual(fit["slope"], 0.3, places=3)
        self.assertEqual(fit["units"], 3)

    def test_sampling_composition_change_is_not_a_trend(self):
        # A high-baseline site sampled early and a low-baseline site sampled late, both flat:
        # one baseline for everything would show a decrease; site baselines do not.
        early = exact_series(0.0, baseline=0.5, dates=(0, 10, 20, 30))
        late = exact_series(0.0, baseline=-2.0, dates=(60, 70, 80, 90)).assign(Location_Name="S9")
        data = pd.concat([early, late], ignore_index=True)
        site_fit = L.fit_count_trend(data)
        naive = L.fit_count_trend(data.assign(Location_Name="all"))
        self.assertAlmostEqual(site_fit["slope"], 0.0, places=3)
        self.assertLess(naive["slope"], -0.5)

    def test_irregular_dates_use_real_spacing(self):
        regular = L.fit_count_trend(exact_series(0.3, dates=(0, 30, 60, 90, 120)))
        irregular = L.fit_count_trend(exact_series(0.3, dates=(0, 3, 9, 88, 120)))
        self.assertAlmostEqual(regular["slope"], 0.3, places=3)
        self.assertAlmostEqual(irregular["slope"], 0.3, places=3)

    def test_unequal_depth_downweights_deep_overdispersed_samples(self):
        rng = np.random.default_rng(3)
        rows = []
        for day in range(0, 200, 20):
            for depth in (50, 20000):
                p = rng.beta(0.2 * 99, 0.8 * 99)  # rho = 0.01 around a flat 20%
                rows.append({"Location_Name": "S0", "Days": float(day), "Usable_Depth": depth,
                             "Alt_Reads": int(rng.binomial(depth, p))})
        fit = L.fit_count_trend(pd.DataFrame(rows))
        self.assertGreater(fit["rho"], 0.001)
        self.assertGreater(fit["slope_se"], 0.02)  # not the falsely tiny binomial SE of 20,000 reads

    def test_log_odds_and_percentage_points_are_reported_separately(self):
        fit = L.fit_count_trend(exact_series(0.4))
        first = 100 / (1 + np.exp(1.0))
        last = 100 / (1 + np.exp(-(-1.0 + 0.4 * 141 / 30)))
        self.assertAlmostEqual(fit["change_points"], last - first, places=1)
        self.assertNotAlmostEqual(fit["change_points"], fit["slope"], places=1)


class EligibilityTest(unittest.TestCase):
    def test_too_few_dates(self):
        fit = L.fit_count_trend(exact_series(0.3, dates=(0, 30, 60)))
        self.assertFalse(fit["fitted"])
        self.assertIn("Fewer than 4 distinct dates", fit["reason"])

    def test_constant_profiles(self):
        zeros = exact_series(0.3).assign(Alt_Reads=0)
        self.assertIn("Constant profile", L.fit_count_trend(zeros)["reason"])
        full = exact_series(0.3)
        full["Alt_Reads"] = full["Usable_Depth"]
        self.assertIn("Constant profile", L.fit_count_trend(full)["reason"])

    def test_complete_separation_is_not_fitted(self):
        data = exact_series(0.3)
        data["Alt_Reads"] = np.where(data["Days"] < 60, 0, data["Usable_Depth"])
        fit = L.fit_count_trend(data)
        self.assertFalse(fit["fitted"])
        self.assertIn("separation", fit["reason"])

    def test_single_date_sites_are_dropped_and_listed(self):
        data = pd.concat([exact_series(0.3), pd.DataFrame([{"Location_Name": "Lonely", "Days": 5.0,
                                                            "Usable_Depth": 100, "Alt_Reads": 40}])])
        fit = L.fit_count_trend(data)
        self.assertEqual(fit["dropped_units"], ["Lonely"])
        self.assertEqual(fit["units"], 1)

    def test_missing_site_is_not_modeled(self):
        data = exact_series(0.3).assign(Location_Name="")
        self.assertFalse(L.fit_count_trend(data)["fitted"])

    def test_mixed_model_needs_five_sites(self):
        fit = L.fit_growth_curve(exact_series(0.3, sites=4))
        self.assertFalse(fit["fitted"])
        self.assertIn("5 or more sites", fit["reason"])

    def test_mixed_model_falls_back_to_random_intercept_on_a_boundary(self):
        rng = np.random.default_rng(11)
        rows = []
        for site in range(6):
            baseline = rng.normal(-1.5, 0.5)
            for day in sorted(rng.choice(np.arange(180), 8, replace=False)):
                p = 1 / (1 + np.exp(-(baseline + 0.3 * day / 30)))  # identical slopes: no slope variance
                rows.append({"Location_Name": f"S{site}", "Days": float(day), "Usable_Depth": 2000,
                             "Alt_Reads": int(rng.binomial(2000, p))})
        fit = L.fit_growth_curve(pd.DataFrame(rows))
        self.assertTrue(fit["fitted"])
        self.assertFalse(fit["random_slope"])
        self.assertIn("Random slope not identifiable", fit["reason"])

    def test_classification_uses_adjusted_p_values_only(self):
        fit = {"fitted": True, "slope": 0.5}
        self.assertEqual(L.classify(fit, 0.01, True), "Increasing")
        self.assertEqual(L.classify(fit, 0.2, True), "No supported change")
        self.assertEqual(L.classify({"fitted": True, "slope": -0.5}, 0.01, False), "Decreasing among known values")
        self.assertEqual(L.classify({"fitted": False}, np.nan, True), "Not modeled")


class UncertaintyTest(unittest.TestCase):
    def test_trajectory_stays_inside_observed_dates_and_percent_range(self):
        data = exact_series(0.4, sites=2)
        fit = L.fit_count_trend(data)
        curve = L.trajectory(fit, data)
        self.assertGreaterEqual(curve["Days"].min(), data["Days"].min())
        self.assertLessEqual(curve["Days"].max(), data["Days"].max())
        self.assertTrue(((curve["Lower_Percent"] >= 0) & (curve["Upper_Percent"] <= 100)).all())
        self.assertTrue((curve["Lower_Percent"] <= curve["Fitted_Percent"]).all())

    def test_site_bootstrap_is_reproducible_and_resamples_sites(self):
        data = pd.read_csv(FIXTURE)
        first = L.bootstrap_mean_band(data, rounds=20, seed=5)
        second = L.bootstrap_mean_band(data, rounds=20, seed=5)
        np.testing.assert_allclose(first[1], second[1])
        self.assertIsNotNone(first[1])
        self.assertTrue((first[1] <= first[2]).all())

    def test_failed_fits_are_not_hidden_in_the_family(self):
        rows = [
            {"Status": "Fitted", "P_Value": 0.001, "Slope_Log_Odds_Per_30_Days": 0.4, "Unknown_Observations": 0,
             "Variant_Key": "R:1:A>G"},
            {"Status": "Not fitted", "P_Value": np.nan, "Slope_Log_Odds_Per_30_Days": np.nan,
             "Unknown_Observations": 0, "Variant_Key": "R:2:A>G", "Reason_Not_Fitted": "Too few dates"},
        ]
        table = finish_family(rows, "test")
        self.assertEqual(int(table["Tests_In_Family"].iloc[0]), 1)
        self.assertEqual(list(table["Change_Category"]), ["Increasing", "Not modeled"])


class ObservationStateTest(unittest.TestCase):
    """Library, specimen, and state handling through the real pipeline tables."""

    @classmethod
    def setUpClass(cls):
        from genomics.integrated_analysis import run_integrated_analysis

        with redirect_stdout(io.StringIO()):
            cls.result = run_integrated_analysis(
                snv_path=str(EXAMPLE / "synthetic_longitudinal_snvs.csv"),
                position_path=str(EXAMPLE / "synthetic_longitudinal_base_counts.csv"),
                reference_path=str(EXAMPLE / "synthetic_longitudinal_reference.fasta"))
        cls.observations = cls.result["tables"]["longitudinal_observations.csv"]
        cls.models = cls.result["tables"]["longitudinal_model_results.csv"]

    def test_technical_replicates_become_one_biological_observation(self):
        biological = biological_observations(self.observations)
        replicated = biological[biological["Libraries"] > 1]
        self.assertEqual(replicated["Specimen_ID"].nunique(), 2)
        libraries = self.observations[self.observations["Specimen_ID"].eq(replicated["Specimen_ID"].iloc[0])
                                      & self.observations["Variant_Key"].eq(replicated["Variant_Key"].iloc[0])]
        self.assertEqual(int(replicated["Usable_Depth"].iloc[0]), int(libraries["Usable_Depth"].sum()))

    def test_two_specimens_on_one_site_and_date_stay_separate(self):
        biological = biological_observations(self.observations)
        same_day = biological.groupby(["Variant_Key", "Location_Name", "Collection_Date"])["Specimen_ID"].nunique()
        self.assertGreaterEqual(int(same_day.max()), 2)

    def test_missing_dates_and_unknown_values_are_never_zero(self):
        undated = self.observations[self.observations["Collection_Date"].isna()]
        self.assertTrue(len(undated))
        self.assertTrue(undated["Model_Use"].eq("Not modeled: missing collection date").all())
        unknown = self.observations[self.observations["Model_Use"].str.contains("no known value")]
        self.assertTrue(unknown["VAF"].isna().all())

    def test_supported_non_detections_come_from_base_counts(self):
        states = set(self.observations["Observation_State"])
        self.assertIn("Supported non-detection", states)
        zero = self.observations[self.observations["Observation_State"].eq("Supported non-detection")]
        self.assertTrue(zero["Alt_Reads"].eq(0).all())
        self.assertTrue(zero["Count_Source"].eq("Base counts").all())

    def test_known_patterns_are_recovered(self):
        by_key = self.models.set_index("Variant_Key")
        self.assertEqual(by_key.loc["SYNLONG.1:40:A>G", "Change_Category"], "Increasing")
        self.assertEqual(by_key.loc["SYNLONG.1:90:C>T", "Change_Category"], "Decreasing")
        self.assertEqual(by_key.loc["SYNLONG.1:150:G>A", "Change_Category"], "No supported change")
        self.assertLess(by_key.loc["SYNLONG.1:210:T>C", "Site_Slope_Test_P"], 0.001)
        self.assertTrue(str(by_key.loc["SYNLONG.1:210:T>C", "Mixed_Model"]).startswith("Linear mixed-effects"))
        self.assertEqual(int(by_key["Tests_In_Family"].iloc[0]), 5)

    def test_mutations_on_different_references_are_never_combined(self):
        keys = self.models["Variant_Key"]
        self.assertTrue(keys.str.startswith("SYNLONG.1:").all())
        self.assertEqual(len(keys), keys.nunique())

    def test_outputs_and_plan(self):
        tables = self.result["tables"]
        for name in ["longitudinal_observations.csv", "longitudinal_model_results.csv",
                     "longitudinal_model_diagnostics.csv", "longitudinal_trajectories.csv",
                     "integrated_surveillance_findings.csv", "analysis_plan.csv"]:
            self.assertIn(name, tables)
        plan = tables["analysis_plan.csv"].set_index("Module")
        self.assertEqual(plan.loc["longitudinal", "Status"], "Ran")
        self.assertEqual(plan.loc["cross_source", "Status"], "Not applicable")
        self.assertTrue(plan.loc["grouping", "Status"].startswith("Experimental (off"))
        trajectories = tables["longitudinal_trajectories.csv"]
        self.assertTrue(trajectories["Upper_Percent"].le(100).all())

    def test_site_trajectory_note_only_where_sites_differ(self):
        notes = self.models.set_index("Variant_Key")["Site_Trajectory_Note"].fillna("")
        self.assertTrue(notes["SYNLONG.1:210:T>C"].startswith("Site trajectories differ"))
        # Final release: where the test does not detect a difference, the note says that this does not
        # prove identical site slopes (it used to be blank).
        self.assertFalse(notes["SYNLONG.1:40:A>G"].startswith("Site trajectories differ"))
        self.assertIn("does not show that the sites change identically", notes["SYNLONG.1:40:A>G"])

    def test_example_files_are_reproducible(self):
        import subprocess
        import sys
        import tempfile
        import shutil

        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "make_longitudinal_example.py"
            shutil.copy(EXAMPLE / "make_longitudinal_example.py", copy)
            subprocess.run([sys.executable, str(copy)], check=True, capture_output=True)
            for name in ["synthetic_longitudinal_snvs.csv", "synthetic_longitudinal_base_counts.csv"]:
                self.assertEqual((Path(folder) / name).read_bytes().replace(b"\r\n", b"\n"),
                                 (EXAMPLE / name).read_bytes().replace(b"\r\n", b"\n"))

    def test_findings_make_no_outbreak_claims(self):
        text = " ".join(self.result["tables"]["integrated_surveillance_findings.csv"]["Statement"]).lower()
        for word in ["outbreak detected", "transmission occurred", "lineage", "prevalence increased", "virulence"]:
            self.assertNotIn(word, text)


class ServerSwitchTest(unittest.TestCase):
    def test_models_can_be_switched_off_without_losing_observations(self):
        import os
        from unittest.mock import patch

        from genomics.integrated_analysis import run_integrated_analysis

        with patch.dict(os.environ, {"LONGITUDINAL_MODELS": "off"}), redirect_stdout(io.StringIO()):
            result = run_integrated_analysis(
                snv_path=str(EXAMPLE / "synthetic_longitudinal_snvs.csv"),
                position_path=str(EXAMPLE / "synthetic_longitudinal_base_counts.csv"))
        models = result["tables"]["longitudinal_model_results.csv"]
        self.assertTrue(models["Status"].eq("Not fitted").all())
        self.assertTrue(models["Reason_Not_Fitted"].str.contains("LONGITUDINAL_MODELS=off").all())
        self.assertIn("longitudinal_observations.csv", result["tables"])
        self.assertIn("sprint5_temporal_summary.csv", result["tables"])  # descriptive trends stay


class AnalysisPlanTest(unittest.TestCase):
    def test_plan_reports_the_real_reason_when_no_model_fits(self):
        from genomics.analysis_plan import build_analysis_plan

        result = {"tables": {}, "figures": {}, "longitudinal": {"pooled": {"fitted": 0, "reasons": {
            "Fewer than 4 distinct dates with read counts": 3}}, "individual": None, "messages": []}}
        plan = build_analysis_plan(result).set_index("Module")
        self.assertEqual(plan.loc["longitudinal", "Status"], "Limited")
        self.assertIn("Fewer than 4 distinct dates", plan.loc["longitudinal", "Detail"])
        self.assertEqual(plan.loc["cross_source", "Status"], "Not applicable")


class IndividualCarrierTest(unittest.TestCase):
    def test_carriers_use_callable_sequences_and_keep_other_alleles_apart(self):
        individual = {
            "calls": {"A": "RVRR", "B": "RVRN", "C": "RRRR", "D": "RVRR", "E": "R.RR"},
            "samples": pd.DataFrame({"Sample_ID": list("ABCDE"), "Variant_Profile_Status": "Mapped to reference",
                                     "Collection_Date": pd.to_datetime(["2026-01-01"] * 2 + ["2026-02-01"] * 3)}),
            "variants": pd.DataFrame({"Variant_Key": ["R:2:C>T", "R:2:C>T", "R:2:C>G"], "Position": [2, 2, 2],
                                      "Sample_ID": ["A", "B", "D"]}),
        }
        counts = individual_carrier_counts(individual).set_index(["Variant_Key", "Collection_Date"])
        t = counts.loc[("R:2:C>T", pd.Timestamp("2026-02-01"))]
        self.assertEqual((int(t["Carriers"]), int(t["Callable_Sequences"])), (0, 2))  # D carries C>G; E not callable
        g = counts.loc[("R:2:C>G", pd.Timestamp("2026-02-01"))]
        self.assertEqual((int(g["Carriers"]), int(g["Callable_Sequences"])), (1, 2))


class LongitudinalWebTest(unittest.TestCase):
    def guided(self, paths, mode):
        from app import app

        client = app.test_client()
        uploads = [(io.BytesIO(path.read_bytes()), path.name) for path in paths]
        review = client.post("/review", data={"files": uploads, "intended_mode": mode},
                             content_type="multipart/form-data").get_data(as_text=True)
        token = re.search(r'name="token" value="([^"]+)"', review).group(1)
        with redirect_stdout(io.StringIO()):
            return client.post("/run", data={"token": token, "intended_mode": mode}).get_data(as_text=True)

    def test_pooled_longitudinal_upload_shows_the_panel_without_sprint_labels(self):
        page = self.guided([EXAMPLE / "synthetic_longitudinal_snvs.csv",
                            EXAMPLE / "synthetic_longitudinal_base_counts.csv",
                            EXAMPLE / "synthetic_longitudinal_reference.fasta"], "pooled")
        self.assertIn("Longitudinal Monitoring", page)
        self.assertIn("Changes Over Time", page)
        self.assertIn('id="longitudinal-select"', page)
        self.assertIn("Not a validated early-warning system", page)
        self.assertIn("Connected findings", page)
        self.assertNotIn("Sprint", re.sub(r"<script.*?</script>", "", page, flags=re.S))
        self.assertNotIn('href="#relationships"', page)  # no empty individual-sequence panel

    def test_homepage_longitudinal_example_goes_through_review_and_is_labeled_synthetic(self):
        from app import app

        client = app.test_client()
        review = client.post("/", data={"run_longitudinal_example": "1"}).get_data(as_text=True)
        self.assertIn("Ready to analyze", review)
        token = re.search(r'name="token" value="([^"]+)"', review).group(1)
        with redirect_stdout(io.StringIO()):
            page = client.post("/run", data={"token": token, "intended_mode": "pooled"}).get_data(as_text=True)
        self.assertIn("SYNTHETIC longitudinal example", page)
        self.assertIn("Longitudinal Monitoring", page)
        self.assertIn("Site trajectories differ", page)  # 210 T>C: sites change differently
        self.assertIn('title="longitudinal_model_results.csv"', page)  # readable label, stable file name

    def test_individual_only_run_has_no_pooled_longitudinal_panel(self):
        from app import app

        with redirect_stdout(io.StringIO()):
            page = app.test_client().post("/", data={"run_example": "1"}).get_data(as_text=True)
        self.assertNotIn("pooled mutations with repeated observations", page)


if __name__ == "__main__":
    unittest.main()
