"""Simulation study for two longitudinal safeguards (final release, audit F-38 and the common-slope limit).

The questions, candidate rules, and acceptance criteria below were written
BEFORE the final run and are not changed afterwards. Development runs use
seeds 1-99 (`--seed 7`); the final run uses `--seed 20261127`, a different
stream from the earlier benchmark (20261126). Data are drawn by
`validation/longitudinal_simulation.simulate` (beta-binomial reads,
irregular real dates, unequal depth) or by `staggered` below.

Question 1 (F-38): which repeated-measurement rule should make a mutation
eligible for the count model?
  E0 (previous): >= 4 distinct dates pooled over the sites that have >= 2
      dates, and residual df >= 2.
  E1: E0 and at least one site with >= 4 distinct dates.
  E2: E0 and sum over sites of (dates - 1) >= 3 within-site date steps.
  E3: E0 and (at least one site with >= 4 distinct dates, or at least two
      sites with >= 3 distinct dates each).
  Criteria (fixed in advance), judged on the final seed:
  Q1a  two staggered sampling rounds (every site sampled on 2 dates) are
       never eligible (eligibility rate 0);
  Q1b  genuine repeated designs stay eligible (rate >= 0.95): 6 sites x 8
       dates, 1 site x 4 dates, 4 sites x 3 rounds, unequal dates per site;
  Q1c  among eligible null designs the raw p < 0.05 rate is <= 0.075, and
       among eligible homogeneous-change designs 95% CI coverage is >= 0.90;
  Q1d  several specimens from one site on one date (sharing that date's
       frequency) keep the null raw p < 0.05 rate <= 0.075 and coverage >= 0.90.
  The rule chosen is the simplest one meeting Q1a-Q1d.

  Changes made after the development run (seed 7) and before the final run:
  - Q1c's upper coverage bound (0.98) was dropped: conservative intervals
    (single site, 4 dates: df 1) are not a safety problem.
  - Q1d was added because the development run showed that specimens sharing
    a site and date were treated as independent observations (null raw
    p < 0.05 rate 0.15-0.21). The model unit was therefore changed to the
    sampling event: every specimen and library of one site on one date is
    added up into one observation (`sampling_events`, as the application
    now does in genomics.longitudinal_analysis.sampling_events). With that
    aggregation the development rate was 0.015-0.05.

Question 2 (common slope): when sites change differently, should the
direction label be withheld?
  H0 (previous): label by the BH-adjusted common-slope test; a site-slope
      F test p < 0.05 only adds a note.
  H1: as H0, but when the site-slope F test has p < 0.05 the direction
      label is withheld ("Site trajectories differ"); the BH family is
      unchanged (every fitted slope test stays in it).
  Criteria: H1 is adopted if
  Q2a  in a heterogeneous null (mean slope 0, site slopes SD 0.25, 8 sites)
       it lowers the rate of a direction claim compared with H0, and
  Q2b  in homogeneous change (+/-0.30) it loses <= 0.10 of H0's power.
  Reported without a criterion (no guarantee is claimed): coverage of the
  common-slope interval when a direction is claimed, and the empirical FDR
  of direction claims in a mixed family under H0 and H1. Withholding
  rejections after BH is a post-selection rule: the BH guarantee is not
  claimed for it, only the simulated FDR is reported.

usage:
    python validation/longitudinal_safeguards.py --seed 20261127 --reps 300 --out docs/longitudinal_validation
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from genomics import longitudinal as L  # noqa: E402
from longitudinal_simulation import simulate  # noqa: E402

RULES = ["E0", "E1", "E2", "E3"]


def staggered(rng, sites=4, slope=0.0, rho=0.01, rounds=2, span=180, baseline=-1.5, site_sd=0.5):
    """Each site sampled once per round, on its own day (rounds are staggered across sites)."""

    rows = []
    round_starts = np.linspace(0, span, rounds, endpoint=False)
    width = span / rounds
    for site in range(sites):
        a = baseline + rng.normal(0, site_sd)
        for start in round_starts:
            day = float(start + rng.uniform(0, width * 0.8))
            n = int(rng.integers(200, 3000))
            p = 1 / (1 + np.exp(-(a + slope * day / 30)))
            p = rng.beta(p * (1 / rho - 1), (1 - p) * (1 / rho - 1))
            rows.append({"Location_Name": f"S{site}", "Days": day, "Usable_Depth": n,
                         "Alt_Reads": int(rng.binomial(n, p))})
    frame = pd.DataFrame(rows)
    frame["Days"] = frame["Days"] - frame["Days"].min()
    return frame


def unequal(rng, slope=0.0):
    """Sites with 6, 4, 3, 2 and 1 dates (irregular, unequal designs)."""

    parts = []
    for site, dates in enumerate([6, 4, 3, 2, 1]):
        part = simulate(rng, sites=1, dates=dates, slope=slope)
        part["Location_Name"] = f"U{site}"
        parts.append(part)
    frame = pd.concat(parts, ignore_index=True)
    frame["Days"] = frame["Days"] - frame["Days"].min()
    return frame


def same_day_specimens(rng, slope=0.0, sites=3, dates=3, specimens=2, rho=0.01, span=180):
    """Sites x dates with several specimens per date: they share that date's frequency, with their own reads.

    The date counts once for eligibility; the specimens are separate biological observations of one
    sampling event, so their shared date-level variation tests whether the model treats them as
    more independent information than they are.
    """

    rows = []
    for site in range(sites):
        a = -1.5 + rng.normal(0, 0.5)
        for day in np.sort(rng.choice(np.arange(span), dates, replace=False)):
            p = 1 / (1 + np.exp(-(a + slope * day / 30)))
            p = rng.beta(p * (1 / rho - 1), (1 - p) * (1 / rho - 1))
            for _ in range(specimens):
                n = int(rng.integers(200, 3000))
                rows.append({"Location_Name": f"S{site}", "Days": float(day), "Usable_Depth": n,
                             "Alt_Reads": int(rng.binomial(n, p))})
    frame = pd.DataFrame(rows)
    frame["Days"] = frame["Days"] - frame["Days"].min()
    return frame


def missing_sites(rng, slope=0.0):
    """Six sites x 6 dates, then two whole sites and 30% of the remaining dates lost."""

    frame = simulate(rng, sites=6, dates=6, slope=slope, missing=0.30)
    return frame[~frame["Location_Name"].isin(["S0", "S1"])].reset_index(drop=True)


DESIGNS = {
    # name: (generator, keyword arguments, true mean slope, design kind)
    "staggered_two_rounds_4_sites": (staggered, {"sites": 4}, 0.0, "two_rounds"),
    "staggered_two_rounds_6_sites": (staggered, {"sites": 6}, 0.0, "two_rounds"),
    "staggered_two_rounds_6_sites_change": (staggered, {"sites": 6, "slope": 0.30}, 0.30, "two_rounds"),
    "standard_6x8_null": (simulate, {}, 0.0, "genuine"),
    "standard_6x8_change": (simulate, {"slope": 0.30}, 0.30, "genuine"),
    "single_site_4_dates": (simulate, {"sites": 1, "dates": 4, "slope": 0.30}, 0.30, "genuine"),
    "three_rounds_4_sites_null": (staggered, {"sites": 4, "rounds": 3}, 0.0, "genuine"),
    "three_rounds_4_sites_change": (staggered, {"sites": 4, "rounds": 3, "slope": 0.30}, 0.30, "genuine"),
    "unequal_dates_null": (unequal, {}, 0.0, "genuine"),
    "unequal_dates_change": (unequal, {"slope": 0.30}, 0.30, "genuine"),
    "irregular_lognormal_depth_null": (simulate, {"lognormal_depth": True, "dates": 10}, 0.0, "genuine"),
    "same_day_specimens_null": (same_day_specimens, {}, 0.0, "other"),
    "same_day_specimens_6x4_null": (same_day_specimens, {"sites": 6, "dates": 4}, 0.0, "other"),
    "missing_sites_and_dates_change": (missing_sites, {"slope": 0.30}, 0.30, "other"),
}


def site_dates(frame):
    return frame.groupby("Location_Name")["Days"].nunique()


def eligible(frame, fit):
    """Eligibility of one simulated mutation under each candidate rule (E0 = the model's own checks)."""

    dates = site_dates(frame)
    base = bool(fit["fitted"])  # E0: the count model's own date and residual-df checks
    steps = int((dates[dates >= 2] - 1).sum())
    return {"E0": base,
            "E1": base and (dates >= 4).any(),
            "E2": base and steps >= 3,
            "E3": base and ((dates >= 4).any() or (dates >= 3).sum() >= 2)}


def sampling_events(frame):
    """One observation per site and date (reads added), as the application models them."""

    return frame.groupby(["Location_Name", "Days"], as_index=False)[["Alt_Reads", "Usable_Depth"]].sum()


def question_one(rng, reps):
    rows = []
    for name, (generator, options, truth, kind) in DESIGNS.items():
        for rep in range(reps):
            frame = sampling_events(generator(rng, **options))
            fit = L.fit_count_trend(frame, "Location_Name", minimum_rule=False)
            row = {"design": name, "kind": kind, "rep": rep, "truth": truth, **eligible(frame, fit)}
            if fit["fitted"]:
                row.update(p=fit["p_value"], covered=fit["slope_low"] <= truth <= fit["slope_high"])
            rows.append(row)
    return pd.DataFrame(rows)


def summarize_one(table):
    out = {}
    for name, frame in table.groupby("design", sort=False):
        item = {"kind": frame["kind"].iloc[0], "truth": float(frame["truth"].iloc[0])}
        for rule in RULES:
            chosen = frame[frame[rule]]
            item[f"{rule}_eligible"] = float(frame[rule].mean())
            if len(chosen):
                rejected = chosen["p"] < 0.05
                item[f"{rule}_raw_p_below_05"] = float(rejected.mean())
                item[f"{rule}_coverage"] = float(chosen["covered"].mean())
        out[name] = item
    return out


def judge_one(summary):
    verdicts = {}
    for rule in RULES:
        two = [v[f"{rule}_eligible"] for v in summary.values() if v["kind"] == "two_rounds"]
        keep = [summary[name][f"{rule}_eligible"] for name in
                ["standard_6x8_null", "standard_6x8_change", "single_site_4_dates", "three_rounds_4_sites_null",
                 "three_rounds_4_sites_change", "unequal_dates_null", "unequal_dates_change"]]
        nulls = [v.get(f"{rule}_raw_p_below_05") for v in summary.values()
                 if v["kind"] == "genuine" and v["truth"] == 0 and v.get(f"{rule}_raw_p_below_05") is not None]
        cover = [v.get(f"{rule}_coverage") for v in summary.values()
                 if v["kind"] == "genuine" and v["truth"] != 0 and v.get(f"{rule}_coverage") is not None]
        same_day = [v for name, v in summary.items() if name.startswith("same_day")]
        same_ok = all(v.get(f"{rule}_raw_p_below_05", 0) <= 0.075 and v.get(f"{rule}_coverage", 1) >= 0.90
                      for v in same_day)
        verdicts[rule] = {"Q1a_two_rounds_never_eligible": max(two) == 0.0,
                          "Q1b_genuine_designs_eligible": min(keep) >= 0.95,
                          "Q1c_null_rate_ok": all(value <= 0.075 for value in nulls),
                          "Q1c_coverage_ok": all(value >= 0.90 for value in cover),
                          "Q1d_same_day_specimens_ok": same_ok,
                          "worst_two_round_eligibility": max(two), "lowest_genuine_eligibility": min(keep)}
        verdicts[rule]["meets_all"] = all(value for key, value in verdicts[rule].items() if key.startswith("Q1"))
    return verdicts


HETEROGENEITY = {
    # name: (simulate options, true mean slope)
    "heterogeneous_null": ({"slope": 0.0, "slope_sd": 0.25, "sites": 8}, 0.0),
    "heterogeneous_increase": ({"slope": 0.20, "slope_sd": 0.20, "sites": 8}, 0.20),
    "homogeneous_increase": ({"slope": 0.30}, 0.30),
    "homogeneous_decrease": ({"slope": -0.30}, -0.30),
    "homogeneous_null": ({}, 0.0),
}


def claims(fit, heterogeneity, p_threshold=0.05):
    """(H0 claim, H1 claim) for one test at a fixed threshold (single test: raw p)."""

    if not fit["fitted"] or pd.isna(fit.get("p_value")):
        return False, False
    h0 = fit["p_value"] < p_threshold
    differs = heterogeneity.get("fitted") and heterogeneity["p_value"] < 0.05
    return h0, h0 and not differs


def question_two(rng, reps):
    rows = []
    for name, (options, truth) in HETEROGENEITY.items():
        for rep in range(reps):
            frame = simulate(rng, **options)
            fit = L.fit_count_trend(frame, "Location_Name")
            het = L.slope_heterogeneity(frame, "Location_Name")
            h0, h1 = claims(fit, het)
            row = {"scenario": name, "rep": rep, "truth": truth, "H0_claim": h0, "H1_claim": h1,
                   "het_p": het.get("p_value", np.nan)}
            if fit["fitted"]:
                row["covered"] = fit["slope_low"] <= truth <= fit["slope_high"]
                row["direction_right"] = np.sign(fit["slope"]) == np.sign(truth) if truth else False
            rows.append(row)
    return pd.DataFrame(rows)


def summarize_two(table):
    out = {}
    for name, frame in table.groupby("scenario", sort=False):
        item = {"truth": float(frame["truth"].iloc[0]),
                "heterogeneity_detected": float((frame["het_p"] < 0.05).mean()),
                "H0_claim_rate": float(frame["H0_claim"].mean()), "H1_claim_rate": float(frame["H1_claim"].mean()),
                "coverage_all": float(frame["covered"].mean())}
        for rule in ["H0", "H1"]:
            claimed = frame[frame[f"{rule}_claim"]]
            item[f"{rule}_coverage_when_claimed"] = float(claimed["covered"].mean()) if len(claimed) else None
        out[name] = item
    return out


def mixed_family(rng, reps, changed=20, heterogeneous_null=20, null=160):
    """Empirical FDR of direction claims (BH over every fitted test) under H0 and H1."""

    result = {"H0": [], "H1": [], "H0_discoveries": [], "H1_discoveries": []}
    for _ in range(reps):
        truths, p_values, differs = [], [], []
        plan = ([("change", {"slope": 0.40})] * changed
                + [("het_null", {"slope": 0.0, "slope_sd": 0.25, "sites": 8})] * heterogeneous_null
                + [("null", {})] * null)
        for kind, options in plan:
            frame = simulate(rng, **options)
            fit = L.fit_count_trend(frame, "Location_Name")
            het = L.slope_heterogeneity(frame, "Location_Name")
            truths.append(options.get("slope", 0.0))
            p_values.append(fit.get("p_value", np.nan) if fit["fitted"] else np.nan)
            differs.append(bool(het.get("fitted")) and het["p_value"] < 0.05)
        q = np.nan_to_num(L.benjamini_hochberg(p_values), nan=1.0)
        truths, differs = np.array(truths), np.array(differs)
        for rule, found in (("H0", q < L.FDR_LEVEL), ("H1", (q < L.FDR_LEVEL) & ~differs)):
            false = int((found & (truths == 0)).sum())
            result[rule].append(false / max(1, int(found.sum())))
            result[f"{rule}_discoveries"].append(int(found.sum()))
    return {"family_reps": reps, "family_tests": changed + heterogeneous_null + null,
            "family_true_changes": changed, "family_heterogeneous_nulls": heterogeneous_null,
            "H0_empirical_fdr": float(np.mean(result["H0"])), "H1_empirical_fdr": float(np.mean(result["H1"])),
            "H0_mean_discoveries": float(np.mean(result["H0_discoveries"])),
            "H1_mean_discoveries": float(np.mean(result["H1_discoveries"]))}


def judge_two(summary):
    het, inc, dec = summary["heterogeneous_null"], summary["homogeneous_increase"], summary["homogeneous_decrease"]
    lower = het["H1_claim_rate"] < het["H0_claim_rate"]
    loss = max(inc["H0_claim_rate"] - inc["H1_claim_rate"], dec["H0_claim_rate"] - dec["H1_claim_rate"])
    return {"Q2a_heterogeneous_null_claims_lower": lower, "Q2b_power_loss": loss, "Q2b_power_loss_ok": loss <= 0.10,
            "adopt_H1": lower and loss <= 0.10}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--reps", type=int, default=100)
    parser.add_argument("--family-reps", type=int, default=None)
    parser.add_argument("--out", type=Path, default=None)
    options = parser.parse_args()
    rng = np.random.default_rng(options.seed)
    start = time.perf_counter()
    one = question_one(rng, options.reps)
    two = question_two(rng, options.reps)
    family = mixed_family(rng, options.family_reps or max(10, options.reps // 10))
    report = {"seed": options.seed, "reps": options.reps,
              "question_1": summarize_one(one), "question_1_verdicts": judge_one(summarize_one(one)),
              "question_2": summarize_two(two), "question_2_verdict": judge_two(summarize_two(two)),
              "question_2_family": family, "seconds": round(time.perf_counter() - start, 1)}
    text = json.dumps(report, indent=2, default=float)
    print(text)
    if options.out:
        options.out.mkdir(parents=True, exist_ok=True)
        (options.out / f"safeguards_seed{options.seed}.json").write_text(text, encoding="utf-8")
        one.to_csv(options.out / f"safeguards_eligibility_seed{options.seed}.csv", index=False)
        two.to_csv(options.out / f"safeguards_heterogeneity_seed{options.seed}.csv", index=False)


if __name__ == "__main__":
    main()
