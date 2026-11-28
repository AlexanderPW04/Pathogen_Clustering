# Manual demonstration checklist (final release candidate)

Values below were measured on the release candidate (`fix/final-release-remediation`, November 27–28, 2026). No demonstration needs a paid Claude request.

**Hosted staging:** https://pathogen-clustering-2.onrender.com (Render service `Pathogen_Clustering-2`, branch `sprint5-finalization`; deployed commit `421f392`, November 28, 2026; `FINAL_RELEASE_REPORT.md` §26). The free instance sleeps when idle: the first page can take about a minute. One analysis runs at a time; a second visitor sees "Another analysis is running". AI enrichment is off on staging.

## Before you start

```powershell
.\.venv\Scripts\python.exe app.py
```

Command Prompt (`cmd.exe`), one command per line:

```bat
set AI_ENRICHMENT_ENABLED=false
.venv\Scripts\python.exe app.py
```

Open http://127.0.0.1:5000. Keep `AI_ENRICHMENT_ENABLED` unset or `false`; MAFFT must be on `PATH` for individual sequences.

Create the SYNTHETIC audit files (invented data with independently calculated answers):

```powershell
.\.venv\Scripts\python.exe validation\final_audit_data.py demo_files
```

(Command Prompt: `.venv\Scripts\python.exe validation\final_audit_data.py demo_files`.)

They are written to `demo_files\` (ignored by Git): `audit_reference.fasta`, `audit_reference.gb`, `audit_individual_sequences.fasta`, `audit_individual_metadata.csv`, `audit_pooled_snvs.csv`, `audit_pooled_base_counts.csv`.

To upload several files at once, choose **"Not sure? Detect my data automatically"** and select them all in the one file box. (In the "Individual and pooled data" mode each file has its own box.)

## Demonstration A — Individual sequences

**Run:** homepage, "Run Example Analysis (individual sequences only)"; or upload `audit_individual_sequences.fasta` and `audit_individual_metadata.csv`, then Review files and Run analysis.

**Expected with the audit files:** 6 sequences, 15 pairs compared, 1 potential cluster. IND_6 is partial (positions 230–270 are N) and those positions are never counted as reference bases.

**Show:** the "Criteria used" line under Potential clusters (p-distance 0.05, 14 days, 50 km by default); Sample relationships; the timeline.

**Explain:** distances use only positions callable in both sequences; a potential cluster is a screening signal, not confirmed transmission; state-, province-, and county-level places are never used as precise points.

## Demonstration B — Pooled sequencing (real Fontenele et al. 2021 data)

**Files (local, not in Git):** `mmc2.xlsx`, `NC_045512.2.fasta`, `NC_045512.2.gb`.

**Measured on the release candidate:**

| Item | Value |
|---|---|
| Pooled samples | 52 |
| SNV records / after QC | 7,973 / 7,961 |
| Read counts | Reconstructed for all 7,973: the table writes 6 significant digits (86% of values), so each frequency × depth has exactly one compatible whole count. Labelled "Frequency and depth (counts reconstructed, not measured)". |
| Observations with a Wilson interval | 7,970 (approximate, from reconstructed counts) |
| Distinct annotated mutations | 5,677: 4,109 missense, 1,243 synonymous, 243 stop gained, 64 noncoding, 11 start lost, 1 start retained (alternative initiation codon, E 26245 A>T, ATG>TTG), 3 stop lost, 2 stop retained, 1 differing between overlapping coding regions |
| Mutation-site series with 2+ dated values | 474 |
| Longitudinal models | 1,057 mutations with repeated observations; 28 eligible and fitted; 0 with a supported change at a 5% FDR (smallest adjusted p 0.34) |

**Explain:** the population-structure plot is exploratory (Jaccard), because the workbook has no A/C/G/T counts; the paper's Yue–Clayton PCoA needs them. Most mutations are not modeled because the samples rarely repeat a site on four dates (or two sites on three).

## Demonstration C — Complete cross-source integration (synthetic audit dataset)

**Files:** all six audit files.

**Expected (checked in the browser):** Cross-Source Evidence: 2 shared (128 C>A and 250 A>G), 1 individual only (330 T>A), 1 pooled only (480 A>C), 1 incomparable (the OTHERREF.1 record). 128 C>A: 3 of 6 callable sequences carry it; 250 A>G: 1 of 5 (IND_6 is not callable there). Library AUD_A_1 at 128 C>A: 40 of 400 reads, VAF 10.0%, Wilson 7.4–13.3%. Library AUD_C_3 has no coverage at 250: shown as unknown, never 0%. 128 C>A is increasing over time (about +0.60 log-odds per 30 days).

**Explain:** the data are synthetic; carrier percentage and pooled VAF are different measurements, shown side by side and never averaged; a shared mutation does not show that the same infections were sampled.

## Demonstration D — Longitudinal monitoring

**Run:** homepage, "Run Longitudinal Example (changes over time)", then Run analysis.

**Expected (measured):**

| Mutation | Category | Slope (log-odds per 30 days) |
|---|---|---|
| 40 A>G | Increasing | +0.312 |
| 90 C>T | Decreasing | −0.330 |
| 150 G>A | No supported change | −0.013 |
| 210 T>C | Site trajectories differ (no common direction reported) | +0.391 (common slope, descriptive) |
| 260 A>C | No supported change | +0.139 |

Page tiles: 5 modeled, 1 / 1 increasing / decreasing, 1 site trajectories differ. Choose a mutation in the selector to show its chart: observed values per site, the count model's fitted site trajectories with their 95% confidence bands, and (when computed) the dark mixed-model mean with its bootstrap band.

**Time:** about 30 s locally. On the free staging server about 3 minutes: the optional mixed-model bands share a 60 s budget there, so usually only the first one or two are drawn. The other charts say "The optional mixed-model confidence band (and its mean line) was not computed within this server's time limit … The fitted trend results are unchanged", and the longitudinal notes give the count. This is a computing-time limit, not weaker evidence: the categories and slopes above are identical locally and on staging (only the supplementary mixed-model slope of 260 A>C differs: 0.127 on Linux, 0.119 on Windows, finding F-43).

**Explain:** model = binomial growth curve on read counts per sampling event (site and date), site baselines, one shared slope, Williams overdispersion, Benjamini–Hochberg across mutations; a mixed-effects model is added with 5+ sites having 3+ dates; when sites change differently, no common direction is claimed. Change monitoring, not a validated early-warning system; VAF is not prevalence.

## Demonstration E — Publication enrichment

Three different things, never interchangeable: (1) **free publication discovery** (NCBI and PubTator, no AI, needs internet); (2) the **offline demonstration** (bundled example passages and a recorded example review; no network, no AI); (3) **real Claude inference** (a paid request, off on staging and locally by default; not verified in this release, see `FINAL_RELEASE_REPORT.md` §22).

**Offline (no network, no AI):** homepage, "Run Literature Enrichment Example", then "Find and Check Publications", "Analyze Literature…" and "Run offline demonstration". Each proposal shows its quotation, the evidence-support score (for example "High — 98/100", not a probability), "Can be approved", and your decision. "Approve all verified proposals" selects the 7 approvable ones; "Save decisions and apply approved changes" applies them ("Seven changes applied"). The page says "Offline demonstration (no AI call)".

**Live free discovery (needs internet, no AI):** upload one individual sequence whose metadata accession is `MN908947.3` (any FASTA record named MN908947.3 and a one-row metadata table with that Accession, a pathogen, and a date in January 2020), turn on "Search publications…", and run "Find Relevant Literature". The audit established MN908947.3 → PMID 32015508 → PubTator full text; the publication must also pass the eligibility rules (not published before collection), and success is not guaranteed because it depends on NCBI and PubTator.

## Demonstration F — Downloads

From Demonstration C: "Download results" gives `analysis_results.xlsx`; `analysis_report.pdf` has 12 pages (Connected findings, Longitudinal findings, Analysis plan). The CSV categories equal the page (checked in the browser). File names keep stable internal names (some start with `sprint5_`); the page shows plain labels.

## Your manual review (not yet done by a person)

Please do these yourself, on staging or locally; no human usability test has been performed (the browser checks in the reports were automated).

1. **Choose files.** In a fresh browser window, open the homepage and, without reading this file, decide which files you would upload for each data type. Note anything unclear.
2. **Select them.** Choose "Not sure? Detect my data automatically" and add the six audit files by **dragging them onto the file box** (drag-and-drop could not be automated); confirm the review page lists all six with sensible roles.
3. **Review.** Change one file's role to "Do not use this file", press "Update review", then restore it.
4. **Run.** Press Run analysis and note how long it takes.
5. **Interpret.** Read only "Main findings". Can you say in one sentence what was found (2 shared mutations, 1 potential cluster, 128 C>A increasing)? Open one chart's "About this chart"; note any jargon you did not understand.
6. **Download.** Download the CSV for one table, `analysis_results.xlsx`, and `analysis_report.pdf`; open them and check that one value matches the page.
7. **Narrow screen.** Repeat step 5 on a phone or a window about 375 px wide; check that nothing is cut off and that the page does not scroll sideways.
8. **Longitudinal example on staging.** Run Demonstration D once on staging; check that charts without the mixed-model band say why, and that the categories match the table above.
