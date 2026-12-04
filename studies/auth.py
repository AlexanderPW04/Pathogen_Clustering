"""Sign-in and permissions for persistent studies (Flask-Login).

Accounts are created by an administrator on the server (python manage_studies.py create-user); passwords are
stored as Werkzeug scrypt hashes. Each study lists its members with one role:

- viewer:   read the study, its history, reports, and files;
- uploader: also stage and commit import batches and start detailed analyses;
- owner:    also manage members and archive the study.

A random result link or a study number in a URL is never enough: every study page, import, history, report,
and file request checks the signed-in user's membership. Forms that change data carry a CSRF token.
"""

import hmac
from functools import wraps
from secrets import token_urlsafe

from flask import abort, request, session as cookie
from flask_login import LoginManager, current_user
from sqlalchemy import select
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


def password_matches(user, password):
    return user is not None and user.active and check_password_hash(user.password_hash, password)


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
    if not sent or not hmac.compare_digest(sent, cookie.get("_csrf", "")):
        abort(400, "The form expired or did not come from this site. Reload the page and try again.")


def csrf_protected(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if request.method == "POST":
            check_csrf()
        return view(*args, **kwargs)
    return wrapped
