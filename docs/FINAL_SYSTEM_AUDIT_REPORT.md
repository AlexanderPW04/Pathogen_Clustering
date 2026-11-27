# Final comprehensive system audit report

**Date:** 2026-11-27.
**Audited commit:** `d8a619a` (Sprint 6, plus the recorded `.venv` install).
**Repairs:** on branch `audit/final-system-validation`. Nothing was pushed, merged, or deployed, and no paid API request was made.

## 1. Executive summary

**Scope.** The whole application was audited independently. Earlier reports were treated as claims.

**Method.**
- **The audit runner** (`validation/final_system_audit.py`) combines:
  - the existing tests;
  - independent reference calculations;
  - a traced SYNTHETIC dataset with known answers;
  - 18 website scenarios through the real routes;
  - security and resource checks;
  - the published Fontenele et al. (2021) workbook.
- **Five independent read-only audit slices** examined pooled science, annotation and population structure, publication enrichment, security, and data integrity with individual sequences.

**Findings.** 39 findings in total: 1 P0, 10 P1, 12 P2, 16 P3.
- Every P0 and P1 finding was reproduced, repaired, and covered by a regression test.
- 20 findings remain open: 8 P2, 12 P3. None affects required functionality; several need a method decision (§27).

**Final run after all repairs:**
- **Checks:** 144 of 144 passed (0 failed, 0 unavailable).
- **Tests:** 812 run, 811 passed, 1 skipped (the optional root-folder NCBI test; the same H5N1 data were checked another way).
- **Comparison with the pre-audit code:** on five datasets, every changed output is explained by a documented repair, and no numeric result changed (§24).

**Not verified:**
- the Docker image build (the Docker engine would not start on this computer);
- hosted memory on Render;
- human usability testing;
- any real Claude request.

**Verdict: CONDITIONAL PASS — CORE FUNCTIONALITY VALIDATED, REMAINING LIMITATIONS DOCUMENTED.**

This is not a full pass: Docker/Linux deployment compatibility remains unverified. It is not a fail: every mandatory scientific and integration requirement passed after repair (§30).

## 2. Audited repository commit

**Branches:**
- **Start:** `feature/unified-longitudinal-surveillance` at `ac029ff`, with two uncommitted doc edits. They were reviewed and committed as `d8a619a`.
- **Audit work:** `audit/final-system-validation`, created from `d8a619a`.

**Environment:**
- Windows 11 Pro 10.0.26200; Python 3.11.9 (`.venv`).
- Flask 3.1.3, pandas 2.3.3, numpy 2.4.6, scipy 1.17.1, statsmodels 0.14.6, openpyxl 3.1.5, biopython 1.88, matplotlib 3.11.2, gunicorn 23.0.0, anthropic 2.3.0.
- MAFFT v7.526; R 4.5.1 (nlme).

**Real datasets (local, outside Git):**
- Fontenele `mmc2.xlsx` with `NC_045512.2` FASTA, GenBank and GFF3;
- Crits-Christoph 2021; Schumann 2022;
- the mpox and influenza PR8 GenBank files;
- the H5N1 NCBI Virus FASTA and CSV.

## 3. Recovery checkpoint

**The checkpoint:**
- `backup/pre-final-comprehensive-audit` points to `d8a619a`.
- Restore with `git switch backup/pre-final-comprehensive-audit`.

**Branches left untouched:** `main`, `render-staging`, and all earlier `backup/*` branches.

**Baseline worktree:** a detached worktree of `d8a619a` was used for the comparison in §24 and removed afterwards.

## 4. Actual current architecture (traced from code)

| Stage | Module and function |
|---|---|
| Upload | `app.py` `review_upload` → `uploads_from_form` → `stage_uploads` (60 MB decompression budget per request, 20 files at most) |
| File recognition | `genomics/input_inspection.py` `inspect_file` (FASTA, GenBank, GFF3, VCF, CSV/TSV/XLSX; FASTQ refused) |
| Column mapping | `genomics/column_detection.py`, `import_options.py`, `mapping_profiles.py`, `table_layouts.py` (long/wide, base counts) |
| Sample matching | `genomics/metadata_matching.py`; `validate_inputs.py` (individual) |
| Validation | `genomics/metadata_readiness.py` `review_dataset`; `validate_inputs.load_and_validate_inputs` at run time |
| Reference verification | `genomics/references.py` (SHA-256 identity; label never assumed) |
| Optional enrichment | `literature/` (discovery → passages → optional Claude → verification → human approval → `preanalysis.write_individual_metadata` / `pooled_overrides`) |
| Analysis eligibility | `genomics/analysis_readiness.py`; `genomics/result_availability.py` |
| Individual sequences | `run_pipeline.py`: `align_sequences` (MAFFT), `compare_genetic_distances`, `add_temporal_geographic`, `detect_potential_clusters`; then `genomics/sequence_variants.py` |
| Pooled sequencing | `genomics/integrated_analysis.run_integrated_analysis` → `pooled_observations`, `quality_control`, observation matrix |
| Uncertainty | `genomics/depth_aware_analysis.run_depth_aware_analysis` → `variant_evidence`, `frequency_uncertainty` (Wilson), `overdispersion*` (beta-binomial calibration) |
| Annotation | `genomics/mutation_annotation.run_mutation_annotation` → `genome_annotation`, `snv_consequences` |
| Population structure | `genomics/diversity_analysis.population_structure` (Yue–Clayton PCoA, or exploratory Jaccard) |
| Cross-source | `genomics/variant_matching.compare_evidence` |
| Longitudinal | `genomics/longitudinal_analysis.run_longitudinal_analysis` → `genomics/longitudinal.py` |
| Unified findings | `genomics/surveillance_findings.add_surveillance_findings`; `genomics/analysis_plan.build_analysis_plan` |
| Dashboard | `integrated_view.py`, `results_layout.py`, `templates/index.html` |
| Downloads | `app.store_result_files` (in memory, 10 minutes, `token_urlsafe(16)`); `genomics/report_exports.py` (XLSX and PDF on demand); `genomics/spreadsheet_safety.py` |

**Data flow:**

```
uploads -> inspection -> review (roles, mapping, readiness) -> [enrichment: approved values only]
  -> run_pipeline (individual) ----------------------------+
  -> run_integrated_analysis: reference -> pooled QC ->     |
     depth-aware VAF/uncertainty -> population structure -> |
     cross-source (individual calls + pooled evidence) <----+
     -> annotation -> geography -> longitudinal (reads the tables above)
     -> canonical tables -> status/provenance -> findings -> analysis plan
  -> view (only supported sections) -> downloads (CSV, PNG, XLSX, PDF)
```

**What the trace showed** (§15):
- Each value is calculated once and read by the later steps.
- The same `Reference_ID:Position:Ref>Alt` key follows a mutation from upload to download.
- Optional steps now run through `run_optional_step`, so a failure keeps every other result (F-02).

## 5. Research article integration

- **Stegmann et al. (2020):** the longitudinal method. §7–8 record what was actually implemented and checked.
- **Fontenele et al. (2021):**
  - QC thresholds;
  - the Yue–Clayton PCoA when A/C/G/T counts exist;
  - the exploratory Jaccard fallback, labelled as such (runner R3);
  - the published counts are reproduced (§23).
- **Crits-Christoph et al. (2021) and Schumann et al. (2022):** read by the existing optional published-data tests, which ran and passed with the datasets supplied.

## 6. Existing functionality verified

The individual pipeline, pooled analyses, annotation, population structure, cross-source comparison, publication enrichment and exports all work. The scientific checks (55), trace checks (38), web scenarios (18) and the full suite (812 tests) pass.

## 7. Longitudinal implementation verified

**Count model** (`fit_count_trend`):
- **Model:** binomial GLM with a logit link.
- **Response:** alternative reads out of usable depth per biological observation; technical replicates sharing a `Specimen_ID` are summed.
- **Fixed effects:** a baseline per site and one common slope in time (t = days / 30).
- **Overdispersion:** Williams' method. The variance weight is 1 / (1 + (n − 1)ρ), with ρ solved so that the Pearson χ² equals the residual degrees of freedom.
- **Intervals:** t-based (residual df − 1).
- **Change in percentage points:** delta method.
- **Library:** statsmodels GLM (IRLS).

**Site-slope F test** (`slope_heterogeneity`): adds site × time terms to the model above.

**Mixed-effects model** (`fit_growth_curve`): a real mixed model, checked to have random effects (runner S9: site random-intercept SD > 0).
- **Library:** statsmodels MixedLM, REML.
- **Response:** empirical logit of VAF.
- **Random effects:** site intercepts and slopes; falls back to intercept-only when the fit is singular or on a boundary.
- **Optimizers:** lbfgs, then bfgs, then powell.
- **Eligibility:** at least 5 sites with at least 3 dates each.

**Bootstrap band:** resamples whole sites, 200 rounds, seed 461; withheld when more than 10% of rounds fail.

**Multiple testing:** Benjamini–Hochberg within each source family (pooled; individual).

**Eligibility and limits:**
- at least 4 distinct dates with read counts, among sites sampled at least twice;
- at least 2 residual df;
- no separation and no constant profile;
- at most 2,000 models per run.

**Fallbacks:** descriptive first and last values; every model that is not fitted carries its reason. After this audit, an unexpected error becomes "Model estimation failed: …" for that mutation only (F-02).

**Uncertainty types, kept distinct:**
- the per-observation read-sampling interval (Wilson, or beta-binomial when calibrated);
- the mean-trajectory interval;
- between-site variability (mixed-model SDs);
- the bootstrap band.

## 8. Model equations and assumptions

**Count model:**

logit(p_ij) = a_i + b·t_ij, with Var(Y_ij) = n p (1 − p) [1 + (n − 1)ρ]

**Mixed model** (Stegmann-type):

y_ij = β0 + β1·t_ij + b0i + b1i·t_ij + ε_ij, where y is the empirical logit

**Assumptions:**
- linear change on the log-odds scale over the observed dates;
- sites independent;
- for the count model, a common slope.

**Known limitation:** when site slopes genuinely differ, the common-slope interval is too narrow (simulation S4: coverage 0.58). The site-slope test flags these mutations and the page points to the mixed model.

## 9. Data integrity findings

**Confirmed correct:**
- Joins never multiplied rows: 75 source records in, 75 out in QC, the canonical model and VAF (runner I13); the integrity slice found the same.
- There is one longitudinal observation per library and mutation (I3).
- Unknown coverage is never 0, and every 0% is a supported non-detection backed by depth (I3). The Fontenele detection-only data keep 51,679 observations unknown (R5).
- Unrelated reference labels never match (I5, W4).
- Order invariance: shuffled rows and reversed columns give identical results (I15).

**Repaired:**
- invented day for month/year dates (F-04);
- silent day/month guesses (F-05; now disclosed);
- region-level names passing screening (F-06);
- reconstructed counts labelled as measured (F-03).

**Open:** F-16, F-18 to F-22 (§27).

## 10. Individual-sequence validation

**Real MAFFT, compared with independent recalculations:**
- full-length, partial, deletion, N-run and IUPAC cases;
- an all-N pair gives no distance;
- invalid FASTA, missing MAFFT and MAFFT failure are each refused clearly;
- segments are never mixed.

**Distances, time and place:**
- p-distance and comparable positions are correct (runner S3; 5,006 cases in the slice);
- haversine is within 2 ppm of an independent formula (S4);
- threshold boundaries are inclusive;
- connected components match an independent union-find, never across segments (S5).

**H5N1 real data:**
- 10 records in 8 segment groups;
- identical same-segment pairs (p = 0);
- state-level places, so no strict cluster.

**Wording:** "potential cluster" everywhere on the website.

## 11. Pooled-sequencing validation

- **VAF:** alternative reads / usable depth, matching the closed form to 1e-9 for every trace observation (I2).
- **Invalid counts:** refused or given no interval.
- **Reconstruction:**
  - unique cases are reconstructed;
  - ambiguous ones stay "frequency only";
  - nothing is reconstructed if any record cannot be reproduced;
  - the fixed-decimal edge case remains open (F-16).
- **QC rules:** match their documented definitions. QC-excluded records stay out of the matrix, annotation summaries, cross-source matching, calibration and the longitudinal models (0 of 3,282 "Included" rows were excluded records).

## 12. Statistical uncertainty validation

- **Wilson intervals:** equal statsmodels for 0/20, 4/20, 20/100, 40/200, 10/12 and 100/100 to 1e-9 (S1). Invalid inputs give NaN.
- **Beta-binomial probabilities:** match `scipy.stats.betabinom` to 1e-10 (S2). Mean and variance are exact, and ρ → 0 approaches the binomial.
- **Score interval:** at ρ = 0 it equals Wilson.
- **Calibration estimator:**
  - **Bias:** unbiased in exact enumeration; simulated ρ recovered (true 0.02 → 0.0199 with 50 sites).
  - **Refusals:** every invalid replicate design is refused.
  - **Labels:** hypothetical ρ values are labelled sensitivity scenarios.
  - **Without technical replicates:** no calibrated ρ is claimed (W12).

## 13. Annotation validation

**Exhaustive check against independent Biopython translation:**
- every SNV in NC_045512.2 (89,709);
- every SNV in influenza PR8 (40,764);
- every fifth position in mpox (118,326);
- **result: 0 mismatches.**

**Structures covered:** ORF1ab slippage, joined M2/NEP, PA-X, − strand, overlaps.

**Published SARS-CoV-2 values:** reproduced (S D614G, nsp12 P323L, N R203K/G204R, S K417T/N501Y/P681H, C241T noncoding, and others). Genetic-code tables 1, 4 and 11 are handled; unsupported tables produce no prediction.

**Repaired:** a CDS without `protein_id` lost its gene and amino-acid change in the summaries (F-12).

**Open:** alternative start codons are always "Start lost" (F-17, documented).

**Wording:** no text claims a change in virulence, transmission, severity, host range, escape or resistance.

## 14. Longitudinal simulation results

**Sprint 6 benchmark (criteria fixed beforehand; seed 20261126; 300 replicates):**

| Measure | Result |
|---|---|
| False-positive rate | 3.7–7% |
| Interval coverage | 0.93–0.97 |
| Bias | ≤ 0.003 |
| Power | 100% |
| False discovery rate | 0.045 |
| Mixed-model coverage | 0.88 |
| S4 (sites with differing slopes) common-slope coverage | 0.58 (reported limitation) |

All criteria passed twice. These are recorded in `docs/longitudinal_validation/`.

**Checks in this audit:**
- the trace dataset's planted +0.6 slope is recovered as +0.598 and equals an independent statsmodels GLM on the exported observations (I9);
- the stable profiles give "No supported change";
- with only two dates, or a constant profile, no model is fitted (S8, W6);
- an injected failure is reported explicitly (W10).

These are simulations. Real-world early-warning performance is not claimed.

## 15. Cross-source integration results

**Trace dataset** (individual sequences + pooled samples + annotation on AUDITREF.1):

| Mutation | Category | Individual carriers | Pooled trend | Annotation |
|---|---|---|---|---|
| 128 C>A | Shared | 3/6 | Increasing, +0.598 log-odds per 30 days, q = 1.5e-11 | P10T missense |
| 250 A>G | Shared | 1/5 (one partial sequence not callable) | No supported change | R50R synonymous |
| 330 T>A | Individual only | 1/6 | — (supported non-detection in all 25 libraries) | V77D missense |
| 480 A>C | Pooled only | 0/6 | No supported change | Noncoding |
| OTHERREF.1:128 | Incomparable | — | — | Not annotated |

**Configurations:**
- Individual-only and pooled-only runs give the same values as the combined run: VAF, QC, uncertainty, temporal summary, longitudinal estimates, annotation, individual variants (I14).
- Single-source runs produce no cross-source rows.

**Website, exports and command line:**
- the page states exactly the CSV's shared count, its increasing/decreasing counts and its modeled count (W3);
- every advertised download parses (CSV, PNG, XLSX with valid sheet names, a 12-page PDF);
- the command line gives the same tables as the website (W17).

## 16. Publication and Claude workflow results

**Free path** (mocked; plus 4 live public requests):
- the free path (NCBI, PubTator, screening) never needs Claude;
- versioned, missing and invalid accessions, 429 and Retry-After, timeouts, partial failures and unavailable text are all handled;
- **live check:** MN908947.3 → PMID 32015508, full text from PubTator.

**Evidence rules:** a fabricated quote, an unnamed sample, a laboratory or hospital location, or a contradiction can never be approved. A forged approval writes nothing.

**Paid-API safeguards** (all mocked):
- configuration problems: missing key, missing SDK, disabled feature, invalid limits;
- provider errors: malformed output, 401, 429, 529, timeout;
- the cost limit;
- **request count:** none on page views, uploads, the free search, refreshes, scores, or the audit itself (runner X-paid: 0 clients constructed).

**Repaired:**
- coordinate loss on approval (F-01);
- model-level bypass (F-07);
- unauthorized token counting (F-08);
- unavailable text reported as reviewed (F-09);
- `.env` test isolation (F-15);
- unescaped literature CSVs (F-13).

**Unverified:** real Claude inference, its cost, and Render's proxy address handling.

## 17. Evidence-support score assessment

- **Bounds and reproducibility:** the 0–100 score is reproducible and bounded.
- **Contradictions:** it is never High or Moderate when anything contradicts.
- **Missing vs contradicting evidence:** they are kept apart.
- **Labelling:** it is labelled "not a probability".
- **Approval:** it never changes "Can be approved".

The page shows the score, approvability, the person's decision, the applied value, and whether Claude ran, as separate items. The score is not calibrated against outcomes and is not presented as calibrated.

## 18. UI/UX inspection

**Layout:** headless Chrome rendered 10 page states at 1920, 1280, 1024 and 375 px, through iframes of exact width:
- homepage;
- combined review;
- combined, individual, pooled and longitudinal results;
- longitudinal review;
- invalid file;
- expired token;
- publication review.

All 40 renders had no horizontal overflow and no broken images. Screenshots are in `docs/final_audit_screenshots/` (12 page shots, 3 PDF pages).

**Professor's requests:**
- **Data-first:** results come after review.
- **No sprint terms:** none in visible text; only stable file names such as `sprint5_*.csv`.
- **Context-aware sections:**
  - Individual-only runs show no pooled sections (W1).
  - Pooled-only runs show no individual or cross-source sections (W2).
  - An incompatible-reference run keeps a short explanatory Cross-Source section instead of a blank panel (W4).

**Not done:**
- **Browser pane:** the in-app browser pane could not be used (hidden, and the first port was one Chrome blocks), so the interactive selector and back-navigation were checked through the Flask client and the saved states, not by clicking.
- **Usability:** no human usability test.

## 19. Export validation

- **CSV and XLSX:** every CSV parses; XLSX sheet names are valid. 63 downloads were checked for formula injection with hostile values; none contained a live formula (X4).
- **PDF:** the trace report has 12 pages, no blank pages, no sprint text, and the Connected findings, Longitudinal findings and Analysis plan sections. Its values match the page.
- **Large tables:** the Fontenele observation tables over the 8 MB hosted limit are disclosed on the page and written by the command line. No unbounded allocation was added.

## 20. Security findings

**No defect found:**
- no credentials in tracked files or history (only a 27-character test placeholder);
- `.env` is ignored and never served or copied into Docker;
- debug mode is off;
- errors return generic pages with no tracebacks;
- upload limits work (413);
- path traversal is refused (18 probes in the runner, 24 in the slice);
- HTML is escaped, and the templates have no `|safe`;
- each analysis gets its own 128-bit result identifier, with no cross-access;
- TLS verification and timeouts are used for external calls;
- the container runs as a non-root user.

**Repaired:** two P1 denial-of-service workbooks (F-10, F-11), formula escaping of the literature CSVs (F-13), and `$` breaking figures (F-14).

**Open hardening items:** F-33.

**Deployment:** appropriate for public research data only. No HIPAA or clinical suitability is claimed.

## 21. Performance measurements

Measured locally on Windows. Peak memory is the operating system's peak working set of a separate process for each workload; it is not a hosted measurement.

| Workload | Total time | Longitudinal step | Peak memory |
|---|---|---|---|
| Trace (individual + pooled + annotation, real MAFFT) | 21.2 s | 5.1 s | 249 MB |
| Integrated example | 15.3 s | 1.4 s | 240 MB |
| Longitudinal example | 29.8 s | 23.4 s (bootstrap) | 253 MB |
| H5N1 (10 sequences) | 3.5 s | — | 146 MB |
| Fontenele | 26.4 s | 7.2 s | 345 MB |
| Fontenele + GenBank | 29.2 s | 7.2 s | 367 MB |

**Fontenele detail:** export took 7–9 s; 40 models were fitted.

**Hostile workbooks:** handled in 1.3–1.7 s at about 157 MB (X7, X8).

**Risk:** on Render's 0.1 CPU, the longitudinal example's 23 s step may take minutes. This is not measured.

## 22. Docker and deployment compatibility

**Dockerfile:**
- python:3.11-slim-bookworm;
- MAFFT from apt;
- the requirements, including statsmodels and scipy;
- non-root user;
- one gthread worker (4 threads, timeout 180);
- `MAX_WORKSHEET_CELLS=1500000`, `MAX_OBSERVATION_CELLS=700000`.

**Code changes:** all changed files are in folders the Dockerfile already copies (`genomics/`, `literature/`, and the root modules it lists). `validation/` is not needed at run time.

**Not verified:**
- **Image build:** Docker Desktop was started, but its engine did not come up within about 7 minutes (WSL `docker-desktop` Stopped), so the image was **not built or smoke-tested**.
- **Linux install of statsmodels and scipy:** unverified.
- **Render memory:** unverified.

## 23. Real-data validation

**Fontenele mmc2:**

| Measure | Value |
|---|---|
| Samples | 52 |
| Source SNVs | 7,973 |
| QC-retained | 7,961 |
| Uncertainty observations | 7,970 |
| Distinct annotated SNVs | 5,677 |
| Mutation-site series with 2+ dates | 474 |

- Every historical value was reproduced and independently recounted.
- **Counts:** all 7,973 are reconstructed and now labelled as such (F-03).
- **PCoA:** exploratory Jaccard.
- **Longitudinal models:** 1,057 mutations, 40 fitted, none supported after Benjamini–Hochberg (smallest q 0.386).
- **Unknown observations:** 51,679, kept unknown.

**Other datasets:**
- **Crits-Christoph and Schumann:** the optional published-data tests ran and passed.
- **H5N1:** see §10. The root-folder NCBI test was skipped because its files are expected in the project root.
- **mpox annotation:** the optional test ran and passed.

## 24. Regression-test results

**Final full suite:** 812 run, 811 passed, 0 failed, 0 errors, 1 skipped, 0 expected failures.
- The new tests are `tests/test_final_audit_repairs.py` (23).
- The skipped test is the root-folder NCBI H5N1 test.
- An intermediate full run found 4 failures caused by first versions of two repairs (F-06, F-10). The repairs were narrowed and every previously passing test passes again; no expected result was changed.

**Comparison with the pre-audit code.** `validation/compare_with_baseline.py` ran the command line on the same inputs in a worktree of `d8a619a`:

| Dataset | Shared CSVs | Identical | Changed |
|---|---|---|---|
| Trace | 54 | 47 | 7 |
| Integrated example | 51 | 49 | 2 |
| Longitudinal example | 38 | 37 | 1 |
| Fontenele | 34 | 32 | 2 |
| Fontenele + GenBank | 39 | 37 | 2 |

**How each change is classified:**
- **Documented corrections:**
  - `Measurement_Class` for the 7,973 Fontenele rows (F-03);
  - the trace gene, amino-acid and CDS identifier columns, plus `Coding_Regions` 0 → 1 (F-12). The trace reference has no protein IDs; the Fontenele GenBank outputs are unchanged.
- **Presentation changes:** the plan stage name (F-36) and the `Collection_Periods` wording (F-35).
- **Regressions and unexplained differences:** none.

No file was added or removed, and no other numeric value changed. Details are in `validation/final_audit_results/baseline_comparison.csv`.

## 25. Defects discovered

39, listed in `docs/FINAL_SYSTEM_AUDIT_FINDINGS.md`.

## 26. Repairs completed

**Resolved:** F-01 to F-15, F-29, F-34, F-35, F-36.

**Regression tests:** `tests/test_final_audit_repairs.py`, plus runner checks I8, W10, W11, X5, X7, X8, R2.

## 27. Remaining blockers

**No release blocker remains for manual or hosted validation.**

**Open items that need a decision:**
- **F-16:** how to detect decimal-place precision before reconstructing counts.
- **F-17:** how to report a change to an alternative start codon.
- **F-21:** whether to exclude all records, or require confirmation, when a reference is a "Verified mismatch".
- **F-05:** whether individual-sequence dates should follow the pooled parser and exclude ambiguous dates, instead of reading them month-first with a warning.

**Open items with existing mitigations:**
- F-18 to F-20, F-22, F-23;
- the P3 items.

**Required before a "PASS" verdict:** a Docker build and smoke test, and Render staging validation.

## 28. Known limitations

**Not verified:**
- Docker/Linux and hosted memory;
- human usability;
- real Claude responses.

**Data limits:**
- there is no real dataset with both individual and pooled data, so the integration is shown with SYNTHETIC data only;
- the Fontenele data are detection-only;
- a bare foreign country name is not recognised as coarse without GeoNames or a country column.

**Method limits:**
- the S4 common-slope coverage (0.58);
- longitudinal results are change monitoring, not early warning; VAF is not prevalence;
- downloads are bearer links with no accounts.

## 29. Exact files modified

**Application:**
- `app.py`, `environmental_analysis.py`, `geocode_locations.py`, `add_temporal_geographic.py`, `validate_inputs.py`, `literature_view.py`;
- `genomics/`: `analysis_plan.py`, `canonical_model.py`, `excel_tables.py`, `figures.py`, `genome_annotation.py`, `integrated_analysis.py`, `longitudinal_analysis.py`, `pooled_observations.py`, `surveillance_findings.py`;
- `literature/`: `config.py`, `geography.py`, `preanalysis.py`, `review.py`, `workflow.py`.

**New:**
- `tests/test_final_audit_repairs.py`;
- `validation/final_system_audit.py`, `validation/final_audit_data.py`, `validation/compare_with_baseline.py`;
- `validation/final_audit_results/` (reviewed summaries, with home-folder paths redacted);
- `docs/FINAL_SYSTEM_AUDIT_{PROGRESS,REPORT,FINDINGS}.md`, `docs/FINAL_DEMONSTRATION_CHECKLIST.md`;
- `docs/final_audit_screenshots/`.

**Edited:** `README.md` (audit runner section) and `.gitignore` (`validation/final_audit_results/runs/`).

## 30. Reproducing the audit

**Full audit:**

```powershell
$env:FONTENELE_MMC2 = "C:\path\to\mmc2.xlsx"
$env:AUDIT_SARS2_REFERENCE = "C:\path\to\NC_045512.2.fasta"
$env:AUDIT_SARS2_GENBANK = "C:\path\to\NC_045512.2.gb"
$env:PATH = "C:\Tools\mafft-win;" + $env:PATH
.\.venv\Scripts\python.exe validation\final_system_audit.py --full
```

**Comparison with a baseline worktree:**

```powershell
.\.venv\Scripts\python.exe validation\compare_with_baseline.py C:\path\to\baseline_worktree C:\path\to\output
```

**Optional datasets:** `AUDIT_H5N1_FASTA`, `AUDIT_H5N1_METADATA`, `CRITS_CHRISTOPH_DIR`, `SCHUMANN_DIR` and `ANNOTATION_MPOX_GENBANK` add those checks.

**Exit status:** 0 when everything passed, 1 when a mandatory check failed, 2 when a mandatory check was unavailable.

## Verdict and evidence

**CONDITIONAL PASS — CORE FUNCTIONALITY VALIDATED, REMAINING LIMITATIONS DOCUMENTED**

**Every mandatory requirement passed:**
- **Recovery:** the original version is recoverable (§3).
- **Open findings:** no P0 or P1 remains.
- **Calculations:** existing calculations are preserved, with documented corrections only (§24).
- **Analysis modes:**
  - individual-only, pooled-only and combined analyses work (W1–W3, I14);
  - incompatible references are handled safely (W4, I5).
- **Longitudinal:**
  - the longitudinal criteria pass and unsupported models fall back safely (§14, W6, W10);
  - missing frequencies are never fabricated (I3, R5, W5).
- **Enrichment:**
  - metadata approval updates the dependent analyses before the run, and says what is not updated after it (F-01; slice script);
  - Claude status is accurate (F-09);
  - scores cannot bypass the rules (§17);
  - grouping stays off (W13).
- **Website and exports:**
  - website and exports agree (W3, W17);
  - wording is professional (§18);
  - unsupported sections are hidden (W1, W2);
  - browser workflows work through the Flask client.
- **Limits and safety:** resource limits are respected (X7, X8, §21), and no critical security defect is open (§20).
- **Regression:** the full suite passes (§24).

**What keeps this from a full pass:**
- Deployment compatibility is unverified: no Docker build was possible on this computer.
- Nothing was measured on Render.
- The browser pane was not used for click-through checks.

**Totals:**

| Measure | Result |
|---|---|
| Findings | 39 (P0 1, P1 10, P2 12, P3 16) |
| Resolved | 19 |
| Unresolved | 20 (P2 8, P3 12) |
| Tests | 812 run; 811 passed; 1 skipped |
| Audit checks | 144/144 |

**Status by area:**
- **Science:** validated, with the documented limitations.
- **Integration:** validated with SYNTHETIC data.
- **UI:** automated rendering validated; human review pending.
- **Performance:** measured locally only.
- **Deployment:** unverified.

**Next steps:**
1. Start Docker Desktop interactively, build the image, and run the container smoke test: `docker build -t igs-audit .`, then `docker run -p 10000:10000 igs-audit`, then open `/health`.
2. With approval, push the audit branch to staging and repeat the hosted validation, including memory and the time of the longitudinal example.
3. Decide F-16, F-17, F-21 and F-05.
4. Have a person go through `docs/FINAL_DEMONSTRATION_CHECKLIST.md`.
