"""When two written labels are one label: letter case and runs of spaces are ignored, nothing else.

User decision of 2026-12-04: spellings of a descriptive label that differ only in letter case or spaces (for
example "Site A", "SITE A" and "site  a") are counted together in the surveillance overview, with a note naming
every spelling. A genotype is a typing result, not a descriptive label: its spellings are reported, never counted
together (Amendment 1, same day). Stored and exported values stay exactly as written. IDs are never merged: the key
is used for them only to FIND look-alikes, which are then reported (`lookalikes`, `near_misses`).

Standard library only, so that the register parser, the overview and the study code can all import it.
"""

# The register fields whose spellings are counted together (genomics.surveillance_register.COLUMNS names).
MERGED_FIELDS = ("Location_Name", "Typing_Scheme", "Typing_Version", "Genome_QC_Rule")
# The fields whose look-alike spellings are reported but counted separately, exactly as written. A genotype is the
# scientific call of a typing scheme and its capital letters can carry meaning (e.g. "AA" / "Aa" / "aa"); user
# decision of 2026-12-04, Amendment 1.
SEPARATE_FIELDS = ("Genotype",)
# A label is counted together (or reported) only with rows that share its denominator (typing contexts are never
# combined): a version belongs to its scheme, a genotype to its scheme and version.
WITHIN = {"Location_Name": (), "Typing_Scheme": (), "Typing_Version": ("Typing_Scheme",),
          "Genotype": ("Typing_Scheme", "Typing_Version"), "Genome_QC_Rule": ()}
FIELD_WORDS = {"Location_Name": "site", "Typing_Scheme": "typing scheme", "Typing_Version": "typing version",
               "Genotype": "genotype", "Genome_QC_Rule": "QC rule"}
# The application's own words for a blank cell (NOT_STATED in genomics.surveillance_register, UNASSIGNED in
# genomics.surveillance_overview; repeated here because this module imports nothing). A value with one of these
# keys is never merged, so "not stated" stays a site of its own and "unassigned" a genotype of its own.
RESERVED = {"Location_Name": "Not stated", "Genotype": "Unassigned"}


def label_key(text):
    """The key of a label: runs of spaces become one space, the ends are trimmed, capital letters become small."""

    return " ".join(str(text).split()).lower()


def merge_key(field, text):
    """`label_key` for a label field, except that a value with the key of a reserved word keeps its own text."""

    key = label_key(text)
    if key and key == label_key(RESERVED.get(field, "")):
        return str(text)
    return key


def shown_spelling(counts):
    """The spelling shown for a label ({spelling: rows}): the most rows; on a tie the one that sorts first."""

    return min(counts, key=lambda spelling: (-counts[spelling], spelling))


def matching(text, known, field):
    """The entry of `known` that is the same label as `text`: the exact text first, else the same merge key."""

    if text in known:
        return text
    wanted = merge_key(field, text)
    return next((entry for entry in known if merge_key(field, entry) == wanted), None)


def lookalikes(values):
    """Groups of DIFFERENT texts with one key, e.g. [["KX-0109", "kx-0109"]] (each group and the list sorted)."""

    groups = {}
    for value in set(values):
        groups.setdefault(label_key(value), []).append(value)
    return sorted(sorted(group) for group in groups.values() if len(group) > 1)


def near_misses(wanted, available):
    """[(text, [candidates])]: `text` has no exact match in `available`, but these entries have its key."""

    available = set(available)
    misses = []
    for text in sorted(set(wanted) - available):
        candidates = sorted(entry for entry in available if label_key(entry) == label_key(text))
        if candidates:
            misses.append((text, candidates))
    return misses
