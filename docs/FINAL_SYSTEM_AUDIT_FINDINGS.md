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

## Summary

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
