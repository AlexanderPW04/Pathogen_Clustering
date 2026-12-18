"""The surveillance overview: one result object for the top of the results page, its text, charts, and exports.

Everything shown in the overview (cards, summary sentence, charts, the CSV, the PDF section, the workbook
sheet, and analysis_summary.json) comes from the dictionary `build_overview` returns, so the page and the
exports cannot disagree.

Two kinds of numbers are kept apart:

- laboratory accounting from the optional surveillance sample register (genomics.surveillance_register):
  reported by the laboratory and imported as supplied, never re-verified from an ID;
- counts of the records analyzed in this run (sequences, pooled libraries), as before.

Rules that matter (docs/SURVEILLANCE_OVERVIEW.md): unknown is never zero or failure; a rate with a zero or
unresolved denominator is unavailable, not 0%; genotype shares use one accepted representative individual
genome per specimen, keep unassigned genomes in the denominator, and never combine typing schemes or
versions; pooled data never produce individual genotypes. Time patterns are descriptive. A share is shown with
one decimal, and one that is not exactly 0 or 100 never shows as 0.0% or 100.0% ("<0.1%", ">99.9%"; the
numerator and denominator stay exact). Missing is not zero: a Sequenced or QC column that is absent or blank for
every specimen gives "not available", not 0.

How the pieces fit:

- `select_scope` filters the register rows (dates, sites, sources) BEFORE anything is counted, so cards, text,
  charts and exports always describe the same specimens. It also records what was left out and why.
- A typing context is one (Typing_Scheme, Typing_Version). Each context has its own denominator; a genome
  without a declared scheme joins a context only by declaration. Without one it stays outside every
  denominator, also when only one context exists: never by assumption (`place_undeclared`).
- Grouping in charts ("Other", month bins) is for display only: `genotype["rows"]` and the weekly rows always
  hold every category, and the CSV exports them all.
- Objects saved by earlier versions (retained reports, saved results pages) have fewer keys. Every reader here
  uses `.get` with a default, so those objects still render and export. New objects carry `"schema": 2`.
- Since 2026-12-04 (user decision) spellings of a site, typing scheme, typing version or QC rule that differ only
  in letter case or spaces are counted as one label, a version within its scheme (`merged_labels`, `counted_as`).
  A genotype is a typing result and is counted exactly as written; genotype names that differ only in letter case
  or spaces within one scheme and version are reported, never merged (`lookalike_labels`; Amendment 1). Every
  output names both (`label_spellings`); the rows keep what was written. IDs are always compared exactly and
  never merged.
"""

import calendar
import math
import os
import re
import textwrap
from collections import Counter
from datetime import date, datetime, timezone
from io import BytesIO
from urllib.parse import urlparse

import numpy as np
import pandas as pd
from matplotlib.patches import FancyBboxPatch

from genomics.figures import CATEGORICAL, DPI, MUTED_TEXT, OTHER_GRAY, SURFACE, TEXT, new_figure, style_axis
from genomics.label_spelling import (FIELD_WORDS, MERGED_FIELDS, SEPARATE_FIELDS, WITHIN, label_key, matching,
                                     merge_key, shown_spelling)
from genomics.surveillance_register import NOT_STATED  # the label of a blank site

SCHEMA = 2
TABLE_NAME = "surveillance_overview.csv"
FIGURE_NAME = "surveillance_overview"
CHART_NAMES = ("overview_outcomes", "overview_genotype_time")
OVERVIEW_FIGURES = (FIGURE_NAME,) + CHART_NAMES  # shown once, in the overview (genomics.result_availability)
UPLOADED = "Uploaded snapshot"
SYNTHETIC = "Synthetic example (simulated data)"  # the bundled example only
SIMULATED_STUDY = "Simulated study records (not real surveillance data)"  # a saved study flagged as simulated
NEXTSTRAIN_VARIABLE = "NEXTSTRAIN_DATASET_URL"
UNASSIGNED = "Unassigned"
GENOTYPE_COLORS = ["#087f8c", "#4879bd", "#e4a14b", "#8a5cc2", "#d0656b", "#4f9a59", "#b07d3a", "#5f7f99"]
UNASSIGNED_COLOR = "#a8b5bf"
OTHER_COLOR = OTHER_GRAY
NOT_PREVALENCE = "Composition among sampled genomes, not population prevalence."
CHART_CATEGORIES = len(GENOTYPE_COLORS)  # named categories in a chart; the rest are drawn as "Other"
MONTH_AFTER_WEEKS = 26  # a longer span is drawn by month
OVERVIEW_DPI = 2 * DPI  # the overview's own figures are drawn at twice their display size (sharp when enlarged)
SOURCE_COLUMNS = ("Source_System", "Source_Namespace")  # the source-system column of a saved study's rows
DATE_FIELD = "Collection_Date"
PARTIAL_DATE = re.compile(r"(\d{4})(?:-(\d{2}))?")  # a year or a year and month, as the register keeps them
QC_SOURCES = {"imported": "laboratory-reported (imported with the register)",
              "computed": "declared for this study as computed by its QC pipeline"}


def percent(numerator, denominator):
    return None if not denominator else 100.0 * numerator / denominator


def percent_label(value):
    """A share as text with one decimal. A share that is not exactly 0 or 100 never shows as "0.0%" or "100.0%":
    it shows as "<0.1%" or ">99.9%" (the numerator and denominator beside it stay exact)."""

    text = f"{value:.1f}"
    if text == "100.0" and value < 100:
        return ">99.9%"
    if text == "0.0" and value > 0:
        return "<0.1%"
    return text + "%"


def percent_text(numerator, denominator):
    value = percent(numerator, denominator)
    return "Not available" if value is None else percent_label(value)


def plural(count, singular, many=None):
    return f"{count:,} {singular if count == 1 else (many or singular + 's')}"


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def metric(key, label, value, available=True, numerator=None, denominator=None, detail="", reason="",
           source="", scope="", rate=False):
    """One overview number. `value` is the number (or None); text is made once, here, for every output."""

    if not available:
        shown = "Not available"
    elif rate:
        shown = percent_text(numerator, denominator)
        value = percent(numerator, denominator)  # an available rate carries its number too, not only its text
    else:
        shown = f"{int(value):,}"
    return {"key": key, "label": label, "value": value if available else None, "display": shown,
            "available": bool(available), "numerator": numerator, "denominator": denominator, "detail": detail,
            "reason": reason if not available else "", "source": source, "scope": scope}


MAX_ADDRESS_LENGTH = 500  # the longest dataset address that is shown or kept


def address_issue(url, limit=MAX_ADDRESS_LENGTH):
    """Why an address cannot be a dataset link, or None. One rule for the server-wide link and a study's own
    link (studies.study_settings); studies.fetch also uses it, with a longer `limit` for redirect targets:

    - "unusable": longer than `limit` (500) characters, holds a backslash, a space or a control character (a
      browser may read such an address differently from how it looks), or cannot be read as an address at all;
    - "not_https": not an https address with a host;
    - "user_information": a user name or password (user:password@host); every member sees the address and
      reports keep it;
    - "homepage": no path, so not a dataset.
    """

    if len(url) > limit or any(char == "\\" or char.isspace() or not char.isprintable() for char in url):
        return "unusable"
    try:
        parsed = urlparse(url)
        parsed.port  # noqa: B018 - reading the port checks it (a port that is not a number raises ValueError)
    except ValueError:
        return "unusable"
    if parsed.scheme != "https" or not parsed.hostname:  # "https://:443/x" has a port but no host name
        return "not_https"
    if "@" in parsed.netloc:
        return "user_information"
    if parsed.path.strip("/") == "":
        return "homepage"
    return None


# What the server-wide link says instead of an address that `address_issue` refuses.
NOT_SHOWN = {"unusable": "the configured link cannot be used as an address (it is too long, holds a space, a "
                         "backslash or a control character, or cannot be read), so it is not shown.",
             "not_https": "the configured link is not an https address, so it is not shown.",
             "user_information": "the configured link contains a user name or password, so it is not shown.",
             "homepage": "not configured (the configured address is a homepage, not a dataset)."}


def nextstrain_link():
    """The collaborator's dataset link when configured; the Nextstrain homepage alone is not a dataset."""

    url = (os.environ.get(NEXTSTRAIN_VARIABLE) or "").strip()
    if not url:
        return {"configured": False, "url": None, "text": "Collaborator's Nextstrain dataset: not configured."}
    issue = address_issue(url)
    if issue:
        return {"configured": False, "url": None, "text": "Collaborator's Nextstrain dataset: " + NOT_SHOWN[issue]}
    return {"configured": True, "url": url, "text": "Collaborator's Nextstrain dataset (opens the external site; "
                                                    "not synchronized with this run)"}


def nextstrain_text(link):
    """The Nextstrain line printed in the figure and the PDFs: the link with any build details a study supplied
    (label, date, source revision), or the "not configured" sentence. Presentation only."""

    link = link or {}
    if not link.get("configured"):
        return link.get("text", "")
    facts = [text for text in [f"build “{link['build_label']}”" if link.get("build_label") else "",
                               f"dated {link['build_date']}" if link.get("build_date") else "",
                               f"made from {link['source_revision']}" if link.get("source_revision") else ""] if text]
    return "Nextstrain: " + link["url"] + (" (" + ", ".join(facts) + ")" if facts else "")


# ---------------------------------------------------------------------------
# Records analyzed in this run (no register needed)
# ---------------------------------------------------------------------------

def analyzed_ids(result):
    """Exact IDs of individual sequences and pooled specimens analyzed in this run.

    Individual sequences are the ones placed on the reference. Without a reference there are no such profiles,
    but the sequences were still compared; their IDs (`compared_sequence_ids`, set by the integrated analysis)
    are used then, so representative sequences are linked for individual-only runs too.
    """

    individual = result.get("individual")
    sequences = set()
    if individual is not None and individual.get("samples") is not None and "Sample_ID" in individual["samples"]:
        sequences = {str(value).strip() for value in individual["samples"]["Sample_ID"].dropna()}
    elif result.get("compared_sequence_ids"):
        sequences = {str(value).strip() for value in result["compared_sequence_ids"]}
    pooled = result.get("pooled")
    specimens, libraries, has_specimen_column = set(), set(), False
    if pooled is not None:
        variants = pooled.get("variants")
        if variants is not None and "Specimen_ID" in variants:
            has_specimen_column = True
            specimens = {str(value).strip() for value in variants["Specimen_ID"].dropna() if str(value).strip()}
        samples = pooled.get("samples")
        if samples is not None and "Sample_ID" in samples:
            libraries = {str(value).strip() for value in samples["Sample_ID"].dropna()}
    return {"sequences": sequences, "pooled_specimens": specimens, "pooled_libraries": libraries,
            "pooled_specimen_column": has_specimen_column}


def run_counts(ids):
    """The records a run analyzed: `label` for a card or CSV row, `words` (count and noun) for the sentence."""

    counts = []
    if ids["sequences"]:
        total = len(ids["sequences"])
        counts.append({"label": "Individual sequences analyzed", "value": total,
                       "words": plural(total, "individual sequence"),
                       "detail": "uploaded sequence records in this run"})
    if ids["pooled_libraries"]:
        total = len(ids["pooled_libraries"])
        counts.append({"label": "Pooled libraries with variant data", "value": total,
                       "words": plural(total, "pooled library", "pooled libraries") + " with variant data",
                       "detail": "sequencing libraries (Sample_ID), not specimens"})
    if ids["pooled_specimens"]:
        total = len(ids["pooled_specimens"])
        counts.append({"label": "Pooled specimens in the variant files", "value": total,
                       "words": plural(total, "pooled specimen") + " in the variant files",
                       "detail": "distinct Specimen_ID values"})
    return counts


def name_run_counts(rows, used):
    """Run-count rows of an overview whose analysis is not "this run" (an older revision's analysis, or a report
    without its own analysis): their "in this run" becomes `used`, e.g. "in the detailed analysis of revision 1".
    The one place that writes these words for the study page, its exports and the retained reports."""

    for row in rows or []:
        row["detail"] = str(row.get("detail", "")).replace("in this run", used)


# ---------------------------------------------------------------------------
# Scope selection: which register rows the overview describes
# ---------------------------------------------------------------------------

def week_start(dates):
    return dates.dt.to_period("W-SUN").dt.start_time


def source_column(table):
    return next((name for name in SOURCE_COLUMNS if name in table), None)


def read_day(value, name):
    """A filter date as a pandas Timestamp, or None when not given; anything else is refused."""

    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, (datetime, date)):
        return pd.Timestamp(value).normalize()
    day = pd.to_datetime(str(value).strip(), format="%Y-%m-%d", errors="coerce")
    if pd.isna(day):
        raise ValueError(f"The {name} date must be a calendar date written as YYYY-MM-DD.")
    return day


def partial_period(text):
    """(first day, last day) of a year or year-month written as YYYY or YYYY-MM, else None.

    Plain calendar dates are used (not pandas timestamps), so any year the register accepts can be compared:
    a year such as 1500 or 9999 is outside every realistic range instead of an error.
    """

    found = PARTIAL_DATE.fullmatch(text)
    if not found:
        return None
    year = int(found.group(1))
    first_month, last_month = (1, 12) if found.group(2) is None else (int(found.group(2)),) * 2
    try:
        first = date(year, first_month, 1)
        last = date(year, last_month, calendar.monthrange(year, last_month)[1])
    except ValueError:  # year 0000 or a month that does not exist: not a period, so the specimen is undated
        return None
    return first, last


def date_decision(row_text, day, start, end):
    """Where one specimen's collection date puts it: "in", "outside", "undated", or "partial"."""

    if pd.notna(day):
        return "in" if (start is None or day >= start) and (end is None or day <= end) else "outside"
    period = partial_period(str(row_text).strip())
    if period is None:
        return "undated"
    first, last = period
    start, end = (None if limit is None else limit.date() for limit in (start, end))
    # A year or month counts as inside only when the whole of it lies in the range.
    if (start is None or first >= start) and (end is None or last <= end):
        return "in"
    if (start is not None and last < start) or (end is not None and first > end):
        return "outside"
    return "partial"


def accepted_parts(rows):
    """Row masks of individual specimens: sequenced, passed, failed, unresolved, has a representative, accepted."""

    sequenced = rows["Sequenced"].eq("yes")
    quality = rows["Genome_QC_Status"]
    passed = sequenced & quality.eq("pass")
    has_representative = rows["Representative_Sequence_ID"].ne("")
    return {"sequenced": sequenced, "passed": passed, "failed": sequenced & quality.eq("fail"),
            "unresolved": sequenced & quality.isin({"pending", "unknown"}),
            "has_representative": has_representative, "accepted": passed & has_representative}


def context_key(scheme, version):
    """The identifier of a typing context (also the value of the page's `typing` choice)."""

    return f"{escape_context(scheme)}|{escape_context(version)}"


def escape_context(part):
    """A scheme or version inside a context key: "%" -> "%25" and "|" -> "%7C", so that each key belongs to one
    context. A name without these characters is unchanged (keys saved earlier keep working)."""

    return str(part).replace("%", "%25").replace("|", "%7C")


def split_context(key, pairs=()):
    """(scheme, version) of a context key: split at its one "|", then undo escape_context. (`pairs` is no
    longer needed and is kept for the callers that pass it.)"""

    scheme, _, version = str(key).partition("|")
    return tuple(part.replace("%7C", "|").replace("%25", "%") for part in (scheme, version))


def genotype_ranking(individual):
    """{context key: genotype names, most frequent first (ties by name)} among accepted genomes.

    Charts name and color categories by this ranking of the WHOLE revision, so a genotype keeps its color and
    its place (named, or inside "Other") under every filter.
    """

    if not len(individual):
        return {}
    eligible = individual[accepted_parts(individual)["accepted"] & individual["Genotype"].ne("")]
    ranking = {}
    for (scheme, version), group in eligible.groupby(["Typing_Scheme", "Typing_Version"], sort=True):
        counts = group["Genotype"].value_counts()
        ranking[context_key(scheme, version)] = sorted(counts.index, key=lambda name: (-counts[name], name))
    return ranking


def resolve_context(key, pairs):
    """The key of the known (scheme, version) that is the same context as `key` when letter case and spaces are
    ignored (a link or a saved choice written in another spelling); else `key` as given. The key text itself is
    unchanged (`context_key`), so links saved earlier keep working."""

    scheme, version = split_context(key)
    wanted = (label_key(scheme), label_key(version))
    known = [tuple(pair) for pair in pairs]
    if (scheme, version) in known:
        return key
    for known_scheme, known_version in known:
        if (label_key(known_scheme), label_key(known_version)) == wanted:
            return context_key(known_scheme, known_version)
    return key


# ---------------------------------------------------------------------------
# Label spellings (user decision 2026-12-04): spellings of one descriptive label (site, typing scheme, typing
# version, QC rule) that differ only in letter case or spaces are counted as one label, with a note. Only a
# counting copy is changed; every row keeps what was written. Genotype names are never merged (Amendment 1): those
# that differ only in letter case or spaces are named in the same note and counted separately.
# ---------------------------------------------------------------------------

NAMED_LABELS = 6  # labels (or look-alike groups) named in the note (the CSV and the JSON hold every one)
NAMED_SPELLINGS = 4  # other spellings named per label (spellings named per look-alike group)
IN_THE_CSV = "(every spelling is in the overview CSV, rows “label_spelling”)"
LOOKALIKES_IN_THE_CSV = "(every spelling is in the overview CSV, rows “label_lookalike”)"
GENOTYPES_EXACT = "Genotype names are counted exactly as written, because capital letters can carry meaning: "


def spelling_groups(counted, field):
    """[(context, {spelling: rows})] for every label of `field` written in more than one spelling.

    A label is grouped only with the rows it shares a denominator with (`WITHIN`: a version within its scheme, a
    genotype within its scheme and version). Blank cells are not spellings. `counted` is a counting copy whose
    scheme and version are already settled (`counted_as`).
    """

    columns = list(WITHIN[field])
    if any(column not in counted for column in [field] + columns):
        return []  # a table saved before the field existed
    written = counted[counted[field].ne("")]
    keys = [written[column] for column in columns] + [written[field].map(lambda text: merge_key(field, text))]
    groups = []
    for _, rows in written.groupby(keys, sort=True):
        counts = Counter(rows[field])
        if len(counts) > 1:
            groups.append(({column: rows[column].iloc[0] for column in columns}, counts))
    return groups


def merged_labels(table):
    """Every descriptive label written in more than one spelling, within the rows it is counted with.

    A site, scheme or QC rule is one label over the whole table; a version within its scheme (typing contexts are
    never combined). Genotypes are not merged (`lookalike_labels`). The shown spelling has the most rows (ties: the
    first by plain string comparison), so row order changes nothing.
    """

    merged = []
    for field in MERGED_FIELDS:
        counted = counted_as(table, merged)  # the scheme of each row is settled before its version
        for context, counts in spelling_groups(counted, field):
            shown = shown_spelling(counts)
            merged.append({"field": field, **context, "shown": shown,
                           "spellings": [{"text": text, "rows": counts[text]} for text in
                                         sorted(counts, key=lambda text: (text != shown, -counts[text], text))]})
    return merged


def lookalike_labels(table, merged):
    """Every genotype written in more than one spelling within one scheme and version: reported, never merged.

    Read on the counting copy (`merged` settles the scheme and version), so the genotype is grouped inside its
    merged typing context, with its own exact text. A written "unassigned" is not a look-alike of the blank
    "Unassigned" (`merge_key`). Spellings are ordered by rows, then text, so row order changes nothing. Only
    individual rows are read: a genotype label on a pooled row is kept in the register but never counted, so it is
    never named as "counted separately".
    """

    counted = counted_as(table, merged)
    if "Sample_Kind" in counted:
        counted = counted[counted["Sample_Kind"].eq("individual")]
    return [{"field": field, **context,
             "spellings": [{"text": text, "rows": counts[text]}
                           for text in sorted(counts, key=lambda text: (-counts[text], text))]}
            for field in SEPARATE_FIELDS for context, counts in spelling_groups(counted, field)]


def counted_as(table, merged):
    """A copy of `table` for counting: every merged label written with its shown spelling. IDs are untouched."""

    counted = table.copy()
    for entry in merged:  # sites, schemes, versions, QC rules: in this order (genotypes are never merged)
        field = entry["field"]
        if field not in counted:
            continue
        rows = counted[field].isin([item["text"] for item in entry["spellings"]])
        for column in WITHIN[field]:  # only inside the scheme (and version) it was merged in
            rows &= counted[column].eq(entry[column])
        counted.loc[rows, field] = entry["shown"]
    return counted


def merged_within(entry):
    """Where a label was grouped: "" (whole table), its scheme (a version), "scheme (version)" (a genotype)."""

    if entry["field"] == "Typing_Version":
        return entry["Typing_Scheme"]
    if entry["field"] == "Genotype":
        return f"{entry['Typing_Scheme']} ({version_text(entry['Typing_Version'])})"
    return ""


def spelling_part(entry):
    """One label of the note: its shown spelling and rows, then the other spellings and their rows."""

    field = entry["field"]
    inside = merged_within(entry)
    where = f" {'of' if field == 'Typing_Version' else 'in'} {inside}" if inside else ""
    shown, *others = entry["spellings"]
    named = [f"“{item['text']}” ({plural(item['rows'], 'row')})" for item in others[:NAMED_SPELLINGS]]
    if len(others) > NAMED_SPELLINGS:
        named.append(f"and {len(others) - NAMED_SPELLINGS} more {IN_THE_CSV}")
    return (f"{FIELD_WORDS[field]} “{shown['text']}”{where} ({plural(shown['rows'], 'row')}), also written "
            + ", ".join(named))


def lookalike_part(entry):
    """One group of look-alike genotypes in the note: its typing context, then its spellings and their rows."""

    named = [f"“{item['text']}” ({plural(item['rows'], 'row')})" for item in entry["spellings"][:NAMED_SPELLINGS]]
    if len(entry["spellings"]) > NAMED_SPELLINGS:
        named.append(f"{len(entry['spellings']) - NAMED_SPELLINGS} more {LOOKALIKES_IN_THE_CSV}")
    return (f"in {merged_within(entry)}, " + ", ".join(named[:-1]) + " and " + named[-1]
            + " are counted as separate genotypes")


def capped(parts, overflow):
    """At most NAMED_LABELS parts of the note, then how many more the overview CSV lists."""

    if len(parts) <= NAMED_LABELS:
        return parts
    return parts[:NAMED_LABELS] + [f"and {len(parts) - NAMED_LABELS} more {overflow}"]


def spelling_text(merged, scope_name, separate=()):
    """The note every output prints about label spellings ("" when no label has several spellings).

    First the labels counted together (`merged`), then the look-alike genotypes counted separately (`separate`,
    Amendment 1). The closing sentence about stored values is said once, only when something was counted together.
    """

    sentences = []
    if merged:
        sentences.append(f"In the whole {scope_name}, spellings that differ only in letter case or spaces are counted "
                         "as one label: " + "; ".join(capped([spelling_part(entry) for entry in merged], IN_THE_CSV))
                         + ".")
    if separate:
        sentences.append(GENOTYPES_EXACT
                         + "; ".join(capped([lookalike_part(entry) for entry in separate], LOOKALIKES_IN_THE_CSV))
                         + ". If they are one genotype, correct the register.")
    if merged:
        sentences.append("Every row keeps its own spelling; no value was rewritten.")
    return " ".join(sentences)


def whole_scope(table):
    """What the unfiltered rows hold: totals, the outcome chart's date field, the chart ranking, the labels
    counted together and the look-alike genotypes (decided here, on the rows before any filter, so a filter never
    changes a shown spelling or the note)."""

    merged = merged_labels(table)
    lookalikes = lookalike_labels(table, merged)
    table = counted_as(table, merged)
    individual = table[table["Sample_Kind"].eq("individual")]
    parts = accepted_parts(individual)
    column = source_column(table)
    sites = sorted(set(table["Location_Name"]) - {""}) if "Location_Name" in table else []
    has_blank_site = "Location_Name" in table and bool(table["Location_Name"].eq("").any())
    return {"specimens": len(table), "individual": len(individual), "pooled": len(table) - len(individual),
            "received": int(individual["Received_Date"].ne("").sum()), "sequenced": int(parts["sequenced"].sum()),
            "usable": int(parts["accepted"].sum()),
            "outcome_date_field": ("received" if individual["Received_Date_Value"].notna().any() else "collected"),
            "ranking": genotype_ranking(individual),
            # Every (scheme, version) the rows state, so a chosen context key is read back exactly.
            "contexts": sorted(set(zip(individual["Typing_Scheme"], individual["Typing_Version"])) - {("", "")}),
            "sites": sites + ([NOT_STATED] if has_blank_site else []),
            "sources": sorted(set(table[column]) - {""}) if column else [],
            "label_spellings": merged, "label_lookalikes": lookalikes}


def listed(values):
    return ", ".join(str(value) for value in values)


def selection_text(start, end, sites, sources):
    """The selection sentence; it names the date field, because the filter is on the collection date."""

    parts = []
    if start is not None and end is not None:
        parts.append(f"specimens collected {start:%Y-%m-%d} to {end:%Y-%m-%d}")
    elif start is not None:
        parts.append(f"specimens collected on or after {start:%Y-%m-%d}")
    elif end is not None:
        parts.append(f"specimens collected on or before {end:%Y-%m-%d}")
    if sites:
        parts.append(("site " if len(sites) == 1 else "sites ") + listed(sites))
    if sources:
        parts.append(("source " if len(sources) == 1 else "sources ") + listed(sources))
    return "; ".join(parts)


def site_key(text):
    """The key a site is selected by (letter case and spaces ignored; "Not stated" only as written)."""

    return merge_key("Location_Name", text)


def select_scope(register, date_from=None, date_to=None, sites=None, sources=None):
    """The register rows inside a date range, sites and sources -> (register copy, selection).

    - Dates filter on Collection_Date (YYYY-MM-DD, both ends included). A year or month counts as inside when
      the whole of it lies in the range; otherwise it cannot be decided and the specimen is left out and counted.
    - `sites` are Location_Name values compared ignoring letter case and spaces (since 2026-12-04; the selection
      names each with its shown spelling). "Not stated" selects rows without a site and is matched only as
      written. `sources` are exact source-system names (saved studies only; a one-off register has no source
      column). The returned rows keep every value as written.
    - Pooled rows follow the same filters. A typing context is not a row filter (see `build_overview`).
    - Every excluded specimen is counted once, under the first filter that leaves it out (source, site, date).

    The selection also keeps the totals of all rows and the whole-scope chart ranking, so a filtered overview
    can show both and keeps its colors. Raises ValueError for an unreadable date or a reversed range.
    """

    table = register["table"]
    if table is None:  # a register with problems has no rows to select
        return register, None
    start, end = read_day(date_from, "start"), read_day(date_to, "end")
    if start is not None and end is not None and start > end:
        raise ValueError("The start date of the selection is after its end date.")
    # One name given as plain text is one name (a string would otherwise be read letter by letter).
    sites, sources = ([values] if isinstance(values, str) else values or [] for values in (sites, sources))
    sites = [str(value).strip() for value in sites if str(value).strip()]
    sources = [str(value).strip() for value in sources if str(value).strip()]
    whole = whole_scope(table)
    # A site written in another spelling is the same site: it is named with its shown spelling (once).
    sites = list(dict.fromkeys(matching(site, whole["sites"], "Location_Name") or site for site in sites))
    excluded = {"other_source": 0, "other_site": 0, "outside_dates": 0, "no_collection_date": 0,
                "partial_date_undecided": 0}
    keep = pd.Series(True, index=table.index)
    column = source_column(table)
    if sources:
        inside = table[column].isin(sources) if column else pd.Series(False, index=table.index)
        excluded["other_source"] = int((keep & ~inside).sum())
        keep &= inside
    if sites:
        # Compared by key; "Not stated" keeps its own text as its key, so it selects exactly the blank rows (and
        # a site written exactly "Not stated"), as before.
        names = table["Location_Name"].replace("", NOT_STATED).map(site_key)
        inside = names.isin({site_key(site) for site in sites})
        excluded["other_site"] = int((keep & ~inside).sum())
        keep &= inside
    if start is not None or end is not None:
        decisions = pd.Series([date_decision(text, day, start, end) for text, day in
                               zip(table[DATE_FIELD], table[DATE_FIELD + "_Value"])], index=table.index, dtype=object)
        for outcome, key in [("outside", "outside_dates"), ("undated", "no_collection_date"),
                             ("partial", "partial_date_undecided")]:
            excluded[key] = int((keep & decisions.eq(outcome)).sum())
        keep &= decisions.eq("in")
    active = bool(sites or sources or start is not None or end is not None)
    selection = {"active": active, "date_field": DATE_FIELD,
                 "date_from": None if start is None else f"{start:%Y-%m-%d}",
                 "date_to": None if end is None else f"{end:%Y-%m-%d}",
                 "sites": sites, "sources": sources, "total": len(table), "included": int(keep.sum()),
                 "excluded": excluded, "text": selection_text(start, end, sites, sources),
                 "whole": whole}
    return {**register, "table": table[keep].copy()}, selection


EXCLUSION_LABELS = [("other_source", "from another source"), ("other_site", "at another site"),
                    ("outside_dates", "collected outside the dates"),
                    ("no_collection_date", "without a collection date"),
                    ("partial_date_undecided", "with a year or month that is only partly in the range")]


def describe_selection(selection, scope_name, terms=None):
    """Add the sentences every output prints for a selection (`totals` keeps the whole scope in view)."""

    terms = terms or WHOLE_GENOME
    whole = selection["whole"]
    if not selection["active"]:
        selection["text"] = ""
        selection["label"] = f"Whole {scope_name} (no filter)"
        selection["totals"] = ""
        return selection
    left_out = [f"{count:,} {label}" for key, label in EXCLUSION_LABELS
                for count in [selection["excluded"].get(key, 0)] if count]
    selection["label"] = "Filtered view: " + selection["text"]
    selection["totals"] = (
        f"{selection['included']:,} of {selection['total']:,} specimen(s) of the whole {scope_name} are in this "
        "selection" + (" (left out: " + "; ".join(left_out) + ")" if left_out else "") + ". "
        f"Whole {scope_name}: {whole['individual']:,} individual specimen(s), {whole['received']:,} with a receipt "
        f"date, {whole['sequenced']:,} sequenced, {whole['usable']:,} with a usable {terms['noun']}"
        + (f"; {whole['pooled']:,} pooled specimen(s)" if whole["pooled"] else "") + ".")
    return selection


# ---------------------------------------------------------------------------
# Register accounting
# ---------------------------------------------------------------------------

def scope_wording(context):
    """The words that follow the declared genome scope (a partial region is not a whole genome).

    The one helper for this term: cards, summary, panels, chart captions and labels, the figure, the PDF and the
    CSV labels all take "one" / "many" ("genome(s)", or "sequence(s)" for a partial-region or segmented scope)
    from here. A whole-genome (or undeclared) scope keeps the original wording exactly.
    """

    scope = (context or {}).get("genome_scope")
    region = str((context or {}).get("region") or "").strip()
    if scope == "partial_region":
        named = f"partial region: {region}" if region else "partial region"
        return {"usable": f"Usable representative sequences ({named})", "noun": "representative sequence",
                "recovery": "Sequence recovery (partial region)", "one": "sequence", "many": "sequences",
                "note": "A partial-region sequence is not a whole genome; this is not whole-genome recovery."}
    if scope == "segmented":
        return {"usable": "Usable representative sequences (segmented genome)", "noun": "representative sequence",
                "recovery": "Sequence recovery (segment records)", "one": "sequence", "many": "sequences",
                "note": "Segments are not counted as complete genomes; this is not whole-genome recovery."}
    return {"usable": "Usable representative genomes", "noun": "representative genome", "recovery": "Genome recovery",
            "one": "genome", "many": "genomes", "note": ""}


WHOLE_GENOME = scope_wording(None)


def terms_of(overview):
    """The scope words of an overview (an object saved before they existed: its declared context, else genomes)."""

    return overview.get("terms") or scope_wording(overview.get("context"))


def not_prevalence(terms=None):
    """NOT_PREVALENCE in the scope's words (the same sentence for a whole-genome scope)."""

    return f"Composition among sampled {(terms or WHOLE_GENOME)['many']}, not population prevalence."


def individual_metrics(rows, ids, cohort="Individual specimens in the uploaded register", context=None):
    """Cards and supporting values for individual specimens in the register."""

    context = context or {}
    wording = scope_wording(context)
    registered = len(rows)
    received_rows = rows["Received_Date"].ne("")
    received = int(received_rows.sum())
    parts = accepted_parts(rows)
    sequenced, passed, failed, unresolved = parts["sequenced"], parts["passed"], parts["failed"], parts["unresolved"]
    accepted = parts["accepted"]
    not_sequenced = int(rows["Sequenced"].eq("no").sum())
    sequencing_unknown = int(rows["Sequenced"].eq("unknown").sum())
    pass_without_representative = int((passed & ~parts["has_representative"]).sum())
    linked = accepted & rows["Representative_Sequence_ID"].isin(ids["sequences"])
    rules = sorted(set(rows.loc[passed | failed, "Genome_QC_Rule"]) - {""})
    rule_text = (f"Laboratory-reported QC outcome (rule: {', '.join(rules)})" if rules else
                 "Laboratory-reported QC outcome; no QC rule was stated")
    if pass_without_representative and rules:
        rule_text += f"; {pass_without_representative} pass(es) name no representative sequence and are not counted"

    # Missing is not zero: a Sequenced (or QC) column that is absent or blank for every specimen gives no count.
    # An explicit "no" (or "pending") is a stated outcome and keeps its count.
    status_missing = bool(registered) and sequencing_unknown == registered
    qc_missing = bool(sequenced.any()) and bool(rows.loc[sequenced, "Genome_QC_Status"].eq("unknown").all())
    waiting = " · ".join(([] if status_missing else [f"{not_sequenced:,} not yet sequenced"])
                         + ([f"{sequencing_unknown:,} sequencing status unknown"] if sequencing_unknown else []))
    if context.get("receipt_by_contract"):
        # The study declares that every specimen of its sources was received: receipt by contract, not by date.
        received_card = metric("received", "Specimens received (per source contract)", registered, scope=cohort,
                               source="Study context: every specimen in the study's sources was received",
                               detail=waiting)
    elif received == registered:
        received_card = metric("received", "Specimens received", received, source="Register: Received_Date",
                               scope=cohort, detail=waiting)
    elif received:
        received_card = metric("received", "Specimens received", received, source="Register: Received_Date",
                               scope=cohort, detail=f"of {registered:,} registered; {registered - received:,} have no "
                                                    "receipt date")
    else:
        received_card = metric("registered", "Specimens registered", registered, source="Register rows",
                               scope=cohort, detail="No receipt dates supplied, so 'received' is not claimed")
    not_provided = (f"the sequencing status was not provided (unknown for all {plural(registered, 'specimen')})"
                    if status_missing else
                    f"the genome-QC outcome was not provided (unknown for all "
                    f"{plural(int(sequenced.sum()), 'sequenced specimen')})" if qc_missing else "")
    sequenced_card = metric(
        "sequenced", "Specimens sequenced", int(sequenced.sum()), source="Register: Sequenced = yes", scope=cohort,
        numerator=int(sequenced.sum()), denominator=registered, available=not status_missing,
        reason=f"Not shown because {not_provided}.",
        # What the note counts, in the contract's terms: QC fails, and QC passes without a representative sequence
        # (neither is a usable representative genome), then the unresolved and the unknown.
        detail="" if status_missing else " · ".join(
            ([] if qc_missing else [f"{int(failed.sum()):,} failed QC"])  # no QC column: no count of fails
            + ([f"{pass_without_representative:,} QC pass{' names' if pass_without_representative == 1 else 'es name'} "
                "no representative sequence"] if pass_without_representative else [])
            + ([f"{int(unresolved.sum()):,} QC pending or unknown"] if unresolved.any() else [])
            + ([f"{sequencing_unknown:,} status unknown"] if sequencing_unknown else [])))
    usable_card = metric(
        "usable", wording["usable"], int(accepted.sum()), source=rule_text, scope=cohort,
        available=not not_provided, reason=f"Not shown because {not_provided}.",
        detail="" if not_provided else
        f"{int(linked.sum()):,} linked to sequences analyzed in {ids.get('label', 'this run')}")

    reasons = []
    if status_missing:
        reasons.append(not_provided)
    elif not sequenced.any():
        reasons.append("no individual specimen is recorded as sequenced (the denominator would be 0)")
    if unresolved.any():
        reasons.append(f"{int(unresolved.sum()):,} sequenced specimen(s) have no final QC outcome (pending or unknown)")
    if pass_without_representative:
        reasons.append(f"{pass_without_representative:,} QC pass(es) name no representative sequence")
    known = int((passed | failed).sum())
    if not reasons:
        recovery_detail = f"{int(accepted.sum()):,} / {int(sequenced.sum()):,} sequenced specimens"
        if sequencing_unknown:  # they are in neither the numerator nor the denominator
            recovery_detail += (f"; {sequencing_unknown:,} specimen(s) with unknown sequencing status are not in the "
                                "denominator")
        if len(rules) > 1:
            recovery_detail += f"; outcomes were reported under {len(rules)} QC rules"
    elif known and unresolved.any() and not pass_without_representative:
        recovery_detail = (f"Known outcomes only: {int(accepted.sum()):,} / {known:,} "
                           f"({percent_text(int(accepted.sum()), known)}), leaving out {int(unresolved.sum()):,} unresolved")
    else:
        recovery_detail = ""
    recovery_card = metric(
        "recovery", wording["recovery"], None, available=not reasons, numerator=int(accepted.sum()),
        denominator=int(sequenced.sum()), rate=True, source=rule_text, scope=cohort, detail=recovery_detail,
        reason="Not shown because " + "; ".join(reasons) + "." if reasons else "")
    statuses = {"registered": registered, "received": received, "sequenced": int(sequenced.sum()),
                "not_sequenced": not_sequenced, "sequencing_unknown": sequencing_unknown,
                "qc_pass": int(passed.sum()), "qc_fail": int(failed.sum()), "qc_unresolved": int(unresolved.sum()),
                "pass_without_representative": pass_without_representative, "accepted": int(accepted.sum()),
                "accepted_linked": int(linked.sum()), "qc_rules": rules,
                # Why no genome can be counted as accepted ("" when the statuses were supplied); the composition,
                # the typing note and the CSV status rows read it (a saved overview without it reads "").
                "not_provided": not_provided}
    return [received_card, sequenced_card, usable_card, recovery_card], statuses, accepted


def outcome_source(statuses, context):
    """Where the usable-genome, recovery and genotype figures come from (shown beside them everywhere)."""

    context = context or {}
    rules = list(statuses.get("qc_rules", []))
    declared = context.get("qc_source")
    parts = ["QC outcomes: " + QC_SOURCES.get(declared, QC_SOURCES["imported"])]
    if len(rules) == 1:
        parts.append(f"QC rule: {rules[0]}")
    elif rules:
        parts.append(f"{len(rules)} QC rules in this scope ({', '.join(rules)}); the counts pool them")
    elif statuses.get("qc_pass") or statuses.get("qc_fail"):
        parts.append("no QC rule was stated")
    policy = str(context.get("qc_policy") or "").strip()
    if policy:
        # Compared ignoring letter case and spaces (since 2026-12-04): a saved policy in another spelling is the same.
        different = rules and {label_key(rule) for rule in rules} != {label_key(policy)}
        parts.append(f"declared QC policy: {policy}"
                     + (" (the register rows state a different rule)" if different else ""))
    typing = "Genotypes: as reported by the laboratory"
    if context.get("typing_source"):
        typing += f" (typing source: {context['typing_source']})"
    wording = scope_wording(context)
    return {"qc": declared or "imported", "declared": bool(declared), "rules": rules, "policy": policy,
            "note": wording["note"],
            "text": "; ".join(parts) + ". " + typing + ". Not computed or verified by this application."
                    + (" " + wording["note"] if wording["note"] else "")}


# ---------------------------------------------------------------------------
# Genotype composition: one summary per typing context
# ---------------------------------------------------------------------------

def place_undeclared(keys, declared):
    """Which context the accepted genomes WITHOUT a Typing_Scheme join -> (key or None, how).

    Only a declaration places them: the declared scheme and version, or the declared scheme when exactly one
    context of that scheme exists ("declared"). A declaration that fits no single context places them nowhere
    ("conflict"). Without a declaration they stay outside every denominator ("outside"), also when only one
    context exists: a genome is never placed in a scheme by assumption (IMPLEMENTATION_PROMPT section 6).
    The declared scheme and version are compared ignoring letter case and spaces (since 2026-12-04), so a saved
    setting written in another spelling still names its context.
    """

    scheme = str((declared or {}).get("scheme") or "").strip()
    version = str((declared or {}).get("version") or "").strip()
    if scheme:
        named = [key for key in keys if label_key(key[0]) == label_key(scheme)
                 and (not version or label_key(key[1]) == label_key(version))]
        if len(named) == 1:
            return named[0], "declared"
        if not keys:
            return (scheme, version), "declared"  # no row states a scheme: the declaration is the context
        return None, "conflict"
    return None, "outside"


def version_text(version):
    return version or "version not stated"


def composition_rows(members, ranking):
    """Every genotype among `members` with its share, most frequent first, "Unassigned" last."""

    total = len(members)
    assigned = members[members["Genotype"].ne("")]
    counts = assigned["Genotype"].value_counts()
    rank = {name: index for index, name in enumerate(ranking)}
    rows = [{"genotype": name, "count": int(counts[name]), "percent": percent(int(counts[name]), total),
             "color": (GENOTYPE_COLORS[rank[name]] if rank.get(name, CHART_CATEGORIES) < CHART_CATEGORIES
                       else OTHER_COLOR)}
            for name in sorted(counts.index, key=lambda name: (-counts[name], name))]
    unassigned = total - len(assigned)
    rows.append({"genotype": UNASSIGNED, "count": unassigned, "percent": percent(unassigned, total),
                 "color": UNASSIGNED_COLOR})
    for row in rows:
        row["display"] = f"{row['count']:,} / {total:,} ({percent_label(row['percent'])})"
    return rows


def chart_rows(rows, ranking, terms=None):
    """The rows a chart draws: the named categories, one "Other (k categories)", then "Unassigned".

    Named = the first CHART_CATEGORIES of the whole-scope ranking. "Unassigned" is always its own row and is
    never part of "Other". Returns (display rows, grouping sentence or "").
    """

    named = set(ranking[:CHART_CATEGORIES])
    shown = [row for row in rows[:-1] if row["genotype"] in named]
    rest = [row for row in rows[:-1] if row["genotype"] not in named]
    if not rest:
        return list(rows), ""
    total = sum(row["count"] for row in rows)
    count = sum(row["count"] for row in rest)
    other = {"genotype": f"Other ({plural(len(rest), 'category', 'categories')})", "count": count,
             "percent": percent(count, total), "color": OTHER_COLOR,
             "display": f"{count:,} / {total:,} ({percent_label(percent(count, total))})",
             "grouped": [row["genotype"] for row in rest]}
    note = (f"Charts name the {CHART_CATEGORIES} most frequent categories of the whole scope; "
            f"{plural(len(rest), 'other category', 'other categories')} ({plural(count, (terms or WHOLE_GENOME)['one'])}) "
            "are drawn together "
            "as \"Other\". Every category is listed in the table and the CSV.")
    return shown + [other, rows[-1]], note


def context_summary(scheme, version, members, ranking, several, joined, how, terms=None):
    """The composition of one typing context (`members` = accepted genomes counted in its denominator)."""

    one, many = (terms or WHOLE_GENOME)["one"], (terms or WHOLE_GENOME)["many"]
    total = len(members)
    assigned = int(members["Genotype"].ne("").sum())
    label = f"{scheme} ({version_text(version)})"
    declaring = several or how in {"outside", "conflict"}  # the denominator holds only genomes stating this scheme
    summary = {"key": context_key(scheme, version), "scheme": scheme, "version": version_text(version),
               "denominator": total, "assigned": assigned, "unassigned": total - assigned, "selected": False,
               "declared_unassigned": joined if how == "declared" else 0, "among_declaring": declaring,
               "rows": [], "chart_rows": [], "grouping": "", "available": bool(assigned), "reason": ""}
    detail = f"{assigned:,} assigned · {total - assigned:,} unassigned"
    if declaring:
        detail += f"; among {many} declaring this scheme"
    summary["coverage"] = metric(  # every context has its coverage, also when no genome is typed yet
        "typing", "Typing coverage", None, numerator=assigned, denominator=total, rate=True,
        source=f"Register: {label}", detail=detail,
        scope=(f"Accepted representative {many} declaring this scheme" if declaring
               else f"Accepted representative individual {many}"))
    if not assigned:
        summary["reason"] = f"None of the {total:,} usable {many} has a genotype in the register (all unassigned)."
        return summary
    if not ranking:  # no whole-scope ranking was given: rank within these genomes
        counts = members.loc[members["Genotype"].ne(""), "Genotype"].value_counts()
        ranking = sorted(counts.index, key=lambda name: (-counts[name], name))
    summary["rows"] = composition_rows(members, ranking)
    summary["chart_rows"], summary["grouping"] = chart_rows(summary["rows"], ranking, terms)
    return summary


def typing_contexts(eligible, declared=None, selected=None, ranking=None, terms=None, pairs=()):
    """(headline genotype dict, [context summaries], typing summary, headline genomes) for `eligible`.

    A context is a (Typing_Scheme, Typing_Version) declared on accepted genomes; contexts are never merged.
    (Since 2026-12-04 `eligible` is a counting copy in which spellings of one scheme or version that differ only
    in letter case or spaces are already written alike, so they are one context.)
    The headline is the only context, or the one chosen with `selected` (a context key); with several contexts
    and no choice it is unavailable and says the schemes are not combined. `pairs`: the (scheme, version)
    pairs of the whole scope, to name a chosen context exactly.
    """

    total = len(eligible)
    ranking = ranking or {}
    terms = terms or WHOLE_GENOME
    one, many = terms["one"], terms["many"]
    stated = eligible[eligible["Typing_Scheme"].ne("")]
    undeclared = eligible[eligible["Typing_Scheme"].eq("")]
    keys = sorted(set(zip(stated["Typing_Scheme"], stated["Typing_Version"])))
    target, how = place_undeclared(keys, declared)
    if how == "outside" and not len(undeclared):
        how = "none"  # every accepted genome states its scheme: nothing is left out
    if target is not None and target not in keys and len(undeclared):
        keys = sorted(keys + [target])
    several = len(keys) > 1
    contexts, genomes = [], {}
    for scheme, version in keys:
        members = stated[stated["Typing_Scheme"].eq(scheme) & stated["Typing_Version"].eq(version)]
        joined = len(undeclared) if (scheme, version) == target else 0
        if joined:
            members = pd.concat([members, undeclared])
        key = context_key(scheme, version)
        genomes[key] = members
        contexts.append(context_summary(scheme, version, members, ranking.get(key, []), several, joined, how,
                                        terms))
    typed = int(eligible["Genotype"].ne("").sum())
    outside = len(undeclared) if target is None else 0
    summary = {"accepted": total, "typed": typed, "undeclared": len(undeclared), "outside": outside,
               "placement": how if len(undeclared) else "none", "contexts": len(contexts), "text": ""}
    notes = []
    if several or (outside and how in {"outside", "conflict"}):
        notes.append(f"Typed under any scheme: {typed:,} of all {total:,} accepted {many}; "
                     f"{len(undeclared):,} {'states' if len(undeclared) == 1 else 'state'} no scheme.")
    if outside and how == "conflict":
        wanted = f"{declared.get('scheme')} ({version_text(str(declared.get('version') or ''))})"
        notes.append(f"{plural(outside, 'accepted ' + one)} without a typing scheme on the row "
                     f"{'is' if outside == 1 else 'are'} in no denominator: the declared typing context ({wanted}) "
                     "matches no single scheme and version in these data.")
    elif outside:
        notes.append(f"The {plural(outside, one)} that {'states' if outside == 1 else 'state'} no typing scheme "
                     f"{'is' if outside == 1 else 'are'} outside every denominator. To include "
                     f"{'it' if outside == 1 else 'them'}, state the typing scheme on those rows, or declare the "
                     "study's typing scheme in a saved study.")
    elif len(undeclared) and how == "declared" and contexts:
        notes.append(f"{plural(len(undeclared), one)} without a typing scheme on the row "
                     f"{'is' if len(undeclared) == 1 else 'are'} counted under the declared typing context.")
    summary["text"] = " ".join(notes)

    chosen = (next((item for item in contexts if item["key"] == selected), None) if selected
              else contexts[0] if len(contexts) == 1 else None)
    if not total:
        headline = {"available": False, "denominator": 0, "rows": [],
                    "reason": f"No individual specimen has an accepted {terms['noun']}."}
    elif selected and chosen is None:  # a chosen context is never replaced by another one
        scheme, version = split_context(selected, pairs)
        names = "; ".join(f"{item['scheme']} {item['version']} ({item['assigned']})" for item in contexts)
        headline = {"available": False, "denominator": total, "rows": [], "chosen": selected,
                    "reason": f"No accepted {one} in this scope declares the chosen typing context {scheme} "
                              f"({version_text(version)})."
                              + (f" Typing contexts in this scope: {names}; they are not combined." if names else "")}
    elif not contexts:
        headline = {"available": False, "denominator": total, "rows": [],
                    "reason": f"None of the {total:,} usable {many} has a genotype in the register (all unassigned)."}
    else:
        if chosen is not None:
            chosen["selected"] = True
            headline = dict(chosen)
        else:
            # "scheme version: n assigned", no inner brackets (the reason is also quoted inside a gap line)
            names = "; ".join(f"{item['scheme']} {item['version']}: {item['assigned']} assigned" for item in contexts)
            headline = {"available": False, "denominator": total, "rows": [], "schemes": names,
                        "reason": f"Genotypes come from different typing schemes or versions ({names}); they are not "
                                  "combined. Each scheme and version is summarized separately."}
    headline["note"] = summary["text"]
    return headline, contexts, summary, genomes.get(headline.get("key"), eligible)


def typing_outside(individual, accepted, pooled, terms=None, not_provided=""):
    """Typing reported for specimens that are not in any composition: kept and counted, never a second chart.

    Individual specimens with a Genotype that are not accepted representative genomes (for example a typed
    partial region, or a genome that failed QC), and genotype labels on pooled rows. `not_provided` says why
    acceptance is not known (a sequencing or QC status that was not supplied); the note then says so instead.
    """

    rows = []
    groups = [("individual", individual[~accepted & individual["Genotype"].ne("")] if len(individual) else individual),
              ("pooled", pooled[pooled["Genotype"].ne("")] if len(pooled) else pooled)]
    for kind, table in groups:
        for (scheme, version, genotype), group in table.groupby(["Typing_Scheme", "Typing_Version", "Genotype"],
                                                                 sort=True):
            rows.append({"sample_kind": kind, "scheme": scheme or "no scheme stated",
                         "version": version_text(version), "genotype": genotype, "count": len(group)})
    counts = {kind: sum(row["count"] for row in rows if row["sample_kind"] == kind) for kind, _ in groups}
    parts = []
    if counts["individual"] and not_provided:  # acceptance is not known: never "no accepted genome"
        parts.append(f"{plural(counts['individual'], 'typed individual specimen')} "
                     f"{'is' if counts['individual'] == 1 else 'are'} not in a composition because {not_provided}")
    elif counts["individual"]:
        parts.append(f"{plural(counts['individual'], 'typed individual specimen')} "
                     f"{'has' if counts['individual'] == 1 else 'have'} no accepted "
                     f"{(terms or WHOLE_GENOME)['noun']}")
    if counts["pooled"]:
        parts.append(f"{plural(counts['pooled'], 'pooled row')} "
                     f"{'carries' if counts['pooled'] == 1 else 'carry'} a genotype label")
    text = ("; ".join(parts) + ". This typing is kept as reported and exported, and is not part of the composition."
            if parts else "")
    return {"individual": counts["individual"], "pooled": counts["pooled"], "rows": rows, "text": text}


# ---------------------------------------------------------------------------
# Time series: weekly rows are the record; charts may draw them by month
# ---------------------------------------------------------------------------

def time_bins(dates):
    """How a chart bins `dates`: ("week" | "month", label of every date, every bin from first to last).

    Months are taken from the dates themselves, never from week starts (a week can cross a month boundary).
    Bins without specimens are kept in the list so a gap in time is visible in the chart.
    """

    weeks = week_start(dates)
    span = (weeks.max() - weeks.min()).days // 7 + 1
    if span > MONTH_AFTER_WEEKS:
        months = dates.dt.to_period("M")
        every = pd.period_range(months.min(), months.max(), freq="M")
        return "month", months.astype(str), [str(period) for period in every]
    every = pd.date_range(weeks.min(), weeks.max(), freq="7D")
    return "week", weeks.dt.strftime("%Y-%m-%d"), [day.strftime("%Y-%m-%d") for day in every]


def genotype_over_time(members, genotype, terms=None):
    """Genotype counts per collection week among the same eligible genomes (descriptive)."""

    if not genotype["available"]:
        return {"available": False, "reason": genotype["reason"], "weeks": [], "undated": 0}
    dated = members[members["Collection_Date_Value"].notna()]
    undated = len(members) - len(dated)
    if dated.empty:
        return {"available": False, "reason": f"No usable {(terms or WHOLE_GENOME)['one']} has a complete collection "
                                              "date.", "weeks": [],
                "undated": undated}
    names = [row["genotype"] for row in genotype["rows"]]
    labels = dated["Genotype"].replace("", UNASSIGNED)

    def counted(group_labels, categories):
        return {name: int(group_labels.eq(name).sum()) for name in categories}

    weeks = [{"week": start.strftime("%Y-%m-%d"), "n": len(group), "counts": counted(labels[group.index], names)}
             for start, group in dated.groupby(week_start(dated["Collection_Date_Value"]), sort=True)]
    # The chart draws the display categories: named ones, "Other", "Unassigned".
    display = genotype.get("chart_rows") or genotype["rows"]
    grouped = {name: row["genotype"] for row in display for name in row.get("grouped", [])}
    shown = labels.map(lambda name: grouped.get(name, name))
    categories = [row["genotype"] for row in display]
    unit, bin_of, every = time_bins(dated["Collection_Date_Value"])
    bins = [{"start": start, "n": int(bin_of.eq(start).sum()), "counts": counted(shown[bin_of.eq(start)], categories)}
            for start in every]
    timeline = {"available": True, "reason": "", "weeks": weeks, "undated": undated, "date_field": "collection date",
                "genotypes": names, "colors": {row["genotype"]: row["color"] for row in genotype["rows"]},
                "bin": unit, "chart": {"bin": unit, "categories": categories, "bins": bins,
                                       "colors": {row["genotype"]: row["color"] for row in display}}}
    if unit == "month":
        timeline["months"] = [{"month": start, "n": int(bin_of.eq(start).sum()),
                               "counts": counted(labels[bin_of.eq(start)], names)}
                              for start in every if bin_of.eq(start).any()]
    return timeline


def outcome_counts(group, accepted):
    sequenced = group["Sequenced"].eq("yes")
    return {"registered": len(group), "sequenced": int(sequenced.sum()), "usable": int(accepted[group.index].sum()),
            "unresolved": int((sequenced & group["Genome_QC_Status"].isin({"pending", "unknown"})).sum())}


def outcomes_over_time(rows, accepted, field=None):
    """Sequencing outcomes per received week (or collection week when no receipt dates): a cohort chart.

    `field` ("received" or "collected") is the date field chosen on the unfiltered scope, so the chart keeps
    its meaning under a filter.
    """

    field = field or ("received" if rows["Received_Date_Value"].notna().any() else "collected")
    column = "Received_Date_Value" if field == "received" else "Collection_Date_Value"
    dated = rows[rows[column].notna()]
    if dated.empty:
        return {"available": False, "reason": "No specimen has a complete receipt or collection date.", "weeks": [],
                "undated": len(rows), "date_field": field}
    weeks = [{"week": start.strftime("%Y-%m-%d"), **outcome_counts(group, accepted)}
             for start, group in dated.groupby(week_start(dated[column]), sort=True)]
    unit, bin_of, every = time_bins(dated[column])
    empty = {"registered": 0, "sequenced": 0, "usable": 0, "unresolved": 0}
    bins = [{"start": start, **(outcome_counts(dated[bin_of.eq(start)], accepted) if bin_of.eq(start).any() else empty)}
            for start in every]
    outcomes = {"available": True, "reason": "", "weeks": weeks, "undated": len(rows) - len(dated),
                "date_field": field, "bin": unit, "chart": {"bin": unit, "bins": bins}}
    if unit == "month":
        outcomes["months"] = [{"month": row["start"], **{key: row[key] for key in empty}}
                              for row in bins if row["registered"]]
    return outcomes


def pooled_summary(rows, ids, linked=True):
    """Pooled specimens of the register; they link to a pooled analysis only by Specimen_ID."""

    if rows.empty:
        return None
    analyzed = bool(ids["pooled_libraries"] or ids["pooled_specimens"] or ids["pooled_specimen_column"])
    matched = rows["Specimen_ID"].isin(ids["pooled_specimens"]) if ids["pooled_specimen_column"] else None
    if matched is not None:
        note = "Linked by Specimen_ID in the pooled variant files."
    elif not linked:
        note = "Links to a pooled analysis appear after a detailed analysis has run."
    elif analyzed:
        note = ("The pooled variant files give no Specimen_ID, so pooled register rows are not linked to the pooled "
                "analysis (library IDs are never treated as specimen IDs).")
    else:  # nothing pooled was analyzed: say what would link them, not what a missing file lacks
        note = "Pooled register rows are linked when a pooled variant table with a Specimen_ID column is analyzed."
    unknown = int(rows["Sequenced"].eq("unknown").sum())
    return {"registered": len(rows), "received": int(rows["Received_Date"].ne("").sum()),
            # None: the status is unknown for every pooled specimen, so no count is stated (never "0 sequenced")
            "sequenced": None if unknown == len(rows) else int(rows["Sequenced"].eq("yes").sum()),
            "sequencing_unknown": unknown,
            "linked": int(matched.sum()) if matched is not None else None, "link_note": note,
            "variant_files_analyzed": analyzed}


# ---------------------------------------------------------------------------
# The overview object
# ---------------------------------------------------------------------------

def build_overview(result, register=None, source_label=UPLOADED, analysis_time=None, ids=None, linked=True, *,
                   selection=None, typing=None, declared_typing=None, synthetic=None, nextstrain=None,
                   provenance=None, context=None):
    """The one surveillance overview object. `register` is genomics.surveillance_register.parse_register output.

    `ids` (optional) gives the analyzed sequence and pooled specimen IDs directly, for a retained study whose
    detailed analysis ran at an earlier revision (studies.state). `linked=False` says no detailed analysis exists
    yet, so no linkage to analyzed sequences is reported (rather than "0 linked").

    Keyword arguments (all optional; the result keeps every key it had before them):
    - `selection`: the second value of `select_scope` when `register` is its first (a filtered view).
    - `typing`: the key of the typing context to show as the headline composition (a cohort choice, not a row
      filter). `declared_typing`: {"scheme", "version"} declared for the study; it places genomes that state
      no scheme. When omitted it is read from `context`.
    - `synthetic`: True/False; None derives it from the label, as before.
    - `nextstrain`: a link record in the shape of `nextstrain_link()`; None uses the server-wide link.
    - `provenance`: study, revision, sources, import and analysis facts for the provenance block. It may also
      carry "source_label", "scope", "context" and "nextstrain" (a study run passes everything it knows this way).
    - `context`: the study's declared scientific context (pathogen, genome_scope, region, qc_policy, qc_source,
      typing_scheme, typing_version, typing_source, receipt_by_contract). Missing means not specified.
    """

    ids = ids or analyzed_ids(result)
    synthetic = (source_label == SYNTHETIC) if synthetic is None else bool(synthetic)
    analysis_time = analysis_time or utc_now()
    provenance = dict(provenance or {})
    source_label = provenance.pop("source_label", None) or source_label
    if synthetic and provenance.get("study"):  # a saved study's explicit flag: named once, never an "example"
        source_label = SIMULATED_STUDY
    nextstrain = nextstrain or provenance.pop("nextstrain", None)  # a study run passes its own connection
    context = dict(context or provenance.get("context") or {})
    terms = scope_wording(context)
    if declared_typing is None and context.get("typing_scheme"):
        declared_typing = {"scheme": context["typing_scheme"], "version": context.get("typing_version") or ""}
    record = {"study": None, "revision": None, "sources": [], "last_import": None, "analysis_revision": None,
              "freshness": None, "code_version": None, "report_time": utc_now(), **provenance,
              "context": context}
    overview = {"schema": SCHEMA, "source_label": source_label, "synthetic": synthetic, "analysis_time": analysis_time,
                "run_counts": run_counts(ids), "register": None, "metrics": [], "genotype": None,
                "genotype_time": None, "outcomes": None, "pooled": None, "gaps": [], "notes": [],
                "nextstrain": nextstrain or nextstrain_link(), "snapshot": None, "linkage": None,
                "selection": None, "typing_contexts": [], "typing_summary": None,
                "typing_outside_composition": None, "outcome_source": None, "context": context,
                "terms": terms, "provenance": record}
    table = register["table"] if register else None
    if table is None:
        overview["scope"] = "Records analyzed in this run (no surveillance sample register was uploaded)"
        overview["gaps"].append({"missing": "No surveillance sample register",
                                 "unlocks": "specimens received and sequenced, usable genomes, genome recovery, and "
                                            "genotype composition (one row per specimen; download the template)"})
        overview["summary"] = summary_text(overview)
        return overview

    scope_name = f"revision {record['revision']}" if record.get("revision") is not None else "register"
    selection = dict(selection) if selection else {"active": False, "date_field": DATE_FIELD, "date_from": None,
                                                   "date_to": None, "sites": [], "sources": [], "total": len(table),
                                                   "included": len(table), "excluded": {}, "text": "",
                                                   "whole": whole_scope(table)}
    overview["selection"] = describe_selection(selection, scope_name, terms)
    # Labels written in several spellings are counted as one (decided on the whole scope, before the filter).
    # Only this local counting copy is changed: register["table"] and every exported row keep what was written.
    # Look-alike genotype names are only reported (Amendment 1): they are counted exactly as written.
    merged = selection["whole"].get("label_spellings") or []
    separate = selection["whole"].get("label_lookalikes") or []
    overview["label_spellings"] = {"merged": merged, "separate": separate,
                                   "text": spelling_text(merged, scope_name, separate)}
    table = counted_as(table, merged)
    active = selection["active"]
    if typing:  # a chosen typing context is part of the scope every output names (never "(no filter)" beside it)
        typing = resolve_context(typing, selection["whole"].get("contexts", []))  # a link in another spelling
        scheme, version = split_context(typing, selection["whole"].get("contexts", []))
        chosen = f"typing context {scheme} ({version_text(version)})"
        label = selection["label"] if active else f"Whole {scope_name}"
        selection.update({"typing": chosen, "label": f"{label}; {chosen}"})
    individual = table[table["Sample_Kind"].eq("individual")].copy()
    pooled = table[table["Sample_Kind"].eq("pooled")].copy()
    overview["snapshot"] = register.get("snapshot")
    overview["register"] = {"specimens": len(table), "individual": len(individual), "pooled": len(pooled),
                            # Look-alike IDs first (never merged; genomics.surveillance_register), then the others.
                            "warnings": list(register.get("id_warnings", [])) + list(register.get("warnings", [])),
                            "notes": list(register.get("notes", [])),
                            "columns": list(register.get("columns_used", [])),
                            # How the file's own headers were read (the review's column mapping).
                            "mapping": dict(register.get("mapping") or {}),
                            "unused_columns": list(register.get("ignored_columns") or []),
                            "original_headers": list(register.get("original_headers") or [])}
    kinds = (f" ({len(individual):,} individual, {len(pooled):,} pooled)" if len(pooled) and len(individual) else "")
    # The words about detailed sections are written only when a detailed analysis exists (`linked`).
    if active:
        overview["scope"] = (f"Uploaded register, filtered view: {len(table):,} of {selection['total']:,} "
                             f"specimen(s){kinds}; {selection['text']}"
                             + (". Detailed sections below are not filtered" if linked else ""))
    else:
        overview["scope"] = (f"Uploaded register: {len(table):,} specimen(s){kinds}"
                             + ("; detailed sections below use only the files analyzed in this run" if linked else ""))
    if record.get("scope"):  # a saved study describes its own scope (study, revisions)
        overview["scope"] = record.pop("scope")
    overview["pooled"] = pooled_summary(pooled, ids, linked)
    statuses = {}
    if len(individual):
        cohort = ("Individual specimens" + (f" of revision {record['revision']}" if record.get("revision") is not None
                                            else " in the uploaded register")
                  + (f"; {selection['text']}" if active else ""))
        cards, statuses, accepted = individual_metrics(individual, ids, cohort, context)
        overview["metrics"] = cards
        overview["statuses"] = statuses
        overview["outcome_source"] = outcome_source(statuses, context)
        genotype, contexts, typing_summary, members = typing_contexts(
            individual[accepted], declared_typing, typing, selection["whole"]["ranking"], terms,
            selection["whole"].get("contexts", []))
        if statuses["not_provided"] and not genotype["available"]:  # missing is not zero: say why, not "no genome"
            genotype["reason"] = f"Genotype composition is not shown because {statuses['not_provided']}."
        overview["genotype"] = genotype
        overview["typing_contexts"] = contexts
        overview["typing_summary"] = typing_summary
        # The time chart counts the same genomes as the headline composition (its context's denominator).
        overview["genotype_time"] = genotype_over_time(members, genotype, terms)
        overview["outcomes"] = outcomes_over_time(individual, accepted, selection["whole"].get("outcome_date_field"))
        if statuses["not_provided"]:  # missing is not zero: no weekly counts of a status nobody supplied
            overview["outcomes"] = {"available": False, "weeks": [], "date_field": overview["outcomes"]["date_field"],
                                    "bin": overview["outcomes"].get("bin", "week"),
                                    "reason": f"Not shown because {statuses['not_provided']}.", "not_shown": True}
        representatives = individual.loc[individual["Representative_Sequence_ID"].ne(""), "Representative_Sequence_ID"]
        unmatched = sorted(set(representatives) - ids["sequences"])
        overview["linkage"] = {
            "with_representative": len(representatives), "linked": len(set(representatives) & ids["sequences"]),
            "unmatched": unmatched,
            # Under a filter the analyzed sequences of other specimens would all look "not registered".
            "analyzed_not_registered": None if active else len(ids["sequences"] - set(representatives)),
            "analyzed": len(ids["sequences"]), "label": ids.get("label", "this run")}
        if not linked:
            overview["linkage"] = None
            usable = next(card for card in cards if card["key"] == "usable")
            if usable["available"]:
                usable["detail"] = "linkage to sequences appears after a detailed analysis"
    elif not len(table):
        overview["genotype"] = {"available": False, "denominator": 0, "rows": [],
                                "reason": "No specimens in this scope."}
    else:
        overview["genotype"] = {"available": False, "denominator": 0, "rows": [],
                                "reason": "The register has no individual specimens; pooled data never give "
                                          "individual genotypes."}
    overview["typing_outside_composition"] = typing_outside(
        individual, accepted_parts(individual)["accepted"] if len(individual) else None, pooled, terms,
        statuses.get("not_provided", ""))
    overview["notes"] = state_notes(overview, linked)
    overview["gaps"] = data_gaps(overview, individual, statuses)
    overview["summary"] = summary_text(overview)
    if overview["metrics"]:  # the page's plain line under the cards; never exported (not in SUMMARY_EXTRA)
        overview["summary_lead"] = outcome_sentence(overview, with_snapshot=False) + " " + LAB_REPORTED
    return overview


def state_notes(overview, linked):
    """One truthful sentence for each state that leaves panels empty, with the next input needed."""

    notes = []
    register, selection = overview["register"], overview["selection"]
    if not register["specimens"]:
        notes.append("No specimens match this selection; widen or clear the filter to see the overview."
                     if selection["active"] else
                     "No specimens are registered in this scope yet; import a specimen register to fill the overview.")
        return notes
    if not register["individual"]:
        notes.append("This scope holds pooled specimens only: sequencing outcomes and genotype composition need "
                     "individual specimen rows (pooled data never give individual genotypes).")
    if not linked:
        notes.append("No detailed analysis has run for these data yet: the numbers are the laboratory's own records. "
                     "Individual sequences with their metadata, or pooled variant files, enable the detailed analyses.")
    return notes


def data_gaps(overview, individual, statuses):
    gaps = []
    one = terms_of(overview)["one"]
    if len(individual):
        if statuses["received"] < statuses["registered"] and not overview["context"].get("receipt_by_contract"):
            gaps.append({"missing": f"Receipt date for {statuses['registered'] - statuses['received']:,} specimen(s)",
                         "unlocks": "a received count (add Received_Date)"})
        if statuses["sequencing_unknown"]:
            gaps.append({"missing": f"Sequencing status for {statuses['sequencing_unknown']:,} specimen(s)",
                         "unlocks": "a complete sequenced count (Sequenced = yes or no)"})
        if statuses["qc_unresolved"]:
            gaps.append({"missing": f"Final QC outcome for {statuses['qc_unresolved']:,} sequenced specimen(s)",
                         "unlocks": terms_of(overview)["recovery"].lower() + " (Genome_QC_Status = pass or fail)"})
        if statuses["pass_without_representative"]:
            gaps.append({"missing": f"Representative sequence for {statuses['pass_without_representative']:,} QC pass(es)",
                         "unlocks": f"counting them as usable {one}s (Representative_Sequence_ID)"})
        if not statuses["qc_rules"] and (statuses["qc_pass"] or statuses["qc_fail"]):
            gaps.append({"missing": "The laboratory's QC rule", "unlocks": "a stated basis for 'usable' "
                                                                           "(Genome_QC_Rule)"})
        genotype = overview["genotype"]
        if genotype and not genotype["available"] and statuses["accepted"] and not genotype.get("chosen"):
            reason = genotype["reason"].rstrip(".")  # no outer bracket: the reason may hold its own
            gaps.append({"missing": "Usable genotype assignments",
                         "unlocks": "genotype composition; " + reason[:1].lower() + reason[1:]})
        typing = overview.get("typing_summary") or {}
        if typing.get("placement") in {"outside", "conflict"} and typing.get("undeclared"):
            gaps.append({"missing": f"Typing scheme for {typing['undeclared']:,} untyped usable {one}(s)",
                         "unlocks": "a declared denominator for typing coverage (Typing_Scheme on the row, or the "
                                    "study's declared typing scheme)"})
        timeline = overview.get("genotype_time") or {}
        if timeline.get("undated") and not overview["selection"].get("date_from") \
                and not overview["selection"].get("date_to"):
            gaps.append({"missing": f"Collection date for {timeline['undated']:,} usable {one}(s)",
                         "unlocks": "including them in composition over time (they stay in the totals)"})
        linkage = overview.get("linkage") or {}
        if linkage.get("unmatched"):
            gaps.append({"missing": f"{len(linkage['unmatched']):,} representative sequence(s) not among the sequences "
                                    f"analyzed in {linkage.get('label', 'this run')}",
                         "unlocks": "detailed sequence analysis of those specimens; their register outcomes are "
                                    "still counted as reported"})
    pooled = overview.get("pooled")
    if pooled and pooled["linked"] is None and pooled.get("variant_files_analyzed"):
        gaps.append({"missing": "Specimen_ID in the pooled variant files", "unlocks": "linking pooled register rows to "
                                                                                       "the pooled analysis"})
    return gaps


def empty_scope(overview):
    """True when the scope holds no specimen, or no individual specimen: the overview's note already says so,
    so the composition panel does not say it a second time (the page, CSV, PDF and figure alike)."""

    register = overview.get("register")
    return bool(register) and (not register.get("specimens") or ("individual" in register
                                                                  and not register["individual"]))


LAB_REPORTED = "QC and genotype outcomes are as reported by the laboratory."


def outcome_sentence(overview, with_snapshot=True):
    """The cards in one sentence: specimens received (or registered), sequenced, usable, and the recovery.

    summary_text() uses it with the snapshot; the page's line under the cards ("summary_lead") without it, because
    the line above the cards already names the snapshot. Only called when the overview has cards.
    """

    cards = {card["key"]: card for card in overview["metrics"]}
    statuses = overview["statuses"]
    usable, recovery = cards["usable"], cards["recovery"]
    snapshot = f"snapshot {overview['snapshot']}" if with_snapshot and overview.get("snapshot") else ""
    registered, received = statuses["registered"], statuses["received"]
    # The sentence uses the cards' own cohort: every count below is over the registered specimens.
    if cards.get("received") and cards["received"]["value"] == registered:
        by_contract = overview.get("context", {}).get("receipt_by_contract")
        opening = (f"Of {registered:,} individual specimens received"
                   + (" (per source contract" + (f"; {snapshot})" if snapshot else ")") if by_contract
                      else f" ({snapshot})" if snapshot else ""))
    else:
        facts = [f"{received:,} with a receipt date" if received else "no receipt dates supplied"]
        opening = (f"Of {registered:,} individual specimens registered ("
                   + "; ".join(facts + ([snapshot] if snapshot else [])) + ")")
    noun = terms_of(overview)["noun"]
    label = recovery["label"][:1].lower() + recovery["label"][1:]
    if not cards["sequenced"].get("available", True):  # missing is not zero: no count is claimed
        return (f"{opening}, the sequencing status was not provided for any of them, so specimens sequenced, "
                f"usable {noun}s and {label} are not shown.")
    if not usable.get("available", True):
        return (f"{opening}, {cards['sequenced']['value']:,} were sequenced; the genome-QC outcome was not "
                f"provided for any of them, so usable {noun}s and {label} are not shown.")
    text = (f"{opening}, {cards['sequenced']['value']:,} were sequenced and {usable['value']:,} yielded an "
            f"accepted {noun}")
    text += (f" ({label} {recovery['numerator']:,}/{recovery['denominator']:,} = {recovery['display']})."
             if recovery["available"] else
             f"; {label} is not shown ({recovery['reason'][len('Not shown because '):].rstrip('.')}).")
    return text


def summary_text(overview):
    """One short factual paragraph, from the same values as the cards."""

    parts = []
    if overview["synthetic"]:
        parts.append(SIMULATED_STUDY + "." if overview.get("source_label") == SIMULATED_STUDY
                     else "Synthetic example (simulated data).")
    cards = {card["key"]: card for card in overview["metrics"]}
    register = overview.get("register")
    selection = overview.get("selection") or {}
    if register is None:
        counts = overview["run_counts"]
        analyzed = "; ".join(row.get("words") or f"{row['value']:,} {row['label'].lower()}" for row in counts)             or "no records"
        parts.append(f"This run analyzed {analyzed}. Laboratory totals (specimens received and sequenced, usable "
                     "genomes, genome recovery) and genotype composition need the optional surveillance sample register.")
        return " ".join(parts)
    if selection.get("active"):
        parts.append(f"Filtered view ({selection['text']}).")
    if not register["specimens"]:
        return " ".join(parts + overview.get("notes", []))
    if cards:
        terms = terms_of(overview)
        parts.append(outcome_sentence(overview))
        genotype = overview["genotype"]
        if genotype and genotype["available"]:
            top = genotype["rows"][0]
            declaring = " declaring this scheme" if genotype.get("among_declaring") else ""
            outside = (overview.get("typing_summary") or {}).get("outside", 0)
            left_out = (f" {plural(outside, 'accepted ' + terms['one'])} {'states' if outside == 1 else 'state'} no "
                        f"typing scheme and {'is' if outside == 1 else 'are'} not in this denominator."
                        if outside else "")
            parts.append(f"{top['genotype']}: {top['count']:,} of {genotype['denominator']:,} {terms['many']}{declaring} "
                         f"({percent_label(top['percent'])}); {genotype['unassigned']:,} unassigned ({genotype['scheme']}, "
                         f"{genotype.get('version', 'version not stated')})." + left_out + " " + not_prevalence(terms))
        elif genotype and genotype.get("chosen"):  # the chosen typing context has no genome in this scope
            parts.append(genotype["reason"])
        elif len(overview.get("typing_contexts") or []) > 1:
            parts.append(f"Genotypes are reported under {len(overview['typing_contexts'])} typing schemes or "
                         "versions; they are summarized separately and not combined.")
        parts.append(LAB_REPORTED)
        linkage = overview.get("linkage") or {}
        if linkage and linkage.get("with_representative"):  # no "0 of 0" when no specimen names a sequence
            parts.append(f"{linkage['linked']:,} of {linkage['with_representative']:,} representative sequences are "
                         f"among the sequences analyzed in {linkage.get('label', 'this run')}.")
    pooled = overview.get("pooled")
    if pooled:
        sequenced = ("sequencing status not provided" if pooled["sequenced"] is None
                     else f"{pooled['sequenced']:,} sequenced")
        parts.append(f"Pooled specimens in the register: {pooled['registered']:,} ({sequenced})"
                     + (f", {pooled['linked']:,} linked to the pooled analysis." if pooled["linked"] is not None else "."))
    parts += overview.get("notes", [])
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Provenance: the one block every export prints
# ---------------------------------------------------------------------------

CONTEXT_LABELS = [("pathogen", "pathogen"), ("genome_scope", "genome scope"), ("region", "region"),
                  ("qc_policy", "QC policy"), ("qc_source", "QC outcomes"), ("typing_scheme", "typing scheme"),
                  ("typing_version", "typing version"), ("typing_source", "typing source")]


def context_text(context):
    """The declared scientific context in one line; a missing value is "not specified", never guessed."""

    parts = [f"{label}: {str(context.get(key) or 'not specified').replace('_', ' ')}" for key, label in CONTEXT_LABELS]
    if context.get("receipt_by_contract"):
        parts.append("every specimen of the sources was received (source contract)")
    return "; ".join(parts)


def renamed_columns(mapping):
    """["Field from 'header'"] for each register field read from a column with another name ({field: column})."""

    return [f"{field} from '{column}'" for field, column in (mapping or {}).items() if column and column != field]


def provenance_lines(overview):
    """[(label, value)] printed by the page, the CSV, the figure, the PDF section and the workbook.

    Works for objects saved before the provenance record existed (they give the lines they can).
    """

    record = overview.get("provenance") or {}
    lines = []
    if record.get("study"):
        lines.append(("Study", str(record["study"])))
    revision = record.get("revision", overview.get("revision"))
    if revision is not None:
        lines.append(("Data revision", str(revision)))
    simulated = overview.get("synthetic") and overview.get("source_label") != SIMULATED_STUDY  # else said already
    # The bundled example's own "(simulated data)" is replaced, not followed, by the longer statement.
    lines.append(("Data source", overview.get("source_label", "").replace(" (simulated data)", "")
                  + " (simulated records, not real surveillance data)" if simulated
                  else overview.get("source_label", "")))
    lines.append(("Scope", overview.get("scope", "")))
    selection = overview.get("selection") or {}
    if selection.get("label"):
        lines.append(("Selection", selection["label"]))
    if selection.get("totals"):
        lines.append(("Whole scope", selection["totals"]))
    sources = record.get("sources") or []
    if sources:
        lines.append(("Source snapshots", "; ".join(f"{item.get('source')}: {item.get('snapshot') or 'not stated'}"
                                                    for item in sources)))
    elif overview.get("register") or overview.get("snapshot"):
        lines.append(("Register snapshot", overview.get("snapshot") or "not supplied"))
    if record.get("last_import"):
        lines.append(("Newest import", str(record["last_import"])))
    analysis = str(overview.get("analysis_time", ""))
    if record.get("analysis_revision") is not None:
        analysis += f" (covers revision {record['analysis_revision']})"
    lines.append(("Analysis run", analysis))
    if record.get("report_time"):
        lines.append(("Report made", str(record["report_time"])))
    if record.get("freshness"):
        lines.append(("Freshness", str(record["freshness"])))
    if "context" in record:
        lines.append(("Declared context", context_text(record["context"]) if record["context"] else "not specified"))
    source = overview.get("outcome_source") or {}
    if source.get("text"):
        lines.append(("Outcome source", source["text"]))
    spellings = (overview.get("label_spellings") or {}).get("text")
    if spellings:  # labels counted together, look-alike genotypes (an object saved before 2026-12-04 has none)
        lines.append(("Label spellings", spellings))
    register = overview.get("register") or {}
    renamed = renamed_columns(register.get("mapping"))
    if renamed:  # the review's column mapping, where a header differs from the field it supplies
        lines.append(("Register columns", "; ".join(renamed)))
    for item in record.get("register_columns") or []:  # a saved study: per source system (studies.state)
        lines.append(("Register columns", f"{item['source']}: " + "; ".join(item["columns"])))
    if register.get("unused_columns"):
        lines.append(("Register columns not used", ", ".join(register["unused_columns"])))
    if record.get("code_version"):
        lines.append(("Code version", str(record["code_version"])))
    return lines


# ---------------------------------------------------------------------------
# Exports: one table, one figure, and the JSON section (all from the same object)
# ---------------------------------------------------------------------------

TABLE_COLUMNS = ["Record_Type", "Sample_Kind", "Metric", "Period_Start", "Value", "Numerator", "Denominator",
                 "Percent", "Detail", "Source", "Data_Source", "Snapshot_Date", "Analysis_Time", "Scope"]
STATUS_ROWS = [("registered", "Specimens registered"), ("received", "Specimens with a receipt date"),
               ("not_sequenced", "Not yet sequenced"), ("sequencing_unknown", "Sequencing status unknown"),
               ("qc_fail", "Sequenced without a usable {one} (QC fail)"),
               ("qc_unresolved", "Sequenced with QC pending or unknown")]


def overview_table(overview):
    """Rows for surveillance_overview.csv and the workbook sheet.

    The provenance block comes first; then the cards, statuses, selection and exclusions, every genotype
    category, every weekly row (and monthly rows when a chart is drawn by month), pooled and run counts.
    """

    terms = terms_of(overview)
    one, many = terms["one"], terms["many"]
    common = {"Data_Source": overview["source_label"], "Snapshot_Date": overview.get("snapshot") or "",
              "Analysis_Time": overview["analysis_time"], "Scope": overview["scope"]}
    rows = []

    def add(record, metric_name, value, numerator="", denominator="", percent_value="", detail="", source="",
            sample_kind="individual", period=""):
        rows.append({"Record_Type": record, "Sample_Kind": sample_kind, "Metric": metric_name, "Period_Start": period,
                     "Value": value, "Numerator": numerator, "Denominator": denominator,
                     "Percent": "" if percent_value in ("", None) else round(percent_value, 4),
                     "Detail": detail, "Source": source, **common})

    def add_composition(record, summary):
        label = f"{summary['scheme']} ({summary['version']})"
        for row in summary["rows"]:
            add(record, row["genotype"], row["count"], row["count"], summary["denominator"], row["percent"],
                not_prevalence(terms), label)
        coverage = summary["coverage"]
        add(record, "Typing coverage", coverage["display"], coverage["numerator"], coverage["denominator"],
            percent(coverage["numerator"], coverage["denominator"]), coverage["detail"], coverage["source"])

    for label, value in provenance_lines(overview):
        add("provenance", label, value, sample_kind="")
    for entry in (overview.get("label_spellings") or {}).get("merged") or []:  # every spelling counted together
        inside = merged_within(entry)
        total = sum(item["rows"] for item in entry["spellings"])
        for item in entry["spellings"]:
            add("label_spelling", item["text"], item["rows"], item["rows"], total,
                detail=f"counted as “{entry['shown']}” (differs only in letter case or spaces)",
                source=f"Register: {entry['field']}" + (f", {inside}" if inside else ""), sample_kind="")
    for entry in (overview.get("label_spellings") or {}).get("separate") or []:  # look-alike genotypes (Amendment 1)
        for item in entry["spellings"]:  # each counted on its own: no share of a merged total
            others = ", ".join(f"“{other['text']}”" for other in entry["spellings"] if other["text"] != item["text"])
            add("label_lookalike", item["text"], item["rows"],
                detail=f"counted separately; differs only in letter case or spaces from {others}",
                source=f"Register: {entry['field']}, {merged_within(entry)}", sample_kind="")
    for card in overview["metrics"]:
        # A count is written as a plain number (no thousands separator); a rate keeps its displayed text.
        count = card["available"] and card["key"] != "recovery" and card.get("value") is not None
        # A withheld number keeps no numerator or denominator (a reader could otherwise compute what the page
        # withholds); its row says why, then any labeled subset the page shows (the card's note).
        shown = card["available"]
        add("summary", card["label"], int(card["value"]) if count else card["display"] if shown else "Not available",
            "" if card["numerator"] is None or not shown else card["numerator"],
            "" if card["denominator"] is None or not shown else card["denominator"],
            percent(card["numerator"], card["denominator"]) if card["key"] == "recovery" and shown else "",
            card["detail"] if shown else "; ".join(text for text in (card["reason"], card["detail"]) if text),
            card["source"])
    statuses = overview.get("statuses") or {}
    # Missing is not zero: with no sequencing (or QC) status supplied, these counts are not known.
    # With no sequencing status, nothing is known to be sequenced, so no count below it is known either; with
    # no genome-QC outcome for any sequenced specimen, no QC fail or QC pass is known.
    unknown = set()
    if statuses.get("not_provided"):
        unknown = {"qc_fail", "pass_without_representative"} | (
            {"not_sequenced", "qc_unresolved"} if statuses["sequencing_unknown"] == statuses["registered"] else set())
    for key, label in STATUS_ROWS:
        if key in unknown:
            add("status", label.format(one=one), "Not available",
                detail=f"Not shown because {statuses['not_provided']}.")
        elif key in statuses:
            add("status", label.format(one=one), statuses[key])
    selection = overview.get("selection") or {}
    if selection.get("active"):
        add("selection", "Specimens in the selection", selection["included"], selection["included"],
            selection["total"], detail=selection["text"], sample_kind="")
        for key, label in EXCLUSION_LABELS:
            add("exclusion", "Left out of the selection: " + label, selection["excluded"].get(key, 0),
                detail="Each excluded specimen is counted once (source, then site, then date).", sample_kind="")
    if statuses:  # what a rate or a chart leaves out, so the page's numbers can be rebuilt from this file
        for key, label in [("pass_without_representative", f"QC pass without a representative sequence (not a "
                                                              f"usable {one})"),
                           ("qc_unresolved", "Sequenced with QC pending or unknown (not in a final recovery rate)")]:
            if key in unknown:
                add("exclusion", label, "Not available", detail=f"Not shown because {statuses['not_provided']}.")
            else:
                add("exclusion", label, statuses.get(key, 0))
    linkage = overview.get("linkage") or {}
    if linkage:  # links of representative sequences to the analyzed sequences (exact IDs)
        named = linkage.get("with_representative", 0)
        add("linkage", "Representative sequence IDs in the register", named,
            detail=f"compared with the sequences analyzed in {linkage.get('label', 'this run')} (exact IDs only)")
        add("linkage", "Representative sequences linked to the analyzed sequences", linkage.get("linked", 0),
            linkage.get("linked", 0), named)
        add("linkage", "Representative sequences not linked", len(linkage.get("unmatched") or []),
            len(linkage.get("unmatched") or []), named)
        if linkage.get("analyzed_not_registered") is not None:
            add("linkage", "Analyzed sequences not in the register", linkage["analyzed_not_registered"],
                detail="not counted when the overview is a filtered view", sample_kind="")
    genotype = overview.get("genotype")
    if genotype and genotype["available"]:
        add_composition("genotype_composition", genotype)
    elif genotype:  # an empty scope: the overview's own note, once (the page shows that sentence)
        add("genotype_composition", "Genotype composition", "Not available",
            detail=" ".join(overview.get("notes") or []) if empty_scope(overview) else genotype["reason"])
    contexts = overview.get("typing_contexts") or []
    if len(contexts) > 1:  # each scheme and version on its own denominator; never added together
        for context in contexts:
            if context["available"]:
                add_composition("genotype_composition_by_context", context)
            else:
                add("genotype_composition_by_context", "Genotype composition", "Not available",
                    detail=context["reason"], source=f"{context['scheme']} ({context['version']})")
    typing = overview.get("typing_summary") or {}
    if typing.get("text"):
        add("typing_context", f"Accepted {many} typed under any scheme", typing["typed"], typing["typed"],
            typing["accepted"], detail=typing["text"])
        add("typing_context", f"Accepted {many} that state no typing scheme", typing["undeclared"],
            detail=f"placement: {typing['placement']}")
    outside = overview.get("typing_outside_composition") or {}
    for row in outside.get("rows", []):
        add("typing_not_in_composition", row["genotype"], row["count"], sample_kind=row["sample_kind"],
            source=f"{row['scheme']} ({row['version']})", detail="Reported typing kept as supplied; not part of the "
                                                                 f"composition among accepted {terms['noun']}s.")
    timeline = overview.get("genotype_time") or {}
    for week in timeline.get("weeks", []):
        for name, count in week["counts"].items():
            add("genotype_by_collection_week", name, count, count, week["n"], percent(count, week["n"]),
                period=week["week"])
    for month in timeline.get("months", []):
        for name, count in month["counts"].items():
            add("genotype_by_collection_month", name, count, count, month["n"], percent(count, month["n"]),
                period=month["month"] + "-01", detail="Month bins are taken from the collection dates.")
    if timeline.get("undated"):
        add("exclusion", f"Usable {many} without a complete collection date (not in the composition over time)",
            timeline["undated"])
    outcomes = overview.get("outcomes") or {}
    for week in outcomes.get("weeks", []):
        for key in ("registered", "sequenced", "usable", "unresolved"):
            add(f"outcomes_by_{outcomes['date_field']}_week", key, week[key], period=week["week"])
    for month in outcomes.get("months", []):
        for key in ("registered", "sequenced", "usable", "unresolved"):
            add(f"outcomes_by_{outcomes['date_field']}_month", key, month[key], period=month["month"] + "-01")
    if outcomes.get("undated"):
        add("exclusion", f"Specimens without a complete {outcomes.get('date_field', 'received')} date (not in the "
                         "outcome chart)", outcomes["undated"])
    pooled = overview.get("pooled")
    if pooled:
        add("summary", "Pooled specimens registered", pooled["registered"], sample_kind="pooled")
        if pooled["sequenced"] is None:
            add("summary", "Pooled specimens sequenced", "Not available", sample_kind="pooled",
                detail="Not shown because the sequencing status was not provided (unknown for all "
                       f"{pooled['registered']:,} pooled specimens).")
        else:
            add("summary", "Pooled specimens sequenced", pooled["sequenced"], sample_kind="pooled")
        add("summary", "Pooled specimens linked to the pooled analysis",
            "Not available" if pooled["linked"] is None else pooled["linked"], detail=pooled["link_note"],
            sample_kind="pooled")
        add("status", "Pooled specimens with a receipt date", pooled["received"], sample_kind="pooled")
        add("status", "Pooled specimens with unknown sequencing status", pooled["sequencing_unknown"],
            sample_kind="pooled")
    for row in overview["run_counts"]:
        add("analyzed_in_this_run", row["label"], row["value"], detail=row["detail"], sample_kind="")
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


SUMMARY_KEYS = ["source_label", "synthetic", "analysis_time", "snapshot", "scope", "summary", "metrics", "gaps",
                "run_counts", "pooled", "linkage", "nextstrain"]  # always present, as before schema 2
SUMMARY_EXTRA = ["schema", "genotype", "register", "statuses", "genotype_time", "outcomes", "selection", "terms",
                 "typing_contexts", "typing_summary", "typing_outside_composition", "outcome_source", "provenance",
                 "context", "notes", "revision", "batch_id", "label_spellings"]  # added when the object has them


def export_summary(overview):
    """The JSON-serializable part kept in analysis_summary.json (the PDF and workbook read it).

    It carries the selection, the exclusions, every typing context, the provenance block, the register's column
    mapping, and the weekly series behind each chart, so the page can be rebuilt from this file alone.
    """

    data = {key: overview.get(key) for key in SUMMARY_KEYS}
    data.update({key: overview[key] for key in SUMMARY_EXTRA if overview.get(key) not in (None, [], {})})
    return data


def figure_png(figure, dpi):
    image = BytesIO()
    figure.savefig(image, format="png", dpi=dpi, facecolor=SURFACE)
    figure.clear()  # figures hold reference cycles; empty this one before the next is drawn
    return image.getvalue()


def wrapped(text, width, limit=None):
    """Lines of `text` at most `width` characters wide; a long word (an ID, a link) is broken, never clipped."""

    lines = textwrap.wrap(str(text), width, break_long_words=True) or [""]
    if limit and len(lines) > limit:
        lines = lines[:limit - 1] + ["(continues in the CSV and the report)"]
    return lines


def overview_figure(overview, dpi=OVERVIEW_DPI):
    """A stakeholder-ready one-page figure: provenance, cards, summary, composition (PNG bytes).

    The page grows with its content: long study names, card notes and genotype labels are wrapped, not cut.
    """

    synthetic = overview.get("synthetic")
    width = 11.0
    header = [line for label, value in provenance_lines(overview) for line in wrapped(f"{label}: {value}", 150)]
    cards = overview["metrics"] or [{"label": row["label"], "display": f"{row['value']:,}", "detail": row["detail"]}
                                    for row in overview["run_counts"][:4]]
    cards = cards[:4]
    span = max(len(cards), 1)
    characters = int(150 / span)  # characters that fit one card at the note size
    card_labels = [wrapped(card["label"], int(characters * 0.8)) for card in cards]
    card_notes = [wrapped(card.get("detail") or card.get("reason") or "", characters) for card in cards]
    card_height = (0.75 + 0.17 * max([len(lines) for lines in card_labels] or [1])
                   + 0.14 * max([len(lines) for lines in card_notes] or [1]))
    summary = wrapped(overview["summary"], 140, limit=10)
    genotype = overview.get("genotype")
    rows = ((genotype.get("chart_rows") or genotype["rows"])[::-1] if genotype and genotype["available"] else [])
    names = ["\n".join(wrapped(row["genotype"], 34)) for row in rows]
    lines_in_axis = sum(name.count("\n") + 1 for name in names)
    axis_height = max(1.5, 0.2 * lines_in_axis + 0.16 * len(rows) + 0.3) if rows else 0.9
    link = overview.get("nextstrain") or {}
    terms = terms_of(overview)
    footer = []
    if rows:
        footer += [not_prevalence(terms) + f" Unassigned {terms['many']} stay in the denominator."]
        footer += wrapped(genotype.get("grouping", ""), 165) if genotype.get("grouping") else []
        footer += wrapped(genotype.get("note", ""), 165) if genotype.get("note") else []
    footer += wrapped(nextstrain_text(link), 165)
    if synthetic:
        footer.append("Simulated records for demonstration only.")
    # Vertical layout in inches from the top; the figure is as tall as its content needs.
    y_header = 0.62
    y_cards = y_header + 0.165 * len(header) + 0.12
    y_summary = y_cards + card_height + 0.2
    y_axis = y_summary + 0.175 * len(summary) + 0.45
    y_footer = y_axis + axis_height + 0.55
    height = y_footer + 0.165 * len(footer) + 0.2
    figure = new_figure(width, height)
    figure.set_layout_engine(None)

    def at(inches):
        return 1 - inches / height

    marker = (" — SIMULATED STUDY RECORDS" if overview.get("source_label") == SIMULATED_STUDY
              else " — SYNTHETIC EXAMPLE")
    figure.text(0.03, at(0.2), "Surveillance overview" + (marker if synthetic else ""), fontsize=16,
                fontweight="bold", color=TEXT, va="top")
    for number, line in enumerate(header):
        figure.text(0.03, at(y_header + 0.165 * number), line, fontsize=8, color=MUTED_TEXT, va="top")
    card_width = 0.94 / span
    for index, card in enumerate(cards):
        left = 0.03 + index * card_width
        figure.patches.append(FancyBboxPatch((left, at(y_cards + card_height)), card_width - 0.015,
                                             card_height / height, boxstyle="round,pad=0.004",
                                             transform=figure.transFigure, facecolor=SURFACE,
                                             edgecolor="#dfe7ec", linewidth=1, figure=figure))
        figure.text(left + 0.012, at(y_cards + 0.1), "\n".join(card_labels[index]), fontsize=9, color=MUTED_TEXT,
                    va="top")
        label_bottom = y_cards + 0.1 + 0.17 * len(card_labels[index])
        figure.text(left + 0.012, at(label_bottom + 0.05), card["display"], fontsize=21, fontweight="bold",
                    color=TEXT, va="top")
        figure.text(left + 0.012, at(label_bottom + 0.52), "\n".join(card_notes[index]), fontsize=7.5,
                    color=MUTED_TEXT, va="top")
    figure.text(0.03, at(y_summary), "\n".join(summary), fontsize=9, color=TEXT, va="top")
    longest = max([len(line) for name in names for line in name.split("\n")] or [10])
    left_margin = min(0.36, 0.04 + 0.0068 * longest)
    axis = figure.add_axes([left_margin, at(y_axis + axis_height), 0.62 - (left_margin - 0.18) * 0.5,
                            axis_height / height])
    style_axis(axis)
    if rows:
        axis.barh(range(len(rows)), [row["percent"] for row in rows], color=[row["color"] for row in rows])
        axis.set_yticks(range(len(rows)), names, fontsize=8)
        for position, row in enumerate(rows):
            axis.text(row["percent"] + 1, position, row["display"], va="center", fontsize=8, color=TEXT)
        axis.set_xlim(0, 125)
        axis.set_xticks([0, 25, 50, 75, 100])  # the space past 100% holds the labels only
        axis.set_xlabel(f"Share of accepted {terms['noun']}s (%)")
        title = f"Genotype composition ({genotype['scheme']}, {genotype['version']}; n = {genotype['denominator']:,})"
        axis.set_title("\n".join(wrapped(title, 90)), fontsize=10)
    elif empty_scope(overview):  # the summary above already states the empty scope
        axis.axis("off")
    else:
        axis.axis("off")
        reason = genotype["reason"] if genotype else "Genotype composition needs the surveillance sample register."
        axis.text(0, 0.95, "Genotype composition: not available", fontsize=10, fontweight="bold", color=TEXT,
                  transform=axis.transAxes, va="top")
        axis.text(0, 0.6, "\n".join(wrapped(reason, 110)), fontsize=8.5, color=MUTED_TEXT, transform=axis.transAxes,
                  va="top")
    for number, line in enumerate(footer):
        last = synthetic and number == len(footer) - 1
        figure.text(0.03, at(y_footer + 0.165 * number), line, fontsize=7.5, va="top",
                    color="#b3261e" if last else MUTED_TEXT)
    return figure_png(figure, dpi)


def legacy_chart(series, keys):
    """Display bins for an object saved before charts had their own bins (weekly rows, drawn as they are)."""

    return {"bin": "week", "bins": [{"start": week["week"], **{key: week[key] for key in keys if key in week}}
                                    for week in series.get("weeks", [])]}


def bin_axis(axis, bins, unit, what):
    """Tick labels for weekly or monthly bins: at most about twelve labels, so they never overlap."""

    step = max(1, math.ceil(len(bins) / 12))
    positions = list(range(0, len(bins), step))
    axis.set_xticks(positions, [bins[index]["start"] for index in positions], fontsize=8, rotation=30, ha="right")
    axis.set_xlabel(f"Month {what}" if unit == "month" else f"Week {what} (starting Monday)")


def chart_size(bins, legend_lines):
    return min(11.0, max(5.2, 1.8 + 0.4 * len(bins))), 3.5 + 0.17 * legend_lines


def genotype_time_figure(timeline, dpi=OVERVIEW_DPI, terms=None):
    chart = timeline.get("chart")
    if not chart:  # saved by an earlier version
        chart = {**legacy_chart(timeline, ["n", "counts"]), "categories": timeline["genotypes"],
                 "colors": timeline["colors"]}
    bins, categories = chart["bins"], chart["categories"]
    labels = ["\n".join(wrapped(name, 30)) for name in categories]
    columns = 1 if max(len(name) for name in categories) > 24 else 2 if len(bins) < 10 else 3
    legend_lines = math.ceil(sum(label.count("\n") + 1 for label in labels) / columns)
    figure = new_figure(*chart_size(bins, legend_lines))
    axis = figure.subplots()
    style_axis(axis)
    x = np.arange(len(bins))
    bottom = np.zeros(len(bins))
    for name, label in zip(categories, labels):
        shares = np.array([100 * item["counts"].get(name, 0) / item["n"] if item["n"] else 0.0 for item in bins])
        axis.bar(x, shares, bottom=bottom, color=chart["colors"][name], label=label, width=0.6)
        bottom += shares
    if len(bins) <= 16:  # with more bars the n of each bar is in the CSV, not squeezed above it
        for position, item in enumerate(bins):
            if item["n"]:
                axis.text(position, 102, f"n={item['n']}", ha="center", fontsize=8, color=TEXT)
    bin_axis(axis, bins, chart["bin"], "of collection")
    axis.set_ylim(0, 112)
    axis.set_ylabel(f"Share of usable {(terms or WHOLE_GENOME)['many']} (%)")
    figure.legend(fontsize=8, frameon=False, loc="outside lower center", ncol=columns)
    return figure_png(figure, dpi)


def outcome_figure(outcomes, dpi=OVERVIEW_DPI, terms=None):
    chart = outcomes.get("chart") or legacy_chart(outcomes, ["registered", "sequenced", "usable"])
    bins = chart["bins"]
    figure = new_figure(*chart_size(bins, 2))
    axis = figure.subplots()
    style_axis(axis)
    x = np.arange(len(bins))
    label = "received" if outcomes["date_field"] == "received" else "registered"
    for offset, key, color, name in [(-0.27, "registered", OTHER_GRAY, f"Specimens {label}"),
                                     (0, "sequenced", CATEGORICAL[0], "Sequenced"),
                                     (0.27, "usable", "#087f8c", f"Usable {(terms or WHOLE_GENOME)['noun']}s")]:
        axis.bar(x + offset, [item[key] for item in bins], width=0.26, color=color, label=name)
    bin_axis(axis, bins, chart["bin"], outcomes["date_field"])
    axis.set_ylabel("Specimens")
    axis.yaxis.get_major_locator().set_params(integer=True)
    figure.legend(fontsize=8, frameon=False, loc="outside lower center", ncol=2)
    return figure_png(figure, dpi)


def chart_spelling_note(key, spellings):
    """The genotype chart's sentences about label spellings in its typing context `key` ("" when none applies).

    One sentence when the chart's scheme or version was written in several spellings (counted together), one when
    look-alike genotype names exist in that context (counted separately, Amendment 1).
    """

    if not key:
        return ""
    scheme, version = split_context(key)
    note = ""
    if any((entry["field"] == "Typing_Scheme" and entry["shown"] == scheme)
           or (entry["field"] == "Typing_Version" and (entry["Typing_Scheme"], entry["shown"]) == (scheme, version))
           for entry in spellings.get("merged") or []):
        note += " Typing scheme or version spellings that differ only in letter case or spaces are counted together."
    if any(entry["field"] == "Genotype" and (entry["Typing_Scheme"], entry["Typing_Version"]) == (scheme, version)
           for entry in spellings.get("separate") or []):
        note += " Genotype names that differ only in letter case or spaces are counted separately."
    return note


def overview_charts(overview, dpi=OVERVIEW_DPI):
    """[(name, title, caption, draw)] for the overview's small charts (one definition for every page).

    Captions are written from the selection, so a filtered chart never repeats a sentence that is only true
    for the whole scope.
    """

    charts = []
    terms = terms_of(overview)
    selection = overview.get("selection") or {}
    dated_filter = bool(selection.get("date_from") or selection.get("date_to"))
    chosen = f" Shown for the selection: {selection['text']}." if selection.get("active") else ""
    timeline = overview.get("genotype_time") or {}
    if timeline.get("available"):
        unit = timeline.get("bin", "week")
        grouping = (overview.get("genotype") or {}).get("grouping", "")
        undated = ("" if dated_filter else
                   f"{timeline['undated']} undated {terms['one']}(s) are in the totals but not in this chart. ")
        # The chart PNG draws no text, so the caption says how the labels it counts by were read.
        merge_note = chart_spelling_note((overview.get("genotype") or {}).get("key"),
                                         overview.get("label_spellings") or {})
        charts.append(("overview_genotype_time", f"Genotype composition by {unit} of collection",
                       f"Shares among accepted {terms['noun']}s per collection {unit}"
                       + ("; n above each bar. " if len((timeline.get("chart") or {}).get("bins", [])) <= 16
                          else f"; the number of {terms['many']} per bar is in the CSV. ")
                       + undated + not_prevalence(terms) + (" " + grouping if grouping else "") + merge_note
                       + chosen,
                       lambda: genotype_time_figure(timeline, dpi, terms)))
    outcomes = overview.get("outcomes") or {}
    if outcomes.get("available"):
        unit, field = outcomes.get("bin", "week"), outcomes["date_field"]
        cohort = (" The dates of the selection are collection dates, so a receipt " + unit + " can fall outside them."
                  if dated_filter and field == "received" else "")
        charts.append(("overview_outcomes", f"Sequencing outcomes by {unit} {field}",
                       f"Outcomes of the specimens {field} each {unit} (a cohort view, not the {unit} "
                       f"sequencing happened). {outcomes['undated']} specimen(s) without that date are in the totals "
                       "only." + cohort + chosen,
                       lambda: outcome_figure(outcomes, dpi, terms)))
    return charts


def add_overview_outputs(result, overview, add_figure):
    """Store the overview object, its table, and its figures in the result (exports read these)."""

    result["surveillance"] = overview
    if not overview["register"]:
        return  # without a register the page shows the run's own counts; no extra files are made
    result["tables"][TABLE_NAME] = overview_table(overview)
    add_figure(result, FIGURE_NAME, "Surveillance overview", overview["summary"], lambda: overview_figure(overview))
    for name, title, caption, draw in overview_charts(overview):
        add_figure(result, name, title, caption, draw)
