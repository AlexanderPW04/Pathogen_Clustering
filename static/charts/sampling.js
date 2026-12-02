// Sampling dates and sites: zoom dates, choose sites, find a sample and inspect its details.

import {
  axis, baseLayout, button, clearEmpty, dateRangeControl, draw, el, emit, exportsAndTable, hoverLines, inRange, listen,
  loadChart, pickerControl, rowsOf, scopeNote, searchControl, showEmpty,
} from "./core.js";

const NO_SITE = "(no location)";
const TYPES = [["Individual sequence", "triangle-up", 0.15, 2], ["Pooled sample", "circle", -0.15, 0]];

export async function mount(container, context) {
  const data = await loadChart(context.results, "sampling_timeline");
  const rows = rowsOf(data.samples).map((row) => ({ ...row, Site: row.Location_Name || NO_SITE }));
  const dated = rows.filter((row) => row.Collection_Date);
  const sites = [...new Set(dated.map((row) => row.Site))].sort((a, b) => (a === NO_SITE) - (b === NO_SITE) || a.localeCompare(b));
  const state = { sites: null, start: null, end: null, selected: null };

  const picker = pickerControl("Sites", sites.map((site) => ({ value: site, label: site })), (value) => { state.sites = value; render(); });
  const dates = dateRangeControl("Date range", (start, end) => { state.start = start; state.end = end; render(); });
  const find = searchControl("Find sample", rows.map((row) => ({ label: String(row.Sample_ID), row })), "Sample ID",
    (item) => choose(item.row, true));
  const plot = el("div", { className: "ichart-plot", role: "img", "aria-label": "Sampling dates and sites" });
  const scope = el("p", { className: "ichart-scope" });
  const panel = el("div", { className: "ichart-selection", hidden: true, "aria-live": "polite" });
  const undated = rows.length - dated.length;
  container.replaceChildren(el("div", { className: "ichart-toolbar" }, [picker.node, dates.node, find.node, button("Reset view", reset)]),
    scope, plot, panel,
    el("p", { className: "help", text: "Triangles: individual sequences; circles: pooled samples; open markers: excluded by quality control. Points sit at the actual, irregular collection dates." +
      (undated ? ` ${undated} sample(s) without a date are not drawn (they are in the data table).` : "") }));
  const exports = exportsAndTable(container, plot, view);

  function reset() {
    Object.assign(state, { sites: null, start: null, end: null, selected: null });
    picker.set(null);
    dates.set(null, null);
    find.control.value = "";
    panel.hidden = true;
    render();
  }

  function visible() {
    return dated.filter((row) => (!state.sites || state.sites.has(row.Site)) && inRange(row.Collection_Date, state.start, state.end));
  }

  function render() {
    const shown = visible();
    const shownSites = sites.filter((site) => shown.some((row) => row.Site === site));
    const position = new Map(shownSites.map((site, index) => [site, index]));
    const traces = [];
    for (const [type, symbol, offset, colorIndex] of TYPES) {
      for (const included of [true, false]) {
        const group = shown.filter((row) => row.Sample_Type === type && (row.Analysis_Included !== false) === included);
        if (!group.length) continue;
        const color = context.meta.categorical[colorIndex];
        traces.push({ type: "scatter", mode: "markers", name: `${type}${included ? "" : " (excluded by QC)"}`,
                      x: group.map((row) => row.Collection_Date), y: group.map((row) => position.get(row.Site) + offset),
                      customdata: group.map((row) => row.Sample_ID), hovertemplate: "%{text}<extra></extra>",
                      text: group.map((row) => hoverLines(`Sample ${row.Sample_ID}`, [
                        ["Type", row.Sample_Type], ["Site", row.Site], ["Collection date", row.Collection_Date],
                        ["Date as supplied", row.Collection_Date_Original], ["Date precision", row.Collection_Date_Status],
                        ["Location precision", row.Geographic_Precision],
                        ["Included in the analysis", row.Analysis_Included === false ? "No (excluded by QC)" : "Yes"]])),
                      marker: { symbol: included ? symbol : `${symbol}-open`, size: shown.length > 400 ? 7 : 10, color,
                                line: { color: included ? "#fff" : color, width: included ? 1 : 1.6 } } });
      }
    }
    const chosen = shown.filter((row) => row.Sample_ID === state.selected);
    if (chosen.length) {
      traces.push({ type: "scatter", mode: "markers", name: "Selected", showlegend: false, hoverinfo: "skip",
                    x: chosen.map((row) => row.Collection_Date),
                    y: chosen.map((row) => position.get(row.Site) + (row.Sample_Type === "Individual sequence" ? 0.15 : -0.15)),
                    marker: { symbol: "circle-open", size: 20, color: "#0d6b75", line: { width: 3 } } });
    }
    clearEmpty(plot);
    draw(plot, traces, baseLayout({
      height: Math.max(260, shownSites.length * 28 + 130), margin: { l: 10, r: 16, t: 10, b: 60 },
      xaxis: axis("Collection date", { type: "date", range: state.start || state.end ? [state.start || undefined, state.end || undefined] : undefined }),
      yaxis: axis("", { tickmode: "array", tickvals: shownSites.map((site, index) => index), ticktext: shownSites,
                        autorange: "reversed", zeroline: false, tickfont: { size: 11 } }),
    }));
    if (!shown.length) showEmpty(plot, "No samples match these filters.", "Clear filters", reset);
    scopeNote(scope, `${shown.length} of ${dated.length} dated sample(s) shown across ${shownSites.length} site(s).`,
      shown.length < dated.length);
    exports.refresh();
  }

  function choose(row, announce) {
    state.selected = row.Sample_ID;
    render();
    panel.hidden = false;
    panel.replaceChildren(el("strong", { text: `Selected sample: ${row.Sample_ID}` }), el("dl", {}, [
      ["Type", row.Sample_Type], ["Site", row.Site], ["Collection date", row.Collection_Date || "Not recorded"],
      ["Date as supplied", row.Collection_Date_Original || "Not recorded"], ["Date precision", row.Collection_Date_Status || "Not recorded"],
      ["Location precision", row.Geographic_Precision || "Not recorded"],
      ["Included in the analysis", row.Analysis_Included === false ? "No (excluded by QC)" : "Yes"],
    ].flatMap(([name, value]) => [el("dt", { text: name }), el("dd", { text: value })])),
    el("div", { className: "ichart-actions" }, [button("Clear selection", () => { state.selected = null; panel.hidden = true; render(); })]));
    if (announce) emit("sample", { id: row.Sample_ID, from: "sampling" });
  }

  function view() {
    const header = ["Sample_ID", "Sample_Type", "Location_Name", "Collection_Date", "Collection_Date_Original",
                    "Collection_Date_Status", "Geographic_Precision", "Analysis_Included"];
    return { title: "Sampling dates and sites",
             notes: [`Sites: ${state.sites ? [...state.sites].join("; ") : "all"}`, `Dates: ${state.start || "first"} to ${state.end || "last"}`],
             header, rows: visible().map((row) => header.map((name) => row[name])) };
  }

  render();
  plot.on("plotly_click", (event) => {
    const point = event.points && event.points.find((item) => item.customdata !== undefined);
    const row = point && rows.find((item) => item.Sample_ID === point.customdata);
    if (row) choose(row, true);
  });
  listen("sample", (detail) => {
    if (detail.from === "sampling") return;
    const row = rows.find((item) => String(item.Sample_ID) === String(detail.id));
    if (row) choose(row, false);
  });
}
