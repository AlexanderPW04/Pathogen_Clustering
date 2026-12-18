// Read-depth distribution. The server stores each depth value with how often it occurs, so every bin count is an
// exact sum of stored counts; only the bin edges follow the display settings (scale, number of bins, range).
import { formatInt, hoverLines, plotText } from '../plotText'
import { axis, baseLayout, logTicks, type ChartTheme } from '../theme'
import type { ChartMeta, DepthDistribution, Figure, ValueCounts } from '../types'

export type DepthSet = {
  name: string
  series: [string, ValueCounts, string][]  // [legend name, stored counts, colour]
  line: number
  lineLabel: string
  missing: number
  missingText: string
}
export type DepthState = { set: string; log: boolean; bins: number; from: number | null; to: number | null }
export const START: DepthState = { set: 'records', log: true, bins: 30, from: null, to: null }

/** The data the chart can show: the variant records, and (when stored) every listed sample-position. */
export function depthSets(data: DepthDistribution, meta: ChartMeta, theme: ChartTheme): Record<string, DepthSet> {
  const sets: Record<string, DepthSet> = {
    records: { name: 'Pooled variant records',
               series: [['Retained records', data.records.retained, meta.categorical[0]],
                        ['Excluded by QC', data.records.excluded, theme.excluded]],
               line: data.minimum, lineLabel: `${data.minimum}x paper minimum`,
               missing: data.records.without_depth, missingText: 'record(s) without a depth are not drawn' },
  }
  if (data.positions) {
    sets.positions = { name: 'All listed positions', series: [['Sample-positions', data.positions.depths, meta.categorical[0]]],
                       line: data.positions.line, lineLabel: `${data.positions.line}x`, missing: data.positions.zero,
                       missingText: 'sample-position(s) with 0 reads are not drawn (no log value)' }
  }
  return sets
}

/** The bin edges from `low` to `high`. The first and the last one are the given numbers themselves: worked out through
 *  the logarithm the last edge of 260 reads came out as 259.9999999999999, and the records at 260 fell outside
 *  (rulings F28 item 3). */
export function edges(low: number, high: number, bins: number, log: boolean): number[] {
  const values: number[] = []
  for (let index = 0; index <= bins; index += 1) {
    values.push(log ? Math.pow(10, Math.log10(low) + ((Math.log10(high) - Math.log10(low)) * index) / bins)
      : low + ((high - low) * index) / bins)
  }
  values[0] = low
  values[bins] = high
  return values
}

/** Counts per bin [edge_i, edge_i+1), the last bin closed; values outside the edges are not counted. */
export function binCounts(counts: ValueCounts, bounds: number[]): number[] {
  const totals = new Array<number>(bounds.length - 1).fill(0)
  counts.value.forEach((value, position) => {
    if (value < bounds[0] || value > bounds[bounds.length - 1]) return
    let low = 0
    let high = bounds.length - 2
    while (low < high) {
      const middle = Math.ceil((low + high) / 2)
      if (value >= bounds[middle]) low = middle; else high = middle - 1
    }
    totals[low] += counts.count[position]
  })
  return totals
}

export const unitWords = (state: DepthState) =>
  (state.set === 'records' ? 'records with a depth' : 'sample-positions with at least 1 read')

/** The bars of one display state, and the numbers the table and the scope sentence use. */
export function buildFigure(set: DepthSet, state: DepthState, theme: ChartTheme) {
  const all = set.series.flatMap(([, counts]) => counts.value)
  const total = set.series.reduce((sum, [, counts]) => sum + counts.count.reduce((a, b) => a + b, 0), 0)
  // The default range includes the threshold line, as the static chart does.
  const minimum = Math.max(1, state.from || Math.min(...all, set.line))
  const maximum = Math.max(minimum + 1, state.to || Math.max(...all, set.line * 2))
  const bounds = edges(state.log ? minimum : Math.max(0, state.from || 0), maximum, state.bins, state.log)
  const x = (value: number) => (state.log ? Math.log10(value) : value)
  const totals = set.series.map(([, counts]) => binCounts(counts, bounds))
  const data = set.series.map(([name, , color], seriesIndex) => {
    const y = totals[seriesIndex]
    return { type: 'bar' as const, name, marker: { color, line: { color: theme.paper, width: 0.5 } },
             x: y.map((_, index) => (x(bounds[index]) + x(bounds[index + 1])) / 2),
             width: y.map((_, index) => x(bounds[index + 1]) - x(bounds[index])), y,
             hovertemplate: '%{hovertext}<extra></extra>', textposition: 'none' as const,
             hovertext: y.map((count, index) => hoverLines(name, [
               ['Depth', `${formatInt(Math.ceil(bounds[index]))} to ${formatInt(Math.floor(bounds[index + 1]))} reads`],
               ['Count', formatInt(count)],
               ['Share', `${total ? ((100 * count) / total).toFixed(2) : '0'}% of ${formatInt(total)} ${unitWords(state)}`]])) }
  })
  const lineX = x(set.line)
  const first = x(bounds[0])
  const last = x(bounds[bounds.length - 1])
  // Counts are whole numbers: with a small top, one tick per count (else Plotly marks 0.5, 1.5 ... records).
  const stackTop = Math.max(0, ...bounds.slice(1).map((_, index) => totals.reduce((sum, counts) => sum + counts[index], 0)))
  const figure: Figure = {
    data,
    layout: baseLayout(theme, {
      height: 380, barmode: 'stack', bargap: 0,
      xaxis: axis(theme, `Read depth (reads, ${state.log ? 'log' : 'linear'} scale)`, state.log
        ? { range: [first, last], ...logTicks(first, last) }
        : { range: [bounds[0], bounds[bounds.length - 1]], tickformat: ',d' }),
      yaxis: axis(theme, state.set === 'records' ? 'Variant records' : 'Sample-positions', { rangemode: 'tozero', ...(stackTop <= 10 ? { dtick: 1 } : {}) }),
      shapes: [{ type: 'line', x0: lineX, x1: lineX, yref: 'paper', y0: 0, y1: 1, line: { color: theme.ink, dash: 'dash', width: 1 } }],
      annotations: [{ x: lineX, yref: 'paper', y: 1, text: plotText(set.lineLabel), showarrow: false, xanchor: 'left', yanchor: 'top',
                      xshift: 4, font: { size: 12, color: theme.ink } }],
    }),
  }
  const empty = !totals.some((counts) => counts.some((count) => count > 0))
  return { figure, bounds, totals, total, empty }
}
