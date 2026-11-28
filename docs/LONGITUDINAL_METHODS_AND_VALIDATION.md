# Longitudinal Monitoring: methods and validation

**Scope.** This document covers the longitudinal (repeated-measurement) analysis added in Sprint 6, called **Genomic Change Monitoring** on the website. It is not a validated early-warning or outbreak-detection system.

**Code.**
- `genomics/longitudinal.py`: the models.
- `genomics/longitudinal_analysis.py`: observations, eligibility, and pipeline outputs.
- `genomics/longitudinal_figures.py`: drawing only.
- `genomics/surveillance_findings.py`: connected findings.

**Validation.**
- `validation/longitudinal_simulation.py`
- `validation/check_longitudinal_against_r.R`
- `tests/test_longitudinal.py`
- results in `docs/longitudinal_validation/`

## 1. The source article

**Article.** Stegmann G.M., Hahn S., Liss J., et al. (2020). *Early detection and tracking of bulbar changes in ALS via frequent and remote speech analysis.* npj Digital Medicine 3:132.
- Full text: https://pmc.ncbi.nlm.nih.gov/articles/PMC7555482/
- Read in full on 2026-11-26 from PMC. The publisher page redirected to a sign-in and was not used.

**Correction.**
- Author Correction, npj Digit Med 3:154 (PMC7679375).
- It only adds an omitted grant ("ALS Finding a Cure") to the Acknowledgements.
- It changes no data, method, or result.

**Design.**
- Participants used a remote app: daily speech recordings for 3 months, then twice weekly for 6 more months, plus weekly ALSFRS-R scores.
- 65 participants with ALS and 21 healthy controls; the table reports 8,416 observations in total.
- The text gives 12 bulbar-onset and 52 non-bulbar participants, which is 64, not 65. This discrepancy is in the article itself.
- Sessions were irregular: on average one session every 2.9 days.

**Features.**
- Two automatically extracted speech features:
  - **speaking rate** (syllables per second);
  - **articulatory precision** (a likelihood ratio against a normative acoustic model, 0–10 scale).
- Automatic quality assurance ran on every sample, and manual QA on a random subset.

**Statistics.** All analyses were done in R (lme4 and nlme).
- **Cross-sectional group differences:** mixed-effects models with standardized outcomes and likelihood-ratio tests.
- **Longitudinal change:** linear growth-curve models with a random intercept and a random slope per participant.
  - Time was days since symptom onset, reported per month (30 days).
  - Bulbar and non-bulbar groups had separate mean slopes; their difference was tested as a fixed-effect coefficient.
  - The speaking-rate analysis excluded the first 45 days, because of a familiarization effect.
- **Not stated:** the estimation method (REML or ML) and any multiple-comparison handling.

**Figure 2.**
- Observed trajectories for 35 randomly chosen participants.
- Fixed-effect expected trajectories for each group, with "bootstrap 95% confidence bands".
- The resampling unit and the number of resamples are not stated.

**Early change.**
- The authors compared healthy controls with ALS participants whose bulbar ALSFRS-R was still normal, using only data before any ALSFRS-R decline.
- They concluded that the speech decline was detected earlier than the ALSFRS-R bulbar decline.
- This rests on a between-group difference against an established clinical scale. There is no within-person lead-time analysis, detection rule, or false-alert rate.

**Limitations named by the authors.**
- Unmeasured confounders.
- Remote task misperformance.
- Data available on request only.
- Commercial competing interests.

## 2. What is transferred, and what had to change

| Stegmann et al. (2020) | This application | Why it changed |
|---|---|---|
| Repeated standardized speech recordings | Repeated sequencing of pooled samples (wastewater) or individual sequences at documented collection dates | Different data, same principle |
| Automated feature extraction (rate, precision) | Automated, reference-defined mutation identity (`Reference_ID:Position:Ref:Alt`) and its read counts | The "feature" is the alternative-read proportion of one mutation |
| Observation unit = participant | Observation unit = documented sampling site (pooled); all dated sequences (individual) | A site is not a person; individual sequences are never assumed to be one patient |
| Linear mixed-effects growth curve, random intercept + slope | (1) count model: overdispersed binomial logistic growth curve with site baselines and a common slope; (2) Stegmann-type linear mixed-effects growth curve on the empirical logit, random site intercepts + slopes, only with ≥ 5 sites | Frequencies are bounded counts: a logit link and a binomial variance are needed; random slopes need enough independent sites |
| Group-by-time differences in slope | Slope heterogeneity across documented sites (F test); group comparisons only with documented groups | Groups are never chosen after looking at trajectories |
| Bootstrap confidence bands | Model-based 95% bands for the count model; cluster (site) bootstrap for the mixed-model mean | Resampling must respect repeated measurements |
| Earlier change than ALSFRS-R | **Not claimed.** No reference event exists here to measure lead time or false alerts | Section 9 |

**Not transferred:**
- speech processing;
- ALS clinical scales;
- disease-progression prediction;
- covariate models for age, sex, or time of day.

## 3. What is estimated (estimands)

The two estimands are never combined, averaged, or plotted on one axis.

**Pooled samples.** The change over time in the proportion of usable reads that carry the alternative allele (VAF) at documented sampling sites.
- The slope b is the change in log-odds per 30 days within a site.
- exp(b) is the odds ratio per 30 days.
- The fitted change in percentage points between each site's first and last observed date is reported separately, averaged over sites (delta-method interval).
- **A log-odds slope is not a change in percentage points.** The same slope means a small percentage change near 1% and a large one near 50%.
- VAF is not infection prevalence.

**Individual sequences.** The change over time in the proportion of callable individual sequences that carry the mutation.
- The denominator counts only sequences callable at that position, i.e. with a reference or variant call.
- An N, ambiguity code, deletion, or unsequenced end is not callable and is never counted as a non-carrier.
- A sequence carrying a different allele at the same position is callable but is not a carrier of this allele.

## 4. Observation identities and states

**Identities kept separate.** All existing data structures are reused.

| Identity | Field |
|---|---|
| Mutation | `Variant_Key` = `Reference_ID:Position:Ref:Alt` (references, genome segments, and alleles never merge) |
| Reference genome and version | `Reference_ID` (verified by the existing reference checks) |
| Sampling site | `Location_Name` |
| Biological specimen | `Specimen_ID` (or the `Sample_ID` when none is given) |
| Sequencing library | `Sample_ID` / `Library_ID` |
| Collection date | `Collection_Date` (the actual date; never evenly spaced, never the upload date, never invented) |
| Metadata provenance | `Metadata_Source`: "Uploaded metadata" or "Approved publication evidence" |

**States** (`longitudinal_observations.csv`, `Observation_State`):

| State | Source | Used in a model? |
|---|---|---|
| Mutation detected | reported call with read counts | yes |
| Supported non-detection | A/C/G/T counts: adequate depth, 0 alternative reads | yes (VAF 0 with an interval) |
| Alternative reads in base counts (not called) | A/C/G/T counts | yes |
| Not reported; no base counts to confirm a non-detection | absent row, coverage adequate but no counts | no: unknown, not 0 |
| Unknown coverage | absent row, no depth information | no: unknown, not 0 |
| Insufficient coverage | low or no depth | no |
| Excluded by QC | call failed existing QC | no |
| Missing collection date | `Model_Use` | no (kept in the table) |
| Sampling site not documented | `Model_Use` | no |

**Aggregation and duplicate rules:**
- **Duplicate rows** of one sample and mutation are counted once (`Counted_Once`, from the existing evidence table).
- **Technical replicates.** Libraries sharing a `Specimen_ID` are one specimen: their alternative and usable reads are added together into one biological observation, and `Libraries` records how many were combined. They are never counted as separate sampling events.
- **Two specimens from one site and date** stay two biological observations in `longitudinal_observations.csv` and in the `Biological_Observations` count. A shared site and date alone never makes them technical replicates.
- **Sampling events (model unit; final release, findings F-38/F-40).** For modeling only, the reads of every specimen and library of one site on one collection date are added into one sampling event (`sampling_events`; `Sampling_Events`, with the numbers of `Specimens` and `Libraries` kept). Specimens from one site and date share that day's sampling conditions; treating them as independent gave a null false-positive rate of 0.15-0.21 in the development simulation (`validation/longitudinal_safeguards.py`). This aggregation is a modeling choice, not a claim that the specimens are replicates; the biological observations are preserved and shown.
- **Repeated uploads** are separate analyses: there is no permanent storage. A complete historical dataset is analyzed in one upload.
- **Conflicting metadata.** Each library keeps its own row; the existing metadata-matching report lists conflicts.
- **Different references or coordinate systems** are different `Variant_Key`s, so they are never combined.
- **Different sequencing platforms or protocols** are not modeled as covariates (a limitation).

## 5. Models (exact equations)

### 5.1 Count model: every eligible mutation

For mutation m, site i, and sampling event j:

    E[K_ij] = n_ij p_ij
    Var[K_ij] = n_ij p_ij (1 - p_ij) [1 + (n_ij - 1) rho]
    logit(p_ij) = a_i + b t_ij,   t_ij = (date_ij - first included date of m) / 30 days

**Terms:**
- K is the alternative reads and n the usable reads (the sum over technical-replicate libraries).
- a_i is a fixed baseline for each site.
- b is a common slope.
- rho is the residual between-event overdispersion, which gives the beta-binomial variance.

**Estimation.**
- **rho:** Williams' (1982) method.
  - The binomial GLM (statsmodels IRLS) is fitted with weights w_ij = 1 / (1 + (n_ij - 1) rho).
  - rho is the root of: weighted Pearson X²(rho) = residual degrees of freedom (scipy `brentq`).
  - rho = 0 when the unweighted X² ≤ df.
- **Standard errors** come from the weighted fit, with scale max(1, X²/df).
- **Intervals and p-values** use the t distribution with (residual df - 1) degrees of freedom.

**Why this model:**
- **Bounded frequencies:** the logit link keeps fitted values between 0% and 100%.
- **Depth-dependent extra variation:** with the beta-binomial variance, a 20,000-read sample does not count 400 times more than a 50-read sample when sampling events genuinely differ.
- **Site baselines:** a change in which sites were sampled cannot by itself create a trend (scenario S7).

**rho is not the calibrated technical-replicate rho** of the uncertainty module. It is a residual estimate that includes biological differences between sampling events, and it is labeled `Residual_Overdispersion_Rho`.

### 5.2 Site-slope heterogeneity

**Test.** Site-specific slopes b_i are compared with the common slope b, using the Williams weights of the site-specific model:

    F = [(D_common - D_site) / (k - 1)] / [X²_site / df_site]

**Reference distribution.** F(k - 1, df_site - 1), for sites with three or more dates. D is the deviance.

**Use.** When p < 0.05, the row says that site trajectories differ (`Site_Trajectory_Note`). The common-slope interval then understates between-site variation (S4 below).

### 5.3 Mixed-effects growth curve (Stegmann-type)

**Model.**

    y_ij = beta_0 + beta_1 t_ij + b_0i + b_1i t_ij + e_ij,   y = log((K + 0.5) / (n - K + 0.5))
    (b_0i, b_1i) ~ N(0, G),   e_ij ~ N(0, sigma²)

**Estimation:**
- statsmodels `MixedLM`, REML.
- Optimizers L-BFGS, then BFGS, then Powell; the first converged fit is used.
- The fixed-slope Wald interval uses the normal distribution.

**Fallback order:**
1. random intercept and slope;
2. if that fit is singular or on the boundary, random intercept only;
3. if that also fails, not fitted, with the reason recorded.

**Limits:**
- Not weighted by depth.
- Reported beside the count model, never instead of it.

## 6. Eligibility, budget, and fallbacks

**Rules** (decided before any benchmark; the repeated-measurement rule and the sampling-event unit were added in the final release, with criteria written before the final simulation run, `validation/longitudinal_safeguards.py`). Dates and sites are counted on sampling events:

| Rule | Value | Reason |
|---|---|---|
| Distinct dates with read counts (count model) | ≥ 4, counted over sites with ≥ 2 dates | two parameters per site plus ≥ 2 df for rho |
| Repeated measurements within sites (final release, F-38, rule E3) | one site with ≥ 4 dates, or two sites with ≥ 3 dates each | two staggered sampling rounds over many sites must not reach 4 dates without any within-site repetition |
| Residual df | ≥ 2 | rho needs residual information |
| A site's own dates | ≥ 2 to contribute (single-date sites are dropped and listed) | one date carries no within-site change |
| Mixed model | ≥ 5 sites with ≥ 3 dates each | random-slope variance is not identifiable with fewer groups |
| Site-slope (heterogeneity) test | ≥ 2 sites with ≥ 3 dates each | needs two within-site slopes |
| Individual sequences | ≥ 10 callable dated sequences and ≥ 4 dates | |
| Constant profile (all 0 or all alternative) | not fitted | no information about change |
| Separation or no convergence (|linear predictor| > 25) | not fitted | estimates would be infinite |
| Budget | 2,000 mutations per source, ordered by number of biological observations | Render Free resource limit; the rest are listed as "Analysis budget" |

**Disclosure.**
- Every mutation that is not modeled keeps its reason in `longitudinal_model_diagnostics.csv` and in "Why other mutations were not modeled".
- The existing descriptive summaries (first and last value, change, descriptive slope) are unchanged in `sprint5_temporal_summary.csv` and `temporal_trends.csv`.

## 7. Multiple comparisons and change categories

**Hypothesis family.** One family per source: H0: b = 0 for every fitted mutation of that source.
- Pooled and individual families are separate.
- The number of tests is recorded (`Tests_In_Family`).

**Procedure.**
- Benjamini–Hochberg false discovery rate at 5% (`Q_Value_BH`).
- Raw p-values are kept (`P_Value`).

**Categories:**
- "Increasing" / "Decreasing": q < 0.05.
- "… among known values": the same, when some observations of that mutation are unknown, so the trend describes the samples with known values only.
- "Site trajectories differ" (final release): when the site-slope test gives p < 0.05, no common direction is reported, whatever the adjusted p-value of the common slope. The common slope is then these sites' average within-site change, and its interval was too narrow for a population-average change (simulation S4). The test stays in the BH family.
- "No supported change".
- "Not modeled".

**Never a reason to flag a mutation:**
- a raw p-value;
- being nonsynonymous;
- a predicted protein change;
- the size of an effect.

**Selection bias.** Charts and the estimate figure show the mutations with the most repeated data, not the largest changes.

## 8. Four kinds of uncertainty (never interchanged)

1. **One measured VAF:** 95% Wilson interval, read sampling only (existing). Plus the calibrated beta-binomial interval where technical replicates exist (existing).
2. **The fitted mean trajectory:** the count model's 95% confidence band on the fitted proportion, and the slope interval. For the mixed model, a cluster bootstrap that resamples whole sites:
   - 200 rounds, seed 461;
   - the band is not drawn when more than 10% of rounds fail, and failures are reported.
3. **Variation between sites:** the mixed model's site-slope SD, plus the site-slope F test.
4. **Future observations:** **not estimated.** No prediction interval is drawn, and nothing is extrapolated beyond the observed dates.

## 9. Early-detection claims

**What a claim would need.** An early-detection claim needs four things:
- a reference event (for example a documented clinical case surge);
- an explicit detection rule;
- a lead time;
- a false-alert frequency, all validated on independent data.

**What exists.** None of these is available for the uploaded datasets.

**Conclusion.** The feature is longitudinal change monitoring only, and the website says so on the panel ("not a validated early-warning system").

## 10. Validation

### 10.1 Independent implementations

**Data.** `tests/fixtures/longitudinal_six_sites.csv`: 6 simulated sites, 42 observations.

**R side.** Fitted in R 4.5.1 by `validation/check_longitudinal_against_r.R`, which uses no project code:
- Williams' rho with `uniroot` and a weighted `glm()`;
- `nlme::lme` (REML).

| Quantity | This application | R | Agreement |
|---|---|---|---|
| Williams rho | 0.02272148 | 0.02272148 | 7 significant digits |
| Count-model slope | 0.4355354 | 0.4355354 | 7 digits |
| Count-model slope SE | 0.0360855 | 0.0360855 | 6 digits |
| Mixed-model fixed slope | 0.42653 | 0.42653 | 5 digits |
| Site intercept SD / slope SD / residual SD | 0.3811 / 0.1618 / 0.2777 | 0.3811 / 0.1618 / 0.2777 | 4 digits |
| Mixed-model slope SE | 0.07226 | 0.07172 | 0.8% (statsmodels vs nlme approximation) |

**Other checks:**
- **Benjamini–Hochberg:** matches `statsmodels.stats.multitest.multipletests`.
- **Random-intercept fallback:** matches `nlme` exactly (slope 0.31417, intercept variance 0.03296) on the synthetic example's 40 A>G series.
- **Exact data:** counts equal to their expectation return the true slope with rho = 0 (unit tests).

### 10.2 Simulation benchmark (criteria fixed before the final run)

**Simulated data:**
- read counts from a beta-binomial model with rho = 0.01;
- irregular dates over 180 days;
- depth uniform between 200 and 3,000, or log-uniform between 20 and 20,000 (S5);
- site baselines with SD 0.5 on the log-odds scale.

**Seeds:**
- Development used seeds 7 and 8.
- The final benchmark used seed **20261126** with 300 replicates per scenario, plus 20 Benjamini–Hochberg families of 200 tests (20 true changes).

**Criteria** (`CRITERIA` in the script, unchanged since before the final run):
- C1: null false-positive rate ≤ 0.075.
- C2: 95% CI coverage between 0.90 and 0.98.
- C3: |bias| ≤ 0.03 log-odds per 30 days.
- C4: power ≥ 0.80 for ±0.30.
- C5: mixed model coverage between 0.88 and 0.98, |bias| ≤ 0.04, fit rate ≥ 0.95.
- C6: composition-change false positives ≤ 0.075.
- C7: Benjamini–Hochberg empirical FDR ≤ 0.08.
- C8: fit rate ≥ 0.95.
- C9: median fit time ≤ 50 ms.

**Development history (reported, not hidden).**
- **Seed 7.** The first count model used a constant quasi-binomial dispersion, and it **failed**:
  - S5 null false-positive rate 0.37, S5 coverage 0.68;
  - S7 false-positive rate 0.12;
  - FDR 0.10.
  - Cause: with beta-binomial data the extra variance grows with depth, so a constant dispersion gives deep samples too much weight.
- **Fix:** the Williams beta-binomial weighting (section 5.1).
- **Seed 8:** all criteria passed.
- **Then** the criteria and code were frozen and the final seed was run.

**Final runs.**
- **Run 1:** all criteria passed.
- **Mixed-model change.** A singular-matrix error in statsmodels' L-BFGS, seen on the synthetic example (not in the benchmark), led to adding the BFGS and Powell fallbacks.
- **Run 2:** the identical benchmark was rerun with the same seed and criteria, and all criteria passed again. Only the S4 mixed-model bias changed (0.0029 to 0.0028) and the timings.
- **Records:** both are kept:
  - `final_run_1_before_optimizer_fallback.txt` and `final_run_1_summary.json`;
  - `final_run_2.txt` and `simulation_summary.json`.

**Results of final run 2:**

| Scenario | True slope | Mean estimate | Bias | 95% CI coverage | Rejects H0 (raw p < 0.05) | Fit rate |
|---|---|---|---|---|---|---|
| S1 no change | 0 | 0.0016 | 0.0016 | 0.930 | 0.070 (false positives) | 1.00 |
| S2 increasing | +0.30 | 0.3007 | 0.0007 | 0.927 | 1.000 (power) | 1.00 |
| S3 decreasing | -0.30 | -0.2969 | 0.0031 | 0.967 | 1.000 | 1.00 |
| S4 site trajectories differ (8 sites, slope SD 0.20) | +0.20 mean | count 0.2286; mixed 0.2028 | count 0.029; mixed 0.003 | count **0.58**; mixed 0.88 | 0.987 | 1.00 (mixed 1.00; random slope kept in 94.5%) |
| S5 irregular dates, 20–20,000 reads | +0.30 | 0.3016 | 0.0016 | 0.960 | 1.000 | 1.00 |
| S5n same, no change | 0 | -0.0004 | -0.0004 | 0.950 | 0.050 | 1.00 |
| S6 30% unknown coverage | +0.30 | 0.2994 | -0.0006 | 0.940 | 1.000 | 1.00 |
| S6n same, no change | 0 | 0.0026 | 0.0026 | 0.963 | 0.037 | 1.00 |
| S7 site mix changes over time, no change | 0 | 0.0034 | 0.0034 | 0.940 | 0.060 (one shared baseline instead: **0.927**) | 1.00 |
| S8 one site, 4 dates | +0.30 | 0.3059 | 0.0059 | 1.000 | 0.083 (low power, by design) | 1.00 |

**Other results:**
- **Benjamini–Hochberg families:** empirical FDR **0.045** (mean 21.0 discoveries per family of 200 tests with 20 true changes).
- **Median count-model fit:** 16–37 ms.
- **Runtime:** 207 s for the whole benchmark.

**Reading the results:**
- **All predefined criteria passed.**
- **S7:** site baselines remove a false trend that one shared baseline would report 93% of the time.
- **S4:** when site trajectories really differ, the common-slope interval covers the population-average slope only 58% of the time.
  - This was not a predefined criterion and is reported as a limitation.
  - The site-slope test flags these mutations, and the row then points to the mixed model, whose interval covered 88% (at the edge of its 0.88–0.98 criterion).
  - statsmodels uses normal-based intervals for the mixed model; nlme's t-based intervals would be slightly wider.
- **S8:** with one site and four dates, power is low and intervals are conservative (t with 1 df), as intended.

### 10.3 Upload-to-results checks

**Example.** `examples/longitudinal/` is a deterministic SYNTHETIC example, seed 20261126:
- 6 sites with 8 irregular dates each;
- 2 technical-replicate specimens;
- 1 site with 2 specimens on one date;
- 1 undated sample;
- A/C/G/T counts at the variant positions.

**Current results** (release candidate, November 28, 2026; `run_integrated_analysis` on the example with no band limit; identical with `LONGITUDINAL_BAND_SECONDS` 60 or 0 except that bands are omitted at 0):

| Mutation | Truth (log-odds/30 d) | Estimate (95% CI) | Category | Notes |
|---|---|---|---|---|
| 40 A>G | +0.35 | +0.312 (0.278 to 0.346) | Increasing | mixed: random intercept only (no slope variance, correctly) |
| 90 C>T | -0.35 | -0.330 (-0.375 to -0.286) | Decreasing | |
| 150 G>A | 0 | -0.013 (-0.052 to 0.025) | No supported change | |
| 210 T>C | site slopes SD 0.30 | +0.391 (common, descriptive); mixed +0.382, site-slope SD 0.24 | Site trajectories differ (no common direction reported) | site-slope test p = 7e-12; adjusted p of the common slope 4e-13 |
| 260 A>C | 0, rare (~0.5%) | +0.139 (-0.024 to 0.302) | No supported change | mostly supported non-detections |

Before the final release (Sprint 6), 210 T>C was reported as "Increasing"; the final release withholds the common direction when site trajectories differ (§7).

**Observation checks:**
- 52 library rows per mutation; 51 are dated (the undated library is "Not modeled: missing collection date").
- 49 biological observations per mutation: 2 technical-replicate pairs (libraries of one specimen) were combined.
- 48 sampling events per mutation: the second specimen from one site and date stays its own biological observation but is added into that site-date sampling event for modeling.
- 45 distinct dates at 6 sites.

## 11. Real-data findings

**Fontenele et al. (2021) mmc2.xlsx** (published supplementary SNV table), with the NC_045512.2 FASTA and GenBank annotation, through the full pipeline:
Current results (release candidate, November 28, 2026). The Sprint 6 values, before the F-38/F-40 corrections, were 40 modeled, 5 with raw p < 0.05, smallest adjusted p 0.39, and median rho 0.11.
- **Scale:** 52 samples, with 23 sampling-site labels and 29 collection dates in the model observations. 1,057 mutations have known values on two or more dates.
- **Modeled:** 28 met the eligibility rules (§6). 3 were also fitted by the mixed-effects growth curve.
- **Not modeled (with reasons):**
  - 1,008 have fewer than 4 dates with read counts at sites sampled twice or more;
  - 18 have too few repeated measurements within sites (rule E3: one site with 4+ dates or two sites with 3+ dates each);
  - 2 show separation;
  - 1 has a constant profile.
- **Result:** 4 of the 28 had a raw p < 0.05, but **none** remained after the Benjamini–Hochberg correction across the 28 tests (smallest adjusted p = 0.34). All 28 are "No supported change".
- **Overdispersion:** the median residual rho was 0.044; the supplement reports detections only, so it describes the reported detections, not every sample.
- **Missing values are never filled in:**
  - the workbook has no per-position depth or base counts, so every unreported sample is "Unknown coverage" (51,679 observations of the monitored mutations), never 0;
  - the categories would read "… among known values" if any change were supported.
- **Conclusion:** this dataset does not support claims of frequency change for any mutation, and none is made.

**Other datasets:**
- **Synthetic integrated example** (individual and pooled data; SYNTHETIC):
  - pooled: 2 of 4 mutations modeled. 15 T>C is "Increasing" (q = 0.0005); it is also seen in both sources, so the connected finding states this and shows the two measurements separately;
  - individual: 0 of 4 modeled, because there are fewer than 10 callable dated sequences.
- **Synthetic technical-replicate example:**
  - 42 mutations are modeled after the replicate libraries of each specimen are combined;
  - 5 are not estimable because of separation.
- **Synthetic longitudinal example:** see §10.3; it recovers its known patterns.

**Not available on this computer**, so no claim is made about them:
- the Crits-Christoph and Schumann tables;
- the real H5N1 NCBI files;
- a real compatible individual-plus-pooled dataset.

## 12. Computational limits

**Local measurements** (Windows, real MAFFT, test client, one fresh process per measurement; peak RSS sampled every 50 ms). Before = `backup/pre-sprint6-final-integration` in a temporary worktree.

| Run | Before | After | Change |
|---|---|---|---|
| mmc2 + FASTA + GenBank, elapsed | 15.1 s | 21.6 s | +6.5 s |
| mmc2 + FASTA + GenBank, peak RSS | 331 MB | 394 MB | +63 MB |
| mmc2 + FASTA + GenBank, results page | 3.4 MB | 4.3 MB | 9 more embedded charts |
| Integrated example, analysis and page (tracemalloc run) | 32.7 s | 31.2 s | unchanged |
| PDF build | 0.7–0.8 s | 0.7 s | unchanged |
| PDF size (mmc2) | 765 KB | 784 KB | +2% |

**Where the extra memory and time go:**
- **Memory:** most of the +63 MB is `statsmodels` and `scipy`. It is imported lazily, only on the first model fit, and only the two estimators are imported (+57 MB instead of +82 MB for `statsmodels.api`).
- **The longitudinal step on mmc2:** about 9 s at first. A single grouped eligibility pass reduced the model loop from 17.7 s to 3.0 s, with identical results (all 1,057 rows equal within 1e-9). Drawing the 9 charts takes about 5 s.

**Budget and switches:**
- **Budget:** at most 2,000 mutations are modeled per source (ordered by data quantity, and the rest are listed); 8 charts are drawn for the selector; 200 bootstrap rounds are run only for the charted mutations with a mixed model.
- **Switch:** `LONGITUDINAL_MODELS=off` turns the models off on a server whose memory is too small. Observations, descriptive trends, and every other analysis stay, and each mutation states why it was not modeled.
- **Band time limit (final release, F-42):** `LONGITUDINAL_BAND_SECONDS` is one budget, in seconds, shared by all optional mixed-model bootstrap bands of one analysis (trajectory charts only).
  - Values: the Docker image sets 60. Unset or blank means no limit, as on a local computer or the command line. `0` skips the bands; the models still run. A value that is set but is not a finite number of 0 or more (negative, text, NaN, infinite) is treated as `0`, and the notes say the setting is invalid, so a mistyped server setting never means unlimited work.
  - Method unchanged: 200 resamples of whole sites, seed 461, at most 10% failed refits. A band that does not finish all 200 resamples in time is discarded, never drawn from the resamples that happened to finish, so every band that is drawn equals the one a run without a limit draws.
  - Enforcement is cooperative: the deadline is checked before each bootstrap refit, so a refit that has already started can end after the budget. It is not a strict wall-clock guarantee. The calculation runs inside the request, so nothing continues in the background; the analysis then finishes and releases the one-analysis-at-a-time slot. The budget does not limit the rest of the analysis.
  - Labels: the chart caption says "The optional mixed-model confidence band (and its mean line) was not computed within this server's time limit (… s shared by all bands of this analysis). The fitted trend results are unchanged; a local run without the limit computes the band." The legend then lists neither the mixed-model mean nor its band. A band omitted for time is worded differently from a band not drawn because more than 10% of refits failed. The longitudinal notes on the page, the PDF longitudinal section, and the "Limitations recorded during the analysis" list on the Summary sheet of `analysis_results.xlsx` record the omission and its reason (internally `band_note`, `bands_time_limited`, `band_time_limit` in the stored report summary).
  - Slopes, intervals, raw and adjusted p-values, test-family sizes, categories, mixed-model estimates, and connected findings never use the bands and are identical with and without the limit (`BandTimeLimitTest`; release report §26). Whether a band finishes depends on computing time and server load, so its presence or absence is not evidence about the mutation.

**Not measured:**
- Render Free (512 MB): the margin is about 118 MB at the local peak. Measure it during staging (implementation report §23).
- concurrent requests;
- the Docker build size.

## 13. Limitations

- **The count model's common slope** describes these sites' average within-site change. When sites differ, read the site curves, the site-slope test, and the mixed model (S4).
- **Serial correlation** between nearby dates is not modeled. The overdispersion absorbs extra variance but not correlation. The cluster bootstrap is used only for the mixed-model mean.
- **Detection-only data** (no per-position depth or base counts, for example the published Fontenele workbook): the models describe samples in which the mutation was reported, and the category says "among known values". The non-detections that would anchor a decline are unknown.
- **The mixed model:**
  - it is unweighted, on the empirical logit;
  - it needs at least 5 well-sampled sites;
  - its interval is normal-based and slightly narrow with few sites.
- **No covariates** for sequencing platform, protocol, flow, or population.
- **Group comparisons.** Groups other than documented sites are not supported in the website (no documented group column exists in the accepted formats).
- **Individual carrier proportions** pool all dated sequences. A change in where sequences came from can change the proportion; there are no site baselines for individual data.
- **Not established:** early detection, prevalence, transmission, lineage, and virulence (section 9).
