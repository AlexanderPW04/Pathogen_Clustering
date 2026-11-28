"""Regression tests for the final release remediation (docs/FINAL_RELEASE_REPORT.md).

Each test names the finding it covers (docs/FINAL_SYSTEM_AUDIT_FINDINGS.md). Data are SYNTHETIC.
Expected values are worked out independently of the code under test: rounding intervals by
exact fractions, codons from the fixture strings, distances by the haversine formula.
"""

import io
import math
import os
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "validation"))

from annotation_fixtures import write_gff3  # noqa: E402
from test_overdispersion import phase1_like_evidence  # noqa: E402
from test_phase4a_import import RECORDS, REFERENCE_SEQUENCE, long_table  # noqa: E402
from test_variant_evidence import evidence_from_rows, row  # noqa: E402

import app as webapp  # noqa: E402
import literature_view  # noqa: E402
from add_temporal_geographic import enrich_pairs, haversine_km  # noqa: E402
from check_published_datasets import run_import  # noqa: E402
from detect_potential_clusters import find_related_pairs  # noqa: E402
from genomics import beta_binomial as bb  # noqa: E402
from genomics import longitudinal as L  # noqa: E402
from genomics.canonical_model import canonical_samples  # noqa: E402
from genomics.collection_dates import parse_collection_dates  # noqa: E402
from genomics.column_detection import detect_columns  # noqa: E402
from genomics.excel_tables import unique_headers  # noqa: E402
from genomics.file_formats import read_delimited  # noqa: E402
from genomics.genome_annotation import load_annotation  # noqa: E402
from genomics.import_options import PERCENT, header_unit, settle_frequency_unit, shift_decimal  # noqa: E402
from genomics.longitudinal_analysis import finish_family, sampling_events  # noqa: E402
from genomics.overdispersion_analysis import (  # noqa: E402
    MORE_THAN_TWO, SINGLE_LIBRARY, run_overdispersion_analysis, sensitivity_table)
from genomics.pooled_observations import coverage_provenance, pooled_sample_records  # noqa: E402
from genomics.quality_control import MISMATCHED_REFERENCE_STATUS, reference_compatibility  # noqa: E402
from genomics.snv_consequences import (  # noqa: E402
    START_ALTERNATIVE, START_LOST, SYNONYMOUS, UNSUPPORTED_CONSEQUENCE, annotate_variants)
from genomics.variant_evidence import (  # noqa: E402
    DECIMAL_PLACES, SIGNIFICANT_DIGITS, SUPPLIED_NO_DEPTH, WRITTEN_PRECISION, compatible_counts,
    reconstruction_check, reference_warning)
from literature.providers import check_local_model_url  # noqa: E402
from validate_inputs import load_metadata, validate_metadata  # noqa: E402
from wastewater.processed_snv import decimal_places, load_processed_snvs  # noqa: E402


def brute_force_counts(text, depth):
    """Whole counts k with |k/depth - value| <= half a unit of the last written digit (exact fractions)."""

    value = Fraction(Decimal(text))
    places = max(0, -Decimal(text).as_tuple().exponent)
    half = Fraction(1, 2 * 10 ** places)
    return [k for k in range(depth + 1) if abs(Fraction(k, depth) - value) <= half]


# ---------------------------------------------------------------------------
# F-16: precision-aware count reconstruction
# ---------------------------------------------------------------------------

class ReconstructionPrecisionTest(unittest.TestCase):
    def test_written_decimal_places(self):
        self.assertEqual(decimal_places("0.0012"), 4)
        self.assertEqual(decimal_places("0.0120"), 4)  # a written trailing zero counts
        self.assertEqual(decimal_places("1.2e-05"), 6)
        self.assertEqual(decimal_places("1E-3"), 3)
        self.assertEqual(decimal_places("1"), 0)
        self.assertEqual(decimal_places("0.5", 2), 3)  # 0.5% = 0.005
        self.assertIsNone(decimal_places("NA"))

    def test_rounding_interval_matches_exact_fractions(self):
        rng = np.random.default_rng(16)
        for _ in range(300):
            depth = int(rng.integers(1, 5000))
            places = int(rng.integers(1, 6))
            text = f"{rng.integers(0, depth + 1) / depth:.{places}f}"
            if float(text) <= 0:
                continue
            low, high = compatible_counts(Decimal(text), depth, Decimal(5).scaleb(-places - 1))
            expected = brute_force_counts(text, depth)
            got = list(range(low, high + 1)) if low <= high else []
            self.assertEqual(got, expected, (text, depth))

    def test_fixed_decimal_table_does_not_invent_a_unique_count(self):
        # A four-decimal table (every value written with 4 decimals) at depth 100,000: '0.0012' covers
        # 0.00115-0.00125, i.e. 115-125 reads. 120 must not be reported as the count.
        texts = [f"{k / 10000:.4f}" for k in range(1201, 1226)] + ["0.0012"]
        values = [float(text) for text in texts]
        digits = [len(text.replace("0.", "").lstrip("0")) for text in texts]
        counts, details = reconstruction_check(values, [100000] * len(values), digits, [4] * len(values))
        self.assertIn(DECIMAL_PLACES, details["convention"])
        self.assertTrue(np.isnan(counts[-1]))
        self.assertEqual(details["records"][-1][1], "115-125")
        self.assertEqual(brute_force_counts("0.0012", 100000), list(range(115, 126)))

    def test_significant_digit_table_reconstructs_unique_counts(self):
        rng = np.random.default_rng(6)
        depths = rng.integers(200, 12000, 40)
        truth = [int(rng.integers(1, depth)) for depth in depths]
        texts = [f"{k / n:.6g}" for k, n in zip(truth, depths)]
        values = [float(text) for text in texts]
        digits = [len(text.replace(".", "").lstrip("0")) for text in texts]
        decimals = [decimal_places(text) for text in texts]
        counts, details = reconstruction_check(values, depths, digits, decimals)
        self.assertIn(SIGNIFICANT_DIGITS, details["convention"])
        self.assertEqual(list(counts.astype(int)), truth)

    def test_low_depth_unique_high_depth_ambiguous_and_frequency_one(self):
        counts, details = reconstruction_check([0.14, 0.14, 1.0], [50, 1000, 500], [2, 2, 1], [2, 2, 0])
        self.assertEqual(details["convention"], WRITTEN_PRECISION)
        self.assertEqual(counts[0], 7)
        self.assertTrue(np.isnan(counts[1]))  # 135-145 reads fit
        self.assertTrue(np.isnan(counts[2]))  # '1' alone covers 0.5-1.0
        self.assertEqual(details["ambiguous"], 2)

    def test_csv_text_and_percent_precision_are_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "snvs.csv"
            pd.DataFrame([row("S1", 10, "A", "G", "0.0120", 500)]).to_csv(path, index=False)
            data, _ = load_processed_snvs(path)
        self.assertEqual(data["Source_Frequency_Text"].iloc[0], "0.0120")
        self.assertEqual(int(data["Frequency_Decimals"].iloc[0]), 4)
        percent = pd.DataFrame([row("S1", 10, "A", "G", "0.005", 500, Source_Alt_Frequency_Original="0.50")])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "snvs.csv"
            percent.to_csv(path, index=False)
            data, _ = load_processed_snvs(path)
        self.assertEqual(data["Source_Frequency_Unit"].iloc[0], "percent")
        self.assertEqual(int(data["Frequency_Decimals"].iloc[0]), 4)

    def test_supplied_counts_are_not_reconstructed_and_ambiguous_ones_get_no_interval(self):
        evidence, _ = evidence_from_rows([row("S1", 10, "A", "G", "0.2", 200, 40),
                                          row("S2", 10, "A", "G", "0.14", 1000)])
        supplied, ambiguous = evidence.iloc[0], evidence.iloc[1]
        self.assertEqual(supplied["Count_Reconstruction"], "Not needed: counts supplied")
        self.assertTrue(ambiguous["Count_Reconstruction"].startswith("Not reconstructed: several"))
        self.assertTrue(pd.isna(ambiguous["Alt_Read_Count"]))
        self.assertTrue(pd.isna(ambiguous["Wilson_Lower"]))
        self.assertEqual(ambiguous["Compatible_Alt_Counts"], "135-145")

    @unittest.skipUnless(os.environ.get("FONTENELE_MMC2"), "set FONTENELE_MMC2 to the published mmc2.xlsx")
    def test_fontenele_rounding_rule_is_established_from_the_table(self):
        import test_variant_evidence as helpers
        data, _ = load_processed_snvs(os.environ["FONTENELE_MMC2"])
        variants = helpers.pooled_variant_records(data, "mmc2")
        samples = pd.DataFrame({"Sample_ID": sorted(variants["Sample_ID"].unique()), "Genome_Coverage_Percent": np.nan})
        variants, _, _ = helpers.apply_pooled_quality_control(variants, samples)
        evidence, details = helpers.build_variant_evidence(variants, None, helpers.reference_verification(variants))
        self.assertEqual(details["convention"], "Significant digits (6)")
        self.assertEqual(details["unique"], 7973)


# ---------------------------------------------------------------------------
# F-17: alternative initiation codons
# ---------------------------------------------------------------------------

class InitiationCodonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        path = write_gff3(Path(cls.folder.name))
        cls.tables = {code: load_annotation(path, genetic_code=code) for code in (1, 4, 11)}
        cls.unsupported = load_annotation(path, genetic_code=99)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def consequence(self, code, position, ref, alt, cds, annotation=None):
        variants = pd.DataFrame([{"Reference_ID": "SEGA.1", "Position": position, "Ref": ref, "Alt": alt,
                                  "Variant_Key": f"SEGA.1:{position}:{ref}>{alt}"}])
        table, _ = annotate_variants(variants, annotation or self.tables[code])
        return table[table["CDS_ID"].eq(cds)].iloc[0]

    def test_plus_strand_alternative_start_in_table_1(self):
        # P1 starts ATG at 10-12; 10 A>T gives TTG, an initiation codon of table 1.
        row = self.consequence(1, 10, "A", "T", "P1")
        self.assertEqual((row["Ref_Codon"], row["Alt_Codon"]), ("ATG", "TTG"))
        self.assertEqual(row["Consequence"], START_ALTERNATIVE)
        self.assertEqual(row["Amino_Acid_Change"], "M1M")
        self.assertIn("initiation efficiency is not established", row["Consequence_Detail"])

    def test_the_genetic_code_decides(self):
        # ATG>GTG and ATG>ATA are not initiation codons in table 1, but are in tables 4 and 11.
        for code, expected in ((1, START_LOST), (4, START_ALTERNATIVE), (11, START_ALTERNATIVE)):
            self.assertEqual(self.consequence(code, 10, "A", "G", "P1")["Consequence"], expected, code)
            self.assertEqual(self.consequence(code, 12, "G", "A", "P1")["Consequence"], expected, code)

    def test_minus_strand_start(self):
        # P2 is on the minus strand with its ATG start ending at genome position 51 (genome base T).
        row = self.consequence(1, 51, "T", "A", "P2")
        self.assertEqual((row["Ref_Codon"], row["Alt_Codon"]), ("ATG", "TTG"))
        self.assertEqual(row["Consequence"], START_ALTERNATIVE)
        self.assertEqual(self.consequence(1, 51, "T", "C", "P2")["Consequence"], START_LOST)

    def test_unrelated_classes_and_unsupported_codes_are_unchanged(self):
        self.assertEqual(self.consequence(1, 15, "T", "C", "P1")["Consequence"], SYNONYMOUS)
        variants = pd.DataFrame([{"Reference_ID": "SEGA.1", "Position": 10, "Ref": "A", "Alt": "T",
                                  "Variant_Key": "SEGA.1:10:A>T"}])
        table, _ = annotate_variants(variants, self.unsupported)  # genetic code 99 does not exist
        self.assertEqual(table.loc[table["CDS_ID"].eq("P1"), "Consequence"].iloc[0], UNSUPPORTED_CONSEQUENCE)


# ---------------------------------------------------------------------------
# F-05: one date policy for individual and pooled data
# ---------------------------------------------------------------------------

class SharedDatePolicyTest(unittest.TestCase):
    VALUES = ["2026-03-04", "2026-03", "09/2026", "Mar-2024", "01/02/2026", "13/02/2026", "01/02/26",
              "20260303", "3 Apr 2026", ""]

    def metadata(self, dates):
        return pd.DataFrame({"Accession": [f"S{i}" for i in range(len(dates))], "Pathogen": "P",
                             "Gene_Segment": "Complete genome", "Collection_Date": dates,
                             "Location_Name": "Tempe, Arizona"})

    def test_individual_and_pooled_paths_read_every_date_the_same_way(self):
        validated, errors, _ = validate_metadata(self.metadata(self.VALUES), [])
        self.assertEqual(errors, [])
        pooled = parse_collection_dates(pd.Series(self.VALUES))
        self.assertEqual(list(validated["Collection_Date_Status"]), list(pooled["Status"]))
        np.testing.assert_array_equal(validated["Collection_Date"].to_numpy(), pooled["Date"].to_numpy())

    def test_no_day_or_year_is_invented(self):
        validated, _, _ = validate_metadata(self.metadata(self.VALUES), [])
        dates = dict(zip(self.VALUES, validated["Collection_Date"]))
        for partial in ["2026-03", "09/2026", "Mar-2024", "01/02/2026", "01/02/26"]:
            self.assertTrue(pd.isna(dates[partial]), partial)
        self.assertEqual(dates["13/02/2026"], pd.Timestamp("2026-02-13"))

    def test_mixed_orders_exclude_ambiguous_dates_instead_of_refusing_the_file(self):
        warnings = []
        validated, errors, _ = validate_metadata(self.metadata(["03/04/2024", "13/04/2024"]), warnings)
        self.assertEqual(errors, [])
        self.assertTrue(pd.isna(validated["Collection_Date"].iloc[0]))
        self.assertTrue(any("can only be read day first" in text for text in warnings))
        chosen, errors, _ = validate_metadata(self.metadata(["03/04/2024", "13/04/2024"]), [], "day_first")
        self.assertEqual(chosen["Collection_Date"].iloc[0], pd.Timestamp("2024-04-03"))

    def test_invalid_dates_still_stop_the_run(self):
        _, errors, _ = validate_metadata(self.metadata(["2026-13-45", "2026-01-01"]), [])
        self.assertTrue(any("Invalid Collection_Date" in text for text in errors))


# ---------------------------------------------------------------------------
# F-20: frequency units
# ---------------------------------------------------------------------------

class FrequencyUnitTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.reference = self.folder / "reference.fasta"
        self.reference.write_text(">SYN.1 SYNTHETIC reference\n" + REFERENCE_SEQUENCE + "\n", encoding="utf-8")

    def test_header_units(self):
        for name in ["Frequency (%)", "AF_percent", "VAF pct", "Alt frequency [%]"]:
            self.assertEqual(header_unit(name), PERCENT, name)
        self.assertEqual(header_unit("VAF fraction"), "fraction")
        self.assertIsNone(header_unit("AF"))

    def test_conflicting_choice_blocks(self):
        options = {"frequency_scale": "fraction"}
        problem, _ = settle_frequency_unit({"Alt_Frequency": "Frequency (%)"}, options)
        self.assertIn("labelled as percentages", problem)
        options = {}
        problem, note = settle_frequency_unit({"Alt_Frequency": "Frequency (%)"}, options)
        self.assertIsNone(problem)
        self.assertEqual(options["frequency_scale"], PERCENT)

    def test_percent_header_below_one_is_read_as_percent_end_to_end(self):
        fraction = long_table()
        fraction_path = self.folder / "fraction.csv"
        fraction.to_csv(fraction_path, index=False)
        percent = long_table(Alt_Frequency="Frequency (%)")
        percent["Frequency (%)"] = [shift_decimal(text, -2) for text in fraction["Alt_Frequency"]]
        # Every value of this table is below 1 except none: make them all small to test the old trap.
        percent = percent.drop(columns=["Alt_Depth"])
        fraction = fraction.drop(columns=["Alt_Depth"])
        fraction.to_csv(fraction_path, index=False)
        percent_path = self.folder / "percent.csv"
        percent.to_csv(percent_path, index=False)
        review, result, _ = run_import([{"path": percent_path, "role": "snv"},
                                        {"path": self.reference, "role": "reference"}])
        self.assertTrue(review["ready"], review["problems"])
        _, expected, _ = run_import([{"path": fraction_path, "role": "snv"},
                                     {"path": self.reference, "role": "reference"}])
        got = result["tables"]["canonical_variant_observations.csv"].sort_values(["Sample_ID", "Genome_Position"])
        want = expected["tables"]["canonical_variant_observations.csv"].sort_values(["Sample_ID", "Genome_Position"])
        np.testing.assert_allclose(got["Reported_VAF"].astype(float), want["Reported_VAF"].astype(float), atol=1e-15)
        provenance = result["tables"]["import_provenance.csv"]
        self.assertTrue(provenance["Transformation"].str.contains("unit column header").any())

    def test_small_percentages_are_not_mistaken_for_fractions(self):
        table = long_table(Alt_Frequency="AF_percent").drop(columns=["Alt_Depth"])
        table["AF_percent"] = ["0.5", "0.25", "0.8", "0.1", "0.9", "0.4"]  # all below 1 percent
        path = self.folder / "small.csv"
        table.to_csv(path, index=False)
        review, result, _ = run_import([{"path": path, "role": "snv"}, {"path": self.reference, "role": "reference"}])
        self.assertTrue(review["ready"], review["problems"])
        reported = result["tables"]["canonical_variant_observations.csv"]["Reported_VAF"].astype(float)
        self.assertLessEqual(reported.max(), 0.009 + 1e-12)


# ---------------------------------------------------------------------------
# F-21: verified mismatched references
# ---------------------------------------------------------------------------

class MismatchedReferenceTest(unittest.TestCase):
    def test_whole_group_is_blocked_and_other_labels_are_not(self):
        variants = pd.DataFrame({"Reference_ID": ["A"] * 4 + ["B"] * 5,
                                 "QC_Reference_Base": ["Pass"] * 4 + ["Pass"] + ["Fail (Ref base does not match "
                                                                                  "the reference)"] * 4})
        result = reference_compatibility(variants, reference={"Reference_ID": "A"})
        self.assertTrue(all(value.startswith("Pass") for value in result[:4]))
        self.assertTrue(all(value.startswith("Fail") for value in result[4:]))  # including the chance match

    def test_zero_based_table_is_blocked_until_the_numbering_is_corrected(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        reference = folder / "reference.fasta"
        reference.write_text(">SYN.1 SYNTHETIC reference\n" + REFERENCE_SEQUENCE + "\n", encoding="utf-8")
        table = long_table()
        table["Position"] = table["Position"] - 1  # the source wrote 0-based positions
        path = folder / "zero_based.csv"
        table.to_csv(path, index=False)
        review, result, _ = run_import([{"path": path, "role": "snv"}, {"path": reference, "role": "reference"}],
                                       settings={"qc_mode": "exploratory"})
        # Exploratory mode would keep ordinary QC failures; it cannot keep a verified mismatch.
        self.assertIsNotNone(result, review["problems"])
        variants = result["pooled"]["variants"]
        self.assertFalse(variants["Analysis_Included"].any())
        self.assertTrue(variants["Quality_Status"].eq(MISMATCHED_REFERENCE_STATUS).all())
        self.assertEqual(result["tables"]["reference_verification.csv"]["Status"].iloc[0], "Verified mismatch")
        self.assertTrue(any("including records whose own reference base happens to match" in text
                            for text in result["notes"].get("quality", [])))
        review, result, _ = run_import([{"path": path, "role": "snv", "options": {"position_base": "0"}},
                                        {"path": reference, "role": "reference"}])
        self.assertTrue(review["ready"], review["problems"])
        self.assertTrue(result["pooled"]["variants"]["Analysis_Included"].all())


# ---------------------------------------------------------------------------
# F-18, F-19, F-22, F-23
# ---------------------------------------------------------------------------

class ReviewMatchesRunTest(unittest.TestCase):
    def test_invalid_latitude_is_caught_at_review(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        fasta = folder / "sequences.fasta"
        fasta.write_text(">S1\n" + "ACGT" * 30 + "\n>S2\n" + "ACGT" * 30 + "\n", encoding="utf-8")
        metadata = folder / "metadata.csv"
        pd.DataFrame({"Accession": ["S1", "S2"], "Pathogen": ["P", "P"], "Collection_Date": ["2026-01-01"] * 2,
                      "Location_Name": ["Tempe, Arizona"] * 2, "Latitude": ["95", "33.4"],
                      "Longitude": ["-111.9", "-111.9"]}).to_csv(metadata, index=False)
        review, _, _ = run_import([{"path": fasta, "role": "fasta"}, {"path": metadata, "role": "metadata"}],
                                  options={"complete_genomes": True})
        self.assertFalse(review["ready"])
        self.assertTrue(any("would refuse the individual-sequence metadata" in text and "Latitude" in text
                            for text in review["problems"]), review["problems"])


class CoverageProvenanceTest(unittest.TestCase):
    def test_both_values_are_kept_and_the_calculated_one_decides(self):
        source, text = coverage_provenance(80.0, 100.0, "", 10, 120)
        self.assertEqual(source, "Calculated from per-position depth")
        self.assertIn("differs", text)
        snv = pd.DataFrame({"Sample_ID": ["S1"], "Reference_Genome": ["SYN.1"], "Collection_Date": [pd.NaT],
                            "Location_Name": ["North"]})
        metadata = pd.DataFrame({"Sample_ID": ["S1"], "Genome_Coverage_Percent": [80.0], "Mean_Depth": [np.nan],
                                 "Latitude": [np.nan], "Longitude": [np.nan]})
        positions = pd.DataFrame({"Sample_ID": "S1", "Reference_ID": "SYN.1", "Position": range(1, 121),
                                  "Depth": 50})
        samples = pooled_sample_records(snv, "test", metadata, positions, {"SYN.1": 120}, 10)
        self.assertEqual(samples["Supplied_Genome_Coverage_Percent"].iloc[0], 80.0)
        self.assertEqual(samples["Calculated_Genome_Coverage_Percent"].iloc[0], 100.0)
        self.assertEqual(samples["Genome_Coverage_Percent"].iloc[0], 100.0)
        self.assertIn("Both are kept", samples["Coverage_Information"].iloc[0])

    def test_incomplete_positions_keep_the_supplied_value_and_say_why(self):
        source, text = coverage_provenance(80.0, None, "Depth listed for 10 of 120 reference positions", 10, 120)
        self.assertEqual(source, "Supplied in metadata")
        self.assertIn("Not recalculated", text)


class DuplicateHeaderTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def test_every_copy_keeps_its_column_number_and_must_be_chosen(self):
        self.assertEqual(unique_headers(["AF", "POS", "AF", ""]), ["AF (column 1)", "POS", "AF (column 3)", "Unnamed: 3"])
        text = "Sample,POS,REF,ALT,AF,DP,AF\nS1,10,A,G,0.2,100,0.3\n"
        for name, separator in (("dup.csv", ","), ("dup.tsv", "\t")):
            path = self.folder / name
            path.write_text(text.replace(",", separator), encoding="utf-8")
            table = read_delimited(path, separator)
            self.assertEqual(list(table.columns)[4], "AF (column 5)")
            self.assertEqual(table["AF (column 7)"].iloc[0], "0.3")  # the second copy is not lost
            match = {m["field"]: m for m in detect_columns(table.columns, "snv")}["Alt_Frequency"]
            self.assertEqual(match["status"], "ambiguous")
        workbook = self.folder / "dup.xlsx"
        pd.DataFrame([["S1", 10, "A", "G", 0.2, 100, 0.3]],
                     columns=["Sample", "POS", "REF", "ALT", "AF", "DP", "AF"]).to_excel(workbook, index=False)
        from genomics.file_formats import read_table
        self.assertIn("AF (column 7)", read_table(workbook).columns)

    def test_command_line_loaders_refuse_repeated_needed_headers(self):
        path = self.folder / "metadata.csv"
        path.write_text("Accession,Collection_Date,Collection_Date\nS1,2026-01-01,2026-02-01\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "repeated column headers"):
            load_metadata(path)
        snv = self.folder / "snvs.csv"
        snv.write_text("Sample_ID,Reference_Genome,Position,Ref,Alt,Alt_Frequency,Read_Depth,Alt_Frequency\n"
                       "S1,R.1,10,A,G,0.2,100,0.3\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "repeated column headers"):
            load_processed_snvs(snv)


class ApprovedMetadataProvenanceTest(unittest.TestCase):
    def test_canonical_samples_record_approved_values(self):
        samples = pd.DataFrame({"Sample_ID": ["A", "B"], "Collection_Date": [pd.NaT, pd.NaT],
                                "Location_Name": ["Approved site", "B site"], "Latitude": [1.0, np.nan],
                                "Longitude": [2.0, np.nan], "Geographic_Precision": ["Publication", ""],
                                "Genome_Coverage_Percent": np.nan, "Mean_Depth": np.nan,
                                "Coverage_Information": "", "Data_Source": "test"})
        variants = pd.DataFrame({"Sample_ID": ["A", "B"], "Reference_ID": ["R.1", "R.1"]})
        result = {"pooled": {"samples": samples, "variants": variants, "metadata_supplied": False},
                  "tables": {}, "metadata_overrides": {"A": {
                      "Location_Name": "Approved site",
                      "_provenance": {"Changes": "Location_Name: (blank) -> Approved site",
                                      "Evidence": "Location_Name from PMID:1 (P1)"}}}}
        table = canonical_samples(result).set_index("Sample_ID")
        self.assertEqual(table.loc["A", "Approval_Status"], "Approved by the reviewer")
        self.assertIn("PMID:1", table.loc["A", "Publication_Evidence"])
        self.assertIn("Approved publication evidence for Location_Name", table.loc["A", "Metadata_Source"])
        self.assertEqual(table.loc["B", "Approved_Metadata_Changes"], "")


# ---------------------------------------------------------------------------
# P3 findings
# ---------------------------------------------------------------------------

class MinorFindingsTest(unittest.TestCase):
    def test_f24_reference_levels_are_not_confused(self):
        partly = "Verified compatible, with record-level mismatches"
        self.assertIn("this record's base matches", reference_warning(partly, "Pass")[0])
        self.assertEqual(reference_warning(partly, "Fail (Ref base does not match the reference)"),
                         ["reference base does not match"])
        self.assertEqual(reference_warning("Verified compatible", "Pass"), [])

    def test_f25_sensitivity_rows_say_whether_they_are_used(self):
        evidence = phase1_like_evidence(["S1"])
        evidence["QC_Status"] = ["Retained"] * (len(evidence) - 1) + ["Excluded by paper preset: variant depth"]
        evidence["Analysis_Included"] = [True] * (len(evidence) - 1) + [False]
        table = sensitivity_table(evidence, [(0.02, "Hypothetical")])
        self.assertIn("Diagnostic only (excluded from analyses by QC)", set(table["Sensitivity_Use"]))
        self.assertIn("QC_Status", table.columns)

    def test_f26_replicate_labels_follow_the_specimen_structure(self):
        evidence = pd.concat([phase1_like_evidence(["ONE"], specimen="SOLO", seed=1),
                              phase1_like_evidence(["T1", "T2", "T3"], specimen="TRIPLE", seed=2)],
                             ignore_index=True)
        status = run_overdispersion_analysis(evidence, None, [])["evidence"].groupby("Sample_ID")[
            "Calibration_Status"].first()
        self.assertEqual(status["ONE"], SINGLE_LIBRARY)
        self.assertTrue((status[["T1", "T2", "T3"]] == MORE_THAN_TWO).all())

    def test_f27_supplied_count_without_depth_is_kept(self):
        evidence, _ = evidence_from_rows([row("S1", 10, "A", "G", "0.2", "", 40)])
        record = evidence.iloc[0]
        self.assertEqual(record["Alt_Count_Source"], SUPPLIED_NO_DEPTH)
        self.assertEqual(record["Alt_Read_Count"], 40)
        self.assertTrue(pd.isna(record["Total_Depth"]) and pd.isna(record["Wilson_Lower"]))
        self.assertEqual(record["VAF"], 0.2)  # the reported value; no count-based VAF without a denominator

    def test_f28_beta_binomial_inputs(self):
        for p in [float("nan"), float("inf"), -0.01, 1.01, "x"]:
            with self.assertRaises(ValueError):
                bb.pmf_all(10, p, 0.1)
        with self.assertRaises(ValueError):
            bb.log_pmf(float("nan"), 10, 0.5, 0.1)
        self.assertAlmostEqual(float(bb.pmf_all(10, 0.0, 0.1)[0]), 1.0)
        self.assertAlmostEqual(float(bb.pmf_all(10, 1.0, 0.1)[-1]), 1.0)
        self.assertAlmostEqual(float(bb.pmf_all(25, 0.3, 0.0).sum()), 1.0)

    def test_f30_distance_cutoff_uses_full_precision(self):
        # Two points on the equator: longitude difference d gives 6371.0088 * d (radians) km apart.
        degrees = math.degrees(50.0004 / 6371.0088)
        exact = haversine_km(0.0, 0.0, 0.0, degrees)
        self.assertGreater(exact, 50.0)
        metadata = pd.DataFrame({"Sample_ID": ["A", "B"], "Collection_Date": pd.to_datetime(["2026-01-01"] * 2),
                                 "Latitude": [0.0, 0.0], "Longitude": [0.0, degrees], "Location_Name": ["x", "y"]})
        pairs = pd.DataFrame({"Sample_ID_1": ["A"], "Sample_ID_2": ["B"], "P_Distance": [0.0],
                              "Comparable_Positions": [100], "Differences": [0]})
        enriched = enrich_pairs(metadata, pairs)
        self.assertGreater(float(enriched["Km_Apart"].iloc[0]), 50.0)
        self.assertEqual(len(find_related_pairs(enriched, 0.05, 14, 50)), 0)

    def test_f31_failed_mapping_reports_no_reference_coverage(self):
        from genomics import sequence_variants
        data = pd.DataFrame({"Sample_ID": ["S1"], "Sequence": ["ACGT" * 30], "Collection_Date": [pd.NaT],
                             "Location_Name": ["x"], "Gene_Segment": ["Complete genome"]})
        reference = {"Reference_ID": "SYN.1", "Length": 120, "Sequence": REFERENCE_SEQUENCE}
        with patch.object(sequence_variants, "align_with_reference", side_effect=RuntimeError("MAFFT failed")):
            result = sequence_variants.build_individual_profiles(data, reference, "mafft", "test")
        sample = result["samples"].iloc[0]
        self.assertTrue(pd.isna(sample["Genome_Coverage_Percent"]))
        self.assertIn("unavailable", sample["Coverage_Information"])


# ---------------------------------------------------------------------------
# F-33 and the proxy rule (5.2)
# ---------------------------------------------------------------------------

class HardeningTest(unittest.TestCase):
    def setUp(self):
        webapp.app.config["TESTING"] = True
        self.client = webapp.app.test_client()

    def test_security_headers(self):
        response = self.client.get("/")
        headers = response.headers
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("Strict-Transport-Security", headers)  # plain-http localhost is not forced to HTTPS
        nonce = headers["Content-Security-Policy"].split("'nonce-")[1].split("'")[0]
        page = response.get_data(as_text=True)
        self.assertEqual(page.count("<script"), page.count(f'nonce="{nonce}"'))
        self.assertNotIn("onclick=", page)

    def test_oversized_text_field_gets_its_own_message(self):
        response = self.client.post("/review", data={"publication_ids": "x" * 600000,
                                                     "files": (io.BytesIO(b"a,b\n"), "a.csv")},
                                    content_type="multipart/form-data")
        self.assertEqual(response.status_code, 413)
        self.assertIn("A form field was too large", response.get_data(as_text=True))

    def test_evicted_uploads_are_explained(self):
        with webapp.STAGED_LOCK:
            webapp.STAGED_GONE["gone-token"] = webapp.GONE_EVICTED
        self.assertIn("yours was the oldest", webapp.files_gone_message("gone-token"))
        self.assertIn("Upload the files again", webapp.files_gone_message("gone-token"))
        self.assertEqual(webapp.files_gone_message("never-seen"), webapp.FILES_GONE)

    def test_named_field_uploads_share_one_decompression_budget(self):
        import gzip
        from werkzeug.datastructures import FileStorage
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        payload = gzip.compress(b"a" * 4000)
        budget = {"remaining": 6000}
        webapp.save_upload(FileStorage(io.BytesIO(payload), "one.csv.gz"), folder, "one", budget)
        with self.assertRaises(ValueError):
            webapp.save_upload(FileStorage(io.BytesIO(payload), "two.csv.gz"), folder, "two", budget)

    def test_only_old_application_folders_are_cleaned(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        old, young, other = root / "run_old", root / "run_young", root / "someone_else"
        for folder in (old, young, other):
            folder.mkdir()
        stale = 10 * 3600
        os.utime(old, (os.path.getatime(old) - stale, os.path.getmtime(old) - stale))
        os.utime(other, (os.path.getatime(other) - stale, os.path.getmtime(other) - stale))
        with patch.object(webapp, "RUN_ROOT", root):
            self.assertEqual(webapp.clean_run_folders(), 1)
        self.assertFalse(old.exists())
        self.assertTrue(young.exists() and other.exists())

    def test_local_model_endpoint_rules(self):
        check_local_model_url("http://localhost:8080/v1")
        check_local_model_url("https://models.example.org/v1")
        for url in ["http://10.0.0.5/v1", "http://user:secret@localhost/", "file:///etc/passwd"]:
            with self.assertRaises(ValueError):
                check_local_model_url(url)

    def test_forwarded_or_hosted_requests_are_never_the_server_computer(self):
        with patch.dict(os.environ, {"AI_ACCESS_CODE": "", "RENDER": "", "TRUST_LOOPBACK": ""}):
            self.assertTrue(literature_view.live_request_allowed("127.0.0.1", None, {}))
            self.assertFalse(literature_view.live_request_allowed("127.0.0.1", None, {"X-Forwarded-For": "1.2.3.4"}))
            self.assertFalse(literature_view.live_request_allowed("127.0.0.1", None, {"Forwarded": "for=1.2.3.4"}))
            self.assertFalse(literature_view.live_request_allowed("10.0.0.7", None, {"X-Forwarded-For": "127.0.0.1"}))
        with patch.dict(os.environ, {"AI_ACCESS_CODE": "", "RENDER": "true"}):
            self.assertFalse(literature_view.live_request_allowed("127.0.0.1", None, {}))
        with patch.dict(os.environ, {"AI_ACCESS_CODE": "", "RENDER": "", "TRUST_LOOPBACK": "false"}):
            self.assertFalse(literature_view.live_request_allowed("127.0.0.1", None, {}))
        with patch.dict(os.environ, {"AI_ACCESS_CODE": "abc", "RENDER": "true"}):
            self.assertTrue(literature_view.live_request_allowed("203.0.113.9", "abc", {"X-Forwarded-For": "x"}))
            self.assertFalse(literature_view.live_request_allowed("127.0.0.1", "", {}))

    def test_proxied_claude_check_makes_no_request(self):
        with patch.dict(os.environ, {"AI_ENRICHMENT_ENABLED": "true", "ANTHROPIC_API_KEY": "test-not-a-key",
                                     "AI_ACCESS_CODE": "", "RENDER": ""}), \
                patch("anthropic.Anthropic") as client:
            status = literature_view.check_claude("127.0.0.1", None, {"X-Forwarded-For": "198.51.100.4"})
        client.assert_not_called()
        self.assertNotEqual(status["status"], "Operational")


# ---------------------------------------------------------------------------
# Longitudinal safeguards (F-38 and the common slope)
# ---------------------------------------------------------------------------

class LongitudinalSafeguardTest(unittest.TestCase):
    def frame(self, design):
        rows = []
        for site, days in design.items():
            for day in days:
                rows.append({"Location_Name": site, "Days": float(day), "Usable_Depth": 1000,
                             "Alt_Reads": 200 + day})
        return pd.DataFrame(rows)

    def test_repeated_measurement_rule(self):
        self.assertTrue(L.repeated_measurement_problem([2, 2, 2, 2]))  # two rounds, however staggered
        self.assertEqual(L.repeated_measurement_problem([4]), "")
        self.assertEqual(L.repeated_measurement_problem([3, 3, 1]), "")
        self.assertTrue(L.repeated_measurement_problem([3, 2, 2]))

    def test_two_staggered_rounds_are_not_modeled(self):
        fit = L.fit_count_trend(self.frame({"A": [0, 60], "B": [10, 70], "C": [20, 80], "D": [30, 90]}))
        self.assertFalse(fit["fitted"])
        self.assertIn("Too few repeated measurements within sites", fit["reason"])

    def test_same_date_specimens_are_one_sampling_event(self):
        biological = pd.DataFrame({"Variant_Key": ["K"] * 3, "Location_Name": ["A"] * 3,
                                   "Specimen_ID": ["s1", "s2", "s3"],
                                   "Collection_Date": pd.to_datetime(["2026-01-01", "2026-01-01", "2026-02-01"]),
                                   "Alt_Reads": [10, 20, 30], "Usable_Depth": [100, 200, 300], "Libraries": [1, 2, 1],
                                   "Detected": [True, True, False]})
        events = sampling_events(biological)
        self.assertEqual(len(events), 2)
        first = events.iloc[0]
        self.assertEqual((first["Alt_Reads"], first["Usable_Depth"], first["Specimens"], first["Libraries"]),
                         (30, 300, 2, 3))

    def test_different_site_trajectories_withhold_the_direction(self):
        rows = [{"Status": "Fitted", "P_Value": 0.001, "Slope_Log_Odds_Per_30_Days": 0.5, "Unknown_Observations": 0,
                 "Site_Slope_Test_P": 0.01, "Units": 6, "Variant_Key": "differ"},
                {"Status": "Fitted", "P_Value": 0.002, "Slope_Log_Odds_Per_30_Days": 0.5, "Unknown_Observations": 0,
                 "Site_Slope_Test_P": 0.6, "Units": 6, "Variant_Key": "alike"}]
        frame = finish_family(rows, "test").set_index("Variant_Key")
        self.assertEqual(frame.loc["differ", "Change_Category"], L.SITE_TRAJECTORIES_DIFFER)
        self.assertEqual(frame.loc["alike", "Change_Category"], "Increasing")
        self.assertEqual(int(frame["Tests_In_Family"].iloc[0]), 2)  # the family is unchanged
        self.assertIn("does not show that the sites change identically", frame.loc["alike", "Site_Trajectory_Note"])


class BandTimeLimitTest(unittest.TestCase):
    """F-42: a time limit for the mixed-model bootstrap bands, without changing any model result."""

    FIXTURE = ROOT / "tests" / "fixtures" / "longitudinal_six_sites.csv"
    EXAMPLE = ROOT / "examples" / "longitudinal"

    def test_a_distant_deadline_gives_the_same_band(self):
        import time

        data = pd.read_csv(self.FIXTURE)
        free = L.bootstrap_mean_band(data, rounds=15, seed=3)
        bounded = L.bootstrap_mean_band(data, rounds=15, seed=3, deadline=time.monotonic() + 3600)
        np.testing.assert_array_equal(free[1], bounded[1])
        np.testing.assert_array_equal(free[2], bounded[2])

    def test_a_passed_deadline_gives_no_band(self):
        import time

        data = pd.read_csv(self.FIXTURE)
        with self.assertRaises(L.BandTimeLimit):
            L.bootstrap_mean_band(data, rounds=15, deadline=time.monotonic() - 1)

    def test_a_deadline_reached_partway_discards_the_band(self):
        # The clock passes the deadline after three refits: no band is built from the finished ones.
        data = pd.read_csv(self.FIXTURE)
        ticks = iter([0.0, 1.0, 2.0] + [100.0] * 50)
        with patch.object(L.time, "monotonic", lambda: next(ticks)):
            with self.assertRaises(L.BandTimeLimit):
                L.bootstrap_mean_band(data, rounds=15, seed=3, deadline=50.0)

    def test_the_limit_is_read_from_the_environment(self):
        from genomics.longitudinal_analysis import BAND_LIMIT_VARIABLE, band_time_limit

        # Blank means no limit; a set value that is not a finite number >= 0 is invalid and skips the bands
        # (never unlimited work on a server with a mistyped setting).
        cases = {"": (None, False), "  ": (None, False), "60": (60.0, False), " 0 ": (0.0, False),
                 "2.5": (2.5, False), "-1": (0.0, True), "abc": (0.0, True), "inf": (0.0, True),
                 "-inf": (0.0, True), "nan": (0.0, True), "60s": (0.0, True)}
        for text, expected in cases.items():
            with self.subTest(text=text), patch.dict(os.environ, {BAND_LIMIT_VARIABLE: text}):
                self.assertEqual(band_time_limit(), expected)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(BAND_LIMIT_VARIABLE, None)
            self.assertEqual(band_time_limit(), (None, False))

    def run_example(self, limit):
        from contextlib import redirect_stdout

        from genomics.integrated_analysis import run_integrated_analysis
        from genomics.longitudinal_analysis import BAND_LIMIT_VARIABLE

        with patch.dict(os.environ, {BAND_LIMIT_VARIABLE: limit}), redirect_stdout(io.StringIO()):
            return run_integrated_analysis(
                snv_path=str(self.EXAMPLE / "synthetic_longitudinal_snvs.csv"),
                position_path=str(self.EXAMPLE / "synthetic_longitudinal_base_counts.csv"))

    def test_a_zero_limit_labels_every_band_and_keeps_the_results(self):
        bounded = self.run_example("0")
        with patch.object(L, "bootstrap_mean_band", lambda *a, **k: (np.linspace(0, 1, 12), None, None, 0)):
            reference = self.run_example("")  # no limit; the band itself is skipped to keep the test fast
        name = "longitudinal_model_results.csv"
        pd.testing.assert_frame_equal(bounded["tables"][name], reference["tables"][name])
        summary = bounded["longitudinal"]
        self.assertGreater(summary["pooled"]["bands_time_limited"], 0)
        self.assertEqual(summary["messages"][0], summary["band_note"])  # first, so the PDF and workbook keep it
        self.assertIn("not computed", summary["band_note"])
        self.assertIn("fitted trend results", summary["band_note"])
        charts = [figure for name, figure in bounded["figures"].items() if name.startswith("longitudinal_pooled_")]
        self.assertTrue(charts)
        self.assertTrue(any("was not computed within this server's time limit (0 s" in figure["caption"]
                            for figure in charts))
        for figure in charts:  # never worded as a model failure, "no change", or weak evidence
            self.assertNotIn("resamples failed", figure["caption"])
            self.assertNotIn("low confidence", figure["caption"].lower())
        self.assertFalse(any("dark line is the mixed-effects mean" in figure["caption"] for figure in charts))
        self.assertEqual(reference["longitudinal"]["pooled"]["bands_time_limited"], 0)
        for name in ("longitudinal_observations.csv", "longitudinal_trajectories.csv",
                     "longitudinal_model_diagnostics.csv"):
            pd.testing.assert_frame_equal(bounded["tables"][name], reference["tables"][name])

    def test_an_invalid_setting_skips_the_bands_and_says_why(self):
        bounded = self.run_example("not-a-number")
        summary = bounded["longitudinal"]
        self.assertTrue(summary["pooled"]["band_limit_invalid"])
        self.assertGreater(summary["pooled"]["bands_time_limited"], 0)
        self.assertIn("is not a number of seconds", summary["band_note"])
        charts = [figure for name, figure in bounded["figures"].items() if name.startswith("longitudinal_pooled_")]
        self.assertTrue(all("setting is invalid" in figure["caption"] for figure in charts
                            if "mixed-model confidence band" in figure["caption"]))

    def test_the_pdf_longitudinal_section_records_the_omission(self):
        from genomics.report_exports import longitudinal_section

        class Page:
            def __init__(self):
                self.lines = []

            def heading(self, text):
                self.lines.append(text)

            def write(self, text, **options):
                self.lines.append(text)

        info = {"pooled": {"fitted": 5, "mutations": 5, "tests": 5, "categories": {}},
                "band_note": "4 optional mixed-model confidence band(s) were not computed: ..."}
        page = Page()
        page.y = 0.5
        longitudinal_section(page, {}, info)
        self.assertIn(info["band_note"], page.lines)

    def test_the_workbook_records_the_omission(self):
        import openpyxl

        from genomics.report_exports import XLSX_NAME, build_report, report_summary

        bounded = self.run_example("0")
        summary = report_summary(bounded, [])
        content, _ = build_report(XLSX_NAME, bounded["tables"], bounded["figures"], summary)
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True)
        cells = [cell for row in book["Summary"].iter_rows(values_only=True) for cell in row if isinstance(cell, str)]
        self.assertIn(f"[longitudinal] {bounded['longitudinal']['band_note']}", cells)

    def test_the_pdf_report_records_the_omission(self):
        from genomics import report_exports
        from genomics.report_exports import PDF_NAME, build_report, report_summary

        bounded = self.run_example("0")
        written = []
        original = report_exports.Page.write

        def recording(page, text, *args, **kwargs):
            written.append(text)
            return original(page, text, *args, **kwargs)

        with patch.object(report_exports.Page, "write", recording):
            content, _ = build_report(PDF_NAME, bounded["tables"], bounded["figures"], report_summary(bounded, []))
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertIn(bounded["longitudinal"]["band_note"], written)

    def test_the_hosted_example_releases_the_server_and_labels_the_bands(self):
        import re
        from contextlib import redirect_stdout

        from genomics.longitudinal_analysis import BAND_LIMIT_VARIABLE

        client = webapp.app.test_client()
        with patch.dict(os.environ, {BAND_LIMIT_VARIABLE: "0"}), redirect_stdout(io.StringIO()):
            review = client.post("/", data={"run_longitudinal_example": "1"}).get_data(as_text=True)
            token = re.search(r'name="token" value="([^"]+)"', review).group(1)
            page = client.post("/run", data={"token": token, "intended_mode": "pooled"}).get_data(as_text=True)
        self.assertIn("Longitudinal Monitoring", page)
        self.assertIn("optional mixed-model confidence band", page)
        self.assertIn("fitted trend results", page)
        self.assertTrue(webapp.ANALYSIS_SLOT.acquire(blocking=False))  # the busy state was released
        webapp.ANALYSIS_SLOT.release()


if __name__ == "__main__":
    unittest.main()
