"""Google sign-in for invited people: identities, invitations, decisions and token checks (design B, B6 to B8a).

Step B6 adds two tables (external_identities, invitations; migration 0004) and the administrator's commands
invite, uninvite and list-invites of manage_studies.py, plus the SSO_INVITED_EMAILS setting. An invitation only
opens the first Google sign-in; afterwards the account is managed like any other. Step B7 adds the one function
that decides every Google sign-in (DecisionTest) and the writes that follow it (ApplyDecisionTest). Step B8a
(critique S5) adds the pure checks of the discovery document and the ID token (DiscoveryAndPkceTest,
ClaimCheckTest). Step B8b adds the settings (ProviderSettingsTest) and the two sign-in routes (RouteTest), where
a FakeProvider object replaces the module's HTTP session: it serves the discovery document and the token answer
and makes ID tokens locally. Every address here is a plainly fake one at example.org, the client ID is
"test-client-id", the secret "test-client-secret", ID tokens are made here with a fake signature, and no test uses
the network.

Ruling (l), critique S6: the member form of the History page answers an unknown user name and an unknown role with
one neutral sentence.
"""

import base64
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from alembic import command
from sqlalchemy import func, select
from werkzeug.security import check_password_hash

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_studies import PASSWORD, StudyCase  # noqa: E402

import app as web  # noqa: E402
import manage_studies  # noqa: E402
import study_views  # noqa: E402
from studies import config, sso  # noqa: E402
from studies.backup import backup  # noqa: E402
from studies.db import alembic_config, migrate  # noqa: E402
from studies.models import ExternalIdentity, Invitation, Membership, User  # noqa: E402
from studies.sso import hash_password as sso_hash_password  # noqa: E402
from studies.sso import normalize_email  # noqa: E402

BEFORE_B5 = "0002_input_corrections"  # the newest schema before the session counter and the identity tables


class NormalizeEmailTest(unittest.TestCase):
    def test_addresses_are_trimmed_and_lower_cased_and_nothing_else(self):
        self.assertEqual(normalize_email("  New.Person@Example.ORG \n"), "new.person@example.org")
        self.assertEqual(normalize_email("first.last+tag@example.org"), "first.last+tag@example.org")  # dots kept
        self.assertEqual(normalize_email("a@b"), "a@b")
        longest = "x" * 308 + "@example.org"  # 320 characters
        self.assertEqual(normalize_email(longest), longest)

    def test_anything_that_is_not_one_address_is_refused(self):
        for text in ["", "   ", "not-an-address", "@example.org", "name@", "a@b@example.org", "na me@example.org",
                     "name@exa\tmple.org", "name@example.org\x00", "na\x7fme@example.org", "name\u200b@example.org",
                     "x" * 309 + "@example.org", "one@example.org, two@example.org", None]:
            self.assertIsNone(normalize_email(text), repr(text))


class InvitedEmailsSettingTest(unittest.TestCase):
    """SSO_INVITED_EMAILS is read on every call; invalid entries are ignored and only their number is logged."""

    def test_the_setting_is_read_on_every_call_and_invalid_entries_are_only_counted(self):
        with patch.dict(os.environ, {"SSO_INVITED_EMAILS": ""}):
            with self.assertNoLogs("studies.config", level="WARNING"):
                self.assertEqual(config.sso_settings()["invited_emails"], frozenset())
        listed = " A.Person@Example.org, b@example.org\nnot-an-address  c@example.org,,b@example.org\n@nobody "
        with patch.dict(os.environ, {"SSO_INVITED_EMAILS": listed}):
            with self.assertLogs("studies.config", level="WARNING") as logged:
                invited = config.sso_settings()["invited_emails"]
        self.assertEqual(invited, frozenset({"a.person@example.org", "b@example.org", "c@example.org"}))
        self.assertEqual(len(logged.output), 1)
        self.assertIn("2 invited address(es)", logged.output[0])
        for secret in ("not-an-address", "nobody", "example.org", "SSO_"):
            self.assertNotIn(secret, logged.output[0])  # the log never shows an address or a setting name
        with patch.dict(os.environ, {"SSO_INVITED_EMAILS": "d@example.org"}):
            self.assertEqual(config.sso_settings()["invited_emails"], frozenset({"d@example.org"}))  # read again
        with patch.dict(os.environ):
            os.environ.pop("SSO_INVITED_EMAILS", None)
            self.assertEqual(config.sso_settings()["invited_emails"], frozenset())


class InvitationCommandTest(StudyCase):
    """manage_studies.py invite, uninvite and list-invites, one test per sentence of the design."""

    def main(self, *arguments):
        """Run the command on this test's database; returns (exit status, printed text)."""

        with patch("sys.stdout", new_callable=io.StringIO) as printed:
            code = manage_studies.main(["--database-url", self.url, "--artifact-dir", str(self.folder / "artifacts"),
                                        *arguments])
        return code, printed.getvalue()

    def refused(self, *arguments):
        """The sentence a command exits with (exit status 1: sys.exit with a text)."""

        with self.assertRaises(SystemExit) as raised:
            self.main(*arguments)
        self.assertIsInstance(raised.exception.code, str, arguments)
        return raised.exception.code

    def invitations(self):
        with self.db.session() as session:
            return [(row.email, row.user_id, row.used_at, row.used_by_id)
                    for row in session.scalars(select(Invitation).order_by(Invitation.email))]

    def user_id(self, name):
        with self.db.session() as session:
            return session.scalars(select(User.id).where(User.username == name)).one()

    def mark_used(self, email, name, day):
        """Imitate the sign-in step that uses an invitation (it comes in a later step)."""

        user_id = self.user_id(name)
        with self.db.session() as session:
            row = session.scalars(select(Invitation).where(Invitation.email == email)).one()
            row.used_at, row.used_by_id = day, user_id

    def test_invite_a_new_address(self):
        self.assertEqual(self.main("invite", "new.person@example.org"),
                         (0, "Invited new.person@example.org: the first Google sign-in with this verified address "
                             "creates an account.\n"))
        self.assertEqual(self.invitations(), [("new.person@example.org", None, None, None)])
        with self.db.session() as session:  # an invitation makes no account and no identity by itself
            self.assertEqual(session.scalar(select(func.count()).select_from(User)), 3)
            self.assertEqual(session.scalar(select(func.count()).select_from(ExternalIdentity)), 0)

    def test_invite_normalizes_case_and_refuses_non_addresses(self):
        self.assertEqual(self.main("invite", "  New.Person@Example.ORG ")[1],
                         "Invited new.person@example.org: the first Google sign-in with this verified address "
                         "creates an account.\n")
        self.assertEqual(self.refused("invite", "NEW.person@example.org"),
                         "new.person@example.org is already invited; nothing changed.")
        for text in ["not-an-address", "a@b@example.org", "name@", "na me@example.org"]:
            self.assertEqual(self.refused("invite", text), f"Not an e-mail address: {text}.")
        self.assertEqual(self.refused("uninvite", "not-an-address"), "Not an e-mail address: not-an-address.")
        self.assertEqual(self.invitations(), [("new.person@example.org", None, None, None)])

    def test_invite_with_user_links_the_existing_account(self):
        self.assertEqual(self.main("invite", "Viewer@Example.org", "--user", "viewer"),
                         (0, "Invited viewer@example.org: the first sign-in with this verified address is linked to "
                             "the existing account viewer.\n"))
        self.assertEqual(self.invitations(), [("viewer@example.org", self.user_id("viewer"), None, None)])

    def test_an_invitation_link_needs_an_active_account(self):
        self.assertEqual(self.refused("invite", "someone@example.org", "--user", "nobody"), "No user named nobody.")
        with self.db.session() as session:
            auth_user = session.scalars(select(User).where(User.username == "viewer")).one()
            auth_user.active = False
        self.assertEqual(self.refused("invite", "someone@example.org", "--user", "viewer"),
                         "viewer is deactivated; reactivate the account first.")
        self.assertEqual(self.invitations(), [])

    def test_an_address_already_used_to_sign_in_is_not_invited_again(self):
        self.main("invite", "used@example.org")
        self.mark_used("used@example.org", "viewer", datetime(2026, 12, 7, tzinfo=timezone.utc))
        self.assertEqual(self.refused("invite", "USED@example.org"),
                         "used@example.org was already used to sign in (account viewer); nothing changed.")

    def test_uninvite_withdraws_an_unused_invitation(self):
        self.main("invite", "later@example.org")
        self.assertEqual(self.main("uninvite", "Later@example.org"),
                         (0, "The invitation of later@example.org was withdrawn.\n"))
        self.assertEqual(self.invitations(), [])

    def test_uninvite_of_a_used_invitation_points_to_deactivate_user(self):
        self.main("invite", "used@example.org")
        self.mark_used("used@example.org", "viewer", datetime(2026, 12, 7, tzinfo=timezone.utc))
        self.assertEqual(self.refused("uninvite", "used@example.org"),
                         "The invitation of used@example.org was already used (account viewer). To stop that account "
                         "signing in, run deactivate-user viewer.")
        self.assertEqual(len(self.invitations()), 1)  # a used invitation stays: it records how the account was made

    def test_uninvite_without_an_invitation(self):
        self.assertEqual(self.refused("uninvite", "nobody@example.org"),
                         "nobody@example.org has no invitation made by this command.")

    def test_uninvite_names_the_server_setting_when_the_address_is_listed_there(self):
        also = " It is also listed in SSO_INVITED_EMAILS on this server; remove it there."
        with patch.dict(os.environ, {"SSO_INVITED_EMAILS": "listed@example.org, used@example.org"}):
            self.assertEqual(self.refused("uninvite", "Listed@example.org"),
                             "listed@example.org has no invitation made by this command." + also)
            self.main("invite", "listed@example.org")
            self.assertEqual(self.main("uninvite", "listed@example.org"),
                             (0, "The invitation of listed@example.org was withdrawn." + also + "\n"))
            self.main("invite", "used@example.org")
            self.mark_used("used@example.org", "viewer", datetime(2026, 12, 7, tzinfo=timezone.utc))
            self.assertEqual(self.refused("uninvite", "used@example.org"),
                             "The invitation of used@example.org was already used (account viewer). To stop that "
                             "account signing in, run deactivate-user viewer." + also)

    def test_list_invites(self):
        self.assertEqual(self.main("list-invites"), (0, "No invitations.\n"))
        self.main("invite", "b-new@example.org")
        self.main("invite", "a-linked@example.org", "--user", "viewer")
        self.main("invite", "c-used@example.org")
        with self.db.session() as session:
            for row in session.scalars(select(Invitation)):
                row.created_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.mark_used("c-used@example.org", "outsider", datetime(2026, 12, 6, tzinfo=timezone.utc))
        self.assertEqual(self.main("list-invites"), (0, (
            "a-linked@example.org  invited 2026-12-01  not used yet  (linked to the existing account viewer)\n"
            "b-new@example.org  invited 2026-12-01  not used yet\n"
            "c-used@example.org  invited 2026-12-01  used 2026-12-06 by account outsider\n")))
        with patch.dict(os.environ, {"SSO_INVITED_EMAILS": "Z@example.org y@example.org"}):
            self.assertEqual(self.main("list-invites")[1].splitlines()[3:],
                             ["Also invited by SSO_INVITED_EMAILS: 2 address(es).", "  y@example.org",
                              "  z@example.org"])
        with self.db.session() as session:
            for row in session.scalars(select(Invitation)):
                session.delete(row)
        with patch.dict(os.environ, {"SSO_INVITED_EMAILS": "y@example.org"}):
            self.assertEqual(self.main("list-invites"),
                             (0, "Also invited by SSO_INVITED_EMAILS: 1 address(es).\n  y@example.org\n"))


class MemberFormTest(StudyCase):
    """Ruling (l), critique S6: an unknown user name and an unknown role get the same neutral sentence."""

    def test_unknown_user_name_and_unknown_role_get_one_neutral_sentence(self):
        client, token = self.login("owner")
        answers = []
        for name, role in [("nobody@example.org", "viewer"), ("outsider", "administrator")]:
            response = client.post(f"/studies/{self.study_id}/members", data={"username": name, "role": role,
                                                                             "_csrf": token}, follow_redirects=True)
            self.assertEqual(response.status_code, 200)
            page = response.get_data(as_text=True)
            self.assertIn("Unknown user name or role. Accounts are created by the server administrator.", page)
            self.assertNotIn("nobody@example.org", page)  # the submitted name is not repeated
            self.assertNotIn("outsider is now", page)
            # The form token and the script nonce (frontend increment 1c) are new for every response.
            answers.append(re.sub(r'name="_csrf" value="[^"]+"|<script nonce="[^"]+"', "", page))
        self.assertEqual(answers[0], answers[1])  # the same page, word for word
        with self.db.session() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Membership)), 2)  # nothing added


class IdentityMigrationTest(unittest.TestCase):
    """Ruling (n), critique S4: migrations 0003 and 0004 keep every user, study and membership row."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.path = self.folder / "studies.db"
        self.url = f"sqlite:///{self.path.as_posix()}"

    def counts(self):
        connection = sqlite3.connect(self.path)
        try:
            tables = {name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            counts = {name: connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                      for name in ("users", "studies", "memberships", "external_identities", "invitations")
                      if name in tables}
            columns = [row[1] for row in connection.execute("PRAGMA table_info(users)")]
            return counts, columns
        finally:
            connection.close()

    def test_an_existing_database_upgrades_with_its_users_and_studies_untouched(self):
        config_ = alembic_config(self.url)
        command.upgrade(config_, BEFORE_B5)
        connection = sqlite3.connect(self.path)
        with connection:
            for number, name in enumerate(["alice", "bob", "carol"], start=1):
                connection.execute("INSERT INTO users (id, username, password_hash, active, created_at) VALUES "
                                   "(?, ?, 'scrypt:not-a-real-hash', ?, '2026-12-01 00:00:00')",
                                   (number, name, number != 3))
            for number in (1, 2):
                connection.execute("INSERT INTO studies (id, name, description, created_at, created_by_id, synthetic, "
                                   "lock_version) VALUES (?, ?, '', '2026-12-01 00:00:00', 1, 0, 0)",
                                   (number, f"Study {number}"))
            for study, user, role in [(1, 1, "owner"), (1, 2, "viewer"), (2, 2, "owner"), (2, 3, "uploader")]:
                connection.execute("INSERT INTO memberships (study_id, user_id, role) VALUES (?, ?, ?)",
                                   (study, user, role))
        connection.close()
        before, old_columns = self.counts()
        self.assertEqual(before, {"users": 3, "studies": 2, "memberships": 4})
        migrate(self.url)  # to the newest schema, as opening the database or `manage_studies.py migrate` does
        after, new_columns = self.counts()
        self.assertEqual(after, {**before, "external_identities": 0, "invitations": 0})
        self.assertEqual(new_columns, old_columns + ["session_version"])
        connection = sqlite3.connect(self.path)
        self.assertEqual(connection.execute("SELECT username, session_version FROM users ORDER BY id").fetchall(),
                         [("alice", 0), ("bob", 0), ("carol", 0)])  # every old account reads 0
        connection.close()
        command.check(config_)  # the models and the migrations describe the same schema
        command.downgrade(config_, BEFORE_B5)  # each new migration has a working downgrade
        again, columns = self.counts()
        self.assertEqual((again, columns), (before, old_columns))
        command.upgrade(config_, "head")
        self.assertEqual(self.counts()[0], after)

    def test_backups_count_the_new_tables_and_the_model_keeps_the_server_default(self):
        # Repair of finding S-6 (tests): two kinds of drift that `command.check` does not see.
        self.assertEqual(User.__table__.c.session_version.server_default.arg, "0")
        migrate(self.url)
        manifest = backup(self.url, self.folder / "artifacts", self.folder / "backup.zip")
        self.assertEqual({name: manifest["rows"].get(name) for name in ("external_identities", "invitations")},
                         {"external_identities": 0, "invitations": 0})


# ---------------------------------------------------------------------------------------------
# Step B7: one pure function decides every Google sign-in; apply_decision does the writes
# ---------------------------------------------------------------------------------------------

# The exact sentences of the design's table; rules 3 and 9 share one sentence (ruling (g)).
NOT_ALLOWED = ("This Google account cannot be used to sign in here. Only invited people whose e-mail address Google "
               "has confirmed can sign in. Ask the server administrator.")
SWITCHED_OFF = "This account is switched off. Ask the server administrator."
NAME_TAKEN = ("An account with this e-mail address as its user name already exists. Ask the server administrator "
              "to link it to your Google sign-in.")
TOO_LONG = ("This e-mail address is longer than this server allows for an account name. Ask the server "
            "administrator.")
ADDRESS = "new.person@example.org"


def account(user_id=7, username="someone@example.org", active=True):
    """A stand-in for the account linked to an identity (decide reads only id, username and active)."""

    return SimpleNamespace(id=user_id, username=username, active=active)


class DecisionTest(unittest.TestCase):
    """decide(...): no database, no Flask; first match wins, in the order of the design's table."""

    def decide(self, identity_user=None, email=ADDRESS, email_verified=True, invitation=None,
               invited_by_setting=False, name_taken=False):
        return sso.decide(identity_user, email, email_verified, invitation, invited_by_setting, name_taken)

    def test_rule_1_a_known_identity_of_an_active_account_signs_in(self):
        # A known identity is not checked again against the invitation or the e-mail (Google: key on `sub`).
        decision = self.decide(identity_user=account(), email=None, email_verified=False)
        self.assertEqual(decision, sso.Decision("sign_in", 7, "someone@example.org", None))

    def test_rule_2_a_known_identity_of_a_deactivated_account_is_refused(self):
        decision = self.decide(identity_user=account(active=False), invited_by_setting=True)
        self.assertEqual(decision, sso.Decision("refuse", None, None, SWITCHED_OFF))

    def test_rule_3_a_new_identity_without_a_confirmed_address_is_refused(self):
        invited = sso.Invited(linked_user_id=None, linked_active=False)
        for email, verified in [(ADDRESS, False), (None, True), ("not-an-address", True), ("", True)]:
            decision = self.decide(email=email, email_verified=verified, invitation=invited, invited_by_setting=True)
            self.assertEqual(decision, sso.Decision("refuse", None, None, NOT_ALLOWED), (email, verified))

    def test_email_verified_false_or_missing_is_refused(self):
        # Critique S4: only the boolean True or the exact string "true" count; a truthiness check would let "false",
        # "False", 1 and "yes" through.
        for verified in [False, None, "false", "False", 1, "yes", "TRUE", "True", " true", [True], {}]:
            decision = self.decide(email_verified=verified, invited_by_setting=True)
            self.assertEqual(decision.action, "refuse", repr(verified))
            self.assertEqual(decision.message, NOT_ALLOWED, repr(verified))
        for verified in [True, "true"]:
            self.assertEqual(self.decide(email_verified=verified, invited_by_setting=True).action, "create")
        self.assertFalse(sso.email_is_verified(1))  # 1 == True in Python, but 1 is not True

    def test_rule_4_an_invitation_linked_to_an_active_account_links_it(self):
        invited = sso.Invited(linked_user_id=5, linked_active=True)
        self.assertEqual(self.decide(invitation=invited), sso.Decision("link", 5, None, None))
        # The administrator's explicit link wins over a user name equal to the address.
        self.assertEqual(self.decide(invitation=invited, name_taken=True).action, "link")

    def test_rule_5_an_invitation_linked_to_a_deactivated_account_is_refused(self):
        invited = sso.Invited(linked_user_id=5, linked_active=False)
        self.assertEqual(self.decide(invitation=invited), sso.Decision("refuse", None, None, SWITCHED_OFF))

    def test_rule_6_an_invited_address_that_is_already_a_user_name_is_refused(self):
        for invited, by_setting in [(sso.Invited(None, False), False), (None, True)]:
            decision = self.decide(invitation=invited, invited_by_setting=by_setting, name_taken=True)
            self.assertEqual(decision, sso.Decision("refuse", None, None, NAME_TAKEN))

    def test_rule_7_an_invited_address_longer_than_a_user_name_is_refused(self):
        longest = "x" * (80 - len("@example.org")) + "@example.org"  # 80 characters: the user name limit
        self.assertEqual(self.decide(email=longest, invited_by_setting=True).action, "create")
        decision = self.decide(email="x" + longest, invited_by_setting=True)
        self.assertEqual(decision, sso.Decision("refuse", None, None, TOO_LONG))

    def test_rule_8_an_invited_address_creates_an_account_named_by_the_address(self):
        for invited, by_setting in [(sso.Invited(None, False), False), (None, True)]:
            decision = self.decide(email="  New.Person@Example.ORG ", invitation=invited,
                                   invited_by_setting=by_setting)
            self.assertEqual(decision, sso.Decision("create", None, ADDRESS, None))

    def test_rule_9_anyone_else_is_refused_with_rule_3s_sentence(self):
        self.assertEqual(self.decide(), sso.Decision("refuse", None, None, NOT_ALLOWED))
        self.assertEqual(self.decide(name_taken=True), sso.Decision("refuse", None, None, NOT_ALLOWED))
        unverified = self.decide(email_verified=False)
        self.assertEqual(unverified.message, self.decide().message)  # ruling (g): word for word the same

    def test_the_same_email_from_another_issuer_is_not_merged(self):
        # The account made by the first issuer has the address as its user name; a new (issuer, subject) with the
        # same verified address is refused (rule 6, or rule 9 when the address is no longer invited), never linked.
        self.assertEqual(self.decide(invited_by_setting=True, name_taken=True).message, NAME_TAKEN)
        self.assertEqual(self.decide(name_taken=True).message, NOT_ALLOWED)

    def test_a_password_account_with_that_name_is_never_merged(self):
        for invited, by_setting in [(sso.Invited(None, False), False), (None, True), (None, False)]:
            decision = self.decide(invitation=invited, invited_by_setting=by_setting, name_taken=True)
            self.assertEqual(decision.action, "refuse")
            self.assertIsNone(decision.user_id)

    def test_no_refusal_names_an_account_or_an_address(self):
        cases = [dict(identity_user=account(active=False)), dict(email_verified=False), dict(),
                 dict(invitation=sso.Invited(5, False)), dict(invited_by_setting=True, name_taken=True),
                 dict(email="x" * 81 + "@example.org", invited_by_setting=True)]
        for case in cases:
            decision = self.decide(**case)
            self.assertEqual(decision.action, "refuse", case)
            for word in ("someone", "new.person", "example.org", "@"):
                self.assertNotIn(word, decision.message, case)


ISSUER = "https://accounts.google.com"  # Google's issuer, written here independently of studies/sso.py


class ApplyDecisionTest(StudyCase):
    """sign_in_with_google(...) = look_up + decide + apply_decision in one transaction (critique S9 for races)."""

    def sign_in(self, subject="google-subject-1", email=ADDRESS, verified=True, invited=frozenset()):
        return sso.sign_in_with_google(self.db, ISSUER, subject, email, verified, invited)

    def invite(self, email=ADDRESS, user_id=None):
        with self.db.session() as session:
            session.add(Invitation(email=email, user_id=user_id))

    def rows(self, model):
        with self.db.session() as session:
            return session.scalars(select(model).order_by(model.id)).all()

    def user_named(self, name):
        with self.db.session() as session:
            return session.scalars(select(User).where(User.username == name)).one()

    def test_create_makes_one_user_and_one_identity_and_marks_the_invitation_used(self):
        self.invite()
        decision = self.sign_in(email="New.Person@Example.org")
        self.assertEqual(decision.action, "create")
        user = self.user_named(ADDRESS)
        self.assertEqual(decision.user_id, user.id)
        self.assertEqual(len(self.rows(User)), 4)
        self.assertTrue(user.active)
        self.assertEqual(user.session_version, 0)
        self.assertTrue(user.password_hash.startswith("scrypt:"))  # a real hash of a secret nobody sees
        [identity] = self.rows(ExternalIdentity)
        self.assertEqual((identity.user_id, identity.issuer, identity.subject, identity.email),
                         (user.id, ISSUER, "google-subject-1", ADDRESS))
        self.assertIsNotNone(identity.last_sign_in_at)
        [invitation] = self.rows(Invitation)
        self.assertEqual(invitation.used_by_id, user.id)
        self.assertIsNotNone(invitation.used_at)

    def test_two_new_accounts_never_share_a_password_hash(self):
        # Repair of security finding MF-A: the hashed secret itself is checked, because two salted hashes always
        # differ even when the secret behind them is the same fixed password.
        secrets = []

        def recording_hash(password):
            secrets.append(password)
            return sso_hash_password(password)

        with patch.object(sso, "hash_password", side_effect=recording_hash):
            self.sign_in(subject="a", email="a@example.org", invited=frozenset({"a@example.org", "b@example.org"}))
            self.sign_in(subject="b", email="b@example.org", invited=frozenset({"a@example.org", "b@example.org"}))
        hashes = [user.password_hash for user in self.rows(User)]
        self.assertEqual(len(set(hashes[3:])), 2)
        self.assertEqual(len(secrets), 2)
        self.assertNotEqual(secrets[0], secrets[1])
        for secret, stored in zip(secrets, hashes[3:]):
            self.assertGreaterEqual(len(secret), 43)  # token_urlsafe(32): 32 random bytes
            self.assertTrue(check_password_hash(stored, secret))
            for easy in (PASSWORD, "0123456789", "password123", "", "x" * 43):
                self.assertFalse(check_password_hash(stored, easy), easy)

    def test_a_used_invitation_does_not_open_a_second_sign_in(self):
        # Repair of security finding SF-E: once used, an invitation (not linked to an account) is no longer read,
        # so a second Google account with the same confirmed address is refused as uninvited.
        self.invite()
        self.assertEqual(self.sign_in(subject="a").action, "create")
        before = (len(self.rows(User)), len(self.rows(ExternalIdentity)), len(self.rows(Invitation)))
        decision = self.sign_in(subject="b")
        self.assertEqual(decision, sso.Decision("refuse", None, None, NOT_ALLOWED))
        self.assertEqual((len(self.rows(User)), len(self.rows(ExternalIdentity)), len(self.rows(Invitation))),
                         before)
        [identity] = self.rows(ExternalIdentity)
        self.assertEqual(identity.subject, "a")

    def test_an_address_invited_by_the_setting_creates_an_account(self):
        decision = self.sign_in(invited=frozenset({ADDRESS}))
        self.assertEqual((decision.action, decision.user_id), ("create", self.user_named(ADDRESS).id))
        self.assertEqual(len(self.rows(ExternalIdentity)), 1)
        self.assertEqual(self.rows(Invitation), [])

    def test_a_second_sign_in_with_the_same_subject_makes_nothing_new(self):
        self.invite()
        first = self.sign_in()
        with self.db.session() as session:  # the invitation is withdrawn afterwards: the account keeps working
            session.delete(session.scalars(select(Invitation)).one())
        second = self.sign_in(email="Changed@Example.org", verified=False)
        self.assertEqual(second, sso.Decision("sign_in", first.user_id, ADDRESS, None))
        self.assertEqual(len(self.rows(User)), 4)
        [identity] = self.rows(ExternalIdentity)
        self.assertEqual(identity.email, "changed@example.org")  # the address as last seen, for the administrator

    def test_the_new_account_cannot_sign_in_by_password(self):
        self.sign_in(invited=frozenset({ADDRESS}))
        client = web.app.test_client()
        page = client.get("/studies/login").get_data(as_text=True)
        token = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        for password in (PASSWORD, "", "x" * 43):
            response = client.post("/studies/login", data={"username": ADDRESS, "password": password, "_csrf": token})
            self.assertEqual(response.status_code, 200, password)
            self.assertIn("Unknown user name or wrong password.", response.get_data(as_text=True))

    def test_link_adds_an_identity_to_the_existing_account_and_marks_the_invitation_used(self):
        viewer = self.user_named("viewer")
        self.invite(email="viewer@example.org", user_id=viewer.id)
        decision = self.sign_in(email="viewer@example.org")
        self.assertEqual((decision.action, decision.user_id), ("link", viewer.id))
        self.assertEqual(len(self.rows(User)), 3)
        [identity] = self.rows(ExternalIdentity)
        self.assertEqual(identity.user_id, viewer.id)
        [invitation] = self.rows(Invitation)
        self.assertEqual(invitation.used_by_id, viewer.id)
        self.assertEqual(self.sign_in(email="viewer@example.org").action, "sign_in")  # afterwards: rule 1

    def test_refusals_write_nothing(self):
        owner = self.user_named("owner")
        self.invite(email="owner@example.org", user_id=owner.id)
        with self.db.session() as session:
            session.get(User, owner.id).active = False
        cases = [dict(email="uninvited@example.org"), dict(verified="false", invited=frozenset({ADDRESS})),
                 dict(email="owner@example.org")]
        for case in cases:
            decision = self.sign_in(**case)
            self.assertEqual(decision.action, "refuse", case)
            self.assertIsNone(decision.user_id, case)
        self.assertEqual(len(self.rows(User)), 3)
        self.assertEqual(self.rows(ExternalIdentity), [])
        self.assertIsNone(self.rows(Invitation)[0].used_at)

    def test_a_known_identity_of_a_deactivated_account_is_refused(self):
        first = self.sign_in(invited=frozenset({ADDRESS}))
        with self.db.session() as session:
            session.get(User, first.user_id).active = False
        self.assertEqual(self.sign_in(invited=frozenset({ADDRESS})), sso.Decision("refuse", None, None, SWITCHED_OFF))

    def test_a_user_name_differing_only_in_case_counts_as_taken(self):
        with self.db.session() as session:
            session.add(User(username="New.Person@Example.org", password_hash="scrypt:not-a-real-hash"))
        self.invite()
        self.assertEqual(self.sign_in().message, NAME_TAKEN)
        self.assertEqual(self.rows(ExternalIdentity), [])

    def stale_look_up(self, **stale):
        """look_up answers once with facts from before another sign-in's write, then reads the database again."""

        real = sso.look_up
        calls = []

        def look_up(session, issuer, subject, email):
            calls.append(subject)
            facts = real(session, issuer, subject, email)
            return {**facts, **stale} if len(calls) == 1 else facts

        return patch.object(sso, "look_up", side_effect=look_up), calls

    def test_a_race_on_the_same_subject_is_answered_as_sign_in(self):
        first = self.sign_in(invited=frozenset({ADDRESS}))
        patcher, calls = self.stale_look_up(identity_user=None, name_taken=False)
        with patcher, self.assertNoLogs("studies.sso", level="ERROR"):
            again = self.sign_in(invited=frozenset({ADDRESS}))  # its first try inserts the same (issuer, subject)
        self.assertEqual(len(calls), 2)
        self.assertEqual(again, sso.Decision("sign_in", first.user_id, ADDRESS, None))
        self.assertEqual((len(self.rows(User)), len(self.rows(ExternalIdentity))), (4, 1))

    def test_a_race_on_the_user_name_gets_rule_6s_sentence(self):
        # Two first sign-ins of one invited address with different subjects: the second insert fails on the unique
        # user name, not on (issuer, subject). It is answered with rule 6's sentence, never a 500 (critique S9).
        self.invite()
        self.sign_in(subject="first-subject")
        patcher, calls = self.stale_look_up(invitation=sso.Invited(None, False), name_taken=False)
        with patcher, self.assertLogs("studies.sso", level="WARNING") as logged:
            decision = self.sign_in(subject="second-subject")
        self.assertEqual(len(calls), 2)
        for value in (ADDRESS, "second-subject", ISSUER):
            self.assertNotIn(value, "\n".join(logged.output))  # the log line holds no value
        self.assertEqual(decision, sso.Decision("refuse", None, None, NAME_TAKEN))
        self.assertEqual((len(self.rows(User)), len(self.rows(ExternalIdentity))), (4, 1))
        self.assertEqual(self.rows(ExternalIdentity)[0].subject, "first-subject")

    def test_a_linked_invitation_is_used_once_even_in_a_race(self):
        viewer = self.user_named("viewer")
        self.invite(email="viewer@example.org", user_id=viewer.id)
        self.sign_in(subject="first-subject", email="viewer@example.org")
        patcher, _calls = self.stale_look_up(invitation=sso.Invited(viewer.id, True))
        with patcher:
            decision = self.sign_in(subject="second-subject", email="viewer@example.org")
        self.assertEqual(decision, sso.Decision("refuse", None, None, NAME_TAKEN))
        self.assertEqual([row.subject for row in self.rows(ExternalIdentity)], ["first-subject"])


# ---------------------------------------------------------------------------------------------
# Step B8a (critique S5): the pure checks of the discovery document, PKCE and the ID token
# ---------------------------------------------------------------------------------------------

NOW = 1_800_000_000  # seconds since 1970 (UTC), a fixed "now" for the claim checks
EXPECTED = {"issuer": ISSUER, "client_id": "test-client-id", "nonce": "test-nonce-value"}
CHECK_NAMES = {"claims", "iss", "aud", "azp", "exp", "iat", "nonce", "sub"}
MISSING = object()  # good_claims(name=MISSING) leaves the claim out


def encoded(value):
    """base64url without padding, as in a JSON Web Token."""

    data = value if isinstance(value, bytes) else json.dumps(value).encode()
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_id_token(claims, header=None):
    """header.payload.signature made here; the signature is fake (sso never checks it: ruling (a))."""

    return ".".join([encoded(header or {"alg": "RS256", "typ": "JWT"}), encoded(claims), encoded(b"fake-signature")])


def good_claims(**changes):
    claims = {"iss": ISSUER, "aud": "test-client-id", "azp": "test-client-id", "sub": "109876543210",
              "email": ADDRESS, "email_verified": True, "nonce": "test-nonce-value", "iat": NOW - 5,
              "exp": NOW + 3600}
    claims.update(changes)
    return {name: value for name, value in claims.items() if value is not MISSING}


class DiscoveryAndPkceTest(unittest.TestCase):
    def document(self, **changes):
        document = {"issuer": ISSUER, "authorization_endpoint": "https://accounts.example.org/o/oauth2/v2/auth",
                    "token_endpoint": "https://oauth2.example.org/token",
                    "code_challenge_methods_supported": ["plain", "S256"]}
        document.update(changes)
        return {name: value for name, value in document.items() if value is not MISSING}

    def test_a_good_discovery_document_passes(self):
        self.assertEqual(sso.discovery_ok(self.document(), ISSUER), (True, ""))

    def test_each_failed_discovery_check_is_named(self):
        cases = [
            ("document", None), ("document", ["not", "a", "dict"]),
            ("issuer", self.document(issuer="https://evil.example")),
            ("issuer", self.document(issuer=ISSUER + "/")), ("issuer", self.document(issuer=MISSING)),
            ("authorization_endpoint", self.document(authorization_endpoint="http://accounts.example.org/auth")),
            ("authorization_endpoint", self.document(authorization_endpoint=MISSING)),
            ("authorization_endpoint", self.document(authorization_endpoint="https:///no-host")),
            ("token_endpoint", self.document(token_endpoint="http://oauth2.example.org/token")),
            ("token_endpoint", self.document(token_endpoint=["https://oauth2.example.org/token"])),
            ("code_challenge_methods", self.document(code_challenge_methods_supported=["plain"])),
            ("code_challenge_methods", self.document(code_challenge_methods_supported=MISSING)),
            ("code_challenge_methods", self.document(code_challenge_methods_supported="S256-not-a-list")),
        ]
        for name, document in cases:
            self.assertEqual(sso.discovery_ok(document, ISSUER), (False, name), document)

    def test_the_pkce_challenge_is_s256_of_the_verifier(self):
        # RFC 7636, appendix B: the example verifier and its S256 challenge.
        self.assertEqual(sso.pkce_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"),
                         "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")
        self.assertNotIn("=", sso.pkce_challenge("x" * 43))  # base64url without padding


class ClaimCheckTest(unittest.TestCase):
    """claims_from_id_token and check_claims: each failure is named by its check, never by a claim's value."""

    def failed(self, **changes):
        ok, name = sso.check_claims(good_claims(**changes), EXPECTED, NOW)
        self.assertFalse(ok, changes)
        self.assertIn(name, CHECK_NAMES)
        return name

    def test_good_claims_pass(self):
        self.assertEqual(sso.check_claims(good_claims(), EXPECTED, NOW), (True, ""))
        for changes in [dict(iss="accounts.google.com"), dict(azp=MISSING), dict(aud=["test-client-id"]),
                        dict(exp=NOW - 59), dict(iat=NOW + 59), dict(iat=NOW - 599), dict(sub="s" * 255),
                        dict(exp=float(NOW + 10))]:
            self.assertEqual(sso.check_claims(good_claims(**changes), EXPECTED, NOW), (True, ""), changes)

    def test_wrong_nonce(self):
        for nonce in ["test-nonce-valuf", "", "TEST-NONCE-VALUE", MISSING, None, 12345, ["test-nonce-value"],
                      "tést-nonce-value", "\ud800"]:  # a lone surrogate cannot be encoded (security finding SF3)
            self.assertEqual(self.failed(nonce=nonce), "nonce", nonce)

    def test_wrong_audience(self):
        for audience in ["other-client-id", ["other-client-id"], [], MISSING, None, "test-client-id ",
                         {"test-client-id": 1}]:
            self.assertEqual(self.failed(aud=audience), "aud", audience)

    def test_extra_audience(self):
        for audience in [["test-client-id", "other-client-id"], ["other-client-id", "test-client-id"],
                         ["test-client-id", "test-client-id"]]:
            self.assertEqual(self.failed(aud=audience), "aud", audience)

    def test_wrong_azp(self):
        for azp in ["other-client-id", "", None, ["test-client-id"]]:
            self.assertEqual(self.failed(azp=azp), "azp", azp)

    def test_wrong_issuer(self):
        for issuer in ["https://evil.example", ISSUER + "/", "http://accounts.google.com", MISSING, None,
                       "https://accounts.google.com.evil.example"]:
            self.assertEqual(self.failed(iss=issuer), "iss", issuer)
        # The short form is accepted only when the configured issuer is Google's.
        other = {**EXPECTED, "issuer": "https://login.example.org"}
        self.assertEqual(sso.check_claims(good_claims(iss="accounts.google.com"), other, NOW), (False, "iss"))
        self.assertEqual(sso.check_claims(good_claims(iss="https://login.example.org"), other, NOW), (True, ""))

    def test_expired(self):
        for expiry in [NOW - 61, NOW - 3600, MISSING, None, True, str(NOW + 3600), float("nan"), float("-inf"),
                       10 ** 400]:  # an integer too large for a float (security finding SF3)
            self.assertEqual(self.failed(exp=expiry), "exp", expiry)

    def test_an_infinite_expiry_is_refused(self):
        self.assertEqual(self.failed(exp=float("inf")), "exp")

    def test_issued_in_the_future(self):
        for issued in [NOW + 61, NOW + 3600]:
            self.assertEqual(self.failed(iat=issued), "iat", issued)

    def test_too_old(self):
        for issued in [NOW - 601, NOW - 86400, MISSING, None, False, str(NOW), float("nan")]:
            self.assertEqual(self.failed(iat=issued), "iat", issued)

    def test_missing_sub(self):
        for subject in [MISSING, None, "", "s" * 256, 109876543210, ["109876543210"], "\ud800"]:
            self.assertEqual(self.failed(sub=subject), "sub", subject)

    def test_claims_that_are_not_an_object_are_refused(self):
        for claims in [None, [], "claims", 1]:
            self.assertEqual(sso.check_claims(claims, EXPECTED, NOW), (False, "claims"))

    def test_the_failed_check_name_never_holds_a_claim_value(self):
        secret_values = dict(nonce="secret-nonce-1", aud="secret-audience-2", iss="https://secret-issuer-3.example",
                             sub="", azp="secret-azp-4")
        for name, value in secret_values.items():
            failed = self.failed(**{name: value})
            self.assertNotIn("secret", failed)
            self.assertLessEqual(len(failed), 6)

    def test_a_well_formed_token_gives_its_claims(self):
        claims = good_claims()
        self.assertEqual(sso.claims_from_id_token(make_id_token(claims)), (claims, ""))
        unpadded = make_id_token(good_claims(sub="ab"))  # base64url parts of any length, without "="
        self.assertEqual(sso.claims_from_id_token(unpadded)[0]["sub"], "ab")

    def test_malformed_token(self):
        payload = encoded(good_claims())
        header, signature = encoded({"alg": "RS256"}), encoded(b"fake-signature")
        not_utf8, too_long = encoded(bytes([0xFF, 0xFE])), encoded(b"x" * 20000)
        deep_lists = encoded(b"[" * 5000 + b"]" * 5000)
        deep_objects = encoded(b'{"a":' * 2000 + b"1" + b"}" * 2000)
        cases = [None, b"a.b.c", 12345, "", "...", "a.b", "a.b.c.d", f"{header}.{payload}",
                 f"{header}.{payload}.{signature}.extra", f"{header}..{signature}", f".{payload}.{signature}",
                 f"{header}.{payload}=.{signature}", f"{header}.{payload[:-1]}!.{signature}",
                 f"{header}.{payload}.sig+nature", f"{header}.{encoded(b'not json')}.{signature}",
                 f"{header}.{encoded([1, 2, 3])}.{signature}", f"{header}.{not_utf8}.{signature}",
                 f"{header}.{encoded('just a string')}.{signature}", f"{header}.é{payload}.{signature}",
                 f"{header}.{too_long}.{signature}", f"{header}.AAAAA.{signature}",  # 5 characters: not base64
                 # Deep nesting under the length limit (security SF3, review SF2): refused, never RecursionError.
                 f"{header}.{deep_lists}.{signature}", f"{header}.{deep_objects}.{signature}"]
        for token in cases[-2:]:
            self.assertLessEqual(len(token), sso.LONGEST_TOKEN)
        for token in cases:
            claims, name = sso.claims_from_id_token(token)  # never raises
            self.assertIsNone(claims, repr(token)[:80])
            self.assertEqual(name, "token", repr(token)[:80])

    def test_the_length_limit_of_the_token(self):
        # Repair of security finding SF-D: a well-formed token with good claims is refused only for its length.
        header, payload = encoded({"alg": "RS256"}), encoded(good_claims())
        start = f"{header}.{payload}."
        longest = start + "A" * (sso.LONGEST_TOKEN - len(start))
        self.assertEqual(len(longest), sso.LONGEST_TOKEN)
        self.assertEqual(sso.claims_from_id_token(longest), (good_claims(), ""))
        self.assertEqual(sso.claims_from_id_token(longest + "A"), (None, "token"))


# ---------------------------------------------------------------------------------------------
# Step B8b: the settings and the two Google sign-in routes, with a fake Google (no network)
# ---------------------------------------------------------------------------------------------

REAL_HTTP = sso.HTTP  # the module's own session, kept before any test replaces it
BASE = "http://127.0.0.1:5000"  # SSO_REDIRECT_BASE of the route tests; the test client asks this host
CALLBACK = BASE + "/studies/sso/google/callback"
DISCOVERY_ADDRESS = ISSUER + "/.well-known/openid-configuration"  # answered by FakeProvider, never fetched
AUTHORIZE = "https://accounts.example.org/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.example.org/token"
GOOGLE_ON = {"SSO_GOOGLE_CLIENT_ID": "test-client-id", "SSO_GOOGLE_CLIENT_SECRET": "test-client-secret",
             "SSO_REDIRECT_BASE": BASE}
CODE = "test-authorization-code"
LINK_TEXT = "Sign in with Google (invited addresses only)"
NOT_SIGNED_OUT_OF_GOOGLE = "Signing out here does not sign you out of Google."  # ruling (f)
# The design's sentences (B8, ruling (h)); the start's 502 and the wrong-host sentence are this step's.
EXPIRED = "This sign-in link expired or did not start on this page. Go back to the sign-in page and try again."
CANCELLED = "Sign-in with Google was cancelled or refused. Nothing was changed."
UNCONFIRMED = "Google could not confirm the sign-in just now. Try again in a minute."
UNCHECKED = "Google&#39;s answer could not be checked, so you were not signed in."  # as escaped on the page
UNREACHABLE = "Google sign-in cannot be reached just now. Try again in a minute."
WRONG_ADDRESS = "Open this site at its public address, then sign in with Google again."
DEEPLY_NESTED = "[" * 100_000 + "]" * 100_000  # JSON text the json module refuses with RecursionError


class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code, self.body = status_code, body

    def json(self):
        if isinstance(self.body, str):
            return json.loads(self.body)  # raises ValueError for text that is not JSON, as requests does
        return self.body


class FakeProvider:
    """Stands in for studies.sso.HTTP: serves the discovery document and the token answer, makes ID tokens locally,
    and records every call with its arguments. It never opens a connection."""

    trust_env = False

    def __init__(self):
        self.calls = []
        self.document = {"issuer": ISSUER, "authorization_endpoint": AUTHORIZE, "token_endpoint": TOKEN_ENDPOINT,
                         "code_challenge_methods_supported": ["S256"]}
        self.discovery_status = 200
        self.discovery_fails = False
        self.token_status = 200
        self.token_fails = False
        self.answer = None  # a whole token answer, when a test gives one
        self.claims = {}  # changes to the good claims of the next ID token
        self.nonce = None  # the nonce the start sent to the authorization endpoint

    def get(self, url, **options):
        self.calls.append(("GET", url, None, options))
        if url != DISCOVERY_ADDRESS:
            raise AssertionError("an unexpected address was asked")
        if self.discovery_fails:
            raise requests.ConnectionError("simulated: no connection")
        return FakeResponse(self.discovery_status, self.document)

    def post(self, url, data=None, **options):
        self.calls.append(("POST", url, data, options))
        if url != TOKEN_ENDPOINT:
            raise AssertionError("an unexpected address was asked")
        if self.token_fails:
            raise requests.Timeout("simulated: no answer")
        if self.answer is not None:
            return FakeResponse(self.token_status, self.answer)
        now = int(time.time())
        claims = {"iss": ISSUER, "aud": "test-client-id", "azp": "test-client-id", "sub": "google-subject-1",
                  "email": ADDRESS, "email_verified": True, "nonce": self.nonce, "iat": now - 5, "exp": now + 3600}
        claims.update(self.claims)
        claims = {name: value for name, value in claims.items() if value is not MISSING}
        return FakeResponse(self.token_status, {"access_token": "test-access-token", "token_type": "Bearer",
                                                "id_token": make_id_token(claims)})

    def posts(self):
        return [call for call in self.calls if call[0] == "POST"]


class ProviderSettingsTest(unittest.TestCase):
    """Ruling (c): Google sign-in is on only with a client ID, a client secret and a valid SSO_REDIRECT_BASE."""

    def settings(self, **values):
        with patch.dict(os.environ):
            for name in GOOGLE_ON:
                os.environ.pop(name, None)
            os.environ.update(values)
            return config.sso_settings()

    def test_google_sign_in_needs_all_three_settings(self):
        self.assertTrue(self.settings(**GOOGLE_ON)["google"])
        for missing in GOOGLE_ON:
            partial = {name: value for name, value in GOOGLE_ON.items() if name != missing}
            self.assertFalse(self.settings(**partial)["google"], missing)
            self.assertFalse(self.settings(**{**partial, missing: "   "})["google"], missing)  # blank = not set
        self.assertFalse(self.settings()["google"])

    def test_the_redirect_base_must_be_https_or_a_local_http_address_with_a_port(self):
        good = {"https://surveillance.example.org": "https://surveillance.example.org",
                "https://surveillance.example.org/": "https://surveillance.example.org",
                " https://Surveillance.Example.org:8443 ": "https://surveillance.example.org:8443",
                "http://127.0.0.1:5000": "http://127.0.0.1:5000", "http://localhost:8080/": "http://localhost:8080",
                # A written default port is dropped, as browsers drop it (security finding SF4).
                "https://surveillance.example.org:443": "https://surveillance.example.org",
                "http://localhost:80": "http://localhost"}
        for written, base in good.items():
            found = self.settings(**{**GOOGLE_ON, "SSO_REDIRECT_BASE": written})
            self.assertEqual((found["google"], found["redirect_base"]), (True, base), written)
        bad = ["http://example.org", "http://surveillance.example.org:5000", "http://localhost", "http://127.0.0.1",
               "http://[::1]:5000", "https://[::1]:5000", "https://example.org/studies", "https://example.org?x=1",
               "https://example.org#part", "https://person:word@example.org", "https://person@example.org",
               "ftp://example.org", "example.org", "https://", "https://exa mple.org", "https://example.org:99999",
               "https://example.org:port", "http://localhost:0", "https://example.org\\", "javascript:alert(1)",
               "https://example.org.", "https://example.org.:8443", "http://localhost.:5000",  # SF4: trailing dot
               "https://example.org:", "http://127.0.0.1:", "https://exa%6dple.org",  # SF-B: empty port, "%"
               # SF-1: a port with leading zeros, a host with a letter outside ASCII
               "http://localhost:05000", "https://example.org:08443", "https://exämple.org"]
        for written in bad:
            with self.assertLogs("studies.config", level="WARNING") as logged:
                found = self.settings(**{**GOOGLE_ON, "SSO_REDIRECT_BASE": written})
            self.assertFalse(found["google"], written)
            self.assertEqual(len(logged.output), 1, written)
            self.assertNotIn("SSO_", logged.output[0])  # ruling (c): no setting name in a log line ...
            if written.strip():
                self.assertNotIn(written.strip(), logged.output[0])  # ... and never its value
        with self.assertNoLogs("studies.config", level="WARNING"):
            self.assertFalse(self.settings()["google"])  # nothing set: Google sign-in is simply off, no log

    def test_a_half_configured_google_sign_in_writes_one_warning(self):
        # Repair of security finding SF6: some but not all of the three settings is a mistake worth one log line.
        sentence = "WARNING:studies.config:Google sign-in stays off: part of its server settings is missing."
        for missing in GOOGLE_ON:
            for values in ({name: value for name, value in GOOGLE_ON.items() if name != missing},
                           {missing: GOOGLE_ON[missing]}):
                with self.assertLogs("studies.config", level="WARNING") as logged:
                    self.assertFalse(self.settings(**values)["google"], values)
                self.assertEqual(logged.output, [sentence], values)  # one line, no setting name and no value
        with self.assertNoLogs("studies.config", level="WARNING"):
            self.assertTrue(self.settings(**GOOGLE_ON)["google"])
            self.assertFalse(self.settings(SSO_INVITED_EMAILS=ADDRESS)["google"])  # not one of the three

    def test_the_module_session_never_reads_the_environment(self):
        # Critique S9: proxy settings, REQUESTS_CA_BUNDLE and .netrc cannot change whom the module trusts.
        self.assertIsInstance(REAL_HTTP, requests.Session)
        self.assertFalse(REAL_HTTP.trust_env)
        self.assertTrue(REAL_HTTP.verify)


class PendingSignInTest(unittest.TestCase):
    """Repair of finding S-3 (tests): every check of sso.pending_ok, one at a time."""

    def test_the_pending_sign_in_must_match_provider_state_and_time(self):
        state = "s" * 43
        pending = {"provider": "google", "state": state, "nonce": "n" * 43, "verifier": "v" * 43,
                   "next": "/studies/", "started": 1000.0}
        self.assertTrue(sso.pending_ok(pending, "google", state, 1000.0))
        self.assertTrue(sso.pending_ok(pending, "google", state, 1000.0 + sso.PENDING_SECONDS))
        self.assertFalse(sso.pending_ok(pending, "google", state, 1000.0 + sso.PENDING_SECONDS + 1))  # too old
        self.assertFalse(sso.pending_ok(pending, "microsoft", state, 1000.0))  # another provider
        self.assertFalse(sso.pending_ok(pending, "google", state, 999.0))  # started in the future
        self.assertFalse(sso.pending_ok(pending, "google", "t" * 43, 1000.0))
        for name in ("state", "nonce", "verifier", "next", "started"):
            self.assertFalse(sso.pending_ok({**pending, name: None}, "google", state, 1000.0), name)
        self.assertFalse(sso.pending_ok(None, "google", state, 1000.0))


class RouteTest(StudyCase):
    """GET /studies/sso/google and its callback, against FakeProvider (design B8b; rulings (a), (c), (f) to (k))."""

    def setUp(self):
        super().setUp()
        os.environ.update(GOOGLE_ON)  # StudyCase's patch.dict restores the environment after the test
        self.fake = FakeProvider()
        patcher = patch.object(sso, "HTTP", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        sso.forget_discovery()
        self.addCleanup(sso.forget_discovery)
        self.client = web.app.test_client()

    # -- helpers ---------------------------------------------------------------------------------

    def get(self, path, client=None):
        return (client or self.client).get(BASE + path)

    def start(self, client=None, next_page=None):
        """Press the Google link; returns the query sent to the (fake) authorization endpoint."""

        query = "?" + urlencode({"next": next_page}) if next_page else ""
        response = self.get("/studies/sso/google" + query, client)
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:300])
        location = urlsplit(response.headers["Location"])
        self.assertEqual(f"{location.scheme}://{location.netloc}{location.path}", AUTHORIZE)
        sent = {name: values[0] for name, values in parse_qs(location.query).items()}
        self.fake.nonce = sent["nonce"]
        return sent

    def callback(self, sent, client=None, **extra):
        """Google sends the browser back: state and code, plus any extra parameter (None leaves one out)."""

        query = {"state": sent["state"], "code": CODE, **extra}
        return self.get("/studies/sso/google/callback?" + urlencode(
            {name: value for name, value in query.items() if value is not None}), client)

    def signed_in(self, client=None):
        return self.get("/studies/", client).status_code == 200

    def counts(self):
        with self.db.session() as session:
            return (session.scalar(select(func.count(User.id))),
                    session.scalar(select(func.count(ExternalIdentity.id))))

    def invite_by_setting(self, address=ADDRESS):
        os.environ["SSO_INVITED_EMAILS"] = address

    def refused(self, response, status, sentence):
        """A refusal: the status, the exact sentence on the sign-in page, nobody new, nobody signed in."""

        self.assertEqual(response.status_code, status)
        self.assertIn(sentence, response.get_data(as_text=True))
        self.assertEqual(self.counts(), (3, 0))
        self.assertFalse(self.signed_in())

    def token_refused(self, check, **claims):
        """Google's ID token fails one check: 400, the design's sentence, the log names the check only."""

        self.invite_by_setting()
        sent = self.start()
        self.fake.claims = claims
        with self.assertLogs(level="DEBUG") as logged:
            response = self.callback(sent)
        self.refused(response, 400, UNCHECKED)
        self.assertIn(f"the {check} check", "\n".join(logged.output))
        self.assert_no_secret(logged, sent)

    def assert_no_secret(self, logged, sent):
        text = "\n".join(logged.output)
        for value in ("test-client-secret", CODE, sent["state"], sent["nonce"], ADDRESS, "eyJ", "test-access-token"):
            self.assertNotIn(value, text)

    # -- the switch and the page -----------------------------------------------------------------

    def test_without_settings_there_is_no_google_link_and_the_routes_are_404(self):
        for name in GOOGLE_ON:
            os.environ.pop(name)
        plain = self.get("/studies/login").get_data(as_text=True)
        self.assertNotIn("Google", plain)
        self.assertIn("Accounts are created by the server administrator. One-off analyses", plain)  # as today
        cases = [{name: value for name, value in GOOGLE_ON.items() if name != missing} for missing in GOOGLE_ON]
        cases.append({**GOOGLE_ON, "SSO_REDIRECT_BASE": "http://example.org"})  # http only for a local address
        for case in cases:
            with patch.dict(os.environ, case):
                page = self.get("/studies/login").get_data(as_text=True)
                # Form values and the script nonce (frontend increment 1c) are new for every response.
                varying = r'value="[^"]+"|<script nonce="[^"]+"'
                self.assertEqual(re.sub(varying, "", page), re.sub(varying, "", plain), case)
                self.assertEqual(self.get("/studies/sso/google").status_code, 404, case)
                self.assertEqual(self.get("/studies/sso/google/callback?state=x&code=y").status_code, 404, case)
        self.assertEqual(self.fake.calls, [])

    def test_another_provider_is_404(self):
        for path in ("/studies/sso/microsoft", "/studies/sso/microsoft/callback?state=x&code=y",
                     "/studies/sso/Google", "/studies/sso/google/other"):
            self.assertEqual(self.get(path).status_code, 404, path)
        self.assertEqual(self.fake.calls, [])

    def test_the_sign_in_page_has_a_link_not_a_form_for_google(self):
        response = self.get("/studies/login?next=/studies/7")
        page = response.get_data(as_text=True)
        self.assertIn(LINK_TEXT, page)
        link = re.search(r'<a class="button-link" href="([^"]+)">' + re.escape(LINK_TEXT) + "</a>", page)
        self.assertIsNotNone(link)
        self.assertEqual(link.group(1).replace("&amp;", "&"), "/studies/sso/google?next=/studies/7")
        self.assertIn(NOT_SIGNED_OUT_OF_GOOGLE, page)
        self.assertLess(page.index(LINK_TEXT), page.index(NOT_SIGNED_OUT_OF_GOOGLE))
        self.assertLess(page.index(NOT_SIGNED_OUT_OF_GOOGLE), page.index('name="password"'))  # above the form
        self.assertIn("Accounts are created by the server administrator, or at the first Google sign-in of an "
                      "invited address.", page)
        self.assertEqual(page.count("<form"), 1)  # the password form only: Google is a link
        # Exactly one script tag: the external appearance init script of this application, carrying the page
        # nonce (frontend rulings F6 and F16 R3). So there is no inline script and no application bundle here.
        nonce = response.headers["Content-Security-Policy"].split("'nonce-")[1].split("'")[0]
        self.assertEqual(re.findall(r"<script\b.*?</script>", page, re.S),
                         [f'<script nonce="{nonce}" src="/static/app/theme-init.js"></script>'])
        self.assertEqual(page.count("<script"), 1)
        self.assertNotIn("onclick", page)
        policy = re.sub(r"'nonce-[^']+'", "'nonce-N'", response.headers["Content-Security-Policy"])
        self.assertEqual(policy, web.CONTENT_SECURITY_POLICY.format(nonce="N"))  # unchanged, form-action 'self'
        without_next = self.get("/studies/login").get_data(as_text=True)
        self.assertIn('href="/studies/sso/google"', without_next)  # a missing next is fine (critique S9)
        for name in ("SSO_", "PASSWORD_SIGN_IN", "test-client-secret", "test-client-id"):
            self.assertNotIn(name, page)

    # -- the start -------------------------------------------------------------------------------

    def test_start_redirects_with_state_nonce_and_s256_challenge(self):
        sent = self.start()
        self.assertEqual(set(sent), {"response_type", "client_id", "scope", "redirect_uri", "state", "nonce",
                                     "code_challenge", "code_challenge_method"})  # no response_mode
        self.assertEqual((sent["response_type"], sent["client_id"], sent["scope"], sent["code_challenge_method"]),
                         ("code", "test-client-id", "openid email", "S256"))
        self.assertEqual(sent["redirect_uri"], CALLBACK)
        for name in ("state", "nonce"):
            self.assertGreaterEqual(len(sent[name]), 43)
        again = self.start()
        self.assertNotEqual((again["state"], again["nonce"], again["code_challenge"]),
                            (sent["state"], sent["nonce"], sent["code_challenge"]))  # new values each time
        # The redirect address comes from SSO_REDIRECT_BASE, never from the request's headers.
        os.environ["SSO_REDIRECT_BASE"] = "https://surveillance.example.org"
        response = self.client.get("https://surveillance.example.org/studies/sso/google",
                                   headers={"X-Forwarded-Host": "evil.example", "X-Forwarded-Proto": "http"})
        query = parse_qs(urlsplit(response.headers["Location"]).query)
        self.assertEqual(query["redirect_uri"], ["https://surveillance.example.org/studies/sso/google/callback"])
        self.assertEqual([call[1] for call in self.fake.calls], [DISCOVERY_ADDRESS])  # read once, then kept

    def test_the_redirect_uri_comes_from_the_setting_even_when_the_request_is_plain_http(self):
        # Repair of finding M-2 (tests): behind a proxy that ends TLS the request is http while the public address
        # is https. Both the start and the code exchange use SSO_REDIRECT_BASE, never the request's own scheme.
        os.environ["SSO_REDIRECT_BASE"] = "https://surveillance.example.org"
        public = "https://surveillance.example.org/studies/sso/google/callback"
        self.invite_by_setting()
        response = self.client.get("http://surveillance.example.org/studies/sso/google")
        self.assertEqual(response.status_code, 302)
        sent = {name: values[0] for name, values in parse_qs(urlsplit(response.headers["Location"]).query).items()}
        self.assertEqual(sent["redirect_uri"], public)
        self.fake.nonce = sent["nonce"]
        answer = self.client.get("http://surveillance.example.org/studies/sso/google/callback?"
                                 + urlencode({"state": sent["state"], "code": CODE}))
        self.assertEqual(answer.status_code, 302)
        [(_, _, data, _)] = self.fake.posts()
        self.assertEqual(data["redirect_uri"], public)

    def test_a_written_default_port_does_not_send_the_browser_elsewhere(self):
        # Repair of security finding SF4: https://HOST:443 is the same address as https://HOST for a browser.
        os.environ["SSO_REDIRECT_BASE"] = "https://surveillance.example.org:443"
        response = self.client.get("https://surveillance.example.org/studies/sso/google")
        self.assertEqual(response.status_code, 302)
        location = urlsplit(response.headers["Location"])
        self.assertEqual(f"{location.scheme}://{location.netloc}{location.path}", AUTHORIZE)  # not moved=1
        self.assertEqual(parse_qs(location.query)["redirect_uri"],
                         ["https://surveillance.example.org/studies/sso/google/callback"])

    def test_start_on_another_host_goes_to_the_configured_host_at_most_once(self):
        # Ruling (i), critique S3: a proxy that hands the app another host cannot make a redirect loop.
        response = self.client.get("http://internal.example/studies/sso/google?next=/studies/5")
        self.assertEqual(response.status_code, 302)
        moved = urlsplit(response.headers["Location"])
        self.assertEqual(f"{moved.scheme}://{moved.netloc}{moved.path}", BASE + "/studies/sso/google")
        self.assertEqual(parse_qs(moved.query), {"next": ["/studies/5"], "moved": ["1"]})
        for _ in range(2):  # the host is still not the configured one: twice in a row, one plain sentence
            response = self.client.get("http://internal.example/studies/sso/google?" + moved.query)
            self.assertEqual(response.status_code, 400)
            self.assertNotIn("Location", response.headers)
            self.assertIn(WRONG_ADDRESS, response.get_data(as_text=True))
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.get("/studies/sso/google?" + moved.query).status_code, 302)  # the right host: on

    def test_a_discovery_document_that_cannot_be_read_or_fails_a_check_gives_502(self):
        good = dict(self.fake.document)
        cases = [("discovery request", dict(discovery_fails=True)), ("discovery status", dict(discovery_status=500)),
                 ("discovery status", dict(discovery_status=302)), ("discovery json", dict(document="<html>")),
                 ("discovery json", dict(document=DEEPLY_NESTED)),  # security finding SF-A: a 502, never a 500
                 ("discovery issuer", dict(document={**good, "issuer": "https://evil.example"})),
                 ("discovery token_endpoint", dict(document={**good, "token_endpoint": "http://oauth2.example.org/t"})),
                 ("discovery code_challenge_methods",
                  dict(document={**good, "code_challenge_methods_supported": ["plain"]}))]
        for check, changes in cases:
            for name, value in changes.items():
                setattr(self.fake, name, value)
            with self.assertLogs("study_views", level="WARNING") as logged:
                response = self.get("/studies/sso/google")
            self.assertEqual(response.status_code, 502, check)
            self.assertIn(UNREACHABLE, response.get_data(as_text=True))
            self.assertIn(f"the {check} check", logged.output[0])
            self.assertNotIn("evil.example", logged.output[0])
            self.fake.discovery_fails, self.fake.discovery_status, self.fake.document = False, 200, dict(good)
        reads = len(self.fake.calls)
        self.assertEqual(reads, len(cases))  # nothing was kept: every start asked again
        self.start()
        self.start()
        self.assertEqual(len(self.fake.calls), reads + 1)  # a good document is kept

    # -- a successful sign-in --------------------------------------------------------------------

    def test_invited_address_signs_in_and_reaches_my_studies(self):
        self.invite_by_setting("New.Person@Example.org")
        page = self.get("/studies/login").get_data(as_text=True)
        before = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        sent = self.start(next_page="/studies/")
        response = self.callback(sent)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlsplit(response.headers["Location"]).path, "/studies/")
        studies = self.get("/studies/").get_data(as_text=True)
        self.assertIn(f"Sign out {ADDRESS}", studies)
        after = re.search(r'name="_csrf" value="([^"]+)"', studies).group(1)
        self.assertNotEqual(before, after)  # the session is new after sign-in (B4)
        self.assertEqual(self.counts(), (4, 1))
        # The code exchange: every value the token endpoint needs, and the PKCE verifier matches the challenge.
        [(_, url, data, options)] = self.fake.posts()
        self.assertEqual(url, TOKEN_ENDPOINT)
        self.assertEqual({name: data[name] for name in ("grant_type", "code", "redirect_uri", "client_id",
                                                        "client_secret")},
                         {"grant_type": "authorization_code", "code": CODE, "redirect_uri": CALLBACK,
                          "client_id": "test-client-id", "client_secret": "test-client-secret"})
        self.assertEqual(sso.pkce_challenge(data["code_verifier"]), sent["code_challenge"])

    def test_every_call_to_google_refuses_redirects_and_keeps_tls_checks(self):
        # Critique S4: the fake session's call arguments show allow_redirects=False, a 10 s timeout, no verify=False.
        self.invite_by_setting()
        self.callback(self.start())
        self.assertEqual([call[0] for call in self.fake.calls], ["GET", "POST"])
        for method, url, _data, options in self.fake.calls:
            self.assertIs(options.get("allow_redirects"), False, method)
            self.assertEqual(options.get("timeout"), 10, method)
            self.assertNotIn("verify", options, method)  # requests' default: the certificate is checked
            self.assertTrue(url.startswith("https://"), method)

    def test_invite_with_user_links_the_existing_account(self):
        with self.db.session() as session:
            viewer = session.scalars(select(User).where(User.username == "viewer")).one()
            session.add(Invitation(email=ADDRESS, user_id=viewer.id))
        self.assertEqual(self.callback(self.start()).status_code, 302)
        self.assertIn("Sign out viewer", self.get("/studies/").get_data(as_text=True))
        self.assertEqual(self.counts(), (3, 1))

    def test_password_sign_in_off_and_google_sign_in_still_works(self):
        # Ruling (k), critique S2.
        os.environ["PASSWORD_SIGN_IN"] = "off"
        page = self.get("/studies/login").get_data(as_text=True)
        self.assertIn(LINK_TEXT, page)
        self.assertNotIn('name="password"', page)
        self.assertEqual(self.client.post(BASE + "/studies/login", data={"username": "owner",
                                                                         "password": PASSWORD}).status_code, 404)
        self.invite_by_setting()
        self.assertEqual(self.callback(self.start()).status_code, 302)
        self.assertTrue(self.signed_in())

    def test_next_outside_the_site_goes_to_my_studies(self):
        self.invite_by_setting()
        for target in ("https://evil.example", "//evil.example", "/studies.evil", "/\\evil.example"):
            client = web.app.test_client()
            response = self.callback(self.start(client, next_page=target), client)
            self.assertEqual(response.headers["Location"], "/studies/", target)
        client = web.app.test_client()
        response = self.callback(self.start(client, next_page=f"/studies/{self.study_id}"), client)
        self.assertEqual(response.headers["Location"], f"/studies/{self.study_id}")

    def test_next_is_checked_at_the_start_and_again_at_the_callback(self):
        # Repair of findings S-4 (tests) and SF3 (review): each of the two checks is pinned on its own.
        self.invite_by_setting()
        self.start(next_page="//evil.example")
        with self.client.session_transaction(base_url=BASE) as session:
            self.assertEqual(session["sso"]["next"], "/studies/")  # the start kept only a safe address
        sent = self.start(next_page=f"/studies/{self.study_id}")
        with self.client.session_transaction(base_url=BASE) as session:
            session["sso"] = {**session["sso"], "next": "//evil.example"}  # a pending next that is not safe
        response = self.callback(sent)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/studies/")  # the callback checks it again

    def test_sign_out_after_google_sign_in_ends_copied_cookies(self):
        self.invite_by_setting()
        self.callback(self.start())
        copy = web.app.test_client()
        copy.set_cookie("session", self.client.get_cookie("session", domain="127.0.0.1").value, domain="127.0.0.1")
        self.assertTrue(self.signed_in(copy))
        token = re.search(r'name="_csrf" value="([^"]+)"', self.get("/studies/").get_data(as_text=True)).group(1)
        self.assertEqual(self.client.post(BASE + "/studies/logout", data={"_csrf": token}).status_code, 302)
        self.assertFalse(self.signed_in(copy))
        self.assertFalse(self.signed_in())

    # -- the callback's checks, in ruling (h)'s order -------------------------------------------

    def test_wrong_or_missing_state_is_refused_and_nothing_is_created(self):
        self.invite_by_setting()
        for state in ("wrong-state", "", None, "é" * 43):
            sent = self.start()
            self.refused(self.callback({**sent, "state": state}), 400, EXPIRED)
        stranger = web.app.test_client()  # a browser that never started a sign-in
        self.refused(self.callback(self.start(), client=stranger), 400, EXPIRED)
        self.assertEqual(self.fake.posts(), [])

    def test_a_state_used_once_cannot_be_replayed(self):
        self.invite_by_setting()
        sent = self.start()
        self.assertEqual(self.callback(sent).status_code, 302)
        replay = self.callback(sent)
        self.assertEqual(replay.status_code, 400)
        self.assertIn(EXPIRED, replay.get_data(as_text=True))
        # A failed callback uses up the pending sign-in too: the right state afterwards is refused.
        client = web.app.test_client()
        sent = self.start(client)
        self.assertEqual(self.callback({**sent, "state": "wrong-state"}, client).status_code, 400)
        self.assertIn(EXPIRED, self.callback(sent, client).get_data(as_text=True))
        self.assertEqual(len(self.fake.posts()), 1)

    def test_a_pending_sign_in_older_than_ten_minutes_is_refused(self):
        self.invite_by_setting()
        sent = self.start()
        later = time.time() + 601
        with patch.object(sso, "seconds_now", return_value=later):
            self.refused(self.callback(sent), 400, EXPIRED)
        sent = self.start()  # 590 seconds is still in time (the token is made at that moment too)
        later = time.time() + 590
        self.fake.claims = {"iat": int(later) - 5, "exp": int(later) + 3600}
        with patch.object(sso, "seconds_now", return_value=later):
            self.assertEqual(self.callback(sent).status_code, 302)

    def test_provider_error_shows_the_plain_sentence_only(self):
        self.invite_by_setting()
        sent = self.start()
        description = "<b>secret-description</b>"
        with self.assertNoLogs(level="DEBUG"):
            response = self.callback(sent, code=None, error="access_denied", error_description=description)
        self.refused(response, 400, CANCELLED)
        page = response.get_data(as_text=True)
        self.assertNotIn("secret-description", page)
        self.assertNotIn("access_denied", page)
        # The state is checked before the error (ruling (h)): an error with a wrong state is an expired link.
        sent = self.start()
        self.refused(self.callback({**sent, "state": "wrong"}, error="access_denied"), 400, EXPIRED)
        self.assertEqual(self.fake.posts(), [])

    def test_a_missing_code_is_refused_after_the_state_check(self):
        self.invite_by_setting()
        for code in (None, ""):
            self.refused(self.callback(self.start(), code=code), 400, EXPIRED)
        self.assertEqual(self.fake.posts(), [])

    def test_token_endpoint_failure_gives_502_and_logs_no_secret(self):
        self.invite_by_setting()
        cases = [dict(token_fails=True), dict(token_status=500), dict(token_status=302),
                 dict(answer="not json"), dict(answer={"access_token": "test-access-token"}),
                 dict(answer={"id_token": 12345}), dict(answer=["id_token"]), dict(token_status=400, answer={}),
                 dict(answer=DEEPLY_NESTED)]  # security finding SF-A: a 502, never a 500
        for changes in cases:
            self.fake.token_fails, self.fake.token_status, self.fake.answer = False, 200, None
            for name, value in changes.items():
                setattr(self.fake, name, value)
            sent = self.start()
            with self.assertLogs(level="DEBUG") as logged:
                response = self.callback(sent)
            self.refused(response, 502, UNCONFIRMED)
            self.assert_no_secret(logged, sent)

    def test_an_id_token_in_the_callback_address_is_ignored(self):
        # Ruling (a): an ID token is read only from the token endpoint's answer, never from the browser.
        self.invite_by_setting()
        sent = self.start()
        now = int(time.time())
        forged = make_id_token({"iss": ISSUER, "aud": "test-client-id", "sub": "forged-subject", "email": ADDRESS,
                                "email_verified": True, "nonce": sent["nonce"], "iat": now, "exp": now + 3600})
        self.fake.token_status = 500
        self.refused(self.callback(sent, id_token=forged), 502, UNCONFIRMED)
        # The token endpoint's answer wins over one in the address: an uninvited address there is refused.
        self.fake.token_status = 200
        self.fake.claims = {"email": "uninvited@example.org"}
        sent = self.start()
        self.refused(self.callback(sent, id_token=forged), 403, sso.NOT_ALLOWED)

    def test_wrong_nonce(self):
        self.token_refused("nonce", nonce="another-nonce")

    def test_wrong_audience(self):
        self.token_refused("aud", aud="other-client-id")

    def test_extra_audience(self):
        self.token_refused("aud", aud=["test-client-id", "other-client-id"])

    def test_wrong_azp(self):
        self.token_refused("azp", azp="other-client-id")

    def test_wrong_issuer(self):
        self.token_refused("iss", iss="https://evil.example")

    def test_expired_token(self):
        self.token_refused("exp", exp=int(time.time()) - 120)

    def test_token_issued_in_the_future(self):
        self.token_refused("iat", iat=int(time.time()) + 3600)

    def test_a_malformed_id_token_from_google_is_refused(self):
        self.invite_by_setting()
        self.fake.answer = {"id_token": "not.a-token"}
        with self.assertLogs("study_views", level="WARNING") as logged:
            self.refused(self.callback(self.start()), 400, UNCHECKED)
        self.assertIn("the token check", logged.output[0])

    def test_token_values_that_cannot_be_used_are_refused_never_a_500(self):
        # Repair of security finding SF3: values only Google's token endpoint could send end in a refusal.
        self.token_refused("exp", exp=10 ** 400)  # an integer too large for a float
        self.token_refused("nonce", nonce="\ud800")  # a lone surrogate cannot be encoded as UTF-8
        self.token_refused("sub", sub="\ud800")  # ... and could not be stored
        self.fake.answer = {"id_token": ".".join([encoded({"alg": "RS256"}), encoded(b"[" * 5000 + b"]" * 5000),
                                                  encoded(b"fake-signature")])}
        with self.assertLogs("study_views", level="WARNING") as logged:
            self.refused(self.callback(self.start()), 400, UNCHECKED)
        self.assertIn("the token check", logged.output[0])

    def test_the_password_form_on_a_google_page_posts_to_the_sign_in_page(self):
        # Repair of security finding SF2: the refusal and error pages of the Google routes show the sign-in page;
        # its password form must send to /studies/login, not to the Google route (which accepts only GET).
        unreachable, refused = web.app.test_client(), web.app.test_client()
        self.fake.discovery_status = 500
        pages = [(unreachable, self.get("/studies/sso/google?next=/studies/7", unreachable), 502,
                  "/studies/login?next=/studies/7")]
        self.fake.discovery_status = 200
        pages.append((refused, self.callback(self.start(refused), refused, code=None), 400, "/studies/login"))
        for client, response, status, action in pages:
            self.assertEqual(response.status_code, status)
            page = response.get_data(as_text=True)
            form = re.search(r'<form method="post" action="([^"]+)">', page)
            self.assertIsNotNone(form, page[:300])
            self.assertEqual(form.group(1).replace("&amp;", "&"), action)
            token = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
            answer = client.post(BASE + action, data={"username": "owner", "password": PASSWORD, "_csrf": token})
            self.assertEqual(answer.status_code, 302, action)  # the form works from that page
            self.assertTrue(self.signed_in(client), action)
        self.assertIn('<form method="post" action="/studies/login">',
                      self.get("/studies/login").get_data(as_text=True))  # the sign-in page itself, as before

    # -- who may sign in (B7's decisions through the route) --------------------------------------

    def test_unverified_email_is_refused(self):
        self.invite_by_setting()
        for verified in (False, "false", MISSING):
            self.fake.claims = {"email_verified": verified}
            self.refused(self.callback(self.start()), 403, sso.NOT_ALLOWED)

    def test_uninvited_address_is_refused(self):
        response = self.callback(self.start())
        self.refused(response, 403, sso.NOT_ALLOWED)  # the same sentence as an unconfirmed address (ruling (g))
        self.assertNotIn(ADDRESS, response.get_data(as_text=True))

    def test_deactivated_account_is_refused(self):
        self.invite_by_setting()
        self.callback(self.start())
        with self.db.session() as session:
            session.scalars(select(User).where(User.username == ADDRESS)).one().active = False
        client = web.app.test_client()
        response = self.callback(self.start(client), client)
        self.assertEqual(response.status_code, 403)
        self.assertIn(sso.SWITCHED_OFF, response.get_data(as_text=True))
        self.assertFalse(self.signed_in(client))

    def test_an_account_switched_off_after_the_decision_is_refused(self):
        # Repair of findings MF1 (security), S-1 (tests) and SF3 (review): the administrator deactivates (or
        # removes) the account between the decision and the sign-in; the callback's last check refuses it.
        with self.db.session() as session:
            viewer = session.scalars(select(User).where(User.username == "viewer")).one()
            viewer.active = False
            viewer_id = viewer.id
        for user_id in (viewer_id, 999_999):
            client = web.app.test_client()
            sent = self.start(client)
            decision = sso.Decision("sign_in", user_id, "viewer", None)
            with patch.object(sso, "sign_in_with_google", return_value=decision):
                response = self.callback(sent, client)
            self.assertEqual(response.status_code, 403, user_id)
            self.assertIn(sso.SWITCHED_OFF, response.get_data(as_text=True))
            self.assertFalse(self.signed_in(client), user_id)

    def test_password_account_with_the_same_name_is_not_merged(self):
        with self.db.session() as session:
            session.add(User(username=ADDRESS, password_hash="scrypt:not-a-real-hash"))
        self.invite_by_setting()
        response = self.callback(self.start())
        self.assertEqual(response.status_code, 403)
        self.assertIn(sso.NAME_TAKEN, response.get_data(as_text=True))
        self.assertEqual(self.counts(), (4, 0))
        self.assertFalse(self.signed_in())

    def test_saved_studies_off_means_google_sign_in_is_off(self):
        study_views.STATE["settings"] = {"enabled": False, "reason": config.NOT_SET_UP}
        for path in ("/studies/login", "/studies/sso/google", "/studies/sso/google/callback?state=x&code=y"):
            response = self.get(path)
            self.assertEqual(response.status_code, 503, path)
            self.assertNotIn("Google", response.get_data(as_text=True))
        self.assertEqual(self.fake.calls, [])


if __name__ == "__main__":
    unittest.main()
