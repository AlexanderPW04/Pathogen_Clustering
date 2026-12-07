"""The overview model: scope selection, typing contexts, wording, charts, exports, and saved shapes.

Two independently calculated cohorts are used (tests/fixtures/surveillance, all invented): the input
contract's Batch A and A+B, and the second cohort of 11 specimens. Every expected number is written here.
The route tests go through POST /review -> POST /run -> downloads with non-example file names.
"""

import io
import json
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pandas as pd
from flask import render_template_string

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surveillance_fixtures import (COHORT, CONTRACT_A, CONTRACT_B, FOLDER, GENOMES, NO_RUN, POOLED_REGISTER,  # noqa: E402
                                   REFERENCE_FASTA, SHEET, RouteCase, cohort_files, composition, edited, flat,
                                   overview_block, pooled_files, summary_values, table_of, to_csv, upload,
                                   with_rows)

from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402

from app import app  # noqa: E402
from genomics import report_exports, surveillance_overview  # noqa: E402
from genomics.report_exports import (MAX_REPORT_FIGURES, OVERVIEW_PDF_NAME, build_from_stored,  # noqa: E402
                                     build_pdf_report, build_workbook, overview_pdf)
from genomics.result_availability import OVERVIEW_FIGURES as OVERVIEW_ROLE_FIGURES, figure_roles  # noqa: E402
from genomics.surveillance_overview import (CHART_CATEGORIES, OVERVIEW_DPI, OVERVIEW_FIGURES,  # noqa: E402
                                            UNASSIGNED, analyzed_ids, build_overview, export_summary,
                                            overview_charts, overview_figure, overview_table, provenance_lines,
                                            select_scope)
from genomics.surveillance_register import parse_text  # noqa: E402

SAVED = json.loads((FOLDER / "overview_saved_by_108a410.json").read_text(encoding="utf-8"))


def register(text):
    parsed = parse_text(text)
    assert not parsed["problems"], parsed["problems"]
    return parsed


def overview_for(text, **options):
    return build_overview(NO_RUN, register(text), **options)


def cards(overview):
    return {card["key"]: card for card in overview["metrics"]}


def numbers(overview):
    """(first card, sequenced, usable, recovery text, {genotype: display}, typing coverage)."""

    values = cards(overview)
    first = values.get("received") or values["registered"]
    genotype = overview["genotype"]
    return (first["value"], values["sequenced"]["value"], values["usable"]["value"], values["recovery"]["display"],
            {row["genotype"]: row["display"] for row in genotype["rows"]}, genotype["coverage"]["display"])


def merged(first, update):
    """The current state after an update batch: a specimen in both keeps the newer row (test-side merge)."""

    table = pd.concat([table_of(first), table_of(update)]).drop_duplicates("Specimen_ID", keep="last")
    return to_csv(table.assign(Snapshot_Date=""))


def written_by(function, *arguments):
    """Every line a report function writes on its pages (the PDF's text, without reading the PDF)."""

    lines = []
    original = report_exports.Page.write

    def capture(page, text, *args, **kwargs):
        lines.append(str(text))
        return original(page, text, *args, **kwargs)

    with patch.object(report_exports.Page, "write", capture):
        result = function(*arguments)
    return "\n".join(lines), result


def many_genotypes(count=12, unassigned=1, label="Type"):
    """A register whose accepted genomes carry `count` genotypes with decreasing frequency (invented)."""

    rows, number = [], 0
    for index in range(count):
        for _ in range(count - index):  # Type 01 is the most frequent, the last one occurs once
            number += 1
            rows.append({"Specimen_ID": f"MG-{number:04d}", "Sample_Kind": "individual",
                         "Representative_Sequence_ID": f"MGSEQ-{number:04d}",
                         "Collection_Date": f"2027-03-{1 + number % 27:02d}", "Received_Date": "2027-04-01",
                         "Location_Name": "North Ward" if number % 2 else "South Ward", "Sequenced": "yes",
                         "Genome_QC_Status": "pass", "Genome_QC_Rule": "TESTLAB-QC-r3",
                         "Genotype": f"{label} {index + 1:02d}", "Typing_Scheme": "TESTLAB-SCHEME",
                         "Typing_Version": "r2"})
    for index in range(unassigned):
        number += 1
        rows.append({"Specimen_ID": f"MG-{number:04d}", "Sample_Kind": "individual",
                     "Representative_Sequence_ID": f"MGSEQ-{number:04d}", "Collection_Date": "2027-03-15",
                     "Received_Date": "2027-04-01", "Location_Name": "North Ward", "Sequenced": "yes",
                     "Genome_QC_Status": "pass", "Genome_QC_Rule": "TESTLAB-QC-r3", "Typing_Scheme": "TESTLAB-SCHEME",
                     "Typing_Version": "r2"})
    return with_rows(to_csv(table_of(COHORT).iloc[0:0]), rows)


class TwoCohortsTest(unittest.TestCase):
    """Exact numbers of both cohorts, and what must not change them."""

    def test_contract_batches(self):
        self.assertEqual(numbers(overview_for(CONTRACT_A)),
                         (8, 6, 4, "66.7%", {"Genotype A": "2 / 4 (50.0%)", "Genotype B": "1 / 4 (25.0%)",
                                             "Unassigned": "1 / 4 (25.0%)"}, "75.0%"))
        after = overview_for(merged(CONTRACT_A, CONTRACT_B))
        self.assertEqual(numbers(after),
                         (10, 8, 6, "75.0%", {"Genotype A": "3 / 6 (50.0%)", "Genotype B": "2 / 6 (33.3%)",
                                              "Unassigned": "1 / 6 (16.7%)"}, "83.3%"))
        self.assertEqual((after["statuses"]["qc_fail"], after["statuses"]["not_sequenced"]), (2, 2))
        self.assertEqual((cards(after)["recovery"]["numerator"], cards(after)["recovery"]["denominator"]), (6, 8))

    def test_second_cohort(self):
        overview = overview_for(COHORT)
        self.assertEqual(numbers(overview),
                         (11, 7, 5, "71.4%", {"Group Kappa": "3 / 5 (60.0%)", "Cluster 72": "1 / 5 (20.0%)",
                                              "Unassigned": "1 / 5 (20.0%)"}, "80.0%"))
        self.assertEqual((overview["statuses"]["qc_fail"], overview["statuses"]["not_sequenced"]), (2, 4))
        # An available rate carries its number as well as its text (5/7 and 4/5), for anything that reads the object.
        self.assertAlmostEqual(cards(overview)["recovery"]["value"], 100 * 5 / 7)
        self.assertAlmostEqual(overview["genotype"]["coverage"]["value"], 80.0)
        weeks = {week["week"]: (week["n"], week["counts"]) for week in overview["genotype_time"]["weeks"]}
        self.assertEqual(weeks, {"2027-02-01": (2, {"Group Kappa": 2, "Cluster 72": 0, "Unassigned": 0}),
                                 "2027-02-08": (2, {"Group Kappa": 1, "Cluster 72": 1, "Unassigned": 0}),
                                 "2027-02-15": (1, {"Group Kappa": 0, "Cluster 72": 0, "Unassigned": 1})})
        self.assertEqual(overview["schema"], 2)

    def test_renamed_and_reordered_rows_give_the_same_numbers(self):
        table = table_of(COHORT)
        table["Specimen_ID"] = "Z9/" + table["Specimen_ID"]
        table["Representative_Sequence_ID"] = table["Representative_Sequence_ID"].str.replace("ISO-", "GNM_")
        table["Location_Name"] = table["Location_Name"].replace({"Harbor Clinic North": "Unit 4 (east wing)",
                                                                 "Riverside Annex": "Ward B"})
        table["Genotype"] = table["Genotype"].replace({"Group Kappa": "clade-ω", "Cluster 72": "X/11"})
        shuffled = to_csv(table.iloc[[7, 2, 10, 0, 5, 3, 9, 1, 8, 4, 6]])
        original, renamed = overview_for(COHORT), overview_for(shuffled)
        back = {"clade-ω": "Group Kappa", "X/11": "Cluster 72", "Unassigned": "Unassigned"}
        first, second = numbers(original), numbers(renamed)
        self.assertEqual(first[:4] + first[5:], second[:4] + second[5:])
        self.assertEqual(first[4], {back[name]: display for name, display in second[4].items()})
        self.assertEqual([(week["week"], week["n"]) for week in original["genotype_time"]["weeks"]],
                         [(week["week"], week["n"]) for week in renamed["genotype_time"]["weeks"]])
        self.assertEqual(original["outcomes"]["weeks"], renamed["outcomes"]["weeks"])

    def test_an_added_specimen_changes_the_numbers(self):
        added = with_rows(COHORT, [{"Specimen_ID": "KX-0112", "Sample_Kind": "individual",
                                    "Representative_Sequence_ID": "ISO-KX0112", "Collection_Date": "2027-02-25",
                                    "Received_Date": "2027-02-26", "Location_Name": "Riverside Annex",
                                    "Sequenced": "yes", "Genome_QC_Status": "pass", "Genome_QC_Rule": "TESTLAB-QC-r3",
                                    "Genotype": "Cluster 72", "Typing_Scheme": "TESTLAB-SCHEME",
                                    "Typing_Version": "r2", "Snapshot_Date": "2027-03-01"}])
        self.assertEqual(numbers(overview_for(added)),
                         (12, 8, 6, "75.0%", {"Group Kappa": "3 / 6 (50.0%)", "Cluster 72": "2 / 6 (33.3%)",
                                              "Unassigned": "1 / 6 (16.7%)"}, "83.3%"))


class TypingContextTest(unittest.TestCase):
    def ten_genomes(self, extra=()):
        """10 accepted genomes: 6 typed under S v1, 4 untyped that state no scheme (plus `extra` rows)."""

        rows = []
        for number in range(1, 11):
            typed = number <= 6
            rows.append({"Specimen_ID": f"TC-{number:02d}", "Sample_Kind": "individual",
                         "Representative_Sequence_ID": f"TCSEQ-{number:02d}", "Collection_Date": "2027-01-11",
                         "Received_Date": "2027-01-12", "Sequenced": "yes", "Genome_QC_Status": "pass",
                         "Genome_QC_Rule": "TESTLAB-QC-r3", "Genotype": ("Alpha" if number <= 4 else "Beta") if typed else "",
                         "Typing_Scheme": "S" if typed else "", "Typing_Version": "v1" if typed else ""})
        return with_rows(to_csv(table_of(COHORT).iloc[0:0]), rows + list(extra))

    V2_GENOME = {"Specimen_ID": "TC-11", "Sample_Kind": "individual", "Representative_Sequence_ID": "TCSEQ-11",
                 "Collection_Date": "2027-01-18", "Received_Date": "2027-01-19", "Sequenced": "yes",
                 "Genome_QC_Status": "pass", "Genome_QC_Rule": "TESTLAB-QC-r3", "Genotype": "Alpha",
                 "Typing_Scheme": "S", "Typing_Version": "v2"}

    def test_numbers_e1_wording_title_csv_label_and_the_any_scheme_line_with_a_conflict(self):
        # H4: the panel title names the narrower denominator (6 of the 10 usable genomes declare scheme S).
        overview = overview_for(self.ten_genomes())
        self.assertIn("Genotypes among 6 usable genome(s) declaring this scheme", rendered(overview))
        everyone = overview_for(self.ten_genomes(), declared_typing={"scheme": "S", "version": "v1"})
        self.assertIn("Genotypes among 10 usable genome(s) Alpha", rendered(everyone))  # no narrowing said
        # H5: the CSV label uses the same words as the note.
        table = overview_table(overview)
        labels = set(table.loc[table["Record_Type"].eq("typing_context"), "Metric"])
        self.assertIn("Accepted genomes that state no typing scheme", labels)
        self.assertNotIn("Accepted genomes that declare no typing scheme", labels)
        # H6: a declaration that conflicts with the rows leaves genomes outside: the any-scheme line is given too.
        conflict = overview_for(self.ten_genomes(), declared_typing={"scheme": "S", "version": "v9"})
        self.assertEqual(conflict["typing_summary"]["placement"], "conflict")
        self.assertIn("Typed under any scheme: 6 of all 10 accepted genomes; 4 state no scheme.",
                      conflict["typing_summary"]["text"])
        self.assertIn("Typed under any scheme: 6 of all 10 accepted genomes; 4 state no scheme.", rendered(conflict))
        pdf, _ = written_by(lambda: overview_pdf(conflict))
        self.assertIn("Typed under any scheme: 6 of all 10 accepted genomes", pdf)

    def test_numbers_beyond_a_scheme_name_with_a_bar_is_named_exactly_when_chosen(self):
        from studies.state import scope_options

        rows = [{**self.V2_GENOME, "Specimen_ID": f"BAR-{n}", "Representative_Sequence_ID": f"BARSEQ-{n}",
                 "Typing_Scheme": "S|X", "Typing_Version": "v1", "Location_Name": "North" if n < 2 else "South"}
                for n in range(3)]
        rows.append({**self.V2_GENOME, "Typing_Scheme": "T", "Typing_Version": "v1", "Location_Name": "East"})
        text = with_rows(to_csv(table_of(COHORT).iloc[0:0]), rows)
        # FIX_PLAN_5 A3: a "|" inside a name is escaped in the key ("%7C"); the name itself is shown unchanged.
        overview = overview_for(text, typing="S%7CX|v1")
        self.assertTrue(overview["genotype"]["available"])
        self.assertIn("typing context S|X (v1)", overview["selection"]["label"])
        options = scope_options(register(text))
        self.assertIn({"key": "S%7CX|v1", "label": "S|X (v1)"}, options["typing"])
        scoped, selection = select_scope(register(text), sites=["East"])
        chosen = build_overview(NO_RUN, scoped, selection=selection, typing="S%7CX|v1")
        self.assertIn("declares the chosen typing context S|X (v1).", chosen["genotype"]["reason"])

    def test_a3_two_contexts_whose_names_join_to_the_same_text_stay_apart(self):
        from studies.state import scope_options

        def genome(n, genotype, scheme, version):
            return {**self.V2_GENOME, "Specimen_ID": f"PIPE-{n}", "Representative_Sequence_ID": f"PIPESEQ-{n}",
                    "Genotype": genotype, "Typing_Scheme": scheme, "Typing_Version": version}

        rows = [genome(1, "G1", "A|B", "C"), genome(2, "G1", "A|B", "C"), genome(3, "G2", "A", "B|C"),
                genome(4, "G3", "P%7CQ", "v1"), genome(5, "G4", "P", "Q|v1")]  # "%7C" written in a name, too
        text = with_rows(to_csv(table_of(COHORT).iloc[0:0]), rows)
        options = {item["key"]: item["label"] for item in scope_options(register(text))["typing"]}
        self.assertEqual(options, {"A%7CB|C": "A|B (C)", "A|B%7CC": "A (B|C)", "P%257CQ|v1": "P%7CQ (v1)",
                                   "P|Q%7Cv1": "P (Q|v1)"})
        expected = {"A%7CB|C": ("A|B", "C", {"G1": 2}), "A|B%7CC": ("A", "B|C", {"G2": 1}),
                    "P%257CQ|v1": ("P%7CQ", "v1", {"G3": 1}), "P|Q%7Cv1": ("P", "Q|v1", {"G4": 1})}
        for key, (scheme, version, counts) in expected.items():
            self.assertEqual(surveillance_overview.split_context(key), (scheme, version))
            overview = overview_for(text, typing=key)
            genotype = overview["genotype"]
            self.assertEqual((genotype["scheme"], genotype["version"], genotype["denominator"]),
                             (scheme, version, sum(counts.values())))
            self.assertEqual({row["genotype"]: row["count"] for row in genotype["rows"] if row["count"]}, counts)
            self.assertEqual(sum(week["n"] for week in overview["genotype_time"]["weeks"]), sum(counts.values()))
            table = overview_table(overview)
            weekly = table[table["Record_Type"].eq("genotype_by_collection_week")]
            shown = {metric: int(value) for metric, value in zip(weekly["Metric"], weekly["Numerator"]) if value}
            self.assertEqual({name: count for name, count in shown.items() if count}, counts)
        # A name without "|" or "%" keeps the key it had before (saved overviews and bookmarks keep working).
        self.assertEqual(surveillance_overview.context_key("DEMO-TYPING", "DEMO-v1"), "DEMO-TYPING|DEMO-v1")

    def test_spec_2_a_single_context_never_takes_genomes_that_state_no_scheme_by_assumption(self):
        # FIX_PLAN_2 E1: without a declaration they stay outside the denominator, also with one context only.
        overview = overview_for(self.ten_genomes())
        genotype = overview["genotype"]
        self.assertTrue(genotype["available"])
        self.assertEqual((genotype["denominator"], genotype["coverage"]["display"]), (6, "100.0%"))
        self.assertNotIn("assumed_unassigned", genotype)
        self.assertIn("among genomes declaring this scheme", genotype["coverage"]["detail"])  # never a bare 100%
        self.assertNotIn("ssume", json.dumps(overview, default=str))
        typing = overview["typing_summary"]
        self.assertEqual((typing["placement"], typing["outside"]), ("outside", 4))
        self.assertIn("Typed under any scheme: 6 of all 10 accepted genomes; 4 state no scheme.", typing["text"])
        self.assertIn("To include them, state the typing scheme on those rows, or declare the study's typing scheme "
                      "in a saved study.", typing["text"])
        self.assertTrue(any("Typing scheme for 4 untyped usable genome(s)" in gap["missing"] for gap in overview["gaps"]))
        # The summary sentence, CSV, PDF and figure say the same.
        self.assertIn("Alpha: 4 of 6 genomes declaring this scheme (66.7%)", overview["summary"])
        self.assertIn("4 accepted genomes state no typing scheme and are not in this denominator", overview["summary"])
        table = overview_table(overview)
        typed = table[table["Metric"].eq("Accepted genomes typed under any scheme")].iloc[0]
        self.assertEqual((str(typed["Numerator"]), str(typed["Denominator"])), ("6", "10"))
        self.assertIn("4 state no scheme", typed["Detail"])
        coverage = table[table["Record_Type"].eq("genotype_composition") & table["Metric"].eq("Typing coverage")]
        self.assertIn("among genomes declaring this scheme", coverage["Detail"].iloc[0])
        pdf, _ = written_by(lambda: overview_pdf(overview))
        self.assertIn("denominator 6 accepted representative genomes declaring this scheme", pdf)
        self.assertIn("4 state no scheme", pdf)
        self.assertIn("4 state no scheme", overview["genotype"]["note"])  # printed under the overview figure

    def test_a_second_version_never_turns_sixty_percent_into_an_unqualified_hundred(self):
        overview = overview_for(self.ten_genomes([self.V2_GENOME]))
        self.assertFalse(overview["genotype"]["available"])
        self.assertIn("not combined", overview["genotype"]["reason"])
        contexts = {context["key"]: context for context in overview["typing_contexts"]}
        self.assertEqual(sorted(contexts), ["S|v1", "S|v2"])
        first = contexts["S|v1"]
        self.assertEqual((first["denominator"], first["coverage"]["display"]), (6, "100.0%"))
        self.assertIn("among genomes declaring this scheme", first["coverage"]["detail"])  # never a bare 100%
        self.assertEqual(overview["typing_summary"]["outside"], 4)
        self.assertIn("Typed under any scheme: 7 of all 11 accepted genomes; 4 state no scheme.",
                      overview["typing_summary"]["text"])
        table = overview_table(overview)
        by_context = table[table["Record_Type"].eq("genotype_composition_by_context")]
        self.assertEqual(set(by_context["Source"]) - {"Register: S (v1)", "Register: S (v2)"}, {"S (v1)", "S (v2)"})
        headline = table[table["Record_Type"].eq("genotype_composition")]
        self.assertEqual(list(headline["Value"]), ["Not available"])
        typed = table[table["Metric"].eq("Accepted genomes typed under any scheme")].iloc[0]
        self.assertEqual((str(typed["Numerator"]), str(typed["Denominator"])), ("7", "11"))

    def test_a_declared_context_places_the_untyped_genomes_and_keeps_sixty_percent(self):
        declared = {"scheme": "S", "version": "v1"}
        for text in (self.ten_genomes(), self.ten_genomes([self.V2_GENOME])):
            overview = overview_for(text, declared_typing=declared, typing="S|v1")
            genotype = overview["genotype"]
            self.assertTrue(genotype["available"])
            self.assertEqual((genotype["denominator"], genotype["coverage"]["display"]), (10, "60.0%"))
            self.assertEqual(genotype["declared_unassigned"], 4)
            self.assertNotIn("assumed_unassigned", genotype)
            self.assertEqual(overview["typing_summary"]["outside"], 0)
        from_context = overview_for(self.ten_genomes(), context={"typing_scheme": "S", "typing_version": "v1"})
        self.assertEqual(from_context["genotype"]["declared_unassigned"], 4)

    def test_numbers_2_a_chosen_context_absent_from_the_selection_is_never_replaced(self):
        rows = [{"Specimen_ID": f"TS-{number}", "Sample_Kind": "individual", "Representative_Sequence_ID": f"TSQ-{number}",
                 "Collection_Date": "2027-01-05", "Location_Name": site, "Sequenced": "yes", "Genome_QC_Status": "pass",
                 "Genome_QC_Rule": "R", "Genotype": genotype, "Typing_Scheme": "T", "Typing_Version": version}
                for number, site, genotype, version in [(1, "A", "G1", "v1"), (2, "B", "X9", "v2"), (3, "B", "X8", "v2")]]
        scoped, selection = select_scope(register(with_rows(to_csv(table_of(COHORT).iloc[0:0]), rows)), sites=["B"])
        overview = build_overview(NO_RUN, scoped, selection=selection, typing="T|v1")
        genotype = overview["genotype"]
        self.assertFalse(genotype["available"])
        self.assertNotEqual(genotype.get("key"), "T|v2")
        self.assertIn("No accepted genome in this scope declares the chosen typing context T (v1)", genotype["reason"])
        self.assertFalse(any(context["selected"] for context in overview["typing_contexts"]))
        self.assertIn("No accepted genome in this scope declares the chosen typing context T (v1)", overview["summary"])
        self.assertFalse(overview["genotype_time"]["available"])
        table = overview_table(overview)
        headline = table[table["Record_Type"].eq("genotype_composition")]
        self.assertEqual(list(headline["Value"]), ["Not available"])
        self.assertIn("T (v1)", headline["Detail"].iloc[0])
        self.assertFalse(any("Usable genotype assignments" in gap["missing"] for gap in overview["gaps"]))
        # Choosing the context that is there shows it, and the sentence names its version.
        shown = build_overview(NO_RUN, scoped, selection=selection, typing="T|v2")
        self.assertEqual((shown["genotype"]["key"], shown["genotype"]["available"]), ("T|v2", True))
        self.assertIn("unassigned (T, v2)", shown["summary"])

    def test_a_conflicting_declared_context_places_them_nowhere_and_says_so(self):
        overview = overview_for(self.ten_genomes(), declared_typing={"scheme": "OTHER-SCHEME", "version": ""})
        genotype = overview["genotype"]
        self.assertEqual((genotype["denominator"], genotype["coverage"]["display"]), (6, "100.0%"))
        self.assertIn("among genomes declaring this scheme", genotype["coverage"]["detail"])
        self.assertEqual(overview["typing_summary"]["placement"], "conflict")
        self.assertIn("4 accepted genomes without a typing scheme on the row are in no denominator",
                      overview["typing_summary"]["text"])
        self.assertIn("OTHER-SCHEME", overview["typing_summary"]["text"])

    def test_choosing_a_context_shows_it_and_the_time_chart_follows(self):
        text = self.ten_genomes([self.V2_GENOME])
        chosen = overview_for(text, typing="S|v2")
        self.assertTrue(chosen["genotype"]["available"])
        self.assertEqual((chosen["genotype"]["version"], chosen["genotype"]["denominator"]), ("v2", 1))
        self.assertEqual([context["selected"] for context in chosen["typing_contexts"]], [False, True])
        self.assertEqual(sum(week["n"] for week in chosen["genotype_time"]["weeks"]), 1)
        self.assertEqual(cards(chosen)["usable"]["value"], 11)  # a typing choice never filters the specimens

    def test_an_untyped_genome_naming_another_version_is_its_own_context(self):
        overview = overview_for(edited(CONTRACT_A, {"DEMO-SP004": {"Typing_Version": "DEMO-v2"}}))
        self.assertFalse(overview["genotype"]["available"])
        contexts = {context["key"]: context for context in overview["typing_contexts"]}
        self.assertEqual(contexts["DEMO-TYPING|DEMO-v1"]["denominator"], 3)  # no longer merged silently
        self.assertEqual((contexts["DEMO-TYPING|DEMO-v2"]["denominator"], contexts["DEMO-TYPING|DEMO-v2"]["assigned"]),
                         (1, 0))

    def test_typing_outside_the_composition_is_kept_and_counted(self):
        text = edited(CONTRACT_A, {"DEMO-SP005": {"Genotype": "Genotype C", "Typing_Scheme": "PARTIAL-REGION-TYPING",
                                                  "Typing_Version": "p1"}})
        text = with_rows(text, [{"Specimen_ID": "DEMO-PW1", "Sample_Kind": "pooled", "Genotype": "Mixture M",
                                 "Typing_Scheme": "DEMO-TYPING", "Snapshot_Date": "2026-12-02"}])
        overview = overview_for(text)
        self.assertEqual([row["genotype"] for row in overview["genotype"]["rows"]],
                         ["Genotype A", "Genotype B", "Unassigned"])  # the composition is unchanged
        outside = overview["typing_outside_composition"]
        self.assertEqual((outside["individual"], outside["pooled"]), (1, 1))
        self.assertIn("1 typed individual specimen has no accepted representative genome; 1 pooled row carries a "
                      "genotype label.", outside["text"])
        self.assertIn("kept as reported", outside["text"])
        table = overview_table(overview)
        kept = table[table["Record_Type"].eq("typing_not_in_composition")]
        self.assertEqual(sorted(zip(kept["Sample_Kind"], kept["Metric"], kept["Source"])),
                         [("individual", "Genotype C", "PARTIAL-REGION-TYPING (p1)"),
                          ("pooled", "Mixture M", "DEMO-TYPING (version not stated)")])
        self.assertEqual(export_summary(overview)["typing_outside_composition"]["individual"], 1)
        note = " ".join(parse_text(text)["notes"])
        self.assertNotIn("one scheme and version at a time", note)


class DenominatorWordingTest(unittest.TestCase):
    def test_zero_and_unknown_denominators_are_unavailable_never_zero_percent(self):
        nothing = edited(COHORT, {specimen: {"Sequenced": "no", "Genome_QC_Status": "pending",
                                             "Representative_Sequence_ID": "", "Genotype": "", "Typing_Scheme": "",
                                             "Typing_Version": "", "Genome_QC_Rule": ""}
                                  for specimen in table_of(COHORT)["Specimen_ID"]})
        overview = overview_for(nothing)
        recovery = cards(overview)["recovery"]
        self.assertFalse(recovery["available"])
        self.assertIsNone(recovery["value"])  # an unavailable rate has no number, never 0
        self.assertEqual(recovery["display"], "Not available")
        self.assertIn("denominator would be 0", recovery["reason"])
        text = json.dumps(export_summary(overview)) + overview_table(overview).to_csv()
        for wrong in ["NaN", "nan%", "0.0%", "inf%", "Infinity"]:
            self.assertNotIn(wrong, text)
        unknown = overview_for(edited(COHORT, {"KX-0106": {"Genome_QC_Status": "unknown"}}))
        self.assertFalse(cards(unknown)["recovery"]["available"])
        self.assertIn("Known outcomes only: 5 / 6 (83.3%)", cards(unknown)["recovery"]["detail"])
        # The sentence says why, as one sentence (one closing period, outside the bracket).
        self.assertIn("genome recovery is not shown (1 sequenced specimen(s) have no final QC outcome (pending or "
                      "unknown)). Group Kappa:", unknown["summary"])

    def test_numbers_4_a_missing_or_blank_status_column_is_not_provided_never_zero(self):
        header = "Specimen_ID,Sample_Kind,Received_Date"
        for name, text in [("no columns", f"{header}\nS1,individual,2027-01-05\nS2,individual,2027-01-05\n"),
                           ("blank", f"{header},Sequenced,Genome_QC_Status\nS1,individual,2027-01-05,,\n"
                                     "S2,individual,2027-01-05,,\n")]:
            overview = overview_for(text)
            values = cards(overview)
            for key in ("sequenced", "usable", "recovery"):
                self.assertFalse(values[key]["available"], (name, key))
                self.assertEqual(values[key]["display"], "Not available")
            self.assertIn("sequencing status was not provided", values["sequenced"]["reason"])
            self.assertIn("Of 2 individual specimens received, the sequencing status was not provided for any of "
                          "them", overview["summary"])
            for wrong in ["0 were sequenced", "0 yielded", "0 of 0 representative"]:
                self.assertNotIn(wrong, overview["summary"], name)
            table = overview_table(overview)
            rows = table[table["Record_Type"].eq("summary") & table["Sample_Kind"].eq("individual")]
            shown = dict(zip(rows["Metric"], rows["Value"]))
            self.assertEqual((shown["Specimens sequenced"], shown["Usable representative genomes"]),
                             ("Not available", "Not available"), name)
            self.assertIn("sequencing status was not provided",
                          rows.loc[rows["Metric"].eq("Specimens sequenced"), "Detail"].iloc[0])
        # Sequenced, but every QC outcome is blank: usable genomes are not provided either, not 0.
        qc = overview_for(f"{header},Sequenced,Genome_QC_Status\nS1,individual,2027-01-05,yes,\n"
                          "S2,individual,2027-01-05,yes,\n")
        values = cards(qc)
        self.assertEqual((values["sequenced"]["display"], values["usable"]["display"]), ("2", "Not available"))
        self.assertIn("genome-QC outcome was not provided", values["usable"]["reason"])
        self.assertIn("2 were sequenced; the genome-QC outcome was not provided for any of them", qc["summary"])
        self.assertNotIn("0 yielded", qc["summary"])
        # Explicit "no" keeps today's wording.
        explicit = overview_for(f"{header},Sequenced,Genome_QC_Status\nS1,individual,2027-01-05,no,\n"
                                "S2,individual,2027-01-05,no,\n")
        self.assertEqual(cards(explicit)["sequenced"]["display"], "0")
        self.assertIn("Of 2 individual specimens received, 0 were sequenced and 0 yielded an accepted representative "
                      "genome; genome recovery is not shown (no individual specimen is recorded as sequenced (the "
                      "denominator would be 0)).", explicit["summary"])

    def test_numbers_4_b_missing_status_reaches_the_composition_panel_csv_pdf_and_figure(self):
        """Contract Batch A (3 typed specimens) without the Sequenced / QC columns: no output says the composition
        is empty because no genome was accepted, and no count of 0 is written for a status nobody supplied."""

        table = table_of(CONTRACT_A)
        cases = {"sequencing": (to_csv(table.drop(columns=["Sequenced", "Genome_QC_Status", "Genome_QC_Rule"])),
                                "the sequencing status was not provided (unknown for all 8 specimens)"),
                 "qc": (to_csv(table.drop(columns=["Genome_QC_Status", "Genome_QC_Rule"])),
                        "the genome-QC outcome was not provided (unknown for all 6 sequenced specimens)")}
        for name, (text, why) in cases.items():
            overview = overview_for(text)
            reason = f"Genotype composition is not shown because {why}."
            self.assertEqual(overview["genotype"]["reason"], reason, name)
            everything = self.every_text(overview)
            self.assertNotIn("has an accepted representative genome", everything, name)
            self.assertNotIn("have no accepted representative genome", everything, name)
            self.assertIn(reason, everything, name)
            self.assertIn("3 typed individual specimens are not in a composition because " + why, everything, name)
            pdf, _ = written_by(lambda: overview_pdf(overview))
            self.assertIn("Genotype composition: not available. " + reason, pdf, name)
            csv = overview_table(overview)
            status = dict(zip(csv.loc[csv["Record_Type"].eq("status"), "Metric"],
                              csv.loc[csv["Record_Type"].eq("status"), "Value"]))
            self.assertEqual(status["Sequenced without a usable genome (QC fail)"], "Not available", name)
            composition_row = csv[csv["Record_Type"].eq("genotype_composition")].iloc[0]
            self.assertEqual((composition_row["Value"], composition_row["Detail"]), ("Not available", reason))
            if name == "sequencing":
                self.assertEqual(status["Not yet sequenced"], "Not available")
                self.assertEqual(cards(overview)["received"]["detail"], "8 sequencing status unknown")
            else:
                self.assertEqual(status["Not yet sequenced"], 2)  # an explicit "no" is a stated outcome
                self.assertEqual(cards(overview)["sequenced"]["detail"], "6 QC pending or unknown")
        # Explicit values keep today's wording and numbers.
        explicit = overview_for(edited(CONTRACT_A, {}))
        self.assertEqual(cards(explicit)["received"]["detail"], "2 not yet sequenced")
        self.assertEqual(cards(explicit)["sequenced"]["detail"], "2 failed QC")
        csv = overview_table(explicit)
        status = dict(zip(csv.loc[csv["Record_Type"].eq("status"), "Metric"],
                          csv.loc[csv["Record_Type"].eq("status"), "Value"]))
        self.assertEqual((status["Not yet sequenced"], status["Sequenced without a usable genome (QC fail)"]), (2, 2))
        failed = overview_for("Specimen_ID,Sample_Kind,Received_Date,Sequenced,Genome_QC_Status,Genotype,"
                              "Typing_Scheme\nS1,individual,2027-01-05,yes,fail,G1,T\n")
        self.assertEqual(failed["genotype"]["reason"], "No individual specimen has an accepted representative genome.")
        self.assertIn("1 typed individual specimen has no accepted representative genome",
                      failed["typing_outside_composition"]["text"])

    def test_u2_u3_no_status_row_exclusion_row_or_outcome_chart_counts_a_status_nobody_supplied(self):
        """FIX_PLAN_4 U2/U3 (verifier's h1_dump.py, scenarios a, b and d): with the sequencing status (or every
        genome-QC outcome) not provided, the CSV writes "Not available" for the counts that depend on it, and the
        "Sequencing outcomes" panel, its table, figure and CSV rows are replaced by one "Not shown because" line."""

        table = table_of(CONTRACT_A)
        blank = table.copy()
        blank["Sequenced"], blank["Genome_QC_Status"] = "", ""
        sequencing = "the sequencing status was not provided (unknown for all 8 specimens)"
        qc = "the genome-QC outcome was not provided (unknown for all 6 sequenced specimens)"
        cases = {"a": (to_csv(table.drop(columns=["Sequenced", "Genome_QC_Status", "Genome_QC_Rule"])), sequencing),
                 "b": (to_csv(blank), sequencing),
                 "d": (to_csv(table.drop(columns=["Genome_QC_Status", "Genome_QC_Rule"])), qc)}
        pass_row = "QC pass without a representative sequence (not a usable genome)"
        unresolved_row = "Sequenced with QC pending or unknown (not in a final recovery rate)"
        for name, (text, why) in cases.items():
            overview = overview_for(text)
            detail = f"Not shown because {why}."
            csv = overview_table(overview)

            def value(kind, metric):
                row = csv[csv["Record_Type"].eq(kind) & csv["Metric"].eq(metric)].iloc[0]
                return row["Value"], row["Detail"]

            self.assertEqual(value("exclusion", pass_row), ("Not available", detail), name)
            if name == "d":  # sequenced and QC pending or unknown are stated counts here
                self.assertEqual(value("status", "Sequenced with QC pending or unknown"), (6, ""))
                self.assertEqual(value("exclusion", unresolved_row), (6, ""))
            else:
                self.assertEqual(value("status", "Sequenced with QC pending or unknown"), ("Not available", detail))
                self.assertEqual(value("exclusion", unresolved_row), ("Not available", detail), name)
            # U3: no weekly counts anywhere; the panel says once why.
            self.assertFalse(csv["Record_Type"].str.startswith("outcomes_by_").any(), name)
            self.assertFalse(csv["Metric"].str.contains("not in the outcome chart").any(), name)
            self.assertEqual([chart[0] for chart in overview_charts(overview)], [], name)
            page = rendered(overview)
            self.assertEqual(page.count(f"Sequencing outcomes by week received Not shown because {why}."), 1, name)
            self.assertNotIn("data table", page, name)
            self.assertEqual(cards(overview)["received"]["value"], 8)  # the received total stays on the card
        # Explicit values keep today's numbers, rows and chart.
        explicit = overview_for(CONTRACT_A)
        csv = overview_table(explicit)
        rows = csv[csv["Record_Type"].isin(["status", "exclusion"])]
        shown = dict(zip(rows["Metric"], rows["Value"]))
        self.assertEqual((shown[pass_row], shown[unresolved_row], shown["Sequenced with QC pending or unknown"]),
                         (0, 0, 0))
        self.assertTrue(csv["Record_Type"].eq("outcomes_by_received_week").any())
        self.assertIn("overview_outcomes", [chart[0] for chart in overview_charts(explicit)])
        self.assertNotIn("Sequencing outcomes by week received Not shown", rendered(explicit))

    def test_numbers_6_the_sequenced_card_note_says_what_it_counts(self):
        header = ("Specimen_ID,Sample_Kind,Representative_Sequence_ID,Received_Date,Sequenced,Genome_QC_Status,"
                  "Genome_QC_Rule\n")
        overview = overview_for(header + "S1,individual,Q1,2027-01-05,yes,pass,R\nS2,individual,,2027-01-05,yes,pass,R\n"
                                         "S3,individual,Q3,2027-01-05,yes,fail,R\n")
        values = cards(overview)
        self.assertEqual((values["sequenced"]["value"], values["usable"]["value"]), (3, 1))
        self.assertEqual(values["sequenced"]["detail"], "1 failed QC · 1 QC pass names no representative sequence")
        self.assertNotIn("without a usable", values["sequenced"]["detail"])
        contract = cards(overview_for(CONTRACT_A))["sequenced"]["detail"]
        self.assertEqual(contract, "2 failed QC")

    @staticmethod
    def large_register(count=2001):
        """`count` sequenced specimens: one QC fail, one unassigned genome, the rest pass with genotype G1."""

        header = ("Specimen_ID,Sample_Kind,Representative_Sequence_ID,Collection_Date,Received_Date,Sequenced,"
                  "Genome_QC_Status,Genome_QC_Rule,Genotype,Typing_Scheme,Typing_Version\n")
        rows = [f"S{number},individual,Q{number},2027-01-05,2027-01-06,yes,{'fail' if number == 0 else 'pass'},R,"
                f"{'' if number == 1 else 'G1'},T,v1" for number in range(count)]
        return header + "\n".join(rows) + "\n"

    def test_numbers_7_a_rate_that_is_not_exactly_0_or_100_never_shows_0_or_100(self):
        overview = overview_for(self.large_register())
        values = cards(overview)
        self.assertEqual((values["recovery"]["numerator"], values["recovery"]["denominator"]), (2000, 2001))
        self.assertEqual(values["recovery"]["display"], ">99.9%")
        self.assertIn("2,000/2,001 = >99.9%", overview["summary"])
        rows = {row["genotype"]: row["display"] for row in overview["genotype"]["rows"]}
        self.assertEqual(rows, {"G1": "1,999 / 2,000 (>99.9%)", "Unassigned": "1 / 2,000 (0.1%)"})  # 0.05% rounds up
        self.assertIn("G1: 1,999 of 2,000 genomes (>99.9%)", overview["summary"])
        self.assertEqual(overview["genotype"]["coverage"]["display"], ">99.9%")
        table = overview_table(overview)
        coverage = table[table["Metric"].eq("Typing coverage")].iloc[0]
        self.assertEqual((coverage["Value"], coverage["Numerator"], coverage["Denominator"]), (">99.9%", 1999, 2000))
        text, _ = written_by(lambda: overview_pdf(overview))
        for wrong in ["100.0%", "(0.0%)"]:
            self.assertNotIn(wrong, overview["summary"] + text + table.to_csv())
        # Exactly 0 and exactly 100 keep their display.
        self.assertEqual(surveillance_overview.percent_text(5, 5), "100.0%")
        self.assertEqual(surveillance_overview.percent_text(0, 5), "0.0%")
        self.assertEqual(surveillance_overview.percent_text(1, 3), "33.3%")
        self.assertEqual(surveillance_overview.percent_text(1, 2001), "<0.1%")
        self.assertEqual(surveillance_overview.percent_text(2000, 2001), ">99.9%")

    def test_numbers_8_the_csv_value_of_a_count_is_a_plain_number(self):
        from genomics.spreadsheet_safety import safe_csv

        overview = overview_for(self.large_register())
        table = overview_table(overview)
        rows = table[table["Record_Type"].eq("summary") & table["Sample_Kind"].eq("individual")]
        values = dict(zip(rows["Metric"], rows["Value"]))
        self.assertEqual((values["Specimens received"], values["Specimens sequenced"],
                          values["Usable representative genomes"], values["Genome recovery"]),
                         (2001, 2001, 2000, ">99.9%"))  # a rate stays as displayed
        recovery = rows[rows["Metric"].eq("Genome recovery")].iloc[0]
        self.assertEqual((recovery["Numerator"], recovery["Denominator"]), (2000, 2001))
        content = safe_csv(table)
        text = content.decode("utf-8") if isinstance(content, bytes) else content
        self.assertNotIn('"2,001"', text)
        self.assertIn("summary,individual,Specimens received,,2001,", text)

    def test_beyond_a_withheld_rate_cannot_be_computed_from_its_csv_row(self):
        overview = overview_for(edited(COHORT, {"KX-0106": {"Genome_QC_Status": "pending"}}))
        self.assertFalse(cards(overview)["recovery"]["available"])
        table = overview_table(overview)
        row = table[table["Record_Type"].eq("summary") & table["Metric"].eq("Genome recovery")].iloc[0]
        self.assertEqual((row["Value"], row["Numerator"], row["Denominator"], row["Percent"]),
                         ("Not available", "", "", ""))
        self.assertIn("Not shown because 1 sequenced specimen(s) have no final QC outcome", row["Detail"])
        self.assertIn("Known outcomes only: 5 / 6 (83.3%)", row["Detail"])  # the page's labeled subset

    def test_unknown_sequencing_status_and_several_rules_qualify_the_rate(self):
        overview = overview_for(edited(COHORT, {"KX-0108": {"Sequenced": "", "Genome_QC_Status": ""},
                                                "KX-0107": {"Genome_QC_Rule": "TESTLAB-QC-r4"}}))
        detail = cards(overview)["recovery"]["detail"]
        self.assertIn("5 / 7 sequenced specimens", detail)
        self.assertIn("1 specimen(s) with unknown sequencing status are not in the denominator", detail)
        self.assertIn("outcomes were reported under 2 QC rules", detail)
        self.assertIn("2 QC rules in this scope (TESTLAB-QC-r3, TESTLAB-QC-r4)", overview["outcome_source"]["text"])

    def test_the_sentence_uses_the_same_cohort_as_the_cards(self):
        partly = overview_for(edited(CONTRACT_A, {"DEMO-SP001": {"Received_Date": ""}}))
        self.assertEqual(cards(partly)["received"]["value"], 7)
        self.assertIn("Of 8 individual specimens registered (7 with a receipt date; snapshot 2026-12-02), 6 were "
                      "sequenced and 4 yielded", partly["summary"])
        self.assertNotIn("Of 7 individual specimens received", partly["summary"])
        table = overview_table(partly)
        status = dict(zip(table.loc[table["Record_Type"].eq("status"), "Metric"],
                          table.loc[table["Record_Type"].eq("status"), "Value"]))
        self.assertEqual((status["Specimens registered"], status["Specimens with a receipt date"]), (8, 7))
        self.assertIn("Of 8 individual specimens received (snapshot 2026-12-02)", overview_for(CONTRACT_A)["summary"])
        none = overview_for(edited(CONTRACT_A, {f"DEMO-SP00{n}": {"Received_Date": ""} for n in range(1, 9)}))
        self.assertIn("Of 8 individual specimens registered (no receipt dates supplied", none["summary"])

    def test_the_outcome_source_is_stated_with_and_without_a_rule_or_linkage(self):
        overview = build_overview(NO_RUN, register(CONTRACT_A), linked=False)
        self.assertIn("as reported by the laboratory", overview["summary"])  # also without any linkage
        self.assertIn("laboratory-reported", overview["outcome_source"]["text"])
        self.assertIn("QC rule: DEMO-QC-v1", overview["outcome_source"]["text"])
        without = overview_for(edited(CONTRACT_A, {f"DEMO-SP00{n}": {"Genome_QC_Rule": ""} for n in range(1, 9)}))
        self.assertIn("no QC rule was stated", without["outcome_source"]["text"])
        text, _ = written_by(lambda: overview_pdf(without))
        self.assertIn("no QC rule was stated", text)
        self.assertIn("no QC rule was stated", overview_table(without).to_csv())

    def test_the_declared_context_changes_the_wording_not_the_counts(self):
        partial = overview_for(COHORT, context={"genome_scope": "partial_region", "region": "capsid gene",
                                                "qc_source": "computed", "qc_policy": "POLICY-9"})
        values = cards(partial)
        self.assertEqual(values["usable"]["label"], "Usable representative sequences (partial region: capsid gene)")
        self.assertEqual(values["recovery"]["label"], "Sequence recovery (partial region)")
        self.assertEqual((values["usable"]["value"], values["recovery"]["display"]), (5, "71.4%"))
        self.assertIn("not whole-genome recovery", partial["outcome_source"]["text"])
        self.assertIn("declared for this study as computed", partial["outcome_source"]["text"])
        self.assertIn("declared QC policy: POLICY-9 (the register rows state a different rule)",
                      partial["outcome_source"]["text"])
        self.assertIn("accepted representative sequence (sequence recovery (partial region) 5/7 = 71.4%)",
                      partial["summary"])
        segmented = overview_for(COHORT, context={"genome_scope": "segmented"})
        self.assertIn("Segments are not counted as complete genomes", segmented["outcome_source"]["text"])
        contract = overview_for(edited(COHORT, {s: {"Received_Date": ""} for s in table_of(COHORT)["Specimen_ID"]}),
                                context={"receipt_by_contract": True})
        first = contract["metrics"][0]
        self.assertEqual((first["key"], first["label"], first["value"]),
                         ("received", "Specimens received (per source contract)", 11))
        self.assertIn("Of 11 individual specimens received (per source contract", contract["summary"])
        self.assertFalse(any("Receipt date" in gap["missing"] for gap in contract["gaps"]))
        self.assertEqual(overview_for(COHORT)["metrics"][2]["label"], "Usable representative genomes")

    @staticmethod
    def every_text(overview):
        """Every sentence and label the overview's outputs write: summary, cards, CSV rows (not the provenance
        block), chart captions, the drawn figures' labels and texts, the PDF section, and the page block."""

        from matplotlib.axes import Axes
        from matplotlib.figure import Figure

        drawn = []

        def recorder(real, position=1):
            def record(self, *args, **kwargs):
                if len(args) >= position:
                    drawn.append(str(args[position - 1]))
                if kwargs.get("label"):
                    drawn.append(str(kwargs["label"]))
                return real(self, *args, **kwargs)
            return record

        table = overview_table(overview)
        table = table[table["Record_Type"].ne("provenance")]
        texts = [overview["summary"]] + [card["label"] + " " + card["detail"] + " " + card["reason"]
                                         for card in overview["metrics"]]
        texts += list(table["Metric"].astype(str)) + list(table["Detail"].astype(str))
        with patch.object(Axes, "set_xlabel", recorder(Axes.set_xlabel)), \
                patch.object(Axes, "set_ylabel", recorder(Axes.set_ylabel)), \
                patch.object(Axes, "set_title", recorder(Axes.set_title)), \
                patch.object(Axes, "bar", recorder(Axes.bar, position=99)), \
                patch.object(Figure, "text", recorder(Figure.text, position=3)):
            for _, title, caption, draw in overview_charts(overview):
                texts += [title, caption]
                draw()
            overview_figure(overview)
        pdf, _ = written_by(lambda: overview_pdf(overview))
        return " ".join(texts + drawn + [pdf, rendered(overview)])

    def test_numbers_3_a_partial_region_or_segmented_context_never_says_genome(self):
        allowed = ["not a whole genome", "whole-genome recovery", "complete genomes", "genome scope", "segmented genome",
                   "Genome_QC_"]  # column names stay
        for context, term in [({"genome_scope": "partial_region", "region": "VP1"}, "representative sequence"),
                              ({"genome_scope": "segmented"}, "representative sequence")]:
            overview = overview_for(COHORT, context=context)
            text = self.every_text(overview)
            for phrase in allowed:
                text = text.replace(phrase, "")
            found = [text[max(0, match.start() - 60):match.end() + 30] for match in re.finditer("genome", text, re.I)]
            self.assertEqual(found, [], context)
            self.assertIn(term, text)
            self.assertIn("Group Kappa: 3 of 5 sequences (60.0%)", overview["summary"])
            self.assertEqual(numbers(overview)[1:4], (7, 5, "71.4%"))  # the counts do not change
        whole = self.every_text(overview_for(COHORT))  # a whole-genome study keeps today's wording
        for sentence in ["Group Kappa: 3 of 5 genomes (60.0%)", "Share of accepted representative genomes (%)",
                         "Shares among accepted representative genomes per collection week",
                         "Usable representative genomes", "Share of usable genomes (%)",
                         "Genotypes among 5 usable genome(s)", "accepted representative individual genome(s)",
                         "Sequenced without a usable genome (QC fail)"]:
            self.assertIn(sentence, whole)


class EmptyStatesTest(unittest.TestCase):
    def test_zero_rows_after_filtering_is_one_truthful_sentence(self):
        filtered, selection = select_scope(register(COHORT), date_from="2030-01-01", date_to="2030-12-31")
        overview = build_overview(NO_RUN, filtered, selection=selection)
        self.assertEqual(overview["metrics"], [])
        self.assertEqual(overview["notes"], ["No specimens match this selection; widen or clear the filter to see "
                                             "the overview."])
        self.assertIn("No specimens match this selection", overview["summary"])
        self.assertNotIn("This run analyzed", overview["summary"])
        self.assertEqual(overview["genotype"]["reason"], "No specimens in this scope.")
        self.assertEqual(overview["selection"]["excluded"]["outside_dates"], 11)
        self.assertTrue(overview_figure(overview).startswith(b"\x89PNG"))
        self.assertEqual(overview_charts(overview), [])

    def test_lead_missing_lines_of_the_exports_have_no_nested_parentheses(self):
        overview = overview_for(edited(COHORT, {"KX-0108": {"Received_Date": "", "Sequenced": "",
                                                             "Genome_QC_Status": ""}}))
        self.assertGreaterEqual(len(overview["gaps"]), 2)
        pdf, _ = written_by(lambda: overview_pdf(overview))
        missing = [line for line in pdf.split("\n") if line.startswith("Missing: ")]
        self.assertEqual(len(missing), len(overview["gaps"]))
        for line in missing:
            depth = deepest = 0
            for character in line:
                depth += {"(": 1, ")": -1}.get(character, 0)
                deepest = max(deepest, depth)
            self.assertLessEqual(deepest, 1, line)
        self.assertIn("adds detailed sequence analysis of those specimens; their register outcomes are still counted "
                      "as reported.", pdf)
        # FIX_PLAN_4 U5 (verifier's typing_probe.py, "two schemes"): the genotype gap on the page and in the PDF.
        two = overview_for("Specimen_ID,Sample_Kind,Representative_Sequence_ID,Received_Date,Sequenced,"
                           "Genome_QC_Status,Genotype,Typing_Scheme,Typing_Version\n"
                           "S1,individual,Q1,2027-01-05,yes,pass,A,S,1\nS2,individual,Q2,2027-01-05,yes,pass,B,R,1\n"
                           "S3,individual,Q3,2027-01-05,yes,pass,,,\n")
        pdf, _ = written_by(lambda: overview_pdf(two))
        line = next(line for line in pdf.split("\n") if line.startswith("Missing: Usable genotype assignments"))
        self.assertEqual(line, "Missing: Usable genotype assignments — adds genotype composition; genotypes come from "
                               "different typing schemes or versions (R 1: 1 assigned; S 1: 1 assigned); they are not "
                               "combined. Each scheme and version is summarized separately.")
        page = rendered(two)
        self.assertIn("Usable genotype assignments — adds genotype composition; genotypes come from different typing "
                      "schemes or versions (R 1: 1 assigned; S 1: 1 assigned)", page)
        for text in (line, page):
            depth = deepest = 0
            for character in text:
                depth += {"(": 1, ")": -1}.get(character, 0)
                deepest = max(deepest, depth)
            self.assertLessEqual(deepest, 1)

    def test_numbers_beyond_the_exports_of_an_empty_overview_say_the_empty_state_once(self):
        from matplotlib.axes import Axes
        from matplotlib.figure import Figure

        filtered, selection = select_scope(register(COHORT), date_from="2030-01-01", date_to="2030-12-31")
        empty = build_overview(NO_RUN, filtered, selection=selection)
        for overview, phrase in [(empty, "No specimens"), (overview_for(POOLED_REGISTER), "never give individual")]:
            table = overview_table(overview)
            self.assertEqual(table[table["Record_Type"].ne("provenance")].to_csv().count(phrase), 1, phrase)
            pdf, _ = written_by(lambda: overview_pdf(overview))
            self.assertEqual(pdf.count(phrase), 1, phrase)
            drawn = []

            def recorder(real):
                def record(self, x, y, text, *args, **kwargs):
                    drawn.append(str(text))
                    return real(self, x, y, text, *args, **kwargs)
                return record

            with patch.object(Axes, "text", recorder(Axes.text)), patch.object(Figure, "text", recorder(Figure.text)):
                overview_figure(overview)
            self.assertEqual(" ".join(drawn).replace("\n", " ").count(phrase), 1, phrase)
        self.assertIn("No specimens match this selection; widen or clear the filter",
                      " ".join(overview_table(empty)["Detail"].astype(str)))

    def test_a_register_only_scope_says_nothing_about_pooled_variant_files(self):
        text = with_rows(COHORT, [dict(zip(table_of(POOLED_REGISTER).columns, row))
                                  for row in table_of(POOLED_REGISTER).itertuples(index=False)])
        ids = {"sequences": set(), "pooled_specimens": set(), "pooled_libraries": set(), "pooled_specimen_column": False}
        overview = build_overview(NO_RUN, register(text), ids=ids, linked=False)
        self.assertIsNone(overview["pooled"]["linked"])
        self.assertNotIn("pooled variant files give no Specimen_ID", json.dumps(overview, default=str))
        self.assertFalse(any("pooled variant files" in gap["missing"] for gap in overview["gaps"]))
        self.assertEqual(len(overview["notes"]), 1)
        self.assertIn("No detailed analysis has run for these data yet", overview["notes"][0])
        self.assertIn("pooled variant files, enable the detailed analyses", overview["notes"][0])  # the next input
        self.assertIsNone(overview["linkage"])

    def test_a_pooled_only_register_states_what_it_cannot_show(self):
        overview = overview_for(POOLED_REGISTER)
        self.assertEqual(overview["metrics"], [])
        self.assertEqual((overview["pooled"]["registered"], overview["pooled"]["sequenced"]), (3, 2))
        self.assertEqual(len(overview["notes"]), 1)
        self.assertIn("pooled specimens only", overview["notes"][0])
        self.assertIn("need individual specimen rows", overview["notes"][0])
        self.assertIn("linked when a pooled variant table with a Specimen_ID column is analyzed",
                      overview["pooled"]["link_note"])  # nothing pooled was analyzed here

    def test_ordinary_2_a_run_without_a_register_names_each_count_once(self):
        # FIX_PLAN_2 E2: "This run analyzed 6 individual sequences analyzed." had the verb twice.
        result = {"individual": None, "pooled": None, "compared_sequence_ids": [f"G00{n}" for n in range(1, 7)]}
        overview = build_overview(result)
        self.assertIn("This run analyzed 6 individual sequences. Laboratory totals", overview["summary"])
        self.assertEqual([row["label"] for row in overview["run_counts"]], ["Individual sequences analyzed"])  # card
        ids = {"sequences": {"G1"}, "pooled_specimens": {"S1", "S2"}, "pooled_libraries": {"L1", "L2", "L3", "L4"},
               "pooled_specimen_column": True}
        both = build_overview(NO_RUN, ids=ids)
        self.assertIn("This run analyzed 1 individual sequence; 4 pooled libraries with variant data; 2 pooled "
                      "specimens in the variant files.", both["summary"])

    def test_analyzed_ids_without_a_reference_come_from_the_compared_sequences(self):
        result = {"individual": None, "pooled": None, "compared_sequence_ids": ["ISO-000417", "ISO-KX0102"]}
        self.assertEqual(analyzed_ids(result)["sequences"], {"ISO-000417", "ISO-KX0102"})
        overview = build_overview(result, register(COHORT))
        self.assertIn("2 linked to sequences analyzed in this run", cards(overview)["usable"]["detail"])


class ScopeSelectionTest(unittest.TestCase):
    def test_date_site_and_exclusions_are_counted_separately(self):
        text = edited(COHORT, {"KX-0103": {"Collection_Date": ""}, "KX-0104": {"Collection_Date": "2027-02"},
                               "KX-0105": {"Collection_Date": "2027"}, "KX-0111": {"Location_Name": ""}})
        whole = register(text)
        filtered, selection = select_scope(whole, date_from="2027-02-01", date_to="2027-02-28")
        # A month wholly inside the range counts; a year that is only partly inside cannot be decided.
        self.assertEqual(selection["excluded"], {"other_source": 0, "other_site": 0, "outside_dates": 0,
                                                 "no_collection_date": 1, "partial_date_undecided": 1})
        self.assertEqual((selection["total"], selection["included"]), (11, 9))
        self.assertIn("KX-0104", list(filtered["table"]["Specimen_ID"]))
        self.assertEqual(selection["text"], "specimens collected 2027-02-01 to 2027-02-28")
        narrow, chosen = select_scope(whole, date_from="2027-02-08", date_to="2027-02-14",
                                      sites=["Harbor Clinic North"])
        # Counted once each, in filter order: 6 at another site; of the 5 left, 3 outside the week, 1 year-only.
        self.assertEqual(chosen["excluded"], {"other_source": 0, "other_site": 6, "outside_dates": 3,
                                              "no_collection_date": 0, "partial_date_undecided": 1})
        self.assertEqual(list(narrow["table"]["Specimen_ID"]), ["KX-0107"])
        self.assertEqual(chosen["total"] - chosen["included"], sum(chosen["excluded"].values()))
        unstated, by_site = select_scope(whole, sites=["Not stated"])
        self.assertEqual(list(unstated["table"]["Specimen_ID"]), ["KX-0111"])
        one_name, by_name = select_scope(whole, sites="Riverside Annex")  # one name as text, not a list
        self.assertEqual((by_name["sites"], len(one_name["table"])), (["Riverside Annex"], 5))
        self.assertEqual(by_site["whole"]["sites"], ["Harbor Clinic North", "Riverside Annex", "Not stated"])
        self.assertEqual(len(whole["table"]), 11)  # the register given to select_scope is not changed
        with self.assertRaises(ValueError):
            select_scope(whole, date_from="02/01/2027")
        with self.assertRaises(ValueError):
            select_scope(whole, date_from="2027-03-01", date_to="2027-02-01")

    def test_any_year_or_month_the_register_accepts_can_be_filtered(self):
        """A year-only or year-month date is compared as a calendar period, whatever the year (no error)."""

        text = edited(COHORT, {"000417": {"Collection_Date": "1500"}, "KX-0102": {"Collection_Date": "9999"},
                               "KX-0103": {"Collection_Date": "2262-12"}, "KX-0104": {"Collection_Date": "2027-13"},
                               "KX-0105": {"Collection_Date": "2027-00"}, "KX-0106": {"Collection_Date": "0000"},
                               "KX-0107": {"Collection_Date": "2027-02"}})
        whole = register(text)
        filtered, selection = select_scope(whole, date_from="2027-02-01", date_to="2027-02-28")
        # 1500, 9999 and 2262-12 lie outside; month 13, month 00 and year 0000 are not periods (undated);
        # 2027-02 is wholly inside. The other four specimens have complete February dates.
        self.assertEqual(selection["excluded"], {"other_source": 0, "other_site": 0, "outside_dates": 3,
                                                 "no_collection_date": 3, "partial_date_undecided": 0})
        self.assertEqual(sorted(filtered["table"]["Specimen_ID"]),
                         ["KX-0107", "KX-0108", "KX-0109", "KX-0110", "KX-0111"])
        open_ended, later = select_scope(whole, date_from="2027-02-15")
        # Only the year 1500 ends before the start; February 2027 is partly before it, so it cannot be decided.
        self.assertEqual((later["excluded"]["outside_dates"], later["excluded"]["partial_date_undecided"]), (1, 1))
        self.assertIn("KX-0102", list(open_ended["table"]["Specimen_ID"]))  # the year 9999 is after the start
        overview = build_overview(NO_RUN, filtered, selection=selection)
        self.assertEqual(overview["selection"]["included"], 5)
        self.assertTrue(overview_figure(overview).startswith(b"\x89PNG"))

    def test_a_source_selection_uses_the_study_source_column(self):
        study = register(COHORT)
        table = study["table"].copy()
        table["Source_System"] = ["LIMS-NORTH"] * 6 + ["LIMS-SOUTH"] * 5
        filtered, selection = select_scope({**study, "table": table}, sources=["LIMS-SOUTH"])
        self.assertEqual((selection["included"], selection["excluded"]["other_source"]), (5, 6))
        self.assertEqual(selection["whole"]["sources"], ["LIMS-NORTH", "LIMS-SOUTH"])
        self.assertEqual(selection["text"], "source LIMS-SOUTH")
        one_off, other = select_scope(register(COHORT), sources=["LIMS-SOUTH"])  # no source column: nothing matches
        self.assertEqual((other["included"], other["excluded"]["other_source"]), (0, 11))

    def test_page_object_csv_pdf_workbook_and_json_agree_on_a_selection(self):
        filtered, selection = select_scope(register(COHORT), date_from="2027-02-01", date_to="2027-02-14")
        overview = build_overview(NO_RUN, filtered, selection=selection, analysis_time="2027-03-02 08:00 UTC")
        self.assertEqual(numbers(overview)[:4], (6, 6, 4, "66.7%"))  # 4 accepted of 6 sequenced in these two weeks
        self.assertEqual({row["genotype"]: row["count"] for row in overview["genotype"]["rows"]},
                         {"Group Kappa": 3, "Cluster 72": 1, "Unassigned": 0})
        sentence = "specimens collected 2027-02-01 to 2027-02-14"
        totals = ("6 of 11 specimen(s) of the whole register are in this selection (left out: 5 collected outside the "
                  "dates). Whole register: 11 individual specimen(s), 11 with a receipt date, 7 sequenced, 5 with a "
                  "usable representative genome.")
        self.assertEqual((overview["selection"]["text"], overview["selection"]["totals"]), (sentence, totals))
        self.assertIn(sentence, overview["scope"])
        self.assertIn(f"Filtered view ({sentence}).", overview["summary"])
        table = overview_table(overview)
        chosen = table[table["Record_Type"].eq("selection")].iloc[0]
        self.assertEqual((chosen["Value"], chosen["Denominator"], chosen["Detail"]), (6, 11, sentence))
        left_out = dict(zip(table.loc[table["Record_Type"].eq("exclusion"), "Metric"],
                            table.loc[table["Record_Type"].eq("exclusion"), "Value"]))
        self.assertEqual(left_out["Left out of the selection: collected outside the dates"], 5)
        self.assertEqual(left_out["Left out of the selection: without a collection date"], 0)
        self.assertEqual(summary_values(table.astype(str))["Specimens received"], "6")
        stored = json.loads(json.dumps(export_summary(overview)))
        self.assertEqual(stored["selection"]["excluded"]["outside_dates"], 5)
        self.assertEqual(stored["selection"]["text"], sentence)
        self.assertEqual([card["display"] for card in stored["metrics"]], ["6", "6", "4", "66.7%"])
        self.assertEqual(stored["genotype_time"]["weeks"], overview["genotype_time"]["weeks"])  # the chart's series
        text, _ = written_by(lambda: overview_pdf(stored))
        for expected in [f"Selection: Filtered view: {sentence}", "Whole scope: " + totals, "Specimens received: 6",
                         "Genome recovery: 66.7%", "Group Kappa: 3 / 4 (75.0%)"]:
            self.assertIn(expected, text)
        workbook, _ = build_workbook({"surveillance_overview.csv": table},
                                     {"surveillance": stored, "findings": [], "notes": {}})
        book = openpyxl.load_workbook(io.BytesIO(workbook), read_only=True)
        summary_sheet = " | ".join(str(row[0]) for row in book["Summary"].iter_rows(values_only=True) if row and row[0])
        self.assertIn(f"Selection: Filtered view: {sentence}", summary_sheet)
        self.assertIn("Whole scope: " + totals, summary_sheet)
        sheet = list(book["Surveillance overview"].iter_rows(values_only=True))
        self.assertEqual(len(sheet) - 1, len(table))
        rows = [dict(zip(sheet[0], row)) for row in sheet[1:]]
        received = next(row for row in rows if row["Metric"] == "Specimens received")
        self.assertEqual((str(received["Value"]), received["Scope"]), ("6", overview["scope"]))
        captions = " ".join(caption for _, _, caption, _ in overview_charts(overview))
        self.assertIn(f"Shown for the selection: {sentence}.", captions)
        self.assertNotIn("are in the totals but not in this chart", captions)  # not true under a date filter
        self.assertIsNone(overview["linkage"]["analyzed_not_registered"])

    def test_the_outcome_chart_keeps_its_date_field_under_a_filter(self):
        text = edited(COHORT, {specimen: {"Received_Date": ""} for specimen in ["KX-0103", "KX-0104", "KX-0107"]})
        whole = overview_for(text)
        self.assertEqual(whole["outcomes"]["date_field"], "received")
        filtered, selection = select_scope(register(text), date_from="2027-02-09", date_to="2027-02-11")
        view = build_overview(NO_RUN, filtered, selection=selection)  # none of these three has a receipt date
        self.assertEqual(view["outcomes"]["date_field"], "received")
        self.assertFalse(view["outcomes"]["available"])

    def test_without_a_selection_the_whole_register_scope_is_stated(self):
        overview = overview_for(COHORT)
        self.assertFalse(overview["selection"]["active"])
        self.assertEqual(overview["selection"]["label"], "Whole register (no filter)")
        self.assertIn(("Selection", "Whole register (no filter)"), provenance_lines(overview))


class ProvenanceTest(unittest.TestCase):
    def test_one_block_carries_study_revision_sources_times_and_context(self):
        record = {"study": "Harbor respiratory study " + "with a very long descriptive name " * 5, "revision": 4,
                  "sources": [{"source": "LIMS-NORTH", "snapshot": "2027-03-01"},
                              {"source": "LIMS-SOUTH", "snapshot": "2027-02-22"}],
                  "last_import": "2027-03-01 14:05 UTC (batch week-09)", "analysis_revision": 3,
                  "freshness": "Overview includes revision 4; detailed analysis last completed for revision 3.",
                  "code_version": "abc1234", "report_time": "2027-03-02 08:15 UTC"}
        overview = build_overview(NO_RUN, register(COHORT), "Retained study data", synthetic=True, provenance=record,
                                  analysis_time="2027-02-25 10:00 UTC", context={"pathogen": "Synthetic test virus"})
        lines = dict(provenance_lines(overview))
        self.assertEqual(lines["Data revision"], "4")
        self.assertEqual(lines["Source snapshots"], "LIMS-NORTH: 2027-03-01; LIMS-SOUTH: 2027-02-22")
        self.assertEqual(lines["Analysis run"], "2027-02-25 10:00 UTC (covers revision 3)")
        self.assertEqual(lines["Report made"], "2027-03-02 08:15 UTC")
        # FIX_PLAN_2 E7: a saved study flagged as simulated is named once, never as an "example".
        self.assertEqual(lines["Data source"], "Simulated study records (not real surveillance data)")
        self.assertIn("pathogen: Synthetic test virus", lines["Declared context"])
        self.assertIn("genome scope: not specified", lines["Declared context"])
        self.assertTrue(overview["synthetic"])  # stated explicitly, not read from the label
        self.assertTrue(overview["summary"].startswith("Simulated study records (not real surveillance data)."))
        self.assertNotIn("example", overview["summary"].lower())
        self.assertEqual(overview["summary"].count("not real surveillance data"), 1)
        table = overview_table(overview)
        block = dict(zip(table.loc[table["Record_Type"].eq("provenance"), "Metric"],
                         table.loc[table["Record_Type"].eq("provenance"), "Value"]))
        self.assertEqual(block, lines)  # the CSV prints the same block
        text, pdf = written_by(lambda: overview_pdf(overview, title=record["study"] + ": revision 4 overview"))
        self.assertTrue(pdf.startswith(b"%PDF"))
        for label, value in lines.items():
            self.assertIn(f"{label}: {value}", text)
        self.assertIn(record["study"] + ": revision 4 overview", text)  # the long title is printed in full
        self.assertTrue(overview_figure(overview).startswith(b"\x89PNG"))
        self.assertEqual(export_summary(overview)["provenance"]["revision"], 4)

    def test_a_one_off_overview_has_the_same_block_with_its_own_facts(self):
        overview = overview_for(COHORT)
        lines = dict(provenance_lines(overview))
        self.assertNotIn("Study", lines)
        self.assertEqual((lines["Data source"], lines["Register snapshot"], lines["Declared context"]),
                         ("Uploaded snapshot", "2027-03-01", "not specified"))
        self.assertRegex(lines["Report made"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC$")
        self.assertFalse(overview["synthetic"])
        # The bundled example keeps its wording (FIX_PLAN_2 E7).
        example = build_overview(NO_RUN, register(COHORT), surveillance_overview.SYNTHETIC)
        self.assertTrue(example["summary"].startswith("Synthetic example (simulated data)."))
        # FIX_PLAN_3 H10: one parenthesis in the provenance line (page and exports alike).
        self.assertEqual(dict(provenance_lines(example))["Data source"],
                         "Synthetic example (simulated records, not real surveillance data)")
        with app.test_request_context("/"):
            block = flat(render_template_string(
                "{% from '_surveillance_overview.html' import provenance_block %}{{ provenance_block(sv) }}",
                sv=example, study=None))
        self.assertIn("Data source Synthetic example (simulated records, not real surveillance data) Scope", block)


class ChartRulesTest(unittest.TestCase):
    def test_many_categories_are_grouped_for_display_only(self):
        text = many_genotypes(12, unassigned=1)
        overview = overview_for(text)
        genotype = overview["genotype"]
        self.assertEqual(len(genotype["rows"]), 13)  # every category, with Unassigned last
        shown = genotype["chart_rows"]
        self.assertEqual([row["genotype"] for row in shown],
                         [f"Type {n:02d}" for n in range(1, 9)] + ["Other (4 categories)", UNASSIGNED])
        self.assertEqual(sum(row["count"] for row in shown), genotype["denominator"])
        self.assertEqual(shown[-2]["count"], 4 + 3 + 2 + 1)
        self.assertEqual(shown[-1]["count"], 1)  # Unassigned ranks below eighth and is never inside "Other"
        self.assertNotIn(UNASSIGNED, shown[-2]["grouped"])
        self.assertIn("4 other categories (10 genomes) are drawn together", genotype["grouping"])
        table = overview_table(overview)
        listed = set(table.loc[table["Record_Type"].eq("genotype_composition"), "Metric"])
        self.assertEqual(listed, {f"Type {n:02d}" for n in range(1, 13)} | {UNASSIGNED, "Typing coverage"})
        weekly = set(table.loc[table["Record_Type"].eq("genotype_by_collection_week"), "Metric"])
        self.assertEqual(weekly, {f"Type {n:02d}" for n in range(1, 13)} | {UNASSIGNED})
        chart = overview["genotype_time"]["chart"]
        self.assertEqual(chart["categories"], [row["genotype"] for row in shown])
        for item in chart["bins"]:
            self.assertEqual(sum(item["counts"].values()), item["n"])
        self.assertEqual(len(set(chart["colors"].values())), CHART_CATEGORIES + 2)  # no color is used twice

    def test_colors_and_named_categories_do_not_change_under_a_filter(self):
        # Whole register: G01 (4 genomes) and G02-G08 (3 each) at North Ward; G09 and G10 (2 each) at South Ward,
        # where G01 has one genome. At South Ward alone G09 and G10 are the most frequent types.
        rows, number = [], 0
        for index in range(1, 11):
            site = "North Ward" if index <= 8 else "South Ward"
            for _ in range(3 if index <= 8 else 2):
                number += 1
                rows.append({"Specimen_ID": f"CF-{number:03d}", "Sample_Kind": "individual",
                             "Representative_Sequence_ID": f"CFSEQ-{number:03d}", "Collection_Date": "2027-03-08",
                             "Received_Date": "2027-03-09", "Location_Name": site, "Sequenced": "yes",
                             "Genome_QC_Status": "pass", "Genotype": f"G{index:02d}",
                             "Typing_Scheme": "TESTLAB-SCHEME", "Typing_Version": "r2"})
        rows.append({**rows[0], "Specimen_ID": "CF-900", "Representative_Sequence_ID": "CFSEQ-900",
                     "Location_Name": "South Ward"})
        whole = register(with_rows(to_csv(table_of(COHORT).iloc[0:0]), rows))
        unfiltered = build_overview(NO_RUN, whole)
        self.assertEqual([row["genotype"] for row in unfiltered["genotype"]["chart_rows"]],
                         [f"G{n:02d}" for n in range(1, 9)] + ["Other (2 categories)", UNASSIGNED])
        filtered, selection = select_scope(whole, sites=["South Ward"])
        view = build_overview(NO_RUN, filtered, selection=selection)
        self.assertEqual([row["genotype"] for row in view["genotype"]["rows"]], ["G09", "G10", "G01", UNASSIGNED])
        # G09 and G10 lead this selection but stay in "Other": a series keeps its identity under a filter.
        self.assertEqual([(row["genotype"], row["count"]) for row in view["genotype"]["chart_rows"]],
                         [("G01", 1), ("Other (2 categories)", 4), (UNASSIGNED, 0)])
        before = {row["genotype"]: row["color"] for row in unfiltered["genotype"]["rows"]}
        for row in view["genotype"]["rows"]:
            self.assertEqual(row["color"], before[row["genotype"]], row["genotype"])
        self.assertEqual(view["genotype_time"]["chart"]["colors"]["G01"], before["G01"])
        self.assertEqual(sum(row["count"] for row in view["genotype"]["chart_rows"]), view["genotype"]["denominator"])

    def test_long_labels_and_many_categories_render_without_cutting(self):
        long_label = "Genotype with a very long descriptive laboratory name that keeps going " * 2
        text = many_genotypes(14, unassigned=2, label=long_label.strip())
        text = edited(text, {"MG-0001": {"Location_Name": "Regional reference laboratory satellite collection point "
                                                           "number forty-two (temporary site)"}})
        overview = overview_for(text)
        self.assertEqual(len(overview["genotype"]["rows"]), 15)
        figure = overview_figure(overview)
        self.assertTrue(figure.startswith(b"\x89PNG"))
        for name, title, caption, draw in overview_charts(overview):
            self.assertTrue(draw().startswith(b"\x89PNG"), name)
        table = overview_table(overview)
        self.assertIn(f"{long_label.strip()} 01", set(table["Metric"]))  # the whole label, not a shortened one
        with app.test_request_context("/"):
            html = render_template_string(
                "{% from '_surveillance_overview.html' import surveillance_overview with context %}"
                "{{ surveillance_overview(sv, None, {}) }}", sv=overview, study=None, dashboard=None)
        self.assertIn(f"{long_label.strip()} 01", html)
        self.assertIn("Other (6 categories)", html)
        self.assertIn("All 14 categories and Unassigned", html)  # FIX_PLAN_2 E6: the list also shows Unassigned

    def test_no_text_is_drawn_outside_the_figure(self):
        """Long study names, card notes, genotype labels, legends and tick labels stay inside the image."""

        def outside(figure):
            canvas = FigureCanvasAgg(figure)
            canvas.draw()
            renderer, (width, height) = canvas.get_renderer(), canvas.get_width_height()
            texts = list(figure.texts) + [text for legend in figure.legends for text in legend.get_texts()]
            for axis in figure.axes:
                if not axis.axison:
                    texts += list(axis.texts)
                    continue
                (left, right), (low, high) = sorted(axis.get_xlim()), sorted(axis.get_ylim())
                texts += [axis.title, axis.xaxis.label, axis.yaxis.label] + list(axis.texts)
                # A tick beyond the axis limits is not drawn, so only the ticks in view are checked.
                texts += [label for tick, label in zip(axis.get_xticks(), axis.get_xticklabels())
                          if left <= tick <= right]
                texts += [label for tick, label in zip(axis.get_yticks(), axis.get_yticklabels())
                          if low <= tick <= high]
            found = []
            for item in texts:
                if item.get_text().strip() and item.get_visible():
                    box = item.get_window_extent(renderer)
                    if box.x0 < -1 or box.y0 < -1 or box.x1 > width + 1 or box.y1 > height + 1:
                        found.append(item.get_text()[:50])
            return found

        clipped = []

        def checked(figure, dpi):
            clipped.extend(outside(figure))
            figure.clear()
            return b"\x89PNG"

        long_label = "Genotype with a very long descriptive laboratory name that keeps going " * 2
        unbroken = "Provisional_working_designation_without_any_space_" * 2
        record = {"study": "Harbor respiratory study " + "with a very long descriptive name " * 5, "revision": 4,
                  "freshness": "Overview includes revision 4; detailed analysis last completed for revision 3. " * 3}
        context = {"genome_scope": "partial_region", "receipt_by_contract": True,
                   "region": "capsid gene hypervariable region 2 (positions 2800-3400)"}
        days = pd.date_range("2025-03-03", "2027-02-22", freq="6D").strftime("%Y-%m-%d").tolist()
        long_span = [{"Specimen_ID": f"LS-{number:03d}", "Sample_Kind": "individual",
                      "Representative_Sequence_ID": f"LSSEQ-{number:03d}", "Collection_Date": day, "Received_Date": day,
                      "Sequenced": "yes", "Genome_QC_Status": "pass", "Genotype": f"Type {number % 11:02d}",
                      "Typing_Scheme": "TESTLAB-SCHEME", "Typing_Version": "r2"}
                     for number, day in enumerate(days, start=1)]
        weekly = [dict(row, Collection_Date=day, Received_Date=day) for row, day in
                  zip(long_span, pd.date_range("2026-10-01", "2027-02-22", freq="3D").strftime("%Y-%m-%d"))]
        empty = to_csv(table_of(COHORT).iloc[0:0])
        overviews = [overview_for(COHORT),
                     overview_for(many_genotypes(14, unassigned=2, label=long_label.strip())),
                     overview_for(many_genotypes(10, unassigned=1, label=unbroken)),
                     overview_for(many_genotypes(30)),
                     overview_for(edited(COHORT, {"KX-0104": {"Typing_Version": "r3"}})),  # no headline composition
                     overview_for(edited(COHORT, {"KX-0106": {"Genome_QC_Status": "unknown"}}), provenance=record,
                                  context=context, synthetic=True),
                     overview_for(with_rows(empty, long_span)), overview_for(with_rows(empty, weekly)),
                     SAVED["one_off_overview"]]
        with patch.object(surveillance_overview, "figure_png", checked):
            for overview in overviews:
                overview_figure(overview)
                for _, _, _, draw in overview_charts(overview):
                    draw()
        self.assertEqual(clipped, [])

    def test_overview_figures_are_drawn_at_twice_the_display_size(self):
        overview = overview_for(COHORT)
        self.assertEqual(OVERVIEW_DPI, 240)

        def pixels(png):  # width and height from the PNG header
            return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")

        large = {name: pixels(draw()) for name, _, _, draw in overview_charts(overview)}
        small = {name: pixels(draw()) for name, _, _, draw in overview_charts(overview, dpi=120)}
        # A 5.2 x 3.84 inch chart: 624 x 461 pixels at the display size, 1248 x 921 as stored.
        self.assertEqual(large, {"overview_genotype_time": (1248, 921), "overview_outcomes": (1248, 921)})
        self.assertEqual(small, {"overview_genotype_time": (624, 460), "overview_outcomes": (624, 460)})
        width, height = pixels(overview_figure(overview))
        self.assertEqual(width, 2640)  # 11 inches wide; the height follows the content
        self.assertGreater(height, 1400)

    def test_a_long_span_is_drawn_by_month_from_the_dates(self):
        rows = []
        days = pd.date_range("2026-06-01", "2027-02-22", freq="14D").strftime("%Y-%m-%d").tolist()
        days += ["2026-11-30", "2026-12-01"]  # one week (starting Monday 30 November) that crosses a month boundary
        for number, day in enumerate(days, start=1):
            rows.append({"Specimen_ID": f"LS-{number:03d}", "Sample_Kind": "individual",
                         "Representative_Sequence_ID": f"LSSEQ-{number:03d}", "Collection_Date": day,
                         "Received_Date": day, "Sequenced": "yes", "Genome_QC_Status": "pass",
                         "Genome_QC_Rule": "TESTLAB-QC-r3", "Genotype": "Group Kappa" if number % 3 else "Cluster 72",
                         "Typing_Scheme": "TESTLAB-SCHEME", "Typing_Version": "r2"})
        overview = overview_for(with_rows(to_csv(table_of(COHORT).iloc[0:0]), rows))
        timeline, outcomes = overview["genotype_time"], overview["outcomes"]
        self.assertEqual((timeline["bin"], outcomes["bin"]), ("month", "month"))
        months = {month["month"]: month["n"] for month in timeline["months"]}
        week = next(week for week in timeline["weeks"] if week["week"] == "2026-11-30")
        self.assertEqual(week["n"], 3)  # 30 November, 30 November (fortnightly series), 1 December
        in_november = sum(1 for day in days if day.startswith("2026-11"))
        in_december = sum(1 for day in days if day.startswith("2026-12"))
        self.assertEqual((months["2026-11"], months["2026-12"]), (in_november, in_december))
        self.assertEqual(sum(months.values()), len(days))
        self.assertEqual([item["start"] for item in timeline["chart"]["bins"]],
                         [str(period) for period in pd.period_range("2026-06", "2027-02", freq="M")])
        table = overview_table(overview)
        monthly = table[table["Record_Type"].eq("genotype_by_collection_month")]
        december = monthly[monthly["Period_Start"].eq("2026-12-01")]
        self.assertEqual(int(december["Value"].astype(int).sum()), in_december)
        self.assertTrue(len(table[table["Record_Type"].eq("genotype_by_collection_week")]))  # weekly rows stay
        self.assertTrue(len(table[table["Record_Type"].eq("outcomes_by_received_month")]))
        titles = {name: (title, caption) for name, title, caption, _ in overview_charts(overview)}
        self.assertEqual(titles["overview_genotype_time"][0], "Genotype composition by month of collection")
        self.assertEqual(titles["overview_outcomes"][0], "Sequencing outcomes by month received")
        self.assertIn("a cohort view, not the month sequencing happened", titles["overview_outcomes"][1])
        for _, _, _, draw in overview_charts(overview):
            self.assertTrue(draw().startswith(b"\x89PNG"))
        short = overview_for(COHORT)
        self.assertEqual(short["genotype_time"]["bin"], "week")
        self.assertNotIn("months", short["genotype_time"])


def rendered(overview, study=None, download_id=None):
    """The overview block as the page macro draws it (no charts), as plain text."""

    with app.test_request_context("/"):
        return flat(render_template_string(
            "{% from '_surveillance_overview.html' import surveillance_overview with context %}"
            "{{ surveillance_overview(sv, download_id, {}) }}", sv=overview, study=study, dashboard=None,
            download_id=download_id))


class PageBlockTest(unittest.TestCase):
    """The new fields are visible in the overview block of the page."""

    def test_a_filtered_view_shows_its_selection_and_the_whole_scope(self):
        filtered, selection = select_scope(register(COHORT), date_from="2027-02-01", date_to="2027-02-14",
                                           sites=["Harbor Clinic North"])
        text = rendered(build_overview(NO_RUN, filtered, selection=selection))
        self.assertIn("Filtered view: specimens collected 2027-02-01 to 2027-02-14; site Harbor Clinic North.", text)
        self.assertIn("3 of 11 specimen(s) of the whole register are in this selection (left out: 5 at another site; "
                      "3 collected outside the dates).", text)
        self.assertIn("the detailed sections are not filtered", text)
        self.assertIn("Specimens received 3", text)
        whole = rendered(overview_for(COHORT))
        self.assertNotIn("Filtered view", whole)
        self.assertIn("Whole register (no filter)", whole)

    def test_each_typing_context_and_typing_outside_the_composition_are_shown(self):
        text = edited(CONTRACT_A, {"DEMO-SP002": {"Typing_Version": "DEMO-v2"},
                                   "DEMO-SP005": {"Genotype": "Genotype C", "Typing_Scheme": "PARTIAL-REGION-TYPING"}})
        block = rendered(overview_for(text))
        self.assertIn("Genotype composition: not available", block)
        self.assertIn("they are not combined", block)
        self.assertIn("Each typing scheme and version on its own denominator (never combined):", block)
        self.assertIn("DEMO-TYPING (DEMO-v1), 3 genome(s): Genotype A 2 / 3 (66.7%); Unassigned 1 / 3 (33.3%). "
                      "Typing coverage 66.7% (2 assigned · 1 unassigned; among genomes declaring this scheme).", block)
        self.assertIn("DEMO-TYPING (DEMO-v2), 1 genome(s): Genotype B 1 / 1 (100.0%); Unassigned 0 / 1 (0.0%). "
                      "Typing coverage 100.0% (1 assigned · 0 unassigned; among genomes declaring this scheme).", block)
        self.assertIn("Typed under any scheme: 3 of all 4 accepted genomes; 0 state no scheme.", block)
        self.assertIn("1 typed individual specimen has no accepted representative genome.", block)
        chosen = rendered(overview_for(text, typing="DEMO-TYPING|DEMO-v1"))
        self.assertIn("Genotypes among 3 usable genome(s)", chosen)

    def test_page_2_an_empty_overview_says_it_once_and_offers_nothing_to_export(self):
        # FIX_PLAN_2 E3: one state sentence plus the next input; exports only when there is something to export.
        filtered, selection = select_scope(register(COHORT), date_from="2030-01-01", date_to="2030-12-31")
        empty = rendered(build_overview(NO_RUN, filtered, selection=selection), download_id="abc")
        self.assertEqual(empty.count("No specimens match this selection"), 1)
        self.assertNotIn("No specimens in this scope", empty)
        for action in ("Overview (CSV)", "Overview figure (PNG)", "Copy summary"):
            self.assertNotIn(action, empty)
        pooled = rendered(overview_for(POOLED_REGISTER), download_id="abc")
        self.assertEqual(pooled.lower().count("never give individual genotypes"), 1)
        self.assertEqual(pooled.count("Pooled specimens in the register: 3 (2 sequenced)"), 1)
        self.assertNotIn("3 registered, 2 sequenced", pooled)  # the counts are stated once
        self.assertNotIn("The register has no individual specimens", pooled)
        self.assertIn("Overview (CSV)", pooled)  # three registered specimens: there is something to export
        nothing = rendered(build_overview(NO_RUN), download_id="abc")
        self.assertIn("This run analyzed no records", nothing)
        self.assertNotIn("Copy summary", nothing)
        counted = {"individual": None, "pooled": None, "compared_sequence_ids": ["G001", "G002"]}
        self.assertIn("Copy summary", rendered(build_overview(counted), download_id="abc"))
        self.assertIn("Overview (CSV)", rendered(overview_for(COHORT), download_id="abc"))

    def test_a_study_page_does_not_promise_temporary_links(self):
        overview = build_overview(NO_RUN, register(COHORT), linked=False)
        study = rendered(overview, study={"id": 1, "name": "Any study"})
        self.assertNotIn("10 minutes", study)
        self.assertIn("changes only when a batch is committed to the study", study)
        self.assertIn("No detailed analysis has run for these data yet", study)
        self.assertIn("10 minutes", rendered(overview_for(COHORT)))  # the one-off page keeps its notice


class ReportFilesTest(unittest.TestCase):
    def test_the_full_pdf_states_which_figures_it_leaves_out(self):
        picture = io.BytesIO()
        from PIL import Image
        Image.new("RGB", (60, 40), "white").save(picture, "PNG")
        names = report_exports.REPORT_FIGURES[:MAX_REPORT_FIGURES] + ["extra_one", "extra_two"]
        figures = {name: {"png": picture.getvalue(), "title": f"Figure {name}", "caption": ""} for name in names}
        summary = {"findings": [], "notes": {}, "labels": {}, "analyses": []}
        text, pdf = written_by(build_pdf_report, {}, figures, summary)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertIn(f"Figures: the first {MAX_REPORT_FIGURES} of {len(names)} main figures follow. Not printed here "
                      "(available as PNG downloads): Figure extra_one; Figure extra_two.", text)
        few, _ = written_by(build_pdf_report, {}, dict(list(figures.items())[:3]), summary)
        self.assertNotIn("Not printed here", few)

    def test_the_compact_overview_is_built_from_the_stored_summary_alone(self):
        overview = overview_for(COHORT)
        stored = {"analysis_summary.json": json.dumps({"surveillance": export_summary(overview)}).encode("utf-8")}
        content, notes = build_from_stored(OVERVIEW_PDF_NAME, stored.get)
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertEqual(notes, [])
        empty = {"analysis_summary.json": json.dumps({"surveillance": None}).encode("utf-8")}
        with self.assertRaises(ValueError):
            build_from_stored(OVERVIEW_PDF_NAME, empty.get)


class SavedShapesTest(unittest.TestCase):
    """Objects written by commit 108a410 (before this work) still render in the macro and the exports."""

    def test_the_macro_renders_saved_overviews_with_their_numbers(self):
        for key in ("one_off_overview", "report_overview", "summary_section"):
            saved = SAVED[key]
            self.assertNotIn("schema", saved)
            with app.test_request_context("/"):
                html = render_template_string(
                    "{% from '_surveillance_overview.html' import surveillance_overview with context %}"
                    "{{ surveillance_overview(sv, None, {}) }}", sv=saved, study=None, dashboard=None)
            text = flat(html)
            for expected in ["Specimens received 8", "Specimens sequenced 6", "Usable representative genomes 4",
                             "Genome recovery 66.7%", "Genotype A 2 / 4 (50.0%)", "Unassigned 1 / 4 (25.0%)",
                             "Typing coverage 75.0%"]:
                self.assertIn(expected, text, key)
            self.assertIn(saved["summary"], text)
            self.assertNotIn("Filtered view", text)

    def test_the_exports_accept_saved_overviews(self):
        for key in ("one_off_overview", "report_overview"):
            saved = SAVED[key]
            table = overview_table(saved)
            self.assertEqual(summary_values(table.astype(str)),
                             {"Specimens received": "8", "Specimens sequenced": "6",
                              "Usable representative genomes": "4", "Genome recovery": "66.7%"})
            self.assertEqual(composition(table.astype(str)),
                             {"Genotype A": ("2", "4"), "Genotype B": ("1", "4"), "Unassigned": ("1", "4")})
            self.assertEqual(len(table[table["Record_Type"].eq("genotype_by_collection_week")]), 6)
            self.assertTrue(overview_figure(saved).startswith(b"\x89PNG"))
            self.assertEqual(len(overview_charts(saved)), 2)
            for _, _, _, draw in overview_charts(saved):
                self.assertTrue(draw().startswith(b"\x89PNG"))
            kept = export_summary(saved)
            self.assertEqual(kept["summary"], saved["summary"])
            self.assertEqual([card["display"] for card in kept["metrics"]], ["8", "6", "4", "66.7%"])
        text, pdf = written_by(lambda: overview_pdf(SAVED["summary_section"]))
        self.assertTrue(pdf.startswith(b"%PDF"))
        for expected in [SAVED["summary_section"]["summary"], "Genome recovery: 66.7%", "Genotype A: 2 / 4 (50.0%)",
                         "Data source: Uploaded snapshot"]:
            self.assertIn(expected, text)
        study_text, _ = written_by(lambda: overview_pdf(SAVED["report_overview"]))
        self.assertIn("Data revision: 1", study_text)
        self.assertIn("Study “Saved shapes study”: cumulative data through revision 1", study_text)


class CohortRouteTest(RouteCase):
    """The second cohort through the ordinary routes, with a reference, without one, renamed, and pooled."""

    @classmethod
    def setUpClass(cls):
        cls.start_patches()
        cls.review_page = cls.review(cohort_files())
        cls.page = cls.run_analysis(cls.review_page)
        cls.table = cls.overview_csv(cls.page)
        cls.summary = json.loads(cls.download(cls.page, "analysis_summary.json").data)

    def test_page_csv_json_workbook_and_pdf_state_the_same_values(self):
        block = overview_block(self.page)
        for text in ["Specimens received 11", "Specimens sequenced 7", "Usable representative genomes 5",
                     "Genome recovery 71.4%", "5 / 7 sequenced specimens", "Group Kappa 3 / 5 (60.0%)",
                     "Cluster 72 1 / 5 (20.0%)", "Unassigned 1 / 5 (20.0%)", "Typing coverage 80.0%",
                     "5 linked to sequences analyzed in this run", "Uploaded snapshot", "Whole register (no filter)",
                     "QC outcomes: laboratory-reported (imported with the register); QC rule: TESTLAB-QC-r3."]:
            self.assertIn(text, block)
        self.assertNotIn("Simulated records", block)
        self.assertNotIn('class="synthetic-note', self.page)  # an upload is never labeled as an example
        self.assertEqual(summary_values(self.table),
                         {"Specimens received": "11", "Specimens sequenced": "7",
                          "Usable representative genomes": "5", "Genome recovery": "71.4%"})
        self.assertEqual(composition(self.table),
                         {"Group Kappa": ("3", "5"), "Cluster 72": ("1", "5"), "Unassigned": ("1", "5")})
        recovery = self.table[self.table["Metric"].eq("Genome recovery")].iloc[0]
        self.assertEqual((recovery["Numerator"], recovery["Denominator"]), ("5", "7"))
        self.assertEqual(set(self.table["Data_Source"]), {"Uploaded snapshot"})
        stored = self.summary["surveillance"]
        self.assertEqual(stored["schema"], 2)
        self.assertEqual([card["display"] for card in stored["metrics"]], ["11", "7", "5", "71.4%"])
        self.assertEqual(stored["statuses"]["not_sequenced"], 4)
        self.assertEqual(stored["linkage"]["linked"], 5)
        self.assertEqual({week["week"]: week["n"] for week in stored["genotype_time"]["weeks"]},
                         {"2027-02-01": 2, "2027-02-08": 2, "2027-02-15": 1})
        page_summary = re.search(r'id="sv-summary-text">([^<]+)<', self.page).group(1)
        self.assertEqual(stored["summary"], flat(page_summary))
        book = openpyxl.load_workbook(io.BytesIO(self.download(self.page, "analysis_results.xlsx").data), read_only=True)
        sheet = [["" if cell is None else str(cell) for cell in row]
                 for row in book["Surveillance overview"].iter_rows(values_only=True)]
        self.assertEqual(sheet[0], list(self.table.columns))
        cells = pd.DataFrame(sheet[1:], columns=sheet[0])

        def same(value):  # a workbook stores 5 as a number: compare numbers as numbers, text as text
            try:
                return f"{float(value):g}"
            except ValueError:
                return value

        for column in ["Record_Type", "Metric", "Value", "Numerator", "Denominator", "Scope", "Data_Source"]:
            self.assertEqual([same(value) for value in cells[column]], [same(value) for value in self.table[column]],
                             column)
        text, _ = written_by(report_exports.build_pdf_report, {}, {}, self.summary)
        for expected in [stored["summary"], "Genome recovery: 71.4%", "Group Kappa: 3 / 5 (60.0%)",
                         "Data source: Uploaded snapshot", "Scope: " + stored["scope"]]:
            self.assertIn(expected, text)

    def test_the_stakeholder_overview_pdf_is_offered_and_built_from_the_same_object(self):
        self.assertIn("surveillance_overview.pdf", self.page)
        self.assertIn(">Overview (PDF)</a>", self.page)
        response = self.download(self.page, "surveillance_overview.pdf")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data.startswith(b"%PDF"))
        self.assertEqual(response.mimetype, "application/pdf")
        text, _ = written_by(lambda: overview_pdf(self.summary["surveillance"]))
        for expected in [self.summary["surveillance"]["summary"], "Specimens received: 11", "Genome recovery: 71.4%",
                         "Group Kappa: 3 / 5 (60.0%)", "Typing coverage: 80.0%", "Compact stakeholder overview"]:
            self.assertIn(expected, text)
        self.assertTrue(self.download(self.page, "analysis_report.pdf").data.startswith(b"%PDF"))  # still separate

    def test_overview_figures_appear_once_and_stay_downloadable(self):
        page = re.sub(r'src="data:[^"]*"', "", self.page)
        for title in ["Sequencing outcomes by week received", "Genotype composition by week of collection"]:
            self.assertEqual(len(re.findall(rf'alt="{title}', page)), 1, title)  # drawn once, in the overview
            self.assertEqual(page.count(f"<strong>{title}</strong>"), 1, title)
        additional = "".join(re.findall(r"<summary>Additional figures.*?</details>", page, re.S))
        self.assertNotIn("Sequencing outcomes by week", additional)
        self.assertNotIn("Surveillance overview", additional)
        for name in ["surveillance_overview.png", "overview_outcomes.png", "overview_genotype_time.png"]:
            links = re.findall(rf'href="/results/[A-Za-z0-9_-]+/{name}" title="{name}"', page)
            self.assertEqual(len(links), 1, name)
            self.assertTrue(self.download(self.page, name).data.startswith(b"\x89PNG"), name)
        roles = figure_roles({"figures": {"overview_outcomes": {}, "surveillance_overview": {}, "quality": {}}},
                             {"coverage": True, "pooled": False}, {})
        self.assertEqual(roles["overview_outcomes"], ("downloads", "overview"))
        self.assertEqual(roles["quality"], ("quality", "primary"))
        self.assertEqual(OVERVIEW_ROLE_FIGURES, set(OVERVIEW_FIGURES))  # the two lists name the same figures

    def test_without_a_reference_the_representative_sequences_are_still_linked(self):
        page = self.run_analysis(self.review(cohort_files(reference=False)))
        block = overview_block(page)
        self.assertIn("5 linked to sequences analyzed in this run", block)
        self.assertIn("Genome recovery 71.4%", block)
        self.assertNotIn("not among the sequences analyzed", block)
        table = self.overview_csv(page)
        self.assertEqual(summary_values(table), summary_values(self.table))
        self.assertEqual(composition(table), composition(self.table))
        stored = json.loads(self.download(page, "analysis_summary.json").data)["surveillance"]
        self.assertEqual((stored["linkage"]["linked"], stored["linkage"]["analyzed"]), (5, 5))
        self.assertTrue(self.download(page, "surveillance_overview.pdf").data.startswith(b"%PDF"))

    def test_renamed_files_ids_sites_and_labels_with_shuffled_rows_give_equal_results(self):
        table = table_of(COHORT)
        table["Specimen_ID"] = "Z9/" + table["Specimen_ID"]
        table["Representative_Sequence_ID"] = table["Representative_Sequence_ID"].str.replace("ISO-", "GNM_")
        table["Location_Name"] = table["Location_Name"].replace({"Harbor Clinic North": "Unit 4 (east wing)",
                                                                 "Riverside Annex": "Ward B"})
        table["Genotype"] = table["Genotype"].replace({"Group Kappa": "clade-K", "Cluster 72": "X/11"})
        files = [upload(to_csv(table.iloc[[7, 2, 10, 0, 5, 3, 9, 1, 8, 4, 6]]), "week09_all_sites.csv"),
                 upload(GENOMES.replace("ISO-", "GNM_"), "consensus_set.fa"),
                 upload(SHEET.replace("ISO-", "GNM_"), "consensus_set_metadata.csv"),
                 upload(REFERENCE_FASTA, "backbone.fasta")]
        page = self.run_analysis(self.review(files))
        block = overview_block(page)
        for text in ["clade-K 3 / 5 (60.0%)", "X/11 1 / 5 (20.0%)", "5 linked to sequences analyzed in this run"]:
            self.assertIn(text, block)
        renamed = self.overview_csv(page)
        self.assertEqual(summary_values(renamed), summary_values(self.table))
        back = {"clade-K": "Group Kappa", "X/11": "Cluster 72", "Unassigned": "Unassigned"}
        self.assertEqual({back[name]: value for name, value in composition(renamed).items()}, composition(self.table))
        weekly = renamed[renamed["Record_Type"].eq("genotype_by_collection_week")]
        original = self.table[self.table["Record_Type"].eq("genotype_by_collection_week")]
        self.assertEqual(sorted(zip(weekly["Period_Start"], weekly["Metric"].map(back), weekly["Value"])),
                         sorted(zip(original["Period_Start"], original["Metric"], original["Value"])))

    def test_pooled_specimens_and_libraries_stay_distinct(self):
        text = with_rows(COHORT, [dict(zip(table_of(POOLED_REGISTER).columns, row))
                                  for row in table_of(POOLED_REGISTER).itertuples(index=False)])
        page = self.run_analysis(self.review(pooled_files(text, "all_specimens_feb.csv")))
        block = overview_block(page)
        # DESIGN simplify T2: the counts line, and the link note in its closed disclosure right after it.
        self.assertIn("Pooled specimens are counted separately: 3 registered, 2 sequenced, 2 linked to the pooled "
                      "analysis. Pooled data never give individual genotypes. How pooled rows are linked to the "
                      "pooled analysis Linked by Specimen_ID in the pooled variant files.", block)
        self.assertIn("Specimens received 11", block)  # pooled rows never enter the individual cards
        self.assertIn("0 linked to sequences analyzed in this run", block)  # no individual sequences in this run
        table = self.overview_csv(page)
        pooled = table[table["Sample_Kind"].eq("pooled") & table["Record_Type"].eq("summary")]
        self.assertEqual(dict(zip(pooled["Metric"], pooled["Value"])),
                         {"Pooled specimens registered": "3", "Pooled specimens sequenced": "2",
                          "Pooled specimens linked to the pooled analysis": "2"})
        analyzed = table[table["Record_Type"].eq("analyzed_in_this_run")]
        self.assertEqual(dict(zip(analyzed["Metric"], analyzed["Value"])),
                         {"Pooled libraries with variant data": "3", "Pooled specimens in the variant files": "2"})
        only_pooled = self.run_analysis(self.review(pooled_files(POOLED_REGISTER, "pooled_specimens_feb.csv")))
        block = overview_block(only_pooled)
        self.assertNotIn("Specimens received", block)
        self.assertNotIn("Genotypes among", block)
        self.assertIn("This scope holds pooled specimens only", block)
        rows = self.overview_csv(only_pooled)
        self.assertEqual(list(rows.loc[rows["Record_Type"].eq("genotype_composition"), "Value"]), ["Not available"])

    def test_the_contract_batches_and_an_added_specimen_through_the_route(self):
        """The first cohort (Batch A, then A with Batch B applied) and a grown second cohort, uploaded as files."""

        added = with_rows(COHORT, [{"Specimen_ID": "KX-0112", "Sample_Kind": "individual",
                                    "Representative_Sequence_ID": "ISO-KX0112", "Collection_Date": "2027-02-25",
                                    "Received_Date": "2027-02-26", "Location_Name": "Riverside Annex",
                                    "Sequenced": "yes", "Genome_QC_Status": "pass", "Genome_QC_Rule": "TESTLAB-QC-r3",
                                    "Genotype": "Cluster 72", "Typing_Scheme": "TESTLAB-SCHEME",
                                    "Typing_Version": "r2", "Snapshot_Date": "2027-03-01"}])
        expected = [(CONTRACT_A, "specimen_log_week48.csv", ["8", "6", "4", "66.7%"],
                     {"Genotype A": ("2", "4"), "Genotype B": ("1", "4"), "Unassigned": ("1", "4")}),
                    (merged(CONTRACT_A, CONTRACT_B), "specimen_log_week49.csv", ["10", "8", "6", "75.0%"],
                     {"Genotype A": ("3", "6"), "Genotype B": ("2", "6"), "Unassigned": ("1", "6")}),
                    (added, "lab_accessions_mar.csv", ["12", "8", "6", "75.0%"],
                     {"Group Kappa": ("3", "6"), "Cluster 72": ("2", "6"), "Unassigned": ("1", "6")})]
        for text, name, values, shares in expected:
            table = self.overview_csv(self.run_analysis(self.review(pooled_files(text, name))))
            self.assertEqual(list(summary_values(table).values()), values, name)
            self.assertEqual(composition(table), shares, name)

    def test_mixed_typing_versions_and_long_labels_on_the_page_and_in_the_csv(self):
        long_type = "Recombinant lineage candidate with a provisional working designation pending review, group 7"
        long_site = "Regional reference laboratory satellite collection point number forty-two (temporary)"
        text = edited(COHORT, {"KX-0104": {"Typing_Version": "r3"},
                               "KX-0102": {"Genotype": long_type, "Location_Name": long_site}})
        page = self.run_analysis(self.review(pooled_files(text, "lab_accessions_feb.csv")))
        block = overview_block(page)
        self.assertIn("Genotype composition: not available", block)
        self.assertIn("they are not combined", block)
        self.assertIn("Each typing scheme and version on its own denominator (never combined):", block)
        self.assertIn(f"TESTLAB-SCHEME (r2), 4 genome(s): Group Kappa 2 / 4 (50.0%); {long_type} 1 / 4 (25.0%); "
                      "Unassigned 1 / 4 (25.0%).", block)  # the long label is whole, not shortened
        self.assertIn("TESTLAB-SCHEME (r3), 1 genome(s): Cluster 72 1 / 1 (100.0%)", block)
        self.assertIn("among genomes declaring this scheme", block)
        table = self.overview_csv(page)
        self.assertEqual(list(table.loc[table["Record_Type"].eq("genotype_composition"), "Value"]), ["Not available"])
        by_context = table[table["Record_Type"].eq("genotype_composition_by_context")]
        self.assertIn(long_type, set(by_context["Metric"]))
        self.assertEqual(set(by_context["Source"]),
                         {"TESTLAB-SCHEME (r2)", "TESTLAB-SCHEME (r3)", "Register: TESTLAB-SCHEME (r2)",
                          "Register: TESTLAB-SCHEME (r3)"})
        self.assertEqual(summary_values(table)["Genome recovery"], "71.4%")  # typing never changes the cards
        self.assertTrue(self.download(page, "surveillance_overview.png").data.startswith(b"\x89PNG"))
        self.assertTrue(self.download(page, "surveillance_overview.pdf").data.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
