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
  refused (no date is guessed).
"""

import re
from io import StringIO

import pandas as pd

COLUMNS = ["Specimen_ID", "Sample_Kind", "Representative_Sequence_ID", "Collection_Date", "Received_Date",
           "Location_Name", "Sequenced", "Genome_QC_Status", "Genome_QC_Rule", "Genotype", "Typing_Scheme",
           "Typing_Version", "Snapshot_Date"]
REQUIRED = ["Specimen_ID", "Sample_Kind"]
# A register is recognized by its key, its kind, and at least one laboratory outcome column. Pooled metadata
# that merely has a Specimen_ID column is therefore never taken for a register.
OUTCOME_COLUMNS = ["Sequenced", "Genome_QC_Status"]
DATE_COLUMNS = ["Collection_Date", "Received_Date", "Snapshot_Date"]
KINDS = {"individual", "pooled"}
SEQUENCED = {"yes", "no", "unknown"}
QC = {"pass", "fail", "pending", "unknown"}
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PARTIAL_DATE = re.compile(r"^\d{4}(-\d{2})?$")
NOT_STATED = "Not stated"

FIELD_GUIDE = [
    ("Specimen_ID", "Required", "One biological specimen per row (not a library, run, or mutation row). Kept as text."),
    ("Sample_Kind", "Required", "individual or pooled. The two are always counted separately."),
    ("Representative_Sequence_ID", "Optional", "Exact FASTA record ID chosen to represent an individual specimen. "
                                               "Needed for a usable-genome count."),
    ("Collection_Date", "Optional", "YYYY-MM-DD. Used for genotype composition over time."),
    ("Received_Date", "Optional", "YYYY-MM-DD. Evidence that the specimen was received; without it the overview "
                                  "says 'registered', not 'received'."),
    ("Location_Name", "Optional", "Site label. Never turned into coordinates."),
    ("Sequenced", "Optional", "yes, no, or unknown (blank = unknown). Needed for the sequenced count."),
    ("Genome_QC_Status", "Optional", "pass, fail, pending, or unknown (blank = unknown). pass/fail need "
                                     "Sequenced = yes. Needed for usable genomes and genome recovery."),
    ("Genome_QC_Rule", "Recommended", "The laboratory's acceptance rule or version for the QC outcome."),
    ("Genotype", "Optional", "Sample-level type assigned by a documented typing source. Blank = unassigned."),
    ("Typing_Scheme", "Required with Genotype", "The typing scheme; schemes are never merged."),
    ("Typing_Version", "Recommended", "Version of the typing scheme or tool."),
    ("Snapshot_Date", "Recommended", "YYYY-MM-DD when the statuses were assessed (not the upload or analysis time)."),
]


def squash(name):
    return re.sub(r"[\s_\-]", "", str(name)).casefold()


SQUASHED = {squash(name): name for name in COLUMNS}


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


def blank_template():
    return ",".join(COLUMNS) + "\n"


def parse_register(table, name="register", cross_field_checks=True):
    """Validate a register table (all values read as text).

    Returns {"table", "problems", "warnings", "notes", "columns_used", "ignored_columns", "snapshot"}.
    `table` is None when a problem blocks the register; problems name the rows to fix.
    `cross_field_checks=False` is for study update batches (studies.ingest), where a row may change one field of
    a known specimen: "pass/fail needs Sequenced = yes" and "a Genotype needs its Typing_Scheme" are then checked
    on the merged specimen instead of the row.
    """

    problems, warnings, notes = [], [], []
    renamed, ignored = {}, []
    for column in table.columns:
        target = SQUASHED.get(squash(column))
        if target and target not in renamed.values():
            renamed[column] = target
        else:
            ignored.append(str(column))
    missing = [field for field in REQUIRED if field not in renamed.values()]
    if missing:
        return {"table": None, "problems": [f"Missing required column(s): {', '.join(missing)}."], "warnings": [],
                "notes": [], "columns_used": [], "ignored_columns": ignored, "snapshot": None}
    if ignored:
        warnings.append(f"Column(s) not part of the register format were ignored: {rows_text(ignored)}.")
    data = table.rename(columns=renamed)[list(renamed.values())].copy()
    for column in COLUMNS:
        data[column] = data[column].map(text) if column in data else ""
    data = data[COLUMNS]
    data.insert(0, "Row", range(2, len(data) + 2))  # spreadsheet row numbers (header is row 1)

    blank = data.loc[data["Specimen_ID"].eq(""), "Row"].tolist()
    if blank:
        problems.append(f"Specimen_ID is blank in row(s) {rows_text(blank)}.")
    data = data[data["Specimen_ID"].ne("")]

    for column in ["Sample_Kind", "Sequenced", "Genome_QC_Status"]:
        data[column] = data[column].str.casefold()
    data.loc[data["Sequenced"].eq(""), "Sequenced"] = "unknown"
    data.loc[data["Genome_QC_Status"].eq(""), "Genome_QC_Status"] = "unknown"
    for column, allowed in [("Sample_Kind", KINDS), ("Sequenced", SEQUENCED), ("Genome_QC_Status", QC)]:
        bad = data.loc[~data[column].isin(allowed), "Row"].tolist()
        if bad:
            problems.append(f"{column} must be one of {', '.join(sorted(allowed))}; rows {rows_text(bad)} are not.")
    decided = data["Genome_QC_Status"].isin({"pass", "fail"}) & data["Sequenced"].ne("yes")
    if cross_field_checks and decided.any():
        problems.append("A genome-QC pass or fail needs Sequenced = yes; rows "
                        f"{rows_text(data.loc[decided, 'Row'].tolist())} do not have it.")

    for column in DATE_COLUMNS:
        values = data[column]
        partial = values.str.match(PARTIAL_DATE) & values.ne("")
        invalid = values.ne("") & ~values.str.match(ISO_DATE) & ~partial
        parsed = pd.to_datetime(values.where(values.str.match(ISO_DATE)), format="%Y-%m-%d", errors="coerce")
        impossible = values.str.match(ISO_DATE) & parsed.isna()
        if (invalid | impossible).any():
            problems.append(f"{column} must be YYYY-MM-DD; rows {rows_text(data.loc[invalid | impossible, 'Row'].tolist())} "
                            "are not (no date is guessed).")
        if partial.any():
            warnings.append(f"{column} gives only a year or month in rows {rows_text(data.loc[partial, 'Row'].tolist())}; "
                            "these specimens stay in the totals but are left out of charts by date.")
        data[column + "_Value"] = parsed

    several = data["Representative_Sequence_ID"].str.contains(r"[;,|]|\s", regex=True)
    if several.any():
        problems.append("Representative_Sequence_ID must name one sequence; rows "
                        f"{rows_text(data.loc[several, 'Row'].tolist())} list more than one. Choose the representative.")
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
        problems.append("A Genotype needs its Typing_Scheme; rows "
                        f"{rows_text(data.loc[untyped, 'Row'].tolist())} have none.")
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

    snapshots = sorted(set(data["Snapshot_Date"]) - {""})
    if len(snapshots) > 1:
        warnings.append(f"The register has {len(snapshots)} different Snapshot_Date values ({snapshots[0]} to "
                        f"{snapshots[-1]}); statuses may have been assessed at different times.")
    typed = data[data["Genotype"].ne("") & data["Sample_Kind"].eq("individual")]
    if len(typed.groupby(["Typing_Scheme", "Typing_Version"])) > 1:
        notes.append("Several typing schemes or versions are present; genotype shares are shown for one scheme "
                     "and version at a time.")
    if data.empty and not problems:
        problems.append("The register has no specimen rows.")
    return {"table": None if problems else data.reset_index(drop=True), "problems": problems, "warnings": warnings,
            "notes": notes, "columns_used": [column for column in COLUMNS if column in renamed.values()],
            "ignored_columns": ignored, "snapshot": (snapshots[0] if len(snapshots) == 1 else
                                                     f"{snapshots[0]} to {snapshots[-1]}" if snapshots else None)}


def read_register_csv(path):
    """Read a register written by the review step (text only; blank cells stay blank)."""

    return pd.read_csv(path, dtype=str, keep_default_na=False)


def parse_text(content, name="register"):
    """Parse register CSV text (tests and the synthetic example)."""

    return parse_register(pd.read_csv(StringIO(content), dtype=str, keep_default_na=False), name)
