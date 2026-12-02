"""Figures for Longitudinal Monitoring (drawing only; every value comes from genomics.longitudinal_analysis).

Observed values and fitted estimates are drawn differently: observations are
markers with read-sampling (Wilson) bars, fitted curves are lines with a
shaded confidence band, and they are drawn only within the observed dates
(no extrapolation). Observations without a known value are gray crosses
below the axis, never 0%. Nothing is interpolated.
"""

import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from genomics.figures import (CATEGORICAL, MUTED_TEXT, OTHER_GRAY, SURFACE, TEXT, date_axis, new_figure,
                              style_axis, to_png)
from genomics.frequency_uncertainty import wilson_interval

CATEGORY_COLORS = {"Increasing": "#c2410c", "Decreasing": "#1d4ed8", "Increasing among known values": "#ea8a5b",
                   "Decreasing among known values": "#6b8fe0", "No supported change": "#8a8985",
                   "Site trajectories differ": "#7c3aed"}


def _top(values):
    finite = np.asarray([value for value in values if np.isfinite(value)], dtype=float)
    top = float(np.max(finite)) if finite.size else 5.0
    return min(100.0, max(5.0, np.ceil(top * 1.15 / 5) * 5))


MARKER_NOTE = ("Filled markers: detected; open markers: supported non-detection; bars: 95% Wilson read-sampling "
               "intervals. Lines: count-model site fits with 95% confidence bands, drawn only within the observed "
               "dates.")
# One short takeaway per change category; "no supported change" is never shortened to "no change".
TAKEAWAYS = {"No supported change": "No statistically supported change over time",
             "Increasing": "Statistically supported increase over time",
             "Decreasing": "Statistically supported decrease over time",
             "Increasing among known values": "Statistically supported increase among known values",
             "Decreasing among known values": "Statistically supported decrease among known values",
             "Site trajectories differ": "Sites changed differently; no common direction"}
READING_NOTE = "Point bars show read-sampling uncertainty; shaded bands are model confidence bands."
UNKNOWN_NOTE = "Crosses mean unknown, not 0%."


def caption(row, band, unknown=False):
    """The short text under one mutation's chart: the result, how to read it, and whether the optional band is missing.

    `unknown` says whether the chart draws unknown observations (gray crosses).
    """

    parts = []
    if row.get("Status") == "Fitted":
        mutation = str(row.get("Variant_Key", "")).split(":", 1)[-1]
        category = row["Change_Category"]
        q = row["Q_Value_BH"]  # the exact value is in longitudinal_model_results.csv
        shown = "< 0.001" if q < 0.001 else f"= {q:.3g}"
        parts.append(f"{mutation}: {TAKEAWAYS.get(category, category)} (adjusted p {shown}).")
    parts.append(READING_NOTE + (" " + UNKNOWN_NOTE if unknown else ""))
    if band and band.get("low") is None:
        if band.get("invalid_limit"):
            parts.append("The optional mixed-model band was not computed (invalid server time-limit setting); "
                         "the trend results are unchanged.")
        elif band.get("time_limit") is not None:
            parts.append(f"The optional mixed-model band was not computed within this server's time limit "
                         f"({band['time_limit']:g} s for all bands); the trend results are unchanged.")
        else:
            parts.append(f"The mixed-effects band is not drawn: {band['failures']} of {band['rounds']} site "
                         "resamples failed (more than 10%).")
    return " ".join(parts)


def caption_details(band, row=None):
    """The numbers and method behind one chart (under "About this chart"; appended to the caption in the PDF)."""

    parts = []
    if row is not None and row.get("Status") == "Fitted":
        parts.append(f"Slope {row['Slope_Log_Odds_Per_30_Days']:+.3f} log-odds per 30 days (95% CI "
                     f"{row['Slope_CI_Lower']:+.3f} to {row['Slope_CI_Upper']:+.3f}); fitted change "
                     f"{row['Fitted_Change_Percentage_Points']:+.1f} percentage points over the observed dates. "
                     "Benjamini-Hochberg adjusted p-value (5% false discovery rate).")
    parts.append(MARKER_NOTE)
    if band and band.get("low") is not None:
        parts.append(f"Dark line: mixed-effects mean with a site bootstrap band ({band['rounds']} resamples, "
                     f"{band['failures']} failed).")
    elif band and band.get("time_limit") is not None and not band.get("invalid_limit"):
        parts.append("A local run without the time limit computes the band.")
    return " ".join(parts)


def mixed_mean_band(band, mixed, first_date):
    """The mixed-effects mean and its site-bootstrap band in percent, on actual dates (drawn, never refitted).

    Used by the static chart and by the interactive chart data, so both show the same values.
    """

    grid = np.asarray(band["grid"], dtype=float)

    def percent(values):
        return 100 / (1 + np.exp(-np.asarray(values, dtype=float)))

    return pd.DataFrame({"Date": first_date + pd.to_timedelta(grid, unit="D"),
                         "Mean_Percent": percent(mixed["intercept"] + mixed["slope"] * grid / 30),
                         "Lower_Percent": percent(band["low"]), "Upper_Percent": percent(band["high"])})


def pooled_trajectory_figure(observations, curves, mixed, band, label):
    figure = new_figure(9.0, 4.2)
    axis = figure.subplots()
    style_axis(axis)
    sites = sorted(observations["Location_Name"].dropna().astype(str).unique())
    colors = {site: CATEGORICAL[index % len(CATEGORICAL)] for index, site in enumerate(sites)}
    known = observations[observations["Model_Use"].eq("Included")]
    values = list(known["Wilson_Upper"].astype(float) * 100) + list(known["VAF"].astype(float) * 100)
    values += list(curves["Upper_Percent"]) if len(curves) else []
    top = _top(values)
    for site in sites:
        color = colors[site]
        rows = known[known["Location_Name"].astype(str).eq(site)]
        for row in rows.to_dict("records"):
            if pd.notna(row["Wilson_Lower"]):
                axis.vlines(row["Collection_Date"], 100 * row["Wilson_Lower"], 100 * row["Wilson_Upper"],
                            color=color, linewidth=1.2, alpha=0.8, zorder=2)
            detected = row["Observation_State"] == "Mutation detected"
            axis.scatter([row["Collection_Date"]], [100 * row["VAF"]], s=30, zorder=3, linewidth=1.2,
                         color=color if detected else SURFACE, edgecolor=color)
        curve = curves[curves["Unit"].astype(str).eq(site)] if len(curves) else curves
        if len(curve):
            axis.fill_between(curve["Date"], curve["Lower_Percent"], curve["Upper_Percent"], color=color,
                              alpha=0.12, linewidth=0, zorder=1)
            axis.plot(curve["Date"], curve["Fitted_Percent"], color=color, linewidth=1.6, zorder=2)
    gaps = observations[observations["Model_Use"].eq("Not modeled: no known value (not treated as 0)")
                        & observations["Collection_Date"].notna()]
    if len(gaps):
        axis.scatter(gaps["Collection_Date"], [-0.07 * top] * len(gaps), marker="x", s=22, color=OTHER_GRAY,
                     linewidth=1.0, zorder=3)
    if band and band.get("low") is not None and mixed.get("fitted"):
        curve = mixed_mean_band(band, mixed, known["Collection_Date"].min())
        axis.fill_between(curve["Date"], curve["Lower_Percent"], curve["Upper_Percent"], color=TEXT, alpha=0.10,
                          linewidth=0, zorder=1)
        axis.plot(curve["Date"], curve["Mean_Percent"], color=TEXT, linewidth=2.6, zorder=4)
    axis.axhline(0, color=MUTED_TEXT, linewidth=0.8)
    axis.set_ylim(-0.12 * top, top)
    axis.set_ylabel(f"VAF (%), axis 0 to {top:g}%")
    axis.set_title(label)
    date_axis(axis)
    handles = [Line2D([], [], marker="o", linestyle="", color=colors[site], label=site) for site in sites[:8]]
    if len(sites) > 8:
        handles.append(Line2D([], [], linestyle="", label=f"+{len(sites) - 8} more sites"))
    handles.append(Line2D([], [], marker="o", linestyle="", markerfacecolor=SURFACE, color=MUTED_TEXT,
                          label="Supported non-detection"))
    handles.append(Line2D([], [], marker="|", linestyle="", markersize=9, markeredgewidth=1.2, color=MUTED_TEXT,
                          label="95% read-sampling interval"))
    if len(curves):  # the count-model entries only when its curves are drawn
        handles += [Line2D([], [], color=MUTED_TEXT, linewidth=1.6, label="Fitted site trajectory (count model)"),
                    Patch(color=MUTED_TEXT, alpha=0.15, label="95% confidence band (count model)")]
    if band and band.get("low") is not None and mixed.get("fitted"):
        handles.append(Line2D([], [], color=TEXT, linewidth=2.6, label="Mixed-effects mean (bootstrap band)"))
    if len(gaps):
        handles.append(Line2D([], [], marker="x", linestyle="", color=OTHER_GRAY, label="Unknown value (not 0)"))
    figure.legend(handles=handles, fontsize=7, frameon=False, loc="outside lower center", ncol=4)
    return to_png(figure)


def individual_trajectory_figure(counts, curves, label):
    figure = new_figure(9.0, 3.8)
    axis = figure.subplots()
    style_axis(axis)
    lower, upper = wilson_interval(counts["Carriers"].astype(float), counts["Callable_Sequences"].astype(float))
    share = 100 * counts["Carriers"] / counts["Callable_Sequences"]
    top = _top(list(100 * np.asarray(upper)) + list(share))
    color = CATEGORICAL[2]
    axis.vlines(counts["Collection_Date"], 100 * np.asarray(lower), 100 * np.asarray(upper), color=color,
                linewidth=1.2, zorder=2)
    axis.scatter(counts["Collection_Date"], share, s=30, color=color, zorder=3)
    for date, value, n in zip(counts["Collection_Date"], share, counts["Callable_Sequences"]):
        axis.annotate(f"n={int(n)}", (date, value), textcoords="offset points", xytext=(0, -11), ha="center",
                      fontsize=6.5, color=MUTED_TEXT)
    if len(curves):
        axis.fill_between(curves["Date"], curves["Lower_Percent"], curves["Upper_Percent"], color=color, alpha=0.12,
                          linewidth=0)
        axis.plot(curves["Date"], curves["Fitted_Percent"], color=color, linewidth=1.8)
    axis.set_ylim(-0.04 * top, top)
    axis.set_ylabel(f"Carriers among callable sequences (%), 0 to {top:g}%")
    axis.set_title(label)
    date_axis(axis)
    return to_png(figure)


def estimate_figure(results, limit=30):
    """Dot-and-interval plot of the fitted slopes (log-odds per 30 days); colored by the FDR category."""

    fitted = results[results["Status"].eq("Fitted")].sort_values(
        ["Biological_Observations", "Dates", "Variant_Key"], ascending=[False, False, True]).head(limit)
    fitted = fitted.sort_values("Slope_Log_Odds_Per_30_Days")
    figure = new_figure(9.0, max(2.6, 0.22 * len(fitted) + 1.2))
    axis = figure.subplots()
    style_axis(axis)
    y = np.arange(len(fitted))
    colors = [CATEGORY_COLORS.get(category, OTHER_GRAY) for category in fitted["Change_Category"]]
    axis.hlines(y, fitted["Slope_CI_Lower"], fitted["Slope_CI_Upper"], color=colors, linewidth=1.4)
    axis.scatter(fitted["Slope_Log_Odds_Per_30_Days"], y, color=colors, s=20, zorder=3)
    axis.axvline(0, color=MUTED_TEXT, linewidth=0.8)
    labels = [key.split(":", 1)[1] + (f" {gene}" if gene else "") for key, gene in
              zip(fitted["Variant_Key"], fitted["Gene"].fillna(""))]
    axis.set_yticks(y, labels, fontsize=7)
    axis.set_xlabel("Slope, log-odds per 30 days (95% CI)")
    present = [name for name in CATEGORY_COLORS if name in set(fitted["Change_Category"])]
    figure.legend(handles=[Line2D([], [], marker="o", color=CATEGORY_COLORS[name], label=name) for name in present],
                  fontsize=7, frameon=False, loc="outside lower center", ncol=3)
    return to_png(figure)


def cross_source_figure(individual_counts, pooled_observations, label):
    """Side by side on one time axis: individual carrier proportion (top) and pooled VAF (bottom)."""

    figure = new_figure(9.0, 4.8)
    top_axis, bottom_axis = figure.subplots(2, 1, sharex=True)
    for axis in (top_axis, bottom_axis):
        style_axis(axis)
    if len(individual_counts):
        lower, upper = wilson_interval(individual_counts["Carriers"].astype(float),
                                       individual_counts["Callable_Sequences"].astype(float))
        share = 100 * individual_counts["Carriers"] / individual_counts["Callable_Sequences"]
        top_axis.vlines(individual_counts["Collection_Date"], 100 * np.asarray(lower), 100 * np.asarray(upper),
                        color=CATEGORICAL[2], linewidth=1.2)
        top_axis.scatter(individual_counts["Collection_Date"], share, marker="^", s=34, color=CATEGORICAL[2])
        top_axis.set_ylim(-4, _top(list(100 * np.asarray(upper))))
    top_axis.set_ylabel("Individual:\ncarriers / callable (%)", fontsize=8)
    known = pooled_observations[pooled_observations["Model_Use"].eq("Included")]
    if len(known):
        bottom_axis.vlines(known["Collection_Date"], 100 * known["Wilson_Lower"].astype(float),
                           100 * known["Wilson_Upper"].astype(float), color=CATEGORICAL[0], linewidth=1.2)
        bottom_axis.scatter(known["Collection_Date"], 100 * known["VAF"].astype(float), s=28, color=CATEGORICAL[0])
        bottom_axis.set_ylim(-4, _top(list(100 * known["Wilson_Upper"].astype(float))))
    gaps = pooled_observations[pooled_observations["Model_Use"].eq("Not modeled: no known value (not treated as 0)")
                               & pooled_observations["Collection_Date"].notna()]
    if len(gaps):
        bottom_axis.scatter(gaps["Collection_Date"], [-2] * len(gaps), marker="x", s=20, color=OTHER_GRAY)
    bottom_axis.set_ylabel("Pooled:\nVAF (%)", fontsize=8)
    top_axis.set_title(label + " - two different measurements, shown separately")
    date_axis(bottom_axis)
    return to_png(figure)
