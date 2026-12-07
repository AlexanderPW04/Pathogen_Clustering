# Integration Implementation Log (Sprint 2 + Sprint 3)

This log records what was actually implemented to integrate the Sprint 2
individual-sequence pipeline and the Sprint 3 pooled-sequencing work into one
analysis, the research facts it relies on, and the remaining limitations. It
is not Sprint 4 work; Sprint 4 requirements had not been released. Newest
entries are at the bottom of the progress section.

## Research facts used (verified from the sources)

**Fontenele et al. (2021), Water Research 205:117710, PMC8464352** (read from the
Europe PMC full text, not from memory):

- 91 RT-qPCR-positive 24-h composite wastewater samples from 11 states, collected
  7 Apr to 16 Jun 2020, plus one negative control. Arizona location IDs include
  Guadalupe, G2, M1, Rural, and TP01–TP06; Kentucky (Louisville) IDs are S1–S9.
- Illumina HiSeq 2500, 2x100 paired-end reads. Reads were mapped with BWA-MEM
  to MN908947 (RefSeq NC_045512.2). Primers were soft-clipped with `ivar trim`
  (reads < 30 nt removed), with iVar's default sliding-window quality trimming
  (window 4, minimum PHRED 20).
- Coverage QC: positions with at least 10x depth at minimum base quality 20.
  Detailed analysis used samples with **> 90% genome coverage**: 52 of 91.
- Variant calling: iVar, minimum depth **20x**, minimum base quality **20**, **no
  minimum frequency** (population-level data), retained calls with iVar's
  Fisher's exact test **p < 0.05**. Problematic sites suggested by De Maio et al.
  (2020, as of September 2020) were removed; the site list is not in the paper.
- 5,680 unique SNVs (4,372 nonsynonymous, 1,308 synonymous, 246 nonsense, 64
  noncoding). "Novel" meant absent from GISAID clinical genomes on 17 Jun 2020
  (45,836 genomes) and checked again on 20 Nov 2020 (203,741 genomes); SNVs seen
  in only one wastewater sample were removed from the novel set.
- **PCoA (Section 2.6):** each sample is a matrix with one row per reference
  position and four columns (A, C, G, T frequencies). At each position the
  Yue–Clayton dissimilarity is computed between two samples; the per-position
  values are **summed across all genomic positions** into a pairwise distance
  matrix, followed by PCoA (Gower 1966). **If a frequency cannot be calculated at
  a position (zero depth), that position's dissimilarity is set to 0.** The paper
  does not print the Yue–Clayton formula; this project uses the standard
  definition from Yue & Clayton (2005): similarity = sum(a*b) / (sum(a^2) +
  sum(b^2) - sum(a*b)), dissimilarity = 1 - similarity.
- Fig 2A: SNVs per sample colored by state. Fig 2B: regression with 95% CI of
  SNV count against mean depth (model details not stated). Fig 3: novel SNVs by
  genome position, y = number of samples, red = positions with multiple
  variants. Fig 5: PCoA colored by state; Arizona PCoA with a gradient.
- Lineage comparison used GISAID genomes; the paper states that SNV linkage is
  not possible with short reads, so lineage support does not prove presence.
- Raw data: SRA BioProject PRJNA662596 (SRR12618464–SRR12618554, SRR13289969).
- The paper is internally inconsistent in a few places (11 vs 10 states; 10x vs
  ">10 reads"; 52/91 = 57% vs "~55%").

**Supplementary Table 2 (`mmc2.xlsx`)** headers, as documented by the Sprint 3
loader and README (the workbook itself is not in this repository): `SAMPLE`,
`COLLECTION_DATE`, `STATE`, `LOCATION`, `POSITION`, `REF`, `ALT`, `ALT_FREQ`,
`TOTAL_DP`, `REF_CODON`, `REF_AA`, `ALT_CODON`, `ALT_AA`, `BIN`,
`GLOBAL_FREQUENCY`, `USA_FREQUENCY`, `Sy/Ns`, `Annotation`,
`Novel SNVs based on Global frequency`,
`Identified in clinical derived-genomes after June 17th`. It has SNV records
only: no base quality, no Fisher p-values, no per-position coverage, and no
reference-allele counts at unreported positions.

**ZooPhy/radx** (inspected via the GitHub API and raw files): Python wrapper
around `bwa mem`, `samtools`, `ivar trim`, `ivar variants`, LoFreq, and Freyja.
**It has no license file**, so no code was copied. It contains no Yue–Clayton
or PCoA code and no link to the Fontenele paper. It was used only to confirm
the iVar TSV column names (`REGION, POS, REF, ALT, REF_DP, ALT_DP, ALT_FREQ,
TOTAL_DP, PVAL, PASS, REF_CODON, REF_AA, ALT_CODON, ALT_AA, ...`) and the
general mapping/variant-calling stage order.

## Progress

### Phase 0 — Branch integration (complete)

- Created local backup branch `backup/sprint4-before-integration` at `eb72013`.
- Merged `origin/sprint-3` (`1c2d59b`) into `sprint4-integration` with a merge
  commit; excluded the generated `tmp/pdfs/` guide scripts and PNGs and added
  `tmp/` to `.gitignore`.
- Adopted the uncommitted README refresh and changelog entry from the original
  `../sprint_2` working folder; committed `CLAUDE.md` and `PROJECT_HANDOFF.md`.
- Made the suite self-contained: the invented DEMO/NCBI-style example files are
  now in `tests/fixtures/`; the Flask state-only upload test generates its own
  records; the real-NCBI version is kept as an optional, clearly skipped
  integration test (`tests/test_optional_real_ncbi_data.py`).
- Result: 111 tests, all passing, 1 optional test skipped. With the untracked
  real files temporarily present, the optional test also passed.

### Phase 1 — Shared reference-based model (complete)

- `genomics/references.py`: one-record reference FASTA, SHA-256 checksum;
  different labels are accepted as one reference only when both supplied
  sequences are identical. Labels alone (MN908947.3 vs NC_045512.2) are not.
- `genomics/unified_schema.py`: shared sample and variant tables,
  `Variant_Key = Reference_ID:Position:Ref>Alt`, explicit status words
  (variant observed, reference base called, adequate depth not reported, low
  coverage, not covered, coverage unknown, reported but excluded by QC).
- `genomics/pooled_observations.py`: processed SNV rows -> shared table;
  optional per-position depth / A/C/G/T table; unlisted positions are unknown.

### Phase 2 — Reference-coordinate individual profiles (complete)

- `genomics/sequence_variants.py`: MAFFT aligns each sequence to the reference;
  the reference row defines 1-based positions; partial spans, N/IUPAC,
  deletions, insertions handled separately; mapping safeguard (>= 20 callable
  positions, >= 90% identity — prototype rule, not from the paper).
- Backbone changes (documented and tested): `align_sequences.run_mafft()`
  factored out with the identical command; FASTA validation accepts IUPAC
  ambiguity codes, which the p-distance treats exactly like N.

### Phase 3 — Pooled importer and paper QC (complete)

- `wastewater/processed_snv.py` keeps Supplementary Table 2 annotations as
  `Published_*`, reads iVar TSV (indels set aside visibly; `Source_*` columns),
  validates alternate read counts, records its input format.
- `genomics/quality_control.py`: paper preset (>90% coverage at 10x, depth >= 20,
  Fisher p < 0.05, no frequency cut-off, optional masked sites) applied only to
  supplied values; base quality reported as not verifiable; reference-base
  agreement added as a data-integrity check; paper vs exploratory modes; a
  method-reproduction report for every run.

### Phase 4 — Analyses and figures (complete)

- `genomics/temporal_analysis.py`: observation matrix (no unknown -> 0%),
  per-site trends with weekly least-squares slope, SNVs per sample, depth
  regression with seeded bootstrap band and permutation p-value.
- `genomics/diversity_analysis.py`: paper Yue–Clayton PCoA when A/C/G/T counts
  exist (validated on hand-computed examples; negative eigenvalues reported);
  otherwise a separately labeled exploratory Jaccard ordination.
- `genomics/figures.py`: SNVs per sample (Fig 2A analogue), depth vs SNVs
  (Fig 2B), genome positions (Fig 3), trajectories, heatmap, PCoA (Fig 5),
  cross-source categories, cross-source timeline, sequencing quality. The
  categorical palette passed the dataviz colorblind validator (contrast WARN
  for three hues is covered by legends, marker shapes, and table/CSV views).

### Phases 5–6 — Cross-source comparison and synthetic demo (complete)

- `genomics/variant_matching.py`: shared / individual-only / pooled-only /
  unresolved (either source) / incomparable, with dates, date-window pairs,
  carrier locations, precise-coordinate distances, and documented-profile
  overlap (never a lineage call).
- `examples/integrated/`: deterministic, entirely invented paired dataset with
  known answers (`EXPECTED_CATEGORIES`); `tests/test_integrated_example.py`
  checks every category, QC exclusions, trend arithmetic (0.20/week), PCoA.

### Phase 7 — Unified dashboard (complete)

- `templates/index.html` + `integrated_view.py` + `app.py`: one submission for
  individual, reference, and pooled inputs; eight sections; Sprint 2 results
  preserved verbatim; provenance; 10-minute in-memory CSV/PNG downloads;
  legacy Sprint 3 pages still linked. Rendered and inspected in a local
  browser preview with MAFFT mocked.
- `run_integrated_analysis.py`: the same analysis from the command line.

### Phase 8 — Optional offline raw-read workflow (template + converters)

- `offline_workflow/`: BWA-MEM / iVar trim / iVar variants / samtools
  template with the paper's settings (NOT run: tools not installed), and
  tested converters for iVar TSVs and `samtools mpileup` -> Q20 A/C/G/T counts.

### Phase 9 — Verification

- 164 tests: 162 passed, 2 skipped (real MAFFT absent; optional real-NCBI data).
- Mocked: MAFFT (pass-through or `tests/fake_mafft.py`) and GeoNames.
- Not verified here: a real MAFFT run, a live GeoNames call, a Docker build,
  the real `mmc2.xlsx` workbook, and the Render deployment.

### Phase 10 — Professor feedback: usability, formats, metadata, visuals (complete)

- **Checkpoint:** local tag `checkpoint/before-guided-workflow` at `ec1c017`;
  baseline 164 tests (163 passed with real MAFFT on PATH, 1 optional skipped).
- **Guided workflow:** `/review` stages uploads (30 minutes, temporary folder),
  inspects every file by content, and suggests a role only with stated
  evidence (shared IDs, reference names, explicit FASTA annotations, required
  headers). Ambiguous roles and columns must be chosen by the user. `/run`
  writes standardized copies and calls the unchanged loaders and analyses.
- **Formats:** gzip for FASTA/CSV/TSV/VCF (60 MB decompressed limit), TSV/TXT,
  SNV VCF (allele-specific AD, AO/RO, AF, iVar ALT_FREQ, single-sample INFO/AF;
  genotype-only and indel entries set aside and counted), several VCF or iVar
  files combined; FASTQ/SAM/BAM/CRAM refused with a pointer to the offline
  workflow.
- **Metadata:** role-specific header aliases; ambiguity blocks the run; unit
  checks (fraction coverage, percentage frequencies) block instead of
  rescaling; explicit FASTA `[key=value]` annotations fill absent columns with
  a recorded source; individual metadata needs only `Accession` + `Pathogen`
  (a stated pathogen is accepted on the review page); partial dates are not
  given a day.
- **Dashboard:** sections reordered (integrated first), each with purpose,
  statistics, figures, tables, limitations, and downloads; 13 new figures and
  improved genome-position and PCoA figures; per-sample cross-source evidence
  table; an analysis-status table for every run.
- **Performance:** `frequency_trends` and `observation_matrix` vectorized or
  hoisted; the real 7,973-record table runs in about 8 s instead of 106 s.
- **Real-data validation:** the real `mmc2.xlsx` (via the Europe PMC
  supplementary-files service; not in Git) matched the paper's 7,973 records,
  52 samples, 10 states, 24–793 SNVs per sample, D614G in all 52, and 4 novel
  SNVs in more than 8 samples; differences (5,677 vs 5,680 distinct SNVs, 589
  vs 548 multi-sample novel SNVs, 12 records below 20x) are reported in
  `ARTICLE_METHOD_VALIDATION.md`.
- **Real tools:** MAFFT (Windows build in `C:\Tools\mafft-win`) ran the
  synthetic example (same categories as the mocked tests) and the real H5N1
  data through the guided workflow (45 comparisons, 22 candidate pairs among
  9 samples, 0 strict clusters). GeoNames was not called live; Docker was not
  built (daemon not running).
- **Tests:** 204 tests, 202 passed, 2 optional real-data tests skipped by
  default (both passed when their files were supplied).

### Sprint 4 — AI literature and metadata enrichment (November 2, 2026)

Sprint 4 was requested on November 2, 2026 and builds on this integration
without changing its calculations. It adds the optional `literature/`
package and dashboard section 9; see `SPRINT4_AI_NLP_INTEGRATION_REPORT.md`
for the architecture, the extraction contract, cost controls, the synthetic
evaluation, and live-versus-mocked verification. Approved literature
locations enter the Sprint 2 date/distance rescreen only through the existing
`enrich_pairs` / `find_related_pairs` functions and the existing geographic
precision rules (state, county, and administrative areas stay too coarse).

### Usability redesign (November 2, 2026)

The website was reorganized around the three sprints without changing any
calculation. It adds a combined pipeline diagram, analysis-mode guidance,
top navigation with honest back navigation (deleted uploads are never
restored), a results overview with findings taken from the actual outputs,
progressive sections with chart-reading guides, and a step-by-step example of
one shared variant. Sprint 4 was narrowed to sample-collection metadata (the
surveillance-context statements were removed). See the top section of
`PROJECT_HANDOFF.md`.

### Comprehensive audit P1 repairs (November 15, 2026)

`docs/SPRINT3_SPRINT5_COMPREHENSIVE_AUDIT.md` found four P1 problems; each was
repaired without changing any scientific calculation and has a regression test
in `tests/test_audit_p1_repairs.py`:

1. Reading uploads is bounded: a cell and column check before a CSV/TSV is
   parsed (`genomics/file_formats.check_table_size`), worksheet rows are counted
   with their header rows, the Docker image lowers `MAX_WORKSHEET_CELLS` to
   1,500,000, and inspection/review/preparation run one at a time
   (`genomics/input_inspection.one_at_a_time`).
2. Downloads escape formula-like text (`genomics/spreadsheet_safety.py`).
3. Review runs the analysis's own pooled-table validation
   (`input_inspection.pooled_validation_review` calls `load_processed_snvs`),
   so what Run would refuse is shown in Step 2 with Run disabled; a run that
   produces nothing returns to Step 2 and keeps the uploads. Validation rules
   are unchanged; the metadata-date message now shows an example value.
4. Segment, chromosome, and seqid columns are reference columns, and one
   stated reference is refused when another column names several sequences.

### Label spellings counted together, look-alike IDs warned (December 4, 2026)

User decision: "Standardize texts since that can improve operations and
understanding", scope data values, behaviour "Merge labels, warn on IDs".
Design and the lead's rulings: `.claude/specs/standardize/DESIGN.md` and
`RULINGS.md`.

- One key rule (`genomics/label_spelling.py`): runs of spaces become one space,
  the ends are trimmed, capital letters become small (`str.lower()`).
- Change of counting semantics: in the surveillance overview, Location_Name,
  Typing_Scheme, Typing_Version and Genome_QC_Rule spellings that differ only by
  that key are one label (a version within its scheme). The first build also
  merged Genotype within its scheme and version; Amendment 1 (next entry)
  removed that the same day. Before, each spelling was its own label, and
  "DEMO-TYPING" beside "demo-typing" made the composition "not combined". The
  shown spelling has the most rows (ties: first by plain string comparison).
  "Not stated" is never merged. Every output names what was counted together; stored and exported values are not rewritten. No threshold
  and no scientific calculation changed; the worked examples (8 / 6 / 4, 10 / 8 /
  6, 11 / 7 / 5) are unchanged.
- IDs are never merged. Look-alike Specimen_IDs, representative IDs and sequence
  record IDs are warned about (one-off review and results page, study batch
  preview, command-line message); nothing is refused because of them.
- No refusal changed: two rows of one specimen that differ only in spelling are
  still refused, in one-off registers and in study batches (ruling Q3).
- Site and typing addresses, the declared typing scheme and the declared QC
  policy compare by the key; retained reports and saved analyses made before the
  change keep their counting, and the study page says so.
- Tests: `tests/test_label_spelling.py`.

### Amendment 1: genotype names counted exactly as written (December 4, 2026)

User's words (verbatim), in reply to the warning that genotypes written AA, Aa
and aa would be counted together: "Dont change everything we still need to keep
meaning. Like for things that shouldnt matter generally like meta data like
sample name or something right we cant just change the meaning of the nucliotide
changes". Rulings: `.claude/specs/standardize/AMENDMENT_1.md` (it wins over the
standardize `DESIGN.md` and `RULINGS.md`).

Reading (the lead's, not the user's words): counting spellings together is for
descriptive names only (site, typing scheme name, typing version name, QC rule
name). A genotype is a typing result: its text is the scientific call, capital
letters can carry meaning, and it is compared exactly as written.

What changed:

- A1: `Genotype` left `MERGED_FIELDS` in `genomics/label_spelling.py`; a new
  `SEPARATE_FIELDS = ("Genotype",)` names it. Genotype values are never
  rewritten in the counting copy. Scheme and version spellings are still
  settled first, so a genotype is counted inside its merged typing context with
  its own exact text. For a register whose only spelling differences are in the
  Genotype column, the overview's numbers (cards, composition, per-context
  tables, weekly counts, ranking, CSV counts) equal those of the code before
  this work.
- A2 and A3: look-alike genotype names (same counted scheme and version,
  different text, same key) are reported, never merged
  (`lookalike_labels` in `genomics/surveillance_overview.py`). A written
  "unassigned" is not a look-alike of "Unassigned". The overview object holds
  `label_spellings = {"merged": [...], "separate": [...], "text": ...}`,
  decided on the rows before any filter.
- A4: the note adds, for example, "Genotype names are counted exactly as
  written, because capital letters can carry meaning: in DEMO-TYPING (DEMO-v1),
  “Genotype A” (1 row) and “genotype  a” (1 row) are counted as separate
  genotypes. If they are one genotype, correct the register." The provenance
  label is now "Label spellings"; the one-off review heading is "Label spellings
  (information; this does not stop the analysis)".
- A5: the overview CSV has one `label_lookalike` row per look-alike genotype
  name (its rows; no numerator, denominator or percent).
- A6: the time-chart caption no longer says genotype spellings are counted
  together; it says "Genotype names that differ only in letter case or spaces
  are counted separately." when look-alikes exist in the charted context, and
  the scheme or version sentence only when the chart's own scheme or version
  was merged.
- A7: the one-off review names look-alike genotype names before the run.
- A8: a saved study's overview shows the same note after a commit (same
  object); the batch preview does not list look-alike genotype names (known
  limit, `docs/SURVEILLANCE_CAPABILITIES.md`).
- B1 (`studies/ingest.py`, `registered_representative_warnings`): a batch that
  clears a specimen's registered representative no longer gets the warning that
  a sequence record matches that representative only when letter case is
  ignored (the batch removes that link, so advice about linking it was wrong).
- Wording of the field guide, the upload hint and the documents corrected.

What did not change: merging of site, typing scheme, typing version and QC rule
names and everything built on it (address filters, typing contexts, declared
context and QC policy compared by the key); every ID warning other than B1;
the refusal of two different rows of one specimen; stored values; retained
reports. No module that reads sequences, alleles, positions or frequencies was
touched. Example (Batch A with DEMO-SP003 written "genotype  a"): cards 8 / 6 /
4 (66.7%); Genotype A, genotype  a, Genotype B and Unassigned 1 / 4 (25.0%)
each; typing coverage 3 / 4 (75.0%). Tests: `tests/test_label_spelling.py`.

### Surveillance overview simplified (December 6, 2026)

A later change on this branch, made on December 6, 2026 after commit
`5bce444`. Owner's request (verbatim): "We need to keep the dashboard for this
simplistic and understableable for the other part that isnt from the main
sprints.", answered "Yes, simplify it" to six proposed changes. Design:
`.claude/specs/simplify/DESIGN.md`; logs and checks in the same folder
(`build_progress.md`, `repair_progress.md`, `verify_*.md`, `verify_final.md`).

The six changes (overview block only, `templates/_surveillance_overview.html`
and `templates/_styles.html`):

1. T1: one muted data line (`#sv-data-line`) replaces the five-line label list
   above the cards: data source, scope (with "Whole register (no filter)" on a
   one-off run), "Register snapshot <date>" (or "not supplied"), and
   "Temporary analysis: results stay about 10 minutes" on a one-off page or
   "Analysis run <time>" on a retained report. The one-off analysis time is in
   the provenance block under "Data and methods" and in every export.
2. T2: the notes that qualify the numbers (outcome source, pooled specimens,
   label spellings) moved below the charts. The pooled note is one line
   ("Pooled specimens are counted separately: … Pooled data never give
   individual genotypes.") with the link note in a closed disclosure "How
   pooled rows are linked to the pooled analysis", which prints open.
3. T3: the export links and "Copy summary" moved from beside the heading to a
   share row ("Share this overview", not printed) below the notes. On a
   saved-study page the sentence on what the export buttons give is in that
   row (same text and conditions; new macro `export_note`).
4. T4: each chart's "In numbers" line is out of view on screen (class
   `visually-hidden`), read by screen readers and printed; data-table titles
   carry their dates ("Data table: 4 weeks, 2026-03-02 to 2026-03-23") and an
   accessible name with the chart's title.
5. T5: "simulated" is said once in the data line (the badge "Simulated
   records"); register values, the page banner, the summary and the exports
   keep their wording.
6. T6: one plain sentence under the cards (`#sv-lead`), for example "Of 8
   individual specimens received, 6 were sequenced and 4 yielded an accepted
   representative genome (genome recovery 4/6 = 66.7%). QC and genotype
   outcomes are as reported by the laboratory."

The one Python change (`genomics/surveillance_overview.py`): the code that
builds the outcome sentence was moved out of `summary_text()` into a helper
`outcome_sentence(overview, with_snapshot=True)`, which `summary_text()` now
calls, with the constant `LAB_REPORTED`. `build_overview()` stores
`overview["summary_lead"]` (the sentence without the snapshot, then
`LAB_REPORTED`) when there are cards. It is not in `SUMMARY_KEYS` or
`SUMMARY_EXTRA`, so it is never exported. An overview saved earlier has no
`summary_lead`, and its page shows no such sentence. Repairs after review (same
day): the share row is a labelled group, the two data tables have different
accessible names, the data line uses the block's width, and the lead sentence
grows with the browser's text size.

What did not change: every number, denominator, threshold and validation rule;
`overview["summary"]` (the same text for every input; CODE review and tests
with stored expected texts); the export files (CSV, PNG, overview PDF and
report PDF compared below; the workbook and `analysis_summary.json` are made by
unchanged export code, and a test checks that `summary_lead` is not in the
JSON, CSV or PDF text); the Sprint 2 to 4 sections of the results page;
nothing under `studies/`, `wastewater/` or `literature/` (CODE, `git diff`).

Measured on the synthetic surveillance example (RAN, test-client pages of
`HEAD` and of the changed tree; text in closed disclosures and out-of-view text
not counted): words from the heading "Surveillance overview" to the first
chart, 166 before and 113 after (165 and 109 without the " · " separators),
against the design target of about 105; words of the whole block, desktop /
phone with the chart hint, 369 / 387 before and 345 / 363 after.

Verified by the final check (`.claude/specs/simplify/verify_final.md`; RAN
unless stated):
- Test modules with the real MAFFT: `tests.test_results_layout`,
  `test_surveillance_overview`, `test_overview_scope`, `test_label_spelling`,
  `test_generality`, `test_register_mapping`, `test_mode_upload`,
  `test_results_dashboard`: "Ran 320 tests in 675.152s", OK;
  `tests.test_study_integration`, `test_specimen_relabel`,
  `test_study_corrections`, `test_study_retention`, `test_studies`: "Ran 228
  tests in 896.030s", OK. New tests: `SimplifiedOverviewTest`
  (`tests/test_results_layout.py`), `SummaryLeadTest`
  (`tests/test_surveillance_overview.py`), and one each in
  `tests/test_label_spelling.py` and `tests/test_study_integration.py`.
  Nine deliberately broken copies of the code (one per repaired finding) were
  each caught by a test.
- Sample exports made again with
  `validation/make_surveillance_sample_exports.py` equal
  `docs/surveillance_evidence/sample_exports/` apart from the run time (CSV,
  overview PDF and report PDF text, PNG pixels outside the two time lines).
- Headless Chrome on one Windows computer (RENDERED): at 1440 x 900 the data
  line is 2 lines and the four cards, the sentence and the top of the charts
  are in the first screen; no sideways scrolling at 1440 or 360 px. Captures:
  `docs/surveillance_evidence/screenshots/simplified_one_off_results_*.jpg`.
- `git diff --check` clean; changed files keep their line endings.

Not met or not checked:
- At 360 x 800 the data line of the synthetic example is six lines (128 px), so
  only the labels of the first cards show at the bottom of the first screen,
  not their numbers; the design target "first card inside the first screen at
  360 px" is not met (owner's decision: shortening the line changes its
  wording).
- 113 words before the first chart against the target of about 105 (owner's
  decision).
- The new disclosure title "How pooled rows are linked to the pooled analysis"
  stays 16 px at a larger browser text size, as older disclosure titles do.
- Whole suite after this change (RAN, December 7, 2026, real MAFFT, an empty
  private temporary folder): first run "Ran 1430 tests", 1 failure,
  `test_homepage_sprint4_ui.LocalPreviewTest.test_every_preview_state_opens_and_is_labelled_synthetic`.
  Cause, not this change: `validation/local_ui_preview.py` wrote its mock
  answers file to the temporary folder only when started as a program, so the
  test passed only where an earlier manual preview had left that file (the
  failure reproduces on a copy of commit `5bce444` with an empty temporary
  folder). The script now writes the file when it is loaded. Second run on
  the same tree with that fix: "Ran 1430 tests in 2873.381s", "OK (skipped=1)".
- Not checked: print or PDF of the
  changed page; the Copy summary script in a browser after the button moved;
  saved-study pages and retained reports in a browser (only through the tests
  above); widths other than 1440 and 360 px; screen-reader output (only the
  markup was checked).

## Remaining limitations

- Exact PCoA needs genome-wide A/C/G/T counts, which `mmc2.xlsx` does not
  contain; the paper's counts would have to be regenerated from SRA reads.
- No GISAID comparison or PANGOLIN lineage support; historical novelty is only
  shown when the source table provides it.
- Base-quality filtering, primer trimming, and the De Maio masked-site list
  cannot be verified from processed records.
- Regression model details are not stated in the paper; the bootstrap band and
  permutation p-value are this project's choices.
- The individual mapping safeguard (20 callable positions, 90% identity) is a
  prototype rule and should be tuned for real genomes.
- Pooled site labels are never geocoded; cross-source geography is contextual.
- Hosted uploads are limited to 10 MB; large tables need the command line.
- Role and column detection relies on headers, shared identifiers, and
  explicit annotations; an unusual table may need its role chosen by hand.
- VCF files without allele-specific depth or frequency values (for example
  genotype-only consensus VCFs) cannot be used as pooled frequencies.
- The exploratory PCoA of the real supplementary table explains little
  variation per axis (4.8% on axis 1) and must not be read as the paper's
  Yue–Clayton result.
- The relationship network uses a simple circular layout and is drawn only
  for 40 or fewer sequences.

## Recommended next steps (candidates for Sprint 4, once its requirements are known)

1. Build and run the Docker image, then repeat the real-MAFFT example checks
   there (done locally on Windows; not yet in Docker).
2. Enter the paper's Table 1 coverage and mean depth as pooled metadata for the
   52 samples to reproduce the coverage filter and the Fig 2B regression (the
   `mmc2.xlsx` import itself is now verified).
3. Assemble SARS-CoV-2 consensus genomes from a comparable place and period
   with NC_045512.2 for a real cross-source comparison.
4. Optionally regenerate A/C/G/T counts from SRA PRJNA662596 offline for the
   exact paper PCoA.
