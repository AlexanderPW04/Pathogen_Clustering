"""Command line for persistent studies: migrations, accounts, members, imports, analyses, backup, and restore.

Uses STUDY_DATABASE_URL and STUDY_ARTIFACT_DIR (see studies.example.env); defaults are instance/studies.db and
instance/artifacts. Examples:

  python manage_studies.py migrate
  python manage_studies.py create-user alice            (asks for the password; never pass it on the command line)
  python manage_studies.py create-study "Arizona 2026" --owner alice
  python manage_studies.py add-member 1 bob viewer
  python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key 2026-12-06 --snapshot 2026-12-06 \\
      register.csv [sequences.fasta metadata.csv ...] [--mode snapshot]
  python manage_studies.py backup backup.zip
  python manage_studies.py restore backup.zip --database-url sqlite:///restored/studies.db --artifact-dir restored/files
  python manage_studies.py verify

import-batch is the same import service as the upload page (studies.ingest), so a laboratory or pipeline job can
call it on a schedule; such an automatic feed is not configured by this repository.
"""

import argparse
import getpass
import sys
from pathlib import Path

from studies import auth
from studies.backup import backup, restore, verify
from studies.config import settings
from studies.db import Database, migrate
from studies.ingest import import_batch
from studies.models import Membership, Study, User
from studies.storage import LocalArtifactStore


def open_database(args):
    config = settings()
    return Database(args.database_url or config["database_url"]), LocalArtifactStore(args.artifact_dir or
                                                                                      config["artifact_dir"])


def user_id(session, name):
    user = auth.find_user(session, name)
    if user is None:
        sys.exit(f"No user named {name}.")
    return user.id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url")
    parser.add_argument("--artifact-dir")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate")
    command = commands.add_parser("create-user")
    command.add_argument("username")
    command = commands.add_parser("create-study")
    command.add_argument("name")
    command.add_argument("--owner", required=True)
    command = commands.add_parser("add-member")
    command.add_argument("study_id", type=int)
    command.add_argument("username")
    command.add_argument("role", choices=sorted(auth.RANK))
    command = commands.add_parser("import-batch")
    command.add_argument("study_id", type=int)
    command.add_argument("files", nargs="+")
    command.add_argument("--user", required=True)
    command.add_argument("--source", required=True)
    command.add_argument("--key", required=True)
    command.add_argument("--snapshot", required=True)
    command.add_argument("--mode", choices=["delta", "snapshot"], default="delta")
    command = commands.add_parser("backup")
    command.add_argument("output")
    command = commands.add_parser("restore")
    command.add_argument("archive")
    commands.add_parser("verify")
    args = parser.parse_args(argv)
    config = settings()
    url = args.database_url or config["database_url"]
    folder = args.artifact_dir or config["artifact_dir"]

    if args.command == "migrate":
        migrate(url)
        print("The database schema is up to date.")
    elif args.command == "create-user":
        password = getpass.getpass(f"Password for {args.username}: ")
        db, _ = open_database(args)
        with db.session() as session:
            session.add(User(username=args.username, password_hash=auth.hash_password(password)))
        print(f"Created user {args.username}.")
    elif args.command == "create-study":
        db, _ = open_database(args)
        with db.session() as session:
            owner = user_id(session, args.owner)
            study = Study(name=args.name, created_by_id=owner, retention_days=config["default_retention_days"])
            session.add(study)
            session.flush()
            session.add(Membership(study_id=study.id, user_id=owner, role="owner"))
            print(f"Created study {study.id}: {args.name}")
    elif args.command == "add-member":
        db, _ = open_database(args)
        with db.session() as session:
            session.add(Membership(study_id=args.study_id, user_id=user_id(session, args.username), role=args.role))
        print(f"{args.username} is now {args.role} of study {args.study_id}.")
    elif args.command == "import-batch":
        db, store = open_database(args)
        with db.session() as session:
            uploader = user_id(session, args.user)
            role = auth.role_of(session, args.study_id, session.get(User, uploader))
            if not auth.allowed(role, "uploader"):
                sys.exit(f"{args.user} may not import into study {args.study_id}.")
        files = [(Path(path).read_bytes(), Path(path).name) for path in args.files]
        batch_id, status, message = import_batch(db, store, args.study_id, uploader, args.source, args.key, args.mode,
                                                 args.snapshot, files, channel="cli")
        print(f"Batch {batch_id}: {status}. {message}")
        return 0 if status in {"committed", "no-op"} else 1
    elif args.command == "backup":
        manifest = backup(url, folder, args.output)
        print(f"Backup written to {args.output}: {len(manifest['artifacts'])} file(s), rows {manifest['rows']}")
    elif args.command == "restore":
        report = restore(args.archive, url, folder)
        print(f"Restored: rows {report['rows']}; matches the backup manifest: {report['matches_manifest']}; "
              f"problems: {report['problems'] or 'none'}")
        return 0 if not report["problems"] and report["matches_manifest"] else 1
    elif args.command == "verify":
        report = verify(url, folder)
        print(f"Rows {report['rows']}; problems: {report['problems'] or 'none'}")
        return 0 if not report["problems"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
