# Project handoff — Codex → Claude Code

**Purpose:** Transfer working context for a biomedical informatics class coding project. This handoff was prepared from discussion, Codex-reported summaries, and screenshots. It is **not** a code audit or an assertion that every file exists in the present repository. Verify the current files before editing.

## Current state: surveillance continuity (December 3, 2026)

- **Where the work is.** Branch `feat/surveillance-continuity`, on top of commit `108a410` ("Add the surveillance overview and persistent studies to the results page", also on the remote branch `Nextstrain`). Everything after `108a410` is commit `6c5fdfa` on this branch (committed December 3, 2026). The branch was pushed that day, with the user's approval, to the remote branch of the same name. The label-spelling work of December 4, 2026 (below) is a later commit on this branch, made after that push. The simplified surveillance overview block (below) was made on December 6, 2026 after commit `5bce444` and is commit `add09ce` on this branch (committed and pushed on December 7, 2026, with the user's approval). The visitor-upload change (below) is a later change on this branch, made on December 7, 2026 after commit `add09ce`. Nothing was merged into `main`. The hosted staging site (Render, built from the GitHub branch `Nextstrain`) was updated to `add09ce` on December 7, 2026 with the user's approval and checked there once with the simulated surveillance example; it does not have the visitor-upload change. The older default branch `sprint5-finalization` does not hold this work.
- **What the application now has** (one results page for one-off uploads and saved studies):
  - an optional surveillance sample register with aliases and previewed column mapping (one-off review, study batch preview, `manage_studies.py import-batch --map`);
  - an overview object with explicit numerators and denominators, typing contexts per scheme and version, a declared study context, and filters by collection date, site, source system, and typing context on study pages (filtered exports on demand; the retained report of each revision stays frozen);
  - saved studies with revisions, record-level corrections and replacements of scientific files, a reference rule, an inputs manifest per analysis, source-system identity rules (`ID (source)`), a settings page (context, per-study Nextstrain link with an optional supplied list of included genome IDs, on-only simulated label, retention days), backup / restore / verify (SQLite), and a read-only `retention-report`;
  - the results page order: header, then the overview (heading, one data line, primary numbers and one plain sentence, two panels, one time panel, notes, share row with the exports), three findings, detailed analyses, "Data and methods" last, with print rules;
  - two review fix rounds (December 3; rulings in `.claude/specs/review/FIX_PLAN.md` and `FIX_PLAN_2.md`): multi-reference corrections, archived-study refusals on the web and the command line (archiving is final), the last owner kept, a typing denominator that takes a genome only when its row or the study declares the scheme (no placement without a declaration), "not provided" instead of 0 for absent status columns, "<0.1%"/">99.9%" for rates near 0 or 100, plain numbers in the overview CSV, `+uncommitted` in the recorded code version, "Simulated study records (not real surveillance data)" for simulated studies, and print and wide-screen layout changes;
  - a third review fix round (December 3; rulings in `.claude/specs/review/FIX_PLAN_3.md`): explicit specimen ID corrections (`OLD_ID -> NEW_ID` on the batch form, `import-batch --relabel OLD_ID NEW_ID`; the specimen keeps its internal identity and history, and without the instruction a new ID is still a new specimen), new command-line account commands (`set-password`, `deactivate-user`, `reactivate-user`) and plain one-sentence errors for `create-user` and `add-member`, the last-owner rule counting active owners only, Nextstrain address checks, `+unchecked` in the recorded code version, `SIMULATED_` download names for runs of simulated records, "not provided" carried into the composition and CSV status rows, consistent overview-only reports, short select options, and zoom checks;
  - a fourth review fix round (December 3; rulings in `.claude/specs/review/FIX_PLAN_4.md`): an earlier revision is shown, exported, and re-analyzed with the specimen IDs it had then; a correction of a pooled specimen's ID is refused while a pooled library would still name the earlier ID (the corrected pooled file goes in the same batch, or the old one is withdrawn); no pooled linked count from an analysis older than such a correction; the History search finds earlier IDs; overview-only reports name the earlier analysis their counts come from; "Not available" instead of 0 for CSV status and exclusion rows that depend on a status nobody supplied, and no "Sequencing outcomes" chart then; a reference correction that keeps one reference retires every coordinate file not shown to hold only its positions; `SIMULATED_` names also for enrichment downloads, interactive-chart images, and the legacy pages' bundled example; deactivated accounts refused by `create-study`, `import-batch`, and `analyze`; an open chart picker that stays inside the page on narrow screens;
  - a fifth and last review fix round (December 3; rulings in `.claude/specs/review/FIX_PLAN_5.md`): the study page's overview export buttons build the export on demand when the page uses a detailed analysis finished after the retained report (so the buttons and the page name the same analysis, except when a commit is made while an analysis is still being saved); "sequencing status not provided" instead of "0 sequenced" for pooled specimens without a status; one key per typing context ("%" as "%25" and "|" as "%7C" inside the scheme and version); the stale-analysis guard ignores another source's correction when the library's own source has its own pooled specimen with that ID, and its sentence now ends "A detailed analysis of revision N links pooled libraries again."; run-count rows say "in the detailed analysis of revision K" on the study page and its on-demand exports too; a reference correction that keeps one reference judges profile tables and masked-site lists by their Reference_ID column, and the batch page lists each retired file once with its reason; a `STUDY_RETENTION_DAYS` of more than 10 digits is ignored with the usual warning and such a settings value gets the usual "Not saved." message (before, both ended in an error); lists of problems joined with "; " and one full stop; an individual specimen's ID correction does not read the retained scientific files; the pooled-link rule also covers a pooled variant table kept whole that has a Specimen_ID column; an open chart picker on a phone with large text no longer breaks words.
  - a closing correction of two findings (December 3; rulings in `.claude/specs/review/FIX_PLAN_6.md`): the pooled-link rule of a specimen ID correction also covers a pooled iVar table split per library by its sample column, when the table has a column named exactly `Specimen_ID` (the detailed analysis reads an iVar table's specimen column only under that name, and the rule follows it: under another header nothing is linked and a correction is not refused); a new detailed analysis then records such libraries with their specimen and importing source system; a file retired by a reference correction that keeps one reference is recorded with its own reason, so the History input lists, the retained report page, and the results page's input list say "retired with the earlier reference EARLIER: records no reference name" or "retired with the earlier reference EARLIER: also holds rows on EARLIER" (a file really called against the earlier reference keeps "called against the earlier reference EARLIER"; records written before keep their earlier text).
  - label spellings (December 4; a change of counting rules decided by the user: "Standardize texts since that can improve operations and understanding", with "Merge labels, warn on IDs"; design and rulings in `.claude/specs/standardize/`; narrowed the same day by the user, "Dont change everything we still need to keep meaning", in `AMENDMENT_1.md`): site, typing scheme, typing version and QC rule labels that differ only in letter case or spaces (`" ".join(text.split()).lower()`; "Site A" and "SITE  A" are one site, "Site-A" stays another) are counted as one label in the overview (a version within its scheme; "Not stated" never merged), with a note naming the spellings on the page, in the CSV (one `label_spelling` row per spelling), JSON, workbook, PNG and PDF; a genotype is a typing result and is counted exactly as written (AA, Aa and aa are three genotypes), and genotype names that differ only in letter case or spaces within one scheme and version are named in the same note and in the CSV (one `label_lookalike` row per name) so that the register can be corrected, never counted together (for a register whose only spelling differences are in the genotype column the overview's numbers are those before this work); stored and exported values stay as written; two rows of one specimen that differ only in spelling are still refused; a study batch that only re-spells a label is a changed specimen with a new version; site, scheme, version and QC rule names whose capital letters carry meaning are counted together and listed in the note (genotypes are not: they are exact); the study's batch preview does not list look-alike genotype names (the study's overview does after the commit); IDs are never merged, and look-alike IDs are warned about in the one-off review, the batch preview and the command-line message (look-alike Specimen_IDs already in a study, Specimen_IDs of different sources, pooled `Specimen_ID` links and the Nextstrain list stay exact and unflagged); a genotype written exactly "Unassigned" still gives two composition rows of that name, as before; the one-off review lists the spellings that will be counted together and the look-alike genotype names; site and typing addresses and the declared typing scheme and QC policy compare by the same key; retained reports and saved analyses made before the rule keep their counting and the study page says so (new modules `genomics/label_spelling.py`, `tests/test_label_spelling.py`).
  - the surveillance overview block simplified (December 6; asked for and approved by the owner; design `.claude/specs/simplify/DESIGN.md`, logs and checks in the same folder; a later change on this branch, made on December 6, 2026 after commit `5bce444`): one data line instead of five label lines above the cards, one plain sentence under the cards (`outcome_sentence()`, stored as `summary_lead`, never exported), the qualifying notes below the charts with the pooled-link note in a closed disclosure, the export links and "Copy summary" in a share row below the charts, each chart's "In numbers" line out of view on screen (read by screen readers, printed) and data-table titles with their dates, and "simulated" said once in the data line. No number, rule, export file, or Sprint 2 to 4 section changed. Measured on the synthetic example: 113 words from the heading to the first chart (166 before); at 360 px the first cards' numbers are still below the first screen. Details and what was not checked: `INTEGRATION_IMPLEMENTATION_LOG.md`, "Surveillance overview simplified (December 6, 2026)".
  - visitor uploads (December 7; the owner's request of December 6 for "a working example where people can upload and test things"; design, rulings and checks in `.claude/specs/accounts/`; a later change on this branch, made on December 7, 2026 after commit `add09ce`; the hosted staging site runs `add09ce` and does not have it): rule V-A1, a valid register alone (or with only a reference FASTA) in the one-off upload is ready and gives an "Overview only" page titled "Surveillance sample register" (before: refused, or with a reference a near-empty "Individual Pathogen Sequences" page), while a file that needs a partner keeps the review not ready and is named; rule V-A2, a table that looks like a register but lacks a key column is named in the review and Run waits for its role (before: suggested "Not used" with Run enabled); both rules are the coordinator's reading of the owner's request and were reported to the owner. Also: register messages that name the row, specimen and value; the register field shown in Auto-detect; one "See an example dashboard (simulated data)" button that goes straight to the results; one limits line, with "This free server sleeps when idle, so the first page can take about a minute." only on Render (Render's documentation, not measured). No number, recognition rule, saved-study behaviour, or export of a run with sequences or a pooled table changed. Tested locally on one computer with the Flask test client and simulated files (15 guard modules, OK); not checked on the hosted site; the whole suite was not run after this change. Details: `INTEGRATION_IMPLEMENTATION_LOG.md`, "Visitor uploads: a register alone gives the overview (December 7, 2026)".
- **Read first:** `docs/SURVEILLANCE_CAPABILITIES.md` (inputs → outputs → fallbacks, declined items), `docs/SURVEILLANCE_OVERVIEW.md`, `docs/PERSISTENT_STUDIES.md`. Working specifications and workstream reports are in `.claude/specs/` (`DESIGN.md`, `reports/`).
- **Verified locally:** whole suite `Ran 1481 tests … OK (skipped=1)` (2026-12-07) after the five review fix rounds, a closing correction of two findings, two tests added afterwards for failure paths that had none, the label-spelling tests of 2026-12-04, the simplified overview block of 2026-12-06 with its tests, and the visitor-upload change of 2026-12-07 with its tests, on SQLite and a local folder, with a fake MAFFT in the study tests; layout and print checked on the tree as it was before the overview block was simplified (the simplified block's own checks are in the bullet above), in headless Chrome on one Windows computer only, widths 320 to 2560 px, plus 200% zoom at four widths, 400% zoom at 1280 px, and 200% text size at 1280 and 360 px (28 page and condition pairs), and 6 more conditions with every interactive-chart picker open (34 in all: no page-level sideways scrolling, no overlapping or unreachable control; controls measured per condition: one-off page 192, study page 148, batch form 19, settings 25, and 212 and 154 with the pickers open; the measuring script leaves out only a control inside an open picker list that is scrolled out of sight inside that list, records each by name, and left out 2, both in the one-off page at 360 px with 200% text); print page counts unchanged (Letter 19/18/4, A4 18/18/4, no page except the last more than 32% blank); no real devices, other browsers, or screen readers tested.
- **Not verified or not done:** PostgreSQL, any object store, and a host without a persistent disk (untested); persistent storage for saved studies on the hosted service (not configured; the free hosted instance has no persistent disk, and saved studies stay off there until a database, a persistent file folder, and a fixed secret key are set; operator steps in `docs/PERSISTENT_STUDIES.md`); two sessions importing into one study at the same time (untested); long option texts still cut in the closed state in the batch form's reference-change select and the interactive-chart selects; `+uncommitted` does not tell two uncommitted trees apart; no 20-file limit per batch on the command line; CSV files without a byte-order mark; no automatic feed and no Nextstrain synchronization; no real laboratory register; pooled links follow the ID text in the pooled files (nothing is translated after a specimen ID correction), and the pooled-link rule does not read a VCF or a wide or count layout and reads an iVar table's specimen column only under the exact name `Specimen_ID` (under another header the column is not used and no page says so); for a pooled library whose rows name two Specimen_IDs the analysis refuses the file, and whether a specimen ID correction is refused depends on the row order; an address saved earlier with the old form of a typing context key for a name that contains "|" no longer selects that context (the page ignores it and says so); the overview figure in the stale-analysis guarded state leaves out the linked count without the guard sentence; PostgreSQL History search is case-sensitive for current IDs (untested); text that inherits the body's fixed 16 px size does not grow with the browser's text-size setting; a mapped `.xlsx` register in a study batch is untested; a commit made while an analysis is still being saved can leave the export buttons serving a retained report made without that analysis; a coordinate file naming a reference that is neither the kept nor an earlier one (for example in other letter case) stays active without a message; the pooled link note can say "this run did not record its library IDs" for a run that recorded a library beside placeholder entries; a pooled-only study leaves the right half of the overview blank on wide screens. The sequence-ID rule (`normalize_accession` for FASTA-to-metadata matching, exact register linkage) is documented, not changed. Open decisions: the filter form's single site and source. Open items: `docs/SURVEILLANCE_CAPABILITIES.md`.

## Sprint 3 Excel stability and the simplified Sprint 4 page (November 7, 2026)

- **Crash cause (measured, not from Render's logs):** the published workbook `mmc2.xlsx` always parsed correctly and raised no Python exception on any route. The analysis exhausted the hosted resources. The worker peaked at about 500 MB locally (limit 512 MB), grew to 555 MB after repeated runs, and took 143 s at 0.1 CPU in a single sync worker with a 180 s timeout.
  - `observation_matrix` built one Python dict per variant and sample (5,677 x 52 = 295,000).
  - `heatmap_figure` turned the whole matrix into another dict to draw 40 variants.
  - `position_summary` used per-group `iloc`.
  - Figures lingered in reference cycles, and result files stayed uncompressed in memory.
- **Fixes:** the three functions above now avoid those copies, figures are cleared and collected, and stored downloads are compressed. **All 74 result files of `mmc2` and the integrated example are byte-identical to the baseline.** Peak is about 285 MB and stable across runs; time is about 10 s (119 s at 0.1 CPU).
- **Importer:** new `genomics/excel_tables.py` streams a sheet once, finds the header row by recognized columns, offers a worksheet choice when several look like data, and refuses oversized sheets. `explain_snv_columns` names what is missing (for example in `mmc3.xlsx`). Review checks numeric columns; loader errors give the first bad row. The review page has a preview.
- **Limits and errors:**
  - `MAX_OBSERVATION_CELLS` (Dockerfile: 700,000) refuses oversized analyses; nothing is trimmed.
  - `MemoryError` and unexpected errors become controlled pages and are logged.
  - One analysis runs at a time (`ANALYSIS_SLOT`); a busy server keeps the upload for a retry.
  - Gunicorn uses `gthread`, so the site answers during an analysis.
- **Sprint 4 page:** three steps (find and check, review findings, continue).
  - The search runs on the first click.
  - Conclusion first, then a short answer table (location found / applies / improvement possible / Claude reviewed) and a stage strip that says exactly what ran and why Claude did not.
  - Location mentions are deterministic (`article_places`), separate from sample association, and "Could not check" replaces "No" when retrieval fails.
  - Provenance moved to *Technical details*.
  - A sticky action bar holds the next step; returning from the file review reopens the same findings.
- **Tests:** `tests/test_excel_import.py` (22), `tests/test_sprint4_interface.py` (15). Render itself was not tested; limits were imitated with a Windows Job Object (512 MB, 10% of one core).

## Sprint 4 literature review: batched retrieval, review outcomes, and batches (November 2, 2026)

- **Bug:** on the ten real NCBI records (QB228092.1-QB228101.1), discovery used the whole budget of 80 E-utilities requests before the shared publication could be retrieved. The result was "article text not retrieved", an unknown publication date, and sometimes HTTP 429.
- **Root cause:** every record was looked up one at a time and twice (`QB228092` from the Accession column and `QB228092.1` from the FASTA ID). Each lookup made searches plus link requests to PubMed, BioSample and BioProject, and retries counted toward the budget. Publication details and text sat in one `try`, so the exhausted budget blocked both.
- **Fix: requests.** `literature/ncbi.py` batches lookups: one ESummary maps all accession versions to record IDs, and ELink with repeated `id` returns one link set per record. Shared BioProjects and BioSamples are looked up once, and each unique publication is described and fetched once. The ten records now need **8 E-utilities + 1 PubTator3 requests**, measured live (previously 80 and failing).
- **Fix: HTTP client.** `literature/http_client.py` adds:
  - one rate limiter per service shared by the whole server process (E-utilities: 3/s, 10/s with `NCBI_API_KEY`; PubTator3: its API page asks for at most three per second);
  - bounded retries for 429/5xx that honor `Retry-After` (waits over 30 s stop the search);
  - a shared one-hour response cache, separate connect/read timeouts, and request counts shown on the page.
- **Review outcomes (`literature/review.py`):**
  - Stages A–E: discovery, retrieval, free evidence assessment, paid Claude extraction, then verification and review.
  - Each publication gets one outcome: improvements proposed, reviewed with no supported improvements, study-only, predates collection, retrieved but relevant information unavailable, retrieval incomplete (API failure), or not retrieved.
  - Each sample gets a status; failures are reported as an *incomplete* review.
  - The page shows the summary counts, a per-sample status table, one expandable evidence card per publication, and a per-sample enrichment summary (original, proposed, approval, applied value, publication), also in the pre-analysis report.
- **Batches:** all linked publications are retrieved (`LITERATURE_MAX_ARTICLES`, default 20, free). Claude analyzes at most `AI_MAX_ARTICLES_PER_RUN` per paid run, in batches the user estimates and approves one at a time. Proposals from earlier batches are kept, and per-run and per-day spending limits are unchanged.
- **Tests:** `tests/test_literature_review.py` (10), including ten publications with mixed outcomes (5 usable, 3 without details, 1 ambiguous, 1 contradictory) analyzed in two batches and run through the genomic analysis.

## Sprint 4 on real NCBI records: preparation failure and evidence eligibility (November 2, 2026)

- **Bug and root cause:** on the real ten-record NCBI example (QB228092.1-QB228101.1), "Analyze Literature with Claude AI" showed only "The analysis could not be prepared."
  - The project's `.venv` lacks the `anthropic` package: it is in `requirements.txt` but was never installed there.
  - `ClaudeProvider.count_tokens` imports it during preparation. The `ModuleNotFoundError` is not an `anthropic.APIError`, so it reached the generic handler in `app.py`.
  - No request was ever sent; key, model, and request format were fine.
- **Fix for the error:**
  - The missing SDK is reported before any request: `sdk_installed` in `literature/config.py`, shown by `choose_provider` and the status panel.
  - Token-counting errors the paid request would also hit (rejected key, unknown model, invalid request) stop with a specific message; temporary outages fall back to an approximation.
  - Any other preparation error names its type, says nothing was billed, and logs the details on the server.
  - **To use Claude locally, install the requirements in `.venv`.**
- **Evidence eligibility (`literature/discovery.py`, new `literature/chronology.py`):**
  - A publication is analyzed for a sample only when it was not published before the sample's collection.
  - A study-level link (shared BioProject or dataset identifier) also needs the sample named in the text, for example in a sample-to-site table.
  - Each candidate row records `Chronology` and `Eligibility_Reason`; the page separates unique, direct, study-only, naming, usable, and unusable publications.
- **No evidence:** when no article is usable, nothing is sent to Claude. The page shows "One study-associated publication was found, but it does not provide verifiable collection information for these samples. No metadata changes are proposed…" and the analysis can continue with the original metadata.
- **Discovery:** nuccore → BioSample → PubMed links count as sample-specific. BioSample accessions from NCBI records are added as sample aliases (the real records gained, e.g., SAMN63447205).
- **Synthetic literature example:** SYNPUB-007 (study-level, names no sample) is no longer sent, so 19 instead of 21 facts are produced. Association scoring in `literature/evaluation.py` still counts it as correctly found.
- **Tests:** `tests/test_literature_eligibility.py` (16).

## Metadata readiness on the review step (November 2, 2026)

- **What it shows:** `genomics/metadata_readiness.py` adds a "Metadata readiness for: <analysis>" table to Step 2. Requirements depend on the chosen or detected mode (individual, pooled, combined). Each field is labeled:
  - **Required** (the analysis cannot run without it);
  - **Recommended** (one named step is limited or unavailable);
  - **Optional** (context or extra precision).
- **Fields by mode:**
  - *Individual:* required are the identifier, the pathogen (can be typed on the page), and the genomic region (or confirm complete genomes); dates and locations are recommended.
  - *Pooled:* the variant-call columns are required; dates, sites, and genome coverage are recommended.
  - *Combined:* adds the shared reference FASTA, which is required only for the cross-source comparison.
- **What each row shows:** status (Detected / Partly filled / Imprecise / Missing / Needs your choice) with counts, the calculation it feeds, and the source columns kept unchanged. Each gap gets a specific sentence about what it affects, for example: "Collection locations are only available at the state level. Genetic comparisons can proceed, but precise geographic-distance screening cannot be performed".
- **Blocking and labels (display only; no calculation changed):**
  - The run is still blocked only by the existing review problems (missing identifier, pathogen, or variant columns; column choices).
  - The review plan now says "Unavailable" instead of "Skipped", and gives specific temporal and geographic reasons.
  - Analyses of other modes without files are hidden.
- **Sprint 4:** with the toggle on, the table adds "Could Sprint 4 help?" (dates, locations, coordinates, sample source). After enrichment, `gap_resolution` in `literature/preanalysis.py` re-lists the gaps from the derived metadata: resolved, improved but still limited, or unresolved.
- **Tests:** `tests/test_metadata_readiness.py` (9), using complete, partly filled, and sparse versions of the synthetic NCBI fixture.

## NCBI Virus geographic columns (November 2, 2026)

- **Bug:** NCBI Virus metadata (Geo_Location "USA: SD", Country "USA", and a column named "USA" holding the state) stopped at "Choose which column is Location_Name (Geo_Location, Country)". The cause was that `country` was listed as a Location_Name alias in `genomics/column_detection.py`, so two candidates looked ambiguous.
- **Fix:** Country and State_Province are now separate detected fields. `genomics/location_hierarchy.py` treats the columns as one hierarchy:
  - Geo_Location is used as given and never overwritten;
  - blank rows are built from country/state and labeled with their level and source;
  - contradictory rows are listed under "Location values to review".
- **Precision:** country-, state-, and conflict-level rows are labeled too coarse for the kilometer cutoff and are not sent to GeoNames. Genetic and date comparisons still run, and such pairs are reported as unresolved geography.
- **No change** to distance, date, or cluster calculations.
- **Tests:** `tests/test_ncbi_location.py` (15) with a synthetic fixture copying the 17-column structure: `tests/fixtures/ncbi_virus_structure_*`.

## Sprint 4 from the upload page, before the analysis (November 2, 2026)

- **Toggle.** The upload page has a toggle, off by default: "Use PubTator + Claude AI to find missing or more precise sample information". There is an optional field for dataset-wide publication or study identifiers. It works in every analysis mode.
- **When it is on:** the review step lists metadata gaps without sending anything. "Continue to metadata enrichment" then leads through literature discovery, cost-approved Claude analysis, and review. "Apply approved changes and run the analysis" runs the genomic analysis once, with the approved values:
  - individual values are written into a copy of the prepared metadata, so the pipeline's own GeoNames step resolves place names;
  - pooled values reach the integrated analysis through `pooled_overrides` (site names, dates, publication coordinates).
- **Skipping:** available at every step; the analysis then runs with the original metadata.
- **Code:** `literature/preanalysis.py`, routes `/enrich/start` and `/enrich/run`, `templates/_enrichment_report.html`. Discovery now accepts dataset identifiers as study-level links.
- **Results:** a Sprint 4 report (counts, changed values with evidence, Sprint 2 screening before and after, evidence downloads) and an overview line. Without enrichment there is only a "revisit" link, no empty section.
- **Offline demo:** "Run Integrated Example" with the Sprint 4 box ticked uses `examples/integrated/synthetic_integrated_articles.json` and `synthetic_integrated_mock_responses.json`. IND_D gets Tempe; eight pooled samples get publication site coordinates; one fabricated quote is rejected. Result: one more pair meets the screening, and the shared variant gains a 2.5 km distance.
- **Tests:** `tests/test_upload_enrichment.py` (13). Checkpoint tag before this change: `checkpoint/before-upload-enrichment`.

## Mode-specific upload fields (November 2, 2026)

- The upload card now shows the fields of the chosen mode (`UPLOAD_FIELDS` in `app.py`, a small script in `templates/_upload.html`). Automatic detection keeps the single multi-file box.
- **Individual (Sprint 2):** sequences FASTA and sample metadata (Accession + Pathogen) are required; a reference FASTA is optional.
- **Pooled (Sprint 3):** a processed SNV table or VCF is required. Pooled metadata, per-position depth or A/C/G/T counts, and a reference are optional. Masked sites and variant profiles sit under Advanced inputs.
- **Combined:** the Sprint 2 fields plus the SNV results and a reference are required; the other pooled files are optional.
- Switching modes keeps chosen files but uploads only the current mode's fields, and the page names any kept files that will not be uploaded.
- A role declared through a field is kept when the content fits (`apply_declared_role`). Otherwise the review shows "Conflict — please choose" and runs nothing until a role is chosen. Ambiguous files in the automatic box still need a choice.
- Tests: `tests/test_mode_upload.py` (12). Checkpoint tag before this change: `checkpoint/before-mode-upload`.

## Usability redesign (November 2, 2026, after Sprint 4)

- **Interface only; no scientific calculation changed.** Checkpoint tag before it: `checkpoint/before-ui-redesign`.
- **Home page:** a "How this works" diagram with one lane per sprint. The shared reference genome is shown as the connection, and the steps done before upload (sequencing reads, variant calling) are drawn dashed. Also an optional "What do you want to analyze?" choice (Detect / Sprint 2 / Sprint 3 / Combined), per-analysis file guides with downloadable example files (`/examples/<name>`, an allow-list), an "unlocks" table, and a glossary.
- **Review step:** shows the detected analysis mode and, when a mode was chosen, which files that mode would still need. File-role detection is unchanged.
- **Navigation:** every review, results, and Sprint 4 page has a top toolbar: Back to upload, Back to file review, Results overview, Start new analysis. `POST /back` restores a review only while its staged files still exist. After an analysis, files are already deleted (unchanged privacy rule), so the page explains this and lists the earlier file names to select again.
- **Results:** section 1 is the results overview (mode, major findings from the actual outputs, data quality, collapsed details and limitations). Each section shows its sprint, its key figure, a "How to read this chart" guide (`dashboard_guide.py`), and an "In these results" sentence. Further figures, tables (25 rows, up to 200 more on demand, full CSV download), and limitations are collapsible. The cross-source section follows one shared variant from the reference base to both sources.
- **Sprint 4:** renamed **Sprint 4 — AI Metadata Enrichment**. The article "surveillance context" statements were removed (prompt version `literature-extraction-v2`).
- **System status:** a table of each external dependency, what it does, and what still works without it. Legacy Sprint 3 pages moved into a collapsed footer.
- **Tests:** 296 run; with real MAFFT 294 pass, 2 optional skip. New: `tests/test_ui_navigation.py` (15). The 33-check real-MAFFT matrix still passes. Desktop and 375-px phone layouts were checked in the browser; no horizontal page scrolling.

## Sprint 4 update: AI literature and metadata enrichment (November 2, 2026)

- **What was built:** an optional section 9 of the same dashboard (and optional workflow step 4) that finds publications linked to uploaded samples (NCBI E-utilities record links, metadata publication fields, exact identifiers in PubTator3 text), sends a few relevant passages to a replaceable extraction provider (Claude API with structured outputs; an offline mock; a documented local-model HTTP contract for a future ASU SOL model), verifies every quotation against the retrieved text, and applies only person-approved values to a derived metadata table with a before/after rescreen of dates and distances. Code: `literature/`, `literature_view.py`, `templates/_literature.html`, routes at the end of `app.py`. Full details: `SPRINT4_AI_NLP_INTEGRATION_REPORT.md`.
- **Paid API:** disabled by default (`AI_ENRICHMENT_ENABLED`), no key in the repository or browser, explicit two-step approval with a cost estimate, per-run and per-day caps, and an access code or local-only rule for paid runs. **No live Claude request has been made**; all Claude tests use a fake client or the mock provider. Settings template: `ai_enrichment.example.env` (copy to the gitignored `.env`).
- **Live services checked:** NCBI E-utilities and PubTator3 (free) worked for MN908947.3 → PMID 32015508 with PMC full text. GeoNames and the Docker build are still unverified.
- **Synthetic demonstration and evaluation:** `examples/literature/` (13 invented samples, 11 invented articles, hand-written expected labels, mock responses with planted mistakes); `python validation/evaluate_literature_enrichment.py`. These numbers test the pipeline's checks, not Claude's accuracy.
- **Tests:** 281 run; with real MAFFT 279 pass and 2 optional skip (without MAFFT 278 pass, 3 skip). The 33-check real-MAFFT end-to-end matrix still passes. Checkpoint tag before Sprint 4: `checkpoint/before-sprint4`. Commits are local on `sprint4-integration`; nothing was pushed, merged, or deployed.

## Current state after the Sprint 2 + Sprint 3 integration (November 1, 2026)

This section supersedes the "not yet confirmed" items further below; the rest of the file is the original handoff, kept for history.

- **Branches:** work is on `sprint4-integration` (the branch name predates the work; this is not Sprint 4 work). The branch is pushed and pull request #1 into `main` is open, not merged. `origin/sprint-3` (1c2d59b) was merged in without its generated `tmp/pdfs/` files. A local backup branch `backup/sprint4-before-integration` points at the pre-merge commit `eb72013`. `main` and the Render deployment were not changed.
- **Sprint 3 files that actually existed:** `wastewater/processed_snv.py` (Fontenele Supplementary Table 2 / standardized SNV importer), `environmental_analysis.py` (generic sample-by-feature page), `templates/wastewater.html`, `templates/environmental.html`, and their tests. They remain available as legacy pages.
- **Integration implementation:** `genomics/` package (shared reference-based model, reference-anchored individual variants, paper-based QC, temporal analysis, Yue–Clayton PCoA, cross-source matching, figures, orchestration with provenance), unified dashboard in `templates/index.html`, `integrated_view.py`, `run_integrated_analysis.py`, synthetic paired demo in `examples/integrated/`, optional `offline_workflow/`. See `INTEGRATION_IMPLEMENTATION_LOG.md`, the README section "Integrated analysis (Sprint 2 and Sprint 3)", and the November 1 entry in `SPRINT_3_CHANGELOG.md`.
- **Paper facts verified from the full text** (Europe PMC, PMC8464352) are recorded in `INTEGRATION_IMPLEMENTATION_LOG.md`, including the exact PCoA method (per-position Yue–Clayton summed over positions; zero-depth positions contribute 0).
- **Professor-feedback update (same day):** guided upload → review → run workflow; gzip, TSV, and SNV VCF inputs; FASTQ refused; flexible column detection with explicit ambiguity; optional individual metadata (only `Accession` + `Pathogen` required); 21 dashboard figures with integrated sections first; `ARTICLE_METHOD_VALIDATION.md`. See the newest entry in `SPRINT_3_CHANGELOG.md` and Phase 10 in `INTEGRATION_IMPLEMENTATION_LOG.md`. Local checkpoint tag: `checkpoint/before-guided-workflow`.
- **Data reality:** the local Sprint 2 real dataset is H5N1 influenza HA (segment 4); the paper is SARS-CoV-2 wastewater. They cannot be compared. The real `mmc2.xlsx` (obtained through Europe PMC; not in Git) was imported and matched the paper's reported counts; see `validation/check_fontenele_2021.py`.
- **Tests:** 204 run, 202 pass, 2 optional real-data tests skipped by default. Real MAFFT (`C:\Tools\mafft-win`) was exercised on Windows and passed; GeoNames was not called live and the Docker image was not built.

## Project objective
Build **one integrated genomic surveillance system** from the foundations of two research sprints, then extend that system in Sprint 4. Avoid ending with two unrelated analyses on adjacent web pages.

- **Sprint 2 origin:** Individual/consensus sequence analysis — load FASTA + metadata; validate/accession-match; detect compatible genomic regions; MAFFT-align comparable sequences; measure nucleotide differences/p-distance; combine collection dates with geospatial metadata and threshold-screen potential sample relationships.
- **Sprint 3 origin:** Pooled/wastewater sequencing evidence — initially processed variant/SNV tables and metadata; eventually reflect more of the assigned study's coverage, read depth, allele frequencies, variant-calling quality, temporal variation, and population-structure analyses.
- **Sprint 4 integration target:** One reference-aware variant and metadata system that can compare compatible variants from individual consensus sequences with allele-frequency information from pooled samples. Outputs should include article-grounded quantitative analyses, temporal and geographic visualizations, population structure (where data permit), and transparent uncertainty.

Use general scientific language in the interface and communications where possible. Keep precise genomic grouping and metadata logic internally.

## Important research references
- Sprint 2 conceptual article: Gardy & Loman (2018), *Towards a genomics-informed, real-time, global pathogen surveillance system*, Nature Reviews Genetics. DOI https://www.nature.com/articles/nrg.2017.88
- Sprint 3 study: Fontenele et al. (2021), *High-throughput sequencing of SARS-CoV-2 in wastewater provides insights into circulating variants*, Water Research: https://www.sciencedirect.com/science/article/pii/S0043135421009040
- Related repository shared by instructor/user: https://github.com/ZooPhy/radx . Treat as a reference implementation, not guaranteed current or directly deployable.
- Before reproducing a figure or analysis, review the study's methods and supplementary tables; verify actual columns, reference coordinates, and data coverage. Do not invent paper-derived results.

## Last confirmed Sprint 2 architecture (from discussion)
A Flask app served through Docker + Gunicorn on Render Free, with `GEONAMES_USERNAME` configured in the host environment and MAFFT installed as a Linux executable.

Likely modules:
- `validate_inputs.py`: FASTA/metadata loading, standardize headers/accessions, data validation
- `genomic_regions.py`: identify region from metadata or FASTA header; explicit complete-genome option with safeguards
- `align_sequences.py`: MAFFT per compatible grouping
- `compare_genetic_distances.py`: pairwise p-distance, percent identity, ignoring ambiguous/gap positions
- `geocode_locations.py`: GeoNames lookups when usable locations lack coordinates
- `add_temporal_geographic.py`: days apart, Haversine distance where justified, precision flags
- `detect_potential_clusters.py`: thresholded related pairs and connected components
- `run_pipeline.py`: orchestrator
- `app.py`, `templates/index.html`: upload UI, summaries, synthetic examples, diagnostics
- `system_diagnostics.py`: on-demand two-sequence MAFFT test + GeoNames city lookup, cached briefly
- `Dockerfile`, `requirements.txt`, `tests/`, `examples/`, `README.md`

**Previously observed validation:** Windows local MAFFT v7.526 aligned real sequences; on hosted Render diagnostic MAFFT v7.505 and GeoNames both returned *Operational*. The hosted application ran a real NCBI-style FASTA/CSV test and a synthetic example. This validates the previous version, not necessarily the new checkout.

**Example baselines from previous screenshots (do not hard-code as universal expected results):**
- Publicly sourced individual-sequence demonstration: 10 sequences; 45 pairwise comparisons; 22 genetic+temporal candidate pairs involving 9 samples; 0 strict geographically qualified clusters because all available sampling places were state-level.
- Explicitly synthetic example: 8 sequences; 28 comparisons; one GeoNames-resolved location; 4 strict related pairs; 2 potential clusters.
- Earlier Codex snapshot reported 87 automated tests passing before the later Sprint 3 additions; tests used mocks for certain external dependencies.

## GeoNames and MAFFT details
- GeoNames endpoint: `https://secure.geonames.org/searchJSON` (avoid previously problematic `api.geonames.org` endpoint). Use TLS certificate verification. Username comes from `GEONAMES_USERNAME`; never commit secrets.
- State-only geocoding is too coarse for a 50-km sampling-location threshold; do not interpret state centroid or equal state label as a 0-km collection separation. Keep genomic+temporal candidates separate from three-criteria clusters.
- MAFFT aligns homologous consensus/individual sequences, grouped by compatible region. Do not use MAFFT as a general variant caller for mixed short reads. Windows `mafft.bat` and Linux `mafft` have distinct invocation details.
- Current web prototype reportedly limits upload requests to roughly 10 MB; deployed free service is resource-constrained. Confirm code and hosting settings.

## What is NOT yet confirmed
- Exact latest Sprint 3 file names/modules, whether they were pushed to GitHub, and extent of their processed wastewater SNV validation/plots.
- Which study supplementary tables have actually been loaded versus just mentioned.
- Whether current files support consistent reference genome/variant coordinates across evidence sources.
- Whether the new Claude checkout has all synthetic fixtures, tests, scripts, and unpushed working changes.
- Whether the later application state differs from previous recorded screenshots/results.

**Do not fabricate these details; inspect the repository and ask for absent files only when necessary.** A GitHub download/clone may omit ignored local sample FASTA/CSV, generated outputs, environment configuration, and work that was never pushed.

## Professor feedback / priority for Sprint 4
The current temporary Sprint 3 addition is not sufficiently integrated. The instructor recommended incorporating **more of the actual research methods and evidence**, including variant calling / variant-level quality, temporal structure, PCoA/ordination as appropriate, and richer scientific graphics. Reuse the existing backbone rather than replacing it. The project must ultimately tell one story: how genomic observations from two kinds of sampling evidence relate across compatible reference positions, time, and geography.

Important distinctions:
- The study's population-structure analysis uses **PCoA** on nucleotide-frequency-derived distances, not necessarily standard PCA. Check the method and underlying data before promising exact reproduction.
- Pooled-sample alternate allele fraction is not directly comparable as a measurement to a binary individual-consensus allele call; overlap can be assessed only under compatible reference/quality assumptions.
- A missing variant entry may mean no variant call or insufficient coverage; it must not automatically be treated as 0%.
- Different reference builds, segments, nonoverlapping regions, or incompatible alignment coordinates cannot be overlapped without explicit harmonization.
- More figures should be driven by genuine inputs and transparent denominators, not visually impressive but scientifically invalid results.

## Recommended staged implementation
**First session — audit only:** Identify the actual modules, dependencies, routes, data schemas, test status, workflow gaps, and uncommitted changes. Produce a precise small-step integration plan without editing.

**Next feature 1 — common reference-aware data model:** Create robust import/adapters to carry metadata and standardized variant events for both single-sequence and pooled evidence. Preserve original analysis and explicit source/provenance. Build a tiny compatible synthetic paired demonstration set. Test reference mismatch behavior.

**Next feature 2 — research-grounded analyses:** Work toward variant quality/depth, genome-position frequency, time-series visualization, coverage-aware sample comparisons and PCoA when available. Validate against paper methods/available supplements and label approximations.

**Next feature 3 — unified dashboard:** Replace/augment disconnected pages with a shared workflow: one analysis submission/session; genomic evidence-by-source; compatible variant overlap; temporal and geographic patterns; qualified clustering and caveats. Do not silently convert one data type into another.

**Optional later — raw read ingestion:** BWA/SAMtools/iVar or other supported toolchain can run locally/on research compute; parse resulting QC/variant tables in the web app. Keep large processing out of Render Free unless explicitly benchmarked.

## Branch / deployment practice
- Keep the existing working Render deployment on `main`; develop on a branch such as `sprint4-integration`.
- Never push or deploy to `main` without approval. Run tests first, compare synthetic baseline results, and review staged files for secrets or real sample data.
- Clone the real GitHub repo rather than using Download ZIP if you want to preserve commit history and push new commits.
- Keep local external binaries, API usernames, private data, and bulky sequencing files outside git. Recreate local dependencies from `requirements.txt`, `Dockerfile`, and README.

## Onboarding prompt (suggested)
"Read CLAUDE.md, PROJECT_HANDOFF.md, README.md, the Python modules, tests, Dockerfile and Sprint 3 implementation. First perform a read-only audit. Explain current architecture and input/output schemas, identify what exists and what is missing from the planned shared variant model, compare existing methods to the assigned study, and propose three small, testable integration tasks in priority order. Run non-destructive inspection/tests only if necessary. Do not modify files, push commits, or deploy yet. Report discrepancies between handoff notes and actual code."
