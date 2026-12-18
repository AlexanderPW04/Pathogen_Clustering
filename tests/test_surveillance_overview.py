"""Surveillance overview and the optional surveillance sample register (2026-12-02).

Expected values come from the input contract's synthetic register (tests/fixtures/
surveillance_contract_register.csv) and are written here independently; production code has no constants
for them. The page, CSV, workbook, JSON summary, and PDF must state the same values.

The website tests use the project's fake aligner (tests/fake_mafft.py) and no GeoNames account, like the other
web test modules, so they do not depend on a MAFFT installation. Column mapping, scope selection, typing
contexts and a second cohort through the ordinary routes are in tests/test_register_mapping.py and
tests/test_overview_scope.py.
"""

import io
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402

import app as app_module  # noqa: E402
from app import STAGED, app  # noqa: E402
from genomics import report_exports  # noqa: E402
from genomics.surveillance_overview import SYNTHETIC, build_overview, nextstrain_link, overview_table  # noqa: E402
from genomics.surveillance_register import COLUMNS, blank_template, looks_like_register, parse_text  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = (ROOT / "tests" / "fixtures" / "surveillance_contract_register.csv").read_text(encoding="utf-8")
EXAMPLES = ROOT / "examples"
NO_RUN = {"individual": None, "pooled": None}
# The example's reference sequence, for the fake aligner (as in tests/test_mode_upload.py).
EXAMPLE_REFERENCE = ((EXAMPLES / "integrated" / "synthetic_reference.fasta").read_text(encoding="utf-8")
                     .split("\n", 1)[1].replace("\n", ""))


def edited(changes, text=CONTRACT):
    """The contract register with {specimen: {column: value}} changes."""

    table = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    for specimen, values in changes.items():
        for column, value in values.items():
            table.loc[table["Specimen_ID"].eq(specimen), column] = value
    return table.to_csv(index=False)


def cards(overview):
    return {card["key"]: card for card in overview["metrics"]}


def overview_for(text, result=NO_RUN):
    parsed = parse_text(text)
    assert not parsed["problems"], parsed["problems"]
    return build_overview(result, parsed)


class ContractFixtureTest(unittest.TestCase):
    def test_complete_register_gives_the_contract_totals(self):
        overview = overview_for(CONTRACT)
        values = cards(overview)
        self.assertEqual((values["received"]["value"], values["sequenced"]["value"], values["usable"]["value"]), (8, 6, 4))
        self.assertTrue(values["recovery"]["available"])
        self.assertEqual((values["recovery"]["numerator"], values["recovery"]["denominator"]), (4, 6))
        self.assertEqual(values["recovery"]["display"], "66.7%")
        genotype = overview["genotype"]
        shares = {row["genotype"]: (row["count"], round(row["percent"], 1)) for row in genotype["rows"]}
        self.assertEqual(shares, {"Genotype A": (2, 50.0), "Genotype B": (1, 25.0), "Unassigned": (1, 25.0)})
        self.assertEqual(genotype["denominator"], 4)
        self.assertEqual(genotype["coverage"]["display"], "75.0%")
        statuses = overview["statuses"]
        self.assertEqual((statuses["not_sequenced"], statuses["sequencing_unknown"], statuses["qc_fail"]), (2, 0, 2))

    def test_weekly_composition_matches_the_contract(self):
        weeks = {week["week"]: week for week in overview_for(CONTRACT)["genotype_time"]["weeks"]}
        self.assertEqual(weeks["2026-11-23"]["n"], 2)
        self.assertEqual(weeks["2026-11-23"]["counts"], {"Genotype A": 1, "Genotype B": 1, "Unassigned": 0})
        self.assertEqual(weeks["2026-11-30"]["counts"], {"Genotype A": 1, "Genotype B": 0, "Unassigned": 1})

    def test_the_blank_template_and_worked_example_match_the_parser(self):
        self.assertEqual(blank_template().strip().split(","), COLUMNS)
        self.assertEqual((EXAMPLES / "surveillance" / "surveillance_register_template.csv").read_text().strip(),
                         ",".join(COLUMNS))
        example = parse_text((EXAMPLES / "surveillance" / "synthetic_surveillance_register.csv").read_text())
        self.assertEqual(example["problems"], [])
        self.assertEqual(example["columns_used"], COLUMNS)


class ValidationTest(unittest.TestCase):
    def test_conflicting_duplicate_specimens_are_refused(self):
        text = CONTRACT + "DEMO-SP001,individual,DEMO-SEQ001,2026-11-23,2026-11-24,Site A,yes,fail,DEMO-QC-v1,,,,2026-12-02\n"
        parsed = parse_text(text)
        self.assertIsNone(parsed["table"])
        self.assertTrue(any("more than once with different values" in text for text in parsed["problems"]))

    def test_an_exact_repeat_and_resequencing_do_not_inflate_counts(self):
        repeated = CONTRACT + CONTRACT.splitlines()[1] + "\n"
        overview = overview_for(repeated)
        self.assertEqual(cards(overview)["sequenced"]["value"], 6)
        self.assertEqual(cards(overview)["received"]["value"], 8)
        self.assertTrue(any("counted once" in text for text in overview["register"]["warnings"]))

    def test_representative_links_must_be_unambiguous(self):
        two_in_one = parse_text(edited({"DEMO-SP001": {"Representative_Sequence_ID": "DEMO-SEQ001;DEMO-SEQ009"}}))
        self.assertTrue(any("must name one sequence" in text for text in two_in_one["problems"]))
        shared = parse_text(edited({"DEMO-SP002": {"Representative_Sequence_ID": "DEMO-SEQ001"}}))
        self.assertTrue(any("more than one specimen" in text for text in shared["problems"]))

    def test_invalid_values_and_dates_are_refused_without_guessing(self):
        parsed = parse_text(edited({"DEMO-SP001": {"Sequenced": "done", "Collection_Date": "23/11/2026"},
                                    "DEMO-SP007": {"Genome_QC_Status": "pass"},
                                    "DEMO-SP002": {"Typing_Scheme": ""}}))
        problems = " ".join(parsed["problems"])
        for text in ["Sequenced must be one of", "Collection_Date must be YYYY-MM-DD", "needs Sequenced = yes",
                     "needs its Typing_Scheme"]:
            self.assertIn(text, problems)
        self.assertIn("Missing required column", " ".join(parse_text("Specimen_ID,Sequenced\nA,yes\n")["problems"]))

    def test_identifiers_are_kept_as_text(self):
        overview = overview_for(edited({"DEMO-SP001": {"Specimen_ID": "  000123 "}}))
        self.assertEqual(overview["register"]["specimens"], 8)
        parsed = parse_text(edited({"DEMO-SP001": {"Specimen_ID": "  000123 "}}))
        self.assertIn("000123", list(parsed["table"]["Specimen_ID"]))

    def test_pooled_metadata_with_a_specimen_column_is_not_a_register(self):
        self.assertFalse(looks_like_register(["Sample_ID", "Specimen_ID", "Collection_Date", "Location_Name"]))
        self.assertFalse(looks_like_register(["Specimen_ID", "Sample_Kind"]))
        self.assertTrue(looks_like_register(["specimen id", "Sample Kind", "Genome_QC_Status"]))


class UnknownAndZeroTest(unittest.TestCase):
    def test_unknown_qc_is_not_a_failure_and_blocks_the_full_rate(self):
        overview = overview_for(edited({"DEMO-SP005": {"Genome_QC_Status": "unknown"}}))
        recovery = cards(overview)["recovery"]
        self.assertFalse(recovery["available"])
        self.assertEqual(recovery["display"], "Not available")
        self.assertIn("1 sequenced specimen(s) have no final QC outcome", recovery["reason"])
        self.assertIn("Known outcomes only: 4 / 5", recovery["detail"])
        self.assertEqual(overview["statuses"]["qc_fail"], 1)
        self.assertEqual(overview["statuses"]["qc_unresolved"], 1)

    def test_unknown_sequencing_status_is_counted_apart(self):
        overview = overview_for(edited({"DEMO-SP007": {"Sequenced": "", "Genome_QC_Status": ""}}))
        self.assertEqual(overview["statuses"]["sequencing_unknown"], 1)
        self.assertEqual(overview["statuses"]["not_sequenced"], 1)
        self.assertIn("1 sequencing status unknown", cards(overview)["received"]["detail"])

    def test_a2_pooled_specimens_without_any_sequencing_status_are_never_0_sequenced(self):
        from surveillance_fixtures import POOLED_REGISTER

        pooled = pd.read_csv(io.StringIO(POOLED_REGISTER), dtype=str, keep_default_na=False).drop(
            columns=["Snapshot_Date"], errors="ignore")
        contract = pd.read_csv(io.StringIO(CONTRACT), dtype=str, keep_default_na=False)
        for status, expected in [("", None), ("yes", len(pooled))]:
            both = pd.concat([contract, pooled.assign(Sequenced=status)], ignore_index=True).fillna("")
            overview = overview_for(both.to_csv(index=False))
            self.assertEqual(overview["pooled"]["sequenced"], expected)
            table = overview_table(overview)
            row = table[table["Metric"].eq("Pooled specimens sequenced")].iloc[0]
            with app.test_request_context():
                page = app.jinja_env.from_string(
                    '{% from "_surveillance_overview.html" import surveillance_overview %}'
                    '{{ surveillance_overview(sv, None, {}) }}').render(sv=overview)
            shown = re.search(r'sv-pooled">(.*?)</p>', page, re.S).group(1)
            written = []
            real = report_exports.Page.write
            with patch.object(report_exports.Page, "write",
                              lambda page, text, *a, **k: written.append(str(text)) or real(page, text, *a, **k)):
                report_exports.overview_pdf(overview)
            written = " ".join(written)
            count = len(pooled)
            if expected is None:
                self.assertEqual((row["Value"], row["Detail"]), (
                    "Not available", "Not shown because the sequencing status was not provided (unknown for all "
                                     f"{count} pooled specimens)."))
                self.assertIn(f"{count} registered; sequencing status not provided", shown)
                sentence = f"Pooled specimens in the register: {count} (sequencing status not provided)."
                self.assertIn(sentence, overview["summary"])
                self.assertIn(sentence, written)
                for text in (shown, overview["summary"], written):
                    self.assertNotIn("0 sequenced", text)
            else:  # a known status: the numbers and words as before
                self.assertEqual(row["Value"], count)
                self.assertIn(f"{count} registered, {count} sequenced", shown)
                self.assertIn(f"Pooled specimens in the register: {count} ({count} sequenced).", overview["summary"])

    def test_a_zero_denominator_is_unavailable_not_zero_percent(self):
        nothing = edited({specimen: {"Sequenced": "no", "Genome_QC_Status": "pending"}
                          for specimen in [f"DEMO-SP00{number}" for number in range(1, 9)]})
        overview = overview_for(nothing)
        recovery = cards(overview)["recovery"]
        self.assertFalse(recovery["available"])
        self.assertIn("denominator would be 0", recovery["reason"])
        self.assertNotIn("0%", recovery["display"])
        self.assertEqual(cards(overview)["usable"]["value"], 0)

    def test_without_receipt_dates_specimens_are_registered_not_received(self):
        overview = overview_for(edited({f"DEMO-SP00{number}": {"Received_Date": ""} for number in range(1, 9)}))
        first = overview["metrics"][0]
        self.assertEqual((first["key"], first["label"], first["value"]), ("registered", "Specimens registered", 8))
        partly = overview_for(edited({"DEMO-SP008": {"Received_Date": ""}}))
        self.assertEqual(partly["metrics"][0]["value"], 7)
        self.assertIn("1 have no receipt date", partly["metrics"][0]["detail"])

    def test_a_pass_without_a_representative_is_not_a_usable_genome(self):
        overview = overview_for(edited({"DEMO-SP004": {"Representative_Sequence_ID": ""}}))
        self.assertEqual(cards(overview)["usable"]["value"], 3)
        self.assertFalse(cards(overview)["recovery"]["available"])
        self.assertIn("name no representative sequence", cards(overview)["recovery"]["reason"])

    def test_a_qc_outcome_without_a_rule_is_labeled_as_reported(self):
        overview = overview_for(edited({f"DEMO-SP00{number}": {"Genome_QC_Rule": ""} for number in range(1, 9)}))
        self.assertIn("no QC rule was stated", cards(overview)["usable"]["source"])
        self.assertTrue(any(gap["missing"] == "The laboratory's QC rule" for gap in overview["gaps"]))


class GenotypeTest(unittest.TestCase):
    def test_incompatible_typing_schemes_are_not_combined(self):
        overview = overview_for(edited({"DEMO-SP002": {"Typing_Scheme": "OTHER-SCHEME"}}))
        self.assertFalse(overview["genotype"]["available"])
        self.assertIn("not combined", overview["genotype"]["reason"])
        versions = overview_for(edited({"DEMO-SP002": {"Typing_Version": "DEMO-v2"}}))
        self.assertFalse(versions["genotype"]["available"])

    def test_genotypes_of_failed_or_unsequenced_specimens_are_not_counted(self):
        overview = overview_for(edited({"DEMO-SP005": {"Genotype": "Genotype C", "Typing_Scheme": "DEMO-TYPING",
                                                       "Typing_Version": "DEMO-v1"}}))
        self.assertEqual([row["genotype"] for row in overview["genotype"]["rows"]],
                         ["Genotype A", "Genotype B", "Unassigned"])

    def test_pooled_only_registers_never_give_individual_genotypes(self):
        pooled = edited({f"DEMO-SP00{number}": {"Sample_Kind": "pooled", "Representative_Sequence_ID": ""}
                         for number in range(1, 9)})
        parsed = parse_text(pooled)
        self.assertTrue(any("individual specimens only" in text for text in parsed["warnings"]))
        overview = build_overview(NO_RUN, parsed)
        self.assertEqual(overview["metrics"], [])
        self.assertFalse(overview["genotype"]["available"])
        self.assertEqual(overview["pooled"]["registered"], 8)
        self.assertIsNone(overview["pooled"]["linked"])  # no pooled Specimen_ID: no link is guessed
        table = overview_table(overview)
        genotype_rows = table[table["Record_Type"].eq("genotype_composition")]
        self.assertEqual(list(genotype_rows["Value"]), ["Not available"])  # stated as unavailable, never counted

    def test_undated_genomes_stay_in_totals_and_leave_the_time_chart(self):
        overview = overview_for(edited({"DEMO-SP003": {"Collection_Date": ""}}))
        self.assertEqual(overview["genotype"]["denominator"], 4)
        self.assertEqual(overview["genotype_time"]["undated"], 1)
        self.assertEqual(sum(week["n"] for week in overview["genotype_time"]["weeks"]), 3)
        partial = parse_text(edited({"DEMO-SP003": {"Collection_Date": "2026-11"}}))
        self.assertEqual(partial["problems"], [])
        self.assertTrue(any("only a year or month" in text for text in partial["warnings"]))


class NextstrainTest(unittest.TestCase):
    def test_only_a_configured_dataset_is_linked(self):
        with patch.dict(os.environ, {"NEXTSTRAIN_DATASET_URL": ""}):
            self.assertFalse(nextstrain_link()["configured"])
            self.assertIn("not configured", nextstrain_link()["text"])
        with patch.dict(os.environ, {"NEXTSTRAIN_DATASET_URL": "https://nextstrain.org/"}):
            self.assertFalse(nextstrain_link()["configured"])
        with patch.dict(os.environ, {"NEXTSTRAIN_DATASET_URL": "http://example.org/data"}):
            self.assertFalse(nextstrain_link()["configured"])
        with patch.dict(os.environ, {"NEXTSTRAIN_DATASET_URL": "https://nextstrain.org/groups/lab/dataset"}):
            self.assertTrue(nextstrain_link()["configured"])

    def test_fix_b_an_address_with_user_information_is_refused_by_the_same_rule_as_the_study_setting(self):
        # FIX_PLAN_2 E8: one shared rule (genomics.surveillance_overview.has_user_information).
        from studies.study_settings import dataset_address_problem
        address = "https://reader:hunter2@nextstrain.org/groups/lab/dataset"
        with patch.dict(os.environ, {"NEXTSTRAIN_DATASET_URL": address}):
            link = nextstrain_link()
        self.assertFalse(link["configured"])
        self.assertIsNone(link["url"])
        self.assertNotIn("hunter2", json.dumps(link))
        self.assertIn("user name or password", link["text"])
        self.assertIn("user name or password", dataset_address_problem(address))


ALL_SPECIMENS = [f"DEMO-SP00{number}" for number in range(1, 9)]
LAB = "QC and genotype outcomes are as reported by the laboratory."
LINKED = " QC and genotype outcomes are as reported by the laboratory. 0 of 6 representative sequences are among the " \
         "sequences analyzed in this run."
TYPED = " Genotype A: 2 of 4 genomes (50.0%); 1 unassigned (DEMO-TYPING, DEMO-v1). Composition among sampled genomes, " \
        "not population prevalence."


class SummaryLeadTest(unittest.TestCase):
    """DESIGN simplify T6/P1: the plain sentence under the cards is the summary's outcome sentence without the
    snapshot, plus the laboratory sentence. The summary itself is unchanged (expected texts written by commit
    5bce444, before this change)."""

    # name -> (register text, build_overview keywords, expected summary_lead, expected summary)
    VARIANTS = {
        "received": (CONTRACT, {},
                     "Of 8 individual specimens received, 6 were sequenced and 4 yielded an accepted representative "
                     "genome (genome recovery 4/6 = 66.7%).",
                     "Of 8 individual specimens received (snapshot 2026-12-02), 6 were sequenced and 4 yielded an "
                     "accepted representative genome (genome recovery 4/6 = 66.7%)." + TYPED + LINKED),
        "registered without receipt dates": (
            edited({specimen: {"Received_Date": ""} for specimen in ALL_SPECIMENS}), {},
            "Of 8 individual specimens registered (no receipt dates supplied), 6 were sequenced and 4 yielded an "
            "accepted representative genome (genome recovery 4/6 = 66.7%).",
            "Of 8 individual specimens registered (no receipt dates supplied; snapshot 2026-12-02), 6 were sequenced "
            "and 4 yielded an accepted representative genome (genome recovery 4/6 = 66.7%)." + TYPED + LINKED),
        "registered, some receipt dates": (
            edited({"DEMO-SP008": {"Received_Date": ""}}), {},
            "Of 8 individual specimens registered (7 with a receipt date), 6 were sequenced and 4 yielded an "
            "accepted representative genome (genome recovery 4/6 = 66.7%).",
            "Of 8 individual specimens registered (7 with a receipt date; snapshot 2026-12-02), 6 were sequenced and "
            "4 yielded an accepted representative genome (genome recovery 4/6 = 66.7%)." + TYPED + LINKED),
        "receipt by source contract": (
            edited({specimen: {"Received_Date": ""} for specimen in ALL_SPECIMENS}),
            {"context": {"receipt_by_contract": True}},
            "Of 8 individual specimens received (per source contract), 6 were sequenced and 4 yielded an accepted "
            "representative genome (genome recovery 4/6 = 66.7%).",
            "Of 8 individual specimens received (per source contract; snapshot 2026-12-02), 6 were sequenced and 4 "
            "yielded an accepted representative genome (genome recovery 4/6 = 66.7%)." + TYPED + LINKED),
        "sequencing status not provided": (
            edited({specimen: {"Sequenced": "", "Genome_QC_Status": ""} for specimen in ALL_SPECIMENS}), {},
            "Of 8 individual specimens received, the sequencing status was not provided for any of them, so "
            "specimens sequenced, usable representative genomes and genome recovery are not shown.",
            "Of 8 individual specimens received (snapshot 2026-12-02), the sequencing status was not provided for "
            "any of them, so specimens sequenced, usable representative genomes and genome recovery are not shown."
            + LINKED),
        "QC outcome not provided": (
            edited({specimen: {"Genome_QC_Status": ""} for specimen in ALL_SPECIMENS}), {},
            "Of 8 individual specimens received, 6 were sequenced; the genome-QC outcome was not provided for any "
            "of them, so usable representative genomes and genome recovery are not shown.",
            "Of 8 individual specimens received (snapshot 2026-12-02), 6 were sequenced; the genome-QC outcome was "
            "not provided for any of them, so usable representative genomes and genome recovery are not shown."
            + LINKED),
        "recovery not shown": (
            edited({"DEMO-SP005": {"Genome_QC_Status": "unknown"}}), {},
            "Of 8 individual specimens received, 6 were sequenced and 4 yielded an accepted representative genome; "
            "genome recovery is not shown (1 sequenced specimen(s) have no final QC outcome (pending or unknown)).",
            "Of 8 individual specimens received (snapshot 2026-12-02), 6 were sequenced and 4 yielded an accepted "
            "representative genome; genome recovery is not shown (1 sequenced specimen(s) have no final QC outcome "
            "(pending or unknown))." + TYPED + LINKED),
        "partial region": (
            CONTRACT, {"context": {"genome_scope": "partial_region", "region": "S gene"}},
            "Of 8 individual specimens received, 6 were sequenced and 4 yielded an accepted representative sequence "
            "(sequence recovery (partial region) 4/6 = 66.7%).",
            "Of 8 individual specimens received (snapshot 2026-12-02), 6 were sequenced and 4 yielded an accepted "
            "representative sequence (sequence recovery (partial region) 4/6 = 66.7%). Genotype A: 2 of 4 sequences "
            "(50.0%); 1 unassigned (DEMO-TYPING, DEMO-v1). Composition among sampled sequences, not population "
            "prevalence." + LINKED),
    }

    def test_each_variant_of_the_sentence_and_an_unchanged_summary(self):
        from genomics.surveillance_overview import outcome_sentence

        for name, (text, keywords, lead, summary) in self.VARIANTS.items():
            with self.subTest(name):
                parsed = parse_text(text)
                self.assertEqual(parsed["problems"], [])
                overview = build_overview(NO_RUN, parsed, **keywords)
                self.assertEqual(overview["summary"], summary)
                self.assertEqual(overview["summary_lead"], lead + " " + LAB)
                self.assertEqual(outcome_sentence(overview, with_snapshot=False), lead)
                self.assertIn(outcome_sentence(overview), overview["summary"])  # the same code builds both

    def test_a_filtered_view_describes_its_selection_and_an_empty_or_pooled_scope_has_no_sentence(self):
        from genomics.surveillance_overview import select_scope
        from surveillance_fixtures import POOLED_REGISTER

        scoped, selection = select_scope(parse_text(CONTRACT), sites=["Site A"])
        overview = build_overview(NO_RUN, scoped, selection=selection)
        self.assertEqual(overview["summary_lead"], "Of 4 individual specimens received, 3 were sequenced and 3 yielded "
                                                   "an accepted representative genome (genome recovery 3/3 = 100.0%). "
                                                   + LAB)
        self.assertTrue(overview["summary"].startswith("Filtered view (site Site A). Of 4 individual specimens received "
                                                       "(snapshot 2026-12-02), 3 were sequenced"))
        scoped, selection = select_scope(parse_text(CONTRACT), sites=["No such site"])
        self.assertNotIn("summary_lead", build_overview(NO_RUN, scoped, selection=selection))
        self.assertNotIn("summary_lead", overview_for(POOLED_REGISTER))
        self.assertNotIn("summary_lead", build_overview(NO_RUN, None))  # no register

    def test_the_sentence_is_never_exported(self):
        from genomics.surveillance_overview import export_summary, provenance_lines

        overview = overview_for(CONTRACT)
        self.assertNotIn("summary_lead", export_summary(overview))  # analysis_summary.json, PDF and workbook
        lead = overview["summary_lead"]
        self.assertNotIn(lead.split(",")[0] + ",", overview_table(overview).to_csv(index=False))
        self.assertNotIn(lead.split(",")[0] + ",", " ".join(str(value) for _, value in provenance_lines(overview)))


def run_example(client, field):
    review = client.post("/", data={field: "1"}).get_data(as_text=True)
    token = re.search(r'name="token" value="([^"]+)"', review).group(1)
    return review, client.post("/run", data={"token": token, "intended_mode": "auto"}).get_data(as_text=True)


class WebsiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The fake aligner and no GeoNames account: the page and exports are tested, not the external tools.
        cls.patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": ""}),
                       patch("align_sequences.shutil.which", return_value="mafft"),
                       patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(EXAMPLE_REFERENCE))]
        for item in cls.patches:
            item.start()
        cls.client = app.test_client()
        cls.review, cls.page = run_example(cls.client, "run_surveillance_example")
        cls.download_id = re.search(r"/results/([A-Za-z0-9_-]+)/surveillance_overview\.csv", cls.page).group(1)
        cls.text = re.sub(r'src="data:[^"]*"', "", cls.page)  # embedded chart images are not text

    @classmethod
    def tearDownClass(cls):
        for item in cls.patches:
            item.stop()
        STAGED.clear()

    def get(self, name):
        return self.client.get(f"/results/{self.download_id}/{name}")

    def test_the_review_recognizes_the_register_as_an_optional_role(self):
        self.assertIn("Surveillance sample register", self.review)
        self.assertIn("10 specimen rows", self.review)
        self.assertIn("Surveillance overview from the sample register", self.review)
        # The register's columns are shown like every other table's, one select per field.
        self.assertIn("Columns used from synthetic_surveillance_register.csv", self.review)
        self.assertEqual(len(re.findall(r'<select name="map_\d+_[A-Za-z_]+" aria-label="Column for ', self.review)),
                         len(COLUMNS))

    def test_overview_is_first_and_existing_sections_follow(self):
        sections = re.findall(r'<section id="([a-z-]+)" class="result-section', self.page)
        self.assertEqual(sections[0], "overview")
        self.assertIn("relationships", sections)
        self.assertIn("cross-source", sections)
        overview = self.page[self.page.index('id="overview"'):self.page.index('id="cross-source"')]
        self.assertLess(overview.index("Surveillance overview"), overview.index("Records analyzed in this run"))
        self.assertLess(overview.index("Records analyzed in this run"), overview.index("Main findings"))

    def test_page_shows_the_synthetic_label_and_the_contract_totals(self):
        start = self.text.index('class="sv"')
        end = self.text.index('sv-footer"', start) + 1500  # the whole overview block, whatever its length
        block = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", self.text[start:end]))
        self.assertIn("Synthetic example (simulated data)", block)
        self.assertIn("Simulated records", block)
        self.assertIn("SYNTHETIC example data", self.text)  # every synthetic source has a banner on the page
        for text in ["Specimens received 8", "Specimens sequenced 6", "Usable representative genomes 4",
                     "Genome recovery 66.7%", "4 / 6 sequenced specimens", "Genotype A 2 / 4 (50.0%)",
                     "Unassigned 1 / 4 (25.0%)", "4 linked to sequences analyzed in this run"]:
            self.assertIn(text, block)
        self.assertIn("not configured", block)  # no Nextstrain dataset is configured in the tests
        self.assertIn("QC outcomes: laboratory-reported (imported with the register)", block)  # beside the cards
        self.assertIn("Whole register (no filter)", block)  # a one-off result states its whole-register scope

    def test_csv_workbook_json_and_pdf_agree_with_the_page(self):
        table = pd.read_csv(io.BytesIO(self.get("surveillance_overview.csv").data), dtype=str, keep_default_na=False)
        summary = table[table["Record_Type"].eq("summary") & table["Sample_Kind"].eq("individual")]
        self.assertEqual(dict(zip(summary["Metric"], summary["Value"])),
                         {"Specimens received": "8", "Specimens sequenced": "6",
                          "Usable representative genomes": "4", "Genome recovery": "66.7%"})
        self.assertEqual(set(table["Data_Source"]), {SYNTHETIC})
        recovery = summary[summary["Metric"].eq("Genome recovery")].iloc[0]
        self.assertEqual((recovery["Numerator"], recovery["Denominator"]), ("4", "6"))
        workbook = openpyxl.load_workbook(io.BytesIO(self.get("analysis_results.xlsx").data), read_only=True)
        self.assertIn("Surveillance overview", workbook.sheetnames)
        rows = list(workbook["Surveillance overview"].iter_rows(values_only=True))
        self.assertEqual(len(rows) - 1, len(table))
        full = json.loads(self.get("analysis_summary.json").data)
        stored = full["surveillance"]
        page_summary = re.search(r'id="sv-summary-text">([^<]+)<', self.page).group(1)
        self.assertEqual(stored["summary"], page_summary.replace("&#39;", "'"))
        written = []
        original = report_exports.Page.write

        def capture(page, text, *args, **kwargs):
            written.append(text)
            return original(page, text, *args, **kwargs)

        with patch.object(report_exports.Page, "write", capture):
            report_exports.build_pdf_report({}, {}, full)
        pdf_text = "\n".join(written)
        self.assertIn(stored["summary"], pdf_text)
        self.assertIn("Genome recovery: 66.7%", pdf_text)
        self.assertIn("Synthetic example (simulated data)", pdf_text)
        # DESIGN simplify P1: the page's sentence under the cards is not exported (the exports keep the summary).
        lead = re.search(r'id="sv-lead">([^<]+)<', self.page).group(1).replace("&#39;", "'")
        self.assertNotIn("summary_lead", stored)
        for text in (pdf_text, self.get("surveillance_overview.csv").data.decode("utf-8"), json.dumps(full)):
            self.assertNotIn(lead.split(",")[0] + ",", text)

    def test_overview_figure_is_downloadable_and_first_in_the_report(self):
        self.assertTrue(self.get("surveillance_overview.png").data.startswith(b"\x89PNG"))
        report = self.get("analysis_report.pdf").data
        self.assertTrue(report.startswith(b"%PDF"))

    def test_the_compact_overview_pdf_is_offered_beside_the_csv_and_png(self):
        self.assertIn(f"/results/{self.download_id}/surveillance_overview.pdf", self.page)
        compact = self.get("surveillance_overview.pdf")
        self.assertEqual(compact.status_code, 200)
        self.assertTrue(compact.data.startswith(b"%PDF"))

    def test_overview_figures_are_shown_once(self):
        for title in ["Sequencing outcomes by week received", "Genotype composition by week of collection"]:
            self.assertEqual(self.text.count(f"<strong>{title}</strong>"), 1, title)
        additional = "".join(re.findall(r"<summary>Additional figures.*?</details>", self.text, re.S))
        self.assertNotIn("Sequencing outcomes by week", additional)
        self.assertNotIn("Genotype composition by week", additional)
        for name in ["surveillance_overview.png", "overview_outcomes.png", "overview_genotype_time.png"]:
            self.assertEqual(len(re.findall(rf'/{name}" title="{name}"', self.text)), 1, name)  # still one download


class ExampleDashboardTest(unittest.TestCase):
    """Design A step 6: one button shows the simulated example's dashboard at once (no review step)."""

    @classmethod
    def setUpClass(cls):
        # The fake aligner and no GeoNames account, as in WebsiteTest.
        cls.patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": ""}),
                       patch("align_sequences.shutil.which", return_value="mafft"),
                       patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(EXAMPLE_REFERENCE))]
        for item in cls.patches:
            item.start()
        cls.client = app.test_client()
        cls.response = cls.client.post("/", data={"show_example_dashboard": "1"})
        cls.page = cls.response.get_data(as_text=True)
        cls.text = re.sub(r'src="data:[^"]*"', "", cls.page)

    @classmethod
    def tearDownClass(cls):
        for item in cls.patches:
            item.stop()
        STAGED.clear()

    def test_example_dashboard_button_goes_straight_to_results(self):
        self.assertEqual(self.response.status_code, 200)
        self.assertIn('<section id="overview" class="result-section', self.page)  # the results, not the review
        self.assertNotIn("Run analysis</button>", self.page)
        start = self.text.index('class="sv"')
        block = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", self.text[start:self.text.index('sv-footer"', start) + 1500]))
        for text in ["Specimens received 8", "Specimens sequenced 6", "Usable representative genomes 4",
                     "Genome recovery 66.7%", "Simulated records"]:
            self.assertIn(text, block)
        for chart in ["Sequencing outcomes by week received", "Genotype composition by week of collection"]:
            self.assertRegex(self.page, r'<img[^>]*alt="' + chart)  # both overview images
        self.assertIn("SYNTHETIC example data", self.text)
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/surveillance_overview\.csv", self.page).group(1)
        response = self.client.get(f"/results/{download_id}/surveillance_overview.csv")
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.headers["Content-Disposition"], r'filename="?SIMULATED_surveillance_overview\.csv')
        self.assertEqual(STAGED, {})  # the staged example files were removed after the run

    def test_the_dashboard_equals_the_two_step_example(self):
        _, two_step = run_example(self.client, "run_surveillance_example")
        summary = re.compile(r'id="sv-summary-text">([^<]+)<')
        self.assertEqual(summary.search(self.page).group(1), summary.search(two_step).group(1))
        sections = re.compile(r'<section id="([a-z-]+)" class="result-section')
        self.assertEqual(sections.findall(self.page), sections.findall(two_step))

    def test_example_dashboard_waits_when_the_slot_is_taken(self):
        client = app.test_client()
        self.assertTrue(app_module.ANALYSIS_SLOT.acquire(blocking=False))
        try:
            page = client.post("/", data={"show_example_dashboard": "1"}).get_data(as_text=True)
        finally:
            app_module.ANALYSIS_SLOT.release()
        self.assertIn("Another analysis is running on this server. Your files are still here: wait a minute, then "
                      "try again.", page)
        token = re.search(r'name="token" value="([^"]+)"', page).group(1)
        self.assertIsNotNone(app_module.staged_item(token))  # the files are kept for another try
        self.assertIn("Run analysis</button>", page)
        self.assertNotIn("disabled>Run analysis", page)
        result = client.post("/run", data={"token": token, "intended_mode": "auto"}).get_data(as_text=True)
        self.assertIn("SYNTHETIC example data", result)

    def test_upload_page_shows_one_primary_example(self):
        page = app.test_client().get("/").get_data(as_text=True)
        self.assertEqual(page.count('name="show_example_dashboard"'), 1)
        self.assertIn(">See an example dashboard (simulated data)</button>", page)
        self.assertNotIn("run_surveillance_example", page)  # the two-step path stays for scripts, without a button
        others = re.search(r'<details class="more" id="other-examples"><summary>Other examples \(4\)</summary>(.*?)'
                           r"</details>\s*</form>", page, re.S)
        self.assertIsNotNone(others)
        for name in ["run_integrated_example", "run_example", "run_longitudinal_example", "run_literature_example",
                     "enrich_example"]:
            self.assertEqual(page.count(f'name="{name}"'), 1, name)
            self.assertIn(f'name="{name}"', others.group(1), name)
        self.assertIn("Advanced settings and thresholds", others.group(1))
        self.assertLess(page.index('id="upload"'), page.index('id="examples"'))
        self.assertIn('<a href="#examples">See an example dashboard</a>', page)


class OverviewFailureTest(unittest.TestCase):
    """The overview is an optional last step: if it fails, the rest of the analysis is kept and shown."""

    def setUp(self):
        # The fake aligner and no GeoNames account, as in WebsiteTest.
        for item in [patch.dict(os.environ, {"GEONAMES_USERNAME": ""}),
                     patch("align_sequences.shutil.which", return_value="mafft"),
                     patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(EXAMPLE_REFERENCE))]:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(STAGED.clear)

    def test_a_failing_overview_keeps_every_other_result_restores_no_overview_and_the_page_still_answers(self):
        results = []
        real = app_module.run_integrated_analysis

        def keep_result(*args, **kwargs):
            results.append(real(*args, **kwargs))
            return results[-1]

        # The synthetic example with its register, run once normally and once with an overview that raises.
        # The failure comes from the overview's extra charts, i.e. after add_overview_outputs has already stored
        # result["surveillance"], surveillance_overview.csv and the main overview figure, so the test checks that
        # those partial outputs are removed and the earlier value is put back.
        with patch("app.run_integrated_analysis", side_effect=keep_result):
            run_example(app.test_client(), "run_surveillance_example")
            client = app.test_client()
            review = client.post("/", data={"run_surveillance_example": "1"}).get_data(as_text=True)
            token = re.search(r'name="token" value="([^"]+)"', review).group(1)
            with patch("genomics.surveillance_overview.overview_charts", side_effect=RuntimeError("invented failure")):
                response = client.post("/run", data={"token": token, "intended_mode": "auto"})
        self.assertEqual(len(results), 2)  # both runs returned a result; the failing one did not raise
        working, failed = results

        # Everything apart from the overview's own outputs is the same as in the working run.
        overview_tables = {"surveillance_overview.csv"}
        overview_figures = {"surveillance_overview", "overview_outcomes", "overview_genotype_time"}
        self.assertTrue(overview_tables <= set(working["tables"]))  # the working run did make the overview
        self.assertTrue(overview_figures <= set(working["figures"]))
        self.assertEqual(set(failed["tables"]), set(working["tables"]) - overview_tables)
        self.assertEqual(set(failed["figures"]), set(working["figures"]) - overview_figures)
        for name, frame in failed["tables"].items():
            pd.testing.assert_frame_equal(frame, working["tables"][name], obj=name)
        # "analyses" is equal because the analysis status list is built before the last optional steps: the failure
        # is recorded in failed_steps and the quality notes (checked below), not there. That is the present
        # behaviour, not a requirement; a change that lists the failed step there would update this line.
        for key in ["summary", "integration", "analyses", "surveillance_findings"]:
            self.assertEqual(failed[key], working[key], key)
        for section, notes in working["notes"].items():
            if section != "quality":
                self.assertEqual(failed["notes"][section], notes, section)

        # The overview is the value before the step (none), and the quality notes name the failed step.
        self.assertIsNotNone(working["surveillance"])
        self.assertIsNone(failed["surveillance"])
        self.assertEqual(failed["failed_steps"], [{"Analysis": "Surveillance overview", "Status": "Failed",
                                                   "Detail": "RuntimeError: invented failure"}])
        self.assertEqual(failed["notes"]["quality"][:-1], working["notes"]["quality"])  # one note added, at the end
        self.assertIn("Surveillance overview could not be completed (RuntimeError: invented failure)",
                      failed["notes"]["quality"][-1])

        # The results page answers, shows the detailed analysis, and draws no overview block.
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        sections = re.findall(r'<section id="([a-z-]+)" class="result-section', page)
        for name in ["overview", "cross-source", "relationships", "variation", "temporal", "quality", "downloads"]:
            self.assertIn(name, sections)
        self.assertNotIn('class="sv"', page)
        self.assertNotIn("surveillance_overview.csv", page)
        self.assertIn("Surveillance overview could not be completed", page)


class WithoutRegisterTest(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        STAGED.clear()

    def test_existing_runs_keep_their_counts_and_gain_no_laboratory_metrics(self):
        client = app.test_client()
        paths = [EXAMPLES / "integrated" / name for name in ["synthetic_pooled_snvs.csv", "synthetic_reference.fasta"]]
        review = client.post("/review", data={"intended_mode": "auto", "files": [
            (io.BytesIO(path.read_bytes()), path.name) for path in paths]}, content_type="multipart/form-data")
        token = re.search(r'name="token" value="([^"]+)"', review.get_data(as_text=True)).group(1)
        page = client.post("/run", data={"token": token, "intended_mode": "auto"}).get_data(as_text=True)
        start = page.index('class="sv"')
        block = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page[start:start + 5000]))
        self.assertIn("Uploaded snapshot", block)
        self.assertNotIn("Simulated records", block)
        self.assertIn("need the optional surveillance sample register", block)
        for text in ["Specimens received", "Genome recovery", "Usable representative genomes", "Genotypes among"]:
            self.assertNotIn(text, block)
        self.assertIn("9 pooled libraries with variant data", block)
        self.assertNotIn("surveillance_overview.csv", page)
        self.assertNotIn('class="sv-subhead"', page)  # the existing counts stay the primary row
        self.assertIn('aria-label="Key numbers"', page)

    def test_upload_page_offers_the_optional_register(self):
        page = app.test_client().get("/").get_data(as_text=True)
        self.assertIn('<label for="file_register">Surveillance sample register</label>', page)  # badge: Optional
        self.assertIn('name="file_register"', page)
        self.assertIn("surveillance_register_template.csv", page)
        # Design A step 6: the example button is "See an example dashboard"; run_surveillance_example stays as the
        # scripted two-step path without a button (ExampleDashboardTest).
        self.assertIn('name="show_example_dashboard"', page)
        self.assertEqual(app.test_client().get("/examples/surveillance_register_template.csv").status_code, 200)

    def test_an_invalid_register_is_reported_in_review_and_blocks_the_run(self):
        client = app.test_client()
        bad = edited({"DEMO-SP001": {"Sequenced": "maybe"}}).encode()
        files = [(io.BytesIO((EXAMPLES / "integrated" / "synthetic_pooled_snvs.csv").read_bytes()), "snvs.csv"),
                 (io.BytesIO(bad), "register.csv")]
        page = client.post("/review", data={"intended_mode": "auto", "files": files},
                           content_type="multipart/form-data").get_data(as_text=True)
        self.assertIn("register.csv (surveillance sample register): Sequenced must be one of", page)
        self.assertIn("disabled>Run analysis", page)
        self.assertNotIn("snvs.csv: ", re.sub(r"snvs\.csv: [^<]*register", "", page.split("register.csv")[0])[-200:])


if __name__ == "__main__":
    unittest.main()
