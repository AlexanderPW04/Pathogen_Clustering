"""Command line for persistent studies: migrations, accounts, members, imports, analyses, backup, and restore.

Uses STUDY_DATABASE_URL and STUDY_ARTIFACT_DIR (see studies.example.env); defaults are instance/studies.db and
instance/artifacts. --database-url and --artifact-dir come BEFORE the command. Examples:

  python manage_studies.py migrate
  python manage_studies.py create-user alice            (asks for the password; never pass it on the command line)
  python manage_studies.py create-study "Arizona 2026" --owner alice [--synthetic]
  python manage_studies.py add-member 1 bob viewer   (adds bob, or changes bob's role, like the History page form)
  python manage_studies.py set-password bob             (asks for the new password; ends bob's open sign-ins)
  python manage_studies.py deactivate-user bob          (the account can no longer sign in; nothing is deleted)
  python manage_studies.py reactivate-user bob
  python manage_studies.py invite carol@example.org [--user carol]   (the first Google sign-in with this verified
                                                        address makes an account, or is linked to account carol)
  python manage_studies.py uninvite carol@example.org   (withdraws an invitation that was not used yet)
  python manage_studies.py list-invites
  python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key 2026-12-06 --snapshot 2026-12-06 \\
      register.csv [sequences.fasta metadata.csv ...] [--mode snapshot] [--role reference=ref.fasta]
  python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key fix-7 --snapshot 2026-12-08 \\
      --scientific-mode correct --note "sample 12 was re-sequenced" --role fasta=sample12.fasta
  python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key 2026-12-13 --snapshot 2026-12-13 \\
      --role register=lims_export.csv --map Specimen_ID="Lab No" --map Sample_Kind="Material"
  python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key fix-id-3 --snapshot 2026-12-10 \\
      corrected_register.csv --relabel LAB-0012 LAB-0021   (the specimen LAB-0012 keeps its history as LAB-0021)
  python manage_studies.py inputs 1                     (the scientific files in use, with the numbers --replace takes)
  python manage_studies.py import-batch 1 --user alice --source LAB-LIMS --key swap-3 --snapshot 2026-12-09 \\
      --scientific-mode replace --replace 14 --note "run 3 was contaminated" [new_run3.csv]
  python manage_studies.py analyze 1 --user alice [--revision 2]
  python manage_studies.py fetch-source 1 [--analyze]    (reads study 1's saved register source once, as "Check
                                                        the source now" does, then the Nextstrain build if an
                                                        owner ticked it, or the build alone when the study has
                                                        no register source; --all reads every saved source)
  python manage_studies.py backup backup.zip
  python manage_studies.py --database-url sqlite:///restored/studies.db --artifact-dir restored/files restore backup.zip
  python manage_studies.py verify
  python manage_studies.py retention-report             (read only: what a retention decision would concern)

import-batch and fetch-source use the same import service as the upload page (studies.ingest). A laboratory or
pipeline job may run them repeatedly; no schedule is configured by this repository.
"""

import argparse
import getpass
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select

from studies import auth
from studies.backup import backup, existing_database, restore, verify
from studies.config import LARGEST_ID, settings, sso_settings
from studies.db import Database, migrate
from genomics.surveillance_register import COLUMNS as REGISTER_FIELDS
from studies.ingest import SCIENTIFIC_ROLES, import_batch
from studies.inputs import study_state
from studies import sources
from studies.models import (SCIENTIFIC_MODES, AnalysisRun, Artifact, ImportBatch, Invitation, Membership, Study,
                            StudySource, User)
from studies.sso import normalize_email
from studies.state import interrupt_stale_runs, latest_revision, revision_by_number
from studies.storage import LocalArtifactStore


def open_database(args):
    config = settings()
    return Database(args.database_url or config["database_url"]), LocalArtifactStore(args.artifact_dir or
                                                                                      config["artifact_dir"])


def existing_user(session, name):
    user = auth.find_user(session, name)
    if user is None:
        sys.exit(f"No user named {name}.")
    return user


def active_user_id(session, name):
    """The id of an account that can sign in; a deactivated one may not own a new study or import."""

    user = existing_user(session, name)
    if not user.active:
        sys.exit(f"{name} is deactivated; reactivate the account first.")
    return user.id


def existing_study(session, study_id):
    """The study, or exit with one sentence (also for a number the database cannot hold)."""

    study = session.get(Study, study_id) if 0 < study_id <= LARGEST_ID else None
    if study is None:
        sys.exit(f"No study numbered {study_id}.")
    return study


def existing_revision(session, study_id, number):
    """Exit with one sentence when the study has no revision `number` (None = the newest, always accepted)."""

    if number is not None and (not 0 < number <= LARGEST_ID or revision_by_number(session, study_id, number) is None):
        sys.exit(f"Study {study_id} has no revision {number}.")


def new_password(username):
    """Ask for a password (never an argument: it would stay in the shell history) and return its hash."""

    try:
        return auth.hash_password(getpass.getpass(f"Password for {username}: "))
    except ValueError as error:  # too short
        sys.exit(str(error))


ONLY_OWNER = "Make another member owner first; a study always keeps at least one owner."


def uploader_id(db, study_id, name, action="import into"):
    """The user's id, or exit when the user may not import into (or analyze) the study.

    `action` names what was refused: "import into", or "start a detailed analysis of".
    """

    with db.session() as session:
        existing_study(session, study_id)
        uploader = active_user_id(session, name)
        role = auth.role_of(session, study_id, session.get(User, uploader))
        if not auth.allowed(role, "uploader"):
            sys.exit(f"{name} may not {action} study {study_id}.")
        refuse_archived(session, study_id)
        return uploader


def refuse_archived(session, study_id):
    """Exit with the web pages' sentence when the study is archived (read-only)."""

    study = session.get(Study, study_id)
    if study is not None and study.archived_at is not None:
        sys.exit(auth.ARCHIVED_REFUSAL)


def batch_files(args):
    """[(content, name[, role])] from the positional files and the --role ROLE=FILE options."""

    files = [(Path(path).read_bytes(), Path(path).name) for path in args.files]
    for item in args.role:
        role, _, path = item.partition("=")
        if role not in SCIENTIFIC_ROLES | {"register"} or not path:
            sys.exit(f"--role takes ROLE=FILE with ROLE one of: register, {', '.join(sorted(SCIENTIFIC_ROLES))}.")
        files.append((Path(path).read_bytes(), Path(path).name, role))
    return files


def register_mapping(items):
    """{field: header} from the --map FIELD=HEADER options, or None when none was given.

    Without --map the columns are matched by name and documented alias, and the mapping last confirmed for the
    source system is proposed (the command then prints which columns it read).
    """

    mapping = {}
    for item in items:
        field, _, header = item.partition("=")
        if field not in REGISTER_FIELDS or not header:
            sys.exit(f"--map takes FIELD=HEADER with FIELD one of: {', '.join(REGISTER_FIELDS)}.")
        mapping[field] = header
    return mapping or None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url")
    parser.add_argument("--artifact-dir")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate")
    command = commands.add_parser("create-user")
    command.add_argument("username")
    for name in ("set-password", "deactivate-user", "reactivate-user"):
        command = commands.add_parser(name)
        command.add_argument("username")
    command = commands.add_parser("invite")
    command.add_argument("email")
    command.add_argument("--user", help="link the first Google sign-in with this address to this existing account")
    command = commands.add_parser("uninvite")
    command.add_argument("email")
    commands.add_parser("list-invites")
    command = commands.add_parser("create-study")
    command.add_argument("name")
    command.add_argument("--owner", required=True)
    command.add_argument("--synthetic", action="store_true", help="the study holds simulated records (cannot be "
                                                                  "switched off later)")
    command = commands.add_parser("add-member")
    command.add_argument("study_id", type=int)
    command.add_argument("username")
    command.add_argument("role", choices=sorted(auth.RANK))
    command = commands.add_parser("import-batch")
    command.add_argument("study_id", type=int)
    command.add_argument("files", nargs="*", help="files recognized from their contents")
    command.add_argument("--user", required=True)
    command.add_argument("--source", required=True)
    command.add_argument("--key", required=True)
    command.add_argument("--snapshot", required=True)
    command.add_argument("--mode", choices=["delta", "snapshot"], default="delta")
    command.add_argument("--role", action="append", default=[], metavar="ROLE=FILE",
                         help="a file with its stated role, for example fasta=one_record.fasta (repeatable)")
    command.add_argument("--scientific-mode", choices=SCIENTIFIC_MODES, default="add",
                         help="what the scientific files are: new data, a correction, or a replacement")
    command.add_argument("--note", default="", help="why (required for correct and replace)")
    command.add_argument("--replace", action="append", default=[], type=int, metavar="ARTIFACT_ID",
                         help="an earlier file this batch retires as a whole (see the inputs command; repeatable)")
    command.add_argument("--reference-effect", choices=["keep", "retire"],
                         help="what happens to variant, depth and annotation files when the reference sequence changes")
    command.add_argument("--map", action="append", default=[], metavar="FIELD=HEADER",
                         help="read a register field from the column with this header, for example "
                              'Specimen_ID="Lab No" (repeatable)')
    command.add_argument("--relabel", action="append", default=[], nargs=2, metavar=("OLD_ID", "NEW_ID"),
                         help="an explicit specimen ID correction: the specimen registered as OLD_ID keeps its history "
                              "and takes NEW_ID, whose row is in this batch's register (repeatable)")
    command = commands.add_parser("inputs")
    command.add_argument("study_id", type=int)
    command.add_argument("--revision", type=int)
    command = commands.add_parser("analyze")
    command.add_argument("study_id", type=int)
    command.add_argument("--user", required=True)
    command.add_argument("--revision", type=int, help="an earlier revision (default: the newest)")
    command = commands.add_parser("fetch-source")
    which = command.add_mutually_exclusive_group(required=True)
    which.add_argument("study_id", type=int, nargs="?")
    which.add_argument("--all", action="store_true",
                       help="every study with a saved source (a register file link or a ticked Nextstrain build)")
    command.add_argument("--analyze", action="store_true",
                         help="then run the detailed analysis of the newest revision when the study has scientific "
                              "files, no analysis was ever tried on that revision, and no other analysis is running")
    command = commands.add_parser("backup")
    command.add_argument("output")
    command = commands.add_parser("restore")
    command.add_argument("archive")
    commands.add_parser("verify")
    commands.add_parser("retention-report")
    args, extra = parser.parse_known_args(argv)
    if extra and (args.command != "import-batch" or any(item.startswith("-") for item in extra)):
        parser.error("unrecognized arguments: " + " ".join(extra))
    if extra:
        args.files += extra  # files written after the options, as in the examples above
    config = settings()
    url = args.database_url or config["database_url"]
    folder = args.artifact_dir or config["artifact_dir"]

    if args.command == "migrate":
        migrate(url)
        print("The database schema is up to date.")
    elif args.command == "create-user":
        db, _ = open_database(args)
        with db.session() as session:
            if auth.find_user(session, args.username) is not None:
                sys.exit(f"A user named {args.username} already exists.")
            session.add(User(username=args.username, password_hash=new_password(args.username)))
        print(f"Created user {args.username}.")
    elif args.command in ("set-password", "deactivate-user", "reactivate-user"):
        db, _ = open_database(args)
        with db.session() as session:
            print(account_command(session, args.command, existing_user(session, args.username)))
    elif args.command in ("invite", "uninvite", "list-invites"):
        db, _ = open_database(args)
        with db.session() as session:
            print(invitation_command(session, args))
    elif args.command == "create-study":
        db, _ = open_database(args)
        with db.session() as session:
            owner = active_user_id(session, args.owner)
            study = Study(name=args.name, created_by_id=owner, retention_days=config["default_retention_days"],
                          synthetic=args.synthetic)
            session.add(study)
            session.flush()
            session.add(Membership(study_id=study.id, user_id=owner, role="owner"))
            print(f"Created study {study.id}: {args.name}" + (" (simulated records)" if args.synthetic else ""))
    elif args.command == "add-member":
        db, _ = open_database(args)
        with db.session() as session:
            existing_study(session, args.study_id)
            refuse_archived(session, args.study_id)
            user = existing_user(session, args.username)
            member = session.scalars(select(Membership).where(Membership.study_id == args.study_id,
                                                              Membership.user_id == user.id)).first()
            if member is not None and member.role == args.role:
                sys.exit(f"{args.username} is already {args.role} of study {args.study_id}.")
            if member is not None and args.role != "owner" and auth.only_owner(session, args.study_id, user):
                sys.exit(f"{args.username} is the only owner of study {args.study_id}. {ONLY_OWNER}")
            if member is None:
                session.add(Membership(study_id=args.study_id, user_id=user.id, role=args.role))
            else:
                member.role = args.role  # a role change, as the History page form does
        print(f"{args.username} is now {args.role} of study {args.study_id}.")
    elif args.command == "import-batch":
        db, store = open_database(args)
        uploader = uploader_id(db, args.study_id, args.user)
        batch_id, status, message = import_batch(
            db, store, args.study_id, uploader, args.source, args.key, args.mode, args.snapshot, batch_files(args),
            channel="cli", scientific_mode=args.scientific_mode, note=args.note, replaces=args.replace,
            reference_effect=args.reference_effect, mapping=register_mapping(args.map), relabels=args.relabel)
        print(f"Batch {batch_id}: {status}. {message}")
        return 0 if status in {"committed", "no-op"} else 1
    elif args.command == "inputs":
        db, store = open_database(args)
        with db.session() as session:
            existing_study(session, args.study_id)
            existing_revision(session, args.study_id, args.revision)
            newest = latest_revision(session, args.study_id)
            number = args.revision or (newest.number if newest else 0)
            state = study_state(session, store, args.study_id, number)
        print(f"Scientific files of study {args.study_id} at revision {number}:")
        for holder in state["holders"]:
            print(f"  artifact {holder['artifact_id']}: {holder['name']} ({holder['role']}), batch "
                  f"{holder['batch_key']}, revision {holder['revision']}, {len(holder['active'])} of "
                  f"{len(holder['index']['units'])} record(s) in use")
    elif args.command == "analyze":
        import app as web  # the web application's own analysis is run, exactly as the page's button does
        import study_views

        study_views.configure(url, folder)
        uploader = uploader_id(study_views.database(), args.study_id, args.user, "start a detailed analysis of")
        with study_views.database().session() as session:
            existing_revision(session, args.study_id, args.revision)
        with web.app.test_request_context("/"):
            status, message = study_views.run_detailed_analysis(args.study_id, uploader, args.revision)
        print(f"Detailed analysis: {status}. {message}")
        return 0 if status == "succeeded" else 1
    elif args.command == "fetch-source":
        return fetch_sources(args, url, folder)
    elif args.command == "retention-report":
        if url.startswith("sqlite:///"):
            try:
                existing_database(url)  # a report never creates an empty database
            except ValueError as error:
                sys.exit(str(error))
        db, _ = open_database(args)
        with db.session() as session:
            print("\n".join(retention_report(session)))
    elif args.command in ("backup", "restore", "verify"):
        try:
            return storage_command(args, url, folder)
        except ValueError as error:  # for example no database at that location, or not an SQLite database
            sys.exit(str(error))
    return 0


def fetch_sources(args, url, folder):
    """fetch-source: one line per source, then a total; an error of one study never stops the next. Exit status 0
    when everything was imported, unchanged or skipped as archived; 1 for any problem (busy, still refused, an
    unknown study, a failed analysis, a Nextstrain build that was not read). The total counts the source files
    and, when a build was checked, the builds."""

    db, store = Database(url), LocalArtifactStore(folder)
    try:
        return fetch_each(args, url, folder, db, store)
    finally:
        db.dispose()  # the database file is closed when the command ends


def fetch_each(args, url, folder, db, store):
    if hasattr(sys.stdout, "reconfigure"):
        # A sentence can name a value of the laboratory's file in any alphabet, and the output of a task of the
        # operating system is a file in the computer's code page: a letter it cannot hold is written as \uXXXX
        # instead of ending the command with an error before the next study.
        sys.stdout.reconfigure(errors="backslashreplace")
    with db.session() as session:
        numbers = (list(session.scalars(select(StudySource.study_id).distinct().order_by(StudySource.study_id)))
                   if args.all else [args.study_id])
    counts, problem = {"imported": 0, "unchanged": 0, "problem": 0}, False
    builds = {"read": 0, "not read": 0}
    for number in numbers:
        try:
            line, outcome = fetch_one(db, store, number)
        except Exception as error:  # noqa: BLE001 - the class only: an error's text could hold the address
            line, outcome = f"Study {number} source file: the check stopped with an error ({type(error).__name__}).", \
                "problem"
        if line:
            print(line)
        if outcome in counts:
            counts[outcome] += 1
        problem = problem or outcome not in ("imported", "unchanged", "skipped", "build")
        if outcome in counts or outcome == "build":  # the Nextstrain build after the register, if it is ticked
            try:
                line, failed = fetch_build(db, number)
            except Exception as error:  # noqa: BLE001 - the class only
                line, failed = (f"Study {number} Nextstrain build: the check stopped with an error "
                                f"({type(error).__name__})."), True
            if line:
                print(line)
                builds["not read" if failed else "read"] += 1
            problem = problem or failed
        if args.analyze and outcome in counts:
            try:
                line, failed = analyze_new_revision(url, folder, number)
            except Exception as error:  # noqa: BLE001 - one study's error never stops the next; the class only
                line, failed = (f"Study {number} detailed analysis: stopped with an error "
                                f"({type(error).__name__})."), True
            print(line)
            problem = problem or failed
    total = (f"Checked {sum(counts.values())} source(s): {counts['imported']} imported, {counts['unchanged']} "
             f"unchanged, {counts['problem']} with a problem")
    if sum(builds.values()):  # named too: after a build that was not read, the total must not read as "no problem"
        total += (f"; {sum(builds.values())} Nextstrain build(s): {builds['read']} read, {builds['not read']} not "
                  "read")
    print(total + ".")
    return 1 if problem else 0


def fetch_one(db, store, number):
    """(line, outcome) of one study's register source: imported, unchanged, problem, skipped, unknown or none."""

    with db.session() as session:
        study = session.get(Study, number) if 0 < number <= LARGEST_ID else None
        if study is None:
            return f"No study numbered {number}.", "unknown"
        register = sources.source_row(session, number) is not None
        if not register and sources.source_row(session, number, "nextstrain") is None:
            return f"Study {number} has no source to check.", "none"
        if study.archived_at is not None:
            return f"Study {number}: skipped, the study is archived.", "skipped"
    if not register:
        return None, "build"  # only the collaborator's build is read (fetch_build)
    checked = sources.check_register(db, store, number, trigger="command", user_id=None,
                                     allowed_hosts=settings()["source_hosts"])
    if checked.result == "imported":
        return f"Study {number} source file: imported as revision {checked.revision}. {checked.detail}", "imported"
    outcome = "unchanged" if checked.result in ("same", "no-op") else "problem"
    return f"Study {number} source file: {checked.sentence}", outcome


def fetch_build(db, number):
    """(line or None, failed) of the study's Nextstrain build, read after its register (account group D, D4b)."""

    checked = sources.check_build(db, number, trigger="command", user_id=None,
                                  allowed_hosts=settings()["source_hosts"])
    if checked.result == "none":
        return None, False
    return f"Study {number} {checked.sentence}", checked.result != "read"


def analyze_new_revision(url, folder, number):
    """--analyze: the detailed analysis of the study's newest revision, as the analyze command runs it, only when
    the study has scientific files, that revision has no run of any status (a failing analysis is not repeated at
    every run of this command), and no analysis of any study is running. Returns (line, failed)."""

    import app as web  # the web application's own analysis, exactly as the page's button runs it
    import study_views

    study_views.configure(url, folder)
    line = f"Study {number} detailed analysis: "
    with study_views.database().session() as session:
        current = latest_revision(session, number)
        if not study_views.can_analyze(session, number, current):
            return line + "not needed (no scientific files).", False
        if session.scalar(select(AnalysisRun.id).where(AnalysisRun.revision_id == current.id).limit(1)):
            return line + f"not needed (revision {current.number} was already tried).", False
        for study_id in set(session.scalars(select(AnalysisRun.study_id).where(AnalysisRun.status == "running"))):
            interrupt_stale_runs(session, study_id)  # a run left by a stopped server runs out
        if session.scalar(select(AnalysisRun.id).where(AnalysisRun.status == "running").limit(1)):
            return line + "not started: another analysis is running.", False
    with web.app.test_request_context("/"):
        status, message = study_views.run_detailed_analysis(number, None)
    return line + f"{status}. {message}", status != "succeeded"


def account_command(session, command, user):
    """set-password, deactivate-user, reactivate-user: change one account; returns the sentence to print.

    Each change also raises the account's session counter (design B5), so every open sign-in of it ends, including
    copies of its cookie; a command that changes nothing ("already ...; nothing changed") leaves it alone."""

    name = user.username
    if command == "set-password":
        user.password_hash = new_password(name)
        auth.end_every_sign_in(session, user.id)
        return f"The password of {name} was changed; every open sign-in of {name} has ended."
    if command == "reactivate-user":
        if user.active:
            return f"{name} is already active; nothing changed."
        user.active = True
        auth.end_every_sign_in(session, user.id)
        return f"{name} is active again and can sign in."
    if not user.active:
        return f"{name} is already deactivated; nothing changed."
    studies = session.scalars(select(Study.id).join(Membership, Membership.study_id == Study.id)
                              .where(Membership.user_id == user.id, Membership.role == "owner",
                                     Study.archived_at.is_(None)).order_by(Study.id)).all()
    alone = [str(study_id) for study_id in studies if auth.only_owner(session, study_id, user)]
    if alone:
        sys.exit(f"{name} is the only active owner of study {', '.join(alone)}. {ONLY_OWNER}")
    user.active = False
    auth.end_every_sign_in(session, user.id)
    return f"{name} is deactivated: the account can no longer sign in, and an open session ends at its next request."


def invitation_command(session, args):
    """invite, uninvite, list-invites (design B6); returns the text to print, or exits with one sentence.

    An invitation opens only the FIRST Google sign-in with that verified address. Afterwards the account is managed
    like any other: withdrawing or removing the address does not end it (deactivate-user does).
    """

    if args.command == "list-invites":
        return "\n".join(invitation_lines(session))
    email = normalize_email(args.email)
    if email is None:
        sys.exit(f"Not an e-mail address: {args.email}.")
    row = session.scalars(select(Invitation).where(Invitation.email == email)).first()
    if args.command == "invite":
        linked = active_user_id(session, args.user) if args.user else None
        if row is not None and row.used_at is not None:
            sys.exit(f"{email} was already used to sign in (account {username_of(session, row.used_by_id)}); "
                     "nothing changed.")
        if row is not None:
            sys.exit(f"{email} is already invited; nothing changed.")
        session.add(Invitation(email=email, user_id=linked))
        if linked is None:
            return f"Invited {email}: the first Google sign-in with this verified address creates an account."
        return (f"Invited {email}: the first sign-in with this verified address is linked to the existing account "
                f"{username_of(session, linked)}.")
    # uninvite: the command line may name the setting (pages and logs never do).
    also = (" It is also listed in SSO_INVITED_EMAILS on this server; remove it there."
            if email in sso_settings()["invited_emails"] else "")
    if row is None:
        sys.exit(f"{email} has no invitation made by this command.{also}")
    if row.used_at is not None:
        name = username_of(session, row.used_by_id)
        sys.exit(f"The invitation of {email} was already used (account {name}). To stop that account signing in, "
                 f"run deactivate-user {name}.{also}")
    session.delete(row)
    return f"The invitation of {email} was withdrawn.{also}"


def username_of(session, user_id):
    user = session.get(User, user_id) if user_id is not None else None
    return user.username if user is not None else "unknown"


def invitation_lines(session):
    """list-invites: one line per invitation row, then the addresses of the SSO_INVITED_EMAILS setting."""

    lines = []
    for row in session.scalars(select(Invitation).order_by(Invitation.email)):
        used = (f"used {row.used_at:%Y-%m-%d} by account {username_of(session, row.used_by_id)}"
                if row.used_at is not None else "not used yet")
        linked = f"  (linked to the existing account {username_of(session, row.user_id)})" if row.user_id else ""
        lines.append(f"{row.email}  invited {row.created_at:%Y-%m-%d}  {used}{linked}")
    listed = sorted(sso_settings()["invited_emails"])
    if listed:
        lines.append(f"Also invited by SSO_INVITED_EMAILS: {len(listed)} address(es).")
        lines += [f"  {email}" for email in listed]
    return lines or ["No invitations."]


def retention_report(session, now=None):
    """Lines of the read-only retention report: nothing is changed or deleted.

    1. Studies whose oldest committed import is older than the study's recorded retention period (in days).
    2. Batches that were never committed (staged, rejected, failed, discarded, no-op) and the files stored for them.
    Deleting anything stays a separate administrator decision, made after a backup.
    """

    now = now or datetime.now(timezone.utc)
    lines = ["Retention report (read only; nothing was changed or deleted).", "",
             "Studies past their recorded retention period (age of the oldest committed import):"]
    past = 0
    for study in session.scalars(select(Study).where(Study.retention_days.is_not(None)).order_by(Study.id)):
        oldest = session.scalar(select(func.min(ImportBatch.committed_at)).where(
            ImportBatch.study_id == study.id, ImportBatch.status == "committed"))
        if oldest is None:
            continue
        oldest = oldest if oldest.tzinfo else oldest.replace(tzinfo=timezone.utc)  # SQLite returns naive UTC
        age = (now - oldest).days
        if age > study.retention_days:
            past += 1
            lines.append(f"  study {study.id} ({study.name}): retention {study.retention_days} day(s); oldest "
                         f"committed import {oldest:%Y-%m-%d} ({age} days ago)"
                         + ("; archived" if study.archived_at else ""))
    if not past:
        lines.append("  none")
    lines += ["", "Batches never committed, with the files stored for them:"]
    batches = session.scalars(select(ImportBatch).where(ImportBatch.status != "committed")
                              .order_by(ImportBatch.study_id, ImportBatch.id)).all()
    for batch in batches:
        files = session.scalars(select(Artifact).where(Artifact.batch_id == batch.id,
                                                       Artifact.kind == "upload")).all()
        shared = sum(1 for item in files if session.scalar(
            select(func.count()).select_from(Artifact).join(ImportBatch, Artifact.batch_id == ImportBatch.id)
            .where(Artifact.sha256 == item.sha256, Artifact.study_id == item.study_id,
                   ImportBatch.status == "committed")))
        lines.append(f"  study {batch.study_id}, batch {batch.id} ({batch.batch_key}, {batch.source_namespace}): "
                     f"{batch.status} since {batch.created_at:%Y-%m-%d}; {len(files)} file(s), "
                     f"{sum(item.size for item in files):,} bytes"
                     + (f" ({shared} of them also belong to a committed batch)" if shared else ""))
    if not batches:
        lines.append("  none")
    lines += ["", "Deleting is an administrator's decision: make a backup first (manage_studies.py backup)."]
    return lines


def storage_command(args, url, folder):
    if args.command == "backup":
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
