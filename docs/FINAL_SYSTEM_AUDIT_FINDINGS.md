# Final system audit: findings register

**Audited commit:** `d8a619a` (branch `audit/final-system-validation`). Repairs are on the same branch; see §3 of `FINAL_SYSTEM_AUDIT_REPORT.md` for the commits.

## How the findings were found

**Who found them.** Five independent read-only audit slices each wrote their scripts to a scratch folder:
- pooled science;
- annotation and population structure;
- publication enrichment;
- security;
- data integrity and individual sequences.

The audit runner (`validation/final_system_audit.py`) and the traced synthetic dataset (`validation/final_audit_data.py`) found the rest.

**Rules for recording a finding:**
- Every finding was reproduced before it was recorded. Findings the slices reported but that could not be reproduced are not listed.
- **Severity** follows the audit brief:
  - P0: incorrect or fabricated results, data corruption, credential exposure, cross-user leakage, unauthorized paid use;
  - P1: wrong method or denominator, missing-data error, failed primary workflow, misleading interpretation, major stability failure;
  - P2: moderate;
  - P3: minor.
- **Regression test** names refer to `tests/test_final_audit_repairs.py`, unless the runner check is named instead.

> **Final release remediation (November 27, 2026).** Every finding that was open after the audit now has a remediation status in §5, with the change, its test, and its effect. The original audit evidence in §1–§4 is unchanged. Two new findings from the release work (F-40, F-41) are added in §5.

## Summary (at the end of the audit)

| Severity | Found | Resolved | Open |
|---|---|---|---|
| P0 | 1 | 1 | 0 |
| P1 | 10 | 10 | 0 |
| P2 | 12 | 4 | 8 |
| P3 | 16 | 4 | 12 |
| **Total** | **39** | **19** | **20** |

**What the open findings are:**
- No open finding is P0 or P1.
- The open P2 items need a methodological or interface decision (§3), or are disclosed limitations with existing mitigations.

## 1. P0 and P1 findings (all resolved)

### F-01 (P0): approving an unrelated field erased a sample's provided coordinates before the analysis

**Where:**
- **Component:** publication enrichment, before-analysis path.
- **Code:** `literature/preanalysis.py`, `write_individual_metadata`.

**Reproduce:** upload two individual sequences with provided coordinates and turn enrichment on. Approve only a descriptive field (Sample_Type) for one of them.

**Expected:** the coordinates are kept, since that field did not change.

**Actual:**
- That sample's Latitude and Longitude were written as blank into the analysis input, so the pair's `Km_Apart` changed from 1.054 to missing.
- The downloaded `literature_enriched_metadata.csv` still showed the original values, and nothing disclosed the loss.

**Root cause:** every row with any approved change had its place and coordinates rewritten. Coordinates whose source was not "Publication", including provided ones, were blanked.

**Repair:**
- Place and coordinates are written only when the approved place or coordinates differ from the original.
- The date is written only when the approved date differs. This also stops a partial date being rewritten as a full date.

**Scientific impact:** geographic screening of the affected pairs was silently lost. Genetic and allele values were unaffected.

**Regression tests:**
- `PreanalysisCoordinatesTest`;
- the slice's end-to-end script now reports `Km_Apart` 1.054 kept, on both the before-analysis and after-results paths.

### F-02 (P1): one failing optional step stopped the whole analysis

**Where:**
- **Component:** pipeline orchestration.
- **Code:** `genomics/integrated_analysis.py`.

**Reproduce:** make the annotation step or one model fit raise an exception (runner scenarios W10 and W11).

**Expected:** the other results are kept and the failure is stated.

**Actual:** the page said "could not be completed" and showed no results at all.

**Root cause:** these steps ran without any guard:
- allele frequency and uncertainty;
- annotation;
- longitudinal monitoring;
- findings;
- the analysis plan.

Model fits were not guarded per mutation either.

**Repair:**
- **Per step:** `run_optional_step` runs each of these steps. On failure it removes that step's partial tables and figures, restores its result entry, adds a "Failed" row to `analysis_status.csv` and adds a note. Every other result stays.
- **Per mutation:** `longitudinal_analysis.safely` turns an unexpected error in one model fit into a "Model estimation failed: …" row, so one mutation's failure never removes another's result.

**Scientific impact:** none on values. Valid results are no longer lost.

**Regression tests:**
- `OptionalStepTest` (3 tests);
- runner W10 and W11.

### F-03 (P1): reconstructed counts were classed as measured read counts

**Where:**
- **Component:** canonical model and report.
- **Code:** `genomics/canonical_model.py`, `measurement_class`.

**Reproduce:** run Fontenele `mmc2.xlsx`, which has frequencies and depths only.

**Actual:**
- All 7,973 rows had `Measurement_Class` = "Read counts and depth", next to `Count_Provenance` = "Reconstructed".
- The report printed "Read counts and depth: 7973".

**Root cause:** the class used the alternative-count column, which also holds reconstructed counts.

**Repair:** reconstructed counts are not treated as measurements. The new class is "Frequency and depth (counts reconstructed, not measured)".

**Scientific impact:** the label only. Values and intervals are unchanged, and intervals were already labelled approximate.

**Regression tests:**
- `MeasurementClassTest`;
- runner R2 (Fontenele: 0 mislabelled).

### F-04 (P1): month/year dates such as "09/2026" got an invented day

**Where:**
- **Component:** individual metadata validation.
- **Code:** `validate_inputs.py`, `partial_date_mask`.

**Expected:** "09/2026" is treated as a partial date, like "2026-09".

**Actual:** it was parsed as 2026-09-01, which produced 9 days apart and a potential cluster.

**Repair:** numeric month/year forms are partial dates. No day is assumed, and the existing warning lists them.

**Regression test:** `CollectionDateTest.test_month_year_is_partial_not_the_first_of_the_month`.

### F-05 (P1): ambiguous day/month dates were read month-first without telling the user

**Where:**
- **Component:** individual metadata validation.
- **Code:** `validate_inputs.py`.

**Actual:** "01/02/2026" and "01/12/2026" were read month-first with no message, and 2-digit years were accepted silently. The pooled parser marks the same values as ambiguous, so the two paths disagreed.

**Repair:**
- The existing reading is kept (month-first, as before), so validation behaviour is not changed silently.
- Every row whose order could be either, or that has a two-digit year, is now listed in a warning that recommends YYYY-MM-DD.
- A column that mixes both orders is still refused, as before.

**Remaining:** the individual and pooled paths still differ (warn here, exclude there). Making them identical is a method decision (§3).

**Regression tests:** `CollectionDateTest` (3 tests).

### F-06 (P1): region-level labels outside the USA passed the strict distance screen

**Where:**
- **Component:** geographic screening.
- **Code:** `geocode_locations.py`, `is_state_only_location`.

**Actual:** without GeoNames, these labels gave strict related pairs through the same-name fallback:
- "Canada: Ontario";
- "Mexico: Jalisco";
- "USA: SD, Minnehaha County".

**Repair:** a new rule, `too_broad_for_name_match`, applies to the same-place-name fallback only (`add_temporal_geographic.py`). For every country, a place name alone no longer establishes the same location when the label is:
- an NCBI "Country: Region" label with no locality;
- a label whose last part is a county, province or similar;
- a bare US state name.

What stays the same:
- Labels with a locality are unchanged ("USA: ND, Fargo", "Tempe, Arizona").
- The existing US rule and the GeoNames lookups are unchanged; a first broader version changed them and failed two existing tests.
- A pair that has coordinates, provided or from GeoNames, still uses the kilometre test, so "Peru: Lima" placed by GeoNames still counts.

**Remaining:** a bare country name of another country ("Canada") is not recognised without a country column or GeoNames. This is documented.

**Regression tests:** `CoarseLocationTest` (4 tests); the existing geocoding and NCBI-location tests still pass.

### F-07 (P1): a model-chosen geographic level could make a state look "more specific"

**Where:**
- **Component:** publication enrichment.
- **Code:** `literature/geography.py`, `compare_location`.

**Actual:** the value "Arizona", labelled "City or town" by the model, was "More specific than original" ("USA: Arizona"), approvable, and then passed screening.

**Repair:**
- The level parsed from the value caps the level the model claims.
- Bare state names are coarse (F-06).

**Regression test:** `CoarseLocationTest.test_model_level_cannot_make_a_state_more_specific`.

### F-08 (P1): any visitor could make the server count tokens with its API key

**Where:**
- **Component:** paid-API safeguards.
- **Code:** `app.py` `/literature/analyze`, `literature_view.prepare`, `literature/workflow.estimate_plan`.

**Actual:** with AI enabled, each POST from a remote address without the access code sent one token-counting request with the server key. That endpoint is free, so nothing was billed, but rate limits were used and the key's validity was revealed.

**Repair:**
- Visitors not allowed to start a paid run see an approximate estimate.
- The exact count is made only for the server computer itself or with the access code.

**Regression test:** `LiteratureSafeguardTest.test_unauthorized_visitor_never_triggers_live_token_counting`; the existing 97 literature tests still pass.

### F-09 (P1): an article whose text was unavailable was reported as reviewed

**Where:**
- **Component:** publication review status.
- **Code:** `literature/review.py`.

**Actual:** the sample showed "Reviewed; no supported improvement", and the stages "Location evidence checked: done" and "No changes supported: done".

**Repair:**
- The sample status is now "Not reviewed: the linked article's text was unavailable".
- The stage is "Location evidence not checked (article text unavailable)".
- These articles are not counted as reviewed.

**Regression test:** `LiteratureSafeguardTest.test_unavailable_text_is_not_counted_as_reviewed`.

### F-10 (P1): a 1.8 KB XLSX file could keep a server thread busy for minutes or hours

**Where:**
- **Component:** upload inspection.
- **Code:** `genomics/excel_tables.py`.

**Cause:** the workbook claims the dimension `A1:XFD1048576` but holds 2 rows. openpyxl's read-only mode padded every row to 16,384 cells, and blank rows never counted against the size limit.

**Repair:**
- A claimed dimension larger than the cell limit is ignored (`reset_dimensions`). Normal workbooks are read exactly as before; a first version that always ignored it changed how cells beyond the header were read, and two existing tests caught that.
- Every scanned row counts toward the limit.

**Regression tests:**
- `HostileWorkbookTest.test_claimed_dimension_is_ignored`: under 10 s, correct single row;
- runner X7.

### F-11 (P1): a 656 KB XLSX file could add 330–660 MB of memory

**Where:**
- **Component:** upload inspection and legacy pages.
- **Code:** `genomics/excel_tables.py`, plus three `pd.read_excel` call sites (`pooled_observations.py`, `validate_inputs.py`, `environmental_analysis.py`).

**Cause:** openpyxl loads the whole shared-strings part as soon as the workbook opens.

**Repair:** `check_workbook_archive` reads part sizes from the zip directory before anything is decompressed. It refuses a workbook over:
- 200 MB in total, or
- 32 MB of shared strings.

**Regression tests:**
- `HostileWorkbookTest.test_huge_shared_strings_are_refused_before_opening`;
- runner X8.

## 2. P2 findings

| ID | Component and location | Finding | Status |
|---|---|---|---|
| F-12 | Annotation, `genomics/genome_annotation.py` `new_cds` | A coding region without `protein_id` was treated as noncoding in the summary. The gene and amino-acid change disappeared from the summaries, evidence table, models and charts, and the shared-codon check keyed on an empty identity. | **Resolved:** a stable generated identity (`gene:start-end(strand)`). Tests: `AnnotationIdentityTest`, runner I8. |
| F-13 | Enrichment downloads, `literature/workflow.py` `downloads` | Literature CSVs were not formula-escaped. | **Resolved:** `safe_csv`. Test: `test_literature_csv_downloads_escape_formulas`. |
| F-14 | Figures, `genomics/figures.py` | A `$` in a sample or site name started matplotlib math formatting, and most figures were not drawn. | **Resolved:** `text.parse_math = False`. Tests: `FigureTextTest`, runner X5. |
| F-15 | Test isolation, `literature/config.py` `load_env_file` | The `.env` path was bound when the function was defined, so tests that patched it still read a developer's `.env` into the test process. No request was made. | **Resolved:** the path is looked up at call time. Test: `test_patched_env_file_is_honoured`. |
| F-16 | Count reconstruction, `genomics/variant_evidence.py` | Fixed-decimal frequencies at high depth ("0.0012" at depth 100,000) can be reconstructed to a wrong "unique" count (120 instead of 123). | **Open:** needs a precision-detection decision. The counts are labelled reconstructed, and the intervals still contained the true values. |
| F-17 | Annotation, `genomics/snv_consequences.py` | A change of codon 1 into another start codon of the CDS's genetic code is always "Start lost". | **Open (documented limitation since the final-polish report):** the method decision is how to report alternative initiation. Recommendation: "Start retained (alternative start codon; initiation efficiency not predicted)". |
| F-18 | Review vs run, `genomics/input_inspection.py` | Review says ready for some individual-metadata errors that the run then refuses: invalid date, latitude 95, segment conflict, duplicates. | **Open:** the files are kept and the review page reappears with the error. |
| F-19 | Pooled metadata, `genomics/pooled_observations.py` | Genome coverage from metadata that conflicts with the base-count value is overwritten without notice. | **Open.** |
| F-20 | Column mapping, `genomics/column_detection.py` | A "Frequency (%)" column with values ≤ 1 is read as fractions without a warning. | **Open.** |
| F-21 | QC, `genomics/quality_control.py` | On a reference with status "Verified mismatch" (for example 0-based positions), records that match by chance are kept. Review shows a warning. | **Open:** needs a decision (exclude all, or require confirmation). |
| F-22 | File reading, `genomics/file_formats.py` | Duplicate header names are renamed (`.1`) and the second column is ignored silently. | **Open.** |
| F-23 | Provenance, `genomics/canonical_model.py` | `canonical_samples.csv` `Metadata_Source` ignores approved publication coordinates. | **Open.** |

## 3. P3 findings

| ID | Finding | Status |
|---|---|---|
| F-24 | Records that pass the Ref-base check are still warned "reference not verified" when the reference status is "partly mismatched" (`variant_evidence.py`). | Open |
| F-25 | `sprint5_overdispersion_sensitivity.csv` contains QC-excluded rows without a QC column. | Open |
| F-26 | Replicate labels: a single-sample specimen is "replicate estimate unusable", and the third library of a specimen is "sample not replicated" (`overdispersion*.py`). | Open |
| F-27 | A supplied alternative count is dropped from the evidence table when depth is missing; the value is still in `pooled_variants_with_qc`. | Open |
| F-28 | `beta_binomial.pmf_all` does not validate p (no application path passes an invalid p). | Open |
| F-29 | The grouping finding said groups were calculated when none were. | **Resolved** (`surveillance_findings.py`) |
| F-30 | km is rounded to 3 decimals before the cutoff comparison (50.0004 passes 50). | Open |
| F-31 | Genome coverage is shown for an individual sequence whose reference mapping failed. | Open |
| F-32 | Documentation and wording: README says "XLSX first sheet" although sheet and header choice exist; the command-line pipeline prints "Potential outbreak clusters" (the website wording is correct). | Open |
| F-33 | Security hardening (none exploitable as tested): see the list after this table. | Open |
| F-34 | Chart titles repeated the gene ("audit_gene audit_gene:P10T"). | **Resolved** (`longitudinal_analysis.py`) |
| F-35 | A single-source mutation's period read "collection dates missing in one source". | **Resolved:** "no dated carrier or reporting sample in one source" |
| F-36 | The analysis-plan stage was "Sequencing Quality" while the page section is "Sequencing Evidence". | **Resolved** |
| F-37 | `SPRINT4_AI_NLP_INTEGRATION_REPORT.md` is out of date: prompt v1 vs v2 in code; "no numerical confidence shown" vs the 0–100 support score; the level rule; "never overwritten" (F-01). | Open |
| F-38 | Longitudinal eligibility counts distinct dates across sites, so two sampling rounds staggered over different days can reach 4 dates. Documented in the methods document; noted for users. | Open (documented) |
| F-39 | Results stay in memory under unguessable bearer links. Anyone with a link can download until it expires (10 min); there are no accounts. | Open (documented; public research data only) |

**F-33 hardening items:**
- the named-field `POST /` has no per-request decompression budget (about 540 MB of temporary disk possible);
- six staged uploads evict the oldest;
- a folder is orphaned after a crash once a file has been saved;
- there are no security headers;
- the literature token appears in a GET URL;
- the 413 message mentions files when a form field was too large;
- the dependency floors allow `gunicorn` 22.0 and `requests` < 2.32.4;
- `LOCAL_MODEL_URL` accepts http.

## 4. Checked and not defects

- **Incompatible references:**
  - The Cross-Source section stays visible but explains that labels are never assumed to be the same genome.
  - It lists the Incomparable and Unresolved counts, and calls nothing Shared (runner W4).
- **Mixed references within one library:** a pooled library that carries a record on another reference label is left out of the population structure only, and is named in the note. Every other analysis keeps it.
- **Wilson intervals for QC-excluded records:** they are calculated, and that is documented (`RESULTS_DASHBOARD_UI_PROGRESS.md`).
- **The Fontenele PCoA:** labelled exploratory (Jaccard), never the paper's method (runner R3).

## 5. Final release remediation status (November 27, 2026)

Branch `fix/final-release-remediation`. Regression tests are in `tests/test_final_release_remediation.py` unless named otherwise. Status categories follow the release brief: *Resolved and tested*, *Mitigated and documented*, *Accepted architectural limitation*, *Deferred research limitation*, *Unresolved release blocker*.

### Status after remediation

| Severity | Found | Resolved and tested | Mitigated and documented | Accepted limitation | Unresolved blocker |
|---|---|---|---|---|---|
| P0 | 1 | 1 | 0 | 0 | 0 |
| P1 | 10 | 10 | 0 | 0 | 0 |
| P2 | 12 | 12 | 0 | 0 | 0 |
| P3 | 16 | 15 | 0 | 1 (F-39) | 0 |
| New in the release work | 4 | 3 | 0 | 1 (F-43) | 0 |
| **Total** | **43** | **41** | **0** | **2** | **0** |

F-33's dependency item and the common-slope limitation (below) are *mitigated and documented* within otherwise resolved items.

### Findings that were open

| ID | Status | What changed | Test |
|---|---|---|---|
| F-05 | Resolved and tested | Individual and pooled dates use one parser (`genomics/collection_dates.py`). Partial dates (2026-03, 09/2026, Mar-2024) stay partial; ambiguous day/month and two-digit-year dates are kept as text and excluded from date-based screening (a column mixing both orders is no longer refused); one "Day/month order" setting applies to every table on the website, and `--date-order` on the command line. Invalid dates still stop the run. | `SharedDatePolicyTest` (4); `CollectionDateTest` and `test_audit_regressions` S2-6 updated |
| F-16 | Resolved and tested | Reconstruction uses the rounding rule the table establishes: "Significant digits (S)" or "Decimal places (D)" when at least 75% of at least 20 values are written at that precision and every value can be reproduced; otherwise each value's own written precision. A count is kept only when exactly one whole number is compatible (exact decimal arithmetic, both interval ends included). The written text, unit, rule, status, and compatible range are exported (`Reported_Frequency_Text`, `Reported_Frequency_Unit`, `Count_Reconstruction`, `Compatible_Alt_Counts`, `Frequency_Rounding_Rule`). Ambiguous records keep only the reported frequency and are left out of count-based intervals and models, with that reason. Fontenele: rule "Significant digits (6)" (86% of 7,973 values); all 7,973 counts unique; unchanged. | `ReconstructionPrecisionTest` (7, exact-fraction comparison); runner S10, R6 |
| F-17 | Resolved and tested | A verified start codon that becomes another initiation codon of the CDS's genetic code is "Start retained (alternative initiation codon)", M1M, "Predicted from the genetic code; initiation efficiency is not established". Fontenele: E 26245 A>T (ATG>TTG) moved from Start lost; 11 Start lost remain. The comparison with the authors' labels says "Agrees on codons (initiation codon read as methionine)". | `InitiationCodonTest` (4: tables 1, 4, 11, minus strand, unsupported code); runner S11; Fontenele web test updated |
| F-18 | Resolved and tested | The review page runs the analysis's own individual-sequence validation (`load_and_validate_inputs`) on the prepared files, so invalid dates, latitude 95, conflicting regions, duplicate accessions, and FASTA/metadata mismatches block Run before it is pressed; uploads and choices are kept. | `ReviewMatchesRunTest` |
| F-19 | Resolved and tested | Supplied and calculated genome coverage are both kept (`Supplied_Genome_Coverage_Percent`, `Calculated_Genome_Coverage_Percent`, `Genome_Coverage_Source`). The calculated value (complete per-position depth; known threshold and denominator) is used for QC and any disagreement is explained; an incomplete table keeps the supplied value and says why. | `CoverageProvenanceTest` (2) |
| F-20 | Resolved and tested | A header that states its unit (`%`, percent, pct; fraction, proportion) sets it and is preselected; a conflicting choice blocks the run; no unit is inferred from the largest value; the unit's source is in the import provenance; percent precision is carried into reconstruction. | `FrequencyUnitTest` (4, end to end) |
| F-21 | Resolved and tested | A reference label verified as mismatched excludes all its records (including chance matches) from analyses, annotation, comparison, trends, and models in every QC mode (`QC_Reference_Compatibility`), with a note on how to correct it. Other labels are unaffected; rerunning with the corrected numbering restores them. | `MismatchedReferenceTest` (2) |
| F-22 | Resolved and tested | Every copy of a repeated header keeps its column number ("AF (column 5)", "AF (column 7)") in CSV, TSV, and XLSX; the website asks which one to use; the command-line loaders refuse repeated needed headers with a clear message. | `DuplicateHeaderTest` (2); `test_excel_import` updated |
| F-23 | Resolved and tested | `canonical_samples.csv` records `Approved_Metadata_Changes` (field: original -> approved), `Publication_Evidence`, `Approval_Status`, `Used_In_This_Analysis`, and a sample-specific `Metadata_Source`. The F-01 tests pass unchanged. | `ApprovedMetadataProvenanceTest`; `PreanalysisCoordinatesTest` |
| F-24 | Resolved and tested | Record warnings distinguish the reference group's status from the record's own base check. | `MinorFindingsTest.test_f24_…` |
| F-25 | Resolved and tested | The sensitivity table carries `QC_Status`, `Analysis_Included`, and `Sensitivity_Use` ("Diagnostic only (excluded from analyses by QC)"). | `test_f25_…` |
| F-26 | Resolved and tested | Labels follow the specimen's actual structure: single library, more than two libraries, pair not verified, estimate unusable. | `test_f26_…`; `test_sprint5_phase2_web` updated |
| F-27 | Resolved and tested | A supplied alternative count without depth is kept ("Supplied count, no depth"); no VAF is calculated from it and no interval. | `test_f27_…` |
| F-28 | Resolved and tested | `check_probability` validates p in every public beta-binomial function; non-finite counts are refused; p = 0, p = 1, and rho = 0 still work. | `test_f28_…` |
| F-30 | Resolved and tested | Distances are stored at full precision; pages round for display only. 50.0004 km fails a 50 km cutoff. | `test_f30_…` |
| F-31 | Resolved and tested | No reference-coordinate coverage is reported when the mapping was not established. | `test_f31_…` |
| F-32 | Resolved (wording reviewed) | The command line says "Potential clusters (related-sample screening; not confirmed outbreaks)"; the README was rewritten for the release (sheet and header selection, no sprint labels), and the old one moved to `docs/history/`. | review |
| F-33 | Resolved and tested; dependency item mitigated | A shared decompression budget for the named-field POST; eviction explained with recovery steps; application-owned run folders with bounded cleanup; security headers with a nonce-based CSP, `no-store`, `no-referrer`, frame denial, and HSTS only over HTTPS; the literature token no longer appears in URLs (POST forms and an HttpOnly cookie); accurate 413 messages; `LOCAL_MODEL_URL` plain http only for localhost; security floors raised (Flask 3.1.1, Werkzeug 3.1.3, Jinja2 3.1.6, requests 2.32.4, urllib3 2.5.0, gunicorn 23.0). The floors follow published advisories known at the time of writing; no live advisory database could be queried offline. | `HardeningTest` (9); runner X12–X14 |
| F-37 | Resolved | `docs/PUBLICATION_ENRICHMENT_CURRENT.md` describes the current behaviour; the old report is marked historical. | review |
| F-38 | Resolved and tested | A mutation is modeled only with one site on 4+ dates or two sites on 3+ dates; model observations are sampling events (site and date), so same-date specimens are added (F-40). Chosen by a simulation study with criteria fixed before the final run. Fontenele: 28 mutations fitted (was 40), none with a supported change before or after. | `LongitudinalSafeguardTest`; runner S12; `validation/longitudinal_safeguards.py` |
| F-39 | Accepted architectural limitation | No accounts or permanent storage. Kept: 128-bit random result identifiers, 10-minute expiry, `no-store`, `no-referrer`. The upload page states data suitability (public or de-identified research data only; no HIPAA claim), and the results page says that anyone with the link can download until expiry. | `test_security_headers` |

### Common-slope limitation (audit report §17)

**Mitigated and documented.** When the site-slope test detects different trajectories (p < 0.05), the direction label is withheld ("Site trajectories differ"); the BH family is unchanged. Simulation (seed 20261127, 300 repetitions): in a heterogeneous no-change scenario, direction claims fell from 0.60 to 0.003 of runs; homogeneous power fell by 0.04 (1.00 to 0.96); in a mixed family the empirical FDR of direction claims was 0.34 before and 0.06 after. This is reported, not guaranteed: withholding after BH is a post-selection rule. Remaining: heterogeneity the test does not detect still gives a too-narrow common interval, and a non-significant test does not prove identical slopes; both are stated on the page.

### New findings from the release work

| ID | Severity | Finding | Status |
|---|---|---|---|
| F-40 | P1 | Specimens collected at one site on one date were separate model observations, so their shared date-level variation counted as independent information (null false-positive rate 0.15–0.21 in simulation). | Resolved and tested: sampling-event aggregation (`sampling_events`); null rate about 0.05 with it. |
| F-41 | P3 | The results page did not state the screening cutoffs used (p-distance, days, km). | Resolved: a "Criteria used" line, checked in the browser. |
| F-42 | P1 (hosted) | On Render staging (free plan, 0.15 CPU), the built-in longitudinal example did not finish within 25 minutes and the instance was stopped; the mixed-model bootstrap bands (about 1,000 refits) dominate the run. Inference does not depend on them. | **Resolved and verified on staging.** With your decision (option 1), `LONGITUDINAL_BAND_SECONDS` (60 in the Dockerfile; unset locally = no limit) bounds the total band time per analysis; an unfinished band is discarded and labelled, never drawn from fewer resamples. Model results are identical with and without the limit (test). Staging (`f330071`, deploy `dep-dc594dojo6nc73chtrpg`): the example finished in 186.5 s (200, 67 downloads), 1 band drawn and 4 labelled. Hardened November 28 (`421f392`): an invalid setting skips the bands instead of meaning no limit; clearer captions and legend; the note is in the page, PDF, and workbook; re-verified on staging (192.2 s, 1 drawn, 4 labelled). Tests: `BandTimeLimitTest` (10). `FINAL_RELEASE_REPORT.md` §25–§26. |
| F-43 | P3 | On staging (Linux), the mixed model for one longitudinal-example mutation (`SYNLONG.1:260:A>C`) keeps the random slope, while on Windows the same fit is judged singular and falls back to random intercept only (mixed slope 0.127 vs 0.119). The count model, categories, and every other mutation are identical. | **Accepted limitation (documented); needs your decision to change.** The singular/boundary rule is a model-selection threshold; the mixed model is supplementary. Possible follow-up: a stated tolerance tested on both platforms. `FINAL_RELEASE_REPORT.md` §25. |
