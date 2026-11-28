# Publication-based metadata review: current behaviour (November 27, 2026)

This document describes the publication review as it works in the final release candidate. It supersedes the descriptions of current functionality in `SPRINT4_AI_NLP_INTEGRATION_REPORT.md`, which is kept as the historical development record (audit finding F-37). Where the two disagree, this document and the code are correct.

## What it does

It searches publications linked to the uploaded samples for missing or more precise **collection dates and collection places**. It never changes a genetic, read-count, or frequency value, and the genomic analysis never depends on it. Nothing changes until a person approves a proposal.

## Steps and execution states

1. **Find publications (free, no AI).** NCBI E-utilities and PubTator3 link accessions to PubMed articles and retrieve open text. A publication is eligible for a sample only if it was not published before the sample was collected and, for a study-level link, the article text names the sample (`literature/chronology.py`, `literature/discovery.py`).
2. **Review passages.** Only eligible passages are sent to a model. The page always says which of these applies:
   - *Not performed*: no review has run;
   - *Offline demonstration (no AI call)*: the bundled synthetic example, with fixed fixture answers;
   - *Performed*: a real Claude request was made (only when enabled and authorized, below).
3. **Verify and approve.** Each proposal shows its quotation, the evidence-support score, whether it **can be approved**, and the reviewer's decision, as separate items.
4. **Apply.** Approved values are used in the analysis (before the analysis, or after the results with "Revisit metadata enrichment"); date and distance screening is recalculated, and before/after screening is shown.

## Prompt and model

- Prompt contract `literature-extraction-v2` (`literature/schema.py`): extraction of sample-collection metadata only; no article summaries or epidemiological trends.
- Default model `claude-opus-5-5` (`ANTHROPIC_MODEL` overrides it); cost limits `AI_MAX_COST_USD_PER_RUN` (default $1.00) and `AI_MAX_COST_USD_PER_DAY` (default $3.00). The cost estimate is shown and must be approved before any paid request.

## Evidence-support score (0–100)

A documented checklist, **not a probability** (`literature/evidence_score.py`): sample–publication association (30), value tied to this sample (25), quotation verified (20), collection-date compatibility (10), consistency with the original metadata (10), corroboration (5). Bands: High ≥ 80, Moderate 60–79, Low 40–59, Very low < 40; any contradicting component makes the band "Contradicted". The score never decides anything: approval eligibility comes only from the hard checks (quotation verified in the cited passage, sample named, collection place, publication not before collection, no contradiction).

## Geographic level

The level parsed from the proposed value caps the level the model claims (audit F-07): "Arizona" can never be "City or town". State-, province-, county-, and country-level values are too coarse for the kilometre screen and are never placed at a centroid for it (F-06).

## Approval safeguards and metadata preservation

- Only the approved field changes. Approving, for example, a specimen type leaves the provided place name, coordinates, and date untouched (F-01).
- Every approved value keeps its original value, evidence (article and passage), approval status, geographic precision, and whether the analysis used it: in `literature_*` downloads and, for pooled samples, in `canonical_samples.csv` (`Approved_Metadata_Changes`, `Publication_Evidence`, `Approval_Status`, `Used_In_This_Analysis`; F-23).
- An article whose text could not be retrieved is "Not reviewed", never "reviewed, no change" (F-09).

## Paid-request authorization

- `AI_ENRICHMENT_ENABLED` must be `true` and `ANTHROPIC_API_KEY` must be set in the server environment (never in Git or chat).
- A paid request (and the exact token count) needs the access code `AI_ACCESS_CODE`, or a request made on the server computer itself. A request that carries a proxy forwarding header, or any request on Render (`RENDER` set) or in the Docker image (`TRUST_LOOPBACK=false`), is never treated as "the server computer" (final release, §5.2). Unauthorized visitors see an approximate estimate only (F-08).
- The workflow token is never placed in a URL: forms post it, and the progress page reads it from an HttpOnly, SameSite=Strict cookie limited to `/literature` (F-33).

## Not verified

No real Claude request has been made during the audit or the release remediation. A tightly bounded, separately authorized test procedure is in `docs/FINAL_RELEASE_REPORT.md` §22.

What was verified on hosted staging (November 27–28, 2026) is the free discovery (NCBI and PubTator, no AI) and the offline demonstration (no network, no AI). These show that the discovery and approval workflow works; they do not show that real Claude extraction works. Since November 28, `AI_ENRICHMENT_ENABLED=false` on the staging service, so staging cannot make a paid request.
