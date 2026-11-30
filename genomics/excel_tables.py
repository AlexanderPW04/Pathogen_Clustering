"""Read Excel workbooks as plain text tables, without guessing silently.

Published workbooks rarely start with a clean table: the Fontenele et al.
(2021) Supplementary Table 2 has a title row above its headers, and its
Table 3 has two. This module streams one worksheet in a single pass (no second
parse, little memory), finds the header row by counting recognized column
names, and returns every cell as text, exactly as pandas would have shown it,
so nothing is converted or guessed.

When several worksheets look like data, nothing is chosen for the user: the
review page asks which one to use.
"""

import hashlib
import os
import zipfile
from collections import OrderedDict
from copy import deepcopy
from threading import Lock
from time import monotonic
from datetime import date, datetime, time

import openpyxl
import pandas as pd

from genomics.column_detection import DUPLICATE_SUFFIX, ROLE_FIELDS, header_base, squash

HEADER_SCAN_ROWS = 15
PREVIEW_SHEET_ROWS = 40
MIN_DATA_HEADERS = 3  # recognized headers that make a worksheet "look like data"
KNOWN_HEADERS = {alias for fields in ROLE_FIELDS.values() for spec in fields for alias in spec["aliases"]}


def max_cells():
    """Largest worksheet accepted (cells); larger tables would not fit on a small server."""

    return int(os.getenv("MAX_WORKSHEET_CELLS", "4000000"))


class WorkbookTooLarge(ValueError):
    """The worksheet is larger than this server can process safely."""


def cell_text(value):
    """One cell as text: blanks stay blank, and whole-number floats lose their '.0'."""

    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (datetime, date, time)):
        return str(value)
    return str(value)


def header_score(cells):
    """How many cells of a row are recognized column names."""

    return sum(squash(cell) in KNOWN_HEADERS for cell in cells if cell)


def find_header_row(rows):
    """Index of the row with the most recognized headers (the first row when none match)."""

    best_index, best_score = 0, 0
    for index, cells in enumerate(rows[:HEADER_SCAN_ROWS]):
        score = header_score(cells)
        if score > best_score:
            best_index, best_score = index, score
    return best_index


def locate_header(head, chosen=None):
    """The user's header row (0-based) when given and present, else the detected one."""

    if chosen is not None:
        if chosen >= len(head):
            raise ValueError(f"The worksheet has only {len(head)} rows, so row {chosen + 1} cannot be the header.")
        return chosen
    return find_header_row([[cell.strip() for cell in row] for row in head])


MAX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024  # a whole workbook, once unzipped
MAX_SHARED_STRINGS_BYTES = 32 * 1024 * 1024  # loaded into memory in full when a workbook opens


def check_workbook_archive(path):
    """Refuse a workbook whose parts would expand beyond what this server can hold (final audit S2).

    An XLSX file is a zip archive. openpyxl reads the whole shared-strings part into memory as soon
    as the workbook opens, so a small upload can otherwise expand to hundreds of megabytes. Sizes are
    read from the archive's directory, before anything is decompressed. A file that is not a zip
    archive is left to openpyxl, which reports it as an invalid workbook.
    """

    try:
        with zipfile.ZipFile(path) as archive:
            parts = archive.infolist()
    except (zipfile.BadZipFile, OSError):
        return
    total = sum(part.file_size for part in parts)
    shared = sum(part.file_size for part in parts if part.filename.lower().endswith("sharedstrings.xml"))
    if total > MAX_UNCOMPRESSED_BYTES or shared > MAX_SHARED_STRINGS_BYTES:
        raise WorkbookTooLarge(
            f"This workbook expands to {total / 1024 / 1024:,.0f} MB when opened (text part "
            f"{shared / 1024 / 1024:,.0f} MB), more than this server can process safely. Save the table "
            "as CSV, split it into smaller files, or run the analysis locally.")


def open_workbook(path):
    check_workbook_archive(path)
    return openpyxl.load_workbook(path, read_only=True, data_only=True)


def stored_rows(worksheet, **options):
    """Rows of a worksheet, padded to its stated width as before.

    A worksheet states its own size (its dimension tag), and openpyxl pads every row to it. A
    two-row sheet that claims all 17 billion cells would be padded cell by cell, so a claimed size
    above the cell limit is ignored and the rows are read as stored (final audit S1).
    """

    rows, columns = worksheet.max_row or 0, worksheet.max_column or 0
    if rows * columns > max_cells():
        worksheet.reset_dimensions()
    return worksheet.iter_rows(values_only=True, **options)


def describe_sheets(path):
    """[{name, header_row, score, headers}] from the first rows of every visible worksheet."""

    workbook = open_workbook(path)
    try:
        sheets = []
        for sheet in workbook.worksheets:
            if sheet.sheet_state != "visible":
                continue
            rows = []
            for values in stored_rows(sheet, max_row=PREVIEW_SHEET_ROWS):
                rows.append([cell_text(value).strip() for value in values])
            header_row = find_header_row(rows)
            headers = [cell for cell in rows[header_row] if cell] if rows else []
            sheets.append({"name": sheet.title, "header_row": header_row, "headers": headers,
                           "score": header_score(headers), "empty": not any(any(row) for row in rows)})
        return sheets
    finally:
        workbook.close()


def best_sheet(sheets):
    """The worksheet with the most recognized headers (ties: the first)."""

    usable = [sheet for sheet in sheets if not sheet["empty"]] or sheets
    return max(usable, key=lambda sheet: sheet["score"])["name"] if usable else None


def data_sheets(sheets):
    """Worksheets that look like data tables; more than one means the user must choose."""

    return [sheet for sheet in sheets if sheet["score"] >= MIN_DATA_HEADERS]


def unique_headers(cells):
    """Blank headers get 'Unnamed: n'; every copy of a repeated header gets its column number.

    Audit F-22: pandas would keep the first 'AF' and rename the second 'AF.1',
    which no field matches, so the second column was silently ignored. Here
    both become 'AF (column 4)' and 'AF (column 9)': still recognized as AF,
    so the review page asks which one to use.
    """

    cells = [("" if cell is None else str(cell).strip()) for cell in cells]
    names = [cell or f"Unnamed: {index}" for index, cell in enumerate(cells)]
    counts = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    return [f"{name} (column {index + 1})" if counts[name] > 1 else name for index, name in enumerate(names)]


def repeated_headers(columns, names=None):
    """{header: [column numbers]} for repeated headers (only those in `names`, compared case-insensitively)."""

    wanted = None if names is None else {str(name).casefold() for name in names}
    found = {}
    for column in columns:
        column = str(column)
        if DUPLICATE_SUFFIX.search(column):
            base = header_base(column)
            if wanted is None or base.casefold() in wanted:
                found.setdefault(base, []).append(int(column.rsplit("column ", 1)[1].rstrip(")")))
    return found


def repeated_header_problem(columns, names, what):
    """A plain sentence when a column the loader needs appears more than once; None otherwise."""

    found = repeated_headers(columns, names)
    if not found:
        return None
    items = "; ".join(f"'{base}' in columns {', '.join(map(str, numbers))}" for base, numbers in found.items())
    return (f"The {what} has repeated column headers that the analysis needs ({items}). The values are not "
            "merged and no copy is chosen automatically: rename or remove the extra column(s), or upload the "
            "file on the website, where you can choose which column to use.")


# Parsed worksheets, reused while the same unchanged file is read again (the review reads an upload
# several times and the run once more). Bounded: a few entries, a size cap, and a short lifetime.
SHEET_CACHE = OrderedDict()
SHEET_CACHE_LOCK = Lock()
SHEET_CACHE_ENTRIES = 2
SHEET_CACHE_MAX_CELLS = 3_000_000
SHEET_CACHE_SECONDS = 600


def file_identity(path):
    """The file's SHA-256: the same bytes match wherever the upload was copied; changed bytes never match."""

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_sheet(path, sheet=None, nrows=None, header_row=None):
    """`read_worksheet`, reusing an earlier parse of the same unchanged file (a copy is returned)."""

    key = (file_identity(path), sheet, nrows, header_row, max_cells())
    now = monotonic()
    with SHEET_CACHE_LOCK:
        for stale in [name for name, (stored, _) in SHEET_CACHE.items() if now - stored > SHEET_CACHE_SECONDS]:
            del SHEET_CACHE[stale]
        cached = SHEET_CACHE.get(key)
        if cached is not None:
            SHEET_CACHE.move_to_end(key)
    if cached is not None:
        return copy_table(cached[1])
    table = read_worksheet(path, sheet, nrows, header_row)
    if table.size <= SHEET_CACHE_MAX_CELLS:
        with SHEET_CACHE_LOCK:
            SHEET_CACHE[key] = (now, copy_table(table))
            while len(SHEET_CACHE) > SHEET_CACHE_ENTRIES:
                SHEET_CACHE.popitem(last=False)
    return table


def copy_table(table):
    """A copy whose cells and attrs can be changed without touching the cached parse."""

    copied = table.copy()
    copied.attrs = deepcopy(table.attrs)
    return copied


def clear_sheet_cache():
    with SHEET_CACHE_LOCK:
        SHEET_CACHE.clear()


def read_worksheet(path, sheet=None, nrows=None, header_row=None):
    """One worksheet as a text DataFrame; attrs say which sheet and header row were used.

    Fully blank rows are skipped: they are spacing, not records. `header_row`
    (0-based) is the user's choice of header row; without it the row with the
    most recognized column names in the first rows is used.
    """

    workbook = open_workbook(path)
    try:
        if sheet is None:
            sheet = best_sheet(describe_sheets(path))
        if sheet not in workbook.sheetnames:
            raise ValueError(f"The workbook has no worksheet named '{sheet}'.")
        limit = max_cells()
        chosen, header_row = header_row, None
        scan = HEADER_SCAN_ROWS if chosen is None else max(HEADER_SCAN_ROWS, chosen + 1)
        head, records, width = [], [], 0
        preamble = []
        scanned = 0
        for values in stored_rows(workbook[sheet]):
            scanned += 1
            if scanned > limit:  # blank rows cost time too, even though none is kept
                raise WorkbookTooLarge(
                    f"Worksheet '{sheet}' has more than {limit:,} rows, more than this server can process "
                    "safely. Split it into smaller files, or run the analysis locally.")
            cells = [cell_text(value) for value in values]
            if header_row is None and len(head) < scan:
                head.append(cells)
                continue
            if header_row is None:
                header_row = locate_header(head, chosen)
                preamble = head[:header_row]
                width = len(head[header_row])
                records = [row for row in head[header_row + 1:] if any(row)]
            if any(cells):
                # Cells beyond the header are never used (rows are cut to the header width
                # below), so they are not stored either; the cell limit then counts what is kept.
                records.append(cells[:width])
            if (len(records) + header_row + 1) * max(width, 1) > limit:
                raise WorkbookTooLarge(
                    f"Worksheet '{sheet}' is larger than this server can process safely (more than "
                    f"{limit:,} cells). Split it into smaller files, or run the analysis locally.")
            if nrows is not None and len(records) >= nrows:
                break
        if header_row is None:  # the sheet is shorter than the scanned rows
            if not head:
                raise ValueError(f"Worksheet '{sheet}' is empty.")
            header_row = locate_header(head, chosen)
            preamble = head[:header_row]
            width = len(head[header_row])
            records = [row for row in head[header_row + 1:] if any(row)]
        columns = unique_headers([cell.strip() for cell in head[header_row]])
        if nrows is not None:
            records = records[:nrows]
        rows = [(row + [""] * width)[:width] for row in records]
        table = pd.DataFrame(rows, columns=columns, dtype=object)
        table.attrs.update(sheet=sheet, header_row=header_row,
                           preamble=" ".join(cell for row in preamble for cell in row if cell).strip())
        return table
    finally:
        workbook.close()
