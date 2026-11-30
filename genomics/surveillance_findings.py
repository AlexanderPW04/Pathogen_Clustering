"""Unified surveillance findings: deterministic statements built only from calculated results.

Two outputs:

- mutation_evidence_summary.csv: one row per reference-matched mutation
  with each source's own measurement side by side (individual carrier
  proportion among callable sequences; pooled VAF), dates, locations,
  predicted consequence, and longitudinal category. The two measurements
  are never averaged or combined.
- integrated_surveillance_findings.csv: short statements. Each rule below
  writes its statement only when every condition it names is met, and every
  statement names its measurement, figure, table, evidence source, and
  limitation. No statement claims an outbreak, transmission, lineage,
  virulence, severity, or prevalence; Claude is never used here.
"""

import pandas as pd

from genomics.longitudinal_analysis import annotation_lookup
from genomics.variant_matching import SHARED

FINDING_COLUMNS = ["Finding_ID", "Topic", "Statement", "Measurement", "Supporting_Figure", "Supporting_Table",
                   "Evidence_Source", "Limitation"]
EVIDENCE_COLUMNS = [
    "Variant_Key", "Gene", "Amino_Acid_Change", "Consequence", "Evidence_Category",
    "Individual_Carriers", "Individual_Callable_Sequences", "Individual_Carrier_Percent",
    "Pooled_Samples_Reporting", "Pooled_Median_VAF_Percent", "Pooled_Max_VAF_Percent",
    "First_Individual_Date", "First_Pooled_Date", "Collection_Periods",
    "Geographic_Correspondence", "Pooled_Change_Category", "Pooled_Slope_Log_Odds_Per_30_Days",
    "Pooled_Q_Value_BH", "Individual_Change_Category", "Pooled_Samples_With_Approved_Publication_Metadata",
    "Measurement_Note",
]
MEASUREMENT_NOTE = ("Carrier percent = carriers / callable individual sequences; VAF = alternative reads / usable "
                    "pooled reads. Different measurements; neither is infection prevalence.")
NO_CLAIMS = ("Does not establish transmission, an outbreak, a lineage, or a change in virulence, severity, or "
             "prevalence.")


def _date(value):
    return "" if pd.isna(value) else str(pd.Timestamp(value).date())


def _periods(comparison_row, window):
    if pd.isna(comparison_row.get("First_Individual_Date")) or pd.isna(comparison_row.get("First_Pooled_Date")):
        # A mutation seen in one source only has no carrier/reporting date in the other (final audit wording).
        return "Not established: no dated carrier or reporting sample in one source"
    pairs = comparison_row.get("Date_Pairs_Within_Window")
    if pd.notna(pairs) and pairs > 0:
        return f"Compatible: carrier and reporting samples within {window} days"
    return f"Not compatible: no carrier and reporting samples within {window} days"


def _geography(row):
    km = row.get("Nearest_Km_Between_Carriers")
    if pd.notna(km):
        return f"Nearest carrier and reporting samples {km:g} km apart (coordinates)"
    individual = {name.strip() for name in str(row.get("Individual_Carrier_Locations") or "").split(";")
                  if name.strip()}
    pooled = {name.strip() for name in str(row.get("Pooled_Reporting_Locations") or "").split(";") if name.strip()}
    if individual and pooled:
        if individual & pooled:
            return "Same documented location name (no coordinate distance)"
        return "Cannot be established: different or broad location names, no coordinates"
    return "Cannot be established: location missing in one source"


def mutation_evidence_table(result):
    """One row per compared mutation; empty unless both sources were compared on one reference."""

    comparison = (result.get("comparison") or {}).get("table")
    if comparison is None or comparison.empty:
        return pd.DataFrame(columns=EVIDENCE_COLUMNS)
    tables = result["tables"]
    window = result["settings"].get("date_window_days")
    models = tables.get("longitudinal_model_results.csv")
    pooled_models = individual_models = pd.DataFrame()
    if models is not None and len(models):
        pooled_models = models[models["Source"].eq("Pooled samples")].set_index("Variant_Key")
        individual_models = models[models["Source"].eq("Individual sequences")].set_index("Variant_Key")
    annotation = annotation_lookup(tables)
    overrides = set((result.get("metadata_overrides") or {}).keys())
    pooled_variants = result["pooled"]["variants"] if result.get("pooled") else pd.DataFrame()
    reporting = (pooled_variants[pooled_variants["Analysis_Included"]].groupby("Variant_Key")["Sample_ID"]
                 .agg(lambda ids: set(map(str, ids))) if len(pooled_variants) else pd.Series(dtype=object))
    rows = []
    for row in comparison.to_dict("records"):
        key = row["Variant_Key"]
        callable_sequences = sum(int(row.get(name) or 0) for name in
                                 ["Individual_Carriers", "Individual_Reference_Calls", "Individual_Other_Allele"])
        carriers = int(row.get("Individual_Carriers") or 0)
        pooled = pooled_models.loc[key] if key in pooled_models.index else None
        individual = individual_models.loc[key] if key in individual_models.index else None
        info = annotation.get(key, {})
        rows.append({
            "Variant_Key": key,
            "Gene": info.get("Gene", ""), "Amino_Acid_Change": info.get("Amino_Acid_Change", ""),
            "Consequence": info.get("Consequence", ""),
            "Evidence_Category": row["Category"],
            "Individual_Carriers": carriers, "Individual_Callable_Sequences": callable_sequences,
            "Individual_Carrier_Percent": round(100 * carriers / callable_sequences, 2) if callable_sequences else None,
            "Pooled_Samples_Reporting": row.get("Pooled_Reported"),
            "Pooled_Median_VAF_Percent": (round(100 * row["Pooled_Frequency_Median"], 3)
                                          if pd.notna(row.get("Pooled_Frequency_Median")) else None),
            "Pooled_Max_VAF_Percent": (round(100 * row["Pooled_Frequency_Max"], 3)
                                       if pd.notna(row.get("Pooled_Frequency_Max")) else None),
            "First_Individual_Date": _date(row.get("First_Individual_Date")),
            "First_Pooled_Date": _date(row.get("First_Pooled_Date")),
            "Collection_Periods": _periods(row, window),
            "Geographic_Correspondence": _geography(row),
            "Pooled_Change_Category": pooled["Change_Category"] if pooled is not None else "Not modeled",
            "Pooled_Slope_Log_Odds_Per_30_Days": pooled["Slope_Log_Odds_Per_30_Days"] if pooled is not None else None,
            "Pooled_Q_Value_BH": pooled["Q_Value_BH"] if pooled is not None else None,
            "Individual_Change_Category": individual["Change_Category"] if individual is not None else "Not modeled",
            "Pooled_Samples_With_Approved_Publication_Metadata": len(reporting.get(key, set()) & overrides),
            "Measurement_Note": MEASUREMENT_NOTE,
        })
    return pd.DataFrame(rows, columns=EVIDENCE_COLUMNS)


def _finding(findings, topic, statement, measurement, figure, table, source, limitation):
    findings.append({"Finding_ID": f"F{len(findings) + 1}", "Topic": topic, "Statement": statement,
                     "Measurement": measurement, "Supporting_Figure": figure, "Supporting_Table": table,
                     "Evidence_Source": source, "Limitation": limitation})


def _monitoring(findings, summary, source, unit_text, table_figure):
    if not summary:
        return
    categories = summary["categories"]
    up = categories.get("Increasing", 0) + categories.get("Increasing among known values", 0)
    down = categories.get("Decreasing", 0) + categories.get("Decreasing among known values", 0)
    if summary["fitted"] == 0:
        _finding(findings, "Changes over time",
                 f"No {unit_text} had enough repeated observations to model; only descriptive summaries are "
                 "shown.", "Model eligibility", "", "longitudinal_model_diagnostics.csv", source,
                 "Insufficient repeated observations is not evidence of stability.")
        return
    differ = categories.get("Site trajectories differ", 0)
    unchanged = summary["fitted"] - up - down - differ
    scope = f"{summary['fitted']:,} of {summary['mutations']:,} {unit_text} with repeated observations were modeled."
    if not (up or down or differ):
        outcome = " None showed a statistically supported increase or decrease after multiple-testing correction."
    else:
        parts = [f"{up:,} showed a statistically supported increase", f"{down:,} a decrease"]
        if differ:
            parts.append(f"{differ:,} changed differently between sites (no common direction)")
        outcome = (" After multiple-testing correction, " + ", ".join(parts[:-1]) + " and " + parts[-1]
                   + f"; {unchanged:,} showed no supported change.")
    _finding(findings, "Changes over time", scope + outcome,
             f"Slope in log-odds per 30 days; Benjamini-Hochberg correction at a 5% false discovery rate across "
             f"{summary['tests']} tests", table_figure,
             "longitudinal_model_results.csv", source,
             "Statistical change in an observed frequency, not a validated early-warning signal. " + NO_CLAIMS)


def build_findings(result, evidence):
    findings = []
    longitudinal = result.get("longitudinal") or {}
    pooled, individual = longitudinal.get("pooled"), longitudinal.get("individual")
    if len(evidence):
        shared = evidence[evidence["Evidence_Category"].eq(SHARED)]
        _finding(findings, "Cross-source evidence",
                 f"{len(shared)} reference-matched mutation(s) were seen in both individual sequences and pooled "
                 "samples; their measurements are kept separate.",
                 "Evidence category per mutation", "cross_source", "mutation_evidence_summary.csv",
                 "Individual sequences and pooled samples on one verified reference",
                 "Observation in both sources does not establish that the same infections were sampled. "
                 + NO_CLAIMS)
        for row in shared.to_dict("records"):
            category = str(row["Pooled_Change_Category"])
            if not category.startswith(("Increasing", "Decreasing")):
                continue
            direction = "increased" if category.startswith("Increasing") else "decreased"
            qualifier = " (known values only)" if "known values" in category else ""
            _finding(findings, "Cross-source evidence",
                     f"{row['Variant_Key'].split(':', 1)[1]}, seen in both sources, {direction} in frequency "
                     f"across repeated pooled samples{qualifier} (statistically supported).",
                     f"Pooled slope {row['Pooled_Slope_Log_Odds_Per_30_Days']:+.3f} log-odds per 30 days, "
                     f"BH-adjusted p = {row['Pooled_Q_Value_BH']:.3g}", "longitudinal_estimates",
                     "mutation_evidence_summary.csv", "Individual sequences and pooled samples",
                     "VAF is not prevalence; the individual carrier percentage is a different measurement. "
                     + NO_CLAIMS)
            if len(findings) >= 8:
                break
        periods = shared["Collection_Periods"].str.startswith("Not compatible").sum()
        if len(shared) and periods == len(shared):
            _finding(findings, "Collection periods",
                     "Individual and pooled samples with the shared mutations were not collected within the date "
                     "window, so their timing cannot be compared.", "Date pairs within window",
                     "cross_source_timeline", "mutation_evidence_summary.csv", "Collection dates",
                     "Sampling periods that differ substantially limit any cross-source comparison.")
        broad = shared["Geographic_Correspondence"].str.startswith("Cannot be established").sum()
        if broad:
            _finding(findings, "Geography",
                     f"Locations are missing, broad, or lack coordinates for {broad} of {len(shared)} shared "
                     "mutation(s), so their geography cannot be compared.", "Location precision",
                     "geography", "mutation_evidence_summary.csv", "Collection locations",
                     "Broad place names or their centroids are not precise collection coordinates.")
    _monitoring(findings, pooled, "Pooled samples (VAF at documented sites)", "pooled mutations",
                "longitudinal_estimates")
    _monitoring(findings, individual, "Individual sequences (carrier proportion)", "individual-sequence mutations",
                "")
    if pooled and pooled.get("unknown"):
        _finding(findings, "Completeness",
                 f"{pooled['unknown']:,} pooled observation(s) of the monitored mutations are unknown (not "
                 "reported, coverage not supplied); they are not counted as 0%.",
                 "Observation state", "", "longitudinal_observations.csv", "Pooled samples",
                 "Trends from detections only can overstate frequencies; supply per-position depth or base "
                 "counts to confirm non-detections.")
    grouping = ((result.get("depth_aware") or {}).get("grouping") or {})
    if grouping.get("experimental"):
        # Only say that groups were calculated when a method actually ran (final audit).
        ran = any(method.get("ran") for method in grouping.get("methods", []))
        _finding(findings, "Experimental methods",
                 ("Experimental mutation-frequency groups were calculated; no finding above uses them.") if ran else
                 ("Experimental mutation-frequency groups were requested but could not be calculated for these "
                  "data."), "", "", "sprint5_grouping_parameters.csv", "Pooled samples",
                 "The grouping method did not pass its predefined validation criteria.")
    return pd.DataFrame(findings, columns=FINDING_COLUMNS)


def add_surveillance_findings(result):
    evidence = mutation_evidence_table(result)
    if len(evidence):
        result["tables"]["mutation_evidence_summary.csv"] = evidence
    findings = build_findings(result, evidence)
    if len(findings):
        result["tables"]["integrated_surveillance_findings.csv"] = findings
    result["surveillance_findings"] = findings.to_dict("records")
    return findings
