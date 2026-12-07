# Surveillance overview and saved studies: screenshots and sample exports

Evidence for the surveillance-continuity work on branch `feat/surveillance-continuity` (December 2026). What the
application can and cannot do is listed in [`../SURVEILLANCE_CAPABILITIES.md`](../SURVEILLANCE_CAPABILITIES.md).

Every record shown here is invented: the bundled synthetic example and the project's test fixtures. Nothing in this
folder is real surveillance data, and nothing here confirms an outbreak, transmission, strain identity or a lineage
assignment.

## Screenshots (`screenshots/`)

How they were taken: a headless Chrome on one Windows machine, against the application running locally.
"before" is commit `108a410` (the state before this work). "after" is the working tree after the fifth review fix
round (December 3, 2026), which was committed later that day as part of `6c5fdfa`. No real phone or tablet, no other browser and no screen reader was used.

The `after_*` screenshots show the surveillance overview block as it was up to commit `5bce444`, before its
simplification (export buttons beside the heading, five label lines above the cards, notes between the cards and
the charts). The `simplified_*` screenshots show the block after that simplification, a later change on this
branch made on December 6, 2026 after commit `5bce444` (taken December 7, 2026 with headless Chrome against the
application running locally from that tree). The layout around the block (page header, steps, banner, section
links, results heading, detailed sections) is unchanged, so the `after_*` captures still show it.

| File | What it shows |
| --- | --- |
| `before_one_off_results_1440_top.jpg`, `after_one_off_results_1440_top.jpg` | Top of the results page of a one-off run of the synthetic example, 1440 px wide. After: the page uses the full width, the section links are one row, the surveillance overview is the first section with its export buttons, and the input files moved under "Data and methods". |
| `before_one_off_results_1440_full.jpg`, `after_one_off_results_1440_full.jpg` | The same page from top to bottom: the overview first, the detailed analyses under it. |
| `before_one_off_results_360_top.jpg`, `after_one_off_results_360_top.jpg` | The same page at phone width (360 px). |
| `before_saved_study_1440_top.jpg`, `after_saved_study_1440_top.jpg` | A saved study's results page. After: one study header with its actions, the filters (collection dates, site, source system), the revision the numbers belong to and which detailed analysis is shown. The two captures use different invented studies. |
| `after_saved_study_older_analysis_1440_top.jpg` | A saved study whose specimen ID was corrected after the analyzed revision: the page says the detailed analysis is older than the overview and does not show a pooled link it cannot stand behind. |
| `after_zoom_400_percent_at_1280.jpg` | The one-off results page at 400% browser zoom in a 1280 px window (320 CSS px). |
| `after_open_chart_picker_360_text_200_percent.jpg` | An open chart picker at 360 px with the text size at 200%: the buttons stay whole and labels wrap between words. |
| `after_overview_20_weeks_1600.jpg` | The overview of a register that covers 20 weeks, at 1600 px: the "Sequencing outcomes" chart takes the full row. |
| `after_print_letter_contact_sheet.jpg` | The first printed pages of the one-off results page on Letter paper, as a contact sheet. |
| `simplified_one_off_results_1440_top.jpg` | The simplified overview block, synthetic example, 1440 x 900: the heading "Surveillance overview" with no buttons beside it, the data line on two lines (data source with the badge "Simulated records", scope, "Whole register (no filter)", register snapshot, "Temporary analysis"), the four cards, the plain sentence under them, and the top of the "Sequencing outcomes" chart and the genotype composition bars. |
| `simplified_one_off_results_1440_full.jpg` | The same page from top to bottom (shown at 0.45 scale): heading, data line, cards, sentence, panels, then the notes (QC source; the pooled line with the closed "How pooled rows are linked" disclosure), the share row ("Share this overview", CSV, PNG, PDF, Copy summary), the two closed disclosures, the footer line, and the detailed sections. |
| `simplified_one_off_results_360_top.jpg` | The same page at 360 x 800: the data line takes six lines, and only the labels of the first two cards show at the bottom of the first screen, not their numbers. |

The width and zoom measurements behind these captures (six widths, 34 zoom and text-size conditions, Letter and A4
prints) are summarized in `../SURVEILLANCE_CAPABILITIES.md`.

## Sample exports (`sample_exports/`)

Made from the bundled synthetic surveillance example through the ordinary one-off route (upload page, example
"Surveillance overview", then run). The application names every download of a simulated run with the prefix
`SIMULATED_`, and each file also says inside that its records are simulated.

| File | What it is |
| --- | --- |
| `SIMULATED_surveillance_overview.pdf` | The compact overview for stakeholders (3 pages): counts with their denominators, sequencing outcomes, genotype composition among usable genomes, data source, snapshot date and limits. |
| `SIMULATED_surveillance_overview.png` | The overview figure. |
| `SIMULATED_surveillance_overview.csv` | The overview numbers as rows with `Numerator`, `Denominator`, `Percent`, `Detail` and provenance columns. A value that was not provided is written "Not available", never 0. |
| `SIMULATED_analysis_report.pdf` | The full analysis report of the same run (13 pages). |

To make them again (from the repository root, with MAFFT on `PATH`):

```
python validation/make_surveillance_sample_exports.py docs/surveillance_evidence/sample_exports
```

The run time printed inside the files is the time of that run, so new files differ from these in their time stamps.
