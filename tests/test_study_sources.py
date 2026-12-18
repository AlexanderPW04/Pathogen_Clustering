"""A study's source file (account group D): the address in the study settings and the header lines (step D2a),
and "Check the source now" (step D2b).

No test uses the network: the reader studies.fetch.fetch is replaced by a fake that returns the bytes a test chose
(tests/test_source_fetch.py checks the reader itself). Every case goes through the web routes with a signed-in test
client, as tests/test_study_integration.py does.
"""

import gzip
import hashlib
import html
import io
import logging
import os
import re
import sqlite3
import sys
import threading
import unittest
import zipfile
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from alembic import command
from sqlalchemy import func, select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surveillance_fixtures import (CONTRACT_A, CONTRACT_B, as_tsv, as_xlsx, edited, table_of, to_csv,  # noqa: E402
                                   with_headers)
from test_study_integration import WebCase, csv_table  # noqa: E402

import manage_studies  # noqa: E402
import study_views  # noqa: E402
from genomics.input_inspection import ServerBusy  # noqa: E402
from studies import ingest, sources  # noqa: E402
from studies.backup import backup, restore  # noqa: E402
from studies.db import Database, alembic_config  # noqa: E402
from studies.fetch import Fetched, FetchRefused  # noqa: E402
from studies.models import (DatasetRevision, ImportBatch, Membership, Report, Specimen, Study,  # noqa: E402
                            StudyChange, StudySource, User)
from studies.storage import sha256  # noqa: E402

TOKEN = "Zq7tokenXy"
# A share link with its secret in a middle part of the path, in its last part and in the query.
ADDRESS = f"https://files.example.org/s/{TOKEN}a/register-{TOKEN}b.csv?download=1&key={TOKEN}c"
OTHER = "https://data.example.net/lab/register.csv"
FORBIDDEN_WORDS = ("live", "real-time", "real time", "synchronized", "automatic", "scheduled")


class SourceCase(WebCase):
    def save(self, address, name="HARBOR-LIMS", mode="delta", client=None, token=None, study_id=None):
        """POST the source form; returns the response (not followed)."""

        form = {"section": "source", "source_address": address, "source_namespace": name, "source_mode": mode}
        if token is not False:
            form["_csrf"] = token or self.token
        return (client or self.client).post(f"/studies/{study_id or self.study_id}/settings", data=form)

    def saved(self, address, **options):
        """Save through the form; returns the sentence shown afterwards."""

        response = self.save(address, **options)
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:300])
        page = (options.get("client") or self.client).get(response.headers["Location"]).get_data(as_text=True)
        return re.search(r'<div class="notice-box panel" role="status"><p>(.*?)</p>', page, re.S).group(1)

    def row(self):
        with self.db.session() as session:
            row = sources.source_row(session, self.study_id)
            if row is not None:
                session.expunge(row)
            return row

    def header_lines(self, client=None):
        page = self.study_page(client=client)
        found = re.search(r'<ul class="study-sources" id="study-source">(.*?)</ul>', page, re.S)
        lines = re.findall(r"<li>(.*?)</li>", found.group(1)) if found else []
        problem = re.search(r'id="study-source-problem">(.*?)</p>', page, re.S)
        return [line.replace("&#39;", "'").replace("&amp;", "&") for line in lines], (
            problem.group(1).replace("&#39;", "'") if problem else None)

    def set_row(self, **values):
        with self.db.session() as session:
            row = sources.source_row(session, self.study_id)
            for key, value in values.items():
                setattr(row, key, value)


class SchemaTest(SourceCase):
    def test_an_existing_database_gets_the_table_and_goes_back(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A)
        path = self.folder / "studies.db"

        def tables():
            connection = sqlite3.connect(path)
            try:
                names = [name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
                         if name != "alembic_version"]
                return {name: connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in names}
            finally:
                connection.close()

        study_views.STATE["db"].dispose()
        command.downgrade(alembic_config(self.url), "0004_external_identities")
        before = tables()
        self.assertNotIn("study_sources", before)
        self.assertEqual((before["specimens"], before["memberships"]), (8, 3))
        study_views.configure(self.url, self.folder / "artifacts")  # opening the database upgrades it
        self.db = study_views.database()
        self.assertEqual(tables(), {**before, "study_sources": 0})
        command.check(alembic_config(self.url))  # the model and migration 0005 describe the same table
        self.client, self.token = self.login("owner")
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        self.assertIn("Source file at files.example.org: not checked yet.", self.study_page())
        study_views.STATE["db"].dispose()
        command.downgrade(alembic_config(self.url), "0004_external_identities")  # a working downgrade
        after = tables()
        self.assertEqual(after, {**before, "study_changes": before["study_changes"] + 1})
        command.upgrade(alembic_config(self.url), "head")
        self.assertEqual(tables()["study_sources"], 0)


class FormTest(SourceCase):
    def test_only_an_owner_saves_a_source_and_the_form_needs_csrf(self):
        uploader, uploader_token = self.login("uploader")
        viewer, viewer_token = self.login("viewer")
        outsider, outsider_token = self.login("outsider")
        self.assertEqual(self.save(ADDRESS, client=uploader, token=uploader_token).status_code, 403)
        self.assertEqual(self.save(ADDRESS, client=viewer, token=viewer_token).status_code, 403)
        self.assertEqual(self.save(ADDRESS, client=outsider, token=outsider_token).status_code, 404)
        self.assertEqual(self.save(ADDRESS, token=False).status_code, 400)
        self.assertIsNone(self.row())
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        row = self.row()
        self.assertEqual((row.kind, row.address, row.source_namespace, row.mode, row.updated_by_id),
                         ("register", ADDRESS, "HARBOR-LIMS", "delta", self.owner_id))
        self.assertEqual(self.saved(ADDRESS), "Nothing changed.")
        self.assertEqual(self.saved("", name=""), sources.REMOVED)
        self.assertIsNone(self.row())
        self.assertEqual(self.saved(""), "Nothing changed.")

    def test_refused_addresses_and_names_are_not_saved(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A)  # a committed batch of HARBOR-LIMS
        cases = [(dict(address="http://files.example.org/r.csv"), sources_bad()),
                 (dict(address="https://user:pw@files.example.org/r.csv"), sources_bad()),
                 (dict(address="https://files.example.org:8443/r.csv"),
                  "Only the standard https port is used; remove :8443 from the address."),
                 (dict(address="https://10.0.0.5/r.csv"),
                  "The address must name a public host, such as files.example.org."),
                 (dict(address="https://files.example.org/" + "x" * 480), "The address is longer than 500 characters."),
                 (dict(address="https://data.example.net/r.csv"),
                  "The host data.example.net is not on this server's list of allowed source hosts."),
                 (dict(address=ADDRESS, name=""),
                  "Give the source system name of the register (for example LAB-LIMS)."),
                 (dict(address=ADDRESS, name="L" * 121), "The source system may have at most 120 characters."),
                 (dict(address=ADDRESS, name="harbor-lims"),
                  "Source system “harbor-lims” differs from this study's “HARBOR-LIMS” only by letter case or "
                  "spaces. Use “HARBOR-LIMS”: under another spelling every specimen would be counted a second time."),
                 (dict(address=ADDRESS, mode="replace"), "Choose the import mode: update (delta) or full snapshot.")]
        with patch.dict(os.environ, {"SOURCE_ALLOWED_HOSTS": " files.example.org , other.example.org"}):
            for fields, sentence in cases:
                with self.subTest(**fields):
                    shown = self.saved(fields.pop("address"), **fields)
                    self.assertEqual(shown.replace("&#39;", "'"), "Not saved. " + sentence)
                    self.assertIsNone(self.row())
            self.assertEqual(self.saved(ADDRESS, mode="snapshot"), sources.SAVED)  # an allowed host is accepted
        self.assertEqual(self.row().mode, "snapshot")

    def test_an_archived_study_refuses_a_source(self):
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        with self.db.session() as session:
            session.get(Study, self.study_id).archived_at = datetime.now(timezone.utc)
        self.assertEqual(self.saved(OTHER), "The study is archived (read-only); its settings can no longer be "
                                            "changed.")
        self.assertEqual(self.row().address, ADDRESS)
        self.assertEqual(self.header_lines()[0][1], sources.ARCHIVED)
        settings_page = self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
        form = settings_page[settings_page.index('id="source-form"'):]
        self.assertNotIn("Save the source", form[:form.index("</form>")])


def sources_bad():
    return ("The address must be a complete https address of a file, without spaces, a user name or a "
            "password.")


class PrivacyTest(SourceCase):
    def downloads(self, client, pages):
        """Every link of these pages into the study, fetched once: (address, status, name, bytes)."""

        found = []
        links = sorted({link.replace("&amp;", "&") for page in pages
                        for link in re.findall(rf'href="(/studies/{self.study_id}[^"]*)"', page)}
                       - {f"/studies/{self.study_id}/settings"})  # the owner's form, checked as a page above
        for link in links:
            response = client.get(link)
            found.append((link, response.status_code, response.headers.get("Content-Disposition", ""),
                          response.data))
        return found

    def test_members_see_the_host_and_never_the_address(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A)
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        viewer, _ = self.login("viewer")
        for name, client in (("viewer", viewer), ("owner", self.client)):
            with self.subTest(name):
                pages = [self.study_page(client=client),
                         client.get(f"/studies/{self.study_id}/history").get_data(as_text=True),
                         client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)]
                self.assertIn("Source file at files.example.org: not checked yet.", pages[0])
                if name == "owner":
                    field = re.escape(ADDRESS.replace("&", "&amp;"))
                    self.assertEqual(len(re.findall(f'name="source_address" maxlength="500" value="{field}"',
                                                    pages[2])), 1)
                    pages[2] = re.sub(r'name="source_address" maxlength="500" value="[^"]*"', "", pages[2])
                    self.assertIn("A file at files.example.org; source system HARBOR-LIMS; update.", pages[2])
                fetched = self.downloads(client, pages)
                self.assertGreaterEqual(len([item for item in fetched if item[2]]), 3)  # files were among them
                for page in pages:
                    self.assertNotIn(TOKEN, page)
                for link, _, disposition, content in fetched:
                    self.assertNotIn(TOKEN, link + disposition, link)
                    self.assertNotIn(TOKEN.encode(), content, link)

    def test_a_database_error_holds_no_address(self):
        connection = sqlite3.connect(self.folder / "studies.db")
        connection.execute("CREATE TRIGGER refuse BEFORE INSERT ON study_sources BEGIN SELECT RAISE(ABORT, "
                           "'refused by the test'); END")
        connection.commit()
        connection.close()
        records = []
        handler = logging.Handler(logging.DEBUG)
        handler.emit = records.append
        root = logging.getLogger()
        root.addHandler(handler)
        self.addCleanup(root.removeHandler, handler)
        # An earlier test module may have left the shared app in testing mode, where Flask raises the error instead
        # of answering with its page; this test is about the page and the log, so it asks for the page.
        with patch.dict(self.client.application.config, {"PROPAGATE_EXCEPTIONS": False}):
            response = self.save(ADDRESS)
        self.assertEqual(response.status_code, 500)
        texts = [response.get_data(as_text=True)] + [record.getMessage() for record in records]
        texts += [str(record.exc_info[1]) for record in records if record.exc_info]
        self.assertTrue(any("refused by the test" in text for text in texts))  # the failure was logged
        for text in texts:
            self.assertNotIn(TOKEN, text)
        self.assertIsNone(self.row())


class HistoryAndHeaderTest(SourceCase):
    def test_saving_another_address_forgets_the_last_check(self):
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        now = datetime.now(timezone.utc)
        checked = dict(check_started_at=now, last_checked_at=now, last_trigger="command", last_result="not-imported",
                       last_message="Not imported from files.example.org: something.", last_changed_at=now,
                       last_revision=1, last_sha256="a" * 64, refused_sha256="b" * 64, refused_revision=1,
                       kept={"updated": "2026-12-01"})
        for change in (dict(address=OTHER), dict(name="LAB-2"), dict(mode="snapshot")):
            with self.subTest(**change):
                self.set_row(**checked)
                values = {"address": self.row().address, "name": self.row().source_namespace,
                          "mode": self.row().mode}
                values.update(change)
                self.assertEqual(self.saved(values.pop("address"), **values), sources.SAVED)
                row = self.row()
                self.assertEqual({column: getattr(row, column) for column in sources.CHECK_COLUMNS},
                                 dict.fromkeys(sources.CHECK_COLUMNS))
        self.set_row(**checked)
        row = self.row()
        self.assertEqual(self.saved(row.address, name=row.source_namespace, mode=row.mode), "Nothing changed.")
        self.assertEqual(self.row().last_sha256, "a" * 64)  # the same values keep the last check

    def test_the_change_history_keeps_host_and_checksum(self):
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        self.assertEqual(self.saved(OTHER, mode="snapshot"), sources.SAVED)
        self.assertEqual(self.saved(""), sources.REMOVED)
        with self.db.session() as session:
            changes = session.scalars(select(StudyChange).where(StudyChange.kind == "source")
                                      .order_by(StudyChange.id)).all()
            kept = [(change.before, change.after) for change in changes]
        first = {"host": "files.example.org", "address_checksum": sha256(ADDRESS.encode())[:8],
                 "source_system": "HARBOR-LIMS", "mode": "delta"}
        second = {"host": "data.example.net", "address_checksum": sha256(OTHER.encode())[:8],
                  "source_system": "HARBOR-LIMS", "mode": "snapshot"}
        self.assertEqual(kept, [({}, first), (first, second), (second, {})])
        page = self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
        self.assertIn("host: files.example.org → data.example.net", page)
        self.assertNotIn(TOKEN, page)
        self.assertNotIn("source", study_views.OVERVIEW_SETTINGS)  # no overview prints it

    def test_the_header_lines_in_every_state(self):
        self.assertEqual(self.header_lines(), ([], None))  # no source: nothing new on the page
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        viewer, _ = self.login("viewer")
        self.assertEqual(self.header_lines(viewer), (["Source file at files.example.org: not checked yet.",
                                                      sources.READ_WHEN], None))
        checked = datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc)
        self.set_row(last_checked_at=checked, last_trigger="command", last_result="same", last_message="")
        self.assertEqual(self.header_lines(viewer)[0][0], "Source file at files.example.org: last checked "
                         "2026-12-10 08:30 UTC by the fetch command: same file as the last one accepted.")
        with self.db.session() as session:
            uploader = session.scalar(select(User.id).where(User.username == "uploader"))
        message = "Not imported from files.example.org: the file could not be read as a table (CSV in UTF-8, TSV " \
                  "or XLSX). <b>"
        self.set_row(last_trigger="button", last_checked_by_id=uploader, last_result="unreadable",
                     last_message=message, last_changed_at=checked - timedelta(days=2), last_revision=4)
        lines, problem = self.header_lines(viewer)
        self.assertEqual(lines, ["Source file at files.example.org: last checked 2026-12-10 08:30 UTC by uploader: "
                                 "could not be read. The last check that changed the study: 2026-12-08 08:30 UTC "
                                 "(revision 4).", sources.READ_WHEN])
        # A refused batch of the source that is repaired under History makes a later revision without a check,
        # so the line names the last check that changed the study, not the last change by the source's file.
        self.assertNotIn("It last changed the study", self.study_page(client=viewer))
        self.assertEqual(problem, "Problem at the last check: " + message.replace("<b>", "&lt;b&gt;"))
        for result, words in sources.RESULT_WORDS.items():
            self.set_row(last_result=result, last_message="")
            self.assertIn(f"by uploader: {words}.", self.header_lines(viewer)[0][0])
        with self.db.session() as session:  # the owner who saved it is now a viewer
            session.scalar(select(Membership).where(Membership.user_id == self.owner_id)).role = "viewer"
        self.assertEqual(self.header_lines(viewer)[0][1], sources.FORMER_OWNER)
        with self.db.session() as session:
            session.scalar(select(Membership).where(Membership.user_id == self.owner_id)).role = "owner"
            session.get(User, self.owner_id).active = False  # an owner whose account was switched off
        self.assertEqual(self.header_lines(viewer)[0][1], sources.FORMER_OWNER)
        with self.db.session() as session:
            session.get(User, self.owner_id).active = True
            session.get(Study, self.study_id).archived_at = datetime.now(timezone.utc)
        self.assertEqual(self.header_lines(viewer)[0][1], sources.ARCHIVED)
        for page in (self.study_page(client=viewer), self.client.get(f"/studies/{self.study_id}/settings")
                     .get_data(as_text=True)):
            words = re.sub(r"<[^>]+>", " ", page).lower()
            for word in FORBIDDEN_WORDS:
                self.assertIsNone(re.search(rf"\b{word}\b", words), word)

    def test_a_former_owner_is_replaced_by_saving_again(self):
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        with self.db.session() as session:
            second = User(username="second", password_hash=session.get(User, self.owner_id).password_hash)
            session.add(second)
            session.flush()
            session.add(Membership(study_id=self.study_id, user_id=second.id, role="owner"))
            session.scalar(select(Membership).where(Membership.user_id == self.owner_id)).role = "viewer"
            second_id = second.id
        client, token = self.login("second")
        self.assertIn("Saved by owner,", client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True))
        self.assertEqual(self.saved(ADDRESS, client=client, token=token), sources.TAKEN_OVER)
        self.assertEqual(self.row().updated_by_id, second_id)
        self.assertEqual(self.header_lines()[0][1], sources.READ_WHEN)


class BackupTest(SourceCase):
    def test_backup_and_restore_keep_the_source(self):
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        archive = self.folder / "backup.zip"
        manifest = backup(self.url, self.folder / "artifacts", archive)
        self.assertEqual(manifest["rows"]["study_sources"], 1)
        clean = self.folder / "restored"
        url = f"sqlite:///{(clean / 'studies.db').as_posix()}"
        report = restore(archive, url, clean / "files")
        self.assertEqual((report["problems"], report["matches_manifest"]), ([], True))
        restored = Database(url)
        try:
            with restored.session() as session:
                row = session.scalars(select(StudySource)).one()
                self.assertEqual((row.address, row.source_namespace, row.mode, row.last_checked_at),
                                 (ADDRESS, "HARBOR-LIMS", "delta", None))
        finally:
            restored.dispose()

    def test_a_removed_or_replaced_address_is_not_in_a_later_backup(self):
        """SQLite leaves the bytes of a deleted row in the file unless it is told to overwrite them (PRAGMA
        secure_delete in studies/db.py); the online backup would copy them."""

        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        self.assertEqual(self.saved(OTHER), sources.SAVED)  # replaced: the earlier address goes too
        archive = self.folder / "backup_replaced.zip"
        backup(self.url, self.folder / "artifacts", archive)
        with zipfile.ZipFile(archive) as packed:
            self.assertNotIn(TOKEN.encode(), packed.read("studies.db"))
            self.assertIn(OTHER.encode(), packed.read("studies.db"))  # the search does find a stored address
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        self.assertEqual(self.saved(""), sources.REMOVED)
        archive = self.folder / "backup_removed.zip"
        backup(self.url, self.folder / "artifacts", archive)
        with zipfile.ZipFile(archive) as packed:
            for name in packed.namelist():
                self.assertNotIn(TOKEN.encode(), packed.read(name), name)
                self.assertNotIn(b"data.example.net/lab", packed.read(name), name)


# ---------------------------------------------------------------------------------------------
# Step D2b: "Check the source now" (the reader is replaced by a fake; nothing goes over the network)
# ---------------------------------------------------------------------------------------------

HOST = "files.example.org"
UNCHANGED = " The study is unchanged."
CHANGED_B = edited(CONTRACT_A, {"DEMO-SP001": {"Genotype": "Genotype B"}})  # same date, one value changed
REFUSED = edited(CONTRACT_A, {"DEMO-SP001": {"Sample_Kind": "sludge"}})  # a value the register does not accept
OVERVIEW_UPDATED = " The overview is updated; the detailed analysis has not been run for this revision yet."


def dated(text, day):
    """The register with every row's Snapshot_Date set to `day`."""

    table = table_of(text)
    table["Snapshot_Date"] = day
    return to_csv(table)


def utc_today():
    return datetime.now(timezone.utc).date()


def cut_in_the_last_row(text):
    """The register as a reader finds it while the file is still being written: the last row ends early."""

    return text.rstrip("\n").rsplit(",", 3)[0]


class CheckCase(SourceCase):
    def setUp(self):
        super().setUp()
        self.served, self.fetched = [], []
        self.addCleanup(lambda: self.db.dispose())  # an engine the command made the test reopen closes its file
        fake = patch("studies.sources.fetch", side_effect=self.fake_fetch)
        fake.start()
        self.addCleanup(fake.stop)

    def fake_fetch(self, address, **options):
        """The next file of self.served (the last one stays): text, bytes, an exception, or a function."""

        self.fetched.append(address)
        item = self.served.pop(0) if len(self.served) > 1 else self.served[0]
        if callable(item):
            item = item()
        if isinstance(item, BaseException):
            raise item
        content = item.encode("utf-8") if isinstance(item, str) else item
        return Fetched(content, hashlib.sha256(content).hexdigest())

    def press(self, client=None, token=None):
        """Press "Check the source now"; returns the sentence shown on the study page afterwards."""

        client = client or self.client
        response = client.post(f"/studies/{self.study_id}/source/check", data={"_csrf": token or self.token})
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:300])
        page = client.get(response.headers["Location"]).get_data(as_text=True)
        return html.unescape(re.search(r'role="status"><p>(.*?)</p>', page, re.S).group(1))

    def command(self, *arguments):
        """manage_studies.py fetch-source: (exit status, printed lines)."""

        printed = io.StringIO()
        with redirect_stdout(printed):
            code = manage_studies.main(["--database-url", self.url, "--artifact-dir", str(self.folder / "artifacts"),
                                        "fetch-source", *arguments])
        return code, printed.getvalue().splitlines()

    def batches(self):
        with self.db.session() as session:
            return [(batch.id, batch.batch_key, batch.channel, batch.status, (batch.summary or {}).get("feed"))
                    for batch in session.scalars(select(ImportBatch).where(ImportBatch.study_id == self.study_id)
                                                 .order_by(ImportBatch.id))]

    def held(self):
        """What the study holds: its specimens with their values and snapshots, revisions and reports."""

        with self.db.session() as session:
            specimens = sorted((item.external_id, item.genotype, item.sample_kind, item.source_snapshot)
                               for item in session.scalars(select(Specimen).where(Specimen.study_id == self.study_id)))
            revisions = session.scalar(select(func.count(DatasetRevision.id))
                                       .where(DatasetRevision.study_id == self.study_id))
            reports = session.scalar(select(func.count(Report.id)).where(Report.study_id == self.study_id))
        return specimens, revisions, reports

    def batch_page(self, batch_id, client=None):
        return (client or self.client).get(f"/studies/{self.study_id}/batches/{batch_id}").get_data(as_text=True)


class CheckTest(CheckCase):
    def test_a_changed_file_becomes_one_revision_through_the_feed_channel(self):
        self.assertEqual(self.saved(ADDRESS), sources.SAVED)
        self.served = [CONTRACT_A]
        sentence = self.press()
        self.assertRegex(sentence, r"^Imported from files\.example\.org\. Revision 1: 8 new and 0 changed specimen")
        self.assertTrue(sentence.endswith(OVERVIEW_UPDATED), sentence)
        self.assertEqual(self.fetched, [ADDRESS])
        [(batch_id, key, channel, status, feed)] = self.batches()
        self.assertRegex(key, r"^feed-\d{8}-\d{6}-[0-9a-f]{8}$")
        self.assertEqual((channel, status, feed), ("feed", "committed", {"host": HOST, "trigger": "button"}))
        viewer, _ = self.login("viewer")
        page = self.batch_page(batch_id, viewer)
        self.assertIn("<dt>Read from</dt><dd>files.example.org, by owner</dd>", page)
        self.assertIn("(feed)", viewer.get(f"/studies/{self.study_id}/history").get_data(as_text=True))
        lines, problem = self.header_lines(viewer)
        self.assertRegex(lines[0], r"^Source file at files\.example\.org: last checked \S+ \S+ UTC by owner: "
                                   r"imported\. The last check that changed the study: \S+ \S+ UTC "
                                   r"\(revision 1\)\.$")
        self.assertIsNone(problem)
        self.served = [CHANGED_B]
        code, printed = self.command(str(self.study_id))
        self.assertEqual(code, 0)
        self.assertTrue(printed[0].startswith(f"Study {self.study_id} source file: imported as revision 2. "
                                              "Revision 2: 0 new and 1 changed specimen"), printed)
        batch_id, _, channel, status, feed = self.batches()[-1]
        self.assertEqual((channel, status, feed), ("feed", "committed", {"host": HOST, "trigger": "command"}))
        self.assertIn("<dt>Read from</dt><dd>files.example.org, by the fetch command</dd>", self.batch_page(batch_id))

    def test_an_unchanged_file_adds_no_batch_row(self):
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        self.assertTrue(self.press().startswith("Imported from files.example.org."))
        self.assertEqual(self.press(), "The file at files.example.org is the same as the last one that was accepted, "
                                       "so nothing was imported.")
        self.assertEqual(len(self.batches()), 1)
        self.assertIn(": same file as the last one accepted.", self.header_lines()[0][0])

    def test_a_file_that_returns_to_earlier_values_is_imported(self):
        self.saved(ADDRESS)
        for content, genotype, revision in ((CONTRACT_A, "Genotype A", 1), (CHANGED_B, "Genotype B", 2),
                                            (CONTRACT_A, "Genotype A", 3)):
            self.served = [content]
            self.assertTrue(self.press().startswith(f"Imported from files.example.org. Revision {revision}:"))
            with self.db.session() as session:
                self.assertEqual(session.scalar(select(Specimen.genotype).where(
                    Specimen.study_id == self.study_id, Specimen.external_id == "DEMO-SP001")), genotype)
        self.assertEqual([batch[3] for batch in self.batches()], ["committed"] * 3)

    def test_the_sentences_after_an_import_by_hand_and_after_a_refused_file(self):
        self.send("batch-A", "2026-12-02", CONTRACT_A)  # the same file, imported by hand first
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        self.assertEqual(self.press(), "The file at files.example.org was read; every record in it is already in "
                                       "the study.")
        self.assertEqual(self.batches()[-1][3], "no-op")
        self.assertIn(": read, every record was already in the study.", self.header_lines()[0][0])
        self.served = [REFUSED]
        sentence = self.press()
        self.assertTrue(sentence.startswith("Not imported from files.example.org: ") and "sludge" in sentence
                        and sentence.endswith(UNCHANGED), sentence)
        lines, problem = self.header_lines()
        self.assertIn(": not imported.", lines[0])
        self.assertEqual(html.unescape(problem), "Problem at the last check: " + sentence[:-len(UNCHANGED)])
        self.assertNotIn("The study is unchanged", self.study_page())  # a later commit would make it untrue there
        self.served = [CONTRACT_A]
        self.assertEqual(self.press(), "The file at files.example.org is the same as the last one that was accepted, "
                                       "so nothing was imported.")
        self.assertIsNone(self.header_lines()[1])

    def test_a_wrong_partial_or_hostile_file_leaves_the_study_unchanged(self):
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        self.assertTrue(self.press().startswith("Imported from"))
        before, rows = self.held(), len(self.batches())
        not_table = "Not imported from files.example.org: the file could not be read as a table (CSV in UTF-8, TSV " \
                    "or XLSX)." + UNCHANGED
        no_date = table_of(CONTRACT_A).drop(columns=["Snapshot_Date"])
        # A rule of the feed only: every row needs the date, so a file cut in its last row is not imported.
        no_row_date = ("Not imported from files.example.org: the register needs a Snapshot_Date column with the same "
                       "date in every row (found: 2026-12-02 and no date in row {row})." + UNCHANGED)
        cases = [("Latin-1 CSV", CHANGED_B.replace("Site A", "Site \u00c4").encode("latin-1"), not_table),
                 ("PDF", b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n", not_table),
                 ("damaged workbook", as_xlsx(CHANGED_B)[:300], not_table),
                 ("no date", to_csv(no_date), "Not imported from files.example.org: the register needs a "
                  "Snapshot_Date column with the same date in every row (found: none)." + UNCHANGED),
                 ("a date column that is blank in every row", dated(CHANGED_B, ""),
                  "Not imported from files.example.org: the register needs a Snapshot_Date column with the same "
                  "date in every row (found: none)." + UNCHANGED),
                 ("two dates", edited(CHANGED_B, {"DEMO-SP002": {"Snapshot_Date": "2026-12-03"}}),
                  "Not imported from files.example.org: the register needs a Snapshot_Date column with the same "
                  "date in every row (found: 2026-12-02 to 2026-12-03)." + UNCHANGED),
                 # The row is named as the import names rows (the heading is row 1): DEMO-SP002 is row 3.
                 ("one value that is not a date", edited(CHANGED_B, {"DEMO-SP002": {"Snapshot_Date": "12/02/2026"}}),
                  "Not imported from files.example.org: the register needs a Snapshot_Date column with the same "
                  "date in every row (found: 2026-12-02 and a value that is not a date in row 3)." + UNCHANGED),
                 ("no real date at all", dated(CHANGED_B, "2026-02-30"),
                  "Not imported from files.example.org: the register needs a Snapshot_Date column with the same "
                  "date in every row (found: a value that is not a date in row 2)." + UNCHANGED),
                 ("a row without a date", edited(CHANGED_B, {"DEMO-SP002": {"Snapshot_Date": ""}}),
                  no_row_date.format(row=3)),
                 ("a value that is not a date and a row without one",
                  edited(CHANGED_B, {"DEMO-SP002": {"Snapshot_Date": ""}, "DEMO-SP005": {"Snapshot_Date": "soon"}}),
                  "Not imported from files.example.org: the register needs a Snapshot_Date column with the same "
                  "date in every row (found: 2026-12-02 and a value that is not a date in row 6 and no date in "
                  "row 3)." + UNCHANGED),
                 ("cut in its last row", cut_in_the_last_row(CHANGED_B), no_row_date.format(row=9)),
                 ("refused by the reader", FetchRefused("files.example.org answered HTTP 404."),
                  "files.example.org answered HTTP 404." + UNCHANGED),
                 ("a value that is not accepted", REFUSED, None)]
        for name, content, expected in cases:
            with self.subTest(name):
                self.served = [content]
                sentence = self.press()
                if expected is None:
                    self.assertTrue(sentence.startswith("Not imported from files.example.org: "), sentence)
                    rows += 1  # a refused batch is kept, with its reasons
                else:
                    self.assertEqual(sentence, expected)
                self.assertEqual(self.held(), before)
                self.assertEqual(len(self.batches()), rows)
                self.assertEqual(html.unescape(self.header_lines()[1]),
                                 "Problem at the last check: " + sentence[:-len(UNCHANGED)])

    def test_a_gzip_register_over_the_limit_is_refused_before_it_is_read(self):
        self.saved(ADDRESS)
        self.served = [gzip.compress(b"x" * (60 * 1024 * 1024 + 1), compresslevel=1)]
        with patch("studies.ingest.read_register", side_effect=AssertionError("read before unpacking")):
            self.assertEqual(self.press(), "Not imported from files.example.org: the compressed file is damaged, or "
                                           "holds more than 60 MB." + UNCHANGED)
        self.assertEqual(self.batches(), [])
        self.served = [gzip.compress(CONTRACT_A.encode("utf-8"))]
        self.assertTrue(self.press().startswith("Imported from files.example.org. Revision 1:"))
        self.served = [as_tsv(CHANGED_B)]
        self.assertTrue(self.press().startswith("Imported from files.example.org. Revision 2:"))
        with self.db.session() as session:
            names = list(session.scalars(select(ImportBatch.id).where(ImportBatch.study_id == self.study_id)))
        pages = [self.batch_page(number) for number in names]
        self.assertIn("register.csv", pages[0])
        self.assertIn("register.tsv", pages[1])
        self.served = [as_xlsx(CONTRACT_A, date_cells=True)]  # a spreadsheet's date cells are read as dates
        self.assertTrue(self.press().startswith("Imported from files.example.org. Revision 3:"))
        self.assertIn("register.xlsx", self.batch_page(self.batches()[-1][0]))
        self.assertNotIn(TOKEN, "".join(pages))  # the name never comes from the address

    def test_a_register_with_too_many_rows_is_refused_in_the_feed_only(self):
        """A rule of the feed only: importing a very long register holds the server for minutes, and a source
        file is chosen outside the study's membership. By hand the same file is imported as before."""

        self.assertEqual(sources.FEED_MAX_ROWS, 20_000)
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]  # 8 rows
        with patch.object(sources, "FEED_MAX_ROWS", 7), \
                patch("studies.ingest.import_batch", side_effect=AssertionError("staged")):
            self.assertEqual(self.press(), "Not imported from files.example.org: the register has 8 rows; a source "
                                           "file may have at most 7 rows." + UNCHANGED)
        self.assertEqual((self.batches(), self.held()[1]), ([], 0))
        self.assertEqual(self.header_lines()[1], "Problem at the last check: Not imported from files.example.org: "
                                                 "the register has 8 rows; a source file may have at most 7 rows.")
        with patch.object(sources, "FEED_MAX_ROWS", 7):
            self.send("by-hand", "2026-12-02", CONTRACT_A)  # the rule is not one of uploads by hand
        self.assertEqual(self.held()[1], 1)
        with patch.object(sources, "FEED_MAX_ROWS", 8):  # exactly the limit is read
            self.assertEqual(self.press(), "The file at files.example.org was read; every record in it is already "
                                           "in the study.")
        many = sources.TOO_MANY_ROWS.format(rows=100_000, most=sources.FEED_MAX_ROWS)
        self.assertEqual(many, "the register has 100,000 rows; a source file may have at most 20,000 rows.")

    def test_a_busy_server_is_not_called_an_unreadable_file(self):
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        busy = "The server was busy reading another upload." + UNCHANGED + " You can check again later."
        with patch("studies.ingest.read_register", side_effect=ServerBusy("busy")):
            self.assertEqual(self.press(), busy)
        self.assertEqual(self.batches(), [])
        self.assertEqual(self.header_lines()[1], "Problem at the last check: The server was busy reading another "
                                                 "upload.")
        with patch("studies.ingest.commit_batch", side_effect=ServerBusy("busy")):
            self.assertEqual(self.press(), busy)
        self.assertEqual([batch[3] for batch in self.batches()], ["discarded"])  # no staged batch is left behind
        self.assertTrue(self.press().startswith("Imported from files.example.org. Revision 1:"))

    def test_a_column_that_needs_a_choice_is_named_and_can_be_repaired_under_history(self):
        self.saved(ADDRESS)
        self.served = [with_headers(CONTRACT_A, {"Sample_Kind": "Material"})]
        sentence = self.press()
        self.assertTrue(sentence.startswith("Not imported from files.example.org: ") and "Sample_Kind" in sentence,
                        sentence)
        [(batch_id, _, _, status, _)] = self.batches()
        self.assertEqual(status, "rejected")
        uploader, token = self.login("uploader")  # the repair, as today: choose the column under History
        response = uploader.post(f"/studies/{self.study_id}/batches/{batch_id}/mapping",
                                 data={"_csrf": token, "map_Sample_Kind": "Material"})
        repaired = int(response.headers["Location"].rsplit("/", 1)[1])
        self.assertIn("Revision 1", self.commit(repaired))
        lines, problem = self.header_lines()
        self.assertIn(": not imported.", lines[0])  # still true: it says what the last check found
        self.assertTrue(problem.startswith("Problem at the last check: Not imported from"))
        self.assertNotIn("The study is unchanged", self.study_page())
        self.assertEqual(self.press(), "The file at files.example.org was read; every record in it is already in "
                                       "the study.")  # the confirmed column choice is proposed for the next file

    def test_a_future_snapshot_date_is_refused_in_the_feed_only(self):
        """The rule M2 of the feed only: a register dated after tomorrow (UTC) is refused; by hand it is still
        accepted with its warning."""

        self.saved(ADDRESS)
        today = utc_today()
        tomorrow, later = today + timedelta(days=1), today + timedelta(days=2)
        with patch("studies.sources.utc_today", return_value=today):  # the same day even when midnight passes
            self.served = [dated(CONTRACT_A, tomorrow.isoformat())]
            self.assertTrue(self.press().startswith("Imported from files.example.org. Revision 1:"))
            before = self.held()
            self.served = [dated(CHANGED_B, later.isoformat())]
            self.assertEqual(self.press(), f"Not imported from files.example.org: the register was dated {later}, "
                                           "which was in the future at this check." + UNCHANGED)
        self.assertEqual(self.held(), before)  # every source_snapshot unchanged
        preview, batch_id = self.stage("by-hand", later.isoformat(), dated(CHANGED_B, later.isoformat()))
        self.assertIn("is in the future", preview)
        self.assertIn("Revision 2", self.commit(batch_id))

    def test_a_refused_or_failed_file_is_tried_again(self):
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]

        def failing(db, store, batch_id, user_id=None):
            with db.session() as session:
                batch = session.get(ImportBatch, batch_id)
                batch.status, batch.message = "failed", "The database refused this batch (simulated)."
                return batch.status, batch.message

        with patch("studies.ingest.commit_batch", side_effect=failing):
            self.assertEqual(self.press(), "The import failed; its batch under History says why." + UNCHANGED)
        self.assertEqual(self.batches()[-1][3], "failed")
        self.assertTrue(self.press().startswith("Imported from files.example.org. Revision 1:"))
        self.served = [REFUSED]
        for _ in range(2):  # the button always tries a refused file again
            self.assertTrue(self.press().startswith("Not imported from files.example.org: "))
        self.assertEqual([batch[3] for batch in self.batches()], ["failed", "committed", "rejected", "rejected"])


class ClaimTest(CheckCase):
    def test_no_database_session_is_open_during_the_fetch(self):
        self.saved(ADDRESS)
        errors = []

        def write():
            try:
                with self.db.session() as session:
                    session.get(Study, self.study_id).description = "written while the file was read"
            except Exception as error:  # noqa: BLE001 - reported by the assertion below
                errors.append(error)

        def reading():
            writer = threading.Thread(target=write)
            writer.start()
            writer.join(90)
            return CONTRACT_A

        self.served = [reading]
        self.assertTrue(self.press().startswith("Imported from"))
        self.assertEqual(errors, [])
        with self.db.session() as session:
            self.assertEqual(session.get(Study, self.study_id).description, "written while the file was read")

    def test_two_checks_at_once_import_once(self):
        self.saved(ADDRESS)
        started, release, results = threading.Event(), threading.Event(), []

        def slow():
            started.set()
            release.wait(90)
            return CONTRACT_A

        self.served = [slow]

        def first():
            results.append(sources.check_register(self.db, self.store, self.study_id, trigger="command",
                                                  user_id=None, allowed_hosts=frozenset()))

        thread = threading.Thread(target=first)
        thread.start()
        self.addCleanup(thread.join, 90)
        self.addCleanup(release.set)
        self.assertTrue(started.wait(90))
        second = sources.check_register(self.db, self.store, self.study_id, trigger="button", user_id=self.owner_id,
                                        allowed_hosts=frozenset())
        self.assertEqual(second[:2], ("busy", "A check of this source is already running, or one stopped less than "
                                              "15 minutes ago. Nothing was read."))
        release.set()
        thread.join(90)
        self.assertEqual(results[0][0], "imported")
        self.assertEqual(len(self.fetched), 1)
        self.assertEqual(len(self.batches()), 1)
        self.assertIsNone(self.row().check_started_at)  # the claim is released

    def test_an_old_claim_runs_out(self):
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        self.set_row(check_started_at=datetime.now(timezone.utc) - timedelta(minutes=14))
        self.assertEqual(self.press(), "A check of this source is already running, or one stopped less than 15 "
                                       "minutes ago. Nothing was read.")
        self.assertEqual(self.fetched, [])
        self.set_row(check_started_at=datetime.now(timezone.utc) - timedelta(minutes=16))
        self.assertTrue(self.press().startswith("Imported from"))

    def test_the_lock_never_waits(self):
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        self.assertTrue(sources.SOURCE_LOCK.acquire(blocking=False))
        self.addCleanup(lambda: sources.SOURCE_LOCK.locked() and sources.SOURCE_LOCK.release())
        answers = []
        thread = threading.Thread(target=lambda: answers.append(self.press()))
        thread.start()
        thread.join(25)  # a request that does not wait ends in well under a second; 25 s leave a wide margin
        self.assertFalse(thread.is_alive(), "the request waited for the lock")
        self.assertEqual(answers, ["The server is reading another source just now. Nothing was read; try again in a "
                                   "minute."])
        self.assertEqual(self.fetched, [])

    def test_an_error_while_the_claim_or_the_result_is_written_is_one_sentence(self):
        """A failing database at the start or the end of a check: the person reads the error sentence, not an
        error page, and no log line holds the error's text (it could hold the address)."""

        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        stopped = "The check stopped with an error; History shows whether anything was imported."
        records = []
        handler = logging.Handler(logging.DEBUG)
        handler.emit = records.append
        root = logging.getLogger()
        root.addHandler(handler)
        self.addCleanup(root.removeHandler, handler)
        with patch("studies.sources.claim_source", side_effect=RuntimeError(ADDRESS)):
            self.assertEqual(self.press(), stopped)
        self.assertEqual((self.fetched, self.batches()), ([], []))
        # The staged batch cannot be discarded: the result is still written and the claim released.
        with patch("studies.ingest.commit_batch", side_effect=ServerBusy("busy")), \
                patch("studies.ingest.discard_batch", side_effect=RuntimeError(ADDRESS)):
            self.assertEqual(self.press(), stopped)
        row = self.row()
        self.assertEqual((row.check_started_at, row.last_result, row.last_message), (None, "error", stopped))
        self.assertEqual([batch[3] for batch in self.batches()], ["staged"])  # it can be discarded under History
        # The result cannot be written after the import: the sentence, and the claim runs out as after a stop.
        with patch("studies.sources.settle", side_effect=RuntimeError(ADDRESS)):
            self.assertEqual(self.press(), stopped)
        self.assertEqual(self.held()[1], 1)  # History shows it: revision 1 was made
        self.assertEqual(self.press(), "A check of this source is already running, or one stopped less than 15 "
                                       "minutes ago. Nothing was read.")
        for record in records:
            self.assertNotIn(TOKEN, record.getMessage())
            self.assertNotIn(TOKEN, str(record.exc_info[1]) if record.exc_info else "")

    def test_a_source_changed_during_its_check_keeps_the_new_row_clean(self):
        self.saved(ADDRESS)

        def saved_again(address):
            with self.db.session() as session:  # what the settings form does when another value is saved
                row = sources.source_row(session, self.study_id)
                row.address = address
                sources.forget_checks(row)

        def changed_while_reading():
            saved_again(OTHER)
            return CONTRACT_A

        self.served = [changed_while_reading]
        self.assertEqual(self.press(), "The source was changed while it was being read. Nothing was imported.")
        self.assertEqual(self.batches(), [])
        row = self.row()
        self.assertEqual(row.address, OTHER)
        self.assertEqual({column: getattr(row, column) for column in sources.CHECK_COLUMNS},
                         dict.fromkeys(sources.CHECK_COLUMNS))
        real_import = ingest.import_batch

        def changed_while_importing(*arguments, **options):
            saved_again(ADDRESS)
            return real_import(*arguments, **options)

        self.served = [CONTRACT_A]
        with patch("studies.ingest.import_batch", side_effect=changed_while_importing):
            self.assertTrue(self.press().startswith("Imported from data.example.net. Revision 1:"))
        row = self.row()  # the person who pressed read what happened; the new row holds nothing of it
        self.assertEqual(row.address, ADDRESS)
        self.assertEqual({column: getattr(row, column) for column in sources.CHECK_COLUMNS},
                         dict.fromkeys(sources.CHECK_COLUMNS))


class ButtonTest(CheckCase):
    def test_the_button_and_route_follow_the_roles(self):
        button = "Check the source now</button>"
        self.assertNotIn(button, self.study_page())  # no source: no button
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        uploader, uploader_token = self.login("uploader")
        viewer, viewer_token = self.login("viewer")
        outsider, outsider_token = self.login("outsider")
        self.assertIn(button, self.study_page())
        self.assertIn(button, self.study_page(client=uploader))
        self.assertNotIn(button, self.study_page(client=viewer))
        address = f"/studies/{self.study_id}/source/check"
        self.assertEqual(viewer.post(address, data={"_csrf": viewer_token}).status_code, 403)
        self.assertEqual(outsider.post(address, data={"_csrf": outsider_token}).status_code, 404)
        self.assertEqual(self.client.post(address, data={}).status_code, 400)
        self.assertEqual(self.fetched, [])
        self.assertTrue(self.press(uploader, uploader_token).startswith("Imported from"))
        with self.db.session() as session:
            session.get(Study, self.study_id).archived_at = datetime.now(timezone.utc)
        self.assertNotIn(button, self.study_page())
        self.assertEqual(self.client.post(address, data={"_csrf": self.token}).status_code, 403)
        self.assertEqual(len(self.fetched), 1)

    def test_a_source_of_a_former_owner_is_not_checked(self):
        self.saved(ADDRESS)
        self.served = [CONTRACT_A]
        with self.db.session() as session:
            session.scalar(select(Membership).where(Membership.user_id == self.owner_id)).role = "viewer"
        uploader, token = self.login("uploader")
        self.assertEqual(self.press(uploader, token), sources.FORMER_OWNER)
        # No button while the source is not read: pressing could only repeat the header's second line.
        self.assertNotIn("Check the source now</button>", self.study_page(client=uploader))
        self.assertEqual(self.header_lines(uploader)[0][1], sources.FORMER_OWNER)
        code, printed = self.command(str(self.study_id))
        self.assertEqual((code, printed[0]), (1, f"Study {self.study_id} source file: {sources.FORMER_OWNER}"))
        self.assertEqual(self.fetched, [])
        self.assertEqual(self.batches(), [])

    def test_a_saver_who_stops_being_an_owner_during_the_fetch_stops_the_import(self):
        self.saved(ADDRESS)
        uploader, token = self.login("uploader")

        def owner_becomes(role=None, active=True, archived=None):
            with self.db.session() as session:
                if role:
                    session.scalar(select(Membership).where(Membership.user_id == self.owner_id)).role = role
                session.get(User, self.owner_id).active = active
                session.get(Study, self.study_id).archived_at = archived

        def while_reading(**change):
            def reading():
                owner_becomes(**change)
                return CONTRACT_A
            return reading

        cases = [(dict(role="viewer"), sources.FORMER_OWNER), (dict(role="owner", active=False), sources.FORMER_OWNER),
                 (dict(role="owner", archived=datetime.now(timezone.utc)), sources.ARCHIVED)]
        for number, (change, sentence) in enumerate(cases, start=1):
            with self.subTest(**change):
                owner_becomes(role="owner")  # as it was when the button was pressed
                self.served = [while_reading(**change)]
                self.assertEqual(self.press(uploader, token), sentence)
                self.assertEqual((len(self.fetched), self.batches(), self.held()[1]), (number, [], 0))
                row = self.row()  # nothing is stored, and the claim is released
                self.assertEqual({column: getattr(row, column) for column in sources.CHECK_COLUMNS},
                                 dict.fromkeys(sources.CHECK_COLUMNS))

    def test_pages_of_a_study_without_a_source_keep_their_bytes(self):
        """The source lines, the button and "Read from" add nothing, not even a blank line, to the pages of a
        study without a source (their templates strip the white space around the new blocks)."""

        page = self.send("batch-A", "2026-12-02", CONTRACT_A)
        self.assertIn('Add or update a batch</a>\n        \n      <a class="button-link"', page)
        self.assertIn('</dl>\n  \n  <p class="freshness', page)
        batch = self.batch_page(self.batches()[-1][0])
        self.assertIn("<dt>Mode</dt><dd>Update (new or changed records)</dd>\n    \n    <dt>Staged</dt>", batch)
        self.saved(ADDRESS)  # with a source the lines and the button are there
        page = self.study_page()
        self.assertIn('</dl>\n  <ul class="study-sources" id="study-source"><li>', page)
        self.assertIn('Check the source now</button></form>\n      <a class="button-link"', page)

    def test_the_page_says_what_triggers_a_check_and_never_says_live(self):
        trigger = ("read only when someone presses “Check the source now” or when the fetch command is run on the "
                   "server.")
        self.assertEqual(self.saved(ADDRESS), "The source was saved. Nothing has been read yet: press “Check the "
                                              "source now” on the study page, then read that batch under History.")
        self.assertEqual(self.header_lines()[0][1], "It is " + trigger)
        settings_page = self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
        self.assertIn("The file is " + trigger, settings_page)
        self.assertIn("overwrites a value that was corrected only in this application, by a batch made by hand, or is "
                      "refused when that batch has a later date.", settings_page)
        self.assertNotIn("corrected only here", settings_page)
        self.served = [CONTRACT_A]
        self.press()
        self.served = [REFUSED]
        self.press()
        batch_id = self.batches()[-1][0]
        for page in (self.study_page(), self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True),
                     self.batch_page(batch_id),
                     self.client.get(f"/studies/{self.study_id}/history").get_data(as_text=True)):
            # The overview's existing sentence (templates/_surveillance_overview.html, not changed by this group)
            # says what the overview is not; it is the only use of one of these words and it stays true.
            page = page.replace("it is not a live feed.", "")
            words = re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S)).lower()
            for word in FORBIDDEN_WORDS:
                found = re.search(rf"\b{word}\b", words)
                self.assertIsNone(found, found and words[found.start() - 100:found.end() + 50])

    def test_counts_are_the_same_as_for_the_same_file_by_hand(self):
        with self.db.session() as session:
            hand = Study(name="Hand study")
            session.add(hand)
            session.flush()
            session.add(Membership(study_id=hand.id, user_id=self.owner_id, role="owner"))
            hand_id = hand.id
        self.send("batch-A", "2026-12-02", CONTRACT_A, study_id=hand_id)
        self.send("batch-B", "2026-12-09", CONTRACT_B, study_id=hand_id)
        self.saved(ADDRESS)
        for content in (CONTRACT_A, CONTRACT_B):
            self.served = [content]
            self.assertTrue(self.press().startswith("Imported from"))
        results = []
        for number in (self.study_id, hand_id):
            page = self.study_page(study_id=number)
            table = csv_table(self.client.get(self.overview_link(page, "Overview (CSV)")).data)
            rows = table[~table["Record_Type"].eq("provenance")].to_dict("records")
            names = ("Contract study", "Hand study")  # the study names differ, nothing else may
            results.append((self.numbers_of(number), [{key: re.sub("|".join(names), "STUDY", value)
                                                       for key, value in row.items()} for row in rows]))
        self.assertEqual(results[0][0], results[1][0])
        self.maxDiff = None
        self.assertEqual(results[0][1], results[1][1])

    def numbers_of(self, study_id):
        original, self.study_id = self.study_id, study_id
        try:
            return self.numbers()
        finally:
            self.study_id = original


if __name__ == "__main__":
    unittest.main()
