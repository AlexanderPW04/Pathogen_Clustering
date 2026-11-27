# Sprint 6 and final integration — implementation report

**Branch:** `feature/unified-longitudinal-surveillance` (local, not pushed). **Date:** 2026-11-26/27.

**Not done:**
- Nothing was deployed, pushed, or merged.
- No paid Claude request was made.
- No package was downloaded.

## 1. Recovery checkpoint

**Branches:**
- `backup/pre-sprint6-final-integration` → `4c0eded`: the professional UI overhaul, committed, with a clean tree.
- Development happens on `feature/unified-longitudinal-surveillance`.

**Unchanged:**
- `backup/sprint5-ui-reviewed-20261126` (`f4521ca`, equal to `sprint5-finalization` on GitHub);
- `backup/sprint5-staging-validated-20261115` (`24f81fe`);
- `backup/sprint4-before-integration`;
- `render-staging` (`8690561`);
- `main`.

**The last staging validation (`8690561`)** predates the homepage, dashboard, README, and overhaul commits. This version, too, still needs Render staging validation (§23).

## 2. Original architecture

**Before Sprint 6:**
- `/` → `/review` → `/run`.
- `run_integrated_analysis()` already joined individual and pooled evidence on one reference.
- Each analysis had sprint-named sections and labels; temporal analysis was descriptive only:
  - first and last value and change;
  - an OLS slope from three dates;
  - trajectory and time-series charts.

Details: `docs/UNIFIED_PIPELINE_ARCHITECTURE.md`.

## 3. Final unified architecture

**The same single pipeline**, with three new stages that only read earlier outputs:
- Longitudinal Monitoring, after annotation;
- unified findings, at the end;
- the analysis plan, at the end.

**Results are grouped by scientific meaning:**
- Overview
- Cross-Source Evidence
- Sample Relationships
- Genetic Variation
- Changes Over Time
- Sequencing Evidence
- Advanced Analysis
- Supporting evidence
- Downloads

Twelve-step execution table: `docs/UNIFIED_PIPELINE_ARCHITECTURE.md`.

## 4. Capabilities preserved

All of these are unchanged:
- **Sequence analysis:** MAFFT alignment, genetic distances, relationship thresholds, and clusters.
- **Geography:** GeoNames safeguards and geographic precision.
- **Pooled QC:** variant QC (Fontenele et al. criteria) and the coverage filter.
- **Frequencies and uncertainty:** VAF, Wilson intervals, and beta-binomial intervals.
- **Technical replicates:** eligibility and rho calibration.
- **Missing data:** the missing-coverage rules.
- **Population structure:** Yue–Clayton, Jaccard, and PCoA.
- **Annotation:** mutation annotation.
- **References:** reference verification.
- **Literature evidence:** validation, human approval, the evidence-support score, and no Claude call unless it is configured and authorized.
- **Exploratory grouping:** off by default.

**Evidence:** the CSV comparison in §18.

## 5. New longitudinal methods

| Method | Use |
|---|---|
| Overdispersed binomial logistic growth curve (site baselines, common slope, Williams' rho) | the primary model for every eligible mutation |
| Site-slope F test | whether documented sites change differently |
| Stegmann-type linear mixed-effects growth curve (random site intercept and slope, REML) | at least 5 well-sampled sites |
| Cluster bootstrap over sites | the mixed-model mean band |
| Benjamini–Hochberg within each source | change categories |
| Individual carrier-proportion model | individual sequences |

## 6. Exact equations

See `docs/LONGITUDINAL_METHODS_AND_VALIDATION.md` §5. In short:
- **Count model:** E[K] = np; Var[K] = np(1-p)[1+(n-1)ρ]; logit p_ij = a_i + b·t_ij, with t in days/30.
- **Mixed model:** empirical-logit y_ij = β₀ + β₁t + b₀ᵢ + b₁ᵢt + e.

## 7. Model-selection rationale

**Why a count model:**
- **Bounded counts:** a logit link and a binomial variance are needed.
- **Depth-dependent extra variation** (beta-binomial): it was needed because a constant quasi-binomial dispersion failed its development checks (37% false positives with unequal depth).
- **Site baselines:** they protect against changes in which sites were sampled; one shared baseline gives 93% false positives in S7.

**Why the mixed model:**
- It reproduces the article's model class, random intercepts and slopes, where enough independent sites exist.
- No frequentist binomial GLMM with random slopes is available in the installed dependencies. statsmodels' Bayesian mixed GLM is a variational approximation, so it was not used. An offline lme4 `glmer` would be the natural extension (§24).

## 8. Eligibility and fallbacks

See the methods document §6, which gives:
- the minimum dates and residual df;
- mixed-model sites;
- constant profiles;
- separation;
- the 2,000-mutation budget.

**Fallbacks:**
- the random-intercept model;
- "not fitted" with its reason;
- the descriptive summaries, which are kept.

## 9. Integration of individual and pooled data

**`mutation_evidence_summary.csv`**, one row per compared mutation, with each source's measurement in its own column:
- individual carriers / callable sequences;
- pooled reporting samples, median and maximum VAF;
- compatible collection periods;
- geographic correspondence (or "cannot be established");
- the pooled and individual change categories;
- the predicted consequence;
- the number of pooled samples with approved publication metadata.

**Findings.** Deterministic rules (`genomics/surveillance_findings.py`) write a cross-source finding only when all three hold:
- the mutation is shared;
- the pooled model fitted;
- the change category is FDR-supported.

## 10. Publication metadata integration

**Before the run.** Approved pooled dates and places are applied before the run (existing pooled overrides). Each observation records `Metadata_Source`, so the downstream temporal, geographic, longitudinal, and cross-source results use them in one run without realigning.

**After the results.** Approval after the results still recomputes only the date and distance screening, from existing distances. The page now names the results it did not update (longitudinal, cross-source periods, findings) and how to update them.

## 11. Evidence-support score

**Unchanged from the UI overhaul** (`literature/evidence_score.py`):
- a documented 0–100 rubric;
- labeled "not a probability of correctness";
- shown only with an AI review;
- never changes `Approvable`.

## 12. Website organization

**Homepage.** "What data would you like to analyze?" (unchanged), plus "Run Longitudinal Example" (SYNTHETIC).

**Results:**
- **Overview:** adds "Connected findings" and, in the details, the analysis plan.
- **Changes Over Time:** leads with the Longitudinal Monitoring panel, which holds:
  - metrics;
  - what is measured;
  - a mutation selector (no wall of charts);
  - the estimate figure;
  - the modeled-mutation table;
  - why other mutations were not modeled;
  - how the models work, with limitations.
- **Downloads:** plain labels, with file names on hover.

## 13. Scientific visualization

**The trajectory charts show:**
- actual irregular dates;
- observed points with Wilson bars (filled detected, open supported non-detection);
- fitted site curves with 95% bands only within the observed dates;
- the mixed-model mean with a site-bootstrap band;
- unknown values as gray crosses, never 0.

**Other figures:**
- **Estimate figure:** slopes with intervals for the mutations with the most data, colored by FDR category.
- **Individual carrier-proportion figure:** n under each point.
- **New figure guides** under "About this chart".

## 14. Files and functions changed

**New:**
- `genomics/longitudinal.py`:
  - `fit_count_trend`, `williams_rho`, `weighted_pearson`, `slope_heterogeneity`;
  - `fit_growth_curve`, `bootstrap_mean_band`;
  - `trajectory`, `fitted_change`;
  - `benjamini_hochberg`, `classify`.
- `genomics/longitudinal_analysis.py`:
  - `pooled_observations`, `biological_observations`;
  - `model_pooled`, `individual_carrier_counts`, `model_individual`;
  - `finish_family`, `run_longitudinal_analysis`.
- `genomics/longitudinal_figures.py`
- `genomics/surveillance_findings.py`
- `genomics/analysis_plan.py`
- `validation/longitudinal_simulation.py`
- `validation/check_longitudinal_against_r.R`
- `examples/longitudinal/`
- `tests/test_longitudinal.py`
- `tests/fixtures/longitudinal_six_sites.csv`
- the four Sprint 6 documents in `docs/`

**Modified:**
- `genomics/integrated_analysis.py`:
  - hooks for the new steps;
  - `metadata_overrides` kept;
  - analysis names without sprints.
- `genomics/result_availability.py`: longitudinal availability and figure roles.
- `results_layout.py`: category names.
- `integrated_view.py`:
  - `longitudinal_view`;
  - plan and findings;
  - names without sprints.
- `genomics/report_exports.py`: the new PDF sections.
- `app.py`:
  - the longitudinal example;
  - the `file_label` filter.
- `dashboard_guide.py`: figure origins without sprints; new guides.
- Label text only:
  - `genomics/analysis_readiness.py`, `canonical_model.py`, `metadata_matching.py`, `mutation_group_analysis.py`;
  - `templates/index.html`, `_upload.html`, `_styles.html`, `_how_it_works.html`, `_status.html`, `_enrichment_report.html`, `_literature.html`.
- `requirements.txt`: `statsmodels`, `scipy`.
- `README.md`.

**Tests (presentation assertions only, plus three import fixes):**
- `test_dashboard.py`, `test_guided_workflow.py`, `test_sprint5_depth_aware.py`, `test_sprint5_phase4_web.py`, `test_ui_navigation.py`, `test_professional_ui.py`;
- import fixes in `test_audit_p1_repairs.py`, `test_phase4a_web.py`, `test_replicate_verification.py`.

## 15. Independent numerical validation

**R cross-check.** R 4.5.1 (base `glm`, `uniroot`, `nlme::lme`), which uses no project code:
- **Williams rho:** identical to 7 digits.
- **Count slope:** identical to 7 digits.
- **Count slope SE:** identical to 6 digits.
- **Mixed fixed slope:** identical to 5 digits.
- **Variance components:** identical to 4 digits.
- **Mixed SE:** within 0.8%.

**Other checks:**
- **Random-intercept fallback:** equals nlme.
- **Benjamini–Hochberg:** equals statsmodels `multipletests`.

Methods document §10.1.

## 16. Simulation results

**Setup:**
- Criteria were fixed before the final run.
- Seed 20261126, with 300 replicates in each of 10 scenarios and 20 Benjamini–Hochberg families.

**Result:** all criteria passed, in two final runs.

**Key numbers:**
- **Null false positives:** 3.7–7.0%.
- **Coverage:** 0.93–0.97.
- **Bias:** ≤ 0.003.
- **Power:** 100% for ±0.30 per 30 days.
- **Composition-change false positives:** 6%, against 93% with one shared baseline.
- **Empirical FDR:** 4.5%.
- **Mixed model with site slopes:** coverage 0.88, bias 0.003.

**Reported limitation:** the common-slope interval covers only 58% when site trajectories differ. Such mutations are flagged by the site-slope test, and the page points to the mixed model.

**Development failure and fix:** methods document §10.2.

## 17. Real-data findings

**Fontenele et al. (2021) mmc2.xlsx** (published supplementary SNV table), with the NC_045512.2 FASTA and GenBank annotation, through the full pipeline:
- **Scale:** 52 samples from 12 documented sampling sites. 1,057 mutations have known values on two or more dates.
- **Modeled:** 40 met the count-model eligibility rules. 3 were also fitted by the mixed-effects growth curve.
- **Not modeled (with reasons):**
  - 1,008 have fewer than 4 dates with read counts at sites sampled twice or more; most sites were sampled only once or twice for a given mutation;
  - 6 have too few observations for their number of sites;
  - 2 show separation;
  - 1 has a constant profile.
- **Result:** 5 of the 40 had a raw p < 0.05, but **none** remained after the Benjamini–Hochberg correction across the 40 tests (smallest adjusted p = 0.39). All 40 are "No supported change".
- **Overdispersion:** the median residual rho was 0.11, very large, which is expected because the supplement reports detections only.
- **Missing values are never filled in:**
  - the workbook has no per-position depth or base counts, so every unreported sample is "Unknown coverage" (51,679 observations of the monitored mutations), never 0;
  - the categories would read "… among known values" if any change were supported.
- **Conclusion:** this dataset does not support claims of frequency change for any mutation, and none is made.

**Other datasets:**
- **Synthetic integrated example** (individual and pooled data; SYNTHETIC):
  - pooled: 2 of 4 mutations modeled. 15 T>C is "Increasing" (q = 0.0005); it is also seen in both sources, so the connected finding states this and shows the two measurements separately;
  - individual: 0 of 4 modeled, because there are fewer than 10 callable dated sequences.
- **Synthetic technical-replicate example:**
  - 42 mutations are modeled after the replicate libraries of each specimen are combined;
  - 5 are not estimable because of separation.
- **Synthetic longitudinal example:** see §10.3; it recovers its known patterns.

**Not available on this computer**, so no claim is made about them:
- the Crits-Christoph and Schumann tables;
- the real H5N1 NCBI files;
- a real compatible individual-plus-pooled dataset.

## 18. Scientific-output comparisons

**Method:**
- Every CSV download was compared by SHA-256 with the UI-overhaul baseline (the `4c0eded` code, whose outputs equal the staging-validated science).
- Configurations: the integrated example, the individual example, mmc2 + GenBank, and mmc2 + NC_045512.2 FASTA + GenBank.

**Result:**
- **108 of 120 baseline CSVs are byte-identical.**
- **The other 12 differ only in label text, never in a value:**
  - `analysis_status.csv` analysis names and `analysis_readiness.csv` group names have the sprint numbers removed;
  - in `provenance.csv`, category names lost their "(Phase N)" suffix, and the recorded package versions differ because the baseline used the project `.venv` (pandas 2.3.3, numpy 2.4.6) and this run the user Python (pandas 2.2.2, numpy 2.2.6);
  - in `sprint5_grouping_parameters.csv`, the explanation text no longer says "Phase 2/3".
- **No numeric column changed in any file**, even across the two pandas/numpy versions.
- **19 files were added**: the longitudinal, findings, evidence, and plan tables.

## 19. Full regression-test results

**Command.** `python -m unittest discover -s tests` with:
- user Python 3.11.9 (statsmodels 0.14.4, scipy 1.13.1, pandas 2.2.2);
- real MAFFT on `PATH`;
- `FONTENELE_MMC2` set to the published workbook;
- `AI_ENRICHMENT_ENABLED=false`.

**Result: Ran 789 tests — OK (skipped = 4).**

**Skips** (optional datasets not on this computer):
- `ANNOTATION_MPOX_GENBANK`;
- `CRITS_CHRISTOPH_DIR`;
- `SCHUMANN_DIR`;
- the untracked real NCBI H5N1 files.

The Fontenele, real-MAFFT, and SciPy cross-check tests **ran**.

**Baseline.**
- The first run of this session on this interpreter gave 729 tests, with 4 failures and 4 errors.
- **The 4 errors were environmental.** `eventkit` installs a top-level `tests` package, which broke the three test files that imported siblings as `tests.<module>`. They now import by file name (test infrastructure only).
- **The 4 failures were presentation assertions** about renamed section titles.

**New tests.** `tests/test_longitudinal.py` has 36 tests, covering:
- the R reference values (Williams rho, slope and SE, nlme growth curve);
- Benjamini–Hochberg against statsmodels;
- slope recovery for positive, negative, and zero slopes;
- site baselines and sampling-composition change;
- irregular dates;
- unequal depth with overdispersion;
- log-odds versus percentage points;
- eligibility: too few dates, constant profiles, separation, single-date sites, a missing site, mixed-model site counts, the random-intercept fallback;
- classification by adjusted p only;
- trajectory bounds and the observed range;
- bootstrap reproducibility;
- failed fits kept in the family;
- technical replicates combined;
- two specimens per date kept apart;
- missing dates and unknown values never 0;
- supported non-detections from base counts;
- known synthetic patterns recovered;
- references never combined;
- outputs and the plan;
- no outbreak claims;
- the site-trajectory note;
- the example is reproducible;
- the `LONGITUDINAL_MODELS=off` switch;
- the plan's reason text;
- individual carriers with callable denominators and other alleles;
- the pooled upload page without sprint labels;
- an individual-only run without the pooled panel;
- the homepage example through review.

**Updated presentation assertions** (no scientific expected value changed):
- section titles: "Shared Variants" → "Cross-Source Evidence", "Trends and Geography" → "Changes Over Time", "Sequencing Quality" → "Sequencing Evidence", "Sprint 5 — Depth-Aware Variant Analysis" → "Allele Frequency and Uncertainty";
- the analysis name without "(Sprint 5 Phase 4)";
- the provenance category "Annotation";
- the "How this works" lane titles;
- no "Methods from project Sprints" line;
- the download-link markup (a readable label, with the file name in `title`).

**Scientific-output comparison:** see §18. 108 of 120 baseline CSVs are byte-identical; 12 differ only in label text; no numeric column differs.

**Other checks:**
- **Simulation benchmark:** all predefined criteria passed (§16).
- **Degradation:** before statsmodels was installed in the project `.venv`, the app still runs and each model reports "Model estimation failed: No module named 'scipy'" (checked).
- **Project `.venv` (2026-11-27):** after installing `statsmodels` 0.14.6 and `scipy` 1.17.1 (with `patsy` 1.0.3) into the project `.venv` (pandas 2.3.3, numpy 2.4.6), the same command ran **789 tests — OK (skipped = 4)**, with the same four optional-data skips. The R reference tests passed with these newer versions.

## 20. Runtime and memory

**Local measurements** (Windows, real MAFFT, test client, one fresh process per measurement; peak RSS sampled every 50 ms). Before = `backup/pre-sprint6-final-integration` in a temporary worktree.

| Run | Before | After | Change |
|---|---|---|---|
| mmc2 + FASTA + GenBank, elapsed | 15.1 s | 21.6 s | +6.5 s |
| mmc2 + FASTA + GenBank, peak RSS | 331 MB | 394 MB | +63 MB |
| mmc2 + FASTA + GenBank, results page | 3.4 MB | 4.3 MB | 9 more embedded charts |
| Integrated example, analysis and page (tracemalloc run) | 32.7 s | 31.2 s | unchanged |
| PDF build | 0.7–0.8 s | 0.7 s | unchanged |
| PDF size (mmc2) | 765 KB | 784 KB | +2% |

**Where the extra memory and time go:**
- **Memory:** most of the +63 MB is `statsmodels` and `scipy`. It is imported lazily, only on the first model fit, and only the two estimators are imported (+57 MB instead of +82 MB for `statsmodels.api`).
- **The longitudinal step on mmc2:** about 9 s at first. A single grouped eligibility pass reduced the model loop from 17.7 s to 3.0 s, with identical results (all 1,057 rows equal within 1e-9). Drawing the 9 charts takes about 5 s.

**Budget and switches:**
- **Budget:** at most 2,000 mutations are modeled per source (ordered by data quantity, and the rest are listed); 8 charts are drawn for the selector; 200 bootstrap rounds are run only for the charted mutations with a mixed model.
- **Switch:** `LONGITUDINAL_MODELS=off` turns the models off on a server whose memory is too small. Observations, descriptive trends, and every other analysis stay, and each mutation states why it was not modeled.

**Not measured:**
- Render Free (512 MB): the margin is about 118 MB at the local peak. Measure it during staging (implementation report §23).
- concurrent requests;
- the Docker build size.

## 21. Known limitations

**Methods:**
- **Common slope:** the count model's common slope understates between-site variation when sites differ (S4: 58% coverage). Read the site-slope test, the site curves, and the mixed model.
- **Serial correlation** is not modeled.
- **The mixed model:**
  - it is unweighted, on the empirical logit;
  - it needs at least 5 sites;
  - its intervals are normal-based.

**Data:**
- **Detection-only data** (such as the published Fontenele workbook) give trends "among known values" only; no non-detection anchors a decline.
- **No covariates** for platform, protocol, flow, or population. Group comparisons are only between documented sites.
- **Individual carrier proportions** pool all dated sequences, with no site baselines.

**Validation and claims:**
- **No early-warning validation** (no reference event).
- **No real compatible individual-plus-pooled dataset** was available. Cross-source integration is shown with SYNTHETIC data only; H5N1 and SARS-CoV-2 inputs were never compared.

**Pipeline:**
- **After-results publication approvals** do not recompute longitudinal or cross-source results. The page says so; the before-the-run path applies them everywhere.
- **Hosted download limit:** Fontenele's full `longitudinal_observations.csv` (about 55,000 rows) exceeds the 8 MB hosted download limit. The page discloses this, as it already does for the observation matrix; the local command-line run writes it.

**Environment:**
- **Other computers:** any environment created before this change lacks `statsmodels` and `scipy`; reinstall the requirements. Without them, every model reports "Model estimation failed" and the rest of the website still works (verified). The project `.venv` on this computer now has them (2026-11-27).
- **Linux/Docker** installation of `statsmodels` was not tested here, because it requires downloading packages. It must be checked during Render staging.
- **No human usability testing.** Only browser automation was done.

## 22. Local testing

    python -m pip install -r requirements.txt
    python app.py                      # open http://127.0.0.1:5000, click "Run Longitudinal Example"
    python -m unittest discover -s tests
    python -m unittest discover -s tests -p "test_longitudinal.py"
    python validation/longitudinal_simulation.py --seed 20261126 --reps 300 --out docs/longitudinal_validation
    Rscript validation/check_longitudinal_against_r.R tests/fixtures/longitudinal_six_sites.csv out.csv

**MAFFT on `PATH`** runs the real-alignment tests. Set `FONTENELE_MMC2` to the published workbook to run the real-data tests.

## 23. Render staging validation (to do; not done)

1. **Push (after approval).** Push the branch only after approval, and deploy it to the staging service, never production.
2. **Build log.** Confirm that `statsmodels` and `scipy` install, and record the image size.
3. **Run the homepage examples.** Confirm that the "Changes Over Time" panel appears and the selector works.
4. **Run mmc2 + GenBank.** Record:
   - the elapsed time;
   - the peak memory from the Render metrics (the free instance has 512 MB);
   - whether `longitudinal_observations.csv` is listed as too large.
5. **Download the PDF and workbook.** Check that the longitudinal values match the page.
6. **Record the results** in a staging report before any README claims about hosted behavior.

## 24. Remaining research questions

- **A frequentist binomial GLMM** with random slopes (lme4 `glmer` or glmmTMB) as an optional offline model, and how it compares with the Williams count model.
- **Serial correlation:** AR(1) residuals or a GEE with an autoregressive working correlation, when many dates per site exist.
- **Calibration:** using technical-replicate rho as a known component of the overdispersion, to separate technical from biological variation.
- **An independent reference event** (such as clinical case counts) to test the early-detection lead time and false-alert rate.
- **A real dataset** with compatible individual and pooled samples for biological validation of the cross-source findings.

## 25. Research integration table

| Article | Problem | Method transferred | Implementation | Source files | Outputs | Validation | Limitations |
|---|---|---|---|---|---|---|---|
| Individual genomic surveillance (Sprint 2 research basis) | Which individual sequences may be related | Genetic similarity plus date and distance criteria | MAFFT, p-distance, thresholds, clusters | `run_pipeline.py`, `align_sequences.py`, `compare_genetic_distances.py`, `add_temporal_geographic.py`, `detect_potential_clusters.py` | `pairwise_distances.csv`, clusters, network | existing tests (unchanged results) | Similarity is not transmission; broad places block km screening |
| Fontenele et al. (2021), Water Research | Population-level variation in wastewater | Variant QC, coverage filters, Yue–Clayton PCoA | Pooled QC, observation matrix, PCoA | `genomics/quality_control.py`, `diversity_analysis.py`, `temporal_analysis.py` | QC tables, `pcoa_coordinates.csv` | `ARTICLE_METHOD_VALIDATION.md`, `validation/check_fontenele_2021.py` | Detection-only supplement; no per-position coverage |
| Literature-based NLP (Sprint 4 research basis) | Missing or coarse collection metadata | Accession-linked publication discovery, quoted evidence, human approval | NCBI/PubTator, verification, evidence-support score | `literature/` | approved metadata, evidence report | `SPRINT4_AI_NLP_INTEGRATION_REPORT.md`, tests | Claude off unless configured; the score is not a probability |
| MAGOS — Ahmadinejad et al. (2022) | Depth and allele-frequency variability; mutation grouping | Depth-aware uncertainty, overdispersion, profile grouping | Wilson / beta-binomial intervals, replicate rho, experimental grouping (off) | `genomics/frequency_uncertainty.py`, `beta_binomial.py`, `overdispersion*.py`, `mutation_group*.py` | `sprint5_*` tables | Sprint 5 phase reports | Grouping failed its validation criteria, so it is not used for any finding |
| **Stegmann et al. (2020), npj Digital Medicine** | Sensitive tracking of change in repeated measurements | Repeated standardized measurements, growth curves with random intercepts and slopes, group-by-time comparisons, bootstrap bands | Count growth curve with site baselines and Williams weighting; mixed-effects growth curve (≥ 5 sites); site-slope test; cluster bootstrap; BH categories | `genomics/longitudinal*.py`, `surveillance_findings.py` | `longitudinal_*.csv`, `integrated_surveillance_findings.csv`, Changes Over Time panel, PDF section | R cross-check; simulation benchmark (all criteria passed); synthetic example recovers its known trends | Not an exact replication (bounded counts, sites not people); no early-detection validation; S4 coverage limitation |

## 26. Proposed final README structure (not yet applied in full; hosted claims wait for staging)

1. **Project purpose** — one platform for individual and pooled pathogen genomic surveillance.
2. **What the application does** — the capability list (Sequence Relationships, Genetic Variation, Sequencing Quality, Allele Frequency and Uncertainty, Mutation and Protein Annotation, Population Structure, Publication-Based Metadata Review, Cross-Source Evidence, Longitudinal Monitoring).
3. **Accepted data types**, with required and optional files (from the homepage table).
4. **Installation** and **running locally** (the current §1–13, with the `statsmodels` note).
5. **Example datasets** (integrated, individual, longitudinal, literature, replicate, mixture; all SYNTHETIC).
6. **Scientific methodology** — one short paragraph per capability, linking to the methods documents.
7. **Interpreting results** — what each category means; what is never claimed.
8. **Known limitations.**
9. **Deployment configuration** (Docker, Render, environment variables) — updated only after the staging validation.
10. **Reproducibility** (tests, the simulation benchmark, the R check, the Fontenele validation).
11. **Development history** (Sprints 2–6, kept separate from the user-facing text).
12. **AI tools acknowledgment.**

The README now gains a "Longitudinal Monitoring" section and the dependency note. The full reorganization should follow the staging validation, so that hosted claims are tested.

## Verdict

**SPRINT 6 AND FINAL INTEGRATION COMPLETE — READY FOR MANUAL AND HOSTED VALIDATION**

**Evidence for each mandatory requirement:**
- **1** Recovery: `backup/pre-sprint6-final-integration`.
- **2–5** Pipeline, independence, connected findings, safe handling of incompatible data: the analysis plan, configuration tests, cross-source findings with synthetic data, and the reasons for keeping incompatible evidence apart.
- **6** Repeated measurements: the observation identities, states, and replicate aggregation, all tested.
- **7–10** Models and fallbacks:
  - count and mixed growth curves, cross-checked against R;
  - the simulation benchmark;
  - descriptive fallbacks kept;
  - four distinct uncertainty types;
  - every failed model disclosed with its reason.
- **11** Multiple comparisons: Benjamini–Hochberg per source, with the number of tests recorded.
- **12** No early-warning claim (methods document §9).
- **13–14** Publication enrichment and the evidence-support score are unchanged and cannot override the approval rules.
- **15** Grouping stays experimental and off by default.
- **16** A scan of seven rendered states found 0 "Sprint" or "Phase N" mentions; stable file names are kept and shown on hover.
- **17–19** Changes Over Time panel with a selector; sections shown only when they apply.
- **20** PDF and CSV values match the page.
- **21** 108 of 120 CSVs identical, the rest label text only.
- **22** 789 tests OK, 4 optional-data skips.
- **23** Performance measured, with a memory switch.
- **24** Research integration table (§25).
- **25** No push, deployment, or paid call.

**Still to do in manual and hosted validation:**
- **Verify the Docker/Linux install** and memory on Render staging (§23).
- **A person should review** the website; no human usability test was done.
- **Consider the limitations** in §21: the S4 common-slope coverage, detection-only data, and no real cross-source dataset.
