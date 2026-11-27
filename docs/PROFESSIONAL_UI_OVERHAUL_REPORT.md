# Professional UI overhaul — report

**Branch:** `feature/professional-ui-overhaul` (local only).

**What was not done:**
- Nothing was pushed, merged, or deployed.
- No paid API call was made: every AI step used the offline mock provider, with `AI_ENRICHMENT_ENABLED=false`.

**Day-by-day log:** [PROFESSIONAL_UI_OVERHAUL_PROGRESS.md](PROFESSIONAL_UI_OVERHAUL_PROGRESS.md).

## 1. Verified recovery checkpoint

| Ref | Commit | What it is |
|---|---|---|
| `backup/sprint5-ui-reviewed-20261126` (new, local) | `f4521ca` | the reviewed application before this overhaul (homepage + publication review, results dashboard, Dockerfile fix, README); identical to `sprint5-finalization` on GitHub |
| `backup/sprint5-staging-validated-20261115` | `24f81fe` | unchanged earlier recovery point |
| `render-staging` (GitHub) | `8690561` | unchanged; production/staging untouched |

**Contents:**
- The working tree was clean when the checkpoint was made.
- `.env`, API keys, uploads, the real mmc2 workbook, and caches are ignored by `.gitignore`, and none is tracked.

**To return to the checkpoint:**

```
git switch backup/sprint5-ui-reviewed-20261126      # look at it
git switch -c restore-ui backup/sprint5-ui-reviewed-20261126   # or continue from it
```

## 2. Original usability problems

**Wording and labels**
- **Sprint numbers in place of data names:** they were the main labels everywhere: homepage cards, the progress pills ("4 · Run · Metadata enrichment (Sprint 4, optional)"), results titles ("Pooled Pathogen Sequencing — Sprint 3 + 5"), findings ("Sprint 5 Phase 2: …"), and figure tags.
- **Yes/No answers without detail:**
  - publication cards answered "Geographic information found? Yes" without saying where;
  - proposals had a status word but no indication of evidence strength.
- **Jargon in primary text:** "technical overdispersion", "Position numbering 1-based/0-based", "Genomic-temporal candidates: geography unresolved".

**Layout and noise**
- **Review page about 4,000 px tall:** the Run button was at the end, and every unavailable analysis had a table row.
- **Repeated chrome on every page:** "How this works" and the system-status table; two synthetic notices on the same page.
- **Overloaded results:** a 13-link navigation bar, nine annotation tiles, and findings repeating the headline counts and the limitations.

**Figures:** inconsistent styling (cream backgrounds, centered mixed titles), fractions on frequency axes, 110 dpi.

## 3. New design system (`templates/_styles.html`)

**Tokens**
- **Colors:**
  - one accent (teal `#0d6b75`) and navy headings;
  - neutral surfaces (page `#f4f6f8`, white cards);
  - status colors reserved for states: good, limited, needs attention, neutral.
- **Spacing and radius:** consistent scales.

**Components**
- primary and secondary buttons and link-buttons;
- inputs and file pickers;
- level chips (Required / Recommended / Optional);
- state chips (Available / Limited / Not available / Experimental);
- metric tiles;
- tables with sticky headers;
- disclosure (`details`);
- the four-stage progress bar;
- the results sidebar;
- the evidence-score meter;
- the consequence bar;
- the waiting banner.

**Accessibility**
- **Focus and contrast:** visible focus ring (`:focus-visible`), AA-contrast ink colors.
- **Semantics:** native radios, checkboxes, and `details` (keyboard operable); labelled inputs; `aria-label` on meters, bars, and the metric row.
- **Charts:** never color alone (patterns for unknown and unverified, text labels, legends).
- **Motion:** honors `prefers-reduced-motion`.

**Responsive layout**
- **Breakpoints:** 1050 px (sidebar becomes a top scrolling bar), 860 px (cards stack), 640 px (compact header and buttons, static action bars that never cover content).
- **Extras:** print styles; no new dependency.
- **Location:** the stylesheet lives in `templates/`, which the Dockerfile already copies.

## 4. Homepage changes

**Header and question**
- **Header:** title plus "Analyze pathogen sequences, genetic variation, and sequencing evidence to support public health surveillance."
- **Question:** **"What data would you like to analyze?"** with three cards:
  - **Individual pathogen sequences:** "Compare pathogen genomes and examine genetic relationships between samples."
  - **Pooled sequencing data:** "Analyze mutations, allele frequencies, sequencing support, and changes over time." Example: wastewater.
  - **Individual and pooled data:** "Compare genetic observations from individual and pooled sequencing sources." Notes that shared-variant comparison needs the same reference genome.
- **Each card:** its inputs with Required/Recommended/Optional and a workflow strip of what actually runs (see §5).
- **Automatic detection:** "Not sure? Detect my data automatically." stays the default, as before.

**Upload controls**
- **Placement:** directly below the choice; at 1920×1080 the whole step, up to the Review files button, fits on the first screen.
- **Relevant fields only:** only the chosen data type's fields are shown, grouped by source.
- **Recommended level:** pooled data now marks the reference genome and gene annotation as *Recommended*. This is a label only; MODE_NEEDS and the review rules decide what runs.
- **File help:** each file has "X — what is this?" with the requested sentence, a typical file name, an example download, and technical details nested inside.
- **Optional publication review:** a single checkbox, with "What happens to my data?" collapsed.

**Moved below the upload**
- examples ("No data yet? Try an example");
- file formats;
- "How this works";
- system status (collapsed).

## 5. Data-first workflow

**Progress bar** (in the header, every page): **Upload → Review → Analyze → Results**. The publication review appears as "Review · sample information", not as a separate stage.

**Card workflow strips** (lightweight HTML; only what the application does):

| Data type | Strip |
|---|---|
| Individual sequences | Upload → Align sequences → Compare samples → Results |
| Pooled sequencing | Upload → Check data → Analyze mutations → Results |
| Combined | Upload both sources → Verify compatibility → Compare evidence → Results |

**Pooled data:** the strip never shows read alignment. The upload help says raw FASTQ is not accepted.

**Waiting:**
- the existing waiting banner keeps the real elapsed time, no percentage, and the duplicate-submission guard;
- it is now styled to match;
- preview state `/preview/loading`.

## 6. Dataset-review changes

**Order of the page**
1. **Status first:** **Ready to analyze** or **Some information needs your attention**, with the required fixes listed.
2. **Recognized counts:** files, individual sequences or pooled samples, variant records, reference genome (and length), and samples with a collection date. These are actual values from the review.
3. **Main buttons:** Update review, and Run analysis (or Find and Check Publications / Skip). They are repeated in a sticky bar at the end.
4. **Files table:** compact; the detection evidence is behind "Why"; role menus are unchanged.
5. **"What can be analyzed":** Available, Limited, and Experimental, each in one line; Not available collapsed.
6. **Table-reading options:** collapsed unless a choice is needed (wide or base-count layout to confirm, numbering that matches better the other way, or a file problem).
   - The question now reads **"Do positions in this file start at 1 or 0?"**, with the exact 1-based/0-based labels beside it.
7. **Column mapping:** each file's columns, opened when an ambiguous column must be chosen.
8. **Collapsed details:**
   - the sample metadata check, with Required / Recommended / Optional per field and what is missing;
   - reference and metadata details;
   - previews;
   - the analysis plan by input file.

**Unchanged:** every mapping input, profile, conflict choice, and the `import_provenance.csv` record.

## 7. Publication and Claude evidence-review improvements

**Names and steps**
- **New name:** **Improve Sample Information** (Sprint 4 is named only in technical details).
- **Steps:** Find publications → Review findings → Apply supported improvements and continue.

**Outcome first** (examples):
- **H5N1-like case:** "No supported location improvements. The article was published before these samples were collected. Original metadata unchanged."
- **Failed retrieval:** "Article text unavailable — information could not be checked." It is never reported as "no location".
- **AI status:** "AI review not performed: no eligible sample-specific evidence was found."

**Publication cards**
- title, year, and link;
- **Collection information:** "Location mentioned: Maryland, Arizona" with *General study information only*, *Linked to this sample*, or *Not yet tied to a sample*;
- **Linked to your samples;**
- **Supported improvement:** No supported metadata improvement / Proposed / Changes applied / Contradicts the original metadata;
- **AI review:** Not performed / Performed / Offline demonstration (no AI call).
- **Details:** dates, retrieval, and identifiers are collapsed.

**Proposals**
- **Each card shows:**
  - original → proposed;
  - the **evidence support** meter and band with its number;
  - a "Can be approved" or "Cannot be approved" chip;
  - the blocking reasons.
- **Under "Supporting evidence and the reason for the score":**
  - the quotation, publication, and passage;
  - each score component with Supports / Missing / Contradicts;
  - the technical status.
- **Approval controls:** unchanged.

**Execution status in the technical details:** deterministic screening, Claude inference, offline demonstration, and retrieval failure are still distinguished there ("What ran", the run usage, the synthetic notice).

**Unchanged safeguards:** search, caching, rate limits, cost estimate, acknowledgement and access code, spending caps, quotation verification, chronology rule, association check, and human approval. Nothing calls Claude to produce a score.

## 8. Confidence-scoring methodology and limitations (`literature/evidence_score.py`)

**An evidence support score, 0–100, per proposed field and sample.** It is the sum of six components, each computed from values the workflow already recorded:

| Component | Max | Full points when | Reduced or zero when |
|---|---|---|---|
| Sample–publication association | 30 | the sample's own record links the article (30); the article text names its identifier (25) | study-level link only (10); possible association (5); none (0) |
| Value tied to this sample | 25 | the quotation, or a sample-to-site table, names this sample | inferred (8); ambiguous (4); not the collection site or a contradicted association (0) |
| Quotation verified | 20 | the quotation is in the cited passage and contains the value | value missing from the quotation (8, contradicts); quotation not found (0, contradicts) |
| Date compatibility | 10 | not published before the collection | not checkable (5, missing); published before collection (0, contradicts) |
| Consistency with original metadata | 10 | fills a missing value or is more specific | nothing new (5); conflicts (0, contradicts) |
| Corroboration | 5 | separate association check agreed (3) + another publication proposes the same value (2) | not run or not found (missing) |

**Reading the score**
- **Bands:** High ≥ 80, Moderate 60–79, Low 40–59, Very low < 40.
- **Contradictions:** any component marked *contradicts* labels the proposal **Contradicted**, whatever its total. Missing evidence (*missing*) and contradictory evidence (*contradicts*) are reported separately.

**Rules**
- **The score never decides anything.** `Approvable` is still set only by `literature.verification.verify_fact` and the association check, and a person must approve.
- **Hard blocks are shown next to the score, whatever its value:** predating publication, unverified association, unsupported quotation, contradictory information, sample mismatch.
- **Reproducible:** the same inputs give the same score; it is tested.
- **Never fabricated:** there is no score when the AI review did not run (there are no proposals then). Claude's own confidence is never used.
- **Displayed with the note:** "Evidence support score; not a probability of correctness."

**Limitations**
- The weights are a documented judgment for a teaching prototype. They are not calibrated against labelled outcomes, so the score is not a probability.
- Corroboration counts agreeing proposals and does not check that the publications are independent studies.
- A quotation can still be misread by a person; approval remains essential.

**Example (synthetic preview):**
- a county named in the sample's own linked article scores **High — 98/100**;
- an article placing TST000002 in California while its record says South Dakota scores **Contradicted — 85/100**. It is blocked as "Contradictory collection information" even though its total is high.

## 9. Results-dashboard organization

**Header**
- the data-type title and status;
- the dataset file names, plus "Methods from project Sprints …";
- one **Download results** button;
- **metric tiles from calculated values:**
  - **Pooled:** samples analyzed, observed variants (distinct after QC), records passing QC, predicted protein-changing variants (missense + other coding; labelled as a sequence prediction, not an effect), and mutation-site series over time.
  - **Individual:** sequences analyzed, comparable pairs, related pairs meeting all criteria, potential clusters.
  - **Combined:** a shortened set including shared variants.

**Overview content**
- reference and collection dates;
- the main findings (no repeats of the tiles or limitations);
- important limitations;
- **"Analyses not available for this dataset"** (collapsed);
- collapsed details: what each count means, the results in words, connection details, and input completeness.

**Sections** (only those with content): Overview · Shared variants · Sample relationships · Genetic variation · Trends and geography · Sequencing quality · Advanced analysis · Downloads.
- **Wide screens:** a sticky sidebar that highlights the current section.
- **Narrow screens:** a scrolling bar.
- **Example:** pooled-only runs show no individual or shared-variant sections.
- **Publication review:** shown only when it was used (otherwise one small link in Downloads).

## 10. Figure-by-figure changes

**All figures**
- one style (white background matching the page, site ink colors, left-aligned bold titles, consistent label sizes, frameless legends);
- 130 dpi instead of 110;
- origin tags without sprint numbers.

**Per figure**

| Figure | Classification | Change |
|---|---|---|
| Variants along the reference genome | Primary (Genetic variation) | style; crowded tick rows from the previous pass kept |
| Mutation annotation overview | Primary (inside the annotation panel) | style; now preceded by an HTML consequence bar with counts and percentages, in neutral colors (missense is not shown as alarming) |
| Mutation frequencies over time with uncertainty | Primary (Trends) | VAF axes in percent when the scale is 0–1 |
| Sampling dates and sites | Primary (Trends) | style |
| Variant frequencies over time | Secondary | frequency axis in percent |
| Changes between dates | Secondary | frequency axis in percent |
| Read-depth distribution; depth and frequency uncertainty | Primary (Sequencing quality) | style |
| Coverage, geography | Unavailable for the current data when not supplied; replaced by a sentence | unchanged rule from the previous pass |
| PCoA | Advanced, primary when calculated | exploratory label kept |
| Grouping figures | Advanced, collapsed, experimental | unchanged; still not the default |
| Model comparison, hypothetical rho | Advanced, collapsed | the panel now leads with a plain sentence |

**Unchanged:** every figure remains downloadable, and no plotted value changed.

## 11. Redundant information removed

- **Repeated text:**
  - findings that repeated the tiles (sample counts, date range) or the limitations (uncertainty not estimated);
  - the duplicate synthetic notice on publication pages;
  - per-section "Details:" link lines (the sidebar replaces them).
- **Moved below the main content:** "How this works" and the system status on every page (collapsed).
- **Moved into "Screening counts and files":** the Sprint 2 summary grid.
- **Moved into "All annotation counts":** the nine annotation tiles.

## 12. Scientific terminology simplified (exact terms kept in details)

| Before | Now (primary text) |
|---|---|
| Technical overdispersion could not be estimated … | Additional sequencing uncertainty could not be estimated because repeated sequencing measurements were not provided. |
| Position numbering: 1-based / 0-based | Do positions in this file start at 1 or 0? |
| Genomic-temporal candidates: geography unresolved | Similar and close in time, but location too broad — "These samples are genetically similar and close in time, but their locations are too broad to confirm geographic proximity." |
| Cross-source comparison needs … | Individual-sequence and cross-source analyses — not part of this analysis: No individual sequences were uploaded. |
| Complete genome-wide coverage unavailable | Genome-wide coverage unavailable: coverage percentages … could not be checked. |
| Claude was not called because … | AI review not performed: … |
| Sprint 4 — AI Metadata Enrichment | Improve Sample Information |

## 13. Navigation improvements

- **Progress:** the four-stage progress bar on every page.
- **Toolbar:** labelled "Publication review" instead of "Sprint 4 steps".
- **Results:** sidebar with the current section highlighted (IntersectionObserver, no library); its scroll offset is measured only when it is a top bar.
- **Review page:** the main buttons at the top and in a sticky bar.
- **Phones:** action bars become static, so they never cover content.
- **Unchanged:** the back buttons, uploaded files during review, confirmed mappings, analysis state, and downloads.

## 14. PDF and download improvements

**Report (`analysis_report.pdf`)**
- a colored header band and page numbers on every page;
- dataset and methods lines;
- metric boxes with the same values as the website;
- section headings with rules;
- the executive summary, limitations, unavailable analyses, and count definitions from the previous pass;
- only the main figures;
- **page count:** mmc2 + FASTA + GenBank is still 10 pages.

**Browser print:** the print rules now also cover the new header, sidebar, and metric tiles.

**Downloads:** organized as before (one area, grouped by section, omitted files disclosed).

## 15. Before-and-after screenshots (`docs/professional_ui_screenshots/`)

| Before | After |
|---|---|
| `before/home_1280x800.png`, `before/home_full_1280.png` | `after/home_1920x1080.png`, `after/home_1280x800.png`, `after/home_pooled_1024x768.png`, `after/home_mobile_375x812.jpg` |
| `before/review_with_enrichment_1280.png` | `after/review_pooled_1280.png` |
| `before/publications_h5n1_like_1280.png`, `before/publications_eligible_1280.png` | `after/publications_h5n1_like_1280.png`, `after/proposals_evidence_scores_1280.png`, `after/proposals_mobile_375x812.jpg` |
| `before/results_pooled_1280_top.png`, `before/results_individual_1280_top.png` | `after/results_fontenele_1920x1080.png`, `after/results_fontenele_1280_full.png`, `after/results_fontenele_1024x768.png`, `after/results_individual_1280_top.png`, `after/results_combined_1280_top.png`, `after/results_missing_dates_1280_top.png` |
| — | `after/loading_banner_1280x800.png`, `after/report_pdf_page1.png`, `after/report_pdf_figure_page.png` |

**Browser-checked layouts**
- **Viewports:** 1920×1080, 1280×800, and 1024×768 (headless Chrome); 375×812 (built-in browser).
- **Phone overflow:** on phones the progress label and the floating action bar overflowed or covered content; both were fixed.
- **Ten states measured at 375 px** with no horizontal overflow: home, pooled and individual review, H5N1-like publications, conflicting proposals, retrieval error, and pooled, combined, individual, and Fontenele results.

## 16. Exact files modified

**New files**
- `templates/_styles.html`
- `literature/evidence_score.py`
- `tests/test_professional_ui.py`
- `docs/PROFESSIONAL_UI_OVERHAUL_PROGRESS.md`, this report, and `docs/professional_ui_screenshots/`

**Changed code and templates**
- `app.py`: MODES, UPLOAD_FIELDS wording and levels, the `plain` filter
- `templates/index.html`: header, review page, results overview, macros
- `templates/_upload.html`
- `templates/_readiness_step.html`
- `templates/_review_import.html`
- `templates/_literature.html`
- `templates/_status.html`
- `templates/_toolbar.html`
- `literature/review.py`: outcome-first wording, card labels, `found` line
- `literature_view.py`: score per proposal
- `integrated_view.py`: plain findings, consequence bar, figure width threshold
- `genomics/result_availability.py`: data-first titles, metric tiles, plain limitations
- `results_layout.py`: section names
- `genomics/report_exports.py`: report layout
- `genomics/figures.py`: drawing style only
- `validation/local_ui_preview.py`: new states

**Changed tests (wording and layout only)**
- `test_app.py`, `test_audit_p1_repairs.py`, `test_dashboard.py`, `test_dockerfile_copies.py`, `test_optional_real_ncbi_data.py`
- `test_final_polish_navigation.py`, `test_guided_workflow.py`, `test_homepage_sprint4_ui.py`, `test_literature_eligibility.py`, `test_literature_review.py`
- `test_literature_web.py`, `test_metadata_readiness.py`, `test_mode_upload.py`, `test_phase4a_web.py`, `test_results_dashboard.py`
- `test_sprint4_interface.py`, `test_sprint5_depth_aware.py`, `test_sprint5_phase2_web.py`, `test_sprint5_phase3_web.py`, `test_sprint5_phase4_web.py`
- `test_ui_navigation.py`, `test_upload_enrichment.py`

## 17. Automated test results

**Command:** `AI_ENRICHMENT_ENABLED=false python -m unittest discover -s tests`, with real MAFFT on `PATH` (`C:\Tools\mafft-win`) and `FONTENELE_MMC2` pointing to the local published mmc2.xlsx.

**Result: Ran 753 tests — OK (skipped = 7).**

**Where the 753 come from**
- 739 tests from before this overhaul;
- 14 new tests in `tests/test_professional_ui.py`:
  - **evidence score:** reproducible; the components sum to 100; never changes approval; contradicted and blocked cases; missing ≠ contradicting; scored per sample and field;
  - **publication page:** no score without an AI review; the place names and "General study information only";
  - **page wording:** no sprint names in the data choice; Required/Recommended/Optional levels; the four-stage progress; status and Run button before the review details; data-type results title, tiles, download action, and the collapsed unavailable list.

**Skipped tests:** the 7 skips are optional real-data tests whose files are not on this computer: `CRITS_CHRISTOPH_DIR`, `SCHUMANN_DIR`, `ANNOTATION_MPOX_GENBANK`, and the untracked real NCBI H5N1 files. The Fontenele and real-MAFFT tests **ran** in this configuration.

**How the old failures were resolved**
- **78 old assertions** failed after the redesign. All were wording or layout checks (for example "Step 2 · Review your dataset", "Pooled samples:</strong> 9", "Sprint 5 — Depth-Aware Variant Analysis", "Claude was not called because …"). They were updated to the new wording. **No calculated expected value was changed.**
- **One test fixed rather than reworded:** `tests/test_dockerfile_copies.py` now checks imports in a fresh interpreter (it had counted modules imported by other tests).
- **One test made deterministic:** `test_results_navigation_reaches_every_part` now disables MAFFT on purpose, because MAFFT may be installed.

## 18. Scientific output comparisons

**Method:**
- Every CSV download was compared by SHA-256 with the staging-validated baseline (a clean worktree of `145dc4c`, whose science equals `8690561` and `f4521ca`).
- Configurations: the integrated example, the Sprint 2 example, mmc2 + GenBank, and mmc2 + NC_045512.2 FASTA + GenBank.

**Result: 120 of 120 CSV files are byte-identical** (checked again after the final code change).

**PNG files change** because of the drawing style (white background, fonts, 120 dpi, percent tick labels). No plotted value changed.

**The evidence score** is a separate display calculation:
- it reads verification results and never writes to them (`test_the_score_never_changes_approval`);
- approval rules, chronology, quotation checks, and the association check are unchanged.

## 19. Performance measurements

**Measured locally** (Windows, real MAFFT) with the Flask test client:
- end-to-end request time (analysis and page);
- Python peak allocation (`tracemalloc`, which does not include matplotlib's C buffers);
- page size and on-demand PDF time.

| Run | Version | Analysis + page | Python peak | Page size | PDF build | PDF size |
|---|---|---|---|---|---|---|
| Integrated example | before (`f4521ca`) | 35.0 s | 14.8 MB | 1,673 KB | 0.7 s | 445 KB |
| Integrated example | after | 32.7 s | 15.4 MB | 1,791 KB | 0.7 s | 483 KB |
| mmc2 + FASTA + GenBank | before | 99.9 s | 156.9 MB | 2,968 KB | 0.8 s | 631 KB |
| mmc2 + FASTA + GenBank | after | 93.3 s | 157.1 MB | 3,190 KB | 0.8 s | 765 KB |

**Reading the numbers**
- **No new dependency:** the CSS is a template and the scripts are about 30 lines.
- **No extra calculation:** the score adds microseconds per proposal.
- **No network request.**
- **Same analysis time.**
- **Figure resolution:** a first attempt at 130 dpi made the mmc2 page 25% and the PDF 55% larger. It was reduced to 120 dpi, giving +7% page and +21% PDF size, to respect the Render Free instance.

## 20. Remaining issues

- **No human study yet:** there has been no usability test with a first-time researcher.
- **Evidence-score weights:** they are a documented judgment; they should be reviewed with the instructor, and they cannot be calibrated without labelled examples.
- **Long pages:** a few long sections remain; Sequencing quality has many collapsed details, and the combined example's notice and sequence-comparison note still sit above the results.
- **Wide figures:** the large heatmaps still scroll sideways inside their boxes on phones (by design, so labels stay readable).
- **Visual check of the figures:** done on screenshots at the sizes above, not on a projector.
- **Unchecked states:**
  - real paid-Claude output (deliberately not run);
  - the optional Crits-Christoph, Schumann, and mpox datasets, which are not on this computer, so their tests were skipped.

## 21. Opening the local preview

```
python validation/local_ui_preview.py          # then open http://127.0.0.1:5058/preview
```

**What it lists:**
- the homepage for each data type and the waiting banner;
- the review page (individual, pooled, combined, automatic);
- every publication-review state, plus the conflicting-evidence case;
- the proposal screen with evidence scores (one click, offline mock);
- the results for individual, pooled, combined, missing-data, and the Sprint 4 example.

**Real data:** the two Fontenele states need `FONTENELE_MMC2` pointing to a local copy of mmc2.xlsx, which is never stored in Git.

**Labels:** every preview page carries a purple "LOCAL UI PREVIEW" banner and the app's SYNTHETIC labels. The preview is never deployed.

## 22. Subsequent staging validation (after approval)

1. **Before any push:**
   - review this branch locally and run the full suite;
   - decide whether to commit it and where to push it (for example a new GitHub branch, as with `sprint5-finalization`).
2. **Deploy:** only with explicit approval; point the Render staging service at that branch.
3. **Check the hosted site:**
   - the homepage at desktop and phone widths;
   - the Integrated Example and the Fontenele upload (pooled; mmc2 + NC_045512.2 FASTA + GenBank): the results tiles 52 / 5,669 / 7,961 / 4,369 / 474;
   - the publication review on real NCBI data (the H5N1 records) with AI off;
   - the XLSX and PDF downloads;
   - the Render logs (no traceback, memory within the free instance).
4. **Paid Claude:** confirm it is still blocked without the key and cost approval; do not enable it for the test unless explicitly approved.

**PROFESSIONAL UI OVERHAUL COMPLETE — READY FOR MANUAL REVIEW**
