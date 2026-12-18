# Surveillance overview and the optional sample register (updated 2026-12-06)

Branch `feat/surveillance-continuity`. The first version of the overview and of saved studies is commit `108a410`
(December 2). The changes described here as current (register mapping, typing contexts, filters, per-study
settings, scientific-file corrections, the new page order, the five review fix rounds of December 3, and a closing correction of two findings) are
commit `6c5fdfa` on that branch, which was pushed to GitHub under the same name on December 3. The label-spelling
rules of December 4 ("Label spellings" below) are a later commit on that branch, made after that push. The simpler
layout of the overview block described in "The results page, top to bottom" is a later change on this branch, made
on December 6, 2026 after commit `5bce444` (commit `add09ce`): it changes what the page shows and where, not any
number, rule or export file. What a visitor can upload in the one-off route (rules V-A1 and V-A2 under
"Validation", the register field in Auto-detect, the example button) is a later change on this branch, made on
December 7, 2026 after commit `add09ce`, committed as `4f10b42` on December 18, 2026. The hosted staging site ran
`add09ce` from December 7, 2026 and runs `8e7173d` since December 18, 2026, so it has this change now; only the
home page, the built files and the saved-studies notice were observed there; no analysis was run on it. Nothing was
merged into `main`.

The surveillance overview is the top of the existing results page. The detailed analyses follow underneath. One
result object (`genomics/surveillance_overview.py`) feeds the page, the summary sentence, the charts, the overview
CSV, figure and PDF, the full PDF report, the workbook, and `analysis_summary.json`. No scientific calculation,
threshold, reference check, or validation rule of the detailed analyses was changed by the overview.

What is available with which inputs, and what the page says when an input is missing:
`docs/SURVEILLANCE_CAPABILITIES.md`. Saved studies: `docs/PERSISTENT_STUDIES.md`.

## The results page, top to bottom

The same page serves a one-off upload and a saved study.

1. **Header.** The number of input files with a link to their list, and "Download results". File names are not
   listed above the overview. A saved study shows its own header instead (study name, revision, newest import,
   source systems, one freshness sentence, study actions).
2. **Heading and one data line.** The heading "Surveillance overview" has no buttons beside it. Under it, on a
   one-off page and on a retained report page, one muted line says which data these are, its items separated by
   " · ": the data source ("Uploaded snapshot", "Retained study data", or a synthetic label; for the bundled
   example "Synthetic example" with the badge "Simulated records", so "simulated" is said once in the line; a
   label that already says "not real surveillance data" gets no badge), the reporting scope (a one-off run adds
   "Whole register (no filter)"), "Register snapshot <date>" (or "not supplied"), and on a one-off page
   "Temporary analysis: results stay about 10 minutes". A retained report ends the line with "Analysis run
   <time>" instead ("(covers revision N)" for an analysis report). The analysis time (UTC) of a one-off run is
   no longer in this line: it is in the provenance block under "Data and methods" and in every export. For the
   synthetic example the line reads "Synthetic example", the badge, then "· Uploaded register: 10 specimen(s) (8
   individual, 2 pooled); detailed sections below use only the files analyzed in this run · Whole register (no
   filter) · Register snapshot 2026-03-30 · Temporary analysis: results stay about 10 minutes". Without a
   register the line holds the data source and the temporary note. A saved-study page has no such line (its
   header states the data); it shows its filter form and the "Reporting scope" line here instead. When a filter
   is active, the "Filtered view" sentence follows.
3. **Primary numbers.** With a register: four cards (received or registered, sequenced, usable representative
   genomes, genome recovery), each with its numerator and denominator, and the reasons of any card that is not
   available. Under them one plain sentence says the cards in words, without the snapshot (the data line names
   it), for example "Of 8 individual specimens received, 6 were sequenced and 4 yielded an accepted
   representative genome (genome recovery 4/6 = 66.7%). QC and genotype outcomes are as reported by the
   laboratory." It is built by the same code as the first sentence of the summary
   (`outcome_sentence()` in `genomics/surveillance_overview.py`), is stored as `summary_lead`, describes a
   filtered selection as the cards do, prints, and is never exported. An overview saved before this change has
   no `summary_lead`, and its page shows no such sentence. Without a register: the run's own counts, labeled as
   analysis counts, and the summary sentence.
4. **Two overview panels** side by side on wide screens: sequencing outcomes, and genotype composition. Each
   chart's numbers in words ("In numbers: …") are out of view on screen but read by screen readers and printed
   (the data tables are not printed). Each chart's closed data table is titled with its dates, for example
   "Data table: 4 weeks, 2026-03-02 to 2026-03-23" ("Data table: 1 week, 2026-03-02" for one row); its
   accessible name also names the chart, so the two tables can be told apart.
5. **One time panel:** genotype composition by collection week (by month when the span is longer than 26 weeks).
   Below 1500 px it spans the full width under the two panels; from 1500 px the three panels stand in one row
   when the time series has at most twelve weeks or months, and the time chart is never wider than its column.
   Above 900 px chart images are capped in height and each panel keeps its own height; a series of more than
   twelve weeks or months takes the full row with its chart uncapped, so it uses the whole row (the panels above
   it then stack, and their charts keep the cap). Likewise, when the "Sequencing outcomes" chart has more than
   twelve weeks or months, the panels stack and that chart uses the whole row uncapped.
6. **Notes that qualify the numbers**, below the charts (directly after the cards and their sentence when there
   are no charts): who reported the outcomes (the same sentence the exports print, for example "QC outcomes:
   laboratory-reported (imported with the register); … Not computed or verified by this application."), and how
   pooled specimens are counted, in one line, for example "Pooled specimens are counted separately: 2
   registered, 1 sequenced. Pooled data never give individual genotypes.", followed by a closed disclosure "How
   pooled rows are linked to the pooled analysis" that holds the link note (it prints open). A register with
   pooled specimens only and no cards shows the link note itself, as before. Then the label-spelling note when
   labels were counted together or look-alike genotype names exist.
7. **Share row** ("Share this overview", not printed): the overview export links (CSV, PNG, PDF) and "Copy
   summary", below what they export. On a saved-study page the sentence saying what the export buttons give
   ("The export buttons give …", ending "Dates select by collection date.") is in this row too; for an empty
   filtered selection the row holds only that sentence and the links to the retained report.
8. **Two closed disclosures** ("Summary sentence (for reports and messages)", "What would complete this
   overview"), the register checks where the page shows them, and the footer line (Nextstrain, and "not a live
   feed"). On a saved study whose owner ticked the build, a closed Nextstrain box follows (not printed;
   see "Nextstrain").
9. **Main findings:** three, with "More findings (N)" for the rest. Limitations sit beside them on wide screens.
10. **Detailed analyses:** variation, mutation trends, related samples, cross-source comparison, sequencing
   evidence and QC, advanced sections. On a saved study whose overview is newer than its detailed analysis, each
   detailed section says which revision it describes.
11. **Data and methods** (last): reports and downloads, input files (or a study's "Inputs used"), the provenance
   block with the declared context, register checks with the column mapping and unused columns, count
   definitions, how the sources were connected, methods, limitations, and run details.

Printing: disclosures print open (on the results page and on a retained report page), long tables print their
first rows with repeated headings, bulk detail prints one line saying where it is, and the summary sentence is not
printed (the printed cards say the same; it stays on screen and "Copy summary" still works). Chart images print at
most about 3 in (7.6 cm) tall. No page break is forced before a section; panels and sections may continue on the
next page between their blocks, a heading stays with its first block, and a chart stays with its title and the
start of its caption. In the checked pages the overview (header, cards, three panels, Nextstrain line) ended on
page 2 on Letter and A4, and no page except the last was more than about one third blank (highest measured: 32%).
The header navigation of the saved-study pages does not print. Print was checked only in headless Chrome.
Since the change of December 6, 2026, the print rules also show each chart's "In numbers" line (out of view on
screen), print the plain sentence under the cards and the notes below the charts (with the pooled-link disclosure
open), and leave out the share row. The printed pages of the changed block were not checked; the page counts above
are from before that change.

## Input: the surveillance sample register (optional)

One row per biological specimen (not per library, run, or mutation row). CSV, TSV, or XLSX, read with the app's
existing table reader. A gzip-compressed file is decompressed first. The 60 MB decompression limit is one
budget for the whole upload, not a per-file limit: in the one-off route the files of one upload, compressed or
not, are counted in the order they arrive, and a gzip file is refused when its decompressed content would go past
what is left of 60 MB (a saved-study batch counts only its gzip files and its refusal says to split the batch:
see `docs/PERSISTENT_STUDIES.md`). Every value is read as text, so leading zeros
are kept. The register never replaces the FASTA, metadata, pooled-variant, or reference inputs, and it is never
sent through the individual FASTA-metadata validator.

| Column | Required | Values and meaning | Unlocks |
|---|---|---|---|
| Specimen_ID | yes | One biological specimen per row. Trimmed; otherwise exact. IDs that differ only in letter case or spaces are never merged; the review and the batch preview warn about them. | Every count |
| Sample_Kind | yes | `individual` or `pooled`; always counted apart | Every count |
| Representative_Sequence_ID | no | The exact sequence record ID chosen to represent an individual specimen. One per cell; one specimen per ID. An ID that matches a sequence record only when letter case is ignored is not linked and is named in a warning. | Usable genomes, linkage to the analysis |
| Collection_Date | no | YYYY-MM-DD | Composition over time, date filter |
| Received_Date | no | YYYY-MM-DD; evidence of receipt | "Specimens received" (otherwise "registered") |
| Location_Name | no | Site label (never turned into coordinates). Spellings that differ only in letter case or spaces are counted and filtered as one site, with a note | Site filter |
| Sequenced | no | `yes`, `no`, `unknown` (blank = unknown) | Specimens sequenced; recovery denominator |
| Genome_QC_Status | no | `pass`, `fail`, `pending`, `unknown` (blank = unknown); pass/fail need Sequenced = yes | Usable genomes; recovery |
| Genome_QC_Rule | recommended | The laboratory's acceptance rule or version; rules that differ only in letter case or spaces are one rule | States the basis of "usable" |
| Genotype | no | Sample-level label from a documented typing source; blank = unassigned. Counted exactly as written: names that differ only in letter case or spaces (for example AA, Aa and aa) are separate genotypes, named in a note so that the register can be corrected | Genotype composition |
| Typing_Scheme | with Genotype | The typing scheme; different schemes are never merged (spellings that differ only in letter case or spaces are one scheme since 2026-12-04, with a note) | Genotype composition |
| Typing_Version | recommended | Version of the scheme or tool; spellings that differ only in letter case or spaces are one version of that scheme | Typing context |
| Snapshot_Date | recommended | YYYY-MM-DD when the statuses were assessed | Header and exports |

- **Blank template:** `examples/surveillance/surveillance_register_template.csv`, generated from the parser's
  column list (a test keeps the checked-in copy equal). Download it from the upload page or
  `/examples/surveillance_register_template.csv`. The upload page's column list is built from the same schema.
- **Synthetic worked example:** `examples/surveillance/synthetic_surveillance_register.csv` (8 individual and 2
  pooled invented specimens). Since December 7, 2026 the upload page's button "See an example dashboard (simulated
  data)" (under "No data yet?") runs it with the integrated example files and shows the results at once, without a
  review step. The form field `run_surveillance_example` runs the same files through the normal review for scripts
  (`validation/make_surveillance_sample_exports.py`) and has no button. All example data are synthetic.

### Recognition, aliases, and column mapping

- **Header matching.** First the exact name (case, spaces, underscores, and hyphens ignored), then a short list of
  documented aliases, then the user's choice. Aliases rename a column; they never translate its values. Examples:
  `Specimen`, `Specimen Number`, `Specimen No` → Specimen_ID; `Date Collected` → Collection_Date; `Date Received`,
  `Receipt Date` → Received_Date; `Site`, `Location`, `Collection Site` → Location_Name; `Genome QC` →
  Genome_QC_Status; `Genotyping Scheme` → Typing_Scheme; `Status Date` → Snapshot_Date. The full list is
  `ALIASES` in `genomics/surveillance_register.py`, and the upload page shows it under "Register columns".
  Headers such as `Type`, `Status`, or `Lab No` are never guessed.
- **Automatic recognition (one-off upload).** A table is a register when it has Specimen_ID and Sample_Kind (by
  name or alias) and an outcome column (Sequenced or Genome_QC_Status). An early-stage register without outcome
  columns is recognized by Specimen_ID and Sample_Kind alone, but only when no other role fits the table. Pooled
  metadata with only a Specimen_ID column is never taken for a register. Rule V-A2 (December 7, 2026; recognition
  itself is unchanged): a table that is not recognized but looks like a register (at least three register fields
  by name or alias, at least one of them register-specific: Specimen_ID, Sample_Kind, Sequenced,
  Genome_QC_Status, Genome_QC_Rule, Representative_Sequence_ID or Typing_Scheme; and a required field missing) is
  named in the review: "<file> looks like a surveillance sample register (it has 'h1', 'h2', …) but has no X
  column under this name or a documented alias. Choose 'Surveillance sample register' for this file in the table
  below to pick its columns, or choose 'Not used' to leave it out. If it is sample metadata, choose its role
  instead." Its role select shows "Choose…", and Run stays disabled until a role is chosen. Before, the app
  suggested "Not used" for such a table and Run was enabled, so the file could be left out silently. A saved
  study's batch form is unchanged.
- **Declared register.** A file put in the register field, or given the role "Surveillance sample register" in
  the review, is a register whatever its headers. Since December 7, 2026 the register field is also shown in
  Auto-detect (badge "Optional"), and the Auto-detect file box reads "Required without a register".
- **Mapping in the one-off review.** For a register, "Columns used from <file>" shows one select per field (the
  current column preselected, and "(not used)"), and lists the unused columns. Two headers for one field (also an
  exact duplicate header), or one column chosen for two fields, must be settled by a choice. A missing required
  field gives "Choose the column for Specimen_ID." and blocks Run. Choices survive "Update review" and Run, and can
  be saved in a mapping profile.
- **Mapping in a saved study.** See `docs/PERSISTENT_STUDIES.md`: the batch preview has the same selects and an
  "Apply mapping" button; the command line uses `--map FIELD=HEADER`. Without the register field (or
  `--role register=FILE`), a study batch recognizes a register only by the standard `Specimen_ID` and
  `Sample_Kind` headers; aliases alone are not enough there.
- **Record of the mapping.** The mapping, the unused columns, and the original headers are kept in
  `analysis_summary.json`, in the provenance rows of the overview CSV, on the page (Data and methods), and in
  `import_provenance.csv` when that file exists (runs with pooled data).
- **Dates.** A spreadsheet date cell arriving as `YYYY-MM-DD 00:00:00` is read as that date (with a note); any
  other time of day is refused.

### Label spellings (since 2026-12-04)

The user decided on 2026-12-04: "Standardize texts since that can improve operations and understanding", for data
values, with the behaviour "Merge labels, warn on IDs" (`genomics/label_spelling.py`). The same day the user
narrowed it: "Dont change everything we still need to keep meaning. Like for things that shouldnt matter generally
like meta data like sample name or something right we cant just change the meaning of the nucliotide changes"
(`.claude/specs/standardize/AMENDMENT_1.md`). This changes how descriptive labels are counted: site, typing
scheme, typing version and QC rule names are merged, with a note. A genotype is a typing result and is counted
exactly as written; look-alike genotype names are only named. IDs are only flagged, never merged.

- **One rule.** Two values are one label when they are equal after runs of spaces become one space, the ends are
  trimmed, and capital letters become small (`" ".join(text.split()).lower()`). Because the rule uses Python's
  `str.split()`, a tab or a no-break space counts as a space. Nothing else is ignored: hyphens, underscores, dots,
  digits and a removed space keep labels apart (`GII.4 Sydney` and `GII.4Sydney`, `Cluster 72` and `Cluster-72`,
  `DEMO-v1` and `DEMO-v2` stay different).
- **Merged when counting:** Location_Name, Typing_Scheme, Typing_Version and Genome_QC_Rule. A site, scheme or QC
  rule is one label over the whole register or revision; a version only within its scheme (typing contexts are
  never combined). "Not stated" (a blank site) is the application's own word and is never merged with another
  spelling: a site written "not stated" stays a site of its own.
- **Genotypes are counted exactly as written** (`SEPARATE_FIELDS`). Capital letters can carry meaning: "AA", "Aa"
  and "aa" are three genotypes, each with its own count. Within one typing scheme and version (after the scheme
  and version spellings above are settled), genotype names that differ only in letter case or spaces are
  *look-alikes*: they are named in the note and in the overview CSV (rows `label_lookalike`) so that the person
  can correct the register, and they are never counted together. A written "unassigned" is not named as a
  look-alike of "Unassigned" (blank genotypes). Look-alikes are looked for on individual rows only: a genotype
  label on a pooled row is kept in the register but never counted, so it is never named. The row counts in the
  note are register rows of individual specimens, including rows without an accepted genome (QC fail or pending),
  so they can be larger than the counts in the composition, which holds accepted genomes only. For a register whose
  only spelling differences are in the Genotype column, every number of the overview (cards, composition,
  per-context tables, weekly counts, ranking, CSV counts) is the same as before this work.
- **Nothing is rewritten.** The register, the stored study values and every exported row keep what was written;
  only a counting copy inside the overview uses one spelling per label.
- **Shown spelling.** The spelling with the most rows among the rows before any filter; on a tie the one that
  sorts first by plain string comparison. It does not depend on row order, and it can change from one revision to
  the next as counts change.
- **Always stated.** When labels were counted together or look-alike genotype names exist, the page (under the
  cards and in the provenance block, "Label spellings"), the overview CSV (a provenance row "Label spellings", one
  `label_spelling` row per written spelling of a merged label with its rows, and one `label_lookalike` row per
  look-alike genotype name), `analysis_summary.json` (`surveillance.label_spellings`, with the lists `merged` and
  `separate` and the note `text`), the workbook, the overview PNG and the PDF state them, for the whole register
  or revision also under a filter. The note first names the merged labels ("In the whole register, spellings that
  differ only in letter case or spaces are counted as one label: …"), then the look-alike genotypes, for example
  "Genotype names are counted exactly as written, because capital letters can carry meaning: in DEMO-TYPING
  (DEMO-v1), “Genotype A” (1 row) and “genotype  a” (1 row) are counted as separate genotypes. If they are one
  genotype, correct the register." It ends "Every row keeps its own spelling; no value was rewritten." only when
  something was merged. It names at most 6 labels (or look-alike groups) and 4 other spellings per label (4
  spellings per group) and then says "and K more (every spelling is in the overview CSV, rows “label_spelling”)"
  or "(… rows “label_lookalike”)"; the CSV and the JSON hold every one. The time-chart caption adds "Typing scheme
  or version spellings that differ only in letter case or spaces are counted together." when the chart's own
  scheme or version was merged, and "Genotype names that differ only in letter case or spaces are counted
  separately." when look-alike genotype names exist in the charted scheme and version. The one-off review shows
  the same note before the run under "Label spellings (information; this does not stop the analysis)"; it does
  not stop the run.
- **IDs are never merged.** Specimen_ID, Representative_Sequence_ID and sequence record IDs are compared exactly.
  The key is used only to find look-alikes, which are warned about and never block: two Specimen_IDs of one file
  that differ only in letter case or spaces; two representative IDs of one file that differ only in letter case;
  in the one-off review a representative ID that matches an uploaded FASTA record only when letter case is ignored
  (the specimen is NOT linked). In a saved study's batch preview, also: an ID the batch adds (or the new ID of a
  correction) that looks like a specimen of the same source system already in the study; a representative ID and
  a sequence record that match only when letter case is ignored, in either direction; a representative ID that
  looks like the representative of another specimen of the study. The one-off results page lists the one-off
  warnings under "Register checks" and `analysis_summary.json` keeps them; a study batch keeps them on its batch
  page, and a command-line import names them in its message.
- **Rows of one specimen** that differ in any way, also only in the spelling of a label, are still refused, as
  before.

### Validation (in the review step, before anything runs)

Refused, with row numbers: missing required columns; a blank Specimen_ID; a value outside the allowed list; pass or
fail without Sequenced = yes; a date that is not YYYY-MM-DD; two sequence IDs in one cell; one sequence ID for two
specimens; a Genotype without a Typing_Scheme; the same Specimen_ID twice with different values (also when they
differ only in the spelling of a label). Since December 7, 2026 these messages also name the specimen and the
value, for example "Collection_Date must be YYYY-MM-DD (no date is guessed): row 3, SYN-SP002, '2026-13-09'. Write
dates as YYYY-MM-DD, for example 2026-03-09." (values and IDs cut to 40 characters, at most 6 rows listed, then
"and N more"; values shown as written; the page escapes them). Only the wording changed: the same registers are
refused or accepted, with the same rows and warnings, and each message keeps its earlier opening words. A missing
Sample_Kind or Specimen_ID column adds "If the file has no such column, add one …" to "Choose the column for X.".

Warned: an exact repeat of a row (counted once); a year-only or year-month date (kept, but left out of charts by
date); ignored extra columns; representative IDs in pooled rows (ignored); genotype labels in pooled rows (not
counted in the composition); several snapshot dates. In their own block ("Look-alike IDs"): Specimen_IDs that
differ only in letter case or spaces, representative IDs that differ only in letter case, and a representative ID
that matches an uploaded
sequence record only when letter case is ignored (not linked). Listed as information ("Label spellings"): the
label spellings that will be counted together and the look-alike genotype names that will be counted separately.

An invalid register disables Run and names only the register; the scientific files are not changed.

**Rule V-A1, a register alone in the one-off route (changed December 7, 2026).** Before, a register uploaded
alone was refused: with saved studies switched off the message read "The surveillance sample register is used
together with individual sequences or pooled variant files; add those files, or the register alone cannot be
analyzed." (with saved studies on, "A sample register cannot be analyzed on its own here. …"), and the
analysis-plan row read "Needs individual sequences or pooled variant files". A register with only a reference
FASTA was not refused: it ran and gave a page headed "Individual Pathogen Sequences" with "0 linked" and no detailed
section. Now:
- A valid register with nothing else, or with only a reference FASTA, is ready. The review note reads
  "<file> (surveillance sample register): This register alone gives the Surveillance overview only (specimen
  cards and charts). Add individual sequences with their metadata, or a pooled variant table, for the detailed
  analyses." and, with a reference, adds "The reference genome <file> is checked but not used by any analysis
  without individual sequences or a pooled variant table." With saved studies switched on, the ready text is
  followed by "To keep these specimen records between visits, use a saved study: Open saved studies."
- The run gives a page titled "Surveillance sample register" with the badge "Overview only": the overview (data
  line, cards, plain sentence, charts, notes, exports) and "Data and methods". It is built with
  `build_overview(linked=False)`, the path a saved study without a detailed analysis already uses, so the
  usable-genome card says "linkage to sequences appears after a detailed analysis" and the existing note "No
  detailed analysis has run for these data yet …" is shown. No run-count line, no findings column, no
  "Unavailable analyses" block. The numbers are those the same register gives beside a pooled variant table.
- Any other file in use that needs a partner file (sample metadata without sequences; a per-position table or
  pooled-sample metadata without a pooled variant table; an annotation, variant profiles or masked sites without
  either) keeps the review not ready, with a problem that names it, for example "<file> (Individual-sequence
  metadata) is not used without individual sequences (FASTA). Upload individual sequences (FASTA) with it, or
  choose 'Not used' for this file; the register alone gives the Surveillance overview only." A file set to "Not
  used" does not count; a file the app does not recognize or cannot read is listed in the files table with its
  reason and does not stop the run, as beside sequences.
- Only an upload with no detailed input at all (no sequences, no pooled variant table) reaches the overview-only
  page. A failed sequence comparison or pooled analysis with a register behaves as before (the review is returned
  with "Your files are still on the server", and the files are kept). A saved study's run is never shown as
  overview only.
Reason: the owner's request of December 6, 2026 for "a working example where people can upload and test things
and have a actual dashboard that works"; rule V-A1 is the coordinator's reading of it, which the owner
confirmed on December 7, 2026. Tested locally on one
computer with the Flask test client and simulated files; tests named `test_v_a1_…` in
`tests/test_register_mapping.py`, `tests/test_mode_upload.py` and `tests/test_study_integration.py`.

## How each number is calculated

The cohort is the individual specimens in the selected scope. Pooled specimens are always counted apart.

| Number | Rule | When it is not shown, or is qualified |
|---|---|---|
| Specimens received | Rows with a Received_Date | No receipt dates: the card reads "Specimens registered" (all rows). Some missing: the count with dates and how many lack one. With the study setting "received by source contract" the card reads "Specimens received (per source contract)". |
| Specimens sequenced | Sequenced = yes | Unknown status is listed apart, never as "no". Missing is not zero: when the Sequenced column is absent or blank for every specimen, this card, usable genomes, and genome recovery read "Not available" with the reason "the sequencing status was not provided (unknown for all N specimens)"; the Received card's note then reads only "N sequencing status unknown" (no "0 not yet sequenced"). The note under the card says "N failed QC", plus "M QC pass(es) name no representative sequence" when there are any; when the QC outcome was not provided it leaves out "0 failed QC" (for example "6 QC pending or unknown"). |
| Usable representative genomes | Sequenced = yes, QC = pass, and a Representative_Sequence_ID | A pass without a representative is listed and not counted. When specimens are sequenced but every QC outcome is blank, the card reads "Not available" with "the genome-QC outcome was not provided …". In both cases (sequencing status or QC outcome not provided) the genotype composition says "Genotype composition is not shown because <the same reason>." on the page, in the CSV, PDF, and figure, never "No individual specimen has an accepted representative genome"; the typing note says typed specimens are "not in a composition because <the same reason>"; and the CSV rows "Sequenced without a usable genome (QC fail)" and the exclusion row "QC pass without a representative sequence" (and, when the sequencing status was not provided, also "Not yet sequenced" and the status and exclusion rows "Sequenced with QC pending or unknown") read "Not available" with "Not shown because <reason>.". In both cases the "Sequencing outcomes by week received" panel shows only "Not shown because <reason>." (no chart, data table, figure page, or CSV rows of weekly or monthly outcomes); the received total stays on the card. An explicit "no" or "fail" keeps the ordinary wording. | A declared partial-region or segmented study relabels this card (a partial sequence or a segment is not a complete genome), and every overview output then says "representative sequence(s)" where a whole-genome study says "genome(s)" (summary, panels, card notes, CSV row labels, figure, chart captions and data tables, PDF). |
| Genome recovery | Usable ÷ sequenced, × 100 | Unavailable with the reason when nothing is sequenced (no 0%, infinity, or NaN), when any sequenced specimen has pending or unknown QC (a labeled "known outcomes only" figure is shown with its own numerator and denominator), or when a pass has no representative. Qualified when several QC rules occur in the scope. |
| Genotype share | Usable genomes of the typing context with that label ÷ all usable genomes of the context, unassigned included. A genome belongs to a context only when its row states that scheme, or when the saved study declares its typing scheme (see "Typing contexts" below). | Unavailable when there are no usable genomes or no labels, or when several typing contexts exist and none is selected. A chosen context that has no genome in the selection is never replaced by another: the page and exports say "No accepted genome in this scope declares the chosen typing context S (v)." and name the contexts that are in the selection. |
| Typing coverage | Assigned ÷ eligible, in the context | As for genotype share |
| Composition over time | The same genomes by Monday-starting collection week (by month over 26 weeks) | Undated genomes stay in the totals and are counted as left out |
| Outcomes by week | Specimens by received week (collection week when no receipt dates), with sequenced and usable counts | Labeled as a receipt- or collection-cohort view. The register has no sequencing-event date, so this is not the week sequencing happened. |

- **Laboratory-reported outcomes.** QC and genotype outcomes are imported as reported and labeled so, with their
  rule. A sequence identifier alone does not verify them. The app does not re-check genome quality or typing.
- **Not usable genomes:** reference mapping, callable coverage, "retained after QC", or a partial sequence.
- **Typing contexts.** A context is one (Typing_Scheme, Typing_Version) pair on usable genomes. Different schemes
  and versions are never merged; spellings of one scheme or version that differ only in letter case or spaces are
  one (since 2026-12-04, see "Label spellings"). The context's key shows the shown spelling; an address or a
  declared study setting written in another spelling of the same scheme and version names the same context. A
  genome enters a scheme's denominator only when its row states the scheme, or when
  the saved study declares its typing scheme (study settings). Otherwise it is outside every denominator, also when
  the register holds only one typing context; no genome is placed in a scheme without a declaration. The page then gives the
  denominator "among genomes declaring this scheme" (the composition panel's title then reads "Genotypes among N
  usable genome(s) declaring this scheme"), the line "Typed under any scheme: a of all N accepted genomes; k state
  no scheme." (also when a declared context conflicts with the rows and genomes are left outside), and says how many
  genomes are left out and how to include them ("state the typing scheme on those rows, or declare the study's
  typing scheme in a saved study"). That sentence names saved studies also on a server where they are switched
  off. The overview CSV labels the count "Accepted genomes that state no typing scheme". A scheme name may
  contain any character, including "|". The context's key (also the `typing=` value of an address) writes "%" as
  "%25" and "|" as "%7C" inside the scheme and the version and joins them with one "|", so scheme "A|B" with
  version "C" (`A%7CB|C`) and scheme "A" with version "B|C" (`A|B%7CC`) are two contexts, each with its own
  genomes; names without these characters keep their earlier keys. A declared scheme that matches no single scheme and version in the data
  places those genomes in no denominator, and the page says so. With several contexts the headline composition
  reads "not combined" until a context is selected (saved studies: the "Typing context" filter); each context
  shows its own denominator and coverage. Typing reported on specimens that are not usable
  genomes (for example partial-region typing) and genotype labels on pooled rows are kept, counted in one
  sentence ("typing outside the composition"), and exported; they never form a second composition.
- **Pooled specimens** are counted separately (registered and sequenced). When no pooled specimen in scope has a
  sequencing status, no "0 sequenced" is shown: the page says "N registered; sequencing status not provided", the
  summary sentence (also in the PDF) "Pooled specimens in the register: N (sequencing status not provided).", and
  the CSV row "Pooled specimens sequenced" has the Value "Not available" and the Detail "Not shown because the
  sequencing status was not provided (unknown for all N pooled specimens)."; when at least one pooled specimen has
  a status, the known count is shown beside the "unknown sequencing status" row. They link to the pooled analysis
  only through a `Specimen_ID` column in the pooled files. Library `Sample_ID`s are never used as specimen IDs, and
  pooled frequencies are never turned into genotype proportions. In a saved study, when a specimen ID named by a
  library of the newest detailed analysis was corrected after the analyzed revision, no linked count is given (not
  a zero) and the page, CSV, and PDF say once: "Pooled linkage is not shown: a specimen ID was corrected in
  revision R, after the analyzed revision K. A detailed analysis of revision N links pooled libraries again."
  (the overview figure leaves out the linked count without this sentence). A correction made by another source
  system does not hide the links of a library whose own source has its own pooled specimen with that ID (details
  in `docs/PERSISTENT_STUDIES.md`, "Explicit correction of a specimen ID").
- **Linkage** to the analysis uses exact IDs only: no row order, no similar IDs, no accession-version
  normalization. Two different rules apply, on purpose:
  - *FASTA to sequence metadata* (`validate_inputs.normalize_accession`): both sides are compared without one
    trailing `.digits` version, so metadata `MN908947` matches FASTA record `MN908947.3`. For the same reason two
    FASTA records whose IDs differ only in that version (`SEQ.1` and `SEQ.2`) are refused as duplicates, in a
    one-off upload and in a saved study's batch. The analyzed sequence keeps its FASTA record ID exactly as written.
  - *Register to analysis*: `Representative_Sequence_ID` (trimmed) is compared with the analyzed FASTA record IDs
    exactly: letter case and the version count. To link a specimen, copy the FASTA record ID (the header text up to
    the first space, for example `MN908947.3`) into `Representative_Sequence_ID`, not a metadata accession without
    its version. A representative ID that matches nothing is listed as not linked. One that matches a record only
    when letter case is ignored is not linked either; the review and the batch preview warn about it.
  In a saved study, a correction that brings a sequence under a new version (`SEQ.2` correcting `SEQ.1`) replaces
  the record; the preview names both IDs and says they differ only in the version suffix, and warns that
  specimens naming `SEQ.1` will be shown as not linked until the register is updated.
- Composition is among sampled genomes. It is not population prevalence, and the weekly patterns are descriptive
  (no trend test).

**Independent check values (input contract, synthetic):** Batch A gives 8 received, 6 sequenced, 4 usable,
recovery 4/6 = 66.7%, genotype A 2/4, B 1/4, unassigned 1/4, typing coverage 3/4. After Batch B: 10 / 8 / 6,
75%. A second, independent synthetic cohort gives 11 / 7 / 5, recovery 71.4%, composition 60 / 20 / 20%, coverage
80%. These numbers appear only in test assertions, never in the application code.

## Filters (saved studies) and what a filtered view leaves out

A one-off run always shows the whole uploaded register and says "Whole register (no filter)". A saved study's
overview has a filter form under its header: collection dates (from, to), and, when the revision has a choice, one
site, one source system, and one typing context. The address also accepts repeated `site` and `source`
parameters; the form offers one of each. A value that is not a real date or not present in the revision is ignored
and the page says so; a reversed date range drops both dates. A site or a typing context written in another letter
case or spacing is the revision's own and is shown in its shown spelling (`site=site+a` selects "Site A");
"Not stated" is matched only as written. The source system must be written exactly.

- The date filter is on Collection_Date. A partial date counts as inside when its whole month or year lies in the
  range; otherwise it is left out as "undecidable".
- Each left-out specimen is counted once, under the first filter that excludes it (source, then site, then date):
  other source, other site, outside the dates, no collection date, partial date undecidable. The page shows these
  counts and the whole-revision totals beside the filtered ones.
- Pooled rows follow the same filters. The typing context chooses a cohort; it is not a row filter. A chosen
  context is named in the scope line ("Reporting scope: whole revision N; typing context S (v)." or "Filtered view:
  <filters>; typing context S (v)."), in the export note, and in the "Selection" line of the CSV, PDF, and figure.
- The register snapshot stated in the summary sentence and the CSV `Snapshot_Date` column is that of the source
  systems that have specimens in the shown scope. With several sources whose snapshots differ, it reads
  "snapshot per source: SOURCE-A 2026-12-02, SOURCE-B 2027-03-01". A selection with no specimen in view states no
  snapshot (the CSV `Snapshot_Date` is blank).
- Chart colors, the chart's category ranking and the spelling shown for a label written in several spellings come
  from the whole revision, so they do not change under a filter.
- The study header's specimen count stays whole-study, and the detailed sections say they are not filtered.

## Exports

- **One-off run:** `surveillance_overview.csv` (one row per metric with value, numerator, denominator, percent,
  detail, source, period, data source and synthetic label, and the provenance rows), `surveillance_overview.png`
  (stakeholder figure), and "Overview (PDF)"
  (the compact stakeholder PDF, built on demand). The full technical outputs stay separate: the PDF report (with
  an overview section first), the workbook ("Surveillance overview" sheet), and `analysis_summary.json`.
- **Saved study:** every committed revision gets one **retained report** of the whole revision (CSV, PNG, PDF),
  linked as "Retained report of the whole revision N". With a filter, the buttons build a **filtered view** on
  demand (`surveillance_overview_revision<N>_filtered.csv|png|pdf`), labeled as such; it is never stored. When a
  setting the overview prints (context, Nextstrain, simulated label) changed after the retained report was made,
  the buttons build the current view on demand and the page says the retained report predates the change. Likewise
  when the page uses another detailed analysis than the retained report was made with (for example an earlier
  revision analyzed, or analyzed again, after the commit): the buttons then build the export from the same
  overview as the page, and the note beside them reads "The export buttons give the whole revision N, built now
  with the detailed analysis shown here; the retained report of this revision was made before that analysis and
  is under History and reports." Likewise when the retained report was made before label spellings were counted
  together (2026-12-04), whether or not anything is merged now: "… built now with the current counting rule; the
  retained report of this revision was made before label spellings that differ only in letter case or spaces were
  counted together and is under History and reports." The retained report itself stays as it was, with its own files under History.
  For a retained report that holds the overview only, the page decides this by time (an analysis finished after
  the report was made); an analysis report names its own analysis. A commit made while an analysis
  is still being saved can give a retained report without that analysis that the buttons still serve; check the
  exported file's "Analysis run" line against the page (known limit in `docs/SURVEILLANCE_CAPABILITIES.md`).
- **The overview CSV.** The Value of a count is a plain number without a thousands separator (`2000`; the page
  and PDF show `2,000`); a rate keeps its displayed text (for example `66.7%`); Numerator, Denominator, and Percent
  are numbers. A withheld rate (for example pending QC) has no Numerator, Denominator, or Percent; its Detail gives
  the reason ("Not shown because …") and any labeled known-outcomes figure the card shows. Every overview CSV has
  "linkage" rows: representative sequence IDs in the register, linked, not linked, and (unfiltered views only)
  analyzed sequences not in the register. When labels were counted together, it also has one "label_spelling" row
  per written spelling (the spelling as written, its rows, the rows of the label, and the shown spelling it is
  counted as). When look-alike genotype names exist, it has one "label_lookalike" row per name (Metric the name as
  written, Value its rows, no Numerator, Denominator or Percent, Detail "counted separately; differs only in
  letter case or spaces from “…”", Source "Register: Genotype, SCHEME (VERSION)"). A study CSV lists every representative sequence not linked, every
  ambiguous pooled library, and every specimen ID used by several sources; the page names the first 50 and adds
  "… and N more (all are in the overview CSV)". CSV files are UTF-8 without a byte-order mark, like every CSV of
  the application; some spreadsheet programs (for example Excel on Windows) then show non-ASCII text such as curly
  quotes or accented site names wrongly unless the file is opened with the UTF-8 import option.
- **Rate display rule.** Percentages show one decimal. A rate that is not exactly 0 or 100 never shows as "0.0%"
  or "100.0%": it shows as "<0.1%" or ">99.9%" on cards, composition rows, the summary, PDF, figure, and CSV text.
  Exact 0 and 100 show as "0.0%" and "100.0%". Numerators and denominators stay exact, and the CSV Percent column
  keeps its number.
- **Nothing to export.** An overview with no registered specimens in its scope and no run counts offers no
  Overview (CSV)/(PNG)/(PDF) buttons and no "Copy summary"; the retained reports of the whole revision stay linked.
  When an empty overview is exported (for example no specimens in the selection, or pooled specimens only), its
  CSV, PDF, and figure state the empty state once, as the page does; the CSV composition row carries the
  overview's note (for example "No specimens match this selection; widen or clear the filter to see the
  overview.").
  A saved study with scientific files but no register rows has run counts once a detailed analysis exists, so it
  still offers the exports.
- Every export prints one provenance block: study and revision (or uploaded snapshot), scope and selection, source
  snapshots, newest import, analysis time and the revision it covers, report time, freshness, synthetic status,
  declared context, the label spellings note (when labels were counted together or look-alike genotype names
  exist; "Label spellings"), and
  the column mapping. Times are UTC with a clock time. In a saved study the block has one
  line per source system whose newest register batch read columns under other headers ("Register columns: SOURCE:
  Field from 'header'; …"); sources read with the standard headers add nothing, and reports frozen earlier keep
  their text. A study flagged as simulated is labeled "Simulated study records (not real surveillance data)" (the
  summary sentence opens with it, and the figure title ends "SIMULATED STUDY RECORDS"). For the bundled synthetic
  example the provenance "Data source" line (page and exports) reads "Synthetic example (simulated records, not
  real surveillance data)", the summary sentence still begins "Synthetic example (simulated data).", and the figure
  title ends "SYNTHETIC EXAMPLE". The PDF's "Missing" lines read "Missing: <what> — adds <what it adds>." (no
  nested brackets).
- **Download names of simulated records.** Every result file of a bundled synthetic example run and of a saved
  study labeled as simulated is downloaded as `SIMULATED_<name>`, including the publication-review (enrichment)
  downloads of such a run and the PNG, SVG, and CSV saved from its interactive charts (when a study is labeled
  simulated while its page is open, the charts' saved files get the prefix only after the page is loaded again);
  among the legacy pages, only the organized CSV of the bundled example on `/environmental` and `/wastewater-data`
  is named so too. The
  content and the stored names do not change. Uploaded inputs of a study, uploaded files on the legacy pages, and
  the example files at `/examples/<name>` keep their names. Which files also state it inside:
  `docs/SURVEILLANCE_CAPABILITIES.md` ("Simulated records in downloads").
- A retained report that holds the overview only has no "detailed sections use the analysis of revision K"
  clause in its Scope line. When its linked and analyzed counts come from the detailed analysis of an earlier
  revision K, its page and its CSV (also the `Analysis_Time` column), PNG, and PDF say "Analysis run: none for
  revision N; linked and analyzed counts use the detailed analysis of revision K (TIME)" (in the stale-analysis
  guarded state: "none for revision N; analyzed counts use the detailed analysis of revision K (TIME); pooled
  linkage is not shown"), and its run-count rows say "in the detailed analysis of revision K" instead of "in this
  run". The study page's Overview (CSV)/(PNG)/(PDF) buttons serve these files while the page uses the analysis the
  report was made with (otherwise they build the export on demand, see "Saved study" above, including its timing
  exception). The study page
  itself and its on-demand CSV and PDF use the same words for a revision N shown with the analysis of an earlier
  revision K (for example "uploaded sequence records in the detailed analysis of revision K"); a one-off run and a
  study whose analysis covers the shown revision keep "in this run". Without any detailed analysis it says "No detailed analysis in this
  report" and has no run-derived rows. A retained analysis report shows "Analysis run: <time> (covers revision
  N)". The stored CSV and PDF files of overview-only reports made earlier are not rewritten (those made before the
  third fix round still carry the Scope clause and an analysis time); their report page is built from the stored
  overview with the current wording.
- Charts show the 8 most frequent genotypes of the whole scope, "Other (k categories)", and "Unassigned" (never
  inside Other). The disclosure under a grouped composition lists "All N categories and Unassigned". The CSV and
  the object always keep every category. A category is one genotype name exactly as written (see "Label
  spellings"); look-alike names are separate categories and are listed in the `label_lookalike` rows.

## Nextstrain

The dashboard is a complement to the collaborator's Nextstrain build, not a replacement: it holds the laboratory's
accounting (received, sequenced, usable, recovery) next to a link to the phylogenetic analysis. Nextstrain has its
own sharing and frequency views; a build may be a filtered subset and is not the laboratory denominator.

- **One-off runs:** the server-wide `NEXTSTRAIN_DATASET_URL` (an https address with a path). Without it the page
  and the exports say "not configured", without naming the setting. An address with a user name or password
  before the host (`https://user:password@host/…`) is not shown: the page says "the configured link contains a
  user name or password, so it is not shown". An address longer than 500 characters, with a space, a backslash, or
  a control character, or one that cannot be read is not shown either ("the configured link cannot be used as an
  address …, so it is not shown"); it is never shortened. A study's own link follows the same rules: its settings
  form refuses such an address, and one saved before these rules is not shown ("Study's Nextstrain dataset: the
  saved link …, so it is not shown. The study owner can replace it on the study's settings page.").
- **Saved studies:** a per-study connection on the study settings page (owners only): dataset address, build
  label, build date, source revision, and optionally a supplied list of genome IDs the build includes. With a
  list, the overview states how many usable genomes of the shown scope are in it, as supplied on that date. The
  build details are printed wherever the link is printed (page, CSV, PDF, figure). A study never uses the
  server-wide link.
- Without the owner's tick described next, it is a link only. Nothing is sent to or fetched from Nextstrain;
  nothing is synchronized, and no live feed exists.
- **Reading the build's public file (saved studies only, since 2026-12-18; account group D, commit `8e7173d`; in
  the deployed code but switched off on the hosted site, like saved studies).** When an owner ticks "Read the
  build's public file when this study's source is checked" in Study settings, that file is read when an uploader or
  owner presses "Check the source now" or the fetch command is run, for one closed box after the overview on the
  study page: the build's update date, how many of this study's usable genomes are in it, and at most 50 names and,
  when an owner names a field of the build, one label each as the build gives it. The box is beside the overview,
  never part of it: it is not printed and is in no export, report or calculation. Names are compared exactly with
  `Representative_Sequence_ID` of the usable genomes of the whole newest revision; filters do not change the box.
  The labels are not this study's typing and not a lineage assignment by this application, and are never counted.
  The build's sample dates are not read: builds store rounded decimal dates, which can be a day off. With the tick,
  the overview's link text, the overview CSV label and the Nextstrain entry of a detailed analysis's provenance say
  that the public file is read; they follow the recorded tick, also while the study is archived or the member who
  ticked is no longer an active owner (the box then says that the build is not read now). Nothing is sent to the
  build. Details: `docs/PERSISTENT_STUDIES.md`, "Updating a study from a file link".

## Limitations

- One representative genome per individual specimen; several accepted genomes per specimen are not modeled.
- QC and typing outcomes are imported as reported and not re-checked.
- No sequencing-event date, so the outcome chart is a cohort view.
- Validated only with synthetic registers (two independently calculated cohorts and the contract's batches); no
  real laboratory register was available.
- Not measured on the hosted service.
- CSV files carry no byte-order mark; some spreadsheet programs need their UTF-8 import option to show non-ASCII
  text correctly.
- Rates that are not exactly 0 or 100 show as "<0.1%" or ">99.9%" at the extremes (see "Rate display rule").
- On a 360 px wide phone screen (800 px tall) the data line of the synthetic example takes six lines, so only the
  labels of the first cards show at the bottom of the first screen, not their numbers (measured in headless Chrome
  after the change of December 6, 2026). The line's items were kept word for word.
- On one-off example runs the synthetic-example notice stands above the results title. This was left as it is:
  moving it below the title needs a nested section and a second copy for pages without a dashboard.
- The batch form's reference-change select still cuts its long option texts in the closed state at 320 and 360 px
  and at 200% text size, and the interactive-chart selects of the results pages at 200% and 400% zoom and at 200%
  text size on a narrow screen (the genome scope, QC outcomes, import mode, and scientific-files selects now have
  short options).
- An address saved before the typing context keys were made one-to-one, with the old form of a key for a scheme
  or version that contains "|" (for example `typing=S|X|v1` instead of `typing=S%7CX|v1`), no longer selects that
  context; the page ignores the value and says so (see "Typing contexts").
- Genomes that state no typing scheme are left out of every denominator until a row or the study declares the
  scheme (see "Typing contexts").
- Label spellings (since 2026-12-04, see "Label spellings"):
  - labels that differ in more than letter case and spaces (hyphens, punctuation, abbreviations) stay separate;
  - site, typing scheme, typing version and QC rule names whose letter case carries meaning are counted together;
    write them so that they differ in more than letter case. The one-off review lists such merges before the run;
    a saved study's batch preview does not. This does not apply to genotypes: they are counted exactly as written
    (AA, Aa and aa are three genotypes), which is why a genotype is never merged;
  - look-alike genotype names are named, not corrected: if they are one genotype, the register must be corrected.
    The one-off review names them before the run; a saved study's batch preview does not; the study's overview
    does once the batch is committed;
  - capital letters are made small with Python's `str.lower()`; no other Unicode normalization is done;
  - "Not stated" (site) is never merged with another spelling, and a written "unassigned" is not named as a
    look-alike of "Unassigned" (blank genotypes). A genotype written exactly "Unassigned" still gives two
    composition rows named "Unassigned" (one for that label, one for blank genotypes), and the weekly chart counts
    both under that one name. This is older behaviour, not changed here;
  - a study batch that only re-spells a label (for example "Site A" as "site a", or "Genotype A" as "genotype a")
    changes a stored value: the specimen is listed as changed and gets a new version, and an older snapshot cannot
    make that change. A re-spelled genotype is then counted under its new spelling, apart from rows
    still written the old way;
  - a version is merged only within its scheme; look-alike genotype names are looked for only within one scheme
    and version;
  - the shown spelling can change between revisions, so two retained reports may print one label differently;
  - the downloaded time-chart PNG draws no text, so it carries no note (its caption and the overview figure do);
  - pooled-site names of the detailed charts (pooled metadata) are not merged;
  - retained reports and saved analyses keep the counting of their time; the study page says so and builds its
    exports now;
  - after the review or the preview, a representative ID that matches an imported sequence only when letter case
    is ignored is listed on the study page as "no sequence with this ID has been imported into the study";
  - these ID comparisons stay exact and are not flagged: look-alike Specimen_IDs that are already in a study
    (for example committed before the change; the warning is given only when a batch adds one), Specimen_IDs of
    different source systems, pooled `Specimen_ID` links, and the Nextstrain genome list;
  - other comparison keys stay as they were: the source-system name has its own, stricter refusal (every space
    removed), and pooled metadata IDs use their own matching hint.
