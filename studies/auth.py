"""Sign-in and permissions for persistent studies (Flask-Login).

Accounts are created by an administrator on the server (python manage_studies.py create-user); passwords are
stored as Werkzeug scrypt hashes. Failed password sign-ins make the next attempt with that user name wait (the
wait rule below). Each study lists its members with one role:

- viewer:   read the study, its history, reports, and files;
- uploader: also stage and commit import batches and start detailed analyses;
- owner:    also manage members and archive the study.

A random result link or a study number in a URL is never enough: every study page, import, history, report,
and file request checks the signed-in user's membership. Forms that change data carry a CSRF token.
"""

import hmac
import math
import threading
import time
from functools import lru_cache, wraps
from secrets import token_urlsafe

from flask import abort, request, session as cookie
from flask_login import LoginManager, current_user
from sqlalchemy import select, update
from werkzeug.security import check_password_hash, generate_password_hash

from studies.models import Membership, User

RANK = {"viewer": 1, "uploader": 2, "owner": 3}
# One sentence for every refusal on an archived study (web pages and command line alike).
ARCHIVED_REFUSAL = ("The study is archived (read-only): it accepts no more imports, analyses, or member changes. "
                    "Archiving is final: a study cannot be un-archived.")
login_manager = LoginManager()
login_manager.login_view = "studies.login"
login_manager.login_message = "Sign in to open saved studies."


def hash_password(password):
    if len(password) < 10:
        raise ValueError("Use a password of at least 10 characters.")
    return generate_password_hash(password)


@lru_cache(maxsize=1)
def dummy_hash():
    """A hash of a random secret nobody knows, made once per process with the same method as hash_password."""

    return generate_password_hash(token_urlsafe(32))


def password_matches(user, password):
    """Every checked attempt computes exactly one scrypt hash (design B3): an unknown name is checked against the
    dummy hash and a deactivated account's real hash is checked too, so the time taken does not tell them apart."""

    matches = check_password_hash(user.password_hash if user is not None else dummy_hash(), password)
    return user is not None and user.active and matches


# ---------------------------------------------------------------------------------------------
# The wait after failed password sign-ins (design B3, ruling R4)
# ---------------------------------------------------------------------------------------------
# Per submitted user name (known and unknown names alike): the first FREE_FAILURES failures cost nothing; after
# failure number n (n > FREE_FAILURES) the next attempt for that name is checked only after
# min(2 ** (n - FREE_FAILURES), LONGEST_WAIT_SECONDS) seconds: 2, 4, 8 ... 300. An attempt inside the wait is not
# checked (HTTP 429). A success clears the name's record; a record is forgotten FORGET_AFTER_SECONDS after its last
# failure; at most MOST_NAMES names are kept (the oldest is dropped). No account is ever locked and the server never
# sleeps. The record lives in this process's memory only: a restart forgets it.
FREE_FAILURES = 3
LONGEST_WAIT_SECONDS = 300
FORGET_AFTER_SECONDS = 15 * 60
MOST_NAMES = 10_000
FAILURES = {}  # name -> (number of failures, time of the last failure); oldest last failure first
FAILURES_LOCK = threading.Lock()


def clock():
    """Seconds from a clock that never goes back (tests patch this function)."""

    return time.monotonic()


def failure_key(name):
    return name.strip()[:81]  # user names hold at most 80 characters


def forget_if_old(key, now):
    """Drop the name's record when its last failure is FORGET_AFTER_SECONDS old (call with the lock held)."""

    record = FAILURES.get(key)
    if record is not None and now - record[1] >= FORGET_AFTER_SECONDS:
        del FAILURES[key]


def wait_of(record, now):
    """Whole seconds still to wait after this record (count, time of the last failure); 0 = no wait."""

    if record is None or record[0] <= FREE_FAILURES:
        return 0
    count, last = record
    wait = min(2 ** (count - FREE_FAILURES), LONGEST_WAIT_SECONDS)
    return max(0, math.ceil(last + wait - now))


def wait_seconds(name, now):
    """Whole seconds this name must still wait before its next attempt is checked (0 = no wait)."""

    key = failure_key(name)
    with FAILURES_LOCK:
        forget_if_old(key, now)
        return wait_of(FAILURES.get(key), now)


def add_failure(key, now):
    """Count one failure for `key` (call with the lock held)."""

    count = FAILURES.pop(key, (0, now))[0]
    if len(FAILURES) >= MOST_NAMES:
        del FAILURES[next(iter(FAILURES))]  # the name whose last failure is oldest
    FAILURES[key] = (count + 1, now)  # re-inserted last, so the dict stays ordered by last failure


def record_failure(name, now):
    key = failure_key(name)
    with FAILURES_LOCK:
        forget_if_old(key, now)
        add_failure(key, now)


def start_attempt(name, now):
    """The wait still to go for this name; when there is none (0), the attempt is counted as a failure at once,
    in the same locked step, and a success clears it again (clear_failures). So attempts sent at the same moment
    are counted one after another and cannot all be checked before the wait starts (repair of security SF5)."""

    key = failure_key(name)
    with FAILURES_LOCK:
        forget_if_old(key, now)
        wait = wait_of(FAILURES.get(key), now)
        if not wait:
            add_failure(key, now)
    return wait


def clear_failures(name):
    with FAILURES_LOCK:
        FAILURES.pop(failure_key(name), None)


def clear_all_failures():
    """Forget every failure record (tests call this in setUp, so no record leaks from one test into the next)."""

    with FAILURES_LOCK:
        FAILURES.clear()


def wait_message(seconds):
    unit = "second" if seconds == 1 else "seconds"
    return f"Too many failed sign-ins with this user name. Wait {seconds} {unit}, then try again."


# ---------------------------------------------------------------------------------------------
# The session counter (design B5, ruling R4)
# ---------------------------------------------------------------------------------------------
# The sign-in cookie names the account as "<id>:<session_version>" (User.get_id). Raising the counter ends every
# copy of the cookie at once: signing out ends that account's sign-in in every browser.

def account_in_cookie(value):
    """(user id, counter) from the cookie's value, or None when it is not exactly "<digits>:<digits>" (a cookie
    written before the counter existed, or a damaged one: signed out, never an error)."""

    number, colon, counter = str(value).partition(":")
    if not colon or not all(part.isascii() and part.isdigit() and len(part) <= 10 for part in (number, counter)):
        return None
    return int(number), int(counter)


def end_every_sign_in(session, user_id):
    """Raise the account's counter by one in the database, so every existing sign-in cookie of it stops working."""

    session.execute(update(User).where(User.id == user_id).values(session_version=User.session_version + 1))


def find_user(session, username):
    return session.scalars(select(User).where(User.username == username.strip())).first()


def role_of(session, study_id, user=None):
    user = user or current_user
    if not getattr(user, "is_authenticated", False):
        return None
    return session.scalar(select(Membership.role).where(Membership.study_id == study_id,
                                                        Membership.user_id == user.id))


def only_owner(session, study_id, user):
    """Is this user the study's last owner who can sign in? (A study always keeps one active owner, or nobody
    could manage it; an owner whose account is deactivated does not count.)"""

    owners = session.scalars(select(Membership.user_id).join(User, User.id == Membership.user_id)
                             .where(Membership.study_id == study_id, Membership.role == "owner",
                                    User.active.is_(True))).all()
    return user.id in owners and len(owners) == 1


def allowed(role, needed):
    return role is not None and RANK[role] >= RANK[needed]


def csrf_token():
    if "_csrf" not in cookie:
        cookie["_csrf"] = token_urlsafe(32)
    return cookie["_csrf"]


def check_csrf():
    sent = request.form.get("_csrf", "")
    # Compared as bytes: compare_digest refuses str values that are not ASCII (security finding SF-C).
    if not sent or not hmac.compare_digest(sent.encode("utf-8"), str(cookie.get("_csrf", "")).encode("utf-8")):
        abort(400, "The form expired or did not come from this site. Reload the page and try again.")


def csrf_protected(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if request.method == "POST":
            check_csrf()
        return view(*args, **kwargs)
    return wrapped
