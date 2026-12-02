# Surveillance overview and the optional sample register (2026-12-02)

Branch `feat/surveillance-overview` (from `graph_update`, 6b421d0). The surveillance overview is at the top of the
existing Overview section of the results page. The detailed analyses follow underneath, unchanged. The overview
uses one result object (`genomics/surveillance_overview.py`), and the page, the summary text, the charts, the
overview CSV, the overview figure, the PDF report, the workbook, and `analysis_summary.json` all read it. No
existing calculation, threshold, reference check, or validation changed.

## What the results page shows now

1. **Header.**
   - Data source: "Uploaded snapshot", or "Synthetic example (simulated data)" with a "Simulated records"
     label, only when a bundled example was run.
   - Reporting scope.
   - Register snapshot date, kept separate from the analysis run time (UTC).
   - Actions: "Overview (CSV)", "Overview figure (PNG)", "Copy summary", and the existing "Download results".
2. **Surveillance overview** (only with a register). Four cards and one plain-language summary:
   - specimens received (or registered);
   - specimens sequenced;
   - usable representative genomes;
   - genome recovery.
3. **Supporting graphs** (only when the register supports them). Three compact panels:
   - sequencing outcomes by week received (or collected);
   - genotype composition with counts, percentages, and the denominator;
   - genotype composition by week of collection.
4. **Data gaps and checks.** "What would complete this overview" names what is missing and what each addition
   unlocks. "Register checks and links" shows:
   - warnings;
   - how many representative IDs match sequences analyzed in this run;
   - the unmatched IDs;
   - analyzed sequences that are not in the register.
5. **Nextstrain link.** The collaborator's dataset, when one is configured, or "not configured".
6. **Records analyzed in this run.** The existing counts, unchanged. Without a register they stay the primary
   row, and no laboratory metric is shown. Main findings, limitations, and the other sections follow as before.

## Input: the surveillance sample register (optional)

Upload it with the other files: through Auto-detect, or the "Surveillance sample register (optional)" field under
"More optional files". It is recognized by its headers: `Specimen_ID`, `Sample_Kind`, and `Sequenced` or
`Genome_QC_Status`. Pooled metadata that only has a `Specimen_ID` column is therefore never taken for a register.
CSV, TSV, and XLSX are read with the app's existing table reader. Every value is read as text, so leading zeros
are kept. Headers are matched ignoring case, spaces, and underscores.

| Column | Required | Values and meaning | Unlocks |
|---|---|---|---|
| Specimen_ID | yes | One biological specimen per row (not a library, run, or mutation row). Trimmed; otherwise exact. | Every count |
| Sample_Kind | yes | `individual` or `pooled`; always counted apart | Every count |
| Representative_Sequence_ID | no | The exact FASTA record ID chosen to represent an individual specimen. One per cell; one specimen per ID. | Usable genomes, linkage to this run |
| Collection_Date | no | YYYY-MM-DD | Genotype composition over time |
| Received_Date | no | YYYY-MM-DD; evidence of receipt | "Specimens received" (otherwise "registered") |
| Location_Name | no | Site label (never turned into coordinates) | Kept in the register |
| Sequenced | no | `yes`, `no`, `unknown` (blank = unknown) | Specimens sequenced; recovery denominator |
| Genome_QC_Status | no | `pass`, `fail`, `pending`, `unknown` (blank = unknown); pass/fail need Sequenced = yes | Usable genomes; genome recovery |
| Genome_QC_Rule | recommended | The laboratory's acceptance rule or version | States the basis of "usable" |
| Genotype | no | Sample-level label from a documented typing source; blank = unassigned | Genotype composition |
| Typing_Scheme | with Genotype | The typing scheme; schemes are never merged | Genotype composition |
| Typing_Version | recommended | Version of the scheme or tool | Genotype composition (one scheme and version at a time) |
| Snapshot_Date | recommended | YYYY-MM-DD when the statuses were assessed | Header and exports |

- **Blank template:** `examples/surveillance/surveillance_register_template.csv`. It is written from the parser's
  column list, and a test checks that they match. Download it from the upload page or
  `/examples/surveillance_register_template.csv`.
- **Synthetic worked example:** `examples/surveillance/synthetic_surveillance_register.csv`.
  - It has 8 individual and 2 pooled invented specimens, linked to the bundled synthetic sequences IND_A–IND_D.
  - The two failed specimens name sequences that are not uploaded.
  - "Try an example › Surveillance overview" runs it with the integrated example files through the normal
    review.
- **Contract fixture:** the input contract's own example is in `tests/fixtures/surveillance_contract_register.csv`
  for the tests.

### Validation (in the review step, before anything runs)

**Refused, with row numbers:**
- missing required columns;
- a blank Specimen_ID;
- a value outside the allowed list;
- pass or fail without Sequenced = yes;
- a date that is not YYYY-MM-DD;
- two sequence IDs in one cell;
- one sequence ID for two specimens;
- a Genotype without a Typing_Scheme;
- the same Specimen_ID twice with different values.

**Warned:**
- an exact repeat of a row (counted once);
- a year-only or year-month date (kept, but left out of charts by date);
- ignored extra columns;
- representative IDs in pooled rows (ignored);
- genotype labels in pooled rows (not counted);
- several snapshot dates.

An invalid register disables "Run analysis" and names only the register; the scientific files are not changed.
A register on its own cannot be run: it is used together with sequences or pooled variant files.

## How each number is calculated (one cohort: individual specimens in the uploaded register)

| Number | Numerator / rule | When it is not shown |
|---|---|---|
| Specimens received | Rows with a Received_Date | No receipt dates: the card reads "Specimens registered" (all rows). Some missing: the count with dates and how many lack one. |
| Specimens sequenced | Sequenced = yes | Unknown status is listed apart, never as "no" |
| Usable representative genomes | Sequenced = yes, QC = pass, and a Representative_Sequence_ID | A pass without a representative is not counted (and is listed) |
| Genome recovery | Usable genomes ÷ sequenced, × 100 | Unavailable, with the reason, when: nothing is sequenced (the denominator would be 0); any sequenced specimen has pending or unknown QC (a labeled "known outcomes only" subset is shown with its own numerator and denominator); or a pass has no representative |
| Genotype share | Eligible genomes with that label ÷ all eligible genomes, unassigned included | Unavailable when there are no usable genomes, no labels, or more than one typing scheme or version |
| Typing coverage | Assigned ÷ eligible | As for genotype share |
| Composition over time | The same eligible genomes by Monday-starting collection week | Undated genomes stay in the totals and are counted as left out |
| Outcomes by week | Specimens by received week (collection week when no receipt dates), with sequenced and usable counts | Labeled as a cohort view, not the week sequencing happened (the register has no sequencing date) |

- QC and genotype outcomes are labeled "laboratory-reported", with their rule. The app does not verify them from
  an identifier.
- Reference mapping, callable coverage, "retained after QC", or a partial sequence never count as a usable genome.
- Pooled specimens are counted separately (registered and sequenced). They are linked to the pooled analysis only
  through a `Specimen_ID` column in the pooled variant files. Library `Sample_ID`s are never used as specimen IDs,
  and pooled data never produce genotypes.
- Linking to this run uses exact IDs only: no row order, no similar IDs, and no accession-version
  normalization.
- Composition is among sampled genomes, not population prevalence, and the weekly patterns are descriptive (no
  trend test).

**Input contract check (independent test values):** 8 received, 6 sequenced, 4 usable genomes, recovery 4/6 =
66.7%, Genotype A 2/4 = 50%, Genotype B 1/4 = 25%, unassigned 1/4 = 25%, typing coverage 3/4 = 75%, and the
weekly splits (week of Nov 23: A 1/2, B 1/2; week of Nov 30: A 1/2, unassigned 1/2).

## Exports (all from the same object)

- `surveillance_overview.csv`: one row per metric, with value, numerator, denominator, percent, detail, source,
  sample kind, period, data source (including the synthetic label), snapshot date, analysis time, and scope. It
  also has status counts, genotype rows, weekly rows, pooled rows, and the run's own counts.
- `surveillance_overview.png`: a one-page stakeholder figure (header, cards, summary, composition). It is the
  first figure in the PDF report.
- PDF report: a "Surveillance overview" section first. Workbook: a "Surveillance overview" sheet, and the summary
  text on the Summary sheet. `analysis_summary.json` has a `surveillance` section.
- The overview CSV and figure are made only when a register was uploaded; runs without one keep their previous
  downloads.

## Nextstrain

Set `NEXTSTRAIN_DATASET_URL` on the server to the collaborator's dataset (an https address with a path, for
example `https://nextstrain.org/groups/<group>/<dataset>`). Without it, or with only the homepage, the page says
"not configured". Nothing is synchronized.

## Filters and updates

The overview shows an unfiltered view of the whole uploaded register (one-off runs) or of the study's current
revision (persistent studies); no date or site filter was added, so the overview and its exports describe the whole
scope they state. Ongoing surveillance uses **persistent studies** (docs/PERSISTENT_STUDIES.md): each committed
batch adds only new or changed records to the retained study, the overview refreshes at once, and the detailed
analysis states which revision it describes. One-off uploads without a study are still held for about 10 minutes.
No live feed is implied: updates come from committed batches.

## Limitations

- One representative genome per individual specimen. Several accepted genomes per specimen are not modeled.
- Genome-QC and genotype outcomes are imported as reported; the app does not re-check genome quality or typing.
- There is no sequencing-event date, so the outcome chart is a cohort view.
- No overview filters yet (see above). Persistent studies: docs/PERSISTENT_STUDIES.md.
- Validated only with synthetic registers; no real laboratory register was available.
- Not deployed or measured on the hosted server.
