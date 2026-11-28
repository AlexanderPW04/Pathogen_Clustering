"""Compare the CSV outputs of two checkouts of this application on the same inputs.

Used by the final system audit (Phase 17): the baseline is a separate Git worktree
of the recovery commit, so the current checkout is never modified.

    python validation/compare_with_baseline.py BASELINE_FOLDER OUTPUT_FOLDER

Datasets: the SYNTHETIC trace dataset (validation/final_audit_data.py), the bundled
integrated and longitudinal examples, and, when FONTENELE_MMC2 and
AUDIT_SARS2_REFERENCE / AUDIT_SARS2_GENBANK are set, the Fontenele et al. (2021)
workbook. Every CSV is compared: file set, row count, columns, and values (numbers
with an absolute tolerance of 1e-9, text exactly). Each difference is written to
baseline_comparison.csv for classification in the audit report.
"""

import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "validation"))
TOLERANCE = 1e-9


def datasets():
    import final_audit_data as design

    folder = Path(tempfile.mkdtemp(prefix="audit_compare_"))
    paths, _ = design.write_dataset(folder)
    integrated = ROOT / "examples" / "integrated"
    longitudinal = ROOT / "examples" / "longitudinal"
    items = {
        "trace": ["--fasta", paths["audit_individual_sequences.fasta"], "--metadata", paths["audit_individual_metadata.csv"],
                  "--reference", paths["audit_reference.fasta"], "--snv", paths["audit_pooled_snvs.csv"],
                  "--positions", paths["audit_pooled_base_counts.csv"], "--annotation", paths["audit_reference.gb"]],
        # Each source alone (final release, Phase 7.2): combining must not change either source's own values.
        "trace_individual_only": ["--fasta", paths["audit_individual_sequences.fasta"],
                                  "--metadata", paths["audit_individual_metadata.csv"],
                                  "--reference", paths["audit_reference.fasta"],
                                  "--annotation", paths["audit_reference.gb"]],
        "trace_pooled_only": ["--reference", paths["audit_reference.fasta"], "--snv", paths["audit_pooled_snvs.csv"],
                              "--positions", paths["audit_pooled_base_counts.csv"],
                              "--annotation", paths["audit_reference.gb"]],
        "integrated_example": ["--example"],
        "longitudinal_example": ["--reference", longitudinal / "synthetic_longitudinal_reference.fasta",
                                 "--snv", longitudinal / "synthetic_longitudinal_snvs.csv",
                                 "--positions", longitudinal / "synthetic_longitudinal_base_counts.csv"],
    }
    del integrated
    if os.environ.get("FONTENELE_MMC2") and os.environ.get("AUDIT_SARS2_REFERENCE"):
        fontenele = ["--snv", os.environ["FONTENELE_MMC2"], "--reference", os.environ["AUDIT_SARS2_REFERENCE"]]
        items["fontenele"] = fontenele
        if os.environ.get("AUDIT_SARS2_GENBANK"):
            items["fontenele_annotation"] = fontenele + ["--annotation", os.environ["AUDIT_SARS2_GENBANK"]]
    return items


def run(checkout, arguments, out):
    command = [sys.executable, str(Path(checkout) / "run_integrated_analysis.py"), *map(str, arguments),
               "--output-folder", str(out)]
    env = {**os.environ, "AI_ENRICHMENT_ENABLED": "false", "ANTHROPIC_API_KEY": "", "GEONAMES_USERNAME": "",
           "PYTHONPATH": str(checkout)}
    completed = subprocess.run(command, cwd=checkout, capture_output=True, text=True, timeout=1800, env=env)
    return completed.returncode, completed.stderr[-500:]


def compare_tables(name, old, new):
    """Rows of differences between two versions of one CSV."""

    rows = []
    if list(old.columns) != list(new.columns):
        added = [c for c in new.columns if c not in old.columns]
        removed = [c for c in old.columns if c not in new.columns]
        rows.append({"File": name, "Kind": "columns", "Detail": f"added {added}; removed {removed}"})
    if len(old) != len(new):
        rows.append({"File": name, "Kind": "row count", "Detail": f"{len(old)} -> {len(new)}"})
        return rows
    for column in [c for c in old.columns if c in new.columns]:
        a, b = old[column], new[column]
        numeric_a, numeric_b = pd.to_numeric(a, errors="coerce"), pd.to_numeric(b, errors="coerce")
        both_numeric = numeric_a.notna() == a.notna()
        if both_numeric.all() and (numeric_b.notna() == b.notna()).all() and a.notna().any():
            x, y = numeric_a.to_numpy(dtype=float), numeric_b.to_numpy(dtype=float)
            same = (np.isnan(x) & np.isnan(y)) | (np.abs(x - y) <= TOLERANCE)
            if not same.all():
                worst = float(np.nanmax(np.abs(x - y)))
                rows.append({"File": name, "Kind": "numeric", "Column": column, "Rows_Changed": int((~same).sum()),
                             "Detail": f"max abs difference {worst:.3g}"})
        else:
            changed = a.fillna("<NA>").astype(str) != b.fillna("<NA>").astype(str)
            if changed.any():
                index = int(np.argmax(changed.to_numpy()))
                rows.append({"File": name, "Kind": "text", "Column": column, "Rows_Changed": int(changed.sum()),
                             "Detail": f"e.g. {str(a.iloc[index])[:80]!r} -> {str(b.iloc[index])[:80]!r}"})
    return rows


def main():
    baseline, output = Path(sys.argv[1]), Path(sys.argv[2])
    output.mkdir(parents=True, exist_ok=True)
    differences, summary = [], []
    for name, arguments in datasets().items():
        folders = {}
        for label, checkout in (("baseline", baseline), ("current", ROOT)):
            folders[label] = output / name / label
            code, error = run(checkout, arguments, folders[label])
            if code != 0:
                summary.append({"Dataset": name, "Version": label, "Status": f"exit {code}: {error}"})
        old_files = {p.relative_to(folders["baseline"]).as_posix(): p for p in folders["baseline"].rglob("*.csv")}
        new_files = {p.relative_to(folders["current"]).as_posix(): p for p in folders["current"].rglob("*.csv")}
        identical = changed = 0
        for missing in sorted(set(old_files) - set(new_files)):
            differences.append({"Dataset": name, "File": missing, "Kind": "removed file"})
        for added in sorted(set(new_files) - set(old_files)):
            differences.append({"Dataset": name, "File": added, "Kind": "added file"})
        for file in sorted(set(old_files) & set(new_files)):
            if old_files[file].read_bytes() == new_files[file].read_bytes():
                identical += 1
                continue
            old = pd.read_csv(old_files[file], dtype=str, keep_default_na=False, na_values=[""])
            new = pd.read_csv(new_files[file], dtype=str, keep_default_na=False, na_values=[""])
            rows = compare_tables(file, old, new)
            changed += 1
            for row in rows or [{"File": file, "Kind": "bytes only", "Detail": "same values, different bytes"}]:
                differences.append({"Dataset": name, **row})
        summary.append({"Dataset": name, "Version": "both", "Status": "compared", "Shared_CSVs": len(set(old_files) & set(new_files)),
                        "Identical": identical, "Changed": changed, "Added": len(set(new_files) - set(old_files)),
                        "Removed": len(set(old_files) - set(new_files))})
        print(summary[-1], flush=True)
    for name, rows in (("baseline_comparison.csv", differences), ("baseline_summary.csv", summary)):
        columns = list(dict.fromkeys(k for row in rows for k in row)) or ["Dataset"]
        with open(output / name, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
