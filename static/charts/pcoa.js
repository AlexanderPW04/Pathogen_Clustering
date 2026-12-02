// Population structure (PCoA): choose already-calculated axes, color by site or collection date,
// find and select samples, and zoom. No cluster or significance test is added.

import {
  axis, baseLayout, button, clearEmpty, draw, el, emit, exportsAndTable, formatNumber, hoverLines, listen, loadChart,
  scopeNote, searchControl, selectControl, showEmpty, siteStyles,
} from "./core.js";

export async function mount(container, context) {
  const data = await loadChart(context.results, "pcoa");
  const siteStyle = siteStyles(context.meta);
  const samples = data.samples.Sample_ID.map((id, position) => ({ id, site: data.samples.Location_Name[position] || "(no site)",
                                                                   date: data.samples.Collection_Date[position], position }));
  const axisCount = data.axes.length;
  const axisName = (index) => `PCoA axis ${index + 1} (${(data.explained[index] * 100).toFixed(1)}% of positive eigenvalues)`;
  const state = { x: 0, y: Math.min(1, axisCount - 1), color: "site", selected: null };
  const options = data.axes.map((_, index) => [String(index), `Axis ${index + 1} (${(data.explained[index] * 100).toFixed(1)}%)`]);
  const xSelect = selectControl("X axis", options, "0", (value) => { state.x = Number(value); render(); });
  const ySelect = selectControl("Y axis", options, String(state.y), (value) => { state.y = Number(value); render(); });
  const colorSelect = selectControl("Color by", [["site", "Sampling site"], ["date", "Collection date"]], "site",
    (value) => { state.color = value; render(); });
  const find = searchControl("Find sample", samples.map((sample) => ({ label: String(sample.id), sample })), "Sample ID",
    (item) => choose(item.sample, true));
  const plot = el("div", { className: "ichart-plot", role: "img", "aria-label": "Population structure, principal coordinates" });
  const scope = el("p", { className: "ichart-scope" });
  const panel = el("div", { className: "ichart-selection", hidden: true, "aria-live": "polite" });
  const method = el("p", { className: data.exploratory ? "ichart-notice" : "help",
    text: `${data.method}${data.exploratory ? " — exploratory, not the paper's Yue-Clayton PCoA." : "."} Axes use positive eigenvalues only` +
      (data.negative_eigenvalues ? `; ${data.negative_eigenvalues} negative eigenvalue(s) were reported, not corrected.` : ".") +
      " Distances describe similarity of frequency profiles; they do not show transmission or clusters." });
  container.replaceChildren(method, el("div", { className: "ichart-toolbar" }, [xSelect.node, ySelect.node, colorSelect.node, find.node,
    button("Reset view", () => { Object.assign(state, { x: 0, y: Math.min(1, axisCount - 1), color: "site", selected: null });
      xSelect.control.value = "0"; ySelect.control.value = String(state.y); colorSelect.control.value = "site"; find.control.value = "";
      panel.hidden = true; render(); })]), scope, plot, panel);
  const exports = exportsAndTable(container, plot, view);

  function hover(sample) {
    return hoverLines(`Sample ${sample.id}`, [["Site", sample.site], ["Collection date", sample.date || "Not recorded"],
      [`Axis ${state.x + 1}`, formatNumber(data.axes[state.x][sample.position], 4)],
      [`Axis ${state.y + 1}`, formatNumber(data.axes[state.y][sample.position], 4)]]);
  }

  function render() {
    const traces = [];
    const point = (list) => ({ x: list.map((sample) => data.axes[state.x][sample.position]),
                               y: list.map((sample) => data.axes[state.y][sample.position]),
                               customdata: list.map((sample) => sample.position), text: list.map(hover),
                               hovertemplate: "%{text}<extra></extra>", type: "scatter", mode: "markers" });
    if (state.color === "site") {
      for (const site of [...new Set(samples.map((sample) => sample.site))].sort()) {
        const style = siteStyle(site);
        const group = samples.filter((sample) => sample.site === site);
        traces.push({ ...point(group), name: site, marker: { size: 11, symbol: group.map((sample) => (sample.date ? style.symbol : `${style.symbol}-open`)),
                                                             color: style.color, line: { color: "#1b2430", width: 0.6 } } });
      }
    } else {
      const dated = samples.filter((sample) => sample.date);
      const times = dated.map((sample) => Date.parse(sample.date));
      const ticks = times.length ? [0, 1, 2, 3].map((step) => Math.min(...times) + (step * (Math.max(...times) - Math.min(...times))) / 3) : [];
      traces.push({ ...point(dated), name: "Dated samples", showlegend: false,
                    marker: { size: 11, color: times, colorscale: [[0, "#cde2fb"], [0.5, "#3987e5"], [1, "#0d366b"]],
                              line: { color: "#1b2430", width: 0.6 },
                              colorbar: { title: { text: "Collection date", side: "right" }, tickmode: "array", tickvals: ticks,
                                          ticktext: ticks.map((value) => new Date(value).toISOString().slice(0, 10)), thickness: 12 } } });
      const undated = samples.filter((sample) => !sample.date);
      if (undated.length) traces.push({ ...point(undated), name: "No collection date", marker: { size: 11, symbol: "circle-open", color: "#556270" } });
    }
    if (state.selected) {
      traces.push({ ...point([state.selected]), name: "Selected", showlegend: false, hoverinfo: "skip", hovertemplate: undefined,
                    marker: { size: 22, symbol: "circle-open", color: "#e34948", line: { width: 3 } } });
    }
    clearEmpty(plot);
    draw(plot, traces, baseLayout({ height: 460, xaxis: axis(axisName(state.x)), yaxis: axis(axisName(state.y)),
                                    legend: { orientation: "v", x: 1.02, y: 1, font: { size: 11 } } }));
    if (!samples.length) showEmpty(plot, "No samples have coordinates.", null, null);
    scopeNote(scope, `${samples.length} samples; axes ${state.x + 1} and ${state.y + 1} of the ${axisCount} stored. Open markers: no collection date.`, false);
    exports.refresh();
  }

  function choose(sample, announce) {
    state.selected = sample;
    render();
    panel.hidden = false;
    panel.replaceChildren(el("strong", { text: `Selected sample: ${sample.id}` }), el("dl", {}, [
      ["Site", sample.site], ["Collection date", sample.date || "Not recorded"],
      ...data.axes.map((values, index) => [`Axis ${index + 1}`, formatNumber(values[sample.position], 4)])]
      .flatMap(([name, value]) => [el("dt", { text: name }), el("dd", { text: value })])),
    el("div", { className: "ichart-actions" }, [button("Clear selection", () => { state.selected = null; panel.hidden = true; render(); })]));
    if (announce) emit("sample", { id: sample.id, from: "pcoa" });
  }

  function view() {
    const header = ["Sample_ID", "Location_Name", "Collection_Date", ...data.axes.map((_, index) => `PCoA_${index + 1}`)];
    return { title: "Population structure PCoA",
             notes: [data.method + (data.exploratory ? " (exploratory)" : ""), `Displayed axes: ${state.x + 1} and ${state.y + 1}`,
                     `Explained (share of positive eigenvalues): ${data.explained.map((value, index) => `axis ${index + 1} ${(value * 100).toFixed(1)}%`).join(", ")}`],
             header, rows: samples.map((sample) => [sample.id, sample.site, sample.date,
               ...data.axes.map((values) => values[sample.position])]) };
  }

  render();
  plot.on("plotly_click", (event) => {
    const hit = event.points && event.points.find((item) => Number.isInteger(item.customdata));
    if (hit) choose(samples[hit.customdata], true);
  });
  listen("sample", (detail) => {
    if (detail.from === "pcoa") return;
    const sample = samples.find((item) => String(item.id) === String(detail.id));
    if (sample) choose(sample, false);
  });
}
