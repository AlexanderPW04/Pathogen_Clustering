"""Longitudinal models for repeated genomic measurements (Genomic Change Monitoring).

Inspired by the growth-curve analysis of Stegmann et al. (2020, npj Digital
Medicine 3:132), which followed repeated speech measurements per participant
with linear mixed-effects models (random intercepts and slopes) fitted in R.
Here the repeated measurement is a mutation's alternative-read count at a
documented sampling site, so the models are adapted, not replicated:

1. Count model (primary, any number of sites)
       E[K_ij] = n_ij p_ij,  Var[K_ij] = n_ij p_ij (1 - p_ij) (1 + (n_ij - 1) rho)
       logit(p_ij) = a_i + b * t_ij
   K = alternative reads, n = usable depth, i = sampling site, j = sampling
   event, t = days since the mutation's first included observation / 30.
   Each site has its own baseline a_i (fixed effect) and the sites share one
   slope b, so a change in which sites were sampled cannot by itself create a
   trend. The variance is the beta-binomial one: extra variation between
   sampling events (biological, technical, and site-level) grows with depth,
   so deep samples do not dominate. rho is estimated by Williams' (1982)
   moment method: the binomial GLM is refitted with weights
   1 / (1 + (n - 1) rho) and rho is chosen so that the weighted Pearson
   X^2 equals its residual degrees of freedom (rho = 0 when X^2 <= df).
   Intervals use the t distribution with residual df - 1 (rho is estimated).
   This rho is a residual estimate across sampling events, NOT the
   technical-replicate calibration of the uncertainty module.

2. Slope heterogeneity across documented sites: an F test comparing
   site-specific slopes with the common slope, with the Williams weights of
   the site-specific model.

3. Mixed-effects growth curve (Stegmann-type), only with >= 5 sites:
       y_ij = beta_0 + beta_1 * t_ij + b_0i + b_1i * t_ij + e_ij
   with y = empirical logit log((K + 0.5) / (n - K + 0.5)), fitted by REML
   (statsmodels MixedLM). If the random slope is not identifiable (singular
   or boundary fit) a random-intercept model is reported instead; if that
   also fails nothing is reported for this model.

Nothing here invents an observation: only known values (detections and
supported non-detections with read counts) enter a model, and every model
that is not fitted carries its reason.
"""

import time
import warnings

import numpy as np
import pandas as pd
from functools import lru_cache


@lru_cache(maxsize=1)
def _libraries():
    """statsmodels and scipy, imported on the first model fit only (about 57 MB on the small server).

    Only the two estimators used here are imported, not statsmodels.api (about 82 MB).
    """

    from scipy import optimize, stats
    from statsmodels.genmod.families import Binomial
    from statsmodels.genmod.generalized_linear_model import GLM
    from statsmodels.regression.mixed_linear_model import MixedLM

    return {"GLM": GLM, "Binomial": Binomial, "MixedLM": MixedLM, "optimize": optimize, "stats": stats}


class _Lazy:
    """Attribute access on scipy.stats / scipy.optimize without importing them at application start."""

    def __init__(self, name):
        self.name = name

    def __getattr__(self, attribute):
        return getattr(_libraries()[self.name], attribute)


stats = _Lazy("stats")
optimize = _Lazy("optimize")

DAYS_PER_UNIT = 30  # slopes are per 30 days, the "month" used by Stegmann et al.
MIN_DATES = 4  # distinct dates with read counts (two parameters + >= 2 df for the dispersion)
# Repeated measurements within sites (final release, audit F-38; validation/longitudinal_safeguards.py):
# one site with >= 4 dates, or two sites with >= 3 dates each. Two sampling rounds, however staggered
# over the calendar, never qualify; dates pooled over sites do not replace repeated measurements.
MIN_DATES_ONE_SITE = 4
MIN_DATES_TWO_SITES = 3
MIN_RESIDUAL_DF = 2
MIN_SITES_MIXED = 5  # fewer groups say little about between-site variance
MIN_DATES_PER_SITE_MIXED = 3  # a site needs three dates to inform its own slope
MAX_ABS_LINEAR_PREDICTOR = 25.0  # beyond this the fit is (quasi-)separated
EMPIRICAL_LOGIT_OFFSET = 0.5
FDR_LEVEL = 0.05
BOOTSTRAP_ROUNDS = 200
BOOTSTRAP_SEED = 461
BOOTSTRAP_MAX_FAILURE_SHARE = 0.10


class BandTimeLimit(Exception):
    """The bootstrap band was stopped at its time limit (final release, finding F-42).

    The band is a display supplement for the mixed model; slopes, intervals,
    adjusted p-values, and categories never use it. A stopped band is
    discarded, never drawn from fewer resamples, so every band that IS drawn
    is the same as on any other computer.
    """


MIXED_OPTIMIZERS = ("lbfgs", "bfgs", "powell")

COUNT_MODEL = "Overdispersed binomial logistic growth curve (site baselines, common slope; Williams)"
HETEROGENEITY_TEST = "F test: site-specific versus common slope (Williams weights)"
MIXED_MODEL = "Linear mixed-effects growth curve (empirical logit, REML)"
MIXED_INTERCEPT_ONLY = "Linear mixed-effects growth curve, random intercept only (empirical logit, REML)"
SLOPE_UNITS = "log-odds per 30 days"


def not_fitted(reason, **extra):
    return {"fitted": False, "reason": reason, **extra}


# The eligibility messages, written once: the models below and the fast pre-check in
# genomics/longitudinal_analysis.py (which skips model code for ineligible mutations) both use them.
def too_few_dates(dates, **extra):
    return not_fitted(f"Fewer than {MIN_DATES} distinct dates with read counts ({dates} available)", dates=dates,
                      **extra)


def repeated_measurement_problem(dates_per_unit):
    """Why the repeated measurements within sites are insufficient (audit F-38), or "" when they suffice.

    `dates_per_unit` is the number of distinct collection dates of each site
    (one value for a single series). Technical replicates and several
    specimens of one date are one date.
    """

    counts = sorted((int(value) for value in dates_per_unit), reverse=True)
    if counts and (counts[0] >= MIN_DATES_ONE_SITE or sum(value >= MIN_DATES_TWO_SITES for value in counts) >= 2):
        return ""
    shown = ", ".join(map(str, counts[:6])) or "none"
    return (f"Too few repeated measurements within sites: needs one site with {MIN_DATES_ONE_SITE}+ dates or two "
            f"sites with {MIN_DATES_TWO_SITES}+ dates each (dates per site: {shown})")


def heterogeneity_needs_sites(sites):
    return not_fitted("Needs two or more sites with three or more dates each", units=int(sites))


def mixed_needs_sites(sites, observations):
    return not_fitted(f"Needs {MIN_SITES_MIXED} or more sites with {MIN_DATES_PER_SITE_MIXED} or more dates each "
                      f"({sites} available)", units=int(sites), observations=int(observations))


def _usable(frame, unit_column):
    data = frame[["Alt_Reads", "Usable_Depth", "Days"] + ([unit_column] if unit_column else [])].copy()
    data["Alt_Reads"] = pd.to_numeric(data["Alt_Reads"], errors="coerce")
    data["Usable_Depth"] = pd.to_numeric(data["Usable_Depth"], errors="coerce")
    data = data[data["Usable_Depth"].gt(0) & data["Alt_Reads"].ge(0) & data["Days"].notna()
                & data["Alt_Reads"].le(data["Usable_Depth"])]
    if unit_column:
        data = data[data[unit_column].astype(str).str.strip().ne("")]
    return data.reset_index(drop=True)


def _units_with_change(data, unit_column, minimum_dates=2):
    """Units observed on at least `minimum_dates` distinct dates (others carry no within-unit change)."""

    if not unit_column:
        return data, []
    dates = data.groupby(unit_column)["Days"].nunique()
    keep = sorted(dates[dates >= minimum_dates].index)
    dropped = sorted(dates[dates < minimum_dates].index)
    return data[data[unit_column].isin(keep)].reset_index(drop=True), dropped


def _design(data, unit_column, site_slopes=False):
    t = data["Days"].to_numpy(dtype=float) / DAYS_PER_UNIT
    if unit_column and data[unit_column].nunique() > 1:
        units = sorted(data[unit_column].unique())
        dummies = np.column_stack([data[unit_column].eq(unit).to_numpy(dtype=float) for unit in units])
        slopes = dummies * t[:, None] if site_slopes else t[:, None]
        return np.column_stack([dummies, slopes]), units
    return np.column_stack([np.ones_like(t), t]), [None]


def _glm(data, exog, rho=0.0):
    """Binomial GLM (statsmodels IRLS) with Williams weights 1 / (1 + (n - 1) rho)."""

    depth = data["Usable_Depth"].to_numpy(dtype=float)
    endog = np.column_stack([data["Alt_Reads"].to_numpy(dtype=float),
                             (data["Usable_Depth"] - data["Alt_Reads"]).to_numpy(dtype=float)])
    weights = 1.0 / (1.0 + (depth - 1.0) * rho)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        libraries = _libraries()
        fit = libraries["GLM"](endog, exog, family=libraries["Binomial"](), var_weights=weights).fit()
    messages = [str(item.message) for item in caught]
    return fit, messages


def weighted_pearson(fit, data, exog, rho):
    """Pearson X^2 with Williams weights (computed directly, not taken from the library)."""

    alt = data["Alt_Reads"].to_numpy(dtype=float)
    depth = data["Usable_Depth"].to_numpy(dtype=float)
    p = 1 / (1 + np.exp(-(exog @ np.asarray(fit.params))))
    weights = 1.0 / (1.0 + (depth - 1.0) * rho)
    return float(np.sum(weights * (alt - depth * p) ** 2 / (depth * p * (1 - p))))


def williams_rho(data, exog, df_resid):
    """Williams' moment estimate of rho: weighted Pearson X^2 = residual df (scipy brentq root)."""

    def excess(rho):
        fit, _ = _glm(data, exog, rho)
        return weighted_pearson(fit, data, exog, rho) - df_resid

    if excess(0.0) <= 0:
        return 0.0
    upper = 0.999
    if excess(upper) > 0:
        return upper
    return float(optimize.brentq(excess, 0.0, upper, xtol=1e-7, rtol=1e-6, maxiter=100))


def _separated(fit, exog):
    eta = exog @ np.asarray(fit.params)
    return (not getattr(fit, "converged", True)) or not np.all(np.isfinite(eta)) \
        or np.max(np.abs(eta)) > MAX_ABS_LINEAR_PREDICTOR or not np.all(np.isfinite(fit.bse))


def fit_count_trend(frame, unit_column="Location_Name", minimum_rule=True):
    """Fit the count model to one mutation's known observations.

    `frame` has Alt_Reads, Usable_Depth, Days (days since the first included
    observation) and, optionally, the sampling-unit column; each row is one
    sampling event (site and date). Returns a dictionary; `fitted` is False
    with a `reason` whenever the model cannot be estimated reliably.
    `minimum_rule=False` skips only the repeated-measurement rule, so the
    validation study can compare it with the earlier pooled-date rule.
    """

    data = _usable(frame, unit_column)
    data, dropped_units = _units_with_change(data, unit_column)
    base = {"dropped_units": dropped_units, "observations": len(data),
            "dates": int(data["Days"].nunique()) if len(data) else 0,
            "units": int(data[unit_column].nunique()) if unit_column and len(data) else (1 if len(data) else 0)}
    if base["dates"] < MIN_DATES:
        return too_few_dates(**base)
    if minimum_rule:
        per_unit = data.groupby(unit_column)["Days"].nunique() if unit_column else [base["dates"]]
        problem = repeated_measurement_problem(per_unit)
        if problem:
            return not_fitted(problem, **base)
    alt, depth = data["Alt_Reads"].sum(), data["Usable_Depth"].sum()
    if alt == 0:
        return not_fitted("Constant profile: every included observation has 0 alternative reads", **base)
    if alt == depth:
        return not_fitted("Constant profile: every included observation has only alternative reads", **base)
    exog, units = _design(data, unit_column)
    df_resid = len(data) - exog.shape[1]
    if df_resid < MIN_RESIDUAL_DF:
        return not_fitted(f"Too few observations for the number of sites (residual df {df_resid} < "
                          f"{MIN_RESIDUAL_DF})", **base)
    try:
        first, messages = _glm(data, exog)
        if _separated(first, exog):
            return not_fitted("Not estimable: complete or quasi-complete separation, or no convergence", **base)
        pearson = weighted_pearson(first, data, exog, 0.0)
        rho = williams_rho(data, exog, df_resid)
        fit, more = _glm(data, exog, rho)
    except Exception as error:  # noqa: BLE001 - reported, never hidden
        return not_fitted(f"Model estimation failed: {error}", **base)
    if _separated(fit, exog):
        return not_fitted("Not estimable: separation or no convergence after the overdispersion step", **base)
    # rho absorbs the extra variation, so the weighted X^2 equals its df; scale stays >= 1 when rho = 0.
    scale = max(1.0, weighted_pearson(fit, data, exog, rho) / df_resid)
    covariance = np.asarray(fit.cov_params()) * scale
    slope, se = float(fit.params[-1]), float(np.sqrt(covariance[-1, -1]))
    df_t = max(df_resid - 1, 1)  # one df spent on rho
    t_critical = stats.t.ppf(0.975, df_t)
    span = (float(data["Days"].min()), float(data["Days"].max()))
    change, change_low, change_high = fitted_change(fit.params, covariance, units, data, unit_column,
                                                    t_critical)
    return {
        "fitted": True, "reason": "", "model": COUNT_MODEL, **base,
        "slope": slope, "slope_se": se,
        "slope_low": slope - t_critical * se, "slope_high": slope + t_critical * se,
        "odds_ratio": float(np.exp(slope)),
        "p_value": float(2 * stats.t.sf(abs(slope / se), df_t)) if se > 0 else np.nan,
        "rho": rho, "dispersion": pearson / df_resid, "pearson_chi2": pearson, "df_resid": int(df_resid),
        "deviance": float(fit.deviance), "converged": bool(getattr(fit, "converged", True)),
        "first_day": span[0], "last_day": span[1],
        "change_points": change, "change_low": change_low, "change_high": change_high,
        "warnings": "; ".join(dict.fromkeys(messages + more)),
        "params": np.asarray(fit.params), "covariance": covariance, "unit_labels": units,
        "t_critical": t_critical,
    }


def _rows(units, unit, t):
    """Design rows for one unit (None = single-unit model) at times t (in 30-day units)."""

    t = np.asarray(t, dtype=float)
    if units == [None]:
        return np.column_stack([np.ones_like(t), t])
    rows = np.zeros((len(t), len(units) + 1))
    rows[:, units.index(unit)] = 1.0
    rows[:, -1] = t
    return rows


def fitted_change(params, covariance, units, data, unit_column, t_critical):
    """Fitted percentage-point change from each site's first to last date, averaged over sites (delta method)."""

    params = np.asarray(params)
    changes, gradients = [], []
    for unit in units:
        days = data["Days"] if unit is None else data.loc[data[unit_column].eq(unit), "Days"]
        rows = _rows(units, unit, [days.min() / DAYS_PER_UNIT, days.max() / DAYS_PER_UNIT])
        p = 1 / (1 + np.exp(-(rows @ params)))
        changes.append(p[1] - p[0])
        gradients.append(p[1] * (1 - p[1]) * rows[1] - p[0] * (1 - p[0]) * rows[0])
    change, gradient = float(np.mean(changes)), np.mean(gradients, axis=0)
    se = float(np.sqrt(max(gradient @ covariance @ gradient, 0.0)))
    return 100 * change, 100 * (change - t_critical * se), 100 * (change + t_critical * se)


def trajectory(fit, data, unit_column="Location_Name", points=12):
    """Fitted proportion with a 95% confidence band for each unit, within its observed dates only."""

    if not fit.get("fitted"):
        return pd.DataFrame()
    data = _usable(data, unit_column)
    rows = []
    for unit in fit["unit_labels"]:
        days = data["Days"] if unit is None else data.loc[data[unit_column].eq(unit), "Days"]
        if days.empty:
            continue
        grid = np.linspace(days.min(), days.max(), points)
        design = _rows(fit["unit_labels"], unit, grid / DAYS_PER_UNIT)
        eta = design @ fit["params"]
        se = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", design, fit["covariance"], design), 0.0))
        for day, centre, width in zip(grid, eta, se):
            rows.append({"Unit": unit if unit is not None else "", "Days": float(day),
                         "Fitted_Percent": 100 / (1 + np.exp(-centre)),
                         "Lower_Percent": 100 / (1 + np.exp(-(centre - fit["t_critical"] * width))),
                         "Upper_Percent": 100 / (1 + np.exp(-(centre + fit["t_critical"] * width)))})
    return pd.DataFrame(rows)


def slope_heterogeneity(frame, unit_column="Location_Name"):
    """Do the documented sites share one slope? Quasi-likelihood F test (site slopes vs common slope)."""

    data = _usable(frame, unit_column)
    data, _ = _units_with_change(data, unit_column, minimum_dates=3)
    sites = data[unit_column].nunique() if len(data) else 0
    if sites < 2:
        return heterogeneity_needs_sites(sites)
    reduced_exog, _ = _design(data, unit_column)
    full_exog, _ = _design(data, unit_column, site_slopes=True)
    df_full = len(data) - full_exog.shape[1]
    if df_full < 1:
        return not_fitted("Too few observations to compare site slopes", units=int(sites))
    try:
        first, _ = _glm(data, full_exog)
        if _separated(first, full_exog):
            return not_fitted("Not estimable: separation or no convergence", units=int(sites))
        rho = williams_rho(data, full_exog, df_full)
        reduced, _ = _glm(data, reduced_exog, rho)
        full, _ = _glm(data, full_exog, rho)
    except Exception as error:  # noqa: BLE001
        return not_fitted(f"Model estimation failed: {error}", units=int(sites))
    if _separated(full, full_exog) or _separated(reduced, reduced_exog):
        return not_fitted("Not estimable: separation or no convergence", units=int(sites))
    scale = max(1.0, weighted_pearson(full, data, full_exog, rho) / df_full)
    df_difference = full_exog.shape[1] - reduced_exog.shape[1]
    f_value = max(float(reduced.deviance - full.deviance), 0.0) / df_difference / scale
    df_denominator = max(df_full - 1, 1)
    return {"fitted": True, "reason": "", "model": HETEROGENEITY_TEST, "units": int(sites),
            "f_value": f_value, "df_numerator": int(df_difference), "df_denominator": int(df_denominator),
            "p_value": float(stats.f.sf(f_value, df_difference, df_denominator)), "rho": rho}


def empirical_logit(alt, depth):
    alt, depth = np.asarray(alt, dtype=float), np.asarray(depth, dtype=float)
    return np.log((alt + EMPIRICAL_LOGIT_OFFSET) / (depth - alt + EMPIRICAL_LOGIT_OFFSET))


def _mixed(y, t, groups, random_slope):
    exog = np.column_stack([np.ones_like(t), t])
    exog_re = exog if random_slope else exog[:, :1]
    # statsmodels' own optimizers in turn; the first converged REML fit is used (L-BFGS can fail on a
    # boundary variance with a singular-matrix error that BFGS or Powell handle).
    fit, messages, error = None, [], None
    for method in MIXED_OPTIMIZERS:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                candidate = _libraries()["MixedLM"](y, exog, groups=groups, exog_re=exog_re).fit(
                    reml=True, method=[method])
            except (np.linalg.LinAlgError, ValueError) as problem:
                error = problem
                continue
        messages = [str(item.message) for item in caught]
        fit = candidate
        if candidate.converged:
            break
    if fit is None:
        raise RuntimeError(f"every optimizer failed ({error})")
    covariance = np.atleast_2d(np.asarray(fit.cov_re, dtype=float))
    boundary = (not fit.converged or not np.all(np.isfinite(covariance))
                or np.min(np.linalg.eigvalsh(covariance)) <= 1e-8 * max(1.0, float(fit.scale))
                or any("boundary" in text.lower() or "singular" in text.lower() for text in messages))
    return fit, covariance, boundary, messages


def fit_growth_curve(frame, unit_column="Location_Name"):
    """Stegmann-type linear mixed-effects growth curve with random site intercepts and slopes."""

    data = _usable(frame, unit_column)
    data, _ = _units_with_change(data, unit_column, minimum_dates=MIN_DATES_PER_SITE_MIXED)
    sites = int(data[unit_column].nunique()) if len(data) else 0
    base = {"units": sites, "observations": len(data)}
    if sites < MIN_SITES_MIXED:
        return mixed_needs_sites(sites, len(data))
    y = empirical_logit(data["Alt_Reads"], data["Usable_Depth"])
    t = data["Days"].to_numpy(dtype=float) / DAYS_PER_UNIT
    groups = data[unit_column].astype(str).to_numpy()
    notes = []
    for random_slope in (True, False):
        try:
            fit, covariance, boundary, messages = _mixed(y, t, groups, random_slope)
        except Exception as error:  # noqa: BLE001
            notes.append(f"{'Random-slope' if random_slope else 'Random-intercept'} fit failed: {error}")
            continue
        if boundary:
            notes.append(("Random slope not identifiable (singular or boundary fit)" if random_slope
                          else "Random intercept not identifiable (singular or boundary fit)"))
            continue
        slope, se = float(fit.fe_params[1]), float(fit.bse_fe[1])
        sd = np.sqrt(np.diag(covariance))
        return {
            "fitted": True, "reason": "; ".join(notes), **base,
            "model": MIXED_MODEL if random_slope else MIXED_INTERCEPT_ONLY, "random_slope": random_slope,
            "intercept": float(fit.fe_params[0]), "slope": slope, "slope_se": se,
            "slope_low": slope - 1.959964 * se, "slope_high": slope + 1.959964 * se,
            "p_value": float(2 * stats.norm.sf(abs(slope / se))) if se > 0 else np.nan,
            "sd_intercept": float(sd[0]), "sd_slope": float(sd[1]) if random_slope else np.nan,
            "correlation": (float(covariance[0, 1] / (sd[0] * sd[1])) if random_slope and sd[1] > 0 else np.nan),
            "residual_sd": float(np.sqrt(fit.scale)), "converged": bool(fit.converged),
            "warnings": "; ".join(dict.fromkeys(messages)),
        }
    return not_fitted("; ".join(notes) or "Mixed model could not be estimated", **base)


def bootstrap_mean_band(frame, unit_column="Location_Name", random_slope=True, grid=None,
                        rounds=BOOTSTRAP_ROUNDS, seed=BOOTSTRAP_SEED, deadline=None):
    """Percentile band for the mixed model's mean trajectory, resampling whole sites (cluster bootstrap).

    Observations from one site are dependent, so the resampling unit is the
    site, never the single observation. Each resample refits the same
    random-effects structure as the reported model. Returns (grid_days, lower, upper,
    failures); the band is None when more than 10% of rounds fail.

    deadline: an optional time.monotonic() value; when it passes before all
    rounds finish, BandTimeLimit is raised and no band is returned.
    """

    data = _usable(frame, unit_column)
    data, _ = _units_with_change(data, unit_column, minimum_dates=MIN_DATES_PER_SITE_MIXED)
    sites = sorted(data[unit_column].unique())
    grid = np.linspace(data["Days"].min(), data["Days"].max(), 12) if grid is None else np.asarray(grid)
    by_site = {site: data[data[unit_column].eq(site)] for site in sites}
    generator = np.random.default_rng(seed)
    curves, failures = [], 0
    for _ in range(rounds):
        if deadline is not None and time.monotonic() >= deadline:
            raise BandTimeLimit()
        chosen = generator.choice(len(sites), size=len(sites), replace=True)
        sample = pd.concat([by_site[sites[index]].assign(_unit=f"{position}") for position, index
                            in enumerate(chosen)], ignore_index=True)
        try:
            fit, _, _, _ = _mixed(empirical_logit(sample["Alt_Reads"], sample["Usable_Depth"]),
                                  sample["Days"].to_numpy(dtype=float) / DAYS_PER_UNIT,
                                  sample["_unit"].to_numpy(), random_slope)
        except Exception:  # noqa: BLE001 - counted as a failure
            failures += 1
            continue
        # A variance estimate at zero is a legitimate REML estimate inside a resample (it still gives a
        # mean trajectory); only a failed optimization or non-finite estimates count as failures.
        if not fit.converged or not np.all(np.isfinite(fit.fe_params)):
            failures += 1
            continue
        curves.append(fit.fe_params[0] + fit.fe_params[1] * grid / DAYS_PER_UNIT)
    if not curves or failures > BOOTSTRAP_MAX_FAILURE_SHARE * rounds:
        return grid, None, None, failures
    curves = np.asarray(curves)
    return grid, np.percentile(curves, 2.5, axis=0), np.percentile(curves, 97.5, axis=0), failures


def benjamini_hochberg(p_values):
    """Benjamini-Hochberg adjusted p-values (q-values); missing p-values stay missing."""

    p = pd.Series(p_values, dtype=float)
    valid = p.dropna()
    adjusted = pd.Series(np.nan, index=p.index)
    if valid.empty:
        return adjusted.to_numpy()
    order = valid.sort_values()
    m = len(order)
    ranked = order.to_numpy() * m / np.arange(1, m + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    adjusted[order.index] = np.minimum(ranked, 1.0)
    return adjusted.to_numpy()


SITE_TRAJECTORIES_DIFFER = "Site trajectories differ"


def classify(fit, q_value, complete, sites_differ=False):
    """Plain change category for one fitted mutation; FDR-controlled, never from the raw p-value alone.

    When the site-slope test shows that documented sites change differently
    (`sites_differ`), no common direction is reported (final release; the
    common-slope interval then covered the mean slope in only about half of
    the simulations, validation/longitudinal_safeguards.py). The BH family is
    unchanged: every fitted slope test stays in it.
    """

    if not fit.get("fitted"):
        return "Not modeled"
    if sites_differ:
        return SITE_TRAJECTORIES_DIFFER
    if pd.isna(q_value) or q_value >= FDR_LEVEL:
        return "No supported change"
    direction = "Increasing" if fit["slope"] > 0 else "Decreasing"
    return direction if complete else f"{direction} among known values"
