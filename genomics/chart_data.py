"""Data for the interactive results charts: values copied from the analysis outputs, drawn in the browser.

Nothing here calculates science. Every payload copies rows of a table or model output that the analysis
already produced, so a hover shows exactly the stored value. The browser only draws, filters, sorts, and
bins for display; changing what a model uses goes through the explicit re-run (app.py), which calls the
same model functions again.

A payload is built only when the analysis drew the matching static chart, so an interactive chart appears
exactly where a static one does (the static PNG stays for printing, the PDF report, and as a fallback).

The payloads are stored with the result's other files (compressed, in memory, for the same 10 minutes)
under names starting with CHART_PREFIX, and they are never listed as downloads. Per-mutation series are
split into small chunks that the browser fetches only when a mutation is selected.
"""

import json
import pickle

import numpy as np
import pandas as pd

from genomics.diversity_analysis import EXPLORATORY_ORDINATION
from genomics.figures import BASE_COLORS, CATEGORICAL, OTHER_GRAY, expected_width
from genomics.frequency_uncertainty import wilson_interval
from genomics.longitudinal_analysis import ESTIMATE_FIGURE_LIMIT, annotation_lookup
from genomics.longitudinal_figures import CATEGORY_COLORS, TAKEAWAYS, mixed_mean_band
from genomics.vaf_trends import choose_series, unknown_dates

CHART_PREFIX = "_chart/"
RERUN_INPUTS = CHART_PREFIX + "rerun_inputs.pickle"
CHUNK_KEYS = 20  # mutations per series file: small fetches, few stored entries
POSITION_DEPTH_LINE = 10  # the 10x line of the static read-depth chart's right panel
WIDTH_CLASSES = [0.02, 0.1]  # the static vaf_depth chart's interval-width classes
EXPECTED_WIDTH_VAFS = [0.02, 0.2, 0.5]
TIME_SERIES_PANELS = 6  # the static descriptive chart's default series (genomics.depth_aware_analysis)

RESULT_FIELDS = ["Source", "Variant_Key", "Gene", "Amino_Acid_Change", "Consequence", "Estimand", "Status",
                 "Reason_Not_Fitted", "Change_Category", "Units", "Biological_Observations", "Sampling_Events",
                 "Dates", "First_Date", "Last_Date", "Unknown_Observations", "Slope_Log_Odds_Per_30_Days",
                 "Slope_SE", "Slope_CI_Lower", "Slope_CI_Upper", "Fitted_Change_Percentage_Points",
                 "Fitted_Change_CI_Lower", "Fitted_Change_CI_Upper", "P_Value", "Q_Value_BH", "Tests_In_Family",
                 "Site_Slope_Test_P", "Mixed_Model", "Site_Trajectory_Note"]
OBSERVATION_FIELDS = ["Sample_ID", "Specimen_ID", "Library_ID", "Location_Name", "Collection_Date",
                      "Observation_State", "VAF", "Alt_Reads", "Usable_Depth", "Count_Source", "Wilson_Lower",
                      "Wilson_Upper", "Model_Use"]
CURVE_FIELDS = ["Unit", "Date", "Fitted_Percent", "Lower_Percent", "Upper_Percent"]


def plain(value):
    """One value as JSON: dates as YYYY-MM-DD, missing values as null (never 0), numbers unchanged."""

    if isinstance(value, str):
        return value
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        stamp = pd.Timestamp(value)
        return None if pd.isna(stamp) else stamp.strftime("%Y-%m-%d")
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if value is pd.NA:
        return None
    return str(value)


def column_values(series):
    """A column as JSON values; whole-column conversion for dates and plain numbers (same results as plain)."""

    if pd.api.types.is_datetime64_any_dtype(series):
        return series.dt.strftime("%Y-%m-%d").astype(object).where(series.notna(), None).tolist()
    if series.dtype.kind == "f":  # NaN and infinities are missing values, never 0
        values = series.to_numpy(dtype=float, na_value=np.nan)
        return pd.Series(values, dtype=object).where(np.isfinite(values), None).tolist()
    if isinstance(series.dtype, np.dtype) and series.dtype.kind in "iub":  # NumPy integers and booleans: never missing
        return series.tolist()
    return [plain(value) for value in series.tolist()]


def columns(frame, names):
    """{column: [values]} for the listed columns that exist (column arrays are compact and plot directly)."""

    return {name: column_values(frame[name]) for name in names if name in frame.columns}


def grouped_columns(frame, keys, names):
    """{group key: {column: [values]}}: each column converted once, then sliced per group (row order kept)."""

    if frame is None or frame.empty:
        return {}
    converted = columns(frame, names)
    groups = frame.groupby(keys, sort=False).indices
    return {group: {name: [values[index] for index in positions] for name, values in converted.items()}
            for group, positions in groups.items()}


def encode(payload):
    return json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")


def site_list(result):
    """Every documented sampling site, sorted: one fixed color and marker per site across all charts."""

    names = set()
    for frame in [(result.get("pooled") or {}).get("samples"), result["tables"].get("sample_locations.csv")]:
        if frame is not None and "Location_Name" in frame:
            names.update(str(value) for value in frame["Location_Name"].dropna() if str(value).strip())
    return sorted(names)


# ---------------------------------------------------------------------------
# Changes over time (Sprint 6): model results, per-mutation series, bands
# ---------------------------------------------------------------------------

def band_entry(info, rounds_note):
    """The mixed-model mean and bootstrap band for one charted mutation, or why it is not drawn."""

    if info is None:
        return None, rounds_note
    band, mixed = info["band"], info["mixed"]
    if band is None:
        return None, "Not computed: the mixed-effects model was not fitted for this mutation (" + \
            (mixed.get("reason") or "too few sites with three or more dates") + ")."
    if band.get("low") is None:
        if band.get("invalid_limit"):
            return None, "Not computed: invalid server time-limit setting. The trend results are unchanged."
        if band.get("time_limit") is not None:
            return None, (f"Not computed within this server's time limit ({band['time_limit']:g} s for all bands). "
                          "The trend results are unchanged.")
        return None, f"Not drawn: {band['failures']} of {band['rounds']} site resamples failed (more than 10%)."
    curve = mixed_mean_band(band, mixed, info["first_date"])
    return ({**columns(curve, ["Date", "Mean_Percent", "Lower_Percent", "Upper_Percent"]),
             "rounds": band["rounds"], "failures": band["failures"], "model": mixed.get("model", "")}, "")


def individual_series(counts):
    """Carrier counts per mutation and date with the same 95% Wilson bars the static chart draws."""

    if counts is None or counts.empty:
        return {}
    lower, upper = wilson_interval(counts["Carriers"].astype(float), counts["Callable_Sequences"].astype(float))
    table = counts[["Variant_Key", "Collection_Date", "Carriers", "Callable_Sequences"]].copy()
    table["Wilson_Lower"], table["Wilson_Upper"] = np.asarray(lower, dtype=float), np.asarray(upper, dtype=float)
    return grouped_columns(table, "Variant_Key", ["Collection_Date", "Carriers", "Callable_Sequences",
                                                  "Wilson_Lower", "Wilson_Upper"])


def longitudinal_files(result):
    tables = result["tables"]
    results = tables.get("longitudinal_model_results.csv")
    if results is None or results.empty:
        return {}
    summary = result.get("longitudinal") or {}
    observations = tables.get("longitudinal_observations.csv")
    counts = tables.get("longitudinal_individual_carriers.csv")
    curves = tables.get("longitudinal_trajectories.csv")
    bands = result.get("chart_inputs", {}).get("longitudinal_bands", {})
    by_key = grouped_columns(observations, "Variant_Key", OBSERVATION_FIELDS)
    carriers = individual_series(counts)
    curve_groups = grouped_columns(curves, ["Source", "Variant_Key"], CURVE_FIELDS)
    charted = len(bands)
    not_charted = (f"Not computed: the site-bootstrap band is computed only for the {charted} charted mutation(s), "
                   "because it refits the model many times." if charted else "")
    ids = [f"{source}|{key}" for source, key in zip(results["Source"], results["Variant_Key"])]
    files, chunk, chunk_of = {}, {}, {}

    def flush():
        if chunk:
            files[f"{CHART_PREFIX}longitudinal/{len(files)}.json"] = encode(chunk.copy())
            chunk.clear()

    for identifier, source, key in zip(ids, results["Source"], results["Variant_Key"]):
        if source == "Pooled samples":
            entry = {"observations": by_key.get(key, {})}
            entry["band"], entry["band_status"] = band_entry(bands.get(key), not_charted)
        else:
            entry = {"counts": carriers.get(key, {}), "band": None, "band_status": ""}
        entry["curves"] = curve_groups.get((source, key), {})
        chunk[identifier] = entry
        chunk_of[identifier] = len(files)
        if len(chunk) >= CHUNK_KEYS:
            flush()
    flush()
    families = {}
    for source in results["Source"].unique():
        rows = results[results["Source"].eq(source)]
        families[source] = {"tests": int(rows["Tests_In_Family"].max()) if rows["Tests_In_Family"].notna().any()
                            else 0, "estimand": str(rows["Estimand"].iloc[0]), "mutations": len(rows),
                            "fitted": int(rows["Status"].eq("Fitted").sum())}
    index = {"results": {"Id": ids, **columns(results, RESULT_FIELDS)}, "chunks": chunk_of, "families": families,
             "default": [f"{item['source']}|{item['key']}" for item in summary.get("selector", []) if item.get("key")],
             "estimate_limit": ESTIMATE_FIGURE_LIMIT, "band_note": summary.get("band_note", ""),
             "takeaways": TAKEAWAYS, "category_colors": CATEGORY_COLORS,
             "rerun": RERUN_INPUTS.replace(CHART_PREFIX, "") if observations is not None or counts is not None
             else None}
    files[CHART_PREFIX + "longitudinal.json"] = encode(index)
    files[RERUN_INPUTS] = pickle.dumps({"observations": observations, "counts": counts,
                                        "annotation": annotation_lookup(tables)}, protocol=pickle.HIGHEST_PROTOCOL)
    return files


# ---------------------------------------------------------------------------
# Other charts
# ---------------------------------------------------------------------------

def genome_files(result, modeled):
    positions = result["tables"].get("variant_positions.csv")
    if positions is None or positions.empty:
        return {}
    table = positions.copy()
    annotated = result["tables"].get("sprint5_annotated_mutations.csv")
    if annotated is not None and len(annotated):
        lookup = annotated.drop_duplicates("Variant_Key").set_index("Variant_Key")
        for column in ["Genes", "Amino_Acid_Changes", "Consequence_Category"]:
            if column in lookup:
                table[column] = table["Variant_Key"].map(lookup[column])
    table["Time_Course"] = table["Variant_Key"].map(modeled)
    bands = result.get("chart_inputs", {}).get("genome_bands") or []
    payload = {"positions": columns(table, list(table.columns)),
               "bands": [[str(name), int(start), int(end)] for name, start, end in bands],
               "base_colors": BASE_COLORS}
    return {CHART_PREFIX + "genome_positions.json": encode(payload)}


def sampling_files(result):
    located = result["tables"].get("sample_locations.csv")
    if located is None or located.empty:
        return {}
    table = located.copy()
    precision = []
    for frame in [(result.get("pooled") or {}).get("samples"), (result.get("individual") or {}).get("samples")]:
        if frame is not None and "Collection_Date_Status" in frame:
            precision.append(frame[[name for name in ["Sample_ID", "Collection_Date_Original",
                                                      "Collection_Date_Status"] if name in frame]])
    if precision:
        extra = pd.concat(precision, ignore_index=True)
        extra["Sample_ID"] = extra["Sample_ID"].astype(str)
        extra = extra.drop_duplicates("Sample_ID").set_index("Sample_ID")
        for column in extra.columns:
            table[column] = table["Sample_ID"].astype(str).map(extra[column])
    return {CHART_PREFIX + "sampling_timeline.json": encode({"samples": columns(table, list(table.columns))})}


def value_counts(values):
    counts = pd.Series(values).value_counts().sort_index()
    return {"value": [plain(value) for value in counts.index], "count": [int(count) for count in counts]}


def depth_files(result):
    pooled = result.get("pooled")
    if pooled is None:
        return {}
    variants = pooled["variants"]
    depths = pd.to_numeric(variants["Read_Depth"], errors="coerce")
    known = depths.notna() & depths.gt(0)
    included = variants["Analysis_Included"].astype(bool)
    payload = {"records": {"retained": value_counts(depths[known & included]),
                           "excluded": value_counts(depths[known & ~included]),
                           "without_depth": int((~known).sum()), "total": len(variants)},
               "minimum": result["settings"].get("min_variant_depth")}
    table = pooled.get("position_table")
    if table is not None and not table.empty:
        values = table["Depth"].to_numpy(dtype=float)
        payload["positions"] = {"depths": value_counts(values[values > 0]), "zero": int((values == 0).sum()),
                                "total": int(len(values)), "line": POSITION_DEPTH_LINE}
    return {CHART_PREFIX + "depth_distribution.json": encode(payload)}


def vaf_depth_files(result):
    evidence = result["tables"].get("sprint5_vaf_observations.csv")
    if evidence is None or evidence.empty:
        return {}
    data = evidence[evidence["Wilson_Lower"].notna() & evidence["Counted_Once"]]
    depth = data["Total_Depth"].astype(float)
    grid = np.geomspace(max(1.0, depth.min() if len(data) else 10), max(20.0, depth.max() if len(data) else 1000), 120)
    payload = {"points": columns(data, ["Sample_ID", "Variant_Key", "Location_Name", "Collection_Date",
                                        "Total_Depth", "Alt_Read_Count", "VAF", "Wilson_Lower", "Wilson_Upper",
                                        "Interval_Width", "Alt_Count_Source", "Count_Reconstruction",
                                        "Interval_Status"]),
               "expected": [{"vaf": vaf, "depth": grid.tolist(),
                             "width": [plain(value) for value in np.asarray(expected_width(vaf, grid), dtype=float)]}
                            for vaf in EXPECTED_WIDTH_VAFS],
               "width_classes": WIDTH_CLASSES, "minimum": result["settings"].get("min_variant_depth")}
    return {CHART_PREFIX + "vaf_depth.json": encode(payload)}


def vaf_series_files(result):
    points = result.get("chart_inputs", {}).get("vaf_points")
    summary = result["tables"].get("sprint5_temporal_summary.csv")
    matrix = result["tables"].get("pooled_observation_matrix.csv")
    if points is None or points.empty or summary is None or summary.empty:
        return {}
    series = summary[summary["Known_Dated_Time_Points"] >= 1]
    unknown = unknown_dates(matrix, list(series[["Variant_Key", "Location_Name"]].itertuples(index=False, name=None)))
    point_groups = grouped_columns(points, "Variant_Key", ["Sample_ID", "Location_Name", "Collection_Date", "VAF",
                                                           "Alt_Read_Count", "Total_Depth", "Wilson_Lower",
                                                           "Wilson_Upper", "Interval_Status", "State",
                                                           "BetaBinomial_Lower", "BetaBinomial_Upper"])
    unknown_groups = grouped_columns(unknown, "Variant_Key", ["Sample_ID", "Location_Name", "Collection_Date",
                                                              "Status"])
    files, chunk, chunk_of = {}, {}, {}
    for key in series["Variant_Key"].drop_duplicates():
        chunk[key] = {"points": point_groups.get(key, {}), "unknown": unknown_groups.get(key, {})}
        chunk_of[key] = len(files)
        if len(chunk) >= CHUNK_KEYS:
            files[f"{CHART_PREFIX}vaf_series/{len(files)}.json"] = encode(chunk)
            chunk = {}
    if chunk:
        files[f"{CHART_PREFIX}vaf_series/{len(files)}.json"] = encode(chunk)
    index = {"series": columns(series, ["Variant_Key", "Location_Name", "Known_Dated_Time_Points",
                                        "Series_Status"]),
             "default": [list(item) for item in choose_series(summary, TIME_SERIES_PANELS)], "chunks": chunk_of}
    files[CHART_PREFIX + "vaf_series.json"] = encode(index)
    return files


def pcoa_files(result):
    population = result.get("population")
    table = result["tables"].get("pcoa_coordinates.csv")
    if not population or table is None or table.empty:
        return {}
    pcoa = population["pcoa"]
    coordinates = np.asarray(pcoa["coordinates"], dtype=float)
    axes = min(6, coordinates.shape[1]) if coordinates.ndim == 2 else 0
    explained = [float(value) for value in np.asarray(pcoa["explained"], dtype=float)[:axes]]
    payload = {"samples": columns(table, ["Sample_ID", "Collection_Date", "Location_Name"]),
               # Axes 1-2 are the stored table's columns; further axes are the same decomposition's coordinates.
               "axes": [columns(table, [f"PCoA_{index + 1}"])[f"PCoA_{index + 1}"] if f"PCoA_{index + 1}" in table
                        else [plain(value) for value in coordinates[:, index]] for index in range(axes)],
               "explained": explained, "negative_eigenvalues": int(pcoa.get("negative_eigenvalues", 0)),
               "method": population["method"], "exploratory": population["method"] == EXPLORATORY_ORDINATION}
    return {CHART_PREFIX + "pcoa.json": encode(payload)}


def chart_files(result):
    """{stored name: (bytes, media type)} for every interactive chart whose static chart exists (empty when none)."""

    figures = result["figures"]
    files = {}
    if "longitudinal_estimates" in figures or any(name.startswith("longitudinal_") for name in figures):
        files.update(longitudinal_files(result))
    results = result["tables"].get("longitudinal_model_results.csv")
    modeled = {}
    if results is not None and len(results):
        for source, key in zip(results["Source"], results["Variant_Key"]):
            modeled.setdefault(key, f"{source}|{key}")  # pooled first when a mutation is in both sources
    builders = {"genome_positions": lambda: genome_files(result, modeled),
                "sampling_timeline": lambda: sampling_files(result),
                "depth_distribution": lambda: depth_files(result),
                "vaf_depth": lambda: vaf_depth_files(result),
                "vaf_time_series": lambda: vaf_series_files(result),
                "pcoa": lambda: pcoa_files(result)}
    for name, build in builders.items():
        if name in figures:
            files.update(build())
    charts = sorted({name.split("/")[1].split(".")[0] for name in files if name.endswith(".json")
                     and name.count("/") == 1})
    if charts:
        files[CHART_PREFIX + "meta.json"] = encode({"charts": charts, "sites": site_list(result),
                                                    "categorical": CATEGORICAL, "other_gray": OTHER_GRAY})
    # (content, media type) pairs, like the other stored result files.
    return {name: (content, "application/json" if name.endswith(".json") else "application/octet-stream")
            for name, content in files.items()}
