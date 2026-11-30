# Usability and performance pass (2026-11-30)

Branch `feat/usability-performance` (from `feat/wording-cleanup` at 045c403). No calculation, threshold, model,
quality filter, uncertainty method, multiple-testing correction, or eligibility rule changed. The screenshots
mentioned in the request were not attached to the conversation; the pass follows the written description.

## What was simplified

**Upload page**
- One selector, `Auto-detect · Individual sequences · Pooled data · Both` (Auto-detect is the default), replaces
  the three explanatory cards, their small workflow diagrams, and the separate automatic-detection option.
- Main copy: "Upload your data" / "We'll identify your files and show which analyses they support."
- One "Needs:" line for the selected option only. The combined option still says the cross-source comparison
  needs the one matching reference genome.
- One limits line generated from the configuration: "Up to 20 files, 10 MB in total."
- The publication search is one checkbox, "Find missing sample dates and locations", with the cost-approval
  note beside it.
- One small "Try an example" row of four buttons, labeled "Simulated data with known answers".
- The restriction stays visible: "Public or de-identified research data only. No accounts or permanent storage."

**Review page**
- "Files recognized" has three columns: File, Detected data ("Pooled variant table"), and Contents
  ("7,973 rows · 52 sample IDs"), all generated from the uploaded file. The Role column, its routine
  dropdown, the "Your choice" badge, and the "uploaded as…" text are gone.
- Each file's format recognition (for example the Fontenele et al. supplementary table), evidence, IDs, and
  notes are under "File details", with a "Wrong type? Use this file as …" correction.
- An ambiguous or conflicting file gets one plain question in its row (for example "One sequence: is it the
  reference genome or one individual sequence?"). Nothing is guessed: the run stays disabled until it is
  answered.
- "Analyses that will run" is a short list. Reasons and unavailable analyses are under "Why each analysis
  runs, and N not available". An unavailable analysis the selected data type depends on (sequence comparison,
  pooled analyses, or cross-source evidence) stays visible with what it needs.

**Charts**
- Changes-over-time charts lead with one takeaway generated from the model result, for example
  "14408:C>T: No statistically supported change over time (adjusted p = 0.993)", then one reading note:
  "Point bars show read-sampling uncertainty; shaded bands are model confidence bands." "Crosses mean unknown,
  not 0%" is added only when the chart draws unknown observations.
- The legend gains a "95% read-sampling interval" entry, so observation error bars and model confidence bands
  are told apart in the chart too.
- Slope, confidence interval, fitted percentage-point change, method, the observed-date restriction, and the
  source attribution are under "About this chart" (now with a Source entry instead of a badge beside every chart
  title). The PDF still prints the method text after each caption.
- The mutation selector names the mutation and source only; the result is no longer repeated there.

**Downloads**
- Two main actions: "Download report (PDF)" — "Findings, key charts, and limitations." and "Download tables
  (Excel)" — "Main result tables (N sheets)", with N counted from what the workbook will hold. The PDF holds the
  findings, up to 8 key charts, and the limitations, so "key charts" replaces "charts". The workbook holds the
  listed main tables (now including the changes-over-time model results); larger tables stay CSV only.
- Export state: "Preparing report…" / "Preparing tables…", repeated clicks ignored while one is prepared,
  the finished file reused for that result, and a "Try again" button if preparing fails (including expired
  results, whose server message is shown).
- One exclusion notice generated from the actual exclusions ("Two large tables are excluded from online
  downloads and the workbook."), with the file names and local-generation instructions in details.
- The retention notice stays visible: "Download soon: results remain available for up to 10 minutes, sometimes
  less. Anyone with this results link can download them." Upload deletion is under Run details › Data handling.
- Remaining CSV tables and PNG charts are under "Individual files", grouped by analysis, with labels such as
  "Variants after quality control (CSV)" and "Sample-by-variant heatmap (PNG)"; each chart's own link reads
  "Download chart (PNG)".
- Provenance and input mapping are one "Run details" section that keeps the three stages apart: Selected at
  review, Supported by the data (before the run), and Executed (pipeline stages in order).
- The optional publication search moved to the end of the overview, beside the sample information.

**Running state**
- The working banner now shows the server's actual stage ("Now: Fitting changes-over-time models (analysis
  running 0:42)"), polled from `/progress/<id>`. Before the server reports a stage it says "Waiting for the
  server to start the analysis…", which separates queueing or a sleeping instance from the analysis itself.
  Duplicate submissions were already blocked and still are. This is clearer feedback, not a speed-up.

## Performance

**Method.** `profile_run.py` (scratchpad) sends the browser's auto-detect upload (`POST /review`), then `POST
/run`, then each export twice, through the Flask test client in a fresh process per run, timing each stage by
wrapping the app's own functions. Same inputs and default settings before and after; two runs each; before =
045c403 in a separate worktree. Peak memory is the process's peak working set. Windows laptop, Python 3.11,
one process; not the hosted server.

**What caused the slowdown (before, Fontenele mmc2 + NC_045512.2 FASTA + GenBank):** the run took 22.9 s:
drawing 28 charts 11.6 s (two heatmaps alone 3.3 s, because every cell was a separately hatched patch), the
longitudinal step 6.5 s (about 2.5 s of it drawing its 9 charts), preparing download files 2.6 s. The
workbook was also parsed four times across review and run. Excel export took 6.7 s on first click (openpyxl
writing about 880,000 cells), the PDF 1.2 s; review 1.2 s; page rendering 0.15 s.

**Optimizations implemented**
1. Heatmap cells are drawn in a few batches (one collection for the plain cells, one compound path per hatch
   style) instead of one patch per cell. Same geometry, colors, and hatches; pixel comparison differs only at
   anti-aliased hatch edges (5% and 1% of pixels).
2. A parsed worksheet is reused while the same bytes are read again (review and run), keyed by the file's
   SHA-256, sheet, header row, and size limit; two entries at most, 10 minutes, tables up to 3 million cells;
   callers receive copies.

**Before → after (mean of 2 runs)**

| Stage | mmc2 + FASTA + GenBank | mmc2 only |
|---|---|---|
| Review request | 1.17 → 1.17 s | 1.15 → 1.11 s |
| Run request (analysis, downloads, page) | 22.9 → 19.3 s (−16%) | 21.3 → 17.8 s (−16%) |
| — chart drawing | 11.6 → 9.4 s | 11.1 → 9.1 s |
| — longitudinal step | 6.5 → 6.3 s | 6.4 → 6.2 s |
| — preparing downloads | 2.6 → 2.5 s | 2.3 → 2.1 s |
| PDF, first click | 1.2 → 1.0 s | 1.0 → 1.0 s |
| Excel, first click | 6.7 → 7.0 s | 5.1 → 5.4 s |
| Excel or PDF, second click | 0.01 s (reused) | 0.01 s (reused) |
| Peak memory | 404 → 410 MB | 382 → 400 MB |

The Excel time rose 0.3 s because the workbook now includes the changes-over-time results sheet. Peak memory
rose 6–17 MB from the worksheet cache.

**Outputs preserved.** Every CSV download of the Fontenele run is byte-identical before and after (57 identical
files); the only changed files are the two heatmap PNGs (rendering) and the eight trajectory PNGs (the new legend
entry). Sample and variant counts, QC decisions, availability, classifications, and numbers are therefore
unchanged.

**Investigated, not implemented**
- Drawing hidden charts on demand (about 2 s for the 7 trajectory charts not shown first): it would keep chart
  inputs in memory and make charts disappear from an open page once results expire.
- Faster workbook writing: openpyxl writes cell by cell; installing `lxml` would let openpyxl use its faster
  writer, but that is a new dependency and was not installed.
- The longitudinal per-mutation summaries: vectorizing them could change which row is picked on tied dates.

## Verification

- All CSV downloads were compared before and after for four runs: Fontenele with reference and GenBank, Fontenele
  alone, the integrated example, and the longitudinal example. Every CSV is byte-identical; only chart PNGs changed.
- Pages were checked in the browser pane at 1280 px and 375 px (no sideways scroll): the upload selector
  (including "Both"), the review page with a recognized workbook, an ambiguous one-sequence FASTA, a file
  uploaded in the wrong field, and a missing reference blocking cross-source evidence; the results page's trend
  captions and downloads (two excluded tables on Fontenele).
- An expired result returns the server's "no longer on the server" message, which the export status shows
  with "Try again" (existing route; message unchanged).
- Tests: `python -m unittest discover -s tests`: 894 tests, OK, 1 skipped (the optional real-NCBI test, as before). 37 page-text assertions in 12 older test files were updated to the new wording with the
  same intent; new `tests/test_usability_pass.py` (16 tests) covers recognition summaries, plain questions, the
  upload selector and limits, the trend takeaway and details, file labels, the workbook's new sheet, stage
  reporting, and that the worksheet cache returns the same table, protects its copy, and rereads a changed file.

## Remaining limitations

- Not measured on the hosted (Render free) server; the timings above are local.
- The Excel workbook still takes 5–7 s on its first click for a large analysis.
- The review still parses an uploaded workbook twice, because its first read uses an explicit header row (a
  different read option); its later read and the run reuse the parse.
- No human usability review.
