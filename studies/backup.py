"""Backup, restore, and integrity checks of a study database together with its artifact files.

A backup is one ZIP file: a consistent copy of the SQLite database (sqlite3's online backup), every artifact the
database references (stored under its key), and a manifest with row counts and checksums. Restoring needs an
empty target (a clean environment), writes the database and the files, applies any newer migrations, and checks
that every referenced file is present with the recorded checksum.

PostgreSQL deployments back up the database with pg_dump and the artifact volume with the storage provider's
snapshot or a file copy, taken together (docs/PERSISTENT_STUDIES.md); this module handles the local SQLite setup.
"""

import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from studies.db import migrate
from studies.storage import LocalArtifactStore, sha256

TABLES = ["users", "studies", "memberships", "import_batches", "dataset_revisions", "specimens", "specimen_versions",
          "sequence_records", "analysis_runs", "reports", "artifacts", "input_supersessions", "study_changes",
          "source_mappings", "external_identities", "invitations", "study_sources"]


def sqlite_path(url):
    if not url.startswith("sqlite:///"):
        raise ValueError("This command backs up the local SQLite database; for PostgreSQL use pg_dump together with a "
                         "copy of the artifact volume (see docs/PERSISTENT_STUDIES.md).")
    return Path(url[len("sqlite:///"):])


def existing_database(url):
    """The SQLite file of `url`, which must exist: opening a missing path would silently create an empty one."""

    path = sqlite_path(url)
    if not path.is_file():
        raise ValueError(f"There is no study database at {path}; nothing was read or created.")
    return path


def counts(connection):
    """Rows per table (a table that an older database does not have yet is left out)."""

    present = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in TABLES
            if table in present}


def backup(database_url, artifact_dir, output):
    """Write a backup ZIP; returns the manifest."""

    source = sqlite3.connect(existing_database(database_url))
    store = LocalArtifactStore(artifact_dir)
    with tempfile.TemporaryDirectory() as folder:
        copy_path = Path(folder) / "studies.db"
        target = sqlite3.connect(copy_path)
        source.backup(target)  # a consistent snapshot even while the application is running
        source.close()
        artifacts = target.execute("SELECT DISTINCT storage_key, sha256 FROM artifacts").fetchall()
        manifest = {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "schema": target.execute("SELECT version_num FROM alembic_version").fetchone()[0],
                    "rows": counts(target), "artifacts": [{"key": key, "sha256": digest} for key, digest in artifacts]}
        target.close()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(copy_path, "studies.db")
            for key, digest in artifacts:
                archive.writestr(f"artifacts/{key}", store.get(key, digest))  # fails loudly on a damaged file
            archive.writestr("manifest.json", json.dumps(manifest, indent=1))
    return manifest


def restore(archive_path, database_url, artifact_dir):
    """Restore a backup into an empty location; returns the integrity report."""

    database = sqlite_path(database_url)
    artifact_dir = Path(artifact_dir)
    if database.exists() or (artifact_dir.exists() and any(artifact_dir.iterdir())):
        raise ValueError("Restore into a clean location: the target database or artifact folder already has data.")
    database.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        with archive.open("studies.db") as stream, database.open("wb") as target:
            shutil.copyfileobj(stream, target)
        store = LocalArtifactStore(artifact_dir)
        for item in manifest["artifacts"]:
            content = archive.read(f"artifacts/{item['key']}")
            if sha256(content) != item["sha256"]:
                raise ValueError(f"The backup copy of {item['key']} is damaged.")
            store.put(content)
    migrate(database_url)  # a backup from an older version is brought to the current schema
    report = verify(database_url, artifact_dir)
    # Compared table by table as the backup recorded them: a backup made before a later migration added tables
    # still matches (those tables are new and empty after the upgrade).
    report["matches_manifest"] = all(report["rows"].get(table) == rows for table, rows in manifest["rows"].items())
    return report


def verify(database_url, artifact_dir):
    """Every referenced artifact present with its checksum, and committed batches tied to revisions."""

    connection = sqlite3.connect(existing_database(database_url))
    store = LocalArtifactStore(artifact_dir)
    problems = []
    for key, digest in connection.execute("SELECT DISTINCT storage_key, sha256 FROM artifacts").fetchall():
        try:
            store.get(key, digest)
        except Exception as error:  # noqa: BLE001 - every damaged or missing file is listed
            problems.append(str(error))
    unlinked = connection.execute("SELECT COUNT(*) FROM import_batches WHERE status = 'committed' AND revision_id IS "
                                  "NULL").fetchone()[0]
    if unlinked:
        problems.append(f"{unlinked} committed batch(es) have no revision.")
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "input_supersessions" in tables:  # a correction decision must point at files the database still lists
        orphans = connection.execute(
            "SELECT COUNT(*) FROM input_supersessions s WHERE NOT EXISTS (SELECT 1 FROM artifacts a WHERE a.id = "
            "s.superseded_artifact_id) OR (s.replacement_artifact_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM "
            "artifacts a WHERE a.id = s.replacement_artifact_id))").fetchone()[0]
        if orphans:
            problems.append(f"{orphans} correction decision(s) name a file that is no longer listed.")
    report = {"rows": counts(connection), "problems": problems}
    connection.close()
    return report
