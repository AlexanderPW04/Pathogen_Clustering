# Final release report — Integrated Genomic Surveillance

Date: November 27, 2026. Instructions: `goal18.txt`. Evidence: `FINAL_RELEASE_PROGRESS.md`, `FINAL_SYSTEM_AUDIT_FINDINGS.md` §5, the tests, and the validation outputs named below. "Verified" means observed in this task; anything else says so.

## Verdict

**CONDITIONAL PASS — REMAINING VALIDATION PREREQUISITES DOCUMENTED**

Every local acceptance criterion is met (`FINAL_RELEASE_CHECKLIST.md` §A). It is not "LOCAL RELEASE CANDIDATE READY" because the Docker/Linux build and container smoke test could not run: this Windows computer cannot start Docker's engine until the Windows "Virtual Machine Platform" feature (WSL2) is enabled, which needs your administrator action and a restart. Render staging, hosted memory, a human usability review, and real Claude inference are also not verified, and need your authorization or action (§19).

## 1. Starting commit

`1c42a88` on `audit/final-system-validation` (the audit and its repairs; pushed to `origin` earlier today with your approval). Starting suite: 812 tests, OK, 13 skipped (real-data folders not set).

## 2. Recovery checkpoint

`backup/post-audit-validated` → `1c42a88`. Work branch `fix/final-release-remediation`. Every earlier branch is unchanged; nothing was reset, rebased, or force-pushed. Restore: `git switch -c restore backup/post-audit-validated`.

## 3. Final candidate commit

The local commit on `fix/final-release-remediation` made at the end of this task (its hash is given in the closing message and by `git log -1 fix/final-release-remediation`). Not pushed.

## 4. Status of every previously open finding

All 20 open findings and the common-slope limitation have a status; none is an unresolved blocker. Full table with changes and tests: `FINAL_SYSTEM_AUDIT_FINDINGS.md` §5.

| Status | Findings |
|---|---|
| Resolved and tested | F-05, F-16, F-17, F-18, F-19, F-20, F-21, F-22, F-23, F-24, F-25, F-26, F-27, F-28, F-30, F-31, F-33 (dependency item mitigated), F-38, and new F-40, F-41 |
| Resolved (documentation and wording reviewed) | F-32, F-37 |
| Mitigated and documented | Common-slope limitation (direction withheld when sites differ; undetected heterogeneity remains) |
| Accepted architectural limitation | F-39 (no accounts or permanent storage) |
| Unresolved release blocker | none |

## 5. Scientific decisions implemented

| Decision | Rule now |
|---|---|
| F-16 reconstruction precision | A count from frequency × depth is kept only when exactly one whole count is compatible with the frequency's rounding. The rounding rule is the table's own: significant digits or decimal places when at least 75% of at least 20 values show it and every value is reproducible; otherwise each value's own last written digit. CSV text, percent originals, and Excel stored values (never display formatting) give the written precision. |
| F-17 initiation codons | Start codon → another initiation codon of the CDS's genetic code: "Start retained (alternative initiation codon)"; otherwise "Start lost"; partial CDSs and unknown genetic codes stay unsupported. |
| F-05 dates | One parser for every table; partial dates stay partial; ambiguous day/month and two-digit years are kept as text and excluded unless you choose the order; invalid dates still stop the run; optional missing dates never block a genomic analysis. |
| F-20 units | A unit stated in the header is applied; a conflicting choice blocks; never inferred from the largest value. |
| F-21 references | A verified-mismatched reference group is excluded from all reference-based analyses in every QC mode until corrected; other groups continue. |
| F-38 / F-40 longitudinal eligibility | Model observations are sampling events (site × date; same-date specimens and libraries added). A mutation is modeled only with one site on 4+ dates or two sites on 3+ dates. |
| Common slope | When the site-slope F test has p < 0.05, the direction label is withheld ("Site trajectories differ"); BH family unchanged. |

## 6. Independent validation of those decisions

- **F-16:** compatible counts equal an exact-fraction enumeration in 300 random cases (test) and 200 (runner S10); a fixed-decimal table at depth 100,000 gives 115–125 for "0.0012" and no count; a 6-significant-digit table recovers 40 of 40 true counts.
- **F-17:** codons derived by hand from the fixture strings; Biopython's NCBI tables 1, 4, and 11 decide initiation codons (TTG is a start in table 1, GTG and ATA only in 4 and 11).
- **F-05:** the individual and pooled paths give identical statuses and dates for 10 test strings.
- **F-20:** a percent table gives VAF values equal (to 10⁻¹⁵) to the same data written as fractions.
- **F-21:** a 0-based table is fully excluded even in exploratory mode; with "0-based" chosen, every record is included again.
- **Longitudinal:** `validation/longitudinal_safeguards.py`, criteria written before the final run (§8).

## 7. Before-and-after numerical comparisons

`validation/compare_with_baseline.py` ran the command line of the post-audit worktree (`1c42a88`) and of the release candidate on seven datasets (trace combined, trace individual only, trace pooled only, integrated example, longitudinal example, Fontenele, Fontenele + GenBank) and compared every CSV (numbers to 10⁻⁹, text exactly). Of 279 shared CSVs, 217 are identical; no file was added or removed. All 160 differences are classified in `validation/final_release_results/baseline_comparison_classified.csv`:

| Classification | Differences |
|---|---|
| Intended scientific correction — F-38 eligibility and F-40 sampling events (Fontenele 40 → 28 fitted; longitudinal example: one fewer observation for five mutations, slopes change by at most 0.0003, adjusted p by at most 0.005; trajectories, plan, and findings follow) | 79 |
| Intended provenance improvement — new columns, no value removed | 37 |
| Intended scientific correction — F-17 (E 26245 A>T) and its wording | 14 |
| Intended scientific correction — F-30 full-precision distance (at most 0.0005 km) | 9 |
| Intended validation-policy correction — direction withheld for 210 T>C; caveat note | 9 |
| Intended provenance improvement — F-16 digits read from the source text; F-26 replicate labels; F-24 wording; `Biological_Observations` now counts every biological observation (the model's count is the new `Sampling_Events`) | 10 |
| Intended scientific correction — F-31 (one failed mapping no longer shows coverage) | 2 |
| Numerical tolerance difference, regression, or unexplained | 0 |

Unchanged in every dataset: individual genetic distances and related pairs (apart from km precision), pooled VAF, depth, count provenance, QC decisions, Wilson and beta-binomial intervals, population structure, and cross-source categories.

## 8. Longitudinal simulation results (final seed 20261127, 300 repetitions per design)

**Eligibility.** Under the earlier rule (E0) every design below was eligible. Under the adopted rule (E3):

| Design | Truth | E3 eligible | Raw p < 0.05 | 95% CI coverage |
|---|---|---|---|---|
| Two staggered rounds, 4 sites | 0 | 0.00 | — | — |
| Two staggered rounds, 6 sites | 0 | 0.00 | — | — |
| Two staggered rounds, 6 sites | +0.30 | 0.00 | — | — |
| 6 sites × 8 dates | 0 | 1.00 | 0.050 | 0.950 |
| 6 sites × 8 dates | +0.30 | 1.00 | 1.000 | 0.960 |
| 1 site × 4 dates | +0.30 | 1.00 | 0.097 | 1.000 |
| 3 rounds, 4 sites | 0 | 1.00 | 0.040 | 0.960 |
| 3 rounds, 4 sites | +0.30 | 1.00 | 1.000 | 0.947 |
| Unequal dates (6/4/3/2/1) | 0 | 1.00 | 0.063 | 0.937 |
| Unequal dates | +0.30 | 1.00 | 1.000 | 0.960 |
| Irregular, lognormal depth | 0 | 1.00 | 0.063 | 0.937 |
| Two specimens per date, 3 × 3 | 0 | 1.00 | 0.037 | 0.963 |
| Two specimens per date, 6 × 4 | 0 | 1.00 | 0.073 | 0.927 |
| Two sites and 30% of dates missing | +0.30 | 1.00 | 0.993 | 0.943 |

Criteria Q1a–Q1d all met. Unfavourable results reported: the staggered two-round designs were *not* badly calibrated under the old rule (null rate 0.013–0.057); they are excluded because two observations per site cannot show a trend within a site, not because of an error rate. Power with one site and four dates is low (0.10). Before sampling-event aggregation, two specimens per date gave null rates of 0.15–0.21 (development run).

**Shared slope (H1 adopted; Q2a and Q2b met).**

| Scenario | Site test detects | Direction claimed, before | after | CI coverage |
|---|---|---|---|---|
| Heterogeneous, mean slope 0 (SD 0.25, 8 sites) | 0.997 | 0.600 | 0.003 | 0.40 |
| Heterogeneous, mean +0.20 | 0.993 | 0.987 | 0.007 | 0.58 |
| Homogeneous +0.30 | 0.037 | 1.000 | 0.963 | 0.947 |
| Homogeneous −0.30 | 0.040 | 1.000 | 0.960 | 0.957 |
| Homogeneous null | 0.043 | 0.067 | 0.063 | 0.933 |

Mixed family (200 tests: 20 true changes, 20 heterogeneous no-change, 160 null; 30 repetitions): empirical FDR of direction claims 0.34 before, 0.062 after; mean discoveries 30.8 → 20.3. Cost: a real average change with different site trajectories is no longer labelled (0.987 → 0.007); the common-slope interval covers it only 58% of the time, so the label was not supported. No guarantee is claimed for the post-selection rule. The mixed-effects model and bootstrap bands are unchanged from the audit benchmark (`LONGITUDINAL_METHODS_AND_VALIDATION.md`); they were not rerun here.

## 9. Updated Fontenele findings

| Item | Audit | Release candidate | Why |
|---|---|---|---|
| Samples / records / after QC | 52 / 7,973 / 7,961 | same | — |
| Reconstructed counts | 7,973 | 7,973 (rule "Significant digits (6)", 86% of values) | F-16 rule established from the table |
| Wilson intervals | 7,970 | 7,970 | — |
| Distinct annotated mutations | 5,677 | 5,677 | — |
| Start lost | 12 | 11 | E 26245 A>T is an alternative initiation codon (F-17) |
| Mutation-site series | 474 | 474 | — |
| Longitudinal: mutations / fitted | 1,057 / 40 | 1,057 / 28 | F-38 rule and sampling events (18 now have too few repeated measurements) |
| Supported changes after BH | 0 | 0 (smallest adjusted p 0.34) | — |

## 10. Integration validation

The same files were run individual-only, pooled-only, and combined (`validation/compare_with_baseline.py` datasets `trace_individual_only`, `trace_pooled_only`, `trace`). Checked on the release candidate's outputs: pooled VAF, counts, Wilson intervals, QC, count-reconstruction status, and longitudinal slopes, adjusted p-values, and categories are identical between the pooled-only and combined runs; pairwise p-distances, differences, days, and km are identical between the individual-only and combined runs; the cross-source comparison exists only in the combined run. The trace through normalization, QC, VAF, uncertainty, annotation, temporal observations, longitudinal modeling, cross-source evidence, findings, and exports is the audit runner's integration group (38 checks, all PASS). F-02 (optional failures keep other results) was retested by accident during development: an error in the new annotation comparison made the annotation step fail on Fontenele, and the page reported that step as failed while every other result stayed (fixed before release).

## 11. Actual browser-interaction results

Done in the desktop app's built-in browser against the real Flask app (port 5063, AI off). Files were attached to the real file input as browser `File` objects built from the synthetic audit files (checked byte for byte); clicks went to the real buttons. Working: data-type choice; automatic detection of six files; review page; changing a role and updating the review (annotation moved to "not available" and back); Run; results sections; the mutation selector; expandable explanations; CSV, XLSX, and 12-page PDF downloads (CSV categories equal the page); Back (explains that uploads were deleted and lists them); Start new analysis; the longitudinal example; the offline publication review (find, run, "Approve all" selected 7 under the strict CSP, apply: "Seven changes applied"); the token-free progress page (cookie not readable by scripts); expired upload and session messages; unknown result IDs (404); a changed setting (25 km) carried into the run. Console: no errors other than two 404s requested on purpose. Not tested: drag-and-drop (a scripted drop cannot trigger the browser's default file handling). One gap found and fixed: the results did not state the screening cutoffs (F-41). The pane was hidden, so sizes were emulated, and CSS smooth scrolling does not run in a hidden pane (instant scrolling to each section verified).

## 12. Screenshots

`docs/final_release_screenshots/`: homepage (1280), review of the audit files (1280), results of the audit files (1280), integrated example results at 1920, 1024, and 375 px. At all four widths (1920, 1280, 1024, 375): 0 page overflow, 0 broken images (28–30 figures), 0 clipped buttons.

## 13. Security-hardening results

| Item | Result |
|---|---|
| Headers | `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Cache-Control: no-store`, COOP same-origin, CSP `default-src 'self'` with a per-request script nonce, `frame-ancestors 'none'`; HSTS only over HTTPS. Charts (data: images), uploads, downloads, and the page scripts work under it (browser-verified). |
| Upload limits | One decompression budget per request on every entry point (named-field POST included); 413 messages distinguish an oversized text field from oversized files. |
| Staged uploads | Eviction and expiry are explained with recovery steps. |
| Temporary files | Analysis folders under an application-owned directory; folders older than 6 hours removed; nothing outside it touched (test). |
| Workflow token | Never in a URL; POST forms and an HttpOnly, SameSite=Strict cookie limited to `/literature`. Old token links still work but are no longer generated. |
| Paid-request authorization behind a proxy | Without `AI_ACCESS_CODE`, only a loopback request with no forwarding header, outside Render and outside the Docker image, counts as the server computer. A forged `X-Forwarded-For` can only remove trust. Unauthorized visitors never trigger token counting (F-08); a proxied Claude check constructs no client (test). The status page is a GET that starts nothing, so refreshing cannot repeat a paid call; runs start only from a POST, and a second start is refused while one runs. Cost limits are unchanged ($1 per run, $3 per day by default). |
| Local model endpoint | http only for localhost; credentials in the URL refused. |
| Dependencies | Floors raised to fixed releases; installed versions are newer. No live advisory scan (offline). |
| Result access (F-39) | 128-bit random identifiers, 10-minute expiry, `no-store`; documented limitation; data-suitability notice on the upload page. |

## 14. Full automated test results

Inside the final audit run (real datasets configured, MAFFT on PATH): **859 tests, 858 passed, 1 skipped** (the root-folder NCBI H5N1 test, as in the audit). An earlier run in this task found 6 failures caused by the remediation (a sensitivity table needing QC columns the older fixtures lack, the expired-upload wording, and a note test); they were fixed and the affected modules rerun (137 tests OK) before the final run. New tests: `tests/test_final_release_remediation.py` (47). Existing tests whose expectations changed because behaviour was deliberately corrected are listed in `FINAL_RELEASE_PROGRESS.md`.

## 15. Audit-runner results

`python validationinal_system_audit.py --full`: **151 of 151 checks PASS** (0 FAIL, 0 WARN, 0 UNAVAILABLE): environment 4, tests 1, scientific 58, integration 38, web 18, security 15, performance 6, real data 11. New checks: S10 (rounding intervals), S11 (initiation codons), S12 (repeated measurements), X12 (headers), X13 (proxy rule), X14 (model endpoint), R6 (Fontenele rounding rule). No Anthropic client was constructed. Reviewed copies (home paths redacted): `validation/final_release_results/`.

## 16. Docker build status

**Not run — blocked.** `docker version`: client 27.5.1, engine unreachable. `wsl --status`: WSL2 "is not supported with your current machine configuration"; it asks to enable "Virtual Machine Platform" and BIOS virtualization. The Dockerfile was updated (`TRUST_LOOPBACK=false`, `AI_ENRICHMENT_ENABLED=false`) but its build, SciPy/statsmodels/MAFFT installation, non-root start, and file inclusion are unverified here. Credentials: `.dockerignore` excludes `.env`, `.env.*`, keys, `.venv`, tests, and root data files; the image copies only named application folders.

## 17. Container smoke-test status

Not run (blocked by §16). Prepared procedure, after enabling WSL2:

```powershell
docker build -t igs-final-candidate .
docker run --rm -d --name igs -p 10000:10000 --memory=512m --cpus=0.1 igs-final-candidate
curl.exe -s http://127.0.0.1:10000/health
docker exec igs id -u          # expect a non-zero user id
docker exec igs which mafft
docker exec igs ls -a /app     # expect no .env
docker stats --no-stream igs   # memory
docker stop igs                # clean shutdown
```

Then run the four homepage examples and download the CSV, workbook, and PDF in a browser at http://127.0.0.1:10000.

## 18. Performance measurements

Local Windows, full CPU, one process per workload (audit runner, `performance_results.csv`); constrained container measurements are blocked (§16):

| Workload | Total (s) | Longitudinal (s) | Export (s) | Peak memory (MB) |
|---|---|---|---|---|
| Trace (combined) | 20.7 | 4.3 | 0.9 | 250 |
| Integrated example | 13.7 | 1.2 | 0.9 | 239 |
| Longitudinal example | 26.6 | 20.4 | 1.1 | 258 |
| H5N1 individual | 3.4 | — | 0.3 | 146 |
| Fontenele | 22.5 | 5.7 | 5.7 | 344 |
| Fontenele + GenBank | 24.7 | 5.5 | 7.5 | 369 |

Repeated runs: the browser tests ran five analyses in the local server (restarted once, for a template change) without failure. These are not Render measurements: the free instance has 0.1 CPU, so the longitudinal example may take several minutes there; the audit's earlier Render staging peak (302 MB for Fontenele under a 512 MB imitation) was for an older version.

## 19. Remaining prerequisites

1. Enable WSL2 (administrator PowerShell: `wsl.exe --install --no-distribution`; virtualization on in BIOS/UEFI; restart), start Docker Desktop, then run §17.
2. Authorize pushing `fix/final-release-remediation` and moving `render-staging` to it (§21).
3. A human usability review (`FINAL_DEMONSTRATION_CHECKLIST.md`).
4. Optional: authorize one bounded paid Claude test (§22).

## 20. Remaining limitations

Experimental mutation grouping (off by default, synthetic validation only); detection-only tables support descriptive results only; common-slope model limits (§8); missing coverage leaves unreported variants unknown; cross-source validation is synthetic only; no permanent storage or accounts; not suitable for confidential clinical data and no HIPAA claim; no validated early-warning performance; no established relationship between VAF and prevalence; low longitudinal power with few dates; real Claude inference unverified; Render memory not measured for this version.

## 21. Staging plan and rollback

- **Current state (from `git fetch`):** staging branch `render-staging` = `8690561` (service `pathogen-clustering-2.onrender.com` per `RENDER_HOSTED_VALIDATION_REPORT.md`); production branch `sprint4-integration` = `6e122ff` (stated by you earlier); `main` = `eb72013`. Production is not a target.
- **Files for GitHub:** 52 tracked files changed plus new tests, validation script, docs, screenshots, and simulation outputs (about 0.6 MB). Scanned: no API-key pattern, no `.env`, no private data, no uploads, no home-directory paths. `.env`, `.claude/`, `demo_files/`, and audit run folders are ignored.
- **Staging environment:** keep `AI_ENRICHMENT_ENABLED=false`; leave `AI_ACCESS_CODE` unset.
- **When you authorize:** push the branch; move `render-staging` to the release commit with a normal (non-force) push only if it is a descendant (it is: `8690561` is an ancestor of `1c42a88`); watch the Render deploy log; record the deploy ID; confirm the served commit (for example the new "Criteria used" line and the security headers); run `validation/hosted_smoke_test.py` and the ten checks in `FINAL_RELEASE_CHECKLIST.md` §C; read memory from Render Metrics or state that it is inaccessible.
- **Rollback:** in Render, redeploy the previous deploy of `8690561` (Manual Deploy → select the earlier commit), or push `8690561` back to `render-staging` with your approval. Production is unaffected throughout.

## 22. Optional paid-Claude test procedure (not run)

1. Without revealing values, check: `ANTHROPIC_API_KEY` present (yes/no), `AI_ENRICHMENT_ENABLED`, `ANTHROPIC_MODEL` (default `claude-opus-5-5`), `AI_ACCESS_CODE` set, `AI_MAX_COST_USD_PER_RUN`.
2. Run the free discovery for MN908947.3 (Demonstration E) and confirm that at least one passage is eligible; if none is, stop (eligibility is never bypassed).
3. Read the shown cost estimate (the exact token count needs authorization) and confirm it is below the per-run limit.
4. With your explicit approval, start one batch with one article.
5. Verify: execution status "Performed", the parsed response, quotation verification, the evidence score, the recorded cost, approval behaviour, and metadata provenance in `canonical_samples.csv`/literature downloads. A no-change result is a valid outcome.

## 23. Exact instructions for your final manual review

`FINAL_DEMONSTRATION_CHECKLIST.md` → "Your manual review" (8 steps, including drag-and-drop, which could not be automated), then `FINAL_RELEASE_CHECKLIST.md` §B–§E.
