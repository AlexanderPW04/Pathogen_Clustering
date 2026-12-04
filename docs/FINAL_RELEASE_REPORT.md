# Final release report — Integrated Genomic Surveillance

Date: November 27, 2026. Instructions: `goal18.txt`. Evidence: `FINAL_RELEASE_PROGRESS.md`, `FINAL_SYSTEM_AUDIT_FINDINGS.md` §5, the tests, and the validation outputs named below. "Verified" means observed in this task; anything else says so.

## Verdict

**Current verdict (November 28, 2026): READY FOR MANUAL REVIEW ON STAGING** (§26). The required local checks (full audit 151/151 PASS; 869 tests, 868 passed, 1 optional skip) and hosted checks on the deployed commit `421f392` passed. Not verified: real Claude inference, hosted memory (free plan), and a human usability test. F-43 is open for your decision.

Earlier verdict (November 27): CONDITIONAL PASS — REMAINING VALIDATION PREREQUISITES DOCUMENTED. Every local acceptance criterion is met (`FINAL_RELEASE_CHECKLIST.md` §A).

**Update after the authorized staging deployment (§24).** The release candidate was deployed to Render staging, which verified the Linux Docker build and startup and every hosted workflow except one: the built-in **longitudinal example cannot finish on the free instance** (new finding F-42), because the mixed-model bootstrap bands take longer than the free plan allows and the instance is shut down. The verdict therefore stays **CONDITIONAL PASS**. F-42 is now fixed with a time limit for those bands (§25, your option 1) and verified on staging: the example finishes in 186.5 s. The remaining gaps are hosted memory, a human usability review, real Claude inference, and the AI setting on staging. Also not verified: hosted memory (Render's free plan does not show it), a human usability review, and real Claude inference. A local Docker run is still blocked by WSL2, but the Render build covers the Linux build.

## 1. Starting commit

`1c42a88` on `audit/final-system-validation` (the audit and its repairs; pushed to `origin` earlier today with your approval). Starting suite: 812 tests, OK, 13 skipped (real-data folders not set).

## 2. Recovery checkpoint

`backup/post-audit-validated` → `1c42a88`. Work branch `fix/final-release-remediation`. Every earlier branch is unchanged; nothing was reset, rebased, or force-pushed. Restore: `git switch -c restore backup/post-audit-validated`.

## 3. Final candidate commit

Historical (November 27): the local commit `44151f4` on `fix/final-release-remediation`, not pushed at the time. Current candidate and deployed commit: §26.

## 4. Status of every previously open finding

All 20 open findings and the common-slope limitation have a status; none is an unresolved blocker. Full table with changes and tests: `FINAL_SYSTEM_AUDIT_FINDINGS.md` §5.

| Status | Findings |
|---|---|
| Resolved and tested | F-05, F-16, F-17, F-18, F-19, F-20, F-21, F-22, F-23, F-24, F-25, F-26, F-27, F-28, F-30, F-31, F-33 (dependency item mitigated), F-38, and new F-40, F-41 |
| Resolved (documentation and wording reviewed) | F-32, F-37 |
| Mitigated and documented | Common-slope limitation (direction withheld when sites differ; undetected heterogeneity remains) |
| Accepted architectural limitation | F-39 (no accounts or permanent storage). Note added 2026-12-03: this held for the release candidate; later work added optional saved studies with accounts (`docs/PERSISTENT_STUDIES.md`). One-off analyses still have no account or storage. |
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

Status on November 28: item 2 is done (the branch was pushed and staging deployed with your approval; §24–§26). Items 1, 3, and 4 remain.

1. Enable WSL2 (administrator PowerShell: `wsl.exe --install --no-distribution`; virtualization on in BIOS/UEFI; restart), start Docker Desktop, then run §17.
2. Authorize pushing `fix/final-release-remediation` and moving `render-staging` to it (§21).
3. A human usability review (`FINAL_DEMONSTRATION_CHECKLIST.md`).
4. Optional: authorize one bounded paid Claude test (§22).

## 20. Remaining limitations

Experimental mutation grouping (off by default, synthetic validation only); detection-only tables support descriptive results only; common-slope model limits (§8); missing coverage leaves unreported variants unknown; cross-source validation is synthetic only; no permanent storage or accounts; not suitable for confidential clinical data and no HIPAA claim; no validated early-warning performance; no established relationship between VAF and prevalence; low longitudinal power with few dates; real Claude inference unverified; Render memory not measured for this version.

## 21. Staging plan and rollback

Historical plan (November 27). It named the wrong branch: the staging service builds `sprint5-finalization`, not `render-staging` (found during §24). The current deployment record and rollback target are in §26.

- **State at the time (from `git fetch`):** staging branch `render-staging` = `8690561` (service `pathogen-clustering-2.onrender.com` per `RENDER_HOSTED_VALIDATION_REPORT.md`); production branch `sprint4-integration` = `6e122ff` (stated by you earlier); `main` = `eb72013`. Production is not a target.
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

## 24. Hosted staging validation (authorized, November 27, 2026)

**What was deployed.** The Render staging service `Pathogen_Clustering-2` (`pathogen-clustering-2.onrender.com`) deploys the branch `sprint5-finalization`, not `render-staging` as recorded earlier, so the first push to `render-staging` (`8690561` → `44151f4`) deployed nothing. With your approval, `sprint5-finalization` was fast-forwarded `f4521ca` → `44151f4`. Render auto-deployed it: deploy `dep-dc55lga9lscs73f3tmag`, "Deploy succeeded | Live", 1 min 17 s, source `44151f4`, live at 9:39 PM MST. Production (project "sprint4") was not opened or changed. `render-staging` also points at `44151f4`; no service uses it.

**Linux Docker build (Render's builder).** pip installed the requirements on Linux (SciPy 1.17.1, statsmodels 0.14.6, Flask 3.1.3, Werkzeug 3.1.9, Jinja2 3.1.6, requests 2.34.2, urllib3 2.8.0, gunicorn 23.0.0; `anthropic` 2.14.0, newer than the 2.3.0 tested locally, with AI disabled); the image added the non-root `appuser`; Gunicorn 23.0.0 started one gthread worker on port 10000. MAFFT works (individual-sequence scenarios ran). The new version was confirmed as served: `Content-Security-Policy` with a nonce, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, HSTS over HTTPS, the new upload notice, and the "Criteria used" line.

**Hosted results** (`validation/hosted_smoke_test.py` plus extra scenarios; one request at a time except the busy check):

| Check | Result |
|---|---|
| `/health`, homepage, system status | 200 |
| Individual example | 200, 12.7 s, 17 downloads OK |
| NCBI H5N1 (10 records) | 200, 14.0 s, 17 downloads OK |
| Integrated example | 200, 86.7 s, 82 downloads OK |
| Fontenele + reference + GenBank | 200, 260.7 s, 69 downloads OK; VAF, intervals, QC, annotation, and author-label comparison identical to the local release run; 28 fitted, none supported; count-model slopes and adjusted p equal to about 10⁻¹⁴; mixed-model values differ by at most 2.5 × 10⁻⁵ on 3 models (optimizer tolerance between Windows and Linux) |
| Fontenele workbook alone | 200, 259.0 s |
| Synthetic audit dataset (six files) | 200, 87 downloads; 2 shared, 1 individual only, 1 pooled only, 1 incomparable; 9 related pairs; criteria line shown |
| Formula-injection table | 200, 53 downloads |
| Unsupported inputs | FASTQ refused with a clear message; 1.6 million-cell sheet refused (limit 1.5 million); upload over 10 MB → 413 with the files message; health still 200 |
| Two analyses at once | second request told "Another analysis is running… your files are still here" |
| Free discovery, H5N1 | 200, 7.4 s |
| Free discovery, MN908947.3 | 1 publication found, PMID 32015508; "published 2020; samples collected December 2019"; no AI call |
| Offline publication review (browser) | token-free `/literature/session` with an HttpOnly cookie; "Offline demonstration (no AI call)"; 7 approvable proposals, scores such as "High — 98/100"; "Approve all" and apply → "Seven changes applied"; no console errors under the CSP |
| Repeated analyses | nine completed analyses in sequence on one instance without a restart (before the longitudinal attempts) |
| **Longitudinal example** | **Did not complete (F-42).** First request: no answer within 300 s (client limit) and still running more than 8 minutes later (the busy message appeared on four retries). Second request: no answer within 25 minutes; the Render log then shows `Handling signal: term … Worker exiting … Shutting down: Master` at 05:29:45 UTC, and the next visit showed "Application loading" (the instance had been stopped). No out-of-memory event is listed. |
| AI configuration | The staging status page reports "Configured — Live requests allowed after explicit approval; model claude-opus-5-5, limit $1.00 per run": the Render environment sets `AI_ENRICHMENT_ENABLED=true` and an API key, overriding the image default (`false`). The plan required it off. No paid request was made: the offline review uses fixture answers and discovery never calls Claude. On Render, this version allows a paid request only with `AI_ACCESS_CODE`. Your step: turn it off in Render or confirm. |
| Hosted memory and CPU | **Not measurable:** Render's free plan shows "Upgrade to any paid compute plan to view application metrics like memory and CPU usage". The page lists the limits: 512 MB and 0.15 CPU. No out-of-memory event appears in Events. |

### F-42 (P1, hosted): the longitudinal example cannot complete on the free instance

**Cause (measured locally).** A profile of the example (`run_integrated_analysis`, one thread) shows the longitudinal step is dominated by `longitudinal.bootstrap_mean_band`: about 1,000 mixed-model refits (5 mutations × 200 bootstrap rounds), about 36 of 46 profiled seconds. These bands are a display supplement for the mixed-effects model; the change categories, slopes, intervals, and BH-adjusted p-values come from the count model and do not use them. At 0.15 CPU the run took over 25 minutes, and Render stopped the instance (SIGTERM; most likely the free plan's spin-down after a period without new requests, which an in-progress request does not seem to prevent).

**Decision (November 28): option 1, implemented in §25.** Options considered:
1. **Time-bounded bootstrap on the hosted server (recommended):** keep the count model, the mixed model, and its analytic interval; compute bootstrap bands only within a time budget set in the Render/Docker environment (for example 60 s); any band not computed is labelled "not computed on this server (time limit); the trend result is unaffected; run locally for the band". Local and command-line runs keep all bands.
2. **Bands on request:** a "Compute confidence bands" setting, off on the hosted server.
3. **Leave as is and document** that the longitudinal example must be run locally (the hosted demonstration would then skip Demonstration D).

## 25. F-42 fix: time limit for the longitudinal bootstrap bands (November 28, 2026)

**Your decision:** option 1, a time-bounded bootstrap on the hosted server.

**What changed.**
- `genomics/longitudinal.py`: `bootstrap_mean_band(..., deadline=None)` checks the clock before each resample and raises `BandTimeLimit` when the deadline has passed. A stopped band is discarded, never drawn from fewer resamples, so every band that is drawn is identical to the one computed without a limit (same 200 resamples, same seed).
- `genomics/longitudinal_analysis.py`: `LONGITUDINAL_BAND_SECONDS` (`band_time_limit()`) is the total time allowed for all bands of one analysis. Unset, blank, negative, or non-numeric means no limit (local computer, command line). The pooled summary records `bands_time_limited`, and a longitudinal note says how many bands were not computed.
- `genomics/longitudinal_figures.py`: the chart caption of an unfinished band says that the mixed-effects mean and its band were not computed on this server (time limit) and that the slope, interval, adjusted p-value, and category are unaffected; the chart then shows the count-model site trajectories with their confidence bands, without the mixed-effects line.
- `Dockerfile`: `LONGITUDINAL_BAND_SECONDS=60`. Render can override it in the service environment.

**What did not change.** Count model, mixed model, slopes, confidence intervals, BH-adjusted p-values, change categories, and every table: the test compares `longitudinal_model_results.csv` with and without the limit (identical).

**Measured locally (one numerical thread).**

| Run of the longitudinal example | Total | Bands |
|---|---|---|
| No limit | 31.3 s | 5 drawn (3.4, 8.0, 3.6, 2.1, 6.0 s) |
| Bands skipped entirely | 8.4 s | — |
| `LONGITUDINAL_BAND_SECONDS=5` | 13.0 s | 1 drawn, 4 labelled |

The hosted run time is not yet measured. The extra time from bands is at most the limit plus one model refit.

**Tests.** `BandTimeLimitTest` (4): distant deadline gives the identical band; passed deadline gives no band; environment parsing; end-to-end run with a zero limit (all charts labelled, model table identical). Full suite: 863 tests, OK (14 skipped: the 13 real-data folders not set in this shell, and one platform skip).

**Then still to do (done later the same day, below).** Commit, push, and fast-forward `sprint5-finalization` to deploy staging, then run the longitudinal example on staging and record its time and how many bands were drawn.

Note: the setting rules in this section were tightened in §26 (an invalid value now skips the bands instead of meaning no limit).

**Hosted re-check (authorized; November 28, 2026).** With your approval `fix/final-release-remediation` was pushed and `sprint5-finalization` fast-forwarded `44151f4` → `f330071`; Render auto-deployed it (deploy `dep-dc594dojo6nc73chtrpg`, "Deployed"; production untouched).

| Longitudinal example on staging | Result |
|---|---|
| First request | 502 after 2.5 s, during the deploy's instance swap (the log shows the old instance receiving `Handling signal: term` as the service went live); not an application error |
| Retry | **200 in 186.5 s** (was: no answer after 25 minutes); 67 downloads, all 200; results panel complete (5 modeled, 1 increasing, 1 decreasing, 1 "site trajectories differ") |
| Bands | 1 drawn, 4 labelled "not computed on this server (time limit of 60 s for all bands)"; the longitudinal note gives the count |
| Count model vs local run | identical (slopes, intervals, adjusted p-values, categories) |
| Mixed model vs local run | identical for 4 of 5 mutations; for `SYNLONG.1:260:A>C` Linux accepts the random-slope fit while Windows declares it singular and uses random intercept only (mixed slope 0.127 vs 0.119). Recorded as F-43; not caused by the band limit, which runs after the models |

F-42 is therefore **resolved and verified on staging**.

### F-43 (P3): the mixed model's random-slope boundary decision can differ between platforms

The mixed model is a supplementary analysis; categories and the reported slope come from the count model. For one example mutation the random-slope variance lies near zero, and the singular/boundary check gives different answers on Windows and Linux (different optimizer paths in statsmodels). Not changed: the decision rule is a scientific threshold, and changing it needs your decision. Possible follow-up: a documented tolerance for the boundary check, tested on both platforms.

## 26. Release completion pass (November 28, 2026)

Authorized in this task: finish the band fix, repair concrete failures, update the documents, commit, push, deploy to the existing staging service, and run the local and staging checks. Not done, as instructed: production, `main`, a hosting upgrade, paid Claude requests, new scientific models or thresholds.

### 26.1 What was found at the start

Observed, not inferred: the full suite had finished (863 tests, OK, 14 skipped, F-42 code); the audit with the datasets had finished (150/150 PASS); the hosted re-check of `f330071` had finished (200 in 186.5 s). No job was still running. Recovery checkpoint: branch `backup/pre-band-hardening-20261128` and tag `checkpoint/pre-band-hardening-20261128` → `76061c1`.

### 26.2 Changes

| Change | Files | Why |
|---|---|---|
| A set but invalid `LONGITUDINAL_BAND_SECONDS` (negative, text, NaN, infinite) skips the optional bands and says so; blank or unset still means no limit | `genomics/longitudinal_analysis.py` (`band_time_limit` returns `(seconds, invalid)`) | Before, an invalid hosted value meant unlimited work |
| Caption: "The optional mixed-model confidence band (and its mean line) was not computed within this server's time limit (60 s shared by all bands of this analysis). The fitted trend results are unchanged; a local run without the limit computes the band." A separate caption for an invalid setting; the "more than 10% of refits failed" caption is unchanged | `genomics/longitudinal_figures.py` | Plain wording; a time-limited omission is distinct from a failed fit and never reads as "no change" or weak evidence |
| Legend: the count-model entries appear only when their curves are drawn and the shading is "95% confidence band (count model)"; the mixed-model entry only when drawn (unchanged) | `genomics/longitudinal_figures.py` | The legend must not claim an absent curve |
| The band note is the first longitudinal note: shown on the page, printed in the PDF longitudinal section, and written as the first line of "Limitations recorded during the analysis" on the workbook's Summary sheet | `genomics/longitudinal_analysis.py`, `genomics/report_exports.py` | The staging check of `a20b194` showed that the workbook never received longitudinal notes; fixed in `421f392` |
| Tests: `BandTimeLimitTest` 4 → 10 (a deadline reached partway discards the band; invalid settings; workbook; full PDF build; the web run releases the one-analysis slot) | `tests/test_final_release_remediation.py` | |
| Documents reconciled (§26.6) | README, methods, demonstration checklist, publication-enrichment, this report, checklist, findings, progress | |

Unchanged on purpose: the bootstrap (200 site resamples, seed 461, at most 10% failed refits), the count model, the mixed model, eligibility, BH families, categories, findings, and every threshold.

**How the limit is enforced.** The deadline is checked before each bootstrap refit (cooperative), so a refit that has already started can end after the budget; it is not a strict wall-clock guarantee. The bootstrap runs inside the analysis request, not in a background thread, so when the budget is used up the remaining bands are skipped at once, the analysis finishes, and the one-analysis slot is released in a `finally` block. Nothing keeps computing afterwards. If a visitor closes the browser, the server still finishes that analysis (with its bounded bands) and then releases the slot. The budget covers only the bands, not the analysis.

### 26.3 Local validation

| Check | Result |
|---|---|
| Full audit runner `--full --offline` with real MAFFT (v7.526) and every published dataset configured (working tree of `a20b194`) | **151/151 PASS**, 0 FAIL, 0 WARN, 0 UNAVAILABLE; inner suite 867 tests: 866 passed, 1 skipped. Reviewed copies: `validation/final_release_results/` |
| Full suite on the final commit `421f392` (`python -m unittest discover -s tests`, same environment) | **869 tests, OK: 868 passed, 0 failed, 1 skipped** |
| The one skip | `test_optional_real_ncbi_data`: needs NCBI `sequences.fasta`/`sequences.csv` in the project folder (the audit's H5N1 checks use the same data through `AUDIT_H5N1_*` and passed) |
| Affected modules after the workbook fix (`test_final_release_remediation`, `test_audit_p1_repairs`, `test_final_polish_annotation`, `test_final_polish_feedback`, `test_phase4a_web`, `test_longitudinal`) | 126 tests, OK |

**Real longitudinal example, local (Windows, one numerical thread):**

| `LONGITUDINAL_BAND_SECONDS` | Time | Bands |
|---|---|---|
| unset (no limit) | 32.2 s | 5 drawn |
| 60 | 29.8 s | 5 drawn |
| 0 | 8.8 s | 0 drawn, 5 labelled |
| `abc` (invalid) | 8.6 s | 0 drawn, 5 labelled "setting is invalid" |
| unset, at `44151f4` (before F-42) | 29.2 s | 5 drawn |

`longitudinal_model_results.csv` (estimates, intervals, raw and adjusted p-values, test-family sizes, categories, mixed-model columns), `longitudinal_observations.csv`, `longitudinal_trajectories.csv`, `longitudinal_model_diagnostics.csv`, and the connected findings are identical across all five runs; the no-limit bands are identical to `44151f4`'s. The only intended differences are the band status, captions, legend, and notes. Individual, pooled, and combined workflows: audit groups I, S, W and the regression suite (all PASS).

### 26.4 Deployment

- **Render service verified in the dashboard:** `Pathogen_Clustering-2` (`srv-dbt9p3u7bikc73dfsn50`), builds `sprint5-finalization` from `AlexanderPW04/Pathogen_Clustering`, auto-deploy on commit, free plan. Environment: `AI_ENRICHMENT_ENABLED`, `ANTHROPIC_API_KEY`, `GEONAMES_USERNAME` only (no band override, so the Dockerfile's 60 s applies; no `AI_ACCESS_CODE`).
- **AI setting:** `AI_ENRICHMENT_ENABLED` changed `true` → `false` (authorized). The key was not shown, copied, or removed; GeoNames still reports "Operational", so the untouched values were kept. Render redeployed `f330071` (`dep-dc5couh7lnhs73bh9flg`, succeeded); staging diagnostics now say "AI enrichment is off … No paid requests are possible".
- **Rollback target:** `f330071` (deploy `dep-dc5couh7lnhs73bh9flg`, AI off). In Render: Manual Deploy → that commit; or, with your approval, a normal push of an earlier commit.
- **Pushes (normal fast-forwards, no force):** `sprint5-finalization` `f330071` → `a20b194` (deploy `dep-dc5d33dbedkc73ejd98g`, succeeded) → `421f392` (deploy `dep-dc5ddhq9lscs73fas920`, "Deploy succeeded | Live", 37.8 s). `main` (`eb72013`) and the production service were not touched.
- **Dependencies:** `requirements.txt` is unchanged since `44151f4`, and Render reused the cached pip layer, so the installed versions are those recorded in §24 (SciPy 1.17.1, statsmodels 0.14.6, Flask 3.1.3, Werkzeug 3.1.9, gunicorn 23.0.0). Served versions seen in the diagnostics: MAFFT v7.505.
- **Effective band budget:** 60 s (Dockerfile; no override), confirmed by the hosted note "time limit of 60 s".

### 26.5 Hosted verification (`421f392` unless stated)

**Longitudinal example** (started once per deploy; no retries were needed):

| | `a20b194` | `421f392` |
|---|---|---|
| Status and time | 200, 185.7 s | 200, 192.2 s |
| Downloads | 67, all 200 | 67, all 200 |
| Bands | 1 drawn, 4 omitted (time limit) | 1 drawn, 4 omitted (time limit) |
| Note on the page | present | present |
| Note in the workbook | **missing** (fixed in `421f392`) | present (Summary sheet) |

Displayed explanation: "4 optional mixed-model confidence band(s) were not computed: this server's time limit of 60 s (LONGITUDINAL_BAND_SECONDS, shared by all bands of this analysis; it does not limit the rest of the analysis) was reached. The fitted trend results (slopes, confidence intervals, adjusted p-values, change categories, and connected findings) are unchanged. …"

**Comparison with the local candidate:** observations, trajectories, and every count-model value (slopes, intervals, p-values, adjusted p-values, categories) are identical within 10⁻⁹; the connected finding is identical. The only difference is F-43 (the supplementary mixed model for `SYNLONG.1:260:A>C`: random slope kept on Linux, intercept only on Windows; mixed slope 0.127 vs 0.119). Results: 40 A>G Increasing, 90 C>T Decreasing, 150 G>A and 260 A>C No supported change, 210 T>C Site trajectories differ.

**Busy state released:** the longitudinal request ended at 06:31:56 (MST); the next analysis (individual example) started at 06:32:20 and ran without a busy message (14.4 s). No request was retried.

**Regression smoke checks** (`validation/hosted_smoke_test.py`, one run, 19.6 minutes; plus the MN908947.3 discovery and offline-review scripts):

| Check | Result |
|---|---|
| Health, homepage | 200, 200 |
| On-demand diagnostics | MAFFT Operational (v7.505); GeoNames Operational; PubTator3 Operational; AI "Disabled" |
| Individual example; H5N1 (10 NCBI records) | 200 in 14.4 s and 15.6 s; 17 downloads each, all 200 |
| Integrated (combined) example | 200 in 89.1 s; 82 downloads, all 200 |
| Fontenele + reference + GenBank; Fontenele alone | 200 in 274.9 s (69 downloads, all 200); 200 in 252.3 s |
| Formula safety; unsupported inputs | 0 formula cells; FASTQ refused, 1.6 M cells refused, 11 MB refused with 413; health 200 afterwards |
| Busy server | the second run was told "Another analysis is running" (11.5 s); the first returned 200 after 262.9 s (the script's results check looks for an old heading, so that page's content was not checked) |
| Free discovery, H5N1 | 10 records searched, 1 publication found and correctly excluded (published 2022, samples collected 2026); no AI call |
| Free discovery, MN908947.3 | PMID 32015508 found; "AI review not performed yet" |
| Offline demonstration | "Offline demonstration (no AI call)"; 7 proposals can be approved; "Seven changes applied"; no paid-analysis button |

**Logs (Render dashboard, last hour):** no traceback, error, worker timeout, or out-of-memory event. Two SIGTERMs: 13:01:48 UTC, about 15 minutes after the last request (consistent with the free plan stopping an idle instance), and 13:28:12 UTC, the old instance being replaced by the `421f392` deploy. Hosted memory: not shown on the free plan; not measured.

### 26.6 Documents reconciled

- `LONGITUDINAL_METHODS_AND_VALIDATION.md`: eligibility rules (E3 repeated measurements; site-slope test), biological observations versus sampling events (the aggregation is a modeling choice, not a replicate claim), the "Site trajectories differ" category, current example values (210 T>C no longer "Increasing"; 49 biological observations and 48 sampling events per mutation), Fontenele current values (28 modeled, 18 newly ineligible, 4 raw p < 0.05, smallest adjusted p 0.34, median rho 0.044; the Sprint 6 values kept as history), and the band budget (values, cooperative enforcement, labels, exports).
- `README.md`: Command Prompt commands (one per line; `set` syntax), the band budget.
- `FINAL_DEMONSTRATION_CHECKLIST.md`: staging facts, Command Prompt lines, what an omitted band looks like and how long the hosted run takes, discovery versus offline demonstration versus real Claude, and the manual review checklist.
- `PUBLICATION_ENRICHMENT_CURRENT.md`: what staging verified, and that AI is off there.
- This report (§3, §19, §21, and §25 marked historical where superseded), the checklist, the findings register (F-42), and the progress log.

### 26.7 Remaining limitations and unverified items

- **Not verified:** real Claude inference (no paid request was made); hosted memory (free plan); a human usability test (all browser checks were automated); drag-and-drop; a local Docker run (WSL2 is not enabled; the Render build covers the Linux build).
- **Open by decision:** F-43 (mixed-model boundary decision differs between platforms for one example mutation; supplementary output only).
- **Scientific limitations (unchanged):** experimental mutation grouping is off by default and validated on synthetic data only; longitudinal safeguards were chosen and validated by simulation; detection-only tables leave non-detections unknown and support descriptive results only; unknown coverage stays unknown, never 0; cross-source validation is synthetic; longitudinal categories describe observed VAF change at the sampled sites, not prevalence or early warning; a non-significant site-slope test does not prove identical site trajectories.
