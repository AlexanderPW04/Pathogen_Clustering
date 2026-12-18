"""What a study's owner declares on the settings page, read from the submitted form (no web code here).

- The scientific context (pathogen, genome scope, region, QC policy and origin, typing scheme, version and
  source, receipt by source contract). Every value is optional; a blank one is "not specified" and is never
  guessed from the data or from a file name.
- The study's Nextstrain connection: the dataset address, the build's label and date, the source revision it was
  made from, and optionally the list of genome IDs the build includes. It is a link: nothing is sent to the
  build. Its public file is read only when an owner ticks the box for it (studies/sources.check_build), and then
  only for one closed box on the study page; without the tick nothing is fetched from the build.
- The retention period, which is a recorded policy: nothing is deleted automatically.

Each function returns the new value and, when something cannot be accepted, the sentence to show instead.
"""

import re
from datetime import date

from genomics.surveillance_overview import MAX_ADDRESS_LENGTH, address_issue
from studies.config import MAX_RETENTION_DAYS
from studies.storage import sha256

# (stored value, option label). Labels stay short enough to be read whole in a closed select on a phone; the
# explanation is the hint line under the field (templates/studies/settings.html). Values never change.
GENOME_SCOPES = [("whole_genome", "Whole genome"),
                 ("partial_region", "Partial region"),
                 ("segmented", "Segmented genome")]
QC_ORIGINS = [("imported", "Imported with the register"),
              ("computed", "Study's own QC pipeline")]
# (key, label, hint) of the context fields that are plain text.
CONTEXT_TEXT = [
    ("pathogen", "Pathogen or taxon", "for example Norovirus GII"),
    ("region", "Genomic region or segment", "for a partial-region study, for example VP1"),
    ("qc_policy", "QC acceptance policy and version", "the rule a genome must pass, as the laboratory names it "
                                                      "(compared ignoring letter case and spaces)"),
    ("typing_scheme", "Typing scheme", "places genomes that state no scheme in this scheme's denominator (compared "
                                       "ignoring letter case and spaces)"),
    ("typing_version", "Typing scheme version", ""),
    ("typing_source", "Typing source", "who or what assigned the genotypes"),
]
MAX_TEXT = 200
MAX_INCLUDED = 20_000  # genome IDs kept in a build's list
NO_SECRETS = ("Do not paste an address that contains a password or an access token: every member of the study "
              "sees the address, and reports keep it.")
# A first line that is one of these words is a column heading, not a genome ID.
ID_HEADINGS = {"strain", "name", "id", "sequence_id", "genome_id", "accession", "representative_sequence_id"}


def calendar_day(value):
    """Is the text a real calendar date written as YYYY-MM-DD?"""

    try:
        return len(value) == 10 and date.fromisoformat(value) is not None
    except ValueError:
        return False


def context_from(form):
    """The declared context of the form: only the values that were given (a blank field is not stored)."""

    context = {key: form.get(key, "").strip()[:MAX_TEXT] for key, _, _ in CONTEXT_TEXT}
    for key, choices in (("genome_scope", GENOME_SCOPES), ("qc_source", QC_ORIGINS)):
        context[key] = form.get(key, "") if form.get(key, "") in dict(choices) else ""
    context = {key: value for key, value in context.items() if value}
    if form.get("receipt_by_contract") == "on":
        context["receipt_by_contract"] = True
    return context


def dataset_address_problem(url):
    """Why an address is not accepted as a dataset link, or None. The one rule of the server-wide link
    (genomics.surveillance_overview.address_issue): https, a host, no user name or password in it (every
    member sees the address and reports keep it), a path (a homepage is not a dataset), at most 500 characters,
    and no backslash, space or control character."""

    issue = address_issue(url)
    if issue == "unusable":
        return (f"The dataset address cannot be used as a link: it must be at most {MAX_ADDRESS_LENGTH} characters, "
                "without spaces, backslashes or control characters, and readable as an address.")
    if issue == "not_https":
        return "The dataset address must be a complete https:// address."
    if issue == "user_information":
        return ("The dataset address contains a user name or password. " + NO_SECRETS + " Give the address "
                "without them.")
    if issue == "homepage":
        return "That address is a homepage, not a dataset. Give the address of the dataset itself."
    return None


def included_ids(text):
    """Genome IDs from pasted text or a one-column file: one per line, exact text, each kept once.

    Blank lines and a heading line are skipped; of a line with several columns only the first is read.
    """

    ids = []
    for line in text.lstrip("﻿").splitlines():
        value = re.split(r"[,;\t]", line, maxsplit=1)[0].strip().strip('"')
        if value and not (not ids and value.casefold().replace(" ", "_") in ID_HEADINGS):
            ids.append(value[:MAX_TEXT])
    return list(dict.fromkeys(ids))


def connection_from(form, uploaded_text, current):
    """The Nextstrain connection of the form -> (connection or None, problem or None).

    No address and no other value removes the connection. A pasted or uploaded list replaces the stored one;
    without either the stored list stays, unless the form asks to remove it.
    """

    url = form.get("url", "").strip()
    fields = {key: form.get(key, "").strip()[:MAX_TEXT] for key in ("build_label", "build_date", "source_revision")}
    listed = uploaded_text if uploaded_text.strip() else form.get("included_ids", "")
    if not url:
        if any(fields.values()) or listed.strip():
            return None, "Give the dataset address, or leave every field blank to remove the connection."
        return None, None
    problem = dataset_address_problem(url)
    if not problem and fields["build_date"] and not calendar_day(fields["build_date"]):
        problem = "The build date must be a calendar date written as YYYY-MM-DD."
    ids = included_ids(listed) if listed.strip() else None
    if ids is None and form.get("remove_list") != "on":
        ids = (current or {}).get("included_ids")
    if not problem and ids is not None and len(ids) > MAX_INCLUDED:
        problem = (f"The list of included genomes has {len(ids):,} IDs; at most {MAX_INCLUDED:,} are kept. Supply "
                   "the genomes of this study only.")
    if problem:
        return None, problem
    connection = {"url": url, **{key: value for key, value in fields.items() if value}}
    if ids is not None:
        connection.update(included_ids=ids, included_count=len(ids))
    return connection, None


def connection_summary(connection):
    """A connection as the change history keeps it: every value, and a checksum instead of the ID list."""

    if not connection:
        return {}
    summary = {key: value for key, value in connection.items() if key not in ("included_ids", "updated_at")}
    if connection.get("included_ids") is not None:
        summary["included_list_checksum"] = sha256("\n".join(connection["included_ids"]).encode("utf-8"))[:16]
    return summary


def retention_from(form):
    """(days or None, problem or None) of the retention field; blank means no period is recorded."""

    value = form.get("retention_days", "").strip()
    if not value:
        return None, None
    # The length is checked before converting: Python refuses to convert a number of thousands of digits.
    if not (value.isascii() and value.isdigit() and len(value) <= 10) or not 1 <= int(value) <= MAX_RETENTION_DAYS:
        return None, f"The retention period is a whole number of days from 1 to {MAX_RETENTION_DAYS:,}, or blank."
    return int(value), None


def shown(value):
    if value is None or value == "":
        return "not specified"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def change_lines(before, after):
    """["label: before → after"] for every value that differs between two stored settings."""

    before, after = before or {}, after or {}
    return [f"{key.replace('_', ' ')}: {shown(before.get(key))} → {shown(after.get(key))}"
            for key in sorted(set(before) | set(after)) if before.get(key) != after.get(key)]
