"""The analysis plan: one record of every pipeline stage, its inputs, dependencies, status, and outputs.

The plan is read from what the validated data allowed the run to produce
(the tables, figures, and status record of one finished analysis), not from
the option chosen on the homepage. Stable internal identifiers (`Module`)
stay as they are; `Capability` is the name shown to users.
"""

import pandas as pd

# (order, module id, capability, required inputs, optional inputs, depends on, experimental)
STAGES = [
    (1, "upload", "Data import", "At least one data file", "", "", False),
    (2, "detection", "File type and structure detection", "Uploaded files", "", "upload", False),
    (3, "validation", "Validation and normalization", "Recognized table or FASTA", "", "detection", False),
    (4, "matching", "Sample and metadata matching", "Sample identifiers", "Separate metadata table",
     "validation", False),
    (5, "reference", "Reference verification", "Reference FASTA", "GenBank or GFF3 annotation", "validation", False),
    (6, "publications", "Publication-Based Metadata Review", "NCBI accessions in the metadata",
     "Person-approved evidence; optional Claude review (off unless configured)", "matching", False),
    (7, "eligibility", "Analysis eligibility", "Validated inputs", "", "matching", False),
    (8, "relationships", "Sequence Relationships", "Two or more individual sequences", "Dates, locations",
     "eligibility", False),
    (9, "variation", "Genetic Variation", "Pooled SNV table or individual sequences with a reference", "",
     "eligibility", False),
    (10, "quality", "Sequencing Evidence", "Pooled SNV table", "Per-position depth or base counts", "variation",
     False),
    (11, "uncertainty", "Allele Frequency and Uncertainty", "Pooled read depth", "Technical replicates",
     "quality", False),
    (12, "annotation", "Mutation and Protein Annotation", "Reference annotation (GenBank or GFF3)", "",
     "variation", False),
    (13, "population", "Population Structure", "Pooled frequencies at shared positions", "", "variation", False),
    (14, "grouping", "Mutation-frequency grouping (experimental)", "Pooled VAF series", "", "uncertainty", True),
    (15, "cross_source", "Cross-Source Evidence", "Both sources on one verified reference", "", "variation", False),
    (16, "longitudinal", "Longitudinal Monitoring", "Repeated dated observations with read counts",
     "Documented sampling sites", "uncertainty", False),
    (17, "findings", "Unified findings", "Completed analyses", "", "longitudinal", False),
    (18, "reports", "Reports and downloads", "Completed analyses", "", "findings", False),
]


def _status(module, result):
    tables, figures = result["tables"], result["figures"]
    pooled, individual = result.get("pooled"), result.get("individual")
    longitudinal = result.get("longitudinal") or {}
    if module in {"upload", "detection", "validation", "eligibility", "reports"}:
        return "Ran", ""
    if module == "matching":
        # A run whose inputs had no sequences, sample metadata or variant table (a register alone, rule V-A1, or a
        # reference alone) matched nothing: it does not claim that metadata were in a main table.
        supplied = (result.get("input_labels") or {}).keys() & {"fasta", "metadata", "snv", "pooled_metadata"}
        if individual is None and pooled is None and not supplied:
            return "Not applicable", "No sample metadata or variant table was supplied."
        return ("Ran", "") if "metadata_matching.csv" in tables else ("Ran", "Metadata were in the main table")
    if module == "reference":
        if result.get("reference") is None:
            return "Not available", "No reference FASTA was supplied; reference-based integration is not claimed."
        return "Ran", ""
    if module == "publications":
        if result.get("metadata_overrides"):
            return "Ran", f"{len(result['metadata_overrides'])} sample(s) use person-approved publication evidence"
        return "Optional, not used", "No approved publication evidence was applied to this run."
    if module == "relationships":
        return (("Ran", "") if "pairwise_distances.csv" in tables
                else ("Not applicable", "Needs two or more individual sequences."))
    if module == "variation":
        return ("Ran", "") if "variant_positions.csv" in tables or pooled is not None else (
            "Not available", "Needs a pooled SNV table or individual sequences with a reference FASTA.")
    if module in {"quality", "uncertainty"}:
        if pooled is None:
            return "Not applicable", "Needs a pooled SNV table."
        return "Ran", ""
    if module == "annotation":
        annotation = result.get("annotation") or {}
        return ("Ran", "") if annotation.get("available") else ("Not available", annotation.get(
            "message", "No reference annotation was supplied."))
    if module == "population":
        population = result.get("population") or {}
        if pooled is None:
            return "Not applicable", "Needs pooled samples."
        return (("Ran", population.get("method", "")) if population.get("available")
                else ("Not available", population.get("message", "")))
    if module == "grouping":
        grouping = (result.get("depth_aware") or {}).get("grouping") or {}
        return (("Experimental (on)", "Did not pass its validation criteria; not used by any finding")
                if grouping.get("experimental") else ("Experimental (off by default)", "Not run."))
    if module == "cross_source":
        if result.get("comparison") is not None:
            return "Ran", ""
        if pooled is not None and individual is not None:
            return "Not available", "The two sources are not on one verified reference; evidence is kept separate."
        return "Not applicable", "Needs both individual sequences and pooled samples."
    if module == "longitudinal":
        parts = [summary for summary in (longitudinal.get("pooled"), longitudinal.get("individual")) if summary]
        fitted = sum(summary["fitted"] for summary in parts)
        if not parts:
            return "Not available", "; ".join(longitudinal.get("messages", [])) or "No repeated dated observations."
        if fitted:
            return "Ran", f"{fitted} mutation model(s) fitted"
        reasons = {}
        for summary in parts:
            for reason, count in (summary.get("reasons") or {}).items():
                reasons[reason] = reasons.get(reason, 0) + count
        main = max(reasons, key=reasons.get) if reasons else "no mutation met the model eligibility rules"
        return "Limited", f"Descriptive only; no model fitted (most common reason: {main})"
    if module == "findings":
        return "Ran", f"{len(result.get('surveillance_findings') or [])} finding(s)"
    return "Ran", ""


OUTPUTS = {
    "relationships": ["pairwise_distances.csv"], "variation": ["variant_positions.csv"],
    "quality": ["pooled_variants_with_qc.csv"], "uncertainty": ["sprint5_vaf_observations.csv"],
    "annotation": ["sprint5_annotated_mutations.csv"], "population": ["pcoa_coordinates.csv"],
    "cross_source": ["cross_source_comparison.csv", "mutation_evidence_summary.csv"],
    "longitudinal": ["longitudinal_observations.csv", "longitudinal_model_results.csv",
                     "longitudinal_model_diagnostics.csv", "longitudinal_trajectories.csv"],
    "findings": ["integrated_surveillance_findings.csv"], "matching": ["metadata_matching.csv"],
    "reference": ["reference_verification.csv"], "reports": ["analysis_status.csv", "provenance.csv"],
}


def build_analysis_plan(result):
    rows = []
    for order, module, capability, required, optional, depends, experimental in STAGES:
        status, detail = _status(module, result)
        outputs = [name for name in OUTPUTS.get(module, []) if name in result["tables"]]
        rows.append({"Order": order, "Module": module, "Capability": capability, "Required_Inputs": required,
                     "Optional_Inputs": optional, "Depends_On": depends, "Experimental": experimental,
                     "Status": status, "Detail": detail, "Outputs": "; ".join(outputs)})
    return pd.DataFrame(rows)
