"""Study storage settings from the environment (see studies.example.env).

STUDY_DATABASE_URL   SQLAlchemy URL. Default: a persistent SQLite file, instance/studies.db (local development).
                     Shared deployment: PostgreSQL, e.g. postgresql+psycopg://user:password@host/dbname.
STUDY_ARTIFACT_DIR   Durable directory for retained files (uploads, processed inputs, reports).
                     Default: instance/artifacts. In deployment it must be a persistent volume.
STUDIES_ENABLED      "false" switches persistent studies off.
SECRET_KEY           Signs login sessions; required for logins that survive a restart.

On Render (the RENDER variable is set) studies stay off unless STUDY_DATABASE_URL and STUDY_ARTIFACT_DIR are
set explicitly: a service's own disk is not durable across restarts and deploys, so the database and the files
are never silently put there.
"""

import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
INSTANCE = PROJECT / "instance"


def settings():
    database_url = (os.environ.get("STUDY_DATABASE_URL") or "").strip()
    artifact_dir = (os.environ.get("STUDY_ARTIFACT_DIR") or "").strip()
    enabled, reason = True, ""
    if (os.environ.get("STUDIES_ENABLED") or "").strip().lower() in {"0", "false", "no", "off"}:
        enabled, reason = False, "Persistent studies are switched off on this server (STUDIES_ENABLED=false)."
    elif os.environ.get("RENDER") and not (database_url and artifact_dir):
        enabled, reason = False, ("Persistent studies are not configured on this server: durable database and file "
                                  "storage (STUDY_DATABASE_URL, STUDY_ARTIFACT_DIR) have not been set up.")
    return {"enabled": enabled, "reason": reason,
            "database_url": database_url or f"sqlite:///{(INSTANCE / 'studies.db').as_posix()}",
            "artifact_dir": Path(artifact_dir) if artifact_dir else INSTANCE / "artifacts",
            "default_retention_days": int(os.environ["STUDY_RETENTION_DAYS"])
            if (os.environ.get("STUDY_RETENTION_DAYS") or "").strip().isdigit() else None}
