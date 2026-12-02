# Integrated Genomic Surveillance

A web application for research genomic surveillance. It analyzes **individual pathogen sequences** and **pooled sequencing results** (for example wastewater variant tables) on their own or together, on one verified reference genome, and reports mutation frequencies with their uncertainty, protein consequences, changes over time, related-sample screening, and evidence observed in both sources.

Results are screening and monitoring signals. They do not confirm transmission, an outbreak, a lineage, or infection prevalence. The application is for public or appropriately de-identified research data; it has no user accounts or permanent storage and is not designed for confidential clinical information.

Development history (class sprints, audits, reports) is in `docs/` and `docs/history/README_DEVELOPMENT_HISTORY.md`; it is not needed to use the application.

## What you can upload

| Data | Files | Needed for |
|---|---|---|
| Individual sequences | FASTA plus a metadata table (CSV, TSV, or XLSX) with an identifier matching each FASTA record | Genetic distances and related-sample screening |
| Pooled sequencing | A processed variant table (CSV, TSV, XLSX, iVar output, or SNV VCF): sample, position, reference and alternative base, frequency; read depth and counts when available | Frequencies, uncertainty, trends, population structure |
| Optional for pooled data | Per-position depth or A/C/G/T counts; pooled-sample metadata | Coverage-aware non-detection, measured counts, coverage QC |
| Reference | One-sequence reference FASTA, and a GenBank or GFF3 annotation | Reference-coordinate comparison and protein consequences |

Raw FASTQ reads are not accepted; reads are processed offline into variant tables first (`offline_workflow/`).

**How files are read.** Columns are recognized by their headers; when two columns could be the same field (including two columns with the same header), you choose one on the review page. A spreadsheet's sheet and header row can be chosen there too. Frequencies are read as fractions (0–1) unless the column header states percent (for example `Frequency (%)`) or you choose percentages; the two never disagree silently. Dates should be YYYY-MM-DD: a month/year stays a partial date, and an ambiguous date such as 03/04/2021 is kept as text and left out of date-based analyses unless you choose the day/month order (Advanced settings, applies to every table).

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

On the homepage: the integrated example (individual and pooled, recommended first), the individual-sequence example, the longitudinal example (known increasing, decreasing, stable, and site-dependent trends), and the offline publication-review example. All are invented data. A traced synthetic dataset with independently calculated answers: `python validation\final_audit_data.py demo_files`. The demonstration script is `docs/FINAL_DEMONSTRATION_CHECKLIST.md`.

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
- **Surveillance overview:** the top of the results page. With the optional surveillance sample register (one row per specimen; template and synthetic example under `examples/surveillance/`) it shows specimens received and sequenced, usable representative genomes, genome recovery, and genotype composition, with numerators, denominators, and reasons when a number is not available. Without a register it shows the run's own counts. Details: `docs/SURVEILLANCE_OVERVIEW.md`.
- **Saved studies (ongoing surveillance):** sign in, create a study, and add batches over time; each commit becomes a data revision, repeated imports never double-count, missing rows never delete, corrections keep their history, and every report keeps the numbers of its revision. Local data live in `instance/` (git-ignored); a deployment needs PostgreSQL and a persistent volume. Commands: `python manage_studies.py --help`. Details: `docs/PERSISTENT_STUDIES.md`.
- **Interactive charts:** hover a point for its stored values; filter, zoom, sort, and select in each chart's toolbar. These view controls never change a result (a partial view says so). Model statistics (trend p-value, BH-adjusted p-value, slope, confidence interval) appear only in the model summary and on fitted lines. Changing which sites, dates, or read depths the change-over-time models use needs **Re-run analysis**, which labels the new results with their settings; the report and workbook keep describing the original analysis. Printing and the PDF use the static charts. Details: `docs/INTERACTIVE_CHARTS_REPORT.md`.

## Known limitations

- Experimental mutation grouping is off by default and not validated on real data.
- Detection-only tables (no depth, no counts) support descriptive summaries only.
- The common-slope model summarizes average within-site change; with different site trajectories its interval is too narrow, so no direction is reported then; a non-significant site test does not prove identical slopes.
- Without per-position coverage, unreported variants stay unknown.
- Cross-source validation used synthetic data only; no real paired dataset was available.
- No accounts or permanent storage: results are held in memory for about 10 minutes and anyone with the result link can download them until then.
- Not suitable for confidential clinical data; no HIPAA compliance is claimed.
- No validated early-warning performance, and no established relationship between VAF and infection prevalence.
- Real Claude inference has not been verified in the release candidate.

## Main files

`app.py` (website), `run_integrated_analysis.py` (command line), `genomics/` (analyses; `chart_data.py` feeds the interactive charts), `static/charts/` (interactive charts), `studies/` + `study_views.py` + `manage_studies.py` + `migrations/` (saved studies) and `static/vendor/` (Plotly.js 2.35.2, MIT), `literature/` (publication review), `wastewater/` (variant-table loader), `templates/`, `examples/`, `tests/`, `validation/` (audit runner and simulations), `docs/` (methods, audit, and release reports), `Dockerfile`.
