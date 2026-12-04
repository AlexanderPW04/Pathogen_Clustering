# Unified pipeline architecture

**One upload goes to one results page.** There is no separate page per project sprint. Internal module names, routes, and output file names keep their historical identifiers for compatibility (for example `sprint5_vaf_observations.csv`). The website shows capability names instead: download links show a readable label, and the file name appears on hover. (Note added 2026-12-03: a run of simulated records, that is a bundled synthetic example or a saved study labeled as simulated, saves each result file as `SIMULATED_<name>`; the stored names and contents are unchanged. Details: `docs/SURVEILLANCE_CAPABILITIES.md`.)

## Execution path (verified in the code on 2026-11-26)

| Step | What happens | Code |
|---|---|---|
| 1. Receive uploaded data | `POST /review` stages files in temporary storage (no database, no permanent storage). Note added 2026-12-03: this is the one-off route; saved studies (added later) import batches through `studies/ingest.py` into a database and file folder (`docs/PERSISTENT_STUDIES.md`). | `app.py` (`review_upload`), `genomics/input_inspection.py` |
| 2. Detect file types and structure | FASTA, SNV tables, base counts, metadata, annotation; table layouts and column roles | `genomics/file_formats.py`, `column_detection.py`, `table_layouts.py`, `import_options.py` |
| 3. Validate and normalize | the individual-sequence validation; pooled SNV normalization into the shared variant schema | `validate_inputs.py`, `genomics/pooled_observations.py`, `genomics/unified_schema.py` |
| 4. Match samples and metadata | metadata-to-sample matching, with conflicts reported | `genomics/metadata_matching.py` |
| 5. Verify reference compatibility | reference identity, length, and checksum; annotation matched to the reference | `genomics/references.py`, `genomics/genome_annotation.py` |
| 6. Optional publication review | NCBI/PubTator discovery (free), verification, human approval; optional Claude review only if configured | `literature/` (`preanalysis.py`, `verification.py`, `apply.py`), `literature_view.py` |
| 7. Analysis eligibility | the pre-run readiness assessment from the validated data | `genomics/analysis_readiness.py`, `genomics/metadata_readiness.py` |
| 8. Run applicable modules | `POST /run` → `run_integrated_analysis()` | `genomics/integrated_analysis.py` |
| 9. Connect compatible observations | cross-source comparison on one verified reference | `genomics/variant_matching.py` |
| 10. Longitudinal analysis | growth-curve models where the data support them | `genomics/longitudinal_analysis.py`, `genomics/longitudinal.py` |
| 11. Unified findings | deterministic statements, the mutation evidence table, and the analysis plan | `genomics/surveillance_findings.py`, `genomics/analysis_plan.py` |
| 12. Display and export | availability record → categories → page; the same record goes to the workbook and PDF | `genomics/result_availability.py`, `results_layout.py`, `integrated_view.py`, `genomics/report_exports.py`, `templates/` |

**Individual-sequence relationships.** The MAFFT alignment, genetic distances, temporal and geographic screening, and clusters run through `run_pipeline.py` before step 8. Their results are passed in as `relationship`, so they are drawn on the same page without being recalculated.

## Order inside `run_integrated_analysis()`

1. **Reference** FASTA and (optional) annotation.
2. **Individual sequences** → reference-coordinate profiles (MAFFT against the reference).
3. **Pooled SNV table** → QC (Fontenele et al. 2021 criteria), depth regression, the observation matrix with coverage states, descriptive trends, PCoA (Yue–Clayton), and depth-aware VAF with Wilson and beta-binomial uncertainty, plus the overdispersion calibration from technical replicates. Experimental mutation-frequency grouping runs only when it is explicitly switched on.
4. **Cross-source comparison** (both sources on one verified reference).
5. **Mutation and protein annotation.**
6. **Genome, callable-position, quality, geography, and completeness figures.**
7. **Relationship figures** (from the results passed in).
8. **Longitudinal Monitoring**, new. It only reads the outputs of steps 3–5 (observation matrix, VAF evidence table, annotation, individual calls) and changes none of them.
9. **Canonical tables**, analysis status, and provenance.
10. **Unified findings and the analysis plan**, new. They read the finished outputs only.

**Recalculation.** Each value is calculated once; later steps read the stored tables. For example, the longitudinal step reuses `pooled_observation_matrix.csv`, `sprint5_vaf_observations.csv`, and `sprint5_annotated_mutations.csv`.

## The analysis plan (`analysis_plan.csv`)

**Sources.** `genomics/analysis_plan.py` lists 18 stages. Each stage has a module identifier, capability name, required and optional inputs, dependency, an experimental flag, status, detail, and outputs.

**Status.** The status is read from the finished result (what the validated data allowed), not from the homepage choice:
- **Ran**
- **Limited**
- **Not available**, with the reason
- **Not applicable**, for example cross-source comparison without both sources
- **Optional, not used**
- **Experimental (off by default)**

**Where it appears.** On the page under "Files, connection details, and analyses that ran", and in the PDF under "Analysis plan and provenance".

## Standard module output

Each module's results reach the page through the same structure:

| Element | Where |
|---|---|
| Analysis identifier and status | `analysis_status.csv`, `analysis_plan.csv`, `result["analyses"]` |
| Input requirements | `analysis_readiness.csv` (before the run), `analysis_plan.csv` |
| Scientific results and summary statistics | `result["tables"]` (CSV), module summaries (`result["depth_aware"]`, `result["longitudinal"]`, ...) |
| Figures | `result["figures"]` (PNG); placement from `result_availability.figure_roles` |
| Concise findings | `major_findings()`, `integrated_surveillance_findings.csv` |
| Limitations | `result["notes"]` per section, plus each panel's limitation list |
| Provenance | `provenance.csv`, `import_provenance.csv`, `Metadata_Source` in `longitudinal_observations.csv` |
| Downloads | grouped by capability (`results_layout.download_groups`) |

**Interpretation layer.** `result_availability.py` and `results_layout.py` group results by scientific meaning, not by sprint:
- Overview
- Cross-Source Evidence
- Sample Relationships
- Genetic Variation
- Changes Over Time
- Sequencing Evidence
- Advanced Analysis
- Supporting evidence (when publication evidence was used)
- Downloads

An empty category is never rendered.

## Configurations

| Data supplied | What runs | What is not shown |
|---|---|---|
| Individual sequences only | relationships; reference-based variation if a reference is given; individual carrier-proportion models if dates allow | pooled panels |
| Pooled only | QC, VAF and uncertainty, population structure, longitudinal VAF models | individual panels and cross-source comparison |
| Both, one verified reference | everything above, plus the cross-source comparison and the mutation evidence table | — |
| Both, references not verified as the same | each source on its own; the plan says why the evidence is kept apart | cross-source comparison |
| Missing reference | descriptive pooled analyses; no reference-based integration claimed | reference-based steps (plan: "Not available") |
| Missing dates or sites | genomic calculations continue; observations are kept but not modeled, with reasons | time charts |
| Missing coverage | detections only; unknown values are never 0; categories read "among known values" | — |

## New files in Sprint 6

**Code and figures:**
- `genomics/longitudinal.py`: the models.
- `genomics/longitudinal_analysis.py`: observations and outputs.
- `genomics/longitudinal_figures.py`: figures.
- `genomics/surveillance_findings.py`: connected findings and the mutation evidence table.
- `genomics/analysis_plan.py`: the plan.

**Validation and tests:**
- `validation/longitudinal_simulation.py`
- `validation/check_longitudinal_against_r.R`
- `tests/test_longitudinal.py`
- `tests/fixtures/longitudinal_six_sites.csv`

**Example:** `examples/longitudinal/` (SYNTHETIC).
