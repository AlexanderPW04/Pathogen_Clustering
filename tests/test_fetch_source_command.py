"""The command manage_studies.py fetch-source (account group D, step D3a).

The command reads each saved register source once, as "Check the source now" does, prints one line per source and
a total, and can start the detailed analysis of a new revision. No test uses the network: the reader is replaced by
the fake of tests/test_study_sources.py.
"""

import io
import logging
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surveillance_fixtures import CONTRACT_A, CONTRACT_B, edited  # noqa: E402
from test_study_sources import (ADDRESS, CHANGED_B, OTHER, REFUSED, TOKEN, UNCHANGED, CheckCase,  # noqa: E402
                                dated, utc_today)

import manage_studies  # noqa: E402
import study_views  # noqa: E402
from studies import sources  # noqa: E402
from studies.fetch import FetchRefused  # noqa: E402
from studies.models import AnalysisRun, ImportBatch, Membership, Study, StudySource  # noqa: E402
from studies.state import latest_revision  # noqa: E402

SAME = "The file at files.example.org is the same as the last one that was accepted, so nothing was imported."


def total(checked, imported, unchanged, problems):
    return f"Checked {checked} source(s): {imported} imported, {unchanged} unchanged, {problems} with a problem."


class CommandCase(CheckCase):
    def another_study(self, name="Second study", address=None):
        """A second study of the same owner, with a register source when `address` is given."""

        with self.db.session() as session:
            study = Study(name=name)
            session.add(study)
            session.flush()
            session.add(Membership(study_id=study.id, user_id=self.owner_id, role="owner"))
            if address:
                session.add(StudySource(study_id=study.id, kind="register", address=address,
                                        source_namespace="HARBOR-LIMS", mode="delta", updated_by_id=self.owner_id))
            return study.id

    def refused_batches(self):
        return [batch for batch in self.batches() if batch[3] == "rejected"]


class OutputTest(CommandCase):
    def test_one_line_per_source_and_the_exit_status(self):
        study = self.study_id
        self.assertEqual(self.command(str(study)), (1, [f"Study {study} has no source to check.", total(0, 0, 0, 0)]))
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        self.assertEqual(self.command(str(study)), (0, [
            f"Study {study} source file: imported as revision 1. Revision 1: 8 new and 0 changed specimen(s), 0 new "
            "sequence record(s).", total(1, 1, 0, 0)]))
        self.assertEqual(self.command(str(study)), (0, [f"Study {study} source file: {SAME}", total(1, 0, 1, 0)]))
        self.served = [FetchRefused("files.example.org answered HTTP 404.")]
        self.assertEqual(self.command(str(study)), (1, [
            f"Study {study} source file: files.example.org answered HTTP 404.{UNCHANGED}", total(1, 0, 0, 1)]))
        self.assertEqual(self.command("99"), (1, ["No study numbered 99.", total(0, 0, 0, 0)]))
        with self.db.session() as session:
            session.get(Study, study).archived_at = datetime.now(timezone.utc)
        self.assertEqual(self.command(str(study)), (0, [f"Study {study}: skipped, the study is archived.",
                                                        total(0, 0, 0, 0)]))

    def test_all_goes_on_after_one_study_fails(self):
        self.saved(ADDRESS)
        second = self.another_study(address=OTHER)
        third = self.another_study("Third study", address="https://lab.example.com/register.csv")

        def by_address():
            address = self.fetched[-1]
            if address == ADDRESS:
                raise RuntimeError("an unexpected error")
            return CONTRACT_A

        self.served = [by_address]
        real_check = sources.check_register

        def failing_for_the_second(db, store, study_id, **options):
            if study_id == second:
                raise RuntimeError("an error outside the check")
            return real_check(db, store, study_id, **options)

        with patch("studies.sources.check_register", side_effect=failing_for_the_second):
            code, printed = self.command("--all")
        self.assertEqual(code, 1)
        self.assertEqual(printed[0], f"Study {self.study_id} source file: The check stopped with an error; History "
                                     "shows whether anything was imported.")
        self.assertEqual(printed[1], f"Study {second} source file: the check stopped with an error (RuntimeError).")
        self.assertTrue(printed[2].startswith(f"Study {third} source file: imported as revision 1."), printed)
        self.assertEqual(printed[3], total(3, 1, 0, 2))

    def test_all_with_analyze_goes_on_after_an_analysis_stops_with_an_error(self):
        self.saved(ADDRESS)
        second = self.another_study(address=OTHER)
        self.served = [CONTRACT_A]
        real_analysis = manage_studies.analyze_new_revision

        def failing_for_the_first(url, folder, number):
            if number == self.study_id:
                raise RuntimeError(ADDRESS)
            return real_analysis(url, folder, number)

        with patch("manage_studies.analyze_new_revision", side_effect=failing_for_the_first):
            code, printed = self.command("--all", "--analyze")
        self.assertEqual(code, 1)
        self.assertTrue(printed[0].startswith(f"Study {self.study_id} source file: imported as revision 1."), printed)
        self.assertEqual(printed[1], f"Study {self.study_id} detailed analysis: stopped with an error (RuntimeError).")
        self.assertTrue(printed[2].startswith(f"Study {second} source file: imported as revision 1."), printed)
        self.assertEqual(printed[3:], [f"Study {second} detailed analysis: not needed (no scientific files).",
                                       total(2, 2, 0, 0)])
        self.assertEqual(self.fetched, [ADDRESS, OTHER])

    def test_a_sentence_the_output_cannot_encode_does_not_stop_the_command(self):
        """The output of a task of the operating system goes to a file in the computer's code page; a refused
        value in another alphabet must not end the command before the next study."""

        self.saved(ADDRESS)
        second = self.another_study(address=OTHER)
        cyrillic = edited(CONTRACT_A, {"DEMO-SP001": {"Sample_Kind": "\u043f\u0440\u043e\u0431\u0430"}})
        self.served = [lambda: cyrillic if self.fetched[-1] == ADDRESS else CONTRACT_A]
        raw = io.BytesIO()
        output = io.TextIOWrapper(raw, encoding="cp1252")
        with redirect_stdout(output):
            code = manage_studies.main(["--database-url", self.url, "--artifact-dir", str(self.folder / "artifacts"),
                                        "fetch-source", "--all"])
        output.flush()
        printed = raw.getvalue().decode("cp1252").splitlines()
        self.assertEqual(code, 1)
        self.assertTrue(printed[0].startswith(f"Study {self.study_id} source file: Not imported from "
                                              "files.example.org: "), printed)
        self.assertIn("\\u043f\\u0440\\u043e\\u0431\\u0430", printed[0])  # written as \uXXXX, nothing is dropped
        self.assertTrue(printed[1].startswith(f"Study {second} source file: imported as revision 1."), printed)
        self.assertEqual(printed[2], total(2, 1, 0, 1))

    def test_the_command_prints_no_address(self):
        self.saved(ADDRESS)
        records = []
        handler = logging.Handler(logging.DEBUG)
        handler.emit = records.append
        root = logging.getLogger()
        root.addHandler(handler)
        self.addCleanup(root.removeHandler, handler)
        printed = []
        for item in (CONTRACT_A, CONTRACT_A, REFUSED, FetchRefused("files.example.org did not send the file within "
                                                                   "the time limit."), RuntimeError(ADDRESS)):
            self.served = [item]
            printed += self.command(str(self.study_id))[1]
        self.assertGreaterEqual(len(printed), 10)
        texts = printed + [record.getMessage() for record in records]
        for text in texts:
            self.assertNotIn(TOKEN, text)
        self.assertNotIn(TOKEN, str(self.batches()))

    def test_study_number_and_all_exclude_each_other(self):
        for arguments in ([], ["1", "--all"], ["--analyze"]):
            with self.subTest(arguments=arguments), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as stopped:
                    self.command(*arguments)
                self.assertEqual(stopped.exception.code, 2)


class GuardTest(CommandCase):
    def test_a_refused_file_is_staged_once_until_something_changes(self):
        """The guard of the command (F5): the same refused bytes at the same revision with the same settings are
        not staged again; the button always stages them."""

        self.saved(ADDRESS)
        self.served = [REFUSED]
        code, printed = self.command(str(self.study_id))
        self.assertEqual(code, 1)
        self.assertTrue(printed[0].startswith(f"Study {self.study_id} source file: Not imported from "
                                              "files.example.org: "))
        reasons = printed[0].split("Not imported from files.example.org: ", 1)[1][:-len(UNCHANGED)]
        still = (1, [f"Study {self.study_id} source file: unchanged; still not imported: {reasons}", total(1, 0, 0, 1)])
        self.assertEqual(self.command(str(self.study_id)), still)
        self.assertEqual(len(self.refused_batches()), 1)
        self.assertTrue(self.press().startswith("Not imported from"))  # the button tries it again
        self.assertEqual(len(self.refused_batches()), 2)
        self.assertEqual(self.command(str(self.study_id)), still)
        self.assertEqual(len(self.refused_batches()), 2)
        self.send("batch-B", "2026-12-09", CONTRACT_B)  # a new revision: the file is judged again
        self.assertNotEqual(self.command(str(self.study_id))[1][0], still[1][0])
        self.assertEqual(len(self.refused_batches()), 3)
        self.assertEqual(self.saved(ADDRESS, mode="snapshot"), sources.SAVED)  # other settings: judged again
        self.command(str(self.study_id))
        self.assertEqual(len(self.refused_batches()), 4)
        self.served = [REFUSED + "\n"]  # other bytes: judged again
        self.command(str(self.study_id))
        self.assertEqual(len(self.refused_batches()), 5)

    def test_any_other_result_ends_the_hold_on_a_refused_file(self):
        """The hold is set only by a refused import; a later check with any other result clears it, so the
        refused file is judged afresh when it comes back at the same revision."""

        self.send("batch-A", "2026-12-02", CONTRACT_A)
        self.saved(ADDRESS)
        refused = f"Study {self.study_id} source file: Not imported from files.example.org: "
        self.served = [REFUSED]
        self.assertTrue(self.command(str(self.study_id))[1][0].startswith(refused))
        self.served = [CONTRACT_A]  # every record is in the study: no revision, and the hold ends
        self.assertEqual(self.command(str(self.study_id)), (0, [
            f"Study {self.study_id} source file: The file at files.example.org was read; every record in it is "
            "already in the study.", total(1, 0, 1, 0)]))
        row = self.row()
        self.assertEqual((row.refused_sha256, row.refused_revision), (None, None))
        self.served = [REFUSED]
        self.assertTrue(self.command(str(self.study_id))[1][0].startswith(refused))  # staged again, not "still"
        self.assertEqual(len(self.refused_batches()), 2)

    def test_a_file_refused_as_future_is_imported_when_its_day_has_come(self):
        self.saved(ADDRESS)
        later = utc_today() + timedelta(days=2)
        self.served = [dated(CONTRACT_A, later.isoformat())]
        code, printed = self.command(str(self.study_id))
        self.assertEqual((code, printed[0]), (1, f"Study {self.study_id} source file: Not imported from "
                                                 f"files.example.org: the register was dated {later}, which was in "
                                                 f"the future at this check.{UNCHANGED}"))
        self.assertEqual(self.batches(), [])
        with patch("studies.sources.utc_today", return_value=later):
            code, printed = self.command(str(self.study_id))
        self.assertEqual(code, 0)
        self.assertTrue(printed[0].startswith(f"Study {self.study_id} source file: imported as revision 1."))

    def test_a_failed_import_is_not_held_back_by_that_rule(self):
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]

        def failing(db, store, batch_id, user_id=None):
            with db.session() as session:
                batch = session.get(ImportBatch, batch_id)
                batch.status, batch.message = "failed", "The database refused this batch (simulated)."
                return batch.status, batch.message

        with patch("studies.ingest.commit_batch", side_effect=failing):
            self.assertEqual(self.command(str(self.study_id)), (1, [
                f"Study {self.study_id} source file: The import failed; its batch under History says why."
                f"{UNCHANGED}", total(1, 0, 0, 1)]))
        code, printed = self.command(str(self.study_id))
        self.assertEqual(code, 0)
        self.assertTrue(printed[0].startswith(f"Study {self.study_id} source file: imported as revision 1."))


class AnalyzeTest(CommandCase):
    def test_analyze_runs_once_per_revision(self):
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        line = f"Study {self.study_id} detailed analysis: "
        code, printed = self.command(str(self.study_id), "--analyze")
        self.assertEqual((code, printed[1]), (0, line + "not needed (no scientific files)."))
        started = []
        outcome = {"status": "succeeded"}

        def fake_run(study_id, user_id, number=None):  # the real analysis is tested elsewhere; here: when it starts
            started.append(study_id)
            with study_views.database().session() as session:
                revision = latest_revision(session, study_id)
                session.add(AnalysisRun(study_id=study_id, revision_id=revision.id, status=outcome["status"]))
            return outcome["status"], "A simulated analysis."

        with patch("study_views.can_analyze", return_value=True), patch("study_views.run_detailed_analysis",
                                                                        side_effect=fake_run):
            code, printed = self.command(str(self.study_id), "--analyze")
            self.assertEqual((code, printed[1]), (0, line + "succeeded. A simulated analysis."))
            code, printed = self.command(str(self.study_id), "--analyze")
            self.assertEqual((code, printed[1]), (0, line + "not needed (revision 1 was already tried)."))
            outcome["status"] = "failed"
            self.served = [CHANGED_B]
            code, printed = self.command(str(self.study_id), "--analyze")
            self.assertEqual((code, printed[1]), (1, line + "failed. A simulated analysis."))
            code, printed = self.command(str(self.study_id), "--analyze")  # a failed analysis is not repeated
            self.assertEqual((code, printed[1]), (0, line + "not needed (revision 2 was already tried)."))
            other = self.another_study()
            self.send("other-A", "2026-12-02", CONTRACT_A, study_id=other)
            with self.db.session() as session:
                session.add(AnalysisRun(study_id=other, revision_id=latest_revision(session, other).id,
                                        status="running"))
            self.served = [CONTRACT_A]
            code, printed = self.command(str(self.study_id), "--analyze")
            self.assertEqual((code, printed[1]), (0, line + "not started: another analysis is running."))
            with self.db.session() as session:  # a run left "running" by a stopped server runs out
                for run in session.scalars(select(AnalysisRun).where(AnalysisRun.status == "running")):
                    run.started_at = datetime.now(timezone.utc) - timedelta(days=2)
            outcome["status"] = "succeeded"
            code, printed = self.command(str(self.study_id), "--analyze")
            self.assertEqual((code, printed[1]), (0, line + "succeeded. A simulated analysis."))
        self.assertEqual(started, [self.study_id] * 3)


if __name__ == "__main__":
    unittest.main()
