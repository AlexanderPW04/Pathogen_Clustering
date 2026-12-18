# Integrated Genomic Surveillance

A web application for research genomic surveillance. It analyzes **individual pathogen sequences** and **pooled sequencing results** (for example wastewater variant tables) on their own or together, on one verified reference genome, and reports mutation frequencies with their uncertainty, protein consequences, changes over time, related-sample screening, and evidence observed in both sources.

Results are screening and monitoring signals. They do not confirm transmission, an outbreak, a lineage, or infection prevalence. The application is for public or appropriately de-identified research data and is not designed for confidential clinical information.

There are two ways to use it. A **one-off analysis** (upload, review, results) needs no account; uploads are kept at most 30 minutes (and deleted when the analysis runs; while saved studies are on, a signed-in member's own uploads can stay after the analysis for the rest of the 30 minutes, so that the member can keep them in a saved study) and result files at most 10 minutes in server memory (less when the result cache is full). A **saved study** needs an account and keeps its records, files, and reports in a configured database and file folder, so new batches and corrections can be added over time (`docs/PERSISTENT_STUDIES.md`). Saved studies stay off on a hosted server until a database, a persistent file folder, and a fixed secret key are configured; none is configured by this repository, and the free hosted instance has no persistent disk (operator steps: `docs/PERSISTENT_STUDIES.md`, "Switching saved studies on for a hosted service").

Current branch of this work: `feat/surveillance-continuity`, built on commit `108a410`. Its changes of December 3, 2026 (register mapping, scientific-file corrections, explicit specimen ID corrections, study settings, overview filters, the new results-page order, account commands, the five review fix rounds of December 3, and a closing correction of two findings) are commit `6c5fdfa` on this branch, which is also on GitHub under the same name; nothing was merged into `main` by them, and the hosted staging site has had them since December 6, 2026. The work after `add09ce`, described in the list below, is the ten commits from `4f10b42` to `8e7173d` on this branch, committed and pushed to GitHub on December 18, 2026 and not merged into `main`; the hosted staging site runs `8e7173d` since December 18, 2026 (only the home page, the built files and the saved-studies notice were observed there; no analysis was run on it).

Development history (class sprints, audits, reports) is in `docs/` and `docs/history/README_DEVELOPMENT_HISTORY.md`; it is not needed to use the application.

## What you can upload

| Data | Files | Needed for |
|---|---|---|
| Individual sequences | FASTA plus a metadata table (CSV, TSV, or XLSX) with an identifier matching each FASTA record | Genetic distances and related-sample screening |
| Pooled sequencing | A processed variant table (CSV, TSV, XLSX, iVar output, or SNV VCF): sample, position, reference and alternative base, frequency; read depth and counts when available | Frequencies, uncertainty, trends, population structure |
| Optional for pooled data | Per-position depth or A/C/G/T counts; pooled-sample metadata | Coverage-aware non-detection, measured counts, coverage QC |
| Reference | One-sequence reference FASTA, and a GenBank or GFF3 annotation | Reference-coordinate comparison and protein consequences |
| Surveillance sample register (optional) | CSV, TSV, or XLSX, one row per specimen: `Specimen_ID`, `Sample_Kind`, and optional outcome, date, site, and genotype columns | The surveillance overview: received, sequenced, usable genomes, recovery, genotype composition. Uploaded alone (or with only a reference FASTA), it gives this overview and nothing else |

Raw FASTQ reads are not accepted; reads are processed offline into variant tables first (`offline_workflow/`).

**How files are read.** Columns are recognized by their headers; when two columns could be the same field (including two columns with the same header), you choose one on the review page. A spreadsheet's sheet and header row can be chosen there too. Frequencies are read as fractions (0–1) unless the column header states percent (for example `Frequency (%)`) or you choose percentages; the two never disagree silently. Dates should be YYYY-MM-DD: a month/year stays a partial date, and an ambiguous date such as 03/04/2021 is kept as text and left out of date-based analyses unless you choose the day/month order (Advanced settings, applies to every table). Gzip-compressed files (`.gz`) are accepted; the 60 MB decompression limit is one budget for the whole upload, not a limit per file (in a saved-study batch it is one budget for all gzip files of the batch, and a batch beyond it is to be split).

## Analyses

**Individual sequences.** MAFFT alignment per pathogen and genomic region; p-distances over positions callable in both sequences; days and kilometres apart; potential clusters of related samples by the chosen cutoffs (shown on the results page). State-, province-, or county-level places are never treated as precise points.

**Pooled sequencing.** Quality control (depth, genome coverage, caller p-values or flags, masked sites, reference-base agreement); VAF with Wilson intervals; beta-binomial intervals calibrated only from documented technical replicates; temporal trends; Yue–Clayton PCoA when A/C/G/T counts exist (otherwise an exploratory alternative, labelled as such). Read counts are reconstructed from frequency × depth only when the table's own rounding rule leaves exactly one possible count; otherwise the reported frequency is kept and no count is invented.

**Annotation.** SNV consequences from the uploaded GenBank or GFF3 annotation and its genetic code: synonymous, missense, stop gained/lost/retained, start lost, and start retained with an alternative initiation codon (initiation efficiency not predicted).

**Both sources together.** Mutations are compared only on the same verified reference: shared, individual only, pooled only, unresolved (coverage unknown), or incomparable. Individual carrier percentages and pooled VAF are shown side by side and never averaged. A reference that is verified as mismatched (for example 0-based positions) is excluded from annotation, comparison, trends, and models until it is corrected.

**Longitudinal monitoring.** For pooled samples, a binomial growth curve on read counts per sampling event (site and date): a baseline per site, one shared slope, Williams overdispersion, Benjamini–Hochberg correction across mutations. A mutation is modeled only with real repeated measurements: one site with 4+ collection dates, or two sites with 3+ each (two sampling rounds are not enough). When the site-slope test shows that sites change differently, no common direction is reported ("Site trajectories differ"). A Stegmann-type mixed-effects model is added with 5+ sites having 3+ dates each. This is change monitoring, not a validated early-warning system. Methods and simulations: `docs/LONGITUDINAL_METHODS_AND_VALIDATION.md`, `validation/longitudinal_safeguards.py`.

**Publication-based metadata review (optional).** Free NCBI/PubTator search for publications that may document collection dates or places; an optional Claude review of eligible passages (off by default, cost approved first); a person approves each change. See `docs/PUBLICATION_ENRICHMENT_CURRENT.md`.

## Install and run locally

Requirements: Python 3.11, and [MAFFT](https://mafft.cbrc.jp/alignment/software/) on `PATH` for individual sequences.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Windows Command Prompt (`cmd.exe`), one command per line:

```bat
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

In Command Prompt an optional setting is set on its own line before starting the app, for example `set AI_ENRICHMENT_ENABLED=false` (no spaces around `=`); in PowerShell it is `$env:AI_ENRICHMENT_ENABLED = "false"`.

macOS/Linux: `python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python app.py`.

Open http://127.0.0.1:5000. Optional settings are environment variables: `GEONAMES_USERNAME` (approximate coordinates for specific place names), `NCBI_API_KEY`, and, for the publication review only, `AI_ENRICHMENT_ENABLED=true`, `ANTHROPIC_API_KEY`, and `AI_ACCESS_CODE`. Never put keys in files tracked by Git; `ai_enrichment.example.env` lists the names.

Command line (writes CSV outputs to a folder):

```powershell
.\.venv\Scripts\python.exe run_integrated_analysis.py --example --output-folder out
```

## Examples

On the homepage, under "No data yet?": one button, "See an example dashboard (simulated data)", which runs the bundled synthetic surveillance example (a specimen register, individual sequences, and pooled variant files) and goes straight to the results page, labeled as simulated, without a review step. A closed "Other examples (4)" holds the integrated example (individual and pooled), the individual-sequence example, the longitudinal example (known increasing, decreasing, stable, and site-dependent trends), and the offline publication-review example. The form field `run_surveillance_example` still runs the same surveillance example through the review step for scripts (`validation/make_surveillance_sample_exports.py`); it has no button. All are invented data. A traced synthetic dataset with independently calculated answers: `python validation\final_audit_data.py demo_files`. The demonstration script is `docs/FINAL_DEMONSTRATION_CHECKLIST.md`.

## Docker

```powershell
docker build -t igs-final-candidate .
docker run --rm -p 10000:10000 igs-final-candidate
```

The image runs as a non-root user with one Gunicorn worker and four threads (sized for a 512 MB instance), MAFFT installed, AI enrichment off, and no request treated as coming from the server computer. It also gives the optional mixed-model bootstrap bands of the longitudinal charts one shared budget of 60 s per analysis (`LONGITUDINAL_BAND_SECONDS`; `0` skips them; a value that is not a number of 0 or more also skips them and says so). A band not finished in time is discarded and its chart says "not computed within this server's time limit; the fitted trend results are unchanged". No model result, category, or finding uses the bands. The budget covers only the bands, not the whole analysis, and is checked between refits (not a strict wall-clock limit). Local and command-line runs have no limit unless the variable is set.

## Verify the installation

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe validation\final_system_audit.py --full
```

The frontend source has its own checks, needed only after a change in `frontend/` (Node 22.12 or later): `cd frontend`, `npm ci`, `npx tsc --noEmit`, `npx vitest run`. The Python command above does not run them.

Command Prompt, with the published datasets and MAFFT (paths are examples; quotes keep spaces safe):

```bat
set "FONTENELE_MMC2=C:\path\to\mmc2.xlsx"
set "AUDIT_SARS2_REFERENCE=C:\path\to\NC_045512.2.fasta"
set "AUDIT_SARS2_GENBANK=C:\path\to\NC_045512.2.gb"
set "PATH=C:\Tools\mafft-win;%PATH%"
.venv\Scripts\python.exe validation\final_system_audit.py --full
```

The audit runner checks the scientific calculations against independent implementations, traces the synthetic dataset through every step, exercises the website, and checks security limits. Set `FONTENELE_MMC2`, `AUDIT_SARS2_REFERENCE`, and `AUDIT_SARS2_GENBANK` (and the other variables listed in `validation/final_system_audit.py`) to include the published datasets; checks that need them are reported as unavailable otherwise.

## Reading the results

- **Potential cluster / related pair:** genetically close, close in time, and close in place by the stated cutoffs. A screening signal only.
- **VAF:** the share of usable reads carrying the alternative base in a pooled sample. It is not infection prevalence, and frequencies of two mutations do not show they are on one genome.
- **Intervals:** Wilson intervals reflect read sampling only; beta-binomial intervals need documented technical replicates.
- **Missing is not zero:** an unreported pooled variant is "coverage unknown" unless a per-position table shows the site was covered.
- **Evidence-support score (publications):** a checklist score from 0 to 100, not a probability.
- **Results page order:** a compact header; the surveillance overview with its heading, one line saying which data these are (data source, scope, register snapshot, and "temporary" on a one-off page), the primary numbers and one plain sentence saying them in words, two overview panels (sequencing outcomes, genotype composition), one time panel (full width below 1500 px; beside the other two from 1500 px when the series has at most twelve weeks or months), the notes that qualify the numbers, and a share row with the overview exports and "Copy summary" (this simpler order of the overview is a later change on this branch, made on December 6, 2026 after commit `5bce444`; numbers and export files did not change); then three main findings, the detailed analyses, and "Data and methods" last (input files, provenance, column mapping, definitions, methods, run details). Printing opens every disclosure, leaves out the summary sentence (the printed cards say the same), and caps chart images at about 3 in; in the checked pages no page except the last was more than about one third blank.
- **Surveillance overview:** the top of the results page. With the optional surveillance sample register (one row per specimen; required columns `Specimen_ID` and `Sample_Kind`; blank template and synthetic example under `examples/surveillance/`) it shows specimens received (or registered) and sequenced, usable representative genomes, genome recovery, and genotype composition per typing scheme and version, with numerators, denominators, and reasons when a number is not available (a status column that is absent or blank is "not provided", never 0). A genome counts in a typing scheme's denominator only when its row states the scheme or the saved study declares it; otherwise the page says how many are left out and how to include them. A rate that is not exactly 0 or 100 shows as "<0.1%" or ">99.9%". A register links to the analysis by the exact FASTA record ID, version included. Site, typing-scheme, typing-version and QC-rule labels that differ only in letter case or spaces are counted together (since 2026-12-04, a change of counting rules decided by the user), with a note naming the spellings. A genotype is a typing result and is counted exactly as written (AA, Aa and aa are three genotypes); genotype names that differ only in letter case or spaces are named in the same note and in the overview CSV (rows `label_lookalike`) so that the register can be corrected. Stored values stay as written, and IDs are never merged (look-alikes are flagged in the review and the batch preview). Other header names are read through a short alias list or mapped by you on the review page. Without a register it shows the run's own counts. Details: `docs/SURVEILLANCE_OVERVIEW.md`.
- **What a visitor can upload without an account (one-off upload):** a later change on this branch, made on December 7, 2026 after commit `add09ce` (commit `4f10b42`; the hosted staging site has it since December 18, 2026). The register field is shown in Auto-detect (badge "Optional"; the file box's badge reads "Required without a register"). Validation rule V-A1: a valid register alone is now ready to analyze and gives an "Overview only" page titled "Surveillance sample register" (the specimen cards and charts; no run-count line, no findings, no detailed sections); before, it was refused. A register with only a reference FASTA gives the same page, and the review names the reference as checked but not used without individual sequences or a pooled variant table (before, it ran and gave an almost empty "Individual Pathogen Sequences" page). A register with a file that needs a partner (sample metadata without sequences; a per-position table or pooled-sample metadata without a pooled variant table; an annotation, variant profiles, or masked sites without either) is not ready, and the review names that file and what it needs; a file set to "Not used" does not count. Validation rule V-A2: a table that looks like a register but lacks a key column (at least three register fields, one of them register-specific) is named in the review with its missing column, and Run waits until its role is chosen; before, it was suggested as "Not used" with Run enabled. Register messages name the row, the specimen ID, and the value (cut to 40 characters, at most 6 rows listed). Above "Review files" one line states the limits: "Up to 20 files, 10 MB in total. One analysis at a time; uploads kept up to 30 minutes, results up to 10 minutes, sometimes less."; only where the app knows it runs on Render (the `RENDER` variable) it adds "This free server sleeps when idle, so the first page can take about a minute." (this repeats Render's documentation; the wake-up time was not measured). No number, threshold, file recognition, saved-study behaviour, or export of a run with sequences or a pooled table changed. Tested locally on one computer with the Flask test client and simulated files; not checked on the hosted site. Details: `docs/SURVEILLANCE_CAPABILITIES.md` and `INTEGRATION_IMPLEMENTATION_LOG.md`.
- **Saved studies (ongoing surveillance):** sign in, create a study, and add batches over time through the batch form or `manage_studies.py import-batch`. Each commit becomes a data revision; repeated imports never double-count; missing rows never delete; a new specimen ID is a new specimen unless the batch states an explicit correction (`OLD_ID -> NEW_ID` on the batch form, or `--relabel OLD_ID NEW_ID`), which keeps the specimen and its history (earlier revisions keep the IDs they had; a pooled specimen's ID is corrected only together with its pooled files, because pooled data link by the ID text); scientific files can be corrected or replaced record by record, with the inputs of every analysis recorded; every report keeps the numbers of its revision. The overview of a study can be filtered by collection date, site, source system, and typing context, with filtered exports built on demand. Owners set the declared context, a Nextstrain link (with an optional list of included genome IDs; nothing is synchronized; its public file is read only if an owner ticks that, see "Updating a saved study from a file link" below), the simulated-records label, and a retention period (nothing is deleted automatically). Local data live in `instance/` (git-ignored). Result and report files of a study labeled as simulated, and of a bundled synthetic example run, are downloaded as `SIMULATED_<name>` (including the publication-review downloads, the interactive charts' saved PNG, SVG, and CSV — for a study labeled simulated while its page is open, only after the page is loaded again — and, among the legacy pages, only the bundled example's CSV on `/environmental` and `/wastewater-data`); uploaded input files and the example files under `/examples/` keep their names, and the file contents do not change. Commands: `python manage_studies.py --help` (accounts, members, import, corrections, analysis, reading a saved source file, backup, restore, verify, retention report). Details: `docs/PERSISTENT_STUDIES.md`.
- **Sign-in to saved studies:** a password made by the administrator, or (since December 7, 2026, off by default) Google sign-in for e-mail addresses the administrator invited; failed password sign-ins make the next attempt wait, and signing out ends that account's sign-in in every browser. Google sign-in was tested on this computer with a simulated Google only and is not configured on the hosted site. Settings, commands, limits and the owner's Google registration steps: `docs/PERSISTENT_STUDIES.md`, "Sign-in".
- **Keeping a one-off analysis in a saved study (2026-12-17; commit `ad76a72`):** while saved studies are on, a member who was signed in when uploading reads under the overview of their one-off results "Keep this in my studies". The next page copies the uploaded files into a new study or one of their studies as one staged import batch; they press Commit on the usual batch preview. The results page itself is not copied: the study reads the files again with the default settings. Simulated example files stay marked as simulated. A visitor's uploads are still deleted when the analysis runs, and a timer now deletes every upload set at most about 30 minutes after the upload, also when nobody visits the site, while the server runs. Tested locally only; saved studies stay off on the hosted site. Details and limits: `docs/PERSISTENT_STUDIES.md`, "Keeping a one-off analysis in a saved study".
- **Updating a saved study from a file link (2026-12-18; commit `8e7173d`):** an owner saves in Study settings the https address of the register that the laboratory keeps up to date, and optionally addresses of files for the detailed analysis. They are read only when an uploader or owner presses "Check the source now" on the study page, or when `python manage_studies.py fetch-source` is run on the server. A changed file is imported like a batch made by hand, with the same checks but without a preview, and is listed under History; the same file imports nothing; a refused file leaves the study unchanged and the page says why. Other members see the host only. If an owner ticks it, the same check reads the collaborator's public Nextstrain build into one closed box on the study page (update date, how many of the study's usable genomes are in it and, when an owner names a field of the build, one label each as the build gives it); the box is not printed and is in no export or calculation. No schedule is configured. Nothing was tried with a real laboratory file. Tested locally only; saved studies stay off on the hosted site. Details and limits: `docs/PERSISTENT_STUDIES.md`, "Updating a study from a file link".
- **What works with which inputs:** `docs/SURVEILLANCE_CAPABILITIES.md` lists each supported situation, its outputs, the message shown when an input is missing, and what is not supported.
- **Interactive charts:** hover a point for its stored values; filter, zoom, sort, and select in each chart's toolbar; each chart's "Chart menu" also zooms from the keyboard ("Zoom in", "Zoom out", "Reset zoom"). These view controls never change a result (a partial view says so). Model statistics (trend p-value, BH-adjusted p-value, slope, confidence interval) appear only in the model summary and on fitted lines. Changing which sites, dates, or read depths the change-over-time models use needs **Re-run analysis**, which labels the new results with their settings; the report and workbook keep describing the original analysis. Printing and the PDF use the static charts. Details: `docs/INTERACTIVE_CHARTS_REPORT.md`.

## Known limitations

- Experimental mutation grouping is off by default and not validated on real data.
- Detection-only tables (no depth, no counts) support descriptive summaries only.
- The common-slope model summarizes average within-site change; with different site trajectories its interval is too narrow, so no direction is reported then; a non-significant site test does not prove identical slopes.
- Without per-position coverage, unreported variants stay unknown.
- Cross-source validation used synthetic data only; no real paired dataset was available.
- One-off analyses are not stored (a signed-in member can copy the uploaded files into a saved study, which analyzes them again; the results page itself is not copied): result files are held in memory for at most 10 minutes (less when the cache is full, and none after a server restart) and anyone with the result link can download them until then. Saved studies keep their data, but only where a database and a persistent file folder are configured; they were verified on SQLite and a local folder only (PostgreSQL and object storage are untested), and no hosted storage is configured.
- Data enter saved studies only through manual batches, the command line and, since 2026-12-18 (commit `8e7173d`; off on the hosted site, where saved studies are not set up), a saved file link that is read only when an uploader or owner presses "Check the source now" or someone runs `fetch-source`; there is no automatic or live feed, and no schedule is configured. Two sessions importing into one study at the same time were not tested.
- CSV files have no byte-order mark; some spreadsheet programs need their UTF-8 import option to show accented or other non-ASCII text.
- Not suitable for confidential clinical data; no HIPAA compliance is claimed.
- No validated early-warning performance, and no established relationship between VAF and infection prevalence.
- Real Claude inference has not been verified in the release candidate.

## Main files

`app.py` (website), `run_integrated_analysis.py` (command line), `genomics/` (analyses; `chart_data.py` feeds the interactive charts), `frontend/src/charts/` (interactive charts, built into `static/app/`), `frontend/` (source of the site's stylesheet and scripts: the colors as named variables with a light and a dark set, the Light, Dark and System control in the header, whose choice is kept in the browser only, the one shared header `templates/_header.html` with a Settings dialog whose other rows are marked Planned and do nothing, the IBM Plex typeface served from the site's own files in `static/app/assets/`, the shared buttons, fields, notices, badges and tables of every page, the legacy pages included, an "Expand" dialog for the image-only figures of the results page, and the seven interactive charts of the results page on one shared chart component with a light and a dark chart theme, a "Chart menu" (with "Expand", "Zoom in", "Zoom out" and "Reset zoom"), an expanded view and sortable data tables, and print rules under which the file review and the publication review print their content without their buttons; `cd frontend && npm ci && npm run build` writes `static/app/`, which is committed together with the source (the overhaul is the six commits from `bb3f371` to `778b5a8`); Node is needed only to change the look, never to run the site; see `frontend/README.md`; the whole overhaul: `docs/FRONTEND_OVERHAUL_REPORT.md`), `studies/` (ingest, inputs, assembly, state, reports, study_settings, storage, backup, sso) + `study_views.py` + `manage_studies.py` + `migrations/` (saved studies), `results_layout.py` (results-page sections) and `static/vendor/` (Plotly.js 2.35.2, MIT), `literature/` (publication review), `wastewater/` (variant-table loader), `templates/`, `examples/`, `tests/`, `validation/` (audit runner and simulations), `docs/` (methods, audit, and release reports), `Dockerfile`.
