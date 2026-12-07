"""Label spellings that differ only in letter case or spaces are counted as one label (user decision 2026-12-04).

Step 1 of .claude/specs/standardize/DESIGN.md with the lead's rulings (RULINGS.md): the key rule, the overview
numbers, the record of what was counted together, and every export. IDs are never merged. Two rows of one
specimen that differ only in spelling are still refused (ruling Q3). All data are invented (tests/fixtures);
every expected value is written here, worked out by hand from the fixture rows.

Step 2: look-alike IDs are warned about (never merged) in the register check, the one-off review, the study batch
preview and the command line; the review lists the label spellings before the run (ruling Q8); site and
typing links in another spelling select the same scope; pages and exports saved before the rule say so.

Amendment 1 (same day, .claude/specs/standardize/AMENDMENT_1.md): a genotype is a typing RESULT, so genotype
spellings are never counted together. Only site, typing scheme, typing version and QC rule names are; genotype
names that differ only in letter case or spaces are reported ("separate") and counted exactly as written.
"""

import io
import json
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import openpyxl
from flask import render_template_string
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surveillance_fixtures import (COHORT, CONTRACT_A, CONTRACT_B, GENOMES, NO_RUN, POOLED_REGISTER,  # noqa: E402
                                   REFERENCE_FASTA, RouteCase, cohort_files, composition, edited, flat,
                                   summary_values, table_of, to_csv)
from test_overview_scope import SAVED, cards, merged, numbers, overview_for, register, written_by  # noqa: E402
from test_specimen_relabel import HEADER as CONTRACT_HEADER, sp008_as  # noqa: E402
from test_study_corrections import fasta_of, records_of  # noqa: E402
from test_study_integration import (COHORT_FILES, FIXTURES, WebCase, csv_table, provenance, register_of,  # noqa: E402
                                    sheet_of, text_of)

import study_views  # noqa: E402
from app import app  # noqa: E402
from studies.ingest import import_batch  # noqa: E402
from studies.models import ImportBatch, Report, Specimen  # noqa: E402
from genomics import label_spelling  # noqa: E402
from genomics.label_spelling import (RESERVED, label_key, lookalikes, matching, merge_key,  # noqa: E402
                                     near_misses, shown_spelling)
from genomics.report_exports import build_workbook, overview_pdf  # noqa: E402
from genomics.surveillance_overview import (UNASSIGNED, build_overview, export_summary,  # noqa: E402
                                            overview_charts, overview_figure, overview_table, provenance_lines,
                                            select_scope, spelling_text)
from genomics.surveillance_register import NOT_STATED, parse_text  # noqa: E402

TIME = "2026-12-04 12:00 UTC"  # one analysis time, so two CSV tables can be compared row by row
# "Case S": Batch A of the input contract with four labels written in other spellings.
CASE_S = edited(CONTRACT_A, {"DEMO-SP003": {"Genotype": "genotype  a"},
                             "DEMO-SP002": {"Location_Name": "site a", "Typing_Version": "demo-v1"},
                             "DEMO-SP007": {"Location_Name": "SITE A"},
                             "DEMO-SP004": {"Typing_Scheme": "demo-typing"}})
CASE_S_MERGED = [
    {"field": "Location_Name", "shown": "Site A",
     "spellings": [{"text": "Site A", "rows": 2}, {"text": "SITE A", "rows": 1}, {"text": "site a", "rows": 1}]},
    {"field": "Typing_Scheme", "shown": "DEMO-TYPING",
     "spellings": [{"text": "DEMO-TYPING", "rows": 3}, {"text": "demo-typing", "rows": 1}]},
    {"field": "Typing_Version", "Typing_Scheme": "DEMO-TYPING", "shown": "DEMO-v1",
     "spellings": [{"text": "DEMO-v1", "rows": 3}, {"text": "demo-v1", "rows": 1}]}]
# Amendment 1: the genotype of DEMO-SP003 is reported, not merged. Rows with a genotype in DEMO-TYPING (DEMO-v1)
# (scheme and version settled first): SP001 "Genotype A", SP002 "Genotype B", SP003 "genotype  a"; key "genotype a"
# holds "Genotype A" (1 row) and "genotype  a" (1 row); ordered by rows, then text ("G" sorts before "g").
CASE_S_SEPARATE = [
    {"field": "Genotype", "Typing_Scheme": "DEMO-TYPING", "Typing_Version": "DEMO-v1",
     "spellings": [{"text": "Genotype A", "rows": 1}, {"text": "genotype  a", "rows": 1}]}]
GENOTYPES_EXACT = ("Genotype names are counted exactly as written, because capital letters can carry meaning: ")
CASE_S_TEXT = ("In the whole register, spellings that differ only in letter case or spaces are counted as one label: "
               "site “Site A” (2 rows), also written “SITE A” (1 row), “site a” (1 row); "
               "typing scheme “DEMO-TYPING” (3 rows), also written “demo-typing” (1 row); "
               "typing version “DEMO-v1” of DEMO-TYPING (3 rows), also written “demo-v1” (1 row). "
               + GENOTYPES_EXACT + "in DEMO-TYPING (DEMO-v1), “Genotype A” (1 row) and “genotype  a” (1 row) are "
               "counted as separate genotypes. If they are one genotype, correct the register. "
               "Every row keeps its own spelling; no value was rewritten.")
BATCH_A_NUMBERS = (8, 6, 4, "66.7%", {"Genotype A": "2 / 4 (50.0%)", "Genotype B": "1 / 4 (25.0%)",
                                      "Unassigned": "1 / 4 (25.0%)"}, "75.0%")
# Batch A with DEMO-SP003 written "genotype  a" (Case S and GENOTYPE_ONLY). Cards as Batch A: 8 received, 6 sequenced
# (SP001-SP006), 4 usable (SP001-SP004 pass), 4 / 6 = 66.7%. The 4 accepted genomes: SP001 "Genotype A", SP002
# "Genotype B", SP003 "genotype  a", SP004 blank -> each 1 / 4 = 25.0%; typed 3 / 4 = 75.0%.
CASE_S_NUMBERS = (8, 6, 4, "66.7%", {"Genotype A": "1 / 4 (25.0%)", "genotype  a": "1 / 4 (25.0%)",
                                     "Genotype B": "1 / 4 (25.0%)", "Unassigned": "1 / 4 (25.0%)"}, "75.0%")
# Weeks by collection date (Monday start): SP001 11-23 and SP002 11-24 -> week 2026-11-23; SP003 11-30 and SP004
# 12-01 -> week 2026-11-30. Every category is listed in every week.
CASE_S_WEEKS = {"2026-11-23": {"Genotype A": 1, "Genotype B": 1, "genotype  a": 0, UNASSIGNED: 0},
                "2026-11-30": {"Genotype A": 0, "Genotype B": 0, "genotype  a": 1, UNASSIGNED: 1}}
GENOTYPE_ONLY = edited(CONTRACT_A, {"DEMO-SP003": {"Genotype": "genotype  a"}})
NOTHING_MERGED = {"merged": [], "separate": [], "text": ""}
TYPED_ALIKE = "Typing scheme or version spellings that differ only in letter case or spaces are counted together."
GENOTYPES_APART = "Genotype names that differ only in letter case or spaces are counted separately."


def rows_of(table, record):
    return table[table["Record_Type"].eq(record)]


def composition_of(overview):
    return [(row["genotype"], row["count"]) for row in overview["genotype"]["rows"]]


class LabelKeyTest(unittest.TestCase):
    """The key rule (R1): letter case and runs of spaces are ignored, nothing else."""

    def test_r1_case_edges_and_inner_space_runs_are_one_label(self):
        keys = {label_key(text) for text in ["Site A", " site  a ", "SITE\tA", "Site A"]}
        self.assertEqual(keys, {"site a"})

    def test_r1_punctuation_hyphens_underscores_digits_and_a_removed_space_stay_different(self):
        for group in [("GII.4 Sydney", "GII.4Sydney"), ("Cluster 72", "Cluster-72", "Cluster_72"),
                      ("DEMO-v1", "DEMO-v2"), ("Group Kappa", "Group Kappa.")]:
            self.assertEqual(len({label_key(text) for text in group}), len(group), group)

    def test_r4_most_rows_then_first_by_plain_comparison(self):
        self.assertEqual(shown_spelling({"a": 1, "A": 1}), "A")
        self.assertEqual(shown_spelling({"a": 2, "A": 1}), "a")
        self.assertEqual(shown_spelling({"genotype  a": 1, "Genotype A": 1}), "Genotype A")

    def test_lookalikes_and_near_misses_leave_exact_matches_out(self):
        self.assertEqual(lookalikes(["kx-0109", "KX-0109", "KX-0110", "KX-0109", "ab", "AB", "Ab"]),
                         [["AB", "Ab", "ab"], ["KX-0109", "kx-0109"]])
        self.assertEqual(lookalikes(["KX-0109", "KX-0109", "KX-0110"]), [])
        self.assertEqual(near_misses(["iso-1", "ISO-2", "other"], ["Iso-1", "ISO-1", "ISO-2"]),
                         [("iso-1", ["ISO-1", "Iso-1"])])
        self.assertEqual(near_misses(["ISO-1"], ["ISO-1", "iso-1"]), [])  # an exact match is never a near miss

    def test_matching_takes_the_exact_text_first_then_the_same_label(self):
        self.assertEqual(matching("site a", ["Site A", "Site B"], "Location_Name"), "Site A")
        self.assertEqual(matching("site a", ["Site A", "site a"], "Location_Name"), "site a")
        self.assertIsNone(matching("Nowhere", ["Site A"], "Location_Name"))
        self.assertIsNone(matching("NOT STATED", ["Site A", NOT_STATED], "Location_Name"))
        self.assertEqual(matching(NOT_STATED, ["Site A", NOT_STATED], "Location_Name"), NOT_STATED)

    def test_the_reserved_words_are_the_applications_own_and_keep_their_text_as_key(self):
        self.assertEqual(RESERVED, {"Location_Name": NOT_STATED, "Genotype": UNASSIGNED})
        self.assertNotEqual(merge_key("Genotype", "unassigned"), merge_key("Genotype", "Unassigned"))
        self.assertNotEqual(merge_key("Location_Name", "not stated"), merge_key("Location_Name", "NOT STATED"))
        self.assertEqual(merge_key("Typing_Scheme", "Unassigned"), "unassigned")
        self.assertEqual(merge_key("Genotype", "Genotype  A"), "genotype a")

    def test_a1_genotype_is_reported_and_never_merged(self):
        self.assertNotIn("Genotype", label_spelling.MERGED_FIELDS)
        self.assertEqual(label_spelling.MERGED_FIELDS,
                         ("Location_Name", "Typing_Scheme", "Typing_Version", "Genome_QC_Rule"))
        self.assertEqual(getattr(label_spelling, "SEPARATE_FIELDS", None), ("Genotype",))


class MergedCountingTest(unittest.TestCase):
    """Spellings of one label are counted together within the rows they share a denominator with."""

    def test_r9_the_worked_examples_are_unchanged(self):
        batch_a = overview_for(CONTRACT_A)
        self.assertEqual(numbers(batch_a), BATCH_A_NUMBERS)
        self.assertEqual(numbers(overview_for(merged(CONTRACT_A, CONTRACT_B))),
                         (10, 8, 6, "75.0%", {"Genotype A": "3 / 6 (50.0%)", "Genotype B": "2 / 6 (33.3%)",
                                              "Unassigned": "1 / 6 (16.7%)"}, "83.3%"))
        cohort = overview_for(COHORT)
        self.assertEqual(numbers(cohort),
                         (11, 7, 5, "71.4%", {"Group Kappa": "3 / 5 (60.0%)", "Cluster 72": "1 / 5 (20.0%)",
                                              "Unassigned": "1 / 5 (20.0%)"}, "80.0%"))
        for overview in (batch_a, cohort):
            self.assertEqual(overview["label_spellings"], NOTHING_MERGED)
            self.assertNotIn("Spellings counted together", dict(provenance_lines(overview)))
            self.assertEqual(len(rows_of(overview_table(overview), "label_spelling")), 0)

    def test_r2_site_scheme_and_version_count_together_and_genotype_spellings_stay_separate(self):
        overview = overview_for(CASE_S)
        self.assertEqual(numbers(overview), CASE_S_NUMBERS)
        self.assertEqual(len(overview["typing_contexts"]), 1)  # demo-typing / demo-v1 are one context
        self.assertEqual(overview["genotype"]["scheme"], "DEMO-TYPING")
        self.assertEqual(overview["genotype"]["version"], "DEMO-v1")
        # Most rows first, ties by plain text ("G" < "g"), "Unassigned" last.
        self.assertEqual(composition_of(overview), [("Genotype A", 1), ("Genotype B", 1), ("genotype  a", 1),
                                                    (UNASSIGNED, 1)])
        weeks = {week["week"]: week["counts"] for week in overview["genotype_time"]["weeks"]}
        self.assertEqual(weeks, CASE_S_WEEKS)
        self.assertEqual(overview["selection"]["whole"]["sites"], ["Site A", "Site B"])

    def test_a1_a_register_varying_only_in_genotype_spelling_counts_as_with_exact_comparison(self):
        overview = overview_for(GENOTYPE_ONLY)
        # Exact comparison (the rule at HEAD b357894) gives, by hand from Batch A with SP003 "genotype  a":
        self.assertEqual(numbers(overview), CASE_S_NUMBERS)
        self.assertEqual(composition_of(overview), [("Genotype A", 1), ("Genotype B", 1), ("genotype  a", 1),
                                                    (UNASSIGNED, 1)])
        self.assertEqual([composition_of({"genotype": item}) for item in overview["typing_contexts"]],
                         [composition_of(overview)])  # the one per-context table is the headline
        weeks = {week["week"]: week["counts"] for week in overview["genotype_time"]["weeks"]}
        self.assertEqual(weeks, CASE_S_WEEKS)
        # Ranking among accepted typed genomes: three names with 1 row each, by plain text.
        self.assertEqual(overview["selection"]["whole"]["ranking"],
                         {"DEMO-TYPING|DEMO-v1": ["Genotype A", "Genotype B", "genotype  a"]})
        table = rows_of(overview_table(overview), "genotype_composition")
        self.assertEqual({row["Metric"]: (row["Numerator"], row["Denominator"]) for row in table.to_dict("records")
                          if row["Metric"] != "Typing coverage"},
                         {"Genotype A": (1, 4), "Genotype B": (1, 4), "genotype  a": (1, 4), UNASSIGNED: (1, 4)})
        self.assertEqual(overview["label_spellings"]["merged"], [])
        self.assertEqual(overview["label_spellings"]["separate"], CASE_S_SEPARATE)
        self.assertEqual(len(rows_of(overview_table(overview), "label_spelling")), 0)

    def test_a2_genotypes_whose_capitals_differ_are_three_genotypes(self):
        # SP001 "AA", SP002 "Aa", SP003 "aa" (accepted); SP005 (QC fail) also "AA" in the same context, so the
        # record counts register rows: AA 2 (SP001, SP005), Aa 1, aa 1. Accepted: SP001-SP004 -> AA, Aa, aa and
        # SP004 unassigned, 1 / 4 (25.0%) each; typed 3 / 4 = 75.0%. Cards as Batch A (SP005 was already a fail).
        alleles = edited(CONTRACT_A, {"DEMO-SP001": {"Genotype": "AA"}, "DEMO-SP002": {"Genotype": "Aa"},
                                      "DEMO-SP003": {"Genotype": "aa"},
                                      "DEMO-SP005": {"Genotype": "AA", "Typing_Scheme": "DEMO-TYPING",
                                                     "Typing_Version": "DEMO-v1"}})
        overview = overview_for(alleles)
        self.assertEqual(numbers(overview), (8, 6, 4, "66.7%", {"AA": "1 / 4 (25.0%)", "Aa": "1 / 4 (25.0%)",
                                                                "aa": "1 / 4 (25.0%)", UNASSIGNED: "1 / 4 (25.0%)"},
                                             "75.0%"))
        separate = [{"field": "Genotype", "Typing_Scheme": "DEMO-TYPING", "Typing_Version": "DEMO-v1",
                     "spellings": [{"text": "AA", "rows": 2}, {"text": "Aa", "rows": 1}, {"text": "aa", "rows": 1}]}]
        text = (GENOTYPES_EXACT + "in DEMO-TYPING (DEMO-v1), “AA” (2 rows), “Aa” (1 row) and “aa” (1 row) are counted "
                "as separate genotypes. If they are one genotype, correct the register.")
        self.assertEqual(overview["label_spellings"], {"merged": [], "separate": separate, "text": text})
        self.assertEqual(overview["selection"]["whole"]["label_spellings"], [])
        self.assertEqual(dict(provenance_lines(overview))["Label spellings"], text)
        # Row order changes nothing in the record.
        table = table_of(alleles)
        for order in ([7, 6, 5, 4, 3, 2, 1, 0], [2, 0, 4, 1, 3, 7, 6, 5]):
            shuffled = overview_for(to_csv(table.iloc[order]))
            self.assertEqual(shuffled["label_spellings"], overview["label_spellings"], order)
            self.assertEqual(numbers(shuffled), numbers(overview), order)

    def test_a2_genotype_labels_on_pooled_rows_are_not_reported_as_counted_separately(self):
        # Pooled rows never give a genotype that is counted (the parser keeps their labels but does not count them),
        # so the note must not call them "counted as separate genotypes". Look-alikes are read on individual rows.
        pooled = ("DEMO-WW{number},pooled,,2026-11-30,2026-12-01,Site A,yes,unknown,,{genotype},DEMO-TYPING,"
                  "DEMO-v1,2026-12-02\n")
        # Batch A plus a pooled "genotype a" (individual rows: "Genotype A" SP001, SP003 and "Genotype B" SP002, one
        # spelling each) and two pooled "Type Z" / "type z": no look-alike on individual rows, so nothing is named.
        # The individual numbers stay Batch A's (8 / 6 / 4, 66.7%; A 2 / 4, B 1 / 4, Unassigned 1 / 4; 75.0%).
        text = (CONTRACT_A + pooled.format(number="01", genotype="genotype a")
                + pooled.format(number="02", genotype="Type Z") + pooled.format(number="03", genotype="type z"))
        overview = overview_for(text)
        self.assertEqual(numbers(overview), BATCH_A_NUMBERS)
        self.assertEqual(overview["label_spellings"], NOTHING_MERGED)
        self.assertNotIn("Label spellings", dict(provenance_lines(overview)))
        self.assertEqual(len(rows_of(overview_table(overview), "label_lookalike")), 0)
        # With SP003 written "genotype  a" (individual) and a pooled "GENOTYPE A": only the individual spellings are
        # named, each with its individual rows (SP001 "Genotype A" 1, SP003 "genotype  a" 1); "GENOTYPE A" is not.
        text = edited(CONTRACT_A, {"DEMO-SP003": {"Genotype": "genotype  a"}}) \
            + pooled.format(number="01", genotype="GENOTYPE A")
        overview = overview_for(text)
        self.assertEqual(numbers(overview), CASE_S_NUMBERS)
        self.assertEqual(overview["label_spellings"]["separate"], CASE_S_SEPARATE)
        self.assertNotIn("GENOTYPE A", overview["label_spellings"]["text"])

    def test_a4_the_note_names_at_most_the_capped_spellings_and_groups(self):
        def group(scheme, count):
            return {"field": "Genotype", "Typing_Scheme": scheme, "Typing_Version": "",
                    "spellings": [{"text": "g" + " " * number, "rows": 1} for number in range(1, count + 1)]}

        # One group of 6 spellings: 4 are named (NAMED_SPELLINGS), then the overflow pointing at the CSV rows.
        text = spelling_text([], "register", [group("S", 6)])
        self.assertEqual(text, GENOTYPES_EXACT + "in S (version not stated), “g ” (1 row), “g  ” (1 row), “g   ” "
                               "(1 row), “g    ” (1 row) and 2 more (every spelling is in the overview CSV, rows "
                               "“label_lookalike”) are counted as separate genotypes. If they are one genotype, correct "
                               "the register.")
        # 8 groups: 6 are named (NAMED_LABELS), then "and 2 more"; groups are joined with "; ".
        text = spelling_text([], "register", [group(f"S{number}", 2) for number in range(8)])
        self.assertEqual(text.count("; "), 6)
        self.assertIn("; and 2 more (every spelling is in the overview CSV, rows “label_lookalike”). ", text)
        self.assertEqual(spelling_text([], "register", []), "")

    def test_r3_every_row_keeps_its_spelling(self):
        parsed = register(CASE_S)
        before = parsed["table"].copy()
        written = set(before["Genotype"]) | set(before["Location_Name"]) | set(before["Typing_Scheme"]) \
            | set(before["Typing_Version"])
        self.assertLessEqual({"genotype  a", "site a", "SITE A", "demo-typing", "demo-v1"}, written)
        scoped, selection = select_scope(parsed, sites=["site a"])
        build_overview(NO_RUN, scoped, selection=selection)
        build_overview(NO_RUN, parsed)
        self.assertTrue(parsed["table"].equals(before))
        self.assertEqual(set(scoped["table"]["Location_Name"]), {"Site A", "site a", "SITE A"})

    def test_r4_shuffled_rows_show_the_same_spellings(self):
        def outputs(text):
            overview = build_overview(NO_RUN, register(text), analysis_time=TIME)
            table = overview_table(overview)
            table = table[table["Metric"].ne("Report made")].reset_index(drop=True)
            return overview["label_spellings"], numbers(overview), table

        first = outputs(CASE_S)
        self.assertEqual(first[0]["merged"], CASE_S_MERGED)
        self.assertEqual(first[0]["separate"], CASE_S_SEPARATE)  # A12: the look-alike list ignores row order too
        table = table_of(CASE_S)
        for order in ([7, 6, 5, 4, 3, 2, 1, 0], [7, 2, 5, 0, 3, 6, 1, 4], [3, 0, 6, 1, 7, 4, 2, 5]):
            shuffled = outputs(to_csv(table.iloc[order]))
            self.assertEqual(shuffled[0], first[0], order)
            self.assertEqual(shuffled[1], first[1], order)
            self.assertTrue(shuffled[2].equals(first[2]), order)

    def test_r4_the_spelling_is_chosen_before_the_filter(self):
        wards = edited(CONTRACT_A, {"DEMO-SP001": {"Location_Name": "North Ward"},
                                    "DEMO-SP002": {"Location_Name": "North Ward"},
                                    "DEMO-SP003": {"Location_Name": "North Ward"},
                                    "DEMO-SP004": {"Location_Name": "north ward"}})
        scoped, selection = select_scope(register(wards), sites=["north ward"])
        self.assertEqual(selection["sites"], ["North Ward"])
        self.assertEqual(selection["included"], 4)
        overview = build_overview(NO_RUN, scoped, selection=selection)
        self.assertEqual(overview["selection"]["label"], "Filtered view: site North Ward")
        self.assertEqual(overview["register"]["specimens"], 4)
        # Amendment 1: "Genotype A" is written twice and "genotype a" once (SP002, alone at Site C). A genotype is
        # counted as written, so the site of the rare spelling shows that spelling: 1 of its 1 accepted genome.
        rare = edited(CONTRACT_A, {"DEMO-SP002": {"Genotype": "genotype a", "Location_Name": "Site C"}})
        scoped, selection = select_scope(register(rare), sites=["Site C"])
        overview = build_overview(NO_RUN, scoped, selection=selection)
        self.assertEqual(composition_of(overview), [("genotype a", 1), (UNASSIGNED, 0)])
        # The look-alike record is decided on the whole register, so the filter keeps it: Genotype A 2 rows
        # (SP001, SP003), genotype a 1 row (SP002).
        self.assertEqual(overview["label_spellings"]["separate"],
                         [{"field": "Genotype", "Typing_Scheme": "DEMO-TYPING", "Typing_Version": "DEMO-v1",
                           "spellings": [{"text": "Genotype A", "rows": 2}, {"text": "genotype a", "rows": 1}]}])

    def test_r5_the_record_lists_fields_spellings_and_row_counts(self):
        overview = overview_for(CASE_S)
        self.assertEqual(overview["label_spellings"],
                         {"merged": CASE_S_MERGED, "separate": CASE_S_SEPARATE, "text": CASE_S_TEXT})
        self.assertEqual(overview["selection"]["whole"]["label_spellings"], CASE_S_MERGED)
        self.assertEqual(overview["selection"]["whole"]["label_lookalikes"], CASE_S_SEPARATE)
        self.assertFalse(any(entry["field"] == "Genotype" for entry in overview["label_spellings"]["merged"]))
        self.assertNotIn(CASE_S_TEXT, " ".join(overview["notes"]))
        self.assertNotIn("spelling", overview["summary"])

    def test_r5_every_export_states_the_merged_spellings(self):
        from matplotlib.figure import Figure

        overview = overview_for(CASE_S)
        self.assertEqual(dict(provenance_lines(overview))["Label spellings"], CASE_S_TEXT)
        table = overview_table(overview)
        provenance = rows_of(table, "provenance")
        self.assertEqual(list(provenance.loc[provenance["Metric"].eq("Label spellings"), "Value"]), [CASE_S_TEXT])
        spellings = rows_of(table, "label_spelling")
        self.assertEqual(
            [(row["Metric"], row["Value"], row["Numerator"], row["Denominator"], row["Detail"], row["Source"])
             for row in spellings.to_dict("records")],
            [("Site A", 2, 2, 4, "counted as “Site A” (differs only in letter case or spaces)",
              "Register: Location_Name"),
             ("SITE A", 1, 1, 4, "counted as “Site A” (differs only in letter case or spaces)",
              "Register: Location_Name"),
             ("site a", 1, 1, 4, "counted as “Site A” (differs only in letter case or spaces)",
              "Register: Location_Name"),
             ("DEMO-TYPING", 3, 3, 4, "counted as “DEMO-TYPING” (differs only in letter case or spaces)",
              "Register: Typing_Scheme"),
             ("demo-typing", 1, 1, 4, "counted as “DEMO-TYPING” (differs only in letter case or spaces)",
              "Register: Typing_Scheme"),
             ("DEMO-v1", 3, 3, 4, "counted as “DEMO-v1” (differs only in letter case or spaces)",
              "Register: Typing_Version, DEMO-TYPING"),
             ("demo-v1", 1, 1, 4, "counted as “DEMO-v1” (differs only in letter case or spaces)",
              "Register: Typing_Version, DEMO-TYPING")])
        # A5: one row per look-alike genotype spelling, its own rows, no share of a merged total.
        lookalike = rows_of(table, "label_lookalike")
        self.assertEqual(
            [(row["Metric"], row["Value"], row["Numerator"], row["Denominator"], row["Percent"], row["Detail"],
              row["Source"], row["Sample_Kind"]) for row in lookalike.to_dict("records")],
            [("Genotype A", 1, "", "", "", "counted separately; differs only in letter case or spaces from "
              "“genotype  a”", "Register: Genotype, DEMO-TYPING (DEMO-v1)", ""),
             ("genotype  a", 1, "", "", "", "counted separately; differs only in letter case or spaces from "
              "“Genotype A”", "Register: Genotype, DEMO-TYPING (DEMO-v1)", "")])
        self.assertEqual(export_summary(overview)["label_spellings"], overview["label_spellings"])
        drawn = []
        real = Figure.text

        def record(figure, x, y, text, *args, **kwargs):
            drawn.append(str(text))
            return real(figure, x, y, text, *args, **kwargs)

        with patch.object(Figure, "text", record):
            overview_figure(overview)
        self.assertTrue(any(line.startswith("Label spellings: In the whole register") for line in drawn))
        pdf, _ = written_by(lambda: overview_pdf(overview))
        self.assertIn("Label spellings: " + CASE_S_TEXT, pdf)
        workbook, _ = build_workbook({"surveillance_overview.csv": table},
                                     {"surveillance": export_summary(overview), "findings": [], "notes": {}})
        book = openpyxl.load_workbook(io.BytesIO(workbook), read_only=True)
        summary_sheet = [str(row[0]) for row in book["Summary"].iter_rows(values_only=True) if row and row[0]]
        self.assertIn("Label spellings: " + CASE_S_TEXT, summary_sheet)
        sheet = list(book["Surveillance overview"].iter_rows(values_only=True))
        # 3 site + 2 scheme + 2 version spellings counted together; 2 look-alike genotype spellings.
        self.assertEqual(sum(1 for row in sheet if row[0] == "label_spelling"), 7)
        self.assertEqual(sum(1 for row in sheet if row[0] == "label_lookalike"), 2)

    def test_a6_the_time_chart_caption_says_what_was_counted_together_and_what_was_not(self):
        def caption_of(overview):
            return next(caption for name, _, caption, _ in overview_charts(overview)
                        if name == "overview_genotype_time")

        both = caption_of(overview_for(CASE_S))  # scheme and version merged; look-alike genotypes in the context
        self.assertIn(TYPED_ALIKE, both)
        self.assertIn(GENOTYPES_APART, both)
        self.assertNotIn("Genotype spellings", both)
        only_genotypes = caption_of(overview_for(GENOTYPE_ONLY))
        self.assertNotIn(TYPED_ALIKE, only_genotypes)
        self.assertIn(GENOTYPES_APART, only_genotypes)
        only_version = caption_of(overview_for(edited(CONTRACT_A, {"DEMO-SP002": {"Typing_Version": "demo-v1"}})))
        self.assertIn(TYPED_ALIKE, only_version)
        self.assertNotIn(GENOTYPES_APART, only_version)
        only_site = caption_of(overview_for(edited(CONTRACT_A, {"DEMO-SP002": {"Location_Name": "site a"}})))
        self.assertNotIn("spellings", only_site)
        self.assertNotIn("Genotype names", only_site)
        self.assertNotIn("spellings", caption_of(overview_for(CONTRACT_A)))
        # Look-alike genotypes only in ANOTHER typing context (DEMO-SP005 "X" and DEMO-SP006 "x" under OTHER (v9)):
        # the chart of DEMO-TYPING (DEMO-v1) holds neither, so its caption does not carry the genotype sentence.
        elsewhere = overview_for(edited(CONTRACT_A, {
            "DEMO-SP005": {"Genotype": "X", "Typing_Scheme": "OTHER", "Typing_Version": "v9"},
            "DEMO-SP006": {"Genotype": "x", "Typing_Scheme": "OTHER", "Typing_Version": "v9"}}),
            typing="DEMO-TYPING|DEMO-v1")
        self.assertEqual([(entry["Typing_Scheme"], entry["Typing_Version"])
                          for entry in elsewhere["label_spellings"]["separate"]], [("OTHER", "v9")])
        self.assertNotIn("Genotype names", caption_of(elsewhere))

    def test_a_version_or_genotype_under_another_scheme_is_never_merged(self):
        other = edited(CONTRACT_A, {"DEMO-SP004": {"Typing_Scheme": "OTHER-SCHEME", "Typing_Version": "demo-V1",
                                                   "Genotype": "GENOTYPE A"}})
        overview = overview_for(other)
        self.assertEqual(overview["label_spellings"], NOTHING_MERGED)
        contexts = {f"{item['scheme']} ({item['version']})": item for item in overview["typing_contexts"]}
        self.assertEqual(sorted(contexts), ["DEMO-TYPING (DEMO-v1)", "OTHER-SCHEME (demo-V1)"])
        self.assertEqual([(row["genotype"], row["display"]) for row in contexts["OTHER-SCHEME (demo-V1)"]["rows"]],
                         [("GENOTYPE A", "1 / 1 (100.0%)"), (UNASSIGNED, "0 / 1 (0.0%)")])
        by_context = rows_of(overview_table(overview), "genotype_composition_by_context")
        self.assertEqual(set(by_context.loc[by_context["Metric"].eq("GENOTYPE A"), "Source"]),
                         {"OTHER-SCHEME (demo-V1)"})
        also = edited(other, {"DEMO-SP002": {"Typing_Version": "demo-v1"}})
        self.assertEqual(overview_for(also)["label_spellings"]["merged"],
                         [{"field": "Typing_Version", "Typing_Scheme": "DEMO-TYPING", "shown": "DEMO-v1",
                           "spellings": [{"text": "DEMO-v1", "rows": 2}, {"text": "demo-v1", "rows": 1}]}])
        # "GENOTYPE A" (OTHER-SCHEME) and "Genotype A" (DEMO-TYPING) are in different contexts: not look-alikes.
        self.assertEqual(overview_for(also)["label_spellings"]["separate"], [])

    def test_not_stated_and_unassigned_are_never_merged(self):
        sites = edited(CONTRACT_A, {"DEMO-SP005": {"Location_Name": ""}, "DEMO-SP006": {"Location_Name": ""},
                                    "DEMO-SP004": {"Location_Name": "not stated"},
                                    "DEMO-SP007": {"Location_Name": "not stated"},
                                    "DEMO-SP008": {"Location_Name": "not stated"}})
        parsed = register(sites)
        _, whole = select_scope(parsed)
        self.assertEqual(whole["whole"]["sites"], ["Site A", "not stated", NOT_STATED])
        self.assertEqual(whole["whole"]["label_spellings"], [])
        included = {}
        for site in [NOT_STATED, "not stated", "NOT STATED", "Site A"]:
            included[site] = select_scope(parsed, sites=[site])[1]["included"]
        self.assertEqual(included, {NOT_STATED: 2, "not stated": 3, "NOT STATED": 0, "Site A": 3})
        self.assertEqual(included[NOT_STATED] + included["not stated"] + included["Site A"], 8)
        written = to_csv(table_of(CONTRACT_A).iloc[:3].assign(Location_Name=["", "", "NOT STATED"]))
        parsed = register(written)
        self.assertEqual(select_scope(parsed, sites=[NOT_STATED])[1]["included"], 2)
        self.assertEqual(select_scope(parsed, sites=["NOT STATED"])[1]["included"], 1)
        genotypes = edited(CONTRACT_A, {"DEMO-SP001": {"Genotype": "Unassigned"},
                                        "DEMO-SP002": {"Genotype": "Unassigned"},
                                        "DEMO-SP003": {"Genotype": "unassigned"}})
        overview = overview_for(genotypes)
        self.assertEqual(overview["label_spellings"], NOTHING_MERGED)
        self.assertIn(("unassigned", 1), composition_of(overview))

    def test_rows_of_one_specimen_that_differ_only_in_spelling_are_still_refused(self):
        extra = ("DEMO-SP001,individual,DEMO-SEQ001,2026-11-23,2026-11-24,site a,yes,pass,DEMO-QC-v1,GENOTYPE A,"
                 "DEMO-TYPING,DEMO-v1,2026-12-02\n")
        header, rows = CONTRACT_A.split("\n", 1)
        for text in (CONTRACT_A + extra, header + "\n" + extra + rows):
            for checks in (True, False):
                parsed = parse_text(text, cross_field_checks=checks)
                self.assertIsNone(parsed["table"])
                self.assertTrue(any("more than once with different values: DEMO-SP001" in problem
                                    for problem in parsed["problems"]), parsed["problems"])

    def test_r8_one_scheme_in_two_spellings_is_not_several_schemes(self):
        self.assertFalse(any("Several typing schemes" in note for note in register(CASE_S)["notes"]))
        two = register(edited(CONTRACT_A, {"DEMO-SP002": {"Typing_Version": "DEMO-v2"}}))
        self.assertTrue(any("Several typing schemes" in note for note in two["notes"]))

    def test_different_schemes_versions_and_punctuation_are_never_combined(self):
        for changes in ({"DEMO-SP002": {"Typing_Version": "DEMO-v2"}},
                        {"DEMO-SP004": {"Typing_Scheme": "DEMO_TYPING"}}):
            overview = overview_for(edited(CONTRACT_A, changes))
            self.assertEqual(len(overview["typing_contexts"]), 2, changes)
            self.assertFalse(overview["genotype"]["available"])
            self.assertIn("not combined", overview["genotype"]["reason"])
            self.assertEqual(overview["label_spellings"], NOTHING_MERGED)

    def test_r7_a_declared_scheme_or_a_typing_key_in_another_spelling_is_the_same_context(self):
        untyped = edited(COHORT, {"KX-0105": {"Typing_Scheme": "", "Typing_Version": ""}})
        self.assertEqual(numbers(overview_for(untyped))[4]["Group Kappa"], "3 / 4 (75.0%)")
        exact = overview_for(untyped, declared_typing={"scheme": "TESTLAB-SCHEME", "version": "r2"})
        other = overview_for(untyped, declared_typing={"scheme": "testlab-scheme", "version": "R2"})
        self.assertEqual(numbers(other)[4]["Unassigned"], "1 / 5 (20.0%)")
        self.assertEqual(numbers(other), numbers(exact))
        by_key = overview_for(COHORT, typing="TESTLAB-SCHEME|r2")
        respelled = overview_for(COHORT, typing="testlab-scheme|R2")
        self.assertEqual(numbers(respelled), numbers(by_key))
        self.assertEqual(respelled["genotype"]["key"], "TESTLAB-SCHEME|r2")
        self.assertEqual(respelled["selection"]["label"],
                         "Whole register; typing context TESTLAB-SCHEME (r2)")

    def test_one_qc_rule_in_two_spellings_is_one_rule(self):
        rules = edited(COHORT, {"KX-0106": {"Genome_QC_Rule": "testlab-qc-R3"}})
        overview = overview_for(rules)
        self.assertEqual(numbers(overview)[:4], (11, 7, 5, "71.4%"))
        text = overview["outcome_source"]["text"]
        self.assertIn("QC rule: TESTLAB-QC-r3", text)
        self.assertNotIn("QC rules", text)
        self.assertNotIn("QC rules", cards(overview)["recovery"]["detail"])
        self.assertEqual(overview["label_spellings"]["merged"],
                         [{"field": "Genome_QC_Rule", "shown": "TESTLAB-QC-r3",
                           "spellings": [{"text": "TESTLAB-QC-r3", "rows": 6}, {"text": "testlab-qc-R3", "rows": 1}]}])
        self.assertIn("QC rule “TESTLAB-QC-r3” (6 rows), also written “testlab-qc-R3” (1 row)",
                      overview["label_spellings"]["text"])
        declared = overview_for(COHORT, context={"qc_policy": "testlab-qc-r3"})["outcome_source"]["text"]
        self.assertIn("declared QC policy: testlab-qc-r3", declared)
        self.assertNotIn("different rule", declared)
        another = overview_for(COHORT, context={"qc_policy": "TESTLAB-QC-r4"})["outcome_source"]["text"]
        self.assertIn("(the register rows state a different rule)", another)

    def test_no_id_is_merged_in_any_count(self):
        lookalike = overview_for(edited(COHORT, {"KX-0110": {"Specimen_ID": "kx-0109"}}))
        self.assertEqual(numbers(lookalike)[:4], (11, 7, 5, "71.4%"))
        ids = {"sequences": {"ISO-000417", "ISO-KX0102", "ISO-KX0103", "ISO-KX0104", "ISO-KX0105"},
               "pooled_specimens": set(), "pooled_libraries": set(), "pooled_specimen_column": False}
        case_only = edited(COHORT, {"KX-0104": {"Representative_Sequence_ID": "iso-kx0104"}})
        overview = build_overview(NO_RUN, register(case_only), ids=ids)
        self.assertEqual(overview["linkage"]["linked"], 4)
        self.assertEqual(overview["linkage"]["unmatched"], ["iso-kx0104"])
        self.assertEqual(cards(overview)["usable"]["value"], 5)
        self.assertEqual(cards(overview)["usable"]["detail"], "4 linked to sequences analyzed in this run")


class SavedBeforeTheRuleTest(unittest.TestCase):
    """Objects saved before the rule (commit 108a410) have no record and export as before."""

    def test_objects_saved_before_the_rule_export_without_the_record(self):
        for key in ("one_off_overview", "report_overview", "summary_section"):
            saved = SAVED[key]
            self.assertNotIn("Label spellings", dict(provenance_lines(saved)), key)
            self.assertNotIn("label_spellings", export_summary(saved), key)
            text, pdf = written_by(lambda: overview_pdf(saved))
            self.assertTrue(pdf.startswith(b"%PDF"), key)
            self.assertNotIn("Label spellings", text, key)
        for key in ("one_off_overview", "report_overview"):
            saved = SAVED[key]
            self.assertEqual(len(rows_of(overview_table(saved), "label_spelling")), 0, key)
            self.assertEqual(len(rows_of(overview_table(saved), "label_lookalike")), 0, key)
            self.assertTrue(overview_figure(saved).startswith(b"\x89PNG"), key)
            for _, _, caption, draw in overview_charts(saved):
                self.assertNotIn("spellings", caption)
                self.assertTrue(draw().startswith(b"\x89PNG"))

    def test_the_macro_renders_overviews_saved_before_the_rule(self):
        for key in ("one_off_overview", "report_overview", "summary_section"):
            with app.test_request_context("/"):
                html = render_template_string(
                    "{% from '_surveillance_overview.html' import surveillance_overview with context %}"
                    "{{ surveillance_overview(sv, None, {}) }}", sv=SAVED[key], study=None, dashboard=None)
            self.assertNotIn("sv-label-spellings", html, key)
            self.assertIn("Genotype A 2 / 4 (50.0%)", flat(html), key)

    def test_an_overview_with_only_the_merged_list_still_renders_and_exports(self):
        """Every reader takes the look-alike list with a default (an object without "separate" still works)."""

        overview = overview_for(CASE_S)
        overview["label_spellings"] = {"merged": CASE_S_MERGED, "text": "a note"}
        overview["selection"]["whole"].pop("label_lookalikes")
        self.assertEqual(len(rows_of(overview_table(overview), "label_lookalike")), 0)
        self.assertEqual(len(rows_of(overview_table(overview), "label_spelling")), 7)
        caption = next(caption for name, _, caption, _ in overview_charts(overview)
                       if name == "overview_genotype_time")
        self.assertNotIn(GENOTYPES_APART, caption)
        with app.test_request_context("/"):
            html = render_template_string(
                "{% from '_surveillance_overview.html' import surveillance_overview with context %}"
                "{{ surveillance_overview(sv, None, {}) }}", sv=overview, study=None, dashboard=None)
        self.assertIn("a note", flat(html))


# ---------------------------------------------------------------------------------------------------------------
# Step 2: look-alike IDs (warned, never merged), the pages, the study side, address filters, saved objects
# ---------------------------------------------------------------------------------------------------------------

LOOKALIKE_IDS = edited(COHORT, {"KX-0110": {"Specimen_ID": "kx-0109"}})
W1 = ("Specimen IDs that differ only in letter case or spaces: KX-0109 / kx-0109. They are counted as separate "
      "specimens and are never merged. If two of them are one specimen, keep one row for it with one spelling of the "
      "ID and send the file again; if they are different specimens, nothing needs to change.")
W2 = ("Representative sequence IDs that differ only in letter case: ISO-KX0104 (specimen KX-0104) / iso-kx0104 "
      "(specimen KX-0105). They are read as different sequences and are never merged; each is linked only to a "
      "sequence record with exactly that ID. If they are one sequence, correct the specimen that names it wrongly "
      "(one sequence represents one specimen).")
CASE_ONLY = edited(COHORT, {"KX-0104": {"Representative_Sequence_ID": "iso-kx0104"}})
W3 = ("Representative sequence ID iso-kx0104 (specimen KX-0104) matches the sequence record ISO-KX0104 in the "
      "uploaded FASTA only when letter case is ignored. IDs are matched exactly, so the specimen is NOT linked to that "
      "sequence (its register outcome is still counted). To link it, write the ID exactly as the sequence record has "
      "it.")
REGISTER_NAME = "lab_accessions_feb.csv (surveillance sample register): "
# The second cohort with one site and one genotype in another spelling (same cards: 11 / 7 / 5, 71.4%).
# Riverside Annex rows: KX-0103 (now "riverside annex"), KX-0104, KX-0106, KX-0108, KX-0110 -> 4 + 1.
# Amendment 1: genotypes in TESTLAB-SCHEME (r2): "Group Kappa" 000417, KX-0102 (2 rows); "group kappa" KX-0103 (1 row).
COHORT_S = edited(COHORT, {"KX-0103": {"Genotype": "group kappa", "Location_Name": "riverside annex"}})
COHORT_S_TEXT = ("In the whole {scope}, spellings that differ only in letter case or spaces are counted as one label: "
                 "site “Riverside Annex” (4 rows), also written “riverside annex” (1 row). "
                 + GENOTYPES_EXACT + "in TESTLAB-SCHEME (r2), “Group Kappa” (2 rows) and “group kappa” (1 row) are "
                 "counted as separate genotypes. If they are one genotype, correct the register. "
                 "Every row keeps its own spelling; no value was rewritten.")
# Accepted genomes (QC pass): 000417 and KX-0102 Group Kappa, KX-0103 group kappa, KX-0104 Cluster 72, KX-0105
# blank -> Group Kappa 2 / 5 (40.0%), Cluster 72 1 / 5 (20.0%), group kappa 1 / 5 (20.0%), Unassigned 1 / 5.
COHORT_S_COMPOSITION = ["Group Kappa 2 / 5 (40.0%)", "Cluster 72 1 / 5 (20.0%)", "group kappa 1 / 5 (20.0%)",
                        "Unassigned 1 / 5 (20.0%)"]
W4_SP008 = ("Specimen IDs of this batch that differ only in letter case or spaces from specimens of DEMO-LIMS already "
            "in this study: demo-sp008 (registered: DEMO-SP008). They are counted as separate specimens and are never "
            "merged, also after a commit. If a pair is one specimen: before the batch is committed, write the ID as it "
            "is registered and stage the file again (or, if the registered ID is the mistyped one, stage the batch "
            "with the Specimen ID correction “REGISTERED_ID -> NEW_ID”). If they are different specimens, nothing "
            "needs to change.")
W5A = ("Representative sequence ID iso-kx0104 (specimen KX-0104) matches the sequence record ISO-KX0104 in this batch "
       "only when letter case is ignored. IDs are matched exactly, so the specimen is NOT linked to that sequence (its "
       "register outcome is still counted). To link it, write the ID exactly as the sequence record has it and stage "
       "the batch again.")
W5B = ("Sequence record ISO-KX0104 of this batch matches the representative sequence ID iso-kx0104 of specimen KX-0104 "
       "(HARBOR-LIMS) only when letter case is ignored. IDs are matched exactly, so that specimen is NOT linked to this "
       "sequence. To link it, send a register row for the specimen with Representative_Sequence_ID written exactly as "
       "the record's ID, or import the sequence under the registered ID.")
W6_SEQ001 = ("Representative sequence ID demo-seq001 (specimen DEMO-SP020) differs only in letter case from DEMO-SEQ001, "
             "the representative sequence of specimen DEMO-SP001 (DEMO-LIMS) in this study. They are read as different "
             "sequences and are never merged.")
PREDATES_REPORT = ("The export buttons give the whole revision {revision}, built now with the current counting rule; "
                   "the retained report of this revision was made before label spellings that differ only in letter "
                   "case or spaces were counted together and is under History and reports.")


def block(page, element_id):
    """The text of the element with this id (up to its closing tag of the same name), or None."""

    found = re.search(r'<(\w+)[^>]*\bid="' + re.escape(element_id) + r'"', page)
    if found is None:
        return None
    end = page.find(f"</{found.group(1)}>", found.end())
    return flat(page[found.start():end]).strip()


class IdWarningTest(unittest.TestCase):
    """The register check names look-alike IDs; they stay separate and nothing is refused (R6)."""

    def test_r6_lookalike_specimen_ids_are_warned_and_stay_two_specimens(self):
        parsed = register(LOOKALIKE_IDS)
        self.assertEqual(parsed["problems"], [])
        self.assertEqual(parsed["id_warnings"], [W1])
        self.assertNotIn(W1, parsed["warnings"] + parsed["notes"])
        self.assertEqual(len(parsed["table"]), 11)
        overview = build_overview(NO_RUN, parsed)
        self.assertEqual(numbers(overview)[:4], (11, 7, 5, "71.4%"))
        self.assertEqual(overview["register"]["warnings"][0], W1)  # listed first under "Register checks"

    def test_r6_lookalike_representative_ids_are_warned_not_refused(self):
        parsed = register(edited(COHORT, {"KX-0105": {"Representative_Sequence_ID": "iso-kx0104"}}))
        self.assertIsNotNone(parsed["table"])
        self.assertEqual(parsed["problems"], [])
        self.assertEqual(parsed["id_warnings"], [W2])
        # A study batch reads the same check (the parser is called with cross_field_checks=False there).
        study = parse_text(edited(COHORT, {"KX-0105": {"Representative_Sequence_ID": "iso-kx0104"}}),
                           cross_field_checks=False)
        self.assertEqual(study["id_warnings"], [W2])

    def test_no_fixture_or_example_has_an_id_warning(self):
        example = (Path(__file__).resolve().parent.parent / "examples" / "surveillance"
                   / "synthetic_surveillance_register.csv").read_text(encoding="utf-8")
        for name, text in [("Batch A", CONTRACT_A), ("Batch B", CONTRACT_B), ("cohort", COHORT),
                           ("pooled", POOLED_REGISTER), ("example", example)]:
            parsed = parse_text(text)
            self.assertEqual(parsed["id_warnings"], [], name)
        self.assertEqual(parse_text("Specimen_ID\n\n")["id_warnings"], [])  # the early return has the key too


class OneOffRouteTest(RouteCase):
    """The one-off review and results pages (upload -> review -> run)."""

    def test_r6_the_review_lists_lookalike_ids_and_is_still_ready(self):
        page = self.review(cohort_files(LOOKALIKE_IDS))
        self.assert_ready(page)
        self.assertEqual(block(page, "review-id-warnings"),
                         "Look-alike IDs (not merged; check before you run) " + REGISTER_NAME + W1)
        self.assertIn("1 ID warning(s) are listed below; they do not stop the analysis.", flat(page))
        self.assertNotIn(W1, block(page, "review-notes") or "")
        self.assertIsNone(block(page, "review-label-spellings"))

    def test_r6_a_representative_matching_only_by_case_is_said_to_be_not_linked(self):
        review = self.review(cohort_files(CASE_ONLY))
        self.assert_ready(review)
        self.assertIn(REGISTER_NAME + W3, block(review, "review-id-warnings"))
        self.assertIn("NOT linked", block(review, "review-id-warnings"))
        page = self.run_analysis(review)
        shown = flat(page)
        self.assertIn("4 linked to sequences analyzed in this run", shown)
        self.assertIn("Usable representative genomes 5", shown)
        self.assertIn(W3, block(page, "sv-register-checks"))
        summary = json.loads(self.download(page, "analysis_summary.json").data)["surveillance"]
        self.assertEqual(summary["register"]["warnings"][0], W3)
        self.assertEqual(summary["linkage"]["linked"], 4)

    def test_r5_the_page_and_the_downloads_state_the_merged_spellings(self):
        text = COHORT_S_TEXT.format(scope="register")
        review = self.review(cohort_files(COHORT_S))
        self.assert_ready(review)
        # Ruling Q8 and A7: the review lists the label spellings before the run, look-alike genotypes included.
        self.assertEqual(block(review, "review-label-spellings"),
                         "Label spellings (information; this does not stop the analysis) " + text)
        self.assertIsNone(block(review, "review-id-warnings"))
        page = self.run_analysis(review)
        self.assertEqual(block(page, "sv-label-spellings"), text)
        # DESIGN simplify T2: the note qualifies the numbers below the charts, before the share row.
        order = [page.index(marker) for marker in ['class="sv-panels', 'id="sv-label-spellings"',
                                                   'class="sv-share no-print"']]
        self.assertEqual(order, sorted(order))
        self.assertIn("Label spellings " + text, block(page, "sv-provenance"))
        shown = flat(page)
        for sentence in ["Specimens received 11", "Usable representative genomes 5", "Genome recovery 71.4%",
                         *COHORT_S_COMPOSITION]:
            self.assertIn(sentence, shown)
        table = self.overview_csv(page)
        self.assertEqual(provenance(table)["Label spellings"], text)
        self.assertEqual(len(table[table["Record_Type"].eq("label_spelling")]), 2)  # Riverside Annex, riverside annex
        self.assertEqual(list(table.loc[table["Record_Type"].eq("label_lookalike"), "Metric"]),
                         ["Group Kappa", "group kappa"])
        self.assertEqual(composition(table), {"Group Kappa": ("2", "5"), "Cluster 72": ("1", "5"),
                                              "group kappa": ("1", "5"), "Unassigned": ("1", "5")})
        summary = json.loads(self.download(page, "analysis_summary.json").data)["surveillance"]
        self.assertEqual(summary["label_spellings"]["text"], text)
        book = openpyxl.load_workbook(io.BytesIO(self.download(page, "analysis_results.xlsx").data), read_only=True)
        lines = [str(row[0]) for row in book["Summary"].iter_rows(values_only=True) if row and row[0]]
        self.assertIn("Label spellings: " + text, lines)

    def test_a7_the_review_names_lookalike_genotypes_also_when_nothing_is_merged(self):
        # Only KX-0103 re-spelled "group kappa": nothing is merged, the genotypes are reported.
        only = edited(COHORT, {"KX-0103": {"Genotype": "group kappa"}})
        text = (GENOTYPES_EXACT + "in TESTLAB-SCHEME (r2), “Group Kappa” (2 rows) and “group kappa” (1 row) are "
                "counted as separate genotypes. If they are one genotype, correct the register.")
        review = self.review(cohort_files(only))
        self.assert_ready(review)
        self.assertEqual(block(review, "review-label-spellings"),
                         "Label spellings (information; this does not stop the analysis) " + text)
        page = self.run_analysis(review)
        self.assertEqual(block(page, "sv-label-spellings"), text)
        self.assertNotIn("counted together", block(page, "sv-provenance"))

    def test_a7_a_pooled_genotype_label_is_not_named_as_counted_separately(self):
        # A pooled row written "group kappa" in TESTLAB-SCHEME (r2): pooled genotypes are counted nowhere, and the
        # individual rows hold one spelling ("Group Kappa"), so neither the review nor the page names a look-alike.
        pooled = (edited(COHORT, {}).rstrip("\n") + "\nPW-0999,pooled,,2027-02-09,2027-02-10,Riverside Annex,yes,"
                  "unknown,,group kappa,TESTLAB-SCHEME,r2,2027-03-01\n")
        review = self.review(cohort_files(pooled))
        self.assert_ready(review)
        self.assertIsNone(block(review, "review-label-spellings"))
        page = self.run_analysis(review)
        self.assertNotIn('id="sv-label-spellings"', page)
        self.assertNotIn("counted as separate genotypes", flat(page))
        table = self.overview_csv(page)
        self.assertEqual(len(table[table["Record_Type"].eq("label_lookalike")]), 0)
        self.assertNotIn("group kappa", composition(table))

    def test_r9_the_example_page_has_no_spelling_note_and_no_id_block(self):
        review = self.review(cohort_files())
        self.assert_ready(review)
        for element in ("review-id-warnings", "review-label-spellings"):
            self.assertNotIn(f'id="{element}"', review)
        self.assertNotIn("ID warning", flat(review))
        page = self.run_analysis(review)
        self.assertNotIn('id="sv-label-spellings"', page)
        self.assertNotIn("<dt>Label spellings</dt>", page)
        self.assertEqual(summary_values(self.overview_csv(page)),
                         {"Specimens received": "11", "Specimens sequenced": "7",
                          "Usable representative genomes": "5", "Genome recovery": "71.4%"})


class StudyRouteTest(WebCase):
    """A saved study: the batch preview, the command line, address filters, saved objects."""

    def batch_summary(self, batch_id):
        with self.db.session() as session:
            return session.get(ImportBatch, batch_id).summary

    def specimen(self, external_id, source="DEMO-LIMS"):
        with self.db.session() as session:
            return session.scalars(select(Specimen).where(Specimen.study_id == self.study_id,
                                                          Specimen.source_namespace == source,
                                                          Specimen.external_id == external_id)).first()

    def contract_register(self, *rows):
        return CONTRACT_HEADER + "\n" + "\n".join(rows) + "\n"

    def strip_spelling_record(self):
        """The newest retained report as the version before the rule stored it (no key "label_spellings")."""

        with self.db.session() as session:
            report = session.scalars(select(Report).order_by(Report.id.desc())).first()
            report.overview = {key: value for key, value in report.overview.items() if key != "label_spellings"}
            return report.id

    def test_r6_the_preview_warns_about_an_id_that_looks_like_a_registered_one(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        preview, batch_id = self.stage("sp008-lower", "2026-12-03",
                                       self.contract_register(sp008_as("demo-sp008", "2026-12-03")), source="DEMO-LIMS")
        self.assertIn("Commit this batch", preview)
        self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [W4_SP008])
        self.assertEqual(block(preview, "id-warnings"),
                         "Look-alike IDs (not merged; this does not stop the import) " + W4_SP008)
        self.commit(batch_id)
        self.assertEqual(self.count(Specimen), 9)  # never merged
        self.assertIsNotNone(self.specimen("DEMO-SP008"))
        self.assertIsNotNone(self.specimen("demo-sp008"))

    def test_r6_a_correction_onto_a_lookalike_of_a_registered_id_is_warned(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        preview, batch_id = self.stage("sp008-as-sp007", "2026-12-03",
                                       self.contract_register(sp008_as("demo-sp007", "2026-12-03")), source="DEMO-LIMS",
                                       specimen_relabels="DEMO-SP008 -> demo-sp007")
        self.assertIn("Commit this batch", preview)
        warnings = self.batch_summary(batch_id)["id_warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("demo-sp007 (registered: DEMO-SP007)", warnings[0])
        self.assertIn("demo-sp007 (registered: DEMO-SP007)", block(preview, "id-warnings"))
        preview, batch_id = self.stage("sp008-lower", "2026-12-03",
                                       self.contract_register(sp008_as("demo-sp008", "2026-12-03")), source="DEMO-LIMS",
                                       specimen_relabels="DEMO-SP008 -> demo-sp008")
        self.assertIn("Commit this batch", preview)
        self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [])
        self.assertNotIn('id="id-warnings"', preview)

    def test_r6_the_preview_warns_inside_the_file_and_for_a_case_only_sequence_match(self):
        both = edited(LOOKALIKE_IDS, {"KX-0104": {"Representative_Sequence_ID": "iso-kx0104"}})
        preview, batch_id = self.stage("accessions-feb", "2027-03-01", (both, "lab_accessions_feb.csv"), COHORT_FILES)
        self.assertIn("Commit this batch", preview)
        self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [W1, W5A])
        shown = block(preview, "id-warnings")
        self.assertIn(W1, shown)
        self.assertIn(W5A, shown)

    def commit_case_only_cohort(self):
        """Commit the cohort register with representative "iso-kx0104" and every genome but ISO-KX0104.

        Returns the genome records and the files of a later batch that brings the record ISO-KX0104.
        """

        records = records_of(GENOMES)
        four = [name for name in records if name != "ISO-KX0104"]
        files = {"file_fasta": (fasta_of(records, four), "isolates_run1.fasta"),
                 "file_metadata": (sheet_of(four), "isolates_run1.csv"),
                 "file_reference": (REFERENCE_FASTA, "ref_backbone.fasta")}
        preview, batch_id = self.stage("run-1", "2027-03-01", (CASE_ONLY, "lab_accessions_feb.csv"), files)
        self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [])  # every other ID matches exactly
        self.commit(batch_id)
        late = {"file_fasta": (fasta_of(records, ["ISO-KX0104"]), "isolates_run2.fasta"),
                "file_metadata": (sheet_of(["ISO-KX0104"]), "isolates_run2.csv")}
        return records, late

    def test_r6_a_sequence_only_batch_is_warned_about_a_registered_representative_in_another_case(self):
        records, late = self.commit_case_only_cohort()
        preview, batch_id = self.stage("run-2", "2027-03-03", files=late)
        self.assertIn("Commit this batch", preview)
        self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [W5B])
        self.assertIn("NOT linked", block(preview, "id-warnings"))
        # A register row of the specimen that leaves Representative_Sequence_ID blank keeps the registered ID.
        update = "Specimen_ID,Sample_Kind,Sequenced\nKX-0104,individual,yes\n"
        preview, batch_id = self.stage("run-2b", "2027-03-03", (update, "update.csv"), late)
        self.assertIn("Commit this batch", preview)
        self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [W5B])
        # A record under exactly the registered ID: nothing to warn about.
        header, sequence = records["ISO-KX0104"]
        exact = {"file_fasta": (f">iso-kx0104 {header.split(' ', 1)[1]}\n{sequence}\n", "isolates_run3.fasta")}
        preview, batch_id = self.stage("run-3", "2027-03-03", files=exact)
        self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [])
        self.assertNotIn('id="id-warnings"', preview)

    def test_b1_a_batch_that_clears_the_registered_representative_is_not_warned(self):
        # KX-0104 is registered with "iso-kx0104"; this batch CLEARs that link and brings the record ISO-KX0104.
        # After the batch KX-0104 has no representative, so advice about linking "iso-kx0104" (W5b) would be wrong.
        _, late = self.commit_case_only_cohort()
        update = "Specimen_ID,Sample_Kind,Representative_Sequence_ID,Sequenced\nKX-0104,individual,CLEAR,yes\n"
        preview, batch_id = self.stage("run-2", "2027-03-03", (update, "update.csv"), late)
        self.assertIn("Commit this batch", preview)
        self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [])
        self.assertNotIn('id="id-warnings"', preview)

    def test_r6_a_batch_that_corrects_the_representative_to_the_records_id_is_not_warned(self):
        _, late = self.commit_case_only_cohort()
        update = "Specimen_ID,Sample_Kind,Representative_Sequence_ID,Sequenced\nKX-0104,individual,ISO-KX0104,yes\n"
        preview, batch_id = self.stage("run-2", "2027-03-03", (update, "update.csv"), late)
        self.assertIn("Commit this batch", preview)
        self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [])  # the specimen is linked after this batch
        self.assertNotIn('id="id-warnings"', preview)

    def test_r6_a_representative_like_another_specimens_is_warned_also_when_that_specimen_is_in_the_batch(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        new = sp008_as("DEMO-SP020", "2026-12-03", Representative_Sequence_ID="demo-seq001")
        keeps = "DEMO-SP001,individual,,,,,yes,,,,,,2026-12-03"  # DEMO-SP001 keeps its representative DEMO-SEQ001
        for number, rows in enumerate([[new], [new, keeps], [keeps, new]]):
            preview, batch_id = self.stage(f"sp020-{number}", "2026-12-03", self.contract_register(*rows),
                                           source="DEMO-LIMS")
            self.assertIn("Commit this batch", preview)
            self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [W6_SEQ001], rows)
            self.assertIn(W6_SEQ001, block(preview, "id-warnings"))

    def test_r6_a_specimen_that_respells_or_clears_its_own_representative_is_not_warned(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        respelled = "DEMO-SP001,individual,demo-seq001,,,,yes,,,,,,2026-12-03"
        cleared = "DEMO-SP001,individual,CLEAR,,,,yes,,,,,,2026-12-03"
        new = sp008_as("DEMO-SP020", "2026-12-03", Representative_Sequence_ID="demo-seq001")
        for number, rows in enumerate([[respelled], [cleared, new]]):
            preview, batch_id = self.stage(f"sp001-{number}", "2026-12-03", self.contract_register(*rows),
                                           source="DEMO-LIMS")
            self.assertIn("Commit this batch", preview)
            self.assertEqual(self.batch_summary(batch_id)["id_warnings"], [], rows)  # DEMO-SEQ001 is not kept

    def test_r6_the_command_line_message_carries_the_id_warning(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        content = self.contract_register(sp008_as("demo-sp008", "2026-12-03")).encode()
        _, status, message = import_batch(self.db, self.store, self.study_id, self.owner_id, "DEMO-LIMS", "cli-1",
                                          "delta", "2026-12-03", [(content, "register.csv")])
        self.assertEqual(status, "committed", message)
        self.assertIn(" Committed with look-alike IDs (they stay separate): Specimen IDs of this batch that differ "
                      "only in letter case or spaces from specimens of DEMO-LIMS already in this study: demo-sp008 "
                      "(registered: DEMO-SP008)", message)
        _, status, message = import_batch(self.db, self.store, self.study_id, self.owner_id, "DEMO-LIMS", "cli-2",
                                          "delta", "2026-12-04",
                                          [(self.contract_register(sp008_as("DEMO-SP020", "2026-12-04")).encode(),
                                            "register.csv")])
        self.assertEqual(status, "committed", message)
        self.assertNotIn("look-alike", message)

    def test_r8_a_study_batch_with_a_clear_and_a_respelled_row_is_refused_in_both_orders(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        rows = ["DEMO-SP003,individual,CLEAR,Site A", "DEMO-SP003,individual,,site a"]
        for number, order in enumerate([rows, rows[::-1]]):
            text = "Specimen_ID,Sample_Kind,Genotype,Location_Name\n" + "\n".join(order) + "\n"
            preview, batch_id = self.stage(f"clear-{number}", "2026-12-03", text, source="DEMO-LIMS")
            with self.db.session() as session:
                self.assertEqual(session.get(ImportBatch, batch_id).status, "rejected")
            self.assertIn("more than once with different values: DEMO-SP003", text_of(preview))
        self.assertEqual(self.specimen("DEMO-SP003").genotype, "Genotype A")  # nothing was cleared

    def test_r9_batch_b_in_other_spellings_counts_the_site_together_and_the_genotype_as_written(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        respelled = edited(CONTRACT_B, {"DEMO-SP009": {"Genotype": "genotype a", "Location_Name": "site a"}})
        page = self.send("batch-B", "2026-12-09", (respelled, "register_2026-12-09.csv"), source="DEMO-LIMS")
        # Revision 2 = Batch A with SP007 and SP009 updated/added by Batch B, plus SP010: 10 received, 8 sequenced,
        # 6 accepted (SP001-SP004, SP007, SP009), 6 / 8 = 75.0%. Genotypes as written: Genotype A SP001, SP003
        # (2 / 6 = 33.3%); Genotype B SP002, SP007 (2 / 6); genotype a SP009 (1 / 6 = 16.7%); SP004 unassigned
        # (1 / 6); typed 5 / 6 = 83.3%.
        self.assert_shown(text_of(page), "Specimens received 10", "Specimens sequenced 8",
                          "Usable representative genomes 6", "Genome recovery 75.0%", "Genotype A 2 / 6 (33.3%)",
                          "Genotype B 2 / 6 (33.3%)", "genotype a 1 / 6 (16.7%)", "Unassigned 1 / 6 (16.7%)",
                          "Typing coverage 83.3% (5 assigned")
        stored = self.specimen("DEMO-SP009")
        self.assertEqual((stored.genotype, stored.location_name, stored.typing_scheme, stored.typing_version),
                         ("genotype a", "site a", "DEMO-TYPING", "DEMO-v1"))
        # Site A rows: SP001, SP002, SP003, SP007 (4) and SP009 "site a" (1).
        text = ("In the whole revision 2, spellings that differ only in letter case or spaces are counted as one "
                "label: site “Site A” (4 rows), also written “site a” (1 row). " + GENOTYPES_EXACT + "in DEMO-TYPING "
                "(DEMO-v1), “Genotype A” (2 rows) and “genotype a” (1 row) are counted as separate genotypes. If they "
                "are one genotype, correct the register. Every row keeps its own spelling; no value was rewritten.")
        self.assertEqual(block(page, "sv-label-spellings"), text)
        table = self.overview_csv(page)
        self.assertEqual(provenance(table)["Label spellings"], text)
        self.assertEqual(composition(table), {"Genotype A": ("2", "6"), "Genotype B": ("2", "6"),
                                              "genotype a": ("1", "6"), "Unassigned": ("1", "6")})
        self.assertEqual(list(table.loc[table["Record_Type"].eq("label_lookalike"), "Metric"]),
                         ["Genotype A", "genotype a"])

    def test_r7_site_and_typing_links_in_another_spelling_select_the_same_scope(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A, source="DEMO-LIMS")
        harbor = register_of(COHORT, ["000417", "KX-0102", "KX-0106"])
        self.send("harbor-1", "2027-03-01", (harbor, "harbor_accessions.csv"), source="HARBOR-LIMS")
        page = self.study_page("?site=site+a")
        shown = text_of(page)
        self.assert_shown(shown, "Filtered view: site Site A.", "Specimens received 4")
        self.assert_not_shown(shown, "is not a site of this revision")
        self.assertIn('<option value="Site A" selected>', page)
        link = self.overview_link(page, "Filtered view (CSV)")
        self.assertIn("site=Site+A", link)
        self.assertEqual(summary_values(csv_table(self.client.get(link).data))["Specimens received"], "4")
        page = self.study_page("?typing=demo-typing%7Cdemo-v1")
        self.assert_shown(text_of(page), "Genotype A 2 / 4 (50.0%)", "typing context DEMO-TYPING (DEMO-v1)")
        self.assertIn('<option value="DEMO-TYPING|DEMO-v1" selected>', page)
        for value, word in [("Nowhere", "Nowhere"), ("NOT+STATED", "NOT STATED")]:
            self.assert_shown(text_of(self.study_page("?site=" + value)),
                              f"“{word}” is not a site of this revision; it was ignored.")

    def test_r7_a_declared_typing_scheme_in_another_spelling_places_the_genome(self):
        untyped = edited(COHORT, {"KX-0105": {"Typing_Scheme": "", "Typing_Version": ""}})
        self.send("accessions-feb", "2027-03-01", (untyped, "lab_accessions_feb.csv"))
        form = {"_csrf": self.token, "section": "context", "typing_scheme": "testlab-scheme", "typing_version": "R2"}
        self.client.post(f"/studies/{self.study_id}/settings", data=form, follow_redirects=True)
        page = self.study_page()
        self.assert_shown(text_of(page), "Unassigned 1 / 5 (20.0%)", "typing scheme: testlab-scheme")
        table = self.overview_csv(page)
        self.assertEqual(composition(table)["Unassigned"], ("1", "5"))

    def test_a_report_frozen_before_the_rule_is_never_the_export_of_the_page(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"))
        self.assert_shown(text_of(self.study_page()), "The export buttons give the retained report of the whole "
                                                      "revision 1.")
        self.strip_spelling_record()  # nothing is merged in this revision: the export is still built now
        page = self.study_page()
        self.assert_shown(text_of(page), PREDATES_REPORT.format(revision=1))
        self.assertNotIn("/files/", self.overview_link(page, "Overview (CSV)"))
        self.assertEqual(summary_values(self.overview_csv(page))["Specimens received"], "11")
        # A revision with merged labels: its new report is offered, until it too is put into the earlier shape.
        page = self.send("accessions-mar", "2027-03-05", (register_of(COHORT_S), "lab_accessions_mar.csv"))
        self.assert_shown(text_of(page), "The export buttons give the retained report of the whole revision 2.")
        self.assertEqual(provenance(self.overview_csv(page))["Label spellings"],
                         COHORT_S_TEXT.format(scope="revision 2"))
        self.strip_spelling_record()
        page = self.study_page()
        self.assert_shown(text_of(page), PREDATES_REPORT.format(revision=2))
        self.assertEqual(provenance(self.overview_csv(page))["Label spellings"],
                         COHORT_S_TEXT.format(scope="revision 2"))

    def test_a_run_page_saved_before_the_rule_says_its_files_keep_the_earlier_counting(self):
        old_page = (FIXTURES / "results_page_saved_by_108a410.pickle").read_bytes()
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        page = self.analyze()
        self.assertNotIn('id="analysis-predates-spelling"', page)
        with self.db.session() as session:
            snapshot = session.scalars(select(study_views.Artifact).where(
                study_views.Artifact.kind == "analysis_snapshot")).one()
            snapshot.storage_key, snapshot.sha256, snapshot.size = self.store.put(old_page)
        page = self.study_page()
        self.assertEqual(block(page, "analysis-predates-spelling"),
                         "The files of this analysis (overview CSV, figures, report PDF, workbook) were made before "
                         "label spellings that differ only in letter case or spaces were counted together; they keep "
                         "the counting of their time. The overview above uses the current rule.")
        self.assertNotIn('id="analysis-predates-spelling"', self.analyze())

    def test_batches_and_reports_saved_before_the_change_still_open(self):
        preview, batch_id = self.stage("accessions-feb", "2027-03-01", (LOOKALIKE_IDS, "lab_accessions_feb.csv"))
        self.assertIn('id="id-warnings"', preview)
        with self.db.session() as session:
            batch = session.get(ImportBatch, batch_id)
            batch.summary = {key: value for key, value in batch.summary.items() if key != "id_warnings"}
        response = self.client.get(f"/studies/{self.study_id}/batches/{batch_id}")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('id="id-warnings"', response.get_data(as_text=True))
        self.commit(batch_id)
        report_id = self.strip_spelling_record()
        response = self.client.get(f"/studies/{self.study_id}/reports/{report_id}")
        self.assertEqual(response.status_code, 200)
        shown = text_of(response.get_data(as_text=True))
        self.assert_shown(shown, "Specimens received 11")
        self.assert_not_shown(shown, "Label spellings")


if __name__ == "__main__":
    unittest.main()
