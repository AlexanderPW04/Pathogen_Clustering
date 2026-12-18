"""Sign-in with Google for invited people (design B, steps B6 to B8; rulings R3 and (a) to (o) of the build).

The one rule this module rests on (ruling (a)): an ID token is accepted ONLY from the JSON answer of Google's token
endpoint, read over a TLS connection that `requests` verifies. Its signature is not checked, as OpenID Connect
Core 1.0, section 3.1.3.7, item 6 allows for a token received directly from the token endpoint. Never
`verify=False`, and never an ID token from anywhere else (the browser's address, a form, a cookie). Every outgoing
call uses one `requests.Session` with `trust_env = False`, `allow_redirects=False` and a timeout of 10 seconds.
No new package is used.

Who may sign in: a person is found only by (issuer, subject), never by e-mail address. A new person needs an
invitation of their verified e-mail address (manage_studies.py invite, or the SSO_INVITED_EMAILS setting). An
invitation opens only the first sign-in; afterwards the account is managed like any other (deactivate-user).

Steps: normalize_email (B6); decide, look_up, apply_decision and sign_in_with_google (B7); discovery_ok,
pkce_challenge, claims_from_id_token and check_claims (B8a: pure functions, no Flask, no network); the calls to
Google, discovery and exchange_code, and the pending sign-in kept in the visitor's session (B8b). The two routes
are in study_views.py.
"""

import base64
import binascii
import hashlib
import hmac
import json
import logging
import math
import re
import time
from collections import namedtuple
from secrets import token_urlsafe
from urllib.parse import urlencode, urlsplit

import requests
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from studies.auth import hash_password
from studies.models import ExternalIdentity, Invitation, User, utc_now

log = logging.getLogger(__name__)

LONGEST_EMAIL = 320  # characters; the length of the e-mail columns
LONGEST_USERNAME = 80  # characters; the length of users.username
LONGEST_SUBJECT = 255  # characters; the length of external_identities.subject
GOOGLE_ISSUER = "https://accounts.google.com"
GOOGLE_SHORT_ISSUER = "accounts.google.com"  # the other value of `iss` that Google documents
CLOCK_ALLOWANCE_SECONDS = 60  # difference allowed between Google's clock and this server's
OLDEST_TOKEN_SECONDS = 10 * 60  # an ID token issued longer ago than this is refused
LONGEST_TOKEN = 16_384  # characters; Google's ID tokens are about 1,000

# The refusal sentences of the design's table (B7). Rules 3 and 9 share one sentence (ruling (g)), so a refusal
# does not tell whether the address is invited. No refusal names an account or an address.
NOT_ALLOWED = ("This Google account cannot be used to sign in here. Only invited people whose e-mail address Google "
               "has confirmed can sign in. Ask the server administrator.")
SWITCHED_OFF = "This account is switched off. Ask the server administrator."
NAME_TAKEN = ("An account with this e-mail address as its user name already exists. Ask the server administrator "
              "to link it to your Google sign-in.")
TOO_LONG = ("This e-mail address is longer than this server allows for an account name. Ask the server "
            "administrator.")

# What decide() answers: action is "sign_in", "link", "create" or "refuse"; message is set only for "refuse".
Decision = namedtuple("Decision", "action user_id username message")
# An unused invitation row: linked_user_id is the account named by `invite --user` (or None); linked_active
# says whether that account is active.
Invited = namedtuple("Invited", "linked_user_id linked_active")


def normalize_email(text):
    """The address trimmed and lower-cased, or None when `text` is not one e-mail address.

    Valid only with exactly one "@", a non-empty part on each side, no space or control character, and at most
    320 characters. Nothing else is rewritten (dots in a Gmail address are kept, for example).
    """

    if not isinstance(text, str):
        return None
    address = text.strip().lower()
    local, at, domain = address.partition("@")
    if not at or not local or not domain or "@" in domain or len(address) > LONGEST_EMAIL:
        return None
    if any(character.isspace() or not character.isprintable() for character in address):
        return None
    return address


# ---------------------------------------------------------------------------------------------
# Step B7: who may sign in with Google
# ---------------------------------------------------------------------------------------------

def email_is_verified(value):
    """Google confirmed the address only when email_verified is the boolean True or the exact string "true"
    (critique S4: a truthiness test would also accept "false", "False", 1 and "yes")."""

    return value is True or value == "true"


def refuse(message):
    return Decision("refuse", None, None, message)


def decide(identity_user, email, email_verified, invitation, invited_by_setting, name_taken):
    """Decide one Google sign-in from facts the caller looked up (design B7). No database, no Flask.

    identity_user: the account linked to this (issuer, subject), or None (read: id, username, active).
    invitation: Invited(...) for the unused invitation row of the address, or None.
    invited_by_setting: the address is listed in SSO_INVITED_EMAILS. name_taken: an account already has the
    address as its user name. The rules are tried in the order of the design's table; the first match wins.
    Never a merge by e-mail: an account is found only by (issuer, subject) or by the administrator's
    `invite --user` link.
    """

    # Rules 1 and 2: a known identity signs in without checking the invitation or the e-mail again.
    if identity_user is not None:
        if identity_user.active:
            return Decision("sign_in", identity_user.id, identity_user.username, None)
        return refuse(SWITCHED_OFF)
    # Rule 3: a new identity needs an address that Google has confirmed.
    address = normalize_email(email)
    if address is None or not email_is_verified(email_verified):
        return refuse(NOT_ALLOWED)
    # Rules 4 and 5: the administrator linked this invitation to an existing account.
    if invitation is not None and invitation.linked_user_id is not None:
        if invitation.linked_active:
            return Decision("link", invitation.linked_user_id, None, None)
        return refuse(SWITCHED_OFF)
    # Rules 6, 7 and 8: an invited address becomes the user name of a new account.
    if invitation is not None or invited_by_setting:
        if name_taken:
            return refuse(NAME_TAKEN)
        if len(address) > LONGEST_USERNAME:
            return refuse(TOO_LONG)
        return Decision("create", None, address, None)
    # Rule 9: anyone else (the same sentence as rule 3).
    return refuse(NOT_ALLOWED)


def look_up(session, issuer, subject, email):
    """The facts decide() needs, read from the database: identity_user, invitation and name_taken."""

    identity = session.scalars(select(ExternalIdentity).where(ExternalIdentity.issuer == issuer,
                                                              ExternalIdentity.subject == subject)).one_or_none()
    identity_user = session.get(User, identity.user_id) if identity is not None else None
    address = normalize_email(email)
    if address is None:
        return {"identity_user": identity_user, "invitation": None, "name_taken": False}
    row = session.scalars(select(Invitation).where(Invitation.email == address,
                                                   Invitation.used_at.is_(None))).one_or_none()
    invitation = None
    if row is not None:
        linked = session.get(User, row.user_id) if row.user_id is not None else None
        invitation = Invited(row.user_id, bool(linked is not None and linked.active))
    # A user name that differs only in upper and lower case counts as taken (stricter than an exact match).
    name_taken = session.scalar(select(User.id).where(func.lower(User.username) == address)) is not None
    return {"identity_user": identity_user, "invitation": invitation, "name_taken": name_taken}


class AddressTaken(Exception):
    """Another sign-in used the same invitation first (raised inside the transaction, so it rolls back)."""


def mark_invitation_used(session, address, user_id, now, required):
    """Mark the unused invitation of `address` as used by `user_id`. The UPDATE matches only an unused row, so two
    sign-ins at once cannot both use it; `required` (a link) means the row must still be unused."""

    result = session.execute(update(Invitation).where(Invitation.email == address, Invitation.used_at.is_(None))
                             .values(used_at=now, used_by_id=user_id))
    if required and result.rowcount != 1:
        raise AddressTaken()


def apply_decision(session, decision, issuer, subject, email):
    """Do the writes of a decision inside the caller's one transaction; return the account's id (None: refused).

    create: a new account named by the address, whose password hash is the scrypt hash of a random secret nobody
    sees (so it can never sign in by password), plus its identity, and the invitation row (if any) marked used.
    link: the identity added to the administrator's chosen account and the invitation marked used.
    sign_in: the identity's last sign-in time and last seen address.
    """

    now, address = utc_now(), normalize_email(email)
    if decision.action == "refuse":
        return None
    if decision.action == "sign_in":
        identity = session.scalars(select(ExternalIdentity).where(ExternalIdentity.issuer == issuer,
                                                                  ExternalIdentity.subject == subject)).one()
        identity.last_sign_in_at, identity.email = now, address
        return decision.user_id
    if decision.action == "create":
        user = User(username=decision.username, password_hash=hash_password(token_urlsafe(32)))
        session.add(user)
        session.flush()  # the unique user name is checked here
        user_id = user.id
        mark_invitation_used(session, address, user_id, now, required=False)
    else:  # link
        user_id = decision.user_id
        mark_invitation_used(session, address, user_id, now, required=True)
    session.add(ExternalIdentity(user_id=user_id, issuer=issuer, subject=subject, email=address,
                                 last_sign_in_at=now))
    session.flush()  # the unique (issuer, subject) is checked here
    return user_id


def sign_in_with_google(db, issuer, subject, email, email_verified, invited_emails):
    """Look up, decide and apply one Google sign-in in one transaction; returns the Decision with the account id.

    Two sign-ins at once (critique S9): if the writes clash with another sign-in, nothing of this one is kept and
    it is answered again. When the other sign-in made this (issuer, subject), it is answered as rule 1 or 2 (a
    sign-in); when it took the user name or the invitation, with rule 6's sentence. Never a 500.
    """

    try:
        with db.session() as session:
            facts = look_up(session, issuer, subject, email)
            invited_by_setting = normalize_email(email) in invited_emails
            decision = decide(facts["identity_user"], email, email_verified, facts["invitation"],
                              invited_by_setting, facts["name_taken"])
            user_id = apply_decision(session, decision, issuer, subject, email)
            return decision._replace(user_id=user_id)
    except (IntegrityError, AddressTaken):
        # The transaction was rolled back; answer from what the other sign-in wrote. No value is logged.
        log.warning("A Google sign-in clashed with another sign-in at the same moment; it was answered again.")
    with db.session() as session:
        identity_user = look_up(session, issuer, subject, email)["identity_user"]
        if identity_user is None:
            return refuse(NAME_TAKEN)
        decision = decide(identity_user, email, email_verified, None, False, False)  # rule 1 or rule 2
        return decision._replace(user_id=apply_decision(session, decision, issuer, subject, email))


# ---------------------------------------------------------------------------------------------
# Step B8a (critique S5): the checks of the discovery document, PKCE and the ID token
# Each returns (True, "") when every check passes, or (False, name of the first failed check); the name goes to
# the log, never a value of the document or the token.
# ---------------------------------------------------------------------------------------------

def is_https_address(value):
    if not isinstance(value, str):
        return False
    parts = urlsplit(value)
    return parts.scheme == "https" and bool(parts.hostname)


def discovery_ok(document, issuer):
    """The provider's discovery document: its issuer is the configured one, both endpoints are https and S256
    PKCE is supported."""

    if not isinstance(document, dict):
        return False, "document"
    if document.get("issuer") != issuer:
        return False, "issuer"
    for name in ("authorization_endpoint", "token_endpoint"):
        if not is_https_address(document.get(name)):
            return False, name
    methods = document.get("code_challenge_methods_supported")
    if not isinstance(methods, list) or "S256" not in methods:
        return False, "code_challenge_methods"
    return True, ""


def pkce_challenge(verifier):
    """The S256 PKCE challenge: BASE64URL(SHA256(verifier)) without "=" padding (RFC 7636, section 4.2)."""

    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


TOKEN_PART = re.compile(r"[A-Za-z0-9_-]+")  # one base64url part of a token, without padding


def claims_from_id_token(token):
    """The claims (the middle part) of an ID token, or (None, "token") when it is not a well-formed token.

    The signature part is not checked (ruling (a)): call this only on the token from the token endpoint's answer.
    Never raises.
    """

    if not isinstance(token, str) or len(token) > LONGEST_TOKEN:
        return None, "token"
    parts = token.split(".")
    if len(parts) != 3 or not all(TOKEN_PART.fullmatch(part) for part in parts):
        return None, "token"
    middle = parts[1]
    try:
        claims = json.loads(base64.urlsafe_b64decode(middle + "=" * (-len(middle) % 4)).decode("utf-8"))
    except (binascii.Error, ValueError, RecursionError):  # bad base64, bad UTF-8, bad or too deeply nested JSON
        return None, "token"
    if not isinstance(claims, dict):
        return None, "token"
    return claims, ""


def is_time(value):
    """A number of seconds (int or float, not a bool, not NaN or infinite, not an integer too large for a float)."""

    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # JSON can carry an integer of any length
        return False


def is_utf8_text(value):
    """A string that can be encoded as UTF-8 (JSON can carry a lone surrogate, which cannot be compared or stored)."""

    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def check_claims(claims, expected, now):
    """Check an ID token's claims against expected = {"issuer", "client_id", "nonce"} at `now` (seconds since
    1970, UTC). The checks of OpenID Connect Core 1.0, section 3.1.3.7, in this order: iss, aud, azp, exp, iat,
    nonce, sub."""

    if not isinstance(claims, dict):
        return False, "claims"
    issuer, client_id = expected["issuer"], expected["client_id"]
    allowed_issuers = {issuer, GOOGLE_SHORT_ISSUER} if issuer == GOOGLE_ISSUER else {issuer}
    if not isinstance(claims.get("iss"), str) or claims["iss"] not in allowed_issuers:
        return False, "iss"
    # aud is the client ID, or a list holding exactly the client ID and nothing else.
    if claims.get("aud") != client_id and claims.get("aud") != [client_id]:
        return False, "aud"
    if "azp" in claims and claims["azp"] != client_id:
        return False, "azp"
    expiry, issued = claims.get("exp"), claims.get("iat")
    if not is_time(expiry) or expiry + CLOCK_ALLOWANCE_SECONDS <= now:
        return False, "exp"
    if not is_time(issued) or issued > now + CLOCK_ALLOWANCE_SECONDS or issued < now - OLDEST_TOKEN_SECONDS:
        return False, "iat"
    nonce = claims.get("nonce")
    if not is_utf8_text(nonce) or not nonce or not hmac.compare_digest(nonce.encode("utf-8"),
                                                                       expected["nonce"].encode("utf-8")):
        return False, "nonce"
    subject = claims.get("sub")
    if not is_utf8_text(subject) or not 1 <= len(subject) <= LONGEST_SUBJECT:
        return False, "sub"
    return True, ""


# ---------------------------------------------------------------------------------------------
# Step B8b: the calls to Google and the pending sign-in (the routes are in study_views.py)
# ---------------------------------------------------------------------------------------------

TIMEOUT_SECONDS = 10  # for each call to Google
DISCOVERY_SECONDS = 60 * 60  # a discovery document that passed its checks is kept this long
PENDING_SECONDS = 10 * 60  # a sign-in must come back from Google within this time
CALLBACK_PATH = "/studies/sso/google/callback"  # added to SSO_REDIRECT_BASE, never to the request's own host

# The one HTTP session for every call to Google (ruling (a), critique S9). trust_env = False: proxy settings,
# REQUESTS_CA_BUNDLE and .netrc from the environment cannot change whom it trusts. Its default verify=True checks
# Google's certificate; nothing here ever turns that off. The tests replace HTTP with a fake.
HTTP = requests.Session()
HTTP.trust_env = False
DISCOVERY = {"document": None, "read_at": 0.0}  # the last good discovery document and when it was read


class GoogleUnavailable(Exception):
    """Google could not be reached or gave no usable answer (the page answers 502). args[0] names the check for
    the log; it never holds a value from Google's answer."""


class AnswerRefused(Exception):
    """Google's ID token failed a check (the page answers 400). args[0] names the check, never a value."""


def seconds_now():
    """Seconds since 1970 (UTC). One function, so the tests can move the clock."""

    return time.time()


def forget_discovery():
    DISCOVERY.update(document=None, read_at=0.0)


def answer_json(response, name):
    """The JSON of a 200 answer; anything else (a redirect, an error, text that is not JSON) raises."""

    if response.status_code != 200:
        raise GoogleUnavailable(f"{name} status")
    try:
        return response.json()
    except (ValueError, RecursionError):  # not JSON, or JSON nested too deeply to read (security finding SF-A)
        raise GoogleUnavailable(f"{name} json") from None


def discovery():
    """Google's discovery document, read again after an hour; a document that fails a check is never kept."""

    if DISCOVERY["document"] is not None and time.monotonic() - DISCOVERY["read_at"] < DISCOVERY_SECONDS:
        return DISCOVERY["document"]
    try:
        response = HTTP.get(GOOGLE_ISSUER + "/.well-known/openid-configuration", timeout=TIMEOUT_SECONDS,
                            allow_redirects=False)
    except requests.RequestException:
        raise GoogleUnavailable("discovery request") from None
    document = answer_json(response, "discovery")
    ok, failed = discovery_ok(document, GOOGLE_ISSUER)
    if not ok:
        raise GoogleUnavailable(f"discovery {failed}")
    DISCOVERY.update(document=document, read_at=time.monotonic())
    return document


def new_pending(provider, next_page):
    """What the visitor's session keeps between the start and the callback: one pending sign-in per browser."""

    return {"provider": provider, "state": token_urlsafe(32), "nonce": token_urlsafe(32),
            "verifier": token_urlsafe(32), "next": next_page, "started": seconds_now()}


def authorization_address(document, settings, pending):
    """Where the start sends the browser: Google's authorization endpoint with the code flow, PKCE (S256), the
    state and the nonce. Only the openid and email scopes; no response_mode (the answer comes back as a query)."""

    query = urlencode({"response_type": "code", "client_id": settings["client_id"], "scope": "openid email",
                       "redirect_uri": settings["redirect_base"] + CALLBACK_PATH, "state": pending["state"],
                       "nonce": pending["nonce"], "code_challenge": pkce_challenge(pending["verifier"]),
                       "code_challenge_method": "S256"})
    endpoint = document["authorization_endpoint"]
    return endpoint + ("&" if "?" in endpoint else "?") + query


def pending_ok(pending, provider, state, now):
    """The callback belongs to this browser's pending sign-in: the same provider, the same state (compared in
    constant time) and started at most 10 minutes ago."""

    if not isinstance(pending, dict) or pending.get("provider") != provider:
        return False
    if not all(isinstance(pending.get(name), str) for name in ("state", "nonce", "verifier", "next")):
        return False
    if not isinstance(state, str) or not hmac.compare_digest(pending["state"].encode("utf-8"),
                                                             state.encode("utf-8")):
        return False
    started = pending.get("started")
    return is_time(started) and 0 <= now - started <= PENDING_SECONDS


def exchange_code(document, settings, code, verifier, nonce):
    """Exchange the authorization code for Google's answer and check its ID token; returns the checked claims.

    THE ONLY PLACE AN ID TOKEN IS ACCEPTED (ruling (a)): it is read only from the token endpoint's JSON answer,
    received over the verified TLS connection of HTTP, never from the browser. Raises GoogleUnavailable (no usable
    answer) or AnswerRefused (a failed check); neither carries a value of the answer.
    """

    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": settings["redirect_base"] + CALLBACK_PATH,
            "client_id": settings["client_id"], "client_secret": settings["client_secret"], "code_verifier": verifier}
    try:
        response = HTTP.post(document["token_endpoint"], data=data, timeout=TIMEOUT_SECONDS, allow_redirects=False)
    except requests.RequestException:
        raise GoogleUnavailable("token request") from None
    answer = answer_json(response, "token")
    token = answer.get("id_token") if isinstance(answer, dict) else None
    if not isinstance(token, str) or not token:
        raise GoogleUnavailable("id_token")
    claims, failed = claims_from_id_token(token)
    if claims is None:
        raise AnswerRefused(failed)
    expected = {"issuer": GOOGLE_ISSUER, "client_id": settings["client_id"], "nonce": nonce}
    ok, failed = check_claims(claims, expected, seconds_now())
    if not ok:
        raise AnswerRefused(failed)
    return claims
