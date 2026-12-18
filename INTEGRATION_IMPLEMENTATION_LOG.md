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

### Visitor uploads: a register alone gives the overview (December 7, 2026)

A later change on this branch, made on December 7, 2026 after commit `add09ce`
(the simplified overview block). The hosted staging site runs `add09ce` (updated
on December 7, 2026) and does not have this change.
Owner's request of December 6, 2026 (verbatim): "we need a working example
where people can upload and test things and have a actual dashboard that
works." Design, critique, rulings and build records:
`.claude/specs/accounts/` (`design_A_visitor.md`, `critique_A_visitor.md`,
`RULINGS.md`, `build_A/progress.md`, `build_A/repair_progress.md`,
`build_A/verify_*.md`, `build_A/verify_final.md`).

The two validation rule changes below are the coordinator's reading of the
owner's request (the owner did not word the rules); they were reported to the
owner, who confirmed on December 7, 2026 that both stay as built. Each is
named in a code comment where it is applied and in its test names.

Rule V-A1, a register alone in the one-off upload
(`genomics/input_inspection.py` `register_alone_review`, `review_dataset`;
`app.py` `run_genomic_analyses`, `mode_check`;
`genomics/result_availability.py` `register_only_run`, `DETAILED_ROLES`).
- Old: a register uploaded alone was refused ("The surveillance sample register
  is used together with individual sequences or pooled variant files; add those
  files, or the register alone cannot be analyzed.", or with saved studies on
  "A sample register cannot be analyzed on its own here. …"). A register with
  only a reference FASTA, or with a reference and a file that needs a partner,
  was ready and ran: the page was headed "Individual Pathogen Sequences" with
  "0 linked" and no detailed section, and the other file was unused.
- New: a valid register with nothing else, or with only a reference FASTA, is
  ready. The review says "1 file recognized as surveillance sample register
  only.", plans "Surveillance overview from the sample register", and notes
  that the register alone gives the overview only (and that the reference is
  checked but not used without sequences or a pooled variant table). The run
  gives a page titled "Surveillance sample register" with the badge "Overview
  only", built with `build_overview(linked=False)`: cards, plain sentence,
  charts, notes, exports, "Data and methods"; no run-count line, no findings
  column, no "Unavailable analyses" block, no "Counts and their definitions"
  without a reference; sample matching "Not applicable" in the analysis plan
  and the report PDF, which leaves out its empty "Executive summary" and "Main
  findings" headings. Any other file in use that needs a partner (sample
  metadata, a per-position table, pooled-sample metadata, an annotation,
  variant profiles, masked sites) keeps the review not ready with a problem
  naming the file and what it needs; a file set to "Not used" does not count.
  Only an upload with no sequences and no pooled variant table reaches this
  page: a failed sequence comparison or pooled analysis with a register still
  returns the review with "Your files are still on the server" and keeps the
  files. A saved study's run is never shown as overview only.
- Reason: the owner's request above; a visitor with only a register gets the
  dashboard part that the register supports, and nothing uploaded is left
  unused without being named.
- Tests (`tests/test_register_mapping.py`): `RegisterRouteTest`
  `test_v_a1_a_register_alone_is_ready_and_planned_as_overview_only`,
  `test_v_a1_the_saved_study_pointer_is_under_the_ready_text_only_when_saved_studies_are_on`;
  `RegisterAloneTest` `test_v_a1_a_register_alone_in_the_auto_detect_box_gives_the_overview`,
  `test_v_a1_a_register_alone_in_the_register_field_gives_the_overview`,
  `test_v_a1_a_register_with_a_reference_gives_the_same_page_and_names_the_reference_as_not_used`,
  `test_v_a1_the_report_pdf_names_the_register`,
  `test_v_a1_files_that_need_a_partner_keep_the_review_not_ready_and_are_named`
  (nine mixes), `test_v_a1_an_unrecognized_or_refused_file_beside_a_register_is_named_as_not_used`,
  `test_v_a1_a_file_set_to_not_used_does_not_count`,
  `test_v_a1_two_registers_get_the_one_register_problem_and_no_overview_note`,
  `test_v_a1_a_metadata_upload_without_a_register_stays_not_ready`,
  `test_v_a1_an_invalid_register_alone_still_blocks_with_its_own_problems`,
  `test_v_a1_a_register_alone_with_enrichment_ticked_renders_without_a_preview`,
  `test_v_a1_a_failed_sequence_comparison_with_a_register_returns_to_the_review`,
  `test_v_a1_a_failed_sequence_comparison_with_a_reference_and_a_register_is_unchanged`,
  `test_v_a1_a_saved_study_run_is_never_shown_as_overview_only`;
  `DetailedRunsUnchangedTest` (two tests: the integrated and surveillance
  examples keep heading, data line and scope; the summary and counts of a
  register do not depend on a pooled table). Also
  `tests/test_mode_upload.py` `test_v_a1_register_field_alone_reaches_review`
  and `tests/test_study_integration.py` `RegisterOnlyTest.test_v_a1_the_upload_page_and_the_register_alone_message_lead_to_saved_studies`.
- Decided by the coordinator (December 7, 2026; kept as built): a register
  beside a file the app does not recognize (suggested "Not used") or cannot
  read ("Not accepted") is ready and gives the overview-only page. No run ever
  analyzes such a file, and each one is named with its reason in the files
  table, as beside sequences. Pinned by
  `test_v_a1_an_unrecognized_or_refused_file_beside_a_register_is_named_as_not_used`.

Rule V-A2, a table that looks like a register is never left out silently
(`genomics/surveillance_register.py` `REGISTER_ONLY_FIELDS`, `register_like`;
`genomics/input_inspection.py` `inspect_table`, `suggest_roles`,
`review_dataset`).
- Old: a table with register-like headers but no recognizable Specimen_ID or
  Sample_Kind column was unrecognized; the app suggested "Not used" and Run was
  enabled, so the file could be left out without a word.
- New: when such a table has at least three register fields by name or
  documented alias, at least one of them register-specific, and a required
  field missing, the review names it ("<file> looks like a surveillance sample
  register (it has …) but has no X column under this name or a documented
  alias. Choose 'Surveillance sample register' …, or choose 'Not used' … If it
  is sample metadata, choose its role instead."), its role select shows
  "Choose…", and Run waits for a choice. The candidates (how files are
  recognized) did not change; the saved-study batch form is unchanged.
- Reason: a visitor whose register has other headers should be told, not get a
  run without it.
- Tests (`tests/test_register_mapping.py` `RegisterHintTest`):
  `test_v_a2_renamed_headers_in_the_auto_box_are_named`,
  `test_v_a2_a_renamed_register_alone_gets_its_hint_without_the_generic_lines`,
  `test_v_a2_a_missing_sample_kind_is_named`,
  `test_v_a2_all_three_mistakes_are_named_then_reported`,
  `test_v_a2_choosing_not_used_runs_without_the_file`,
  `test_v_a2_a_three_field_metadata_like_table_without_a_register_only_field_gets_no_hint`,
  `test_v_a2_recognition_is_unchanged_for_every_example_and_fixture_table`
  (candidates and suggested role of 26 example and fixture tables equal those
  read on the tree before this change).

Clearer register messages (wording only; the same registers are refused or
accepted, with the same rows, warnings and opening words): row messages name
the row, the specimen and the value as written, for example "… must be
YYYY-MM-DD (no date is guessed): row 3, SYN-SP002, '2026-13-09'. Write dates as
YYYY-MM-DD, for example 2026-03-09."; values and IDs are cut to 40 characters
and at most 6 rows are listed, then "and N more"; a missing Specimen_ID or
Sample_Kind column adds what to add. Tests: `RegisterMessageTest` (eight tests,
including `test_the_same_rows_are_refused_as_before` and
`test_the_review_page_shows_the_message_and_escapes_the_value`) and
`tests/test_studies.py` `CumulativeImportTest.test_the_batch_preview_names_the_row_the_specimen_and_the_value`.

Upload page (locally the default view got shorter; where the app runs on
Render it is 3 words longer than before; counts below):
- Wording removed to make room for the new lines: the Auto-detect hint "Upload
  any mix of files; each one is recognized from its contents." (the lead above
  the selector says it) and "Nothing is analyzed yet." beside "Review files".
  The help "Select all files at once." under the file box was removed as well
  and then put back by the coordinator, because a second choice in a browser's
  file box replaces the first (test `tests/test_usability_pass.py`
  `test_the_file_box_says_to_select_all_files_at_once`).
- The register field is shown in Auto-detect with the badge "Optional"; the
  Auto-detect file box lost `required` in the HTML (no JavaScript change) and
  its badge reads "Required without a register". An upload with no file gets
  the heading "The files were not reviewed." and "Choose one or more files to
  upload. …". Tests: `tests/test_mode_upload.py`
  `test_register_field_is_visible_in_auto_detect`,
  `test_the_auto_box_is_not_required_and_its_badge_says_so_truthfully`,
  `test_an_upload_with_no_file_gets_a_plain_message`.
- Example button: "No data yet?" now has one button, "See an example dashboard
  (simulated data)" (form field `show_example_dashboard`), which runs the
  bundled synthetic surveillance example and shows the results at once,
  labeled simulated; the other four examples are in a closed "Other examples
  (4)". `run_surveillance_example` keeps its two steps for scripts and has no
  button. The run code was first moved unchanged into `run_staged` and tested,
  including the busy-server case. Tests: `tests/test_surveillance_overview.py`
  `ExampleDashboardTest` (`test_example_dashboard_button_goes_straight_to_results`,
  `test_the_dashboard_equals_the_two_step_example`,
  `test_example_dashboard_waits_when_the_slot_is_taken`,
  `test_upload_page_shows_one_primary_example`) and `tests/test_mode_upload.py`
  `test_run_waits_when_the_slot_is_taken_and_keeps_the_files`.
- Limits line above "Review files": "Up to 20 files, 10 MB in total. One
  analysis at a time; uploads kept up to 30 minutes, results up to 10 minutes,
  sometimes less." (the results wording is the results page's). Only where the
  app knows it runs on Render (`studies/config.py` `running_on_render()`, the
  `RENDER` variable the study settings already read; no new setting) it adds
  "This free server sleeps when idle, so the first page can take about a
  minute." That sentence repeats Render's documentation; the wake-up time was
  not measured. Tests: `tests/test_usability_pass.py` `LimitsLineTest` (four
  tests) and `UploadPageSafetyTest` (no new script, inline event or external
  address, the same security policy; the page not longer than before locally,
  and at most 3 words longer with `RENDER` set).

What did not change: every number, denominator, threshold and calculation; how
files are recognized (the candidates); saved studies; the exports of runs with
sequences or a pooled variant table (the sample exports made again with
`validation/make_surveillance_sample_exports.py` equal
`docs/surveillance_evidence/sample_exports/` apart from the run time: CSV, the
text of both PDFs, and the PNG pixels outside the two time lines; the images
inside the PDFs were not compared pixel by pixel);
`templates/_surveillance_overview.html` and `templates/_styles.html`
(byte-identical).

Verified (`.claude/specs/accounts/build_A/verify_final.md`; RAN unless stated):
tested locally on one computer with the Flask test client and simulated files
(the synthetic register and test fixtures), real MAFFT, through
`.claude/specs/run_tests.sh`: `tests.test_register_mapping`, `test_mode_upload`,
`test_usability_pass`, `test_surveillance_overview`, `test_results_layout`,
`test_overview_scope`, `test_label_spelling`, `test_generality`,
`test_results_dashboard`, `test_homepage_sprint4_ui`: "Ran 391 tests in
746.969s", OK; `tests.test_study_integration`, `test_studies`,
`test_study_corrections`, `test_study_retention`, `test_specimen_relabel`: "Ran
229 tests in 907.839s", OK; `tests.test_professional_ui`: "Ran 14 tests", OK.
Two deliberately broken copies of the code (a partner-needing file treated as
exempt; a saved-study run treated as a one-off run) were each caught by a
test. Visible words
of the upload page's default view, counted with the test's own counter (closed
disclosures count their title only) after "Select all files at once." was put
back: before, 195 with saved studies off and 218 with them on (the same with
`RENDER` set); after, 183 and 206 locally, 198 and 221 with `RENDER` set, where
the 15-word sleep sentence is shown. Headless Chrome on one Windows
computer against the application running locally with saved studies on
(RENDERED): the upload page at 1440 and 360 px, the review of a register alone
at 1440 px, and the overview-only results page at 1440 and 360 px, with no
sideways scrolling; captures `docs/surveillance_evidence/screenshots/visitor_*.jpg`.
`git diff --check` clean; changed files keep their line endings.

Whole suite on this tree, after the help line was put back (RAN by the
coordinator on December 7, 2026, with an empty private temporary folder and the
real MAFFT): "Ran 1481 tests in 3018.359s", "OK (skipped=1)". The two
upload-page captures were taken again after the help line was put back.

Not checked: the hosted site (the sleep
sentence and the example button's run time there were not measured; the
design records that the two-step surveillance example took 25 s there on
December 6, 2026); widths
other than 1440 and 360 px; separate broken copies for three of the repaired
test findings (their tests run in the batches above); the pixels of the images
inside the PDFs.

### Sign-in with Google for invited people, safer sessions (December 7, 2026)

A later change on this branch, made on December 7, 2026 after commit `add09ce`;
the hosted staging site runs `add09ce` and does not have it (saved studies stay
switched off there). It builds on the visitor-upload change above.
Owner's request of December 6, 2026 (verbatim): "We also need to integrate
accounts and sso and the use of memory retention peraccount session so it can
persist". The owner's answers: sign-in "Google account"; who may sign in "Only
people I invite"; hosting "Build and test locally first". Design, critique,
rulings and build records: `.claude/specs/accounts/` (`design_B_signin.md`,
`critique_B_signin.md`, `RULINGS.md`, `DECISIONS.md`,
`build_B/RULINGS_BUILD.md`, `build_B/progress.md`,
`build_B/repair_progress.md`, `build_B/verify_*.md`). How it works for users and
administrators: `docs/PERSISTENT_STUDIES.md` ("Sign-in").

Google sign-in was built and tested on this computer with a simulated Google
(locally made tokens and a fake token endpoint); it has not been tried against
Google itself, and it is not configured on the hosted site, where saved studies
are still switched off. The ID token is checked as OpenID Connect allows for a
token received directly from Google over a verified HTTPS connection: its
signature is not checked. Only SQLite was used; PostgreSQL has still not been
run.

What was built, step by step (tests in brackets):
- B1: `manage_studies.py migrate` creates a missing SQLite folder; `verify`,
  `backup` and `retention-report` still refuse a missing database and create
  nothing (`tests/test_studies.py`
  `DatabaseAddressTest.test_migrate_creates_a_missing_sqlite_folder`;
  `tests/test_study_retention.py`
  `StorageAndSignInTest.test_checking_or_backing_up_a_missing_database_creates_nothing`,
  extended).
- B2: a `postgresql://` or `postgres://` address is rewritten to
  `postgresql+psycopg://` before SQLAlchemy and Alembic see it
  (`studies/db.py` `engine_address`;
  `DatabaseAddressTest.test_a_provider_postgres_address_uses_psycopg`, which
  only builds an engine; no PostgreSQL server was contacted).
- B3: every checked password attempt computes one scrypt hash (a fixed dummy
  hash for an unknown name), and the wait after failed attempts: 3 free
  failures per user name, then 2 s doubling to 300 s, HTTP 429 inside the wait,
  a record forgotten 15 minutes after its last failure, at most 10,000 names,
  never a lock, the server never sleeps (`studies/auth.py`). The attempt is
  counted before the hash in one locked step (`start_attempt`).
  `PASSWORD_SIGN_IN=off` hides the password form and makes
  `POST /studies/login` answer 404 (`studies/config.py` `password_sign_in`).
  Tests (`tests/test_sign_in_security.py`): `PasswordSignInTest` (nine tests,
  including `test_every_checked_attempt_hashes_once`,
  `test_the_fourth_failure_starts_a_wait_and_a_success_clears_it`,
  `test_the_wait_doubles_and_stops_at_300_seconds`,
  `test_records_are_forgotten_after_15_minutes_and_capped`,
  `test_parallel_attempts_are_counted_before_the_password_is_checked`,
  `test_the_wait_is_checked_and_the_attempt_counted_under_one_lock`,
  `test_the_sign_in_form_is_refused_without_its_csrf_token`),
  `FailureRecordResetTest` (two tests; critique M1: `auth.clear_all_failures()`
  is called in `StudyCase.setUp`), `PasswordSwitchTest` (two tests).
- B4: sign-in clears the whole cookie session before signing in
  (`study_views.sign_in`), and the page after sign-in is only `/studies` or an
  address under `/studies/` (`safe_next`). Tests: `SessionRenewalTest` (three
  tests).
- B5: a per-account counter (`users.session_version`, migration
  `0003_session_version`) is part of the sign-in cookie ("<id>:<counter>").
  Sign-out, `set-password`, `deactivate-user` and `reactivate-user` raise it, so
  every older copy of the cookie is signed out; a cookie from before the upgrade
  or a damaged one means signed out, never a 500. Signing out therefore ends
  that account's sign-in in every browser. Tests: `SessionCounterTest` (seven
  tests, including `test_a_copied_cookie_stops_working_after_sign_out`,
  `test_a_cookie_from_before_the_upgrade_is_signed_out`,
  `test_signing_in_elsewhere_keeps_other_sessions`).
- B6: migration `0004_external_identities` (tables `external_identities` and
  `invitations`; working downgrade; every user, study and membership row
  kept), `studies/sso.py` `normalize_email`, the `SSO_INVITED_EMAILS` setting,
  and the commands `invite`, `uninvite`, `list-invites`. Tests
  (`tests/test_sso.py`): `NormalizeEmailTest`, `InvitedEmailsSettingTest`,
  `InvitationCommandTest` (ten tests), `MemberFormTest`
  (`test_unknown_user_name_and_unknown_role_get_one_neutral_sentence`; ruling
  (l): the form already gave one sentence, so only the test was added),
  `IdentityMigrationTest` (two tests).
- B7: `sso.decide` (a pure function: the design's nine rules, the first match
  wins; never a merge by e-mail address), `look_up`, `apply_decision` and
  `sign_in_with_google` (one transaction; two sign-ins at the same moment never
  give a 500). Tests: `DecisionTest` (thirteen tests, one per rule plus
  `test_email_verified_false_or_missing_is_refused`,
  `test_the_same_email_from_another_issuer_is_not_merged`,
  `test_a_password_account_with_that_name_is_never_merged`,
  `test_no_refusal_names_an_account_or_an_address`), `ApplyDecisionTest`
  (thirteen tests, including `test_the_new_account_cannot_sign_in_by_password`,
  `test_two_new_accounts_never_share_a_password_hash` and three race tests).
- B8a: pure checks with no Flask and no network: `discovery_ok`,
  `pkce_challenge` (matches the RFC 7636 example), `claims_from_id_token` (never
  raises on a malformed token), `check_claims` (iss, aud, azp, exp, iat, nonce,
  sub). Tests: `DiscoveryAndPkceTest`, `ClaimCheckTest`.
- B8b: the settings `SSO_GOOGLE_CLIENT_ID`, `SSO_GOOGLE_CLIENT_SECRET`,
  `SSO_REDIRECT_BASE` (`studies/config.py` `sso_settings`, `redirect_base`), the
  calls to Google through one `requests` session (`trust_env = False`, the
  certificate check on, `allow_redirects=False`, 10 s), the routes
  `GET /studies/sso/<provider>` and its callback (`study_views.py`), and the
  sign-in page (`templates/studies/login.html`: the link "Sign in with Google
  (invited addresses only)" and "Signing out here does not sign you out of
  Google." only when Google sign-in is on). Five blank settings with one comment
  each in `studies.example.env`. Tests: `ProviderSettingsTest` (four tests),
  `PendingSignInTest`, `RouteTest` (thirty-eight tests, among them
  `test_invited_address_signs_in_and_reaches_my_studies`,
  `test_start_on_another_host_goes_to_the_configured_host_at_most_once`,
  `test_a_state_used_once_cannot_be_replayed`,
  `test_an_id_token_in_the_callback_address_is_ignored`,
  `test_every_call_to_google_refuses_redirects_and_keeps_tls_checks`,
  `test_password_sign_in_off_and_google_sign_in_still_works`,
  `test_sign_out_after_google_sign_in_ends_copied_cookies`,
  `test_an_account_switched_off_after_the_decision_is_refused`,
  `test_saved_studies_off_means_google_sign_in_is_off`). Every test with Google
  sign-in on replaces the module's HTTP session with a fake provider object;
  test values are `test-client-id`, `test-client-secret` and addresses at
  `example.org`.
- B9: these documents.

Existing tests changed, each for a stated reason: `tests/test_studies.py`
`StudyCase.login` reads the form token again after sign-in (the session is new;
ruling (o)); `StudyCase.setUp` calls `auth.clear_all_failures()` and removes
the sign-in settings from the environment (no assertion changed);
`tests/test_generality.py` `test_g10_deactivate_reactivate_and_set_password`
expects set-password's new sentence "The password of viewer was changed; every
open sign-in of viewer has ended."; `tests/test_study_retention.py`
`MigrationTest.test_a_populated_database_of_the_first_schema_upgrades_and_the_study_still_opens`
and `StorageAndSignInTest.test_the_pages_name_no_server_variables_and_the_disabled_state_is_plain`
were extended, nothing removed.

Rulings that changed the design (`build_B/RULINGS_BUILD.md`):
- No new package (ruling R3 of `DECISIONS.md` changed): the code flow is
  written with `requests`; the ID token is taken only from the token endpoint's
  answer and its signature is not checked (OpenID Connect Core 1.0, 3.1.3.7,
  item 6). The trade-off in two sentences is in `docs/PERSISTENT_STUDIES.md`.
- One provider, Google; no "second provider by settings". Another provider
  needs its own check (Microsoft does not promise a confirmed e-mail claim).
- No setting name and no secret on any page or in any log line (so the two
  warnings about `SSO_INVITED_EMAILS` and `SSO_REDIRECT_BASE` name neither).
- An uninvited address and an address Google has not confirmed get the same
  sentence: "This Google account cannot be used to sign in here. Only invited
  people whose e-mail address Google has confirmed can sign in. Ask the server
  administrator."
- The callback checks the pending sign-in, provider, state and age before
  Google's `error` and the code; the start moves the browser to the configured
  host at most once; a 502 with a plain sentence when Google's discovery
  document cannot be read.
- Signing out ends every sign-in of that account, on every browser (accepted
  consequence of the per-account counter).
- The wait numbers are built as designed and are a default the owner can
  change; a copied cookie lasting up to 31 days is documented only (no new
  lifetime setting).

Builders' choices that are stricter than the design (recorded in
`build_B/progress.md`): `safe_next` also refuses spaces and non-printable
characters; an `aud` list must be exactly `[client_id]`; `exp` and `iat` must
be finite numbers; a user name differing only in upper and lower case counts as
taken; `SSO_REDIRECT_BASE` also refuses `?`, `#`, `@`, `[`, `]`, a backslash,
`%`, port 0, an empty port and a host ending in `.`, and drops a written
default port; an unknown `PASSWORD_SIGN_IN` word keeps password sign-in on
with one warning; "Wait 1 second" in the singular. Two sentences the design did
not give: "Google sign-in cannot be reached just now. Try again in a minute."
(502 at the start) and "Open this site at its public address, then sign in with
Google again." (400 on a second wrong host).

What did not change: studies, roles, `membership_or_404`, the 404/403 rules,
CSRF on every POST, the 10 MB limit, escaping, the CSP (`form-action 'self'`;
the Google start is a link, not a form), nonce scripts, one-off analyses, the
examples, every number and validation rule of the analyses, the upload and
results pages, `templates/_surveillance_overview.html` and
`templates/_styles.html`. No self-registration and no password reset in the web
pages. `requirements.txt` is unchanged.

Verified (RAN unless stated; every run through `.claude/specs/run_tests.sh`
with the real MAFFT and Google simulated, no network):
- The builders wrote the tests first; the builders of B7, B8a and B8b and both
  repair rounds recorded the new tests failing before the code existed
  (`build_B/progress.md`, `build_B/repair_progress.md`; not re-run here).
- The final checker (`build_B/verify_final.md`): `tests.test_sso` with
  `tests.test_sign_in_security`, "Ran 124 tests in 92.370s", "OK"; the modules
  that sign in to saved studies (`tests.test_study_integration`,
  `test_studies`, `test_study_corrections`, `test_study_retention`,
  `test_specimen_relabel`, `test_generality`, `test_results_layout`), "Ran 342
  tests in 1271.101s", "OK"; the upload, review and results page modules
  (`tests.test_overview_scope`, `test_register_mapping`, `test_mode_upload`,
  `test_usability_pass`, `test_professional_ui`, `test_homepage_sprint4_ui`,
  `test_surveillance_overview`, `test_label_spelling`), "Ran 278 tests in
  287.768s", "OK". Deliberately broken copies of each repaired check and of the
  design's security checklist were caught by the tests, except two recorded in
  that file (a second line of defence that changes nothing visible, and one
  form of the lock that the second repair then pinned). A walk with the Flask
  test client of every refusal sentence and the wait, and one walk in headless
  Chrome against local servers on 127.0.0.1 with a stand-in Google page on
  `localhost` (the `SameSite=Lax` cookie came back on the return and the invited
  address reached My studies); captures in
  `docs/surveillance_evidence/screenshots/` (`signin_*`, `my_studies_*`,
  `after_fake_google_1440.jpg`). The sample exports made again equal
  `docs/surveillance_evidence/sample_exports/` apart from the run time.
- The confirmation of the second repair (`build_B/verify_confirm.md`):
  `tests.test_sso` with `tests.test_sign_in_security`, "Ran 127 tests in
  113.650s", "OK"; the saved-study modules above, "Ran 342 tests in
  1237.752s", "OK"; the page modules above, "Ran 278 tests in 287.898s", "OK";
  11 of 11 broken copies caught. `git diff --check` clean; each file kept its
  line endings.
- The documents step (B9), on the same code: `tests.test_sso` with
  `tests.test_sign_in_security`, "Ran 127 tests in 91.528s", "OK".
- The coordinator's review after the build (December 7, 2026) corrected two
  leftovers the last check had found: `studies/config.py` `redirect_base` now
  refuses a port written with leading zeros (`http://localhost:05000`) and a
  host with a letter outside ASCII (three cases added to the bad list of
  `test_the_redirect_base_must_be_https_or_a_local_http_address_with_a_port`),
  and the invisible zero-width space in the `next=` cases of
  `tests/test_sign_in_security.py` is now written as the escape `\u200b`.
  `tests.test_sso` with `tests.test_sign_in_security` afterwards: "Ran 127
  tests in 104.408s", "OK".
- The whole suite after this change and the coordinator's two corrections, run
  by the coordinator on this computer with the real MAFFT (December 7, 2026):
  "Ran 1611 tests in 2608.103s", "OK (skipped=1)".

Not checked: Google itself (no request to Google was made); the hosted site;
PostgreSQL; gunicorn with several workers; a real browser's cookie on Google's
real domain or on an https host; screen readers.

Open (written down as open, not done):
- A pending Google sign-in lives only in the browser's signed session cookie: a
  copy of the cookie made before the callback still holds it. Against the real
  Google, one-time use rests on Google's single-use code bound to PKCE. A
  server-side record of used sign-ins would be a design addition (per process
  only under several workers): the coordinator's decision.
- The development server (`python app.py`) prints the callback's `state` and
  `code` in its request log; the application's own log holds neither.
- With Google sign-in off and `PASSWORD_SIGN_IN=off` the sign-in page offers no
  way to sign in ("Sign-in with a password is switched off on this server.").
- Restoring a backup brings back the session counters of the time of the backup,
  so a cookie ended after the backup could work again. Adding 1 after a restore
  would not close this (the counter is compared for equality); a sound fix is a
  design choice for the coordinator. Until then the documents say: after a
  restore, change `SECRET_KEY`.
- The wait numbers, signing out on every browser and the 31-day copied cookie
  are defaults for the owner to confirm.

Known limits: PostgreSQL not run; not tried against Google itself; not
configured on the hosted site; the failure record of the wait rule is in the
memory of one worker process and a restart forgets it; no deletion of accounts
(deactivate instead); a copied cookie works until sign-out, deactivation or a
new password, for up to 31 days.

### Frontend overhaul, first build step: build tooling and one built stylesheet (December 7, 2026)

A later change on this branch, made on December 7, 2026 after commit `add09ce`
and after the visitor-upload and sign-in changes above; not committed, not
pushed, not deployed. Presentation files only: no Python outside `tests/` and
the check tools in `frontend/checks/`, and no route, form, calculation,
threshold, sign-in rule, database file, Python package or deployment file was
changed. `app.py` (with the Content-Security-Policy text), `Dockerfile`,
`requirements.txt` and `migrations/` are byte-identical to a copy of the tree
taken before the step.

Owner's request of December 7, 2026 (a pasted specification; verbatim copy in
`.claude/specs/frontend/USER_REQUEST.md`): "Implement a complete, professional
visual and interaction overhaul of our existing integrated genomic surveillance
website. This is a FRONTEND-ONLY task." It names the tools: TypeScript, React,
Vite, Tailwind CSS, a small shadcn/ui set, Plotly.js, TanStack Table. Design,
independent check and rulings: `.claude/specs/frontend/` (`DESIGN.md`,
`DESIGN_CHECK.md`, `RULINGS.md` F1 to F20; a ruling wins over the design).
Build records of this step: `.claude/specs/frontend/build_1/` (`progress.md`,
`verify_boundary_tests.md`, `verify_browser.md`,
`verify_cascade_consumers.md`, `verify_confirm.md`).

How the overhaul is built (rulings F1 to F19): Flask and the Jinja templates
keep every route and write every page; the new tools only build the files the
pages link from `static/app/`. The built files are committed, because the
Docker image has no Node and copies `static/`. The overhaul has five build
steps (foundation; header, settings and type; pages; charts; finish). This
entry is the first half of the foundation. It is meant to change nothing on a
page, so that every later change of looks can be told apart from the move.

What changed:
- New folder `frontend/` (the source; `frontend/README.md` explains each file).
  Five development packages at exact versions, all from registry.npmjs.org,
  with the install scripts of packages switched off (`.npmrc`): Vite 8.4.1
  (builds the files), TypeScript 7.0.2 (type check), Tailwind CSS 4.3.5 with
  its Vite plugin (used with the class prefix `tw:` and without its reset, so
  no existing class changes meaning) and playwright-core 1.65.2 (drives the
  installed Chrome for the style checks; not part of the site). `npm audit`
  reported 0 vulnerabilities on December 7, 2026. React, Plotly and the other
  named tools are added in the step that first uses them.
- `frontend/src/styles/`: the 789 lines that were the `<style>` block of
  `templates/_styles.html`, moved line for line: the `:root` variables to
  `tokens.css`, the rules to `components.css` in the same order, and one rule,
  `.upload-fields [hidden] { display: none !important; }`, to the end of
  `app.css`, outside every cascade layer. Reason: among `!important` rules one
  inside a layer beats one outside, so inside a layer it would beat the
  noscript rule of `templates/_upload.html`, and with JavaScript off the upload
  fields would stay hidden.
- `static/app/` (built, to be committed together with `frontend/`): `app.css`
  (about 66 kB), `favicon.svg`, `app.js` (empty until a later step; no page
  links it) and `build-manifest.txt`.
- `templates/_styles.html` (included by `templates/index.html` and
  `templates/studies/_layout.html` as before) now holds two links, the
  stylesheet and a browser-tab icon, instead of the style block.
- Build: `cd frontend && npm ci && npm run build` (Node 22.12 or later; tried
  with Node 22.18.0 and npm 10.9.3). It rewrites `static/app/` only. Tailwind's
  optimizer and Vite's CSS minifier are switched off: they rewrote rules
  (`background: transparent` became `background: 0 0`, `max-width` media
  queries became range syntax), which an independent check found as a
  difference in computed styles. The built rules are the source rules as
  written.
- Tests: new `tests/test_frontend_build_fresh.py` (10 tests, standard library
  only, no Node): the built files match the source and were not edited by
  hand, every `tw:` class of a template exists in `app.css`, the noscript
  override stays outside every layer, the build keeps the rules as written.
  New `StylesheetLinkTest` in `tests/test_results_layout.py` (every page links
  the stylesheet and the icon once and has no style block left). Four existing
  tests read a rule from the page's style block; they now check that the page
  links the stylesheet and read the same rule text from the source
  (`style_of` in `tests/test_results_layout.py`, the print test in
  `tests/test_results_dashboard.py`, one assertion each in
  `tests/test_generality.py` and `tests/test_final_polish_navigation.py`). No
  expected text changed.
- Check tools, not part of the site: `frontend/checks/` (`render_pages.py`
  renders the real pages with synthetic fixtures, a throwaway database and
  made-up sign-in settings, and never reads a local `.env`; `serve.py` serves
  them on 127.0.0.1 under the same Content-Security-Policy; `snapshot.mjs` and
  `diff_snapshots.mjs` record and compare every computed style).

The one visible change: the browser tab shows the site's mark as its icon (the
pages had no icon before).

Verified locally (observed on one Windows computer with Chrome 158; the browser
comparisons were run by two independent checkers of the build, records in
`verify_browser.md` and `verify_confirm.md`; the coordinator reviewed the
changes, reran the build-fresh tests with the optimizer switched back on, and
ran the whole suite):
- The moved text against the former style block: 789 lines, 0 differ.
- An independent before-and-after comparison on the running application
  (baseline copy and changed tree side by side, real headers): 38 page states
  (upload, review, results, publication review, saved-study pages, the three
  sign-in variants, legacy pages, 404) in 279 page-and-mode comparisons (1440
  and 360 px wide, JavaScript on and off, print, forced hover and focus,
  Plotly blocked), every computed property and the pseudo-elements. After the
  repair the only differences are the random ids Plotly gives its clip paths.
  Page heights, failed requests and console errors are equal; 0
  Content-Security-Policy violations on application routes.
- With JavaScript off, 16 of 16 hidden upload fields and hints are shown, as
  before; with JavaScript on, 0 of 16.
- `/static/app/app.css` is served as `text/css` with `Cache-Control:
  no-cache`; a page waits for it before painting (tried with a 3 s delay).
- A clean `npm ci --ignore-scripts && npm run build` in a scratch copy gives
  `static/app/` byte for byte; CRLF and LF checkouts give the same manifest.
- The new tests fail when they should (tried): a stale source, a built file
  edited by hand, an extra built file, a missing manifest, the noscript rule
  moved into a layer, the minifier or only the optimizer switched back on.
- The whole suite after this change, with the real MAFFT (December 7, 2026):
  "Ran 1622 tests in 2521.141s", "OK (skipped=1)".

Not checked:
- Any browser other than Chrome 158.
- A build on Linux (other native binaries of the build tools) giving the same
  bytes; the files in `static/app/` are the ones built on Windows.
- `/system-status`, `/preview/loading` and the error pages were not in the
  browser comparison (the error pages and the legacy pages never used the
  shared stylesheet).
- The Docker image and the hosted site with this change (not built, not
  deployed; `tests/test_dockerfile_copies.py` passes).

Known limits and things found:
- Supported browsers: cascade layers need Chrome or Edge 99, Firefox 97 or
  Safari 15.4; an older browser would show the pages unstyled (inferred from
  the feature's support tables, not tried).
- If `static/app/app.css` is missing or does not load, the pages show
  unstyled, and the header's mark, which has no size of its own, fills the
  screen. `static/app/` must be committed with `frontend/`. The mark gets its
  own size in the header step.
- A rendered page saved to disk and opened as a file is unstyled now (it links
  `/static/app/app.css`); no feature of the site does this. Evidence pictures
  are made through `frontend/checks/serve.py`.
- Comments that still name `templates/_styles.html` as the home of the rules:
  `templates/index.html:11`, `templates/_surveillance_overview.html:41`
  (corrected when those templates are next edited), `genomics/figures.py:34`
  and `genomics/report_exports.py:287` (Python, left alone in a frontend-only
  change). Older reports under `docs/` describe the state at their date.
- Found, not caused by this change (the same before and after): on a saved
  study's results page the interactive PCoA chart fails with "Cannot read
  properties of undefined (reading '0')" when its data has empty axes (a
  study of 3 samples); the static picture shows. It is a defect of the chart
  script and is planned for the chart step.
- Not built yet: colors as tokens with a dark set, the Light, Dark and System
  control, the shared header, the settings dialog, the restyled pages and the
  shared chart component.

### Frontend overhaul, first build step, second part: color tokens, a dark set, and the Light, Dark and System control (December 8, 2026)

A later change on this branch, made on December 8, 2026 after the first part
above; not committed, not pushed, not deployed. Presentation files only: no
Python outside `tests/`, and no route, form, calculation, threshold, sign-in
rule, database file, Python package or deployment file was changed. `app.py`
(with the Content-Security-Policy text), `Dockerfile`, `requirements.txt`,
`migrations/`, `static/charts/` and `static/vendor/` are byte-identical to a
copy of the tree taken before this part. Rulings:
`.claude/specs/frontend/RULINGS.md` F21 (before the build) and F22 (after
it). Build records:
`.claude/specs/frontend/build_2/` (`progress.md`, four `verify_*.md` notes,
`verify_confirm.md`).

What changed:
- Colors as tokens. Every hard-coded color in
  `frontend/src/styles/components.css` is now a named variable of
  `tokens.css`; 15 new variables each hold the value they replaced. Kept as
  written: the five consequence colors and the hatch pattern (the same in both
  themes) and the print colors.
- A dark set. `tokens.css` has a second block, `:root[data-theme="dark"]`
  inside `@media screen`, with a dark value for each color variable. A new
  small script, `static/app/theme-init.js` (806 bytes; source
  `frontend/src/appearance/core.ts` and `frontend/src/theme-init.ts`), is the
  first tag `templates/_styles.html` writes in `<head>`. Before the first
  paint it reads one key, `ugs.appearance`, from the browser's local storage
  and writes `data-theme` and `data-theme-preference` on `<html>`. Nothing
  stored, or a value it does not know, means System. It follows the system's
  light or dark setting while System is chosen and a choice made in another
  tab. It makes no request and writes nothing. With JavaScript off, and in
  print, every page is light. In dark, charts and static figures stay on a
  white area with dark text until the chart step. The three legacy pages
  (`environmental.html`, `wastewater.html`) do not include `_styles.html` and
  stay light.
- The control. `templates/_app_scripts.html` (new) loads `static/app/app.js`
  as a module with the page nonce; `templates/index.html` and
  `templates/studies/_layout.html` include it and write one empty element,
  `<div class="shell-mount no-print" data-island="shell-controls">`, at the
  end of the header. `app.js` draws a button there, "Appearance: System" (or
  Light, or Dark); its menu offers Light, Dark, System and the words "Saved in
  this browser." A choice applies at once and is kept under the one key
  `ugs.appearance` in this browser only: no request, no form, no reload,
  nothing stored on the server. This is the first React component on the site
  (`frontend/src/shell/`, `frontend/src/components/ui/`,
  `frontend/src/appearance/store.ts`, `frontend/src/styles/shell.css`). The
  sign-in page has neither `app.js` nor the control; it follows the choice
  through the init script and has exactly that one script tag.
- Frontend packages (exact versions in `frontend/package.json`; Python
  packages unchanged): react and react-dom 19.3.1, radix-ui 1.8.3 (the menu),
  class-variance-authority 0.7.1, clsx 2.1.1, tailwind-merge 3.7.3 and
  lucide-react 1.88.0 (one icon), and for development @vitejs/plugin-react,
  the React type packages, vitest 5.1.2 and jsdom 29.1.1. `npm audit` reported
  0 vulnerabilities on December 8, 2026. Built sizes: `app.css` 72.6 kB,
  `app.js` 343 kB (108 kB gzipped), `theme-init.js` 806 bytes.
- Tests: new `tests/test_frontend_tokens.py` (no color written outside the
  token file, the light values are the recorded ones) and
  `tests/test_frontend_appearance.py` (the init script is first in `<head>`
  with the nonce on every page; dark rules only for screens; the built scripts
  read and write the one key and make no request). The frontend has its own
  tests under vitest (61, among them a contrast gate over the token pairs);
  the Python command does not run them: `cd frontend && npx tsc --noEmit &&
  npx vitest run`.
- Existing tests changed, meaning kept: the script count on `GET /` is 6
  instead of 4 (`tests/test_usability_pass.py`; every tag still carries the
  nonce first); the sign-in page has exactly the one init script instead of no
  script (`tests/test_sso.py`); three comparisons of two pages "word for word"
  leave out the script nonce, which is new for every response, as they
  already left out the form token (`tests/test_sso.py` twice,
  `tests/test_sign_in_security.py` once); two pins in
  `tests/test_frontend_build_fresh.py` follow the new files.
- Check tools in `frontend/checks/`: new `contrast_sweep.mjs`,
  `first_paint.mjs` and `appearance_control.mjs`; `snapshot.mjs` takes more
  widths and records `<html>`; `diff_snapshots.mjs` now also compares where
  each element is. Before this repair it compared styles and sizes only, so
  the first part's "no difference" covered styles and sizes; that positions
  were equal there is inferred from them, not measured.

Light mode (ruling F21: it must not change in this step):
- With JavaScript off and in print: no difference on any page.
- With JavaScript on: on the upload, review and publication-review pages from
  900 px wide nothing moves. Below 900 px on every page with the control, and
  at every width on the results pages and the saved-study pages, the header
  has a 36 px row for the control and everything under it is 36 px lower. On
  those headers the top right corner is taken. Ruling F22 accepts this as an
  interim placement; the shared header of the next step gives the control a
  place in the header's own row.

Verified locally (observed on one Windows computer with Chrome 158, by the
builders, four independent checkers, a repair pass and an independent
confirmation; the coordinator read the changes, tried the control in the
application's local preview and ran the whole suite):
- Light, every computed style and position, 32 rendered pages at six widths
  (1440, 1100, 900, 899, 640, 360): 192 JavaScript-off files and 192 print
  files with 0 differences; the 182 JavaScript-on files that differ show only
  the header row and the header's `position: relative`. Print and
  JavaScript-off pages are the same whether dark is stored or not.
- Dark: 58 page pictures at 1440 and 360 px with no text under 4.5:1 and no
  control edge under 3:1 (the three legacy pages are not themed). The contrast
  gate passes every listed pair in dark; in light it lists the 11 pairs that
  fail today (control edges, the focus ring, two borders, one score band) for
  the next step, and fails if that list changes.
- First paint: 264 checks, 0 failed; no frame in the other theme.
- The control: 462 of 462 checks (mouse, keyboard, reload, other pages, two
  tabs, no request on a choice, only `ugs.appearance` stored, session storage
  and cookies untouched, typed form text kept, no overlap at six widths).
- 0 Content-Security-Policy violations; the policy text is unchanged; no
  inline script was added and nothing loads from another host.
- A clean `npm ci --ignore-scripts && npm run build` gives `static/app/` byte
  for byte. The new tests fail when they should (tried by mutation).
- The whole suite after this change, with the real MAFFT (December 8, 2026):
  "Ran 1651 tests in 2903.423s", "OK (skipped=1)".

Not checked:
- Any browser other than Chrome 158; a screen reader; touch input; a phone.
- Local storage blocked by a real browser (unit tests only).
- A build on Linux, the Docker image and the hosted site with this change.
- Whether the host compresses `app.js`.

Known limits and things found (each has a place in a later step; F22):
- The interim header row above. If `app.js` does not load, that row is empty.
  The control is the last Tab stop of the header although it is drawn first.
- `app.js` is read before the chart scripts, so a slow `app.js` holds the
  charts back (3 s in a trial); the tag becomes `async` in the next step.
- While a form is being sent the page marks every button busy, the control
  included, although it still works; corrected in the next step.
- In dark: chart areas are white blocks; the tinted blocks inside a card are
  faint (1.06:1); one legend color is 2.86:1 as a swatch; the browser's own
  slider track is faint. In light the 11 known contrast failures remain.
- Supported browsers for the control (inferred, not tried): Chrome or Edge
  111, Safari 16.4, Firefox 128.
- Found, not caused by this change: the interactive PCoA chart still fails on
  a saved study with few samples (chart step), and at 360 px the "working"
  banner is a tall narrow box (page step).
- Not built yet: the shared header, the settings dialog, the new type, the
  light-mode contrast fixes, the restyled pages and the shared chart
  component.

### Frontend overhaul, second build step: one shared header, a Settings dialog, IBM Plex and the light-mode contrast fixes (December 9, 2026)

A later change on this branch, built on December 8 and 9, 2026 after the first
build step above; not committed, not pushed, not deployed. Presentation files
only: no Python outside `tests/` and the check tools in `frontend/checks/`,
and no route, form, field, calculation, threshold, sign-in rule, database
file, Python package or deployment file was changed. `app.py` (with the
Content-Security-Policy text), `Dockerfile`, `requirements.txt`,
`migrations/`, `static/charts/` and `static/vendor/` are byte-identical to a
copy of the tree taken before this step. This is the first step that changes
how light mode looks, on purpose and only in the ways listed here. Rulings:
`.claude/specs/frontend/RULINGS.md` F23 and F24. Build records:
`.claude/specs/frontend/build_3/` (`progress.md`, four `verify_*.md` notes,
`verify_confirm.md`, pictures in `pictures/final/`).

What changed:
- One header. `templates/_header.html` (new) is the header of the upload,
  review and results pages (`templates/index.html`), of the saved-study pages
  (`templates/studies/_layout.html`) and of the sign-in page. Its words,
  links, progress steps and the sign-out form with its form token are the ones
  the pages had. New: a link "Skip to content" as the first Tab stop of every
  page, leading to `main#main`; a page title that names the step or page;
  `aria-current` on the current step and study link; a size on the mark, so a
  page whose stylesheet fails does not show a screen-filling mark.
- The header controls. The empty element that `static/app/app.js` draws into
  now stands in the header's own row, where the controls are seen, so the Tab
  order is the order seen. With JavaScript on, that place has the size of the
  drawn controls from the first paint (244 by 35 px), so nothing in the header
  moves when they arrive. With JavaScript off and in print it has no box. The
  script tag of `templates/_app_scripts.html` is `async`, so a slow `app.js`
  no longer holds back the charts. While a form is being sent, the header
  controls are no longer marked busy.
- A Settings dialog, opened by a "Settings" button beside "Appearance: ...".
  Its Appearance group works and shares the one stored choice with the header
  menu ("Saved in this browser."). Its twelve other rows are labelled
  "Planned", are shown disabled and do nothing: no request, nothing written to
  browser storage, no timer, no message, no Save button (tested with spies in
  the frontend's tests and with a request log in Chrome). The dialog takes the
  focus, keeps it while open, closes with Escape and returns the focus to its
  button; its list is a Tab stop named "All settings", so the keyboard can
  scroll it; on a narrow window it fills the window. The sign-in page has
  neither `app.js` nor the controls and still has exactly one script.
- Type. The site uses IBM Plex Sans (regular and semibold) and IBM Plex Mono
  from six font files of its own in `static/app/assets/` (107 kB together;
  SIL Open Font License texts in `static/app/licenses/`). Nothing is loaded
  from another host. Until the files arrive, text is drawn in the visitor's
  own Arial at Plex's width (a fallback face with no file), so no header
  changes its height when the fonts arrive. Sizes, line heights, corner radii
  and shadows are named variables in `frontend/src/styles/tokens.css`, and the
  page rules use them; sizes stay in rem. Prose keeps the line length it had
  (`--measure` is 63ch in Plex, 605 px; it was 70ch in the system font,
  604 px).
- Light-mode contrast. The edges of fields and secondary buttons, the warning
  border, the neutral border, the row hover, the arrow color and the three
  score bands have new light values; keyboard focus is a 2 px outline in one
  color on every control. The list of known light-mode contrast failures in
  `frontend/src/styles/contrast.ts` is empty: every listed pair passes in
  light and in dark. Dark: the tinted blocks inside a card now differ from the
  card as much as in light (1.10:1).
- Frontend packages added, for development only (the build copies their font
  files; exact versions in `frontend/package.json`; Python packages
  unchanged): `@fontsource/ibm-plex-sans` 5.3.1 and `@fontsource/ibm-plex-mono`
  5.3.2. The dialog comes from the `radix-ui` package already there.
  `npm audit` reported 0 vulnerabilities on December 9, 2026. Built sizes:
  `app.css` 82.3 kB, `app.js` 359 kB, `theme-init.js` 806 bytes.
- Tests: new `tests/test_frontend_header.py`, `tests/test_frontend_settings.py`
  and `tests/test_frontend_type.py`. The frontend's own tests are now 90
  (`cd frontend && npx tsc --noEmit && npx vitest run`; the Python command
  does not run them).
- Existing tests changed, meaning kept: the three word ceilings of the upload
  page in `tests/test_usability_pass.py` are 3 higher, for the words "Skip to
  content"; pins in `tests/test_results_layout.py` follow the header file, the
  `id` on `main`, the size variables (still rem) and the line-length value;
  the recorded light values in `tests/test_frontend_tokens.py` changed on
  purpose to the new ones; `tests/test_frontend_appearance.py` and
  `tests/test_frontend_build_fresh.py` follow the new files.
- Check tools in `frontend/checks/`: new `header.mjs`, `page_facts.mjs`,
  `settings_dialog.mjs`, `focus_seen.mjs`, `type_everywhere.mjs`,
  `chart_focus.mjs` and `opened_disclosures.mjs`.

Verified locally (observed on one Windows computer with Chrome 158, by three
builders, four independent checkers, a repair pass, a follow-up builder and two
independent confirmations; the coordinator compared every file by hash with
the tree before the step, read the changes, tried the header, both themes, the
menu and the dialog in the application's local preview, and ran the whole
suite):
- Every visible sentence, form, field, form token, link, heading and table of
  every rendered page equals the page before the step, apart from the skip
  link, the titles, the `id` on `main` and the header's own markup.
- When the header controls arrive late (`app.js` held back): no header part
  moves and no header changes its height, on 26 pages at six widths in light
  and dark (312 page views).
- When the fonts arrive late: no header changes its height (174 page views).
- Planned rows: every part of the twelve rows clicked, double-clicked and
  pressed with Space and Enter: 0 requests, storage, cookies, address and
  timers unchanged.
- Contrast sweep over the rendered pages at 1440 and 360 px: 0 failures in
  light and in dark. First paint: 264 checks, 0 failed. 0
  Content-Security-Policy violations; the policy text is unchanged.
- A clean `npm ci --ignore-scripts && npm run build` gives `static/app/` byte
  for byte. The new tests fail when they should (14 of 14 mutations caught by
  the second confirmation).
- The whole suite after this change, with the real MAFFT (December 9, 2026):
  "Ran 1701 tests in 3275.241s", "OK (skipped=1)".

Not checked:
- Any browser other than Chrome 158; a screen reader (also on the dialog's
  "All settings" region); touch input; a phone; a real print dialog.
- The fallback face on a system without Arial.
- The system status page in the check tools (it is added in the next step).
- A build on Linux, the Docker image and the hosted site with this change.

Known limits and things found (ruling F24 accepts the first four):
- On the publication review page at 360 px the page's own scroll ends 22 px
  lower than before the step when the fonts arrive after the scroll was aimed;
  the outcome stays in view.
- Late fonts can still move a paragraph below the header by a line, and a part
  inside a header whose height stays.
- Saved-study headers are 21 px higher at 900 px than before the step (brand,
  links and controls wrap there).
- If `app.js` never arrives although JavaScript is on, an empty space the size
  of the two buttons stays in the header.
- Flask on this computer serves the font files as `application/octet-stream`;
  Chrome accepts them. A font content type would need one line of Python,
  which this frontend-only work may not add; it is on the list of backend
  items for the final report.
- For later steps: focus outlines cut inside boxes that scroll sideways and the
  component sizes of the design (page step); chart text and the white chart
  areas in dark (chart step); print in a 360 px window (finishing step).
- Not built yet: the restyled pages, the image-figure dialog, the restyled
  study and legacy pages, and the shared chart component.

### Frontend overhaul, third build step: shared components, the restyled pages, an Expand dialog for image-only figures and the legacy pages on the shared stylesheet (December 10, 2026)

A later change on this branch, built on December 9 and 10, 2026 after the
second build step above; not committed, not pushed, not deployed. Increments
5, 6, 7, 8, 12 and 14 of the design. Presentation files only: no Python
outside `tests/` and the check tools in `frontend/checks/`, and no route,
form, field, calculation, threshold, sign-in rule, database file, Python
package or deployment file was changed. `app.py` (with the
Content-Security-Policy text), `Dockerfile`, `requirements.txt`,
`migrations/`, `validation/`, `static/charts/`, `static/vendor/`,
`templates/index.html`, `templates/_header.html`,
`templates/_surveillance_overview.html` and `templates/_study_header.html` are
byte-identical to a copy of the tree taken before this step (585 files
compared by sha256: 26 changed, 14 added, 0 removed). The only template edits
are `aria-labelledby="upload-title"` in `templates/_upload.html` (it named an
id no element had), the class `danger` on three buttons of the saved-study
pages, and the legacy pages' includes, header and `<main>` attributes. Built by
nine agents: three builders one after another, four independent checkers, a
repair and an independent confirmation. Ruling:
`.claude/specs/frontend/RULINGS.md` F25. Build records:
`.claude/specs/frontend/build_4/` (`progress.md`, four `verify_*.md` notes,
`verify_confirm.md`, `result_step3.json`; 288 before and after pictures in
`pictures/final/`, `INDEX.md` first).

What changed:
- Shared components (`frontend/src/styles/components.css`; table in
  `frontend/README.md`, "Shared components"): buttons in four kinds (primary,
  secondary, danger, disabled) with a pressed state; text fields and selects
  40 px high on a field fill of their own; 18 px checkboxes and radios; labels
  and notes at 14 px; notices with a 4 px rule on the left; badges without
  letter spacing; tables with 6 x 8 px cells; boxes that scroll sideways with
  room inside, where a focused element is scrolled into view whole
  (`frontend/src/lib/focus-in-view.ts`); the busy banner as wide as its words
  on a phone (it was a narrow box 180 px tall at 360 px). Three tokens are new:
  `--accent-active`, `--field-bg` and `--ink-disabled`.
- Upload, review, publication review and system status (increments 5 and 6):
  spacing of the forms and of the status panel; the evidence score meter's
  track has the controls' edge.
- Results page (increment 7), styles only: every chart image stands on the
  white figure surface (8 px of white around it, 8 px corners, a stronger edge
  in dark); a metric's number is 28 px (24 px at 760 px and narrower); a report
  that could not be prepared is shown as an attention notice. The order of the
  sections is unchanged.
- An "Expand" button under each image-only figure (increment 8;
  `frontend/src/figures/FigureExpand.tsx`, drawn by `app.js`). It opens a
  dialog with the same image, the same alt text and the caption as text. There
  is none in the surveillance overview, none beside an interactive chart and
  none on the retained report. Without JavaScript and in print the figure is
  the server's, with no gap; while a form is being sent the buttons are dimmed
  and open nothing.
- Saved-study pages and sign-in (increment 12): spacing rules scoped to their
  `<main>`; the three actions that discard or archive ("Discard", "Archive
  study (read-only)", "Label as simulated records (cannot be undone)") are
  drawn as danger buttons, with no confirmation step added; a long user name
  in the study bar wraps instead of widening the page.
- Legacy pages `/environmental`, `/wastewater` and `/wastewater-data`
  (increment 14): their own style blocks are deleted; they include the shared
  stylesheet, scripts and header (skip link, Appearance and Settings), so they
  follow the light or dark choice. Every word, form, link, table and image
  stays.
- Repairs after the four checks: `templates/_header.html` put back to
  byte-identical (two comment lines had been added); "Unavailable" badges
  without the notices' left rule; the fields of the advanced-settings
  fieldsets at the top; radios level with their words; a focus outline no
  longer cut at the window's lower edge.
- Tests: new `tests/test_frontend_references.py`,
  `tests/test_frontend_zero_and_missing.py`, `tests/test_frontend_results.py`,
  `tests/test_frontend_study_pages.py` and `tests/test_frontend_components.py`.
  The frontend's own tests are now 101 in 8 files
  (`cd frontend && npx tsc --noEmit && npx vitest run`; the Python command
  does not run them).
- Existing tests changed, meaning kept: `tests/test_frontend_tokens.py`
  records the light values of the three new tokens (no existing value
  changed); `tests/test_frontend_header.py`, `tests/test_frontend_appearance.py`,
  `tests/test_frontend_build_fresh.py` and `tests/test_frontend_type.py` now
  cover the legacy pages too (stricter, not weaker).
- Check tools in `frontend/checks/`: new `upload_modes.mjs`,
  `figure_expand.mjs`, `results_page.mjs`, `study_roles.mjs` and `study_app.py`
  (the live application with a throwaway study database); `render_pages.py`
  now renders 59 pages; `focus_seen.mjs` also fails on a cut outline.

Verified locally (observed in headless Chrome on one Windows computer by the
builders, the checkers, the repair and the confirmation; the coordinator
compared every file by sha256 with the tree before the step and read every
changed template line):
- Every heading, link, form, field, form token field, table cell, image alt
  and visible text of the 59 rendered pages equals the page before the step,
  apart from the upload pages' corrected reference and the legacy pages' added
  header lines (skip link, site name, lead sentence, "New one-off analysis",
  `#main`).
- A clean `npm ci --ignore-scripts && npm run build` (0 vulnerabilities) gives
  the 13 files of `static/app/` byte for byte, and a second build the same;
  `npx tsc --noEmit` exits 0; `npx vitest run`: 101 tests in 8 files passed.
- The 36 guard modules and the five new test modules in two runs:
  "Ran 492 tests", "OK" and "Ran 391 tests", "OK".
- Chrome checks: first paint 264 checks, 0 failed; Appearance control 522 of
  522; header 568 of 568; Settings dialog 774 of 774; chart focus 2 of 2;
  upload data types 732 of 732; figure Expand 328 checks, 0 failed; results
  page 252 checks, 0 failed; contrast sweep in light and in dark: 118 page
  pictures, 0 with failures, 0 Content-Security-Policy violations; 354 page
  views with 5526 disclosures opened, 0 scrolling sideways; 708 page views at
  six widths in light and dark, 0 scrolling sideways (the legacy pages' 15 px
  and 1 px are gone); Tab walk over 295 page views and 10180 stops, 0 without
  an outline, 0 covered, 0 cut; 0 kinds of text off the type scale.
- Four roles (owner, viewer, uploader, a user without a study) signed in
  through the real form: the forms and button-links each sees on 27 pages
  equal the record made before the step.
- The new tests fail when they should (mutations of the figure images, the
  danger buttons and the four repaired rules were caught).
- The whole suite after this change (2026-12-10):
  "Ran 1723 tests in 3101.507s", "OK (skipped=1)".

Not checked:
- Any browser other than Chrome; a screen reader; touch input; a phone; a real
  print dialog.
- Pages the check harness cannot render: error pages, an archived study, a
  flash message after a redirect, the upload page with `RENDER` set, the
  overview's scope filter with no match, a report without a detailed analysis.
- All 288 final pictures by eye (the confirmation opened 14 and checked the
  sizes and dates of all).
- A build on Linux, the Docker image and the hosted site with this change.

Known limits and things found (ruling F25):
- Accepted: the legacy pages have two `h1` (the header's site name and the
  page's own title) and two links to `/`; the page title is 24 px where a page
  has a title of its own (upload, legacy pages) and elsewhere the first heading
  is a section heading or the synthetic-example banner; numbers in server
  tables are not right-aligned (every cell keeps tabular numbers); tables keep
  6 x 8 px cells and small buttons are 2.2rem; the publication review's current
  step is an inverse pill in dark; the SYNTHETIC note of the enrichment report
  keeps its inline style; the Expand buttons are dimmed while a form is being
  sent; two print rules for the legacy pages were added in this step.
- For the chart step (step 4): a Tab stop now and then under the jump bar
  while a chart loads above it; the seven browser charts and their dark set.
- For the finishing step (step 5): after the skip link the first Tab stops'
  outline is 3.4 to 4.4 px above the window's top edge (already so before,
  now also on the legacy pages); printed legacy pages lose their form and the
  note inside it; print at 360 px still scrolls sideways (76 px); the 8 px of
  white around figures stays in print; long word values in summary tiles are
  drawn at the number size; `table.score-components` has no header cells (a
  template edit for the accessibility pass); page-title sizes looked at again.
- Not built yet: the shared chart component (step 4) and the print and
  finishing pass (step 5).

### Frontend overhaul, fourth build step: the seven interactive charts on one shared chart component, with a light and dark chart theme, a chart menu, an expand dialog and sortable data tables (December 10, 2026)

A later change on this branch, built on December 10, 2026 after the third
build step above; not committed, not pushed, not deployed. Increments 9a to
9h, 10 and 11 of the design, and item 13 of ruling F25. Presentation files
only: no Python outside `tests/` and the check tools in `frontend/checks/`,
and no route, calculation, threshold, chart-data file, Python package or
security policy was changed. `app.py` (with the Content-Security-Policy
text), every other Python file, `Dockerfile`, `requirements.txt`,
`migrations/`, `validation/`, `static/vendor/` and every template other than
`templates/index.html` are byte-identical to a copy of the tree taken before
this step (compared by sha256; 599 files before, 668 now). Built by ten
agents: a baseline agent, three builders one after another, four independent
checkers, a repair and an independent confirmation. Rulings:
`.claude/specs/frontend/RULINGS.md` F26 and F27. Build records:
`.claude/specs/frontend/build_5/` (`progress.md`, four `verify_*.md` notes,
`verify_confirm.md`, `result_step4.json`; 112 before and after pictures and
4 chart files saved from a dark page in `pictures/final/`, `INDEX.md` first).

What moved:
- The seven browser charts of the results pages (read depth, sampling
  timeline, PCoA, sequencing depth and frequency uncertainty, genome
  positions, frequencies over time, changes over time) moved one by one from
  the JavaScript modules in `static/charts/*.js` to TypeScript in
  `frontend/src/charts/`: one shared chart component (`Plot.tsx`, our own
  wrapper over Plotly; `ChartFrame.tsx`; `ChartMenu.tsx`; `ExpandDialog.tsx`;
  `DataTable.tsx`; `theme.ts`; `export.ts`; `mount.ts`; `data.ts`) and one
  folder per chart. They are drawn by `static/app/app.js`, which loads one file
  per chart from `static/app/chunks/` only when that chart is near the window.
  `static/charts/` is deleted (all nine files).
- Plotly stays the one vendored file
  `static/vendor/plotly-basic-2.35.2.min.js` (no Plotly package from npm);
  its script tag now carries the page's nonce as its first attribute.

What did not change:
- No Python, route, calculation, threshold, chart-data file or security
  policy. The browser still only draws, filters, sorts and bins values the
  server sent; pooled frequencies and individual carrier shares stay separate
  figures.
- For the same view, every CSV download is byte for byte what it was, in the
  same row order, whatever the data table's sort.
- The server's PNG of every chart stays: it is what print, a PDF, a page
  without JavaScript and any failure (Plotly or the chart files not loaded)
  show, as before.

How parity was shown:
- Before the move, a baseline agent recorded every chart's numbers, words,
  controls, CSV downloads and failure cases with a new check tool
  (`frontend/checks/chart_numbers.mjs`) on the 8 results pages that have
  browser charts: 117 step files, 559 CSV downloads, 2123 traces and 42069
  drawn x values; a second run and a run on a second render gave 0
  differences, and a changed depth in a copy of a chart file was caught (107
  differences).
- After each of the moves 9a to 9h the comparison gave 117 files and either
  0 differences or 72, all 72 being the one PCoA sentence on the three
  saved-study pages (below); the first views at 360 px and in dark differed
  only in that sentence's 6 lines. Interactions the tool does not cover (box
  select, box zoom, the panel buttons, the 4-mutation limit, the Source
  switch, links between charts) were scripted on the trees before and after
  and gave identical output. The changes-over-time re-run was sent to the
  running preview application before and after: same request body, content
  type, texts, notice and results.
- After the theme and the frame (increments 10 and 11) and the repair, the
  comparison with the baseline gave 26825 differences (theme 6516, style
  13829, data 332, words 3497, python 499, computed 2152); every difference
  of a kind not allowed was read by hand and is one of the changes listed
  below. The confirmation's own reading of the drawn data on the 8 pages, in
  light and dark at 1440 px: 1836 trace fields equal, 31 CSV files
  byte-identical, 0 console errors; the only differences are the PCoA
  sentence and, at 360 px, two axis titles broken onto two lines.

Visible differences (all intended):
- A saved study's PCoA with no axis of positive eigenvalue (the synthetic
  saved study: 3 samples) no longer reports a program error. It reads: "The
  interactive chart is not available: no PCoA axis has a positive eigenvalue
  for this result, so there are no axes to draw. The static chart below
  shows the stored result." The static PNG stays shown.
- Uploaded text in a trace name, a tick label or hover text (site names,
  sample IDs, genes, protein changes, band names) prints as written: a site
  called `<b>North</b>` shows those characters instead of bold text and
  cannot become a link; a quote in hover text shows as a quote instead of
  `&quot;`. The synthetic data contain none of these characters.
- A missing value can no longer be drawn at 0 in two figures (frequency by
  depth, frequencies over time); the server sends no such rows today, so no
  page changes.
- If the file of a mutation chosen later cannot be loaded, the chart shows
  the usual failure sentence with its PNG (before, it stayed as it was).
- If the re-run's answer has an unexpected form, the status line reads "The
  server's answer has an unexpected form. The results shown are unchanged."
  instead of a JavaScript error message. Real answers give the old texts.
- Charts in dark are dark: the chart area is the theme's chart paper (white
  in light, the card's colour in dark) with round corners; the PNG figures
  stay on white. In light too, the x axis is a grey line (#8a96a3) with
  ticks outside and no vertical grid; text is IBM Plex Sans, 12 px (hover
  13 px, a narrow plot's legend 10 px); lines are 2 px; markers are at least 8 px. A count axis whose top
  is 10 or less has one tick per count.
- Colours that Python sets (site, base, category and width colours, the
  PCoA date scale) are unchanged in both themes; a filled marker in one of
  them now has a thin grey edge. In dark, the colour swatches beside legend
  words get a thin grey border.
- A legend shows only for two or more series, in a row of its own above the
  plot (under 560 px: under the plot); the chart grows to make room. On a
  narrow plot an x-axis title wider than the plot is broken onto two lines
  with the same words (at 360 px: the estimated-changes title and the PCoA
  axis-1 title). A genome band name that does not fit is left out of the
  band; its hover names it.
- Plotly's toolbar (zoom, pan, box select, reset) is always shown, for mouse
  and touch. Changing Light, Dark or System redraws the charts and keeps the
  zoom, a box selection, filters and typed values; nothing is sent or stored
  but the appearance choice.
- New words: each chart (each of the two plots of the changes-over-time
  chart) has a "Chart menu" button at the end of its toolbar (screen-reader
  name "Chart menu: <chart name>") with "Expand", "Download current chart
  (PNG)" and "Download current chart (SVG)". The two downloads were buttons
  under the chart and moved into the menu with their words; "Download
  displayed data (CSV)" stays under the chart. Saved PNG and SVG pictures are
  always light and show the current zoom and selection.
- "Expand" opens a large dialog titled with the chart's name, with a
  close button named "Close", showing the same chart at its current view (it can be
  zoomed on its own); it fills the screen at 640 px and below, Escape closes
  it and the focus returns to "Chart menu". It is never printed.
- In each chart's "Data table" the column names are buttons: they sort all
  displayed rows ascending, descending, then back to the chart's order; a
  missing value ("—") goes last both ways; the first 300 rows are listed with
  the same sentence as before.
- While charts load, a focused link or button pushed down by a chart drawn
  above it is scrolled back into view (ruling F25 item 13).
- On the saved-study pages, a click on the first drawn point of "Sequencing
  depth and frequency uncertainty" now selects it, as it already did on the
  one-off results; the selected values equal the stored data.
- The results page no longer loads `/static/charts/`; `meta.json` is still
  asked for once per page, as before.

Packages: two, both at exact versions from the npm registry, `npm audit` 0
vulnerabilities. `@types/plotly.js` 2.35.18 is for development only (types
for the wrapper; nothing of it is shipped). `@tanstack/react-table` 9.3.1
sorts the chart data tables; it brings `@tanstack/table-core`,
`@tanstack/react-store`, `@tanstack/store` and `use-sync-external-store`,
none imported by the site's own code. No testing-library package.

Templates and tests:
- Three edits, all in `templates/index.html` (CRLF kept): the
  `charts/main.js` script tag deleted; `nonce="{{ csp_nonce }}"` added as the
  first attribute of the Plotly tag; one Jinja comment reworded. The rendered
  page facts with JavaScript off equal the record made before the step.
- Three test pins that read the deleted chart scripts now say the same of
  the new sources: `tests/test_results_layout.py` (charts follow their
  container; every scroll box named and reachable by keyboard),
  `tests/test_generality.py` (a simulated run's chart pictures saved under a
  SIMULATED_ name) and `tests/test_interactive_charts.py` (the page loads
  the chart code and the one vendored Plotly, now with the nonce). Also
  changed, meaning kept: `tests/test_frontend_appearance.py`,
  `tests/test_frontend_tokens.py` and `tests/test_frontend_type.py`.
- New test modules: `tests/test_frontend_charts.py`,
  `tests/test_frontend_chart_page.py` and `tests/test_frontend_chart_frame.py`.
  The frontend's own tests are now 199 in 19 files
  (`cd frontend && npx tsc --noEmit && npx vitest run`; the Python command
  does not run them).
- New check tools in `frontend/checks/`: `chart_numbers.mjs`,
  `chart_theme.mjs`, `chart_frame.mjs` and `focus_while_charts_load.mjs`.

Verified locally (observed in headless Chrome on one Windows computer by the
builders, the checkers, the repair and the confirmation):
- A clean `npm ci --ignore-scripts && npm run build` gives the 22 files of
  `static/app/` byte for byte, and a second build the same; `npx tsc
  --noEmit` exits 0; `npx vitest run`: 199 tests in 19 files passed.
- The 41 guard modules and the three new test modules: "Ran 901 tests",
  "OK".
- Chrome checks: first paint 264 checks, 0 failed; Appearance control 522 of
  522; header 569 of 569; Settings dialog 774 of 774; chart focus in light
  and dark (dark outline 9.69:1, button fill 7.03:1); chart theme 58 checks,
  0 failed; chart frame 816 checks, 0 failed (six widths); upload data types
  732 of 732; figure Expand 328 checks, 0 failed; results page 252 checks, 0
  failed; contrast sweep in light and in dark: 118 page pictures each, 0 with
  failures; 354 page views with 5526 disclosures opened, 0 scrolling
  sideways; 708 page views at six widths in light and dark, 0 scrolling
  sideways, 0 Content-Security-Policy violations, 0 console errors; Tab walk
  over 295 page views and 10025 stops, 0 without an outline, 0 covered, 0
  cut; while charts load, 64 page views and 8396 Tab stops, 0 out of view; 0
  kinds of text off the type scale; print and JavaScript off: every PNG
  shown.
- The tests fail when they should: the repair's 17 mutations of the chart
  code each made a test fail, and the boundary checker's 11 mutations of the
  Python pins (a Plotly tag without its nonce, a `/static/charts/` link, a
  second fetch and others) were all caught.
- The first run of the whole suite failed 8 tests of
  `tests/test_interactive_charts.py` ("results are no longer on the
  server"). The cause was in the tests, not the application: the new
  `tests/test_frontend_chart_page.py` reused that module's one example run,
  and in the whole suite it runs so much earlier that the run had left the
  server's ten-minute store. The new module now forgets the run when it
  finishes; a small reproduction gave the same 8 failures before this
  repair and none after. No application file was changed for it.
- The whole suite after this change (2026-12-10):
  "Ran 1741 tests in 3411.545s", "OK (skipped=1)".

Known limits and what is left (ruling F27):
(a) Plotly's own toolbar (zoom, pan, box select) cannot be reached from the
keyboard. Charts with From and To fields can be zoomed from the keyboard; the
PCoA and the sampling timeline cannot yet. A keyboard way is planned for the
fifth build step.
(b) A fault that was already in the old chart script is kept for now, so that
the move changes no number: on the logarithmic scale the read-depth histogram
leaves out the records at the largest depth (19 of 22 drawn on the synthetic
example while its sentence says 22; 3 of 9 left out on the saved study; the
linear scale counts all). It will be corrected in the fifth build step as a
documented change.
(c) Also already there before and left for the fifth step: after a
successful re-run the notice "Settings changed…" stays shown; the sampling
timeline's note says undated samples are in the data table although the
table lists only dated ones; a stored false shows as an empty table cell;
the expand dialog and the Settings dialog lack `aria-modal`.
(d) Accepted as they are: filled markers in a colour set by Python now have a
thin neutral edge (the fill colours are unchanged); open markers in three of
Python's fixed colours are under 3:1 on white, as before; a downloaded PNG
uses the computer's own font, because Plotly's export cannot load the page's
font; at 360 px a gene band name that does not fit is left out (the hover
names it).
(e) Not checked: browsers other than Chrome, a screen reader, touch, the
Docker image, the hosted site.

Check against the running application (ruling F27 item 2): the charts were
also tried in headless Chrome against the local preview application, not only
against saved pages. On four results pages every chart was drawn (7, 7, 7 and
1 charts), with no request to `/static/charts/`, no failed request and a
nonce on every script tag. A zoom was kept through a change to Dark; the
change sent no request and stored only `ugs.appearance`. "Expand" opened and
Escape returned the focus to "Chart menu". The re-run request answered 200
and both plots were drawn again. The CSV was byte-identical before and while
the table was sorted. Found and not changed here: the developer's preview
tool `validation/local_ui_preview.py` keeps a page's HTML for 480 seconds
while each answer carries a new nonce, so a repeat load of a preview page
blocks its inline scripts; this is the preview tool, not the application.
Not checked in this run: the real `/run` results page, the PNG and SVG
downloads, other widths.

### Frontend overhaul, fifth and last build step: keyboard zoom, corrected read-depth bars, print, reduced motion, accessibility repairs and the completion report (December 16 and 17, 2026)

A later change on this branch, built on December 16 and 17, 2026 after the
fourth build step above; not committed, not pushed, not deployed. The last
build step of the frontend overhaul: increment 15 of the design, the lists
left open by rulings F25 and F27, the check of the 22 confirmations of the
owner's request (its section 18) and the completion report. Rulings:
`.claude/specs/frontend/RULINGS.md` F28 (the plan), F29 (the step accepted,
a finishing round) and F30 (the finishing round accepted). Build records:
`.claude/specs/frontend/build_6/` (`progress.md`, the `verify_*.md` notes,
`coverage.md`, `result_step5.json`, `result_step5b.json`, pictures in
`pictures/`). The one full account of the whole overhaul, with the 22
confirmations, the backend dependencies, the known limits and the pictures,
is `docs/FRONTEND_OVERHAUL_REPORT.md` (pictures in `docs/frontend_evidence/`).

Files changed: only `frontend/`, the built files in `static/app/`,
`tests/test_frontend_*.py` and two places of `templates/_literature.html`
(the score table's row names, ruling F28 item 8; two headings, F29 item 2;
CRLF kept). No Python outside `tests/`, and no route, calculation,
threshold, chart-data file, package or security policy was changed;
`app.py` (with the Content-Security-Policy text) and every other template
are byte-identical to the tree before the step (compared by sha256).

What a visitor sees:
- Keyboard zoom (F28 item 2): each "Chart menu" has "Zoom in", "Zoom out"
  and "Reset zoom" after "Expand". They press the plot's own Plotly toolbar
  buttons, so date and logarithmic axes behave as with the mouse, and the
  menu stays open after a zoom item. A reset (menu, toolbar or double
  click) now goes back to the range of the view drawn now; before, it went
  back to the first drawing (after "Scale: Linear" it showed 1.3 to 2.4
  reads). A reset of the genome chart also empties From and To and sets
  Region to "Whole genome".
- Read-depth bars, a documented change of displayed counts (F28 item 3;
  the owner was told on December 10): the first and the last bin edge are
  now the exact smallest and largest depth, so the last bar counts the
  records at the largest depth. On the log scale the synthetic example's
  bars sum to 22 instead of 19, the saved study's to 9 instead of 6, and
  "All listed positions" to 940 instead of 826; the linear scale did not
  change. The first and the last edge in the table and the CSV are now
  the exact depths (260, not 259.9999999999999). No Python value changed.
- After a finished re-run the notice "Settings changed …" goes away; it
  comes back when a setting differs (compared field by field, the sites as
  a set).
- The sampling timeline's note reads "N sample(s) without a date are not
  drawn and not listed in the data table."
- A stored false shows "false" (a true "true") in two chart data tables,
  the same word as their CSV; it was an empty cell. The CSV did not change.
- Every dialog has `aria-modal="true"`. Plotly's toolbar is hidden from
  screen readers (its links had no name); the chart menu is the keyboard
  and screen-reader way.
- Print, by stylesheet only: open dialogs, menus and browser charts never
  print (each chart prints as the server's picture, as before); pictures
  print without their 8 px white room; a table's heading row is not left
  alone at a page's foot; words and numbers in table cells stay whole
  while they fit (at 360 px a cell may still break anywhere, so nothing is
  wider than the page); the legacy wastewater
  page prints the note of its form and not its download buttons; the
  legacy environmental chart stays with its heading and note (A4: 5 pages
  instead of 4). The file review page and the publication review now print
  their content (F29 item 3): chosen values, ticks and selects in black on
  white, without buttons, file fields or "press Update review" lines.
  Before, each file review page printed one page with only the header,
  and the publication review printed without its proposed changes. Two
  sentences that also say something else still mention "Update review"
  and print whole.
- Added by the coordinator after the finishing round (F30 item 2): an
  empty field prints empty (no grey example), the settings box that holds
  the genetic code takes the whole width so the chosen text is not cut
  off, and a publication card's title stays with its facts (8 titles
  stood alone at a page foot before, 0 after; in the long details list an
  article's title can still end a page).
- Reduced motion: the two chart buttons that scrolled the page smoothly by
  script ("Show its frequencies over time", "Open its changes over time")
  now jump.
- Focus and forced colours: after "Skip to content" the next focused
  control's outline shows whole. In forced colours the chosen Light, Dark
  or System segment in Settings has a 3 px edge.
- Screen readers: the score table's first cells are row headers, and the
  headings "Metadata that could be improved" and "Uncertainty and
  limitations" are one level up (drawn as before), so no page skips a
  heading level. Nothing changes on screen.
- Under 560 px only: a long chart legend sits right under its plot, the
  estimated-change chart names every mutation (12 of 12; before, 4), and
  a site name longer than about half the plot's width ends in "…" on the
  sampling chart ("Kingsbury County, South Da…" on a phone); the pop-up
  and the data table give the whole name.
- Cleanup: CSS rules and three tokens (`--sprint4`, `--shadow`, `--focus`)
  that no page used are gone; every page's computed style was the same
  apart from those three tokens.

Tests:
- New modules `tests/test_frontend_print.py`, `test_frontend_motion.py`,
  `test_frontend_score_table.py`, `test_frontend_cleanup.py` and
  `test_frontend_headings.py`. Changed: `test_frontend_appearance.py`,
  `test_frontend_chart_frame.py`, `test_frontend_header.py`,
  `test_frontend_settings.py`, `test_frontend_tokens.py`,
  `test_frontend_type.py`. The frontend test that pinned the old 19 bars
  now checks that the bars sum to the records inside the range.
- The frontend's own tests are now 212 in 20 files (`cd frontend && npx
  tsc --noEmit && npx vitest run`; the Python command does not run them).
- Mutations: builder A 17 of 17, builder B 14 of 14 and the boundary
  checker 27 of 27 were each caught by a test; so were those of the
  finishing round.

Verified locally (headless Chrome on one Windows computer, by the builders,
independent checkers, repairs and confirmations):
- At the finishing round's confirmation (before the coordinator's three
  print rules): a clean `npm ci --ignore-scripts && npm run build`, twice,
  gave the 22 files of `static/app/` byte for byte; `npm ci` 0
  vulnerabilities; `npx tsc --noEmit` exit 0; `npx vitest run`: 212 tests
  in 20 files passed.
- Chart parity (`chart_numbers.mjs`, before against after): every
  difference was one of the intended changes above (depth bars, "false"
  cells, the sampling sentence). After the finishing round: 0 differences
  at 1440 px; at 360 px only the estimate chart's ticks and the one
  shortened site name.
- Chrome checks at the finishing round's confirmation (before the
  coordinator's three print rules): chart frame 1056 checks, 0 failed;
  chart theme 58, 0 failed; figure Expand 328, 0 failed; results page 252,
  0 failed; focus walk 10025 Tab stops, 0 problems; 354 page views with
  every disclosure open, 0 scrolling sideways; 0 kinds of text off the type
  scale; heading outline of the 59 rendered pages: 2 skipped levels before,
  0 after. At the step's own confirmation, before the finishing round:
  contrast sweep in light and dark, 118 page pictures each, 0 with
  failures; Settings dialog 774 of 774; header 569 of 569.
- Print with Chrome's page.pdf (59 rendered pages, A4 and Letter, light and
  dark choice): a dark choice prints light; the finishing round changed
  only the 10 review and publication pages (472 PDFs; all 158 pages of
  those 10 looked at). After the coordinator's three rules, by the
  coordinator's own run (236 PDFs compared, 6 of the changed pages
  looked at): only the review pages and two publication pages differ;
  then `npx tsc --noEmit` exit 0, vitest 212 tests in 20 files and 36
  quick Python frontend tests passed.
- At the step's confirmation, before the finishing round, the running
  application, local, synthetic files, real MAFFT: upload,
  review and run of the three data kinds, the examples, the offline
  publication review, the legacy pages, system status, and saved studies
  (sign in, create, batch, commit, detailed analysis, a correction batch,
  settings, retained reports, three roles, sign out), with JavaScript on
  and off at 1440 and 360 px (the saved-study pages walked at 1440, and at
  360 only for the skip link and sideways scrolling). Keyboard zoom worked
  in all 8 chart menus, a re-run hid "Settings changed …", the log-scale
  depth bars summed to 22, and PNG and CSV exports were byte-identical in
  light and dark. That walk had 0 console errors and 0 requests to another
  host.
- The 22 confirmations: 21 confirmed; one (profile actions) has nothing to
  run, because the site has no profile pages (`build_6/verify_finish.md`).
- Python: the final confirmation's 30 guard modules, "Ran 529 tests",
  "OK".
- The whole suite after this change (2026-12-17):
  "Ran 1761 tests in 4408.576s", "OK (skipped=1)".

Known limits (F29 item 5, F30):
(a) For the owner to decide: the table titles "… (first 30)" and "… (first
25)" come from Python (`integrated_view.py`) while "Show more" lists up to
120 and 225 rows (it was so before the overhaul); "Copy summary" shows without
JavaScript although it needs it; the overview block's own chart
(increment 16) is built only on the owner's yes.
(b) Kept: an empty typed depth range lists 30 bins of 0 (true counts); two
neighbouring depth bars can name the same whole number in their pop-ups;
a box selection's outline goes away at a theme change (the selected points
stay); Plotly's zoom box and its tip still fade with reduced motion
(opacity only); moving the view sideways and box selection have no
keyboard way (the data table lists the values); a reset relies on three
private fields of the pinned Plotly 2.35.2 (a Python test fails when they
are gone).
(c) Not built: increments 13 and 17, styled error pages, profile pages.
(d) Not checked: a real print dialog, browsers other than Chrome, a screen
reader, touch, Windows High Contrast itself (Chrome's emulation only), the
Docker image, the hosted site.

### Keeping a one-off analysis in a saved study (account group C, December 17, 2026)

A later change on this branch, built on December 17, 2026 on top of the
frontend overhaul and account groups A and B; not committed, not pushed, not
deployed. Saved studies stay switched off on the hosted site, so nothing of
this change is offered there. Design, critique and rulings:
`.claude/specs/accounts/` (`design_C_keep.md`, `critique_C_keep.md`,
`RULINGS.md`, group C); plan, build rulings and records:
`.claude/specs/accounts/build_C/` (`PLAN.md`, `RULINGS_BUILD.md`,
`progress.md`, `verify_security.md`, `verify_tests.md`, `verify_pages.md`,
`verify_confirm.md`). The user's documentation: `docs/PERSISTENT_STUDIES.md`,
"Keeping a one-off analysis in a saved study".

What a member sees: under the overview of a one-off results page, a member
who was signed in when uploading reads "Keep this in my studies". The keep
page (`/studies/keep/<name>`, only for the account that uploaded the files)
names the files and asks for a study (a new one, or one where the member is
uploader or owner), a source system and a snapshot date. "Copy into the
study and show the preview" stores the files with the study as one staged
import batch (channel `one-off`); the member presses Commit on the existing
batch preview. The study then shows its own overview and runs its own
detailed analysis with its existing button. The results page itself is not
copied. Simulated example files go only into a study marked as simulated.
Others read one line saying why the analysis is not kept (visitor, another
account, after the publication review, files removed during the run).

Files: new `studies/keep.py`, `templates/_keep_in_study.html`,
`templates/studies/keep.html`, `tests/test_keep_in_study.py`; changed
`app.py`, `study_views.py`, `studies/ingest.py` (the analysis check of the
batch preview also for channel `one-off`; a `one-off` batch staged again
stays `one-off`), `studies/models.py` (one comment), `templates/index.html` (the
review note, the box, the results-page note), `templates/_toolbar.html` (a
comment), the badge "Simulated records" in `templates/studies/batch.html`,
`batch_new.html`, `history.html` and `specimen.html`,
`frontend/checks/render_pages.py` (12 more pages, 71 in all),
`frontend/README.md`, and one test in `tests/test_ui_navigation.py`. No file
under `genomics/`, `literature/`, `migrations/`, `static/` or
`frontend/src/`, and no `requirements.txt`, `Dockerfile`, CSS rule or
surveillance overview template changed; the Content-Security-Policy text is
the same; `frontend/` was not rebuilt.

Repairs and changes of rules, each with a test:
- The expiry timer (ruling D8): one daemon timer deletes every upload set at
  most about 30 minutes after the upload, also when nobody visits the site,
  while the server runs. Before, `clean_staged` ran only at the next upload,
  so an expired set stayed on disk until then. This makes the existing
  sentence "kept for at most 30 minutes" true for everybody. It changes no
  calculation and no result.
- Whose uploads a run deletes: a visitor's, as before. A member's own set
  stays for the rest of its 30 minutes (one kept
  set per member; kept sets go first when the 6 places are full).
- While saved studies are on, every reader, a visitor too, now reads "The
  file review can no longer be shown. Select the files again below to return
  to it." after "Back to file review", and the files-gone text without "and
  never after an analysis", because a signed-out reader can be the owner of
  files that are still kept. With saved studies off, as hosted, the old
  sentences stay. `tests/test_ui_navigation.py` was changed for this (the
  plan expected no test edit).
- `python app.py` now registers the running module as `app`. Without this,
  keeping did not work when the app was started this way (found by the
  security check), and the result links of a study's detailed analysis
  answered 404 (an older fault, repaired with it).
- A failed copy deletes the new study only when it holds no import batch.
- The badge "Simulated records" is on the batch, History, specimen and "Add
  or update a batch" pages of a simulated study (the last two were added by
  the coordinator after the confirmation round, with a test in
  `tests/test_keep_in_study.py` that failed before).

Tests and checks:
- `tests/test_keep_in_study.py`, 48 tests. The tests of each step were
  written before its code; a run that failed before the code is recorded
  for steps C1 and C2b, for the repair and for the last badge test (for
  step C2a only "written first" is recorded).
- Mutations: builders and checkers changed the code one place at a time in
  copies (about 120 runs in all, some of them the same change run again by
  a later checker). Changes that first went unnoticed got tests, except
  three, which are still not caught: the largest-number check of the chosen
  study (SQLite answers 404 anyway; the check is for PostgreSQL) and two
  places that were read and left without a test by agreement (the code
  there is right).
- Security check over HTTP against the app on 127.0.0.1: whose files, with
  the folder on disk; double submits (3 rounds of 8 threads: one study, one
  batch each); 150 s of four members and two visitors with a 14 s lifetime
  (no wrong owner or file, no folder left, no stuck thread); CSRF, redirect
  targets, odd names; the staging token in no page, address or log line.
- Calculations (measured before the repairs after the three checks; those
  repairs changed no file under `genomics/` or `literature/`, and the
  comparison was not repeated): a visitor's run of 8 example and upload paths
  gave byte-identical downloads before and after the change; the same files
  kept and imported through the batch form gave equal overview numbers and 100
  byte-identical result files.
- Pages: headless Chrome at 1440 and 360 px, light and dark, and with
  JavaScript off: each sentence was compared with the disk and the database
  in every state (two false sentences and a misleading one were repaired,
  then confirmed over HTTP); no page wider than the window, no console
  error; the box, and the form of the keep page, hidden in print.
- Confirmation after the repairs: 36 modules "Ran 764 tests in 1384 s", "OK";
  a walk over HTTP with `app.py` started as `__main__`; the expiry with no
  request at a 20 s lifetime (both folders gone at 21 s).
- Keeping a one-off analysis in a saved study was tested locally with the
  Flask test client, with HTTP requests to the application running on
  127.0.0.1 and with headless Chrome against it, each time with a temporary
  SQLite database and a local files folder, with the simulated example files,
  invented test files and password accounts. It is not configured or observed
  on the hosted site, where saved studies stay switched off; PostgreSQL was
  not used in these tests.
- The whole suite after this change (2026-12-17):
  "Ran 1809 tests in 3402.603s", "OK (skipped=1)".

Known limits: removing a member from a study and a privacy page are left
out (ruling D5, the owner decides); a member cannot delete a study, batch,
file or account (only the administrator can remove stored files); no keeping
after the publication step; the results page is not copied (the study reads
the files again with the default settings); a register with several
snapshot dates is refused; one kept set per member and 6 upload sets in all;
one server process is assumed (the staged files, the timer and the locks
live in it; the timer is lost when the server stops); with saved studies off
and `RENDER` set the "Saved studies stay off" log line is written once more
per run than before. Not tested: PostgreSQL, gunicorn, several worker
processes, browsers other than Chrome, the hosted site, the full 30 minutes
by the clock (2 to 20 s lifetimes were used).

### Updating a study from a file link (account group D, December 17 and 18, 2026)

A later change on this branch, built on December 17 and 18, 2026 on top of the
frontend overhaul and account groups A, B and C; not committed, not pushed,
not deployed. Saved studies stay switched off on the hosted site, so nothing
of this change is offered there. Design, critique and rulings:
`.claude/specs/accounts/` (`design_D_updating.md`, `critique_D_updating.md`,
`RULINGS.md`, group D); plan, build rulings, the coordinator's list for the
documents and records: `.claude/specs/accounts/build_D/` (`PLAN.md`,
`RULINGS_BUILD.md`, `FACTS_D5.md`, `progress.md`, `verify_*.md`,
`verify2_*.md`). The user's documentation: `docs/PERSISTENT_STUDIES.md`,
"Updating a study from a file link".

No schedule is configured. Nothing was tried with a real laboratory file.

What it does: an owner saves in Study settings the https address of the
register that the laboratory keeps up to date, with the source system name and
the import mode, and optionally one address per kind of scientific file. The
file is read only when an uploader or owner presses "Check the source now" on
the study page, or when `python manage_studies.py fetch-source` is run on the
server. A changed file is imported like a batch made by hand, with the same
checks but without a preview (channel `feed`), and is listed under History;
the same file imports nothing; a refused file leaves the study unchanged and
the page says why. Only the owner's settings form shows the whole address;
members see the host. If an owner ticks "Read the build's public file when
this study's source is checked", the same check then reads the collaborator's
public Nextstrain build into one closed box on the study page: the build's
update date, how many of this study's usable genomes are in it (names compared
exactly), and at most 50 names and, when an owner names a field of the build,
one label each as the build gives it. The box is not printed and is in no
export, report or calculation; the build's sample dates are not read (rounded
decimal dates can be a day off).

Files: new `studies/fetch.py`, `studies/sources.py`,
`studies/nextstrain_build.py`, `migrations/versions/0005_study_sources.py`
(table `study_sources`), `templates/_nextstrain_build.html`,
`tests/fixtures/nextstrain/synthetic_build.json` (labeled synthetic) and five
test modules; changed in the saved-studies add-on `study_views.py`,
`manage_studies.py`, `studies/models.py`, `studies/config.py`,
`studies/backup.py`, `studies/ingest.py` (two rules for the channel `feed`
only), `studies/state.py` and `studies/reports.py` (the sentence when ticked),
`studies/study_settings.py` (a comment), `studies.example.env`
(`SOURCE_ALLOWED_HOSTS`), `templates/studies/settings.html`,
`templates/studies/batch.html`, `templates/_study_header.html`,
`frontend/checks/render_pages.py` (92 pages) and `frontend/README.md`. Small
changes in shared code, each named: `genomics/surveillance_overview.py`
(`address_issue` takes an optional `limit`; nothing else), `studies/db.py`
(`hide_parameters=True` on both engines, `PRAGMA secure_delete=ON` for
SQLite), `templates/index.html` (two lines that include the box on a study's
page). Not changed: `app.py` (so the Content-Security-Policy), the one-off
analysis, every calculation, threshold and validation rule of uploads by hand,
`templates/_surveillance_overview.html`, `static/`, `frontend/src` (no
frontend build), `literature/`, `requirements.txt`, `Dockerfile`. No new
package.

Rules of the feed only (uploads by hand keep their rules):
- The register needs a `Snapshot_Date` column with the same date in every row
  (a file read while it is being written ends in a cut row), not later than
  tomorrow (UTC), and at most 20,000 rows (100,000 rows held the server for
  minutes).
- Further files: a record taken out of use by hand does not come back (the
  exact name counts; the same name in another letter case is another record);
  a pooled variant file must name its sample; together at most 50,000 rows or
  records in one check, counted from the bytes before anything is staged (the
  line breaks of each text table, so its heading line counts).
- The laboratory's file wins over a value corrected only in this application:
  the next changed file overwrites it, or is refused when the hand-made batch
  has a later date. The settings page says so.

Tests and checks:
- Five test modules, 97 test functions: `tests/test_source_fetch.py`,
  `tests/test_study_sources.py`, `tests/test_fetch_source_command.py`,
  `tests/test_nextstrain_build.py`, `tests/test_source_files.py`. The tests of
  D2b, D3a, D3b and D4b were written first and seen failing; those of the file
  reader (D1), the saved address (D2a) and the build reader (D4a) were shown
  failing on changed code (mutations) instead.
- Mutations: builders and checkers changed the code one place at a time in
  copies (more than 200 changes). The changes that no test caught are listed
  in the records, among them where the reader checks the size (the same
  refusal comes after at most about 1 MB more is read).
- Security checks against an https server on 127.0.0.1 with a test
  certificate, with a guard that stopped every other connection: redirects to
  private addresses, dripped, endless and cut answers, too large and
  compressed answers, a wrong certificate, a token planted in the addresses
  (found only in the owner's settings form and in `study_sources`, and in the
  database's backups and write-ahead file; see the limits), four requests at
  once while a source dripped for 60 s (all answered), CSRF, roles, a former
  owner, an archived study. Two must-fix findings of the first half and four
  of the second were repaired, with tests.
- One fault while building, for the record: the first test script of one
  builder let a host name be looked up again, so it tried six connections to a
  public address. Each ended at its 2-second limit; none opened and nothing
  was sent. Every later script sent its connections to 127.0.0.1 behind a
  guard that refuses any other address.
- Calculations: the same files by hand and through the file link gave equal
  numbers, overview CSV and run files; pages and downloads of a study without
  a source, or with the build not ticked, were equal to those before the
  change apart from times, tokens, result numbers and file checksums (the
  settings page has the new fields).
- Pages: headless Chrome at 1440 and 360 px, light and dark: no page wider
  than the window, no console error, none of the words this feature never
  uses, the box closed and not printed, the button reached by Tab.
- The one real read. Once, on 2026-12-18 (UTC), a checker read the public
  dataset https://nextstrain.org/zika with the reader as built: 1,032,749
  bytes in 11.86 s; updated 2026-11-15; 1,045 samples. That build has no field
  `clade_membership` (it has gt, num_date, author, country, region, div,
  strain, url), and its names are accessions. So the label field depends on
  the build, and a genome is found only when the study's
  `Representative_Sequence_ID` is the build's own tip name. This was a public
  example dataset, not the collaborator's build (its address is not
  configured), and no study data were sent.
- Confirmation after the repairs: 35 modules "Ran 785 tests", "OK" (first
  half); 39 modules "Ran 853 tests in 2,042 s", "OK" (second half).
- The first completed run of the whole suite after this change (an earlier run
  was stopped before two edits of explanatory text: a docstring in
  `studies/state.py` and the help of a setting in `studies.example.env`) ended
  with one error in 1,906 tests: a new test
  (`PrivacyTest.test_a_database_error_holds_no_address`) expected the error
  page, and an older test module leaves the shared application in testing
  mode, in which Flask raises the error instead of answering with the page.
  The test now asks for the page itself; no code of the application changed.
  The whole suite was then run again (the count below).
- Updating a study from a file link was tested locally with the Flask test
  client, with the reader given its answers by a stand-in (a scripted host on
  a socket pair, or a replaced fetch), and by independent checkers with an
  https server on 127.0.0.1 with a test certificate and with headless Chrome
  against the application on 127.0.0.1, each time with a temporary SQLite
  database and a local files folder, invented register and scientific files, a
  labeled synthetic Nextstrain build and password accounts. No test contacts a
  public address. It is not configured or observed on the hosted site, where
  saved studies stay switched off; PostgreSQL was not used in these tests.
- The whole suite after this change (2026-12-18):
  "Ran 1906 tests in 4031.019s", "OK (skipped=1)".
- After that run, three read-only checkers read the written documents against
  the code. They rated no finding as one that must be corrected, 12 as
  sentences that should be corrected (imprecise, not true in a special case,
  or stale) and 11 as points of wording; two more checkers then read the
  corrections. 38 places of text were corrected in 14 files: seven documents,
  the help of the options `--all` and `--analyze` of the fetch command, one
  sentence of the history page (it now names the register source file among
  the settings), and comments or docstrings in six code files. No behaviour
  changed. The whole suite after these corrections (2026-12-18):
  "Ran 1906 tests in 4035.893s", "OK (skipped=1)". This bullet was written
  after that run; the modules that read the documents, the frontend modules
  and the five modules of this group were then run again: "Ran 257 tests",
  "OK".

Known limits: no schedule is configured; the Windows Task Scheduler steps and
the cron line of the design (`.claude/specs/accounts/design_D_updating.md`, a
local record that is not in git; the cron line uses `flock`, which macOS does
not have) are instructions that were not run, and a host's separate cron
service cannot reach the study disk. Not tried with a real laboratory file or
the collaborator's build; no real name lookup beyond the one public read. Not
exercised: PostgreSQL, Linux, Docker, gunicorn, several worker processes, the
hosted site, a host with 512 MB. Memory: the heaviest build the limits allow
needed about 240 MB in the reader and raised the server process by about 275
MB, so a small host needs lower limits before an owner there ticks a build to
read (the Zika build needed 6.9 MB); the limits are constants in the code
(`FETCH_MAX_BYTES` in `studies/config.py`, `MAX_BRACKETS` and `MAX_SAMPLES` in
`studies/nextstrain_build.py`), not settings. One kept read of a build can be
up to about 28 MB in the database and in every backup (replaced at each read).
A removed address: SQLite overwrites it in the database file
(`secure_delete`), but `studies.db-wal` can hold it until SQLite writes over
it, and backups made earlier keep it. The name lookup has no time limit of its
own. A certificate that names the host only in its common name is accepted.
`SOURCE_ALLOWED_HOSTS` set to commas and spaces only means any public host. A
process stopped between the commit and the result leaves the header one
revision behind until the next check. A study with a register source and a
ticked build, no revision yet, whose register check fails: the press says the
build was read, and the box appears with the first revision. The header and
the "same file" sentence name the register's host only. Browsers other than
Chrome, a real screen reader, touch and a real print dialog were not tried.

### Committed, pushed and on the staging site (December 18, 2026)

The work after commit `add09ce`, which the entries above describe as a later
change on this branch that was not committed, was committed on December 18,
2026 on the branch `feat/surveillance-continuity` as ten commits, in this
order:

- `4f10b42`: visitor uploads; a sample register alone gives the surveillance
  overview (account group A; rules V-A1, V-A2).
- `d35f841`: sign-in with Google for invited people; safer sessions (account
  group B).
- `bb3f371`: frontend overhaul, first build step.
- `6f777a1`: frontend overhaul, first build step, second part.
- `c03a270`: frontend overhaul, second build step.
- `5cbfda2`: frontend overhaul, third build step.
- `21de9f1`: frontend overhaul, fourth build step.
- `778b5a8`: frontend overhaul, fifth and last build step.
- `ad76a72`: keeping a one-off analysis in a saved study (account group C).
- `8e7173d`: updating a saved study from a file link; the Nextstrain build box
  (account group D).

Each commit is the saved state at the end of that build step. The last
commit's tree is exactly the working tree on which the whole suite passed
("Ran 1906 tests in 4035.893s", "OK (skipped=1)"). The commits were made from
the saved checkpoints of each build step without writing any file of the
working tree (script and messages: `.claude/specs/reports/push_20261218/`, a
local record that is not in git).

Before the push three read-only readers checked what would be published (run
`wf_e890a06e-42c`): no secret, no private data and no real study record in the
302 changed or new paths (no file over 1 MB; the largest is
`static/app/app.js`, 367 KB); nothing found that would stop the Linux build or
the start (the Dockerfile, `.dockerignore` and `requirements.txt` are
unchanged; every module the application imports is in a copied folder;
template, static and import names match the stored letter case). Notes, not
faults: the image's Python has no type for `.woff2`, and `.gitignore` has no
general rule for database files outside `instance/`. Docker is installed on
the development computer but its engine was not running, so no image was
built locally. Render's build of `8e7173d` was the first Docker build of this
work.

Pushed on December 18, 2026, 11:20 UTC, at the owner's request ("push so i
can test the deploy"): `8e7173d` to GitHub on the branch
`feat/surveillance-continuity`, and the GitHub branch `Nextstrain`, from which
the Render staging service builds, fast-forwarded from `add09ce` to `8e7173d`
(no force). Not merged into `main`; no pull request; `main`, `render-staging`
(`5bce444`) and `sprint4-integration` were not changed. A later commit on this
branch records this in the documents (the owner's words: "Update the
documents"); `Nextstrain`, and so the staging site, stays at `8e7173d`.

Observed on the staging site (`https://pathogen-clustering-2.onrender.com`,
free plan, Docker) on December 18, 2026, 11:22 UTC, about a minute after the
push, and nothing else: the home page with the new header (the buttons
"Appearance: System" and "Settings") and the card "No data yet?" with "See an
example dashboard (simulated data)"; `static/app/app.js` (367,011 bytes),
`static/app/app.css`, `static/app/theme-init.js` and
`static/app/build-manifest.txt` answer with status 200; the IBM Plex fonts
load in Chrome (the host serves the `.woff2` files with the type
`application/octet-stream`); no error in the browser console on the home
page; no sideways scrolling at the pane's width; the Content-Security-Policy
header is sent with a nonce; `/studies` answers status 503 with "Saved studies
are not available" and "Saved studies are not set up on this server."

Not observed: no analysis was run there after this deploy (no upload, no
example run, no results page, no chart, no export, no print, no narrow layout,
no dark mode beyond what the home page shows); Render's build log, memory and
timing were not read; browsers other than Chrome were not tried. The owner is
testing the staging site from December 18, 2026.

Saved studies, password sign-in, sign-in with Google, "Keep this in my
studies", "Check the source now", the saved source link and the Nextstrain
build box are in the deployed code but are off on the hosted site, which
answers "Saved studies are not set up on this server." (they need a database,
a persistent file folder and a fixed secret key in the host's settings, which
are the owner's steps). No saved-study code path ran on the hosted site.

### A free Render trial project with a database (December 18, 2026)

A later commit on this branch, made on December 18, 2026 after the documents
commit `f1d49c1`; not pushed when this was written, so the branch
`Nextstrain` does not hold `render.yaml`. Nothing was created on Render: the
Blueprint was never used, no database and no new web service exist, Google
sign-in is not registered, and nothing of this change was tried on Render.
The existing staging site is unchanged (it runs `8e7173d`, saved studies
off). Facts and records: `.claude/specs/accounts/hosting/` (a local record
that is not in git). The owner's steps: `docs/RENDER_ACCOUNTS_SETUP.md`.

The owner's request (December 18, 2026), in their words: "There is a sso and
login system implemented now right? for render make a new project instead of
just sprint 5 project and name it an appropriate name then add a database and
webservice system". The owner's three decisions: Render's free plans first (a
trial that costs nothing); the owner creates the project by hand in the
Render dashboard from a Blueprint file; PostgreSQL may be downloaded and tried
on the developer's computer first. No paid plan was chosen. No secret passed
through a chat or a file.

New files:
- `render.yaml` (repository root): a Render Blueprint with one project,
  "Unified Genomic Surveillance", and one environment, "Staging". It holds a
  web service `unified-genomic-surveillance` (Docker from the repository's
  Dockerfile, `plan: free`, region oregon, branch `Nextstrain`,
  `autoDeployTrigger: commit`, health check `/health`) and a PostgreSQL
  database `genomic-surveillance-db` (`plan: free`, region oregon, major
  version 18, `ipAllowList: []`: no connection from outside Render's private
  network). It sets `STUDY_DATABASE_URL` (linked by Render from the database;
  never written out), `SECRET_KEY` (`generateValue: true`: Render makes it
  once), `STUDY_ARTIFACT_DIR` = `/tmp/study-files` (on the free plan emptied
  at every sleep, restart and deploy) and `PASSWORD_SIGN_IN` = "off" (a
  password account is made with a command, and the free plan has no command
  line). It names in comments only, for the owner to add by hand on the web
  service's Environment page after the service exists:
  `SSO_GOOGLE_CLIENT_ID`, `SSO_GOOGLE_CLIENT_SECRET`, `SSO_REDIRECT_BASE`,
  `SSO_INVITED_EMAILS`, `GEONAMES_USERNAME`. Render's Blueprint reference
  (read 2026-12-18) says that Render keeps environment variables that the
  file leaves out, so the creation step asks for nothing and a later sync
  does not remove them. The file names no other service, so the existing
  staging service is not changed by it; both free web services share the
  workspace's 750 free instance hours a month.
- `docs/RENDER_ACCOUNTS_SETUP.md`: the owner's step-by-step guide (the
  Blueprint, Google registration, the values on Render, the first sign-in,
  what the free plan loses, troubleshooting, moving to a paid plan).
- `tests/test_render_blueprint.py`: 6 tests that read `render.yaml` as text
  (no YAML library is installed): both plans are free, one web service and
  one database, no disk; every variable named is one the application reads;
  no secret, no e-mail address and no database address in the file; the
  health check path is a page of the application; the database takes no
  outside connection; line length and no trailing spaces.

What the free plans mean here (Render's pages, read 2026-12-18): the free web
service has 0.1 CPU and 512 MB, sleeps after 15 minutes without inbound
traffic (about a minute to wake), and loses its files at every spin-down,
restart and deploy; it has no persistent disk, no shell, no one-off job and
no pre-deploy command. The free database has 1 GB and no backups; it expires
30 days after creation, and 14 days later Render deletes it with its data
unless it was upgraded. So on this trial the files of a study (uploads,
results of detailed analyses, retained reports) are lost at every sleep,
while the database rows (accounts, studies, memberships, register rows, the
overview's stored report) stay until the database expires. It is a trial,
not storage. With no command line on the free host, `manage_studies.py`
cannot run there and the database takes no outside connection: accounts come
only from the first Google sign-in of an address in `SSO_INVITED_EMAILS`,
and a study's owner adds members on the History page once the person has
signed in once.

PostgreSQL tried on the developer's computer (December 18, 2026):
- PostgreSQL 18.7 for Windows (the binaries zip from EDB, the distributor
  named on postgresql.org; SHA-256 checked against EDB's published value),
  unpacked into a temporary folder, not installed, run on 127.0.0.1 only with
  a throwaway data folder; psycopg 3.2.3, SQLAlchemy 2.0.36, Alembic 1.14.0.
- The five migrations (0001 to 0005) ran on an empty PostgreSQL database:
  `manage_studies.py migrate` printed "The database schema is up to date.";
  18 tables; version `0005_study_sources`.
- The repository's own tests still use SQLite, and none needs a PostgreSQL
  server. For the trial a scratch harness that is not in the repository (kept
  in `.claude/specs/accounts/hosting/postgres_trial/`) replaced
  `studies.db.engine_address` so that every `sqlite:///` study database of a
  test became its own new PostgreSQL database, and ran 22 study, sign-in,
  source and overview test modules unchanged (886 tests). First run, before
  any change: all but 18 passed; two of the 18 were real differences (the
  time zone, below), and 16 open the SQLite file themselves or test the
  SQLite-only commands (`backup`, `restore`, `verify`, a trigger made with
  the sqlite3 module, the SQLite folder, the unchanged-address test). Second
  run, with the time-zone and lock changes: 888 tests, 872 passed; the same
  16 SQLite-only tests did not pass, and no other. After the search change,
  `tests.test_specimen_relabel` on PostgreSQL: 60 tests, OK.
- One walk through the real application configured as on Render (`RENDER`
  set, a provider-style `postgresql://` address, a files folder, a fixed
  `SECRET_KEY`), with Flask's test client over https: `/health` 200; saved
  studies on; the sign-in page 200 with the cookie flags HttpOnly, SameSite
  and Secure; `create-user`, `invite`, `list-invites`; a wrong password
  refused; sign-in; a new study; a batch with the synthetic surveillance
  register staged and committed through the web form; the study page with
  the surveillance overview; History; settings; three file downloads 200;
  `inputs` and `retention-report` exit 0; `verify` refused with its
  PostgreSQL message.
- The same walk after the files folder was emptied (what a free host does at
  every sleep): the study page still opened with its overview; History and
  the batch page opened; each of the three file downloads answered 410 "This
  retained file is missing or damaged in the artifact store; restore it from
  a backup."; staging the register again was accepted; nothing crashed.

Three small changes found by that trial:
1. `studies/db.py`, `make_engine`: every PostgreSQL connection asks for the
   time zone UTC (`connect_args={"options": "-c timezone=UTC"}`, the constant
   `UTC_SESSION`). Reason: PostgreSQL gives stored times back in the
   connection's time zone, and the pages and commands print stored times as
   UTC without converting. With a local server set to another time zone,
   `list-invites` printed the day before and the study header printed "01:30
   UTC" for 08:30 UTC. After the change a connection reports "UTC" and both
   tests pass on PostgreSQL. SQLite is not affected. Test:
   `DatabaseAddressTest.test_a_postgres_connection_asks_for_utc` in
   `tests/test_studies.py` (no server needed: it reads what `make_engine`
   asks SQLAlchemy for).
2. `studies/db.py`, `migrate`: one lock (`MIGRATING`, a `threading.Lock`) is
   held while Alembic upgrades. Reason: Alembic keeps one context for the
   whole process, so two upgrades at once in one process use each other's
   connection. Four threads opening an empty PostgreSQL database at the same
   moment (as four first requests would on the server's four threads) waited
   for each other without end (one connection idle in its transaction, one
   waiting on it, for more than ten minutes until stopped); the same on
   SQLite without the lock crashed the Python process (segmentation fault).
   With the lock, 32 of 32 first uses on PostgreSQL and 24 of 24 on SQLite
   succeeded. Test:
   `DatabaseAddressTest.test_migrations_take_turns_within_one_process` (it
   checks that the lock is held during the upgrade; it starts no threads).
   Not covered: two separate processes opening an empty PostgreSQL database
   at once (the image runs one worker).
3. `study_views.py`, `history`: the specimen search uses `icontains` instead
   of `contains`, so the database lower-cases both sides. Reason:
   PostgreSQL's `LIKE` tells letter case apart, and SQLite's does not for A
   to Z; on PostgreSQL "sp01" did not find SP01. Nothing changes on SQLite.
   Test: three more assertions in
   `test_the_history_search_finds_an_earlier_id` in
   `tests/test_specimen_relabel.py` (a lower-case search finds a current ID
   and an earlier ID); the module passed on SQLite (60 tests) and on
   PostgreSQL (60 tests).

Comments corrected (they said PostgreSQL had never been run):
`requirements.txt`, the docstring of `studies/config.py`,
`studies.example.env`. No scientific calculation, threshold, metadata
requirement, validation rule, migration, route, permission or page text
changed. No new package.

Known limits on PostgreSQL, found and not changed:
- The database's own error text can name stored values. PostgreSQL adds a
  DETAIL line to some errors ("Failing row contains (...)" after a NOT NULL
  or CHECK violation, "Key (...)=(...) already exists." after a unique
  violation), and `hide_parameters` hides SQLAlchemy's own parameter list,
  not this line (seen on PostgreSQL 18.7 with a scratch table). So the rule
  of account group D, "a failed statement's message names no value" (a
  study's source address can hold the secret of a share link), is tested and
  true on SQLite only. On PostgreSQL such an error would need a failed
  constraint on the table of study sources, which no known path produces.
- `backup`, `restore` and `verify` are SQLite only (unchanged); `pg_dump` is
  documented and not tried.
- Text order follows the database's collation on PostgreSQL (display order
  only).
- A value longer than its column is refused by PostgreSQL where SQLite stores
  it (for example a sequence record ID over 200 characters: the batch is
  recorded as failed).
- A free host has no persistent folder: the files of a study then answer 410,
  as in the walk above.

Not done: nothing was created or tried on Render (the Blueprint was not used;
no database, no new web service, not Render's PostgreSQL); Google sign-in is
not registered; no paid plan was chosen. Not tried either: Linux, Docker or
gunicorn with saved studies; a 512 MB host; real Google sign-in (still only
the simulated Google of the tests, now also on PostgreSQL); `pg_dump`; two
server processes; two imports into one study at the same moment.

- Tests: the whole suite, before these documents and the last corrections
  were written: "Ran 1914 tests", OK (skipped=1). The final run on the local
  PostgreSQL 18.7 server with the three changes: 894 tests (the 888 and the
  6 of `tests.test_render_blueprint`), 878 passed, and the same 16
  SQLite-only tests did not. A last read of the changes before the commit
  (three readers: the code, the Blueprint against the application, and what
  may be published) found nothing that had to stop it and led to these
  corrections: two comments (`study_views.py`, `studies/db.py`: an
  `options=` part in a PostgreSQL address is replaced by the UTC option),
  one more assertion in `test_the_history_search_finds_an_earlier_id` (the
  search statement itself must ask the database to ignore letter case; it
  fails when the search is changed back to `contains`), and two stale
  current-state lines in `docs/SURVEILLANCE_CAPABILITIES.md`. After them:
  `tests.test_specimen_relabel` and `tests.test_studies`, "Ran 84 tests",
  OK; and the 27 modules that read documents, every frontend module, the
  modules of account group D and `tests.test_render_blueprint`, "Ran 263
  tests", OK.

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
