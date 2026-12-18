"""Study storage settings from the environment (see studies.example.env).

STUDY_DATABASE_URL   SQLAlchemy URL. Default: a persistent SQLite file, instance/studies.db (local development).
                     Shared deployment: PostgreSQL, e.g. postgresql+psycopg://user:password@host/dbname
                     (a provider's postgresql:// or postgres:// address is rewritten to that form by
                     studies/db.py). PostgreSQL was tried once on a local server (2026-12-18, see
                     docs/PERSISTENT_STUDIES.md); the repository's own tests use SQLite, and no hosted run exists.
STUDY_ARTIFACT_DIR   Durable directory for retained files (uploads, processed inputs, reports).
                     Default: instance/artifacts. In deployment it must be a persistent volume.
STUDIES_ENABLED      "false" switches persistent studies off.
SECRET_KEY           Signs login sessions; required for logins that survive a restart.
SOURCE_ALLOWED_HOSTS Optional: host names a study's source file may be read from (see settings()).
APP_VERSION          Optional: the code version recorded with every detailed analysis (see code_version).

On Render (the RENDER variable is set) studies stay off unless STUDY_DATABASE_URL, STUDY_ARTIFACT_DIR and
SECRET_KEY are all set explicitly: a service's own disk is not durable across restarts and deploys, so the
database and the files are never silently put there, and without a fixed secret every restart would end all
sign-ins. The variable names appear only here and in the server log, never on a page.
"""

import functools
import logging
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

PROJECT = Path(__file__).resolve().parent.parent
INSTANCE = PROJECT / "instance"
LOGGER = logging.getLogger(__name__)

# Limits of a saved study (stated on the batch form and the History page).
BATCH_MAX_FILES = 20  # files in one import batch
# The detailed analysis reads the study's active inputs after they were combined (one sequence file, one table
# per metadata role, one file per pooled variant table), so these limits are reached much later than the
# per-upload limits; exceeding them is a recorded, explained failure of that run.
ANALYSIS_MAX_FILES = 200
ANALYSIS_MAX_BYTES = 60 * 1024 * 1024
# A run still marked "running" after this long was interrupted (the server stopped during the analysis).
STALE_RUN_MINUTES = 120
LARGEST_ID = 2 ** 31 - 1  # the largest INTEGER key PostgreSQL stores (SQLite's limit is higher)
MAX_RETENTION_DAYS = 36_500  # the longest retention period a study records (about 100 years)
# A study's source file (studies/fetch.py): the same 10 MB as an upload by hand (app.py), and one time limit for
# every step of one read, so a slow host cannot hold a server thread.
FETCH_MAX_BYTES = 10 * 1024 * 1024
FETCH_SECONDS = 60  # the register
BUILD_SECONDS = 30  # the Nextstrain build (step D4b)

NOT_SET_UP = "Saved studies are not set up on this server."
SWITCHED_OFF = "Saved studies are switched off on this server."


def writable(folder):
    """Can this process create files in `folder` (or in its nearest existing parent)?"""

    folder = Path(folder)
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    return os.access(folder, os.W_OK)


def running_on_render():
    """Does this server run on Render? Render sets the RENDER variable on every service."""

    return bool(os.environ.get("RENDER"))


def settings():
    database_url = (os.environ.get("STUDY_DATABASE_URL") or "").strip()
    artifact_dir = (os.environ.get("STUDY_ARTIFACT_DIR") or "").strip()
    enabled, reason = True, ""
    if (os.environ.get("STUDIES_ENABLED") or "").strip().lower() in {"0", "false", "no", "off"}:
        enabled, reason = False, SWITCHED_OFF
    elif running_on_render() and not (database_url and artifact_dir and os.environ.get("SECRET_KEY")):
        enabled, reason = False, NOT_SET_UP
        LOGGER.warning("Saved studies stay off on this host until STUDY_DATABASE_URL, STUDY_ARTIFACT_DIR and "
                       "SECRET_KEY are all set (durable storage and a fixed signing key).")
    elif not (database_url and artifact_dir) and not writable(INSTANCE):
        # For example a container image whose application folder is read-only for the server's user.
        enabled, reason = False, NOT_SET_UP
        LOGGER.warning("Saved studies stay off: no storage is configured and %s is not writable.", INSTANCE)
    return {"enabled": enabled, "reason": reason,
            "database_url": database_url or f"sqlite:///{(INSTANCE / 'studies.db').as_posix()}",
            "artifact_dir": Path(artifact_dir) if artifact_dir else INSTANCE / "artifacts",
            "default_retention_days": default_retention_days(),
            # SOURCE_ALLOWED_HOSTS: the only host names a study's source file may be read from (exact names,
            # separated by commas; a host that a link redirects to must be listed too). Blank: any public host.
            "source_hosts": frozenset(name.strip().lower() for name in
                                      (os.environ.get("SOURCE_ALLOWED_HOSTS") or "").split(",") if name.strip()),
            # On a shared host the sign-in cookie travels over HTTPS only, unless explicitly switched off.
            "secure_cookie": running_on_render()
            and (os.environ.get("SESSION_COOKIE_SECURE") or "").strip().lower() not in {"0", "false", "no"}}


OFF_WORDS = {"0", "false", "no", "off"}
ON_WORDS = {"", "1", "true", "yes", "on"}


def password_sign_in():
    """PASSWORD_SIGN_IN=off (or false, no, 0) switches the password form off on a host (critique S2); on by default,
    so local use and the tests keep it. Read on every call, like settings(). Any other word leaves it on and writes
    one warning that names neither the setting nor its value (repair of security finding SF7)."""

    value = (os.environ.get("PASSWORD_SIGN_IN") or "").strip().lower()
    if value in OFF_WORDS:
        return False
    if value not in ON_WORDS:
        LOGGER.warning("Password sign-in stays on: its server setting is not one of on, off, true, false, yes, no.")
    return True


def sso_settings():
    """Google sign-in settings, read on every call like settings() (design B6 and B8; ruling (c)).

    invited_emails: the addresses of SSO_INVITED_EMAILS (separated by commas, spaces or new lines), normalized as
    studies.sso.normalize_email does. An entry that is not an e-mail address is ignored; the log says how many were
    ignored, never the addresses and never the setting's name.
    client_id, client_secret: SSO_GOOGLE_CLIENT_ID and SSO_GOOGLE_CLIENT_SECRET. redirect_base: SSO_REDIRECT_BASE
    checked by redirect_base() (None when blank or not valid).
    google: Google sign-in is on only when all three are set (saved studies must be on too: the studies pages
    answer 503 otherwise). No value and no setting name is ever shown on a page or written to the log.
    """

    from studies.sso import normalize_email  # here, not at the top: studies.sso reads these settings

    entries = [entry for entry in re.split(r"[,\s]+", os.environ.get("SSO_INVITED_EMAILS") or "") if entry]
    invited = {normalize_email(entry) for entry in entries}
    ignored = sum(1 for entry in entries if normalize_email(entry) is None)
    if ignored:
        LOGGER.warning("%s invited address(es) from the server settings were ignored: not e-mail addresses.", ignored)
    client_id = (os.environ.get("SSO_GOOGLE_CLIENT_ID") or "").strip()
    client_secret = (os.environ.get("SSO_GOOGLE_CLIENT_SECRET") or "").strip()
    written = (os.environ.get("SSO_REDIRECT_BASE") or "").strip()
    base = redirect_base(written) if written else None
    google = bool(client_id and client_secret and base)
    if written and base is None:
        LOGGER.warning("Google sign-in stays off: the public address of the site in the server settings is not "
                       "valid (it must be https, or http only for 127.0.0.1 or localhost with a port, and no path).")
    elif not google and (client_id or client_secret or written):
        # Some but not all of the three settings (repair of security finding SF6).
        LOGGER.warning("Google sign-in stays off: part of its server settings is missing.")
    return {"invited_emails": frozenset(invited - {None}), "client_id": client_id, "client_secret": client_secret,
            "redirect_base": base, "google": google}


LOCAL_HOSTS = {"127.0.0.1", "localhost"}  # the only hosts Google sign-in may use over plain http


def redirect_base(text):
    """The site's public address for Google sign-in (SSO_REDIRECT_BASE), or None when it is not valid.

    Valid: https://HOST[:PORT], or http://127.0.0.1:PORT or http://localhost:PORT only (http needs a port; [::1]
    is not accepted). No path (a single "/" is dropped), query, fragment, user name, password, space, backslash or
    "%", no empty port, no port written with leading zeros, no letter outside ASCII and no "." at the end of the
    host. The answer is lower-cased and has no "/" at the end, e.g. "https://surveillance.example.org"; a written
    default port (443 for https, 80 for http) is dropped, as browsers drop it (repair of security finding SF4).
    """

    # "%" too: a browser would decode it in the host, so the address could never match (security finding SF-B).
    # ASCII only: a browser sends a host with other letters in its encoded form, which could never match (SF-1).
    if not text.isascii() or any(character.isspace() or not character.isprintable() or character in "\\?#@[]%"
                                 for character in text):
        return None
    parts = urlsplit(text)
    if parts.netloc.endswith(":"):  # an empty port, e.g. https://example.org: (security finding SF-B)
        return None
    try:
        port = parts.port
    except ValueError:  # not a number, or larger than 65535
        return None
    if port is not None and not parts.netloc.endswith(f":{port}"):  # written as :05000; browsers send :5000 (SF-1)
        return None
    if parts.path not in ("", "/") or not parts.hostname or parts.hostname.endswith(".") or port == 0:
        return None
    local = parts.scheme == "http" and parts.hostname in LOCAL_HOSTS and port is not None
    if parts.scheme != "https" and not local:
        return None
    if port == {"https": 443, "http": 80}[parts.scheme]:
        return f"{parts.scheme}://{parts.hostname}"
    return f"{parts.scheme}://{parts.netloc.lower()}"


def default_retention_days():
    """STUDY_RETENTION_DAYS: a whole number of days (ASCII digits, 1 to MAX_RETENTION_DAYS) for new studies, or None.
    Any other value is ignored with a logged warning; reading the settings never fails because of it."""

    value = (os.environ.get("STUDY_RETENTION_DAYS") or "").strip()
    if not value:
        return None
    # The length is checked first: Python refuses to convert a number of thousands of digits.
    if value.isascii() and value.isdigit() and len(value) <= 10 and 1 <= int(value) <= MAX_RETENTION_DAYS:
        return int(value)
    LOGGER.warning("STUDY_RETENTION_DAYS=%r is ignored: give a whole number of days from 1 to %s.", value,
                   f"{MAX_RETENTION_DAYS:,}")
    return None


def code_version():
    """The code version recorded with a detailed analysis.

    A deployed image has no git checkout, so the environment is asked first: APP_VERSION (set at build or
    deploy time), then the commit variable the host provides, each used as given except that only its first 80
    characters are kept; a local checkout falls back to git (git_version).
    """

    for name in ("APP_VERSION", "RENDER_GIT_COMMIT", "SOURCE_COMMIT"):
        value = (os.environ.get(name) or "").strip()
        if value:
            return value[:80]
    return git_version()


@functools.lru_cache(maxsize=1)
def git_version():
    """The checkout's commit, with "+uncommitted" when the working tree differs from it (changed or new files),
    so a report never names a commit that did not produce it. Asked once per process; "unknown" without git.
    When the commit is known but the tree could not be checked (git failed or was too slow), "+unchecked".
    git runs with --no-optional-locks, so asking never takes the index lock of someone working in the checkout."""

    git = ["git", "--no-optional-locks"]
    try:
        commit = subprocess.run([*git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5,
                                cwd=PROJECT).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if not commit:
        return "unknown"
    try:
        status = subprocess.run([*git, "status", "--porcelain"], capture_output=True, text=True, timeout=10,
                                cwd=PROJECT)
    except (OSError, subprocess.SubprocessError):
        return commit + "+unchecked"
    if status.returncode != 0:
        return commit + "+unchecked"
    return commit + ("+uncommitted" if status.stdout.strip() else "")
