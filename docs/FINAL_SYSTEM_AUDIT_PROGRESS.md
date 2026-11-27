# Final comprehensive system audit — progress log

The audit follows `goal17.txt` (20 phases). Earlier reports are treated as claims to verify. If context is compacted, reopen this file before continuing.

## Phase 0 — Repository state and recovery (2026-11-27)

**Starting state:**
- Branch `feature/unified-longitudinal-surveillance` at `ac029ff` (Sprint 6), with two uncommitted doc edits recording the `.venv` install.
- Those edits were reviewed and committed as `d8a619a` ("Record the statsmodels/scipy install and suite result in the project venv").

**Recovery checkpoint:**
- `backup/pre-final-comprehensive-audit` → `d8a619a`.
- Audit work happens on `audit/final-system-validation`, created from `d8a619a`.
- Existing branches are unchanged: `main`, `backup/pre-sprint6-final-integration`, `backup/sprint5-ui-reviewed-20261126`, `backup/sprint5-staging-validated-20261115`, `backup/sprint4-before-integration`, `sprint4-integration`, `sprint5-finalization`, `fix/final-polish-20261115`, `feature/*`.
- **To restore:** `git switch backup/pre-final-comprehensive-audit` (or `git switch -c restore backup/pre-final-comprehensive-audit`).

**Untracked and ignored files:** `.env` (ignored, never read), `.venv/`, `__pycache__/`, `.claude/` (local preview configuration).

**Environment:**

| Item | Value |
|---|---|
| OS | Windows 11 Pro 10.0.26200 |
| Python (`.venv`) | 3.11.9 |
| Flask | 3.1.3 |
| pandas | 2.3.3 |
| numpy | 2.4.6 |
| scipy | 1.17.1 |
| statsmodels | 0.14.6 |
| patsy | 1.0.3 |
| openpyxl | 3.1.5 |
| biopython | 1.88 |
| matplotlib | 3.11.2 |
| requests | 2.34.2 |
| gunicorn | 23.0.0 |
| anthropic | 2.3.0 |
| psutil | not installed (peak memory is measured with Windows process counters instead) |
| MAFFT | v7.526 (2024/Apr/26), `C:\Tools\mafft-win\mafft.bat` |
| R | 4.5.1 with nlme |
| Docker | client 27.5.1 installed; the Docker Desktop engine was not running at the start |

**Real datasets** (local only, outside Git):
- Fontenele `mmc2.xlsx`, `NC_045512.2.fasta`, `NC_045512.2.gb`, `NC_045512.2.gff3`;
- Crits-Christoph 2021 and Schumann 2022 folders;
- mpox `NC_063383.1.gb` and influenza PR8 GenBank;
- H5N1 NCBI Virus files `sequences_2.fasta` and `sequences_3.csv`.

**Reports read as claims:**
- `docs/SPRINT6_IMPLEMENTATION_REPORT.md`, `UNIFIED_PIPELINE_ARCHITECTURE.md`, `LONGITUDINAL_METHODS_AND_VALIDATION.md`;
- `SPRINT3_SPRINT5_COMPREHENSIVE_AUDIT.md`;
- `RENDER_HOSTED_VALIDATION_REPORT.md`, `FINAL_POLISH_STAGING_VALIDATION_REPORT.md`;
- `PROFESSIONAL_UI_OVERHAUL_REPORT.md`, `RESULTS_DASHBOARD_UI_REPORT.md`;
- the Sprint 5 phase reports.

**Audit artifacts:**
- `docs/FINAL_SYSTEM_AUDIT_PROGRESS.md`, `docs/FINAL_SYSTEM_AUDIT_REPORT.md`, `docs/FINAL_SYSTEM_AUDIT_FINDINGS.md`;
- `validation/final_system_audit.py` (runner), `validation/final_audit_data.py` (synthetic trace dataset);
- `validation/final_audit_results/` (reviewed summaries; per-run output goes to the ignored `validation/final_audit_results/runs/`).

## Work split

Five independent read-only audits ran in parallel. Each wrote only to a scratch folder and changed no repository file:
1. pooled-sequencing science (Phase 5);
2. annotation and population structure (Phases 6–7);
3. publication enrichment and Claude safeguards (Phase 10);
4. local security (Phase 14);
5. data integrity and individual sequences (Phases 3–4).

Their findings are reproduced here before being accepted. Architecture, longitudinal, cross-source, web, UI, export, performance, real-data, and regression phases are done directly.

## Phases 1–16: checks performed (2026-11-27)

**Phase 1: the audit runner**
- `validation/final_system_audit.py` has the groups environment, tests, scientific, integration, web, security, performance and real_data.
- Every check is PASS, FAIL, WARN or UNAVAILABLE; UNAVAILABLE never counts as a pass.
- Exit code: 1 when a mandatory check fails, 2 when one is unavailable.
- Outputs: `audit_summary.json`, `all_checks.csv`, `test_results.csv`, `scientific_comparison.csv`, `integration_results.csv`, `performance_results.csv`, `audit_log.txt`.
- An Anthropic client guard runs throughout; the key is blanked before import.

**Phases 2–3 and 9: the trace dataset**
- `validation/final_audit_data.py` writes the SYNTHETIC AUDITREF.1 dataset and calculates the expected values without the application.
- The runner traces four planted mutations: VAF, Wilson interval, states, categories, carriers, annotation, slope against an independent GLM, findings, and row counts.
- Configurations compared: individual-only, pooled-only, combined. Row and column order were changed.
- **Result:** all checks pass except I8, gene and amino-acid change missing from the summaries (F-12, repaired).

**Phases 4–7, 10, 14: the independent slices**
- Their reports are summarised in the findings register.
- Reproduction scripts are in the session scratch folder `audit17/<slice>/`.

**Phase 11: the website**
- 17 scenarios through `/review` → `/run`, plus the homepage longitudinal example, expired tokens, unknown result IDs, and command-line equivalence.
- At first W10 and W11 failed (F-02). Two scenario designs were corrected:
  - W4: the Cross-Source section is allowed when it explains the incompatibility;
  - W6: two common dates, not staggered ones.

**Phase 12: interface**
- 10 saved page states × 4 sizes (1920, 1280, 1024, 375), measured in headless Chrome through iframes of the exact width: 0 horizontal overflow and 0 broken images in all 40.
- 14 screenshots are in `docs/final_audit_screenshots/`. The phone shots go through a 375 px frame, because headless Chrome will not render a narrower window.
- No sprint or "Phase N" text appears in visible page text; only stable file names such as `sprint5_*.csv` remain.
- The browser pane could not be used: port 5060 is blocked by Chrome as unsafe, and the pane was hidden. The static state server was moved to 5062.

**Phase 13: the PDF report**
- The trace PDF has 12 pages, 0 blank pages, and no sprint or phase text. It includes Connected findings, Longitudinal findings and the Analysis plan, and its values match the page.
- Pages 1–3 are rendered in `docs/final_audit_screenshots/pdf_trace_page*.png`.

**Phase 15: Docker**
- The Docker client is installed. Docker Desktop was started, but its engine did not come up within about 7 minutes (WSL distribution `docker-desktop` Stopped).
- The container build and smoke test are therefore **unverified**.

## Phase 18: repairs

**Scope:**
- 11 P0/P1 findings and 4 P2 findings repaired; 4 P3 wording items fixed.
- Regression tests: `tests/test_final_audit_repairs.py` (21 tests, all pass).

**Files changed:**
- `app.py`, `environmental_analysis.py`, `geocode_locations.py`, `validate_inputs.py`, `literature_view.py`;
- `genomics/` (`analysis_plan`, `canonical_model`, `excel_tables`, `figures`, `genome_annotation`, `integrated_analysis`, `longitudinal_analysis`, `pooled_observations`, `surveillance_findings`);
- `literature/` (`config`, `geography`, `preanalysis`, `review`, `workflow`).

**Next:**
- full regression run after all repairs;
- baseline comparison with `validation/compare_with_baseline.py` (baseline worktree at `d8a619a`);
- the final report.

## Final verification (2026-11-27)

**Results:**
- **Final full run** (`validation/final_audit_results/`): 144/144 checks passed; 812 tests run, 811 passed, 1 skipped.
- **Baseline comparison:** every difference is a documented repair (report §24).
- **After the run:** the R5 detail count was corrected in the runner (51,679 unknown observations).
- **Runner fix:** the performance workloads now copy the example inputs to a temporary folder. `run_pipeline` writes its outputs next to its inputs, and the first full run left five generated CSVs in `examples/integrated/`; they were deleted, and a rerun confirmed no file is written into the project.

**Verdict:** CONDITIONAL PASS — CORE FUNCTIONALITY VALIDATED, REMAINING LIMITATIONS DOCUMENTED. The evidence is in `FINAL_SYSTEM_AUDIT_REPORT.md`.
