// Read-depth distribution: zoom the depth range, change the bins, switch log/linear.
// Bins are drawn from the stored depth counts (each depth value with how often it occurs), so every
// bin count is exact; only the bin edges change with the display settings.

import {
  INK, axis, baseLayout, button, clearEmpty, draw, el, exportsAndTable, field, formatInt, hoverLines, loadChart,
  logTicks, scopeNote, selectControl, showEmpty,
} from "./core.js";

function edges(low, high, bins, log) {
  const values = [];
  for (let index = 0; index <= bins; index += 1) {
    values.push(log ? Math.pow(10, Math.log10(low) + ((Math.log10(high) - Math.log10(low)) * index) / bins)
      : low + ((high - low) * index) / bins);
  }
  return values;
}

/** Counts per bin [edge_i, edge_i+1), the last bin closed; values outside the edges are not counted. */
function binCounts(counts, bounds) {
  const totals = new Array(bounds.length - 1).fill(0);
  counts.value.forEach((value, position) => {
    if (value < bounds[0] || value > bounds[bounds.length - 1]) return;
    let low = 0;
    let high = bounds.length - 2;
    while (low < high) {
      const middle = Math.ceil((low + high) / 2);
      if (value >= bounds[middle]) low = middle; else high = middle - 1;
    }
    totals[low] += counts.count[position];
  });
  return totals;
}

export async function mount(container, context) {
  const data = await loadChart(context.results, "depth_distribution");
  const sets = { records: { name: "Pooled variant records", series: [["Retained records", data.records.retained, context.meta.categorical[0]],
                                                                     ["Excluded by QC", data.records.excluded, "#c9c8c3"]],
                            line: data.minimum, lineLabel: `${data.minimum}x paper minimum`,
                            missing: data.records.without_depth, missingText: "record(s) without a depth are not drawn" } };
  if (data.positions) {
    sets.positions = { name: "All listed positions", series: [["Sample-positions", data.positions.depths, context.meta.categorical[0]]],
                       line: data.positions.line, lineLabel: `${data.positions.line}x`, missing: data.positions.zero,
                       missingText: "sample-position(s) with 0 reads are not drawn (no log value)" };
  }
  const state = { set: "records", log: true, bins: 30, from: null, to: null };
  const setSelect = data.positions ? selectControl("Data", Object.entries(sets).map(([key, item]) => [key, item.name]), state.set,
    (value) => { state.set = value; state.from = state.to = null; fromInput.value = toInput.value = ""; render(); }) : null;
  const scaleSelect = selectControl("Scale", [["log", "Log"], ["linear", "Linear"]], "log", (value) => { state.log = value === "log"; render(); });
  const binInput = el("input", { type: "range", min: "10", max: "80", step: "5", value: "30", "aria-label": "Number of bins" });
  const binText = el("span", { text: "30 bins" });
  binInput.addEventListener("input", () => { state.bins = Number(binInput.value); binText.textContent = `${state.bins} bins`; render(); });
  const fromInput = el("input", { type: "number", min: "1", step: "1", placeholder: "lowest" });
  const toInput = el("input", { type: "number", min: "1", step: "1", placeholder: "highest" });
  const rangeChanged = () => { state.from = fromInput.value ? Number(fromInput.value) : null; state.to = toInput.value ? Number(toInput.value) : null; render(); };
  fromInput.addEventListener("change", rangeChanged);
  toInput.addEventListener("change", rangeChanged);
  const plot = el("div", { className: "ichart-plot", role: "img", "aria-label": "Read-depth distribution" });
  const scope = el("p", { className: "ichart-scope" });
  container.replaceChildren(el("div", { className: "ichart-toolbar" }, [setSelect?.node, scaleSelect.node,
    el("div", { className: "ichart-field" }, [el("span", { text: "Bins" }), el("span", {}, [binInput, " ", binText])]),
    field("Depth from", fromInput), field("Depth to", toInput),
    button("Reset view", () => { Object.assign(state, { log: true, bins: 30, from: null, to: null }); scaleSelect.control.value = "log";
      binInput.value = "30"; binText.textContent = "30 bins"; fromInput.value = toInput.value = ""; render(); })]),
  scope, plot);
  let current = null;
  const exports = exportsAndTable(container, plot, () => current);

  function render() {
    const set = sets[state.set];
    const all = set.series.flatMap(([, counts]) => counts.value);
    const total = set.series.reduce((sum, [, counts]) => sum + counts.count.reduce((a, b) => a + b, 0), 0);
    // The default range includes the threshold line, as the static chart does.
    const minimum = Math.max(1, state.from || Math.min(...all, set.line));
    const maximum = Math.max(minimum + 1, state.to || Math.max(...all, set.line * 2));
    const bounds = edges(state.log ? minimum : Math.max(0, state.from || 0), maximum, state.bins, state.log);
    const x = (value) => (state.log ? Math.log10(value) : value);
    const traces = set.series.map(([name, counts, color]) => {
      const totals = binCounts(counts, bounds);
      return { type: "bar", name, marker: { color, line: { color: "#fff", width: 0.5 } },
               x: totals.map((_, index) => (x(bounds[index]) + x(bounds[index + 1])) / 2),
               width: totals.map((_, index) => x(bounds[index + 1]) - x(bounds[index])), y: totals,
               hovertemplate: "%{hovertext}<extra></extra>", textposition: "none",
               hovertext: totals.map((count, index) => hoverLines(name, [
                 ["Depth", `${formatInt(Math.ceil(bounds[index]))} to ${formatInt(Math.floor(bounds[index + 1]))} reads`],
                 ["Count", formatInt(count)],
                 ["Share", `${total ? ((100 * count) / total).toFixed(2) : "0"}% of ${formatInt(total)} ${state.set === "records" ? "records with a depth" : "sample-positions with at least 1 read"}`]])),
               _totals: totals };
    });
    current = { title: `Read-depth distribution, ${set.name.toLowerCase()}`,
                notes: [`Scale: ${state.log ? "log" : "linear"}; ${state.bins} bins from ${formatInt(bounds[0])} to ${formatInt(bounds[bounds.length - 1])} reads`,
                        `${formatInt(set.missing)} ${set.missingText}.`],
                header: ["Depth_From", "Depth_To", ...set.series.map(([name]) => name)],
                rows: bounds.slice(0, -1).map((low, index) => [low, bounds[index + 1], ...traces.map((trace) => trace._totals[index])]) };
    traces.forEach((trace) => { delete trace._totals; });
    const lineX = x(set.line);
    clearEmpty(plot);
    draw(plot, traces, baseLayout({
      height: 380, barmode: "stack", bargap: 0,
      xaxis: axis(`Read depth (reads, ${state.log ? "log" : "linear"} scale)`, state.log
        ? { range: [x(bounds[0]), x(bounds[bounds.length - 1])], ...logTicks(x(bounds[0]), x(bounds[bounds.length - 1])) }
        : { range: [bounds[0], bounds[bounds.length - 1]], tickformat: ",d" }),
      yaxis: axis(state.set === "records" ? "Variant records" : "Sample-positions", { rangemode: "tozero" }),
      shapes: [{ type: "line", x0: lineX, x1: lineX, yref: "paper", y0: 0, y1: 1, line: { color: INK, dash: "dash", width: 1 } }],
      annotations: [{ x: lineX, yref: "paper", y: 1, text: set.lineLabel, showarrow: false, xanchor: "left", yanchor: "top",
                      font: { size: 11, color: INK } }],
    }));
    if (!traces.some((trace) => trace.y.some((count) => count > 0))) {
      showEmpty(plot, "No depths fall in this range.", "Clear range", () => { state.from = state.to = null; fromInput.value = toInput.value = ""; render(); });
    }
    scopeNote(scope, `${formatInt(total)} ${state.set === "records" ? "variant records with a depth" : "sample-positions with at least 1 read"}; ` +
      `${formatInt(set.missing)} ${set.missingText}.` + (state.from || state.to ? " Showing the chosen depth range only." : ""), Boolean(state.from || state.to));
    exports.refresh();
  }

  render();
}
