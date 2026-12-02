// Descriptive mutation frequencies over time: choose mutations and sites, change the date range, and
// show or hide the read-sampling intervals. These are observed values only: no model and no p-value.

import {
  UNKNOWN_GRAY, axis, baseLayout, button, checkControl, clearEmpty, dateRangeControl, draw, el, exportsAndTable,
  formatFraction, formatInt, hoverLines, inRange, isNum, listen, loadChart, percentTicks, pickerControl, rowsOf,
  scopeNote, searchControl, shortMutation, showEmpty, siteStyles,
} from "./core.js";

const MAX_MUTATIONS = 4;
const DASHES = ["solid", "dash", "dot", "dashdot"];
const DETECTED = "Detected";

export async function mount(container, context) {
  const index = await loadChart(context.results, "vaf_series");
  const siteStyle = siteStyles(context.meta);
  const series = rowsOf(index.series);
  const keys = [...new Set(series.map((row) => row.Variant_Key))];
  // First view: the mutation with the most dated known values (the static chart's first panel) at all its sites.
  const defaultKeys = index.default.length ? [index.default[0][0]] : [];
  const defaultSites = null;
  const state = { keys: defaultKeys.length ? defaultKeys : keys.slice(0, 1), sites: null, start: null, end: null, showUnc: true };
  const loaded = new Map();

  const find = searchControl("Add mutation", keys.map((key) => ({ label: shortMutation(key), key, aliases: [key] })),
    "Position:Ref>Alt", (item) => { addMutation(item.key); find.control.value = ""; });
  const chips = el("div", { className: "ichart-field" }, [el("span", { text: "Mutations" }), el("span", { className: "chips" })]);
  const pickerSlot = el("span");
  let picker = null;
  const dates = dateRangeControl("Date range", (start, end) => { state.start = start; state.end = end; render(); });
  const uncertainty = checkControl("Show uncertainty", true, (on) => { state.showUnc = on; render(); });
  const plot = el("div", { className: "ichart-plot", role: "img", "aria-label": "Mutation frequencies over time" });
  const scope = el("p", { className: "ichart-scope" });
  container.replaceChildren(el("div", { className: "ichart-toolbar" }, [find.node, chips, pickerSlot, dates.node, uncertainty.node,
    button("Reset view", reset)]), scope, plot,
  el("p", { className: "help", text: "Observed values only (no model). Filled markers: detected; open markers: supported non-detection or alternative reads in base counts. Bars: 95% read-sampling intervals; pale wide bars: calibrated beta-binomial intervals where technical replicates exist. Gray crosses: frequency unknown (not 0%). Line style tells mutations apart; color and marker tell sites apart." }));
  const exports = exportsAndTable(container, plot, view);

  async function load(key) {
    if (!loaded.has(key)) loaded.set(key, (await loadChart(context.results, `vaf_series/${index.chunks[key]}`))[key]);
    return loaded.get(key);
  }

  function sitesFor(selectedKeys) {
    return [...new Set(series.filter((row) => selectedKeys.includes(row.Variant_Key)).map((row) => row.Location_Name))]
      .sort((a, b) => String(a).localeCompare(String(b)));
  }

  function rebuildPicker(defaultChoice) {
    const sites = sitesFor(state.keys);
    picker = pickerControl("Sites", sites.map((site) => ({ value: site, label: site || "(no site)", color: siteStyle(site).color })),
      (value) => { state.sites = value; render(); });
    const chosen = defaultChoice ? sites.filter((site) => defaultChoice.has(site)) : null;
    state.sites = chosen && chosen.length && chosen.length < sites.length ? new Set(chosen) : null;
    picker.set(state.sites);
    pickerSlot.replaceChildren(picker.node);
  }

  function drawChips() {
    chips.lastChild.replaceChildren(...state.keys.map((key, position) => el("button", {
      type: "button", className: "secondary small", title: "Remove", "aria-label": `Remove ${shortMutation(key)}`,
      text: `${shortMutation(key)} (${DASHES[position]}) ×`, onclick: () => removeMutation(key) })));
  }

  async function addMutation(key) {
    if (state.keys.includes(key)) return;
    state.keys = [...state.keys, key].slice(-MAX_MUTATIONS);
    rebuildPicker(null);
    drawChips();
    await render();
  }

  function removeMutation(key) {
    state.keys = state.keys.filter((item) => item !== key);
    rebuildPicker(null);
    drawChips();
    render();
  }

  function reset() {
    state.keys = defaultKeys.length ? [...defaultKeys] : keys.slice(0, 1);
    state.start = state.end = null;
    state.showUnc = true;
    uncertainty.control.checked = true;
    dates.set(null, null);
    rebuildPicker(defaultSites);
    drawChips();
    render();
  }

  let lastRows = [];
  async function render() {
    const entries = await Promise.all(state.keys.map(load));
    const traces = [];
    const tops = [];
    const shownRows = [];
    let undated = 0;
    const visibleSite = (site) => !state.sites || state.sites.has(site);
    entries.forEach((entry, position) => {
      const key = state.keys[position];
      const points = rowsOf(entry.points);
      undated += points.filter((row) => !row.Collection_Date).length;
      const unknown = rowsOf(entry.unknown).filter((row) => visibleSite(row.Location_Name) && inRange(row.Collection_Date, state.start, state.end));
      for (const site of sitesFor([key]).filter(visibleSite)) {
        const style = siteStyle(site);
        const rows = points.filter((row) => row.Location_Name === site && row.Collection_Date &&
          inRange(row.Collection_Date, state.start, state.end)).sort((a, b) => a.Collection_Date.localeCompare(b.Collection_Date));
        if (!rows.length) continue;
        shownRows.push(...rows.map((row) => ({ ...row, Variant_Key: key, Observation: row.State })));
        tops.push(...rows.flatMap((row) => [row.VAF * 100, isNum(row.Wilson_Upper) ? row.Wilson_Upper * 100 : null,
          state.showUnc && isNum(row.BetaBinomial_Upper) ? row.BetaBinomial_Upper * 100 : null]));
        const name = `${shortMutation(key)} · ${site}`;
        if (state.showUnc && rows.some((row) => isNum(row.BetaBinomial_Lower))) {
          traces.push({ type: "scatter", mode: "markers", name: `${name}: calibrated interval`, showlegend: false, hoverinfo: "skip",
                        x: rows.map((row) => row.Collection_Date), y: rows.map((row) => row.VAF * 100), marker: { size: 1, color: style.color },
                        error_y: { type: "data", symmetric: false, color: style.color, thickness: 7, width: 0, opacity: 0.25,
                                   array: rows.map((row) => (isNum(row.BetaBinomial_Upper) ? (row.BetaBinomial_Upper - row.VAF) * 100 : NaN)),
                                   arrayminus: rows.map((row) => (isNum(row.BetaBinomial_Lower) ? (row.VAF - row.BetaBinomial_Lower) * 100 : NaN)) } });
        }
        traces.push({
          type: "scatter", mode: "lines+markers", name, x: rows.map((row) => row.Collection_Date), y: rows.map((row) => row.VAF * 100),
          line: { color: style.color, width: 1.5, dash: DASHES[position] },
          marker: { symbol: style.symbol, size: 9, color: rows.map((row) => (row.State === DETECTED ? style.color : "#ffffff")),
                    line: { color: style.color, width: 1.5 } },
          error_y: { type: "data", symmetric: false, visible: state.showUnc, color: style.color, thickness: 1.3, width: 0,
                     array: rows.map((row) => (isNum(row.Wilson_Upper) ? (row.Wilson_Upper - row.VAF) * 100 : NaN)),
                     arrayminus: rows.map((row) => (isNum(row.Wilson_Lower) ? (row.VAF - row.Wilson_Lower) * 100 : NaN)) },
          hovertemplate: "%{text}<extra></extra>",
          text: rows.map((row) => hoverLines(`${row.Sample_ID}: ${shortMutation(key)}`, [
            ["Site", site], ["Date", row.Collection_Date], ["Observed frequency", formatFraction(row.VAF)],
            ["Read depth", `${formatInt(row.Total_Depth)} (${isNum(row.Alt_Read_Count) ? formatInt(row.Alt_Read_Count) : "?"} alternative reads)`],
            ["95% read-sampling interval", isNum(row.Wilson_Lower) ? `${formatFraction(row.Wilson_Lower)} to ${formatFraction(row.Wilson_Upper)}` : "Not available"],
            ["Interval", row.Interval_Status],
            ["Calibrated beta-binomial interval", isNum(row.BetaBinomial_Lower) ? `${formatFraction(row.BetaBinomial_Lower)} to ${formatFraction(row.BetaBinomial_Upper)}` : ""],
            ["Observation", row.State]])),
        });
      }
      if (unknown.length) {
        traces.push({ type: "scatter", mode: "markers", name: `${shortMutation(key)}: frequency unknown`, x: unknown.map((row) => row.Collection_Date),
                      y: unknown.map(() => null), _unknown: true, marker: { symbol: "x", size: 8, color: UNKNOWN_GRAY },
                      hovertemplate: "%{text}<extra></extra>",
                      text: unknown.map((row) => hoverLines(`Frequency unknown: ${row.Sample_ID || "sample"}`, [
                        ["Mutation", shortMutation(key)], ["Site", row.Location_Name], ["Date", row.Collection_Date],
                        ["Status", row.Status], ["Note", "No known value; not treated as 0"]])) });
        shownRows.push(...unknown.map((row) => ({ ...row, Variant_Key: key, VAF: null, Observation: `Frequency unknown (${row.Status})` })));
      }
    });
    const finite = tops.filter(isNum);
    const top = Math.min(100, Math.max(5, finite.length ? Math.max(...finite) * 1.15 : 5));
    for (const trace of traces) if (trace._unknown) { trace.y = trace.x.map(() => -0.08 * top); delete trace._unknown; }
    lastRows = shownRows;
    clearEmpty(plot);
    draw(plot, traces, baseLayout({
      height: 430,
      xaxis: axis("Collection date", { type: "date" }),
      yaxis: axis("Observed frequency (VAF, %)", { range: [-0.14 * top, top], ...percentTicks(top) }),
      shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: "#556270", width: 1 } }],
    }));
    if (!traces.length) {
      showEmpty(plot, state.keys.length ? "No observations match these filters." : "Choose a mutation with Add mutation.",
        state.keys.length ? "Clear filters" : null, () => { state.sites = null; state.start = state.end = null; picker.set(null); dates.set(null, null); render(); });
    }
    const partial = Boolean(state.sites) || Boolean(state.start || state.end);
    scopeNote(scope, `${state.keys.length} mutation(s) of ${formatInt(keys.length)} with dated values; ` +
      `${state.sites ? `${state.sites.size} selected site(s)` : "all their sites"}` + (state.start || state.end ? "; chosen dates" : "") +
      (undated ? `. ${undated} value(s) without a collection date are not drawn.` : "."), partial);
    exports.refresh();
  }

  function view() {
    const header = ["Variant_Key", "Sample_ID", "Location_Name", "Collection_Date", "VAF", "Alt_Read_Count", "Total_Depth",
                    "Wilson_Lower", "Wilson_Upper", "Interval_Status", "Observation"];
    return { title: "Mutation frequencies over time",
             notes: [`Mutations: ${state.keys.join("; ")}`, `Sites: ${state.sites ? [...state.sites].join("; ") : "all"}`,
                     `Dates: ${state.start || "first"} to ${state.end || "last"}`, "Observed values only; no model."],
             header, rows: lastRows.map((row) => header.map((name) => row[name])) };
  }

  rebuildPicker(defaultSites);
  drawChips();
  await render();
  listen("mutation", (detail) => {
    if (detail.series && keys.includes(detail.key)) {
      state.keys = [detail.key];
      rebuildPicker(null);
      drawChips();
      render();
      container.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });
}
