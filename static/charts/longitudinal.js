// Changes over time (Sprint 6): the estimated change per mutation and one mutation's time course, linked.
//
// Model statistics (slope, confidence interval, trend p-value, Benjamini-Hochberg adjusted p-value,
// status) belong to the model and appear only in the model summary and the fitted-line hover; a single
// observation has no p-value of its own. View controls never change a model result: they only choose
// what is drawn. "Re-run analysis" asks the server to fit the models again with new inputs, and the page
// then labels which settings produced the results it shows.

import {
  INK, MUTED, UNKNOWN_GRAY, axis, baseLayout, button, checkControl, clearEmpty, dateRangeControl, draw, el, field,
  emit, exportsAndTable, formatInt, formatNumber, formatP, formatPercent, formatSigned, hoverLines, inRange,
  isNum, listen, loadChart, pickerControl, percentTicks, postJSON, rowsOf, scopeNote, searchControl,
  selectControl, shortMutation, showEmpty, siteStyles,
} from "./core.js";

const UNKNOWN_USE = "Not modeled: no known value (not treated as 0)";
const DETECTED = "Mutation detected";
const CATEGORY_SYMBOLS = {
  Increasing: "triangle-up", Decreasing: "triangle-down", "Increasing among known values": "triangle-up-open",
  "Decreasing among known values": "triangle-down-open", "No supported change": "circle",
  "Site trajectories differ": "diamond",
};
const SORTS = [["data", "Amount of data"], ["change", "Estimated change"], ["p", "Adjusted p-value"]];
const LIMITS = [["10", "10"], ["30", "30"], ["50", "50"], ["100", "100"], ["all", "All"]];

function rgba(hex, alpha) {
  const value = parseInt(hex.slice(1), 16);
  return `rgba(${(value >> 16) & 255},${(value >> 8) & 255},${value & 255},${alpha})`;
}

function niceTop(values) {
  const finite = values.filter(isNum);
  const top = finite.length ? Math.max(...finite) : 5;
  return Math.min(100, Math.max(5, Math.ceil((top * 1.15) / 5) * 5));
}

export async function mount(container, context) {
  const index = await loadChart(context.results, "longitudinal");
  const siteStyle = siteStyles(context.meta);
  const sources = [...new Set(index.results.Source)];
  const original = makeVersion(index.results, index.families, null, null);
  const fallbackId = index.default[0] || original.list.find((row) => row.Status === "Fitted")?.Id || original.list[0].Id;
  const defaults = () => ({ selected: fallbackId, source: original.rows.get(fallbackId).Source, sort: "data",
                            limit: String(index.estimate_limit || 30), search: "", sites: null, start: null, end: null,
                            showObs: true, showFit: true, showUnc: true, sample: null });
  const state = defaults();
  let version = original;
  let rerunVersion = null;
  let entry = null;  // the selected mutation's observations and curves

  // ---- Layout --------------------------------------------------------------------------------------
  const summary = el("div", { className: "model-summary", "aria-live": "polite" });
  const mutationSearch = searchControl("Mutation", searchItems(), "Type a mutation, gene, or change", (item) => select(item.id));
  const sourceSelect = sources.length > 1
    ? selectControl("Source", sources.map((name) => [name, name]), state.source, (value) => {
      state.source = value;
      const first = version.list.find((row) => row.Source === value && row.Status === "Fitted") ||
        version.list.find((row) => row.Source === value);
      if (first) select(first.Id); else renderAll();
    }) : null;
  const versionNote = el("div", { className: "ichart-notice rerun", hidden: true });
  const topBar = el("div", { className: "ichart-toolbar" }, [mutationSearch.node, sourceSelect?.node,
    button("Reset view", resetView)]);

  // Time course
  const courseTitle = el("h4", { text: "Mutation changes over time" });
  const sitePicker = pickerControl("Sites", (context.meta.sites || []).map((site) => (
    { value: site, label: site, color: siteStyle(site).color })), (sites) => { state.sites = sites; renderCourse(); });
  const courseDates = dateRangeControl("Date range", (start, end) => { state.start = start; state.end = end; renderCourse(); });
  const showObs = checkControl("Observations", true, (on) => { state.showObs = on; renderCourse(); });
  const showFit = checkControl("Fitted lines", true, (on) => { state.showFit = on; renderCourse(); });
  const showUnc = checkControl("Show uncertainty", true, (on) => { state.showUnc = on; renderCourse(); });
  const courseBar = el("div", { className: "ichart-toolbar" }, [sitePicker.node, courseDates.node, showObs.node,
    showFit.node, showUnc.node]);
  const coursePlot = el("div", { className: "ichart-plot", role: "img", "aria-label": "Mutation frequency over time" });
  const courseScope = el("p", { className: "ichart-scope" });
  const courseNotes = el("p", { className: "help" });
  const courseBlock = el("div", { className: "ichart-block" }, [courseTitle, courseBar, courseScope, coursePlot,
    courseNotes]);

  // Estimated change
  const estimateFind = el("input", { type: "search", placeholder: "Filter by mutation or gene", "aria-label": "Search mutations" });
  estimateFind.addEventListener("input", () => { state.search = estimateFind.value.trim().toLowerCase(); renderEstimates(); });
  const sortSelect = selectControl("Sort by", SORTS, state.sort, (value) => { state.sort = value; renderEstimates(); });
  const limitSelect = selectControl("Show", LIMITS, state.limit, (value) => { state.limit = value; renderEstimates(); });
  const estimateBar = el("div", { className: "ichart-toolbar" }, [
    el("div", { className: "ichart-field" }, [el("span", { text: "Search" }), estimateFind]), sortSelect.node, limitSelect.node]);
  const estimatePlot = el("div", { className: "ichart-plot compact", role: "img", "aria-label": "Estimated change per mutation" });
  const estimateScope = el("p", { className: "ichart-scope" });
  const estimateBlock = el("div", { className: "ichart-block" }, [el("h4", { text: "Estimated change per mutation" }),
    el("p", { className: "help", text: "Click a mutation to open its time course." }), estimateBar, estimateScope,
    el("div", { className: "ichart-scroll", role: "region", tabindex: "0",
                "aria-label": "Estimated change per mutation (scrolls)" }, estimatePlot)]);

  container.replaceChildren(topBar, versionNote, summary, el("div", { className: "ichart-grid" }, [courseBlock, estimateBlock]));
  const courseExports = exportsAndTable(courseBlock, coursePlot, courseView);
  const estimateExports = exportsAndTable(estimateBlock, estimatePlot, estimateView);
  if (index.rerun) container.append(settingsPanel());

  await select(state.selected, { quiet: true });
  estimatePlot.on("plotly_click", (event) => {
    const point = event.points && event.points[0];
    if (point && point.customdata) select(point.customdata);
  });
  coursePlot.on("plotly_click", (event) => {
    const point = event.points && event.points[0];
    if (point && point.customdata && point.customdata.sample) {
      state.sample = point.customdata.sample;
      emit("sample", { id: state.sample, from: "longitudinal" });
      renderCourse();
    }
  });
  listen("mutation", (detail) => {
    if (detail.from === "longitudinal") return;
    const row = version.list.find((item) => item.Variant_Key === detail.key && item.Source === "Pooled samples") ||
      version.list.find((item) => item.Variant_Key === detail.key);
    if (!row) return;
    select(row.Id, { quiet: true });
    if (detail.open) container.scrollIntoView({ behavior: "smooth", block: "start" });
  });
  listen("sample", (detail) => {
    if (detail.from === "longitudinal") return;
    state.sample = detail.id;
    renderCourse();
  });

  // ---- Data and selection --------------------------------------------------------------------------
  function makeVersion(columns, families, curves, settings) {
    const list = rowsOf(columns);
    const rows = new Map(list.map((row) => [row.Id, row]));
    return { list, rows, families, curves, settings, isRerun: Boolean(settings) };
  }

  function label(row) {
    const change = row.Amino_Acid_Change || row.Gene;
    return shortMutation(row.Variant_Key) + (change ? ` (${change})` : "") +
      (sources.length > 1 && row.Source !== "Pooled samples" ? " — individual sequences" : "");
  }

  function searchItems() {
    return original.list.map((row) => ({ id: row.Id, label: label(row),
                                         aliases: [row.Variant_Key, shortMutation(row.Variant_Key)] }));
  }

  async function select(id, options = {}) {
    if (!original.rows.has(id)) return;
    state.selected = id;
    state.source = original.rows.get(id).Source;
    if (sourceSelect) sourceSelect.control.value = state.source;
    mutationSearch.control.value = label(original.rows.get(id));
    const chunk = await loadChart(context.results, `longitudinal/${index.chunks[id]}`);
    if (state.selected !== id) return; // a later selection won
    entry = chunk[id];
    renderAll();
    if (!options.quiet) emit("mutation", { key: original.rows.get(id).Variant_Key, from: "longitudinal" });
  }

  function resetView() {
    Object.assign(state, defaults());
    estimateFind.value = "";
    sortSelect.control.value = state.sort;
    limitSelect.control.value = state.limit;
    sitePicker.set(null);
    courseDates.set(null, null);
    for (const control of [showObs, showFit, showUnc]) control.control.checked = true;
    select(state.selected, { quiet: true });
  }

  function renderAll() {
    renderSummary();
    renderCourse();
    renderEstimates();
  }

  // ---- Model summary (the only place, with the fitted-line hover, that shows model statistics) ------
  function familyTests(row) {
    const family = version.families[row.Source];
    return typeof family === "number" ? family : family?.tests;
  }

  function versionLabel() {
    return version.isRerun ? `Re-run: ${describeSettings(version.settings)}` : "Original analysis";
  }

  function renderSummary() {
    const row = version.rows.get(state.selected);
    const base = original.rows.get(state.selected);
    if (!row) {
      summary.replaceChildren(el("p", { className: "takeaway",
        text: `${label(base)}: not part of this re-run (no observations remain with its settings).` }),
        el("p", { className: "help", text: `Results from: ${versionLabel()}.` }));
      return;
    }
    const fitted = row.Status === "Fitted";
    const takeaway = fitted ? (index.takeaways[row.Change_Category] || row.Change_Category) +
      (row.Change_Category === "No supported change" ? " (not proof that the frequency is stable)" : "")
      : `Not fitted: ${row.Reason_Not_Fitted || "no model result"}`;
    const pairs = [
      ["Estimated slope", fitted ? `${formatSigned(row.Slope_Log_Odds_Per_30_Days)} log-odds per 30 days` : "Not available (no fitted model)"],
      ["95% confidence interval", fitted ? `${formatSigned(row.Slope_CI_Lower)} to ${formatSigned(row.Slope_CI_Upper)}` : "Not available"],
      ["Fitted change", fitted && isNum(row.Fitted_Change_Percentage_Points)
        ? `${formatSigned(row.Fitted_Change_Percentage_Points, 1)} percentage points (95% CI ${formatSigned(row.Fitted_Change_CI_Lower, 1)} to ${formatSigned(row.Fitted_Change_CI_Upper, 1)})`
        : "Not available"],
      ["Trend p-value", fitted ? formatP(row.P_Value) : "Not available"],
      ["BH-adjusted p-value", fitted ? `${formatP(row.Q_Value_BH)} (${formatInt(familyTests(row))} tests, ${row.Source.toLowerCase()})` : "Not available"],
      ["Model status", fitted ? `Fitted: ${row.Change_Category}` : "Not fitted"],
      ["Data", `${formatInt(row.Biological_Observations)} observation(s), ${formatInt(row.Units)} site(s), ${formatInt(row.Dates)} date(s)` +
        (row.Unknown_Observations ? `; ${formatInt(row.Unknown_Observations)} unknown` : "")],
      ["Results from", versionLabel()],
    ];
    summary.replaceChildren(
      el("p", { className: "takeaway", text: `${label(row)}: ${takeaway}` }),
      el("dl", {}, pairs.flatMap(([name, value]) => [el("dt", { text: name }), el("dd", { text: value })])));
    if (row.Site_Trajectory_Note && row.Change_Category === "Site trajectories differ") {
      summary.append(el("p", { className: "help", text: row.Site_Trajectory_Note }));
    }
  }

  function modelHover(row) {
    if (!row || row.Status !== "Fitted") return [["Model status", row ? `Not fitted: ${row.Reason_Not_Fitted}` : "Not in this re-run"]];
    return [
      ["Estimated slope", `${formatSigned(row.Slope_Log_Odds_Per_30_Days)} log-odds per 30 days (95% CI ${formatSigned(row.Slope_CI_Lower)} to ${formatSigned(row.Slope_CI_Upper)})`],
      ["Trend p-value", formatP(row.P_Value)],
      ["BH-adjusted p-value", `${formatP(row.Q_Value_BH)} (${formatInt(familyTests(row))} tests)`],
      ["Model status", `Fitted: ${row.Change_Category}`],
    ];
  }

  // ---- Time course ----------------------------------------------------------------------------------
  function usedByRerun(observation) {
    if (!version.isRerun) return true;
    const settings = version.settings;
    if (settings.sites && !settings.sites.includes(observation.Location_Name)) return false;
    if (!inRange(observation.Collection_Date, settings.start, settings.end)) return false;
    return !(settings.min_depth && observation.Usable_Depth < settings.min_depth);
  }

  function visibleSite(site) {
    return !state.sites || state.sites.has(site);
  }

  function courseRows() {
    const row = original.rows.get(state.selected);
    if (!entry) return { row, observations: [], unknown: [], curves: [], band: null };
    const curves = rowsOf(version.isRerun ? (version.curves[state.selected] || {}) : entry.curves);
    if (row.Source !== "Pooled samples") {
      const counts = rowsOf(entry.counts).filter((item) => inRange(item.Collection_Date, state.start, state.end));
      return { row, counts, curves: curves.filter((item) => inRange(item.Date, state.start, state.end)), band: null };
    }
    const all = rowsOf(entry.observations);
    const dated = (item) => inRange(item.Collection_Date, state.start, state.end);
    return {
      row, all,
      observations: all.filter((item) => item.Model_Use === "Included" && visibleSite(item.Location_Name) && dated(item)),
      unknown: all.filter((item) => item.Model_Use === UNKNOWN_USE && item.Collection_Date &&
        visibleSite(item.Location_Name) && dated(item)),
      curves: curves.filter((item) => visibleSite(item.Unit) && inRange(item.Date, state.start, state.end)),
      band: version.isRerun ? null : entry.band,
    };
  }

  function renderCourse() {
    const data = courseRows();
    const row = version.rows.get(state.selected);
    courseTitle.textContent = `Mutation changes over time: ${label(data.row)}`;
    const partial = Boolean(state.sites) || Boolean(state.start) || Boolean(state.end);
    scopeNote(courseScope, partial ? `Showing selected ${state.sites ? "sites" : ""}${state.sites && (state.start || state.end) ? " and " : ""}${state.start || state.end ? "dates" : ""}; the model uses the ${version.isRerun ? "re-run's inputs" : "full analysis"}.`
      : (version.isRerun ? "Fitted lines come from the re-run; points not used by it are gray." : "All sites and dates."), partial);
    const traces = data.counts ? individualTraces(data, row) : pooledTraces(data, row);
    clearEmpty(coursePlot);
    const empty = !traces.points;
    const notes = [];
    if (data.counts) {
      notes.push("Share of callable individual sequences carrying the mutation on each date (95% Wilson bars); not pooled VAF and not prevalence.");
    } else {
      notes.push("Filled markers: detected; open markers: supported non-detection. Bars: 95% read-sampling intervals. Lines: count-model site fits; shaded bands: 95% model confidence bands, drawn within the observed dates only.");
      if (data.unknown.length) notes.push("Gray crosses below the axis: frequency unknown (not 0%).");
      if (!version.isRerun && entry?.band_status) notes.push(`Mixed-effects band: ${entry.band_status}`);
      if (version.isRerun) notes.push("Mixed-effects bands are not computed in re-runs.");
      if (!version.isRerun && index.band_note && entry?.band === null && /time limit/.test(entry?.band_status || "")) notes.push(index.band_note);
    }
    courseNotes.textContent = notes.join(" ");
    draw(coursePlot, traces.data, traces.layout);
    if (empty) {
      showEmpty(coursePlot, "No observations match these filters.", "Clear filters", () => {
        state.sites = null; state.start = null; state.end = null;
        sitePicker.set(null); courseDates.set(null, null); renderCourse();
      });
    }
    courseExports.refresh();
  }

  function pooledTraces(data, row) {
    const traces = [];
    const sites = (context.meta.sites || []).filter((site) => data.observations.some((item) => item.Location_Name === site) ||
      data.curves.some((item) => item.Unit === site));
    const top = niceTop([
      ...data.observations.flatMap((item) => [item.VAF * 100, isNum(item.Wilson_Upper) ? item.Wilson_Upper * 100 : null]),
      ...(state.showFit || state.showUnc ? data.curves.map((item) => item.Upper_Percent) : []),
      ...(data.band ? data.band.Upper_Percent : [])]);
    for (const site of sites) {
      const style = siteStyle(site);
      const curve = data.curves.filter((item) => item.Unit === site);
      if (curve.length && state.showUnc) {
        traces.push({ x: curve.map((item) => item.Date), y: curve.map((item) => item.Lower_Percent), mode: "lines",
                      line: { width: 0, color: style.color }, hoverinfo: "skip", showlegend: false, legendgroup: site });
        traces.push({ x: curve.map((item) => item.Date), y: curve.map((item) => item.Upper_Percent), mode: "lines",
                      fill: "tonexty", fillcolor: rgba(style.color, 0.12), line: { width: 0, color: style.color },
                      hoverinfo: "skip", showlegend: false, legendgroup: site });
      }
      if (curve.length && state.showFit) {
        traces.push({ x: curve.map((item) => item.Date), y: curve.map((item) => item.Fitted_Percent), mode: "lines",
                      line: { color: style.color, width: 2 }, legendgroup: site, showlegend: false, name: `${site} fit`,
                      hovertemplate: "%{text}<extra></extra>",
                      text: curve.map((item) => hoverLines(`Fitted value (count model, ${site})`, [
                        ["Date", item.Date], ["Fitted value", formatPercent(item.Fitted_Percent)],
                        ["95% model confidence interval", `${formatPercent(item.Lower_Percent)} to ${formatPercent(item.Upper_Percent)}`],
                        ...modelHover(row)])) });
      }
      // One legend entry per site in its fixed color and marker (point styles vary within a site).
      traces.push({ x: [null], y: [null], mode: "markers", type: "scatter", name: site, legendgroup: site, hoverinfo: "skip",
                    marker: { color: style.color, symbol: style.symbol, size: 9 } });
      if (state.showObs) {
        const points = data.observations.filter((item) => item.Location_Name === site);
        const used = points.map(usedByRerun);
        traces.push({
          x: points.map((item) => item.Collection_Date), y: points.map((item) => item.VAF * 100), mode: "markers",
          type: "scatter", name: site, legendgroup: site, showlegend: false,
          customdata: points.map((item) => ({ sample: item.Sample_ID })),
          marker: { size: points.map((item) => (item.Sample_ID === state.sample ? 14 : 9)),
                    color: points.map((item, position) => (!used[position] ? "#ffffff" : item.Observation_State === DETECTED ? style.color : "#ffffff")),
                    symbol: style.symbol,
                    line: { color: points.map((item, position) => (used[position] ? style.color : UNKNOWN_GRAY)),
                            width: points.map((item) => (item.Sample_ID === state.sample ? 3 : 1.6)) } },
          error_y: { type: "data", symmetric: false, visible: state.showUnc, color: style.color, thickness: 1.2, width: 0,
                     array: points.map((item) => (isNum(item.Wilson_Upper) ? (item.Wilson_Upper - item.VAF) * 100 : NaN)),
                     arrayminus: points.map((item) => (isNum(item.Wilson_Lower) ? (item.VAF - item.Wilson_Lower) * 100 : NaN)) },
          hovertemplate: "%{text}<extra></extra>",
          text: points.map((item, position) => hoverLines(`Observation: ${item.Sample_ID}`, [
            ["Site", item.Location_Name], ["Date", item.Collection_Date],
            ["Specimen", item.Specimen_ID !== item.Sample_ID ? item.Specimen_ID : ""],
            ["Library", item.Library_ID],
            ["Observed frequency", formatPercent(item.VAF * 100)],
            ["Read depth", `${formatInt(item.Usable_Depth)} (${formatInt(item.Alt_Reads)} alternative reads)`],
            ["95% read-sampling interval", isNum(item.Wilson_Lower) ? `${formatPercent(item.Wilson_Lower * 100)} to ${formatPercent(item.Wilson_Upper * 100)}` : "Not available"],
            ["Observation state", item.Observation_State], ["Counts", item.Count_Source],
            ["Re-run", used[position] ? "" : "not used by this re-run (outside its sites, dates, or minimum depth)"]])),
        });
      }
    }
    if (data.unknown.length && state.showObs) {
      traces.push({ x: data.unknown.map((item) => item.Collection_Date), y: data.unknown.map(() => -0.07 * top),
                    mode: "markers", name: "Frequency unknown (not 0)", marker: { symbol: "x", size: 8, color: UNKNOWN_GRAY },
                    customdata: data.unknown.map((item) => ({ sample: item.Sample_ID })),
                    hovertemplate: "%{text}<extra></extra>",
                    text: data.unknown.map((item) => hoverLines(`Frequency unknown: ${item.Sample_ID}`, [
                      ["Site", item.Location_Name], ["Date", item.Collection_Date], ["Observation", item.Observation_State],
                      ["Note", "No known value; not treated as 0"]])) });
    }
    if (data.band && (state.showFit || state.showUnc)) {
      const band = rowsOf({ Date: data.band.Date, Mean_Percent: data.band.Mean_Percent, Lower_Percent: data.band.Lower_Percent,
                            Upper_Percent: data.band.Upper_Percent });
      if (state.showUnc) {
        traces.push({ x: band.map((item) => item.Date), y: band.map((item) => item.Lower_Percent), mode: "lines",
                      line: { width: 0 }, hoverinfo: "skip", showlegend: false, legendgroup: "mixed" });
        traces.push({ x: band.map((item) => item.Date), y: band.map((item) => item.Upper_Percent), mode: "lines",
                      fill: "tonexty", fillcolor: "rgba(27,36,48,0.10)", line: { width: 0 }, hoverinfo: "skip",
                      showlegend: false, legendgroup: "mixed" });
      }
      if (state.showFit) {
        traces.push({ x: band.map((item) => item.Date), y: band.map((item) => item.Mean_Percent), mode: "lines",
                      name: "Mixed-effects mean", legendgroup: "mixed", line: { color: INK, width: 3 },
                      hovertemplate: "%{text}<extra></extra>",
                      text: band.map((item) => hoverLines("Mixed-effects mean (all sites)", [
                        ["Date", item.Date], ["Fitted value", formatPercent(item.Mean_Percent)],
                        ["95% site-bootstrap band", `${formatPercent(item.Lower_Percent)} to ${formatPercent(item.Upper_Percent)}`],
                        ["Bootstrap", `${data.band.rounds} site resamples, ${data.band.failures} failed`]])) });
      }
    }
    const layout = baseLayout({
      height: 430, showlegend: true,
      xaxis: axis("Collection date", { type: "date" }),
      yaxis: axis("Observed frequency (VAF, %)", { range: [-0.12 * top, top], ...percentTicks(top) }),
      shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: MUTED, width: 1 } }],
    });
    return { data: traces, layout, points: data.observations.length + data.unknown.length };
  }

  function individualTraces(data, row) {
    const color = context.meta.categorical[2];
    const share = data.counts.map((item) => (100 * item.Carriers) / item.Callable_Sequences);
    const top = niceTop([...data.counts.map((item) => item.Wilson_Upper * 100), ...share,
                         ...data.curves.map((item) => item.Upper_Percent)]);
    const traces = [];
    if (data.curves.length && state.showUnc) {
      traces.push({ x: data.curves.map((item) => item.Date), y: data.curves.map((item) => item.Lower_Percent), mode: "lines",
                    line: { width: 0 }, hoverinfo: "skip", showlegend: false });
      traces.push({ x: data.curves.map((item) => item.Date), y: data.curves.map((item) => item.Upper_Percent), mode: "lines",
                    fill: "tonexty", fillcolor: rgba(color, 0.12), line: { width: 0 }, hoverinfo: "skip", showlegend: false });
    }
    if (data.curves.length && state.showFit) {
      traces.push({ x: data.curves.map((item) => item.Date), y: data.curves.map((item) => item.Fitted_Percent), mode: "lines",
                    name: "Fitted carrier proportion", line: { color, width: 2 }, hovertemplate: "%{text}<extra></extra>",
                    text: data.curves.map((item) => hoverLines("Fitted carrier proportion", [
                      ["Date", item.Date], ["Fitted value", formatPercent(item.Fitted_Percent)],
                      ["95% model confidence interval", `${formatPercent(item.Lower_Percent)} to ${formatPercent(item.Upper_Percent)}`],
                      ...modelHover(row)])) });
    }
    if (state.showObs) {
      traces.push({ x: data.counts.map((item) => item.Collection_Date), y: share, mode: "markers", name: "Carriers among callable sequences",
                    marker: { color, size: 9 },
                    error_y: { type: "data", symmetric: false, visible: state.showUnc, color, thickness: 1.2, width: 0,
                               array: data.counts.map((item, position) => item.Wilson_Upper * 100 - share[position]),
                               arrayminus: data.counts.map((item, position) => share[position] - item.Wilson_Lower * 100) },
                    hovertemplate: "%{text}<extra></extra>",
                    text: data.counts.map((item, position) => hoverLines(`Sequences collected ${item.Collection_Date}`, [
                      ["Carriers", `${formatInt(item.Carriers)} of ${formatInt(item.Callable_Sequences)} callable sequences`],
                      ["Share", formatPercent(share[position])],
                      ["95% Wilson interval", `${formatPercent(item.Wilson_Lower * 100)} to ${formatPercent(item.Wilson_Upper * 100)}`]])) });
    }
    return {
      data: traces, points: data.counts.length,
      layout: baseLayout({ height: 400, xaxis: axis("Collection date", { type: "date" }),
                           yaxis: axis("Carriers among callable sequences (%)", { range: [-0.04 * top, top], ...percentTicks(top) }) }),
    };
  }

  function courseView() {
    const data = courseRows();
    const notes = [`Mutation: ${data.row.Variant_Key} (${data.row.Source})`, `Results from: ${versionLabel()}`,
                   `Sites shown: ${state.sites ? [...state.sites].join("; ") : "all"}`,
                   `Dates shown: ${state.start || "first"} to ${state.end || "last"}`,
                   "View filters do not change the model; it uses the " + (version.isRerun ? "re-run's inputs." : "full analysis.")];
    if (data.counts) {
      return { title: `Changes over time ${shortMutation(data.row.Variant_Key)}`, notes,
               header: ["Collection_Date", "Carriers", "Callable_Sequences", "Wilson_Lower", "Wilson_Upper"],
               rows: data.counts.map((item) => [item.Collection_Date, item.Carriers, item.Callable_Sequences, item.Wilson_Lower, item.Wilson_Upper]) };
    }
    const header = ["Sample_ID", "Specimen_ID", "Location_Name", "Collection_Date", "Observation_State", "VAF",
                    "Alt_Reads", "Usable_Depth", "Wilson_Lower", "Wilson_Upper", "Model_Use"];
    const rows = [...data.observations, ...data.unknown].map((item) => header.map((name) => item[name]));
    return { title: `Changes over time ${shortMutation(data.row.Variant_Key)}`, notes, header, rows };
  }

  // ---- Estimated change -----------------------------------------------------------------------------
  function estimateRows() {
    const fitted = version.list.filter((row) => row.Source === state.source && row.Status === "Fitted" &&
      isNum(row.Slope_Log_Odds_Per_30_Days));
    const matches = state.search ? fitted.filter((row) => `${label(row)} ${row.Variant_Key} ${row.Gene || ""}`.toLowerCase()
      .includes(state.search)) : fitted;
    const order = {
      data: (a, b) => (b.Biological_Observations - a.Biological_Observations) || (b.Dates - a.Dates) ||
        a.Variant_Key.localeCompare(b.Variant_Key),
      change: (a, b) => (b.Slope_Log_Odds_Per_30_Days - a.Slope_Log_Odds_Per_30_Days),
      p: (a, b) => ((isNum(a.Q_Value_BH) ? a.Q_Value_BH : 2) - (isNum(b.Q_Value_BH) ? b.Q_Value_BH : 2)) ||
        (a.P_Value - b.P_Value),
    }[state.sort];
    const sorted = [...matches].sort(order);
    const limit = state.limit === "all" ? sorted.length : Number(state.limit);
    const shown = sorted.slice(0, limit);
    const selected = version.rows.get(state.selected);
    const pinned = selected && selected.Status === "Fitted" && selected.Source === state.source && !shown.includes(selected);
    if (pinned) shown.push(selected);
    return { fitted, matches, shown, pinned };
  }

  function renderEstimates() {
    const { fitted, matches, shown, pinned } = estimateRows();
    const family = fitted.length ? familyTests(fitted[0]) : 0;
    const notFitted = version.list.filter((row) => row.Source === state.source && row.Status !== "Fitted").length;
    scopeNote(estimateScope, `Showing ${shown.length - (pinned ? 1 : 0)} of ${matches.length}${state.search ? " matching" : ""} fitted mutations` +
      `${pinned ? " plus the selected one" : ""}; adjusted p-values come from all ${formatInt(family)} slope tests in the ${state.source.toLowerCase()} family` +
      (notFitted ? `. ${formatInt(notFitted)} mutation(s) without a fitted slope are not drawn; find them with Mutation above.` : "."),
      shown.length < fitted.length);
    clearEmpty(estimatePlot);
    const labels = shown.map((row) => label(row) + (pinned && row === shown[shown.length - 1] ? " (selected)" : ""));
    const traces = [];
    const categories = [...new Set(shown.map((row) => row.Change_Category))];
    for (const category of categories) {
      const positions = shown.map((row, position) => (row.Change_Category === category ? position : -1)).filter((value) => value >= 0);
      const color = index.category_colors[category] || UNKNOWN_GRAY;
      traces.push({
        type: "scatter", mode: "markers", name: category,
        x: positions.map((position) => shown[position].Slope_Log_Odds_Per_30_Days),
        y: positions.map((position) => labels[position]),
        customdata: positions.map((position) => shown[position].Id),
        marker: { color, size: 9, symbol: CATEGORY_SYMBOLS[category] || "circle", line: { color, width: 1.5 } },
        error_x: { type: "data", symmetric: false, color, thickness: 1.4, width: 0,
                   array: positions.map((position) => shown[position].Slope_CI_Upper - shown[position].Slope_Log_Odds_Per_30_Days),
                   arrayminus: positions.map((position) => shown[position].Slope_Log_Odds_Per_30_Days - shown[position].Slope_CI_Lower) },
        hovertemplate: "%{text}<extra></extra>",
        text: positions.map((position) => {
          const row = shown[position];
          return hoverLines(label(row), [
            ["Estimated slope", `${formatSigned(row.Slope_Log_Odds_Per_30_Days)} log-odds per 30 days`],
            ["95% confidence interval", `${formatSigned(row.Slope_CI_Lower)} to ${formatSigned(row.Slope_CI_Upper)}`],
            ["Trend p-value", formatP(row.P_Value)],
            ["BH-adjusted p-value", `${formatP(row.Q_Value_BH)} (${formatInt(familyTests(row))} tests)`],
            ["Model status", `Fitted: ${row.Change_Category}`],
            ["Data", `${formatInt(row.Biological_Observations)} observation(s), ${formatInt(row.Units)} site(s), ${formatInt(row.Dates)} date(s)`]]);
        }),
      });
    }
    const selectedPosition = shown.findIndex((row) => row.Id === state.selected);
    const shapes = [{ type: "line", x0: 0, x1: 0, yref: "paper", y0: 0, y1: 1, line: { color: MUTED, width: 1 } }];
    if (selectedPosition >= 0) {
      shapes.unshift({ type: "rect", xref: "paper", x0: 0, x1: 1, y0: selectedPosition - 0.5, y1: selectedPosition + 0.5,
                       fillcolor: "rgba(13,107,117,0.12)", line: { width: 0 }, layer: "below" });
      const row = shown[selectedPosition];
      traces.push({ type: "scatter", mode: "markers", x: [row.Slope_Log_Odds_Per_30_Days], y: [labels[selectedPosition]],
                    name: "Selected", hoverinfo: "skip", customdata: [row.Id],
                    marker: { size: 17, color: "rgba(0,0,0,0)", line: { color: INK, width: 2 } } });
    }
    draw(estimatePlot, traces, baseLayout({
      height: Math.max(240, shown.length * 22 + 120), margin: { l: 10, r: 16, t: 10, b: 70 },
      xaxis: axis("Estimated slope, log-odds per 30 days (95% CI)", { zeroline: false }),
      yaxis: axis("", { type: "category", autorange: "reversed", categoryorder: "array", categoryarray: labels,
                        tickfont: { size: 11, color: INK } }),
      legend: { orientation: "h", y: 1.0, yanchor: "bottom", x: 0, font: { size: 11 } }, shapes,
    }));
    if (!shown.length) {
      showEmpty(estimatePlot, state.search ? "No fitted mutation matches this search." : "No fitted mutation in this family.",
        state.search ? "Clear search" : null, () => { state.search = ""; estimateFind.value = ""; renderEstimates(); });
    }
    estimateExports.refresh();
  }

  function estimateView() {
    const { shown } = estimateRows();
    const header = ["Variant_Key", "Source", "Gene", "Amino_Acid_Change", "Slope_Log_Odds_Per_30_Days", "Slope_CI_Lower",
                    "Slope_CI_Upper", "P_Value", "Q_Value_BH", "Tests_In_Family", "Change_Category",
                    "Biological_Observations", "Units", "Dates"];
    return { title: "Estimated change per mutation",
             notes: [`Results from: ${versionLabel()}`, `Sorted by: ${SORTS.find((item) => item[0] === state.sort)[1]}; shown: ${state.limit}` +
                     (state.search ? `; search "${state.search}"` : ""),
                     "Adjusted p-values are from the full family of tests (Tests_In_Family), not from the rows shown."],
             header, rows: shown.map((row) => header.map((name) => row[name])) };
  }

  // ---- Analysis settings: an explicit re-run on the server -----------------------------------------
  function describeSettings(settings) {
    const total = (context.meta.sites || []).length;
    const sites = settings.sites ? `${settings.sites.length} of ${total} sites` : "all sites";
    const dates = settings.start || settings.end ? `dates ${settings.start || "first"} to ${settings.end || "last"}` : "all dates";
    const depth = settings.min_depth ? `minimum read depth ${formatInt(settings.min_depth)}` : "no extra depth minimum";
    return `${sites}, ${dates}, ${depth}`;
  }

  function settingsPanel() {
    const pending = { sites: null, start: null, end: null, min_depth: null };
    const status = el("p", { className: "help", role: "status" });
    const changed = el("p", { className: "ichart-notice", hidden: true });
    const sites = pickerControl("Sites", (context.meta.sites || []).map((site) => ({ value: site, label: site, color: siteStyle(site).color })),
      (value) => { pending.sites = value ? [...value] : null; markChanged(); });
    const dates = dateRangeControl("Date range", (start, end) => { pending.start = start; pending.end = end; markChanged(); });
    const depth = el("input", { type: "number", min: "1", step: "1", placeholder: "none" });
    depth.addEventListener("change", () => { pending.min_depth = depth.value ? Number(depth.value) : null; markChanged(); });
    const run = button("Re-run analysis", rerun, "small");
    const showOriginal = button("Show original analysis", () => useVersion(original));
    const showRerun = button("Show re-run results", () => useVersion(rerunVersion));
    showOriginal.hidden = true;
    showRerun.hidden = true;
    function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
    function markChanged() {
      const current = version.isRerun ? version.settings : { sites: null, start: null, end: null, min_depth: null };
      changed.hidden = same(pending, current);
      changed.textContent = `Settings changed. Press "Re-run analysis" to fit the models with them; the results shown still come from: ${versionLabel()}.`;
    }
    async function rerun() {
      run.disabled = true;
      const started = Date.now();
      const tick = () => { status.textContent = `Re-running the models on the server… ${Math.round((Date.now() - started) / 1000)} s. The current results stay visible.`; };
      tick();
      const timer = setInterval(tick, 1000);
      try {
        const answer = await postJSON(`/results/${encodeURIComponent(context.results)}/longitudinal/rerun`, pending);
        rerunVersion = makeVersion(answer.results, answer.families, answer.curves, answer.settings);
        status.textContent = `Re-run finished in ${answer.elapsed_seconds} s with ${describeSettings(answer.settings)}.`;
        useVersion(rerunVersion);
      } catch (error) {
        status.textContent = `${error.message} The results shown are unchanged.`;
      } finally {
        clearInterval(timer);
        run.disabled = false;
      }
    }
    function useVersion(next) {
      version = next;
      showOriginal.hidden = !version.isRerun;
      showRerun.hidden = version.isRerun || !rerunVersion;
      versionNote.hidden = !version.isRerun;
      if (version.isRerun) {
        const tests = Object.entries(version.families).map(([source, count]) => `${formatInt(count)} tests (${source.toLowerCase()})`).join(" and ");
        versionNote.replaceChildren(el("strong", { text: "Showing re-run results. " }),
          `Settings: ${describeSettings(version.settings)}. Benjamini-Hochberg adjusted p-values use this re-run's ${tests || "tests"}. ` +
          "The report, the workbook, and the other charts still describe the original analysis. ",
          button("Show original analysis", () => useVersion(original)));
      }
      markChanged();
      renderAll();
    }
    return el("details", { className: "ichart-settings" }, [
      el("summary", { text: "Analysis settings" }),
      el("p", { className: "help", text: "These change what the models use, so they need a re-run on the server (the view controls above never do). Sites and the minimum read depth apply to pooled samples; the date range also applies to individual sequences. Quality-control and import settings apply to the whole analysis: change them by running a new analysis, because uploads are deleted after each run." }),
      el("div", { className: "settings-grid" }, [sites.node, dates.node,
        field("Minimum read depth", depth)]),
      changed, el("div", { className: "ichart-actions" }, [run, showOriginal, showRerun]), status]);
  }
}
