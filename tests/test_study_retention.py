"""Saved studies: schema upgrade, identity rules, retention and robustness of the import and the study pages.

Each case goes through the route or function a user or the command line would use (the import service with
files, the web pages, manage_studies.main). Rows are written directly only to imitate an account being
deactivated or a file being damaged on disk. Files are the invented ones in tests/fixtures; expected values are
written in the assertions. MAFFT is the project's fake and GeoNames is switched off.
"""

import io
import os
import re
import sqlite3
import sys
import unittest
import zipfile
from pathlib import Path
from time import monotonic
from unittest.mock import patch

from alembic import command
from flask import Flask
from sqlalchemy import func, select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_studies import BATCH_A, BATCH_B  # noqa: E402
from test_study_corrections import (CALLS, COHORT, GENOMES, REFERENCE_FASTA, SHEET, SOURCE, CorrectionCase,  # noqa: E402
                                    RunCase, csv, fasta_of, flat, records_of, table, with_base)

import app as web  # noqa: E402
import manage_studies  # noqa: E402
import study_views  # noqa: E402
from genomics.chart_data import CHART_PREFIX  # noqa: E402
from studies import config  # noqa: E402
from studies.backup import backup, restore, verify  # noqa: E402
from studies.db import Database, alembic_config  # noqa: E402
from studies.ingest import commit_batch, import_batch, stage_batch  # noqa: E402
from studies.models import (AnalysisRun, Artifact, DatasetRevision, ImportBatch, InputSupersession, Report,  # noqa: E402
                            Specimen, Study, StudyChange, User, stored)
from studies.storage import sha256  # noqa: E402

FIRST_SCHEMA = "0001_persistent_studies"
# Batch A without its Snapshot_Date column, so it can be imported under any batch snapshot date.
REGISTER = csv(table(BATCH_A.decode("utf-8")).drop(columns=["Snapshot_Date"])).encode("utf-8")


class MigrationTest(CorrectionCase):
    """Deliverable 1: a database that already holds studies upgrades without losing a row."""

    def rows(self):
        connection = sqlite3.connect(self.folder / "studies.db")
        tables = [name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
                  if name != "alembic_version"]
        counts = {name: connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in tables}
        columns = {name: [row[1] for row in connection.execute(f"PRAGMA table_info({name})")] for name in tables}
        connection.close()
        return counts, columns

    def test_a_populated_database_of_the_first_schema_upgrades_and_the_study_still_opens(self):
        files = [(data.encode("utf-8"), name) for data, name in [(GENOMES, "genomes.fasta"), (SHEET, "sheet.csv"),
                                                                  (CALLS, "calls.csv")]]
        _, status, message = import_batch(self.db, self.store, self.study_id, self.owner_id, "DEMO-LIMS", "batch-A",
                                          "delta", "2026-12-02", [(BATCH_A, "register.csv"), *files,
                                                                  (REFERENCE_FASTA.encode(), "ref.fasta", "reference")])
        self.assertEqual(status, "committed", message)
        with self.db.session() as session:
            revision = session.scalars(select(DatasetRevision)).one()
            session.add(AnalysisRun(study_id=self.study_id, revision_id=revision.id, status="failed", error="test"))
        digest = self.inputs(1)[2]["inputs_digest"]
        # Back to the first schema: the columns and tables of migrations 0002 to 0004 are removed (each downgrade
        # runs), every older row stays.
        study_views.STATE["db"].dispose()
        at_head, _ = self.rows()
        command.downgrade(alembic_config(self.url), FIRST_SCHEMA)
        before, old_columns = self.rows()
        self.assertEqual(before, {name: at_head[name] for name in before})  # the downgrade lost no row
        self.assertNotIn("input_supersessions", before)
        self.assertNotIn("units", old_columns["artifacts"])
        self.assertNotIn("context", old_columns["studies"])
        self.assertNotIn("session_version", old_columns["users"])
        self.assertFalse({"external_identities", "invitations"} & set(before))
        self.assertEqual((before["users"], before["studies"], before["memberships"]), (3, 1, 2))
        self.assertEqual((before["specimens"], before["artifacts"], before["analysis_runs"], before["reports"]),
                         (8, 8, 1, 1))  # five uploads and the three files of the frozen overview report
        study_views.configure(self.url, self.folder / "artifacts")  # opening the database upgrades it
        self.db = study_views.database()
        after, new_columns = self.rows()
        self.assertEqual({name: after[name] for name in before}, before)  # no row lost, none invented
        self.assertEqual((after["input_supersessions"], after["study_changes"], after["source_mappings"]), (0, 0, 0))
        self.assertEqual((after["external_identities"], after["invitations"]), (0, 0))
        for name, added in [("users", ["session_version"]), ("studies", ["context", "nextstrain"]),
                            ("artifacts", ["units"]),
                            ("import_batches", ["scientific_mode", "correction_note"]),
                            ("analysis_runs", ["input_manifest", "inputs_digest"])]:
            self.assertEqual(new_columns[name], old_columns[name] + added)
        with self.db.session() as session:  # rows written before the upgrade read as "not specified" / "add"
            study, batch = session.get(Study, self.study_id), session.scalars(select(ImportBatch)).one()
            self.assertIsNone(study.context)
            self.assertEqual((stored(study.context, {}), stored(batch.scientific_mode, "add")), ({}, "add"))
            self.assertIsNone(session.scalars(select(Artifact).where(Artifact.role == "fasta")).one().units)
            self.assertEqual(session.scalars(select(User.session_version)).all(), [0, 0, 0])  # accounts read 0
        self.assertEqual(self.numbers()[:3], (8, 6, 4))
        self.assertEqual(self.inputs(1)[2]["inputs_digest"], digest)  # the same inputs without stored unit indexes
        client, _ = self.login("viewer")
        page = client.get(f"/studies/{self.study_id}")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Cumulative through revision 1", page.get_data(as_text=True))
        self.assertEqual(client.get(f"/studies/{self.study_id}/history").status_code, 200)
        with self.db.session() as session:  # the preview record as the earlier version wrote it: no newer keys
            batch = session.scalars(select(ImportBatch)).one()
            batch.summary = {key: value for key, value in batch.summary.items()
                             if key not in ("scientific", "analysis_check", "based_on_revision", "mapping")}
            batch_id = batch.id
        batch_page = client.get(f"/studies/{self.study_id}/batches/{batch_id}")
        self.assertEqual(batch_page.status_code, 200)
        self.assertIn("genomes.fasta", batch_page.get_data(as_text=True))
        # A correction of a record that was committed before the upgrade works on the upgraded database.
        fix = [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}).encode(), "fix.fasta")]
        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, "DEMO-LIMS", "fix-1", "delta",
                               "2026-12-03", fix, "cli", scientific_mode="correct", note="resequenced")
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")
        command.check(alembic_config(self.url))  # the models and the migrations still describe the same schema

    def test_backup_and_restore_keep_the_correction_decisions(self):
        self.first_batch()
        fix = [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}), "fix.fasta")]
        self.assertEqual(self.send("fix-1", fix, mode="correct")[1], "committed")
        digest = self.inputs(2)[2]["inputs_digest"]
        archive = self.folder / "backup.zip"
        manifest = backup(self.url, self.folder / "artifacts", archive)
        self.assertEqual((manifest["rows"]["input_supersessions"], manifest["rows"]["study_changes"]), (1, 0))
        clean = self.folder / "restored"
        url = f"sqlite:///{(clean / 'studies.db').as_posix()}"
        report = restore(archive, url, clean / "files")
        self.assertEqual((report["problems"], report["matches_manifest"]), ([], True))
        restored = Database(url)
        try:
            with restored.session() as session:
                from studies.assembly import assemble
                from studies.storage import LocalArtifactStore

                again = assemble(session, LocalArtifactStore(clean / "files"), self.study_id, 2)[2]
                self.assertEqual(session.scalar(select(func.count()).select_from(InputSupersession)), 1)
            self.assertEqual(again["inputs_digest"], digest)
        finally:
            restored.dispose()

    def test_a_backup_made_before_the_new_tables_existed_still_matches_after_restore(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        study_views.STATE["db"].dispose()
        command.downgrade(alembic_config(self.url), FIRST_SCHEMA)
        archive = self.folder / "old_backup.zip"
        manifest = backup(self.url, self.folder / "artifacts", archive)
        self.assertEqual(manifest["schema"], FIRST_SCHEMA)
        self.assertNotIn("input_supersessions", manifest["rows"])
        clean = self.folder / "restored"
        report = restore(archive, f"sqlite:///{(clean / 'studies.db').as_posix()}", clean / "files")
        self.assertEqual((report["problems"], report["matches_manifest"]), ([], True))
        self.assertEqual(report["rows"]["input_supersessions"], 0)
        study_views.configure(self.url, self.folder / "artifacts")  # for the clean-up of this test


class IdentityTest(CorrectionCase):
    """Deliverable 3: one representative sequence per specimen, checked on the state after the batch."""

    header = "Specimen_ID,Sample_Kind,Representative_Sequence_ID,Sequenced,Genome_QC_Status\n"

    def register(self, key, rows, source="LAB-A", snapshot="2026-11-20"):
        content = (self.header + "".join(row + "\n" for row in rows)).encode("utf-8")
        return import_batch(self.db, self.store, self.study_id, self.owner_id, source, key, "delta", snapshot,
                            [(content, "register.csv")])

    def test_the_same_specimen_id_in_two_sources_cannot_share_a_representative(self):
        self.assertEqual(self.register("a-1", ["0001,individual,SEQ-1,yes,pass"])[1], "committed")
        _, status, message = self.register("b-1", ["0001,individual,SEQ-1,yes,pass"], source="LAB-B")
        self.assertEqual(status, "rejected")
        self.assertIn("Row 2, Representative_Sequence_ID: sequence SEQ-1 would represent 0001 (LAB-A) and 0001 (LAB-B)",
                      message)
        self.assertNotIn("at the same time", message)  # not described as a concurrent import
        self.assertEqual(self.count(Specimen), 1)
        self.assertEqual(self.register("b-2", ["0001,individual,SEQ-2,yes,pass"], source="LAB-B")[1], "committed")
        self.assertEqual(self.count(Specimen), 2)  # the same ID in two sources: two specimens, both counted
        with self.db.session() as session:
            owners = session.execute(select(Specimen.source_namespace, Specimen.representative_sequence_id)
                                     .order_by(Specimen.source_namespace)).all()
        self.assertEqual([tuple(row) for row in owners], [("LAB-A", "SEQ-1"), ("LAB-B", "SEQ-2")])

    def test_an_owner_listed_in_the_batch_keeps_its_sequence_unless_the_batch_changes_it(self):
        self.assertEqual(self.register("a-1", ["S1,individual,SEQ-1,yes,pass"])[1], "committed")
        _, status, message = self.register("a-2", ["S1,individual,,yes,pass", "S2,individual,SEQ-1,yes,pass"],
                                           snapshot="2026-11-21")
        self.assertEqual(status, "rejected")  # the blank cell keeps SEQ-1 on S1, so S2 cannot take it
        self.assertIn("sequence SEQ-1 would represent S1 (LAB-A) and S2 (LAB-A)", message)
        self.assertIn("Row 3", message)

    def test_a_representative_moves_between_specimens_inside_one_batch(self):
        self.assertEqual(self.register("a-1", ["S1,individual,SEQ-1,yes,pass", "S3,individual,SEQ-3,yes,pass"])[1],
                         "committed")
        moves = [("to-a-new-specimen", "2026-11-21", ["S2,individual,SEQ-1,yes,pass", "S1,individual,CLEAR,yes,pending"]),
                 ("a-swap", "2026-11-22", ["S2,individual,SEQ-3,yes,pass", "S3,individual,SEQ-1,yes,pass"])]
        for key, snapshot, rows in moves:
            _, status, message = self.register(key, rows, snapshot=snapshot)
            self.assertEqual(status, "committed", message)
        with self.db.session() as session:
            owners = dict(session.execute(select(Specimen.external_id, Specimen.representative_sequence_id)).all())
        self.assertEqual(owners, {"S1": None, "S2": "SEQ-3", "S3": "SEQ-1"})

    def test_a_refusal_by_the_database_is_not_called_a_concurrent_import(self):
        self.assertEqual(self.register("a-1", ["S1,individual,SEQ-1,yes,pass"])[1], "committed")
        with patch("studies.ingest.representative_clashes", return_value=[]):  # as if the preview check had a gap
            _, status, message = self.register("a-2", ["S2,individual,SEQ-1,yes,pass"], snapshot="2026-11-21")
        self.assertEqual(status, "failed")
        self.assertIn("This was not a concurrent import", message)
        self.assertIn("nothing was imported", message)
        self.assertEqual((self.count(Specimen), self.count(DatasetRevision)), (1, 1))

    def test_a_problem_on_the_merged_specimen_names_the_row_and_the_column(self):
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "committed")
        update = b"Specimen_ID,Sample_Kind,Genome_QC_Status\nDEMO-SP006,individual,pass\nDEMO-SP007,individual,pass\n"
        _, status, message = self.batch("qc-only", "2026-12-03", update)
        self.assertEqual(status, "rejected")
        self.assertIn("Row 3, Genome_QC_Status (DEMO-SP007): a genome-QC pass needs Sequenced = yes. The study holds "
                      "Sequenced = no for this specimen and this row does not change it.", message)
        self.assertEqual(self.numbers()[:3], (8, 6, 4))
        typed = b"Specimen_ID,Sample_Kind,Genotype\nDEMO-SP005,individual,Genotype C\n"
        _, status, message = self.batch("type-only", "2026-12-03", typed)
        self.assertIn("Row 2, Genotype (DEMO-SP005): a Genotype needs its Typing_Scheme.", message)

    def test_a_source_name_that_differs_only_by_case_or_spaces_is_refused(self):
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "committed")
        for name in ("demo-lims", "DEMO- LIMS"):
            _, status, message = import_batch(self.db, self.store, self.study_id, self.owner_id, name, "again",
                                              "delta", "2026-12-03", [(REGISTER, "register.csv")])
            self.assertEqual(status, "rejected")
            self.assertIn("differs from this study's “DEMO-LIMS” only by letter case or spaces", message)
        self.assertEqual(self.count(Specimen), 8)  # never counted a second time under another spelling
        _, status, _ = import_batch(self.db, self.store, self.study_id, self.owner_id, "OTHER-LAB", "other-1", "delta",
                                    "2026-12-03", [(REGISTER.replace(b"DEMO-SEQ", b"OTHER-SEQ"), "register.csv")])
        self.assertEqual(status, "committed")  # a really different source may repeat the specimen IDs
        self.assertEqual(self.count(Specimen), 16)

    def test_a_sequence_id_from_another_source_is_a_stated_repeat_or_a_conflict(self):
        self.first_batch()  # from HARBOR-LIMS
        one = fasta_of(records_of(GENOMES), only={"ISO-KX0102", "ISO-KX0103"})
        other = [(one.encode(), "partner.fasta")]
        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, "PARTNER-LAB", "p-1", "delta",
                               "2026-11-21", other, "cli")
        batch = self.row(batch_id)
        self.assertEqual(batch.status, "staged")
        self.assertIn("Sequence record ISO-KX0102, ISO-KX0103: already imported from source HARBOR-LIMS with identical "
                      "content; treated as the same record.", batch.summary["scientific"]["notes"])
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "no-op")
        changed = fasta_of(with_base(GENOMES, "ISO-KX0102", 2, "A"), only={"ISO-KX0102", "ISO-KX0103"})
        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, "PARTNER-LAB", "p-2", "delta",
                               "2026-11-21", [(changed.encode(), "partner.fasta")], "cli")
        batch = self.row(batch_id)
        self.assertEqual(batch.status, "rejected")  # scientific record IDs are unique in a study, across sources
        self.assertIn("ISO-KX0102: already in the study with different content, in genomes.fasta (batch files-1, "
                      "revision 1, source HARBOR-LIMS)", batch.summary["conflicts"][0])
        self.assertIn("rename it", batch.summary["conflicts"][0])

    def test_the_library_to_specimen_relation_follows_the_files_in_use_at_each_revision(self):
        self.first_batch()
        links = self.inputs(1)[2]["library_specimens"]
        self.assertEqual({library: item["specimen"] for library, item in links.items()},
                         {"PL-0901-a": "PW-0901", "PL-0901-b": "PW-0901", "PL-0902-a": "PW-0902"})
        self.assertEqual(links["PL-0901-a"]["source"], SOURCE)
        calls = table(CALLS)
        moved = calls[calls["Sample_ID"].eq("PL-0901-b")].assign(Specimen_ID="PW-0903")
        self.assertEqual(self.send("relink", [(csv(moved), "pl0901b.csv")], mode="correct")[1], "committed")
        self.assertEqual(self.inputs(2)[2]["library_specimens"]["PL-0901-b"]["specimen"], "PW-0903")
        self.assertEqual(self.inputs(1)[2]["library_specimens"]["PL-0901-b"]["specimen"], "PW-0901")
        self.assertEqual(self.count(Specimen), 0)  # a library never creates a specimen

    def test_a_withdrawn_or_renamed_sequence_is_said_to_leave_its_specimen_unlinked(self):
        register = (COHORT.replace("2027-03-01", ""), "register.csv")
        self.assertEqual(self.send("files-1", [register, *self.first_files])[1], "committed")
        renamed = records_of(GENOMES)
        header, sequence = renamed.pop("ISO-KX0102")
        renamed = {"ISO-KX0102.2": (header.replace("ISO-KX0102", "ISO-KX0102.2"), sequence)}
        batch_id = self.stage("new-version", [(fasta_of(renamed), "kx0102_v2.fasta")], mode="correct", note="v2")
        batch = self.row(batch_id)
        self.assertEqual(batch.status, "staged", batch.summary)
        self.assertEqual(batch.summary["scientific"]["changed"][0]["replaces"][0]["unit"], "ISO-KX0102")
        self.assertIn("Specimen KX-0102 (HARBOR-LIMS) names sequence ISO-KX0102 as its representative; after this batch "
                      "that record is replaced by ISO-KX0102.2. Update the register, or this genome will be shown as "
                      "not linked.", batch.summary["warnings"])


class SyntheticFlagTest(CorrectionCase):
    def test_a_study_created_as_simulated_keeps_that_label_on_its_pages_and_exports(self):
        client, token = self.login("owner")
        response = client.post("/studies/", data={"_csrf": token, "name": "Simulated cohort", "synthetic": "on"})
        self.assertEqual(response.status_code, 302)
        with self.db.session() as session:
            created = session.scalars(select(Study).order_by(Study.id.desc())).first()
            self.assertTrue(created.synthetic)
            study_id = created.id
        _, status, _ = import_batch(self.db, self.store, study_id, self.owner_id, "DEMO-LIMS", "batch-A", "delta",
                                    "2026-12-02", [(BATCH_A, "register.csv")])
        self.assertEqual(status, "committed")
        page = flat(client.get(f"/studies/{study_id}").get_data(as_text=True))
        self.assertIn("Simulated records", page)
        self.assertIn("Simulated study records (not real surveillance data)", page)  # FIX_PLAN_2 E7
        with self.db.session() as session:
            report = session.scalars(select(Report).where(Report.study_id == study_id)).one()
            self.assertTrue(report.overview["synthetic"])
            csv_file = session.scalars(select(Artifact).where(Artifact.report_id == report.id,
                                                              Artifact.filename.like("%.csv"))).one()
        exported = client.get(f"/studies/{study_id}/files/{csv_file.id}").get_data(as_text=True)
        self.assertIn("Simulated study records (not real surveillance data)", exported)  # FIX_PLAN_2 E7

    def test_the_label_can_be_switched_on_by_an_owner_and_never_off(self):
        client, token = self.login("owner")
        self.assertNotIn("Simulated records", client.get(f"/studies/{self.study_id}").get_data(as_text=True))
        # The control is on the study settings page (owners only); the History page points there.
        self.assertIn(f'href="/studies/{self.study_id}/settings"',
                      client.get(f"/studies/{self.study_id}/history").get_data(as_text=True))
        history = client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
        self.assertIn("Label as simulated records", history)
        for _ in range(2):  # a second request changes nothing more
            self.assertEqual(client.post(f"/studies/{self.study_id}/synthetic", data={"_csrf": token}).status_code, 302)
        with self.db.session() as session:
            self.assertTrue(session.get(Study, self.study_id).synthetic)
            change = session.scalars(select(StudyChange)).one()
            self.assertEqual((change.kind, change.before, change.after, change.user_id),
                             ("synthetic", {"synthetic": False}, {"synthetic": True}, self.owner_id))
        history = client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
        self.assertNotIn("Label as simulated records", history)  # no control exists to remove the label
        self.assertIn("Simulated records", client.get(f"/studies/{self.study_id}").get_data(as_text=True))


class BatchRulesTest(CorrectionCase):
    """Deliverable 4: what a batch may be, said at the preview."""

    def staged(self, key, content, snapshot="2026-12-02", **options):
        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, options.pop("source", "DEMO-LIMS"),
                               key, options.pop("mode", "delta"), snapshot, [(content, options.pop("name",
                                                                                                    "register.csv"))])
        return self.row(batch_id)

    def test_the_snapshot_must_be_a_real_date_and_a_future_one_is_accepted_with_a_warning(self):
        for wrong in ("2026-13-45", "2026-02-30", "02/12/2026", ""):
            batch = self.staged("dated", BATCH_A, snapshot=wrong)
            self.assertEqual(batch.status, "rejected", wrong)
            self.assertIn("must be YYYY-MM-DD and a real calendar date", " ".join(batch.summary["problems"]))
        batch = self.staged("future", REGISTER, snapshot="2031-01-15")
        self.assertEqual(batch.status, "staged")  # never refused
        self.assertIn("The source snapshot date 2031-01-15 is in the future. It is imported as written",
                      " ".join(batch.summary["warnings"]))
        self.assertEqual(commit_batch(self.db, self.store, batch.id)[0], "committed")

    def test_values_longer_than_the_database_columns_are_refused_at_the_preview(self):
        long_id = "S" * 300
        content = f"Specimen_ID,Sample_Kind\n{long_id},individual\n".encode()
        batch = self.staged("long-id", content)
        self.assertEqual(batch.status, "rejected")
        self.assertIn("Row 2: a value is longer than 200 characters.", batch.summary["problems"])
        batch = self.staged("long-name", BATCH_A, name="r" * 300 + ".csv")
        self.assertEqual(batch.status, "rejected")
        self.assertIn("File names may have at most 255 characters", " ".join(batch.summary["problems"]))
        batch = self.staged("k" * 250, BATCH_A, source="s" * 150)
        self.assertEqual(batch.status, "rejected")
        self.assertIn("at most 120 characters and the batch key at most 200", " ".join(batch.summary["problems"]))
        self.assertEqual(self.count(Specimen), 0)

    def test_an_invalid_mode_gives_a_rejected_batch_not_an_error(self):
        batch = self.staged("odd-mode", BATCH_A, mode="everything")
        self.assertEqual(batch.status, "rejected")
        self.assertIn("Choose the import mode", " ".join(batch.summary["problems"]))

    def test_a_reused_key_is_a_conflict_at_the_preview_and_an_identical_repeat_is_announced(self):
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "committed")
        client, token = self.login("owner")

        def preview(content, snapshot):
            response = client.post(f"/studies/{self.study_id}/batches/new", data={
                "_csrf": token, "source_namespace": "DEMO-LIMS", "batch_key": "batch-A", "source_snapshot": snapshot,
                "mode": "delta", "register": (io.BytesIO(content), "register.csv")},
                content_type="multipart/form-data")
            return flat(client.get(response.headers["Location"]).get_data(as_text=True))

        page = preview(BATCH_B, "2026-12-06")
        self.assertIn("Batch key batch-A was already used for different content from DEMO-LIMS", page)
        self.assertIn("Changed content is a correction: stage it under a new batch key", page)
        self.assertNotIn("Commit this batch", page)
        page = preview(BATCH_A, "2026-12-02")
        self.assertIn("Identical to batch batch-A committed", page)
        self.assertIn("committing it again changes nothing", page)
        self.assertEqual(self.count(DatasetRevision), 1)

    def test_shortened_lists_say_so(self):
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "committed")
        rows = "".join(f"DEMO-SP00{number},individual,Site Z\n" for number in range(1, 6))
        update = ("Specimen_ID,Sample_Kind,Location_Name\n" + rows).encode()
        with patch("studies.ingest.PREVIEW_LIMIT", 2):
            batch = self.staged("sites", update, snapshot="2026-12-03")
        client, _ = self.login("viewer")
        page = flat(client.get(f"/studies/{self.study_id}/batches/{batch.id}").get_data(as_text=True))
        self.assertIn("Showing the first 2 of 5 changed specimens; all of them are imported.", page)
        bad = ("Specimen_ID,Sample_Kind,Sequenced,Genome_QC_Status\n"
               + "".join(f"X{number},individual,no,pass\n" for number in range(7))).encode()
        _, status, message = self.batch("bad", "2026-12-03", bad)
        self.assertEqual(status, "rejected")
        self.assertIn("Row 2, Genome_QC_Status (X0)", message)
        self.assertTrue(message.endswith("(+2 more)."), message)  # plan 5, B4: the list ends with a full stop  # five of the seven problems, and how many are left

    def test_every_revision_has_exactly_one_frozen_overview_report_whatever_the_channel(self):
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "committed")  # the command-line channel
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "no-op")
        study_views.refresh_overview_report(self.study_id)  # a repeated request for the same revision
        self.assertEqual(self.batch("batch-B", "2026-12-06", BATCH_B)[1], "committed")
        with self.db.session() as session:
            reports = session.execute(select(DatasetRevision.number, func.count(Report.id))
                                      .join(Report, Report.revision_id == DatasetRevision.id)
                                      .group_by(DatasetRevision.number)).all()
        self.assertEqual(sorted(reports), [(1, 1), (2, 1)])

    def test_many_sequence_batches_stay_one_assembled_file(self):
        records = records_of(GENOMES)
        ids = sorted(records)
        for number, record_id in enumerate(ids):
            status = self.send(f"week-{number}", [(fasta_of(records, only={record_id}), f"week{number}.fasta",
                                                   "fasta")])[1]
            self.assertEqual(status, "committed")
        files, problems, manifest = self.inputs(len(ids))
        self.assertEqual((problems, [name for _, name, _ in files]), ([], ["sequences_combined.fasta"]))
        self.assertEqual(sorted(records_of(files[0][0].decode())), ids)
        self.assertEqual(manifest["units_used"], 5)


class RobustnessTest(RunCase):
    """Deliverable 4: reopening after cache expiry, damaged files, ownership of result files."""

    def analyzed_study(self):
        self.first_batch()
        seen = {}
        real = study_views.persist_run

        def spy(study_id, run_id, number, page, result):
            seen["owner_before_saving"] = web.RESULT_OWNERS.get(page["download_id"])
            return real(study_id, run_id, number, page, result)

        with patch("study_views.persist_run", side_effect=spy):
            status, message = self.analyze()
        self.assertEqual(status, "succeeded", message)
        client, _ = self.login("owner")
        page = client.get(f"/studies/{self.study_id}").get_data(as_text=True)
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/", page).group(1)
        return client, download_id, seen

    def test_result_files_belong_to_the_study_from_the_moment_they_are_cached(self):
        client, download_id, seen = self.analyzed_study()
        self.assertEqual(seen["owner_before_saving"], self.study_id)
        chart = next(name for name in web.RESULT_DOWNLOADS[download_id][1] if name.startswith(CHART_PREFIX))
        chart_url = f"/results/{download_id}/chart-data/{chart[len(CHART_PREFIX):]}"
        outsider, _ = self.login("outsider")
        for visitor in (outsider, web.app.test_client()):
            self.assertEqual(visitor.get(chart_url).status_code, 404)
            self.assertEqual(visitor.post(f"/results/{download_id}/longitudinal/rerun", json={}).status_code, 404)
        self.assertEqual(client.get(chart_url).status_code, 200)

    def test_reopening_after_the_cache_lifetime_restores_the_downloads(self):
        client, download_id, _ = self.analyzed_study()
        with web.RESULT_LOCK:  # the entry is too old to be served but nothing has evicted it yet
            created, files = web.RESULT_DOWNLOADS[download_id]
            web.RESULT_DOWNLOADS[download_id] = (created - web.RESULT_DOWNLOAD_SECONDS - 5, files)
        name = next(name for name in files if name.endswith(".csv"))
        self.assertEqual(client.get(f"/results/{download_id}/{name}").status_code, 404)  # expired
        self.assertEqual(client.get(f"/studies/{self.study_id}").status_code, 200)  # reopening the study
        self.assertEqual(client.get(f"/results/{download_id}/{name}").status_code, 200)
        self.assertLess(monotonic() - web.RESULT_DOWNLOADS[download_id][0], 60)
        self.assertEqual(web.app.test_client().get(f"/results/{download_id}/{name}").status_code, 404)

    def test_a_damaged_or_missing_retained_file_never_takes_the_study_page_down(self):
        client, download_id, _ = self.analyzed_study()
        with self.db.session() as session:
            result = session.scalars(select(Artifact).where(Artifact.kind == "result_file")
                                     .order_by(Artifact.id)).first()
            snapshot = session.scalars(select(Artifact).where(Artifact.kind == "analysis_snapshot")).one()
            upload = session.scalars(select(Artifact).where(Artifact.filename == "calls.csv")).one()
        self.store.path(result.storage_key).unlink()
        with web.RESULT_LOCK:
            web.RESULT_DOWNLOADS.clear()
        response = client.get(f"/studies/{self.study_id}")
        self.assertEqual(response.status_code, 200)
        page = flat(response.get_data(as_text=True))
        self.assertIn("1 retained result file(s) of this analysis are missing or damaged", page)
        self.assertIn("Cumulative through revision 1", page)  # the rest of the page is there
        self.store.path(snapshot.storage_key).write_bytes(b"not a saved page")
        response = client.get(f"/studies/{self.study_id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("could not be rebuilt by this version of the application", flat(response.get_data(as_text=True)))
        self.assertEqual(client.get(f"/studies/{self.study_id}/files/{upload.id}").status_code, 200)
        self.store.path(upload.storage_key).write_bytes(b"x" * upload.size)  # damaged, same size
        self.assertEqual(client.get(f"/studies/{self.study_id}").status_code, 200)
        self.assertEqual(client.get(f"/studies/{self.study_id}/history").status_code, 200)
        self.assertEqual(client.get(f"/studies/{self.study_id}/files/{upload.id}").status_code, 410)
        status, message = self.analyze()
        self.assertEqual(status, "failed")
        self.assertIn("could not be read back", self.runs()[-1].error)
        # Uploading the same bytes again repairs the damaged copy in the file store.
        key, digest, size = self.store.put(CALLS.encode("utf-8"))
        self.assertEqual(sha256(self.store.get(key, digest)), upload.sha256)
        self.assertEqual(client.get(f"/studies/{self.study_id}/files/{upload.id}").status_code, 200)

    def specimens(self):
        """Every specimen of the study with the values the overview counts, for a before/after comparison."""

        with self.db.session() as session:
            rows = session.scalars(select(Specimen).where(Specimen.study_id == self.study_id)).all()
            return sorted((row.external_id, row.sample_kind, row.representative_sequence_id, row.sequenced,
                           row.qc_status, row.genotype) for row in rows)

    def test_a_staged_file_damaged_or_removed_before_the_commit_fails_the_batch_and_imports_nothing(self):
        self.first_batch()
        rows = COHORT.replace("2027-03-01", "").splitlines(keepends=True)
        # Revision 2 holds the first five register rows; the staged batch would add the other six specimens.
        self.assertEqual(self.send("register-1", [("".join(rows[:6]), "register.csv")])[1], "committed")
        before, revisions = self.specimens(), self.revisions()
        self.assertEqual((len(before), revisions), (5, 2))
        client, _ = self.login("viewer")
        for case, spoil, reason in [
                ("damaged", lambda path: path.write_bytes(b"not the staged register"),
                 "does not match its recorded checksum"),
                ("removed", lambda path: path.unlink(), "is missing from the store")]:
            with self.subTest(case):
                batch_id = self.stage(f"register-2-{case}", [("".join(rows), "register.csv")])
                self.assertEqual(self.row(batch_id).status, "staged")
                with self.db.session() as session:
                    staged = session.scalars(select(Artifact).where(Artifact.batch_id == batch_id)).one()
                spoil(self.store.path(staged.storage_key))
                status, message = commit_batch(self.db, self.store, batch_id)
                self.assertEqual(status, "failed")
                self.assertIn("A retained file could not be read back", message)
                self.assertIn(reason, message)
                self.assertEqual((self.row(batch_id).status, self.row(batch_id).message), ("failed", message))
                self.assertEqual(self.revisions(), revisions)  # no new revision
                self.assertEqual(self.specimens(), before)  # not one specimen added or changed
                self.assertEqual(client.get(f"/studies/{self.study_id}").status_code, 200)
                batch_page = client.get(f"/studies/{self.study_id}/batches/{batch_id}")
                self.assertEqual(batch_page.status_code, 200)
                self.assertIn(message, flat(batch_page.get_data(as_text=True)))  # the reason is shown to the user

    def test_an_archived_study_starts_no_analysis(self):
        self.first_batch()
        client, token = self.login("owner")
        client.post(f"/studies/{self.study_id}/archive", data={"_csrf": token})
        self.assertEqual(client.post(f"/studies/{self.study_id}/analysis", data={"_csrf": token}).status_code, 403)
        self.assertEqual(self.runs(), [])


class StorageAndSignInTest(CorrectionCase):
    def test_checking_or_backing_up_a_missing_database_creates_nothing(self):
        missing = self.folder / "nowhere" / "studies.db"
        url = f"sqlite:///{missing.as_posix()}"
        for action in (lambda: verify(url, self.folder / "nowhere" / "files"),
                       lambda: backup(url, self.folder / "nowhere" / "files", self.folder / "b.zip")):
            with self.assertRaises(ValueError) as refusal:
                action()
            self.assertIn("There is no study database at", str(refusal.exception))
        self.assertFalse(missing.exists())
        with self.assertRaises(SystemExit) as stopped:  # the command line says the same, without a traceback
            manage_studies.main(["--database-url", url, "--artifact-dir", str(self.folder / "x"), "verify"])
        self.assertIn("There is no study database at", str(stopped.exception))
        self.assertFalse(missing.exists())
        # Design B1: only migrate (and the engine) make the SQLite folder; a check, backup or report makes nothing.
        with self.assertRaises(SystemExit) as stopped:
            manage_studies.main(["--database-url", url, "--artifact-dir", str(self.folder / "x"), "retention-report"])
        self.assertIn("There is no study database at", str(stopped.exception))
        self.assertFalse(missing.parent.exists())

    def test_the_documented_restore_command_works(self):
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "committed")
        archive = self.folder / "backup.zip"
        self.assertEqual(manage_studies.main(["--database-url", self.url, "--artifact-dir",
                                              str(self.folder / "artifacts"), "backup", str(archive)]), 0)
        self.assertIn("manifest.json", zipfile.ZipFile(archive).namelist())
        target = self.folder / "restored"
        usage = manage_studies.__doc__
        self.assertIn("--database-url sqlite:///restored/studies.db --artifact-dir restored/files restore backup.zip",
                      usage)  # the options come before the command, as the parser requires
        self.assertIn("come BEFORE the command", usage)
        self.assertEqual(manage_studies.main(["--database-url", f"sqlite:///{(target / 'studies.db').as_posix()}",
                                              "--artifact-dir", str(target / "files"), "restore", str(archive)]), 0)

    def test_the_pages_name_no_server_variables_and_the_disabled_state_is_plain(self):
        study_views.STATE["settings"] = {"enabled": False, "reason": config.NOT_SET_UP}
        response = web.app.test_client().get("/studies/")
        self.assertEqual(response.status_code, 503)
        page = response.get_data(as_text=True)
        self.assertIn("Saved studies are not set up on this server.", page)
        self.assertIsNone(re.search(r"STUDY_[A-Z_]+|SECRET_KEY|RENDER", page))
        study_views.STATE["settings"] = {**config.settings(), "enabled": True}
        client, _ = self.login("owner")
        history = client.get(f"/studies/{self.study_id}/history").get_data(as_text=True)
        self.assertIsNone(re.search(r"STUDY_[A-Z_]+|manage_studies|docs/", history))
        self.assertIn("Nothing is deleted automatically", history)
        # Google sign-in switched on (design B8 checklist): the sign-in page names no setting and shows no secret.
        google = {"SSO_GOOGLE_CLIENT_ID": "test-client-id", "SSO_GOOGLE_CLIENT_SECRET": "test-client-secret",
                  "SSO_REDIRECT_BASE": "http://localhost:5000", "SSO_INVITED_EMAILS": "invited@example.org",
                  "PASSWORD_SIGN_IN": "on"}
        with patch.dict(os.environ, google):
            sign_in = web.app.test_client().get("/studies/login").get_data(as_text=True)
        self.assertIn("Sign in with Google (invited addresses only)", sign_in)
        self.assertIsNone(re.search(r"SSO_[A-Z_]+|PASSWORD_SIGN_IN|STUDY_[A-Z_]+|SECRET_KEY|RENDER", sign_in))
        for value in ("test-client-secret", "test-client-id", "invited@example.org"):
            self.assertNotIn(value, sign_in)

    def test_a_shared_host_needs_storage_and_a_fixed_key_and_sends_the_cookie_over_https_only(self):
        storage = {"STUDY_DATABASE_URL": "sqlite:///somewhere/studies.db", "STUDY_ARTIFACT_DIR": "somewhere/files"}
        with patch.dict(os.environ, {"RENDER": "true", **storage}):
            os.environ.pop("SECRET_KEY", None)
            self.assertEqual((config.settings()["enabled"], config.settings()["reason"]), (False, config.NOT_SET_UP))
        with patch.dict(os.environ, {"RENDER": "true", "SECRET_KEY": "not-a-real-key-only-for-this-test", **storage}):
            self.assertTrue(config.settings()["enabled"])
            self.assertTrue(config.settings()["secure_cookie"])
            hosted = Flask("hosted")
            hosted.register_blueprint(study_views.blueprint)
            self.assertTrue(hosted.config["SESSION_COOKIE_SECURE"])
        with patch.dict(os.environ, {"APP_VERSION": "release-7"}):
            self.assertEqual(config.code_version(), "release-7")  # recorded with every detailed analysis
        with patch.dict(os.environ):
            os.environ.pop("RENDER", None)  # a local installation: the cookie setting is left as it is
            local = Flask("local")
            local.register_blueprint(study_views.blueprint)
            self.assertFalse(local.config["SESSION_COOKIE_SECURE"])

    def test_a_deactivated_account_loses_its_open_session(self):
        client, token = self.login("viewer")
        self.assertEqual(client.get(f"/studies/{self.study_id}/history").status_code, 200)
        download_id = web.store_result_files({"table.csv": (b"a,b\n1,2\n", "text/csv")}, owner=self.study_id)
        self.assertEqual(client.get(f"/results/{download_id}/table.csv").status_code, 200)
        with self.db.session() as session:
            session.scalars(select(User).where(User.username == "viewer")).one().active = False
        self.assertEqual(client.get(f"/results/{download_id}/table.csv").status_code, 404)
        self.assertEqual(client.get(f"/studies/{self.study_id}/history").status_code, 302)  # back to the sign-in page


if __name__ == "__main__":
    unittest.main()
