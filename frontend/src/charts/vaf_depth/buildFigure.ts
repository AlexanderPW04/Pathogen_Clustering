// Sequencing depth and frequency uncertainty: one point per observation at its read depth (log scale), showing
// either the width of its 95% Wilson read-sampling interval or its observed frequency. The expected-width lines
// and the interval classes come from the server; the browser only draws them. A highlighted sample or mutation
// is drawn last, on top.
import { formatFraction, formatInt, formatNumber, hoverLines, isNum, plotText, shortMutation } from '../plotText'
import { axis, baseLayout, edge, logTicks, type ChartTheme } from '../theme'
import type { Cell, ChartMeta, Figure, VafDepth, VafDepthColumn } from '../types'

// The three interval-width classes keep these colours in every theme (like the colours Python fixes, RULINGS F4).
export const WIDTH_COLORS = ['#0d366b', '#3987e5', '#cde2fb']

export type DepthRow = Record<VafDepthColumn, Cell>
export type VafDepthState = { view: string; sample: string | null; mutation: string | null; from: number | null; to: number | null }
export const START: VafDepthState = { view: 'width', sample: null, mutation: null, from: null, to: null }

/** The observations with a depth above 0 (only those can be placed on the log axis). */
export function depthRows(rows: DepthRow[]): DepthRow[] {
  return rows.filter((row) => isNum(row.Total_Depth) && row.Total_Depth > 0)
}

/** The server's two width limits as three named classes. A missing width belongs to none (never read as 0). */
export function widthClasses(data: VafDepth): [string, (width: Cell) => boolean][] {
  const [narrow, wide] = data.width_classes
  return [[`Width ≤ ${narrow}`, (w) => isNum(w) && w <= narrow], [`${narrow} to ${wide}`, (w) => isNum(w) && w > narrow && w <= wide],
          [`Width > ${wide}`, (w) => isNum(w) && w > wide]]
}

export function visibleRows(rows: DepthRow[], state: VafDepthState): DepthRow[] {
  return rows.filter((row) => (!state.from || (row.Total_Depth as number) >= state.from) && (!state.to || (row.Total_Depth as number) <= state.to))
}

export const isHighlighted = (row: DepthRow, state: VafDepthState) =>
  Boolean((state.sample && String(row.Sample_ID) === state.sample) || (state.mutation && row.Variant_Key === state.mutation))

function hover(row: DepthRow): string {
  return hoverLines(`${row.Sample_ID} · ${shortMutation(row.Variant_Key)}`, [
    ['Site', row.Location_Name], ['Date', row.Collection_Date],
    ['Read depth', `${formatInt(row.Total_Depth)} (${isNum(row.Alt_Read_Count) ? formatInt(row.Alt_Read_Count) : '?'} alternative reads)`],
    ['Observed frequency', formatFraction(row.VAF)],
    ['95% read-sampling interval', `${formatFraction(row.Wilson_Lower)} to ${formatFraction(row.Wilson_Upper)}`],
    ['Interval width', `${formatNumber(row.Interval_Width)} (${formatFraction(row.Interval_Width)} points)`],
    ['Counts', `${row.Alt_Count_Source || 'Not recorded'}${row.Count_Reconstruction ? `; ${row.Count_Reconstruction}` : ''}`],
    ['Interval', row.Interval_Status]])
}

export function buildFigure(data: VafDepth, rows: DepthRow[], state: VafDepthState, meta: ChartMeta, theme: ChartTheme) {
  const shown = visibleRows(rows, state)
  const x = (row: DepthRow) => Math.log10(row.Total_Depth as number)
  const width = state.view === 'width'
  // A missing value is not drawn (Plotly leaves a null out); it is never put at 0.
  const y = width ? (row: DepthRow) => (isNum(row.Interval_Width) ? row.Interval_Width : null)
    : (row: DepthRow) => (isNum(row.VAF) ? row.VAF * 100 : null)
  const index = (row: DepthRow) => rows.indexOf(row)  // which observation a clicked or selected point is
  const base = shown.filter((row) => !isHighlighted(row, state))
  const marked = shown.filter((row) => isHighlighted(row, state))
  const traces: Figure['data'] = []
  if (width) {
    traces.push({ type: 'scatter', mode: 'markers', name: 'Observations', x: base.map(x), y: base.map(y),
                 customdata: base.map(index), text: base.map(hover), hovertemplate: '%{text}<extra></extra>',
                 marker: { color: theme.unknown, size: 8, opacity: marked.length ? 0.25 : 0.55, line: edge(theme) } })
    data.expected.forEach((curve, position) => {
      traces.push({ type: 'scatter', mode: 'lines', name: `Expected width, VAF = ${curve.vaf}`,
                   x: curve.depth.map(Math.log10), y: curve.width, line: { color: meta.categorical[position], width: 2 },
                   hovertemplate: '%{text}<extra></extra>',
                   text: curve.depth.map((depth, at) => hoverLines(`Expected 95% interval width at VAF ${curve.vaf}`, [
                     ['Depth', formatInt(depth)], ['Width', formatNumber(curve.width[at])]])) })
    })
  } else {
    widthClasses(data).forEach(([name, test], position) => {
      const group = base.filter((row) => test(row.Interval_Width))
      traces.push({ type: 'scatter', mode: 'markers', name: `95% interval ${name.toLowerCase()}`, x: group.map(x), y: group.map(y),
                   customdata: group.map(index), text: group.map(hover), hovertemplate: '%{text}<extra></extra>',
                   marker: { color: WIDTH_COLORS[position], size: 8, opacity: marked.length ? 0.3 : 0.85, line: edge(theme) } })
    })
  }
  if (marked.length) {
    traces.push({ type: 'scatter', mode: 'markers', name: state.sample ? `Sample ${plotText(state.sample)}` : shortMutation(state.mutation),
                 x: marked.map(x), y: marked.map(y), customdata: marked.map(index), text: marked.map(hover),
                 hovertemplate: '%{text}<extra></extra>', marker: { color: theme.highlight, size: 10, line: { color: theme.paper, width: 1 } } })
  }
  const depths = shown.map(x)
  const minimumX = Math.log10(data.minimum || 1)
  const low = Math.min(depths.length ? Math.min(...depths) : 0, state.from ? Infinity : minimumX)  // keep the QC line in view
  const high = depths.length ? Math.max(...depths) : 3
  const figure: Figure = {
    data: traces,
    layout: baseLayout(theme, {
      height: 420, dragmode: 'zoom',
      xaxis: axis(theme, 'Total read depth (reads, log scale)', { range: [low - 0.1, high + 0.1], ...logTicks(low, high) }),
      yaxis: axis(theme, width ? 'Width of the 95% read-sampling interval' : 'Observed frequency (VAF, %)',
                  width ? { rangemode: 'tozero' } : { range: [0, 102], ticksuffix: '%' }),
      shapes: [{ type: 'line', x0: minimumX, x1: minimumX, yref: 'paper', y0: 0, y1: 1, line: { color: theme.muted, dash: 'dot', width: 1 } }],
      annotations: [{ x: minimumX, yref: 'paper', y: 1, text: `${data.minimum}x QC minimum`, showarrow: false, xanchor: 'left',
                      yanchor: 'top', font: { size: 12, color: theme.muted } }],
    }),
  }
  return { figure, shown, marked }
}

/** The facts of one selected observation, for the selection panel. */
export function observationFacts(row: DepthRow): [string, string][] {
  return [['Read depth', formatInt(row.Total_Depth)], ['Observed frequency', formatFraction(row.VAF)],
          ['95% interval', `${formatFraction(row.Wilson_Lower)} to ${formatFraction(row.Wilson_Upper)}`],
          ['Counts', String(row.Alt_Count_Source || 'Not recorded')]]
}
