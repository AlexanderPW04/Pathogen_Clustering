// Shared pieces for the interactive results charts.
//
// The charts only draw, filter, sort, and bin values that the Python analysis already calculated
// (genomics/chart_data.py). Nothing here computes a statistic; changing what a model uses goes through
// the explicit "Re-run analysis" action, which asks the server to fit the models again.

export const INK = "#1b2430";
export const MUTED = "#556270";
export const GRID = "#e6eaee";
export const UNKNOWN_GRAY = "#8a8985";
const SYMBOLS = ["circle", "square", "diamond", "triangle-up", "triangle-down", "pentagon", "hexagon", "star"];

// ---------------------------------------------------------------------------------------------
// Loading data
// ---------------------------------------------------------------------------------------------

const cache = new Map();

export class ChartDataError extends Error {
  constructor(message, expired) {
    super(message);
    this.expired = Boolean(expired);
  }
}

async function readJSON(response) {
  let body = null;
  try { body = await response.json(); } catch (error) { body = null; }
  if (!response.ok) {
    throw new ChartDataError((body && body.error) || `The server answered ${response.status}.`, body && body.expired);
  }
  return body;
}

/** One stored chart file (JSON) of this result; repeated requests reuse the first answer. */
export function loadChart(results, name) {
  const url = `/results/${encodeURIComponent(results)}/chart-data/${name}.json`;
  if (!cache.has(url)) {
    cache.set(url, fetch(url, { credentials: "same-origin" }).then(readJSON).catch((error) => {
      cache.delete(url); // a failed request can be tried again
      throw error;
    }));
  }
  return cache.get(url);
}

export async function postJSON(url, body) {
  const response = await fetch(url, {
    method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return readJSON(response);
}

// ---------------------------------------------------------------------------------------------
// Formatting (values are shown as stored; only the display is rounded)
// ---------------------------------------------------------------------------------------------

export const isNum = (value) => typeof value === "number" && Number.isFinite(value);

/** A p-value in context: very small values in scientific notation, never rounded to 0. */
export function formatP(value) {
  if (!isNum(value)) return "Not available";
  if (value === 0) return "0 (below the computable limit)";
  if (value < 0.001) return value.toExponential(2);
  return value.toPrecision(3);
}

export function formatNumber(value, digits = 3) {
  if (!isNum(value)) return "Not available";
  if (value !== 0 && Math.abs(value) < 0.001) return value.toExponential(2);
  return Number(value.toPrecision(digits)).toLocaleString("en-US", { maximumFractionDigits: 6 });
}

export function formatSigned(value, digits = 3) {
  if (!isNum(value)) return "Not available";
  return (value > 0 ? "+" : "") + value.toFixed(digits);
}

export const formatInt = (value) => (isNum(value) ? Math.round(value).toLocaleString("en-US") : "Not available");

/** A frequency stored as a fraction (0-1), shown in percent. */
export function formatFraction(value) {
  if (!isNum(value)) return "Not available";
  const percent = value * 100;
  return `${percent === 0 ? "0" : percent < 0.1 ? percent.toPrecision(2) : percent.toFixed(percent < 10 ? 2 : 1)}%`;
}

/** A value already in percent. */
export function formatPercent(value) {
  if (!isNum(value)) return "Not available";
  return `${value < 0.1 && value !== 0 ? value.toPrecision(2) : value.toFixed(value < 10 ? 2 : 1)}%`;
}

export const escapeHTML = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/** "Reference:Position:Ref>Alt" -> "Position:Ref>Alt" (the reference is the same for one analysis). */
export const shortMutation = (key) => String(key || "").split(":").slice(1).join(":") || String(key || "");

/** Hover text from [label, value] pairs (values escaped). */
export function hoverLines(title, pairs) {
  const lines = [`<b>${escapeHTML(title)}</b>`];
  for (const [label, value] of pairs) {
    if (value === null || value === undefined || value === "") continue;
    lines.push(`${escapeHTML(label)}: ${escapeHTML(value)}`);
  }
  return lines.join("<br>");
}

/** Column arrays -> row objects. */
export function rowsOf(columns) {
  const names = Object.keys(columns || {});
  const length = names.length ? columns[names[0]].length : 0;
  const rows = new Array(length);
  for (let index = 0; index < length; index += 1) {
    const row = {};
    for (const name of names) row[name] = columns[name][index];
    rows[index] = row;
  }
  return rows;
}

// ---------------------------------------------------------------------------------------------
// Site styles: one fixed color and marker per sampling site in every chart
// ---------------------------------------------------------------------------------------------

export function siteStyles(meta) {
  const palette = meta.categorical;
  const styles = new Map();
  (meta.sites || []).forEach((site, index) => {
    styles.set(site, { color: palette[index % palette.length],
                       symbol: SYMBOLS[Math.floor(index / palette.length) % SYMBOLS.length] });
  });
  return (site) => styles.get(site) || { color: meta.other_gray || UNKNOWN_GRAY, symbol: "circle" };
}

// ---------------------------------------------------------------------------------------------
// Small DOM helpers for one compact toolbar per chart
// ---------------------------------------------------------------------------------------------

let uid = 0;
export const nextId = (prefix) => `${prefix}-${(uid += 1)}`;

export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "text") node.textContent = value;
    else if (name === "className") node.className = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  for (const child of [].concat(children)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function field(label, control) {
  const id = control.id || nextId("ichart");
  control.id = id;
  return el("div", { className: "ichart-field" }, [el("label", { for: id, text: label }), control]);
}

export function selectControl(label, options, value, onChange) {
  const select = el("select", { onchange: () => onChange(select.value) },
    options.map(([optionValue, text]) => el("option", { value: optionValue, text })));
  select.value = value;
  return { node: field(label, select), control: select };
}

export function checkControl(label, checked, onChange) {
  const box = el("input", { type: "checkbox", onchange: () => onChange(box.checked) });
  box.checked = checked;
  return { node: el("label", { className: "ichart-check" }, [box, label]), control: box };
}

/** A search box over named items (a datalist), calling onPick(item) for an exact match. */
export function searchControl(label, items, placeholder, onPick) {
  const listId = nextId("ichart-list");
  const input = el("input", { type: "search", list: listId, placeholder, autocomplete: "off", spellcheck: "false" });
  const list = el("datalist", { id: listId });
  const byLabel = new Map();
  const fill = (entries) => {
    byLabel.clear();
    list.replaceChildren(...entries.map((item) => {
      byLabel.set(item.label, item);
      return el("option", { value: item.label });
    }));
  };
  fill(items);
  const pick = () => {
    const item = byLabel.get(input.value) || [...byLabel.values()].find(
      (entry) => entry.label.toLowerCase() === input.value.trim().toLowerCase()
        || (entry.aliases || []).some((alias) => alias.toLowerCase() === input.value.trim().toLowerCase()));
    if (item) onPick(item);
  };
  input.addEventListener("change", pick);
  input.addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); pick(); } });
  return { node: field(label, el("span", {}, [input, list])), control: input, fill };
}

export function dateRangeControl(label, onChange) {
  const start = el("input", { type: "date", "aria-label": `${label}: from` });
  const end = el("input", { type: "date", "aria-label": `${label}: to` });
  const changed = () => onChange(start.value || null, end.value || null);
  start.addEventListener("change", changed);
  end.addEventListener("change", changed);
  const node = el("div", { className: "ichart-field" }, [el("span", { text: label }),
    el("span", { className: "ichart-dates" }, [start, " to ", end])]);
  return {
    node, start, end,
    set(from, to) { start.value = from || ""; end.value = to || ""; },
    bounds(min, max) { for (const input of [start, end]) { input.min = min || ""; input.max = max || ""; } },
  };
}

/** A drop-down checklist ("Sites") with a search box and All / None. */
export function pickerControl(label, items, onChange) {
  const summary = el("summary", { text: label });
  const listBox = el("div", { className: "picker-items" });
  const search = el("input", { type: "search", placeholder: "Find", "aria-label": `Find ${label.toLowerCase()}` });
  const boxes = new Map();
  let selected = new Set(items.map((item) => item.value));
  const report = () => {
    summary.textContent = selected.size === items.length ? `${label}: all` : `${label}: ${selected.size} of ${items.length}`;
    onChange(selected.size === items.length ? null : new Set(selected));
  };
  for (const item of items) {
    const box = el("input", { type: "checkbox", value: item.value, onchange: () => {
      if (box.checked) selected.add(item.value); else selected.delete(item.value);
      report();
    } });
    box.checked = true;
    boxes.set(item.value, box);
    listBox.append(el("label", { className: "ichart-check", "data-name": item.label.toLowerCase() }, [
      box, item.color ? el("span", { className: "ichart-swatch", style: `background:${item.color}` }) : null, item.label]));
  }
  search.addEventListener("input", () => {
    const text = search.value.trim().toLowerCase();
    for (const row of listBox.children) row.hidden = Boolean(text) && !row.dataset.name.includes(text);
  });
  const setAll = (on) => {
    selected = new Set(on ? items.map((item) => item.value) : []);
    for (const [value, box] of boxes) box.checked = selected.has(value);
    report();
  };
  const tools = el("div", { className: "picker-tools" }, [
    el("button", { type: "button", className: "secondary small", text: "All", onclick: () => setAll(true) }),
    el("button", { type: "button", className: "secondary small", text: "None", onclick: () => setAll(false) })]);
  const details = el("details", { className: "ichart-picker" }, [summary, el("div", { className: "picker-list" },
    [items.length > 8 ? search : null, tools, listBox])]);
  summary.textContent = `${label}: all`;
  return {
    node: details,
    set(values) {
      selected = new Set(values === null ? items.map((item) => item.value) : values);
      for (const [value, box] of boxes) box.checked = selected.has(value);
      summary.textContent = selected.size === items.length ? `${label}: all` : `${label}: ${selected.size} of ${items.length}`;
    },
  };
}

export function button(text, onClick, className = "secondary small") {
  return el("button", { type: "button", className, text, onclick: onClick });
}

// ---------------------------------------------------------------------------------------------
// Plotly layout and drawing
// ---------------------------------------------------------------------------------------------

// responsive is off on purpose: the library's own window-resize handler removes the height a chart was given
// (every chart then shrank to its box's minimum height after a resize). draw() below follows the container.
export const PLOT_CONFIG = {
  responsive: false, displaylogo: false, scrollZoom: false,
  modeBarButtonsToRemove: ["toImage", "lasso2d", "autoScale2d", "hoverCompareCartesian", "hoverClosestCartesian",
                           "toggleSpikelines"],
};

export function baseLayout(extra = {}) {
  return {
    font: { family: 'system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif', size: 12, color: INK },
    paper_bgcolor: "#ffffff", plot_bgcolor: "#ffffff", hovermode: "closest", dragmode: "zoom",
    hoverlabel: { bgcolor: "#ffffff", bordercolor: "#b9c6d2", font: { color: INK, size: 12 }, align: "left" },
    legend: { orientation: "h", y: -0.2, x: 0, font: { size: 11 } },
    margin: { l: 64, r: 16, t: 16, b: 60 },
    ...extra,
  };
}

export function axis(title, extra = {}) {
  return { title: { text: title, font: { size: 12 } }, gridcolor: GRID, zerolinecolor: GRID, linecolor: MUTED,
           tickfont: { color: MUTED, size: 11 }, automargin: true, ...extra };
}

/** Readable ticks for a log10 depth axis drawn on log10 values: 1, 10, 100, 1,000, 10,000 ... */
export function logTicks(minimum, maximum) {
  const values = [];
  const text = [];
  const steps = maximum - minimum < 2.5 ? [1, 2, 5] : [1];  // a short range also gets 2x and 5x ticks
  for (let power = Math.floor(minimum); power <= Math.ceil(maximum); power += 1) {
    for (const step of steps) {
      const value = Math.log10(step) + power;
      if (value < minimum - 1e-9 || value > maximum + 1e-9) continue;
      values.push(value);
      text.push((step * Math.pow(10, power)).toLocaleString("en-US"));
    }
  }
  return { tickmode: "array", tickvals: values, ticktext: text };
}

/** Ticks 0..top in percent with no negative labels (unknown markers sit below 0 without a label). */
export function percentTicks(top) {
  const steps = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 25, 50];
  const step = steps.find((value) => top / value <= 6) || 50;
  const values = [];
  for (let value = 0; value <= top + 1e-9; value += step) values.push(Number(value.toFixed(6)));
  return { tickmode: "array", tickvals: values, ticktext: values.map((value) => `${value}%`) };
}

const NARROW_PLOT = 560;  // below this width (CSS pixels) the legend goes under the chart

function isNarrow(plot) {
  return (plot.clientWidth || window.innerWidth) < NARROW_PLOT;
}

/**
 * The layout for the plot's present width. On a narrow screen the legend goes under the chart in small type
 * and the chart grows to make room. Always a new object that asks for the container's width ("autosize"): the
 * library writes into the layout it holds (for example the width set by refit below), and the layout a chart
 * asked for must stay as it was.
 */
function fitNarrow(plot, data, layout) {
  if (!isNarrow(plot)) return { ...layout, autosize: true };
  const items = data.filter((trace) => trace.name && trace.showlegend !== false).length;  // legend entries
  return { ...layout, autosize: true, height: (layout.height || 400) + 20 * items,
           legend: { orientation: "h", x: 0, xanchor: "left", y: -0.14, yanchor: "top", font: { size: 10 } },
           margin: { ...(layout.margin || {}), l: Math.min(layout.margin?.l ?? 64, 50), r: 8 } };
}

// A chart follows the width of its container, not only the window: opening a disclosure, a navigation that
// changes shape, or a rotated phone changes the width without a window resize. Each plot remembers what it
// shows, so it can be fitted again; its height stays the one its layout asks for.
const shown = new Map();  // plot -> { data, layout, narrow, width }
const waiting = new Set();
let fitTimer = null;

function refit(plot) {
  const view = shown.get(plot);
  const width = Math.round(plot.clientWidth);
  if (!view || !width || width === view.width || !window.Plotly) return;  // hidden, or only its height changed
  view.width = width;
  if (isNarrow(plot) !== view.narrow) {
    // Crossing the narrow width moves the legend under (or back beside) the chart: draw it with that layout.
    view.narrow = !view.narrow;
    window.Plotly.react(plot, view.data, fitNarrow(plot, view.data, view.layout), PLOT_CONFIG);
  } else {
    // Only the width is given: asking the library to "autosize" would also drop the height the layout set.
    window.Plotly.relayout(plot, { width });
  }
}

function fitSoon(plots) {
  for (const plot of plots) waiting.add(plot);
  clearTimeout(fitTimer);  // one fit after the size settles, not one for every frame of a drag
  fitTimer = setTimeout(() => { waiting.forEach(refit); waiting.clear(); }, 120);
}

const sizeWatcher = "ResizeObserver" in window
  ? new ResizeObserver((entries) => fitSoon(entries.map((entry) => entry.target))) : null;
if (!sizeWatcher) window.addEventListener("resize", () => fitSoon(shown.keys()));  // older browsers: the window only

export function draw(plot, data, layout) {
  shown.set(plot, { data, layout, narrow: isNarrow(plot), width: Math.round(plot.clientWidth) });
  if (sizeWatcher) sizeWatcher.observe(plot);  // observing the same plot again changes nothing
  return window.Plotly.react(plot, data, fitNarrow(plot, data, layout), PLOT_CONFIG);
}

/** An empty-state overlay with a way out; returns a function that removes it. */
export function showEmpty(plot, message, actionText, onAction) {
  clearEmpty(plot);
  const box = el("div", { className: "ichart-empty", role: "status" }, [el("p", { text: message }),
    actionText ? button(actionText, onAction, "small") : null]);
  plot.append(box);
}

export function clearEmpty(plot) {
  plot.querySelectorAll(":scope > .ichart-empty").forEach((node) => node.remove());
}

// ---------------------------------------------------------------------------------------------
// Exports: current chart (PNG/SVG) with the active filters written on it, and displayed data (CSV)
// ---------------------------------------------------------------------------------------------

function safeName(text) {
  // A saved chart of a run of simulated records is named SIMULATED_..., like the run's other downloads.
  const prefix = document.querySelector(".ichart[data-simulated]") ? "SIMULATED_" : "";
  return prefix + (String(text).toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 60) || "chart");
}

function wrap(text, width = 150) {
  const words = String(text).split(" ");
  const lines = [];
  let line = "";
  for (const word of words) {
    if ((line + " " + word).trim().length > width) { lines.push(line.trim()); line = word; } else line += " " + word;
  }
  if (line.trim()) lines.push(line.trim());
  return lines;
}

export async function exportImage(plot, format, title, notes) {
  const width = Math.max(plot.clientWidth || 900, 900);
  const height = Math.max(plot.clientHeight || 420, 360);
  const lines = [title, ...notes.flatMap((note) => wrap(note))];
  const footer = lines.length * 15 + 24;
  const layout = JSON.parse(JSON.stringify(plot.layout));
  // In the saved image the legend goes above the chart and the filters and model scope go underneath it.
  const bottom = (plot._fullLayout && plot._fullLayout.margin && plot._fullLayout.margin.b) || layout.margin?.b || 60;
  layout.legend = { ...(layout.legend || {}), orientation: "h", x: 0, xanchor: "left", y: 1.02, yanchor: "bottom" };
  layout.margin = { ...(layout.margin || {}), b: bottom + footer };
  layout.height = height + footer;
  layout.width = width;
  layout.annotations = [...(layout.annotations || []), {
    xref: "paper", yref: "paper", x: 0, y: 0, yshift: -bottom, xanchor: "left", yanchor: "top",
    align: "left", showarrow: false, font: { size: 11, color: MUTED }, text: lines.map(escapeHTML).join("<br>"),
  }];
  const url = await window.Plotly.toImage({ data: plot.data, layout }, { format, width, height: layout.height, scale: 2 });
  const anchor = el("a", { href: url, download: `${safeName(title)}.${format}` });
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
}

/** Spreadsheets must not read uploaded text as a formula (the same rule as genomics/spreadsheet_safety.py). */
export function csvCell(value) {
  if (value === null || value === undefined) return "";
  let text = String(value);
  if (typeof value === "string" && text) {
    const first = text[0];
    if ("=@\t\r".includes(first) || ("+-".includes(first) && text.length > 1 && Number.isNaN(Number(text)))) {
      text = "'" + text;
    }
  }
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function downloadCSV(title, notes, header, rows) {
  const lines = notes.map((note) => csvCell(`# ${note}`));
  lines.push(header.map(csvCell).join(","));
  for (const row of rows) lines.push(row.map(csvCell).join(","));
  const blob = new Blob([lines.join("\r\n") + "\r\n"], { type: "text/csv;charset=utf-8" });
  const anchor = el("a", { href: URL.createObjectURL(blob), download: `${safeName(title)}_displayed_data.csv` });
  document.body.append(anchor);
  anchor.click();
  setTimeout(() => { URL.revokeObjectURL(anchor.href); anchor.remove(); }, 2000);
}

/**
 * The export row and the readable table under a chart. `current()` returns
 * {title, notes: [...], header: [...], rows: [[...]]} for what is displayed now.
 */
export function exportsAndTable(container, plot, current) {
  const status = el("span", { className: "help", role: "status" });
  const run = (format) => async () => {
    status.textContent = "Preparing…";
    try {
      const view = current();
      await exportImage(plot, format, view.title, view.notes);
      status.textContent = "";
    } catch (error) {
      status.textContent = `The chart could not be saved: ${error.message}`;
    }
  };
  // The note under the toolbar says what the chart shows now (filters, counts): it describes the plot.
  const note = container.querySelector(".ichart-scope");
  if (note) {
    note.id = note.id || nextId("ichart-scope");
    plot.setAttribute("aria-describedby", note.id);
  }
  // A wide table scrolls inside its own named box, which the keyboard can reach and scroll.
  const table = el("div", { className: "scroll", role: "region", tabindex: "0",
                            "aria-label": `Data table: ${plot.getAttribute("aria-label") || "displayed chart"}` });
  const details = el("details", { className: "more" }, [el("summary", { text: "Data table" }), table]);
  details.addEventListener("toggle", () => { if (details.open) fillTable(); });
  function fillTable() {
    const view = current();
    const shown = view.rows.slice(0, 300);
    table.replaceChildren(
      el("p", { className: "help", text: `${view.rows.length.toLocaleString("en-US")} displayed row(s)`
        + (view.rows.length > shown.length ? `; the first ${shown.length} are listed here, and the CSV has all of them.` : ".") }),
      el("table", { className: "ichart-table" }, [
        el("thead", {}, el("tr", {}, view.header.map((name) => el("th", { scope: "col", text: name })))),
        el("tbody", {}, shown.map((row) => el("tr", {}, row.map((value) => el("td", { text: value ?? "—" })))))]));
  }
  const actions = el("div", { className: "ichart-actions" }, [
    el("button", { type: "button", className: "linklike", text: "Download current chart (PNG)", onclick: run("png") }),
    el("button", { type: "button", className: "linklike", text: "Download current chart (SVG)", onclick: run("svg") }),
    el("button", { type: "button", className: "linklike", text: "Download displayed data (CSV)", onclick: () => {
      const view = current();
      downloadCSV(view.title, view.notes, view.header, view.rows);
    } }),
    status]);
  container.append(actions, details);
  return { refresh() { if (details.open) fillTable(); } };
}

// ---------------------------------------------------------------------------------------------
// Linked selection between charts (stable sample and mutation identifiers)
// ---------------------------------------------------------------------------------------------

export function emit(kind, detail) {
  window.dispatchEvent(new CustomEvent(`ichart:${kind}`, { detail }));
}

export function listen(kind, handler) {
  window.addEventListener(`ichart:${kind}`, (event) => handler(event.detail));
}

export function scopeNote(node, text, partial) {
  node.textContent = text;
  node.classList.toggle("partial", Boolean(partial));
}

export function inRange(date, start, end) {
  if (!date) return !start && !end;
  return (!start || date >= start) && (!end || date <= end);
}
