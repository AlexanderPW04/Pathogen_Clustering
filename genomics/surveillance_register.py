"""Optional surveillance sample register: one row per biological specimen (laboratory accounting).

The register adds what the scientific inputs cannot provide: specimens that were received but not yet
sequenced, sequencing and genome-QC outcomes reported by the laboratory, and externally assigned
sample-level genotypes. It never replaces the FASTA, metadata, pooled-variant, or reference inputs, and it
is never sent through the individual FASTA-metadata validator.

Rules (docs/SURVEILLANCE_OVERVIEW.md):

- Specimen_ID is text: surrounding spaces are trimmed, leading zeros are kept, nothing else is normalized.
  Each specimen appears once. An exact repeat of a row is counted once (with a warning); two rows for one
  specimen that disagree are refused.
- Sample_Kind is "individual" or "pooled" and is never mixed in a summary.
- Sequenced: yes / no / unknown (blank = unknown). Genome_QC_Status: pass / fail / pending / unknown
  (blank = unknown); pass and fail need Sequenced = yes. Unknown is never turned into "no" or "fail".
- Representative_Sequence_ID names one sequence record exactly; a cell may not list two, and one
  sequence may not represent two specimens. Links to uploaded sequences are made by exact ID only.
- A Genotype needs a Typing_Scheme. Blank Genotype means unassigned.
- Dates are YYYY-MM-DD. A year or year-month is kept as text but treated as undated; anything else is
  refused (no date is guessed). A spreadsheet date cell arrives as "YYYY-MM-DD 00:00:00" and is read as that
  date; any other time of day is refused.
- Headers are matched by exact name (case, spaces, underscores, and hyphens ignored), then by the short alias
  list below, then by the user's choice in the review. Values are never translated. Two headers that resolve
  to one field are refused until one is chosen (`map_register`).
- Since 2026-12-04 the overview counts spellings of a site, typing scheme, typing version or QC rule that differ
  only in letter case or spaces as one label (a version within its scheme; genomics.label_spelling). Genotypes
  are counted exactly as written; look-alike genotype names are only named in a note (Amendment 1). This parser
  keeps every value as written, compares IDs exactly, and still refuses two rows of one specimen that differ in
  any way, also only in spelling.
"""

import re
from io import StringIO

import pandas as pd

from genomics.column_detection import header_base
from genomics.excel_tables import unique_headers
from genomics.label_spelling import label_key, lookalikes

COLUMNS = ["Specimen_ID", "Sample_Kind", "Representative_Sequence_ID", "Collection_Date", "Received_Date",
           "Location_Name", "Sequenced", "Genome_QC_Status", "Genome_QC_Rule", "Genotype", "Typing_Scheme",
           "Typing_Version", "Snapshot_Date"]
REQUIRED = ["Specimen_ID", "Sample_Kind"]
# A register is recognized by its key, its kind, and at least one laboratory outcome column. Pooled metadata
# that merely has a Specimen_ID column is therefore never taken for a register. A register without outcome
# columns yet (early stage) is recognized by its key and kind alone, but only when no other role fits the
# table (`has_register_keys`); a file the user declares as the register is one whatever its headers.
OUTCOME_COLUMNS = ["Sequenced", "Genome_QC_Status"]
DATE_COLUMNS = ["Collection_Date", "Received_Date", "Snapshot_Date"]
KINDS = {"individual", "pooled"}
SEQUENCED = {"yes", "no", "unknown"}
QC = {"pass", "fail", "pending", "unknown"}
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PARTIAL_DATE = re.compile(r"^\d{4}(-\d{2})?$")
MIDNIGHT = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T]00:00:00$")  # how a spreadsheet date cell is read as text
TIME_OF_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d")
NOT_STATED = "Not stated"
NOT_USED = "(not used)"  # the review's choice "read no column for this field"

FIELD_GUIDE = [
    ("Specimen_ID", "Required", "One biological specimen per row (not a library, run, or mutation row). Kept as text. "
                                "IDs are never merged; IDs that differ only in letter case or spaces are warned "
                                "about."),
    ("Sample_Kind", "Required", "individual or pooled. The two are always counted separately."),
    ("Representative_Sequence_ID", "Optional", "Exact FASTA record ID chosen to represent an individual specimen. "
                                               "Needed for a usable-genome count."),
    ("Collection_Date", "Optional", "YYYY-MM-DD. Used for genotype composition over time."),
    ("Received_Date", "Optional", "YYYY-MM-DD. Evidence that the specimen was received; without it the overview "
                                  "says 'registered', not 'received'."),
    ("Location_Name", "Optional", "Site label. Never turned into coordinates. Spellings that differ only in letter "
                                  "case or spaces are counted as one site, with a note."),
    ("Sequenced", "Optional", "yes, no, or unknown (blank = unknown). Needed for the sequenced count."),
    ("Genome_QC_Status", "Optional", "pass, fail, pending, or unknown (blank = unknown). pass/fail need "
                                     "Sequenced = yes. Needed for usable genomes and genome recovery."),
    ("Genome_QC_Rule", "Recommended", "The laboratory's acceptance rule or version for the QC outcome. Spellings "
                                      "that differ only in letter case or spaces are one rule."),
    ("Genotype", "Optional", "Sample-level type assigned by a documented typing source. Blank = unassigned. "
                             "Counted exactly as written, because capital letters can carry meaning; names that "
                             "differ only in letter case or spaces within a scheme and version are named in a "
                             "note, never counted together."),
    ("Typing_Scheme", "Required with Genotype", "The typing scheme; different schemes are never merged (spellings "
                                                "that differ only in letter case or spaces are one scheme)."),
    ("Typing_Version", "Recommended", "Version of the typing scheme or tool (spellings that differ only in letter "
                                      "case or spaces are one version of that scheme)."),
    ("Snapshot_Date", "Recommended", "YYYY-MM-DD when the statuses were assessed (not the upload or analysis time)."),
]


# Other header spellings accepted for a field. Kept short on purpose: only names that can mean nothing else
# in a specimen register. A header such as "Type", "Status", or "Lab No" is never guessed; the user maps it in
# the review. An alias renames a column; it never translates the values in it.
ALIASES = {
    "Specimen_ID": ["Specimen", "Specimen Number", "Specimen No", "Specimen Identifier"],
    "Sample_Kind": ["Specimen Kind"],
    "Representative_Sequence_ID": ["Representative Sequence", "Representative Genome ID"],
    "Collection_Date": ["Date Collected", "Date of Collection", "Specimen Collection Date"],
    "Received_Date": ["Date Received", "Receipt Date", "Date of Receipt"],
    "Location_Name": ["Site", "Site Name", "Collection Site", "Location"],
    "Sequenced": ["Was Sequenced"],
    "Genome_QC_Status": ["Genome QC", "Genome QC Result", "Genome QC Outcome"],
    "Genome_QC_Rule": ["Genome QC Criteria", "Genome QC Policy", "QC Rule"],
    "Genotype": ["Assigned Genotype"],
    "Typing_Scheme": ["Genotyping Scheme", "Typing Method"],
    "Typing_Version": ["Typing Scheme Version", "Scheme Version"],
    "Snapshot_Date": ["Status Date", "Snapshot"],
}
# The problem of a register with column headings and no rows (studies.ingest words it for a saved study).
NO_SPECIMEN_ROWS = "The register has no specimen rows."


def squash(name):
    return re.sub(r"[\s_\-]", "", str(name)).casefold()


EXACT = {squash(name): name for name in COLUMNS}
ALIAS_OF = {squash(alias): field for field, names in ALIASES.items() for alias in names}
# Every accepted spelling -> field (studies.ingest reads it to see which cells an update batch supplies).
SQUASHED = {**ALIAS_OF, **EXACT}
PURPOSES = {name: purpose for name, _, purpose in FIELD_GUIDE}


def map_register(columns, choices=None):
    """Which source column supplies each register field: returns (matches, unused columns).

    Order: exact name, then documented alias, then the user's choice (`choices` = {field: column or NOT_USED}).
    `matches` has one entry per field in the shape genomics.column_detection.detect_columns returns
    ({"field", "required", "purpose", "candidates", "column", "status", "evidence"}), plus "problem": the
    sentence shown while a choice is still needed. Two headers that resolve to one field (also an exact repeat)
    and one column chosen for two fields are never settled silently.
    """

    choices = choices or {}
    columns = [str(column) for column in columns]
    found = {field: {} for field in COLUMNS}
    for column in columns:
        key = squash(header_base(column))
        if key in EXACT:
            found[EXACT[key]][column] = "name"
        elif key in ALIAS_OF:
            found[ALIAS_OF[key]][column] = "alias"
    matches = []
    for field in COLUMNS:
        candidates = list(found[field])
        chosen = choices.get(field)
        match = {"field": field, "required": field in REQUIRED, "purpose": PURPOSES[field],
                 "candidates": candidates, "column": None, "status": "missing", "problem": "",
                 "evidence": "no column with this name or a documented alias"}
        if chosen == NOT_USED:
            if candidates:  # a column that would have been read is left out on purpose
                match["evidence"] = ("set to 'not used' in the review (not read: "
                                     + ", ".join(f"'{column}'" for column in candidates) + ")")
        elif chosen in columns and candidates != [chosen]:
            match.update(status="matched", column=chosen, evidence=f"column '{chosen}' chosen by the user")
        elif len(candidates) == 1:
            column = candidates[0]
            if column.strip() == field:
                evidence = f"exact header '{column}'"
            elif found[field][column] == "name":
                evidence = f"header '{column}' matches {field} (case, spaces, underscores, and hyphens are ignored)"
            else:
                evidence = f"header '{column}' is a documented alias of {field}"
            match.update(status="matched", column=column, evidence=evidence)
        elif candidates:
            listed = ", ".join(f"'{column}'" for column in candidates)
            match.update(status="ambiguous", evidence=f"several columns could be {field}: {listed}",
                         problem=f"More than one column matches {field} ({listed}); choose which one to use.")
        if match["status"] == "missing" and match["required"]:
            match["problem"] = f"Choose the column for {field}."
        matches.append(match)
    owner = {}
    for match in matches:  # one source column supplies one field
        if match["status"] != "matched":
            continue
        first = owner.setdefault(match["column"], match["field"])
        if first != match["field"]:
            column = match["column"]
            match.update(status="ambiguous", column=None, candidates=[column],
                         evidence=f"column '{column}' is already used for {first}",
                         problem=f"Column '{column}' is chosen for both {first} and {match['field']}; one column "
                                 "can supply only one field.")
    return matches, [column for column in columns if column not in owner]


def mapping_problems(matches):
    """The choices still needed before the register can be read (shown in the review; they block Run)."""

    return [match["problem"] for match in matches if match.get("problem")]


def has_register_keys(columns):
    """True when Specimen_ID and Sample_Kind are both found by exact name or documented alias.

    This recognizes an early-stage register (no outcome columns yet) when no other role fits the table.
    """

    matches, _ = map_register(columns)
    return all(match["status"] != "missing" for match in matches if match["required"])


# Fields that occur only in a specimen register. Dates, sites, genotypes and snapshots also occur in ordinary
# sequence or sample metadata, so they alone never make a table look like a register (rule V-A2, critique S3).
REGISTER_ONLY_FIELDS = {"Specimen_ID", "Sample_Kind", "Sequenced", "Genome_QC_Status", "Genome_QC_Rule",
                        "Representative_Sequence_ID", "Typing_Scheme"}


def register_like(columns):
    """Rule V-A2: does an unrecognized table look like a register whose key columns are missing?

    Yes when at least three register fields are found by exact name or documented alias, at least one of them a
    register-only field, and a required field is missing. Returns {"headers": up to four of the file's own matched
    headers, "missing": the required fields not found}, or None. Recognition itself does not use this.
    """

    matches, _ = map_register(columns)
    found = [match for match in matches if match["status"] != "missing"]
    fields = {match["field"] for match in found}
    missing = [match["field"] for match in matches if match["required"] and match["status"] == "missing"]
    if len(fields) < 3 or not fields & REGISTER_ONLY_FIELDS or not missing:
        return None
    matched = {column for match in found for column in match["candidates"]}
    return {"headers": [str(column) for column in columns if str(column) in matched][:4], "missing": missing}


def looks_like_register(columns):
    """True when the headers name a specimen register (key, kind, and an outcome column)."""

    names = {squash(column) for column in columns}
    return ({squash(name) for name in REQUIRED} <= names
            and any(squash(name) in names for name in OUTCOME_COLUMNS))


def text(value):
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def rows_text(rows, limit=6):
    shown = ", ".join(str(row) for row in rows[:limit])
    return shown + (f" and {len(rows) - limit} more" if len(rows) > limit else "")


def shortened(value, limit=40):
    """A value quoted in a message, cut to `limit` characters (the page escapes it)."""

    return value if len(value) <= limit else value[:limit] + "…"


def rows_with_values(data, mask, column=None, limit=6):
    """'row 3, SYN-SP002, '2026-13-09'; row 5, ...' for the rows in `mask`: the spreadsheet row, the specimen and
    (with `column`) the value as the file has it. At most `limit` rows, then "and N more"."""

    rows = data.loc[mask]
    items = [f"row {row['Row']}, {shortened(row['Specimen_ID'])}"
             + (f", '{shortened(row[column])}'" if column else "") for _, row in rows.iterrows()]
    shown = "; ".join(items[:limit])
    return shown + (f" and {len(items) - limit} more" if len(items) > limit else "")


def lookalike_id_warnings(data):
    """Warnings for IDs of one file that differ only in letter case or spaces. They are never merged or refused.

    `data` holds one row per specimen. Representative sequence IDs cannot hold a space (refused above), so their
    sentence says "letter case" only.
    """

    warnings = []
    groups = lookalikes(data["Specimen_ID"])
    if groups:
        warnings.append("Specimen IDs that differ only in letter case or spaces: "
                        f"{rows_text([' / '.join(group) for group in groups])}. They are counted as separate "
                        "specimens and are never merged. If two of them are one specimen, keep one row for it with "
                        "one spelling of the ID and send the file again; if they are different specimens, nothing "
                        "needs to change.")
    linked = data[data["Representative_Sequence_ID"].ne("")]
    owner = dict(zip(linked["Representative_Sequence_ID"], linked["Specimen_ID"]))
    groups = lookalikes(list(owner))
    if groups:
        named = [" / ".join(f"{sequence} (specimen {owner[sequence]})" for sequence in group) for group in groups]
        warnings.append(f"Representative sequence IDs that differ only in letter case: {rows_text(named)}. They are "
                        "read as different sequences and are never merged; each is linked only to a sequence record "
                        "with exactly that ID. If they are one sequence, correct the specimen that names it wrongly "
                        "(one sequence represents one specimen).")
    return warnings


def not_linked_text(sequence, specimen, records, where, ending=""):
    """The warning for a representative ID that matches sequence `records` only when letter case is ignored."""

    return (f"Representative sequence ID {sequence} (specimen {specimen}) matches the sequence record "
            f"{' / '.join(records)} {where} only when letter case is ignored. IDs are matched exactly, so the "
            "specimen is NOT linked to that sequence (its register outcome is still counted). To link it, write the "
            f"ID exactly as the sequence record has it{ending}.")


def blank_template():
    return ",".join(COLUMNS) + "\n"


def parse_register(table, name="register", cross_field_checks=True, mapping=None):
    """Validate a register table (all values read as text).

    Returns {"table", "problems", "warnings", "notes", "id_warnings", "columns_used", "ignored_columns",
    "snapshot", "mapping", "matches", "original_headers"}. `table` is None when a problem blocks the register;
    problems name the rows to fix. "id_warnings" name IDs of the file that differ only in letter case or spaces
    (since 2026-12-04); they never block and the IDs stay separate. `mapping` is the `matches` list of `map_register` after the user's choices (the review passes it);
    without it the columns are matched by name and alias only. "mapping" records {field: source column} and
    "ignored_columns" the source columns that no field uses.
    `cross_field_checks=False` is for study update batches (studies.ingest), where a row may change one field of
    a known specimen: "pass/fail needs Sequenced = yes" and "a Genotype needs its Typing_Scheme" are then checked
    on the merged specimen instead of the row.
    """

    problems, warnings, notes = [], [], []
    if not table.columns.is_unique:  # a caller's own table; the application's reader never repeats a name
        table = table.copy()
        table.columns = unique_headers(list(table.columns))
    headers = [str(column) for column in table.columns]
    matches = mapping if mapping is not None else map_register(headers)[0]
    source = {match["field"]: match["column"] for match in matches if match["status"] == "matched"}
    ignored = [column for column in headers if column not in source.values()]
    record = {"mapping": dict(source), "matches": matches, "original_headers": headers}
    undecided = [match["problem"] for match in matches if match["status"] == "ambiguous"]
    missing = [match["field"] for match in matches if match["required"] and match["status"] == "missing"]
    if undecided or missing:
        if missing:
            undecided.append(f"Missing required column(s): {', '.join(missing)}.")
        return {"table": None, "problems": undecided, "warnings": [], "notes": [], "id_warnings": [],
                "columns_used": [], "ignored_columns": ignored, "snapshot": None, **record}
    if ignored:
        warnings.append(f"Column(s) that no register field uses were not read: {rows_text(ignored)}.")
    by_header = dict(zip(headers, table.columns))
    data = pd.DataFrame({field: table[by_header[column]].map(text) for field, column in source.items()},
                        index=table.index)
    for column in COLUMNS:
        if column not in data:
            data[column] = ""
    data = data[COLUMNS].copy()
    data.insert(0, "Row", range(2, len(data) + 2))  # spreadsheet row numbers (header is row 1)

    blank = data.loc[data["Specimen_ID"].eq(""), "Row"].tolist()
    if blank:
        problems.append(f"Specimen_ID is blank in row(s) {rows_text(blank)}.")
    data = data[data["Specimen_ID"].ne("")]

    # Messages name the row, the specimen and the value (design A step 5); the checks themselves are unchanged.
    written = data[["Row", "Specimen_ID", "Sample_Kind", "Sequenced", "Genome_QC_Status"]].copy()  # as in the file
    for column in ["Sample_Kind", "Sequenced", "Genome_QC_Status"]:
        data[column] = data[column].str.casefold()
    data.loc[data["Sequenced"].eq(""), "Sequenced"] = "unknown"
    data.loc[data["Genome_QC_Status"].eq(""), "Genome_QC_Status"] = "unknown"
    for column, allowed in [("Sample_Kind", KINDS), ("Sequenced", SEQUENCED), ("Genome_QC_Status", QC)]:
        bad = ~data[column].isin(allowed)
        if bad.any():
            problems.append(f"{column} must be one of {', '.join(sorted(allowed))}: "
                            f"{rows_with_values(written, bad, column)}.")
    decided = data["Genome_QC_Status"].isin({"pass", "fail"}) & data["Sequenced"].ne("yes")
    if cross_field_checks and decided.any():
        problems.append(f"A genome-QC pass or fail needs Sequenced = yes: {rows_with_values(data, decided)}.")

    for column in DATE_COLUMNS:
        midnight = data[column].str.match(MIDNIGHT)
        if midnight.any():  # a spreadsheet date cell: the date is certain, so only its 00:00:00 is dropped
            data[column] = data[column].str.replace(MIDNIGHT, r"\1", regex=True)
            notes.append(f"{column}: {int(midnight.sum())} spreadsheet date cell(s) were read as dates "
                         "(their time 00:00:00 was dropped).")
        values = data[column]
        partial = values.str.match(PARTIAL_DATE) & values.ne("")
        invalid = values.ne("") & ~values.str.match(ISO_DATE) & ~partial
        parsed = pd.to_datetime(values.where(values.str.match(ISO_DATE)), format="%Y-%m-%d", errors="coerce")
        impossible = values.str.match(ISO_DATE) & parsed.isna()
        if (invalid | impossible).any():
            timed = " A date with a time of day is not accepted." if values.str.match(TIME_OF_DAY).any() else ""
            problems.append(f"{column} must be YYYY-MM-DD (no date is guessed): "
                            f"{rows_with_values(data, invalid | impossible, column)}. Write dates as YYYY-MM-DD, for "
                            f"example 2026-03-09.{timed}")
        if partial.any():
            warnings.append(f"{column} gives only a year or month in rows {rows_text(data.loc[partial, 'Row'].tolist())}; "
                            "these specimens stay in the totals but are left out of charts by date.")
        data[column + "_Value"] = parsed

    several = data["Representative_Sequence_ID"].str.contains(r"[;,|]|\s", regex=True)
    if several.any():
        problems.append("Representative_Sequence_ID must name one sequence; it lists more than one: "
                        f"{rows_with_values(data, several, 'Representative_Sequence_ID')}. Choose the representative.")
    pooled_links = data["Sample_Kind"].eq("pooled") & data["Representative_Sequence_ID"].ne("")
    if pooled_links.any():
        warnings.append("Representative_Sequence_ID is used for individual specimens only; it was ignored in pooled "
                        f"rows {rows_text(data.loc[pooled_links, 'Row'].tolist())} (pooled files link by Specimen_ID).")
        data.loc[pooled_links, "Representative_Sequence_ID"] = ""
    pooled_types = data["Sample_Kind"].eq("pooled") & data["Genotype"].ne("")
    if pooled_types.any():
        warnings.append("Genotypes are summarized for individual specimens only; labels in pooled rows "
                        f"{rows_text(data.loc[pooled_types, 'Row'].tolist())} are kept in the register but not counted.")
    untyped = data["Genotype"].ne("") & data["Typing_Scheme"].eq("")
    if cross_field_checks and untyped.any():
        problems.append(f"A Genotype needs its Typing_Scheme: {rows_with_values(data, untyped, 'Genotype')}.")
    no_rule = data["Genome_QC_Status"].isin({"pass", "fail"}) & data["Genome_QC_Rule"].eq("")
    if no_rule.any():
        notes.append(f"{int(no_rule.sum())} QC outcome(s) have no Genome_QC_Rule; they are shown as reported "
                     "outcomes without a stated rule.")

    # One row per specimen: exact repeats count once; disagreeing rows are refused.
    content = [column for column in COLUMNS if column != "Specimen_ID"]
    repeated = data[data.duplicated("Specimen_ID", keep=False)]
    if len(repeated):
        conflicts = [specimen for specimen, rows in repeated.groupby("Specimen_ID", sort=True)
                     if len(rows[content].drop_duplicates()) > 1]
        if conflicts:
            problems.append(f"Specimen_ID appears more than once with different values: {rows_text(conflicts)}. "
                            "Keep one row per specimen (resequencing does not add a row).")
        exact = sorted(set(repeated["Specimen_ID"]) - set(conflicts))
        if exact:
            warnings.append(f"{len(exact)} specimen(s) are listed twice with identical values and are counted once: "
                            f"{rows_text(exact)}.")
        data = data.drop_duplicates("Specimen_ID", keep="first")

    linked = data[data["Representative_Sequence_ID"].ne("")]
    shared = linked[linked.duplicated("Representative_Sequence_ID", keep=False)]
    if len(shared):
        pairs = [f"{sequence} ({', '.join(rows['Specimen_ID'])})"
                 for sequence, rows in shared.groupby("Representative_Sequence_ID", sort=True)]
        problems.append("One representative sequence is listed for more than one specimen: "
                        f"{rows_text(pairs, 4)}. Each genome can represent one specimen.")

    id_warnings = lookalike_id_warnings(data)  # never a problem: look-alike IDs stay separate (DESIGN R6)
    snapshots = sorted(set(data["Snapshot_Date"]) - {""})
    if len(snapshots) > 1:
        warnings.append(f"The register has {len(snapshots)} different Snapshot_Date values ({snapshots[0]} to "
                        f"{snapshots[-1]}); statuses may have been assessed at different times.")
    typed = data[data["Genotype"].ne("") & data["Sample_Kind"].eq("individual")]
    # Two spellings of one scheme (letter case, spaces) are one scheme, as in the overview (genomics.label_spelling).
    if len(set(zip(typed["Typing_Scheme"].map(label_key), typed["Typing_Version"].map(label_key)))) > 1:
        notes.append("Several typing schemes or versions are present; they are summarized separately and never "
                     "combined.")
    if data.empty and not problems:
        problems.append(NO_SPECIMEN_ROWS)
    return {"table": None if problems else data.reset_index(drop=True), "problems": problems, "warnings": warnings,
            "notes": notes, "id_warnings": id_warnings,
            "columns_used": [column for column in COLUMNS if column in source],
            "ignored_columns": ignored, "snapshot": (snapshots[0] if len(snapshots) == 1 else
                                                     f"{snapshots[0]} to {snapshots[-1]}" if snapshots else None),
            **record}


def read_register_csv(path):
    """Read a register written by the review step (text only; blank cells stay blank)."""

    return pd.read_csv(path, dtype=str, keep_default_na=False)


def parse_text(content, name="register", **options):
    """Parse register CSV text (tests and the synthetic example).

    The header row is named as the application's table reader names it (genomics.file_formats.read_delimited),
    so a repeated header stays visible as "X (column N)" instead of being renamed by pandas.
    """

    raw = pd.read_csv(StringIO(content), dtype=str, keep_default_na=False, header=None)
    table = raw.iloc[1:].reset_index(drop=True)
    table.columns = unique_headers(list(raw.iloc[0]))
    return parse_register(table, name, **options)
