// Sequencing depth and frequency uncertainty: zoom, select observations (box select or click), and
// highlight one sample or mutation. Expected-width curves come from the server (the same function the
// static chart uses); the browser draws them only.

import {
  MUTED, UNKNOWN_GRAY, axis, baseLayout, button, clearEmpty, draw, el, emit, exportsAndTable, field, formatFraction,
  formatInt, formatNumber, hoverLines, isNum, listen, loadChart, logTicks, rowsOf, scopeNote, searchControl,
  selectControl, shortMutation, showEmpty,
} from "./core.js";

const WIDTH_COLORS = ["#0d366b", "#3987e5", "#cde2fb"];

export async function mount(container, context) {
  const data = await loadChart(context.results, "vaf_depth");
  const rows = rowsOf(data.points).filter((row) => isNum(row.Total_Depth) && row.Total_Depth > 0);
  const [narrow, wide] = data.width_classes;
  const classes = [[`Width ≤ ${narrow}`, (w) => w <= narrow], [`${narrow} to ${wide}`, (w) => w > narrow && w <= wide],
                   [`Width > ${wide}`, (w) => w > wide]];
  const state = { view: "width", sample: null, mutation: null, from: null, to: null, chosen: null };
  const samples = [...new Set(rows.map((row) => String(row.Sample_ID)))].sort();
  const mutations = [...new Set(rows.map((row) => row.Variant_Key))].sort();

  const viewSelect = selectControl("View", [["width", "Interval width by depth"], ["vaf", "Frequency by depth"]], "width",
    (value) => { state.view = value; render(); });
  const sampleFind = searchControl("Highlight sample", samples.map((id) => ({ label: id })), "Sample ID",
    (item) => { state.sample = item.label; render(); });
  const mutationFind = searchControl("Highlight mutation", mutations.map((key) => ({ label: shortMutation(key), key, aliases: [key] })),
    "Position:Ref>Alt", (item) => { state.mutation = item.key; render(); });
  const fromInput = el("input", { type: "number", min: "1", step: "1", placeholder: "lowest" });
  const toInput = el("input", { type: "number", min: "1", step: "1", placeholder: "highest" });
  const rangeChanged = () => { state.from = fromInput.value ? Number(fromInput.value) : null; state.to = toInput.value ? Number(toInput.value) : null; render(); };
  fromInput.addEventListener("change", rangeChanged);
  toInput.addEventListener("change", rangeChanged);
  const plot = el("div", { className: "ichart-plot", role: "img", "aria-label": "Sequencing depth and frequency uncertainty" });
  const scope = el("p", { className: "ichart-scope" });
  const panel = el("div", { className: "ichart-selection", hidden: true, "aria-live": "polite" });
  container.replaceChildren(el("div", { className: "ichart-toolbar" }, [viewSelect.node, sampleFind.node, mutationFind.node,
    field("Depth from", fromInput), field("Depth to", toInput), button("Reset view", reset)]), scope, plot, panel,
  el("p", { className: "help", text: "Each point is one observation's 95% Wilson read-sampling interval. Depth sets how precise a frequency is, not whether the call is correct. Use the box-select tool to select observations." }));
  const exports = exportsAndTable(container, plot, view);

  function reset() {
    Object.assign(state, { sample: null, mutation: null, from: null, to: null, chosen: null });
    sampleFind.control.value = mutationFind.control.value = fromInput.value = toInput.value = "";
    panel.hidden = true;
    render();
  }

  function visible() {
    return rows.filter((row) => (!state.from || row.Total_Depth >= state.from) && (!state.to || row.Total_Depth <= state.to));
  }

  function hover(row) {
    return hoverLines(`${row.Sample_ID} · ${shortMutation(row.Variant_Key)}`, [
      ["Site", row.Location_Name], ["Date", row.Collection_Date],
      ["Read depth", `${formatInt(row.Total_Depth)} (${isNum(row.Alt_Read_Count) ? formatInt(row.Alt_Read_Count) : "?"} alternative reads)`],
      ["Observed frequency", formatFraction(row.VAF)],
      ["95% read-sampling interval", `${formatFraction(row.Wilson_Lower)} to ${formatFraction(row.Wilson_Upper)}`],
      ["Interval width", `${formatNumber(row.Interval_Width)} (${formatFraction(row.Interval_Width)} points)`],
      ["Counts", `${row.Alt_Count_Source || "Not recorded"}${row.Count_Reconstruction ? `; ${row.Count_Reconstruction}` : ""}`],
      ["Interval", row.Interval_Status]]);
  }

  function highlighted(row) {
    return (state.sample && String(row.Sample_ID) === state.sample) || (state.mutation && row.Variant_Key === state.mutation);
  }

  function render() {
    const shown = visible();
    const x = (row) => Math.log10(row.Total_Depth);
    const traces = [];
    const base = shown.filter((row) => !highlighted(row));
    const marked = shown.filter(highlighted);
    const y = state.view === "width" ? (row) => row.Interval_Width : (row) => row.VAF * 100;
    if (state.view === "width") {
      traces.push({ type: "scatter", mode: "markers", name: "Observations", x: base.map(x), y: base.map(y),
                    customdata: base.map((row) => rows.indexOf(row)), text: base.map(hover), hovertemplate: "%{text}<extra></extra>",
                    marker: { color: UNKNOWN_GRAY, size: 6, opacity: marked.length ? 0.25 : 0.55 } });
      data.expected.forEach((curve, index) => {
        traces.push({ type: "scatter", mode: "lines", name: `Expected width, VAF = ${curve.vaf}`,
                      x: curve.depth.map(Math.log10), y: curve.width, line: { color: context.meta.categorical[index], width: 2 },
                      hovertemplate: "%{text}<extra></extra>",
                      text: curve.depth.map((depth, position) => hoverLines(`Expected 95% interval width at VAF ${curve.vaf}`, [
                        ["Depth", formatInt(depth)], ["Width", formatNumber(curve.width[position])]])) });
      });
    } else {
      classes.forEach(([name, test], index) => {
        const group = base.filter((row) => test(row.Interval_Width));
        traces.push({ type: "scatter", mode: "markers", name: `95% interval ${name.toLowerCase()}`, x: group.map(x), y: group.map(y),
                      customdata: group.map((row) => rows.indexOf(row)), text: group.map(hover), hovertemplate: "%{text}<extra></extra>",
                      marker: { color: WIDTH_COLORS[index], size: 6, opacity: marked.length ? 0.3 : 0.85, line: { color: MUTED, width: 0.2 } } });
      });
    }
    if (marked.length) {
      traces.push({ type: "scatter", mode: "markers", name: state.sample ? `Sample ${state.sample}` : shortMutation(state.mutation),
                    x: marked.map(x), y: marked.map(y), customdata: marked.map((row) => rows.indexOf(row)), text: marked.map(hover),
                    hovertemplate: "%{text}<extra></extra>", marker: { color: "#e34948", size: 10, line: { color: "#fff", width: 1 } } });
    }
    const depths = shown.map(x);
    const minimumX = Math.log10(data.minimum || 1);
    const low = Math.min(depths.length ? Math.min(...depths) : 0, state.from ? Infinity : minimumX);  // keep the QC line in view
    const high = depths.length ? Math.max(...depths) : 3;
    clearEmpty(plot);
    draw(plot, traces, baseLayout({
      height: 420, dragmode: "zoom",
      xaxis: axis("Total read depth (reads, log scale)", { range: [low - 0.1, high + 0.1], ...logTicks(low, high) }),
      yaxis: axis(state.view === "width" ? "Width of the 95% read-sampling interval" : "Observed frequency (VAF, %)",
                  state.view === "width" ? { rangemode: "tozero" } : { range: [0, 102], ticksuffix: "%" }),
      shapes: [{ type: "line", x0: minimumX, x1: minimumX, yref: "paper", y0: 0, y1: 1, line: { color: MUTED, dash: "dot", width: 1 } }],
      annotations: [{ x: minimumX, yref: "paper", y: 1, text: `${data.minimum}x QC minimum`, showarrow: false, xanchor: "left",
                      yanchor: "top", font: { size: 11, color: MUTED } }],
    }));
    if (!shown.length) showEmpty(plot, "No observations fall in this depth range.", "Clear range", () => {
      state.from = state.to = null; fromInput.value = toInput.value = ""; render(); });
    scopeNote(scope, `${formatInt(shown.length)} of ${formatInt(rows.length)} observations with a read-sampling interval` +
      (state.sample ? `; sample ${state.sample} highlighted (${marked.length})` : "") +
      (state.mutation ? `; ${shortMutation(state.mutation)} highlighted (${marked.length})` : "") + ".", shown.length < rows.length);
    exports.refresh();
  }

  function showSelection(selected) {
    state.chosen = selected;
    panel.hidden = !selected.length;
    if (!selected.length) return;
    const one = selected.length === 1 ? selected[0] : null;
    panel.replaceChildren(el("strong", { text: one ? `Selected: ${one.Sample_ID} · ${shortMutation(one.Variant_Key)}` : `${selected.length} observations selected` }),
      one ? el("dl", {}, [["Read depth", formatInt(one.Total_Depth)], ["Observed frequency", formatFraction(one.VAF)],
        ["95% interval", `${formatFraction(one.Wilson_Lower)} to ${formatFraction(one.Wilson_Upper)}`],
        ["Counts", one.Alt_Count_Source || "Not recorded"]].flatMap(([name, value]) => [el("dt", { text: name }), el("dd", { text: value })]))
        : el("p", { className: "help", text: "The data table and CSV now list the selected observations." }),
      el("div", { className: "ichart-actions" }, [
        one ? button("Highlight this sample", () => { state.sample = String(one.Sample_ID); state.mutation = null; sampleFind.control.value = state.sample; emit("sample", { id: one.Sample_ID, from: "vaf_depth" }); render(); }) : null,
        one ? button("Highlight this mutation", () => { state.mutation = one.Variant_Key; state.sample = null; mutationFind.control.value = shortMutation(one.Variant_Key); emit("mutation", { key: one.Variant_Key, from: "vaf_depth" }); render(); }) : null,
        button("Clear selection", () => { showSelection([]); exports.refresh(); })]));
    exports.refresh();
  }

  function view() {
    const list = state.chosen && state.chosen.length ? state.chosen : visible();
    const header = ["Sample_ID", "Variant_Key", "Location_Name", "Collection_Date", "Total_Depth", "Alt_Read_Count", "VAF",
                    "Wilson_Lower", "Wilson_Upper", "Interval_Width", "Alt_Count_Source", "Count_Reconstruction", "Interval_Status"];
    return { title: "Sequencing depth and frequency uncertainty",
             notes: [state.chosen && state.chosen.length ? `Selected observations: ${state.chosen.length}` : "All observations in the depth range",
                     `Depth: ${state.from || "lowest"} to ${state.to || "highest"}`],
             header, rows: list.map((row) => header.map((name) => row[name])) };
  }

  render();
  plot.on("plotly_click", (event) => {
    const point = event.points && event.points.find((item) => Number.isInteger(item.customdata));
    if (point) showSelection([rows[point.customdata]]);
  });
  plot.on("plotly_selected", (event) => {
    showSelection(event && event.points ? event.points.filter((item) => Number.isInteger(item.customdata)).map((item) => rows[item.customdata]) : []);
  });
  listen("sample", (detail) => { if (detail.from !== "vaf_depth") { state.sample = String(detail.id); state.mutation = null; render(); } });
  listen("mutation", (detail) => { if (detail.from !== "vaf_depth" && mutations.includes(detail.key)) { state.mutation = detail.key; state.sample = null; render(); } });
}
