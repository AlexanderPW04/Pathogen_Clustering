"""Study storage settings from the environment (see studies.example.env).

STUDY_DATABASE_URL   SQLAlchemy URL. Default: a persistent SQLite file, instance/studies.db (local development).
                     Shared deployment: PostgreSQL, e.g. postgresql+psycopg://user:password@host/dbname.
STUDY_ARTIFACT_DIR   Durable directory for retained files (uploads, processed inputs, reports).
                     Default: instance/artifacts. In deployment it must be a persistent volume.
STUDIES_ENABLED      "false" switches persistent studies off.
SECRET_KEY           Signs login sessions; required for logins that survive a restart.
APP_VERSION          Optional: the code version recorded with every detailed analysis (see code_version).

On Render (the RENDER variable is set) studies stay off unless STUDY_DATABASE_URL, STUDY_ARTIFACT_DIR and
SECRET_KEY are all set explicitly: a service's own disk is not durable across restarts and deploys, so the
database and the files are never silently put there, and without a fixed secret every restart would end all
sign-ins. The variable names appear only here and in the server log, never on a page.
"""

import functools
import logging
import os
import subprocess
from pathlib import Path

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
            # On a shared host the sign-in cookie travels over HTTPS only, unless explicitly switched off.
            "secure_cookie": running_on_render()
            and (os.environ.get("SESSION_COOKIE_SECURE") or "").strip().lower() not in {"0", "false", "no"}}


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
