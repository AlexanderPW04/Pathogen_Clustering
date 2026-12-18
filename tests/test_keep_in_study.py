"""Group C: a member who was signed in when uploading can keep a one-off analysis as a saved study.

Step C1 (groundwork): uploads older than 30 minutes are deleted by one timer without another request, the upload
remembers the account that uploaded it, `studies.keep.keep_record` says which files a study would receive, and a
"one-off" batch gets the same checks as the batch form. Step C2a: the box under the overview and the keep page,
which copies the files into a new study; step C2b: into one of the member's studies. Every test uses its own
temporary SQLite database (StudyCase) and the bundled simulated example files; nothing is sent to another host.
"""

import hashlib
import html
import io
import os
import re
import subprocess
import sys
import threading
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from werkzeug.datastructures import MultiDict

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402
from surveillance_fixtures import GENOMES, SHEET, table_of, to_csv  # noqa: E402
from test_studies import BATCH_A, PASSWORD, StudyCase  # noqa: E402
from test_study_corrections import fasta_of, records_of  # noqa: E402

import app as web  # noqa: E402
import literature_view  # noqa: E402
import study_views  # noqa: E402
from genomics.input_inspection import ServerBusy  # noqa: E402
from studies import auth, keep  # noqa: E402
from studies.ingest import import_batch, restage_batch, stage_batch  # noqa: E402
from studies.models import (AnalysisRun, Artifact, DatasetRevision, ImportBatch, Membership, Specimen,  # noqa: E402
                            Study, User)
from studies.state import study_overview  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REGISTER = ROOT / "examples" / "surveillance" / "synthetic_surveillance_register.csv"
EXAMPLE_FILES = ([ROOT / "examples" / "integrated" / name for name in web.INTEGRATED_EXAMPLE_FILES.values()]
                 + [REGISTER])
NOW = datetime(2026, 12, 17, 9, 30, 5, tzinfo=timezone.utc)


class ReviewForm(HTMLParser):
    """The fields a browser posts from the rendered review form (the form of section#review), as shown."""

    def __init__(self):
        super().__init__()
        self.inside, self.fields, self.select, self.first, self.chosen = False, MultiDict(), None, None, None

    def handle_starttag(self, tag, attrs):
        names = dict(attrs)
        if tag == "form":
            self.inside = names.get("action") == "/review" and names.get("id") != "upload-form"
        if not self.inside or "disabled" in names:
            return
        if tag == "input" and names.get("name") and names.get("type", "text") not in {"file", "submit", "button"}:
            if names.get("type") not in {"checkbox", "radio"} or "checked" in names:
                self.fields.add(names["name"], names.get("value", "on"))
        elif tag == "select":
            self.select, self.first, self.chosen = names.get("name"), None, None
        elif tag == "option" and self.select:
            value = names.get("value", "")
            self.first = value if self.first is None else self.first
            if "selected" in names:
                self.chosen = value

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False
        elif tag == "select" and self.select:
            self.fields.add(self.select, self.chosen if self.chosen is not None else (self.first or ""))
            self.select = None


def review_form(page):
    """The review form of `page` as a browser would post it untouched (a MultiDict)."""

    reader = ReviewForm()
    reader.feed(page)
    return reader.fields


def upload(client, paths, extra=()):
    """Upload files through the review step; returns the review page. `extra` holds (content, name)."""

    files = [(io.BytesIO(Path(path).read_bytes()), Path(path).name) for path in paths]
    files += [(io.BytesIO(content), name) for content, name in extra]
    response = client.post("/review", data={"files": files}, content_type="multipart/form-data")
    return response.get_data(as_text=True)


def newest_token():
    with web.STAGED_LOCK:
        return list(web.STAGED)[-1]  # the newest (two uploads can have the same monotonic time on Windows)


def cancel_timer():
    """Stop a waiting expiry timer, so no test leaves one behind for another (and one with old times is gone)."""

    with web.STAGED_LOCK:
        if web.EXPIRY_TIMER is not None:
            web.EXPIRY_TIMER.cancel()
        web.EXPIRY_TIMER = None


class KeepCase(StudyCase):
    def setUp(self):
        super().setUp()
        cancel_timer()
        self.addCleanup(cancel_timer)
        self.addCleanup(web.STAGED.clear)

    def index_of(self, token, name):
        return next(index for index, info in enumerate(web.STAGED[token]["inspections"]) if info["name"] == name)


class ExpiryTest(KeepCase):
    def expire(self, tokens):
        """Make these sets older than STAGED_SECONDS and let a new timer start for them (due at once)."""

        cancel_timer()
        with web.STAGED_LOCK:
            for token in tokens:
                web.STAGED[token]["created"] -= web.STAGED_SECONDS + 5
            web.start_expiry_timer()

    def wait_until_gone(self, tokens):
        """Wait, without any request, until the timer's thread has deleted these sets (generous for a busy
        computer; it normally takes milliseconds)."""

        limit = time.monotonic() + 60
        while time.monotonic() < limit:
            with web.STAGED_LOCK:  # expiry_due holds it until its work is done
                if not any(token in web.STAGED for token in tokens):
                    return
            time.sleep(0.02)
        self.fail("the expired sets were not deleted")

    def test_expired_uploads_are_deleted_without_another_request(self):
        """D8: the 30 minutes end by themselves, not only when the next person uploads."""

        client = web.app.test_client()
        for _ in range(4):
            upload(client, EXAMPLE_FILES[:1])
            if len(web.STAGED) == 1:
                first_timer = web.EXPIRY_TIMER
        self.assertIsNotNone(first_timer)
        self.assertIs(web.EXPIRY_TIMER, first_timer)  # one timer waits, not one per upload
        self.assertTrue(first_timer.is_alive())
        self.assertTrue(first_timer.daemon)  # the server can stop while it waits
        self.assertLessEqual(first_timer.interval, web.STAGED_SECONDS + 1)  # due when the oldest set is too old
        *older, younger = list(web.STAGED)
        folders = {token: Path(item["folder"]) for token, item in web.STAGED.items()}
        self.expire(older)
        self.wait_until_gone(older)
        self.assertFalse(any(folders[token].exists() for token in older))
        self.assertTrue(folders[younger].is_dir())
        with web.STAGED_LOCK:
            next_timer = web.EXPIRY_TIMER
        self.assertTrue(next_timer.is_alive())  # it goes on waiting, for the younger set
        self.assertGreater(next_timer.interval, 60)
        self.expire([younger])
        self.wait_until_gone([younger])
        self.assertFalse(folders[younger].exists())
        self.assertIsNone(web.EXPIRY_TIMER)  # nothing left to wait for

    def test_a_timer_that_cannot_start_is_not_remembered(self):
        """Otherwise no later upload would start one, and the 30 minutes would no longer end by themselves."""

        client = web.app.test_client()
        upload(client, EXAMPLE_FILES[:1])
        cancel_timer()
        with web.STAGED_LOCK:
            with patch.object(threading.Thread, "start", side_effect=RuntimeError("can't start new thread")), \
                    self.assertRaises(RuntimeError):
                web.start_expiry_timer()
            self.assertIsNone(web.EXPIRY_TIMER)
        upload(client, EXAMPLE_FILES[:1])
        self.assertTrue(web.EXPIRY_TIMER.is_alive())


class StartedAsAScriptTest(unittest.TestCase):
    def test_python_app_py_is_one_module(self):
        """README: `python app.py`. The running module is then `__main__`; study_views does `import app`, which must
        be the same module, not a second copy with its own empty STAGED ("The files ... are not here to copy").
        In its own process, with the server's start replaced by the check."""

        code = """
import runpy, sys
from flask import Flask
def check(self, **options):
    import app
    print("same app:", app.app is self, "same uploads:", app.STAGED is sys.modules["__main__"].STAGED, options)
Flask.run = check
runpy.run_path("app.py", run_name="__main__")
"""
        result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertIn("same app: True same uploads: True {'debug': False}", result.stdout)


class OwnerTest(KeepCase):
    def owner_after_upload(self, client):
        upload(client, EXAMPLE_FILES[:1])
        return web.STAGED[newest_token()]["owner_id"]

    def test_the_upload_remembers_the_account_that_uploaded(self):
        member, _ = self.login("owner")
        self.assertEqual(self.owner_after_upload(member), self.owner_id)
        self.assertIsNone(self.owner_after_upload(web.app.test_client()))  # a visitor
        # A staged example ("Run the surveillance example" keeps its review step) is the member's too.
        member.post("/", data={"run_surveillance_example": "1"})
        self.assertEqual(web.STAGED[newest_token()]["owner_id"], self.owner_id)
        with self.db.session() as session:
            session.get(User, self.owner_id).active = False
        self.assertIsNone(self.owner_after_upload(member))  # a deactivated account

    def test_with_saved_studies_off_a_user_object_is_not_an_owner(self):
        class Signed:
            is_authenticated, is_active, id = True, True, 7

        with patch.object(web, "current_user", Signed()), patch.object(study_views, "enabled",
                                                                       return_value=(False, "off")):
            with web.app.test_request_context("/"):
                self.assertIsNone(web.member_id())
            self.assertIsNone(self.owner_after_upload(web.app.test_client()))
        with patch.object(web, "current_user", Signed()), web.app.test_request_context("/"):
            self.assertEqual(web.member_id(), 7)  # the same object counts while saved studies are on
        with patch.object(study_views, "enabled") as asked, web.app.test_request_context("/"):
            self.assertIsNone(web.member_id())
        asked.assert_not_called()  # a visitor: on the hosted site this call writes a line into the server log
        Signed.is_active = False  # an account switched off is nobody's owner, whatever else it says
        with patch.object(web, "current_user", Signed()), web.app.test_request_context("/"):
            self.assertIsNone(web.member_id())


class RecordTest(KeepCase):
    def reviewed(self, form):
        token = form["token"]
        item = web.STAGED[token]
        roles, choices, options = web.review_choices(form, item["inspections"])
        return web.review_dataset(item["files"], item["inspections"], roles, choices, options), choices

    def test_the_record_holds_used_files_with_their_roles(self):
        page = upload(web.app.test_client(), EXAMPLE_FILES, extra=[(b"Note,Text\n1,unused\n", "notes.csv")])
        form = review_form(page)
        token = form["token"]
        form[f"role_{self.index_of(token, 'notes.csv')}"] = "ignore"
        # A file type chosen on the review page goes with the file (here: the one-record FASTA as sequences).
        form[f"role_{self.index_of(token, 'synthetic_reference.fasta')}"] = "fasta"
        review, choices = self.reviewed(form)
        record = keep.keep_record(review, choices, simulated=False, now=NOW)
        roles = {name: role for _, name, role in record["files"]}
        self.assertEqual(roles["synthetic_reference.fasta"], "fasta")
        self.assertEqual(roles["synthetic_surveillance_register.csv"], "register")
        self.assertEqual(len(roles), 7)
        self.assertEqual(record["left_out"], ["notes.csv"])
        self.assertEqual(record["run_at"], NOW)
        self.assertFalse(record["simulated"])
        indexes = {name: index for index, name, _ in record["files"]}
        self.assertEqual(indexes["synthetic_reference.fasta"], self.index_of(token, "synthetic_reference.fasta"))

    def test_an_untouched_review_form_carries_no_column_choice(self):
        register = EXAMPLE_FILES[-1]
        renamed = to_csv(table_of(register.read_text(encoding="utf-8")).rename(columns={"Location_Name": "Ward"}))
        page = upload(web.app.test_client(), [], extra=[(renamed.encode("utf-8"), "register.csv")])
        form = review_form(page)
        self.assertTrue(any(key.startswith("map_0_") for key in form))  # every select is posted as rendered
        review, choices = self.reviewed(form)
        self.assertIsNone(keep.keep_record(review, choices, True, NOW)["mapping"])
        form["map_0_Location_Name"] = "Ward"  # one column chosen by the member: carried
        review, choices = self.reviewed(form)
        mapping = keep.keep_record(review, choices, True, NOW)["mapping"]
        self.assertEqual(mapping["Location_Name"], "Ward")

    def test_one_none_and_several_snapshot_dates(self):
        text = EXAMPLE_FILES[-1].read_text(encoding="utf-8")
        table = table_of(text)
        several = table.copy()
        several.loc[several.index[-1], "Snapshot_Date"] = "2026-04-02"
        cases = [(text, "2026-03-30"), (to_csv(table.drop(columns=["Snapshot_Date"])), None),
                 (to_csv(several), "2026-03-30 to 2026-04-02")]
        for content, expected in cases:
            with self.subTest(expected=expected):
                form = review_form(upload(web.app.test_client(), [], extra=[(content.encode("utf-8"), "r.csv")]))
                review, choices = self.reviewed(form)
                self.assertEqual(keep.keep_record(review, choices, False, NOW)["snapshot"], expected)

    def test_names_have_one_form(self):
        name = keep.run_name(NOW)
        self.assertTrue(keep.NAME.fullmatch(name), name)
        self.assertTrue(name.startswith("one-off-20261217-093005-"))
        self.assertNotEqual(name, keep.run_name(NOW))
        for odd in ["one-off-20261217-093005-ABCDEF12", "one-off-2026121-093005-abcdef12", name + "0",
                    "x" + name, "one-off-20261217-093005-abcdef1\x00"]:
            self.assertIsNone(keep.NAME.fullmatch(odd), odd)


class ChannelTest(KeepCase):
    def files(self):
        records = fasta_of(records_of(GENOMES), only={"ISO-000417", "ISO-KX0102"})
        sheet = table_of(SHEET)
        return [(records.encode("utf-8"), "two.fasta"), (to_csv(sheet[sheet["Accession"].eq("ISO-000417")]).encode("utf-8"),
                                         "sheet.csv", "metadata")]

    def batch(self, batch_id):
        with self.db.session() as session:
            return session.get(ImportBatch, batch_id)

    def test_a_one_off_batch_gets_the_analysis_check(self):
        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, "LAB", "one-off-key", "delta",
                               "2026-12-01", self.files(), channel="one-off")
        batch = self.batch(batch_id)
        self.assertEqual(batch.status, "staged")
        self.assertEqual(batch.channel, "one-off")
        self.assertIsNotNone(batch.summary["analysis_check"])
        self.assertFalse(batch.summary["analysis_check"]["ready"])

    def test_staging_again_keeps_the_channel(self):
        for channel in ["one-off", "manual"]:
            with self.subTest(channel=channel):
                first = stage_batch(self.db, self.store, self.study_id, self.owner_id, "LAB", f"k-{channel}",
                                    "delta", "2026-12-01", self.files(), channel=channel)
                again = restage_batch(self.db, self.store, first, self.owner_id)  # "Stage again"
                mapped = restage_batch(self.db, self.store, again, self.owner_id, mapping={})  # "Apply mapping"
                self.assertEqual(self.batch(again).channel, channel)
                self.assertEqual(self.batch(mapped).channel, channel)


# ---------------------------------------------------------------------------------------------
# Step C2a: the box under the overview, the keep page, a new study
# ---------------------------------------------------------------------------------------------

R1 = "This analysis is not kept. Invited members can keep an analysis in their saved studies"
R2 = "Copy the files of this analysis into a saved study. Possible for at most 30 minutes after the upload."
R3 = "This analysis is not kept: its files were not uploaded while you were signed in to this account."
R4 = "This analysis is not kept: a study reads your files as you uploaded them, without the publication step."
R5 = "This analysis cannot be kept from here: its files are no longer on the server."
SIMULATED = "They stay marked as simulated."
SIMULATED_BADGE = '<span class="badge limited">Simulated records</span>'
T1 = "You are signed in, so after the analysis the results page can offer to copy these files into a saved study"
T1_OLD = "Uploads are kept for at most 30 minutes and deleted when the analysis runs."
T2 = "The uploaded files are still on the server; they are deleted at most 30 minutes after the upload."
T2_OLD = "Uploaded files were deleted when the analysis ran"
T3 = "The file review can no longer be shown. Select the files again below to return to it."
T3_OLD = "Your uploaded files are no longer on the server: they are deleted as soon as an analysis runs"
T4_START = "The uploaded files are no longer on the server."
T4_STUDIES_OFF = "and never after an analysis"
FORM = "Copy into the study and show the preview"
GONE = "The files of this analysis are not here to copy."
K8 = "The server is copying files into a study just now, perhaps these."
K11 = "These files were already copied into"
REFERENCE = "".join((ROOT / "examples" / "integrated" / "synthetic_reference.fasta").read_text().split("\n")[1:])


def keep_link(page):
    found = re.search(r'href="/studies/keep/([^"]+)"', page)
    return found.group(1) if found else None


def csrf_of(page):
    return re.search(r'name="_csrf" value="([^"]+)"', page).group(1)


def box_count(page):
    return page.count('id="keep-in-study"')


def visible(page):
    return html.unescape(" ".join(re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", page, flags=re.S).split()))


class KeepWebCase(KeepCase):
    """Runs through the real routes: upload, the review form as rendered, Run. MAFFT is the project's stand-in."""

    def setUp(self):
        super().setUp()
        with self.db.session() as session:
            other = User(username="member2", password_hash=auth.hash_password(PASSWORD))
            session.add(other)
        patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": "", "NEXTSTRAIN_DATASET_URL": "",
                                           "AI_ENRICHMENT_ENABLED": "", "ANTHROPIC_API_KEY": ""}),
                   patch("literature.config.ENV_FILE", ROOT / "missing.env"),
                   patch("align_sequences.shutil.which", return_value="mafft"),
                   patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE)),
                   patch.dict(web.app.config, {"LITERATURE_INLINE_JOBS": True})]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.member, self.csrf = self.login("owner")

    def sign_in(self, client, name):
        """Sign in on an existing client (the staging token of an earlier upload stays in its forms)."""

        token = csrf_of(client.get("/studies/login").get_data(as_text=True))
        client.post("/studies/login", data={"username": name, "password": PASSWORD, "_csrf": token})

    def review(self, client, paths=(REGISTER,), extra=()):
        form = review_form(upload(client, paths, extra))
        return form, form["token"]

    def run_form(self, client, form):
        with redirect_stdout(io.StringIO()):
            return client.post("/run", data=form).get_data(as_text=True)

    def post(self, client, url, data):
        with redirect_stdout(io.StringIO()):
            return client.post(url, data=data).get_data(as_text=True)

    def kept_run(self, client=None, paths=(REGISTER,), extra=()):
        """A member's run that offers keeping: (results page, staging token, name)."""

        client = client or self.member
        form, token = self.review(client, paths, extra)
        page = self.run_form(client, form)
        name = keep_link(page)
        self.assertIsNotNone(name, visible(page)[:600])
        return page, token, name

    def enrichment_example(self, client):
        """The publication review of the bundled example (offline corpus): (session token, staging token)."""

        page = self.post(client, "/", {"run_integrated_example": "1", "enrich_example": "on"})
        session_token = re.search(r'name="token" value="([^"]+)"', page[page.index('id="literature"'):]).group(1)
        return session_token, literature_view.get_session(session_token)["staged_token"]

    def keep_page(self, name, client=None):
        response = (client or self.member).get(f"/studies/keep/{name}")
        return response.status_code, response.get_data(as_text=True)

    def submit(self, name, client=None, csrf=None, **fields):
        form = {"_csrf": csrf or self.csrf, "study_name": "Kept study", "source_namespace": "LAB-LIMS",
                "source_snapshot": "2026-03-30", **fields}
        return (client or self.member).post(f"/studies/keep/{name}", data=form)

    def studies(self):
        with self.db.session() as session:
            return session.query(Study).count()

    def batches(self):
        with self.db.session() as session:
            return session.query(ImportBatch).count()

    def staged_folder(self, token):
        return Path(web.STAGED[token]["folder"])


def without_overview(real):
    """run_analyses that produces results but no overview (S3)."""

    def run(*args, **kwargs):
        real(*args, **kwargs)
        args[6]["dashboard"] = None
    return run


class RetentionAtTheRunTest(KeepWebCase):
    def test_a_visitors_run_still_deletes_its_uploads(self):
        visitor = web.app.test_client()
        form, token = self.review(visitor)
        folder = self.staged_folder(token)
        page = self.run_form(visitor, form)
        self.assertNotIn(token, web.STAGED)
        self.assertFalse(folder.exists())
        self.assertIn(R1, page)
        self.assertIn(T2_OLD, page)

    def test_files_uploaded_before_signing_in_are_deleted_at_the_run(self):
        client = web.app.test_client()
        form, token = self.review(client)
        self.sign_in(client, "owner")
        page = self.run_form(client, form)
        self.assertNotIn(token, web.STAGED)
        self.assertIn(R3, page)
        self.assertIsNone(keep_link(page))

    def test_another_member_running_the_token_gets_nothing(self):
        other, _ = self.login("member2")
        form, token = self.review(self.member)
        self.assertIn(R3, self.run_form(other, form))  # not kept yet: B's run leaves A's files alone
        self.assertIn(token, web.STAGED)
        self.assertIsNone(web.STAGED[token].get("keep"))
        name = keep_link(self.run_form(self.member, form))
        self.assertIsNotNone(name)
        self.assertIn(R3, self.run_form(other, form))  # kept: B's run changes nothing
        self.assertEqual(web.STAGED[token]["keep"]["name"], name)
        self.assertEqual(web.STAGED[token]["owner_id"], self.owner_id)
        self.assertIn(FORM, self.keep_page(name)[1])

    def test_other_runs_delete_a_set_not_kept(self):
        form, token = self.review(self.member)
        page = self.run_form(web.app.test_client(), form)  # signed out (another browser)
        self.assertNotIn(token, web.STAGED)
        self.assertIsNone(keep_link(page))
        form, token = self.review(self.member)
        with patch.object(study_views, "enabled", return_value=(False, "off")):
            page = self.run_form(self.member, form)  # saved studies off, although the set has an owner
        self.assertNotIn(token, web.STAGED)
        self.assertEqual(box_count(page), 0)
        form, token = self.review(self.member)
        with patch.object(web, "run_analyses", side_effect=without_overview(web.run_analyses)):
            page = self.run_form(self.member, form)
        self.assertNotIn(token, web.STAGED)
        self.assertEqual(box_count(page), 0)

    def test_a_kept_set_is_never_removed_by_a_request(self):
        form, token = self.review(self.member)
        page = self.run_form(self.member, form)
        name = keep_link(page)
        self.assertIn(T2, page)
        page = self.run_form(web.app.test_client(), form)  # signed out in another browser
        self.assertIn(token, web.STAGED)
        self.assertIn(T2, page)
        self.assertEqual(box_count(page), 0)  # not R1: the files can still be kept after signing in again
        self.assertIn(FORM, self.keep_page(name)[1])
        with patch.object(web, "run_analyses", side_effect=without_overview(web.run_analyses)):
            self.run_form(self.member, form)
        self.assertIn(FORM, self.keep_page(name)[1])
        back = self.post(self.member, "/back", {"target": "upload", "token": token})
        self.assertIn(token, web.STAGED)
        self.assertIn("Select files again below.", back)
        self.assertNotIn("were removed from the server", back)  # T7
        self.assertIn(FORM, self.keep_page(name)[1])
        # Through the publication review (/enrich/run) of a set kept by an earlier run.
        session_token, staged = self.enrichment_example(self.member)
        session = literature_view.get_session(session_token)
        name = keep_link(self.run_form(self.member, {**session["form"], "token": staged}))
        self.assertIsNotNone(name)
        page = self.post(self.member, "/enrich/run", {"token": session_token, "skip": "1"})
        self.assertIn(staged, web.STAGED)
        self.assertIn(R4, page)
        self.assertIn(T2, page)
        self.assertIn(FORM, self.keep_page(name)[1])

    def test_running_the_same_files_twice_keeps_one_name(self):
        form, token = self.review(self.member)
        first = self.run_form(self.member, form)
        first_run = web.STAGED[token]["keep"]["run_at"]
        form["map_0_Location_Name"] = "(not used)"  # another choice in the second run
        second = self.run_form(self.member, form)
        name = keep_link(first)
        self.assertEqual(keep_link(second), name)
        record = web.STAGED[token]["keep"]
        self.assertEqual(record["mapping"]["Location_Name"], "(not used)")  # the second run's choices
        self.assertGreater(record["run_at"], first_run)  # and its time
        self.assertIn(f"{record['run_at']:%H:%M} UTC, {record['run_at']:%Y-%m-%d}", self.keep_page(name)[1])
        self.assertEqual(self.submit(name).status_code, 302)
        for _ in range(2):  # both results pages lead to the same answer
            page = self.member.get(f"/studies/keep/{name}", follow_redirects=True).get_data(as_text=True)
            self.assertIn(K11, page)

    def test_files_removed_during_the_run_are_not_offered(self):
        real = web.run_analyses
        for action in ["remove", "expire", "copy"]:
            with self.subTest(action=action):
                form, token = self.review(self.member)
                item = web.STAGED[token]

                def meanwhile(*args, **kwargs):
                    real(*args, **kwargs)
                    with web.STAGED_LOCK:
                        if action == "expire":
                            item["created"] -= web.STAGED_SECONDS + 5
                        elif action == "remove":
                            web.remove_staged(token)
                        else:  # copied in another tab meanwhile: the copy takes the set away
                            web.STAGED.pop(token)

                with patch.object(web, "run_analyses", side_effect=meanwhile):
                    page = self.run_form(self.member, form)
                self.assertIn(R5, page)
                self.assertIsNone(keep_link(page))
                self.assertIn(T2_OLD, page)
                self.assertNotIn("keep", item)
                self.assertNotIn(token, web.STAGED)

    def test_a_new_run_replaces_only_my_own_kept_set(self):
        other, _ = self.login("member2")
        _, other_token, _ = self.kept_run(other)
        _, first, _ = self.kept_run()
        waiting = self.review(self.member)[1]  # my own upload, still at the review in another tab
        _, second, _ = self.kept_run()
        self.assertNotIn(first, web.STAGED)
        self.assertIn(second, web.STAGED)
        self.assertIn(waiting, web.STAGED)
        self.assertIn(other_token, web.STAGED)

    def test_a_full_server_removes_kept_sets_first(self):
        visitor = web.app.test_client()
        waiting = [self.review(visitor)[1]]  # the oldest set: a visitor between review and run
        _, kept_token, _ = self.kept_run()
        waiting += [self.review(visitor)[1] for _ in range(web.STAGED_LIMIT - 2)]
        self.assertEqual(len(web.STAGED), web.STAGED_LIMIT)
        self.review(visitor)  # one more upload: the kept set goes, not the oldest waiting one
        self.assertNotIn(kept_token, web.STAGED)
        self.assertTrue(all(token in web.STAGED for token in waiting))
        page = self.run_form(self.member, {"token": kept_token})  # its owner runs the old form again
        self.assertIn(T4_START, page)
        self.assertNotIn("Nothing was analyzed or kept", page)  # it was analyzed

    def test_a_failed_or_busy_run_changes_nothing(self):
        form, token = self.review(self.member)
        with patch.object(web, "run_analyses", side_effect=lambda *a, **k: a[6].update(server_busy=True,
                                                                                         error="Busy.")):
            page = self.run_form(self.member, form)
        self.assertIn(token, web.STAGED)
        self.assertIsNone(web.STAGED[token].get("keep"))
        self.assertEqual(box_count(page), 0)
        with patch.object(web, "run_analyses", side_effect=lambda *a, **k: a[6].update(error="It broke.")):
            page = self.run_form(self.member, form)
        self.assertIn(token, web.STAGED)
        self.assertIn("Your files are still on the server", page)
        self.assertIsNone(web.STAGED[token].get("keep"))
        self.assertEqual(box_count(page), 0)

    def test_a_failed_run_never_promises_files_that_are_gone(self):
        """S5: the set can expire, be pushed out or be copied in another tab while a run is prepared."""

        for reason, expected in [(None, T4_START), (web.GONE_EXPIRED, web.GONE_EXPIRED)]:
            for outcome in [{"error": "It broke."}, {"server_busy": True, "error": "Your files are still here."}]:
                with self.subTest(reason=reason, outcome=outcome):
                    form, token = self.review(self.member)

                    def meanwhile(*args, **kwargs):
                        with web.STAGED_LOCK:
                            web.remove_staged(token, reason)
                        args[6].update(outcome)

                    with patch.object(web, "run_analyses", side_effect=meanwhile):
                        page = self.run_form(self.member, form)
                    self.assertIn(expected, page)
                    self.assertNotIn("Your files are still", page)
                    self.assertNotIn(token, page)  # no review form of files that are gone

    def test_the_thirty_minutes_still_end(self):
        form, token = self.review(self.member)
        name = keep_link(self.run_form(self.member, form))
        created = web.STAGED[token]["created"]
        self.run_form(self.member, form)  # a re-run does not renew the 30 minutes
        self.assertEqual(web.STAGED[token]["created"], created)
        folder = self.staged_folder(token)
        web.STAGED[token]["created"] -= web.STAGED_SECONDS + 5
        status, page = self.keep_page(name)
        self.assertEqual(status, 200)
        self.assertIn(GONE, page)
        self.assertIn(GONE, self.submit(name).get_data(as_text=True))
        self.assertEqual((self.studies(), self.batches()), (1, 0))  # only the study of setUp
        web.expiry_due()
        self.assertFalse(folder.exists())
        self.assertNotIn(token, web.STAGED)
        self.assertNotIn(token, web.STAGED_GONE)  # a kept set leaves no reason ("Nothing was analyzed or kept")

    def test_a_publication_review_run_is_not_offered(self):
        for client, expected in [(self.member, R4), (web.app.test_client(), None)]:
            with self.subTest(member=expected is not None):
                session_token, staged = self.enrichment_example(client)
                page = self.post(client, "/enrich/run", {"token": session_token, "skip": "1"})
                self.assertNotIn(staged, web.STAGED)
                self.assertIsNone(keep_link(page))
                if expected:
                    self.assertIn(expected, page)
                else:
                    self.assertEqual(box_count(page), 0)


class BoxAndSentencesTest(KeepWebCase):
    def test_a_register_alone_can_be_kept(self):
        page, _, name = self.kept_run()
        self.assertIn(R2, page)
        self.assertEqual(self.submit(name).status_code, 302)
        with self.db.session() as session:
            batch = session.query(ImportBatch).filter_by(batch_key=name).one()
            self.assertEqual(batch.status, "staged", batch.summary.get("problems"))
            self.assertEqual(len(batch.summary["files"]), 1)

    def test_box_and_line_by_state(self):
        visitor = web.app.test_client()
        page = self.run_form(visitor, self.review(visitor)[0])
        self.assertIn(R1, page)
        self.assertIn('<p class="help no-print" id="keep-in-study">', page)
        self.assertIn('href="/studies/login"', page[page.index('id="keep-in-study"'):][:600])
        page, _, _ = self.kept_run()
        self.assertIn(R2, page)
        self.assertNotIn(SIMULATED, page)
        box = page.index('<div class="keep-analysis no-print" id="keep-in-study">')
        self.assertLess(page.index('id="sv-title"'), box)  # under the overview block
        self.assertIn("Keep this in my studies</a>", page[box:box + 600])
        other, _ = self.login("member2")
        self.assertIn(R3, self.run_form(other, self.review(self.member)[0]))
        page = self.post(self.member, "/", {"show_example_dashboard": "1"})
        self.assertIn(SIMULATED, page)
        self.assertIsNotNone(keep_link(page))
        with patch.object(study_views, "enabled", return_value=(False, "off")):
            page = self.run_form(visitor, self.review(visitor)[0])
        self.assertEqual(box_count(page), 0)
        page = self.post(self.member, "/", {"run_integrated_example": "1"})
        self.assertIn('id="overview"', page)
        self.assertEqual(box_count(page), 0)  # a direct example run never had staged files

    def test_every_sentence_about_deleted_uploads_is_true(self):
        visitor = web.app.test_client()
        review = upload(visitor, [REGISTER])
        self.assertIn(T1_OLD, review)
        self.assertNotIn(T1, review)
        review = upload(self.member, [REGISTER])
        self.assertIn(T1, review)
        self.assertNotIn(T1_OLD, review)
        self.assertIn(T1, self.post(self.member, "/", {"run_surveillance_example": "1"}))  # a member's example
        for client in (visitor, self.member):  # a signed-out reader can be the owner of a kept set
            back = self.post(client, "/back", {"target": "review"})
            self.assertIn(T3, back)
            self.assertNotIn(T3_OLD, back)
            gone = self.post(client, "/run", {"token": "unknown"})
            self.assertIn(T4_START, gone)
            self.assertIn("expired", gone)
            self.assertNotIn(T4_STUDIES_OFF, gone)
        with patch.object(study_views, "enabled", return_value=(False, "off")):  # as hosted: nothing is ever kept
            self.assertIn(T3_OLD, self.post(visitor, "/back", {"target": "review"}))
            self.assertIn(T4_STUDIES_OFF, self.post(visitor, "/run", {"token": "unknown"}))
        form, token = self.review(self.member)
        self.assertIn(T1_OLD, self.post(visitor, "/review", {"token": token}))  # signed out: a run deletes it
        self.run_form(self.member, form)
        for client in (visitor, self.login("member2")[0]):  # kept now: their run would not delete it
            page = self.post(client, "/review", {"token": token})
            self.assertIn("Uploads are kept for at most 30 minutes.", page)
            self.assertNotIn(T1_OLD, page)
            self.assertNotIn(T1, page)
        web.STAGED[token]["created"] -= web.STAGED_SECONDS + 5
        web.expiry_due()
        page = self.run_form(self.member, form)
        self.assertNotIn("Nothing was analyzed or kept", page)
        self.assertIn(T4_START, page)

    def test_the_staging_token_is_on_no_results_or_keep_page(self):
        form, token = self.review(self.member)
        page = self.run_form(self.member, form)
        name = keep_link(page)
        self.assertNotIn(token, page)
        self.assertNotIn(token, name)
        self.assertNotIn(token, self.keep_page(name)[1])
        response = self.submit(name)
        self.assertNotIn(token, response.headers["Location"])
        self.assertNotIn(token, self.member.get(response.headers["Location"]).get_data(as_text=True))


class KeepRouteTest(KeepWebCase):
    def test_keep_survives_signing_out_and_in_again(self):
        _, _, name = self.kept_run()
        self.member.post("/studies/logout", data={"_csrf": self.csrf})
        response = self.member.get(f"/studies/keep/{name}")
        self.assertEqual(response.status_code, 302)
        login = response.headers["Location"]
        self.assertIn("/studies/login", login)
        token = csrf_of(self.member.get(login).get_data(as_text=True))
        response = self.member.post(login, data={"username": "owner", "password": PASSWORD, "_csrf": token})
        self.assertEqual(response.headers["Location"], f"/studies/keep/{name}")
        self.assertIn(FORM, self.member.get(response.headers["Location"]).get_data(as_text=True))

    def test_keep_needs_sign_in_csrf_and_the_feature(self):
        _, token, name = self.kept_run()
        self.assertEqual(web.app.test_client().get(f"/studies/keep/{name}").status_code, 302)
        self.assertEqual(self.submit(name, csrf="wrong").status_code, 400)
        self.assertEqual((self.studies(), self.batches()), (1, 0))
        self.assertIn(token, web.STAGED)
        with patch.object(study_views, "enabled", return_value=(False, "off")):
            self.assertEqual(self.member.get(f"/studies/keep/{name}").status_code, 503)
            self.assertEqual(self.submit(name).status_code, 503)
        self.assertEqual((self.studies(), self.batches()), (1, 0))

    def test_another_account_and_odd_names_get_the_gone_page(self):
        _, _, name = self.kept_run()
        other, other_csrf = self.login("member2")
        status, page = self.keep_page(name, other)
        self.assertEqual(status, 200)
        self.assertIn(GONE, page)
        self.assertNotIn(name, visible(page))
        self.assertIn(GONE, self.submit(name, client=other, csrf=other_csrf).get_data(as_text=True))
        odd_names = ["one-off-2026", "x" * 5000, name[:-1] + "%00", name.upper(), name[:8] + "١" * 8 + name[16:]]
        for odd in odd_names:
            for method in ["get", "post"]:
                response = getattr(self.member, method)(f"/studies/keep/{odd}", data={"_csrf": self.csrf})
                self.assertIn(response.status_code, (200, 404), odd[:40])
                if response.status_code == 200:
                    self.assertIn(GONE, response.get_data(as_text=True))
        self.assertEqual((self.studies(), self.batches()), (1, 0))

    def test_keep_makes_one_new_study_with_one_staged_batch(self):
        _, token, name = self.kept_run(paths=EXAMPLE_FILES)
        uploads = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in EXAMPLE_FILES}
        response = self.submit(name)
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(token, web.STAGED)
        with self.db.session() as session:
            study = session.query(Study).filter(Study.name == "Kept study").one()
            self.assertRegex(study.description, r"^Kept from a one-off analysis of \d{4}-\d\d-\d\d \d\d:\d\d UTC\.$")
            self.assertEqual(study.created_by_id, self.owner_id)
            self.assertFalse(study.synthetic)  # files uploaded by the member, not the example button
            self.assertEqual(session.query(Membership).filter_by(study_id=study.id).one().role, "owner")
            batch = session.query(ImportBatch).filter_by(study_id=study.id).one()
            self.assertEqual((batch.channel, batch.status, batch.batch_key), ("one-off", "staged", name))
            stored = {artifact.filename: artifact.sha256 for artifact in
                      session.query(Artifact).filter_by(batch_id=batch.id)}
            self.assertEqual(stored, uploads)
            self.assertEqual(session.query(DatasetRevision).filter_by(study_id=study.id).count(), 0)
        page = self.member.get(response.headers["Location"]).get_data(as_text=True)
        self.assertIn("The files were copied into Kept study. Check the preview and press Commit", page)
        self.assertNotIn(SIMULATED_BADGE, page)

    def test_the_second_of_two_submits_returns_at_once(self):
        _, _, name = self.kept_run()
        started, release = threading.Event(), threading.Event()
        real = study_views.stage_batch

        def held(*args, **kwargs):
            started.set()
            release.wait(30)
            return real(*args, **kwargs)

        answers = {}
        with patch.object(study_views, "stage_batch", side_effect=held):
            first = threading.Thread(target=lambda: answers.update(first=self.submit(name).status_code))
            first.start()
            try:
                self.assertTrue(started.wait(30))
                second, second_csrf = self.login("owner")  # another browser of the same member
                answer = self.submit(name, client=second, csrf=second_csrf)
                self.assertEqual(answer.status_code, 200)
                self.assertIn(K8, answer.get_data(as_text=True))
                self.assertTrue(first.is_alive())  # the second answer came while the first still copied
            finally:
                release.set()
                first.join(30)
        self.assertEqual(answers["first"], 302)
        self.assertEqual((self.studies(), self.batches()), (2, 1))
        third = self.submit(name)
        self.assertEqual(third.status_code, 302)
        self.assertIn(K11, self.member.get(third.headers["Location"]).get_data(as_text=True))

    def test_after_the_copy_only_members_of_the_study_learn_where_it_is(self):
        _, _, name = self.kept_run()
        self.assertEqual(self.submit(name).status_code, 302)
        other, other_csrf = self.login("member2")
        for response in (other.get(f"/studies/keep/{name}"), self.submit(name, client=other, csrf=other_csrf)):
            self.assertEqual(response.status_code, 200)
            page = response.get_data(as_text=True)
            self.assertIn(GONE, page)
            self.assertNotIn("Kept study", page)

    def test_files_are_read_under_the_staging_lock(self):
        _, _, name = self.kept_run(paths=EXAMPLE_FILES)
        seen = []
        real = Path.read_bytes

        def watched(path):
            if web.STAGING_ROOT.resolve() in Path(path).resolve().parents:
                seen.append(web.STAGED_LOCK.locked())
            return real(path)

        with patch.object(Path, "read_bytes", watched):
            self.assertEqual(self.submit(name).status_code, 302)
        self.assertEqual(seen, [True] * 7)

    def test_a_failure_while_staging_leaves_no_study(self):
        _, token, name = self.kept_run()
        cases = [(ServerBusy("Busy reading."), "The server is busy reading another upload. Nothing was copied"),
                 (ValueError("Odd file."), "The files could not be checked: Odd file. Nothing was copied."),
                 (OSError("disk"), None)]
        for error, expected in cases:
            with self.subTest(error=type(error).__name__):
                with patch.object(study_views, "stage_batch", side_effect=error):
                    if expected is None:
                        with patch.dict(web.app.config, {"PROPAGATE_EXCEPTIONS": True}), \
                                self.assertRaises(OSError):
                            self.submit(name)
                    else:
                        page = visible(self.submit(name).get_data(as_text=True))
                        self.assertIn(expected, page)
                        if isinstance(error, ServerBusy):
                            self.assertNotIn("Busy reading.", page)  # K9 does not repeat the reason
                self.assertEqual((self.studies(), self.batches()), (1, 0))
                self.assertIn(token, web.STAGED)
        self.assertEqual(self.submit(name).status_code, 302)  # the lock was released each time

    def test_a_failed_copy_leaves_a_study_that_holds_another_batch(self):
        """S2: the new study is already under My studies while the copy runs, so something may be added to it."""

        _, _, name = self.kept_run()

        def meanwhile(db, store, study_id, user_id, *_, **__):
            self.assertEqual(import_batch(db, store, study_id, user_id, "DEMO-LIMS", "batch-A", "delta", "2026-12-02",
                                          [(BATCH_A, "register.csv")])[1], "committed")
            raise ServerBusy("Busy.")

        with patch.object(study_views, "stage_batch", side_effect=meanwhile):
            self.assertIn("Nothing was copied", visible(self.submit(name).get_data(as_text=True)))
        self.assertEqual((self.studies(), self.batches()), (2, 1))
        with self.db.session() as session:
            study = session.query(Study).filter_by(name="Kept study").one()
            self.assertEqual(session.query(ImportBatch).one().study_id, study.id)
            self.assertEqual(session.query(Membership).filter_by(study_id=study.id).one().role, "owner")

    def test_wrong_dates_names_and_sources_create_nothing(self):
        _, _, name = self.kept_run()
        self.assertNotIn("aria-invalid", self.keep_page(name)[1])
        cases = [({"study_name": " "}, "Name the study.", "study_name"),
                 ({"source_namespace": " "}, "Enter the source system.", "source_namespace"),
                 ({"source_snapshot": "2026-02-30"}, "The source snapshot date must be YYYY-MM-DD", None),
                 ({"source_namespace": "x" * 121}, "The source system may have at most 120 characters",
                  "source_namespace"),
                 ({"source_snapshot": "2026-03-31"}, "The register's Snapshot_Date is 2026-03-30. Use 2026-03-30",
                  "source_snapshot")]
        for fields, expected, field in cases:
            with self.subTest(expected=expected):
                response = self.submit(name, **fields)
                self.assertEqual(response.status_code, 200)
                page = response.get_data(as_text=True)
                self.assertIn('<p class="problem" role="alert" id="keep-problem">', page)
                # The refused field points to the reason (screen readers read them together).
                marked = re.findall(r'<(?:input|select)[^>]* name="(\w+)"[^>]* aria-invalid="true" '
                                    r'aria-describedby="keep-problem"', page)
                self.assertEqual(marked, [field] if field else [])
                page = visible(page)
                self.assertIn(expected, page)
                self.assertNotIn("batch key", page.lower())
        self.assertEqual((self.studies(), self.batches()), (1, 0))
        table = table_of(REGISTER.read_text(encoding="utf-8"))
        table.loc[table.index[-1], "Snapshot_Date"] = "2026-04-02"
        _, _, name = self.kept_run(paths=[], extra=[(to_csv(table).encode("utf-8"), "register.csv")])
        page = visible(self.keep_page(name)[1])
        self.assertIn("The register has several snapshot dates (2026-03-30 to 2026-04-02)", page)
        self.assertNotIn(FORM, page)
        self.assertIn("several snapshot dates", visible(self.submit(name).get_data(as_text=True)))
        self.assertEqual((self.studies(), self.batches()), (1, 0))

    def test_the_reviews_columns_and_file_types_are_used(self):
        renamed = to_csv(table_of(REGISTER.read_text(encoding="utf-8")).rename(columns={"Specimen_ID": "Lab ID"}))
        one = (">IND_A\n" + REFERENCE + "\n").encode("utf-8")  # one record: undecided until a type is chosen
        form, token = self.review(self.member, [], extra=[(renamed.encode("utf-8"), "register.csv"),
                                                          (one, "one.fasta")])
        form["role_0"], form["role_1"] = "register", "reference"  # both files are rejected without these choices
        form = review_form(self.post(self.member, "/review", form))  # "Update review" shows the column choices
        form["map_0_Specimen_ID"] = "Lab ID"
        name = keep_link(self.run_form(self.member, form))
        self.assertIsNotNone(name)
        self.assertIn("It uses the file types and register columns you chose", visible(self.keep_page(name)[1]))
        self.assertEqual(self.submit(name).status_code, 302)
        with self.db.session() as session:
            batch = session.query(ImportBatch).filter_by(batch_key=name).one()
            self.assertEqual(batch.status, "staged", batch.summary.get("problems"))
            self.assertEqual(batch.summary["files"], [{"name": "register.csv", "role": "register"},
                                                      {"name": "one.fasta", "role": "reference"}])

    def test_a_kept_example_is_marked_simulated_whatever_the_form_says(self):
        for synthetic in [None, "off"]:
            with self.subTest(synthetic=synthetic):
                name = keep_link(self.post(self.member, "/", {"show_example_dashboard": "1"}))
                page = visible(self.keep_page(name)[1])
                self.assertIn("These are simulated example files. The study is marked as simulated, and the mark "
                              "cannot be removed.", page)
                fields = {"study_name": f"Example {synthetic}", **({"synthetic": synthetic} if synthetic else {})}
                response = self.submit(name, **fields)
                self.assertEqual(response.status_code, 302)
                with self.db.session() as session:
                    study = session.query(Study).filter_by(name=f"Example {synthetic}").one()
                    self.assertTrue(study.synthetic)
                    study_id = study.id
                self.assertIn("Simulated", self.member.get("/studies/").get_data(as_text=True))
                for address in (response.headers["Location"], f"/studies/{study_id}/history"):
                    self.assertIn(SIMULATED_BADGE, self.member.get(address).get_data(as_text=True))
                batch_id = int(response.headers["Location"].rsplit("/", 1)[1])
                self.member.post(f"/studies/{study_id}/batches/{batch_id}/commit", data={"_csrf": self.csrf})
                export = self.member.get(f"/studies/{study_id}/overview/{study_views.TABLE_NAME}")
                self.assertIn("SIMULATED_", export.headers["Content-Disposition"])
                with self.db.session() as session:
                    specimen = session.query(Specimen.id).filter_by(study_id=study_id).first()[0]
                for address in (f"/studies/{study_id}/batches/new", f"/studies/{study_id}/specimens/{specimen}"):
                    self.assertIn(SIMULATED_BADGE, self.member.get(address).get_data(as_text=True))

    def test_the_keep_page_says_what_stays(self):
        _, _, name = self.kept_run()
        page = visible(self.keep_page(name)[1])
        for sentence in ["The results page itself is not copied. The study reads the files again.",
                         "Copying stores these files with the study at once; their records are added when you press "
                         "Commit on the next page. Every member of the study can open the files. Discarding the "
                         "import does not delete them: only the server administrator can."]:
            self.assertIn(sentence, page)
        for word in ["durable", "permanent", "automatic", "live", "hosted", "Render"]:
            self.assertIsNone(re.search(rf"\b{word}\b", page, re.I), word)
        response = self.submit(name)
        batch_id = int(response.headers["Location"].rsplit("/", 1)[1])
        with self.db.session() as session:
            study_id = session.get(ImportBatch, batch_id).study_id
            keys = [artifact.storage_key for artifact in session.query(Artifact).filter_by(batch_id=batch_id)]
        self.member.post(f"/studies/{study_id}/batches/{batch_id}/discard", data={"_csrf": self.csrf})
        with self.db.session() as session:
            self.assertEqual(session.get(ImportBatch, batch_id).status, "discarded")
        self.assertTrue(keys)
        self.assertTrue(all(self.store.exists(key) for key in keys))  # K3: Discard does not delete them

    def test_commit_then_analysis_is_the_studys_own(self):
        _, _, name = self.kept_run(paths=EXAMPLE_FILES)
        response = self.submit(name, study_name="Kept example files")
        batch_id = int(response.headers["Location"].rsplit("/", 1)[1])
        with self.db.session() as session:
            study_id = session.get(ImportBatch, batch_id).study_id
        self.member.post(f"/studies/{study_id}/batches/{batch_id}/commit", data={"_csrf": self.csrf})
        with redirect_stdout(io.StringIO()):
            page = self.member.post(f"/studies/{study_id}/analysis", data={"_csrf": self.csrf},
                                    follow_redirects=True).get_data(as_text=True)
        self.assertIn("Detailed analysis completed for revision 1", page)
        self.assertIn("Study “Kept example files”: cumulative data through revision 1", page)
        # The same files through the batch form give the same overview.
        form = {"_csrf": self.csrf, "source_namespace": "LAB-LIMS", "batch_key": "form-1",
                "source_snapshot": "2026-03-30", "mode": "delta",
                "files": [(io.BytesIO(path.read_bytes()), path.name) for path in EXAMPLE_FILES[:-1]],
                "register": (io.BytesIO(REGISTER.read_bytes()), REGISTER.name)}
        response = self.member.post(f"/studies/{self.study_id}/batches/new", data=form,
                                    content_type="multipart/form-data")
        form_batch = int(response.headers["Location"].rsplit("/", 1)[1])
        self.member.post(f"/studies/{self.study_id}/batches/{form_batch}/commit", data={"_csrf": self.csrf})
        with self.db.session() as session:
            cards = [{card["key"]: card.get("value") for card in study_overview(session, session.get(Study, number),
                                                                                  1)["metrics"]}
                     for number in (study_id, self.study_id)]
            self.assertEqual(session.query(AnalysisRun).filter_by(study_id=study_id).one().status, "succeeded")
        self.assertEqual(cards[0], cards[1])


# Step C2b: keep into one of the member's existing studies.
SIMULATED_ONLY = ("These are simulated example files. They can go only into a new study or into one marked as "
                  "simulated, so that real and simulated records are never mixed.")


def destinations(page):
    """The study numbers offered in the keep form's "Keep in" list (without "A new study")."""

    found = re.search(r'<select name="destination"[^>]*>(.*?)</select>', page, re.S)
    return [int(value) for value in re.findall(r'<option value="(\d+)"', found.group(1))] if found else None


class ExistingStudyTest(KeepWebCase):
    def add_study(self, name, role="owner", archived=False, synthetic=False):
        """A study with the signed-in member ("owner") in `role` (None: not a member)."""

        with self.db.session() as session:
            study = Study(name=name, synthetic=synthetic,
                          archived_at=datetime.now(timezone.utc) if archived else None)
            session.add(study)
            session.flush()
            if role:
                session.add(Membership(study_id=study.id, user_id=self.owner_id, role=role))
            return study.id

    def archive(self, study_id):
        with self.db.session() as session:
            session.get(Study, study_id).archived_at = datetime.now(timezone.utc)

    def artifacts(self):
        with self.db.session() as session:
            return session.query(Artifact).count()

    def test_the_list_shows_only_studies_i_may_add_to(self):
        uploader = self.add_study("Uploader study", "uploader")
        simulated = self.add_study("Simulated study", "owner", synthetic=True)
        absent = [self.add_study("Viewer study", "viewer"), self.add_study("Archived study", archived=True),
                  self.add_study("Foreign study", None)]
        _, _, name = self.kept_run()
        page = self.keep_page(name)[1]
        self.assertIn('<option value="new" selected>A new study</option>', page)
        self.assertEqual(sorted(destinations(page)), sorted([self.study_id, uploader, simulated]))
        self.assertIn("Used only for a new study.", visible(page))
        for number in absent:
            self.assertNotIn(number, destinations(page))
        # Simulated example files: only studies marked as simulated.
        example = keep_link(self.post(self.member, "/", {"show_example_dashboard": "1"}))
        page = self.keep_page(example)[1]
        self.assertEqual(destinations(page), [simulated])
        self.assertIn("They can go into a new study or into one of yours with this mark.", visible(page))

    def test_uploader_can_keep_into_an_existing_study(self):
        uploader = self.add_study("Uploader study", "uploader")
        _, token, name = self.kept_run()
        response = self.submit(name, destination=str(uploader), study_name="")
        self.assertEqual(response.status_code, 302, visible(response.get_data(as_text=True))[:400])
        self.assertEqual(self.studies(), 2)  # no new study
        with self.db.session() as session:
            batch = session.query(ImportBatch).one()
            self.assertEqual((batch.study_id, batch.channel, batch.batch_key), (uploader, "one-off", name))
        self.assertNotIn(token, web.STAGED)
        page = visible(self.member.get(response.headers["Location"]).get_data(as_text=True))
        self.assertIn("The files were copied into Uploader study.", page)

    def test_an_untouched_review_uses_the_studys_confirmed_mapping(self):
        ward = to_csv(table_of(REGISTER.read_text(encoding="utf-8")).rename(columns={"Location_Name": "Ward"}))
        ward = ward.encode("utf-8")
        _, status, _ = import_batch(self.db, self.store, self.study_id, self.owner_id, "LAB-LIMS", "first",
                                    "delta", "2026-03-30", [(ward, "register.csv")],
                                    mapping={"Location_Name": "Ward"})
        self.assertEqual(status, "committed")
        _, _, name = self.kept_run(paths=[], extra=[(ward, "register.csv")])  # the review form as rendered
        self.assertEqual(self.submit(name, destination=str(self.study_id)).status_code, 302)
        form = {"_csrf": self.csrf, "source_namespace": "LAB-LIMS", "batch_key": "form-2",
                "source_snapshot": "2026-03-30", "mode": "delta", "register": (io.BytesIO(ward), "register.csv")}
        self.member.post(f"/studies/{self.study_id}/batches/new", data=form, content_type="multipart/form-data")
        with self.db.session() as session:
            kept, through_form = [session.query(ImportBatch).filter_by(batch_key=key).one().summary["mapping"]
                                  for key in (name, "form-2")]
        read = {item["field"]: item["column"] for item in kept["fields"]}
        self.assertEqual(read["Location_Name"], "Ward")
        self.assertEqual(kept, through_form)

    def test_a_wrong_study_is_refused_and_nothing_is_copied(self):
        viewer = self.add_study("Viewer study", "viewer")
        stranger = self.add_study("Foreign study", None)
        later = self.add_study("Archived later", "owner")
        _, token, name = self.kept_run()
        self.assertIn(later, destinations(self.keep_page(name)[1]))
        self.archive(later)  # archived after the page was opened
        cases = [(str(viewer), 403), (str(stranger), 404), (str(later), 403), ("2147483648", 404), ("１", 404),
                 ("-1", 404), ("1e3", 404), ("", 404), ("0", 404), ("9" * 5000, 404)]
        for destination, status in cases:
            with self.subTest(destination=destination[:20]):
                response = self.submit(name, destination=destination)
                self.assertEqual(response.status_code, status)
                if destination == str(later):
                    self.assertIn(auth.ARCHIVED_REFUSAL, response.get_data(as_text=True))
        self.assertEqual((self.studies(), self.batches(), self.artifacts()), (4, 0, 0))
        self.assertIn(token, web.STAGED)
        # Real files may go into a simulated study, which keeps its mark.
        simulated = self.add_study("Simulated study", "owner", synthetic=True)
        self.assertEqual(self.submit(name, destination=str(simulated)).status_code, 302)
        with self.db.session() as session:
            self.assertTrue(session.get(Study, simulated).synthetic)
        counts = (self.studies(), self.batches(), self.artifacts())
        self.assertEqual(counts, (5, 1, 1))
        example = keep_link(self.post(self.member, "/", {"show_example_dashboard": "1"}))
        response = self.submit(example, destination=str(self.study_id))  # simulated files, a real study
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn(SIMULATED_ONLY, visible(page))
        self.assertIn('<select name="destination" aria-invalid="true" aria-describedby="keep-problem">', page)
        self.assertEqual((self.studies(), self.batches(), self.artifacts()), counts)

    def test_a_failure_never_removes_an_existing_study(self):
        _, token, name = self.kept_run()
        for error in [ServerBusy("Busy."), ValueError("Odd file.")]:
            with self.subTest(error=type(error).__name__), patch.object(study_views, "stage_batch",
                                                                        side_effect=error):
                self.assertIn("Nothing was copied", visible(self.submit(name, destination=str(self.study_id))
                                                            .get_data(as_text=True)))
        with patch.object(study_views, "stage_batch", side_effect=OSError("disk")), \
                patch.dict(web.app.config, {"PROPAGATE_EXCEPTIONS": True}), self.assertRaises(OSError):
            self.submit(name, destination=str(self.study_id))
        with self.db.session() as session:
            self.assertIsNotNone(session.get(Study, self.study_id))
        self.assertEqual((self.studies(), self.batches()), (1, 0))
        self.assertIn(token, web.STAGED)

    def test_a_near_twin_source_system_is_refused_first(self):
        self.assertEqual(self.batch("batch-A", "2026-12-02", BATCH_A)[1], "committed")  # source DEMO-LIMS
        before = (self.batches(), self.artifacts())
        _, token, name = self.kept_run()
        page = self.keep_page(name)[1]
        self.assertIn('<option value="DEMO-LIMS">', page)  # the study's source systems are suggested
        response = self.submit(name, destination=str(self.study_id), source_namespace="demo-lims")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Source system “demo-lims” differs from this study's “DEMO-LIMS” only by letter case",
                      visible(response.get_data(as_text=True)))
        self.assertEqual((self.batches(), self.artifacts()), before)  # refused before a file is stored
        self.assertIn(token, web.STAGED)


if __name__ == "__main__":
    unittest.main()
