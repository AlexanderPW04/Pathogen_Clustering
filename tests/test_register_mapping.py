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
                                            parse_text)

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

    def test_a_register_alone_names_the_next_step_and_is_not_planned_to_run(self):
        review = self.review([upload(COHORT, "lab_accessions_feb.csv")])
        text = flat(review)
        self.assertIn("A sample register cannot be analyzed on its own here. Add individual sequences or pooled "
                      "variant files for a one-off analysis, or keep the specimen records in a saved study.", text)
        self.assertEqual(text.count("cannot be analyzed on its own"), 1)  # one message
        self.assertIn("disabled>Run analysis", review)
        row = re.search(r"<td>Surveillance overview from the sample register</td><td><span[^>]*>([^<]+)</span>", review)
        self.assertEqual(row.group(1), "Unavailable")
        with patch("study_views.enabled", return_value=(False, "switched off for this test")):
            without = self.review([upload(COHORT, "lab_accessions_feb.csv")])
        # FIX_PLAN_2 E9: switched off, the review keeps the 108a410 wording and names no saved study.
        self.assertIn("The surveillance sample register is used together with individual sequences or pooled variant "
                      "files; add those files, or the register alone cannot be analyzed.", flat(without))
        self.assertNotIn("saved study", flat(without))
        self.assertNotIn('href="/studies/"', without)  # no link to a feature that is switched off
        with patch("study_views.enabled", return_value=(True, None)):
            enabled = self.review([upload(COHORT, "lab_accessions_feb.csv")])
        self.assertIn('id="register-only"', enabled)
        self.assertIn('<a href="/studies/">Open saved studies</a>', enabled)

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


if __name__ == "__main__":
    unittest.main()
