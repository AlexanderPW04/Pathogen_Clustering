# Final release remediation — progress log

Instructions: `goal18.txt` (12 phases). The completed audit (`FINAL_SYSTEM_AUDIT_*.md`) is the starting point; nothing here repeats it from scratch. If context is compacted, reopen this file first.

## Phase 0 — Starting point and recovery (2026-11-27)

| Item | Value |
|---|---|
| Starting branch and commit | `audit/final-system-validation` at `1c42a88` (the audit with its repairs; pushed to `origin` earlier today with approval) |
| Recovery checkpoint | `backup/post-audit-validated` → `1c42a88` |
| Work branch | `fix/final-release-remediation`, created from `1c42a88` |
| Earlier recovery branches | unchanged (`backup/pre-final-comprehensive-audit`, `backup/pre-sprint6-final-integration`, `backup/sprint5-*`, `backup/sprint4-before-integration`) |
| Untracked/ignored | `.env` (never read), `.venv/`, `.claude/` (local preview configuration) |

**Post-audit baseline outputs.** Before any scientific code changed, the CLI of a detached worktree of `backup/post-audit-validated` was run on five datasets (trace, integrated example, longitudinal example, Fontenele, Fontenele + GenBank). All exited 0. The worktree stays pinned at `1c42a88`, so `validation/compare_with_baseline.py` compares against exactly that version.

**Starting test suite** (before the remediation, no real-data folders set): 812 tests, OK, 13 skipped.

**Real datasets** (local only, outside Git): Fontenele `mmc2.xlsx`, NC_045512.2 FASTA and GenBank, H5N1 NCBI files, Crits-Christoph 2021, Schumann 2022, mpox GenBank.

**Docker.** The client is 27.5.1. `docker version` cannot reach the engine. `wsl --status` reports that WSL2 "is not supported with your current machine configuration": the Windows "Virtual Machine Platform" optional component is not enabled, or virtualization is off in the BIOS/UEFI. Fixing this needs an administrator change and a restart, which is the user's step (§ Prerequisites in the report). No reset, image deletion, or WSL change was attempted.

## Phases 1–3 — Findings remediated

| Finding | Change (files) | Test |
|---|---|---|
| F-16 reconstruction precision | `genomics/variant_evidence.py` (`reconstruction_check`, `compatible_counts`, `table_conventions`), `wastewater/processed_snv.py` (written text, unit, decimals kept), `genomics/depth_aware_analysis.py`, `genomics/pooled_observations.py`, `genomics/input_inspection.py` | `ReconstructionPrecisionTest` (7) |
| F-17 initiation codons | `genomics/snv_consequences.py`, `genomics/mutation_annotation.py` (comparison note), `genomics/figures.py` | `InitiationCodonTest` (4) |
| F-05 one date policy | `genomics/collection_dates.py` (partial month/year, compact dates), `validate_inputs.py`, `run_pipeline.py`, `run_integrated_analysis.py` (`--date-order`), `app.py`, `templates/index.html` | `SharedDatePolicyTest` (4) |
| F-20 frequency units | `genomics/import_options.py` (`header_unit`, `settle_frequency_unit`), `genomics/input_inspection.py`, `genomics/column_detection.py` | `FrequencyUnitTest` (4) |
| F-21 mismatched references | `genomics/quality_control.py` (`reference_compatibility`), `genomics/mutation_annotation.py`, `genomics/integrated_analysis.py` | `MismatchedReferenceTest` (2) |
| F-18 review = run | `genomics/input_inspection.py` (`individual_validation_review`) | `ReviewMatchesRunTest` |
| F-19 coverage conflicts | `genomics/pooled_observations.py` (`coverage_provenance`) | `CoverageProvenanceTest` (2) |
| F-22 repeated headers | `genomics/excel_tables.py`, `genomics/column_detection.py`, `genomics/file_formats.py` (`read_delimited`), `wastewater/processed_snv.py`, `validate_inputs.py` | `DuplicateHeaderTest` (2) |
| F-23 approved metadata provenance | `literature/preanalysis.py`, `genomics/canonical_model.py` | `ApprovedMetadataProvenanceTest`; F-01 tests rerun |
| F-24 … F-31 | `variant_evidence.py`, `overdispersion_analysis.py`, `beta_binomial.py`, `add_temporal_geographic.py`, `sequence_variants.py` | `MinorFindingsTest` (7) |
| F-32 wording | `detect_potential_clusters.py`; README (Phase 12) | — |

**Existing tests whose expectations changed because the behaviour was deliberately corrected** (each now names the finding in a comment):
- `test_variant_evidence` (3 tests) and `test_sprint5_depth_aware` (2 tests): "0.3" at depth 7 is now a valid written-precision count (2/7 = 0.286), so the "no shared denominator" case uses "0.33";
- `test_final_audit_repairs.CollectionDateTest` and `test_audit_regressions` S2-6: ambiguous dates are excluded, not read month-first or refused;
- `test_excel_import`: repeated headers read "Date (column 2)", not "Date.1";
- `test_sprint5_phase2_web`: SPEC_D (different dates, never estimated) is "replicate pair not verified";
- `test_sprint5_phase4_web` (Fontenele): 11 "Start lost" and 1 "Start retained (alternative initiation codon)"; the comparison with the authors' labels says "Agrees on codons (initiation codon read as methionine)" for E 26245 A>T;
- `test_literature_web`: the revisit control is a POST form, not a token URL.

## Phase 4 — Longitudinal safeguards

`validation/longitudinal_safeguards.py` (criteria written before the final run; changes after the development run are listed in its docstring).
- Development run seed 7 (60 reps): showed that specimens from one site and date were treated as independent (null false-positive rate 0.15–0.21). The model unit became the sampling event (`sampling_events`).
- **Final run seed 20261127 (300 reps; family 30 × 200 tests):** rule E3 meets Q1a–Q1d; H1 adopted (power loss 0.04; mixed-family empirical FDR 0.34 → 0.062). Results: `docs/longitudinal_validation/safeguards_seed20261127.json`.
- Code: `genomics/longitudinal.py` (`repeated_measurement_problem`, `classify(..., sites_differ)`), `genomics/longitudinal_analysis.py` (`sampling_events`, eligibility, notes), findings, PDF, page, and figure colour for "Site trajectories differ".

## Phase 5 — Security

`app.py` (headers with a per-request CSP nonce, 413 messages, eviction messages, shared decompression budget, owned run folders with bounded cleanup, token-free literature navigation), `literature_view.py` (proxy-aware `from_server_computer`), `literature/providers.py` (`check_local_model_url`), `requirements.txt` (security floors), `Dockerfile` (`TRUST_LOOPBACK=false`, `AI_ENRICHMENT_ENABLED=false`), templates (nonces, no inline handler, data-suitability notice). Tests: `HardeningTest` (9).

## Phase 6 — Interactive browser testing (built-in browser, 2026-11-27)

Real Flask app on port 5063 (AI off, MAFFT on PATH). Files were attached to the real `<input type=file>` as `File` objects built in the page from the synthetic audit files (byte-identical after line-ending normalisation, SHA-256 checked). Drag-and-drop is the browser's own default on that input and cannot be triggered by a scripted drop event; it was not tested.

Tested and working: data-type choice, file selection, automatic detection, review, changing a role and updating the review, Run, results sections, mutation selector, expandable details, CSV/XLSX/PDF downloads (values agree with the page), Back, Start new analysis, the longitudinal example, the offline publication review (find, run, "Approve all", apply: 7 changes), token-free progress page with an HttpOnly cookie, expired uploads and sessions, unknown result IDs (404), and a changed setting (25 km). No console errors except the two 404s requested on purpose. Responsive: 1920, 1280, 1024, 375 px: 0 page overflow, 0 broken images, 0 clipped buttons. One gap found and fixed: the results page did not state the screening criteria used. Screenshots: `docs/final_release_screenshots/`.

Limitation: the browser pane was hidden, so viewports were emulated; CSS smooth scrolling does not run in a hidden pane (instant scrolling to each section was verified).

## Phases 7–12 — Verification and documentation (2026-11-27)

- Full suite (inside the audit run): 859 tests, 858 passed, 1 skipped. An earlier run found 6 failures caused by the remediation; fixed (`overdispersion_analysis.sensitivity_table` default QC columns, `/run` expired wording, the longitudinal note test updated), affected modules rerun OK.
- Audit runner `--full`: 151/151 PASS (new checks S10–S12, X12–X14, R6). Reviewed copies: `validation/final_release_results/`.
- Baseline comparison (7 datasets, 279 shared CSVs, 217 identical, 160 differences): every difference classified as intended (`baseline_comparison_classified.csv`); no regression or unexplained difference. Combining sources leaves each source's own values identical.
- Docker: blocked (WSL2 / Virtual Machine Platform). Render: not touched.
- Documents: `README.md` rewritten (old one in `docs/history/`), `PUBLICATION_ENRICHMENT_CURRENT.md`, findings register §5, demonstration checklist, release checklist, release report.
- Verdict: CONDITIONAL PASS — REMAINING VALIDATION PREREQUISITES DOCUMENTED.

## F-42 fix — bootstrap band time limit (2026-11-28)

Your choice: option 1. `LONGITUDINAL_BAND_SECONDS` (Dockerfile 60; unset = no limit) bounds the total band time per analysis; unfinished bands are discarded and labelled; model results unchanged. Local timings: 31.3 s no limit, 8.4 s without bands, 13.0 s with a 5 s limit. Tests: `BandTimeLimitTest` (4); full suite 863 OK (14 skipped). Not deployed; hosted re-check pending. Details: `FINAL_RELEASE_REPORT.md` §25.

Hosted re-check (2026-11-28, authorized): `f330071` deployed (`dep-dc594dojo6nc73chtrpg`). Longitudinal example: first request 502 during the instance swap; retry 200 in 186.5 s, 67 downloads, 1 band drawn and 4 labelled. Count model identical to local; one mixed-model boundary difference recorded as F-43 (P3).

## Release completion pass (2026-11-28, authorized: finish fixes, commit, push, deploy staging, hosted checks)

- **Collected before starting (observed):** full suite 863 tests OK, 14 skipped (finished 00:50, F-42 code); audit with datasets 150/150 PASS (01:02); hosted longitudinal re-check 200 in 186.5 s (01:39). The two `_FailedTest` errors at 01:10 came from running modules from the wrong folder, not from the code. No job was still running.
- **Checkpoint:** branch `backup/pre-band-hardening-20261128` and tag `checkpoint/pre-band-hardening-20261128` → `76061c1`.
- **Band limit hardening:** a set but invalid `LONGITUDINAL_BAND_SECONDS` (negative, text, NaN, infinite) now skips the bands with a note instead of meaning no limit; new caption wording ("optional mixed-model confidence band … not computed within this server's time limit … fitted trend results are unchanged"); legend lists the count-model entries only when drawn and calls the shading "95% confidence band (count model)"; the band note is the first longitudinal note and is printed in the PDF longitudinal section and stored in `analysis_summary.json` (`band_note`). `BandTimeLimitTest`: 8 tests, OK.
- **Local comparison (real example):** no limit 32.2 s (5 bands), 60 s 29.8 s (5 bands), 0 s 8.8 s (0 bands, 5 labelled), invalid 8.6 s; all longitudinal tables and connected findings identical; no-limit bands identical to `44151f4`.
- **Render (verified in the dashboard):** service `Pathogen_Clustering-2` builds `sprint5-finalization`, auto-deploy on commit, live `f330071`; environment has `AI_ENRICHMENT_ENABLED`, `ANTHROPIC_API_KEY`, `GEONAMES_USERNAME` only (no band override, so the Dockerfile's 60 applies). `AI_ENRICHMENT_ENABLED` changed `true` → `false` (authorized); Render redeployed `f330071` (`dep-dc5couh7lnhs73bh9flg`). The key was not shown or changed.
- **Local validation:** audit `--full --offline` with MAFFT and every dataset: 151/151 PASS, inner suite 867 (866 passed, 1 skipped: optional NCBI files in the project folder). Reviewed copies in `validation/final_release_results/`. Commit `a20b194`.
- **Staging (`a20b194`, deploy `dep-dc5d33dbedkc73ejd98g`):** longitudinal 200 in 185.7 s, 1 band drawn, 4 labelled; the workbook lacked the band note (longitudinal notes are not among the workbook's note sections). Fixed in `421f392` (band note as the first line of the workbook's limitations; PDF build test added; `BandTimeLimitTest` 10 OK; affected modules 126 OK; full suite 869, 868 passed, 1 skipped).
- **Staging (`421f392`, deploy `dep-dc5ddhq9lscs73fas920`):** longitudinal 200 in 192.2 s, 67 downloads, note on page and in workbook, count model and findings identical to local (F-43 only difference); smoke checks all passed (report §26.5); offline review "Seven changes applied"; MN908947.3 → PMID 32015508; logs without errors or OOM. Verdict: READY FOR MANUAL REVIEW ON STAGING.

## Wording cleanup (2026-11-29, branch feat/wording-cleanup)

- Shortened the user-facing text across upload, settings, review, results, charts, downloads, and the
  publication review; moved method detail into "Methods and limitations" and "About this chart › Method
  details"; removed repeated text and rows for evidence that was not uploaded. Presentation only: no
  calculation, threshold, or export column changed. Details: docs/WORDING_CLEANUP_REPORT.md.
- Visible prose on the results pages fell 23–38% (36–38% on the Fontenele pages; up to 61% in the densest
  sections). Suite: 878 tests OK, 1 skipped (optional NCBI files). Later committed as `045c403` (corrected
  2026-12-03; the local remote-tracking refs show it on `origin/main` and other remote branches).

## Usability and performance pass (2026-11-30, branch feat/usability-performance)

- Upload: one Auto-detect · Individual sequences · Pooled data · Both selector, one requirements line, one
  limits line, a compact publication option, and one "Try an example" row. Review: File · Detected data ·
  Contents, corrections under File details, plain questions for ambiguous files, a short list of analyses
  that will run. Charts: result-first trend takeaways; numbers and method under About this chart. Downloads:
  two main actions, one exclusion notice, Individual files, Run details; export and run stages shown.
- Measured locally (Fontenele mmc2 + FASTA + GenBank): run 22.9 → 19.3 s, peak memory 404 → 410 MB, every CSV
  download byte-identical. Details: docs/USABILITY_PERFORMANCE_REPORT.md. Later committed as `a273c8a` (corrected
  2026-12-03; the local remote-tracking refs show it on `origin/main` and other remote branches).

## Interactive results charts (2026-11-30, branch feat/interactive-charts)

- Plotly.js 2.35.2 (basic bundle, MIT, served from `static/vendor/`) draws interactive versions of eight results
  charts from values the analysis already produced (`genomics/chart_data.py`; no new calculation). The two Sprint 6
  charts are linked: choosing a mutation in "Estimated change per mutation" opens its time course and a model
  summary (estimated slope, 95% CI, trend p-value, BH-adjusted p-value with the number of tests, status). View
  controls never change a result. "Re-run analysis" refits the change-over-time models on the server for chosen
  sites, dates, and a minimum read depth, forms a new BH family, and labels the results with their settings; the
  report and workbook keep the original analysis. Static PNGs remain for print and the PDF; their log axes now read
  1, 10, 100, 1,000.
- Verified: chart data equals the downloaded tables (all 1,057 Fontenele model rows, 0 mismatches), the
  re-run without restrictions reproduces the original results exactly, browser checks on desktop and at 375 px.
  Fontenele locally: chart data 0.53 s and 1.7 MB compressed per result; charts draw in 37–424 ms; interactions
  9–515 ms. Details: docs/INTERACTIVE_CHARTS_REPORT.md. Later committed as `6b421d0` (corrected 2026-12-03; on
  the remote branches `graph_update` and `Nextstrain`, not on `main`).

## Surveillance overview (2026-12-02, branch feat/surveillance-overview; committed as `108a410`)

- The Overview section now starts with a results header (data source, scope, register snapshot, analysis time,
  share actions) and a surveillance overview built from an optional surveillance sample register (one row per
  specimen): specimens received or registered, sequenced, usable representative genomes, genome recovery, genotype
  composition and typing coverage, and compact charts. One object (genomics/surveillance_overview.py) feeds the
  page, summary text, overview CSV and figure, PDF, workbook, and analysis_summary.json. Without a register the
  existing counts stay primary and no laboratory metric is shown.
- Verified with the input contract's synthetic register (8 / 6 / 4, recovery 66.7%, A 50%, B 25%, unassigned 25%,
  coverage 75%) and the bundled synthetic example; new tests in tests/test_surveillance_overview.py. Details:
  docs/SURVEILLANCE_OVERVIEW.md (rewritten 2026-12-03 for the current behavior). Later committed as `108a410`
  (corrected 2026-12-03; on the remote branch `Nextstrain`, not on `main`; not deployed).

## Persistent studies (2026-12-02, branch feat/surveillance-overview; committed as `108a410`)

- Scope correction: retained studies with cumulative batch imports. SQLAlchemy + Alembic models and migration,
  SQLite locally (PostgreSQL for a deployment), a checksummed local artifact store, Flask-Login accounts with
  owner/uploader/viewer roles, a reusable import service (preview, transactional commit, batch-key idempotency,
  blank-keeps / CLEAR-clears, stale-snapshot refusal, no deletion by absence), revisions with immutable specimen
  versions, detailed analyses on cumulative inputs tied to a revision, frozen reports, backup/restore/verify, and a
  study header with freshness on the existing results page.
- Verified locally: tests/test_studies.py (18 tests: Batch A 8/6/4 -> Batch B 10/8/6, 75%, A3/B2/U1; repeats no-op;
  restart and cache expiry; historical report unchanged; atomic and concurrent commits; access; backup/restore;
  failed newer analysis). Production persistence is not configured (studies stay off on Render until it is).
  Later committed as `108a410` (corrected 2026-12-03; on the remote branch `Nextstrain`, not on `main`; not
  deployed). Details: docs/PERSISTENT_STUDIES.md (rewritten 2026-12-03).

## Surveillance continuity (2026-12-03, branch feat/surveillance-continuity, commit `6c5fdfa` on top of `108a410`)

- What changed (four workstreams plus a test and documentation pass; committed and pushed to the remote branch of the same
  name; nothing merged into `main` or deployed):
  - Register: aliases and previewed column mapping in the one-off review, the study batch preview ("Apply
    mapping"), and the command line (`--map FIELD=HEADER`); early-stage registers; a declared register is one
    whatever its headers; Excel date cells at midnight read as dates.
  - Overview model: scope selection with excluded counts by reason, typing contexts per scheme and version,
    declared study context, typing outside the composition, the provenance block in every export, a compact
    overview PDF shared by one-off runs and studies, chart grouping (top 8, Other, Unassigned) with stable colors.
  - Saved studies: record-level corrections and replacements of scientific files with a reference rule and an
    inputs manifest per analysis (earlier reports byte-identical); identity rules across source systems
    (`ID (source)`); a settings page (context, per-study Nextstrain link with an optional supplied ID list,
    on-only simulated label, retention days); overview filters with on-demand filtered exports; gzip files in
    batches; a read-only `manage_studies.py retention-report`; migration `0002_input_corrections`.
  - Results page: header, primary numbers, two panels, one full-width time panel, three findings, detailed
    analyses, "Data and methods" last; fluid width up to 1680 px; labeled scroll regions; disclosures print open.
- Tests: whole suite `Ran 1187 tests in 1572.199s / OK (skipped=1)` (baseline before the workstreams: 957). New
  modules: `test_register_mapping`, `test_overview_scope`, `test_study_corrections`, `test_study_retention`,
  `test_results_layout`, `test_study_integration`, `test_generality`.
- Browser: headless Chrome only, widths 320, 360, 768, 1280, 1440, 1920 px, no page-level horizontal scrolling on
  the main page cases; Letter and A4 PDFs of representative pages. 200%/400% zoom not checked separately; printed
  pages keep blank areas at some section ends.
- Not verified: PostgreSQL, any object store, durable storage on the hosted service (not configured; saved
  studies stay off there until a database, a persistent file folder, and a fixed secret key are set), any real
  laboratory register. Only manual batches and the command line bring data into a study; there is no live feed
  and no Nextstrain synchronization.
- Documentation: `README.md`, `docs/SURVEILLANCE_OVERVIEW.md`, `docs/PERSISTENT_STUDIES.md`, new
  `docs/SURVEILLANCE_CAPABILITIES.md` (inputs → outputs → fallbacks, declined items), `PROJECT_HANDOFF.md` top
  section, `studies.example.env`, the file list in `CLAUDE.md`.
