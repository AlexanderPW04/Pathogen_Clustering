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
genome per specimen, keep unassigned genomes in the denominator, and never combine typing schemes; pooled
data never produce individual genotypes. Time patterns are descriptive.
"""

import os
import textwrap
from datetime import datetime, timezone
from urllib.parse import urlparse

import numpy as np
import pandas as pd
from matplotlib.patches import FancyBboxPatch

from genomics.figures import CATEGORICAL, MUTED_TEXT, OTHER_GRAY, SURFACE, TEXT, new_figure, style_axis, to_png

TABLE_NAME = "surveillance_overview.csv"
FIGURE_NAME = "surveillance_overview"
UPLOADED = "Uploaded snapshot"
SYNTHETIC = "Synthetic example (simulated data)"
NEXTSTRAIN_VARIABLE = "NEXTSTRAIN_DATASET_URL"
UNASSIGNED = "Unassigned"
GENOTYPE_COLORS = ["#087f8c", "#4879bd", "#e4a14b", "#8a5cc2", "#d0656b", "#4f9a59", "#b07d3a", "#5f7f99"]
UNASSIGNED_COLOR = "#a8b5bf"
NOT_PREVALENCE = "Composition among sampled genomes, not population prevalence."


def percent(numerator, denominator):
    return None if not denominator else 100.0 * numerator / denominator


def percent_text(numerator, denominator):
    value = percent(numerator, denominator)
    return "Not available" if value is None else f"{value:.1f}%"


def metric(key, label, value, available=True, numerator=None, denominator=None, detail="", reason="",
           source="", scope="", rate=False):
    """One overview number. `value` is the number (or None); text is made once, here, for every output."""

    if not available:
        shown = "Not available"
    elif rate:
        shown = percent_text(numerator, denominator)
    else:
        shown = f"{int(value):,}"
    return {"key": key, "label": label, "value": value if available else None, "display": shown,
            "available": bool(available), "numerator": numerator, "denominator": denominator, "detail": detail,
            "reason": reason if not available else "", "source": source, "scope": scope}


def nextstrain_link():
    """The collaborator's dataset link when configured; the Nextstrain homepage alone is not a dataset."""

    url = (os.environ.get(NEXTSTRAIN_VARIABLE) or "").strip()
    if not url:
        return {"configured": False, "url": None, "text": "Collaborator's Nextstrain dataset: not configured. "
                                                          "Set NEXTSTRAIN_DATASET_URL on the server to link it."}
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return {"configured": False, "url": None, "text": "Collaborator's Nextstrain dataset: the configured link "
                                                          "is not an https address, so it is not shown."}
    if parsed.path.strip("/") == "":
        return {"configured": False, "url": None, "text": "Collaborator's Nextstrain dataset: not configured (the "
                                                          "configured address is a homepage, not a dataset)."}
    return {"configured": True, "url": url, "text": "Collaborator's Nextstrain dataset (opens the external site; "
                                                    "not synchronized with this run)"}


# ---------------------------------------------------------------------------
# Records analyzed in this run (no register needed)
# ---------------------------------------------------------------------------

def analyzed_ids(result):
    """Exact IDs of individual sequences and pooled specimens analyzed in this run."""

    individual = result.get("individual")
    sequences = set()
    if individual is not None and individual.get("samples") is not None and "Sample_ID" in individual["samples"]:
        sequences = {str(value).strip() for value in individual["samples"]["Sample_ID"].dropna()}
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
    counts = []
    if ids["sequences"]:
        counts.append({"label": "Individual sequences analyzed", "value": len(ids["sequences"]),
                       "detail": "uploaded sequence records in this run"})
    if ids["pooled_libraries"]:
        counts.append({"label": "Pooled libraries with variant data", "value": len(ids["pooled_libraries"]),
                       "detail": "sequencing libraries (Sample_ID), not specimens"})
    if ids["pooled_specimens"]:
        counts.append({"label": "Pooled specimens in the variant files", "value": len(ids["pooled_specimens"]),
                       "detail": "distinct Specimen_ID values"})
    return counts


# ---------------------------------------------------------------------------
# Register accounting
# ---------------------------------------------------------------------------

def week_start(dates):
    return dates.dt.to_period("W-SUN").dt.start_time


def individual_metrics(rows, ids, register):
    """Cards and supporting values for individual specimens in the register."""

    registered = len(rows)
    received_rows = rows["Received_Date"].ne("")
    received = int(received_rows.sum())
    sequenced = rows["Sequenced"].eq("yes")
    not_sequenced = int(rows["Sequenced"].eq("no").sum())
    sequencing_unknown = int(rows["Sequenced"].eq("unknown").sum())
    qc = rows["Genome_QC_Status"]
    passed = sequenced & qc.eq("pass")
    failed = sequenced & qc.eq("fail")
    unresolved = sequenced & qc.isin({"pending", "unknown"})
    has_representative = rows["Representative_Sequence_ID"].ne("")
    accepted = passed & has_representative
    pass_without_representative = int((passed & ~has_representative).sum())
    linked = accepted & rows["Representative_Sequence_ID"].isin(ids["sequences"])
    rules = sorted(set(rows.loc[passed | failed, "Genome_QC_Rule"]) - {""})
    rule_text = (f"Laboratory-reported QC outcome (rule: {', '.join(rules)})" if rules else
                 "Laboratory-reported QC outcome; no QC rule was stated")
    if pass_without_representative and rules:
        rule_text += f"; {pass_without_representative} pass(es) name no representative sequence and are not counted"

    scope = "Individual specimens in the uploaded register"
    if received == registered:
        received_card = metric("received", "Specimens received", received, source="Register: Received_Date",
                               scope=scope, detail=f"{not_sequenced:,} not yet sequenced"
                               + (f" · {sequencing_unknown:,} sequencing status unknown" if sequencing_unknown else ""))
    elif received:
        received_card = metric("received", "Specimens received", received, source="Register: Received_Date",
                               scope=scope, detail=f"of {registered:,} registered; {registered - received:,} have no "
                                                   "receipt date")
    else:
        received_card = metric("registered", "Specimens registered", registered, source="Register rows",
                               scope=scope, detail="No receipt dates supplied, so 'received' is not claimed")
    sequenced_card = metric(
        "sequenced", "Specimens sequenced", int(sequenced.sum()), source="Register: Sequenced = yes", scope=scope,
        numerator=int(sequenced.sum()), denominator=registered,
        detail=f"{int(failed.sum()):,} without a usable genome"
        + (f" · {int(unresolved.sum()):,} QC pending or unknown" if unresolved.any() else "")
        + (f" · {sequencing_unknown:,} status unknown" if sequencing_unknown else ""))
    usable_card = metric(
        "usable", "Usable representative genomes", int(accepted.sum()), source=rule_text, scope=scope,
        detail=f"{int(linked.sum()):,} linked to sequences analyzed in {ids.get('label', 'this run')}")

    reasons = []
    if not sequenced.any():
        reasons.append("no individual specimen is recorded as sequenced (the denominator would be 0)")
    if unresolved.any():
        reasons.append(f"{int(unresolved.sum()):,} sequenced specimen(s) have no final QC outcome (pending or unknown)")
    if pass_without_representative:
        reasons.append(f"{pass_without_representative:,} QC pass(es) name no representative sequence")
    known = int((passed | failed).sum())
    recovery_detail = (f"{int(accepted.sum()):,} / {int(sequenced.sum()):,} sequenced specimens" if not reasons else
                       (f"Known outcomes only: {int(accepted.sum()):,} / {known:,} ({percent_text(int(accepted.sum()), known)}), "
                        f"leaving out {int(unresolved.sum()):,} unresolved" if known and unresolved.any()
                        and not pass_without_representative else ""))
    recovery_card = metric(
        "recovery", "Genome recovery", None, available=not reasons, numerator=int(accepted.sum()),
        denominator=int(sequenced.sum()), rate=True, source=rule_text, scope=scope, detail=recovery_detail,
        reason="Not shown because " + "; ".join(reasons) + "." if reasons else "")
    statuses = {"registered": registered, "received": received, "sequenced": int(sequenced.sum()),
                "not_sequenced": not_sequenced, "sequencing_unknown": sequencing_unknown,
                "qc_pass": int(passed.sum()), "qc_fail": int(failed.sum()), "qc_unresolved": int(unresolved.sum()),
                "pass_without_representative": pass_without_representative, "accepted": int(accepted.sum()),
                "accepted_linked": int(linked.sum()), "qc_rules": rules}
    return [received_card, sequenced_card, usable_card, recovery_card], statuses, accepted


def genotype_summary(rows, accepted):
    """Composition among accepted representative individual genomes, for one typing scheme and version."""

    eligible = rows[accepted]
    total = len(eligible)
    if not total:
        return {"available": False, "reason": "No individual specimen has an accepted representative genome.",
                "denominator": 0, "rows": []}
    assigned = eligible[eligible["Genotype"].ne("")]
    schemes = assigned.groupby(["Typing_Scheme", "Typing_Version"]).size()
    if assigned.empty:
        return {"available": False, "denominator": total, "rows": [],
                "reason": f"None of the {total:,} usable genomes has a genotype in the register (all unassigned)."}
    if len(schemes) > 1:
        listed = "; ".join(f"{scheme or 'no scheme'} {version or 'version not stated'} ({count})"
                           for (scheme, version), count in schemes.items())
        return {"available": False, "denominator": total, "rows": [], "schemes": listed,
                "reason": f"Genotypes come from different typing schemes or versions ({listed}); they are not "
                          "combined. Upload a register that uses one scheme to show composition."}
    (scheme, version), _ = next(iter(schemes.items()))
    other_scheme = eligible["Typing_Scheme"].ne("") & eligible["Typing_Scheme"].ne(scheme)
    if other_scheme.any():
        return {"available": False, "denominator": total, "rows": [],
                "reason": "Some unassigned genomes name a different typing scheme, so one denominator cannot be "
                          "formed; use one scheme in the register."}
    counts = assigned["Genotype"].value_counts()
    ordered = sorted(counts.index, key=lambda name: (-counts[name], name))
    unassigned = total - len(assigned)
    table = [{"genotype": name, "count": int(counts[name]), "percent": percent(int(counts[name]), total)}
             for name in ordered]
    table.append({"genotype": UNASSIGNED, "count": unassigned, "percent": percent(unassigned, total)})
    for index, row in enumerate(table):
        row["color"] = UNASSIGNED_COLOR if row["genotype"] == UNASSIGNED else GENOTYPE_COLORS[index % len(GENOTYPE_COLORS)]
        row["display"] = f"{row['count']:,} / {total:,} ({row['percent']:.1f}%)"
    return {"available": True, "reason": "", "denominator": total, "rows": table, "assigned": len(assigned),
            "unassigned": unassigned, "scheme": scheme, "version": version or "version not stated",
            "coverage": metric("typing", "Typing coverage", None, numerator=len(assigned), denominator=total,
                               rate=True, source=f"Register: {scheme} ({version or 'version not stated'})",
                               scope="Accepted representative individual genomes",
                               detail=f"{len(assigned):,} assigned · {unassigned:,} unassigned")}


def genotype_by_week(rows, accepted, genotype):
    """Genotype counts per collection week among the same eligible genomes (descriptive)."""

    if not genotype["available"]:
        return {"available": False, "reason": genotype["reason"], "weeks": [], "undated": 0}
    eligible = rows[accepted]
    dated = eligible[eligible["Collection_Date_Value"].notna()]
    undated = len(eligible) - len(dated)
    if dated.empty:
        return {"available": False, "reason": "No usable genome has a complete collection date.", "weeks": [],
                "undated": undated}
    names = [row["genotype"] for row in genotype["rows"]]
    weeks = []
    for start, group in dated.groupby(week_start(dated["Collection_Date_Value"]), sort=True):
        labels = group["Genotype"].replace("", UNASSIGNED)
        weeks.append({"week": start.strftime("%Y-%m-%d"), "n": len(group),
                      "counts": {name: int(labels.eq(name).sum()) for name in names}})
    return {"available": True, "reason": "", "weeks": weeks, "undated": undated, "date_field": "collection date",
            "genotypes": names, "colors": {row["genotype"]: row["color"] for row in genotype["rows"]}}


def outcomes_by_week(rows, accepted):
    """Sequencing outcomes per received week (or collection week when no receipt dates): a cohort chart."""

    use_received = rows["Received_Date_Value"].notna().any()
    column = "Received_Date_Value" if use_received else "Collection_Date_Value"
    field = "received" if use_received else "collected"
    dated = rows[rows[column].notna()]
    if dated.empty:
        return {"available": False, "reason": "No specimen has a complete receipt or collection date.", "weeks": [],
                "undated": len(rows), "date_field": field}
    weeks = []
    for start, group in dated.groupby(week_start(dated[column]), sort=True):
        weeks.append({"week": start.strftime("%Y-%m-%d"), "registered": len(group),
                      "sequenced": int(group["Sequenced"].eq("yes").sum()),
                      "usable": int(accepted[group.index].sum()),
                      "unresolved": int((group["Sequenced"].eq("yes")
                                         & group["Genome_QC_Status"].isin({"pending", "unknown"})).sum())})
    return {"available": True, "reason": "", "weeks": weeks, "undated": len(rows) - len(dated), "date_field": field}


def pooled_summary(rows, ids):
    if rows.empty:
        return None
    linked = rows["Specimen_ID"].isin(ids["pooled_specimens"]) if ids["pooled_specimen_column"] else None
    return {"registered": len(rows), "received": int(rows["Received_Date"].ne("").sum()),
            "sequenced": int(rows["Sequenced"].eq("yes").sum()),
            "sequencing_unknown": int(rows["Sequenced"].eq("unknown").sum()),
            "linked": int(linked.sum()) if linked is not None else None,
            "link_note": ("Linked by Specimen_ID in the pooled variant files." if linked is not None else
                          "The pooled variant files give no Specimen_ID, so pooled register rows are not linked "
                          "to the pooled analysis (library IDs are never treated as specimen IDs).")}


# ---------------------------------------------------------------------------
# The overview object
# ---------------------------------------------------------------------------

def build_overview(result, register=None, source_label=UPLOADED, analysis_time=None, ids=None, linked=True):
    """The one surveillance overview object. `register` is genomics.surveillance_register.parse_register output.

    `ids` (optional) gives the analyzed sequence and pooled specimen IDs directly, for a retained study whose
    detailed analysis ran at an earlier revision (studies.state). `linked=False` says no detailed analysis exists
    yet, so no linkage to analyzed sequences is reported (rather than "0 linked").
    """

    ids = ids or analyzed_ids(result)
    synthetic = source_label == SYNTHETIC
    analysis_time = analysis_time or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    overview = {"source_label": source_label, "synthetic": synthetic, "analysis_time": analysis_time,
                "run_counts": run_counts(ids), "register": None, "metrics": [], "genotype": None,
                "genotype_time": None, "outcomes": None, "pooled": None, "gaps": [], "notes": [],
                "nextstrain": nextstrain_link(), "snapshot": None, "linkage": None}
    table = register["table"] if register else None
    if table is None:
        overview["scope"] = "Records analyzed in this run (no surveillance sample register was uploaded)"
        overview["gaps"].append({"missing": "No surveillance sample register",
                                 "unlocks": "specimens received and sequenced, usable genomes, genome recovery, and "
                                            "genotype composition (one row per specimen; download the template)"})
        overview["summary"] = summary_text(overview)
        return overview

    individual = table[table["Sample_Kind"].eq("individual")].copy()
    pooled = table[table["Sample_Kind"].eq("pooled")].copy()
    overview["snapshot"] = register.get("snapshot")
    overview["register"] = {"specimens": len(table), "individual": len(individual), "pooled": len(pooled),
                            "warnings": list(register.get("warnings", [])), "notes": list(register.get("notes", [])),
                            "columns": list(register.get("columns_used", []))}
    overview["scope"] = (f"Uploaded register: {len(table):,} specimen(s)"
                         + (f" ({len(individual):,} individual, {len(pooled):,} pooled)" if len(pooled) and len(individual)
                            else "") + "; detailed sections below use only the files analyzed in this run")
    overview["pooled"] = pooled_summary(pooled, ids)
    if len(individual):
        cards, statuses, accepted = individual_metrics(individual, ids, register)
        overview["metrics"] = cards
        overview["statuses"] = statuses
        genotype = genotype_summary(individual, accepted)
        overview["genotype"] = genotype
        overview["genotype_time"] = genotype_by_week(individual, accepted, genotype)
        overview["outcomes"] = outcomes_by_week(individual, accepted)
        representatives = individual.loc[individual["Representative_Sequence_ID"].ne(""), "Representative_Sequence_ID"]
        unmatched = sorted(set(representatives) - ids["sequences"])
        overview["linkage"] = {
            "with_representative": len(representatives), "linked": len(set(representatives) & ids["sequences"]),
            "unmatched": unmatched, "analyzed_not_registered": len(ids["sequences"] - set(representatives)),
            "analyzed": len(ids["sequences"]), "label": ids.get("label", "this run")}
        if not linked:
            overview["linkage"] = None
            usable = next(card for card in cards if card["key"] == "usable")
            usable["detail"] = "linkage to sequences appears after a detailed analysis"
    else:
        statuses = {}
        overview["genotype"] = {"available": False, "denominator": 0, "rows": [],
                                "reason": "The register has no individual specimens; pooled data never give "
                                          "individual genotypes."}
    overview["gaps"] = data_gaps(overview, individual, statuses)
    overview["summary"] = summary_text(overview)
    return overview


def data_gaps(overview, individual, statuses):
    gaps = []
    if len(individual):
        if statuses["received"] < statuses["registered"]:
            gaps.append({"missing": f"Receipt date for {statuses['registered'] - statuses['received']:,} specimen(s)",
                         "unlocks": "a received count (add Received_Date)"})
        if statuses["sequencing_unknown"]:
            gaps.append({"missing": f"Sequencing status for {statuses['sequencing_unknown']:,} specimen(s)",
                         "unlocks": "a complete sequenced count (Sequenced = yes or no)"})
        if statuses["qc_unresolved"]:
            gaps.append({"missing": f"Final QC outcome for {statuses['qc_unresolved']:,} sequenced specimen(s)",
                         "unlocks": "genome recovery (Genome_QC_Status = pass or fail)"})
        if statuses["pass_without_representative"]:
            gaps.append({"missing": f"Representative sequence for {statuses['pass_without_representative']:,} QC pass(es)",
                         "unlocks": "counting them as usable genomes (Representative_Sequence_ID)"})
        if not statuses["qc_rules"] and (statuses["qc_pass"] or statuses["qc_fail"]):
            gaps.append({"missing": "The laboratory's QC rule", "unlocks": "a stated basis for 'usable' "
                                                                           "(Genome_QC_Rule)"})
        genotype = overview["genotype"]
        if genotype and not genotype["available"] and statuses["accepted"]:
            gaps.append({"missing": "Usable genotype assignments", "unlocks": "genotype composition ("
                         + genotype["reason"].rstrip(".") + ")"})
        timeline = overview.get("genotype_time") or {}
        if timeline.get("undated"):
            gaps.append({"missing": f"Collection date for {timeline['undated']:,} usable genome(s)",
                         "unlocks": "including them in composition over time (they stay in the totals)"})
        linkage = overview.get("linkage") or {}
        if linkage.get("unmatched"):
            gaps.append({"missing": f"{len(linkage['unmatched']):,} representative sequence(s) not in this run's uploads",
                         "unlocks": "detailed sequence analysis of those specimens (their register outcomes are "
                                    "still counted as reported)"})
    pooled = overview.get("pooled")
    if pooled and pooled["linked"] is None:
        gaps.append({"missing": "Specimen_ID in the pooled variant files", "unlocks": "linking pooled register rows to "
                                                                                       "the pooled analysis"})
    return gaps


def summary_text(overview):
    """One short factual paragraph, from the same values as the cards."""

    parts = []
    if overview["synthetic"]:
        parts.append("Synthetic example (simulated data).")
    cards = {card["key"]: card for card in overview["metrics"]}
    if not cards and not overview.get("pooled"):
        counts = overview["run_counts"]
        analyzed = "; ".join(f"{row['value']:,} {row['label'].lower()}" for row in counts) or "no records"
        parts.append(f"This run analyzed {analyzed}. Laboratory totals (specimens received and sequenced, usable "
                     "genomes, genome recovery) and genotype composition need the optional surveillance sample register.")
        return " ".join(parts)
    if cards:
        first = cards.get("received") or cards.get("registered")
        noun = "received" if first["key"] == "received" else "registered"
        snapshot = f" (snapshot {overview['snapshot']})" if overview.get("snapshot") else ""
        text = (f"Of {first['value']:,} individual specimens {noun}{snapshot}, {cards['sequenced']['value']:,} were "
                f"sequenced and {cards['usable']['value']:,} yielded an accepted representative genome")
        recovery = cards["recovery"]
        text += (f" (genome recovery {recovery['numerator']:,}/{recovery['denominator']:,} = {recovery['display']})."
                 if recovery["available"] else f"; genome recovery is not shown ({recovery['reason'][len('Not shown because '):]})")
        parts.append(text)
        genotype = overview["genotype"]
        if genotype and genotype["available"]:
            top = genotype["rows"][0]
            parts.append(f"{top['genotype']}: {top['count']:,} of {genotype['denominator']:,} genomes "
                         f"({top['percent']:.1f}%); {genotype['unassigned']:,} unassigned ({genotype['scheme']}). "
                         + NOT_PREVALENCE)
        linkage = overview.get("linkage") or {}
        if linkage:
            parts.append(f"{linkage['linked']:,} of {linkage['with_representative']:,} representative sequences are "
                         f"among the sequences analyzed in {linkage.get('label', 'this run')}; QC and genotype "
                         "outcomes are as reported by the laboratory.")
    pooled = overview.get("pooled")
    if pooled:
        parts.append(f"Pooled specimens in the register: {pooled['registered']:,} ({pooled['sequenced']:,} sequenced)"
                     + (f", {pooled['linked']:,} linked to the pooled analysis." if pooled["linked"] is not None else "."))
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Exports: one table, one figure, and the JSON section (all from the same object)
# ---------------------------------------------------------------------------

def overview_table(overview):
    """Rows for surveillance_overview.csv and the workbook sheet."""

    common = {"Data_Source": overview["source_label"], "Snapshot_Date": overview.get("snapshot") or "",
              "Analysis_Time": overview["analysis_time"], "Scope": overview["scope"]}
    rows = []

    def add(record, metric_name, value, numerator="", denominator="", percent_value="", detail="", source="",
            sample_kind="individual", period=""):
        rows.append({"Record_Type": record, "Sample_Kind": sample_kind, "Metric": metric_name, "Period_Start": period,
                     "Value": value, "Numerator": numerator, "Denominator": denominator,
                     "Percent": "" if percent_value in ("", None) else round(percent_value, 4),
                     "Detail": detail, "Source": source, **common})

    for card in overview["metrics"]:
        add("summary", card["label"], card["display"] if card["available"] else "Not available",
            "" if card["numerator"] is None else card["numerator"],
            "" if card["denominator"] is None else card["denominator"],
            percent(card["numerator"], card["denominator"]) if card["key"] == "recovery" and card["available"] else "",
            card["detail"] or card["reason"], card["source"])
    statuses = overview.get("statuses") or {}
    for key, label in [("not_sequenced", "Not yet sequenced"), ("sequencing_unknown", "Sequencing status unknown"),
                       ("qc_fail", "Sequenced without a usable genome (QC fail)"),
                       ("qc_unresolved", "Sequenced with QC pending or unknown")]:
        if statuses:
            add("status", label, statuses[key])
    genotype = overview.get("genotype")
    if genotype and genotype["available"]:
        for row in genotype["rows"]:
            add("genotype_composition", row["genotype"], row["count"], row["count"], genotype["denominator"],
                row["percent"], NOT_PREVALENCE, f"{genotype['scheme']} ({genotype['version']})")
        coverage = genotype["coverage"]
        add("genotype_composition", "Typing coverage", coverage["display"], coverage["numerator"],
            coverage["denominator"], percent(coverage["numerator"], coverage["denominator"]), coverage["detail"],
            coverage["source"])
    elif genotype:
        add("genotype_composition", "Genotype composition", "Not available", detail=genotype["reason"])
    timeline = overview.get("genotype_time") or {}
    for week in timeline.get("weeks", []):
        for name, count in week["counts"].items():
            add("genotype_by_collection_week", name, count, count, week["n"], percent(count, week["n"]),
                period=week["week"])
    outcomes = overview.get("outcomes") or {}
    for week in outcomes.get("weeks", []):
        for key in ("registered", "sequenced", "usable", "unresolved"):
            add(f"outcomes_by_{outcomes['date_field']}_week", key, week[key], period=week["week"])
    pooled = overview.get("pooled")
    if pooled:
        add("summary", "Pooled specimens registered", pooled["registered"], sample_kind="pooled")
        add("summary", "Pooled specimens sequenced", pooled["sequenced"], sample_kind="pooled")
        add("summary", "Pooled specimens linked to the pooled analysis",
            "Not available" if pooled["linked"] is None else pooled["linked"], detail=pooled["link_note"],
            sample_kind="pooled")
    for row in overview["run_counts"]:
        add("analyzed_in_this_run", row["label"], row["value"], detail=row["detail"], sample_kind="")
    return pd.DataFrame(rows, columns=["Record_Type", "Sample_Kind", "Metric", "Period_Start", "Value", "Numerator",
                                       "Denominator", "Percent", "Detail", "Source", "Data_Source", "Snapshot_Date",
                                       "Analysis_Time", "Scope"])


def export_summary(overview):
    """The JSON-serializable part kept in analysis_summary.json (the PDF and workbook read it)."""

    keep = ["source_label", "synthetic", "analysis_time", "snapshot", "scope", "summary", "metrics", "gaps",
            "run_counts", "pooled", "linkage", "nextstrain"]
    data = {key: overview.get(key) for key in keep}
    genotype = overview.get("genotype")
    if genotype:
        data["genotype"] = {key: value for key, value in genotype.items() if key != "coverage"}
        if genotype.get("coverage"):
            data["genotype"]["coverage"] = genotype["coverage"]
    return data


def overview_figure(overview):
    """A stakeholder-ready one-page figure: header, cards, summary, composition (PNG bytes)."""

    figure = new_figure(11.0, 6.6)
    figure.set_layout_engine(None)
    synthetic = overview["synthetic"]
    figure.text(0.03, 0.95, "Surveillance overview" + (" — SYNTHETIC EXAMPLE" if synthetic else ""), fontsize=16,
                fontweight="bold", color=TEXT)
    header = [overview["source_label"]]
    if overview.get("snapshot"):
        header.append(f"register snapshot {overview['snapshot']}")
    header.append(f"analysis run {overview['analysis_time']}")
    figure.text(0.03, 0.91, " · ".join(header), fontsize=9, color=MUTED_TEXT)
    figure.text(0.03, 0.88, overview["scope"], fontsize=8.5, color=MUTED_TEXT)
    cards = overview["metrics"] or [{"label": row["label"], "display": f"{row['value']:,}", "detail": row["detail"]}
                                    for row in overview["run_counts"][:4]]
    width = 0.94 / max(len(cards), 1)
    for index, card in enumerate(cards[:4]):
        left = 0.03 + index * width
        figure.patches.append(FancyBboxPatch((left, 0.66), width - 0.015, 0.18, boxstyle="round,pad=0.004",
                                             transform=figure.transFigure, facecolor=SURFACE,
                                             edgecolor="#dfe7ec", linewidth=1, figure=figure))
        figure.text(left + 0.012, 0.81, card["label"], fontsize=9, color=MUTED_TEXT)
        figure.text(left + 0.012, 0.725, card["display"], fontsize=21, fontweight="bold", color=TEXT)
        note = card.get("detail") or card.get("reason") or ""
        figure.text(left + 0.012, 0.675, textwrap.shorten(note, 52, placeholder="…"), fontsize=7.5, color=MUTED_TEXT)
    figure.text(0.03, 0.6, "\n".join(textwrap.wrap(overview["summary"], 150)[:5]), fontsize=9, color=TEXT, va="top")
    genotype = overview.get("genotype")
    axis = figure.add_axes([0.18, 0.15, 0.5, 0.27])
    style_axis(axis)
    if genotype and genotype["available"]:
        rows = genotype["rows"][::-1]
        axis.barh([row["genotype"] for row in rows], [row["percent"] for row in rows],
                  color=[row["color"] for row in rows])
        for position, row in enumerate(rows):
            axis.text(row["percent"] + 1, position, row["display"], va="center", fontsize=8, color=TEXT)
        axis.set_xlim(0, 125)
        axis.set_xticks([0, 25, 50, 75, 100])  # the space past 100% holds the labels only
        axis.set_xlabel("Share of accepted representative genomes (%)")
        axis.set_title(f"Genotype composition ({genotype['scheme']}, n = {genotype['denominator']:,})", fontsize=10)
        figure.text(0.03, 0.02, NOT_PREVALENCE + " Unassigned genomes stay in the denominator.", fontsize=7.5,
                    color=MUTED_TEXT)
    else:
        axis.axis("off")
        reason = genotype["reason"] if genotype else "Genotype composition needs the surveillance sample register."
        axis.text(0, 0.6, "Genotype composition: not available", fontsize=10, fontweight="bold", color=TEXT,
                  transform=axis.transAxes)
        axis.text(0, 0.4, "\n".join(textwrap.wrap(reason, 90)), fontsize=8.5, color=MUTED_TEXT, transform=axis.transAxes,
                  va="top")
    link = overview["nextstrain"]
    figure.text(0.74, 0.3, "\n".join(textwrap.wrap(("Nextstrain: " + link["url"]) if link["configured"] else link["text"],
                                                   40)), fontsize=8, color=MUTED_TEXT, va="top")
    if synthetic:
        figure.text(0.74, 0.12, "Simulated records for demonstration only.", fontsize=8, color="#b3261e")
    return to_png(figure)


def genotype_time_figure(timeline):
    figure = new_figure(5.2, 3.8)
    axis = figure.subplots()
    style_axis(axis)
    weeks = timeline["weeks"]
    x = np.arange(len(weeks))
    bottom = np.zeros(len(weeks))
    for name in timeline["genotypes"]:
        shares = np.array([100 * week["counts"][name] / week["n"] for week in weeks])
        axis.bar(x, shares, bottom=bottom, color=timeline["colors"][name], label=name, width=0.6)
        bottom += shares
    for position, week in enumerate(weeks):
        axis.text(position, 102, f"n={week['n']}", ha="center", fontsize=8, color=TEXT)
    axis.set_xticks(x, [week["week"] for week in weeks], fontsize=8, rotation=30, ha="right")
    axis.set_ylim(0, 112)
    axis.set_ylabel("Share of usable genomes (%)")
    axis.set_xlabel("Week of collection (starting Monday)")
    figure.legend(fontsize=8, frameon=False, loc="outside lower center", ncol=3)
    return to_png(figure)


def outcome_figure(outcomes):
    figure = new_figure(5.2, 3.8)
    axis = figure.subplots()
    style_axis(axis)
    weeks = outcomes["weeks"]
    x = np.arange(len(weeks))
    label = "received" if outcomes["date_field"] == "received" else "registered"
    for offset, key, color, name in [(-0.27, "registered", OTHER_GRAY, f"Specimens {label}"),
                                     (0, "sequenced", CATEGORICAL[0], "Sequenced"),
                                     (0.27, "usable", "#087f8c", "Usable representative genomes")]:
        axis.bar(x + offset, [week[key] for week in weeks], width=0.26, color=color, label=name)
    axis.set_xticks(x, [week["week"] for week in weeks], fontsize=8, rotation=30, ha="right")
    axis.set_ylabel("Specimens")
    axis.set_xlabel(f"Week {outcomes['date_field']} (starting Monday)")
    axis.yaxis.get_major_locator().set_params(integer=True)
    figure.legend(fontsize=8, frameon=False, loc="outside lower center", ncol=2)
    return to_png(figure)


def overview_charts(overview):
    """[(name, title, caption, draw)] for the overview's small charts (one definition for every page)."""

    charts = []
    timeline = overview.get("genotype_time") or {}
    if timeline.get("available"):
        charts.append(("overview_genotype_time", "Genotype composition by week of collection",
                       f"Shares among accepted representative genomes per collection week; n above each bar. "
                       f"{timeline['undated']} undated genome(s) are in the totals but not in this chart. {NOT_PREVALENCE}",
                       lambda: genotype_time_figure(timeline)))
    outcomes = overview.get("outcomes") or {}
    if outcomes.get("available"):
        charts.append(("overview_outcomes", f"Sequencing outcomes by week {outcomes['date_field']}",
                       f"Outcomes of the specimens {outcomes['date_field']} each week (a cohort view, not the week "
                       f"sequencing happened). {outcomes['undated']} specimen(s) without that date are in the totals only.",
                       lambda: outcome_figure(outcomes)))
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
