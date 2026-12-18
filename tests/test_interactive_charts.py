"""Interactive results charts (2026-11-30): the browser draws values the analysis already calculated.

These tests check that the stored chart data equals the analysis tables (so a hover shows the stored
value), that missing values stay missing (never 0), that the chart routes cannot reach anything else,
that an expired result says so, and that the explicit re-run fits the same models again: with no
restriction it reproduces the original results exactly, and with a restriction it forms a new
Benjamini-Hochberg family while the stored report tables stay unchanged.
"""

import io
import json
import re
import unittest
import unittest.mock

import numpy as np
import pandas as pd

import app as app_module
from app import ANALYSIS_SLOT, STAGED, app
from genomics import chart_data, longitudinal as L
from genomics.longitudinal_figures import mixed_mean_band

PAGE = {}


def run_longitudinal_example():
    """One run of the synthetic changes-over-time example, shared by the tests (it takes a few seconds)."""

    if not PAGE:
        client = app.test_client()
        review = client.post("/", data={"run_longitudinal_example": "1"}).get_data(as_text=True)
        token = re.search(r'name="token" value="([^"]+)"', review).group(1)
        page = client.post("/run", data={"token": token, "intended_mode": "auto"}).get_data(as_text=True)
        PAGE["html"] = page
        PAGE["id"] = re.search(r'data-chart="longitudinal" data-results="([^"]+)"', page).group(1)
    return PAGE["html"], PAGE["id"]


def get_json(path):
    response = app.test_client().get(path)
    return response.status_code, response.get_json()


def csv_table(download_id, name):
    content = app.test_client().get(f"/results/{download_id}/{name}").get_data()
    return pd.read_csv(io.BytesIO(content), float_precision="round_trip", keep_default_na=False, na_values=[""])


def same(stored, shown):
    """A stored value and the chart value are the same value (a missing value must stay missing)."""

    if stored is None or (isinstance(stored, float) and np.isnan(stored)):
        return shown is None
    if isinstance(stored, (float, np.floating)):
        return isinstance(shown, (int, float)) and float(shown) == float(stored)
    return str(shown) == str(stored)


class ChartPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page, cls.id = run_longitudinal_example()

    @classmethod
    def tearDownClass(cls):
        STAGED.clear()

    def test_every_chart_has_an_interactive_version_and_keeps_its_static_chart(self):
        for chart in ["longitudinal", "genome_positions", "sampling_timeline", "depth_distribution", "vaf_depth",
                      "vaf_series", "pcoa"]:
            self.assertIn(f'data-chart="{chart}"', self.page)
        # Each interactive container sits right before its static chart (kept for print and as the fallback).
        self.assertEqual(len(re.findall(r'class="ichart[^"]*"[^>]*hidden></div>\s*<div class="static-figure">', self.page)), 7)
        self.assertIn("/static/vendor/plotly-basic-2.35.2.min.js", self.page)
        # Since build step 4 (increment 9h) the charts are drawn by the application's own bundle (app.js, which
        # loads each chart's code from static/app/chunks/); the vendored Plotly tag carries the page's nonce.
        self.assertRegex(self.page, r'<script nonce="[^"]+" src="/static/vendor/plotly-basic-2\.35\.2\.min\.js" defer></script>')
        self.assertRegex(self.page, r'<script nonce="[^"]+" type="module" async src="/static/app/app\.js"></script>')
        self.assertNotIn("/static/charts/", self.page)
        status, meta = get_json(f"/results/{self.id}/chart-data/meta.json")
        self.assertEqual(status, 200)
        self.assertEqual(sorted(meta["charts"]), ["depth_distribution", "genome_positions", "longitudinal", "pcoa",
                                                   "sampling_timeline", "vaf_depth", "vaf_series"])
        self.assertEqual(meta["sites"], sorted(meta["sites"]))

    def test_chart_data_is_never_listed_or_downloadable_as_a_result_file(self):
        self.assertNotIn("_chart", re.sub(r'data-chart="[a-z_]+"', "", self.page))
        client = app.test_client()
        self.assertEqual(client.get(f"/results/{self.id}/_chart%2Fmeta.json").status_code, 404)
        for name in ["rerun_inputs.pickle", "../meta.json", "meta.csv", "Meta.json"]:
            self.assertEqual(client.get(f"/results/{self.id}/chart-data/{name}").status_code, 404, name)

    def test_an_expired_result_says_so(self):
        status, body = get_json("/results/no-such-result/chart-data/meta.json")
        self.assertEqual(status, 404)
        self.assertTrue(body["expired"])
        self.assertIn("no longer on the server", body["error"])

    def test_model_results_match_the_downloaded_table_exactly(self):
        _, index = get_json(f"/results/{self.id}/chart-data/longitudinal.json")
        table = csv_table(self.id, "longitudinal_model_results.csv")
        self.assertEqual(index["results"]["Variant_Key"], list(table["Variant_Key"]))
        for column in ["Slope_Log_Odds_Per_30_Days", "Slope_CI_Lower", "Slope_CI_Upper", "P_Value", "Q_Value_BH",
                       "Tests_In_Family", "Change_Category", "Status", "Biological_Observations", "Units", "Dates"]:
            for stored, shown in zip(table[column], index["results"][column]):
                self.assertTrue(same(stored, shown), (column, stored, shown))
        self.assertEqual(index["families"]["Pooled samples"]["tests"], int(table["Tests_In_Family"].max()))

    def test_observations_match_the_downloaded_table(self):
        _, index = get_json(f"/results/{self.id}/chart-data/longitudinal.json")
        observations = csv_table(self.id, "longitudinal_observations.csv")
        key = "SYNLONG.1:40:A>G"
        identifier = f"Pooled samples|{key}"
        _, chunk = get_json(f"/results/{self.id}/chart-data/longitudinal/{index['chunks'][identifier]}.json")
        shown = chunk[identifier]["observations"]
        stored = observations[observations["Variant_Key"].eq(key)]
        self.assertEqual(len(shown["Sample_ID"]), len(stored))
        for column in ["Sample_ID", "Location_Name", "Collection_Date", "VAF", "Usable_Depth", "Wilson_Lower",
                       "Wilson_Upper", "Model_Use", "Observation_State"]:
            for value, chart_value in zip(stored[column], shown[column]):
                self.assertTrue(same(value, chart_value), (column, value, chart_value))
        curves = csv_table(self.id, "longitudinal_trajectories.csv")
        self.assertEqual(chunk[identifier]["curves"]["Fitted_Percent"],
                         list(curves.loc[curves["Variant_Key"].eq(key), "Fitted_Percent"]))

    def test_other_charts_copy_their_tables(self):
        _, pcoa = get_json(f"/results/{self.id}/chart-data/pcoa.json")
        coordinates = csv_table(self.id, "pcoa_coordinates.csv")
        self.assertEqual(pcoa["axes"][0], list(coordinates["PCoA_1"]))
        self.assertEqual(pcoa["axes"][1], list(coordinates["PCoA_2"]))
        self.assertGreater(len(pcoa["axes"]), 2)  # further axes of the same decomposition are offered
        self.assertTrue(all(0 < value <= 1 for value in pcoa["explained"]))
        _, genome = get_json(f"/results/{self.id}/chart-data/genome_positions.json")
        positions = csv_table(self.id, "variant_positions.csv")
        self.assertEqual(genome["positions"]["Pooled_Samples"], list(positions["Pooled_Samples"]))
        modeled = set(csv_table(self.id, "longitudinal_model_results.csv")["Variant_Key"])
        for key, link in zip(genome["positions"]["Variant_Key"], genome["positions"]["Time_Course"]):
            self.assertEqual(link is not None, key in modeled)
        _, depth = get_json(f"/results/{self.id}/chart-data/depth_distribution.json")
        variants = csv_table(self.id, "pooled_variants_with_qc.csv")
        counted = sum(depth["records"]["retained"]["count"]) + sum(depth["records"]["excluded"]["count"])
        self.assertEqual(counted + depth["records"]["without_depth"], len(variants))
        _, uncertainty = get_json(f"/results/{self.id}/chart-data/vaf_depth.json")
        evidence = csv_table(self.id, "sprint5_vaf_observations.csv")
        with_interval = evidence[evidence["Wilson_Lower"].notna() & evidence["Counted_Once"]]
        self.assertEqual(uncertainty["points"]["Wilson_Upper"], list(with_interval["Wilson_Upper"]))

    def test_chart_routes_and_static_files_have_the_right_headers(self):
        response = app.test_client().get("/static/vendor/plotly-basic-2.35.2.min.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("immutable", response.headers["Cache-Control"])
        response.close()
        page = app.test_client().get("/")
        self.assertIn("img-src 'self' data: blob:", page.headers["Content-Security-Policy"])
        self.assertIn("script-src 'self' 'nonce-", page.headers["Content-Security-Policy"])
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        data = app.test_client().get(f"/results/{self.id}/chart-data/meta.json")
        self.assertEqual(data.headers["Cache-Control"], "no-store")


class RerunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page, cls.id = run_longitudinal_example()
        _, cls.index = get_json(f"/results/{cls.id}/chart-data/longitudinal.json")

    def rerun(self, settings):
        response = app.test_client().post(f"/results/{self.id}/longitudinal/rerun", json=settings)
        return response.status_code, response.get_json()

    def test_a_rerun_without_restrictions_reproduces_the_original_results(self):
        status, body = self.rerun({})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["results"]["Id"], self.index["results"]["Id"])
        for column in ["Slope_Log_Odds_Per_30_Days", "P_Value", "Q_Value_BH", "Tests_In_Family", "Change_Category"]:
            self.assertEqual(body["results"][column], self.index["results"][column], column)

    def test_restricting_sites_and_dates_forms_a_new_family_and_leaves_the_report_unchanged(self):
        before = csv_table(self.id, "longitudinal_model_results.csv")
        sites = ["Synthetic Site A", "Synthetic Site B", "Synthetic Site C"]
        status, body = self.rerun({"sites": sites, "start": "2026-02-01", "end": "2026-06-01"})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["settings"], {"sites": sites, "start": "2026-02-01", "end": "2026-06-01", "min_depth": None})
        results = pd.DataFrame(body["results"])
        fitted = results[results["Status"].eq("Fitted")]
        self.assertTrue(len(fitted))
        self.assertEqual(body["families"]["Pooled samples"], len(fitted))
        expected = L.benjamini_hochberg(fitted["P_Value"].to_numpy(dtype=float))
        np.testing.assert_allclose(fitted["Q_Value_BH"].to_numpy(dtype=float), expected, rtol=0, atol=0)
        self.assertTrue((results["Units"].fillna(0) <= 3).all())  # only the chosen sites were modeled
        self.assertTrue(all(date >= "2026-02-01" and date <= "2026-06-01"
                            for curve in body["curves"].values() for date in curve["Date"]))
        self.assertGreater(body["removed"]["site"] + body["removed"]["date"], 0)
        after = csv_table(self.id, "longitudinal_model_results.csv")
        pd.testing.assert_frame_equal(before, after)  # the downloads still describe the original analysis

    def test_a_minimum_depth_marks_shallow_observations_as_not_modeled(self):
        status, body = self.rerun({"min_depth": 1500})
        self.assertEqual(status, 200, body)
        self.assertGreater(body["removed"]["depth"], 0)
        original = dict(zip(self.index["results"]["Id"], self.index["results"]["Biological_Observations"]))
        for identifier, count in zip(body["results"]["Id"], body["results"]["Biological_Observations"]):
            self.assertLessEqual(count, original[identifier])

    def test_invalid_settings_are_refused_with_a_reason(self):
        for settings, text in [({"start": "2026-05-01", "end": "2026-02-01"}, "start date is after"),
                               ({"min_depth": "deep"}, "whole number"), ({"min_depth": 0}, "between 1"),
                               ({"sites": []}, "at least one site"), ({"sites": "Site A"}, "list of site names"),
                               ({"start": "not a date"}, "not a date")]:
            status, body = self.rerun(settings)
            self.assertEqual(status, 400, settings)
            self.assertIn(text, body["error"])

    def test_a_busy_server_and_an_expired_result_are_explained(self):
        self.assertTrue(ANALYSIS_SLOT.acquire(blocking=False))
        try:
            status, body = self.rerun({})
        finally:
            ANALYSIS_SLOT.release()
        self.assertEqual(status, 503)
        self.assertTrue(body["busy"])
        response = app.test_client().post("/results/gone/longitudinal/rerun", json={})
        self.assertEqual(response.status_code, 404)
        self.assertTrue(response.get_json()["expired"])


class ChartDataHelpersTest(unittest.TestCase):
    def test_missing_values_are_null_never_zero(self):
        frame = pd.DataFrame({"date": pd.to_datetime(["2026-01-02", None]), "number": [0.25, np.nan],
                              "count": pd.array([3, None], dtype="Int64"), "text": ["NA", None],
                              "infinite": [np.inf, 0.0]})
        values = chart_data.columns(frame, list(frame.columns))
        self.assertEqual(values, {"date": ["2026-01-02", None], "number": [0.25, None], "count": [3, None],
                                  "text": ["NA", None], "infinite": [None, 0.0]})
        json.loads(chart_data.encode(values))  # strict JSON: no NaN

    def test_an_unknown_observation_has_no_frequency_in_the_chart_data(self):
        key = "R:5:A>G"
        observations = pd.DataFrame({
            "Variant_Key": [key, key], "Sample_ID": ["S1", "S2"], "Specimen_ID": ["S1", "S2"], "Library_ID": ["", ""],
            "Location_Name": ["Site", "Site"], "Collection_Date": pd.to_datetime(["2026-01-01", "2026-02-01"]),
            "Observation_State": ["Mutation detected", "Unknown coverage"], "VAF": [0.2, np.nan],
            "Alt_Reads": [20, np.nan], "Usable_Depth": [100, np.nan], "Count_Source": ["Supplied", ""],
            "Wilson_Lower": [0.13, np.nan], "Wilson_Upper": [0.29, np.nan],
            "Model_Use": ["Included", "Not modeled: no known value (not treated as 0)"]})
        results = pd.DataFrame({"Source": ["Pooled samples"], "Variant_Key": [key], "Status": ["Not fitted"],
                                "Reason_Not_Fitted": ["Too few dates"], "Estimand": ["VAF"], "Tests_In_Family": [0]})
        result = {"tables": {"longitudinal_model_results.csv": results, "longitudinal_observations.csv": observations},
                  "figures": {}, "longitudinal": {"selector": []}, "chart_inputs": {}}
        files = chart_data.longitudinal_files(result)
        chunk = json.loads(files["_chart/longitudinal/0.json"])
        shown = chunk[f"Pooled samples|{key}"]["observations"]
        self.assertEqual(shown["VAF"], [0.2, None])  # missing stays missing; never 0
        self.assertEqual(shown["Usable_Depth"], [100.0, None])
        index = json.loads(files["_chart/longitudinal.json"])
        self.assertIsNone(index["results"]["Q_Value_BH"][0] if "Q_Value_BH" in index["results"] else None)
        self.assertEqual(index["results"]["Reason_Not_Fitted"], ["Too few dates"])

    def test_grouped_columns_keep_row_order_within_each_group(self):
        frame = pd.DataFrame({"key": ["b", "a", "b", "a"], "value": [1, 2, 3, 4]})
        self.assertEqual(chart_data.grouped_columns(frame, "key", ["value"]), {"b": {"value": [1, 3]}, "a": {"value": [2, 4]}})

    def test_the_band_shown_in_the_browser_is_the_static_chart_band(self):
        band = {"grid": [0.0, 30.0, 60.0], "low": [-1.0, -0.5, 0.0], "high": [0.0, 0.5, 1.0], "failures": 0, "rounds": 200}
        mixed = {"intercept": -0.5, "slope": 0.5, "model": "Linear mixed model"}
        curve = mixed_mean_band(band, mixed, pd.Timestamp("2026-01-01"))
        np.testing.assert_allclose(curve["Mean_Percent"], 100 / (1 + np.exp(-np.array([-0.5, 0.0, 0.5]))))
        self.assertEqual(list(curve["Date"].dt.strftime("%Y-%m-%d")), ["2026-01-01", "2026-01-31", "2026-03-02"])
        payload, status = chart_data.band_entry({"band": band, "mixed": mixed, "first_date": pd.Timestamp("2026-01-01")}, "")
        self.assertEqual(status, "")
        self.assertEqual(payload["Mean_Percent"], list(curve["Mean_Percent"]))
        limited = {**band, "low": None, "high": None, "time_limit": 60.0}
        payload, status = chart_data.band_entry({"band": limited, "mixed": mixed, "first_date": None}, "")
        self.assertIsNone(payload)
        self.assertIn("time limit (60 s", status)

    def test_a_chart_data_failure_never_affects_the_analysis(self):
        with unittest.mock.patch.object(app_module, "chart_files", side_effect=RuntimeError("boom")),                 unittest.mock.patch.object(app_module.app.logger, "exception"):
            self.assertEqual(app_module.interactive_chart_files({}), {})
        self.assertEqual(app_module.interactive_figures({}), {})


if __name__ == "__main__":
    unittest.main()
