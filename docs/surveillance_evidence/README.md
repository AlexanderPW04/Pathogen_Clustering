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

The `visitor_*` screenshots show the visitor-upload change (rules V-A1 and V-A2, the example button, the limits
line), a later change on this branch made on December 7, 2026 after commit `add09ce`, committed as `4f10b42` on
December 18, 2026; the hosted staging site ran `add09ce` until December 18, 2026 and runs `8e7173d` since then, so
it has this change now (only the home page, the built files and the saved-studies notice were observed there; no
analysis was run on it). They were taken on December 7, 2026 with headless Chrome against the application running
locally from that tree, with saved studies switched on and a scratch database (so the header shows "Saved studies
(sign in)" and the review shows the saved-study pointer). The register is the synthetic register
`examples/surveillance/synthetic_surveillance_register.csv`. The two upload-page captures were taken again later
that day, the same way, after the help "Select all files at once." was put back under the file box. Details:
[`../SURVEILLANCE_CAPABILITIES.md`](../SURVEILLANCE_CAPABILITIES.md).

| File | What it shows |
| --- | --- |
| `visitor_upload_page_1440.jpg` | The upload page at 1440 px (full page, shown at 0.6 scale), Auto-detect selected: "Your files" with the badge "Required without a register" and the help "Select all files at once."; the "Surveillance sample register" field with the badge "Optional" and its "what is this?" disclosure; the limits line "Up to 20 files, 10 MB in total. One analysis at a time; uploads kept up to 30 minutes, results up to 10 minutes, sometimes less." (no sleep sentence: the app was not on Render); the publication checkbox, "Review files", and the data note with "Open saved studies"; the card "No data yet?" with one button "See an example dashboard (simulated data)" and the closed "Other examples (4)"; the closed disclosures below. |
| `visitor_upload_page_360.jpg` | The same page at 360 px in one column; no sideways scrolling. |
| `visitor_register_review_1440.jpg` | The review after the synthetic register was uploaded alone in the register field, 1440 px (full page, 0.6 scale): "Ready to analyze", "1 file recognized as surveillance sample register only.", the saved-study pointer, Run analysis enabled, one row in the files table (10 specimen rows), "Surveillance overview from the sample register" under the analyses that will run, and the note "This register alone gives the Surveillance overview only …". The sticky action bar appears mid-page because of the full-page capture. |
| `visitor_register_only_results_1440_top.jpg` | The results of that run, first screen at 1440 x 900: "On this page" lists only Overview and Data and methods; the heading "Surveillance sample register" with the badge "Overview only"; the data line; the cards 8 received, 6 sequenced, 4 usable ("linkage to sequences appears after a detailed analysis") and 66.7% recovery; the plain sentence; the top of the two charts. No run-count line and no findings column. |
| `visitor_register_only_results_360_top.jpg` | The same page, first screen at 360 x 780: the toolbar, "On this page", the heading with "Overview only", "Download results", the data line, and the first two cards; no sideways scrolling. |

The `signin_*`, `my_studies_*` and `after_fake_google_*` screenshots show the sign-in change (Google sign-in for
invited addresses, the wait after failed password sign-ins), a later change on this branch made on December 7, 2026
after commit `add09ce`, committed as `d35f841` on December 18, 2026; the hosted staging site ran `add09ce` until
December 18, 2026 and runs `8e7173d` since then, where sign-in stays switched off. They were taken on December 7,
2026 by the final checker with headless Chrome against the application running locally on this computer (servers on
127.0.0.1 only, each with its own scratch SQLite database made with `manage_studies.py`), JPEG quality 78. With
Google sign-in on, the settings were the plainly fake `test-client-id` and `test-client-secret`, and Google was
simulated: a fake provider object answered the server's calls and a small local page on `localhost` stood in for
Google's sign-in page. No real Google was contacted. Details: [`../PERSISTENT_STUDIES.md`](../PERSISTENT_STUDIES.md)
("Sign-in").

| File | What it shows |
| --- | --- |
| `signin_page_google_off_1440.jpg`, `signin_page_google_off_360.jpg` | The sign-in page with Google sign-in off (the default), at 1440 x 900 and 360 x 780: the help "… Accounts are created by the server administrator. One-off analyses and the synthetic examples need no account.", User name, Password and "Sign in". No Google link; no sideways scrolling. |
| `signin_page_google_on_1440.jpg`, `signin_page_google_on_360.jpg` | The same page with Google sign-in on: the help adds "or at the first Google sign-in of an invited address", then the outlined button "Sign in with Google (invited addresses only)", the line "Signing out here does not sign you out of Google." and the password form. At 360 px the button text wraps onto two lines inside the card. |
| `signin_wait_1440.jpg`, `signin_wait_360.jpg` | The page after the fifth wrong password in a row for one user name (HTTP 429): "Too many failed sign-ins with this user name. Wait 2 seconds, then try again." above the form, in the page's existing problem style. |
| `my_studies_1440.jpg`, `my_studies_360.jpg` | My studies after a password sign-in of the scratch account `tester` (header "Sign out tester", one study "Scratch study", owner, "No data yet"). At 360 px the table scrolls inside its own labelled container; the page itself does not scroll sideways. This page was not changed by the sign-in work. |
| `after_fake_google_1440.jpg` | My studies after a full sign-in through the simulated Google of the invited address `new.person@example.org`: the header shows "Sign out new.person@example.org" (the address is the new account's user name) and the page says "You are not a member of any study yet. Create one, or ask a study owner to add you." |

The width and zoom measurements behind the results-page captures above (six widths, 34 zoom and text-size
conditions, Letter and A4 prints) are summarized in `../SURVEILLANCE_CAPABILITIES.md`. The sign-in captures were
measured at 1440 and 360 px only: no page scrolls sideways, each fits in 900 px at 1440, and the tallest is 841 px
at 360 (My studies).

## Sample exports (`sample_exports/`)

Made from the bundled synthetic surveillance example through the ordinary one-off route (the form field
`run_surveillance_example`, which stages the example files for the review, then run; since December 7, 2026 this
two-step path has no button on the upload page, and the button "See an example dashboard (simulated data)" runs the
same files straight to the results). The application names every download of a simulated run with the prefix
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
