"""Final system audit runner for the Integrated Genomic Surveillance application.

It coordinates the existing automated tests with independent checks: scientific
reference calculations, a traced SYNTHETIC dataset with known answers, website
scenarios through the real Flask routes, export checks, security checks, and
resource measurements. Every check is recorded as PASS, FAIL, WARN or
UNAVAILABLE. UNAVAILABLE is never counted as a pass.

    python validation/final_system_audit.py --help
    python validation/final_system_audit.py --quick
    python validation/final_system_audit.py --full

Exit status: 0 when every mandatory check passed; 1 when a mandatory check
failed; 2 when none failed but a mandatory check could not run (for example
MAFFT is missing).

Optional real datasets are read from environment variables (never from Git):
FONTENELE_MMC2, AUDIT_SARS2_REFERENCE, AUDIT_SARS2_GENBANK, AUDIT_H5N1_FASTA,
AUDIT_H5N1_METADATA, CRITS_CHRISTOPH_DIR, SCHUMANN_DIR, ANNOTATION_MPOX_GENBANK.

No paid request can be made: AI enrichment is forced off, the API key is
blanked in this process before the application is imported, and any attempt
to construct an Anthropic client raises and is recorded as a failure.
"""

import argparse
import contextlib
import csv
import io
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATION = ROOT / "validation"
for folder in (ROOT, VALIDATION, ROOT / "tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

# Before any application import: no paid requests, no key in this process, no geocoding.
os.environ["AI_ENRICHMENT_ENABLED"] = "false"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["GEONAMES_USERNAME"] = ""
os.environ.setdefault("MPLBACKEND", "Agg")

PASS, FAIL, WARN, UNAVAILABLE = "PASS", "FAIL", "WARN", "UNAVAILABLE"
GROUPS = ["environment", "tests", "scientific", "integration", "web", "security", "performance", "real_data"]
SECRET_PATTERN = re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}")
HISTORICAL_FONTENELE = {"samples": 52, "source_snvs": 7973, "qc_retained": 7961,
                        "uncertainty_observations": 7970, "distinct_annotated_snvs": 5677,
                        "mutation_site_series": 474}


class Audit:
    """Collects check records and writes the summaries."""

    def __init__(self, out_dir, config):
        self.out = Path(out_dir)
        self.out.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.checks = []
        self.tests = []
        self.performance = []
        self.scientific = []
        self.log_lines = []
        self.paid_attempts = []

    def log(self, text):
        line = f"[{datetime.now().strftime('%H:%M:%S')}] {text}"
        self.log_lines.append(line)
        print(line, flush=True)

    def record(self, group, check_id, name, status, mandatory=True, expected="", actual="", detail="",
               seconds=None):
        item = {"Group": group, "Check_ID": check_id, "Name": name, "Status": status,
                "Mandatory": mandatory, "Expected": str(expected)[:500], "Actual": str(actual)[:500],
                "Detail": str(detail)[:1500], "Seconds": "" if seconds is None else round(seconds, 2)}
        self.checks.append(item)
        self.log(f"{status:<11} {check_id} {name}" + (f" — {detail[:160]}" if status != PASS and detail else ""))
        return item

    def compare(self, group, check_id, name, expected, actual, tolerance=0.0, mandatory=True, detail=""):
        """Numeric or exact comparison, also kept in scientific_comparison.csv."""

        try:
            ok = (abs(float(expected) - float(actual)) <= tolerance
                  if isinstance(expected, (int, float)) and not isinstance(expected, bool) else expected == actual)
        except (TypeError, ValueError):
            ok = False
        if isinstance(expected, float) and isinstance(actual, float) and math.isnan(expected) and math.isnan(actual):
            ok = True
        self.scientific.append({"Group": group, "Check_ID": check_id, "Quantity": name, "Expected": expected,
                                "Actual": actual, "Tolerance": tolerance, "Status": PASS if ok else FAIL})
        return self.record(group, check_id, name, PASS if ok else FAIL, mandatory, expected, actual, detail)

    def guarded(self, group, check_id, name, function, mandatory=True):
        """Run a check function; an exception is a FAIL with its traceback in the log."""

        started = time.perf_counter()
        try:
            function()
        except Unavailable as missing:
            self.record(group, check_id, name, UNAVAILABLE, mandatory, detail=str(missing),
                        seconds=time.perf_counter() - started)
        except Exception as error:  # noqa: BLE001 - every failure must be reported, not raised
            self.log_lines.append(traceback.format_exc())
            self.record(group, check_id, name, FAIL, mandatory, detail=f"{type(error).__name__}: {error}",
                        seconds=time.perf_counter() - started)

    def write(self, started):
        def table(name, rows):
            if not rows:
                (self.out / name).write_text("", encoding="utf-8")
                return
            columns = list(dict.fromkeys(key for row in rows for key in row))
            with open(self.out / name, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)

        table("integration_results.csv", [c for c in self.checks if c["Group"] in ("integration", "web")])
        table("all_checks.csv", self.checks)
        table("test_results.csv", self.tests)
        table("scientific_comparison.csv", self.scientific)
        table("performance_results.csv", self.performance)
        counts = {status: sum(c["Status"] == status for c in self.checks) for status in (PASS, FAIL, WARN, UNAVAILABLE)}
        mandatory_fail = [c["Check_ID"] for c in self.checks if c["Mandatory"] and c["Status"] == FAIL]
        mandatory_missing = [c["Check_ID"] for c in self.checks if c["Mandatory"] and c["Status"] == UNAVAILABLE]
        test_counts = {}
        for row in self.tests:
            test_counts[row["Outcome"]] = test_counts.get(row["Outcome"], 0) + 1
        summary = {
            "audit_started_utc": started.isoformat(timespec="seconds"),
            "audit_finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "configuration": self.config,
            "environment": environment(),
            "check_counts": counts,
            "mandatory_failures": mandatory_fail,
            "mandatory_unavailable": mandatory_missing,
            "test_counts": test_counts,
            "skipped_tests": [{"Test": r["Test"], "Reason": r["Detail"]} for r in self.tests if r["Outcome"] == "skipped"],
            "paid_request_attempts": len(self.paid_attempts),
            "output_files": sorted(p.name for p in self.out.iterdir() if p.is_file()),
            "exit_status": 1 if mandatory_fail else (2 if mandatory_missing else 0),
        }
        (self.out / "audit_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        (self.out / "audit_log.txt").write_text("\n".join(self.log_lines) + "\n", encoding="utf-8")
        leaks = [p.name for p in self.out.iterdir() if p.is_file()
                 and SECRET_PATTERN.search(p.read_text(encoding="utf-8", errors="ignore"))]
        if leaks:  # the summary itself must never carry a credential
            summary["exit_status"] = 1
            summary["credential_pattern_in_outputs"] = leaks
            (self.out / "audit_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        return summary


class Unavailable(Exception):
    """A prerequisite (tool, dataset, library) is missing: recorded as UNAVAILABLE, never as PASS."""


# ---------------------------------------------------------------- environment


def mafft_version():
    path = shutil.which("mafft")
    if not path:
        return None, None
    try:
        output = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=60)
        text = (output.stdout + output.stderr).strip().splitlines()
        return path, next((line for line in reversed(text) if line.strip().startswith("v")), text[-1] if text else "")
    except (OSError, subprocess.SubprocessError) as error:
        return path, f"not runnable: {error}"


def git_value(*arguments):
    try:
        return subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def environment():
    import importlib.metadata as metadata

    versions = {}
    for name in ("flask", "pandas", "numpy", "scipy", "statsmodels", "patsy", "openpyxl", "biopython",
                 "matplotlib", "requests", "gunicorn", "anthropic"):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    path, version = mafft_version()
    return {"git_commit": git_value("rev-parse", "HEAD"), "git_branch": git_value("branch", "--show-current"),
            "git_dirty_files": len([line for line in git_value("status", "--porcelain").splitlines() if line]),
            "python": sys.version.split()[0], "python_executable": sys.executable,
            "os": f"{platform.system()} {platform.release()} {platform.version()}",
            "packages": versions, "mafft_path": path, "mafft_version": version,
            "datasets": {name: bool(os.environ.get(name)) and Path(os.environ[name]).exists()
                         for name in ("FONTENELE_MMC2", "AUDIT_SARS2_REFERENCE", "AUDIT_SARS2_GENBANK",
                                      "AUDIT_H5N1_FASTA", "AUDIT_H5N1_METADATA", "CRITS_CHRISTOPH_DIR",
                                      "SCHUMANN_DIR", "ANNOTATION_MPOX_GENBANK")}}


def install_paid_request_guard(audit):
    """Make any Anthropic client construction raise and be recorded."""

    try:
        import anthropic
    except ImportError:
        return

    def refuse(*_args, **_kwargs):
        audit.paid_attempts.append(traceback.format_stack(limit=8))
        raise RuntimeError("Audit guard: an Anthropic client was constructed")

    anthropic.Anthropic.__init__ = refuse
    if hasattr(anthropic, "AsyncAnthropic"):
        anthropic.AsyncAnthropic.__init__ = refuse


def check_environment(audit):
    env = environment()
    audit.record("environment", "E1", "Python 3.11 interpreter", PASS if env["python"].startswith("3.11") else WARN,
                 False, "3.11.x (Dockerfile python:3.11)", env["python"])
    missing = [name for name in ("flask", "pandas", "numpy", "scipy", "statsmodels", "openpyxl", "biopython",
                                 "matplotlib") if not env["packages"].get(name)]
    audit.record("environment", "E2", "Required packages installed", FAIL if missing else PASS, True,
                 "all of requirements.txt", "missing: " + ", ".join(missing) if missing else "all present")
    audit.record("environment", "E3", "MAFFT available", PASS if env["mafft_path"] else UNAVAILABLE, True,
                 "mafft on PATH", f"{env['mafft_path']} {env['mafft_version']}")
    config_text = (ROOT / "literature" / "config.py").read_text(encoding="utf-8")
    audit.record("environment", "E4", "AI enrichment forced off in the audit process",
                 PASS if os.environ.get("AI_ENRICHMENT_ENABLED") == "false" and not os.environ.get("ANTHROPIC_API_KEY")
                 and "key not in os.environ" in config_text else FAIL, True,
                 "disabled; key blank so a local .env cannot supply it", "disabled")


# ---------------------------------------------------------------- tests


def run_unittests(audit, pattern, label):
    """Run unittest discovery in a child process and keep one row per test."""

    result_file = audit.out / f"_tests_{label}.json"
    command = [sys.executable, str(Path(__file__).resolve()), "--_collect-tests", str(result_file), "--_pattern", pattern]
    started = time.perf_counter()
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=3600,
                               env={**os.environ})
    seconds = time.perf_counter() - started
    (audit.out / f"_tests_{label}_stdout.txt").write_text(completed.stdout[-200000:] + completed.stderr[-200000:],
                                                           encoding="utf-8", errors="replace")
    if not result_file.exists():
        audit.record("tests", f"T-{label}", f"unittest discovery ({pattern})", FAIL, True,
                     detail=f"runner crashed: {completed.stderr[-400:]}", seconds=seconds)
        return
    rows = json.loads(result_file.read_text(encoding="utf-8"))
    result_file.unlink()
    audit.tests.extend(rows)
    failed = [r["Test"] for r in rows if r["Outcome"] in ("failure", "error", "unexpected success")]
    skipped = sum(r["Outcome"] == "skipped" for r in rows)
    audit.record("tests", f"T-{label}", f"unittest discovery ({pattern})", FAIL if failed else PASS, True,
                 "no failures or errors", f"{len(rows)} run, {len(failed)} failed, {skipped} skipped",
                 detail="; ".join(failed[:20]), seconds=seconds)


def collect_tests(result_file, pattern):
    """Child-process entry: discover tests in tests/ and write per-test outcomes as JSON."""

    import unittest

    rows = []

    class Recorder(unittest.TextTestResult):
        def _add(self, test, outcome, detail=""):
            rows.append({"Test": test.id(), "Outcome": outcome, "Detail": str(detail)[:600],
                         "Seconds": round(time.perf_counter() - self._started, 3)})

        def startTest(self, test):
            self._started = time.perf_counter()
            super().startTest(test)

        def addSuccess(self, test):
            super().addSuccess(test)
            self._add(test, "passed")

        def addFailure(self, test, err):
            super().addFailure(test, err)
            self._add(test, "failure", self._exc_info_to_string(err, test)[-600:])

        def addError(self, test, err):
            super().addError(test, err)
            self._add(test, "error", self._exc_info_to_string(err, test)[-600:])

        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            self._add(test, "skipped", reason)

        def addExpectedFailure(self, test, err):
            super().addExpectedFailure(test, err)
            self._add(test, "expected failure")

        def addUnexpectedSuccess(self, test):
            super().addUnexpectedSuccess(test)
            self._add(test, "unexpected success")

    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern=pattern, top_level_dir=str(ROOT / "tests"))
    stream = io.StringIO()
    unittest.TextTestRunner(stream=stream, resultclass=Recorder, verbosity=0).run(suite)
    Path(result_file).write_text(json.dumps(rows), encoding="utf-8")


# ---------------------------------------------------------------- scientific reference checks


def scientific_checks(audit):
    import numpy as np
    import pandas as pd
    from scipy import stats
    from statsmodels.stats.multitest import multipletests
    from statsmodels.stats.proportion import proportion_confint

    from genomics import beta_binomial, diversity_analysis, frequency_uncertainty, longitudinal
    import add_temporal_geographic
    import compare_genetic_distances
    import detect_potential_clusters

    group = "scientific"

    def wilson():
        for alt, depth in [(0, 20), (4, 20), (20, 100), (40, 200), (10, 12), (100, 100)]:
            low, high = frequency_uncertainty.wilson_interval(alt, depth)
            ref_low, ref_high = proportion_confint(alt, depth, alpha=0.05, method="wilson")
            audit.compare(group, f"S1-{alt}/{depth}", f"Wilson 95% interval {alt}/{depth} (statsmodels)",
                          round(float(ref_low), 10), round(float(low), 10), 1e-9)
            audit.compare(group, f"S1-{alt}/{depth}u", f"Wilson 95% upper {alt}/{depth}", round(float(ref_high), 10),
                          round(float(high), 10), 1e-9)
        invalid = frequency_uncertainty.wilson_interval([5, -1, 3.5, float("nan")], [4, 10, 10, 10])
        audit.record(group, "S1-invalid", "Wilson interval refuses impossible counts (alt>depth, negative, fractional, missing)",
                     PASS if np.all(np.isnan(invalid[0])) else FAIL, True, "all NaN", invalid[0].tolist())

    def beta_binomial_pmf():
        worst = 0.0
        for n, p, rho in [(20, 0.2, 0.01), (100, 0.05, 0.1), (500, 0.5, 0.002), (2000, 0.01, 0.0005), (30, 0.95, 0.3)]:
            alpha, beta = beta_binomial.shape_parameters(p, rho)
            ours = beta_binomial.pmf_all(n, p, rho)
            reference = stats.betabinom.pmf(np.arange(n + 1), n, alpha, beta)
            worst = max(worst, float(np.max(np.abs(ours - reference))))
            mean = float(np.sum(np.arange(n + 1) * ours))
            variance = float(np.sum((np.arange(n + 1) - mean) ** 2 * ours))
            audit.compare(group, f"S2-mean-{n}-{p}", f"Beta-binomial mean n={n} p={p} rho={rho}", n * p, mean, 1e-6)
            audit.compare(group, f"S2-var-{n}-{p}", f"Beta-binomial variance n={n} p={p} rho={rho}",
                          beta_binomial.count_variance(n, p, rho), variance, 1e-6 * max(1, variance))
        audit.compare(group, "S2-pmf", "Beta-binomial pmf vs scipy.stats.betabinom (max abs difference)", 0.0, worst, 1e-10)
        low, high = beta_binomial.score_interval(40, 200, 0.0)
        ref_low, ref_high = proportion_confint(40, 200, method="wilson")
        audit.compare(group, "S2-rho0", "Overdispersion-aware score interval at rho=0 equals Wilson", round(ref_low, 10),
                      round(float(low), 10), 1e-9)
        wide = beta_binomial.score_interval(40, 200, 0.05)
        audit.record(group, "S2-wider", "Score interval widens with rho > 0", PASS if wide[1] - wide[0] > high - low else FAIL,
                     True, "> Wilson width", f"{float(wide[1] - wide[0]):.4f} vs {float(high - low):.4f}")

    def distances():
        cases = [("ACGTACGT", "ACGTACGT", 0, 8), ("ACGTACGT", "ACGAACGA", 2, 8),
                 ("ACGTNCGT", "ACG-ACGA", 1, 6), ("NNNN", "ACGT", None, 0), ("ACRT", "ACGT", 0, 3)]
        for index, (a, b, diffs, comparable) in enumerate(cases):
            got = compare_genetic_distances.compare_sequences(a, b)
            audit.compare(group, f"S3-{index}", f"p-distance comparable positions {a} vs {b}", comparable,
                          got["Comparable_Positions"])
            expected_p = None if comparable == 0 else diffs / comparable
            audit.compare(group, f"S3-{index}p", f"p-distance {a} vs {b}", expected_p, got["P_Distance"]) \
                if expected_p is None else \
                audit.compare(group, f"S3-{index}p", f"p-distance {a} vs {b}", expected_p, got["P_Distance"], 1e-12)

    def haversine():
        def independent(lat1, lon1, lat2, lon2, radius=6371.0088):
            p1, p2 = math.radians(lat1), math.radians(lat2)
            dp, dl = p2 - p1, math.radians(lon2 - lon1)
            h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
            return 2 * radius * math.asin(math.sqrt(h))
        for points in [(33.4255, -111.94, 33.4484, -112.074), (40.0, -105.0, 40.0, -105.0), (51.5, -0.12, 48.85, 2.35)]:
            got = add_temporal_geographic.haversine_km(*points)
            # The application uses the mean Earth radius 6371 km; 6371.0088 km (IUGG) differs by 1.4 ppm.
            audit.compare(group, f"S4-{points[0]}", f"Haversine km {points}", round(independent(*points), 3),
                          round(float(got), 3), 2e-6 * independent(*points) + 1e-6)

    def clusters():
        import pandas as pd
        pairs = pd.DataFrame({"Sample_ID_1": ["A", "B", "D", "F", "X"], "Sample_ID_2": ["B", "C", "E", "F2", "Y"],
                              "Pathogen": ["P"] * 4 + ["Q"], "Gene_Segment": ["S1"] * 4 + ["S1"]})
        groups = detect_potential_clusters.build_clusters(pairs)
        members = {}
        for row in groups.to_dict("records"):
            members.setdefault(row["Cluster_ID"], set()).add(row["Sample_ID"])
        expected = sorted([sorted(s) for s in ({"A", "B", "C"}, {"D", "E"}, {"F", "F2"}, {"X", "Y"})])
        audit.compare(group, "S5", "Connected components of related pairs (independent expectation)", expected,
                      sorted(sorted(s) for s in members.values()))
        mixed = pd.DataFrame({"Sample_ID_1": ["A"], "Sample_ID_2": ["B"], "Pathogen": ["P"], "Gene_Segment": ["S1"]})
        mixed = pd.concat([mixed, pd.DataFrame({"Sample_ID_1": ["B"], "Sample_ID_2": ["C"], "Pathogen": ["P"],
                                                "Gene_Segment": ["S2"]})])
        split = detect_potential_clusters.build_clusters(mixed)
        audit.compare(group, "S5-seg", "Clusters never join samples across genome segments", 2,
                      int(split["Cluster_ID"].nunique()))

    def bh():
        values = np.array([0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205, 0.212, 0.216, np.nan])
        ours = longitudinal.benjamini_hochberg(values)
        finite = ~np.isnan(values)
        reference = multipletests(values[finite], method="fdr_bh")[1]
        audit.compare(group, "S6", "Benjamini-Hochberg vs statsmodels fdr_bh (max abs difference)", 0.0,
                      float(np.max(np.abs(np.asarray(ours, dtype=float)[finite] - reference))), 1e-12)
        audit.record(group, "S6-nan", "Benjamini-Hochberg keeps a missing p-value missing",
                     PASS if np.isnan(np.asarray(ours, dtype=float)[-1]) else FAIL, True, "NaN",
                     np.asarray(ours, dtype=float)[-1])

    def yue_clayton_pcoa():
        a, b, c = np.array([0.9, 0.1, 0, 0]), np.array([0.5, 0.5, 0, 0]), np.array([0, 0, 0.2, 0.8])
        expected_ab = 1 - (0.9 * 0.5 + 0.1 * 0.5) / (0.82 + 0.5 - 0.5)
        audit.compare(group, "S7-ab", "Yue-Clayton dissimilarity hand calculation", round(expected_ab, 12),
                      round(diversity_analysis.yue_clayton_dissimilarity(a, b), 12), 1e-12)
        audit.compare(group, "S7-self", "Yue-Clayton self-distance", 0.0, diversity_analysis.yue_clayton_dissimilarity(a, a),
                      1e-12)
        audit.compare(group, "S7-sym", "Yue-Clayton symmetry", round(diversity_analysis.yue_clayton_dissimilarity(a, c), 12),
                      round(diversity_analysis.yue_clayton_dissimilarity(c, a), 12), 1e-12)
        audit.compare(group, "S7-empty", "Yue-Clayton undefined without reads", None,
                      diversity_analysis.yue_clayton_dissimilarity(np.zeros(4), a))
        rng = np.random.default_rng(7)
        points = rng.normal(size=(6, 3))
        d = np.sqrt(((points[:, None, :] - points[None, :, :]) ** 2).sum(-1))
        pcoa = diversity_analysis.principal_coordinates(d)
        rebuilt = np.sqrt(((pcoa["coordinates"][:, None, :] - pcoa["coordinates"][None, :, :]) ** 2).sum(-1))
        audit.compare(group, "S7-pcoa", "PCoA of Euclidean distances reproduces the distances", 0.0,
                      float(np.max(np.abs(rebuilt - d))), 1e-9)
        j = np.eye(6) - 1 / 6
        eig = np.sort(np.linalg.eigvalsh(-0.5 * j @ d ** 2 @ j))[::-1]
        audit.compare(group, "S7-eig", "PCoA eigenvalues vs independent Gower centring", 0.0,
                      float(np.max(np.abs(eig[:3] - pcoa["eigenvalues"][:3]))), 1e-9)
        bad = np.array([[0, 1, 5], [1, 0, 1], [5, 1, 0]], dtype=float)  # violates the triangle inequality
        audit.record(group, "S7-neg", "Negative eigenvalues are reported for non-Euclidean distances",
                     PASS if diversity_analysis.principal_coordinates(bad)["negative_eigenvalues"] >= 1 else FAIL)

    def count_model():
        import pandas as pd
        import statsmodels.api as sm
        rng = np.random.default_rng(461)
        rows = []
        for site, base in enumerate([-2.0, -1.0, -1.5]):
            for day in [0, 11, 25, 40, 61, 90]:
                depth = int(rng.integers(150, 900))
                p = 1 / (1 + math.exp(-(base + 0.4 * day / 30)))
                rows.append({"Location_Name": f"S{site}", "Days": day, "Usable_Depth": depth,
                             "Alt_Reads": int(rng.binomial(depth, p))})
        frame = pd.DataFrame(rows)
        fit = longitudinal.fit_count_trend(frame)
        exog = pd.get_dummies(frame["Location_Name"], dtype=float)
        exog["t"] = frame["Days"] / 30.0
        glm = sm.GLM(np.column_stack([frame.Alt_Reads, frame.Usable_Depth - frame.Alt_Reads]), exog,
                     family=sm.families.Binomial()).fit()
        detail = f"Williams rho = {fit.get('rho')}"
        if fit.get("rho") == 0:
            audit.compare(group, "S8-glm", "Count-model slope equals an independent binomial GLM when rho = 0",
                          round(float(glm.params["t"]), 8), round(float(fit["slope"]), 8), 1e-6, detail=detail)
        else:
            audit.compare(group, "S8-glm", "Count-model slope close to an independent binomial GLM (rho > 0 reweights)",
                          round(float(glm.params["t"]), 4), round(float(fit["slope"]), 4), 0.05, detail=detail)
        audit.record(group, "S8-true", "Count-model 95% interval covers the generating slope 0.4",
                     PASS if fit["slope_low"] <= 0.4 <= fit["slope_high"] else FAIL, True, "0.4 inside",
                     f"[{fit['slope_low']:.3f}, {fit['slope_high']:.3f}]")
        flat = frame.assign(Alt_Reads=0)
        audit.record(group, "S8-sep", "No fitted trajectory when every count is 0 (separation/constant)",
                     PASS if not longitudinal.fit_count_trend(flat).get("fitted") else FAIL, True, "not fitted",
                     longitudinal.fit_count_trend(flat).get("reason"))
        short = frame[frame["Days"].isin([0, 11])]
        audit.record(group, "S8-short", "No fitted trajectory with only two dates",
                     PASS if not longitudinal.fit_count_trend(short).get("fitted") else FAIL, True, "not fitted",
                     longitudinal.fit_count_trend(short).get("reason"))

    def mixed_model():
        import pandas as pd
        fixture = ROOT / "tests" / "fixtures" / "longitudinal_six_sites.csv"
        if not fixture.exists():
            raise Unavailable("tests/fixtures/longitudinal_six_sites.csv missing")
        frame = pd.read_csv(fixture)
        fit = longitudinal.fit_growth_curve(frame)
        if not fit.get("fitted"):
            audit.record(group, "S9", "Mixed-effects growth curve fitted on six-site fixture", FAIL, True,
                         detail=str(fit.get("reason")))
            return
        audit.record(group, "S9", "Mixed-effects fit has estimated site random effects (not fixed-effects only)",
                     PASS if (fit.get("sd_intercept") or 0) > 0 else FAIL, True,
                     "site random-intercept SD > 0", f"model={fit.get('model')}, sd_intercept={fit.get('sd_intercept')}, "
                     f"sd_slope={fit.get('sd_slope')}, converged={fit.get('converged')}")

    def rounding_intervals():
        # F-16: compatible counts versus exact fractions, and no invented count in a fixed-decimal table.
        from decimal import Decimal
        from fractions import Fraction
        from genomics.variant_evidence import compatible_counts, reconstruction_check
        rng = np.random.default_rng(16)
        mismatches = 0
        for _ in range(200):
            depth, places = int(rng.integers(1, 3000)), int(rng.integers(1, 6))
            text = f"{rng.integers(1, depth + 1) / depth:.{places}f}"
            if float(text) <= 0:
                continue
            half = Fraction(1, 2 * 10 ** places)
            exact = [k for k in range(depth + 1) if abs(Fraction(k, depth) - Fraction(Decimal(text))) <= half]
            low, high = compatible_counts(Decimal(text), depth, Decimal(5).scaleb(-places - 1))
            mismatches += exact != (list(range(low, high + 1)) if low <= high else [])
        texts = [f"{k / 10000:.4f}" for k in range(1201, 1226)] + ["0.0012"]
        counts, _ = reconstruction_check([float(x) for x in texts], [100000] * 26,
                                         [len(x.replace("0.", "").lstrip("0")) for x in texts], [4] * 26)
        audit.record(group, "S10", "Count reconstruction: rounding intervals equal exact fractions; no invented count",
                     PASS if mismatches == 0 and np.isnan(counts[-1]) else FAIL, True, "0 mismatches; 0.0012 not unique",
                     f"{mismatches} mismatches; 0.0012 at depth 100,000 -> {counts[-1]}")

    def initiation_codons():
        # F-17: ATG>TTG is an initiation codon of table 1; ATG>GTG is not (it is in table 11).
        from Bio.Data.CodonTable import unambiguous_dna_by_id as tables
        ok = "TTG" in tables[1].start_codons and "GTG" not in tables[1].start_codons and "GTG" in tables[11].start_codons
        from genomics.snv_consequences import START_ALTERNATIVE, START_LOST
        audit.record(group, "S11", "Alternative initiation codons follow the stated genetic code",
                     PASS if ok and START_ALTERNATIVE != START_LOST else FAIL, True, "table 1: TTG start, GTG not",
                     f"table 1 starts {tables[1].start_codons}; table 11 {tables[11].start_codons}")

    def repeated_measurements():
        # F-38: two staggered sampling rounds are not a longitudinal series.
        frame = pd.DataFrame([{"Location_Name": site, "Days": float(day), "Usable_Depth": 1000, "Alt_Reads": 200 + day}
                              for site, days in {"A": [0, 60], "B": [10, 70], "C": [20, 80], "D": [30, 90]}.items()
                              for day in days])
        fit = longitudinal.fit_count_trend(frame)
        audit.record(group, "S12", "Two staggered sampling rounds are not modeled as a trend",
                     PASS if not fit["fitted"] and "repeated measurements" in fit["reason"] else FAIL, True,
                     "not fitted (repeated measurements)", fit.get("reason", "fitted"))

    for check_id, name, function in [("S10", "Rounding intervals", rounding_intervals),
                                     ("S11", "Initiation codons", initiation_codons),
                                     ("S12", "Repeated measurements", repeated_measurements)]:
        audit.guarded(group, check_id, name, function)

    for check_id, name, function in [("S1", "Wilson intervals", wilson), ("S2", "Beta-binomial", beta_binomial_pmf),
                                     ("S3", "Genetic distances", distances), ("S4", "Haversine", haversine),
                                     ("S5", "Clusters", clusters), ("S6", "Benjamini-Hochberg", bh),
                                     ("S7", "Yue-Clayton and PCoA", yue_clayton_pcoa), ("S8", "Count model", count_model),
                                     ("S9", "Mixed model", mixed_model)]:
        audit.guarded(group, check_id, name, function)


# ---------------------------------------------------------------- traced synthetic dataset


@contextlib.contextmanager
def quiet():
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        yield


@contextlib.contextmanager
def mafft_context(reference):
    """Real MAFFT when installed; otherwise the test-only stand-in (recorded as mocked)."""

    if shutil.which("mafft"):
        yield shutil.which("mafft"), "real MAFFT"
        return
    from unittest.mock import patch
    from fake_mafft import make_fake_mafft
    with patch("align_sequences.shutil.which", return_value="mafft"), \
            patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(reference)):
        yield "mafft", "MOCKED MAFFT (tests/fake_mafft.py)"


def run_trace(paths, reference, individual=True, pooled=True, annotation=True, snv_path=None, counts_path=None):
    """Run the application's own functions on the trace files; return (result, mafft_label)."""

    from genomics.integrated_analysis import run_integrated_analysis
    from run_pipeline import run_pipeline

    shared = {}
    with mafft_context(reference) as (mafft, label):
        with quiet():
            if individual:
                run_pipeline(paths["audit_individual_sequences.fasta"], paths["audit_individual_metadata.csv"],
                             0.05, 14, 50, analysis_data=shared)
            result = run_integrated_analysis(
                individual_data=shared.get("samples") if individual else None, mafft_path=mafft,
                reference_path=paths["audit_reference.fasta"],
                snv_path=(snv_path or paths["audit_pooled_snvs.csv"]) if pooled else None,
                position_path=(counts_path or paths["audit_pooled_base_counts.csv"]) if pooled else None,
                annotation_path=paths["audit_reference.gb"] if annotation else None)
    return result, label


def frame_equal(a, b, keys, columns=None, tolerance=1e-9):
    """Compare two tables after sorting by keys; return (equal, detail)."""

    import numpy as np
    import pandas as pd

    if a is None or b is None:
        return False, "table missing"
    columns = columns or [c for c in a.columns if c in b.columns]
    left = a[columns].sort_values(keys).reset_index(drop=True)
    right = b[columns].sort_values(keys).reset_index(drop=True)
    if len(left) != len(right):
        return False, f"{len(left)} vs {len(right)} rows"
    for column in columns:
        x, y = left[column], right[column]
        if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
            xv, yv = x.to_numpy(dtype=float), y.to_numpy(dtype=float)
            both_nan = np.isnan(xv) & np.isnan(yv)
            if not np.all(both_nan | (np.abs(xv - yv) <= tolerance)):
                return False, f"column {column} differs"
        elif not x.astype(str).equals(y.astype(str)):
            return False, f"column {column} differs"
    return True, f"{len(left)} rows, {len(columns)} columns identical"


def trace_checks(audit):
    import numpy as np
    import pandas as pd
    import statsmodels.api as sm

    import final_audit_data as design

    group = "integration"
    folder = Path(tempfile.mkdtemp(prefix="audit_trace_"))
    paths, truth = design.write_dataset(folder)
    started = time.perf_counter()
    combined, mafft_label = run_trace(paths, design.REFERENCE)
    audit.record(group, "I0", f"Trace dataset runs end to end (individual + pooled + annotation; {mafft_label})", PASS,
                 True, detail=f"{time.perf_counter() - started:.1f} s", seconds=time.perf_counter() - started)
    t = combined["tables"]
    keys = {label: item["key"] for label, item in truth["mutations"].items()}

    def reference_checks():
        ref = t["reference_verification.csv"].set_index("Reference_ID")["Status"].to_dict()
        audit.compare(group, "I1", "Reference verification (trace reference verified, unrelated label not)",
                      {"AUDITREF.1": "Verified compatible", "OTHERREF.1": "Supplied but unverified"}, ref)

    def vaf_checks():
        observed = t["sprint5_vaf_observations.csv"]
        observed = observed[observed["Reference_ID"].eq(design.REFERENCE_ID)].set_index(["Sample_ID", "Variant_Key"])
        expected = pd.DataFrame([r for r in truth["pooled_rows"] if r["Reported"]]).set_index(["Sample_ID", "Variant_Key"])
        joined = expected.join(observed[["VAF", "Wilson_Lower", "Wilson_Upper", "Total_Depth", "Alt_Read_Count"]],
                               rsuffix="_app", how="left")
        audit.compare(group, "I2-rows", "Every reported pooled observation present once", len(expected),
                      int(joined["VAF_app"].notna().sum()))
        for column, app_column in [("VAF", "VAF_app"), ("Wilson_Lower", "Wilson_Lower_app"),
                                   ("Wilson_Upper", "Wilson_Upper_app")]:
            difference = float(np.nanmax(np.abs(joined[column].astype(float) - joined[app_column].astype(float))))
            audit.compare(group, f"I2-{column}", f"{column}: application vs closed-form (max abs difference)", 0.0,
                          difference, 1e-9)
        audit.compare(group, "I2-depth", "Usable depth preserved", 0, int((joined["Total_Depth"] != design.DEPTH).sum()))

    def state_checks():
        obs = t["longitudinal_observations.csv"]
        library, key = truth["unknown"][0]
        row = obs[obs["Sample_ID"].eq(library) & obs["Variant_Key"].eq(key)]
        audit.compare(group, "I3", "Uncovered library is 'Unknown coverage', never 0",
                      ["Unknown coverage", True], [row["Observation_State"].iloc[0] if len(row) else None,
                                                   bool(len(row)) and bool(pd.isna(row["VAF"].iloc[0]))])
        duplicated = int(obs.duplicated(["Variant_Key", "Sample_ID"]).sum())
        audit.compare(group, "I3-dup", "One longitudinal observation per library and mutation (no join duplication)",
                      0, duplicated)
        on_reference = obs[obs["Reference_ID"].eq(design.REFERENCE_ID)]
        audit.compare(group, "I3-count", "Longitudinal observations = libraries x pooled mutations on the trace reference",
                      truth["pooled_libraries"] * on_reference["Variant_Key"].nunique(), len(on_reference))
        zero = obs[obs["Observation_State"].eq("Supported non-detection")]
        audit.record(group, "I3-zero", "Any 0% value is a supported non-detection backed by read counts",
                     PASS if zero["Usable_Depth"].notna().all() else FAIL, True, "depth present", f"{len(zero)} rows")

    def category_checks():
        comparison = t["cross_source_comparison.csv"].set_index("Variant_Key")
        got = {label: str(comparison.loc[key, "Category"]).split(":")[0] if key in comparison.index else None
               for label, key in keys.items()}
        audit.compare(group, "I5", "Cross-source categories of the planted mutations", truth["categories"], got)
        m1 = truth["mutations"]["M1"]
        other = f"{design.OTHER_REFERENCE_ID}:{m1['position']}:{m1['ref']}>{m1['alt']}"
        audit.compare(group, "I5-other", "Same position on an unrelated reference is Incomparable, never Shared",
                      "Incomparable",
                      str(comparison.loc[other, "Category"]).split(":")[0] if other in comparison.index else None)
        audit.compare(group, "I5-notmerged", "Unrelated-reference row is not counted with the trace mutation",
                      truth["pooled_libraries"], int(comparison.loc[keys["M1"], "Pooled_Reported"]))
        got_carriers = {}
        for label, key in keys.items():
            if key in comparison.index:
                row = comparison.loc[key]
                got_carriers[label] = (int(row["Individual_Carriers"]),
                                       int(row["Individual_Carriers"] + row["Individual_Reference_Calls"]
                                           + row["Individual_Other_Allele"]))
        audit.compare(group, "I6", "Individual carriers / callable sequences",
                      {k: v["carriers"] for k, v in truth["mutations"].items()}, got_carriers)
        summary = t["mutation_evidence_summary.csv"].set_index("Variant_Key")
        audit.compare(group, "I6-summary", "Evidence summary uses callable sequences as the carrier denominator",
                      [truth["mutations"]["M2"]["carriers"][1], 20.0],
                      [int(summary.loc[keys["M2"], "Individual_Callable_Sequences"]),
                       float(summary.loc[keys["M2"], "Individual_Carrier_Percent"])])

    def annotation_checks():
        notes = t["sprint5_mutation_annotations.csv"].drop_duplicates("Variant_Key").set_index("Variant_Key")
        expected, got = {}, {}
        for label, item in truth["mutations"].items():
            kind, change, _, _ = item["consequence"]
            expected[label] = (kind.capitalize(), change or "")
            row = notes.loc[item["key"]] if item["key"] in notes.index else None
            got[label] = (None, None) if row is None else (str(row["Consequence"]), str(row["Amino_Acid_Change"] or ""))
        audit.compare(group, "I7", "Codon consequence and amino-acid change vs Biopython translation", expected, got)
        summary = t["mutation_evidence_summary.csv"].set_index("Variant_Key")
        carried = {label: (str(summary.loc[key, "Gene"]), str(summary.loc[key, "Amino_Acid_Change"]))
                   for label, key in keys.items() if key in summary.index and truth["mutations"][label]["consequence"][1]}
        wanted = {label: ("audit_gene", f"audit_gene:{truth['mutations'][label]['consequence'][1]}") for label in carried}
        audit.compare(group, "I8", "Gene and amino-acid change carried into the integrated evidence summary", wanted, carried)

    def longitudinal_checks():
        models = t["longitudinal_model_results.csv"]
        pooled = models[models["Source"].eq("Pooled samples")].set_index("Variant_Key")
        got = {label: str(pooled.loc[keys[label], "Change_Category"]) if keys[label] in pooled.index else None
               for label in truth["longitudinal"]}
        audit.compare(group, "I9", "Longitudinal change categories of the planted profiles", truth["longitudinal"], got)
        slope = float(pooled.loc[keys["M1"], "Slope_Log_Odds_Per_30_Days"])
        audit.compare(group, "I9-slope", "M1 slope recovers the generating +0.6 log-odds per 30 days",
                      truth["m1_true_slope"], round(slope, 4), 0.02)
        obs = t["longitudinal_observations.csv"]
        m1 = obs[obs["Variant_Key"].eq(keys["M1"]) & obs["Model_Use"].eq("Included")].copy()
        dates = pd.to_datetime(m1["Collection_Date"])
        exog = pd.get_dummies(m1["Location_Name"], dtype=float)
        exog["t"] = ((dates - dates.min()).dt.days / 30.0).to_numpy()
        reads = m1["Alt_Reads"].astype(float).to_numpy()
        depth = m1["Usable_Depth"].astype(float).to_numpy()
        glm = sm.GLM(np.column_stack([reads, depth - reads]), exog, family=sm.families.Binomial()).fit()
        rho = float(pooled.loc[keys["M1"], "Residual_Overdispersion_Rho"])
        audit.compare(group, "I9-glm",
                      "M1 slope equals an independent statsmodels binomial GLM on the exported observations",
                      round(float(glm.params["t"]), 6), round(slope, 6), 1e-5 if rho == 0 else 0.02, detail=f"rho={rho}")
        q = models["Q_Value_BH"].astype(float)
        p = models["P_Value"].astype(float)
        audit.record(group, "I9-q", "Adjusted p-values are never smaller than raw p-values",
                     PASS if bool(((q >= p - 1e-12) | q.isna()).all()) else FAIL)
        changed = models[models["Change_Category"].astype(str).str.startswith(("Increasing", "Decreasing"))]
        audit.record(group, "I9-rule", "Change categories use the adjusted p-value at 5%",
                     PASS if bool((changed["Q_Value_BH"].astype(float) < 0.05).all()) else FAIL)

    def finding_checks():
        findings = t["integrated_surveillance_findings.csv"]
        missing = []
        for row in findings.to_dict("records"):
            table, figure = str(row.get("Supporting_Table") or ""), str(row.get("Supporting_Figure") or "")
            if table and table != "nan" and table not in t:
                missing.append(f"{row['Finding_ID']}: table {table}")
            if figure and figure != "nan" and figure not in combined["figures"]:
                missing.append(f"{row['Finding_ID']}: figure {figure}")
        audit.record(group, "I11", "Every finding links to a table and figure that exist", FAIL if missing else PASS,
                     True, "all present", "; ".join(missing) or f"{len(findings)} findings")
        text = " ".join(findings["Statement"].astype(str)).lower()
        banned = [w for w in ("outbreak confirmed", "transmission confirmed", "lineage assigned", "prevalence increased",
                              "early warning") if w in text]
        audit.record(group, "I11-claims", "Findings make no outbreak, transmission, lineage or prevalence claims",
                     FAIL if banned else PASS, True, "none", banned or "none")

    def row_count_checks():
        source_rows = len(pd.read_csv(paths["audit_pooled_snvs.csv"]))
        audit.compare(group, "I13", "Pooled records preserved through QC and the canonical model",
                      [source_rows] * 3, [len(t["pooled_variants_with_qc.csv"]),
                                          len(t["canonical_variant_observations.csv"]),
                                          len(t["sprint5_vaf_observations.csv"])])

    def configuration_checks():
        pooled_only, _ = run_trace(paths, design.REFERENCE, individual=False)
        individual_only, _ = run_trace(paths, design.REFERENCE, pooled=False)
        p = pooled_only["tables"]
        for name, key_columns in [("sprint5_vaf_observations.csv", ["Sample_ID", "Variant_Key"]),
                                  ("pooled_variants_with_qc.csv", ["Sample_ID", "Variant_Key"]),
                                  ("sprint5_overdispersion_sensitivity.csv", ["Sample_ID", "Variant_Key", "Assumed_Rho"]),
                                  ("sprint5_temporal_summary.csv", ["Variant_Key", "Location_Name"])]:
            equal, detail = frame_equal(p.get(name), t.get(name), key_columns)
            audit.record(group, f"I14-{name}", f"Pooled-only vs combined: {name} unchanged", PASS if equal else FAIL,
                         True, "identical", detail)
        lp = p["longitudinal_model_results.csv"]
        lc = t["longitudinal_model_results.csv"]
        numeric = ["Slope_Log_Odds_Per_30_Days", "Slope_SE", "P_Value", "Q_Value_BH", "Residual_Overdispersion_Rho"]
        equal, detail = frame_equal(lp[lp["Source"].eq("Pooled samples")], lc[lc["Source"].eq("Pooled samples")],
                                    ["Variant_Key"], ["Variant_Key"] + numeric)
        audit.record(group, "I14-longitudinal", "Pooled-only vs combined: pooled longitudinal estimates unchanged",
                     PASS if equal else FAIL, True, "identical", detail)
        ann_p = p["sprint5_mutation_annotations.csv"]
        ann_c = t["sprint5_mutation_annotations.csv"]
        ann_c = ann_c[ann_c["Variant_Key"].isin(ann_p["Variant_Key"])]
        equal, detail = frame_equal(ann_p, ann_c, ["Variant_Key", "Gene"],
                                    ["Variant_Key", "Gene", "Consequence", "Amino_Acid_Change", "Codon_Number"])
        audit.record(group, "I14-annotation", "Pooled-only vs combined: annotation of pooled mutations unchanged",
                     PASS if equal else FAIL, True, "identical", detail)
        i = individual_only["tables"]
        equal, detail = frame_equal(i.get("individual_variants.csv"), t.get("individual_variants.csv"),
                                    ["Sample_ID", "Variant_Key"])
        audit.record(group, "I14-individual",
                     "Individual-only vs combined: individual reference-coordinate variants unchanged",
                     PASS if equal else FAIL, True, "identical", detail)
        present = [name for name in ("cross_source_comparison.csv", "mutation_evidence_summary.csv")
                   if len(p.get(name, [])) or len(i.get(name, []))]
        audit.record(group, "I14-scope", "Single-source runs produce no cross-source comparison rows",
                     FAIL if present else PASS, True, "empty", present or "empty")

    def order_checks():
        snv = pd.read_csv(paths["audit_pooled_snvs.csv"])
        counts = pd.read_csv(paths["audit_pooled_base_counts.csv"])
        snv_path, counts_path = folder / "shuffled_snvs.csv", folder / "shuffled_counts.csv"
        snv.sample(frac=1, random_state=20261127)[list(reversed(snv.columns))].to_csv(snv_path, index=False)
        counts.sample(frac=1, random_state=20261128).to_csv(counts_path, index=False)
        reordered, _ = run_trace(paths, design.REFERENCE, individual=False, snv_path=snv_path, counts_path=counts_path)
        pooled_only, _ = run_trace(paths, design.REFERENCE, individual=False)

        def canonical_pairs(frame):
            frame = frame.copy()
            swap = frame["Sample_ID_1"] > frame["Sample_ID_2"]
            frame.loc[swap, ["Sample_ID_1", "Sample_ID_2"]] = frame.loc[swap, ["Sample_ID_2", "Sample_ID_1"]].to_numpy()
            return frame

        for name, key_columns, columns in [
                ("sprint5_vaf_observations.csv", ["Sample_ID", "Variant_Key"],
                 ["Sample_ID", "Variant_Key", "VAF", "Wilson_Lower", "Wilson_Upper", "Total_Depth", "QC_Status"]),
                ("longitudinal_model_results.csv", ["Source", "Variant_Key"],
                 ["Source", "Variant_Key", "Change_Category", "Slope_Log_Odds_Per_30_Days", "Slope_SE", "Q_Value_BH"]),
                ("longitudinal_observations.csv", ["Variant_Key", "Sample_ID"],
                 ["Variant_Key", "Sample_ID", "Observation_State", "VAF", "Alt_Reads", "Usable_Depth"]),
                ("yue_clayton_pairs.csv", ["Sample_ID_1", "Sample_ID_2"],
                 ["Sample_ID_1", "Sample_ID_2", "Shared_Callable_Positions", "Yue_Clayton_Sum"])]:
            a, b = pooled_only["tables"].get(name), reordered["tables"].get(name)
            if name == "yue_clayton_pairs.csv" and a is not None and b is not None:
                a, b = canonical_pairs(a), canonical_pairs(b)
            equal, detail = frame_equal(a, b, key_columns, columns, tolerance=1e-9)
            audit.record(group, f"I15-{name}", f"Row and column order does not change {name}", PASS if equal else FAIL,
                         True, "identical", detail)

    for check_id, name, function in [("I1", "Reference verification", reference_checks),
                                     ("I2", "VAF and Wilson", vaf_checks), ("I3", "Observation states", state_checks),
                                     ("I5", "Cross-source", category_checks), ("I7", "Annotation", annotation_checks),
                                     ("I9", "Longitudinal", longitudinal_checks), ("I11", "Findings", finding_checks),
                                     ("I13", "Row counts", row_count_checks), ("I14", "Configurations", configuration_checks),
                                     ("I15", "Order invariance", order_checks)]:
        audit.guarded(group, check_id, name, function)
    shutil.rmtree(folder, ignore_errors=True)


def page_text(html_text):
    import html as html_lib

    text = re.sub(r"<img[^>]*>", "", html_text)
    text = re.sub(r"<script.*?</script>|<style.*?</style>", "", text, flags=re.S)
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", text)))


def headings(html_text):
    return [re.sub(r"<[^>]+>", "", h).split("Completed")[0].strip() for h in re.findall(r"<h2[^>]*>(.*?)</h2>", html_text)]


class WebClient:
    """Drives the guided workflow (/review then /run) and the downloads through Flask's test client."""

    def __init__(self):
        from app import app

        app.config["TESTING"] = False  # exercise the production error handlers
        self.client = app.test_client()

    def review(self, files):
        response = self.client.post("/review", data={"files": [(io.BytesIO(data), name) for name, data in files]},
                                    content_type="multipart/form-data")
        page = response.get_data(as_text=True)
        token = re.search(r'name="token" value="([^"]+)"', page)
        return response.status_code, page, token.group(1) if token else None

    def run(self, token, **form):
        response = self.client.post("/run", data={"token": token, **form})
        return response.status_code, response.get_data(as_text=True)

    @staticmethod
    def download_names(page):
        found = re.findall(r'/results/([^/"]+)/([^"?#]+)"', page)
        return (found[0][0] if found else None), sorted({name for _, name in found})

    def download(self, download_id, name):
        response = self.client.get(f"/results/{download_id}/{name}")
        return response.status_code, response.data


def validate_download(name, data):
    """Return an error text, or '' when the file parses as its type."""

    import pandas as pd

    try:
        if name.endswith(".csv"):
            pd.read_csv(io.BytesIO(data), low_memory=False)
        elif name.endswith(".png"):
            if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                return "not a PNG"
        elif name.endswith(".xlsx"):
            import openpyxl
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
            bad = [s for s in book.sheetnames if len(s) > 31 or re.search(r"[\[\]:*?/\\]", s)]
            if bad:
                return f"invalid sheet names {bad}"
        elif name.endswith(".pdf"):
            if not data.startswith(b"%PDF") or b"%%EOF" not in data[-2048:]:
                return "not a complete PDF"
        elif name.endswith(".json"):
            json.loads(data)
    except Exception as error:  # noqa: BLE001
        return f"{type(error).__name__}: {error}"
    return ""


def scenario_files(folder, truth_paths, **changes):
    """Build one scenario's uploads from the trace files; `changes` edits the pooled SNV table."""

    import pandas as pd

    files = {name: path.read_bytes() for name, path in truth_paths.items()}
    for name in changes.get("drop", []):
        files.pop(name, None)
    if any(key in changes for key in ("snv_edit", "count_edit")):
        snv = pd.read_csv(io.BytesIO(files["audit_pooled_snvs.csv"]))
        counts = pd.read_csv(io.BytesIO(files["audit_pooled_base_counts.csv"]))
        if "snv_edit" in changes:
            snv = changes["snv_edit"](snv)
        if "count_edit" in changes:
            counts = changes["count_edit"](counts, snv)
        files["audit_pooled_snvs.csv"] = snv.to_csv(index=False).encode()
        files["audit_pooled_base_counts.csv"] = counts.to_csv(index=False).encode()
    files.update(changes.get("extra", {}))
    return list(files.items())


def web_checks(audit):
    import pandas as pd
    from unittest.mock import patch

    import final_audit_data as design

    group = "web"
    folder = Path(tempfile.mkdtemp(prefix="audit_web_"))
    paths, truth = design.write_dataset(folder)
    individual = ["audit_individual_sequences.fasta", "audit_individual_metadata.csv"]
    pooled = ["audit_pooled_snvs.csv", "audit_pooled_base_counts.csv", "audit_reference.fasta", "audit_reference.gb"]
    web = WebClient()
    results = {}

    def scenario(check_id, name, files, expect_present=(), expect_absent=(), must_run=True, patches=(), check=None,
                 mandatory=True):
        started = time.perf_counter()
        with contextlib.ExitStack() as stack:
            for target, replacement in patches:
                stack.enter_context(patch(target, replacement))
            stack.enter_context(quiet())
            status, review_page, token = web.review(files)
            ran = False
            page = review_page
            if token and "disabled>Run analysis" not in review_page:
                status, page = web.run(token)
                ran = "Results overview" in page
        found = headings(page)
        problems = []
        if status >= 500 or "Internal Server Error" in page or "Traceback" in page:
            problems.append(f"HTTP {status} or traceback shown")
        if must_run and not ran:
            problems.append("analysis did not run")
        if not must_run and ran:
            problems.append("analysis ran although it should have been refused")
        text = page_text(page)
        for item in expect_present:
            if item not in found and item not in text:
                problems.append(f"missing: {item}")
        for item in expect_absent:
            if item in found:
                problems.append(f"unexpected section: {item}")
        download_id, names = WebClient.download_names(page)
        tables = {}
        if check is not None and not problems:
            for wanted in ("cross_source_comparison.csv", "longitudinal_model_results.csv", "longitudinal_observations.csv",
                           "mutation_evidence_summary.csv", "sprint5_vaf_observations.csv", "analysis_status.csv",
                           "sprint5_uncertainty_models.csv", "sample_locations.csv", "sprint5_annotated_mutations.csv",
                           "longitudinal_model_diagnostics.csv"):
                if wanted in names:
                    code, data = web.download(download_id, wanted)
                    if code == 200:
                        tables[wanted] = pd.read_csv(io.BytesIO(data), low_memory=False)
            try:
                problems += check(text, tables, names, download_id) or []
            except Exception as error:  # noqa: BLE001
                problems.append(f"check raised {type(error).__name__}: {error}")
        results[check_id] = {"page": page, "names": names, "download_id": download_id, "tables": tables}
        audit.record(group, check_id, name, FAIL if problems else PASS, mandatory,
                     "; ".join(list(expect_present)[:4]) or "runs", "sections: " + ", ".join(found[:8]),
                     "; ".join(problems), seconds=time.perf_counter() - started)

    files_all = scenario_files(folder, paths)
    pick = lambda names: [(n, d) for n, d in files_all if n in names]  # noqa: E731

    scenario("W1", "Individual sequences only", pick(individual), ["Sample Relationships"],
             ["Cross-Source Evidence", "Sequencing Evidence"])

    def pooled_only(text, tables, names, download_id=None):
        problems = []
        if "cross_source_comparison.csv" in names and len(tables.get("cross_source_comparison.csv", [])):
            problems.append("cross-source rows without individual data")
        return problems
    scenario("W2", "Pooled variants only (with reference and annotation)", pick(pooled),
             ["Changes Over Time", "Sequencing Evidence"], ["Sample Relationships", "Cross-Source Evidence"],
             check=pooled_only)

    def combined_check(text, tables, names, download_id=None):
        problems = []
        comparison = tables["cross_source_comparison.csv"]
        shared = int(comparison["Category"].astype(str).str.startswith("Shared").sum())
        if f"{shared} variants observed in both sources" not in text:
            problems.append(f"page does not state the {shared} shared variants of the CSV")
        models = tables["longitudinal_model_results.csv"]
        pooled_rows = models[models["Source"].eq("Pooled samples")]
        up = int(pooled_rows["Change_Category"].astype(str).str.startswith("Increasing").sum())
        down = int(pooled_rows["Change_Category"].astype(str).str.startswith("Decreasing").sum())
        if f"{up} / {down} increasing / decreasing" not in text:
            problems.append(f"page longitudinal counts differ from CSV ({up}/{down})")
        fitted = int(pooled_rows["Status"].eq("Fitted").sum())
        if f"{fitted} modeled" not in text:
            problems.append(f"page modeled count differs from CSV ({fitted})")
        bad = []
        for name in names:
            code, data = web.download(download_id, name)
            error = "" if code == 200 else f"HTTP {code}"
            error = error or validate_download(name, data)
            if error:
                bad.append(f"{name}: {error}")
            if name == "analysis_report.pdf" and code == 200:
                pdf_text = data.decode("latin-1", errors="ignore")
                results_tmp["pdf_pages"] = len(re.findall(r"/Type\s*/Page[^s]", pdf_text))
        if bad:
            problems.append("downloads: " + "; ".join(bad[:6]))
        results_tmp["downloads_checked"] = len(names)
        return problems

    results_tmp = {}
    scenario("W3", "Both compatible sources (trace dataset)", files_all,
             ["Cross-Source Evidence", "Sample Relationships", "Changes Over Time", "Sequencing Evidence"],
             check=combined_check)
    audit.record(group, "W3-downloads", "Every advertised download of the combined run exists and parses",
                 PASS if results_tmp.get("downloads_checked") else FAIL, True, "all", results_tmp.get("downloads_checked"),
                 f"PDF pages: {results_tmp.get('pdf_pages')}")

    def incompatible(text, tables, names, download_id=None):
        comparison = tables.get("cross_source_comparison.csv")
        problems = []
        if comparison is not None and comparison["Category"].astype(str).str.startswith("Shared").any():
            problems.append("a mutation on an unverified reference was called Shared")
        if "Incomparable" not in text or "never assumed to be the same genome" not in text:
            problems.append("the reference limitation is not explained")
        return problems
    relabel = lambda snv: snv.assign(Reference_Genome="OTHERREF.1")  # noqa: E731
    recount = lambda counts, snv: counts.assign(Reference_ID="OTHERREF.1")  # noqa: E731
    scenario("W4", "Both sources on incompatible references", scenario_files(folder, paths, snv_edit=relabel,
                                                                              count_edit=recount),
             ["Sample Relationships"], [], check=incompatible)

    def no_dates(text, tables, names, download_id=None):
        models = tables.get("longitudinal_model_results.csv")
        observations = tables.get("longitudinal_observations.csv")
        problems = []
        if models is not None and models["Status"].eq("Fitted").any():
            problems.append("a model was fitted without collection dates")
        if observations is not None and observations["Collection_Date"].notna().any():
            problems.append("collection dates appeared that were not supplied")
        return problems
    scenario("W5", "Pooled data without collection dates", scenario_files(
        folder, paths, snv_edit=lambda snv: snv.drop(columns=["Collection_Date"]), drop=individual),
        [], [], check=no_dates)

    def few_dates(text, tables, names, download_id=None):
        models = tables["longitudinal_model_results.csv"]
        pooled_rows = models[models["Source"].eq("Pooled samples")]
        if pooled_rows["Status"].eq("Fitted").any():
            return ["fitted with two dates"]
        if not pooled_rows["Reason_Not_Fitted"].astype(str).str.contains("Fewer than 4 distinct dates").any():
            return ["no stated reason for not fitting"]
        return []
    def two_visits(snv):
        # Every site sampled on the same two calendar dates: two distinct dates in total.
        kept = snv[snv["Library_ID"].str.endswith(("_1", "_2"))].copy()
        kept["Collection_Date"] = kept["Library_ID"].str[-1].map({"1": "2026-01-05", "2": "2026-01-19"})
        return kept
    keep_counts = lambda counts, snv: counts[counts["Sample_ID"].isin(set(snv["Sample_ID"]))]  # noqa: E731
    scenario("W6", "Too few dates for a longitudinal model (descriptive fallback)",
             scenario_files(folder, paths, snv_edit=two_visits, count_edit=keep_counts, drop=individual),
             ["Changes Over Time"], [], check=few_dates)

    scenario("W7", "Invalid file is refused with a clear message",
             [("not_a_table.csv", b"\x00\x01\x02 binary \xff\xfe garbage")], ["Not accepted"], [], must_run=False)

    def no_annotation(text, tables, names, download_id=None):
        annotated = tables.get("sprint5_annotated_mutations.csv")
        if annotated is not None and annotated.get("Amino_Acid_Changes", pd.Series(dtype=str)).fillna("").ne("").any():
            return ["amino-acid changes reported without an annotation file"]
        return []
    scenario("W8", "No gene annotation: no invented protein consequences",
             [(n, d) for n, d in files_all if n in pooled and not n.endswith(".gb")], [], [], check=no_annotation)

    def no_locations(text, tables, names, download_id=None):
        locations = tables.get("sample_locations.csv")
        if locations is not None and pd.to_numeric(locations.get("Latitude"), errors="coerce").notna().any():
            return ["coordinates appeared for pooled samples without locations"]
        return []
    scenario("W9", "Pooled data without locations: no invented geography",
             scenario_files(folder, paths, snv_edit=lambda snv: snv.drop(columns=["Location_Name"]), drop=individual),
             [], [], check=no_locations)

    def failure_check(text, tables, names, download_id=None):
        models = tables.get("longitudinal_model_results.csv")
        if models is None:
            return ["no longitudinal table"]
        if models["Status"].eq("Fitted").any():
            return ["a fitted result appears although estimation failed"]
        if not models["Reason_Not_Fitted"].astype(str).str.contains("failed", case=False).any():
            return ["failure not stated"]
        return []

    def broken_fit(*_args, **_kwargs):
        raise RuntimeError("simulated estimation failure")
    scenario("W10", "Longitudinal model failure is reported explicitly",
             [(n, d) for n, d in files_all if n in pooled], ["Changes Over Time"], [],
             patches=[("genomics.longitudinal.fit_count_trend", broken_fit)], check=failure_check)

    def partial_check(text, tables, names, download_id=None):
        problems = []
        if "sprint5_vaf_observations.csv" not in names:
            problems.append("allele-frequency results lost when annotation failed")
        return problems

    def broken_annotation(*_args, **_kwargs):
        raise RuntimeError("simulated annotation failure")
    scenario("W11", "Optional annotation failure keeps other results",
             [(n, d) for n, d in files_all if n in pooled], ["Changes Over Time"], [],
             patches=[("genomics.integrated_analysis.run_mutation_annotation", broken_annotation)], check=partial_check)

    def no_replicates(text, tables, names, download_id=None):
        models = tables.get("sprint5_uncertainty_models.csv")
        if models is None:
            return ["no uncertainty-model table"]
        calibrated = models[models["Calibration"].astype(str).str.contains("^Calibrated", regex=True)]
        return ["a calibrated rho without technical replicates"] if len(calibrated) else []
    scenario("W12", "No technical replicates: no fabricated calibration", [(n, d) for n, d in files_all if n in pooled],
             [], [], check=no_replicates)

    def grouping_off(text, tables, names, download_id=None):
        status = tables.get("analysis_status.csv")
        if status is None:
            return ["no analysis_status.csv"]
        row = status[status["Analysis"].astype(str).str.contains("group", case=False)]
        if len(row) and row["Status"].astype(str).str.contains("^Ran$|^Completed$", regex=True).any():
            return ["experimental grouping ran by default"]
        return []
    scenario("W13", "Experimental grouping stays off by default", [(n, d) for n, d in files_all if n in pooled], [], [],
             check=grouping_off)

    # Longitudinal example with technical replicates, through the homepage button and the review step.
    started = time.perf_counter()
    with quiet():
        response = web.client.post("/", data={"run_longitudinal_example": "yes"})
        page = response.get_data(as_text=True)
        token = re.search(r'name="token" value="([^"]+)"', page)
        status, result = web.run(token.group(1)) if token else (0, "")
    download_id, names = WebClient.download_names(result)
    problems = [] if "Results overview" in result else ["longitudinal example did not run"]
    if not problems:
        code, data = web.download(download_id, "sprint5_overdispersion_calibration.csv")
        calibration = pd.read_csv(io.BytesIO(data)) if code == 200 else pd.DataFrame()
        if calibration.empty or not calibration["Status"].astype(str).str.contains("replicate", case=False).any():
            problems.append("no replicate calibration attempt recorded")
        code, data = web.download(download_id, "longitudinal_model_results.csv")
        models = pd.read_csv(io.BytesIO(data))
        categories = dict(zip(models["Variant_Key"].str.split(":", n=1).str[1], models["Change_Category"]))
        if not str(categories.get("40:A>G", "")).startswith("Increasing") or \
                not str(categories.get("90:C>T", "")).startswith("Decreasing"):
            problems.append(f"known example trends not recovered: {categories}")
    audit.record(group, "W14", "Longitudinal example (technical replicates) through the homepage and review",
                 FAIL if problems else PASS, True, "40 A>G increasing, 90 C>T decreasing, calibration attempted",
                 f"{len(names)} downloads", "; ".join(problems), seconds=time.perf_counter() - started)

    # Expired or unknown identifiers.
    status, page = web.run("not-a-real-token")
    audit.record(group, "W15", "Expired upload token gives a clear message, no traceback",
                 PASS if "expired" in page.lower() and status < 500 else FAIL, True, "expired message", status)
    code, data = web.download("0" * 32, "analysis_plan.csv")
    audit.record(group, "W16", "Unknown result identifier returns 404", PASS if code == 404 else FAIL, True, 404, code)

    # Command-line equivalence: run_integrated_analysis.py on the same files as W3.
    out = folder / "cli_out"
    command = [sys.executable, str(ROOT / "run_integrated_analysis.py"), "--fasta", str(paths[individual[0]]),
               "--metadata", str(paths[individual[1]]), "--reference", str(paths["audit_reference.fasta"]),
               "--snv", str(paths["audit_pooled_snvs.csv"]), "--positions", str(paths["audit_pooled_base_counts.csv"]),
               "--annotation", str(paths["audit_reference.gb"]), "--output-folder", str(out)]
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=900, env={**os.environ})
    problems = [] if completed.returncode == 0 else [f"CLI exit {completed.returncode}: {completed.stderr[-300:]}"]
    web_tables = results.get("W3", {}).get("tables", {})
    for name, key_columns in [("cross_source_comparison.csv", ["Variant_Key"]),
                              ("longitudinal_model_results.csv", ["Source", "Variant_Key"]),
                              ("sprint5_vaf_observations.csv", ["Sample_ID", "Variant_Key"])]:
        cli_file = next(out.rglob(name), None) if out.exists() else None
        if cli_file is None or name not in web_tables:
            problems.append(f"{name} missing from CLI or website")
            continue
        cli = pd.read_csv(cli_file, low_memory=False)
        numeric = [c for c in cli.columns if c in web_tables[name].columns and pd.api.types.is_numeric_dtype(cli[c])]
        text_columns = [c for c in ("Category", "Change_Category", "Status", "QC_Status") if c in cli.columns]
        equal, detail = frame_equal(cli, web_tables[name], key_columns, key_columns + numeric + text_columns, 1e-9)
        if not equal:
            problems.append(f"{name}: {detail}")
    audit.record(group, "W17", "Command line and website give the same results for the same files",
                 FAIL if problems else PASS, True, "identical tables", detail="; ".join(problems))
    shutil.rmtree(folder, ignore_errors=True)


def dimension_bomb_xlsx(path):
    """A 2-row workbook whose dimension tag claims the whole sheet (A1:XFD1048576)."""

    import openpyxl
    import zipfile

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Sample_ID", "Position", "Ref", "Alt", "Alt_Frequency"])
    sheet.append(["S1", 10, "A", "G", 0.5])
    plain = path.with_suffix(".tmp.xlsx")
    book.save(plain)
    with zipfile.ZipFile(plain) as source, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename.startswith("xl/worksheets/sheet"):
                data = re.sub(rb'<dimension ref="[^"]+"/>', b'<dimension ref="A1:XFD1048576"/>', data)
            target.writestr(item, data)
    plain.unlink()


def shared_strings_bomb_xlsx(path, megabytes=120):
    """A small workbook whose shared-strings part expands to `megabytes` when opened."""

    import openpyxl
    import zipfile

    book = openpyxl.Workbook()
    book.active.append(["Sample_ID", "Note"])
    book.active.append(["S1", "x"])
    plain = path.with_suffix(".tmp.xlsx")
    book.save(plain)
    filler = b"<si><t>" + b"A" * 1000 + b"</t></si>"
    count = megabytes * 1024
    with zipfile.ZipFile(plain) as source, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            if item.filename == "xl/sharedStrings.xml":
                continue
            target.writestr(item, source.read(item.filename))
        target.writestr("xl/sharedStrings.xml",
                        b'<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                        + f'count="{count}" uniqueCount="{count}">'.encode() + filler * count + b"</sst>")
    plain.unlink()


def security_checks(audit):
    import pandas as pd

    import final_audit_data as design

    group = "security"
    web = WebClient()
    client = web.client

    probes = ["../app.py", "..%2fapp.py", "%2e%2e%2fapp.py", "..\\app.py", "....//app.py", "C:\\Windows\\win.ini",
              "/etc/passwd", ".env", "..%2f.env"]
    leaked = []
    for probe in probes:
        for url in (f"/examples/{probe}", f"/results/{'a' * 22}/{probe}"):
            response = client.get(url)
            body = response.get_data()
            if response.status_code == 200 or b"import " in body or b"ANTHROPIC" in body:
                leaked.append(f"{url} -> {response.status_code}")
    audit.record(group, "X1", "Path traversal on example and result routes is refused", FAIL if leaked else PASS,
                 True, "404 for every probe", "; ".join(leaked) or f"{len(probes) * 2} probes refused")

    response = client.post("/review", data={"files": [(io.BytesIO(b"A" * (11 * 1024 * 1024)), "big.csv")]},
                           content_type="multipart/form-data")
    text = response.get_data(as_text=True)
    audit.record(group, "X2", "Uploads over 10 MB get 413 with a readable page, no traceback",
                 PASS if response.status_code == 413 and "Traceback" not in text else FAIL, True, 413,
                 response.status_code)

    folder = Path(tempfile.mkdtemp(prefix="audit_security_"))
    paths, _ = design.write_dataset(folder)
    payload = '<script>alert("audit")</script>'
    formula = '=HYPERLINK("http://example.invalid","x")'
    snv = pd.read_csv(paths["audit_pooled_snvs.csv"])
    snv.loc[snv["Location_Name"].eq("Audit Site A"), "Location_Name"] = payload
    snv.loc[snv["Location_Name"].eq("Audit Site B"), "Location_Name"] = formula
    snv.loc[snv["Location_Name"].eq("Audit Site C"), "Location_Name"] = "Site $\\frac{a$ C"
    files = [("audit_pooled_snvs.csv", snv.to_csv(index=False).encode()),
             ("audit_pooled_base_counts.csv", paths["audit_pooled_base_counts.csv"].read_bytes()),
             ("audit_reference.fasta", paths["audit_reference.fasta"].read_bytes())]
    with quiet():
        _, _, token = web.review(files)
        _, page = web.run(token)
    raw_script = payload in page
    audit.record(group, "X3", "User-supplied text is HTML-escaped on the results page",
                 FAIL if raw_script else PASS, True, "escaped", "raw <script> found" if raw_script else "escaped")
    download_id, names = WebClient.download_names(page)
    risky = []
    for name in names:
        if not name.endswith((".csv", ".xlsx")):
            continue
        code, data = web.download(download_id, name)
        if name.endswith(".csv"):
            frame = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
            for column in frame.columns:
                values = frame[column]
                if values.str.startswith(("=HYPERLINK", "@", "\t=")).any():
                    risky.append(name)
                    break
        else:
            import openpyxl
            book = openpyxl.load_workbook(io.BytesIO(data))
            for sheet in book.worksheets:
                for row in sheet.iter_rows(values_only=True):
                    if any(isinstance(v, str) and v.startswith("=HYPERLINK") for v in row):
                        risky.append(f"{name}:{sheet.title}")
                        break
    audit.record(group, "X4", "Formula-like text is neutralised in every CSV and XLSX download", FAIL if risky else PASS,
                 True, "no live formula", ", ".join(risky[:6]) or f"{len(names)} downloads checked")
    figure_notes = re.findall(r"could not be drawn[^<]{0,120}", page)
    audit.record(group, "X5", "A '$' in a site name does not stop figures from being drawn",
                 FAIL if figure_notes else PASS, True, "all figures drawn", "; ".join(figure_notes[:3]) or "none failed")

    with quiet():
        _, page_a = web.run(web.review(files)[2])
        _, page_b = web.run(web.review(files)[2])
    id_a, _ = WebClient.download_names(page_a)
    id_b, _ = WebClient.download_names(page_b)
    audit.record(group, "X6", "Each analysis gets its own unguessable result identifier",
                 PASS if id_a and id_b and id_a != id_b and len(id_a) >= 22 else FAIL, True,
                 "distinct, >=128-bit", f"{len(id_a or '')} characters, distinct={id_a != id_b}")

    for check_id, name, builder, limit_seconds in [
            ("X7", "Workbook whose dimension tag claims the whole sheet is handled quickly", dimension_bomb_xlsx, 20),
            ("X8", "Workbook with a huge shared-strings part is refused before it is expanded",
             shared_strings_bomb_xlsx, 20)]:
        bomb = folder / f"{check_id}.xlsx"
        builder(bomb)
        command = [sys.executable, str(Path(__file__).resolve()), "--_workload", "review_file", "--_json",
                   str(folder / f"{check_id}.json")]
        started = time.perf_counter()
        try:
            subprocess.run(command + ["--_input", str(bomb)], cwd=ROOT, capture_output=True, text=True,
                           timeout=limit_seconds * 6, env={**os.environ})
            seconds = time.perf_counter() - started
            outcome = json.loads((folder / f"{check_id}.json").read_text(encoding="utf-8"))
        except subprocess.TimeoutExpired:
            seconds, outcome = time.perf_counter() - started, {"timeout": True}
        peak = outcome.get("peak_mb")
        ok = not outcome.get("timeout") and seconds < limit_seconds and (peak is None or peak < 400) \
            and outcome.get("status", 500) < 500
        audit.record(group, check_id, name, PASS if ok else FAIL, True, f"< {limit_seconds} s, < 400 MB, no 500",
                     f"{seconds:.1f} s, peak {peak} MB, status {outcome.get('status')}", outcome.get("message", ""))

    tracked = git_value("grep", "-I", "-l", "-E", "sk-ant-[A-Za-z0-9_-]{20,}")
    ignored = git_value("check-ignore", ".env")
    audit.record(group, "X9", "No credential pattern in tracked files; .env is ignored",
                 PASS if not tracked and ignored == ".env" else FAIL, True, "none; ignored",
                 f"files with pattern: {len(tracked.splitlines())}; .env ignored: {ignored == '.env'}")
    client_text = (ROOT / "literature" / "http_client.py").read_text(encoding="utf-8")
    audit.record(group, "X10", "External HTTP calls keep TLS verification and timeouts",
                 PASS if "verify=False" not in client_text and "timeout" in client_text else FAIL)
    from app import app as flask_app
    audit.record(group, "X11", "Debug mode is off", PASS if not flask_app.debug else FAIL, True, False, flask_app.debug)
    # Final release (F-33, 5.2): headers, proxy-aware paid-request authorization, model endpoint rules.
    headers = flask_app.test_client().get("/").headers
    wanted = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
              "Cache-Control": "no-store"}
    missing = [name for name, value in wanted.items() if headers.get(name) != value]
    csp = headers.get("Content-Security-Policy", "")
    audit.record(group, "X12", "Security headers on every page (CSP with nonce, no-store, no referrer, no framing)",
                 PASS if not missing and "'nonce-" in csp and "frame-ancestors 'none'" in csp else FAIL, True,
                 "all present", f"missing: {missing}; CSP nonce: {'nonce-' in csp}")
    import literature_view
    from unittest.mock import patch as env_patch
    with env_patch.dict(os.environ, {"AI_ACCESS_CODE": "", "RENDER": "", "TRUST_LOOPBACK": ""}):
        proxied = literature_view.live_request_allowed("127.0.0.1", None, {"X-Forwarded-For": "203.0.113.5"})
        local = literature_view.live_request_allowed("127.0.0.1", None, {})
    with env_patch.dict(os.environ, {"AI_ACCESS_CODE": "", "RENDER": "true"}):
        hosted = literature_view.live_request_allowed("127.0.0.1", None, {})
    audit.record(group, "X13", "A proxied or hosted request is never treated as the server computer",
                 PASS if local and not proxied and not hosted else FAIL, True,
                 "local True, proxied False, hosted False", f"local {local}, proxied {proxied}, hosted {hosted}")
    from literature.providers import check_local_model_url
    refused = 0
    for url in ["http://10.0.0.5/v1", "http://user:pw@localhost/", "ftp://localhost/"]:
        try:
            check_local_model_url(url)
        except ValueError:
            refused += 1
    audit.record(group, "X14", "LOCAL_MODEL_URL: plain http only for localhost, no credentials",
                 PASS if refused == 3 else FAIL, True, 3, refused)
    shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------- performance (child processes)


def peak_memory_mb():
    """Peak resident memory of this process, measured by the operating system."""

    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        kernel32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
        if not kernel32.K32GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return None
        return round(counters.PeakWorkingSetSize / 1024 / 1024, 1)
    import resource
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def workload_inputs(name):
    """Input paths for one benchmark workload, or None when its data are unavailable."""

    import final_audit_data as design

    if name.startswith("trace"):
        folder = Path(tempfile.mkdtemp(prefix="audit_perf_"))
        paths, _ = design.write_dataset(folder)
        return {"fasta": paths["audit_individual_sequences.fasta"], "metadata": paths["audit_individual_metadata.csv"],
                "reference": paths["audit_reference.fasta"], "snv": paths["audit_pooled_snvs.csv"],
                "positions": paths["audit_pooled_base_counts.csv"], "annotation": paths["audit_reference.gb"]}
    if name == "longitudinal_example":
        base = ROOT / "examples" / "longitudinal"
        return {"reference": base / "synthetic_longitudinal_reference.fasta", "snv": base / "synthetic_longitudinal_snvs.csv",
                "positions": base / "synthetic_longitudinal_base_counts.csv"}
    if name == "integrated_example":
        # run_pipeline writes its outputs next to its inputs, so the example files are copied first.
        base = ROOT / "examples" / "integrated"
        folder = Path(tempfile.mkdtemp(prefix="audit_perf_"))
        names = {"fasta": "synthetic_individual_sequences.fasta", "metadata": "synthetic_individual_metadata.csv",
                 "reference": "synthetic_reference.fasta", "snv": "synthetic_pooled_snvs.csv",
                 "positions": "synthetic_pooled_base_counts.csv"}
        for file_name in names.values():
            shutil.copyfile(base / file_name, folder / file_name)
        return {role: folder / file_name for role, file_name in names.items()}
    if name.startswith("fontenele"):
        needed = ["FONTENELE_MMC2", "AUDIT_SARS2_REFERENCE"] + (["AUDIT_SARS2_GENBANK"] if name.endswith("annotation") else [])
        if not all(os.environ.get(v) and Path(os.environ[v]).exists() for v in needed):
            return None
        inputs = {"snv": Path(os.environ["FONTENELE_MMC2"]), "reference": Path(os.environ["AUDIT_SARS2_REFERENCE"])}
        if name.endswith("annotation"):
            inputs["annotation"] = Path(os.environ["AUDIT_SARS2_GENBANK"])
        return inputs
    if name == "h5n1":
        if not all(os.environ.get(v) and Path(os.environ[v]).exists() for v in ("AUDIT_H5N1_FASTA", "AUDIT_H5N1_METADATA")):
            return None
        folder = Path(tempfile.mkdtemp(prefix="audit_perf_"))  # outputs are written beside the inputs
        copies = {}
        for role, variable in (("fasta", "AUDIT_H5N1_FASTA"), ("metadata", "AUDIT_H5N1_METADATA")):
            copies[role] = folder / Path(os.environ[variable]).name
            shutil.copyfile(os.environ[variable], copies[role])
        return copies
    if name == "trace_missing_information":
        return None
    return None


def run_workload(name, out, input_path=None):
    """Child-process entry: run one workload and write timings and peak memory as JSON."""

    record = {"workload": name}
    if name == "review_file":
        web = WebClient()
        data = Path(input_path).read_bytes()
        started = time.perf_counter()
        with quiet():
            status, page, _ = web.review([(Path(input_path).name, data)])
        record.update(status=status, seconds=round(time.perf_counter() - started, 2), peak_mb=peak_memory_mb(),
                      message=re.sub(r"\s+", " ", page_text(page))[:200] if status < 500 else "server error")
        Path(out).write_text(json.dumps(record), encoding="utf-8")
        return
    inputs = workload_inputs(name)
    if inputs is None:
        Path(out).write_text(json.dumps({"workload": name, "unavailable": True}), encoding="utf-8")
        return
    from genomics import longitudinal_analysis, report_exports
    from genomics.input_inspection import inspect_file
    from genomics.integrated_analysis import run_integrated_analysis
    from run_pipeline import run_pipeline

    timings = {}
    original = longitudinal_analysis.run_longitudinal_analysis

    def timed_longitudinal(*args, **kwargs):
        started = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            timings["longitudinal_s"] = round(time.perf_counter() - started, 2)

    import genomics.integrated_analysis as integrated
    integrated.run_longitudinal_analysis = timed_longitudinal
    total = time.perf_counter()
    started = time.perf_counter()
    for path in inputs.values():
        inspect_file(Path(path), Path(path).name)
    timings["inspection_s"] = round(time.perf_counter() - started, 2)
    shared = {}
    if "fasta" in inputs:
        started = time.perf_counter()
        with quiet():
            run_pipeline(inputs["fasta"], inputs["metadata"], 0.05, 14, 50, analysis_data=shared)
        timings["alignment_and_distances_s"] = round(time.perf_counter() - started, 2)
    started = time.perf_counter()
    with quiet():
        result = run_integrated_analysis(individual_data=shared.get("samples"), mafft_path=shutil.which("mafft"),
                                         reference_path=inputs.get("reference"), snv_path=inputs.get("snv"),
                                         position_path=inputs.get("positions"), annotation_path=inputs.get("annotation"))
    timings["integrated_analysis_s"] = round(time.perf_counter() - started, 2)
    started = time.perf_counter()
    files, messages = report_exports.report_files(result, [])
    timings["export_s"] = round(time.perf_counter() - started, 2)
    timings["total_s"] = round(time.perf_counter() - total, 2)
    record.update(timings, peak_mb=peak_memory_mb(), figures=len(result["figures"]), tables=len(result["tables"]),
                  table_rows=int(sum(len(t) for t in result["tables"].values() if hasattr(t, "__len__"))),
                  longitudinal_fitted=int((result["tables"].get("longitudinal_model_results.csv", []) is not None) and
                                          sum(result["tables"]["longitudinal_model_results.csv"]["Status"].eq("Fitted"))
                                          if "longitudinal_model_results.csv" in result["tables"] else 0),
                  export_bytes=int(sum(len(c) for c, _ in files.values())), export_messages=messages,
                  mafft=bool(shutil.which("mafft")))
    Path(out).write_text(json.dumps(record, default=str), encoding="utf-8")


def performance_checks(audit):
    folder = Path(tempfile.mkdtemp(prefix="audit_performance_"))
    for name in ("trace", "integrated_example", "longitudinal_example", "h5n1", "fontenele", "fontenele_annotation"):
        target = folder / f"{name}.json"
        command = [sys.executable, str(Path(__file__).resolve()), "--_workload", name, "--_json", str(target)]
        started = time.perf_counter()
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=1800, env={**os.environ})
        if not target.exists():
            audit.record("performance", f"P-{name}", f"Workload {name}", FAIL, True,
                         detail=completed.stderr[-400:], seconds=time.perf_counter() - started)
            continue
        record = json.loads(target.read_text(encoding="utf-8"))
        if record.get("unavailable"):
            audit.record("performance", f"P-{name}", f"Workload {name}", UNAVAILABLE, False,
                         detail="dataset not configured (see the environment variables in --help)")
            continue
        audit.performance.append({k: v for k, v in record.items() if k != "export_messages"})
        audit.record("performance", f"P-{name}", f"Workload {name}: peak {record['peak_mb']} MB, {record['total_s']} s",
                     UNAVAILABLE if record["peak_mb"] is None else PASS if record["peak_mb"] < 512 else WARN, False, "< 512 MB local peak (not a hosted measurement)",
                     f"{record['peak_mb']} MB", json.dumps({k: record[k] for k in record if k.endswith('_s')}))
    shutil.rmtree(folder, ignore_errors=True)


def real_data_checks(audit):
    import pandas as pd

    group = "real_data"
    inputs = workload_inputs("fontenele_annotation") or workload_inputs("fontenele")
    if inputs is None:
        audit.record(group, "R1", "Fontenele 2021 workbook", UNAVAILABLE, True,
                     detail="Set FONTENELE_MMC2 and AUDIT_SARS2_REFERENCE (and AUDIT_SARS2_GENBANK)")
        return
    from genomics.integrated_analysis import run_integrated_analysis

    with quiet():
        result = run_integrated_analysis(reference_path=inputs["reference"], snv_path=inputs["snv"],
                                         annotation_path=inputs.get("annotation"))
    t = result["tables"]
    vaf = t["sprint5_vaf_observations.csv"]
    profiles = t.get("sprint5_temporal_summary.csv")
    observed = {
        "samples": int(t["pooled_samples_with_qc.csv"]["Sample_ID"].nunique()),
        "source_snvs": len(t["pooled_variants_with_qc.csv"]),
        "qc_retained": int(t["pooled_variants_with_qc.csv"]["Analysis_Included"].astype(bool).sum()),
        "uncertainty_observations": int(vaf["Wilson_Lower"].notna().sum()),
        "distinct_annotated_snvs": int(t["sprint5_annotated_mutations.csv"]["Variant_Key"].nunique())
        if "sprint5_annotated_mutations.csv" in t else None,
        "mutation_site_series": int((profiles["Known_Dated_Time_Points"] >= 2).sum()) if profiles is not None else None,
    }
    for key, expected in HISTORICAL_FONTENELE.items():
        audit.record(group, f"R1-{key}", f"Fontenele {key.replace('_', ' ')} (historical {expected})",
                     PASS if observed[key] == expected else WARN, False, expected, observed[key],
                     "historical comparison value, not a hard-coded pass criterion")
    canonical = t["canonical_variant_observations.csv"]
    reconstructed = canonical["Count_Provenance"].astype(str).str.startswith("Reconstructed")
    mislabeled = int((reconstructed & canonical["Measurement_Class"].astype(str).eq("Read counts and depth")).sum())
    audit.record(group, "R2", "Reconstructed counts are never classed as measured read counts",
                 PASS if mislabeled == 0 else FAIL, True, 0, mislabeled)
    method = str(result["summary"].get("population_method", ""))
    audit.record(group, "R3", "Fontenele PCoA without A/C/G/T counts is labelled exploratory",
                 PASS if method.lower().startswith("exploratory") else FAIL, True, "Exploratory ...", method[:80])
    models = t["longitudinal_model_results.csv"]
    fitted = models[models["Status"].eq("Fitted")]
    supported = fitted["Change_Category"].astype(str).str.startswith(("Increasing", "Decreasing")).sum()
    audit.record(group, "R4", "Fontenele longitudinal eligibility and multiple-testing outcome recorded", PASS, False,
                 "", f"{len(models)} mutations, {len(fitted)} fitted, {supported} supported after BH, "
                     f"smallest q {pd.to_numeric(fitted['Q_Value_BH'], errors='coerce').min():.3g}")
    states = t["longitudinal_observations.csv"]["Observation_State"].astype(str)
    unknown = int(states.isin(["Unknown coverage", "Not reported; no base counts to confirm a non-detection"]).sum())
    rule = str(t["sprint5_vaf_observations.csv"]["Frequency_Rounding_Rule"].dropna().astype(str).iloc[0])
    audit.record(group, "R6", "Fontenele count reconstruction uses a rounding rule established by the table (F-16)",
                 PASS if rule.startswith("Significant digits (6)") else FAIL, True, "Significant digits (6): ...",
                 rule[:120])
    audit.record(group, "R5", "Detection-only workbook: unreported values stay unknown (never 0%)",
                 PASS if not (t["longitudinal_observations.csv"]["Observation_State"].eq("Supported non-detection").any()) else FAIL,
                 True, "no supported non-detections without base counts", f"{unknown} observations with no known value (kept unknown)")


# ---------------------------------------------------------------- command line


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog="Groups: " + ", ".join(GROUPS) + ". --browser is recorded as UNAVAILABLE: "
                                            "browser rendering is audited separately with browser automation.")
    parser.add_argument("--quick", action="store_true", help="environment, scientific, trace integration, web scenarios, "
                        "security (no full test suite, no real data, no performance)")
    parser.add_argument("--full", action="store_true", help="every group, including the full unittest suite")
    for name in ("scientific", "integration", "web", "security", "performance", "real-data", "tests"):
        parser.add_argument(f"--{name}", action="store_true", help=f"run the {name} group")
    parser.add_argument("--browser", action="store_true", help="record browser checks (done by external automation)")
    parser.add_argument("--offline", action="store_true", help="never contact external services (the runner makes "
                        "no live requests in any mode; recorded for the report)")
    parser.add_argument("--test-pattern", default="test_*.py", help="unittest discovery pattern")
    parser.add_argument("--out", default=None, help="output folder (default validation/final_audit_results/runs/<time>)")
    parser.add_argument("--_collect-tests", dest="collect_tests", help=argparse.SUPPRESS)
    parser.add_argument("--_pattern", dest="pattern", default="test_*.py", help=argparse.SUPPRESS)
    parser.add_argument("--_workload", dest="workload", help=argparse.SUPPRESS)
    parser.add_argument("--_json", dest="workload_json", help=argparse.SUPPRESS)
    parser.add_argument("--_input", dest="workload_input", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.collect_tests:
        collect_tests(args.collect_tests, args.pattern)
        return 0
    if args.workload:
        run_workload(args.workload, args.workload_json, args.workload_input)
        return 0

    chosen = {name for name in ("scientific", "integration", "web", "security", "performance", "real_data", "tests")
              if getattr(args, name)}
    if args.full:
        chosen |= {"scientific", "integration", "web", "security", "performance", "real_data", "tests"}
    if args.quick or not chosen:
        chosen |= {"scientific", "integration", "web", "security"}
    started = datetime.now(timezone.utc)
    out = Path(args.out) if args.out else VALIDATION / "final_audit_results" / "runs" / started.strftime("%Y%m%dT%H%M%SZ")
    config = {"groups": sorted(chosen), "browser": args.browser, "offline": True,
              "test_pattern": args.test_pattern, "ai_enrichment_enabled": False}
    audit = Audit(out, config)
    install_paid_request_guard(audit)
    audit.log(f"Audit output: {out}")
    check_environment(audit)
    if "tests" in chosen:
        run_unittests(audit, args.test_pattern, "suite")
    if "scientific" in chosen:
        scientific_checks(audit)
    if "integration" in chosen:
        audit.guarded("integration", "I", "Trace dataset", lambda: trace_checks(audit))
    if "web" in chosen:
        audit.guarded("web", "W", "Website scenarios", lambda: web_checks(audit))
    if "security" in chosen:
        audit.guarded("security", "X", "Security checks", lambda: security_checks(audit))
    if "performance" in chosen:
        audit.guarded("performance", "P", "Performance", lambda: performance_checks(audit))
    if "real_data" in chosen:
        audit.guarded("real_data", "R", "Real datasets", lambda: real_data_checks(audit))
    if args.browser:
        audit.record("browser", "B", "Browser rendering", UNAVAILABLE, False,
                     detail="Not run by this script; see docs/final_audit_screenshots/ and the audit report.")
    audit.record("security", "X-paid", "No Anthropic client was constructed during the audit",
                 FAIL if audit.paid_attempts else PASS, True, 0, len(audit.paid_attempts))
    summary = audit.write(started)
    audit.log(f"Checks: {summary['check_counts']}; tests: {summary['test_counts']}; exit {summary['exit_status']}")
    return summary["exit_status"]


if __name__ == "__main__":
    sys.exit(main())
