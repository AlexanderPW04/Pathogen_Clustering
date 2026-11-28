"""Regression tests for the defects found and repaired in the final system audit.

Each test names the finding it covers (see docs/FINAL_SYSTEM_AUDIT_FINDINGS.md). The data
are SYNTHETIC; validation/final_audit_data.py writes the traced audit dataset.
"""

import contextlib
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "validation"))

import final_audit_data as design  # noqa: E402
from genomics import canonical_model, excel_tables, genome_annotation  # noqa: E402
from genomics.integrated_analysis import run_integrated_analysis, run_optional_step  # noqa: E402
from geocode_locations import is_state_only_location, too_broad_for_name_match  # noqa: E402
from literature import config, geography, review, workflow  # noqa: E402
from literature.preanalysis import write_individual_metadata  # noqa: E402
from validate_inputs import validate_metadata  # noqa: E402


def quiet():
    stack = contextlib.ExitStack()
    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
    stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
    return stack


class TraceDataset(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.paths, cls.truth = design.write_dataset(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def pooled(self, **paths):
        with quiet():
            return run_integrated_analysis(
                reference_path=self.paths["audit_reference.fasta"],
                snv_path=paths.get("snv", self.paths["audit_pooled_snvs.csv"]),
                position_path=paths.get("positions", self.paths["audit_pooled_base_counts.csv"]),
                annotation_path=self.paths["audit_reference.gb"])


class AnnotationIdentityTest(TraceDataset):
    """Finding I8: a CDS without protein_id lost its gene and amino-acid change in every summary."""

    def test_cds_without_protein_id_gets_a_stable_identity(self):
        cds = genome_annotation.new_cds("REF.1", "+", [(101, 400)], Gene="audit_gene")
        self.assertEqual(cds["CDS_ID"], "audit_gene:101-400(+)")
        self.assertTrue(cds["CDS_ID_Generated"])
        named = genome_annotation.new_cds("REF.1", "+", [(101, 400)], CDS_ID="YP_1.1")
        self.assertEqual(named["CDS_ID"], "YP_1.1")

    def test_gene_and_amino_acid_change_reach_the_integrated_tables(self):
        tables = self.pooled()["tables"]
        summary = tables["sprint5_annotated_mutations.csv"].set_index("Variant_Key")
        m1 = self.truth["mutations"]["M1"]
        self.assertEqual(summary.loc[m1["key"], "Genes"], "audit_gene")
        self.assertEqual(summary.loc[m1["key"], "Amino_Acid_Changes"], f"audit_gene:{m1['consequence'][1]}")
        models = tables["longitudinal_model_results.csv"].set_index("Variant_Key")
        self.assertEqual(models.loc[m1["key"], "Gene"], "audit_gene")


class MeasurementClassTest(TraceDataset):
    """Finding R2: counts reconstructed from frequency x depth were classed as measured read counts."""

    def test_reconstructed_counts_are_not_measurements(self):
        labels = canonical_model.measurement_class(np.array([0.1, 0.1]), np.array([4.0, 4.0]),
                                                   np.array([40.0, 40.0]), np.array([True, False]))
        self.assertEqual(list(labels), ["Frequency and depth (counts reconstructed, not measured)",
                                        "Read counts and depth"])

    def test_frequency_only_table_is_labelled_reconstructed(self):
        snv = pd.read_csv(self.paths["audit_pooled_snvs.csv"]).drop(columns=["Alt_Depth"])
        path = Path(self.folder.name) / "no_counts.csv"
        snv.to_csv(path, index=False)
        canonical = self.pooled(snv=path, positions=None)["tables"]["canonical_variant_observations.csv"]
        reconstructed = canonical["Count_Provenance"].astype(str).str.startswith("Reconstructed")
        self.assertTrue(reconstructed.any())
        self.assertFalse(canonical.loc[reconstructed, "Measurement_Class"].eq("Read counts and depth").any())


class OptionalStepTest(TraceDataset):
    """Finding A1: one failing optional step stopped the whole analysis."""

    def test_failed_step_keeps_other_results_and_removes_partial_outputs(self):
        result = {"tables": {"kept.csv": pd.DataFrame()}, "figures": {}, "notes": {}, "longitudinal": None}

        def failing():
            result["tables"]["partial.csv"] = pd.DataFrame()
            raise RuntimeError("boom")

        self.assertFalse(run_optional_step(result, "Longitudinal monitoring", "longitudinal", failing))
        self.assertIn("kept.csv", result["tables"])
        self.assertNotIn("partial.csv", result["tables"])
        self.assertEqual(result["failed_steps"][0]["Status"], "Failed")
        self.assertIn("could not be completed", result["notes"]["longitudinal"][0])

    def test_annotation_failure_keeps_frequencies_and_reports_the_failure(self):
        with patch("genomics.integrated_analysis.run_mutation_annotation", side_effect=RuntimeError("boom")):
            result = self.pooled()
        self.assertIn("sprint5_vaf_observations.csv", result["tables"])
        status = result["tables"]["analysis_status.csv"]
        self.assertTrue(status["Analysis"].eq("Mutation and protein annotation").any())
        self.assertIn("Failed", set(status["Status"]))

    def test_model_failure_is_reported_per_mutation(self):
        with patch("genomics.longitudinal.fit_count_trend", side_effect=RuntimeError("boom")):
            models = self.pooled()["tables"]["longitudinal_model_results.csv"]
        pooled = models[models["Source"].eq("Pooled samples")]
        self.assertFalse(pooled["Status"].eq("Fitted").any())
        self.assertTrue(pooled["Reason_Not_Fitted"].str.contains("Model estimation failed").all())


class CollectionDateTest(unittest.TestCase):
    """Findings D1 and D2: an invented day for month/year dates; a silent guess of the date order."""

    def metadata(self, dates):
        return pd.DataFrame({"Accession": [f"S{i}" for i in range(len(dates))], "Pathogen": "P",
                             "Gene_Segment": "Complete genome", "Collection_Date": dates,
                             "Location_Name": "Tempe, Arizona"})

    def test_month_year_is_partial_not_the_first_of_the_month(self):
        warnings = []
        validated, errors, _ = validate_metadata(self.metadata(["09/2026", "2026-09-10"]), warnings)
        self.assertTrue(pd.isna(validated["Collection_Date"].iloc[0]))
        self.assertTrue(any("only a year or month" in text for text in warnings))

    def test_ambiguous_order_is_disclosed_and_not_used(self):
        # Final release F-05: individual metadata now follows the pooled-sample rule. An
        # ambiguous date keeps its text and is not used (it was read month-first with a warning).
        warnings = []
        validated, errors, _ = validate_metadata(self.metadata(["01/02/2026", "01/12/2026"]), warnings)
        self.assertEqual(errors, [])
        self.assertTrue(validated["Collection_Date"].isna().all())
        self.assertEqual(validated["Collection_Date_Original"].iloc[0], "01/02/2026")
        self.assertTrue(any("can be read day-first or month-first" in text for text in warnings))
        chosen, errors, _ = validate_metadata(self.metadata(["01/02/2026", "01/12/2026"]), [], "month_first")
        self.assertEqual(chosen["Collection_Date"].iloc[0], pd.Timestamp("2026-01-02"))

    def test_iso_dates_raise_no_warning(self):
        warnings = []
        validate_metadata(self.metadata(["2026-01-02", "2026-01-12"]), warnings)
        self.assertFalse(any("month-first" in text for text in warnings))


class CoarseLocationTest(unittest.TestCase):
    """Finding D3: region-level labels of other countries passed the strict screen by name alone."""

    def test_region_level_names_cannot_establish_the_same_place(self):
        for label in ["USA", "USA: ND", "Arizona", "Canada: Ontario", "Mexico: Jalisco",
                      "USA: SD, Minnehaha County"]:
            self.assertTrue(too_broad_for_name_match(label), label)

    def test_names_with_a_locality_still_match(self):
        for label in ["USA: ND, Fargo", "Tempe, Arizona", "UK: London, Camden", "North Synthetic Sewershed"]:
            self.assertFalse(too_broad_for_name_match(label), label)

    def test_us_state_rule_and_geonames_lookups_are_unchanged(self):
        self.assertTrue(is_state_only_location("USA: North Dakota"))
        self.assertFalse(is_state_only_location("Peru: Lima"))  # still looked up in GeoNames

    def test_same_region_name_without_coordinates_is_not_the_same_location(self):
        from add_temporal_geographic import enrich_pairs

        metadata = pd.DataFrame({"Sample_ID": ["A", "B"], "Collection_Date": pd.to_datetime(["2026-01-01"] * 2),
                                 "Location_Name": ["Canada: Ontario"] * 2, "Latitude": [np.nan] * 2,
                                 "Longitude": [np.nan] * 2})
        pairs = pd.DataFrame({"Sample_ID_1": ["A"], "Sample_ID_2": ["B"]})
        enriched = enrich_pairs(metadata, pairs)
        self.assertTrue(pd.isna(enriched["Same_Location"].iloc[0]))

    def test_model_level_cannot_make_a_state_more_specific(self):
        row = pd.Series({"Location_Name": "USA: Arizona", "Latitude": np.nan, "Longitude": np.nan,
                         "Geographic_Precision": ""})
        comparison, _ = geography.compare_location(row, "Arizona", "City or town")
        self.assertEqual(comparison, "Same as original")
        comparison, _ = geography.compare_location(row, "Tempe, Arizona", "City or town")
        self.assertEqual(comparison, "More specific than original")


class PreanalysisCoordinatesTest(unittest.TestCase):
    """Finding L-P0: approving an unrelated field blanked the sample's provided coordinates."""

    def test_unrelated_approval_keeps_coordinates_and_place(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "metadata.csv"
            pd.DataFrame({"Accession": ["MN908947.3"], "Location_Name": ["Tempe, Arizona"],
                          "Latitude": [33.4255], "Longitude": [-111.94], "Collection_Date": ["2020-01-05"]}
                         ).to_csv(path, index=False)
            derived = pd.DataFrame({
                "Sample_ID": ["MN908947.3"], "Sample_Source": ["Individual sequence"],
                "Enrichment_Sources": ["PMID 1: Sample_Type"], "Location_Name": ["Tempe, Arizona"],
                "Original_Location_Name": ["Tempe, Arizona"], "Latitude": [33.4255], "Original_Latitude": [33.4255],
                "Longitude": [-111.94], "Original_Longitude": [-111.94], "Coordinate_Source": ["Provided"],
                "Collection_Date": [pd.Timestamp("2020-01-05")],
                "Original_Collection_Date": [pd.Timestamp("2020-01-05")]})
            from literature.preanalysis import INDIVIDUAL
            derived["Sample_Source"] = INDIVIDUAL
            write_individual_metadata(path, derived)
            written = pd.read_csv(path)
        self.assertAlmostEqual(written["Latitude"].iloc[0], 33.4255)
        self.assertAlmostEqual(written["Longitude"].iloc[0], -111.94)
        self.assertEqual(written["Location_Name"].iloc[0], "Tempe, Arizona")


class LiteratureSafeguardTest(unittest.TestCase):
    def test_unauthorized_visitor_never_triggers_live_token_counting(self):
        """Finding L-P1: the server key counted tokens for any remote visitor."""

        class LiveProvider:
            is_live = True

            def count_tokens(self, *args):
                raise AssertionError("token-counting API called before authorization")

        session = {"plan": [{"Article_ID": "A", "User": "x" * 300, "Batch": 1}], "run": {}, "batches_done": []}
        with patch("literature.workflow.batch_items", return_value=session["plan"]):
            estimate = workflow.estimate_plan(session, LiveProvider(), config.ai_settings(), authorized=False)
        self.assertIn("Approximate", estimate["token_method"])

    def test_unavailable_text_is_not_counted_as_reviewed(self):
        """Finding L-P1 (wording): an article without text was reported as reviewed."""

        self.assertNotIn(review.UNAVAILABLE, review.REVIEWED)

    def test_patched_env_file_is_honoured(self):
        """Finding L-P2: tests patching ENV_FILE still read the developer's .env."""

        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / "fake.env"
            fake.write_text("AUDIT_FAKE_SETTING=from-patched-file\n", encoding="utf-8")
            with patch.object(config, "ENV_FILE", fake), patch.dict(os.environ, {}, clear=False):
                os.environ.pop("AUDIT_FAKE_SETTING", None)
                config.load_env_file()
                self.assertEqual(os.environ.get("AUDIT_FAKE_SETTING"), "from-patched-file")

    def test_literature_csv_downloads_escape_formulas(self):
        """Finding S-P2: literature CSVs were not formula-escaped."""

        session = {"publications": pd.DataFrame({"Title": ['=HYPERLINK("http://example.invalid","x")']}),
                   "plan": [], "facts": [], "applied": None, "run": {}, "source_label": "", "synthetic": True,
                   "discovery_notes": [], "decisions": {}}
        content, _ = workflow.downloads(session)["literature_publication_candidates.csv"]
        self.assertIn(b"'=HYPERLINK", content)


class HostileWorkbookTest(unittest.TestCase):
    """Findings S1 and S2: tiny hostile XLSX files hung a thread or used hundreds of MB."""

    def test_claimed_dimension_is_ignored(self):
        from final_system_audit import dimension_bomb_xlsx

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dimension.xlsx"
            dimension_bomb_xlsx(path)
            started = time.perf_counter()
            table = excel_tables.read_sheet(path)
            self.assertLess(time.perf_counter() - started, 10)
        self.assertEqual(len(table), 1)
        self.assertEqual(list(table.columns)[:2], ["Sample_ID", "Position"])

    def test_huge_shared_strings_are_refused_before_opening(self):
        from final_system_audit import shared_strings_bomb_xlsx

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "strings.xlsx"
            shared_strings_bomb_xlsx(path, megabytes=40)
            with self.assertRaises(excel_tables.WorkbookTooLarge):
                excel_tables.describe_sheets(path)


class FigureTextTest(unittest.TestCase):
    def test_dollar_signs_are_drawn_as_text(self):
        """Finding S-P2: a '$' in a site name stopped most figures from being drawn."""

        import matplotlib
        from genomics import figures  # noqa: F401 - sets the rcParams

        self.assertFalse(matplotlib.rcParams["text.parse_math"])
        from matplotlib.figure import Figure
        figure = Figure()
        figure.add_subplot().set_title(r"Site $\frac{a$ C")
        figure.savefig(io.BytesIO(), format="png")


if __name__ == "__main__":
    unittest.main()
