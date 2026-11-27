"""Simulation benchmark for the longitudinal models (genomics/longitudinal.py).

The criteria below were written BEFORE the final benchmark was run and are
not changed afterwards. Development checks used seeds 1-99; the final
benchmark uses --seed 20261126 (a different stream). Every scenario draws
beta-binomial read counts (extra-binomial variation rho), irregular real
dates, and unequal depth, so the models are tested on data they do not
assume exactly.

usage:
    python validation/longitudinal_simulation.py --seed 20261126 --reps 300 --out docs/longitudinal_validation
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from genomics import longitudinal as L  # noqa: E402

CRITERIA = {
    "C1_null_false_positive_rate_max": 0.075,  # raw p < 0.05, count model, null scenarios
    "C2_coverage_range": (0.90, 0.98),  # 95% CI of the count-model slope
    "C3_abs_bias_max": 0.03,  # log-odds per 30 days (10% of the 0.30 effect)
    "C4_power_min": 0.80,  # slope +/-0.30 per 30 days, raw p < 0.05
    "C5_mixed_coverage_range": (0.88, 0.98), "C5_mixed_abs_bias_max": 0.04, "C5_mixed_fit_rate_min": 0.95,
    "C6_composition_false_positive_rate_max": 0.075,
    "C7_bh_fdr_max": 0.08,
    "C8_fit_rate_min": 0.95,
    "C9_median_fit_ms_max": 50.0,
}


def simulate(rng, sites=6, dates=8, span=180, slope=0.0, slope_sd=0.0, baseline=-1.5, site_sd=0.5, rho=0.01,
             depth=(200, 3000), lognormal_depth=False, missing=0.0, composition=False):
    rows = []
    for site in range(sites):
        a = baseline + rng.normal(0, site_sd)
        if composition:  # site 0 high baseline sampled early only; site 1 low baseline sampled late only
            a = baseline + (1.5 if site == 0 else -1.5 if site == 1 else rng.normal(0, site_sd))
        b = slope + rng.normal(0, slope_sd)
        window = (0, span / 2) if composition and site == 0 else (span / 2, span) if composition and site == 1 \
            else (0, span)
        days = np.sort(rng.choice(np.arange(int(window[0]), int(window[1])), dates, replace=False))
        for day in days:
            if rng.random() < missing:
                continue  # unknown coverage: no value at all (never 0)
            n = int(np.exp(rng.uniform(np.log(20), np.log(20000)))) if lognormal_depth \
                else int(rng.integers(depth[0], depth[1]))
            p = 1 / (1 + np.exp(-(a + b * day / 30)))
            p = rng.beta(p * (1 / rho - 1), (1 - p) * (1 / rho - 1)) if rho > 0 else p
            rows.append({"Location_Name": f"S{site}", "Days": float(day), "Usable_Depth": n,
                         "Alt_Reads": int(rng.binomial(n, p))})
    frame = pd.DataFrame(rows)
    frame["Days"] = frame["Days"] - frame["Days"].min()
    return frame


SCENARIOS = {
    "S1_no_change": {},
    "S2_increasing": {"slope": 0.30},
    "S3_decreasing": {"slope": -0.30},
    "S4_site_trajectories": {"slope": 0.20, "slope_sd": 0.20, "sites": 8},
    "S5_irregular_unequal_depth": {"slope": 0.30, "lognormal_depth": True, "dates": 10},
    "S5n_irregular_unequal_depth_null": {"lognormal_depth": True, "dates": 10},
    "S6_missing_coverage": {"slope": 0.30, "missing": 0.30, "dates": 10},
    "S6n_missing_coverage_null": {"missing": 0.30, "dates": 10},
    "S7_sampling_composition_null": {"composition": True},
    "S8_sparse_single_site": {"sites": 1, "dates": 4, "slope": 0.30},
}
NULL = {"S1_no_change", "S5n_irregular_unequal_depth_null", "S6n_missing_coverage_null",
        "S7_sampling_composition_null"}


def naive_slope_p(frame):
    """Contrast only: one baseline for all sites (ignores which sites were sampled)."""

    pooled = frame.assign(Location_Name="all")
    fit = L.fit_count_trend(pooled, "Location_Name")
    return fit.get("p_value", np.nan)


def run_scenario(name, options, reps, rng):
    truth = options.get("slope", 0.0)
    rows = []
    for rep in range(reps):
        frame = simulate(rng, **options)
        start = time.perf_counter()
        fit = L.fit_count_trend(frame, "Location_Name")
        elapsed = 1000 * (time.perf_counter() - start)
        row = {"scenario": name, "rep": rep, "truth": truth, "fitted": fit["fitted"], "reason": fit.get("reason", ""),
               "ms": elapsed}
        if fit["fitted"]:
            row.update(slope=fit["slope"], low=fit["slope_low"], high=fit["slope_high"], p=fit["p_value"],
                       dispersion=fit["rho"])
        if name == "S7_sampling_composition_null":
            row["naive_p"] = naive_slope_p(frame)
        if name == "S4_site_trajectories" and rep < max(1, reps * 2 // 3):
            mixed = L.fit_growth_curve(frame, "Location_Name")
            row.update(mixed_fitted=mixed["fitted"], mixed_random_slope=mixed.get("random_slope"),
                       mixed_slope=mixed.get("slope"), mixed_low=mixed.get("slope_low"),
                       mixed_high=mixed.get("slope_high"))
        rows.append(row)
    return pd.DataFrame(rows)


def bh_family(rng, reps, tests=200, changed=20):
    """FDR of Benjamini-Hochberg in a family of mutation slope tests (most with no change)."""

    fdrs, discoveries = [], []
    for _ in range(reps):
        truths = np.r_[np.full(changed, 0.4), np.zeros(tests - changed)]
        p_values = []
        for slope in truths:
            fit = L.fit_count_trend(simulate(rng, slope=slope), "Location_Name")
            p_values.append(fit.get("p_value", np.nan) if fit["fitted"] else np.nan)
        q = L.benjamini_hochberg(p_values)
        found = np.nan_to_num(q, nan=1.0) < L.FDR_LEVEL
        false = int((found & (truths == 0)).sum())
        fdrs.append(false / max(1, found.sum()))
        discoveries.append(int(found.sum()))
    return {"bh_reps": reps, "bh_tests": tests, "bh_changed": changed, "bh_empirical_fdr": float(np.mean(fdrs)),
            "bh_mean_discoveries": float(np.mean(discoveries))}


def summarize(results):
    out = {}
    for name, frame in results.groupby("scenario"):
        fitted = frame[frame["fitted"]]
        summary = {"reps": len(frame), "fit_rate": float(frame["fitted"].mean())}
        if len(fitted):
            truth = fitted["truth"].iloc[0]
            summary.update({
                "mean_slope": float(fitted["slope"].mean()), "bias": float(fitted["slope"].mean() - truth),
                "coverage": float(((fitted["low"] <= truth) & (fitted["high"] >= truth)).mean()),
                "reject_rate_raw_p05": float((fitted["p"] < 0.05).mean()),
                "median_rho": float(fitted["dispersion"].median()),
                "median_fit_ms": float(frame["ms"].median()),
            })
        if "naive_p" in frame:
            summary["naive_single_baseline_reject_rate"] = float((frame["naive_p"] < 0.05).mean())
        if "mixed_fitted" in frame:
            mixed = frame[frame["mixed_fitted"].eq(True)]
            truth = frame["truth"].iloc[0]
            summary.update({
                "mixed_reps": int(frame["mixed_fitted"].notna().sum()),
                "mixed_fit_rate": float(frame["mixed_fitted"].dropna().astype(bool).mean()),
                "mixed_random_slope_share": float(mixed["mixed_random_slope"].astype(bool).mean()) if len(mixed)
                else 0.0,
                "mixed_bias": float(mixed["mixed_slope"].mean() - truth) if len(mixed) else np.nan,
                "mixed_coverage": float(((mixed["mixed_low"] <= truth) & (mixed["mixed_high"] >= truth)).mean())
                if len(mixed) else np.nan,
            })
        if not frame["fitted"].all():
            summary["reasons"] = frame.loc[~frame["fitted"], "reason"].str[:60].value_counts().to_dict()
        out[name] = summary
    return out


def judge(summary, family):
    c = CRITERIA
    checks = []

    def add(code, text, ok, value):
        checks.append({"criterion": code, "description": text, "passed": bool(ok), "value": value})

    for name in sorted(NULL - {"S7_sampling_composition_null"}):
        add("C1", f"{name}: false-positive rate <= {c['C1_null_false_positive_rate_max']}",
            summary[name]["reject_rate_raw_p05"] <= c["C1_null_false_positive_rate_max"],
            summary[name]["reject_rate_raw_p05"])
    for name in ["S1_no_change", "S2_increasing", "S3_decreasing", "S5_irregular_unequal_depth",
                 "S6_missing_coverage"]:
        low, high = c["C2_coverage_range"]
        add("C2", f"{name}: 95% CI coverage in [{low}, {high}]", low <= summary[name]["coverage"] <= high,
            summary[name]["coverage"])
    for name in ["S2_increasing", "S3_decreasing", "S5_irregular_unequal_depth", "S6_missing_coverage"]:
        add("C3", f"{name}: |bias| <= {c['C3_abs_bias_max']}", abs(summary[name]["bias"]) <= c["C3_abs_bias_max"],
            summary[name]["bias"])
    for name in ["S2_increasing", "S3_decreasing"]:
        add("C4", f"{name}: power >= {c['C4_power_min']}", summary[name]["reject_rate_raw_p05"] >= c["C4_power_min"],
            summary[name]["reject_rate_raw_p05"])
    s4 = summary["S4_site_trajectories"]
    low, high = c["C5_mixed_coverage_range"]
    add("C5", f"S4 mixed model: fixed-slope coverage in [{low}, {high}]", low <= s4["mixed_coverage"] <= high,
        s4["mixed_coverage"])
    add("C5", f"S4 mixed model: |bias| <= {c['C5_mixed_abs_bias_max']}",
        abs(s4["mixed_bias"]) <= c["C5_mixed_abs_bias_max"], s4["mixed_bias"])
    add("C5", f"S4 mixed model: fit rate >= {c['C5_mixed_fit_rate_min']}",
        s4["mixed_fit_rate"] >= c["C5_mixed_fit_rate_min"], s4["mixed_fit_rate"])
    s7 = summary["S7_sampling_composition_null"]
    add("C6", f"S7 composition change: false-positive rate <= {c['C6_composition_false_positive_rate_max']}",
        s7["reject_rate_raw_p05"] <= c["C6_composition_false_positive_rate_max"], s7["reject_rate_raw_p05"])
    add("C7", f"Benjamini-Hochberg empirical FDR <= {c['C7_bh_fdr_max']}",
        family["bh_empirical_fdr"] <= c["C7_bh_fdr_max"], family["bh_empirical_fdr"])
    for name in sorted(set(summary) - {"S8_sparse_single_site"}):
        add("C8", f"{name}: count model fit rate >= {c['C8_fit_rate_min']}",
            summary[name]["fit_rate"] >= c["C8_fit_rate_min"], summary[name]["fit_rate"])
    add("C9", f"median count-model fit time <= {c['C9_median_fit_ms_max']} ms",
        np.median([item["median_fit_ms"] for item in summary.values() if "median_fit_ms" in item])
        <= c["C9_median_fit_ms_max"],
        float(np.median([item["median_fit_ms"] for item in summary.values() if "median_fit_ms" in item])))
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=20261126)
    parser.add_argument("--reps", type=int, default=300)
    parser.add_argument("--bh-reps", type=int, default=20)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)
    started = time.perf_counter()
    results = pd.concat([run_scenario(name, options, args.reps, rng) for name, options in SCENARIOS.items()],
                        ignore_index=True)
    summary = summarize(results)
    family = bh_family(rng, args.bh_reps)
    checks = judge(summary, family)
    report = {"seed": args.seed, "reps": args.reps, "criteria": CRITERIA, "scenarios": SCENARIOS,
              "summary": summary, "bh_family": family, "checks": checks,
              "all_passed": all(item["passed"] for item in checks),
              "runtime_seconds": round(time.perf_counter() - started, 1)}
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        results.to_csv(args.out / "simulation_replicates.csv", index=False)
        (args.out / "simulation_summary.json").write_text(json.dumps(report, indent=1, default=float),
                                                         encoding="utf-8")
    for item in checks:
        print(("PASS " if item["passed"] else "FAIL ") + item["criterion"] + " " + item["description"]
              + f" (value {item['value']:.4f})")
    print("ALL PASSED" if report["all_passed"] else "SOME CRITERIA FAILED", f"in {report['runtime_seconds']} s")


if __name__ == "__main__":
    main()
