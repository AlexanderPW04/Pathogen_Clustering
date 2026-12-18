"""Register recognition and column mapping in the ordinary route (upload -> review -> run -> downloads).

The files are the invented second cohort of tests/fixtures/surveillance (11 individual specimens) under
non-example names. Expected numbers are written here, independently of the application code:
11 received, 7 sequenced, 5 usable, recovery 5/7 = 71.4%; Group Kappa 3, Cluster 72 1, unassigned 1 of 5.
"""

import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

import pandas as pd
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surveillance_fixtures import (COHORT, GENOMES, NO_RUN, POOLED_CALLS, REFERENCE_FASTA, SHEET, RouteCase, as_tsv,
                                   as_xlsx, cohort_files, composition, edited, flat, form_state, overview_block,
                                   pooled_files, summary_values, table_of, to_csv, upload, with_column,
                                   with_headers)  # noqa: E402

from app import app  # noqa: E402
from genomics.input_inspection import inspect_file, review_dataset, suggest_roles  # noqa: E402
from genomics.mapping_profiles import read_profile  # noqa: E402
from genomics.surveillance_overview import build_overview, overview_table  # noqa: E402
from genomics.surveillance_register import (ALIASES, COLUMNS, FIELD_GUIDE, NOT_USED, blank_template,  # noqa: E402
                                            has_register_keys, looks_like_register, map_register, mapping_problems,
                                            parse_text, register_like)

ROOT = Path(__file__).resolve().parent.parent
# A laboratory's own headers: none is a standard name or a documented alias.
LAB_HEADERS = {"Specimen_ID": "Lab No", "Sample_Kind": "Type", "Representative_Sequence_ID": "Genome file ID",
               "Collection_Date": "Taken", "Received_Date": "Arrived", "Location_Name": "Clinic",
               "Sequenced": "Seq done", "Genome_QC_Status": "QC", "Genome_QC_Rule": "QC basis",
               "Genotype": "Lineage call", "Typing_Scheme": "Call scheme", "Typing_Version": "Call scheme ver",
               "Snapshot_Date": "As of"}
ALIAS_HEADERS = {"Specimen_ID": "Specimen", "Sample_Kind": "Specimen Kind", "Collection_Date": "Date Collected",
                 "Received_Date": "Date Received", "Location_Name": "Site", "Genome_QC_Status": "Genome QC",
                 "Genome_QC_Rule": "QC Rule", "Typing_Scheme": "Typing Method"}
EXPECTED_CARDS = {"Specimens received": "11", "Specimens sequenced": "7", "Usable representative genomes": "5",
                  "Genome recovery": "71.4%"}
EXPECTED_COMPOSITION = {"Group Kappa": ("3", "5"), "Cluster 72": ("1", "5"), "Unassigned": ("1", "5")}


def columns_of(matches):
    return {match["field"]: match["column"] for match in matches}


class MapRegisterTest(unittest.TestCase):
    def test_exact_names_then_aliases_then_the_users_choice(self):
        headers = ["specimen id", "Specimen Kind", "Site", "Lab QC", "Internal note"]
        matches, unused = map_register(headers)
        found = columns_of(matches)
        self.assertEqual((found["Specimen_ID"], found["Sample_Kind"], found["Location_Name"]),
                         ("specimen id", "Specimen Kind", "Site"))
        self.assertIsNone(found["Genome_QC_Status"])  # "Lab QC" is not a documented alias: never guessed
        self.assertEqual(unused, ["Lab QC", "Internal note"])
        evidence = {match["field"]: match["evidence"] for match in matches}
        self.assertIn("documented alias", evidence["Sample_Kind"])
        chosen, unused = map_register(headers, {"Genome_QC_Status": "Lab QC"})
        self.assertEqual(columns_of(chosen)["Genome_QC_Status"], "Lab QC")
        self.assertIn("chosen by the user", {m["field"]: m["evidence"] for m in chosen}["Genome_QC_Status"])
        self.assertEqual(unused, ["Internal note"])
        self.assertEqual(mapping_problems(chosen), [])

    def test_the_result_has_the_shape_the_review_reads(self):
        matches, _ = map_register(COLUMNS)
        self.assertEqual([match["field"] for match in matches], COLUMNS)
        for match in matches:
            self.assertLessEqual({"field", "required", "purpose", "candidates", "column", "status", "evidence"},
                                 set(match))
            self.assertEqual(match["status"], "matched")
        self.assertEqual([match["field"] for match in matches if match["required"]], ["Specimen_ID", "Sample_Kind"])

    def test_two_headers_for_one_field_need_a_choice(self):
        matches, _ = map_register(["Specimen_ID", "Sample_Kind", "Sequenced", "SEQUENCED"])
        problems = mapping_problems(matches)
        self.assertEqual(len(problems), 1)
        self.assertIn("'Sequenced', 'SEQUENCED'", problems[0])
        resolved, unused = map_register(["Specimen_ID", "Sample_Kind", "Sequenced", "SEQUENCED"],
                                        {"Sequenced": "SEQUENCED"})
        self.assertEqual(columns_of(resolved)["Sequenced"], "SEQUENCED")
        self.assertEqual(unused, ["Sequenced"])  # reported as not read, never read silently
        dropped, _ = map_register(["Specimen_ID", "Sample_Kind", "Sequenced", "SEQUENCED"], {"Sequenced": NOT_USED})
        self.assertEqual(mapping_problems(dropped), [])
        self.assertIsNone(columns_of(dropped)["Sequenced"])

    def test_one_column_cannot_supply_two_fields(self):
        matches, _ = map_register(["Lab No", "Type"], {"Specimen_ID": "Lab No", "Sample_Kind": "Lab No"})
        self.assertTrue(any("chosen for both Specimen_ID and Sample_Kind" in text for text in mapping_problems(matches)))

    def test_missing_required_fields_ask_for_a_column(self):
        matches, _ = map_register(["Lab No", "Type"])
        self.assertEqual(mapping_problems(matches), ["Choose the column for Specimen_ID.",
                                                     "Choose the column for Sample_Kind."])

    def test_exact_duplicate_headers_are_refused_until_one_is_chosen(self):
        text = "Specimen_ID,Sample_Kind,Sequenced,Sequenced\nA-1,individual,yes,no\n"
        parsed = parse_text(text)
        self.assertIsNone(parsed["table"])
        self.assertIn("'Sequenced (column 3)', 'Sequenced (column 4)'", " ".join(parsed["problems"]))
        near = parse_text("Specimen_ID,Sample_Kind,Sequenced,sequenced\nA-1,individual,yes,no\n")
        self.assertIsNone(near["table"])
        self.assertIn("More than one column matches Sequenced", " ".join(near["problems"]))

    def test_recognition_rules(self):
        self.assertTrue(has_register_keys(["Specimen_ID", "Sample_Kind", "Collection_Date"]))
        self.assertTrue(has_register_keys(["Specimen", "Specimen Kind"]))  # documented aliases
        self.assertFalse(has_register_keys(["Sample_ID", "Specimen_ID", "Collection_Date"]))  # pooled metadata
        self.assertFalse(has_register_keys(["Lab No", "Type"]))
        self.assertFalse(looks_like_register(["Specimen_ID", "Sample_Kind"]))  # its meaning is unchanged

    def test_the_parse_records_the_mapping_and_the_unused_columns(self):
        parsed = parse_text(with_column(with_headers(COHORT, {"Location_Name": "Site"}), "Freezer", "B2"))
        self.assertEqual(parsed["problems"], [])
        self.assertEqual(parsed["mapping"]["Location_Name"], "Site")
        self.assertEqual(parsed["ignored_columns"], ["Freezer"])
        self.assertIn("Freezer", parsed["original_headers"])
        self.assertTrue(any("Freezer" in text for text in parsed["warnings"]))

    def test_spreadsheet_date_cells_are_dates_and_other_times_are_refused(self):
        midnight = parse_text(edited(COHORT, {"KX-0102": {"Collection_Date": "2027-02-03 00:00:00"}}))
        self.assertEqual(midnight["problems"], [])
        row = midnight["table"][midnight["table"]["Specimen_ID"].eq("KX-0102")].iloc[0]
        self.assertEqual(row["Collection_Date"], "2027-02-03")
        self.assertTrue(any("spreadsheet date cell" in text for text in midnight["notes"]))
        timed = parse_text(edited(COHORT, {"KX-0102": {"Collection_Date": "2027-02-03 14:30:00"}}))
        self.assertIsNone(timed["table"])
        self.assertIn("time of day is not accepted", " ".join(timed["problems"]))

    def test_template_and_field_guide_come_from_the_parser_columns(self):
        self.assertEqual([name for name, _, _ in FIELD_GUIDE], COLUMNS)
        self.assertEqual(blank_template().strip().split(","), COLUMNS)
        stored = (ROOT / "examples" / "surveillance" / "surveillance_register_template.csv").read_text()
        self.assertEqual(stored.strip(), blank_template().strip())  # the checked-in copy stays equal
        client = app.test_client()
        served = client.get("/examples/surveillance_register_template.csv")
        self.assertEqual(served.get_data(as_text=True), blank_template())
        page = client.get("/").get_data(as_text=True)
        guide = page[page.index('id="register-fields"'):]
        for name in COLUMNS:
            self.assertIn(f"<code>{name}</code>", guide[:6000])
        # The aliases the review calls "documented" are listed here, from the parser's own list.
        self.assertEqual(set(ALIASES), set(COLUMNS))
        for names in ALIASES.values():
            self.assertIn("Also read from a header named: " + ", ".join(names) + ".", guide[:6000])
        self.assertIn("or choose “Surveillance sample register” for it in the review", page)
        self.assertIn("Required: Specimen_ID and Sample_Kind;", page)
        self.assertNotIn("plus Sequenced or Genome_QC_Status", page)  # the recognition rule is not a requirement
        self.assertNotIn("8 individual and 2 pooled", page)  # no fixture totals in the page text


def reviewed(files):
    """Inspect and review files with the application's own functions: [(text or bytes, name)] -> review."""

    with tempfile.TemporaryDirectory() as folder:
        staged, inspections = {}, []
        for index, (content, name) in enumerate(files):
            path = Path(folder) / f"file_{index}{Path(name).suffix}"
            path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
            staged[index] = path
            inspections.append(inspect_file(path, name))
        suggest_roles(inspections)
        return review_dataset(staged, inspections, {}, {}, {}), inspections


class FormatEquivalenceTest(unittest.TestCase):
    """CSV, TSV, XLSX (with real date cells) and alias headers reach the same normalized register."""

    def overview_rows(self, register):
        table = overview_table(build_overview(NO_RUN, register, analysis_time="fixed"))
        return table[~table["Metric"].isin(["Report made", "Register columns"])].reset_index(drop=True)

    def test_equivalent_files_give_the_same_register_and_overview(self):
        variants = {"accessions.csv": COHORT, "accessions.tsv": as_tsv(COHORT),
                    "accessions.xlsx": as_xlsx(COHORT, date_cells=True),
                    "accessions_alias.csv": with_headers(COHORT, ALIAS_HEADERS)}
        tables, overviews = {}, {}
        for name, content in variants.items():
            review, inspections = reviewed([(content, name), (REFERENCE_FASTA, "ref.fasta")])
            self.assertEqual(inspections[0]["candidates"], ["register"], name)
            register = review["register"]
            self.assertEqual(register["problems"], [], name)
            tables[name] = register["table"][COLUMNS]
            overviews[name] = self.overview_rows(register)
        first = tables["accessions.csv"]
        self.assertIn("000417", list(first["Specimen_ID"]))  # the leading zeros survive
        for name in variants:
            self.assertTrue(tables[name].equals(first), name)
            self.assertTrue(overviews[name].equals(overviews["accessions.csv"]), name)

    def test_the_workbook_keeps_a_numeric_looking_id_as_text(self):
        review, inspections = reviewed([(as_xlsx(COHORT), "accessions.xlsx"), (REFERENCE_FASTA, "ref.fasta")])
        self.assertIn("000417", inspections[0]["ids"])
        self.assertTrue(any("spreadsheet date cell" in text for text in review["warnings"]))


class RegisterRouteTest(RouteCase):
    """The register in the real routes: recognition, the mapping selects, and what the run then uses."""

    def test_early_stage_register_is_recognized_and_counted_as_registered(self):
        early = to_csv(table_of(COHORT)[["Specimen_ID", "Sample_Kind", "Collection_Date", "Location_Name"]])
        for register_field in (False, True):  # recognized on its own, and through the register field
            scientific = [upload(POOLED_CALLS, "pool_calls.csv"), upload(REFERENCE_FASTA, "ref_backbone.fasta")]
            if register_field:
                review = self.review(scientific, file_register=[upload(early, "intake_list.csv")])
            else:
                review = self.review([upload(early, "intake_list.csv")] + scientific)
            self.assert_ready(review)
            self.assertIn("early-stage surveillance sample register", flat(review))
            self.assertIn("11 specimen rows", review)
            self.assertNotIn("do not match any supported table", review)
        page = self.run_analysis(review)
        block = overview_block(page)
        self.assertIn("Specimens registered 11", block)
        self.assertNotIn("Specimens received", block)  # no receipt dates: 'received' is not claimed
        # Missing is not zero (review finding numbers-4): without a Sequenced column no count is claimed.
        self.assertIn("Specimens sequenced Not available", block)
        self.assertIn("the sequencing status was not provided (unknown for all 11 specimens)", block)
        recovery = block[block.index("Genome recovery"):]
        self.assertTrue(recovery.startswith("Genome recovery Not available"))
        self.assertNotIn("0.0%", block)

    def test_v_a1_a_register_alone_is_ready_and_planned_as_overview_only(self):
        # Rule V-A1 (2026-12-07): this test replaces "a register alone names the next step and is not planned to
        # run"; the refusal became the note below, and the run gives the Surveillance overview only.
        review = self.review([upload(COHORT, "lab_accessions_feb.csv")])
        text = flat(review)
        self.assert_ready(review)
        self.assertEqual(text.count(REGISTER_ALONE_NOTE.format(name="lab_accessions_feb.csv")), 1)  # one note
        # Repair review S-2: the next step is said by the note (above), not again in the recognized line, and the
        # list of what will run names the overview.
        self.assertIn("1 file recognized as surveillance sample register only .", text)  # flat() spaces the tag
        self.assertNotIn("for the detailed analyses)", text)
        readiness = review[review.index('id="analysis-readiness"'):review.index('id="readiness-details"')]
        self.assertIn("<li>Surveillance overview from the sample register</li>", readiness)
        self.assertNotIn("None with these files yet", review)
        self.assertNotIn("cannot be analyzed", text)
        self.assertNotIn("disabled>Run analysis", review)
        row = re.search(r"<td>Surveillance overview from the sample register</td><td><span[^>]*>([^<]+)</span>"
                        r"</td><td>([^<]+)</td><td>([^<]+)</td>", review)
        self.assertEqual(row.groups(), ("Will run", "A valid surveillance sample register",
                                        "11 registered specimen(s); the detailed analyses need sequences or a "
                                        "pooled variant table"))

    def test_v_a1_the_saved_study_pointer_is_under_the_ready_text_only_when_saved_studies_are_on(self):
        with patch("study_views.enabled", return_value=(False, "switched off for this test")):
            without = self.review([upload(COHORT, "lab_accessions_feb.csv")])
        # FIX_PLAN_2 E9: switched off, the review names no saved study and links to none.
        self.assert_ready(without)
        self.assertNotIn("saved study", flat(without))
        self.assertNotIn('href="/studies/"', without)  # no link to a feature that is switched off
        self.assertNotIn('id="register-only"', without)
        with patch("study_views.enabled", return_value=(True, None)):
            enabled = self.review([upload(COHORT, "lab_accessions_feb.csv")])
        self.assert_ready(enabled)
        status = enabled[enabled.index('id="review-status"'):enabled.index('id="review-status"') + 3000]
        pointer = re.search(r'<p class="help" id="register-only">(.*?)</p>', status, re.S)
        self.assertIsNotNone(pointer)  # inside the ready status, under "Ready to analyze"
        self.assertLess(status.index("Ready to analyze"), status.index('id="register-only"'))
        self.assertEqual(re.sub(r"\s+\.", ".", flat(pointer.group(1))).strip(),
                         "To keep these specimen records between visits, use a saved study: Open saved studies.")
        self.assertIn('<a href="/studies/">Open saved studies</a>', pointer.group(1))

    def test_a_declared_register_with_other_headers_is_mapped_reviewed_and_run(self):
        odd = with_column(with_headers(COHORT, LAB_HEADERS), "Freezer box", "B7")
        review = self.review(mode="individual", file_register=[upload(odd, "lims_export_2027w09.csv")],
                             file_fasta=[upload(GENOMES, "isolate_genomes.fasta")],
                             file_metadata=[upload(SHEET, "isolate_sheet.csv")],
                             file_reference=[upload(REFERENCE_FASTA, "ref_backbone.fasta")])
        text = flat(review)
        # The declared file is the register whatever its headers; only its two key columns are asked for.
        self.assertIn("lims_export_2027w09.csv (surveillance sample register): Choose the column for Specimen_ID.", text)
        self.assertIn("lims_export_2027w09.csv (surveillance sample register): Choose the column for Sample_Kind.", text)
        self.assertNotIn("does not fit the role", text)
        self.assertNotIn("do not match any supported table", text)
        self.assertNotIn("Missing required column", text)
        self.assertIn("disabled>Run analysis", review)
        index = re.search(r'name="map_(\d+)_Specimen_ID"', review).group(1)
        self.assertEqual(len(re.findall(rf'<select name="map_{index}_', review)), len(COLUMNS))
        choices = {f"map_{index}_{field}": header for field, header in LAB_HEADERS.items()}
        updated = self.client.post("/review", data={**form_state(review), **choices}).get_data(as_text=True)
        self.assert_ready(updated)
        self.assertIn("column 'Lab No' chosen by the user", flat(updated))
        self.assertIn("Columns of this file that no register field reads: Freezer box.", flat(updated))
        # Every choice is in the page again, so Update review and Run post the same mapping.
        state = form_state(updated)
        for field, header in LAB_HEADERS.items():
            self.assertEqual(state[f"map_{index}_{field}"], header)
        again = self.client.post("/review", data=state).get_data(as_text=True)
        self.assertEqual(form_state(again), state)
        page = self.run_analysis(again)
        block = overview_block(page)
        for text in ["Specimens received 11", "Specimens sequenced 7", "Usable representative genomes 5",
                     "Genome recovery 71.4%", "5 / 7 sequenced specimens", "Group Kappa 3 / 5 (60.0%)",
                     "Cluster 72 1 / 5 (20.0%)", "Unassigned 1 / 5 (20.0%)", "Typing coverage 80.0%",
                     "5 linked to sequences analyzed in this run", "Uploaded snapshot"]:
            self.assertIn(text, block)
        # The column mapping is listed with the register checks under "Data and methods", not in the overview.
        checks = flat(re.search(r'<details class="more" id="sv-register-checks">.*?</details>', page, re.S).group(0))
        self.assertIn("Specimen_ID from “Lab No”", checks)
        self.assertIn("Register columns not used: Freezer box.", checks)
        self.assertNotIn("Lab No", block)
        self.assertNotIn("Simulated records", block)
        table = self.overview_csv(page)
        self.assertEqual(summary_values(table), EXPECTED_CARDS)
        self.assertEqual(composition(table), EXPECTED_COMPOSITION)
        provenance = dict(zip(table.loc[table["Record_Type"].eq("provenance"), "Metric"],
                              table.loc[table["Record_Type"].eq("provenance"), "Value"]))
        self.assertIn("Specimen_ID from 'Lab No'", provenance["Register columns"])
        self.assertEqual(provenance["Register columns not used"], "Freezer box")
        stored = json.loads(self.download(page, "analysis_summary.json").data)["surveillance"]["register"]
        self.assertEqual(stored["mapping"], LAB_HEADERS)
        self.assertEqual(stored["unused_columns"], ["Freezer box"])
        self.assertEqual(stored["original_headers"], list(LAB_HEADERS.values()) + ["Freezer box"])

    def test_the_role_select_also_declares_a_register(self):
        odd = with_headers(COHORT, LAB_HEADERS)
        review = self.review(pooled_files(odd, "lims_export_2027w09.csv"))
        # Not recognized on its own: nothing is guessed, the file is left unused until the user says what it is.
        self.assertIn("The columns do not match any supported table", flat(review))
        index = re.search(r'<select name="role_(\d+)" aria-label="Correct the detected type of lims_export_2027w09.csv"',
                          review).group(1)
        self.assertEqual(form_state(review)[f"role_{index}"], "ignore")
        chosen = self.client.post("/review", data={**form_state(review), f"role_{index}": "register"}).get_data(as_text=True)
        text = flat(chosen)
        self.assertIn("Choose the column for Specimen_ID.", text)
        self.assertNotIn("does not fit the role", text)
        self.assertNotIn("do not match any supported table", text)
        self.assertEqual(form_state(chosen)[f"role_{index}"], "register")  # the role is posted again by Run
        self.assertIn("You chose to read this file as the surveillance sample register", text)
        self.assertNotIn("No supported role matched", text)  # the file details no longer contradict the choice
        choices = {f"map_{index}_{field}": header for field, header in LAB_HEADERS.items()}
        mapped = self.client.post("/review", data={**form_state(chosen), **choices}).get_data(as_text=True)
        self.assert_ready(mapped)
        table = self.overview_csv(self.run_analysis(mapped))  # the run uses the role and the columns chosen here
        self.assertEqual(summary_values(table), EXPECTED_CARDS)
        self.assertEqual(composition(table), EXPECTED_COMPOSITION)

    def test_a_file_put_in_the_register_field_says_what_else_it_looks_like(self):
        # A variant table in the register field is read as the register because the user said so; the review
        # says what its content looks like, so a file in the wrong field is noticed, and Run stays disabled.
        review = self.review(mode="pooled", file_register=[upload(POOLED_CALLS, "pool_calls.csv")],
                             file_reference=[upload(REFERENCE_FASTA, "ref_backbone.fasta")])
        text = flat(review)
        self.assertIn("so it is read as the register whatever its headers", text)
        self.assertIn("(Its content also fits: ", text)
        self.assertNotIn("does not fit the role", text)
        self.assertIn("disabled>Run analysis", review)

    def test_alias_headers_are_recognized_without_a_choice(self):
        review = self.review(pooled_files(with_headers(COHORT, ALIAS_HEADERS), "accessions_alias.csv"))
        self.assert_ready(review)
        self.assertIn("header 'Specimen Kind' is a documented alias of Sample_Kind", flat(review))
        # This register has its outcome columns (Sequenced, and Genome_QC_Status as "Genome QC"): not early-stage.
        self.assertIn("Recognized a surveillance sample register (Specimen_ID, Sample_Kind, and laboratory outcome "
                      "columns)", flat(review))
        self.assertNotIn("early-stage", flat(review))
        table = self.overview_csv(self.run_analysis(review))
        self.assertEqual(summary_values(table), EXPECTED_CARDS)
        self.assertEqual(composition(table), EXPECTED_COMPOSITION)

    def test_ambiguous_and_duplicate_headers_block_the_run_until_chosen(self):
        doubled = with_column(COHORT, "SEQUENCED", "no", after="Sequenced")
        review = self.review(pooled_files(doubled, "accessions_two_status.csv"))
        self.assertIn("More than one column matches Sequenced ('Sequenced', 'SEQUENCED'); choose which one to use.",
                      flat(review))
        self.assertIn("disabled>Run analysis", review)
        index = re.search(r'name="map_(\d+)_Sequenced"', review).group(1)
        fixed = self.client.post("/review", data={**form_state(review), f"map_{index}_Sequenced": "Sequenced"})
        fixed = fixed.get_data(as_text=True)
        self.assert_ready(fixed)
        self.assertIn("Columns of this file that no register field reads: SEQUENCED.", flat(fixed))
        page = self.run_analysis(fixed)
        self.assertEqual(summary_values(self.overview_csv(page))["Specimens sequenced"], "7")
        # The import record of the run keeps the decision and the column that was not read.
        record = pd.read_csv(io.BytesIO(self.download(page, "import_provenance.csv").data), dtype=str,
                             keep_default_na=False)
        # FIX_PLAN_2 E10: only the pooled variant table is a "long table"; the register and FASTA say what they are.
        layouts = record.groupby("File")["Layout"].agg(set).to_dict()
        self.assertEqual(layouts["accessions_two_status.csv"], {"Surveillance sample register: one row per specimen"})
        self.assertEqual(layouts["pool_calls.csv"], {"Long table: one row per sample and variant"})
        self.assertNotIn("Long table: one row per sample and variant", layouts["ref_backbone.fasta"])
        record = record[record["File"].eq("accessions_two_status.csv")]
        chosen = record[record["Item"].eq("Sequenced")].iloc[0]
        self.assertEqual((chosen["Source"], chosen["Decided_By"]), ("column 'Sequenced'", "User"))
        unused = record[record["Item"].eq("Column not used")]
        self.assertEqual(list(unused["Source"]), ["column 'SEQUENCED'"])
        self.assertEqual(len(record[record["Item"].eq("Specimen_ID")]), 1)
        exact = with_column(COHORT, "Sequenced", "no", after="Sequenced")  # the same header twice
        review = self.review(pooled_files(exact, "accessions_repeat.csv"))
        self.assertIn("'Sequenced (column 7)', 'Sequenced (column 8)'", flat(review))
        self.assertIn("disabled>Run analysis", review)

    def test_a_workbook_with_date_cells_runs_like_the_csv(self):
        review = self.review(pooled_files(as_xlsx(COHORT), "accessions_feb.xlsx"))
        self.assert_ready(review)
        self.assertIn("000417", review)  # the text ID with leading zeros, as typed
        table = self.overview_csv(self.run_analysis(review))
        self.assertEqual(summary_values(table), EXPECTED_CARDS)
        weeks = table[table["Record_Type"].eq("genotype_by_collection_week")]
        self.assertEqual(sorted(set(weeks["Period_Start"])), ["2027-02-01", "2027-02-08", "2027-02-15"])

    def test_a_mapping_profile_with_a_register_loads_again(self):
        odd = with_headers(COHORT, LAB_HEADERS)
        review = self.review(mode="pooled", file_register=[upload(odd, "lims_export.csv")],
                             file_snv=[upload(POOLED_CALLS, "pool_calls.csv")],
                             file_reference=[upload(REFERENCE_FASTA, "ref_backbone.fasta")])
        index = re.search(r'name="map_(\d+)_Specimen_ID"', review).group(1)
        choices = {f"map_{index}_{field}": header for field, header in LAB_HEADERS.items()}
        response = self.client.post("/review/profile", data={**form_state(review), **choices})
        self.assertEqual(response.status_code, 200)
        profile = read_profile(response.data)  # the saved profile passes its own validation
        entry = next(item for item in profile["files"] if item["role"] == "register")
        self.assertEqual(entry["fields"], LAB_HEADERS)
        self.assertNotIn("KX-0102", response.get_data(as_text=True))  # a profile holds no records
        fresh = self.review(pooled_files(odd, "lims_export_next_week.csv"))  # the same format, auto-detected
        applied = self.client.post("/review", data={**form_state(fresh),
                                                    "mapping_profile": (io.BytesIO(response.data), "profile.json")},
                                   content_type="multipart/form-data").get_data(as_text=True)
        self.assertIn("(register) applied to lims_export_next_week.csv", flat(applied))
        self.assert_ready(applied)
        self.assertEqual(summary_values(self.overview_csv(self.run_analysis(applied))), EXPECTED_CARDS)

    def test_a_column_left_out_on_purpose_stays_left_out_when_the_profile_is_reused(self):
        review = self.review(pooled_files(COHORT, "lab_accessions_feb.csv"))
        index = re.search(r'name="map_(\d+)_Genotype"', review).group(1)
        dropped = {**form_state(review), f"map_{index}_Genotype": NOT_USED, f"map_{index}_Typing_Scheme": NOT_USED,
                   f"map_{index}_Typing_Version": NOT_USED}
        updated = self.client.post("/review", data=dropped).get_data(as_text=True)
        self.assert_ready(updated)
        self.assertEqual(form_state(updated)[f"map_{index}_Genotype"], NOT_USED)  # posted again by Run
        self.assertIn("Columns of this file that no register field reads: Genotype, Typing_Scheme, Typing_Version.",
                      flat(updated))
        response = self.client.post("/review/profile", data=form_state(updated))
        entry = next(item for item in read_profile(response.data)["files"] if item["role"] == "register")
        self.assertEqual((entry["fields"]["Genotype"], entry["fields"]["Specimen_ID"]), (NOT_USED, "Specimen_ID"))
        fresh = self.review(pooled_files(COHORT, "lab_accessions_mar.csv"))
        applied = self.client.post("/review", data={**form_state(fresh),
                                                    "mapping_profile": (io.BytesIO(response.data), "profile.json")},
                                   content_type="multipart/form-data").get_data(as_text=True)
        self.assertIn("(register) applied to lab_accessions_mar.csv", flat(applied))
        self.assertEqual(form_state(applied)[f"map_{index}_Genotype"], NOT_USED)
        table = self.overview_csv(self.run_analysis(applied))
        self.assertEqual(summary_values(table), EXPECTED_CARDS)  # the cards do not depend on the genotype columns
        self.assertEqual(list(table.loc[table["Record_Type"].eq("genotype_composition"), "Value"]), ["Not available"])

    def test_an_invalid_mapped_register_names_its_rows_and_only_the_register(self):
        bad = with_headers(edited(COHORT, {"KX-0103": {"Sequenced": "perhaps"}}), ALIAS_HEADERS)
        review = self.review(pooled_files(bad, "accessions_alias.csv"))
        self.assertIn("accessions_alias.csv (surveillance sample register): Sequenced must be one of", flat(review))
        self.assertIn("disabled>Run analysis", review)
        row = re.search(r"<td>Surveillance overview from the sample register</td><td><span[^>]*>([^<]+)</span>", review)
        self.assertEqual(row.group(1), "Unavailable")

    def test_individual_route_matches_the_cohort_through_auto_detect(self):
        review = self.review(cohort_files())
        self.assert_ready(review)
        self.assertIn("Surveillance overview from the sample register", review)
        table = self.overview_csv(self.run_analysis(review))
        self.assertEqual(summary_values(table), EXPECTED_CARDS)
        self.assertEqual(composition(table), EXPECTED_COMPOSITION)


# Rule V-A1 ("a valid register alone is analyzed in the one-off flow", 2026-12-07) and the honest page of a run
# without detailed inputs. The synthetic register has 10 specimens: 8 individual (8 received, 6 sequenced, 4 usable,
# recovery 4/6 = 66.7%) and 2 pooled; these numbers are written here from the file, not from the application.
SYNTHETIC_REGISTER = (ROOT / "examples" / "surveillance" / "synthetic_surveillance_register.csv").read_text(
    encoding="utf-8")
INTEGRATED = ROOT / "examples" / "integrated"
SYNTHETIC_REFERENCE = (INTEGRATED / "synthetic_reference.fasta").read_text(encoding="utf-8")
SYNTHETIC_CARDS = {"Specimens received": "8", "Specimens sequenced": "6", "Usable representative genomes": "4",
                   "Genome recovery": "66.7%"}
REGISTER_ALONE_NOTE = ("{name} (surveillance sample register): This register alone gives the Surveillance overview "
                       "only (specimen cards and charts). Add individual sequences with their metadata, or a pooled "
                       "variant table, for the detailed analyses.")
REFERENCE_NOT_USED = ("The reference genome {name} is checked but not used by any analysis without individual "
                      "sequences or a pooled variant table.")  # "checked": repair rules S-6
NO_MATCHING = ("Not applicable", "No sample metadata or variant table was supplied.")  # analysis_plan, 'matching'
NO_DETAILED_NOTE = ("No detailed analysis has run for these data yet: the numbers are the laboratory's own records. "
                    "Individual sequences with their metadata, or pooled variant files, enable the detailed analyses.")


def heading(page):
    found = re.search(r'<h2 id="overview-title">(.*?)</h2>', page, re.S)
    return flat(found.group(1)).strip() if found else None


def data_line(page):
    found = re.search(r'id="sv-data-line">(.*?)</p>', page, re.S)
    return flat(found.group(1)).strip() if found else None


def problems_of(page):
    return [flat(item).strip() for item in re.findall(r"<li>(.*?)</li>",
                                                     "".join(re.findall(r'<ul class="problems">(.*?)</ul>', page, re.S)),
                                                     re.S)]


class RegisterAloneTest(RouteCase):
    """Rule V-A1: a valid register and nothing that would be silently unused is ready, and runs as the overview."""

    def overview_only_page(self, review):
        """The checks every overview-only results page passes (the register-alone page of step 1)."""

        self.assert_ready(review)
        page = self.run_analysis(review)
        self.assertEqual(heading(page), "Surveillance sample register Overview only")
        self.assertNotIn("Individual Pathogen Sequences", page)
        block = overview_block(page)
        for text in ["Specimens received 8", "Specimens sequenced 6", "Usable representative genomes 4",
                     "Genome recovery 66.7%", "4 / 6 sequenced specimens", "Genotype A 2 / 4 (50.0%)",
                     "Genotype B 1 / 4 (25.0%)", "Unassigned 1 / 4 (25.0%)",
                     "linkage to sequences appears after a detailed analysis",
                     "Links to a pooled analysis appear after a detailed analysis has run."]:
            self.assertIn(text, block)
        self.assertIn("sv-bars", page)  # the genotype bars
        for chart in ["Sequencing outcomes by week received", "Genotype composition by week of collection"]:
            self.assertRegex(page, r'<img[^>]*alt="' + chart)  # both overview images
        self.assertEqual(flat(page).count(NO_DETAILED_NOTE), 1)  # the one next-step sentence (critique S1)
        for absent in ["0 linked", "match a sequence analyzed", 'id="run-counts"', "Records analyzed in this run",
                       'id="main-findings"', "From the detailed analysis of the files in this run",
                       'id="unavailable-analyses"', "Unavailable analyses", "detailed sections below"]:
            self.assertNotIn(absent, page)
        if 'id="count-definitions"' in page:  # repair browser S3: never a disclosure that opens to nothing
            start = page.index('id="count-definitions"')
            body = flat(page[start:page.index("</details>", start)]).replace("Counts and their definitions", "")
            self.assertNotEqual(body.strip(' ">'), "")
        self.assertIn("Important limitations", page)  # the limitations stay
        self.assert_no_matching_claimed(page)
        self.assertEqual(data_line(page), "Uploaded snapshot · Uploaded register: 10 specimen(s) (8 individual, 2 "
                                          "pooled) · Whole register (no filter) · Register snapshot 2026-03-30 · "
                                          "Temporary analysis: results stay about 10 minutes")
        table = self.overview_csv(page)  # surveillance_overview.csv is downloadable
        self.assertEqual(summary_values(table), SYNTHETIC_CARDS)
        self.assertEqual(list(table.loc[table["Metric"].eq("Scope"), "Value"]),
                         ["Uploaded register: 10 specimen(s) (8 individual, 2 pooled)"])
        return page

    def assert_no_matching_claimed(self, page):
        """No sample metadata were uploaded: the plan says the matching step did not apply (repair rules M-1)."""

        self.assertIn(NO_MATCHING[1], flat(page))  # Data and methods, 'Executed: pipeline stages in order'
        self.assertNotIn("Metadata were in the main table", page)
        link = re.search(r'/results/[A-Za-z0-9_-]+/analysis_plan\.csv', page).group(0)
        plan = pd.read_csv(io.BytesIO(self.client.get(link).data), dtype=str, keep_default_na=False)
        row = plan[plan["Module"].eq("matching")].iloc[0]
        self.assertEqual((row["Status"], row["Detail"]), NO_MATCHING)

    def test_v_a1_a_register_alone_in_the_auto_detect_box_gives_the_overview(self):
        review = self.review([upload(SYNTHETIC_REGISTER, "lab.csv")])
        self.assertIn(REGISTER_ALONE_NOTE.format(name="lab.csv"), flat(review))
        page = self.overview_only_page(review)
        self.assertNotIn('id="count-definitions"', page)  # nothing to define (with a reference it names it)

    def test_v_a1_a_register_alone_in_the_register_field_gives_the_overview(self):
        review = self.review(file_register=[upload(SYNTHETIC_REGISTER, "lab.csv")])
        self.assertIn(REGISTER_ALONE_NOTE.format(name="lab.csv"), flat(review))
        self.overview_only_page(review)

    def test_v_a1_a_register_with_a_reference_gives_the_same_page_and_names_the_reference_as_not_used(self):
        review = self.review([upload(SYNTHETIC_REGISTER, "lab.csv"), upload(SYNTHETIC_REFERENCE, "ref.fasta")])
        self.assertIn(REGISTER_ALONE_NOTE.format(name="lab.csv") + " " + REFERENCE_NOT_USED.format(name="ref.fasta"),
                      flat(review))
        self.overview_only_page(review)

    def test_v_a1_the_report_pdf_names_the_register(self):
        page = self.run_analysis(self.review([upload(SYNTHETIC_REGISTER, "lab.csv")]))
        from genomics import report_exports
        written, real = [], report_exports.Page.write

        def capture(pdf_page, text, *args, **options):
            written.append(str(text))
            return real(pdf_page, text, *args, **options)

        name = re.search(r'href="/results/[^/]+/([^"]+\.pdf)"[^>]*data-label="report"', page).group(1)
        with patch.object(report_exports.Page, "write", capture):
            self.assertEqual(self.download(page, name).status_code, 200)
        self.assertIn("Surveillance sample register · Overview only", written)
        self.assertFalse(any("Unavailable or limited analyses" in text for text in written))
        # Repair rules S-5: no empty headings (the results page has no findings column either).
        for empty in ["Executive summary", "Main findings"]:
            self.assertNotIn(empty, written)
        self.assertIn("Important limitations", written)

    def test_v_a1_files_that_need_a_partner_keep_the_review_not_ready_and_are_named(self):
        # Ruling (a): every mix of a register with a file that needs a partner stays not ready, names the file, and
        # plans no overview (repair F2 and review S-3 added annotation, profiles, pooled metadata, masked sites;
        # rules S-2 added the two mixes with a reference that were ready before V-A1, deviation D1).
        base_counts = (INTEGRATED / "synthetic_pooled_base_counts.csv").read_text(encoding="utf-8")
        genbank = (ROOT / "examples" / "annotation" / "NC_045512.2.gb").read_text(encoding="utf-8")
        profiles = (INTEGRATED / "synthetic_variant_signatures.csv").read_text(encoding="utf-8")
        pooled_metadata = "Sample_ID,Collection_Date,Location_Name,Genome_Coverage_Percent\nWW1,2026-03-02,Site A,95\n"
        masked = "Reference_ID,Position,Reason\nSYNREF.1,5,homoplasic\n"
        either = "individual sequences or a pooled variant table."
        reference = [upload(SYNTHETIC_REFERENCE, "ref.fasta")]
        mixes = {  # label: (files for the automatic box, other upload fields, the problem's start)
            "sample metadata only": ([upload(SHEET, "meta.csv")], {},
                                     "meta.csv (Individual-sequence metadata) is not used without individual "
                                     "sequences (FASTA)."),
            "per-position table only": ([upload(base_counts, "counts.csv")], {},
                                        "counts.csv (Per-position depth or A/C/G/T counts) is not used without a "
                                        "pooled variant table."),
            "reference and sample metadata": (reference + [upload(SHEET, "meta.csv")], {},
                                              "meta.csv (Individual-sequence metadata) is not used without "
                                              "individual sequences (FASTA)."),
            "annotation": ([upload(genbank, "ann.gb")], {},
                           "ann.gb (Genome annotation (GenBank or GFF3) for coding consequences) is not used without "
                           + either),
            "variant profiles": ([upload(profiles, "sigs.csv")], {},
                                 "sigs.csv (Documented variant profiles (annotation)) is not used without " + either),
            "pooled-sample metadata": ([], {"file_pooled_metadata": [upload(pooled_metadata, "pm.csv")]},
                                       "pm.csv (Pooled-sample metadata) is not used without a pooled variant table."),
            "masked sites": ([], {"file_masked_sites": [upload(masked, "mask.csv")]},
                             "mask.csv (Masked problematic sites (quality control)) is not used without " + either),
            "reference and annotation": (reference + [upload(genbank, "ann.gb")], {},
                                         "ann.gb (Genome annotation (GenBank or GFF3) for coding consequences) is "
                                         "not used without " + either),
            "reference and variant profiles": (reference + [upload(profiles, "sigs.csv")], {},
                                               "sigs.csv (Documented variant profiles (annotation)) is not used "
                                               "without " + either),
        }
        for label, (others, fields, expected) in mixes.items():
            review = self.review([upload(SYNTHETIC_REGISTER, "lab.csv")] + others, **fields)
            self.assertNotIn("Ready to analyze", review, label)
            self.assertIn("disabled>Run analysis", review, label)
            found = problems_of(review)
            self.assertTrue(any(item.startswith(expected) for item in found), (label, found))
            self.assertNotIn(REGISTER_ALONE_NOTE.format(name="lab.csv"), flat(review), label)
            row = re.search(r"<td>Surveillance overview from the sample register</td><td><span[^>]*>([^<]+)</span>"
                            r"</td><td>[^<]+</td><td>([^<]+)</td>", review)
            self.assertEqual(row.groups(), ("Unavailable", "Fix the problems listed above: some files need a partner "
                                                           "file"), label)

    def test_v_a1_an_unrecognized_or_refused_file_beside_a_register_is_named_as_not_used(self):
        # Repair rules S-1 (pinned; the coordinator is asked to confirm): a table the app does not recognize, or a
        # file it cannot read, is never analyzed in any run; the files table names it ('Not used' with its reason,
        # or 'Not accepted'), as it does beside sequences or a variant table. So the register alone still runs.
        unrecognized = "colour,size\nred,3\nblue,4\n"
        for label, other in [("unrecognized table", upload(unrecognized, "junk.csv")),
                             ("unreadable file", upload(b"\x00\x01\x02\xff\xfe binary", "junk.csv"))]:
            review = self.review([upload(SYNTHETIC_REGISTER, "lab.csv"), other])
            self.assert_ready(review)
            files = review[review.index("<h3>Files recognized</h3>"):]
            row = files[files.index("<strong>junk.csv</strong>"):files.index("</tr>", files.index("junk.csv"))]
            self.assertTrue('value="ignore" selected' in row or "Not accepted" in row, (label, flat(row)))
            self.assertEqual(heading(self.run_analysis(review)), "Surveillance sample register Overview only", label)

    def test_v_a1_a_file_set_to_not_used_does_not_count(self):
        review = self.review([upload(SYNTHETIC_REGISTER, "lab.csv"), upload(SHEET, "meta.csv")])
        index = re.search(r'<select name="role_(\d+)" aria-label="Correct the detected type of meta.csv"',
                          review).group(1)
        ignored = self.client.post("/review", data={**form_state(review), f"role_{index}": "ignore"})
        self.overview_only_page(ignored.get_data(as_text=True))

    def test_v_a1_two_registers_get_the_one_register_problem_and_no_overview_note(self):
        # Repair rules S-4: the note is for exactly one register in use.
        review = self.review([upload(SYNTHETIC_REGISTER, "lab.csv")],
                             file_register=[upload(SYNTHETIC_REGISTER, "lab2.csv")])
        self.assertIn("disabled>Run analysis", review)
        self.assertTrue(any(item.startswith("2 files were assigned to") for item in problems_of(review)),
                        problems_of(review))
        self.assertNotIn("This register alone gives the Surveillance overview only", flat(review))

    def test_v_a1_a_metadata_upload_without_a_register_stays_not_ready(self):
        review = self.review([upload(SHEET, "meta.csv")])
        self.assertNotIn("Ready to analyze", review)
        self.assertIn("disabled>Run analysis", review)

    def test_v_a1_an_invalid_register_alone_still_blocks_with_its_own_problems(self):
        bad = edited(SYNTHETIC_REGISTER, {"SYN-SP002": {"Sequenced": "perhaps"}})
        review = self.review([upload(bad, "lab.csv")])
        self.assertIn("disabled>Run analysis", review)
        self.assertTrue(any(item.startswith("lab.csv (surveillance sample register): Sequenced must be one of")
                            for item in problems_of(review)), problems_of(review))
        self.assertNotIn(REGISTER_ALONE_NOTE.format(name="lab.csv"), flat(review))
        row = re.search(r"<td>Surveillance overview from the sample register</td><td><span[^>]*>([^<]+)</span>"
                        r"</td><td>[^<]+</td><td>([^<]+)</td>", review)
        self.assertEqual(row.groups(), ("Unavailable", "Fix the register problems listed above"))

    def test_v_a1_a_register_alone_with_enrichment_ticked_renders_without_a_preview(self):
        response = self.client.post("/review", data={"intended_mode": "auto", "enrich": "on",
                                                     "files": [upload(SYNTHETIC_REGISTER, "lab.csv")]},
                                    content_type="multipart/form-data")
        self.assertEqual(response.status_code, 200)
        review = response.get_data(as_text=True)
        self.assert_ready(review)
        self.assertNotIn("samples</strong> have collection details", review)  # no enrichment preview
        self.assertNotIn("The metadata gaps could not be listed", review)
        # Repair rules S-3 / review S-8: no publication search is offered for a register alone, only the run.
        self.assertNotIn("Find and Check Publications</button>", review)
        self.assertNotIn("Skip enrichment and run analysis", review)
        self.assertEqual(review.count(">Run analysis</button>"), 2)  # the top and the bottom action bars

    def test_v_a1_a_failed_sequence_comparison_with_a_register_returns_to_the_review(self):
        # Critique M1: only an upload with no sequences and no pooled variant table becomes overview-only. A failed
        # comparison keeps the behaviour before V-A1: the review again, the files kept (checked on that tree too).
        review = self.review(cohort_files(reference=False))
        self.assert_ready(review)
        with patch("app.run_pipeline", return_value=1):
            page = self.run_analysis(review)
        self.assertIn("Your files are still on the server", flat(page))
        self.assertIn('id="review"', page)
        self.assertIsNone(heading(page))
        self.assertNotIn("Surveillance sample register Overview only", flat(page))

    def test_v_a1_a_failed_sequence_comparison_with_a_reference_and_a_register_is_unchanged(self):
        # Ruling (b), repair F3: with a reference the run went on before V-A1 too; the page is the one read on the
        # tree before group A (the uploaded FASTA keeps the linkage wording, genomics/integrated_analysis.py).
        review = self.review(cohort_files(reference=True))
        self.assert_ready(review)
        with patch("app.run_pipeline", return_value=1):
            page = self.run_analysis(review)
        self.assertEqual(heading(page), "Individual Pathogen Sequences Completed with limitations")
        self.assertIn("0 linked", overview_block(page))
        self.assertIn("0 of 5 representative sequences are among the sequences analyzed in this run.", flat(page))
        self.assertNotIn("Overview only", page)
        self.assertNotIn(NO_MATCHING[1], flat(page))  # sample metadata were uploaded

    def test_v_a1_a_saved_study_run_is_never_shown_as_overview_only(self):
        # Deviation D2 (repair F6): a saved study whose detailed inputs are a reference alone keeps its titles.
        from genomics.result_availability import mode_and_title, register_only_run

        def run(provenance, labels):
            return {"surveillance": {"register": {"specimens": 10}, "provenance": provenance}, "input_labels": labels,
                    "analyses": [], "tables": {}, "figures": {}}

        self.assertTrue(register_only_run(run({"study": None}, {"reference": "ref.fasta"})))
        self.assertEqual(mode_and_title(run({"study": None}, {}))[:2], ("register", "Surveillance sample register"))
        for provenance, labels in [({"study": "Lab study"}, {"reference": "ref.fasta"}), ({"study": "Lab study"}, {}),
                                   ({"study": None}, {"fasta": "seqs.fasta"}), ({"study": None}, {"snv": "pool.csv"})]:
            self.assertFalse(register_only_run(run(provenance, labels)), (provenance, labels))
        self.assertNotEqual(mode_and_title(run({"study": "Lab study"}, {}))[0], "register")

    def test_a_reference_alone_without_a_register_keeps_its_heading(self):
        # The design's stated known limit (not a V-A1 change): pinned so it is not changed by accident.
        review = self.review([upload(SYNTHETIC_REFERENCE, "ref.fasta")])
        self.assert_ready(review)
        page = self.run_analysis(review)
        self.assertTrue(heading(page).startswith("Individual Pathogen Sequences"), heading(page))
        self.assertNotIn("Overview only", page)
        self.assert_no_matching_claimed(page)  # repair rules M-1: changes the same way as a register alone


class DetailedRunsUnchangedTest(RouteCase):
    """Step 1 changes only runs without detailed inputs: the examples and a pooled run keep their wording."""

    reference = "".join(SYNTHETIC_REFERENCE.splitlines()[1:])

    def summary_and_tables(self, page):
        table = self.overview_csv(page)
        summary = json.loads(self.download(page, "analysis_summary.json").data)["surveillance"]["summary"]
        return summary, table

    def test_the_integrated_and_surveillance_examples_keep_heading_data_line_and_scope(self):
        with redirect_stdout(io.StringIO()):
            integrated = self.client.post("/", data={"run_integrated_example": "1"}).get_data(as_text=True)
            review = self.client.post("/", data={"run_surveillance_example": "1"}).get_data(as_text=True)
        self.assertEqual(heading(integrated), "Individual and Pooled Data Completed with limitations")
        self.assertEqual(data_line(integrated), "Synthetic example Simulated records · Temporary analysis: results "
                                                "stay about 10 minutes")
        self.assertNotIn("surveillance_overview.csv", integrated)  # no register: no overview CSV (as before)
        example = self.run_analysis(review)
        self.assertEqual(heading(example), "Individual and Pooled Data Completed with limitations")
        scope = ("Uploaded register: 10 specimen(s) (8 individual, 2 pooled); detailed sections below use only the "
                 "files analyzed in this run")
        self.assertEqual(data_line(example), f"Synthetic example Simulated records · {scope} · Whole register (no "
                                             "filter) · Register snapshot 2026-03-30 · Temporary analysis: results "
                                             "stay about 10 minutes")
        table = self.overview_csv(example)
        self.assertEqual(list(table.loc[table["Metric"].eq("Scope"), "Value"]), [scope])

    def test_the_summary_and_counts_of_a_register_do_not_depend_on_a_pooled_table(self):
        pooled = (INTEGRATED / "synthetic_pooled_snvs.csv").read_text(encoding="utf-8")
        alone = self.run_analysis(self.review([upload(SYNTHETIC_REGISTER, "lab.csv")]))
        both = self.run_analysis(self.review([upload(SYNTHETIC_REGISTER, "lab.csv"), upload(pooled, "pool.csv"),
                                              upload(SYNTHETIC_REFERENCE, "ref.fasta")]))
        self.assertEqual(heading(both), "Pooled Pathogen Sequencing Completed with limitations")
        alone_summary, alone_table = self.summary_and_tables(alone)
        both_summary, both_table = self.summary_and_tables(both)
        # Only the linkage wording differs: nothing was analyzed, so no "0 of 6" is claimed, and the existing
        # no-detailed-analysis note (linked=False) ends the summary instead.
        linkage = " 0 of 6 representative sequences are among the sequences analyzed in this run."
        self.assertIn(linkage, both_summary)
        self.assertNotIn(NO_DETAILED_NOTE, both_summary)
        self.assertEqual(alone_summary, both_summary.replace(linkage, "") + " " + NO_DETAILED_NOTE)
        self.assertEqual(alone_summary, "Of 8 individual specimens received (snapshot 2026-03-30), 6 were sequenced "
                                        "and 4 yielded an accepted representative genome (genome recovery 4/6 = "
                                        "66.7%). Genotype A: 2 of 4 genomes (50.0%); 1 unassigned (SYNTHETIC-TYPING, "
                                        "synthetic-v1). Composition among sampled genomes, not population prevalence. "
                                        "QC and genotype outcomes are as reported by the laboratory. Pooled specimens "
                                        "in the register: 2 (1 sequenced). " + NO_DETAILED_NOTE)
        # Every counted row of the register-alone export (the provenance block names the run, not a count).
        counted = sorted(set(alone_table["Record_Type"]) - {"provenance"})
        self.assertIn("summary", counted)
        self.assertIn("genotype_composition", counted)
        columns = ["Record_Type", "Sample_Kind", "Metric", "Period_Start", "Value", "Numerator", "Denominator",
                   "Percent"]
        for record in counted:
            self.assertTrue(alone_table[alone_table["Record_Type"].eq(record)][columns].reset_index(drop=True).equals(
                both_table[both_table["Record_Type"].eq(record)][columns].reset_index(drop=True)), record)
        self.assertEqual(summary_values(alone_table), SYNTHETIC_CARDS)


# Rule V-A2 ("a table that looks like a register is never dropped silently", 2026-12-07). The scenarios (e), (f1) and
# (f5) of the visitor reading are built here from the synthetic register.
E_HEADERS = {"Specimen_ID": "Lab ID", "Sample_Kind": "Type", "Representative_Sequence_ID": "Seq name",
             "Collection_Date": "Date collected", "Received_Date": "Date received", "Location_Name": "Site",
             "Sequenced": "Sequenced?", "Genome_QC_Status": "QC result", "Genome_QC_Rule": "QC rule",
             "Genotype": "Clade", "Typing_Scheme": "Scheme", "Typing_Version": "Scheme version", "Snapshot_Date": "As of"}
HINT_END = ("Choose 'Surveillance sample register' for this file in the table below to pick its columns, or choose "
            "'Not used' to leave it out. If it is sample metadata, choose its role instead.")
# Files under examples/ and tests/fixtures/ that V-A2 names as register-like (reviewed by a person; expected none).
EXPECTED_HINTED = []
# Ruling (j), repair F4: (candidates, suggested role) of every example and fixture table, read with inspect_file and
# suggest_roles (one file at a time) on the tree before group A (2026-12-07). V-A2 must not change them.
BASELINE_RECOGNITION = {
    "examples/integrated/synthetic_individual_metadata.csv": (('metadata',), 'metadata'),
    "examples/integrated/synthetic_mixture_base_counts.csv": (('positions',), 'positions'),
    "examples/integrated/synthetic_mixture_snvs.csv": (('snv',), 'snv'),
    "examples/integrated/synthetic_mixture_truth.csv": ((), 'ignore'),
    "examples/integrated/synthetic_pooled_base_counts.csv": (('positions',), 'positions'),
    "examples/integrated/synthetic_pooled_snvs.csv": (('snv',), 'snv'),
    "examples/integrated/synthetic_replicate_base_counts.csv": (('positions',), 'positions'),
    "examples/integrated/synthetic_replicate_snvs.csv": (('snv',), 'snv'),
    "examples/integrated/synthetic_variant_signatures.csv": (('signatures',), 'signatures'),
    "examples/literature/synthetic_literature_metadata.csv": (('metadata',), 'metadata'),
    "examples/longitudinal/synthetic_longitudinal_base_counts.csv": (('positions',), 'positions'),
    "examples/longitudinal/synthetic_longitudinal_snvs.csv": (('snv',), 'snv'),
    "examples/surveillance/surveillance_register_template.csv": (('register',), 'register'),
    "examples/surveillance/synthetic_surveillance_register.csv": (('register',), 'register'),
    "examples/synthetic_environmental_measurements.csv": (('metadata', 'pooled_metadata'), None),
    "examples/synthetic_metadata.csv": (('metadata',), 'metadata'),
    "tests/fixtures/example_metadata.csv": (('metadata',), 'metadata'),
    "tests/fixtures/longitudinal_six_sites.csv": ((), 'ignore'),
    "tests/fixtures/ncbi_virus_structure_metadata.csv": (('metadata',), 'metadata'),
    "tests/fixtures/ncbi_virus_style_metadata.csv": (('metadata',), 'metadata'),
    "tests/fixtures/surveillance/contract_batch_b_register.csv": (('register',), 'register'),
    "tests/fixtures/surveillance/harbor_accessions_register.csv": (('register',), 'register'),
    "tests/fixtures/surveillance/harbor_isolate_sheet.csv": (('metadata',), 'metadata'),
    "tests/fixtures/surveillance/harbor_pooled_calls.csv": (('snv',), 'snv'),
    "tests/fixtures/surveillance/harbor_pooled_register.csv": (('register',), 'register'),
    "tests/fixtures/surveillance_contract_register.csv": (('register',), 'register'),
}


def without_column(text, name):
    return to_csv(table_of(text).drop(columns=[name]))


def role_index(page, name):
    return re.search(r'<select name="role_(\d+)" aria-label="[^"]*' + re.escape(name), page).group(1)


class RegisterHintTest(RouteCase):
    """Rule V-A2: an unrecognized table with three register fields, one of them register-only, is named."""

    def test_v_a2_renamed_headers_in_the_auto_box_are_named(self):
        renamed = with_headers(SYNTHETIC_REGISTER, E_HEADERS)
        review = self.review(pooled_files(renamed, "lab_export.csv"))
        expected = ("lab_export.csv looks like a surveillance sample register (it has 'Date collected', 'Date "
                    "received', 'Site', 'QC rule') but has no Specimen_ID and Sample_Kind column under these names or "
                    "a documented alias. " + HINT_END)
        self.assertIn(expected, problems_of(review))
        self.assertNotIn("Say what this file contains", flat(review))
        self.assertIn("disabled>Run analysis", review)
        select = re.search(r'<select name="role_\d+" aria-label="What lab_export.csv contains">(.*?)</select>',
                           review, re.S).group(1)
        self.assertRegex(select, r'<option value=""\s+selected>Choose…</option>')
        self.assertIn("Looks like a surveillance sample register; choose its role.", flat(review))
        # Choosing the register role gives the existing column-mapping step.
        index = role_index(review, "lab_export.csv")
        chosen = self.client.post("/review", data={**form_state(review), f"role_{index}": "register"})
        text = flat(chosen.get_data(as_text=True))
        self.assertIn("Choose the column for Specimen_ID.", text)
        self.assertIn("Choose the column for Sample_Kind.", text)
        self.assertNotIn("looks like a surveillance sample register", text)

    def test_v_a2_a_renamed_register_alone_gets_its_hint_without_the_generic_lines(self):
        # Repair browser S6: no "No file has been identified yet." beside the hint, and the files-table row says what
        # the file looks like instead of "The columns do not match any supported table".
        review = self.review([upload(with_headers(SYNTHETIC_REGISTER, E_HEADERS), "lab_export.csv")])
        found = problems_of(review)
        self.assertTrue(found[0].startswith("lab_export.csv looks like a surveillance sample register"), found)
        self.assertNotIn("No file has been identified yet.", found)
        files = review[review.index("<h3>Files recognized</h3>"):]
        row = flat(files[:files.index("</tr>", files.index("lab_export.csv"))])
        self.assertIn("Looks like a surveillance sample register; choose its role.", row)
        self.assertNotIn("do not match any supported table", row)
        self.assertIn("disabled>Run analysis", review)

    def test_v_a2_a_missing_sample_kind_is_named(self):
        review = self.review(pooled_files(without_column(SYNTHETIC_REGISTER, "Sample_Kind"), "lab.csv"))
        expected = ("lab.csv looks like a surveillance sample register (it has 'Specimen_ID', "
                    "'Representative_Sequence_ID', 'Collection_Date', 'Received_Date') but has no Sample_Kind column "
                    "under this name or a documented alias. " + HINT_END)
        self.assertIn(expected, problems_of(review))
        self.assertIn("disabled>Run analysis", review)

    def test_v_a2_all_three_mistakes_are_named_then_reported(self):
        # (f5): Sample_Kind under another header, a date that does not exist, and two rows of one specimen.
        table = table_of(edited(SYNTHETIC_REGISTER, {"SYN-SP002": {"Collection_Date": "2026-13-09"}}))
        table = pd.concat([table, table.iloc[[0]].assign(Location_Name="Elsewhere")], ignore_index=True)
        mistakes = with_headers(to_csv(table), {"Sample_Kind": "Type"})
        review = self.review(pooled_files(mistakes, "lab.csv"))
        self.assertTrue(any(item.startswith("lab.csv looks like a surveillance sample register") and
                            "but has no Sample_Kind column under this name" in item for item in problems_of(review)),
                        problems_of(review))
        index = role_index(review, "lab.csv")
        chosen = self.client.post("/review", data={**form_state(review), f"role_{index}": "register"})
        chosen = chosen.get_data(as_text=True)
        self.assertIn("lab.csv (surveillance sample register): Choose the column for Sample_Kind.", flat(chosen))
        mapped = self.client.post("/review", data={**form_state(chosen), f"map_{index}_Sample_Kind": "Type"})
        found = problems_of(mapped.get_data(as_text=True))
        self.assertIn("lab.csv (surveillance sample register): Collection_Date must be YYYY-MM-DD (no date is "
                      "guessed): row 3, SYN-SP002, '2026-13-09'. Write dates as YYYY-MM-DD, for example 2026-03-09.",
                      found)
        self.assertIn("lab.csv (surveillance sample register): Specimen_ID appears more than once with different "
                      "values: SYN-SP001. Keep one row per specimen (resequencing does not add a row).", found)

    def test_v_a2_choosing_not_used_runs_without_the_file(self):
        review = self.review(pooled_files(with_headers(SYNTHETIC_REGISTER, E_HEADERS), "lab_export.csv"))
        index = role_index(review, "lab_export.csv")
        ignored = self.client.post("/review", data={**form_state(review), f"role_{index}": "ignore"})
        ignored = ignored.get_data(as_text=True)
        self.assert_ready(ignored)
        self.assertNotIn("looks like a surveillance sample register", ignored)
        page = self.run_analysis(ignored)
        self.assertEqual(heading(page), "Pooled Pathogen Sequencing Completed with limitations")
        self.assertNotIn("Specimens received", page)  # the file was left out: no register cards
        self.assertNotIn("surveillance_overview.csv", page)

    def test_v_a2_a_three_field_metadata_like_table_without_a_register_only_field_gets_no_hint(self):
        # Critique S2/S3: dates, sites and genotypes also occur in sequence metadata, so they are not enough.
        metadata_like = ("Strain,Collection_Date,Location_Name,Genotype\n"
                         "S-1,2026-03-02,Tempe,Genotype A\nS-2,2026-03-09,Phoenix,Genotype B\n")
        five_fields = ("Note,Received_Date,Collection_Date,Location_Name,Genotype,Snapshot_Date\n"
                       "n,2026-03-03,2026-03-02,Tempe,Genotype A,2026-03-30\n")
        for name, content in [("strains.csv", metadata_like), ("dates.csv", five_fields)]:
            review, inspections = reviewed([(content, name)])
            self.assertEqual(inspections[0]["candidates"], [], name)  # unrecognized: the case V-A2 is about
            self.assertNotIn("register_hint", inspections[0], name)
            self.assertEqual(inspections[0]["suggested_role"], "ignore", name)  # as before V-A2
            self.assertFalse(any("looks like a surveillance sample register" in text for text in review["problems"]))
        # The design's two-field example is recognized as metadata, so V-A2 never reaches it.
        _, inspections = reviewed([("Sample,Site,Date Collected\nS-1,Tempe,2026-03-02\n", "samples.csv")])
        self.assertTrue(inspections[0]["candidates"])
        self.assertNotIn("register_hint", inspections[0])
        self.assertIsNone(register_like(["Strain", "Collection_Date", "Location_Name", "Genotype"]))
        self.assertEqual(register_like(["Strain", "Collection_Date", "Location_Name", "QC Rule"]),
                         {"headers": ["Collection_Date", "Location_Name", "QC Rule"],
                          "missing": ["Specimen_ID", "Sample_Kind"]})
        self.assertIsNone(register_like(["Collection_Date", "QC Rule"]))  # two fields are not enough

    def test_v_a2_recognition_is_unchanged_for_every_example_and_fixture_table(self):
        hinted, recognized = [], {}
        files = sorted(path for folder in (ROOT / "examples", ROOT / "tests" / "fixtures")
                       for path in folder.rglob("*") if path.suffix.lower() in {".csv", ".tsv", ".xlsx"})
        self.assertGreater(len(files), 20)
        for path in files:
            info = inspect_file(path, path.name)
            suggest_roles([info])
            recognized[path.relative_to(ROOT).as_posix()] = (tuple(info["candidates"]), info["suggested_role"])
            if info["candidates"]:
                self.assertNotIn("register_hint", info, path.name)
            elif info.get("register_hint"):
                hinted.append(str(path.relative_to(ROOT).as_posix()))
        self.assertEqual(hinted, EXPECTED_HINTED)
        self.assertEqual(recognized, BASELINE_RECOGNITION)  # repair F4: the same candidates and suggested roles


class RegisterMessageTest(RouteCase):
    """Step 5: register row messages name the row, the specimen and the value as written (no rule changes)."""

    def problems(self, changes):
        return parse_text(edited(SYNTHETIC_REGISTER, changes))["problems"]

    def test_a_bad_date_names_the_row_the_specimen_and_the_value(self):
        self.assertEqual(self.problems({"SYN-SP002": {"Collection_Date": "2026-13-09"}}),
                         ["Collection_Date must be YYYY-MM-DD (no date is guessed): row 3, SYN-SP002, '2026-13-09'. "
                          "Write dates as YYYY-MM-DD, for example 2026-03-09."])

    def test_several_bad_dates_are_listed_with_their_values(self):
        # (f7): a US-style date is refused as before, never converted.
        self.assertEqual(self.problems({"SYN-SP002": {"Collection_Date": "2026-13-09"},
                                        "SYN-SP004": {"Collection_Date": "03/09/2026"}}),
                         ["Collection_Date must be YYYY-MM-DD (no date is guessed): row 3, SYN-SP002, '2026-13-09'; "
                          "row 5, SYN-SP004, '03/09/2026'. Write dates as YYYY-MM-DD, for example 2026-03-09."])

    def test_values_outside_the_allowed_list_are_shown_as_written(self):
        # (f6): the check reads the values without letter case, the message shows them as the file has them.
        self.assertEqual(self.problems({"SYN-SP002": {"Sample_Kind": "clinical"}, "SYN-SP001": {"Sequenced": "Y"}}),
                         ["Sample_Kind must be one of individual, pooled: row 3, SYN-SP002, 'clinical'.",
                          "Sequenced must be one of no, unknown, yes: row 2, SYN-SP001, 'Y'.",
                          "A genome-QC pass or fail needs Sequenced = yes: row 2, SYN-SP001."])

    def test_the_other_row_messages_name_the_specimen(self):
        self.assertEqual(self.problems({"SYN-SP003": {"Representative_Sequence_ID": "IND_C;IND_X"}}),
                         ["Representative_Sequence_ID must name one sequence; it lists more than one: row 4, "
                          "SYN-SP003, 'IND_C;IND_X'. Choose the representative."])
        self.assertEqual(self.problems({"SYN-SP003": {"Typing_Scheme": ""}}),
                         ["A Genotype needs its Typing_Scheme: row 4, SYN-SP003, 'Genotype A'."])

    def test_the_same_rows_are_refused_as_before(self):
        # Only the wording changed: a valid register stays valid, and a year-month stays a warning.
        self.assertEqual(parse_text(SYNTHETIC_REGISTER)["problems"], [])
        partial = parse_text(edited(SYNTHETIC_REGISTER, {"SYN-SP002": {"Collection_Date": "2026-03"}}))
        self.assertEqual(partial["problems"], [])
        self.assertTrue(any("gives only a year or month in rows 3" in text for text in partial["warnings"]))

    def test_long_values_are_cut_and_at_most_six_rows_are_listed(self):
        long_value = "9" * 200
        [message] = self.problems({"SYN-SP002": {"Collection_Date": long_value}})
        self.assertIn(f"row 3, SYN-SP002, '{'9' * 40}…'.", message)
        self.assertNotIn("9" * 41, message)
        # Deviation D6 (repair F5): the specimen ID in the message is cut the same way.
        [message] = self.problems({"SYN-SP002": {"Collection_Date": "2026-13-09", "Specimen_ID": "S" * 200}})
        self.assertIn(f"row 3, {'S' * 40}…, '2026-13-09'.", message)
        self.assertNotIn("S" * 41, message)
        table = table_of(SYNTHETIC_REGISTER).assign(Sequenced="perhaps")
        message = next(text for text in parse_text(to_csv(table))["problems"] if text.startswith("Sequenced"))
        self.assertEqual(message, "Sequenced must be one of no, unknown, yes: row 2, SYN-SP001, 'perhaps'; row 3, "
                                  "SYN-SP002, 'perhaps'; row 4, SYN-SP003, 'perhaps'; row 5, SYN-SP004, 'perhaps'; "
                                  "row 6, SYN-SP005, 'perhaps'; row 7, SYN-SP006, 'perhaps' and 4 more.")

    def test_a_declared_register_without_a_required_column_says_to_add_it(self):
        # (f1b): the register field, no Sample_Kind column; mapping_problems itself is unchanged (MapRegisterTest).
        review = self.review(file_register=[upload(without_column(SYNTHETIC_REGISTER, "Sample_Kind"), "lab.csv")])
        self.assertIn("lab.csv (surveillance sample register): Choose the column for Sample_Kind. If the file has no "
                      "such column, add one (values: individual or pooled).", problems_of(review))
        review = self.review(file_register=[upload(without_column(SYNTHETIC_REGISTER, "Specimen_ID"), "lab.csv")])
        self.assertIn("lab.csv (surveillance sample register): Choose the column for Specimen_ID. If the file has no "
                      "such column, add one with one ID per specimen.", problems_of(review))

    def test_the_review_page_shows_the_message_and_escapes_the_value(self):
        bad = edited(SYNTHETIC_REGISTER, {"SYN-SP002": {"Collection_Date": "<b>x</b>"}})
        review = self.review([upload(bad, "lab.csv")])
        self.assertIn("disabled>Run analysis", review)
        self.assertIn("lab.csv (surveillance sample register): Collection_Date must be YYYY-MM-DD (no date is "
                      "guessed): row 3, SYN-SP002, '<b>x</b>'. Write dates as YYYY-MM-DD, for example 2026-03-09.",
                      problems_of(review))  # problems_of unescapes the page text
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", review)
        self.assertNotIn("<b>x</b>", review)


if __name__ == "__main__":
    unittest.main()
