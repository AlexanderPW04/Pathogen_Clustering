# Interactive results charts (2026-11-30)

> Note added December 10, 2026: since the frontend overhaul's fourth build step of December 10, 2026, the chart
> code that this report places in `static/charts/` (the paragraph "New dependency" and the row "Browser"
> below) is TypeScript in `frontend/src/charts/`, built into `static/app/`; `static/charts/` no longer exists.

Branch `feat/interactive-charts` (from `feat/usability-performance` at a273c8a). The results page now has
interactive versions of eight charts. Python still does every scientific calculation; the browser only draws,
filters, sorts, and bins values the analysis already produced. No calculation, threshold, model, quality filter,
uncertainty method, multiple-testing correction, or eligibility rule changed.

## New dependency

**Plotly.js 2.35.2, "basic" bundle** (scatter, bar, and pie charts; MIT license), saved as
`static/vendor/plotly-basic-2.35.2.min.js` (1.0 MB, license in `static/vendor/PLOTLY_LICENSE.txt`). It was taken
from the npm registry package `plotly.js-basic-dist-min@2.35.2`, and its sha512 matched the registry. It is served
by this app because the page's security policy allows only same-server scripts. The versioned file may be cached by
browsers; nothing else on the page is cached. The repository had no other chart library and no TypeScript build,
so the chart code is plain JavaScript modules (`static/charts/`), with no build step and no new Python package.
The Dockerfile now copies `static/`.

## How it fits together

| Part | File | Role |
|---|---|---|
| Chart data | `genomics/chart_data.py` | Copies table rows and model outputs into compact JSON when the static chart exists; no calculation. Per-mutation series are split into chunks of 20 mutations. |
| Storage | `app.py` (`interactive_chart_files`) | Stored with the result's other files, compressed, in memory, for the same 10 minutes; never listed as downloads. A failure here never affects the analysis. |
| Routes | `GET /results/<id>/chart-data/<name>.json` | Serves one chart file; an expired result returns `{"expired": true}` with the usual explanation. |
| | `POST /results/<id>/longitudinal/rerun` | The explicit re-run (below). |
| Browser | `static/charts/main.js` + one module per chart | Each chart loads its data only when it scrolls into view. The static PNG stays on the page and is shown again if the data or library cannot load. |
| Template | `templates/index.html`, `_styles.html` | One container per interactive chart next to its static chart; print shows the static charts. |

Small analysis-side additions (no value changes): the Sprint 6 chart's mixed-model band curve is now one helper,
`longitudinal_figures.mixed_mean_band`, used by both the static and the interactive chart. The band, the gene
bands, and the descriptive VAF points are kept in `result["chart_inputs"]` for the chart data. `unknown_dates`
also returns `Sample_ID` (for the hover). Selector entries carry their `Variant_Key`.

## Interactions added

| Chart | Interactions | Hover or selection shows |
|---|---|---|
| Changes over time (Sprint 6, linked pair) | Mutation search over **all** modeled mutations (fitted or not); source switch when both sources exist; sites; date range; show or hide observations, fitted lines, and uncertainty; reset view | Observation: sample, specimen, library, site, date, observed frequency, read depth and alternative reads, 95% read-sampling interval, observation state, count source. Fitted line: fitted value, 95% model confidence interval, slope with its CI, trend p-value, BH-adjusted p-value (with the number of tests), model status. Mixed-effects mean: value and site-bootstrap band. |
| Estimated change per mutation | Search; sort by amount of data, estimated change, or adjusted p-value; show 10/30/50/100/all; click a mutation to open its time course | Mutation, slope (log-odds per 30 days), 95% CI, trend p-value, BH-adjusted p-value with the number of tests, status, observations, sites, dates |
| Variants along the reference genome | Region (gene) menu, position range, box zoom, alternative-base filter, source filter, find a variant, select it, "Open its changes over time" (when modeled) and "Show its frequencies over time" | Position, reference and alternative base, pooled samples reporting, individual sequences carrying, gene, protein change, consequence, median reported frequency, multiple-allele flag, novelty flag |
| Descriptive mutation frequencies over time | Add up to four mutations, sites, date range, show or hide intervals | Sample, site, date, mutation, observed frequency, depth and alternative reads, 95% interval and whether it is approximate, calibrated beta-binomial interval where it exists, observation state. Unknowns: "Frequency unknown", sample, site, date, status |
| Sampling dates and sites | Sites, date range, find a sample, click to select | Sample, type, site, collection date, date as supplied, date precision, location precision, whether it was included |
| Read-depth distribution | Data set (records or all listed positions), log or linear scale, 10–80 bins, depth range | Depth range of the bin, count, percentage of the stated observation set |
| Sequencing depth and frequency uncertainty | View (interval width or frequency by depth), highlight a sample or mutation, depth range, box select, click | Sample, mutation, site, date, depth and alternative reads, frequency, interval limits and width, supplied or reconstructed counts, interval status |
| Population structure (PCoA) | X and Y axes among the stored axes (with their % of positive eigenvalues), color by site or date, find or click a sample | Sample, site, collection date, coordinates. The method label is kept, including "exploratory" when it applies, and the negative-eigenvalue note. |

**Linked selection.** A mutation chosen in the estimate chart opens its time course, stays highlighted (pinned
when outside the rows shown), and fills the model summary (estimated change, CI, trend and BH-adjusted p-values,
status, data counts, and which results they come from). A variant chosen in the genome chart can open the same
time course or the descriptive series. A sample chosen in the sampling timeline, PCoA, uncertainty chart, or time
course is highlighted in the others. Sites keep one color and marker in every chart: the sorted site list gives
the color, and the marker shape tells apart sites that share a color.

**Every chart** has one toolbar, a "Reset view", an empty state with "Clear filters", a data table of the
displayed rows (first 300 on the page, all in the CSV), "Download current chart (PNG)" and "(SVG)" (the saved image
lists the active filters and the model scope under the chart), and "Download displayed data (CSV)" (with the
same notes as `#` lines and the spreadsheet formula escaping used elsewhere). The static chart's link is relabeled
"Download report version of this chart (PNG, full analysis)".

## Statistics in the right place

- Model statistics appear only in the model summary, the fitted-line hover, and the estimate chart; an
  observation's hover never shows a p-value. Descriptive charts, the sampling timeline, and PCoA show data only.
  No cluster or significance test was added.
- Labels: "Trend p-value", "BH-adjusted p-value (N tests)", "Estimated slope … log-odds per 30 days", "95%
  confidence interval", "Model status". Values below 0.001 are shown in scientific notation (for example
  4.76e-21), never rounded to 0.
- Observed points with read-sampling bars are drawn differently from fitted lines with model confidence bands,
  and the notes say which is which. "No supported change" is followed by "(not proof that the frequency is
  stable)".
- Unknown observations are gray crosses below the axis. Their hover says "Frequency unknown"; the axis has no
  negative labels; the chart data stores their frequency as null, never 0.
- Mutations without a fitted model show "Not fitted: reason" and "Not available" for every statistic; they are
  searchable but not drawn on the estimate chart, and the chart says how many were left out.

## View controls versus analysis settings

**View controls update immediately and never change a result:** sites, mutations, dates, sorting, number of rows,
layers, uncertainty, color, axes, and bins. They only choose what is drawn. A partial view says so, for example
"Showing selected sites; the model uses the full analysis." or "Showing 10 of 28 fitted mutations; adjusted p-values
come from all 28 slope tests in the pooled samples family."

**Analysis settings need "Re-run analysis"** (Changes over time › Analysis settings): sites, date range, and a
minimum read depth per observation. The server applies them to the stored model inputs and calls the same
`model_pooled` / `model_individual` functions, so each source gets a new Benjamini-Hochberg family over the
re-run's own tests. Excluded sites and dates leave the fit. Shallower observations stay in the table, marked as not
modeled, and are never set to 0. Individual sequences use the date range only. While it runs, the current results
stay visible with a running timer; another analysis on the server gives a "busy" message. Afterwards a banner
names the settings and the number of tests. Every summary and export says "Results from: Re-run: …", points the
re-run did not use are gray, and "Show original analysis" switches back. If settings change without a re-run, the
page says the results shown still come from the earlier settings. The report, the workbook, and the other charts
always describe the original analysis. Bootstrap bands are not computed in re-runs, and the page says so.

Quality-control and import settings affect the whole pipeline. Uploads are deleted after each run, as before, so
these settings are changed by running a new analysis; the settings panel says this. Keeping uploads for a
full re-run would change the data-handling statement, so it was not done.

## Verification

- **Tests:** new `tests/test_interactive_charts.py` (17 tests). They check:
  - the chart data equals the downloaded CSVs exactly: model results (slope, CI, raw and adjusted p-values,
    tests in family, category, counts), observations, fitted curves, PCoA axes, genome positions, depth counts,
    and uncertainty intervals;
  - unknown values and NaN stay null, and an unknown observation has no frequency;
  - the band curve equals the static chart's formula;
  - chart files are never listed or downloadable and bad names are refused;
  - an expired result says so, and the cache and security headers are correct;
  - a re-run with no restriction reproduces the original results exactly;
  - a restricted re-run forms a new BH family (adjusted p-values equal BH of the re-run's p-values), uses only the
    chosen sites and dates, and leaves the stored report tables unchanged;
  - the minimum depth only removes observations, invalid settings are refused with a reason, and busy or expired
    re-runs are explained;
  - a chart-data failure never affects the analysis.
- **Browser, local** (synthetic changes-over-time example and the Fontenele et al. workbook):
  - all eight charts mount with no console errors;
  - hover values match the tables (for example LIB_1_1: 26.1%, depth 731, interval 23.1–29.4%);
  - clicking a mutation in the estimate chart switches the time course and the summary;
  - the expected categories appear (40:A>G increase, 90:C>T decrease, 150:G>A and 260:A>C no supported change,
    210:T>C sites differ);
  - a re-run on 5 of 6 sites from 2026-02-01 refits in 0.5 s and is labeled;
  - the empty state and "Clear filters" work;
  - PNG and SVG exports work under the security policy, with the notes under the chart;
  - at 375 px wide the page has no sideways scrolling, and legends move under the chart.
- **Static charts:** log axes now read 1, 10, 100, 1,000 instead of powers of ten written as math text (only
  the labels changed). Printing shows the static charts of the full analysis, and the PDF report is unchanged.

## Performance (local, Fontenele workbook with reference and GenBank; Windows laptop)

| Measure | Result |
|---|---|
| Chart data built during the run | 0.53 s (first version 8.7 s; tables are now converted once and sliced per mutation) |
| Chart data stored | 1.69 MB compressed (the other result files: 7.20 MB), in 346 entries |
| Results page HTML | 4.1 MB (unchanged; the static charts are still embedded) |
| Plotly.js | 1.0 MB, loaded once and cacheable |
| Chart load + draw when scrolled into view | data 4–27 ms; drawing 37–424 ms (largest: uncertainty chart with 7,973 points; genome with 5,669 positions) |
| Interactions | re-sort 9–49 ms; show or hide uncertainty 61 ms; zoom genome to a gene 74 ms; whole genome 168 ms; select a mutation, first time (fetches its data) 515 ms; switch the 7,973-point view 491 ms |

These were measured with the browser pane hidden, which can only slow them. No aggregation or downsampling
was needed: every observation is drawn.

## Limitations

- Not yet measured on the hosted (Render free) server.
- Charts use SVG (the basic bundle has no WebGL). Datasets much larger than the Fontenele workbook would draw
  more slowly; the data table and CSV still list every value.
- A re-run changes only the changes-over-time models. QC and import settings need a new analysis.
- Hover needs a mouse; on touch screens a tap shows the same information. The data tables are the accessible
  alternative to the charts.
- No human usability review.
