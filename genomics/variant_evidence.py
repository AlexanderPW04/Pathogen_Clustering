"""Sprint 5 variant data model: one validated record per pooled variant observation.

It is built from the Sprint 3 pooled variant table after quality control, so
nothing is re-imported or recalculated twice. Each record keeps the source
values and says where every derived value came from.

Read counts can come from four places, in this order of precedence:

1. "Supplied": an alternate read count column in the file (for example iVar
   ALT_DP). A supplied reference count (REF_DP) is kept as well.
2. "Base counts": a per-position A/C/G/T table for the same sample and
   position. The reference and alternative counts are the counts of the Ref
   and Alt bases; the denominator is that table's depth.
3. "Reconstructed": reported frequency x total depth, when no count exists.
   A record gets one only when exactly one whole number of reads is
   compatible with the reported frequency under the rounding rule the table
   itself establishes (see `reconstruction_check`); otherwise the frequency
   is kept and no count is invented. Reconstructed counts are derived, not
   measured, and are labeled so.
4. "Frequency only": no count can be established; no interval is made.

A reference read count is never derived as depth - alternative reads: the
depth can include other alleles, deletions, or low-quality bases.

The observed VAF is alternative reads / total usable depth for count-based
records (the denominator of the source frequency, which includes any other
alleles at the position). The reported frequency is always kept unchanged.
"""

import math
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

import numpy as np
import pandas as pd

from genomics.frequency_uncertainty import wilson_interval
from genomics.pooled_observations import COUNT_COLUMNS
from genomics.unified_schema import FREQUENCY_TOLERANCE, NUCLEOTIDES


SUPPLIED = "Supplied"
BASE_COUNTS = "Base counts"
RECONSTRUCTED = "Reconstructed"
FREQUENCY_ONLY = "Frequency only"
NO_DEPTH = "No depth"
# Audit F-27: an alternate count supplied without a depth is kept, but it has no denominator.
SUPPLIED_NO_DEPTH = "Supplied count, no depth"
COUNT_SOURCES = [SUPPLIED, BASE_COUNTS, RECONSTRUCTED, FREQUENCY_ONLY, NO_DEPTH, SUPPLIED_NO_DEPTH]

COUNT_SOURCE_TEXT = {
    SUPPLIED: "Alternate read count supplied in the file",
    BASE_COUNTS: "Counts of the Ref and Alt bases in the per-position A/C/G/T table",
    RECONSTRUCTED: ("Reconstructed as reported frequency x total depth (derived, not measured; "
                    "the only whole count compatible with the frequency's rounding)"),
    FREQUENCY_ONLY: "No read counts: only the reported frequency is available",
    NO_DEPTH: "No read depth was supplied, so no count can be established",
    SUPPLIED_NO_DEPTH: ("Alternate read count supplied, but no read depth: the denominator is unavailable, so "
                        "no VAF or interval is calculated from it"),
}

INTERVAL_SUPPLIED = "Calculated (supplied counts)"
INTERVAL_BASE_COUNTS = "Calculated (base counts)"
INTERVAL_RECONSTRUCTED = "Approximate (reconstructed counts)"
NO_INTERVAL_FREQUENCY_ONLY = "Not calculated: no read counts"
NO_INTERVAL_DEPTH = "Not calculated: no read depth"
NO_INTERVAL_DISAGREE = "Not calculated: reported frequency and counts disagree"
NO_INTERVAL_CONFLICT = "Not calculated: conflicting repeated records"
NO_INTERVAL_REPEAT = "Not calculated: repeated record (counted once)"
NO_INTERVAL_SITE_SUM = "Not calculated: allele frequencies at this site sum above 1"

EVIDENCE_COLUMNS = [
    "Sample_ID", "Collection_Date", "Collection_Date_Original", "Collection_Date_Status",
    "Location_Name", "Organism", "Reference_ID", "Reference_Status", "Annotated_Region",
    "Position", "Ref", "Alt", "Variant_Key",
    "Ref_Read_Count", "Ref_Count_Source", "Alt_Read_Count", "Alt_Count_Source",
    "Total_Depth", "Depth_Source", "Reported_Frequency", "Count_Derived_Frequency",
    "Frequency_Difference", "Frequency_Check", "VAF", "VAF_Source",
    "Wilson_Lower", "Wilson_Upper", "Interval_Width", "Interval_Status",
    "Coverage_Status", "QC_Status", "Analysis_Included", "Duplicate_Status", "Counted_Once",
    "Alleles_At_Site", "Validation_Warnings", "Data_Source",
    # Audit F-16: the frequency as written, and why a count was or was not reconstructed.
    "Reported_Frequency_Text", "Reported_Frequency_Unit", "Count_Reconstruction",
    "Compatible_Alt_Counts", "Frequency_Rounding_Rule",
]


def provenance_text(data, name):
    if name not in data:
        return [""] * len(data)
    return data[name].fillna("").astype(str).tolist()


def round_significant(value, digits):
    if value == 0:
        return 0.0
    return round(value, digits - 1 - int(math.floor(math.log10(abs(value)))))


# How reported frequencies were rounded (audit finding F-16). A written value
# such as '0.0012' only says the true value was within half a unit of its last
# written digit, unless the whole table shows that trailing zeros were removed
# at a fixed precision (iVar writes 6 significant digits: '0.14' = 0.140000).
WRITTEN_PRECISION = "Written precision"
SIGNIFICANT_DIGITS = "Significant digits"
DECIMAL_PLACES = "Decimal places"
# A table-wide rounding rule is accepted only when at least this share of at
# least this many values are written at exactly that precision, and every
# value can be reproduced under it. Otherwise each value's own digits are used.
CONVENTION_SHARE = 0.75
CONVENTION_MINIMUM_RECORDS = 20


def half_unit(frequency, digits, decimals, convention, table_digits, table_decimals):
    """Half the rounding unit of one reported frequency (as a Decimal) under one convention."""

    if convention == SIGNIFICANT_DIGITS:
        exponent = int(math.floor(math.log10(frequency))) - table_digits + 1
        return Decimal(5).scaleb(exponent - 1)
    places = table_decimals if convention == DECIMAL_PLACES else decimals
    return Decimal(5).scaleb(-places - 1)


def compatible_counts(frequency, depth, half):
    """(lowest, highest) whole alternate-read counts whose ratio to `depth` rounds to `frequency`.

    Exact decimal arithmetic; both interval ends are included because the
    source's tie-breaking rule is unknown. (lowest > highest) means none.
    """

    value, depth = Decimal(frequency), Decimal(int(depth))
    low = max(Decimal(0), (value - half) * depth)
    high = min(depth, (value + half) * depth)
    return int(low.to_integral_value(rounding=ROUND_CEILING)), int(high.to_integral_value(rounding=ROUND_FLOOR))


def table_conventions(digits, decimals):
    """The table-wide rounding rules the written values support, with the evidence for each."""

    found = []
    known_digits = [value for value in digits if value is not None]
    known_decimals = [value for value in decimals if value is not None]
    for name, values, minimum in ((SIGNIFICANT_DIGITS, known_digits, 3), (DECIMAL_PLACES, known_decimals, 2)):
        if len(values) < CONVENTION_MINIMUM_RECORDS:
            continue
        top = max(values)
        share = sum(1 for value in values if value == top) / len(values)
        if top >= minimum and share >= CONVENTION_SHARE:
            found.append((name, top, share))
    return found


def reconstruction_check(frequencies, depths, digits, decimals=None):
    """Decide which alternate counts can be reconstructed from frequency x depth.

    `digits` and `decimals` are the significant digits and decimal places
    written in each reported frequency (decimals on the 0-1 scale, so a
    percentage's are shifted by 2; see `wastewater.processed_snv`).

    The rounding rule (convention) is taken from the table itself:
    - "Significant digits": at least 75% of at least 20 values are written
      with the same, largest number of significant digits (e.g. iVar's 6).
    - "Decimal places": the same for decimal places (a fixed-decimal table).
    - Otherwise "Written precision": each value is only trusted to its own
      last written digit. This is always the most cautious reading.
    A table-wide rule that cannot reproduce every value is not used. When both
    table-wide rules are supported, a count must be unique under both.

    A record gets a count only when exactly one whole number is compatible.
    If any record has no compatible count, the frequency and depth do not
    share a denominator and nothing in the table is reconstructed.

    Returns (counts as a float array with NaN where not reconstructed, details);
    details["records"] has, per record, the status text and compatible range.
    """

    frequencies = np.asarray(frequencies, dtype=float)
    depths = np.asarray(depths, dtype=float)
    count = len(frequencies)
    digits = [None if pd.isna(value) else int(value) for value in pd.array(list(digits), dtype="Int64")]
    if decimals is None:
        decimals = [None] * count
    decimals = [None if pd.isna(value) else int(value) for value in pd.array(list(decimals), dtype="Int64")]
    counts = np.full(count, np.nan)
    details = {"eligible": count, "precision": None, "convention": None, "convention_evidence": "",
               "unique": 0, "ambiguous": 0, "not_reproduced": 0, "used": False,
               "records": [("", "") for _ in range(count)]}
    if not count or all(value is None for value in digits):
        return counts, details

    conventions = table_conventions(digits, decimals)
    table_digits = next((top for name, top, _ in conventions if name == SIGNIFICANT_DIGITS), None)
    table_decimals = next((top for name, top, _ in conventions if name == DECIMAL_PLACES), None)

    def ranges(convention):
        result = []
        for frequency, depth, own_digits, own_decimals in zip(frequencies, depths, digits, decimals):
            if own_digits is None or own_decimals is None:
                result.append(None)
                continue
            # The value itself, not a re-rounded float (percent text is already shifted in `decimals`).
            exact = Decimal(repr(float(frequency)))
            half = half_unit(float(exact), own_digits, own_decimals, convention, table_digits, table_decimals)
            result.append(compatible_counts(exact, depth, half))
        return result

    usable = []
    for name, top, share in conventions:
        found = ranges(name)
        if all(item is not None and item[0] <= item[1] for item in found):
            usable.append((name, top, share, found))
    if usable:
        details["convention"] = " and ".join(f"{name} ({top})" for name, top, _, _ in usable)
        details["precision"] = next((top for name, top, _, _ in usable if name == SIGNIFICANT_DIGITS), None)
        details["convention_evidence"] = "; ".join(
            f"{share:.0%} of {count} values are written with exactly {top} "
            + ("significant digits" if name == SIGNIFICANT_DIGITS else "decimal places")
            for name, top, share, _ in usable)
        options = [found for _, _, _, found in usable]
    else:
        details["convention"] = WRITTEN_PRECISION
        details["convention_evidence"] = ("No table-wide rounding rule is established by the written values, "
                                          "so each value is trusted only to its own last written digit")
        options = [ranges(WRITTEN_PRECISION)]

    records = []
    candidates = np.full(count, np.nan)
    for index in range(count):
        found = [option[index] for option in options]
        if any(item is None for item in found):
            records.append(("Not reconstructed: the written frequency could not be read", ""))
            details["not_reproduced"] += 1
            continue
        low, high = max(item[0] for item in found), min(item[1] for item in found)
        span = f"{min(item[0] for item in found)}-{max(item[1] for item in found)}"
        if any(item[0] > item[1] for item in found) or low > high:
            records.append(("Not reconstructed: no whole read count reproduces the reported frequency "
                            "at this depth", ""))
            details["not_reproduced"] += 1
        elif all(item[0] == item[1] == low for item in found):
            candidates[index] = low
            records.append(("Reconstructed: one compatible count", str(low)))
            details["unique"] += 1
        else:
            records.append(("Not reconstructed: several read counts are compatible with the rounded "
                            "frequency", span))
            details["ambiguous"] += 1
    if details["not_reproduced"]:
        records = [("Not reconstructed: some frequencies in this table cannot come from their stated depth, "
                    "so the depth is not the frequency's denominator", item[1]) for item in records]
    else:
        details["used"] = True
        counts = candidates
    details["records"] = records
    return counts, details


def base_count_lookup(variants, position_table):
    """Ref and Alt base counts and depth for each variant record, from the A/C/G/T table."""

    empty = pd.DataFrame(index=variants.index, columns=["Base_Ref", "Base_Alt", "Base_Depth"], dtype=float)
    if position_table is None or not position_table.attrs.get("has_base_counts", False):
        return empty
    keys = ["Sample_ID", "Reference_ID", "Position"]
    cells = variants[keys + ["Ref", "Alt"]].copy()
    cells["Position"] = cells["Position"].astype(int)
    merged = cells.reset_index().merge(position_table[keys + ["Depth"] + COUNT_COLUMNS], on=keys,
                                       how="left").set_index("index")
    column_for = dict(zip(NUCLEOTIDES, COUNT_COLUMNS))
    rows = merged.to_dict("records")
    return pd.DataFrame({
        "Base_Ref": [row[column_for[row["Ref"]]] for row in rows],
        "Base_Alt": [row[column_for[row["Alt"]]] for row in rows],
        "Base_Depth": [row["Depth"] for row in rows],
    }, index=merged.index, dtype=float)


def organism_label(reference, input_format):
    if reference is not None and reference.get("Description"):
        return f"From the reference FASTA: {reference['Description']}"
    if input_format and "Fontenele" in input_format:
        return "SARS-CoV-2 (stated by the publication)"
    return "Not supplied"


def coverage_status(depth, minimum_depth):
    if pd.isna(depth):
        return "Reported call; depth not supplied"
    if depth < minimum_depth:
        return f"Reported call; depth {int(depth)} below {minimum_depth}"
    return f"Reported call; depth at least {minimum_depth}"


def reference_warning(group_status, record_check):
    """Warning words for one record (audit F-24): the reference group's status is not the record's own check.

    A matching Ref base shows that one position agrees; it does not make a
    whole coordinate system compatible, so neither level is reported as the other.
    """

    if group_status == "Verified compatible":
        return []
    if group_status == "Verified compatible, with record-level mismatches":
        if record_check.startswith("Pass"):
            return ["reference partly mismatched (this record's base matches; other records on it do not)"]
        return ["reference base does not match"]
    if group_status == "Verified mismatch":
        return ["reference verified as mismatched"]
    return ["reference not verified"]


def build_variant_evidence(variants, position_table=None, reference_status=None, reference=None,
                           input_format="", minimum_depth=20, tolerance=FREQUENCY_TOLERANCE):
    """Return (evidence table, reconstruction details) for the pooled variant records.

    `variants` is the pooled variant table after quality control. Missing
    values stay missing: no depth, count, date, or frequency is invented.
    """

    data = variants.reset_index(drop=True)
    count = len(data)
    reported = data["Alt_Frequency"].astype(float).to_numpy()
    depth = pd.to_numeric(data["Read_Depth"], errors="coerce").astype(float).to_numpy()
    supplied = pd.to_numeric(data["Alt_Depth"], errors="coerce").astype(float).to_numpy()
    supplied_ref = (pd.to_numeric(data["Ref_Depth"], errors="coerce").astype(float).to_numpy()
                    if "Ref_Depth" in data else np.full(count, np.nan))
    bases = base_count_lookup(data, position_table)

    alt = np.full(count, np.nan)
    ref = np.full(count, np.nan)
    total = np.full(count, np.nan)
    alt_source = np.full(count, FREQUENCY_ONLY, dtype=object)
    ref_source = np.full(count, "Not supplied (not derived as depth minus alternate reads)", dtype=object)
    depth_source = np.full(count, "Total depth reported for the call", dtype=object)

    has_supplied = np.isfinite(supplied) & np.isfinite(depth)
    alt[has_supplied], total[has_supplied] = supplied[has_supplied], depth[has_supplied]
    alt_source[has_supplied] = SUPPLIED
    has_ref = np.isfinite(supplied_ref)
    ref[has_ref] = supplied_ref[has_ref]
    ref_source[has_ref] = "Supplied in the file"

    base_alt = bases["Base_Alt"].to_numpy()
    base_depth = bases["Base_Depth"].to_numpy()
    use_bases = ~has_supplied & np.isfinite(base_alt) & np.isfinite(base_depth) & (base_depth > 0)
    alt[use_bases], total[use_bases] = base_alt[use_bases], base_depth[use_bases]
    alt_source[use_bases] = BASE_COUNTS
    depth_source[use_bases] = "Depth in the per-position table"
    base_ref = bases["Base_Ref"].to_numpy()
    ref_from_bases = ~has_ref & np.isfinite(base_ref)
    ref[ref_from_bases] = base_ref[ref_from_bases]
    ref_source[ref_from_bases] = "Count of the Ref base in the per-position table"

    no_depth = ~np.isfinite(depth) & ~use_bases
    alt_source[no_depth & ~has_supplied] = NO_DEPTH
    count_only = no_depth & np.isfinite(supplied)
    alt[count_only] = supplied[count_only]
    alt_source[count_only] = SUPPLIED_NO_DEPTH
    depth_source[~np.isfinite(depth) & ~use_bases] = "Not supplied"

    eligible = (alt_source == FREQUENCY_ONLY) & np.isfinite(depth) & (depth >= 1) & (reported > 0)
    eligible_index = np.flatnonzero(eligible)

    def provenance(name):
        values = data[name] if name in data else pd.Series([pd.NA] * count)
        return list(pd.Series(values).iloc[eligible_index])

    rebuilt, details = reconstruction_check(reported[eligible], depth[eligible],
                                            provenance("Frequency_Significant_Digits"),
                                            provenance("Frequency_Decimals"))
    ok = np.isfinite(rebuilt)
    alt[eligible_index[ok]] = rebuilt[ok]
    total[eligible_index[ok]] = depth[eligible_index[ok]]
    alt_source[eligible_index[ok]] = RECONSTRUCTED
    reconstruction = np.full(count, "", dtype=object)
    compatible = np.full(count, "", dtype=object)
    reconstruction[has_supplied] = "Not needed: counts supplied"
    reconstruction[use_bases] = "Not needed: base counts"
    reconstruction[alt_source == NO_DEPTH] = "Not possible: no read depth"
    reconstruction[alt_source == SUPPLIED_NO_DEPTH] = "Not needed: count supplied (no depth to divide by)"
    for position, (text, span) in zip(eligible_index, details["records"]):
        reconstruction[position], compatible[position] = text, span
    reconstruction[(reconstruction == "") & (alt_source == FREQUENCY_ONLY)] = "Not possible: no usable depth"
    precision = np.full(count, "", dtype=object)
    precision[eligible_index] = f"{details['convention']}: {details['convention_evidence']}" if details["convention"] else ""

    with np.errstate(divide="ignore", invalid="ignore"):
        derived = np.where(np.isfinite(alt) & (total > 0), alt / total, np.nan)
    difference = reported - derived
    checks = []
    for source, gap in zip(alt_source, difference):
        if source == RECONSTRUCTED:
            checks.append("Consistent by construction (reconstructed)")
        elif not np.isfinite(gap):
            checks.append("No counts to compare")
        elif abs(gap) <= tolerance:
            checks.append("Agrees with counts")
        else:
            checks.append(f"Differs from counts by {gap:+.4f}")
    checks = np.array(checks, dtype=object)

    # Sites with several alternative alleles in one sample: each allele keeps its
    # own binomial (allele vs everything else), but frequencies must not sum above 1.
    counted = data["Counted_Once"].to_numpy(dtype=bool) if "Counted_Once" in data else np.ones(count, bool)
    site_keys = ["Sample_ID", "Reference_ID", "Position"]
    site = data[site_keys].copy()
    site["Reported"] = np.where(counted, reported, 0.0)
    site["Counted"] = counted.astype(int)
    alleles = site.groupby(site_keys)["Counted"].transform("sum").to_numpy()
    site_sum = site.groupby(site_keys)["Reported"].transform("sum").to_numpy()
    over_one = site_sum > 1 + tolerance

    duplicate = data["Duplicate_Status"].astype(str).to_numpy() if "Duplicate_Status" in data else np.full(count, "")
    conflicting = np.array(["conflicting" in text for text in duplicate])
    status = np.empty(count, dtype=object)
    for index in range(count):
        source = alt_source[index]
        if not counted[index]:
            status[index] = NO_INTERVAL_REPEAT
        elif conflicting[index]:
            status[index] = NO_INTERVAL_CONFLICT
        elif source in (NO_DEPTH, SUPPLIED_NO_DEPTH):
            status[index] = NO_INTERVAL_DEPTH
        elif source == FREQUENCY_ONLY:
            status[index] = NO_INTERVAL_FREQUENCY_ONLY
        elif checks[index].startswith("Differs"):
            status[index] = NO_INTERVAL_DISAGREE
        elif over_one[index]:
            status[index] = NO_INTERVAL_SITE_SUM
        else:
            status[index] = {SUPPLIED: INTERVAL_SUPPLIED, BASE_COUNTS: INTERVAL_BASE_COUNTS,
                             RECONSTRUCTED: INTERVAL_RECONSTRUCTED}[source]
    calculable = np.array([text.startswith(("Calculated", "Approximate")) for text in status])
    lower, upper = wilson_interval(np.where(calculable, alt, np.nan), np.where(calculable, total, np.nan))

    vaf = np.where(calculable, derived, reported)
    # Without usable counts the VAF shown is the reported value; Interval_Status says why.
    vaf_source = np.where(calculable, "Alternative reads / total depth", "Reported frequency")

    references = {}
    if reference_status is not None and not reference_status.empty:
        references = dict(zip(reference_status["Reference_ID"], reference_status["Status"]))
    region = [""] * count
    for column in ["Published_Annotation", "Source_Gene_Feature"]:
        if column in data:
            region = [old or ("" if pd.isna(new) else str(new)) for old, new in zip(region, data[column])]

    warnings = []
    own_check = (data["QC_Reference_Base"].astype(str).tolist() if "QC_Reference_Base" in data
                 else [""] * count)
    for index, row in enumerate(data[["Reference_ID", "Analysis_Included"]].itertuples(index=False)):
        items = []
        items += reference_warning(references.get(row.Reference_ID, ""), own_check[index])
        if not row.Analysis_Included:
            items.append("excluded by QC")
        if checks[index].startswith("Differs"):
            items.append("frequency and counts disagree")
        if "Repeated" in duplicate[index]:
            items.append("repeated record")
        if over_one[index]:
            items.append("site frequencies sum above 1")
        if alt_source[index] == RECONSTRUCTED:
            items.append("counts reconstructed")
        if "Collection_Date_Status" in data and data["Collection_Date_Status"].iloc[index] not in ("Parsed", "Parsed with the selected day/month order"):
            items.append("date not usable")
        warnings.append("; ".join(items))

    evidence = pd.DataFrame({
        "Sample_ID": data["Sample_ID"],
        "Collection_Date": data["Collection_Date"],
        "Collection_Date_Original": data.get("Collection_Date_Original", pd.Series([pd.NA] * count)),
        "Collection_Date_Status": data.get("Collection_Date_Status", pd.Series([pd.NA] * count)),
        "Location_Name": data["Location_Name"],
        "Organism": organism_label(reference, input_format),
        "Reference_ID": data["Reference_ID"],
        "Reference_Status": [references.get(value, "Not evaluated") for value in data["Reference_ID"]],
        "Annotated_Region": region,
        "Position": data["Position"], "Ref": data["Ref"], "Alt": data["Alt"],
        "Variant_Key": data["Variant_Key"],
        "Ref_Read_Count": pd.array(np.where(np.isfinite(ref), ref, np.nan), dtype="Float64").round().astype("Int64"),
        "Ref_Count_Source": ref_source,
        "Alt_Read_Count": pd.array(np.where(np.isfinite(alt), alt, np.nan), dtype="Float64").round().astype("Int64"),
        "Alt_Count_Source": alt_source,
        "Total_Depth": pd.array(np.where(np.isfinite(total), total, depth), dtype="Float64").round().astype("Int64"),
        "Depth_Source": depth_source,
        "Reported_Frequency": reported,
        "Count_Derived_Frequency": derived,
        "Frequency_Difference": difference,
        "Frequency_Check": checks,
        "VAF": vaf,
        "VAF_Source": vaf_source,
        "Wilson_Lower": lower,
        "Wilson_Upper": upper,
        "Interval_Width": upper - lower,
        "Interval_Status": status,
        "Coverage_Status": [coverage_status(value, minimum_depth) for value in np.where(np.isfinite(total), total, depth)],
        "QC_Status": data["Quality_Status"],
        "Analysis_Included": data["Analysis_Included"].astype(bool),
        "Duplicate_Status": duplicate,
        "Counted_Once": counted,
        "Alleles_At_Site": alleles,
        "Validation_Warnings": warnings,
        "Data_Source": data["Data_Source"],
        "Reported_Frequency_Text": provenance_text(data, "Source_Frequency_Text"),
        "Reported_Frequency_Unit": provenance_text(data, "Source_Frequency_Unit"),
        "Count_Reconstruction": reconstruction,
        "Compatible_Alt_Counts": compatible,
        "Frequency_Rounding_Rule": precision,
    }, columns=EVIDENCE_COLUMNS)
    return evidence, details


def validate_evidence(evidence):
    """Return a list of internal-consistency problems (empty when the table is valid)."""

    problems = []
    missing = [name for name in EVIDENCE_COLUMNS if name not in evidence.columns]
    if missing:
        return ["Evidence table is missing column(s): " + ", ".join(missing)]
    counts = evidence[evidence["Alt_Count_Source"].isin([SUPPLIED, BASE_COUNTS, RECONSTRUCTED])]
    alt = counts["Alt_Read_Count"].astype("Float64")
    depth = counts["Total_Depth"].astype("Float64")
    if (alt.isna() | depth.isna()).any():
        problems.append("A count-based record lacks an alternate count or depth.")
    if (alt < 0).any() or (alt > depth).any():
        problems.append("An alternate count is negative or larger than the depth.")
    if (depth < 1).any():
        problems.append("A count-based record has depth below 1.")
    no_counts = evidence[evidence["Alt_Count_Source"].isin([FREQUENCY_ONLY, NO_DEPTH])]
    if no_counts["Alt_Read_Count"].notna().any() or no_counts["Wilson_Lower"].notna().any():
        problems.append("A record without counts has a count or an interval.")
    with_interval = evidence[evidence["Wilson_Lower"].notna()]
    inside = ((with_interval["Wilson_Lower"] <= with_interval["VAF"] + 1e-12)
              & (with_interval["VAF"] <= with_interval["Wilson_Upper"] + 1e-12))
    if not inside.all():
        problems.append("An observed VAF lies outside its own interval.")
    if not evidence["Reported_Frequency"].between(0, 1).all():
        problems.append("A reported frequency is outside 0 to 1.")
    return problems
