// Variants along the reference genome: zoom to a region, filter positions and alternative bases,
// select a variant, and open its changes-over-time result when one was modeled.

import {
  INK, axis, baseLayout, button, checkControl, clearEmpty, draw, el, emit, exportsAndTable, field, formatFraction,
  formatInt, hoverLines, isNum, listen, loadChart, rowsOf, scopeNote, searchControl, selectControl, shortMutation,
  showEmpty,
} from "./core.js";

const BAND_FILLS = ["#e6eaee", "#d3d2cd"];

export async function mount(container, context) {
  const data = await loadChart(context.results, "genome_positions");
  const rows = rowsOf(data.positions);
  const bases = [...new Set(rows.map((row) => row.Alt))].sort();
  const extent = [Math.min(...rows.map((row) => row.Position)), Math.max(...rows.map((row) => row.Position),
    ...data.bands.map((band) => band[2]))];
  const hasPooled = rows.some((row) => row.Pooled_Samples > 0);
  const hasIndividual = rows.some((row) => row.Individual_Carriers > 0);
  const state = { bases: new Set(bases), pooled: true, individual: true, from: null, to: null, selected: null };

  const label = (row) => {
    const change = row.Amino_Acid_Changes || row.Published_Amino_Acid_Change;
    return `${shortMutation(row.Variant_Key)}${change ? ` (${change})` : ""}`;
  };

  // ---- Toolbar ---------------------------------------------------------------------------------------
  const region = selectControl("Region", [["", "Whole genome"], ...data.bands.map((band, position) => [String(position),
    `${band[0]} (${formatInt(band[1])}–${formatInt(band[2])})`])], "", (value) => {
    if (value === "") setRange(null, null);
    else setRange(data.bands[Number(value)][1], data.bands[Number(value)][2]);
  });
  const fromInput = el("input", { type: "number", min: "1", step: "1", placeholder: formatInt(extent[0]) });
  const toInput = el("input", { type: "number", min: "1", step: "1", placeholder: formatInt(extent[1]) });
  const positionsChanged = () => setRange(fromInput.value ? Number(fromInput.value) : null, toInput.value ? Number(toInput.value) : null);
  fromInput.addEventListener("change", positionsChanged);
  toInput.addEventListener("change", positionsChanged);
  const baseChecks = bases.map((base) => checkControl(base, true, (on) => {
    if (on) state.bases.add(base); else state.bases.delete(base);
    render();
  }));
  const pooledCheck = hasPooled && hasIndividual ? checkControl("Pooled samples", true, (on) => { state.pooled = on; render(); }) : null;
  const individualCheck = hasPooled && hasIndividual ? checkControl("Individual sequences", true, (on) => { state.individual = on; render(); }) : null;
  const find = searchControl("Find variant", rows.map((row) => ({ label: label(row), row,
    aliases: [row.Variant_Key, shortMutation(row.Variant_Key), String(row.Position)] })), "Position, change, or gene",
  (item) => choose(item.row, true));
  const bar = el("div", { className: "ichart-toolbar" }, [region.node, field("From position", fromInput),
    field("To position", toInput), el("div", { className: "ichart-field" }, [el("span", { text: "Alternative base" }),
      el("span", { className: "ichart-checks" }, baseChecks.map((check) => check.node))]), pooledCheck?.node, individualCheck?.node, find.node,
    button("Reset view", reset)]);
  const plot = el("div", { className: "ichart-plot", role: "img", "aria-label": "Variants along the reference genome" });
  const scope = el("p", { className: "ichart-scope" });
  const panel = el("div", { className: "ichart-selection", hidden: true, "aria-live": "polite" });
  container.replaceChildren(bar, scope, plot, panel,
    el("p", { className: "help", text: "Filled circles: pooled samples reporting the variant; open diamonds: individual sequences carrying it. Rings: positions where pooled samples report more than one alternative base. Gray bands below: annotated regions." }));
  const exports = exportsAndTable(container, plot, view);

  function setRange(from, to) {
    state.from = from;
    state.to = to;
    fromInput.value = from ?? "";
    toInput.value = to ?? "";
    render();
  }

  function reset() {
    state.bases = new Set(bases);
    state.pooled = state.individual = true;
    state.selected = null;
    region.control.value = "";
    baseChecks.forEach((check) => { check.control.checked = true; });
    if (pooledCheck) pooledCheck.control.checked = true;
    if (individualCheck) individualCheck.control.checked = true;
    find.control.value = "";
    panel.hidden = true;
    setRange(null, null);
  }

  function visible() {
    return rows.filter((row) => state.bases.has(row.Alt) && (!state.from || row.Position >= state.from) &&
      (!state.to || row.Position <= state.to) &&
      ((state.pooled && row.Pooled_Samples > 0) || (state.individual && row.Individual_Carriers > 0)));
  }

  function hover(row) {
    return hoverLines(label(row), [
      ["Position", formatInt(row.Position)], ["Reference > alternative", `${row.Ref} > ${row.Alt}`],
      ["Pooled samples reporting", formatInt(row.Pooled_Samples)],
      ["Individual sequences carrying", row.Individual_Carriers ? formatInt(row.Individual_Carriers) : "0"],
      ["Gene or region", row.Genes || row.Gene_Or_Annotation], ["Protein change", row.Amino_Acid_Changes || row.Published_Amino_Acid_Change],
      ["Consequence", row.Consequence_Category],
      ["Median reported frequency", isNum(row.Median_Reported_Frequency) ? formatFraction(row.Median_Reported_Frequency) : ""],
      ["More than one pooled alternative base here", row.Multiple_Alt_At_Position ? "Yes" : ""],
      ["Published novelty flag", row.Published_Novelty], ["Changes over time", row.Time_Course ? "Modeled: click to open" : ""]]);
  }

  function render() {
    const shown = visible();
    const traces = [];
    const crowded = shown.length > 300;
    for (const base of bases) {
      const color = data.base_colors[base] || INK;
      const pooled = state.pooled ? shown.filter((row) => row.Alt === base && row.Pooled_Samples > 0) : [];
      const carriers = state.individual ? shown.filter((row) => row.Alt === base && row.Individual_Carriers > 0) : [];
      if (pooled.length) {
        traces.push({ type: "scatter", mode: "markers", name: `Alternative base ${base} (pooled)`, legendgroup: base,
                      x: pooled.map((row) => row.Position), y: pooled.map((row) => row.Pooled_Samples),
                      customdata: pooled.map((row) => row.Variant_Key), hovertemplate: "%{text}<extra></extra>",
                      text: pooled.map(hover),
                      marker: { color, size: crowded ? 6 : 9, opacity: crowded ? 0.8 : 1, line: { color: "#fff", width: crowded ? 0.3 : 1 } } });
      }
      if (carriers.length) {
        traces.push({ type: "scatter", mode: "markers", name: `Alternative base ${base} (individual)`, legendgroup: base,
                      x: carriers.map((row) => row.Position), y: carriers.map((row) => row.Individual_Carriers),
                      customdata: carriers.map((row) => row.Variant_Key), hovertemplate: "%{text}<extra></extra>",
                      text: carriers.map(hover), marker: { symbol: "diamond-open", color, size: 10, line: { width: 2 } } });
      }
    }
    const multiple = state.pooled ? shown.filter((row) => row.Multiple_Alt_At_Position && row.Pooled_Samples > 0) : [];
    if (multiple.length) {
      traces.push({ type: "scatter", mode: "markers", name: "More than one pooled alternative base", hoverinfo: "skip",
                    x: multiple.map((row) => row.Position), y: multiple.map((row) => row.Pooled_Samples),
                    marker: { symbol: "circle-open", size: crowded ? 11 : 16, color: INK, line: { width: 1 } } });
    }
    const chosen = state.selected ? shown.filter((row) => row.Variant_Key === state.selected) : [];
    if (chosen.length) {
      traces.push({ type: "scatter", mode: "markers", name: "Selected", hoverinfo: "skip", showlegend: false,
                    x: chosen.map((row) => row.Position), y: chosen.map((row) => Math.max(row.Pooled_Samples, row.Individual_Carriers)),
                    marker: { symbol: "circle-open", size: 22, color: "#0d6b75", line: { width: 3 } } });
    }
    const top = Math.max(1, ...shown.map((row) => Math.max(row.Pooled_Samples, row.Individual_Carriers)));
    const span = (state.to || extent[1]) - (state.from || extent[0]);
    const padding = 0.03 * Math.max(1, extent[1] - extent[0]);
    data.bands.forEach((band, position) => {
      traces.push({ type: "bar", orientation: "h", base: [band[1]], x: [band[2] - band[1]], y: [0], yaxis: "y2",
                    width: 0.8, marker: { color: BAND_FILLS[position % 2] }, showlegend: false,
                    text: [band[2] - band[1] >= 0.04 * span ? band[0] : ""], textposition: "inside", insidetextanchor: "middle",
                    textfont: { size: 10, color: INK }, hovertemplate: `${band[0]}: ${formatInt(band[1])}–${formatInt(band[2])}<extra></extra>` });
    });
    clearEmpty(plot);
    draw(plot, traces, baseLayout({
      height: 460, barmode: "overlay", showlegend: true,
      xaxis: axis("Reference position (1-based)", { range: [state.from ?? extent[0] - padding, state.to ?? extent[1] + padding],
                                                    tickformat: ",d" }),
      // The region bands sit under the position axis: the gap between them holds the tick labels and the axis
      // title (with a smaller gap the title was drawn on top of the band labels).
      yaxis: axis("Samples with the variant", { domain: data.bands.length ? [0.27, 1] : [0, 1], range: [0, top * 1.08],
                                                tickformat: ",d" }),
      yaxis2: { domain: [0, 0.1], visible: false, range: [-0.6, 0.6], fixedrange: true },
      legend: { orientation: "h", y: -0.22, x: 0, font: { size: 11 } },
    }));
    if (!shown.length) showEmpty(plot, "No variants match these filters.", "Clear filters", reset);
    const partial = shown.length < rows.length;
    scopeNote(scope, `${formatInt(shown.length)} of ${formatInt(rows.length)} variant positions shown` +
      (state.from || state.to ? ` (positions ${formatInt(state.from || extent[0])}–${formatInt(state.to || extent[1])})` : "") + ".", partial);
    exports.refresh();
  }

  function choose(row, announce) {
    state.selected = row.Variant_Key;
    if (state.from && row.Position < state.from || state.to && row.Position > state.to) setRange(null, null);
    else render();
    panel.hidden = false;
    const actions = [];
    if (row.Time_Course) actions.push(button("Open its changes over time", () => emit("mutation", { key: row.Variant_Key, open: true, from: "genome" })));
    actions.push(button("Show its frequencies over time", () => emit("mutation", { key: row.Variant_Key, series: true, from: "genome" })));
    actions.push(button("Clear selection", () => { state.selected = null; panel.hidden = true; render(); }));
    panel.replaceChildren(el("strong", { text: `Selected: ${label(row)}` }), el("dl", {}, [
      ["Position", formatInt(row.Position)], ["Reference > alternative", `${row.Ref} > ${row.Alt}`],
      ["Pooled samples reporting", formatInt(row.Pooled_Samples)], ["Individual sequences carrying", formatInt(row.Individual_Carriers || 0)],
      ["Gene or region", row.Genes || row.Gene_Or_Annotation || "Not annotated"],
      ["Protein change", row.Amino_Acid_Changes || row.Published_Amino_Acid_Change || "Not available"],
      ["Changes over time", row.Time_Course ? "Modeled" : "Not modeled (no repeated observations)"],
    ].flatMap(([name, value]) => [el("dt", { text: name }), el("dd", { text: value })])),
    el("div", { className: "ichart-actions" }, actions));
    if (announce) emit("mutation", { key: row.Variant_Key, from: "genome" });
  }

  function view() {
    const header = ["Variant_Key", "Position", "Ref", "Alt", "Pooled_Samples", "Individual_Carriers", "Genes",
                    "Gene_Or_Annotation", "Amino_Acid_Changes", "Published_Amino_Acid_Change", "Median_Reported_Frequency",
                    "Multiple_Alt_At_Position"];
    return { title: "Variants along the reference genome",
             notes: [`Positions: ${state.from || "start"} to ${state.to || "end"}`, `Alternative bases: ${[...state.bases].join(", ")}`,
                     `Sources: ${[state.pooled && "pooled samples", state.individual && "individual sequences"].filter(Boolean).join(", ")}`],
             header, rows: visible().map((row) => header.map((name) => row[name])) };
  }

  render();
  plot.on("plotly_click", (event) => {
    const point = event.points && event.points.find((item) => typeof item.customdata === "string");
    const row = point && rows.find((item) => item.Variant_Key === point.customdata);
    if (row) choose(row, true);
  });
  plot.on("plotly_relayout", (event) => {
    if (event["xaxis.range[0]"] !== undefined) {
      state.from = Math.max(1, Math.round(event["xaxis.range[0]"]));
      state.to = Math.round(event["xaxis.range[1]"]);
      fromInput.value = state.from;
      toInput.value = state.to;
      render();
    } else if (event["xaxis.autorange"]) setRange(null, null);
  });
  listen("mutation", (detail) => {
    if (detail.from === "genome") return;
    const row = rows.find((item) => item.Variant_Key === detail.key);
    if (row) choose(row, false);
  });
}
