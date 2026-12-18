"""Persistent studies: cumulative imports, history, retained reports, access control, backup, and freshness.

Every test uses its own temporary SQLite database and artifact folder. Expected values are written here
independently (the input contract's Batch A and the Batch B update of the implementation prompt).
"""

import io
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from alembic import command
from sqlalchemy import create_engine, func, select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402

import app as web
import manage_studies
import study_views
from studies import auth
from studies.backup import backup, restore
from studies.db import MIGRATING, Database, alembic_config, engine_address, make_engine, migrate
from studies.ingest import commit_batch, import_batch, stage_batch
from studies.models import (AnalysisRun, Artifact, DatasetRevision, ImportBatch, Membership, Report, Specimen,
                            SpecimenVersion, Study, User)
from studies.state import freshness, latest_revision, study_overview

ROOT = Path(__file__).resolve().parent.parent
BATCH_A = (ROOT / "tests" / "fixtures" / "surveillance_contract_register.csv").read_bytes()
BATCH_B = (b"Specimen_ID,Sample_Kind,Representative_Sequence_ID,Sequenced,Genome_QC_Status,Genome_QC_Rule,Genotype,"
           b"Typing_Scheme,Typing_Version,Collection_Date,Received_Date\n"
           b"DEMO-SP007,individual,DEMO-SEQ007,yes,pass,DEMO-QC-v1,Genotype B,DEMO-TYPING,DEMO-v1,,\n"
           b"DEMO-SP009,individual,DEMO-SEQ009,yes,pass,DEMO-QC-v1,Genotype A,DEMO-TYPING,DEMO-v1,2026-12-03,2026-12-04\n"
           b"DEMO-SP010,individual,,no,pending,,,,,2026-12-04,2026-12-05\n")
PASSWORD = "correct horse battery"
INTEGRATED = ROOT / "examples" / "integrated"


SIGN_IN_SETTINGS = ("SSO_GOOGLE_CLIENT_ID", "SSO_GOOGLE_CLIENT_SECRET", "SSO_REDIRECT_BASE", "SSO_INVITED_EMAILS",
                    "PASSWORD_SIGN_IN")


class StudyCase(unittest.TestCase):
    def setUp(self):
        # The developer's shell never changes a test: sign-in settings are absent unless a test sets them itself
        # (patch.dict restores the environment afterwards), and no failed sign-in of an earlier test is remembered.
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in SIGN_IN_SETTINGS:
            os.environ.pop(name, None)
        auth.clear_all_failures()
        self.folder = Path(tempfile.mkdtemp())
        self.url = f"sqlite:///{(self.folder / 'studies.db').as_posix()}"
        study_views.configure(self.url, self.folder / "artifacts")
        self.addCleanup(self.cleanup)
        self.db, self.store = study_views.database(), study_views.artifact_store()
        with self.db.session() as session:
            users = {name: User(username=name, password_hash=auth.hash_password(PASSWORD))
                     for name in ["owner", "viewer", "outsider"]}
            session.add_all(users.values())
            study = Study(name="Contract study")
            session.add(study)
            session.flush()
            session.add_all([Membership(study_id=study.id, user_id=users["owner"].id, role="owner"),
                             Membership(study_id=study.id, user_id=users["viewer"].id, role="viewer")])
            self.study_id, self.owner_id = study.id, users["owner"].id

    def cleanup(self):
        study_views.STATE["db"].dispose()
        study_views.STATE.update(db=None, store=None, settings=None)
        web.RESULT_OWNERS.clear()
        shutil.rmtree(self.folder, ignore_errors=True)

    def batch(self, key, snapshot, content, mode="delta", extra=()):
        return import_batch(self.db, self.store, self.study_id, self.owner_id, "DEMO-LIMS", key, mode, snapshot,
                            [(content, "register.csv"), *extra])

    def numbers(self, revision=None):
        with self.db.session() as session:
            study = session.get(Study, self.study_id)
            number = revision or latest_revision(session, self.study_id).number
            overview = study_overview(session, study, number)
        cards = {card["key"]: card for card in overview["metrics"]}
        genotypes = {row["genotype"]: row["count"] for row in overview["genotype"]["rows"]}
        return (cards["received"]["value"], cards["sequenced"]["value"], cards["usable"]["value"],
                cards["recovery"]["display"], genotypes)

    def count(self, model):
        with self.db.session() as session:
            return session.scalar(select(func.count()).select_from(model).where(model.study_id == self.study_id)
                                  if hasattr(model, "study_id") else select(func.count()).select_from(model))

    def login(self, name):
        client = web.app.test_client()
        page = client.get("/studies/login").get_data(as_text=True)
        token = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        response = client.post("/studies/login", data={"username": name, "password": PASSWORD, "_csrf": token})
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:300])
        # Sign-in renews the session (design B4): read the new CSRF token from My studies' "Create a study" form.
        page = client.get("/studies/").get_data(as_text=True)
        token = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        return client, token


class CumulativeImportTest(StudyCase):
    def test_batch_b_updates_batch_a_without_double_counting(self):
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "committed")
        self.assertEqual(self.numbers(), (8, 6, 4, "66.7%", {"Genotype A": 2, "Genotype B": 1, "Unassigned": 1}))
        self.assertEqual(self.batch("batch-B", "2026-12-06", BATCH_B)[1], "committed")
        self.assertEqual(self.numbers(), (10, 8, 6, "75.0%", {"Genotype A": 3, "Genotype B": 2, "Unassigned": 1}))
        self.assertEqual(self.count(Specimen), 10)  # DEMO-SP007 was updated, not added
        with self.db.session() as session:
            sp007 = session.scalars(select(Specimen).where(Specimen.external_id == "DEMO-SP007")).one()
            versions = session.scalars(select(SpecimenVersion).where(SpecimenVersion.specimen_id == sp007.id)).all()
            self.assertEqual([version.values["sequenced"] for version in versions], ["no", "yes"])
            self.assertEqual(sp007.received_date, "2026-12-01")  # blank in Batch B: the earlier value is kept

    def test_repeating_batch_b_and_an_older_snapshot_change_nothing(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        self.batch("batch-B", "2026-12-06", BATCH_B)
        before = (self.numbers(), self.count(DatasetRevision), self.count(SpecimenVersion))
        self.assertEqual(self.batch("batch-B", "2026-12-06", BATCH_B)[1], "no-op")
        self.assertEqual(self.batch("batch-B-copy", "2026-12-06", BATCH_B)[1], "no-op")
        stale = b"Specimen_ID,Sample_Kind,Sequenced,Genome_QC_Status\nDEMO-SP007,individual,no,pending\n"
        batch_id, status, message = self.batch("old-export", "2026-12-01", stale)
        self.assertEqual(status, "rejected")
        self.assertIn("older than the specimen's newest data", message)
        self.assertEqual((self.numbers(), self.count(DatasetRevision), self.count(SpecimenVersion)), before)

    def test_a_reused_batch_key_with_different_content_is_refused(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        status = self.batch("batch-A", "2026-12-06", BATCH_B)[1]
        self.assertEqual(status, "rejected")
        self.assertEqual(self.numbers()[:3], (8, 6, 4))

    def test_blank_keeps_and_clear_clears_with_history(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        correction = b"Specimen_ID,Sample_Kind,Genotype,Location_Name\nDEMO-SP001,individual,CLEAR,\n"
        self.assertEqual(self.batch("fix-1", "2026-12-03", correction)[1], "committed")
        with self.db.session() as session:
            specimen = session.scalars(select(Specimen).where(Specimen.external_id == "DEMO-SP001")).one()
            self.assertIsNone(specimen.genotype)
            self.assertEqual(specimen.location_name, "Site A")
            latest = session.scalars(select(SpecimenVersion).where(SpecimenVersion.specimen_id == specimen.id)
                                     .order_by(SpecimenVersion.id.desc())).first()
            self.assertEqual(latest.cleared, ["genotype"])
        self.assertEqual(self.numbers()[4], {"Genotype A": 1, "Genotype B": 1, "Unassigned": 2})
        self.assertEqual(self.numbers(revision=1)[4], {"Genotype A": 2, "Genotype B": 1, "Unassigned": 1})

    def test_a_snapshot_never_deletes_absent_specimens(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        only_one = b"Specimen_ID,Sample_Kind,Sequenced\nDEMO-SP008,individual,yes\n"
        self.batch("snapshot-1", "2026-12-07", only_one, mode="snapshot")
        with self.db.session() as session:
            batch = session.scalars(select(ImportBatch).where(ImportBatch.batch_key == "snapshot-1")).one()
            self.assertEqual(batch.summary["counts"]["absent"], 7)
        self.assertEqual(self.count(Specimen), 8)
        self.assertEqual(self.numbers()[:2], (8, 7))

    def test_a_new_sequence_or_library_never_adds_a_specimen(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        variants = (INTEGRATED / "synthetic_pooled_snvs.csv").read_bytes()
        reference = (INTEGRATED / "synthetic_reference.fasta").read_bytes()
        _, status, message = import_batch(self.db, self.store, self.study_id, self.owner_id, "DEMO-LIMS", "lab-files",
                                          "delta", "2026-12-04", [(variants, "pooled.csv"),
                                                                  (reference, "reference.fasta", "reference")])
        self.assertEqual(status, "committed", message)
        self.assertEqual(self.count(Specimen), 8)
        with self.db.session() as session:
            libraries = session.scalar(select(func.count()).select_from(web.StudyUser.__table__.metadata.tables[
                "sequence_records"]))
        self.assertGreater(libraries, 0)

    def test_an_invalid_register_is_refused_before_anything_is_imported(self):
        bad = BATCH_A.replace(b"DEMO-SP001,individual,DEMO-SEQ001,2026-11-23,2026-11-24,Site A,yes,pass",
                              b"DEMO-SP001,individual,DEMO-SEQ001,2026-11-23,2026-11-24,Site A,maybe,pass")
        _, status, message = self.batch("bad", "2026-12-02", bad)
        self.assertEqual(status, "rejected")
        self.assertIn("Sequenced must be one of", message)
        self.assertEqual(self.count(Specimen), 0)

    def test_the_batch_preview_names_the_row_the_specimen_and_the_value(self):
        # Design A step 5: the same refusal as before, worded as on the one-off review page.
        bad = BATCH_A.replace(b"DEMO-SP001,individual,DEMO-SEQ001,2026-11-23,2026-11-24,Site A,yes,pass",
                              b"DEMO-SP001,individual,DEMO-SEQ001,2026-11-31,2026-11-24,Site A,Maybe,pass")
        batch_id, status, message = self.batch("bad-values", "2026-12-02", bad)
        self.assertEqual(status, "rejected")
        expected = ["Collection_Date must be YYYY-MM-DD (no date is guessed): row 2, DEMO-SP001, '2026-11-31'. Write "
                    "dates as YYYY-MM-DD, for example 2026-03-09.",
                    "Sequenced must be one of no, unknown, yes: row 2, DEMO-SP001, 'Maybe'."]
        for text in expected:  # the rejection message joins the problems with "; "
            self.assertIn(text.rstrip("."), message)
        client, _ = self.login("owner")
        page = client.get(f"/studies/{self.study_id}/batches/{batch_id}").get_data(as_text=True)
        page = re.sub(r"\s+", " ", page.replace("&#39;", "'"))
        for text in expected:
            self.assertIn(text, page)
        self.assertEqual(self.count(Specimen), 0)


class AtomicityTest(StudyCase):
    def test_an_interrupted_commit_leaves_the_study_unchanged(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, "DEMO-LIMS", "batch-B", "delta",
                               "2026-12-06", [(BATCH_B, "register.csv")])
        with self.assertRaises(RuntimeError):
            commit_batch(self.db, self.store, batch_id, fail_after=1)
        self.assertEqual(self.numbers()[:3], (8, 6, 4))
        self.assertEqual(self.count(DatasetRevision), 1)
        with self.db.session() as session:
            self.assertEqual(session.get(ImportBatch, batch_id).status, "staged")
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")  # a retry then succeeds
        self.assertEqual(self.numbers()[:3], (10, 8, 6))

    def test_concurrent_duplicate_imports_cannot_inflate_counts(self):
        staged = [stage_batch(self.db, self.store, self.study_id, self.owner_id, "DEMO-LIMS", "batch-A", "delta",
                              "2026-12-02", [(BATCH_A, "register.csv")]) for _ in range(3)]
        outcomes = []
        threads = [threading.Thread(target=lambda batch_id=batch_id: outcomes.append(
            commit_batch(self.db, self.store, batch_id)[0])) for batch_id in staged]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count("committed"), 1, outcomes)
        self.assertEqual(self.count(Specimen), 8)
        self.assertEqual(self.count(DatasetRevision), 1)


class RetentionTest(StudyCase):
    def test_reports_and_data_survive_a_restart_and_cache_expiry(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        study_views.refresh_overview_report(self.study_id)
        self.batch("batch-B", "2026-12-06", BATCH_B)
        study_views.refresh_overview_report(self.study_id)
        # A restart: new database connections, an empty result cache; only the durable files and database remain.
        study_views.configure(self.url, self.folder / "artifacts")
        self.db = study_views.database()
        with web.RESULT_LOCK:
            web.RESULT_DOWNLOADS.clear()
        self.assertEqual(self.numbers()[:3], (10, 8, 6))
        client, _ = self.login("viewer")
        page = client.get(f"/studies/{self.study_id}").get_data(as_text=True)
        self.assertIn("Cumulative through revision 2", page)
        self.assertIn("Specimens received", page)
        with self.db.session() as session:
            first = session.scalars(select(Report).order_by(Report.id)).first()
            csv_file = session.scalars(select(Artifact).where(Artifact.report_id == first.id,
                                                              Artifact.filename == "surveillance_overview.csv")).one()
        report_page = client.get(f"/studies/{self.study_id}/reports/{first.id}").get_data(as_text=True)
        self.assertIn("revision 1", report_page)
        downloaded = client.get(f"/studies/{self.study_id}/files/{csv_file.id}").get_data(as_text=True)
        self.assertIn("Specimens received,,8,", downloaded)

    def test_a_historical_report_keeps_its_original_numbers(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        study_views.refresh_overview_report(self.study_id)
        self.batch("batch-B", "2026-12-06", BATCH_B)
        study_views.refresh_overview_report(self.study_id)
        with self.db.session() as session:
            first, second = session.scalars(select(Report).order_by(Report.id)).all()
            values = [{card["key"]: card["value"] for card in report.overview["metrics"]} for report in (first, second)]
        self.assertEqual((values[0]["received"], values[0]["sequenced"], values[0]["usable"]), (8, 6, 4))
        self.assertEqual((values[1]["received"], values[1]["sequenced"], values[1]["usable"]), (10, 8, 6))
        self.assertEqual(self.numbers(revision=1)[:4], (8, 6, 4, "66.7%"))

    def test_backup_restores_into_a_clean_environment(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        study_views.refresh_overview_report(self.study_id)
        self.batch("batch-B", "2026-12-06", BATCH_B)
        archive = self.folder / "backup.zip"
        manifest = backup(self.url, self.folder / "artifacts", archive)
        self.assertGreater(len(manifest["artifacts"]), 0)
        clean = self.folder / "restored"
        url = f"sqlite:///{(clean / 'studies.db').as_posix()}"
        report = restore(archive, url, clean / "files")
        self.assertEqual(report["problems"], [])
        self.assertTrue(report["matches_manifest"])
        restored = Database(url)
        try:
            with restored.session() as session:
                study = session.get(Study, self.study_id)
                cards = {card["key"]: card["value"] for card in study_overview(session, study, 2)["metrics"]}
            self.assertEqual((cards["received"], cards["sequenced"], cards["usable"]), (10, 8, 6))
        finally:
            restored.dispose()
        with self.assertRaises(ValueError):
            restore(archive, url, clean / "files")  # never over existing data

    def test_migrations_run_cleanly_and_match_the_models(self):
        migrate(self.url)  # a second run changes nothing
        command.check(alembic_config(self.url))


class DatabaseAddressTest(unittest.TestCase):
    """Design B1 and B2: the SQLite folder is made by migrate; a provider's PostgreSQL address uses psycopg."""

    def test_migrate_creates_a_missing_sqlite_folder(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / "a" / "b" / "studies.db"
        url = f"sqlite:///{path.as_posix()}"
        with patch("sys.stdout", new_callable=io.StringIO) as printed:
            self.assertEqual(manage_studies.main(["--database-url", url, "migrate"]), 0)
        self.assertEqual(printed.getvalue().strip(), "The database schema is up to date.")
        self.assertTrue(path.is_file())
        command.check(alembic_config(url))

    def test_a_provider_postgres_address_uses_psycopg(self):
        expected = "postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME"
        for given in ("postgresql://USER:PASSWORD@HOST:5432/DBNAME", "postgres://USER:PASSWORD@HOST:5432/DBNAME",
                      expected):
            self.assertEqual(engine_address(given), expected, given)
            engine = create_engine(engine_address(given))  # no connection is made until the engine is used
            self.assertEqual(engine.dialect.driver, "psycopg")
            engine.dispose()
        self.assertEqual(alembic_config("postgres://USER:PASSWORD@HOST/DBNAME").get_main_option("sqlalchemy.url"),
                         "postgresql+psycopg://USER:PASSWORD@HOST/DBNAME")

    def test_a_postgres_connection_asks_for_utc(self):
        """Stored times are printed as UTC, so a PostgreSQL connection must not use the server's own time zone.
        No connection is made here: the test reads what make_engine asks SQLAlchemy for."""

        for given in ("postgresql://USER:PASSWORD@HOST:5432/DBNAME", "postgres://USER:PASSWORD@HOST:5432/DBNAME"):
            with patch("studies.db.create_engine") as asked:
                make_engine(given)
            self.assertEqual(asked.call_args.args, ("postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME",))
            self.assertEqual(asked.call_args.kwargs["connect_args"], {"options": "-c timezone=UTC"})
            self.assertTrue(asked.call_args.kwargs["hide_parameters"])

    def test_migrations_take_turns_within_one_process(self):
        """Alembic keeps one context for the whole process. Two upgrades at once in one process used each other's
        connection: four first uses of an empty database waited without end on PostgreSQL 18 and crashed the
        process on SQLite. migrate therefore holds one lock while it upgrades."""

        held = []
        with patch("studies.db.command.upgrade", side_effect=lambda *_: held.append(MIGRATING.locked())):
            migrate("sqlite://")
        self.assertEqual(held, [True])
        self.assertFalse(MIGRATING.locked())

    def test_sqlite_and_explicit_psycopg_addresses_are_unchanged(self):
        for given in ("sqlite:///instance/studies.db", "sqlite:////var/data/studies.db", "sqlite://",
                      "postgresql+psycopg://USER:PASSWORD@HOST/DBNAME", "postgresql+psycopg2://USER@HOST/DBNAME"):
            self.assertEqual(engine_address(given), given)


class AccessTest(StudyCase):
    def test_non_members_cannot_read_or_change_a_study(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        study_views.refresh_overview_report(self.study_id)
        with self.db.session() as session:
            report = session.scalars(select(Report)).first()
            artifact = session.scalars(select(Artifact).where(Artifact.report_id == report.id)).first()
            batch = session.scalars(select(ImportBatch)).first()
        outsider, token = self.login("outsider")
        for path in [f"/studies/{self.study_id}", f"/studies/{self.study_id}/history",
                     f"/studies/{self.study_id}/reports/{report.id}", f"/studies/{self.study_id}/files/{artifact.id}",
                     f"/studies/{self.study_id}/batches/{batch.id}", f"/studies/{self.study_id}/batches/new"]:
            self.assertEqual(outsider.get(path).status_code, 404, path)
        self.assertEqual(outsider.post(f"/studies/{self.study_id}/batches/{batch.id}/commit",
                                       data={"_csrf": token}).status_code, 404)
        viewer, token = self.login("viewer")
        self.assertEqual(viewer.get(f"/studies/{self.study_id}/history").status_code, 200)
        self.assertEqual(viewer.get(f"/studies/{self.study_id}/files/{artifact.id}").status_code, 200)
        self.assertEqual(viewer.post(f"/studies/{self.study_id}/analysis", data={"_csrf": token}).status_code, 403)
        anonymous = web.app.test_client()
        self.assertEqual(anonymous.get(f"/studies/{self.study_id}").status_code, 302)  # to the sign-in page
        # A study's cached result links need a member, not just the random link.
        download_id = web.store_result_files({"table.csv": (b"a,b\n1,2\n", "text/csv")}, owner=self.study_id)
        self.assertEqual(outsider.get(f"/results/{download_id}/table.csv").status_code, 404)
        self.assertEqual(anonymous.get(f"/results/{download_id}/table.csv").status_code, 404)
        self.assertEqual(viewer.get(f"/results/{download_id}/table.csv").status_code, 200)

    def test_forms_without_the_csrf_token_are_refused(self):
        client, _ = self.login("owner")
        self.assertEqual(client.post("/studies/", data={"name": "No token"}).status_code, 400)

    def test_the_upload_page_commits_through_the_preview(self):
        client, token = self.login("owner")
        response = client.post(f"/studies/{self.study_id}/batches/new", data={
            "_csrf": token, "source_namespace": "DEMO-LIMS", "batch_key": "web-A", "source_snapshot": "2026-12-02",
            "mode": "delta", "register": (io.BytesIO(BATCH_A), "register.csv")}, content_type="multipart/form-data")
        preview = client.get(response.headers["Location"]).get_data(as_text=True)
        self.assertIn("new specimens", preview)
        self.assertIn("Commit this batch", preview)
        batch_id = int(re.search(r"/batches/(\d+)/commit", preview).group(1))
        client.post(f"/studies/{self.study_id}/batches/{batch_id}/commit", data={"_csrf": token})
        self.assertEqual(self.numbers()[:3], (8, 6, 4))
        page = client.get(f"/studies/{self.study_id}").get_data(as_text=True)
        self.assertIn("no detailed analysis has completed yet", page)
        self.assertIn("Overview (CSV)", page)


class FreshnessTest(StudyCase):
    def test_a_failed_newer_analysis_keeps_the_older_successful_one(self):
        self.batch("batch-A", "2026-12-02", BATCH_A)
        self.batch("batch-B", "2026-12-06", BATCH_B)
        with self.db.session() as session:
            first, second = session.scalars(select(DatasetRevision).order_by(DatasetRevision.number)).all()
            session.add_all([AnalysisRun(study_id=self.study_id, revision_id=first.id, status="succeeded",
                                         finished_at=first.created_at),
                             AnalysisRun(study_id=self.study_id, revision_id=second.id, status="failed",
                                         error="MAFFT was not found")])
        with self.db.session() as session:
            state = freshness(session, self.study_id, 2)
        self.assertEqual(state["analysis_revision"], 1)
        self.assertIn("Overview includes revision 2; detailed analysis last completed for revision 1.", state["text"])
        self.assertIn("(revision 2) failed: MAFFT was not found", state["text"])

    def test_detailed_analysis_runs_on_cumulative_files_and_reopens_after_cache_expiry(self):
        register = (ROOT / "examples" / "surveillance" / "synthetic_surveillance_register.csv").read_bytes()
        files = [(register, "register.csv")] + [((INTEGRATED / name).read_bytes(), name) for name in [
            "synthetic_individual_sequences.fasta", "synthetic_individual_metadata.csv", "synthetic_reference.fasta",
            "synthetic_pooled_snvs.csv", "synthetic_pooled_base_counts.csv"]]
        _, status, message = import_batch(self.db, self.store, self.study_id, self.owner_id, "SYN-LIMS", "files-1",
                                          "delta", "2026-03-30", files)
        self.assertEqual(status, "committed", message)
        client, token = self.login("owner")
        # The project's stand-in aligner (tests/fake_mafft.py): this test checks the study, not MAFFT.
        reference = "".join((INTEGRATED / "synthetic_reference.fasta").read_text(encoding="utf-8").splitlines()[1:])
        aligner = [patch.dict(os.environ, {"GEONAMES_USERNAME": ""}),
                   patch("align_sequences.shutil.which", return_value="mafft"),
                   patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(reference))]
        for item in aligner:
            item.start()
            self.addCleanup(item.stop)
        with web.app.test_request_context("/"):
            status, message = study_views.run_detailed_analysis(self.study_id, self.owner_id)
        self.assertEqual(status, "succeeded", message)
        with web.RESULT_LOCK:
            web.RESULT_DOWNLOADS.clear()  # the 10-minute cache expired
        page = client.get(f"/studies/{self.study_id}").get_data(as_text=True)
        self.assertIn("detailed analysis is up to date (revision 1)", page)
        self.assertIn('id="cross-source"', page)  # the existing detailed sections are below the overview
        self.assertIn("4 linked to sequences analyzed in the detailed analysis of revision 1", re.sub(r"\s+", " ", page))
        download_id = re.search(r"/results/([A-Za-z0-9_-]+)/surveillance_overview\.csv|/results/([A-Za-z0-9_-]+)/",
                                page)
        link = re.search(r'href="(/results/[^"]+\.csv)"', page).group(1)
        self.assertEqual(client.get(link).status_code, 200)  # restored from the durable store, member only
        self.assertEqual(web.app.test_client().get(link).status_code, 404)
        self.assertIsNotNone(download_id)
        # A newer import refreshes the overview at once; the detailed analysis is then marked as behind.
        update = b"Specimen_ID,Sample_Kind,Sequenced,Received_Date\nSYN-SP009,individual,no,2026-04-02\n"
        self.assertEqual(self.batch("files-2", "2026-04-03", update)[1], "committed")
        page = client.get(f"/studies/{self.study_id}").get_data(as_text=True)
        self.assertIn("Overview includes revision 2; detailed analysis last completed for revision 1.", page)
        self.assertIn("Run detailed analysis for revision 2", page)


if __name__ == "__main__":
    unittest.main()
