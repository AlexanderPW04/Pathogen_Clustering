# Wording cleanup (2026-11-29)

Branch `feat/wording-cleanup` (from `fix/final-release-remediation` at d9d48c6). Presentation only: no
calculation, threshold, model, eligibility rule, validation rule, table column, or download changed.

## What changed

**Kept and shortened (visible by default)**

- Section descriptions are one sentence each (for example "Tracks mutation frequencies across collection
  dates." for Changes Over Time).
- Overview "Important limitations" are one short line each, and only the ones that apply to the run:
  coverage unknown / unreported mutations unknown (not 0%), read-sampling-only intervals, exploratory
  population patterns and unvalidated grouping, limited distance screening, and the standing
  "Results do not confirm transmission, outbreaks, or lineages."
- "Main findings" is one list. The connected findings (trend models, shared mutations, unknown values) come
  first, written result-first, for example: "28 of 1,057 pooled mutations with repeated observations were
  modeled. None showed a statistically supported increase or decrease after multiple-testing correction."
- Figure text leads with the result ("5,669 distinct variants. C>T at position 241 was the most widely
  reported, appearing in 51 pooled samples.") followed by a short caption ("Region bands are approximate;
  gene boundaries were not verified.").
- Each mutation's trend chart caption starts with its category, then slope, interval, fitted change, and
  BH-adjusted p. Omitted optional bands still say why (time limit or invalid setting).
- The annotation panel is titled "Genes and predicted protein changes". Without an annotation it shows only:
  "Protein effects unavailable. Upload a GenBank or GFF3 annotation matching your reference genome."
- Upload settings, review-page help, downloads, retention notes, example banners, and the "How this works"
  notes are shorter.

**Moved into details**

- A "Details" toggle under each connected finding holds the method and file (for example "Slope in log-odds per
  30 days; Benjamini-Hochberg correction at a 5% false discovery rate across 28 tests. File:
  longitudinal_model_results.csv").
- "Methods and limitations" under the overview holds the longer explanations: unchecked coverage filter,
  per-position depth, missing technical replicates, reconstructed read counts, Jaccard PCoA versus the paper's
  Yue–Clayton method, grouping validation, and distance screening detail.
- Chart method text (known-value definitions, marker legend for trend charts, band method, PCoA method
  message, location classes, time-series selection rule) moved from the caption into a new "Method details"
  entry under "About this chart". The PDF report appends it to the caption, so the report keeps the full text.
- The grouping validation summary and the uncertainty model explanation moved into their panels' details.
- The pipeline-stage table moved from the overview to Downloads › Provenance.

**Deleted (repeated or not relevant to the run)**

- "In these results:" labels, "This panel shows…" openings, and the "Analogue of the paper's Fig N" caption
  prefixes (the origin badge already says it).
- The results-page header note (the limitations list states it).
- Overview findings already shown elsewhere: sample counts, date range, population method, the cross-source
  category breakdown, and a complete set of uncertainty intervals. The PDF still lists them.
- "The results in words" list in the overview details (it repeated the headline cards).
- "Not part of this analysis" rows for evidence that was not uploaded, and switched-off analyses, from
  "Unavailable analyses". Each remaining row says how to enable it where an upload can ("To enable: …").
- Duplicate limitation lines in Sequencing Evidence (already listed under the read-count details), the
  annotation figure's sentence (the consequence bar shows the same counts), the PCoA sentence (the
  statistics above it show the same axes), the variation "Distinct mutations after QC" statistic (overview
  card), and the "Overdispersion estimated" statistic when the uncertainty panel says the same.

Headings renamed: "What each count means" → "Count definitions"; "Files, connection details, and analyses that
ran" → "Analysis details"; "Analyses not available for this dataset" → "Unavailable analyses";
"Uncertainty and limitations" / "How the models work" / "Limitations of …" → "Methods and limitations";
"Sequencing Uncertainty and Variant Frequency" → "Frequency uncertainty".

## Measured effect

Words of prose on the results page shown without opening anything (tables, figure images, and the footer
excluded), before (staging 421f392 pages) and after (local renders of the same inputs with this branch):

| Page | Before | After | Change | Densest sections |
|---|---|---|---|---|
| Fontenele mmc2 + NC_045512.2 annotation | 2,045 | 1,305 | −36% | overview −43%, variation −45% |
| Fontenele mmc2, no annotation | 1,839 | 1,131 | −38% | overview −46%, variation −61% |
| Integrated synthetic example | 2,664 | 1,822 | −32% | variation −59%, advanced −42% |
| Longitudinal synthetic example | 1,711 | 1,101 | −36% | variation −57%, quality −39% |
| Individual-sequence example | 734 | 565 | −23% | relationships −30% |

Collapsed text also shrank on every page except the overview, which now holds the moved "Methods and
limitations" and "To enable" lines. Checked in the browser pane at desktop width and at 375 px (no sideways
scroll; finding details and the missing-annotation notice fit).

## Verification

- `python -m unittest discover -s tests`: 878 tests, OK, 1 skipped (the optional real-NCBI test that needs files
  in the project root, as before). 40 page-text assertions were updated to the new wording with the same intent
  (for example "Not a validated early-warning system", "Genome coverage was not supplied; …"); assertions that a
  not-uploaded source is listed as "Not part of this analysis" now assert it is not listed.
- New `tests/test_wording_cleanup.py` (9 tests) pins the target sentences and qualifiers.
- Not verified: hosted staging (nothing was pushed or deployed) and a human usability review.

## Scientific meaning kept

- "No supported change" is never written as "no change"; trend findings keep their modeled-subset scope
  ("28 of 1,057 … were modeled").
- Unknown values stay "unknown, not 0%".
- Exploratory and unvalidated methods stay labeled (badges, limitations, panel status).
- Predicted protein effects stay labeled as predictions.
- "Most widely reported" counts samples; the code comment and wording keep it apart from highest frequency.
- The reference's verification status stays next to its identifier.

## Exports

CSV/XLSX columns and values are unchanged except for text: `integrated_surveillance_findings.csv` has the
shorter Statement wording (its Measurement and Limitation columns are unchanged), and the workbook/PDF
limitation and caption text follows the page. The estimand wording in `longitudinal_model_results.csv` is
unchanged; the page uses a shorter version.
