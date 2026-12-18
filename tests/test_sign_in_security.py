"""Password sign-in: equal work for every name, a growing wait after failed attempts, a new session at sign-in.

Design B (steps B3 and B4) with the critique's M1 and S4: every checked attempt computes exactly one scrypt hash;
after three free failures each further failure makes the next attempt for that user name wait (2 seconds,
doubling, at most 300 seconds); the server never sleeps and no account is locked; the whole cookie session is
renewed at sign-in; "next" never leads outside the studies pages. Critique S2: PASSWORD_SIGN_IN=off hides the
password form. The clock of the wait rule is patched, so no test sleeps. The wait tests use user names that no
other test uses, and the failure record is reset by StudyCase.setUp.

Step B5 (SessionCounterTest): each account has a counter that is part of its sign-in cookie; signing out,
deactivation, reactivation and a new password raise it, so every copy of an older cookie is signed out.
"""

import io
import os
import re
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_studies import PASSWORD, StudyCase  # noqa: E402

import app as web  # noqa: E402
import manage_studies  # noqa: E402
import study_views  # noqa: E402
from studies import auth, config  # noqa: E402
from studies.models import User  # noqa: E402

WRONG = "not the right password"
UNKNOWN = "Unknown user name or wrong password."


def wait_sentence(seconds):
    return f"Too many failed sign-ins with this user name. Wait {seconds} seconds, then try again."


class SignInCase(StudyCase):
    def add_user(self, name, active=True):
        with self.db.session() as session:
            session.add(User(username=name, password_hash=auth.hash_password(PASSWORD), active=active))

    def attempt(self, name, password, client=None, next_address=None):
        """One POST to the sign-in form, with a CSRF token read from the page as a browser would."""

        client = client or web.app.test_client()
        page = client.get("/studies/login").get_data(as_text=True)
        token = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        address = "/studies/login"
        query = {"next": next_address} if next_address is not None else None
        return client.post(address, query_string=query,
                           data={"username": name, "password": password, "_csrf": token})


class PasswordSignInTest(SignInCase):
    def test_every_checked_attempt_hashes_once(self):
        self.add_user("hash-count-off", active=False)
        real = auth.check_password_hash
        calls = []

        def counting(stored, password):
            calls.append(stored)
            return real(stored, password)

        cases = [("hash-count-nobody", WRONG, 200), ("owner", WRONG, 200), ("hash-count-off", PASSWORD, 200),
                 ("owner", PASSWORD, 302)]
        with patch("studies.auth.check_password_hash", side_effect=counting):
            for name, password, status in cases:
                calls.clear()
                response = self.attempt(name, password)
                self.assertEqual(response.status_code, status, name)
                self.assertEqual(len(calls), 1, name)  # exactly one hash: unknown, wrong, deactivated or right
                if status == 200:
                    self.assertIn(UNKNOWN, response.get_data(as_text=True))
        # The dummy hash costs the same as a real one: the same method and parameters (critique S4).
        method = auth.hash_password("a long enough password").split("$")[0]
        self.assertTrue(method.startswith("scrypt:"), method)
        self.assertEqual(auth.dummy_hash().split("$")[0], method)
        self.assertEqual(auth.dummy_hash(), auth.dummy_hash())  # made once, not on every attempt

    def test_the_fourth_failure_starts_a_wait_and_a_success_clears_it(self):
        self.add_user("wait-four")
        with patch("studies.auth.clock", return_value=1000.0) as clock, \
                patch("studies.auth.check_password_hash", wraps=auth.check_password_hash) as hashed:
            for _ in range(3):
                self.assertEqual(self.attempt("wait-four", WRONG).status_code, 200)
            self.assertEqual(auth.wait_seconds("wait-four", 1000.0), 0)  # three failures are free
            self.assertEqual(self.attempt("wait-four", WRONG).status_code, 200)  # the fourth is still checked
            hashed.reset_mock()
            refused = self.attempt("wait-four", PASSWORD)  # the right password, but inside the wait
            self.assertEqual(refused.status_code, 429)
            self.assertIn(wait_sentence(2), refused.get_data(as_text=True))
            self.assertNotIn(UNKNOWN, refused.get_data(as_text=True))
            self.assertEqual(hashed.call_count, 0)  # an attempt inside the wait is not checked at all
            clock.return_value = 1001.0
            self.assertIn("Wait 1 second, then", self.attempt("wait-four", PASSWORD).get_data(as_text=True))
            clock.return_value = 1002.0
            self.assertEqual(self.attempt("wait-four", PASSWORD).status_code, 302)
            # A success clears the record: the next failure is a free one again.
            self.assertEqual(auth.wait_seconds("wait-four", 1002.0), 0)
            self.assertEqual(self.attempt("wait-four", WRONG).status_code, 200)
            self.assertEqual(self.attempt("wait-four", PASSWORD).status_code, 302)

    def test_the_wait_doubles_and_stops_at_300_seconds(self):
        expected = {1: 0, 2: 0, 3: 0, 4: 2, 5: 4, 6: 8, 7: 16, 8: 32, 9: 64, 10: 128, 11: 256, 12: 300, 13: 300,
                    20: 300}
        for failures in range(1, 21):
            auth.record_failure("wait-doubling", 5000.0)
            if failures in expected:
                self.assertEqual(auth.wait_seconds("wait-doubling", 5000.0), expected[failures], failures)
        self.assertEqual(auth.wait_seconds("wait-doubling", 5299.5), 1)  # whole seconds, rounded up
        self.assertEqual(auth.wait_seconds("wait-doubling", 5300.0), 0)
        # The rule is checked by name: a name with surrounding spaces is the same name.
        self.assertEqual(auth.wait_seconds("  wait-doubling ", 5000.0), 300)
        with patch("studies.auth.clock", return_value=5100.0):
            response = self.attempt("wait-doubling", WRONG)
        self.assertEqual(response.status_code, 429)
        self.assertIn(wait_sentence(200), response.get_data(as_text=True))

    def test_unknown_and_known_names_wait_alike(self):
        self.add_user("wait-known")
        pages = {}
        with patch("studies.auth.clock", return_value=2000.0):
            for name in ("wait-known", "wait-nobody"):
                for _ in range(4):
                    self.assertEqual(self.attempt(name, WRONG).status_code, 200, name)
                response = self.attempt(name, PASSWORD)
                self.assertEqual(response.status_code, 429, name)
                pages[name] = response.get_data(as_text=True)
            self.assertIn(wait_sentence(2), pages["wait-known"])
            # The form token and the script nonce (frontend increment 1c) are new for every response.
            varying = r'name="_csrf" value="[^"]+"|<script nonce="[^"]+"'
            without_token = {name: re.sub(varying, "", page) for name, page in pages.items()}
            self.assertEqual(without_token["wait-known"], without_token["wait-nobody"])  # the same page, word for word
            # Another name is not slowed down by them (the wait is per user name, never per server).
            self.assertEqual(self.attempt("owner", PASSWORD).status_code, 302)

    def test_records_are_forgotten_after_15_minutes_and_capped(self):
        for _ in range(5):
            auth.record_failure("wait-forgotten", 100.0)
        self.assertEqual(auth.wait_seconds("wait-forgotten", 100.0), 4)
        self.assertEqual(auth.wait_seconds("wait-forgotten", 100.0 + 15 * 60 - 1), 0)
        self.assertIn("wait-forgotten", auth.FAILURES)
        self.assertEqual(auth.wait_seconds("wait-forgotten", 100.0 + 15 * 60), 0)
        self.assertNotIn("wait-forgotten", auth.FAILURES)  # forgotten 15 minutes after the last failure
        auth.record_failure("wait-forgotten", 100.0 + 15 * 60)
        self.assertEqual(auth.FAILURES["wait-forgotten"][0], 1)  # counting starts again
        # At most 10,000 names are kept; when full, the name whose last failure is oldest is dropped.
        self.assertEqual(auth.MOST_NAMES, 10_000)
        auth.clear_all_failures()
        with patch("studies.auth.MOST_NAMES", 3):
            for number, name in enumerate(["wait-cap-1", "wait-cap-2", "wait-cap-3"]):
                auth.record_failure(name, 10.0 + number)
            auth.record_failure("wait-cap-1", 20.0)  # a newer failure makes wait-cap-1 the newest record
            auth.record_failure("wait-cap-4", 21.0)
        self.assertEqual(sorted(auth.FAILURES), ["wait-cap-1", "wait-cap-3", "wait-cap-4"])
        self.assertEqual(auth.FAILURES["wait-cap-1"][0], 2)

    def test_the_wait_never_sleeps(self):
        with patch("time.sleep", side_effect=AssertionError("the server must never sleep")), \
                patch("studies.auth.clock", return_value=3000.0):
            for _ in range(6):
                self.attempt("wait-no-sleep", WRONG)
            self.assertEqual(self.attempt("wait-no-sleep", WRONG).status_code, 429)

    def test_parallel_attempts_are_counted_before_the_password_is_checked(self):
        # Repair of security finding SF5: the wait check and the count of the attempt are one step, so an attempt
        # sent while another one is still being checked already sees it counted.
        for _ in range(3):
            auth.record_failure("wait-parallel", 4000.0)
        entered, release, results = threading.Event(), threading.Event(), {}
        real = auth.check_password_hash

        def slow_first_hash(stored, password):
            if not entered.is_set():
                entered.set()
                release.wait(10)  # the first attempt stays inside its hash until the second one was answered
            return real(stored, password)

        def first_attempt():
            results["first"] = self.attempt("wait-parallel", WRONG).status_code

        with patch("studies.auth.clock", return_value=4000.0), \
                patch("studies.auth.check_password_hash", side_effect=slow_first_hash) as hashed:
            first = threading.Thread(target=first_attempt)
            first.start()
            try:
                self.assertTrue(entered.wait(10))
                second = self.attempt("wait-parallel", WRONG)
            finally:
                release.set()
                first.join(10)
        self.assertEqual(results.get("first"), 200)  # the fourth failure is still checked ...
        self.assertEqual(second.status_code, 429)  # ... and the attempt sent meanwhile must wait, unchecked
        self.assertIn(wait_sentence(2), second.get_data(as_text=True))
        self.assertEqual(hashed.call_count, 1)
        self.assertEqual(auth.FAILURES["wait-parallel"][0], 4)

    def test_the_wait_is_checked_and_the_attempt_counted_under_one_lock(self):
        # Repair of finding R-2: checking the wait and counting the attempt as two separately locked steps would
        # let attempts sent at the same moment all pass the check before any of them is counted.
        events = []
        real_lock = auth.FAILURES_LOCK

        class RecordingLock:
            def __enter__(self):
                real_lock.acquire()
                events.append(("lock", auth.FAILURES.get("wait-one-lock", (0, 0.0))[0]))

            def __exit__(self, *exception):
                events.append(("unlock", auth.FAILURES.get("wait-one-lock", (0, 0.0))[0]))
                real_lock.release()

        def recording_hash(stored, password):
            events.append(("hash", auth.FAILURES.get("wait-one-lock", (0, 0.0))[0]))
            return False

        with patch("studies.auth.clock", return_value=5000.0), \
                patch("studies.auth.FAILURES_LOCK", RecordingLock()), \
                patch("studies.auth.check_password_hash", side_effect=recording_hash):
            self.assertEqual(self.attempt("wait-one-lock", WRONG).status_code, 200)
        # One lock before the hash: nothing counted when it is taken, the attempt counted when it is released.
        self.assertEqual(events, [("lock", 0), ("unlock", 1), ("hash", 1)])

    def test_the_sign_in_form_is_refused_without_its_csrf_token(self):
        # Repair of findings M-1 (tests) and MF1 (review): "CSRF on every POST" covers the sign-in form too.
        client = web.app.test_client()
        client.get("/studies/login")  # the session now holds a CSRF value
        with patch("studies.auth.check_password_hash", wraps=auth.check_password_hash) as hashed:
            # "é": a value that is not ASCII is refused too, never a 500 (security finding SF-C).
            for sent in ({}, {"_csrf": ""}, {"_csrf": "not-the-token"}, {"_csrf": "é"}):
                response = client.post("/studies/login", data={"username": "owner", "password": PASSWORD, **sent})
                self.assertEqual(response.status_code, 400, sent)
                self.assertEqual(client.get("/studies/").status_code, 302, sent)  # nobody is signed in
        self.assertEqual(hashed.call_count, 0)  # the password is not even checked
        self.assertEqual(auth.FAILURES, {})  # and no failure is recorded for the name


class FailureRecordResetTest(unittest.TestCase):
    """Critique M1: the in-memory record never leaks from one test case into the next."""

    def test_a_later_test_case_can_sign_in_with_the_same_name(self):
        first = StudyCase()
        first.setUp()
        try:
            # Failures for "owner" at a time far later than the real clock: without a reset they would still count.
            with patch("studies.auth.clock", return_value=auth.clock() + 100_000):
                for _ in range(6):
                    auth.record_failure("owner", auth.clock())
                self.assertGreater(auth.wait_seconds("owner", auth.clock()), 0)
        finally:
            first.doCleanups()
        self.assertIn("owner", auth.FAILURES)  # the record outlives the test case's own clean-up ...
        later = StudyCase()
        later.setUp()  # ... and the next test case's setUp resets it
        try:
            self.assertEqual(auth.FAILURES, {})
            later.login("owner")  # asserts the 302 of a successful sign-in
        finally:
            later.doCleanups()

    def test_the_test_base_removes_sign_in_settings_from_the_shell(self):
        names = {"PASSWORD_SIGN_IN": "off", "SSO_GOOGLE_CLIENT_ID": "test-client-id",
                 "SSO_GOOGLE_CLIENT_SECRET": "test-client-secret", "SSO_REDIRECT_BASE": "http://127.0.0.1:5000",
                 "SSO_INVITED_EMAILS": "someone@example.org"}
        with patch.dict(os.environ, names):
            case = StudyCase()
            case.setUp()
            try:
                self.assertFalse(set(names) & set(os.environ))
                case.login("owner")  # the password form is on, whatever the developer's shell says
            finally:
                case.doCleanups()
            self.assertEqual(os.environ["PASSWORD_SIGN_IN"], "off")  # restored after the test case


class PasswordSwitchTest(SignInCase):
    """Critique S2: a host can switch password sign-in off; it is on by default (local use and tests)."""

    def test_password_sign_in_off_hides_the_form_and_refuses_the_post(self):
        client = web.app.test_client()
        page = client.get("/studies/login").get_data(as_text=True)
        self.assertIn('name="password"', page)
        token = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        for value in ("off", "OFF", " false ", "0", "no"):
            with patch.dict(os.environ, {"PASSWORD_SIGN_IN": value}):
                page = client.get("/studies/login")
                self.assertEqual(page.status_code, 200)
                text = page.get_data(as_text=True)
                self.assertNotIn('name="password"', text, value)
                self.assertNotIn("<form", text, value)  # signed out, the page has no form at all
                self.assertNotIn("PASSWORD_SIGN_IN", text)
                self.assertIn("Sign-in with a password is switched off on this server.", text)
                with patch("studies.auth.check_password_hash", wraps=auth.check_password_hash) as hashed:
                    refused = client.post("/studies/login", data={"username": "owner", "password": PASSWORD,
                                                                  "_csrf": token})
                self.assertEqual(refused.status_code, 404, value)
                self.assertEqual(hashed.call_count, 0)
                self.assertEqual(client.get("/studies/").status_code, 302)  # not signed in
        for value in ("", "on", "true", "yes"):
            with patch.dict(os.environ, {"PASSWORD_SIGN_IN": value}):
                self.assertIn('name="password"', client.get("/studies/login").get_data(as_text=True), value)
        with patch.dict(os.environ, {"PASSWORD_SIGN_IN": "on"}):
            self.assertEqual(self.attempt("owner", PASSWORD, client).status_code, 302)

    def test_an_unknown_value_keeps_password_sign_in_on_and_writes_one_warning(self):
        # Repair of security finding SF7: a word that is neither on nor off is not silently taken as on.
        for value in ("disabled", "nein", "2"):
            with patch.dict(os.environ, {"PASSWORD_SIGN_IN": value}):
                with self.assertLogs("studies.config", level="WARNING") as logged:
                    self.assertTrue(config.password_sign_in(), value)
            self.assertEqual(len(logged.output), 1, value)
            self.assertNotIn("PASSWORD_SIGN_IN", logged.output[0])  # ruling (c): no setting name ...
            self.assertNotIn(value, logged.output[0].split(":", 2)[2])  # ... and not the value
        for value in ("", "on", " ON ", "true", "yes", "1", "off", "false", "no", "0"):
            with patch.dict(os.environ, {"PASSWORD_SIGN_IN": value}), \
                    self.assertNoLogs("studies.config", level="WARNING"):
                config.password_sign_in()


class SessionRenewalTest(SignInCase):
    def test_sign_in_renews_the_whole_session(self):
        client = web.app.test_client()
        page = client.get("/studies/login").get_data(as_text=True)
        before = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        with client.session_transaction() as session:
            session["left_over"] = "planted before sign-in"
        response = client.post("/studies/login", data={"username": "owner", "password": PASSWORD, "_csrf": before})
        self.assertEqual(response.status_code, 302)
        with client.session_transaction() as session:
            self.assertNotIn("left_over", session)  # the whole session was cleared, not only the CSRF value
            self.assertNotEqual(session.get("_csrf"), before)
        after = re.search(r'name="_csrf" value="([^"]+)"', client.get("/studies/").get_data(as_text=True)).group(1)
        self.assertNotEqual(after, before)
        # A form carrying the token from before sign-in is refused; the new one works.
        self.assertEqual(client.post("/studies/", data={"name": "Old token", "_csrf": before}).status_code, 400)
        self.assertEqual(client.post("/studies/", data={"name": "New token", "_csrf": after}).status_code, 302)

    def test_a_failed_attempt_keeps_the_session(self):
        client = web.app.test_client()
        page = client.get("/studies/login").get_data(as_text=True)
        before = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        self.assertEqual(self.attempt("owner", WRONG, client).status_code, 200)
        with client.session_transaction() as session:
            self.assertEqual(session.get("_csrf"), before)

    def test_next_outside_the_studies_pages_goes_to_my_studies(self):
        outside = ["https://evil.example", "//evil.example", "/\\evil.example", "/studies.evil", "/studies\\evil",
                   "/studies/\\evil.example", "/studies/\r\nSet-Cookie: x=1", "/studies/\tx", "/studies/ x", "/", "",
                   "javascript:alert(1)", "/studiesx", "studies/",
                   "/studies/\x00x", "/studies/\u200bx"]  # security finding SF-I: NUL, zero-width space
        with web.app.test_request_context("/studies/login"):
            for target in outside:
                self.assertEqual(study_views.safe_next(target), "/studies/", repr(target))
            # Inside the studies pages the address is kept (an encoded character stays encoded and harmless).
            for target in ["/studies", "/studies/", f"/studies/{self.study_id}", f"/studies/{self.study_id}/history",
                           "/studies/%0d%0aSet-Cookie:x"]:
                self.assertEqual(study_views.safe_next(target), target)
        for target, landing in [("https://evil.example", "/studies/"), ("//evil.example", "/studies/"),
                                ("/\\evil.example", "/studies/"), ("/studies.evil", "/studies/"),
                                (f"/studies/{self.study_id}", f"/studies/{self.study_id}")]:
            client = web.app.test_client()
            response = self.attempt("owner", PASSWORD, client, next_address=target)
            self.assertEqual(response.status_code, 302, target)
            self.assertEqual(response.headers["Location"], landing, target)


class SessionCounterTest(SignInCase):
    """Design B5 and critique S4: a per-account counter ends copied cookies at sign-out, deactivation and a new
    password. The cookie names the account as "<id>:<counter>"; anything else means signed out, never an error."""

    def copy_of(self, client):
        """A second browser holding a copy of `client`'s cookie (as a stolen or copied cookie would be)."""

        other = web.app.test_client()
        other.set_cookie("session", client.get_cookie("session").value)
        return other

    def counter(self, name):
        with self.db.session() as session:
            return auth.find_user(session, name).session_version

    def command(self, *arguments):
        """Run manage_studies.py on this test's database; returns (exit status, printed text)."""

        with patch("sys.stdout", new_callable=io.StringIO) as printed:
            code = manage_studies.main(["--database-url", self.url, "--artifact-dir", str(self.folder / "artifacts"),
                                        *arguments])
        return code, printed.getvalue()

    def test_the_cookie_names_the_account_and_its_counter(self):
        client, _ = self.login("owner")
        with client.session_transaction() as session:
            self.assertEqual(session["_user_id"], f"{self.owner_id}:0")

    def test_a_copied_cookie_stops_working_after_sign_out(self):
        client, token = self.login("viewer")
        copy = self.copy_of(client)
        self.assertEqual(copy.get("/studies/").status_code, 200)  # the copy works while the account is signed in
        self.assertEqual(client.post("/studies/logout", data={"_csrf": token}).status_code, 302)
        self.assertEqual(self.counter("viewer"), 1)
        for browser in (client, copy):
            response = browser.get("/studies/")
            self.assertEqual(response.status_code, 302)
            self.assertIn("/studies/login", response.headers["Location"])
        again, _ = self.login("viewer")  # signing in again works with the new counter
        self.assertEqual(again.get("/studies/").status_code, 200)
        self.assertEqual(copy.get("/studies/").status_code, 302)

    def test_set_password_and_deactivation_end_copied_cookies(self):
        client, _ = self.login("viewer")
        copy = self.copy_of(client)
        with patch("manage_studies.getpass.getpass", return_value="a-new-long-passphrase"):
            self.assertEqual(self.command("set-password", "viewer"),
                             (0, "The password of viewer was changed; every open sign-in of viewer has ended.\n"))
        self.assertEqual(self.counter("viewer"), 1)
        self.assertEqual(client.get("/studies/").status_code, 302)
        self.assertEqual(copy.get("/studies/").status_code, 302)
        client = web.app.test_client()
        self.assertEqual(self.attempt("viewer", "a-new-long-passphrase", client).status_code, 302)
        copy = self.copy_of(client)
        self.assertEqual(copy.get("/studies/").status_code, 200)
        code, printed = self.command("deactivate-user", "viewer")
        self.assertEqual(code, 0)
        self.assertEqual(printed, "viewer is deactivated: the account can no longer sign in, and an open session ends "
                                  "at its next request.\n")  # the sentence does not change
        self.assertEqual(self.counter("viewer"), 2)
        self.assertEqual(copy.get("/studies/").status_code, 302)
        self.assertEqual(self.command("deactivate-user", "viewer"),
                         (0, "viewer is already deactivated; nothing changed.\n"))
        self.assertEqual(self.counter("viewer"), 2)  # nothing changed, so the counter did not move
        self.assertEqual(self.command("reactivate-user", "viewer"), (0, "viewer is active again and can sign in.\n"))
        self.assertEqual(self.counter("viewer"), 3)
        self.assertEqual(copy.get("/studies/").status_code, 302)  # reactivation does not revive an old cookie
        self.assertEqual(self.command("reactivate-user", "viewer"), (0, "viewer is already active; nothing changed.\n"))
        self.assertEqual(self.counter("viewer"), 3)
        self.assertEqual(self.counter("owner"), 0)  # other accounts are untouched

    def test_a_cookie_from_before_the_upgrade_is_signed_out(self):
        client = web.app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(self.owner_id)  # the form written before the counter existed
            session["_fresh"] = True
        response = client.get("/studies/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/studies/login", response.headers["Location"])
        self.assertEqual(self.attempt("owner", PASSWORD, client).status_code, 302)  # one new sign-in is enough
        self.assertEqual(client.get("/studies/").status_code, 200)

    def test_a_malformed_account_value_means_signed_out_never_an_error(self):
        malformed = ["abc:1", "3:", "3:x", ":", ":0", "", "1:0:0", f"{self.owner_id}: 0", f" {self.owner_id}:0",
                     f"{self.owner_id}:-1", f"{self.owner_id}:1", f"-{self.owner_id}:0", "0:0",
                     "99999999999999999999999:0", f"{self.owner_id}:99999999999999999999999",
                     "٣:0", f"{self.owner_id}:٠", "1e3:0", "None", f"{config.LARGEST_ID + 1}:0"]
        for value in malformed:
            client = web.app.test_client()
            with client.session_transaction() as session:
                session["_user_id"] = value
                session["_fresh"] = True
            response = client.get("/studies/")
            self.assertEqual(response.status_code, 302, repr(value))
            self.assertIn("/studies/login", response.headers["Location"], repr(value))
        client = web.app.test_client()
        with client.session_transaction() as session:  # the well-formed value with the current counter is accepted
            session["_user_id"] = f"{self.owner_id}:0"
        self.assertEqual(client.get("/studies/").status_code, 200)

    def test_an_account_number_larger_than_the_database_holds_is_not_looked_up(self):
        # Repair of findings S-5 (tests) and SF3 (review): on PostgreSQL such a number would reach an INTEGER
        # comparison, so the loader refuses it before asking the database.
        with patch.object(study_views, "database", side_effect=AssertionError("the database was asked")):
            for value in (f"{config.LARGEST_ID + 1}:0", "9999999999:0"):
                self.assertIsNone(web.load_user(value), value)
        real, asked = study_views.database, []

        def counting_database():
            asked.append(True)
            return real()

        with patch.object(study_views, "database", side_effect=counting_database):
            self.assertIsNone(web.load_user(f"{config.LARGEST_ID}:0"))  # the largest number is still looked up
        self.assertEqual(asked, [True])

    def test_signing_in_elsewhere_keeps_other_sessions(self):
        first, _ = self.login("owner")
        second, _ = self.login("owner")
        self.assertEqual(first.get("/studies/").status_code, 200)
        self.assertEqual(second.get("/studies/").status_code, 200)
        self.assertEqual(self.counter("owner"), 0)  # signing in never raises the counter


if __name__ == "__main__":
    unittest.main()
