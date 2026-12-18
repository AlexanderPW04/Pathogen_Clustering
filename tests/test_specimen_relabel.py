"""Saved studies: the explicit correction of a specimen ID (FIX_PLAN_3 area R; INPUT_CONTRACT section 6).

"Stable internal specimen identity must survive an explicit external-label correction. Do not interpret a new
external ID as a rename automatically." A batch may say "OLD -> NEW" (the web form's "Specimen ID corrections",
or --relabel OLD NEW on the command line); the specimen row then keeps its internal id and gets the new ID. Without
the instruction a new ID is a new specimen, as before. Every case goes through the import service or the web
routes with the contract's Batch A (tests/fixtures/surveillance_contract_register.csv) and the invented harbor
files in tests/fixtures/surveillance. Expected values are written in the assertions.
"""

import io
import json
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surveillance_fixtures import (COHORT, CONTRACT_A, POOLED_CALLS, POOLED_REGISTER, REFERENCE_FASTA,  # noqa: E402
                                   edited, flat)
from test_studies import BATCH_A, StudyCase  # noqa: E402
from test_study_integration import (COHORT_FILES, POOLED_FILES, WebCase, csv_table, provenance,  # noqa: E402
                                    register_of, text_of)

import study_views  # noqa: E402
from studies import auth  # noqa: E402
from studies.ingest import commit_batch, import_batch, relabel_pairs, restage_batch, stage_batch  # noqa: E402
from studies.models import (Artifact, DatasetRevision, ImportBatch, Report, Specimen, SpecimenVersion,  # noqa: E402
                            Study)
from studies.reports import freeze_overview_report  # noqa: E402
from studies.state import (analyzed_ids_of, corrected_since, earlier_ids, latest_successful_run,  # noqa: E402
                           library_links, link_pooled, register_at, resolve_pooled_links, study_overview, undone_corrections)

SOURCE = "DEMO-LIMS"
HEADER = CONTRACT_A.splitlines()[0]
SP008 = CONTRACT_A.splitlines()[8]  # DEMO-SP008,individual,,2026-12-01,2026-12-02,Site B,no,pending,...,2026-12-02
CORRECTED = "1 specimen ID corrected: DEMO-SP008 -> DEMO-SP018 (same specimen, history kept)"


def register(*rows):
    """A register with the contract's header and the given rows (CSV lines without the snapshot column cell)."""

    return (HEADER + "\n" + "\n".join(rows) + "\n").encode()


def sp008_as(new_id, snapshot="2026-12-02", **changes):
    """The contract's DEMO-SP008 row under another ID (and with other cells), as a CSV line."""

    cells = dict(zip(HEADER.split(","), SP008.split(",")))
    cells.update(Specimen_ID=new_id, Snapshot_Date=snapshot, **changes)
    return ",".join(cells[column] for column in HEADER.split(","))


class RelabelCase(StudyCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "committed")
        self.internal = self.specimen_row("DEMO-SP008").id

    def specimen_row(self, external_id, source=SOURCE):
        with self.db.session() as session:
            return session.scalars(select(Specimen).where(Specimen.study_id == self.study_id,
                                                          Specimen.source_namespace == source,
                                                          Specimen.external_id == external_id)).first()

    def relabel(self, key, content, pairs, snapshot="2026-12-03", mode="delta", source=SOURCE):
        """import_batch with the corrections [[OLD, NEW], ...]; returns (batch id, status, message)."""

        return import_batch(self.db, self.store, self.study_id, self.owner_id, source, key, mode, snapshot,
                            [(content, "register.csv")], relabels=pairs)

    def summary(self, batch_id):
        with self.db.session() as session:
            return session.get(ImportBatch, batch_id).summary

    def versions(self, specimen_id):
        with self.db.session() as session:
            return session.scalars(select(SpecimenVersion).where(SpecimenVersion.specimen_id == specimen_id)
                                   .order_by(SpecimenVersion.id)).all()

    def assert_refused(self, outcome, text):
        batch_id, status, message = outcome
        self.assertEqual(status, "rejected", message)
        self.assertIn(text, message)
        self.assertEqual(self.count(Specimen), 8)
        self.assertEqual(self.count(DatasetRevision), 1)
        self.assertEqual(self.specimen_row("DEMO-SP008").id, self.internal)
        return batch_id


class WithoutInstructionTest(RelabelCase):
    def test_a_new_id_without_the_instruction_is_a_new_specimen(self):
        _, status, message = self.relabel("fixed", register(sp008_as("DEMO-SP018", "2026-12-03")), [])
        self.assertEqual(status, "committed", message)
        self.assertEqual(self.count(Specimen), 9)  # nothing is guessed: the count rises by one
        self.assertIsNotNone(self.specimen_row("DEMO-SP008"))
        self.assertNotIn("corrected", message)


class RelabelTest(RelabelCase):
    def test_the_instruction_keeps_the_internal_specimen_and_its_history(self):
        batch_id, status, message = self.relabel("fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                                 [["DEMO-SP008", "DEMO-SP018"]])
        self.assertEqual(status, "committed", message)
        self.assertIn(CORRECTED, message)
        self.assertEqual(self.count(Specimen), 8)
        self.assertEqual(self.numbers()[:4], (8, 6, 4, "66.7%"))  # the worked example is unchanged
        self.assertIsNone(self.specimen_row("DEMO-SP008"))
        moved = self.specimen_row("DEMO-SP018")
        self.assertEqual(moved.id, self.internal)
        versions = self.versions(moved.id)
        self.assertEqual(len(versions), 2)
        self.assertEqual(versions[1].changed, ["external_id"])
        self.assertEqual(self.summary(batch_id)["relabels"], [["DEMO-SP008", "DEMO-SP018"]])
        client, _ = self.login("viewer")
        page = flat(client.get(f"/studies/{self.study_id}/specimens/{moved.id}").get_data(as_text=True))
        self.assertIn("Specimen DEMO-SP018", page)
        self.assertIn("Earlier ID: DEMO-SP008, corrected in revision 2", page)
        self.assertIn("Specimen ID", page)  # the version's changed column names the field in words
        batch_page = flat(client.get(f"/studies/{self.study_id}/batches/{batch_id}").get_data(as_text=True))
        self.assertIn(CORRECTED, batch_page)
        history = flat(client.get(f"/studies/{self.study_id}/history").get_data(as_text=True))
        self.assertIn(CORRECTED, history)

    def test_an_id_correction_with_a_value_change_is_one_version(self):
        row = sp008_as("DEMO-SP018", "2026-12-03", Location_Name="Site C")
        _, status, message = self.relabel("fixed", register(row), [["DEMO-SP008", "DEMO-SP018"]])
        self.assertEqual(status, "committed", message)
        moved = self.specimen_row("DEMO-SP018")
        self.assertEqual((moved.id, moved.location_name), (self.internal, "Site C"))
        self.assertEqual(self.versions(moved.id)[1].changed, ["external_id", "location_name"])

    def test_a_specimen_with_a_representative_sequence_keeps_it(self):
        sp001 = self.specimen_row("DEMO-SP001").id
        line = CONTRACT_A.splitlines()[1].replace("DEMO-SP001", "DEMO-SP011").replace(",2026-12-02", ",2026-12-03")
        _, status, message = self.relabel("fixed", register(line), [["DEMO-SP001", "DEMO-SP011"]])
        self.assertEqual(status, "committed", message)
        moved = self.specimen_row("DEMO-SP011")
        self.assertEqual((moved.id, moved.representative_sequence_id), (sp001, "DEMO-SEQ001"))
        self.assertEqual(self.numbers()[:3], (8, 6, 4))

    def test_snapshot_mode_does_not_count_the_earlier_id_as_absent(self):
        rows = CONTRACT_A.strip().splitlines()[1:8] + [sp008_as("DEMO-SP018")]
        rows = [line.rsplit(",", 1)[0] + ",2026-12-03" for line in rows]  # the Snapshot_Date cell only
        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, SOURCE, "full", "snapshot",
                               "2026-12-03", [(register(*rows), "register.csv")],
                               relabels=[["DEMO-SP008", "DEMO-SP018"]])
        summary = self.summary(batch_id)
        self.assertEqual((summary["counts"]["absent"], summary["counts"]["new"], summary["counts"]["changed"]),
                         (0, 0, 1), summary["problems"] + summary["conflicts"])
        plain = stage_batch(self.db, self.store, self.study_id, self.owner_id, SOURCE, "full-plain", "snapshot",
                            "2026-12-03", [(register(*rows), "register.csv")])
        self.assertEqual((self.summary(plain)["counts"]["absent"], self.summary(plain)["counts"]["new"]), (1, 1))
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")
        self.assertEqual(self.count(Specimen), 8)

    def test_a_second_source_with_the_same_id_is_not_touched(self):
        other = register(sp008_as("DEMO-SP008"))  # OTHER-LIMS also holds DEMO-SP008 (another specimen)
        outcome = import_batch(self.db, self.store, self.study_id, self.owner_id, "OTHER-LIMS", "other-A", "delta",
                               "2026-12-02", [(other, "register.csv")])
        self.assertEqual(outcome[1], "committed", outcome[2])
        twin = self.specimen_row("DEMO-SP008", "OTHER-LIMS").id
        _, status, message = self.relabel("fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                          [["DEMO-SP008", "DEMO-SP018"]])
        self.assertEqual(status, "committed", message)
        self.assertEqual(self.specimen_row("DEMO-SP008", "OTHER-LIMS").id, twin)
        self.assertEqual(self.specimen_row("DEMO-SP018").id, self.internal)
        self.assertIsNone(self.specimen_row("DEMO-SP018", "OTHER-LIMS"))

    def test_the_same_committed_batch_sent_again_changes_nothing(self):
        content, pairs = register(sp008_as("DEMO-SP018", "2026-12-03")), [["DEMO-SP008", "DEMO-SP018"]]
        self.assertEqual(self.relabel("fixed", content, pairs)[1], "committed")
        before = (self.count(DatasetRevision), self.count(SpecimenVersion))
        _, status, message = self.relabel("fixed", content, pairs)
        self.assertEqual(status, "no-op", message)
        self.assertEqual((self.count(DatasetRevision), self.count(SpecimenVersion)), before)
        self.assertEqual(self.specimen_row("DEMO-SP018").id, self.internal)

    def test_the_instruction_is_part_of_the_batch_identity(self):
        content = register(sp008_as("DEMO-SP018", "2026-12-03"))
        self.assertEqual(self.relabel("fixed", content, [["DEMO-SP008", "DEMO-SP018"]])[1], "committed")
        _, status, message = self.relabel("fixed", content, [])  # same key and file, without the instruction
        self.assertEqual(status, "rejected")
        self.assertIn("was already used for different content", message)

    def test_a_report_frozen_before_keeps_the_earlier_id(self):
        # OTHER-LIMS also uses DEMO-SP008, so the overview frozen for revision 2 lists that ID in both sources.
        outcome = import_batch(self.db, self.store, self.study_id, self.owner_id, "OTHER-LIMS", "other-A", "delta",
                               "2026-12-02", [(register(sp008_as("DEMO-SP008")), "register.csv")])
        self.assertEqual(outcome[1], "committed", outcome[2])
        with self.db.session() as session:
            frozen = session.scalars(select(Report).where(Report.study_id == self.study_id)
                                     .order_by(Report.id.desc())).first()
            before, report_id = json.dumps(frozen.overview, sort_keys=True), frozen.id
        self.assertIn("DEMO-SP008", before)
        self.assertEqual(self.relabel("fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                      [["DEMO-SP008", "DEMO-SP018"]])[1], "committed")
        with self.db.session() as session:
            self.assertEqual(json.dumps(session.get(Report, report_id).overview, sort_keys=True), before)
            newest = session.scalars(select(Report).where(Report.study_id == self.study_id)
                                     .order_by(Report.id.desc())).first()
            self.assertNotIn("DEMO-SP008", json.dumps(newest.overview))  # the ID is no longer used twice
        client, _ = self.login("viewer")
        page = flat(client.get(f"/studies/{self.study_id}/reports/{report_id}").get_data(as_text=True))
        self.assertIn("DEMO-SP008", page)
        self.assertNotIn("DEMO-SP018", page)


class RefusalTest(RelabelCase):
    def test_a_line_that_is_not_a_correction_is_named(self):
        pairs = relabel_pairs("DEMO-SP008 -> DEMO-SP018\n\nDEMO-SP007 DEMO-SP017\n")
        self.assertEqual(pairs, [["DEMO-SP008", "DEMO-SP018"], ["DEMO-SP007 DEMO-SP017", None]])
        self.assert_refused(self.relabel("fixed", register(sp008_as("DEMO-SP018", "2026-12-03")), pairs),
                            "Specimen ID correction line “DEMO-SP007 DEMO-SP017” is not of the form OLD_ID -> NEW_ID")

    def test_the_new_id_must_be_a_row_of_the_register(self):
        line = CONTRACT_A.splitlines()[1].replace(",2026-12-02", ",2026-12-03")
        self.assert_refused(self.relabel("fixed", register(line), [["DEMO-SP008", "DEMO-SP018"]]),
                            "Specimen ID correction DEMO-SP008 -> DEMO-SP018: this batch's register has no row "
                            "DEMO-SP018")

    def test_a_correction_needs_a_register(self):
        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, SOURCE, "no-register", "delta",
                               "2026-12-03", [(POOLED_CALLS.encode(), "calls.csv")],
                               relabels=[["DEMO-SP008", "DEMO-SP018"]])
        self.assertIn("Specimen ID corrections need the batch's surveillance sample register, with the row of each "
                      "new ID.", self.summary(batch_id)["problems"])

    def test_the_earlier_id_must_be_a_specimen_of_this_source(self):
        self.assert_refused(self.relabel("fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                         [["DEMO-SP099", "DEMO-SP018"]]),
                            "Specimen ID correction DEMO-SP099 -> DEMO-SP018: DEMO-SP099 is not a specimen of "
                            "DEMO-LIMS in this study")
        self.assert_refused(self.relabel("other", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                         [["DEMO-SP008", "DEMO-SP018"]], source="OTHER-LIMS"),
                            "DEMO-SP008 is not a specimen of OTHER-LIMS in this study")

    def test_two_registered_specimens_are_never_merged(self):
        self.assert_refused(self.relabel("fixed", register(sp008_as("DEMO-SP007", "2026-12-03")),
                                         [["DEMO-SP008", "DEMO-SP007"]]),
                            "Specimen ID correction DEMO-SP008 -> DEMO-SP007: DEMO-SP007 is already a specimen of "
                            "DEMO-LIMS. Two registered specimens are never merged")

    def test_the_earlier_id_cannot_stay_a_row_of_the_register(self):
        content = register(sp008_as("DEMO-SP008", "2026-12-03"), sp008_as("DEMO-SP018", "2026-12-03"))
        self.assert_refused(self.relabel("fixed", content, [["DEMO-SP008", "DEMO-SP018"]]),
                            "Specimen ID correction DEMO-SP008 -> DEMO-SP018: DEMO-SP008 is still a row of this "
                            "register")

    def test_an_id_in_two_corrections_is_refused(self):
        content = register(sp008_as("DEMO-SP018", "2026-12-03"))
        self.assert_refused(self.relabel("fixed", content, [["DEMO-SP008", "DEMO-SP018"], ["DEMO-SP007", "DEMO-SP018"]]),
                            "Specimen ID DEMO-SP018 appears in more than one specimen ID correction")
        self.assert_refused(self.relabel("same", content, [["DEMO-SP018", "DEMO-SP018"]]),
                            "Specimen ID correction DEMO-SP018 -> DEMO-SP018: the two IDs are the same")

    def test_the_existing_rules_still_apply(self):
        self.assert_refused(self.relabel("kind", register(sp008_as("DEMO-SP018", "2026-12-03", Sample_Kind="pooled")),
                                         [["DEMO-SP008", "DEMO-SP018"]]),
                            "DEMO-SP018: Sample_Kind cannot change from individual to pooled")
        self.assert_refused(self.relabel("old", register(sp008_as("DEMO-SP018", "2026-12-01")),
                                         [["DEMO-SP008", "DEMO-SP018"]], snapshot="2026-12-01"),
                            "DEMO-SP018: this batch's snapshot (2026-12-01) is older than the specimen's newest data "
                            "(2026-12-02); it would change Specimen ID")


class CommitSafetyTest(RelabelCase):
    def stage_fix(self, key="fixed"):
        return stage_batch(self.db, self.store, self.study_id, self.owner_id, SOURCE, key, "delta", "2026-12-03",
                           [(register(sp008_as("DEMO-SP018", "2026-12-03")), "register.csv")],
                           relabels=[["DEMO-SP008", "DEMO-SP018"]])

    def test_an_interrupted_commit_with_a_correction_leaves_the_study_unchanged(self):
        batch_id = self.stage_fix()
        with self.assertRaises(RuntimeError):
            commit_batch(self.db, self.store, batch_id, fail_after=1)
        self.assertEqual(self.specimen_row("DEMO-SP008").id, self.internal)
        self.assertIsNone(self.specimen_row("DEMO-SP018"))
        self.assertEqual((self.count(DatasetRevision), self.count(SpecimenVersion)), (1, 8))
        with self.db.session() as session:
            self.assertEqual(session.get(ImportBatch, batch_id).status, "staged")
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")  # a retry then succeeds
        self.assertEqual(self.specimen_row("DEMO-SP018").id, self.internal)

    def test_a_study_that_changed_after_the_preview_refuses_the_commit(self):
        batch_id = self.stage_fix()
        # Another batch registers DEMO-SP018 as a specimen of its own before this one is committed.
        self.assertEqual(self.relabel("new-018", register(sp008_as("DEMO-SP018", "2026-12-03")), [])[1], "committed")
        status, message = commit_batch(self.db, self.store, batch_id)
        self.assertEqual(status, "rejected")
        self.assertIn("DEMO-SP018 is already a specimen of DEMO-LIMS", message)
        self.assertEqual(self.specimen_row("DEMO-SP008").id, self.internal)
        self.assertEqual(self.count(Specimen), 9)

    def test_restaging_keeps_the_instruction(self):
        batch_id = self.stage_fix()
        again = restage_batch(self.db, self.store, batch_id, self.owner_id)
        self.assertEqual(self.summary(again)["relabels"], [["DEMO-SP008", "DEMO-SP018"]])
        self.assertEqual(commit_batch(self.db, self.store, again)[0], "committed")
        self.assertEqual(self.specimen_row("DEMO-SP018").id, self.internal)


FIXED_REGISTER = edited(POOLED_REGISTER, {"PW-0901": {"Snapshot_Date": "2027-03-02", "Specimen_ID": "PW-0911"}})
FIXED_CALLS = POOLED_CALLS.replace("PW-0901", "PW-0911")  # the pooled file with the corrected Specimen_ID
POOLED_IMPORT = [(POOLED_CALLS.encode(), "calls.csv"), (REFERENCE_FASTA.encode(), "backbone.fasta", "reference")]
NAMES_OLD = ("Specimen ID correction PW-0901 -> PW-0911: pooled libraries PL-0901-a, PL-0901-b in calls.csv still "
             "name PW-0901. Send the corrected pooled file in this batch (as a correction or a replacement) or "
             "withdraw it, so that the pooled data and the register name the same ID.")


def only(text, *specimens):
    """A register CSV with its header and the rows of these specimens."""

    lines = text.strip().splitlines()
    return ("\n".join([lines[0]] + [line for line in lines[1:] if line.split(",")[0] in specimens]) + "\n").encode()


class PooledLinkRuleTest(StudyCase):
    """FIX_PLAN_4 S2: a correction is accepted only when the pooled files and the register name the same ID."""

    def send(self, source, key, snapshot, files, **options):
        outcome = import_batch(self.db, self.store, self.study_id, self.owner_id, source, key, "delta", snapshot,
                               files, **options)
        self.assertEqual(outcome[1], "committed", outcome[2])
        return outcome

    def fix(self, key="fix-pw", files=(), **options):
        """Stage HARBOR's correction PW-0901 -> PW-0911 (the register row and these files); returns the summary."""

        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, "HARBOR-LIMS", key, "delta",
                               "2027-03-02", [(only(FIXED_REGISTER, "PW-0911"), "register.csv"), *files],
                               relabels=[["PW-0901", "PW-0911"]], **options)
        with self.db.session() as session:
            return batch_id, session.get(ImportBatch, batch_id).summary

    def pooled_specimen(self, external_id, source="HARBOR-LIMS"):
        with self.db.session() as session:
            return session.scalars(select(Specimen).where(Specimen.study_id == self.study_id,
                                                          Specimen.source_namespace == source,
                                                          Specimen.external_id == external_id)).first()

    def test_1_refused_while_the_pooled_file_names_the_earlier_id(self):
        self.send("HARBOR-LIMS", "pooled-1", "2027-03-01", [(POOLED_REGISTER.encode(), "register.csv"), *POOLED_IMPORT])
        batch_id, summary = self.fix()
        self.assertEqual(summary["conflicts"], [NAMES_OLD])
        self.assertNotIn("no longer link", " ".join(summary["warnings"]))  # the round 3 warning is gone
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "not-staged")  # the batch was rejected
        self.assertIsNotNone(self.pooled_specimen("PW-0901"))
        self.assertIsNone(self.pooled_specimen("PW-0911"))

    def test_2_accepted_with_the_corrected_pooled_file_in_the_same_batch(self):
        self.send("HARBOR-LIMS", "pooled-1", "2027-03-01", [(POOLED_REGISTER.encode(), "register.csv"), *POOLED_IMPORT])
        batch_id, summary = self.fix(files=[(FIXED_CALLS.encode(), "calls.csv")], scientific_mode="correct",
                                     note="Specimen_ID corrected by the source")
        self.assertEqual(summary["problems"] + summary["conflicts"], [])
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")
        self.assertIsNotNone(self.pooled_specimen("PW-0911"))

    def test_3_accepted_when_the_pooled_file_was_withdrawn_earlier(self):
        self.send("HARBOR-LIMS", "pooled-1", "2027-03-01", [(POOLED_REGISTER.encode(), "register.csv"), *POOLED_IMPORT])
        with self.db.session() as session:
            calls = session.scalars(select(Artifact.id).where(Artifact.study_id == self.study_id,
                                                              Artifact.filename == "calls.csv")).one()
        self.send("HARBOR-LIMS", "withdraw", "2027-03-01", [], scientific_mode="replace", replaces=[calls],
                  note="Pooled file withdrawn")
        batch_id, summary = self.fix()
        self.assertEqual(summary["problems"] + summary["conflicts"], [])
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")

    def test_4_another_source_with_its_own_pooled_specimen_is_no_conflict(self):
        self.send("HARBOR-LIMS", "pooled-1", "2027-03-01", [(POOLED_REGISTER.encode(), "register.csv")])
        self.send("RIVER-LIMS", "river-1", "2027-03-01", [(only(POOLED_REGISTER, "PW-0901"), "register.csv"),
                                                          *POOLED_IMPORT])
        batch_id, summary = self.fix()
        self.assertEqual(summary["problems"] + summary["conflicts"], [])
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")

    def test_5_another_source_without_that_specimen_is_a_conflict_at_the_preview_and_the_commit(self):
        self.send("HARBOR-LIMS", "pooled-1", "2027-03-01", [(POOLED_REGISTER.encode(), "register.csv")])
        staged, summary = self.fix("fix-early")
        self.assertEqual(summary["conflicts"], [])  # no pooled file names PW-0901 yet
        self.send("RIVER-LIMS", "river-1", "2027-03-01", POOLED_IMPORT)  # RIVER registers no PW-0901
        status, message = commit_batch(self.db, self.store, staged)
        self.assertEqual(status, "rejected")
        self.assertIn(NAMES_OLD, message)
        self.assertIsNotNone(self.pooled_specimen("PW-0901"))
        self.assertEqual(self.fix("fix-late")[1]["conflicts"], [NAMES_OLD])

    def test_a_sample_kind_change_through_a_correction_is_refused(self):
        self.send("HARBOR-LIMS", "pooled-1", "2027-03-01", [(POOLED_REGISTER.encode(), "register.csv")])
        individual = edited(FIXED_REGISTER, {"PW-0911": {"Sample_Kind": "individual"}})
        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, "HARBOR-LIMS", "kind", "delta",
                               "2027-03-02", [(only(individual, "PW-0911"), "register.csv")],
                               relabels=[["PW-0901", "PW-0911"]])
        with self.db.session() as session:
            batch = session.get(ImportBatch, batch_id)
            self.assertEqual(batch.status, "rejected")
            self.assertIn("PW-0911: Sample_Kind cannot change from pooled to individual.", batch.summary["conflicts"])
        self.assertIsNotNone(self.pooled_specimen("PW-0901"))


WHOLE_CALLS = ("REGION\tPOS\tREF\tALT\tALT_FREQ\tTOTAL_DP\tALT_DP\tSpecimen_ID\n"  # iVar, no SAMPLE column
               "TESTREF-HARBOR\t21\tT\tC\t0.2\t400\t80\tPW-0901\nTESTREF-HARBOR\t64\tC\tT\t0.1\t500\t50\tPW-0901\n")


class WholeFileLinkRuleTest(StudyCase):
    """FIX_PLAN_5 B6: the rule also covers a pooled variant table kept whole (its library ID is its file name)."""

    send, fix, pooled_specimen = PooledLinkRuleTest.send, PooledLinkRuleTest.fix, PooledLinkRuleTest.pooled_specimen

    def send_whole(self):
        self.send("HARBOR-LIMS", "pooled-1", "2027-03-01", [(POOLED_REGISTER.encode(), "register.csv"),
                                                            (WHOLE_CALLS.encode(), "PL-0901-a.tsv"),
                                                            (REFERENCE_FASTA.encode(), "backbone.fasta", "reference")])

    def test_b6_refused_while_a_whole_kept_file_names_the_earlier_id(self):
        self.send_whole()
        batch_id, summary = self.fix()
        self.assertEqual(summary["conflicts"], [
            "Specimen ID correction PW-0901 -> PW-0911: pooled library PL-0901-a in PL-0901-a.tsv still names "
            "PW-0901. Send the corrected pooled file in this batch (as a correction or a replacement) or withdraw "
            "it, so that the pooled data and the register name the same ID."])
        self.assertIsNone(self.pooled_specimen("PW-0911"))

    def test_b6_accepted_with_the_corrected_whole_file_in_the_same_batch(self):
        self.send_whole()
        with self.db.session() as session:
            calls = session.scalars(select(Artifact.id).where(Artifact.filename == "PL-0901-a.tsv")).one()
        batch_id, summary = self.fix(files=[(WHOLE_CALLS.replace("PW-0901", "PW-0911").encode(), "PL-0901-a.tsv")],
                                     scientific_mode="replace", replaces=[calls], note="Specimen_ID corrected")
        self.assertEqual(summary["problems"] + summary["conflicts"], [])
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")

    def test_b6_accepted_when_the_whole_file_was_withdrawn(self):
        self.send_whole()
        with self.db.session() as session:
            calls = session.scalars(select(Artifact.id).where(Artifact.filename == "PL-0901-a.tsv")).one()
        self.send("HARBOR-LIMS", "withdraw", "2027-03-01", [], scientific_mode="replace", replaces=[calls],
                  note="Pooled file withdrawn")
        batch_id, summary = self.fix()
        self.assertEqual(summary["problems"] + summary["conflicts"], [])
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")


SPLIT_IVAR = ("SAMPLE\tREGION\tPOS\tREF\tALT\tALT_FREQ\tTOTAL_DP\tALT_DP\tSpecimen_ID\n"  # iVar, split by SAMPLE
              "PL-0901-a\tTESTREF-HARBOR\t21\tT\tC\t0.2\t400\t80\tPW-0901\n"
              "PL-0901-a\tTESTREF-HARBOR\t64\tC\tT\t0.1\t500\t50\tPW-0901\n"
              "PL-0902-a\tTESTREF-HARBOR\t21\tT\tC\t0.3\t400\t120\tPW-0902\n")
SPLIT_NAMES_OLD = ("Specimen ID correction PW-0901 -> PW-0911: pooled library PL-0901-a in split_calls.tsv still "
                   "names PW-0901. Send the corrected pooled file in this batch (as a correction or a replacement) "
                   "or withdraw it, so that the pooled data and the register name the same ID.")


class SplitIvarLinkRuleTest(WebCase):
    """FIX_PLAN_6 F1: the rule also covers an iVar table split per library by its SAMPLE column."""

    def pooled(self, number, run_revision=None):
        return PooledCorrectionAnalysisTest.pooled(self, number, run_revision)  # defined further down

    def links(self, number):
        return PooledCorrectionAnalysisTest.links(self, number)

    def send_split(self, content=SPLIT_IVAR, register=True):
        self.send("pools-feb" if register else "split-calls", "2027-03-01",
                  (register_of(POOLED_REGISTER), "harbor_pools.csv") if register else None,
                  {"file_snv": (content, "split_calls.tsv"), "file_reference": (REFERENCE_FASTA, "ref_backbone.fasta")},
                  source="HARBOR-LIMS")

    def stage_fix(self, key="fix", files=None, **fields):
        """Stage HARBOR's correction PW-0901 -> PW-0911 through the web form; returns (preview text, batch id)."""

        page, batch_id = self.stage(key, "2027-03-02", (register_of(FIXED_REGISTER, ["PW-0911"]), "fix.csv"), files,
                                    source="HARBOR-LIMS", specimen_relabels="PW-0901 -> PW-0911", **fields)
        return text_of(page), batch_id

    def split_file_id(self):
        with self.db.session() as session:
            return session.scalars(select(Artifact.id).where(Artifact.filename == "split_calls.tsv")).one()

    def batch_status(self, batch_id):
        with self.db.session() as session:
            batch = session.get(ImportBatch, batch_id)
            return batch.status, batch.summary

    def newest_run(self):
        from studies.models import AnalysisRun
        with self.db.session() as session:
            return session.scalars(select(AnalysisRun).order_by(AnalysisRun.id.desc())).first()

    def test_f1_refused_in_the_preview_while_a_split_ivar_table_names_the_earlier_id(self):
        self.send_split()
        page, batch_id = self.stage_fix()
        self.assertIn(SPLIT_NAMES_OLD, page)
        self.assertNotIn("Commit this batch", page)
        self.assertEqual(self.batch_status(batch_id)[1]["conflicts"], [SPLIT_NAMES_OLD])

    def test_f1_refused_at_the_commit_when_the_split_table_arrived_after_the_preview(self):
        self.send("pools-feb", "2027-03-01", (register_of(POOLED_REGISTER), "harbor_pools.csv"), source="HARBOR-LIMS")
        page, staged = self.stage_fix()
        self.assertIn("Commit this batch", page)  # no pooled file names PW-0901 yet
        self.send_split(register=False)
        landed = text_of(self.commit(staged))
        self.assertEqual(self.batch_status(staged)[0], "rejected")
        self.assertIn(SPLIT_NAMES_OLD, landed)

    def test_f1_accepted_with_the_corrected_split_table_as_a_correction(self):
        self.send_split()
        page, batch_id = self.stage_fix(files={"file_snv": (SPLIT_IVAR.replace("PW-0901", "PW-0911"),
                                                            "split_calls.tsv")},
                                        scientific_mode="correct", note="Specimen_ID corrected by the source")
        self.assertIn("Commit this batch", page)
        self.commit(batch_id)
        self.assertEqual(self.batch_status(batch_id)[0], "committed")

    def test_f1_accepted_with_the_corrected_split_table_as_a_replacement_and_linked_by_the_new_id(self):
        self.send_split()
        self.analyze()
        before = self.pooled(1)
        self.assertEqual(before[0], 2)
        self.assertEqual(self.newest_run().input_manifest["library_specimens"]["PL-0901-a"],
                         {"specimen": "PW-0901", "source": "HARBOR-LIMS"})
        page, batch_id = self.stage_fix(files={"file_snv": (SPLIT_IVAR.replace("PW-0901", "PW-0911"),
                                                            "split_calls.tsv")},
                                        scientific_mode="replace", replaces=[str(self.split_file_id())],
                                        note="Specimen_ID corrected")
        self.assertIn("Commit this batch", page)
        self.commit(batch_id)
        self.assertEqual(self.batch_status(batch_id)[0], "committed")
        self.analyze()  # revision 2
        run = self.newest_run()
        self.assertEqual(run.analyzed["pooled_specimens"], ["PW-0902", "PW-0911"])
        self.assertEqual(run.input_manifest["library_specimens"],
                         {"PL-0901-a": {"specimen": "PW-0911", "source": "HARBOR-LIMS"},
                          "PL-0902-a": {"specimen": "PW-0902", "source": "HARBOR-LIMS"}})
        self.assertEqual(self.links(2), {"PL-0901-a": "HARBOR-LIMS|PW-0911", "PL-0902-a": "HARBOR-LIMS|PW-0902"})
        self.assertEqual(self.pooled(2), (2, before[1], False))
        # Revision 1 read again (and analyzed again) gives the numbers it had.
        self.assertEqual(self.pooled(1), before)
        with redirect_stdout(io.StringIO()):
            status, message = study_views.run_detailed_analysis(self.study_id, self.owner_id, 1)
        self.assertEqual(status, "succeeded", message)
        again = self.newest_run()
        self.assertEqual(again.analyzed["pooled_specimens"], ["PW-0901", "PW-0902"])
        self.assertEqual(again.input_manifest["library_specimens"]["PL-0901-a"],
                         {"specimen": "PW-0901", "source": "HARBOR-LIMS"})
        self.assertEqual(self.pooled(1), before)

    def test_f1_accepted_when_the_split_table_was_withdrawn(self):
        self.send_split()
        self.send("withdraw", "2027-03-01", source="HARBOR-LIMS", scientific_mode="replace",
                  replaces=[str(self.split_file_id())], note="Pooled file withdrawn")
        page, batch_id = self.stage_fix()
        self.assertIn("Commit this batch", page)
        self.commit(batch_id)
        self.assertEqual(self.batch_status(batch_id)[0], "committed")

    def test_f1_a_split_ivar_table_without_a_specimen_column_records_no_specimens(self):
        self.send_split(SPLIT_IVAR.replace("\tSpecimen_ID\n", "\n", 1).replace("\tPW-0901\n", "\n")
                        .replace("\tPW-0902\n", "\n"))
        with self.db.session() as session:
            index = session.get(Artifact, self.split_file_id()).units
        self.assertEqual((index["kind"], index["ids"]), ("library", ["PL-0901-a", "PL-0902-a"]))
        self.assertEqual(index["version"], 2)  # FIX_PLAN_6 F1: the index rules changed in this round
        self.assertEqual(index["specimens"], {})
        self.assertNotIn("file_specimens", index)
        page, _ = self.stage_fix()
        self.assertIn("Commit this batch", page)

    def test_f1_an_ivar_specimen_column_counts_only_under_its_exact_name(self):
        # The iVar reader takes the column only when it is named exactly Specimen_ID (wastewater/processed_snv.py).
        # Under another header the analysis reads no specimen, so the index records none: nothing is linked by a
        # value the analysis did not use, and a correction has no pooled link to break.
        self.send_split(SPLIT_IVAR.replace("\tSpecimen_ID\n", "\tspecimen id\n", 1))
        with self.db.session() as session:
            index = session.get(Artifact, self.split_file_id()).units
        self.assertEqual(index["specimens"], {})
        self.assertNotIn("file_specimens", index)
        self.analyze()
        run = self.newest_run()
        self.assertEqual(run.analyzed["pooled_specimens"], [])
        self.assertEqual(run.input_manifest["library_specimens"], {})
        page, _ = self.stage_fix()
        self.assertIn("Commit this batch", page)


def line_of(specimen, snapshot, **changes):
    """The contract's row of `specimen` with another snapshot date (and other cells), as a CSV line."""

    row = next(line for line in CONTRACT_A.splitlines() if line.startswith(specimen + ","))
    cells = dict(zip(HEADER.split(","), row.split(",")))
    cells.update(Snapshot_Date=snapshot, **changes)
    return ",".join(cells[column] for column in HEADER.split(","))


class IdentityOverTimeTest(RelabelCase):
    """FIX_PLAN_4 S1: an earlier revision is read with the IDs it had (specimens_at, undone_corrections)."""

    def ids(self, number, source=SOURCE):
        with self.db.session() as session:
            table = register_at(session, self.study_id, number)["table"]
        return set(table.loc[table["Source_System"].eq(source), "Specimen_ID"])

    def names(self, number):
        with self.db.session() as session:
            return undone_corrections(session, self.study_id, number)[0]

    def earlier(self, internal):
        with self.db.session() as session:
            return earlier_ids(session, self.study_id, internal)

    def committed(self, outcome):
        self.assertEqual(outcome[1], "committed", outcome[2])

    def test_a_chain_of_two_corrections_read_at_each_revision(self):
        self.committed(self.relabel("a-b", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                    [["DEMO-SP008", "DEMO-SP018"]]))  # revision 2
        self.committed(self.relabel("other", register(line_of("DEMO-SP007", "2026-12-04", Location_Name="Site C")),
                                    [], snapshot="2026-12-04"))  # revision 3
        self.committed(self.relabel("b-c", register(sp008_as("DEMO-SP028", "2026-12-05")),
                                    [["DEMO-SP018", "DEMO-SP028"]], snapshot="2026-12-05"))  # revision 4
        for number, expected in [(1, "DEMO-SP008"), (2, "DEMO-SP018"), (3, "DEMO-SP018"), (4, "DEMO-SP028")]:
            found = self.ids(number)
            self.assertIn(expected, found, number)
            self.assertEqual(len(found & {"DEMO-SP008", "DEMO-SP018", "DEMO-SP028"}), 1, number)
            self.assertEqual(self.names(number)[self.internal], expected)
        self.assertEqual(self.numbers(1)[:4], (8, 6, 4, "66.7%"))
        self.assertEqual(self.earlier(self.internal), [("DEMO-SP018", 4), ("DEMO-SP008", 2)])

    def test_a_correction_undone_by_a_later_one(self):
        self.committed(self.relabel("a-b", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                    [["DEMO-SP008", "DEMO-SP018"]]))
        self.committed(self.relabel("b-a", register(sp008_as("DEMO-SP008", "2026-12-04")),
                                    [["DEMO-SP018", "DEMO-SP008"]], snapshot="2026-12-04"))
        self.assertEqual([self.names(number)[self.internal] for number in (1, 2, 3)],
                         ["DEMO-SP008", "DEMO-SP018", "DEMO-SP008"])
        self.assertNotIn("DEMO-SP018", self.ids(3))
        self.assertEqual(self.specimen_row("DEMO-SP008").id, self.internal)

    def test_a_freed_id_taken_by_a_new_specimen(self):
        self.committed(self.relabel("a-b", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                    [["DEMO-SP008", "DEMO-SP018"]]))
        self.committed(self.relabel("new-008", register(sp008_as("DEMO-SP008", "2026-12-04", Location_Name="Site Z")),
                                    [], snapshot="2026-12-04"))  # revision 3: another specimen under the freed ID
        newcomer = self.specimen_row("DEMO-SP008").id
        self.assertNotEqual(newcomer, self.internal)
        self.assertEqual((self.ids(1) & {"DEMO-SP008", "DEMO-SP018"}, self.names(1)[self.internal]),
                         ({"DEMO-SP008"}, "DEMO-SP008"))
        self.assertEqual(self.ids(2) & {"DEMO-SP008", "DEMO-SP018"}, {"DEMO-SP018"})
        self.assertEqual(self.ids(3) & {"DEMO-SP008", "DEMO-SP018"}, {"DEMO-SP008", "DEMO-SP018"})
        self.assertEqual((self.names(3)[self.internal], self.names(3)[newcomer]), ("DEMO-SP018", "DEMO-SP008"))
        with self.db.session() as session:  # revision 1 shows the original specimen's site, not the newcomer's
            table = register_at(session, self.study_id, 1)["table"]
        self.assertEqual(table.loc[table["Specimen_ID"].eq("DEMO-SP008"), "Location_Name"].tolist(), ["Site B"])
        self.assertEqual(self.earlier(newcomer), [])

    def test_the_same_id_in_two_source_systems(self):
        self.committed(import_batch(self.db, self.store, self.study_id, self.owner_id, "OTHER-LIMS", "other-A",
                                    "delta", "2026-12-02", [(register(sp008_as("DEMO-SP008")), "register.csv")]))
        self.committed(self.relabel("a-b", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                    [["DEMO-SP008", "DEMO-SP018"]]))  # revision 3
        for number in (2, 3):
            self.assertIn("DEMO-SP008", self.ids(number, "OTHER-LIMS"))
            self.assertNotIn("DEMO-SP018", self.ids(number, "OTHER-LIMS"))
        self.assertIn("DEMO-SP008", self.ids(2))
        self.assertEqual(self.ids(3) & {"DEMO-SP008", "DEMO-SP018"}, {"DEMO-SP018"})

    def test_the_history_search_finds_an_earlier_id(self):
        self.committed(self.relabel("a-b", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                    [["DEMO-SP008", "DEMO-SP018"]]))
        client, _ = self.login("viewer")
        page = flat(client.get(f"/studies/{self.study_id}/history?specimen=DEMO-SP008").get_data(as_text=True))
        self.assertIn("DEMO-SP018 (DEMO-LIMS), earlier ID DEMO-SP008", page)
        self.assertNotIn("No specimen matches", page)
        page = flat(client.get(f"/studies/{self.study_id}/history?specimen=SP01").get_data(as_text=True))
        self.assertIn("DEMO-SP018 (DEMO-LIMS)", page)
        self.assertNotIn("earlier ID", page)
        # Letter case does not matter, for a current ID and for an earlier one (on PostgreSQL too).
        page = flat(client.get(f"/studies/{self.study_id}/history?specimen=demo-sp01").get_data(as_text=True))
        self.assertIn("DEMO-SP018 (DEMO-LIMS)", page)
        self.assertNotIn("No specimen matches", page)
        page = flat(client.get(f"/studies/{self.study_id}/history?specimen=demo-sp008").get_data(as_text=True))
        self.assertIn("DEMO-SP018 (DEMO-LIMS), earlier ID DEMO-SP008", page)
        # SQLite's LIKE ignores the case of A to Z by itself, so the pages above do not show whether the search
        # asks for it. Read the statement too: it must ask the database to ignore letter case.
        statements = []

        def remember(connection, cursor, statement, *rest):
            statements.append(statement)

        event.listen(Engine, "before_cursor_execute", remember)
        try:
            client.get(f"/studies/{self.study_id}/history?specimen=demo-sp01")
        finally:
            event.remove(Engine, "before_cursor_execute", remember)
        self.assertTrue(any("lower(specimens.external_id) LIKE" in statement or "ILIKE" in statement
                            for statement in statements), statements)

    def test_an_identical_correction_under_a_new_key_names_the_earlier_revision(self):
        content, pairs = register(sp008_as("DEMO-SP018", "2026-12-03")), [["DEMO-SP008", "DEMO-SP018"]]
        self.committed(self.relabel("a-b", content, pairs))
        _, status, message = self.relabel("a-b-again", content, pairs)
        self.assertEqual(status, "rejected")
        self.assertIn("Specimen ID correction DEMO-SP008 -> DEMO-SP018: DEMO-SP008 was already corrected to "
                      "DEMO-SP018 in revision 2; leave out the correction.", message)
        self.assertEqual(self.count(DatasetRevision), 2)


class PooledCorrectionAnalysisTest(WebCase):
    """FIX_PLAN_4 S1, S2 and S3 through the web pages and the detailed analysis (the verifier's scenarios)."""

    def pooled(self, number, run_revision=None):
        """(linked, link note, blocked) of the overview of revision `number` with the newest run up to
        `run_revision` (default: up to `number`)."""

        with self.db.session() as session:
            run = latest_successful_run(session, self.study_id, run_revision or number)
            summary = study_overview(session, session.get(Study, self.study_id), number, run)["pooled"]
            return summary.get("linked"), summary.get("link_note"), bool(summary.get("link_blocked"))

    def links(self, number):
        """{library: specimen key} that the newest run up to `number` links at revision `number`."""

        with self.db.session() as session:
            run = latest_successful_run(session, self.study_id, number)
            table = register_at(session, self.study_id, number)["table"]
            return resolve_pooled_links(table[table["Sample_Kind"].eq("pooled")],
                                        library_links(run, analyzed_ids_of(run)))[0]

    def send_harbor(self):
        self.send("pools-feb", "2027-03-01", (register_of(POOLED_REGISTER), "harbor_pools.csv"), POOLED_FILES,
                  source="HARBOR-LIMS")

    def send_fix(self):
        """HARBOR's correction PW-0901 -> PW-0911 with its corrected pooled file in the same batch."""

        return self.send("fix", "2027-03-02", (register_of(FIXED_REGISTER, ["PW-0911"]), "fix.csv"),
                         {"file_snv": (FIXED_CALLS, "pool_calls.csv")}, source="HARBOR-LIMS",
                         specimen_relabels="PW-0901 -> PW-0911", scientific_mode="correct",
                         note="Specimen_ID corrected by the source")

    def test_an_earlier_revision_keeps_its_links_and_a_stale_run_is_not_linked(self):
        self.send_harbor()
        self.analyze()
        before = self.pooled(1)
        self.assertEqual(before[0], 2)
        self.send_fix()  # revision 2
        # FIX_PLAN_5 A5: the overview-only report of revision 2 says in one sentence that no pooled link is given.
        kept = [item for item in self.reports() if item.kind == "overview"][-1]
        facts = provenance(csv_table(self.report_file(kept.id, "surveillance_overview.csv")))
        self.assertRegex(facts["Analysis run"], r"^none for revision 2; analyzed counts use the detailed analysis of "
                                                r"revision 1 \(\d{4}-\d\d-\d\d \d\d:\d\d UTC\); pooled linkage is not shown$")
        # S1: revision 1 rebuilt after the correction, and re-analyzed, links as before.
        self.assertEqual(self.pooled(1), before)
        with redirect_stdout(io.StringIO()):
            status, message = study_views.run_detailed_analysis(self.study_id, self.owner_id, 1)
        self.assertEqual(status, "succeeded", message)
        with self.db.session() as session:
            rerun = session.scalars(select(Report).where(Report.study_id == self.study_id, Report.kind == "analysis")
                                    .order_by(Report.id.desc())).first()
            self.assertEqual((rerun.overview["pooled"]["linked"], rerun.overview["pooled"]["link_note"]), before[:2])
        # S3: the run of revision 1 is not used to link revision 2.
        guard = ("Pooled linkage is not shown: a specimen ID was corrected in revision 2, after the analyzed revision "
                 "1. A detailed analysis of revision 2 links pooled libraries again.")  # FIX_PLAN_5 A6 wording
        self.assertEqual(self.pooled(2, 1), (None, guard, True))
        page = text_of(self.study_page())
        self.assertEqual(page.count(guard), 1)
        self.assert_not_shown(page, "give no Specimen_ID", "linked to the pooled analysis")
        csv = self.client.get(f"/studies/{self.study_id}/overview/surveillance_overview.csv").get_data(as_text=True)
        self.assertEqual(csv.count(guard), 1)
        self.assertNotIn("give no Specimen_ID", csv)
        pdf = self.pdf_text(f"/studies/{self.study_id}/overview/surveillance_overview.pdf")
        self.assertEqual(pdf.count(guard), 1)
        self.assertNotIn("give no Specimen_ID", pdf)
        # A run at the corrected revision links the same libraries to the corrected ID.
        self.analyze()
        self.assertEqual(self.pooled(2), (2, before[1], False))
        self.assertEqual(sorted(set(self.links(2).values())), ["HARBOR-LIMS|PW-0902", "HARBOR-LIMS|PW-0911"])
        # S2 (7): a new specimen registered later under the freed ID gets none of the earlier libraries.
        self.send("new-0901", "2027-03-22", (register_of(POOLED_REGISTER, ["PW-0901"], Collection_Date="2027-03-20",
                                                         Received_Date="2027-03-21", Location_Name="Other Site"),
                                             "new.csv"), source="HARBOR-LIMS")  # revision 3
        self.assertEqual(self.pooled(3), (2, before[1], False))  # the run of revision 2: no correction after it
        self.analyze()
        self.assertNotIn("HARBOR-LIMS|PW-0901", self.links(3).values())
        self.assertEqual(self.pooled(3)[0], 2)

    def test_an_unrelated_correction_keeps_the_links_of_an_earlier_run(self):
        self.send_harbor()
        self.analyze()
        before = self.pooled(1)
        fixed = edited(POOLED_REGISTER, {"PW-0903": {"Specimen_ID": "PW-0913"}})  # no library names PW-0903
        self.send("fix-0903", "2027-03-02", (register_of(fixed, ["PW-0913"]), "fix.csv"), source="HARBOR-LIMS",
                  specimen_relabels="PW-0903 -> PW-0913")
        self.assertEqual(self.pooled(2, 1), before)

    def test_two_sources_no_library_links_to_the_other_source(self):
        # The verifier's s3_two_sources.py: RIVER-LIMS registers its own pooled PW-0901.
        self.send_harbor()
        self.send("river-pools", "2027-03-02", (register_of(POOLED_REGISTER, ["PW-0901"]), "river_pools.csv"),
                  source="RIVER-LIMS")
        self.analyze()
        self.assertEqual(self.links(2)["PL-0901-a"], "HARBOR-LIMS|PW-0901")
        self.send("fix", "2027-03-03", (register_of(FIXED_REGISTER, ["PW-0911"]), "fix.csv"),
                  {"file_snv": (FIXED_CALLS, "pool_calls.csv")}, source="HARBOR-LIMS",
                  specimen_relabels="PW-0901 -> PW-0911", scientific_mode="correct", note="Specimen_ID corrected")
        self.analyze()
        links = self.links(3)
        self.assertEqual((links["PL-0901-a"], links["PL-0901-b"]), ("HARBOR-LIMS|PW-0911", "HARBOR-LIMS|PW-0911"))
        self.assertNotIn("RIVER-LIMS|PW-0901", links.values())

    def test_a4_another_sources_correction_of_its_own_specimen_keeps_the_links(self):
        # The verifier's s3_guard.py test_other_source: HARBOR's libraries name HARBOR's own PW-0901; RIVER-LIMS
        # corrects ITS PW-0901. The libraries link inside HARBOR, so the linked count is shown.
        self.send_harbor()
        self.send("river-pools", "2027-03-02", (register_of(POOLED_REGISTER, ["PW-0901"]), "river.csv"),
                  source="RIVER-LIMS")
        self.analyze()
        before = self.pooled(2)
        self.assertEqual(before[0], 2)
        fixed = register_of(edited(POOLED_REGISTER, {"PW-0901": {"Specimen_ID": "PW-0991"}}), ["PW-0991"])
        self.send("river-fix", "2027-03-03", (fixed, "fix.csv"), source="RIVER-LIMS",
                  specimen_relabels="PW-0901 -> PW-0991")
        self.assertEqual(self.pooled(3, 2), before)
        self.assert_not_shown(text_of(self.study_page()), "Pooled linkage is not shown")

    def test_a4_the_guard_stays_for_a_placeholder_the_correcting_source_and_a_source_without_the_id(self):
        def run_with(libraries):
            manifest = {"library_specimens": {name: {"specimen": "PW-0901", "source": source}
                                              for name, source in libraries.items()}}
            return SimpleNamespace(input_manifest=manifest, analyzed={})

        harbor = pd.DataFrame({"Sample_Kind": ["pooled"], "Source_System": ["HARBOR-LIMS"],
                               "Specimen_ID": ["PW-0901"]})
        river_only = harbor.assign(Source_System="RIVER-LIMS")
        placeholder = {"sequences": set(), "pooled_specimens": {"PW-0901"}, "pooled_libraries": set(),
                       "pooled_specimen_column": True}
        named = {**placeholder, "pooled_specimens": set()}
        cases = {"another source with its own PW-0901": (run_with({"L1": "HARBOR-LIMS"}), named, harbor, False),
                 "a placeholder (no source)": (run_with({}), placeholder, harbor, True),
                 "a library of the correcting source": (run_with({"L1": "RIVER-LIMS"}), named, river_only, True),
                 "a source without that ID": (run_with({"L1": "HARBOR-LIMS"}), named, river_only, True)}
        with patch("studies.state.id_corrections", return_value=[(2, "RIVER-LIMS", "PW-0901", "PW-0991")]):
            for name, (run, ids, table, guarded) in cases.items():
                with self.subTest(name):
                    blocked = corrected_since(None, self.study_id, run, ids, 1, 2, table)
                    self.assertEqual(blocked is not None, guarded, blocked)

    def test_a8_a_run_without_library_ids_that_links_nothing_says_so(self):
        table = pd.DataFrame({"Sample_Kind": ["pooled"], "Source_System": ["HARBOR-LIMS"], "Specimen_ID": ["PW-0901"],
                              "Specimen_Key": ["HARBOR-LIMS|PW-0901"]})
        ids = {"sequences": set(), "pooled_specimens": {"PW-0999"}, "pooled_libraries": set(),
               "pooled_specimen_column": True}
        overview = {"pooled": {"linked": None, "link_note": ""}, "gaps": []}
        link_pooled(overview, table, table, SimpleNamespace(input_manifest={}, analyzed={}), ids)
        note = overview["pooled"]["link_note"]
        self.assertIn("(0 specimen(s) of the revision; this run did not record its library IDs)", note)
        self.assertNotIn("0 libraries", note)

    def test_an_individual_specimen_correction_keeps_its_representative_link(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        self.analyze()
        with self.db.session() as session:
            before = study_overview(session, session.get(Study, self.study_id), 1,
                                    latest_successful_run(session, self.study_id))["linkage"]["linked"]
        fixed = edited(COHORT, {"KX-0102": {"Specimen_ID": "KX-0112"}})
        self.send("fix", "2027-03-02", (register_of(fixed, ["KX-0112"]), "fix.csv"),
                  specimen_relabels="KX-0102 -> KX-0112")
        self.analyze()
        with self.db.session() as session:
            after = study_overview(session, session.get(Study, self.study_id), 2,
                                   latest_successful_run(session, self.study_id))["linkage"]["linked"]
        self.assertEqual(after, before)
        self.assertGreater(after, 0)


class WebAndCommandLineTest(RelabelCase):
    def post_batch(self, client, token, key, content, corrections):
        response = client.post(f"/studies/{self.study_id}/batches/new", data={
            "_csrf": token, "source_namespace": SOURCE, "batch_key": key, "source_snapshot": "2026-12-03",
            "mode": "delta", "specimen_relabels": corrections, "register": (io.BytesIO(content), "register.csv")},
            content_type="multipart/form-data")
        return response

    def test_the_form_offers_the_corrections_and_the_preview_shows_them(self):
        client, token = self.login("owner")
        form = client.get(f"/studies/{self.study_id}/batches/new").get_data(as_text=True)
        self.assertIn('name="specimen_relabels"', form)
        self.assertIn("Specimen ID corrections", form)
        response = self.post_batch(client, token, "fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                   "DEMO-SP008 -> DEMO-SP018")
        self.assertEqual(response.status_code, 302)
        page = client.get(response.headers["Location"]).get_data(as_text=True)
        self.assertIn("Committing this batch gives specimen DEMO-SP008 the ID DEMO-SP018 (same specimen, history "
                      "kept).", flat(page))
        self.assertNotIn("(not applied)", page)
        self.assertIn("Commit this batch", page)
        self.assertIn("DEMO-SP008 -> DEMO-SP018</textarea>", page)  # "Stage these files again as..." keeps it
        batch_id = int(response.headers["Location"].rsplit("/", 1)[1])
        commit = client.post(f"/studies/{self.study_id}/batches/{batch_id}/commit", data={"_csrf": token},
                             follow_redirects=True)
        self.assertIn(CORRECTED, flat(commit.get_data(as_text=True)))
        self.assertEqual(self.specimen_row("DEMO-SP018").id, self.internal)

    def test_a_malformed_line_in_the_form_is_a_problem_naming_it(self):
        client, token = self.login("owner")
        response = self.post_batch(client, token, "fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                   "DEMO-SP008 => DEMO-SP018")
        page = flat(client.get(response.headers["Location"]).get_data(as_text=True))
        self.assertIn("Specimen ID correction line “DEMO-SP008 => DEMO-SP018” is not of the form OLD_ID -> NEW_ID",
                      page)
        self.assertNotIn("Commit this batch", page)

    def test_a_viewer_and_an_archived_study_are_refused(self):
        client, token = self.login("viewer")
        response = self.post_batch(client, token, "fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                   "DEMO-SP008 -> DEMO-SP018")
        self.assertEqual(response.status_code, 403)
        with self.db.session() as session:
            session.get(Study, self.study_id).archived_at = session.get(Study, self.study_id).created_at
        client, token = self.login("owner")
        response = self.post_batch(client, token, "fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                   "DEMO-SP008 -> DEMO-SP018")
        self.assertEqual(response.status_code, 403)
        self.assertIn(auth.ARCHIVED_REFUSAL, response.get_data(as_text=True))
        self.assertEqual(self.specimen_row("DEMO-SP008").id, self.internal)
        self.assertEqual(self.count(ImportBatch), 1)

    def test_the_command_line_takes_relabel_old_new(self):
        import manage_studies

        path = self.folder / "fixed.csv"
        path.write_bytes(register(sp008_as("DEMO-SP018", "2026-12-03")))
        output = io.StringIO()
        with redirect_stdout(output):
            code = manage_studies.main(["--database-url", self.url, "--artifact-dir", str(self.folder / "artifacts"),
                                        "import-batch", str(self.study_id), "--user", "owner", "--source", SOURCE,
                                        "--key", "fixed", "--snapshot", "2026-12-03", str(path),
                                        "--relabel", "DEMO-SP008", "DEMO-SP018"])
        self.assertEqual(code, 0, output.getvalue())
        self.assertIn(CORRECTED, output.getvalue())
        self.assertEqual(self.specimen_row("DEMO-SP018").id, self.internal)

    def command(self, *relabel):
        import manage_studies

        path = self.folder / "fixed.csv"
        path.write_bytes(register(sp008_as("DEMO-SP018", "2026-12-03")))
        output = io.StringIO()
        with redirect_stdout(output):
            code = manage_studies.main(["--database-url", self.url, "--artifact-dir", str(self.folder / "artifacts"),
                                        "import-batch", str(self.study_id), "--user", "owner", "--source", SOURCE,
                                        "--key", "fixed-" + str(len(relabel[0])), "--snapshot", "2026-12-03",
                                        str(path), "--relabel", *relabel])
        return code, output.getvalue()

    def test_an_empty_id_on_the_command_line_needs_both_ids(self):
        for pair in (("DEMO-SP008", ""), ("", "DEMO-SP018")):
            code, output = self.command(*pair)
            self.assertIn("rejected", output)
            self.assertIn("Specimen ID correction: both IDs are required (OLD_ID -> NEW_ID).", output)
            self.assertNotIn("line", output)
        self.assertEqual(self.specimen_row("DEMO-SP008").id, self.internal)

    def page_of(self, client, response):
        return flat(client.get(response.headers["Location"]).get_data(as_text=True))

    def test_the_batch_page_states_the_correction_only_as_what_it_is(self):
        client, token = self.login("owner")
        merge = self.post_batch(client, token, "merge", register(sp008_as("DEMO-SP007", "2026-12-03")),
                                "DEMO-SP008 -> DEMO-SP007")
        page = self.page_of(client, merge)
        self.assertIn("Requested specimen ID correction(s): DEMO-SP008 -> DEMO-SP007 (not applied).", page)
        self.assertNotIn("Committing this batch gives", page)
        content = register(sp008_as("DEMO-SP018", "2026-12-03"))
        first = self.post_batch(client, token, "fixed", content, "DEMO-SP008 -> DEMO-SP018")
        first_id = int(first.headers["Location"].rsplit("/", 1)[1])
        client.post(f"/studies/{self.study_id}/batches/{first_id}/commit", data={"_csrf": token})
        page = flat(client.get(first.headers["Location"]).get_data(as_text=True))
        self.assertIn(CORRECTED, page)  # the commit message says it once
        self.assertNotIn("Committing this batch gives", page)
        self.assertNotIn("(not applied)", page)
        again = self.post_batch(client, token, "fixed", content, "DEMO-SP008 -> DEMO-SP018")
        page = self.page_of(client, again)
        self.assertIn("committing it again changes nothing", page)
        self.assertIn("Requested specimen ID correction(s): DEMO-SP008 -> DEMO-SP018 (not applied).", page)
        self.assertNotIn("Committing this batch gives", page)
        again_id = int(again.headers["Location"].rsplit("/", 1)[1])
        client.post(f"/studies/{self.study_id}/batches/{again_id}/commit", data={"_csrf": token})
        page = flat(client.get(again.headers["Location"]).get_data(as_text=True))
        self.assertIn("no-op", page)
        self.assertIn("(not applied)", page)

    def test_a_field_longer_than_the_limit_is_refused_not_cut(self):
        client, token = self.login("owner")
        text = "DEMO-SP008 -> DEMO-SP018\n" + "x" * 20000
        page = self.page_of(client, self.post_batch(client, token, "fixed",
                                                    register(sp008_as("DEMO-SP018", "2026-12-03")), text))
        self.assertIn("Specimen ID corrections: at most 20,000 characters in one batch; split the corrections over "
                      "several batches.", page)
        self.assertNotIn("Commit this batch", page)
        self.assertNotIn("DEMO-SP008 -&gt; DEMO-SP018", page)  # nothing of the field is used
        self.assertEqual(self.specimen_row("DEMO-SP008").id, self.internal)

    def test_restage_and_apply_mapping_keep_the_corrections_and_check_access(self):
        client, token = self.login("owner")
        staged = self.post_batch(client, token, "fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                 "DEMO-SP008 -> DEMO-SP018")
        batch_id = int(staged.headers["Location"].rsplit("/", 1)[1])
        restage = f"/studies/{self.study_id}/batches/{batch_id}/restage"
        mapping = f"/studies/{self.study_id}/batches/{batch_id}/mapping"
        viewer, viewer_token = self.login("viewer")
        for url in (restage, mapping):
            self.assertEqual(viewer.post(url, data={"_csrf": viewer_token}).status_code, 403)
            self.assertEqual(client.post(url, data={}).status_code, 400)  # no CSRF token
        response = client.post(restage, data={"_csrf": token, "scientific_mode": "add",
                                              "specimen_relabels": "DEMO-SP008 -> DEMO-SP018"})
        again = int(response.headers["Location"].rsplit("/", 1)[1])
        self.assertEqual(self.summary(again)["relabels"], [["DEMO-SP008", "DEMO-SP018"]])
        response = client.post(f"/studies/{self.study_id}/batches/{again}/mapping", data={"_csrf": token})
        mapped = int(response.headers["Location"].rsplit("/", 1)[1])
        self.assertEqual(self.summary(mapped)["relabels"], [["DEMO-SP008", "DEMO-SP018"]])
        with self.db.session() as session:
            session.get(Study, self.study_id).archived_at = session.get(Study, self.study_id).created_at
        for url in (f"/studies/{self.study_id}/batches/{mapped}/restage",
                    f"/studies/{self.study_id}/batches/{mapped}/mapping"):
            self.assertEqual(client.post(url, data={"_csrf": token}).status_code, 403)
        self.assertEqual(self.specimen_row("DEMO-SP008").id, self.internal)

    def test_a_simulated_study_states_the_correction_as_any_other(self):
        with self.db.session() as session:
            session.get(Study, self.study_id).synthetic = True
        _, status, message = self.relabel("fixed", register(sp008_as("DEMO-SP018", "2026-12-03")),
                                          [["DEMO-SP008", "DEMO-SP018"]])
        self.assertEqual(status, "committed", message)
        self.assertIn(CORRECTED, message)
        client, _ = self.login("viewer")
        page = flat(client.get(f"/studies/{self.study_id}/specimens/{self.internal}").get_data(as_text=True))
        self.assertIn("Earlier ID: DEMO-SP008, corrected in revision 2", page)
        study = flat(client.get(f"/studies/{self.study_id}").get_data(as_text=True))
        self.assertIn("simulated", study.lower())


class UnreadableFileCorrectionTest(WebCase):
    """FIX_PLAN_5 B5: only a correction of a pooled specimen reads the study's retained scientific files."""

    def lose(self, name):
        """The retained file `name` as a file saved without a unit index whose stored bytes are gone."""

        from sqlalchemy import update
        from studies import inputs
        with self.db.session() as session:
            session.execute(update(Artifact).where(Artifact.filename == name).values(units=None))
            key = session.scalars(select(Artifact.storage_key).where(Artifact.filename == name)).first()
        inputs.LEGACY_INDEX.clear()
        for path in (self.folder / "artifacts").rglob("*"):
            if path.is_file() and key in str(path).replace("\\", "/"):
                path.unlink()

    def test_b5_an_individual_specimen_correction_commits_while_an_unrelated_file_is_unreadable(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)
        fixed = register_of(edited(COHORT, {"KX-0102": {"Specimen_ID": "KX-0112"}}), ["KX-0112"])
        _, staged_before = self.stage("fix-1", "2027-03-02", (fixed, "fix.csv"),
                                      specimen_relabels="KX-0102 -> KX-0112")
        self.lose("isolate_genomes.fasta")
        page, _ = self.stage("fix-2", "2027-03-02", (fixed, "fix2.csv"), specimen_relabels="KX-0102 -> KX-0112")
        self.assertNotIn("could not be read back", text_of(page))  # staging is not held up
        self.assertIn("Commit this batch", page)
        study = text_of(self.commit(staged_before))  # nor the commit of a batch staged before the file was lost
        self.assertNotIn("could not be read back", study)
        with self.db.session() as session:
            self.assertEqual(session.get(ImportBatch, staged_before).status, "committed")
            self.assertIsNotNone(session.scalars(select(Specimen).where(Specimen.external_id == "KX-0112")).first())

    def test_b5_a_pooled_specimen_correction_is_still_refused_while_a_file_is_unreadable(self):
        self.send("pools-feb", "2027-03-01", (register_of(POOLED_REGISTER), "harbor_pools.csv"), POOLED_FILES,
                  source="HARBOR-LIMS")
        self.lose("pool_calls.csv")
        page, _ = self.stage("fix", "2027-03-02", (register_of(FIXED_REGISTER, ["PW-0911"]), "fix.csv"),
                             source="HARBOR-LIMS", specimen_relabels="PW-0901 -> PW-0911")
        self.assertNotIn("Commit this batch", page)
        self.assertIn("A retained scientific file of this study could not be read back", text_of(page))


if __name__ == "__main__":
    unittest.main()
