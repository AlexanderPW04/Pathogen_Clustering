# Manual demonstration checklist

## Before you start

**No demonstration below needs a paid Claude request.**

**Start the app locally:**

```powershell
.\.venv\Scripts\python.exe app.py
```

Then open http://127.0.0.1:5000.

**Local requirements:**
- Keep `AI_ENRICHMENT_ENABLED` unset or `false`.
- MAFFT must be on `PATH` for the individual-sequence demonstrations.

**Create the SYNTHETIC audit files** (invented data with known answers):

```powershell
.\.venv\Scripts\python.exe validation\final_audit_data.py demo_files
```

The files are written to `demo_files\` and are not real surveillance data. They are:
- `audit_reference.fasta`, `audit_reference.gb`;
- `audit_individual_sequences.fasta`, `audit_individual_metadata.csv`;
- `audit_pooled_snvs.csv`, `audit_pooled_base_counts.csv`.

## Demonstration 1: Individual sequence analysis

**Files:** `audit_individual_sequences.fasta` and `audit_individual_metadata.csv`. Drop both in the upload box, then Review, then Run.

**Settings:** defaults (p-distance 0.05, 14 days, 50 km).

**Expected analyses:**
- sample relationships;
- genetic distances;
- reference-coordinate variants (when the reference FASTA is added);
- the sampling timeline.

**Not shown:** the cross-source evidence and sequencing-evidence sections (no pooled data).

**Expected results:**
- 6 sequences and 15 pairs compared;
- 1 potential cluster;
- IND_6 is partial: positions 230–270 are N and are never counted as reference bases.

**What to explain:**
- Distances use only positions callable in both sequences.
- A "potential cluster" is a screening signal: genetically close, close in time, and close in place by the strict rule. It is not confirmed transmission.

**Limitation:** state-, province- and county-level places are never treated as precise points. This rule now applies to every country (audit finding F-06).

## Demonstration 2: Pooled sequencing, allele frequency, uncertainty, and annotation

**Files:**
- `audit_pooled_snvs.csv`;
- `audit_pooled_base_counts.csv`;
- `audit_reference.fasta`;
- `audit_reference.gb`.

**Expected analyses:**
- sequencing evidence: QC, depth, VAF with Wilson intervals;
- genetic variation;
- mutation and protein annotation;
- changes over time.

**Expected results (independently calculated):**
- Library AUD_A_1, position 128 C>A: 40 of 400 reads, VAF 10.0%, Wilson 95% interval 7.4–13.3%.
- 128 C>A is P10T missense in `audit_gene`; 250 A>G is R50R synonymous; 480 A>C is noncoding.
- Library AUD_C_3 has no coverage at position 250. It is shown as unknown, never 0%.
- The OTHERREF.1 row is kept apart: "a different label is never assumed to be the same genome".

**What to explain:**
- VAF = alternative reads / usable depth.
- The interval reflects read sampling only. Without technical replicates, no extra-variation calibration is claimed.

## Demonstration 3: Integrated individual and pooled evidence

**Files:** all six audit files, uploaded together.

**Expected results:**
- **Cross-Source Evidence:** 2 shared (128 C>A and 250 A>G), 1 individual only (330 T>A), 1 pooled only (480 A>C), 1 incomparable (OTHERREF.1).
- **Individual carriers:**
  - 128 C>A: 3 of 6 callable sequences (50%).
  - 250 A>G: 1 of 5 (20%). IND_6 is not callable there, so it is not in the denominator.

**What to explain:** carrier percentage and pooled VAF are different measurements. They are shown side by side and never averaged, and neither is infection prevalence.

**Limitation:** a shared mutation does not show that the same infections were sampled.

## Demonstration 4: Longitudinal genomic monitoring

**Run:** homepage, "Run Longitudinal Example", then Review, then Run.

**Expected (known synthetic trends):**

| Mutation | Category | Slope (log-odds per 30 days) |
|---|---|---|
| 40 A>G | Increasing | about +0.31 |
| 90 C>T | Decreasing | about −0.33 |
| 150 G>A | No supported change | — |

- 210 T>C is flagged because its site trajectories differ.
- In total: 2 increasing and 1 decreasing at a 5% false discovery rate.

**Also with the audit files (Demonstration 2 or 3):** 128 C>A is increasing, about +0.60 log-odds per 30 days (generated value +0.6).

**What to explain:**
- The main model is a binomial growth curve on read counts. Each site has its own baseline and all sites share one slope. Extra variation is handled with Williams' method.
- A Stegmann-type mixed-effects model with random site intercepts and slopes is added when there are at least 5 sites with at least 3 dates each.
- Results are corrected for testing many mutations (Benjamini–Hochberg).

**Limitations:**
- This is change monitoring, not a validated early-warning system.
- VAF is not prevalence.
- When sites genuinely change differently, the shared-slope interval is too narrow; such mutations are flagged.

## Demonstration 5: Publication discovery, evidence support, and metadata enrichment

**Run:** homepage, integrated example with "Check publications" turned on. This uses an offline mock: no network and no paid call.

**Expected:**
- Each proposal shows its quoted passage, the evidence-support score (0–100, not a probability), "Can be approved", and your decision, as separate items.
- Approving a value changes only that field: original coordinates and allele values are unchanged (audit finding F-01).

**What to explain:**
- The free search (NCBI and PubTator) never needs Claude.
- A high score can never override the hard rules: quote verified, sample named, collection site.

**Optional paid demonstration:** separate, and only with your explicit authorization. It needs `AI_ENRICHMENT_ENABLED=true`, an API key in the server environment (never in Git or chat), and either the server computer or `AI_ACCESS_CODE`. It has not been run in this audit.

## Demonstration 6: Downloading results

**From Demonstration 3:**
- **Download results** gives `analysis_results.xlsx`, a workbook whose sheet names are valid.
- `analysis_report.pdf` has 12 pages, with Connected findings, Longitudinal findings and Analysis plan sections.
- Each CSV opens; the numbers match the page (checked by the audit runner, W3).

**What to explain:** file names keep their stable internal names (some begin with `sprint5_`); the page shows plain labels.

**Limitation:** for the full Fontenele workbook, a few large tables exceed the 8 MB hosted download limit. The page says so, and the command-line run writes them.
