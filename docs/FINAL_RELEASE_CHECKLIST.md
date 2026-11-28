# Final release checklist

Status key: **Done** (verified here, with evidence in `FINAL_RELEASE_REPORT.md`), **Your step** (needs your action or authorization), **Not done**.

## A. Local release candidate (no deployment)

| Item | Status |
|---|---|
| Recovery checkpoint `backup/post-audit-validated` (`1c42a88`) and work branch `fix/final-release-remediation` | Done |
| No unresolved P0 or P1 findings; every remaining finding has a status | Done (`FINAL_SYSTEM_AUDIT_FINDINGS.md` §5) |
| Frequency units never converted silently (F-20) | Done |
| No invented collection dates (F-05, F-04) | Done |
| No misleading reconstructed read counts (F-16, F-03) | Done |
| No reference-dependent results on a mismatched reference (F-21) | Done |
| Protein consequences correct within scope, including alternative initiation codons (F-17) | Done |
| Longitudinal eligibility and inference safeguards (F-38, F-40, common slope) | Done |
| Individual, pooled, and combined analysis give consistent values | Done (report §10) |
| Full unit-test suite | Done (report §14) |
| Audit runner | Done (report §15) |
| Actual browser interaction and four screen sizes | Done (report §11); drag-and-drop not automatable |
| Security headers, upload budgets, token handling, proxy rule | Done |
| No `.env`, keys, private data, or uploads in Git | Done (report §21) |
| No push, deployment, or paid API request in this task | Done |

## B. Before staging (your steps)

| Item | Status |
|---|---|
| Enable WSL2 so Docker Desktop's engine starts: in an administrator PowerShell, `wsl.exe --install --no-distribution`, make sure virtualization is enabled in the BIOS/UEFI, restart, then start Docker Desktop | Your step |
| `docker build -t igs-final-candidate .` and the container smoke test (`docs/FINAL_RELEASE_REPORT.md` §17) | Not done (blocked by the step above) |
| Constrained run at 512 MB / 0.1 CPU (`docker run --memory=512m --cpus=0.1 ...`) | Not done (blocked) |
| Review the commit and approve pushing `fix/final-release-remediation` | Done (pushed with approval) |
| Deploy to staging | Done: staging deploys `sprint5-finalization`, fast-forwarded to `44151f4`, then `f330071` (F-42 fix), with approval; production untouched |
| Keep `AI_ENRICHMENT_ENABLED=false` on staging | **Not met: staging reports AI "Configured"** (the Render environment enables it and holds a key). Paid requests still need `AI_ACCESS_CODE` on Render. Your step: set `AI_ENRICHMENT_ENABLED=false` in the service's Environment, or confirm you want it on. |

## C. Staging validation (done November 27, 2026 — see report §24)

Deployed `44151f4` (deploy `dep-dc55lga9lscs73f3tmag`). Passed: health, individual, H5N1, integrated, Fontenele, synthetic audit dataset, formula safety, unsupported inputs, busy server, free discovery (H5N1 and MN908947.3), offline review, downloads, repeated analyses, Linux Docker build. **Failed: the longitudinal example (F-42).** Not measurable: hosted memory (free plan).

F-42 fix (report §25): bootstrap bands limited by `LONGITUDINAL_BAND_SECONDS` (60 in the Dockerfile). Done and verified on staging (`f330071`, deploy `dep-dc594dojo6nc73chtrpg`): the longitudinal example finished in 186.5 s, 1 band drawn and 4 labelled; count-model results identical to local. New P3 finding F-43 (mixed-model boundary decision differs on Linux for one mutation).

Original plan:

Health endpoint; individual example; Fontenele pooled analysis; synthetic combined analysis; longitudinal example; free publication discovery (MN908947.3); offline publication review; downloads; a repeated analysis; Render deploy log, deploy ID, and the served commit; memory from Render Metrics (or say it is inaccessible). Script: `validation/hosted_smoke_test.py`. Report §21 has the full plan and the rollback.

## D. Optional paid Claude test (separate authorization)

Procedure in report §22. Not part of this release.

## E. Your manual review

`FINAL_DEMONSTRATION_CHECKLIST.md`, "Your manual review". No human usability test has been done yet.
