"""Longitudinal Monitoring: repeated genomic observations, growth-curve models, and change categories.

This step runs after the existing pooled, individual, cross-source, and
annotation steps and only reads their outputs, so no earlier value changes.

Observation identities (never merged with one another):

- mutation: Variant_Key = Reference_ID:Position:Ref:Alt, so different
  references, genome segments, and alleles stay separate;
- sampling site: Location_Name, the longitudinal unit for pooled data;
- biological specimen: Specimen_ID when supplied, otherwise the Sample_ID;
- sequencing library: each pooled Sample_ID. Libraries that share a
  Specimen_ID are technical replicates of one specimen: their read counts
  are added together into ONE biological observation;
- two specimens from the same site and date stay two biological
  observations in the tables (they are never assumed to be replicates), but
  the count model adds them into ONE sampling event (site and date): they
  share that date's true frequency, and fitting them as independent made
  the model overconfident (final release, audit F-38; null false-positive
  rate 0.15-0.21 instead of about 0.05 in validation/longitudinal_safeguards.py);
- individual sequences: each is one sequenced sample; repeated sequences are
  never assumed to come from the same patient.

Rules: only known values enter a model (a missing variant row is never 0);
dates are the actual collection dates (never evenly spaced, never upload
dates, never invented); observations without a date or a documented site
stay in the observation table with the reason they were not modeled.
"""

import os
import time

import numpy as np
import pandas as pd

from genomics import longitudinal as L
from genomics import longitudinal_figures as figures
from genomics.frequency_uncertainty import wilson_interval
from genomics.unified_schema import (COVERAGE_UNKNOWN, COVERED_NOT_DETECTED, EXCLUDED_BY_QC, LOW_COVERAGE,
                                     NOT_COVERED)
from genomics.vaf_trends import COUNTED_NOT_CALLED, DETECTED, NON_DETECTION, known_points

MODEL_BUDGET = 2000  # mutations modeled per source; the rest are listed as "not modeled: budget"
SELECTOR_LIMIT = 8  # mutation charts drawn for the selector
ESTIMATE_FIGURE_LIMIT = 30
MIN_INDIVIDUAL_SEQUENCES = 10
# A server can switch the models off (LONGITUDINAL_MODELS=off) if they exceed its memory: the observations,
# descriptive trends, and every other analysis stay, and each mutation says why it was not modeled.
MODELS_OFF = ("Longitudinal models are switched off on this server (LONGITUDINAL_MODELS=off) to save memory; "
              "descriptive trends are still shown")


def models_enabled():
    return os.environ.get("LONGITUDINAL_MODELS", "on").strip().lower() not in {"off", "0", "false", "no"}


# A slow server can limit the time spent on the optional mixed-model bootstrap bands of the trajectory
# charts (LONGITUDINAL_BAND_SECONDS: one budget in seconds shared by all bands of one analysis; final
# release, finding F-42: on the free hosted instance the bands alone kept the longitudinal example from
# finishing). Unset or blank means no limit, as on a local computer or the command line; 0 skips the bands.
# A value that is set but is not a finite number >= 0 is treated as 0 and reported, so a mistyped hosted
# setting never means unlimited work. The deadline is checked before each bootstrap refit, so one refit
# that is already running can end after it (a cooperative limit, not a strict wall-clock guarantee).
# Bands not finished in time are discarded, never drawn from fewer resamples; the models, slopes,
# intervals, adjusted p-values, categories, and findings never use the bands.
BAND_LIMIT_VARIABLE = "LONGITUDINAL_BAND_SECONDS"


def band_time_limit():
    """(seconds, invalid): seconds is None for no limit (unset or blank); an invalid setting gives (0.0, True)."""

    text = (os.environ.get(BAND_LIMIT_VARIABLE) or "").strip()
    if not text:
        return None, False
    try:
        seconds = float(text)
    except ValueError:
        return 0.0, True
    if not np.isfinite(seconds) or seconds < 0:
        return 0.0, True
    return seconds, False


def band_time_limit_note(skipped, limit, invalid=False):
    reason = (f"the server setting {BAND_LIMIT_VARIABLE} is not a number of seconds of 0 or more, so the "
              "optional bands were skipped" if invalid else
              f"this server's time limit of {limit:g} s ({BAND_LIMIT_VARIABLE}, shared by all bands of this "
              "analysis; it does not limit the rest of the analysis) was reached")
    return (f"{skipped} optional mixed-model confidence band(s) were not computed: {reason}. The fitted trend "
            "results (slopes, confidence intervals, adjusted p-values, change categories, and connected "
            "findings) are unchanged. Running the analysis on a local computer without this limit computes "
            "every band.")

STATE_NAMES = {
    DETECTED: "Mutation detected",
    NON_DETECTION: "Supported non-detection",
    COUNTED_NOT_CALLED: "Alternative reads in base counts (not called)",
    LOW_COVERAGE: "Insufficient coverage",
    NOT_COVERED: "Insufficient coverage",
    COVERAGE_UNKNOWN: "Unknown coverage",
    EXCLUDED_BY_QC: "Excluded by QC",
    COVERED_NOT_DETECTED: "Not reported; no base counts to confirm a non-detection",
}
KNOWN_STATES = {"Mutation detected", "Supported non-detection", "Alternative reads in base counts (not called)"}
STATE_ORDER = ["Mutation detected", "Alternative reads in base counts (not called)", "Supported non-detection",
               "Not reported; no base counts to confirm a non-detection", "Unknown coverage",
               "Insufficient coverage", "Excluded by QC"]

POOLED_ESTIMAND = ("Change over time in the proportion of usable reads carrying the alternative allele (VAF) "
                   "at documented sampling sites; not infection prevalence.")
INDIVIDUAL_ESTIMAND = ("Change over time in the proportion of callable individual sequences that carry the "
                       "mutation; not infection prevalence, and not comparable with pooled VAF.")
OBSERVATION_COLUMNS = [
    "Variant_Key", "Reference_ID", "Position", "Ref", "Alt", "Location_Name", "Specimen_ID", "Sample_ID",
    "Library_ID", "Collection_Date", "Metadata_Source", "Observation_State", "VAF", "Alt_Reads", "Usable_Depth",
    "Count_Source", "Wilson_Lower", "Wilson_Upper", "BetaBinomial_Lower", "BetaBinomial_Upper", "Model_Use",
]
RESULT_COLUMNS = [
    "Source", "Variant_Key", "Gene", "Amino_Acid_Change", "Consequence", "Model", "Estimand", "Observation_Unit",
    "Status", "Reason_Not_Fitted", "Change_Category", "Units", "Biological_Observations", "Sampling_Events",
    "Dates",
    "First_Date", "Last_Date", "Unknown_Observations", "Slope_Log_Odds_Per_30_Days", "Slope_SE",
    "Slope_CI_Lower", "Slope_CI_Upper", "Odds_Ratio_Per_30_Days", "Fitted_Change_Percentage_Points",
    "Fitted_Change_CI_Lower", "Fitted_Change_CI_Upper", "P_Value", "Q_Value_BH", "Tests_In_Family",
    "Residual_Overdispersion_Rho", "Site_Slope_Test_P", "Mixed_Model", "Mixed_Slope", "Mixed_Slope_CI_Lower",
    "Mixed_Slope_CI_Upper", "Mixed_SD_Site_Intercept", "Mixed_SD_Site_Slope", "Mixed_Residual_SD",
    "Mixed_Note", "Descriptive_First_Percent", "Descriptive_Last_Percent", "Site_Trajectory_Note",
]


def _text(value):
    return "" if pd.isna(value) else str(value).strip()


def library_lookup(variants):
    """Sample_ID -> (Specimen_ID or Sample_ID, Library_ID or '')."""

    rows = {}
    if variants is None or variants.empty:
        return rows
    columns = [name for name in ["Sample_ID", "Specimen_ID", "Library_ID"] if name in variants]
    for row in variants[columns].drop_duplicates("Sample_ID").to_dict("records"):
        sample = str(row["Sample_ID"])
        rows[sample] = (_text(row.get("Specimen_ID")) or sample, _text(row.get("Library_ID")))
    return rows


def pooled_observations(matrix, evidence, variants, overrides=None):
    """One row per library and mutation, for mutations with known values on two or more dates.

    Models are fitted per Variant_Key, which contains the Reference_ID, so
    records on different references or genome segments are never combined;
    reference compatibility between sources is checked by the cross-source
    comparison, not here.

    Every observation keeps its state (detected, supported non-detection,
    unknown coverage, insufficient coverage, QC-excluded, ...) and why it is
    or is not used by a model.
    """

    if matrix is None or matrix.empty or evidence is None:
        return pd.DataFrame(columns=OBSERVATION_COLUMNS)
    points = known_points(matrix, evidence)
    dated = points[points["Collection_Date"].notna()]
    dates = dated.groupby("Variant_Key")["Collection_Date"].nunique()
    keys = set(dates[dates >= 2].index)
    if not keys:
        return pd.DataFrame(columns=OBSERVATION_COLUMNS)
    rows = matrix[matrix["Variant_Key"].isin(keys)][["Variant_Key", "Reference_ID", "Position", "Ref", "Alt",
                                                       "Location_Name", "Sample_ID", "Collection_Date",
                                                       "Status"]]
    known = points[points["Variant_Key"].isin(keys)][["Variant_Key", "Sample_ID", "State", "VAF", "Alt_Read_Count",
                                                      "Total_Depth", "Wilson_Lower", "Wilson_Upper"]]
    known = known.drop_duplicates(["Variant_Key", "Sample_ID"])
    table = rows.merge(known, on=["Variant_Key", "Sample_ID"], how="left")
    sources = evidence[evidence["Counted_Once"]].drop_duplicates(["Variant_Key", "Sample_ID"]).set_index(
        ["Variant_Key", "Sample_ID"])
    index = pd.MultiIndex.from_frame(table[["Variant_Key", "Sample_ID"]])
    table["Count_Source"] = sources["Alt_Count_Source"].reindex(index).to_numpy() if "Alt_Count_Source" in sources \
        else ""
    table.loc[table["State"].isin([NON_DETECTION, COUNTED_NOT_CALLED]), "Count_Source"] = "Base counts"
    for column in ["BetaBinomial_Lower", "BetaBinomial_Upper"]:
        table[column] = sources[column].reindex(index).to_numpy() if column in sources else np.nan
    table["Observation_State"] = np.where(table["State"].notna(), table["State"].map(STATE_NAMES),
                                          table["Status"].map(STATE_NAMES))
    table["Observation_State"] = table["Observation_State"].fillna("Unknown coverage")
    lookup = library_lookup(variants)
    table["Specimen_ID"] = [lookup.get(str(sample), (str(sample), ""))[0] for sample in table["Sample_ID"]]
    table["Library_ID"] = [lookup.get(str(sample), (str(sample), ""))[1] for sample in table["Sample_ID"]]
    overrides = overrides or {}
    table["Metadata_Source"] = ["Approved publication evidence" if any(
        name in overrides.get(str(sample), {}) for name in ("Collection_Date", "Location_Name"))
        else "Uploaded metadata" for sample in table["Sample_ID"]]
    table = table.rename(columns={"Alt_Read_Count": "Alt_Reads", "Total_Depth": "Usable_Depth"})
    table["Alt_Reads"] = pd.to_numeric(table["Alt_Reads"], errors="coerce")
    table["Usable_Depth"] = pd.to_numeric(table["Usable_Depth"], errors="coerce")
    use = np.select(
        [table["Collection_Date"].isna(),
         table["Location_Name"].fillna("").astype(str).str.strip().eq(""),
         ~table["Observation_State"].isin(KNOWN_STATES),
         table["Alt_Reads"].isna() | table["Usable_Depth"].isna() | table["Usable_Depth"].le(0)],
        ["Not modeled: missing collection date",
         "Not modeled: sampling site not documented", "Not modeled: no known value (not treated as 0)",
         "Not modeled: known frequency without read counts"],
        "Included")
    table["Model_Use"] = use
    table = table.sort_values(["Variant_Key", "Location_Name", "Collection_Date", "Specimen_ID", "Sample_ID"],
                              kind="mergesort", na_position="last")
    return table[OBSERVATION_COLUMNS].reset_index(drop=True)


def biological_observations(observations):
    """Add up technical-replicate libraries of one specimen into one biological observation.

    Key: mutation, site, specimen, collection date. Only libraries with known
    values and read counts are added; the number of libraries is kept.
    """

    used = observations[observations["Model_Use"].eq("Included")]
    if used.empty:
        return pd.DataFrame(columns=["Variant_Key", "Location_Name", "Specimen_ID", "Collection_Date",
                                     "Alt_Reads", "Usable_Depth", "Libraries", "Detected"])
    keys = ["Variant_Key", "Location_Name", "Specimen_ID", "Collection_Date"]
    grouped = used.groupby(keys, sort=True, dropna=False).agg(
        Alt_Reads=("Alt_Reads", "sum"), Usable_Depth=("Usable_Depth", "sum"), Libraries=("Sample_ID", "nunique"),
        Detected=("Observation_State", lambda states: bool((states == "Mutation detected").any())))
    return grouped.reset_index()


def sampling_events(biological):
    """One model observation per mutation, sampling site, and collection date (audit F-38).

    Reads of every specimen and library of one site on one date are added up;
    the numbers of specimens and libraries are kept.
    """

    columns = ["Variant_Key", "Location_Name", "Collection_Date", "Alt_Reads", "Usable_Depth", "Libraries",
               "Specimens", "Detected"]
    if biological.empty:
        return pd.DataFrame(columns=columns)
    grouped = biological.groupby(["Variant_Key", "Location_Name", "Collection_Date"], sort=True, dropna=False).agg(
        Alt_Reads=("Alt_Reads", "sum"), Usable_Depth=("Usable_Depth", "sum"), Libraries=("Libraries", "sum"),
        Specimens=("Specimen_ID", "nunique"), Detected=("Detected", "any"))
    return grouped.reset_index()[columns]


def _days(frame):
    first = frame["Collection_Date"].min()
    return frame.assign(Days=(frame["Collection_Date"] - first).dt.days.astype(float))


def annotation_lookup(tables):
    mutations = tables.get("sprint5_annotated_mutations.csv")
    if mutations is None or mutations.empty:
        return {}
    columns = {"Genes": "Gene", "Amino_Acid_Changes": "Amino_Acid_Change", "Consequence_Category": "Consequence"}
    present = [name for name in columns if name in mutations]
    lookup = mutations.drop_duplicates("Variant_Key").set_index("Variant_Key")[present].rename(columns=columns)
    return lookup.fillna("").astype(str).to_dict("index")


def _result_row(source, key, fit, model_name, estimand, unit, frame, unknown, annotation):
    known = frame[frame["Usable_Depth"].gt(0)]
    first = known.sort_values("Collection_Date").head(1)
    last = known.sort_values("Collection_Date").tail(1)
    descriptive = {
        "Descriptive_First_Percent": float(100 * first["Alt_Reads"].sum() / first["Usable_Depth"].sum())
        if len(first) else np.nan,
        "Descriptive_Last_Percent": float(100 * last["Alt_Reads"].sum() / last["Usable_Depth"].sum())
        if len(last) else np.nan}
    info = annotation.get(key, {})
    row = {"Source": source, "Variant_Key": key, "Gene": info.get("Gene", ""),
           "Amino_Acid_Change": info.get("Amino_Acid_Change", ""), "Consequence": info.get("Consequence", ""),
           "Model": model_name, "Estimand": estimand, "Observation_Unit": unit,
           "Status": "Fitted" if fit.get("fitted") else "Not fitted", "Reason_Not_Fitted": fit.get("reason", "")
           if not fit.get("fitted") else "", "Units": fit.get("units"),
           "Biological_Observations": fit.get("observations"), "Sampling_Events": fit.get("observations"),
           "Dates": fit.get("dates"),
           "First_Date": known["Collection_Date"].min() if len(known) else pd.NaT,
           "Last_Date": known["Collection_Date"].max() if len(known) else pd.NaT,
           "Unknown_Observations": int(unknown), **descriptive}
    if fit.get("fitted"):
        row.update({"Slope_Log_Odds_Per_30_Days": fit["slope"], "Slope_SE": fit["slope_se"],
                    "Slope_CI_Lower": fit["slope_low"], "Slope_CI_Upper": fit["slope_high"],
                    "Odds_Ratio_Per_30_Days": fit["odds_ratio"],
                    "Fitted_Change_Percentage_Points": fit["change_points"],
                    "Fitted_Change_CI_Lower": fit["change_low"], "Fitted_Change_CI_Upper": fit["change_high"],
                    "P_Value": fit["p_value"], "Residual_Overdispersion_Rho": fit["rho"]})
    return row


def _diagnostic_row(source, key, fit, extra):
    return {"Source": source, "Variant_Key": key, "Model": extra.get("model", L.COUNT_MODEL),
            "Status": "Fitted" if fit.get("fitted") else "Not fitted", "Reason": fit.get("reason", ""),
            "Units": fit.get("units"), "Observations": fit.get("observations"), "Dates": fit.get("dates"),
            "Units_Dropped_Single_Date": "; ".join(map(str, fit.get("dropped_units", []))),
            "Residual_DF": fit.get("df_resid"), "Pearson_Chi2": fit.get("pearson_chi2"),
            "Binomial_Dispersion_Before_Rho": fit.get("dispersion"),
            "Residual_Overdispersion_Rho": fit.get("rho"), "Deviance": fit.get("deviance"),
            "Converged": fit.get("converged"), "Warnings": fit.get("warnings", ""), **extra.get("columns", {})}


def finish_family(rows, family):
    """Benjamini-Hochberg across every fitted slope test of one source (one hypothesis family)."""

    frame = pd.DataFrame(rows, columns=RESULT_COLUMNS)
    if frame.empty:
        return frame
    tested = frame["Status"].eq("Fitted") & frame["P_Value"].notna()
    frame["Tests_In_Family"] = int(tested.sum())
    frame.loc[tested, "Q_Value_BH"] = L.benjamini_hochberg(frame.loc[tested, "P_Value"].to_numpy())
    # When documented sites change differently, the common slope is these sites' average within-site change and
    # its interval is too narrow for a population-average change (simulation S4), so no direction is claimed.
    test_p = pd.to_numeric(frame["Site_Slope_Test_P"], errors="coerce")
    differs = test_p < 0.05
    categories = []
    for row, sites_differ in zip(frame.to_dict("records"), differs):
        fit = {"fitted": row["Status"] == "Fitted", "slope": row["Slope_Log_Odds_Per_30_Days"]}
        categories.append(L.classify(fit, row["Q_Value_BH"], row["Unknown_Observations"] == 0, bool(sites_differ)))
    frame["Change_Category"] = categories
    fitted = frame["Status"].eq("Fitted")
    frame["Site_Trajectory_Note"] = np.select(
        [fitted & differs, fitted & test_p.notna(), fitted & (frame["Units"].fillna(0).astype(float) > 1)],
        ["Site trajectories differ (site-slope test p < 0.05): no common direction is reported. Read the site "
         "curves and, where it was fitted, the mixed-model slope; the common-slope interval understates "
         "between-site variation.",
         "The site-slope test did not detect different trajectories; this does not show that the sites "
         "change identically.",
         "Whether the sites change alike could not be tested (fewer than two sites with three or more dates)."],
        "")
    frame.attrs["family"] = family
    return frame


def pooled_eligibility(biological):
    """Per mutation, in one grouped pass: dates and rows in sites with 2+ dates, and sites with 3+ dates."""

    site_dates = biological.groupby(["Variant_Key", "Location_Name"])["Collection_Date"].transform("nunique")
    multi, three = biological[site_dates >= 2], biological[site_dates >= 3]
    keys = biological["Variant_Key"].unique()
    table = pd.DataFrame(index=pd.Index(keys, name="Variant_Key"))
    table["Dates_Multi"] = multi.groupby("Variant_Key")["Collection_Date"].nunique()
    table["Rows_Multi"] = multi.groupby("Variant_Key").size()
    table["Sites_Multi"] = multi.groupby("Variant_Key")["Location_Name"].nunique()
    table["Sites_Three"] = three.groupby("Variant_Key")["Location_Name"].nunique()
    table["Rows_Three"] = three.groupby("Variant_Key").size()
    table = table.fillna(0).astype(int)
    single = biological[site_dates < 2].groupby("Variant_Key")["Location_Name"].agg(lambda names: sorted(set(names)))
    table["Single_Sites"] = [single.get(key, []) for key in table.index]
    per_site = multi.groupby(["Variant_Key", "Location_Name"])["Collection_Date"].nunique()
    per_site = per_site.groupby(level=0).agg(list)
    table["Site_Dates"] = [per_site.get(key, []) for key in table.index]
    return table


def safely(function, *args):
    """Run one model fit; an unexpected error becomes a 'not fitted' result with its reason (final audit),
    so one mutation's failure never removes the other mutations' results."""

    try:
        return function(*args)
    except MemoryError:
        return L.not_fitted("Model estimation failed: the server ran out of memory")
    except Exception as error:  # noqa: BLE001 - reported per mutation, never shown as a fitted trajectory
        return L.not_fitted(f"Model estimation failed: {type(error).__name__}: {error}")


def model_pooled(observations, annotation, budget=MODEL_BUDGET):
    """Fit every pooled mutation (up to the budget); returns results, diagnostics, trajectories, fits."""

    biological = biological_observations(observations)
    biological_counts = biological.groupby("Variant_Key").size()
    events = sampling_events(biological)
    unknown = observations[observations["Model_Use"].eq("Not modeled: no known value (not treated as 0)")]
    unknown = unknown.groupby("Variant_Key")[["Location_Name", "Specimen_ID", "Collection_Date"]].apply(
        lambda frame: len(frame.drop_duplicates())) if len(unknown) else pd.Series(dtype=int)
    sizes = events.groupby("Variant_Key").size().sort_values(ascending=False, kind="mergesort")
    order = sorted(sizes.index, key=lambda key: (-sizes[key], key))
    frames = dict(tuple(events.groupby("Variant_Key", sort=False)))
    eligibility = pooled_eligibility(events)
    results, diagnostics, curves, fits = [], [], [], {}
    for position, key in enumerate(order):
        frame = _days(frames[key])
        check = eligibility.loc[key]
        missing = int(unknown.get(key, 0))
        if position >= budget:
            fit = L.not_fitted(f"Analysis budget: only the {budget} mutations with the most biological "
                               "observations are modeled", observations=len(frame),
                               dates=int(frame["Collection_Date"].nunique()),
                               units=int(frame["Location_Name"].nunique()))
            results.append(_result_row("Pooled samples", key, fit, L.COUNT_MODEL, POOLED_ESTIMAND, "Sampling site",
                                       frame, missing, annotation))
            diagnostics.append(_diagnostic_row("Pooled samples", key, fit, {}))
            continue
        if not models_enabled():
            fit = L.not_fitted(MODELS_OFF, observations=len(frame), dates=int(frame["Collection_Date"].nunique()),
                               units=int(frame["Location_Name"].nunique()))
            results.append(_result_row("Pooled samples", key, fit, L.COUNT_MODEL, POOLED_ESTIMAND, "Sampling site",
                                       frame, missing, annotation))
            diagnostics.append(_diagnostic_row("Pooled samples", key, fit, {}))
            continue
        # The fast pre-check gives the same result the model functions would return for ineligible data.
        if check["Dates_Multi"] < L.MIN_DATES:
            fit = L.too_few_dates(int(check["Dates_Multi"]), observations=int(check["Rows_Multi"]),
                                  units=int(check["Sites_Multi"]), dropped_units=list(check["Single_Sites"]))
        elif L.repeated_measurement_problem(check["Site_Dates"]):
            fit = L.not_fitted(L.repeated_measurement_problem(check["Site_Dates"]),
                               observations=int(check["Rows_Multi"]), dates=int(check["Dates_Multi"]),
                               units=int(check["Sites_Multi"]), dropped_units=list(check["Single_Sites"]))
        else:
            fit = safely(L.fit_count_trend, frame, "Location_Name")
        heterogeneity = (safely(L.slope_heterogeneity, frame, "Location_Name") if check["Sites_Three"] >= 2
                         else L.heterogeneity_needs_sites(check["Sites_Three"]))
        mixed = (safely(L.fit_growth_curve, frame, "Location_Name") if check["Sites_Three"] >= L.MIN_SITES_MIXED
                 else L.mixed_needs_sites(int(check["Sites_Three"]), int(check["Rows_Three"])))
        row = _result_row("Pooled samples", key, fit, L.COUNT_MODEL, POOLED_ESTIMAND, "Sampling site", frame,
                          missing, annotation)
        row["Site_Slope_Test_P"] = heterogeneity.get("p_value") if heterogeneity.get("fitted") else np.nan
        row["Mixed_Model"] = mixed.get("model", "Not fitted")
        row["Mixed_Note"] = mixed.get("reason", "")
        if mixed.get("fitted"):
            row.update({"Mixed_Slope": mixed["slope"], "Mixed_Slope_CI_Lower": mixed["slope_low"],
                        "Mixed_Slope_CI_Upper": mixed["slope_high"],
                        "Mixed_SD_Site_Intercept": mixed["sd_intercept"],
                        "Mixed_SD_Site_Slope": mixed["sd_slope"], "Mixed_Residual_SD": mixed["residual_sd"]})
        results.append(row)
        diagnostics.append(_diagnostic_row("Pooled samples", key, fit, {"columns": {
            "Site_Slope_Test": heterogeneity.get("reason") or (
                f"F = {heterogeneity['f_value']:.3g} on {heterogeneity['df_numerator']} and "
                f"{heterogeneity['df_denominator']} df"),
            "Mixed_Model_Status": mixed.get("model") if mixed.get("fitted") else "Not fitted: " + mixed["reason"],
            "Mixed_Converged": mixed.get("converged"), "Mixed_Warnings": mixed.get("warnings", "")}}))
        if fit.get("fitted"):
            curve = L.trajectory(fit, frame, "Location_Name")
            first = frame["Collection_Date"].min()
            curve.insert(0, "Variant_Key", key)
            curve.insert(1, "Source", "Pooled samples")
            curve["Date"] = first + pd.to_timedelta(curve["Days"], unit="D")
            curve["Curve"] = "Fitted site trajectory (count model)"
            curves.append(curve)
            fits[key] = {"fit": fit, "mixed": mixed, "frame": frame}
    for row in results:
        row["Biological_Observations"] = int(biological_counts.get(row["Variant_Key"], 0))
    return (finish_family(results, "Pooled mutation slopes"), pd.DataFrame(diagnostics),
            pd.concat(curves, ignore_index=True) if curves else pd.DataFrame(), fits)


def individual_carrier_counts(individual):
    """Per mutation and collection date: carriers and callable individual sequences (other alleles kept apart)."""

    if individual is None or individual.get("calls") is None or individual["variants"].empty:
        return pd.DataFrame()
    samples = individual["samples"]
    mapped = samples[samples["Variant_Profile_Status"].eq("Mapped to reference")
                     & samples["Collection_Date"].notna()]
    mapped = mapped[mapped["Sample_ID"].astype(str).isin(individual["calls"].keys())]
    if mapped.empty:
        return pd.DataFrame()
    carriers = individual["variants"].groupby("Variant_Key")["Sample_ID"].agg(lambda ids: set(map(str, ids)))
    positions = individual["variants"].drop_duplicates("Variant_Key").set_index("Variant_Key")["Position"]
    sample_ids = mapped["Sample_ID"].astype(str).tolist()
    dates = pd.to_datetime(mapped["Collection_Date"]).tolist()
    rows = []
    for key, position in positions.items():
        position = int(position)
        for sample, date in zip(sample_ids, dates):
            call = individual["calls"][sample][position - 1] if position <= len(individual["calls"][sample]) \
                else "."
            if call not in ("R", "V"):
                continue  # N, ambiguity, deletion, or unsequenced: not callable, never a non-carrier
            rows.append((key, date, int(sample in carriers.get(key, set())), 1))
    if not rows:
        return pd.DataFrame()
    table = pd.DataFrame(rows, columns=["Variant_Key", "Collection_Date", "Alt_Reads", "Usable_Depth"])
    table = table.groupby(["Variant_Key", "Collection_Date"], as_index=False)[["Alt_Reads", "Usable_Depth"]].sum()
    return table.rename(columns={"Alt_Reads": "Carriers", "Usable_Depth": "Callable_Sequences"})


def model_individual(counts, annotation, budget=MODEL_BUDGET):
    if counts.empty:
        return pd.DataFrame(columns=RESULT_COLUMNS), pd.DataFrame(), pd.DataFrame(), {}
    frame_all = counts.rename(columns={"Carriers": "Alt_Reads", "Callable_Sequences": "Usable_Depth"})
    totals = frame_all.groupby("Variant_Key")["Usable_Depth"].sum()
    order = sorted(totals.index, key=lambda key: (-totals[key], key))
    results, diagnostics, curves, fits = [], [], [], {}
    for position, key in enumerate(order):
        frame = _days(frame_all[frame_all["Variant_Key"].eq(key)])
        if position >= budget:
            fit = L.not_fitted(f"Analysis budget: only the {budget} mutations with the most callable sequences "
                               "are modeled", observations=int(frame["Usable_Depth"].sum()),
                               dates=int(frame["Collection_Date"].nunique()), units=1)
        elif not models_enabled():
            fit = L.not_fitted(MODELS_OFF, observations=int(frame["Usable_Depth"].sum()),
                               dates=int(frame["Collection_Date"].nunique()), units=1)
        elif frame["Usable_Depth"].sum() < MIN_INDIVIDUAL_SEQUENCES:
            fit = L.not_fitted(f"Fewer than {MIN_INDIVIDUAL_SEQUENCES} callable dated sequences",
                               observations=int(frame["Usable_Depth"].sum()),
                               dates=int(frame["Collection_Date"].nunique()), units=1)
        else:
            fit = safely(L.fit_count_trend, frame, None)
            fit["observations"] = int(frame["Usable_Depth"].sum())  # sequences, not dates
        results.append(_result_row("Individual sequences", key, fit, L.COUNT_MODEL.replace(
            "site baselines, common slope", "carriers among callable sequences per date"),
            INDIVIDUAL_ESTIMAND, "All dated sequences", frame, 0, annotation))
        diagnostics.append(_diagnostic_row("Individual sequences", key, fit, {}))
        if fit.get("fitted"):
            curve = L.trajectory(fit, frame, None)
            curve.insert(0, "Variant_Key", key)
            curve.insert(1, "Source", "Individual sequences")
            curve["Date"] = frame["Collection_Date"].min() + pd.to_timedelta(curve["Days"], unit="D")
            curve["Curve"] = "Fitted carrier proportion"
            curves.append(curve)
            fits[key] = {"fit": fit, "frame": frame}
    return (finish_family(results, "Individual carrier-proportion slopes"), pd.DataFrame(diagnostics),
            pd.concat(curves, ignore_index=True) if curves else pd.DataFrame(), fits)


def category_counts(results):
    if results is None or results.empty:
        return {}
    return {name: int(count) for name, count in results["Change_Category"].value_counts().items()}


def chosen_for_charts(results, limit=SELECTOR_LIMIT):
    """Mutations drawn in the selector: fitted ones with the most observations (not the largest effects)."""

    fitted = results[results["Status"].eq("Fitted")]
    if fitted.empty:
        return []
    fitted = fitted.sort_values(["Biological_Observations", "Dates", "Variant_Key"],
                                ascending=[False, False, True], kind="mergesort")
    return list(fitted["Variant_Key"].head(limit))


def join_tables(frames, columns):
    """Stack the per-source tables; all-empty columns are left out while joining (pandas warns) and restored."""

    filled = [frame.dropna(axis=1, how="all") for frame in frames if len(frame)]
    if not filled:
        return pd.DataFrame(columns=columns)
    return pd.concat(filled, ignore_index=True).reindex(columns=columns)


def run_longitudinal_analysis(result, add_figure, note):
    """Add the longitudinal tables, figures, and summary to `result` (reads earlier outputs only)."""

    tables = result["tables"]
    pooled, individual = result.get("pooled"), result.get("individual")
    annotation = annotation_lookup(tables)
    summary = {"available": False, "pooled": None, "individual": None, "selector": [], "messages": [],
               "estimands": {"pooled": POOLED_ESTIMAND, "individual": INDIVIDUAL_ESTIMAND}}
    result["longitudinal"] = summary
    all_results, all_diagnostics, all_curves = [], [], []

    if pooled is not None:
        matrix = tables.get("pooled_observation_matrix.csv")
        evidence = tables.get("sprint5_vaf_observations.csv")
        observations = pooled_observations(matrix, evidence, pooled.get("variants"),
                                           result.get("metadata_overrides"))
        if observations.empty:
            summary["messages"].append("Longitudinal models need a mutation with known values on two or more "
                                       "collection dates; none was found in the pooled data.")
        else:
            tables["longitudinal_observations.csv"] = observations
            results, diagnostics, curves, fits = model_pooled(observations, annotation)
            all_results.append(results)
            all_diagnostics.append(diagnostics)
            all_curves.append(curves)
            biological = biological_observations(observations)
            replicated = int((biological["Libraries"] > 1).sum())
            summary["pooled"] = {
                "mutations": int(results["Variant_Key"].nunique()),
                "fitted": int(results["Status"].eq("Fitted").sum()),
                "mixed_fitted": int(results["Mixed_Model"].astype(str).str.startswith("Linear").sum()),
                "tests": int(results["Tests_In_Family"].max()) if len(results) else 0,
                "categories": category_counts(results),
                "sites": int(biological["Location_Name"].nunique()),
                "biological_observations": len(biological),
                "replicate_observations": replicated,
                "unknown": int(observations["Model_Use"].eq("Not modeled: no known value (not treated as 0)").sum()),
                "reasons": results.loc[results["Status"].eq("Not fitted"), "Reason_Not_Fitted"]
                .str.split(" \\(").str[0].value_counts().head(6).to_dict(),
                "budget_skipped": int(results["Reason_Not_Fitted"].str.startswith("Analysis budget").sum()),
            }
            limit, invalid_limit = band_time_limit()
            deadline = None if limit is None else time.monotonic() + limit
            time_limited = 0
            for position, key in enumerate(chosen_for_charts(results), start=1):
                name = f"longitudinal_pooled_{position}"
                entry = fits[key]
                band = None
                if entry["mixed"].get("fitted"):
                    try:
                        grid, low, high, failures = L.bootstrap_mean_band(
                            entry["frame"], "Location_Name", entry["mixed"]["random_slope"], deadline=deadline)
                        band = {"grid": grid, "low": low, "high": high, "failures": failures,
                                "rounds": L.BOOTSTRAP_ROUNDS}
                    except L.BandTimeLimit:
                        time_limited += 1
                        band = {"grid": None, "low": None, "high": None, "failures": 0,
                                "rounds": L.BOOTSTRAP_ROUNDS, "time_limit": limit,
                                "invalid_limit": invalid_limit}
                # Kept for the interactive chart (genomics.chart_data); nothing is recomputed there.
                result.setdefault("chart_inputs", {}).setdefault("longitudinal_bands", {})[key] = {
                    "band": band, "mixed": entry["mixed"],
                    "first_date": entry["frame"]["Collection_Date"].min()}
                row = results[results["Variant_Key"].eq(key)].iloc[0].to_dict()
                # Amino_Acid_Changes already reads "gene:change" (for example S:D614G), so the gene is not repeated.
                change = str(row.get("Amino_Acid_Change") or "")
                detail = change or str(row.get("Gene") or "")
                label = key.split(":", 1)[1] + (f" ({detail})" if detail else "")
                unknown = bool((observations["Variant_Key"].eq(key) & observations["Collection_Date"].notna()
                                & observations["Model_Use"].eq("Not modeled: no known value (not treated as 0)")).any())
                add_figure(result, name, f"Changes over time: {label}",
                           figures.caption(row, band, unknown),
                           lambda key=key, entry=entry, band=band, label=label: figures.pooled_trajectory_figure(
                               observations[observations["Variant_Key"].eq(key)], curves[curves["Variant_Key"].eq(key)],
                               entry["mixed"], band, label),
                           details=figures.caption_details(band, row))
                summary["selector"].append({"figure": name, "label": label, "source": "Pooled samples",
                                            "category": row["Change_Category"], "key": key})
            summary["pooled"]["bands_time_limited"] = time_limited
            summary["pooled"]["band_time_limit"] = limit
            summary["pooled"]["band_limit_invalid"] = invalid_limit
            if time_limited:
                # First among the longitudinal notes, so the PDF and workbook (which keep the first notes) show it.
                summary["band_note"] = band_time_limit_note(time_limited, limit, invalid_limit)
                summary["messages"].insert(0, summary["band_note"])
            if summary["pooled"]["fitted"]:
                add_figure(result, "longitudinal_estimates", "Estimated change per mutation",
                           f"Up to {ESTIMATE_FIGURE_LIMIT} modeled mutations with the most data; colors use "
                           f"Benjamini-Hochberg adjusted p-values across all {summary['pooled']['tests']} pooled "
                           "slope tests.",
                           lambda: figures.estimate_figure(results, ESTIMATE_FIGURE_LIMIT))

    if individual is not None:
        counts = individual_carrier_counts(individual)
        if counts.empty:
            summary["messages"].append("Individual carrier proportions over time need dated individual sequences "
                                       "mapped to the reference.")
        else:
            tables["longitudinal_individual_carriers.csv"] = counts
            results, diagnostics, curves, fits = model_individual(counts, annotation)
            all_results.append(results)
            all_diagnostics.append(diagnostics)
            all_curves.append(curves)
            summary["individual"] = {
                "mutations": int(results["Variant_Key"].nunique()),
                "fitted": int(results["Status"].eq("Fitted").sum()),
                "tests": int(results["Tests_In_Family"].max()) if len(results) else 0,
                "categories": category_counts(results),
                "sequences": int(individual["samples"]["Collection_Date"].notna().sum()),
                "dates": int(counts["Collection_Date"].nunique()),
                "reasons": results.loc[results["Status"].eq("Not fitted"), "Reason_Not_Fitted"]
                .str.split(" \\(").str[0].value_counts().head(6).to_dict(),
            }
            for position, key in enumerate(chosen_for_charts(results, 4), start=1):
                name = f"longitudinal_individual_{position}"
                row = results[results["Variant_Key"].eq(key)].iloc[0].to_dict()
                label = key.split(":", 1)[1]
                add_figure(result, name, f"Carrier proportion over time: {label}",
                           "Share of callable sequences carrying the mutation on each date (95% Wilson bars; n under "
                           "each point), with the fitted proportion. Not pooled VAF and not infection prevalence.",
                           lambda key=key, label=label, curves=curves: figures.individual_trajectory_figure(
                               counts[counts["Variant_Key"].eq(key)], curves[curves["Variant_Key"].eq(key)], label))
                summary["selector"].append({"figure": name, "label": label, "source": "Individual sequences",
                                            "category": row["Change_Category"], "key": key})

    if all_results:
        model_results = join_tables(all_results, RESULT_COLUMNS)
        tables["longitudinal_model_results.csv"] = model_results
        diagnostics = [frame for frame in all_diagnostics if len(frame)]
        if diagnostics:
            tables["longitudinal_model_diagnostics.csv"] = join_tables(
                diagnostics, list(dict.fromkeys(name for frame in diagnostics for name in frame.columns)))
        curves = [frame for frame in all_curves if len(frame)]
        if curves:
            tables["longitudinal_trajectories.csv"] = pd.concat(curves, ignore_index=True)
        summary["available"] = bool(len(model_results))
    elif pooled is None and individual is None:
        summary["messages"].append("No genomic observations were available for longitudinal analysis.")
    for message in summary["messages"]:
        note("longitudinal", message)
    return summary


def carrier_wilson(counts):
    lower, upper = wilson_interval(counts["Carriers"].astype(float), counts["Callable_Sequences"].astype(float))
    return lower, upper


# ----------------------------------------------------------------------------
# Re-running the models with explicit analysis settings (interactive results page)
# ----------------------------------------------------------------------------

BELOW_RERUN_DEPTH = "Not modeled: below the re-run's minimum read depth (a known value, not treated as 0)"


def rerun_inputs(observations, counts, sites=None, start=None, end=None, min_depth=None):
    """The stored model inputs restricted by the re-run settings; returns (observations, counts, removed).

    Sites and dates remove observations from the fit. The minimum read depth keeps a shallower
    observation in the table but marks it as not modeled (it is never turned into 0). Individual
    carrier counts use the date range only (they have no site or per-observation depth).
    """

    removed = {"site": 0, "date": 0, "depth": 0, "individual_date": 0}
    frame = observations.copy() if observations is not None else None
    if frame is not None and len(frame):
        if sites is not None:
            keep = frame["Location_Name"].astype(str).isin(set(map(str, sites)))
            removed["site"] = int((~keep).sum())
            frame = frame[keep]
        dates = pd.to_datetime(frame["Collection_Date"])
        keep = pd.Series(True, index=frame.index)
        if start is not None:
            keep &= dates.ge(start)
        if end is not None:
            keep &= dates.le(end)
        if start is not None or end is not None:
            keep &= dates.notna()
            removed["date"] = int((~keep).sum())
            frame = frame[keep]
        if min_depth is not None:
            shallow = frame["Model_Use"].eq("Included") & frame["Usable_Depth"].lt(min_depth)
            removed["depth"] = int(shallow.sum())
            frame = frame.copy()
            frame.loc[shallow, "Model_Use"] = BELOW_RERUN_DEPTH
        frame = frame.reset_index(drop=True)
    carriers = counts.copy() if counts is not None else None
    if carriers is not None and len(carriers) and (start is not None or end is not None):
        dates = pd.to_datetime(carriers["Collection_Date"])
        keep = pd.Series(True, index=carriers.index)
        if start is not None:
            keep &= dates.ge(start)
        if end is not None:
            keep &= dates.le(end)
        removed["individual_date"] = int((~keep).sum())
        carriers = carriers[keep].reset_index(drop=True)
    return frame, carriers, removed


def rerun_models(observations, counts, annotation, sites=None, start=None, end=None, min_depth=None):
    """Fit the same models again on the restricted inputs: new slopes, intervals, p-values, and a new
    Benjamini-Hochberg family per source (the tests of this re-run only). The optional bootstrap bands
    are not computed here."""

    frame, carriers, removed = rerun_inputs(observations, counts, sites, start, end, min_depth)
    results, curves, families = [], [], {}
    if frame is not None and len(frame) and frame["Model_Use"].eq("Included").any():
        table, _, curve, _ = model_pooled(frame, annotation)
        results.append(table)
        curves.append(curve)
        families["Pooled samples"] = int(table["Tests_In_Family"].max()) if len(table) else 0
    if carriers is not None and len(carriers):
        table, _, curve, _ = model_individual(carriers, annotation)
        results.append(table)
        curves.append(curve)
        families["Individual sequences"] = int(table["Tests_In_Family"].max()) if len(table) else 0
    model_results = join_tables(results, RESULT_COLUMNS)
    curves = [item for item in curves if len(item)]
    return {"results": model_results, "curves": pd.concat(curves, ignore_index=True) if curves else pd.DataFrame(),
            "families": families, "removed": removed}
