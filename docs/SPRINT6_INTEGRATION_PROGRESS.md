# Sprint 6 and final integration — progress log

**Branch:** `feature/unified-longitudinal-surveillance` (local only), created from `4c0eded`.

**Recovery checkpoint:**
- `backup/pre-sprint6-final-integration` → `4c0eded`: the committed professional UI overhaul, with a clean working tree.
- Earlier backups are unchanged:
  - `backup/sprint5-ui-reviewed-20261126` → `f4521ca`;
  - `backup/sprint5-staging-validated-20261115` → `24f81fe`;
  - `backup/sprint4-before-integration`.
- `render-staging` and `main` are untouched.

**What was not done:**
- Nothing was pushed, merged, or deployed.
- No paid API call was made (`AI_ENRICHMENT_ENABLED=false` throughout).
- No package was downloaded or installed during the implementation; `statsmodels` and `scipy` were installed into the project `.venv` afterwards, with the user's approval.

## Milestone 0 — Recovery and architecture (2026-11-26)

**Repository state.**
- The working tree was clean at `4c0eded` (overhaul committed).
- The last staging validation was `8690561` / `24f81fe`. The work after it is the homepage, results dashboard, Dockerfile fix, README, and UI overhaul, all committed.

**Execution path.**
- `/` → `/review` (staging, detection, validation, matching, readiness) → optional publication review → `/run` → `run_integrated_analysis()` → results page, workbook, and PDF.
- Mapped in `docs/UNIFIED_PIPELINE_ARCHITECTURE.md`.

**Existing temporal outputs** were found and are kept:
- `temporal_trends.csv`;
- `sprint5_temporal_summary.csv` (descriptive first and last values, change, OLS slope from three dates);
- the trajectory, VAF time-series, and frequency-change figures.

**No mixed-effects or count-based longitudinal model existed.**

## Milestone 1 — Article review

**Stegmann et al. (2020)** was read in full on PMC, together with its correction, which only changes the Acknowledgements. Summary, transferable methods, and the required changes are in `docs/LONGITUDINAL_METHODS_AND_VALIDATION.md` §1–2.

**Discrepancy noted:** the article reports 12 + 52 ALS subgroups, which sum to 64, not the 65 participants with ALS that it also reports.

## Milestone 2 — One pipeline

**New modules** run inside the existing `run_integrated_analysis()`; there is no second implementation:
- `genomics/longitudinal_analysis.py`, after annotation;
- `genomics/surveillance_findings.py` and `genomics/analysis_plan.py`, at the end.

**Values are calculated once.** The longitudinal step reuses the observation matrix, the VAF evidence table, the annotation, and the individual calls.

**`analysis_plan.csv`:** 18 stages, each with status, inputs, dependencies, and outputs, read from the finished result.

## Milestone 3 — Longitudinal data model

**`longitudinal_observations.csv`** has one row per library and mutation, with:
- the specimen and library;
- the actual date;
- `Metadata_Source` (approved publication evidence or uploaded);
- one of 7 measurement states;
- `Model_Use`, the reason a row is or is not modeled.

**Aggregation:**
- **Technical replicates** (shared `Specimen_ID`) are added together into one biological observation.
- **Different specimens** from the same site and date stay separate.
- **Unknown coverage is never 0.**

## Milestone 4 — Statistical models

**Count model** (`genomics/longitudinal.py`):
- overdispersed binomial logistic growth curve;
- site baselines with a common slope;
- Williams' rho;
- t intervals;
- fitted change in percentage points.

**Other models:**
- site-slope F test;
- Stegmann-type linear mixed-effects growth curve (REML; random intercept and slope; fallback to a random intercept only; at least 5 sites);
- cluster bootstrap that resamples whole sites (seed 461).

**Eligibility and failures:**
- the eligibility table is in the methods document §6;
- every model that is not fitted carries its reason.

**New dependency:** `statsmodels` (with `scipy`), with targeted lazy imports (+57 MB on the first fit; nothing at start-up).

## Milestone 5 — Integration

**`mutation_evidence_summary.csv`** puts individual carriers / callable sequences beside pooled VAF, never averaged.

**`integrated_surveillance_findings.csv`:** each rule writes its statement only when all its conditions hold. Each statement carries its measurement, figure, table, source, and limitation.

**Experimental grouping** stays off by default and is never used by any finding.

## Milestone 6 — Genomic Change Monitoring

**Categories:** Benjamini–Hochberg within each source, with "… among known values" when coverage is incomplete.

**Charts** are selected by amount of data, not by effect size.

**No early-warning claim** is made (methods document §9).

**Simulation benchmark:**
- **Criteria:** fixed before the final run.
- **Development:** seed 7 failed, which led to Williams weighting; seed 8 passed.
- **Final:** seed 20261126 passed all criteria twice (before and after the optimizer fallback).

## Milestone 7 — Sprint terminology

**Removed** from every page, figure guide, review label, analysis name, provenance category, PDF, and the "How this works" section.

**Download links** show plain names; file names are unchanged (shown on hover).

**Check:** a scan of seven rendered states found 0 mentions of "Sprint" or "Phase N": homepage, integrated example, individual example, combined review and result, longitudinal review and result.

## Milestone 8 — Dashboard

**Category renames:**
- "Trends and Geography" → **Changes Over Time**, which leads with the Longitudinal Monitoring panel (metrics, the estimand, a mutation selector, the estimate figure, modeled mutations, reasons for not modeling, and methods);
- "Sequencing Quality" → **Sequencing Evidence**;
- "Shared Variants" → **Cross-Source Evidence**;
- the publication report → "Supporting evidence".

**Overview:** adds "Connected findings".

**Analysis plan:** under the overview details.

## Milestone 9 — Publication enrichment

**Unchanged:** the evidence workflow and the evidence-support score.

**Approved pooled dates and places:**
- They are applied before the run.
- They are recorded per observation (`Metadata_Source`).

**After-results approval:**
- It still recomputes only the date and distance screening.
- The page now says which results were not updated (longitudinal, cross-source periods, findings) and how to update them.

## Milestone 10 — Downloads and PDF

**New CSVs:**
- `longitudinal_observations.csv`
- `longitudinal_model_results.csv`
- `longitudinal_model_diagnostics.csv`
- `longitudinal_trajectories.csv`
- `longitudinal_individual_carriers.csv`
- `integrated_surveillance_findings.csv`
- `mutation_evidence_summary.csv`
- `analysis_plan.csv`

**New PDF sections:**
- Connected findings
- Longitudinal findings
- Supporting evidence
- Analysis plan and provenance

The values are the same as on the website.

**Size limits:** existing limits apply. Fontenele's 55,000-row observation table is listed as too large for the hosted download, as before for the observation matrix.

## Milestone 11 — Verification

**Results:** see the implementation report §15–19.
- CSV comparison: 108 of 120 byte-identical; the other 12 changed in label text only.
- R cross-check: agreement to 5–7 significant digits.
- 31 new tests.

**Test environment notes:**
- The full suite was run with the user Python 3.11, which has `statsmodels` 0.14.4 and `scipy` 1.13.1, and with real MAFFT.
- The project `.venv` did not have them at first; they were installed afterwards (see below).
- **Three test files** imported sibling modules as `tests.<name>`. An unrelated installed package (`eventkit`) ships a top-level `tests` package that shadows them, so they now import by file name (test infrastructure only).

## Milestone 12 — Performance

**mmc2 + FASTA + GenBank:**

| Measure | Before | After |
|---|---|---|
| Elapsed | 15.1 s | 21.6 s |
| Peak RSS | 331 MB | 394 MB |
| Results page | 3.4 MB | 4.3 MB |

**Changes made:**
- **Faster model loop.** A grouped eligibility pre-check cut the longitudinal model loop from 17.7 s to 3.0 s, with identical results.
- **Lighter imports.** Imports are targeted and lazy (+57 MB on the first fit, none at start-up).
- **Memory switch.** `LONGITUDINAL_MODELS=off` keeps the site usable if Render memory is short.

Details: implementation report §20.

## Milestone 13 — Documentation

**Documents:**
- `docs/SPRINT6_IMPLEMENTATION_REPORT.md`
- `docs/UNIFIED_PIPELINE_ARCHITECTURE.md`
- `docs/LONGITUDINAL_METHODS_AND_VALIDATION.md`
- this log

**README:** gains a Longitudinal Monitoring section and a dependency note. The final README structure is proposed in the report (§25); hosted claims wait for Render staging.

## Final verification (2026-11-27)

**Results:**
- **Full suite:** 789 tests OK, 4 optional-data skips.
- **Simulation benchmark:** all criteria passed (final runs 1 and 2).
- **CSV comparison:** 108 of 120 identical, 12 label-only.
- **Browser checks:**
  - 1920, 1024, and 375 px: no horizontal overflow, after fixing the panel badge, which made the page 409 px wide at 375;
  - the selector works;
  - the PDF has the new sections and no sprint labels.

**Verdict:** SPRINT 6 AND FINAL INTEGRATION COMPLETE — READY FOR MANUAL AND HOSTED VALIDATION. The evidence is in the implementation report.

## Project `.venv` install (2026-11-27)

**Installed** with the user's approval: `statsmodels` 0.14.6, `scipy` 1.17.1, and `patsy` 1.0.3 (a statsmodels dependency), within the ranges in `requirements.txt`.

**Result:** the full suite with the project `.venv` ran **789 tests — OK (skipped = 4)**, the same result as with the user Python.
