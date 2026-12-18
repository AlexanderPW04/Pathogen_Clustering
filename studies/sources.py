"""A study's source file: the address its owner saves, what the pages say about it (account group D, step D2a),
and one check of the file (step D2b), started by "Check the source now" or by the fetch command. Optional further
addresses, one per kind of scientific file, are read in the same check and imported with the register (step D3b).

No web code here. The address is shown whole only in the owner's settings form; everywhere else, members see only
its host. The change history keeps the host and 8 characters of the address's checksum, never the address. Logs
hold the study number and the class of an error, never the address or an error's text.
"""

import hashlib
import json
import logging
import re
import secrets
import threading
import time
from collections import namedtuple
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import func, or_, select, update

from genomics.excel_tables import WorkbookTooLarge
from genomics.file_formats import MAX_DECOMPRESSED_BYTES
from genomics.surveillance_overview import accepted_parts
from genomics.input_inspection import ROLE_LABELS, ServerBusy
from genomics.surveillance_register import text
from genomics.table_layouts import detect_wide_matrix
from studies import ingest
from studies.config import BUILD_SECONDS, FETCH_MAX_BYTES, FETCH_SECONDS
from studies.fetch import FetchRefused, TooLarge, address_problem, fetch
from studies.ingest import MAX_SOURCE, heading_problems
from studies.models import DatasetRevision, ImportBatch, Membership, Study, StudySource, User
from studies.nextstrain_build import NOT_STATED, TOO_LARGE, BuildRefused, read_build
from studies.storage import sha256

LOGGER = logging.getLogger(__name__)

READ_WHEN = ("It is read only when someone presses “Check the source now” or when the fetch command is run on the "
             "server.")
SAVED = ("The source was saved. Nothing has been read yet: press “Check the source now” on the study page, then read "
         "that batch under History.")
REMOVED = "The source was removed. Data already imported from it stay in the study."
TAKEN_OVER = "You are now the owner who keeps this source."
ARCHIVED = "The study is archived; its source is no longer read."
FORMER_OWNER = ("It is not read now: the member who saved this source is no longer an active owner of the study. An "
                "owner can save it again in Study settings.")
# The words of each stored result of a check, as the header prints them.
RESULT_WORDS = {"same": "same file as the last one accepted", "imported": "imported",
                "no-op": "read, every record was already in the study", "not-imported": "not imported",
                "unreadable": "could not be read", "error": "stopped with an error"}
# Everything a check writes; saving other values clears all of it, so nothing said about the old file stays.
CHECK_COLUMNS = ("check_started_at", "last_checked_at", "last_trigger", "last_checked_by_id", "last_result",
                 "last_message", "last_changed_at", "last_revision", "last_sha256", "refused_sha256",
                 "refused_revision", "kept")


def source_row(session, study_id, kind="register"):
    return session.scalar(select(StudySource).where(StudySource.study_id == study_id, StudySource.kind == kind))


def committed_sources(session, study_id):
    """The source systems of the study's committed batches (a near twin of one of them is refused)."""

    return set(session.scalars(select(ImportBatch.source_namespace).where(
        ImportBatch.study_id == study_id, ImportBatch.status == "committed")))


def source_from(form, allowed_hosts, known_sources, file_roles=()):
    """(values, problem) of the source form. A blank address gives (None, None): the source is removed, with its
    files. `file_roles` are the roles of the batch form's file fields: one optional address each (step D3b)."""

    address = form.get("source_address", "").strip()
    namespace = form.get("source_namespace", "").strip()
    mode = form.get("source_mode", "")
    if not address:
        return None, None
    problem = address_problem(address, allowed_hosts)
    if problem:
        return None, problem
    files = []
    for role in file_roles:
        other = form.get(f"source_file_{role}", "").strip()
        problem = other and address_problem(other, allowed_hosts)
        if problem:
            return None, f"{ROLE_LABELS[role]}: {problem}"
        if other:
            files.append({"role": role, "address": other})
    if not namespace:
        return None, "Give the source system name of the register (for example LAB-LIMS)."
    if len(namespace) > MAX_SOURCE:
        return None, f"The source system may have at most {MAX_SOURCE} characters."
    # The rules of the batch form for the name and the mode (the date and the files are checked at each import).
    today = datetime.now(timezone.utc).date().isoformat()
    problems, _ = heading_problems(namespace, "feed", mode, today, [], known_sources, withdrawal=True)
    if problems:
        return None, " ".join(problems)
    return {"address": address, "source_namespace": namespace, "mode": mode, "files": files or None}, None


def host_of(address):
    return urlsplit(address).hostname or ""


def source_summary(row):
    """A source as the change history keeps it: the host and a short checksum instead of the address."""

    if row is None:
        return {}
    address = row["address"] if isinstance(row, dict) else row.address
    namespace = row["source_namespace"] if isinstance(row, dict) else row.source_namespace
    mode = row["mode"] if isinstance(row, dict) else row.mode
    files = row.get("files") if isinstance(row, dict) else row.files
    summary = {"host": host_of(address), "address_checksum": sha256(address.encode("utf-8"))[:8],
               "source_system": namespace, "mode": mode}
    if files:  # the same for each further file: its role, host and checksum, never the address
        summary["files"] = "; ".join(f"{item['role']} at {host_of(item['address'])} "
                                     f"({sha256(item['address'].encode('utf-8'))[:8]})" for item in files)
    return summary


def forget_checks(row):
    for column in CHECK_COLUMNS:
        setattr(row, column, None)


def active_owner(session, study_id, user_id):
    """Is this member an active owner of the study? A source saved by anyone else is not read."""

    return user_id is not None and session.scalar(
        select(Membership.id).join(User, User.id == Membership.user_id)
        .where(Membership.study_id == study_id, Membership.user_id == user_id, Membership.role == "owner",
               User.active.is_(True))) is not None


def not_read_reason(session, study, row):
    """Why this saved source is not read now, or None."""

    if study.archived_at is not None:
        return ARCHIVED
    if not active_owner(session, study.id, row.updated_by_id):
        return FORMER_OWNER
    return None


def utc_text(moment):
    return f"{moment:%Y-%m-%d %H:%M} UTC"


def source_status(session, study):
    """The lines of the study header about the register source, or None without one. Seen by every member: the
    host and never the address."""

    row = source_row(session, study.id)
    if row is None:
        return None
    host = host_of(row.address)
    if row.last_checked_at is None:
        first = f"Source file at {host}: not checked yet."
    else:
        if row.last_trigger == "command":
            by = "by the fetch command"
        else:
            name = session.scalar(select(User.username).where(User.id == row.last_checked_by_id))
            by = f"by {name or 'a member'}"
        result = RESULT_WORDS.get(row.last_result, row.last_result or "not recorded")
        first = f"Source file at {host}: last checked {utc_text(row.last_checked_at)} {by}: {result}."
    if row.last_revision is not None and row.last_changed_at is not None:
        # "The last check", not "it last changed": a refused batch of this source that is repaired under History
        # makes a later revision without a check.
        first += (f" The last check that changed the study: {utc_text(row.last_changed_at)} (revision "
                  f"{row.last_revision}).")
    reason = not_read_reason(session, study, row)
    # "read": this register source is in use now; otherwise pressing could only repeat the reason. The button
    # itself follows can_check, which also counts a ticked build.
    return {"host": host, "lines": [first, reason or READ_WHEN], "problem": row.last_message or None,
            "read": reason is None}


def saved_by(session, row):
    """The settings page's line under the form: who saved the source, when, and the rule that follows from it."""

    name = session.scalar(select(User.username).where(User.id == row.updated_by_id)) or "a former member"
    return (f"Saved by {name}, {utc_text(row.updated_at)}. It is read only while this member is an active owner of "
            "the study.")


# ---------------------------------------------------------------------------------------------
# One check of a register source (step D2b): "Check the source now" and manage_studies.py fetch-source
# ---------------------------------------------------------------------------------------------

# At most one source is read at a time by this server process, taken without waiting (like KEEP_LOCK), so no
# server thread waits behind a slow host.
SOURCE_LOCK = threading.Lock()
CLAIM_TIME = timedelta(minutes=15)  # a claim left by a stopped server runs out after this
SERVER_READING = "The server is reading another source just now. Nothing was read; try again in a minute."
CHECK_RUNNING = ("A check of this source is already running, or one stopped less than 15 minutes ago. Nothing was "
                 "read.")
CHANGED_DURING = "The source was changed while it was being read. Nothing was imported."
NO_SOURCE = "This study has no source to check."
# Said by the button and the command, never on the page: a later repair under History would make it untrue there.
UNCHANGED = " The study is unchanged."
SAME = "The file at {host} is the same as the last one that was accepted, so nothing was imported."
NO_OP = "The file at {host} was read; every record in it is already in the study."
NOT_IMPORTED = "Not imported from {host}: "
NOT_TABLE = "the file could not be read as a table (CSV in UTF-8, TSV or XLSX)."
DAMAGED = f"the compressed file is damaged, or holds more than {MAX_DECOMPRESSED_BYTES // (1024 * 1024)} MB."
NO_DATE = "the register needs a Snapshot_Date column with the same date in every row (found: {found})."
FUTURE = "the register was dated {day}, which was in the future at this check."
# A validation rule of the feed only: a longer register is not imported. Importing 100,000 rows held the server
# for about seven minutes (20,000 rows: seconds), and a source file is written outside the study's membership.
# Uploads by hand are not limited by it.
FEED_MAX_ROWS = 20_000
TOO_MANY_ROWS = "the register has {rows:,} rows; a source file may have at most {most:,} rows."
# The same kind of rule for the further files (step D3b), also of the feed only: together they may hold at most this
# many rows or records in one check. A file of 400,000 pooled libraries held the server for 40 seconds and needed
# 1.4 GB; at this limit the heaviest files tried took about 5 seconds. It is above 20,000 because a table with one
# row per genome position is long: the project's own synthetic example of one has 24,000 rows.
FEED_MAX_FILE_ROWS = 50_000
TOO_MANY_FILE_ROWS = ("the files for the detailed analysis hold {rows:,} rows or records together; a source may "
                      "bring at most {most:,} in one check.")
BUSY = "The server was busy reading another upload."
FAILED = "The import failed; its batch under History says why."
STOPPED = "The check stopped with an error; History shows whether anything was imported."
OVERVIEW_UPDATED = " The overview is updated; the detailed analysis has not been run for this revision yet."

# What one check gives back: a result word, the sentence for the person or the command, the revision it made (or
# None), and for the command the import's message or a refused file's reasons.
Checked = namedtuple("Checked", "result sentence revision detail", defaults=(None, ""))


class NotImported(Exception):
    """The file was read but is not imported; `reason` completes "Not imported from {host}: "."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def utc_today():
    return datetime.now(timezone.utc).date()


def register_name(content):
    """A file name chosen from the plain bytes, never from the address (members see file names, and a share link
    can hold its secret in the path). The ending decides how the table is read."""

    if content[:2] == b"PK":
        return "register.xlsx"
    first = content.split(b"\n", 1)[0]
    return "register.tsv" if first.count(b"\t") > first.count(b",") else "register.csv"


def real_date(cell):
    """The calendar date that a Snapshot_Date cell holds, or None when it holds something else."""

    cell = re.sub(r"[ T]00:00:00$", "", cell)  # a spreadsheet's date cell
    try:
        return date.fromisoformat(cell) if ingest.ISO_DATE.match(cell) else None
    except ValueError:  # for example 2026-02-30
        return None


def register_date(content, name, saved, today):
    """The one Snapshot_Date of a register read through the feed, or NotImported.

    Validation rules of the feed channel only; uploads by hand keep today's rules:
    - the register has at most FEED_MAX_ROWS rows;
    - the Snapshot_Date column holds one real date for the whole file, in every row: a file that is read while it is
      still being written ends in a cut row without the date, and the feed has no preview where a person would see it;
    - that date is not later than tomorrow (UTC) (rule M2): one file dated far ahead would otherwise make every true
      file look older. By hand a future date stays a warning.
    The column is found as the import finds it (with the source system's saved mapping); a file whose other columns
    still need a choice goes on to the import and is refused there with a batch that can be repaired under History.
    """

    table = ingest.read_register(content, name)
    if len(table) > FEED_MAX_ROWS:
        raise NotImported(TOO_MANY_ROWS.format(rows=len(table), most=FEED_MAX_ROWS))
    matches = ingest.register_mapping(table, None, saved)["matches"]
    column = next((match["column"] for match in matches
                   if match["field"] == "Snapshot_Date" and match["status"] == "matched"), None)
    cells = [text(value) for value in table[column]] if column else []
    days = [real_date(cell) for cell in cells]  # None: a blank cell, or a value that is not a date
    real = sorted({day for day in days if day})
    found = [f"{real[0]} to {real[-1]}" if len(real) > 1 else f"{real[0]}"] if real else []  # in words
    # The first row of each kind is named as the import names rows: the heading is row 1.
    odd = next((row for row, cell in enumerate(cells, start=2) if cell and days[row - 2] is None), None)
    blank = next((row for row, cell in enumerate(cells, start=2) if not cell), None)
    if odd:
        found.append(f"a value that is not a date in row {odd}")
    if blank and (real or odd):  # a column that is blank in every row is said as "found: none"
        found.append(f"no date in row {blank}")
    if len(real) != 1 or len(found) != 1:
        raise NotImported(NO_DATE.format(found=" and ".join(found) or "none"))
    if real[0] > today + timedelta(days=1):
        raise NotImported(FUTURE.format(day=real[0]))
    return real[0].isoformat()


def file_name(role, content):
    """The name of a further file (step D3b): its role, with an ending chosen from the plain bytes, never from the
    address. The ending decides how the file is read."""

    start = content[:200].lstrip(b"\xef\xbb\xbf \t\r\n")
    for opening, ending in ((b">", ".fasta"), (b"##fileformat=VCF", ".vcf"), (b"LOCUS", ".gb"),
                            (b"##gff-version", ".gff3")):
        if start.startswith(opening):
            return role + ending
    return role + register_name(content).removeprefix("register")  # a table: .xlsx, .tsv or .csv


def file_rows(name, content):
    """About how many rows or records a further file would bring, counted from its plain bytes before anything is
    staged: the sequences of a FASTA file, else the lines. Two kinds of file bring more records than lines, so
    their lines are multiplied: a VCF by its sample columns, and a wide matrix (one row per sample, one column
    per mutation) by its mutation columns. A workbook has no lines: it is read once, as the register is. A genome
    annotation is one description of the reference, not rows of the study: it counts nothing."""

    if name in ("annotation.gb", "annotation.gff3"):
        return 0
    if name.endswith(".fasta"):
        return content.count(b">")  # every sequence starts with one
    lines = content.count(b"\n") + content.count(b"\r") - content.count(b"\r\n")  # line breaks of any kind
    if name.endswith(".vcf"):  # the widest heading line counts; its first nine columns are not samples
        headings = re.findall(rb"(?:\A|[\r\n])#CHROM[^\r\n]*", content)
        return lines * max(max((heading.count(b"\t") for heading in headings), default=0) - 8, 1)
    if name.endswith(".xlsx"):
        try:
            table = ingest.read_register(content, name)
        except (ServerBusy, WorkbookTooLarge):
            raise
        except Exception:  # noqa: BLE001 - not a table that can be counted: the import says what is wrong with it
            return 0
        lines, headings = len(table), [list(table.columns)]
    else:  # the heading of a text table is among its first lines
        separator = "\t" if name.endswith(".tsv") else ","
        first = content[:1_000_000].decode("utf-8", "replace").splitlines()[:20]
        headings = [[cell.strip('"') for cell in line.split(separator)] for line in first]
    wide = [detect_wide_matrix(cells) for cells in headings]
    return lines * max([len(layout["mutation_columns"]) for layout in wide if layout] or [1])


def files_hash(mode, namespace, fetched):
    """One checksum over what a check would import (every file: [[address, content hash], ...], the register
    first): compared with the last accepted one before anything is staged."""

    payload = [mode, namespace, fetched]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def claim_source(db, study_id):
    """Take the claim of the study's register source in one short session: (values of the check, None), or
    (None, Checked) when nothing is read."""

    with db.session() as session:
        study = session.get(Study, study_id)
        row = source_row(session, study_id) if study is not None else None
        if row is None:
            return None, Checked("none", NO_SOURCE)
        reason = not_read_reason(session, study, row)
        if reason:
            return None, Checked("not-read", reason)
        ticket = take_claim(session, row)
        if ticket is None:
            return None, Checked("busy", CHECK_RUNNING)
        newest = session.scalar(select(func.max(DatasetRevision.number))
                                .where(DatasetRevision.study_id == study_id)) or 0
        return {"id": row.id, "study_id": study_id, "ticket": ticket, "address": row.address,
                "host": host_of(row.address), "namespace": row.source_namespace, "mode": row.mode,
                "last_sha256": row.last_sha256, "refused": (row.refused_sha256, row.refused_revision),
                "last_message": row.last_message or "", "newest": newest, "files": row.files or [],
                "saved": ingest.saved_mapping(session, study_id, row.source_namespace),
                # The time of the check, not the file's hash: a file that returns to earlier values is a new batch.
                "key": f"feed-{ticket:%Y%m%d-%H%M%S}-{secrets.token_hex(4)}"}, None


def take_claim(session, row):
    """The claim of one source row: its start time is the ticket. None while another check holds it."""

    ticket = datetime.now(timezone.utc)
    taken = session.execute(update(StudySource).where(
        StudySource.id == row.id,
        or_(StudySource.check_started_at.is_(None), StudySource.check_started_at < ticket - CLAIM_TIME))
        .values(check_started_at=ticket).execution_options(synchronize_session=False)).rowcount
    return ticket if taken else None


def holds_ticket(session, claim):
    return session.scalar(select(StudySource.id).where(StudySource.id == claim["id"],
                                                       StudySource.check_started_at == claim["ticket"])) is not None


def check_register(db, store, study_id, *, trigger, user_id, allowed_hosts):
    """Read the study's register source once and import it when it changed; returns Checked.

    No database session is open while the file is fetched: with SQLite each session holds the write lock, and a
    slow host would stop every study page. Only the reason of a problem is stored on the row.
    """

    try:
        claim, refusal = claim_source(db, study_id)
    except Exception as error:  # noqa: BLE001 - for example a failing database: one sentence, not an error page
        LOGGER.warning("The source check of study %s did not start: %s", study_id, type(error).__name__)
        return Checked("error", STOPPED)
    if refusal is not None:
        return refusal
    found = {"result": "error", "message": STOPPED, "sentence": STOPPED}
    try:
        found = read_and_import(db, store, claim, trigger, user_id, allowed_hosts)
    except Exception as error:  # noqa: BLE001 - said as one sentence; the class name is logged, never the text
        LOGGER.warning("The source check of study %s stopped: %s", study_id, type(error).__name__)
    finally:
        try:
            found = settle(db, claim, trigger, user_id, found)
        except Exception as error:  # noqa: BLE001 - the result was not written; the claim runs out by itself
            LOGGER.warning("The result of the source check of study %s was not written: %s", study_id,
                           type(error).__name__)
            found = {"result": "error", "sentence": STOPPED}
    return Checked(found["result"], found["sentence"], found.get("revision"), found.get("detail", ""))


def problem(result, message, columns=None):
    return {"result": result, "message": message, "sentence": message + UNCHANGED, "columns": columns or {}}


def read_and_import(db, store, claim, trigger, user_id, allowed_hosts):
    """Fetch, compare, read the date, import: what happened, as the values settle() writes."""

    host, not_imported = claim["host"], NOT_IMPORTED.format(host=claim["host"])
    # The register, then each further file: one budget of bytes and one deadline for all of them. One file that
    # cannot be read means nothing is imported.
    deadline, read, left = time.monotonic() + FETCH_SECONDS, [], FETCH_MAX_BYTES
    for item in [{"role": "register", "address": claim["address"]}, *claim["files"]]:
        try:
            fetched = fetch(item["address"], max_bytes=left, deadline=deadline, allowed_hosts=allowed_hosts)
        except FetchRefused as refused:
            named = "" if item["role"] == "register" else f"{ROLE_LABELS[item['role']]}: "
            return problem("unreadable", named + refused.sentence)
        read.append((item, fetched))
        left -= len(fetched.content)
    digest = files_hash(claim["mode"], claim["namespace"],
                        [[item["address"], fetched.sha256] for item, fetched in read])
    if digest == claim["last_sha256"]:
        return {"result": "same", "message": "", "sentence": SAME.format(host=host)}
    if trigger == "command" and claim["refused"] == (digest, claim["newest"]):
        # The command does not stage the same refused file again at the same revision (F5); the button does.
        reasons = claim["last_message"].removeprefix(not_imported)
        return {"result": "still-refused", "message": claim["last_message"], "detail": reasons,
                "sentence": f"unchanged; still not imported: {reasons}",
                "columns": {"refused_sha256": digest, "refused_revision": claim["newest"]}}
    # Unpacked once, with the upload limit, before anything reads the bytes (read_register would unpack a .gz
    # without a limit).
    plain, unpacking, _ = ingest.decompressed([(fetched.content, item["role"]) for item, fetched in read])
    if unpacking:
        return problem("unreadable", not_imported + DAMAGED)
    content = plain[0][0]
    name = register_name(content)
    others = [(other, file_name(role, other), role) for (other, role) in plain[1:]]
    try:
        snapshot = register_date(content, name, claim["saved"], utc_today())
        rows = sum(file_rows(other_name, other) for other, other_name, _ in others)
        if rows > FEED_MAX_FILE_ROWS:  # a rule of the feed only, checked before anything is staged
            raise NotImported(TOO_MANY_FILE_ROWS.format(rows=rows, most=FEED_MAX_FILE_ROWS))
    except ServerBusy:  # first: it is a ValueError, and it is not a fault of the file
        return busy()
    except NotImported as refused:
        return problem("not-imported", not_imported + refused.reason)
    except WorkbookTooLarge as error:
        return problem("unreadable", not_imported + str(error))
    except Exception as error:  # noqa: BLE001 - any other file that is not a table, as inspect_file says
        LOGGER.info("A source file of study %s was not read as a table: %s", claim["study_id"], type(error).__name__)
        return problem("unreadable", not_imported + NOT_TABLE)
    with db.session() as session:
        if not holds_ticket(session, claim):
            return {"result": "changed", "sentence": CHANGED_DURING}
        # Looked at again after the fetch: the study may have been archived, or the member who saved the source may
        # have stopped being an active owner, while the file was read.
        reason = not_read_reason(session, session.get(Study, claim["study_id"]),
                                 session.get(StudySource, claim["id"]))
        if reason:
            return {"result": "not-read", "sentence": reason}
    try:
        _, status, message = ingest.import_batch(db, store, claim["study_id"], user_id, claim["namespace"],
                                                 claim["key"], claim["mode"], snapshot,
                                                 [(content, name, "register"), *others], channel="feed")
    except ServerBusy:
        return busy()
    if status == "committed":
        return {"result": "imported", "message": "", "detail": message,
                "sentence": f"Imported from {host}. {message}{OVERVIEW_UPDATED}", "columns": {"last_sha256": digest}}
    if status == "no-op":
        return {"result": "no-op", "message": "", "sentence": NO_OP.format(host=host),
                "columns": {"last_sha256": digest}}
    if status == "rejected":
        return problem("not-imported", not_imported + rejected_reasons(db, claim),
                       {"refused_sha256": digest, "refused_revision": claim["newest"]})
    if status == "failed":
        return problem("not-imported", FAILED)
    return {"result": "error", "message": STOPPED, "sentence": STOPPED}


def busy():
    found = problem("not-imported", BUSY)
    found["sentence"] += " You can check again later."
    return found


def rejected_reasons(db, claim):
    """The reasons of the batch this check staged and that was refused, in one line."""

    with db.session() as session:
        batch = session.scalar(select(ImportBatch).where(ImportBatch.study_id == claim["study_id"],
                                                         ImportBatch.batch_key == claim["key"]))
        summary = batch.summary or {}
        return (ingest.shortened(summary.get("problems", []) + summary.get("conflicts", []))
                or (batch.message or "").removeprefix("Not imported: "))


def settle(db, claim, trigger, user_id, found):
    """After every check: a batch this check left staged is discarded; its batch row names the host and how it was
    started; then the row gets the result, written only while it still holds this check's ticket (saving other
    values or removing the source makes a late check write nothing)."""

    with db.session() as session:
        batch = session.scalar(select(ImportBatch).where(ImportBatch.study_id == claim["study_id"],
                                                         ImportBatch.batch_key == claim["key"]))
        batch_id, status = (batch.id, batch.status) if batch is not None else (None, None)
    if status == "staged":  # for example ServerBusy inside the commit
        try:
            ingest.discard_batch(db, batch_id)
        except Exception as error:  # noqa: BLE001 - the batch stays staged; it can be discarded under History
            LOGGER.warning("A staged batch of the source check of study %s was not discarded: %s",
                           claim["study_id"], type(error).__name__)
            found = {"result": "error", "message": STOPPED, "sentence": STOPPED}
    with db.session() as session:
        values = {"check_started_at": None, "last_checked_at": datetime.now(timezone.utc), "last_trigger": trigger,
                  "last_checked_by_id": user_id, "last_result": found["result"],
                  "last_message": found.get("message", ""), "refused_sha256": None, "refused_revision": None,
                  **found.get("columns", {})}
        if found["result"] == "still-refused":
            values["last_result"] = "not-imported"
        if batch_id is not None:
            batch = session.get(ImportBatch, batch_id)
            # A new dictionary: a change made in place would not be saved.
            batch.summary = {**(batch.summary or {}), "feed": {"host": claim["host"], "trigger": trigger}}
            if batch.status == "committed":
                found["revision"] = session.scalar(select(DatasetRevision.number)
                                                   .where(DatasetRevision.id == batch.revision_id))
                values.update(last_changed_at=batch.committed_at, last_revision=found["revision"])
        if found["result"] == "not-read":  # the source stopped being read during the fetch: nothing is stored
            values = {"check_started_at": None}
        if found["result"] != "changed":
            session.execute(update(StudySource).where(StudySource.id == claim["id"],
                                                      StudySource.check_started_at == claim["ticket"])
                            .values(**values).execution_options(synchronize_session=False))
    return found


# ---------------------------------------------------------------------------------------------
# The collaborator's Nextstrain build (step D4b): read only after the owner ticked the box in the settings
# ---------------------------------------------------------------------------------------------

BUILD_ACCEPT = "application/vnd.nextstrain.dataset.main+json, application/json;q=0.9"
BUILD_STOPPED = "The check stopped with an error."
BUILD_CHANGED = "Nextstrain build: the connection was changed while the build was being read. Nothing was kept."
LABELS = ("These labels are as given by the Nextstrain build. They are not this study's typing and are not used in "
          "the composition.")
SHOWN_ROWS = 50


def build_words(kept):
    return "update date not stated" if kept["updated"] == NOT_STATED else f"updated {kept['updated']}"


def check_build(db, study_id, *, trigger, user_id, allowed_hosts):
    """Read the collaborator's build once; returns Checked (result "none" while the box is not ticked).

    Run after the register by the button and the command, with its own claim and its own BUILD_SECONDS, so a slow
    register never uses up the build's time. Only the build's row is written: no batch, specimen, revision or
    analysis. A read that fails keeps the earlier one (kept); saving other values makes a late read write nothing.
    """

    try:
        with db.session() as session:
            study = session.get(Study, study_id)
            row = source_row(session, study_id, "nextstrain") if study is not None else None
            if row is None:
                return Checked("none", "")
            reason = not_read_reason(session, study, row)
            if reason:
                return Checked("not-read", "Nextstrain build: " + reason)
            ticket = take_claim(session, row)
            if ticket is None:
                return Checked("busy", "Nextstrain build: " + CHECK_RUNNING)
            row_id, address, field = row.id, row.address, row.label_field or ""
    except Exception as error:  # noqa: BLE001 - one sentence; the class name is logged, never the text
        LOGGER.warning("The build check of study %s did not start: %s", study_id, type(error).__name__)
        return Checked("error", "Nextstrain build: " + BUILD_STOPPED)
    kept, message = None, ""
    try:  # no database session is open while the build is fetched and read
        fetched = fetch(address, max_bytes=FETCH_MAX_BYTES, deadline=time.monotonic() + BUILD_SECONDS,
                        allowed_hosts=allowed_hosts, accept=BUILD_ACCEPT)
        kept = read_build(fetched.content, field)
        result = "read"
    except TooLarge:
        result, message = "unreadable", TOO_LARGE
    except (FetchRefused, BuildRefused) as refused:
        result, message = "unreadable", refused.sentence
    except Exception as error:  # noqa: BLE001
        LOGGER.warning("The build check of study %s stopped: %s", study_id, type(error).__name__)
        result, message = "error", BUILD_STOPPED
    now = datetime.now(timezone.utc)
    values = {"check_started_at": None, "last_checked_at": now, "last_trigger": trigger,
              "last_checked_by_id": user_id, "last_result": result, "last_message": message}
    if kept is not None:
        values["kept"] = {**kept, "read_at": now.isoformat(timespec="seconds")}
    try:
        with db.session() as session:
            # Looked at again after the read, as the register's check does: the study may have been archived, or
            # the member who ticked the box may have stopped being an active owner, meanwhile. Then nothing is
            # kept and only the claim is released.
            study, row = session.get(Study, study_id), session.get(StudySource, row_id)
            reason = not_read_reason(session, study, row) if study is not None and row is not None else None
            if reason:
                values = {"check_started_at": None}
            written = session.execute(update(StudySource).where(StudySource.id == row_id,
                                                                StudySource.check_started_at == ticket)
                                      .values(**values).execution_options(synchronize_session=False)).rowcount
    except Exception as error:  # noqa: BLE001 - the claim runs out by itself
        LOGGER.warning("The result of the build check of study %s was not written: %s", study_id,
                       type(error).__name__)
        return Checked("error", "Nextstrain build: " + BUILD_STOPPED)
    if not written:
        return Checked("changed", BUILD_CHANGED)
    if reason:
        return Checked("not-read", "Nextstrain build: " + reason)
    if kept is None:
        return Checked(result, f"Nextstrain build: could not be read. {message}")
    return Checked(result, f"Nextstrain build: read; {build_words(kept)}; {len(kept['samples']):,} sample(s).")


def can_check(session, study, has_revision=True):
    """Is any source of the study read now (the register or the build)? The button is shown only then.

    The build alone counts only once the study has a revision: its box is shown with the overview, so before that
    a press would say "read" and the page would show nothing about it."""

    rows = session.scalars(select(StudySource).where(StudySource.study_id == study.id)).all()
    return any(not_read_reason(session, study, row) is None for row in rows
               if row.kind == "register" or has_revision)


def build_box(session, study, register):
    """What the study page's closed box says about the build, or None while the box is not ticked.

    The build's tip names are compared exactly, letter case included, with Representative_Sequence_ID of the usable
    genomes of the whole newest revision (the selection of studies/state.study_nextstrain), so date and site
    filters do not change it. The labels are only shown, at most 50 rows; they are never counted.
    """

    row = source_row(session, study.id, "nextstrain")
    if row is None:
        return None
    reason = not_read_reason(session, study, row)
    failed = row.last_result in ("unreadable", "error")
    if not row.kept:
        if failed:
            return {"summary": f"Nextstrain build: could not be read ({utc_text(row.last_checked_at)}).",
                    "lines": [row.last_message]}
        return {"summary": "Nextstrain build: not read yet.", "lines": [reason or READ_WHEN]}
    kept = row.kept
    labels = dict(reversed(kept["samples"]))  # a name the build holds twice: its first label
    table = register["table"]
    individual = table[table["Sample_Kind"].eq("individual")]
    usable = individual[accepted_parts(individual)["accepted"]] if len(individual) else individual
    ids = usable["Representative_Sequence_ID"]
    found = ids.isin(set(labels))
    names = sorted(set(ids[found]))
    field = row.label_field if row.label_field and not kept.get("note") else ""
    rows = [[name, labels[name]] for name in names[:SHOWN_ROWS]]
    lines = [kept["note"]] if kept.get("note") else []
    if field and rows:  # said only where a label is shown
        lines.append(LABELS)
    if reason:
        lines.append(reason)
    read_at = datetime.fromisoformat(kept["read_at"])
    head = "Nextstrain build, update date not stated" if kept["updated"] == NOT_STATED else (
        f"Nextstrain build updated {kept['updated']}")
    return {"summary": f"{head}: {int(found.sum()):,} of this study's {len(usable):,} usable genomes are in it",
            "problem": (f"The build could not be read at the last check ({utc_text(row.last_checked_at)}). "
                        f"{row.last_message}") if failed else None,
            "lines": lines, "field": field, "rows": rows,
            "more": max(len(names) - SHOWN_ROWS, 0),
            "read": (f"Read {utc_text(read_at)}. Names are compared exactly. Date and site filters do not change "
                     "this box.")}
