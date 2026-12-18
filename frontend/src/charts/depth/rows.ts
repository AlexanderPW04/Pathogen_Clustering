// What the depth chart displays, as rows for its data table and CSV: one row per bin with its edges and the count
// of each series, and the sentences that say how the bins were made.
import { formatInt } from '../plotText'
import type { ChartView } from '../types'
import type { DepthSet, DepthState } from './buildFigure'

export function depthView(set: DepthSet, state: DepthState, bounds: number[], totals: number[][]): ChartView {
  return {
    title: `Read-depth distribution, ${set.name.toLowerCase()}`,
    notes: [`Scale: ${state.log ? 'log' : 'linear'}; ${state.bins} bins from ${formatInt(bounds[0])} to ${formatInt(bounds[bounds.length - 1])} reads`,
            `${formatInt(set.missing)} ${set.missingText}.`],
    header: ['Depth_From', 'Depth_To', ...set.series.map(([name]) => name)],
    rows: bounds.slice(0, -1).map((low, index) => [low, bounds[index + 1], ...totals.map((counts) => counts[index])]),
  }
}

/** The sentence over the plot: how many values the chart holds, what it leaves out, and whether a range is chosen. */
export function depthScope(set: DepthSet, state: DepthState, total: number) {
  const ranged = Boolean(state.from || state.to)
  return {
    text: `${formatInt(total)} ${state.set === 'records' ? 'variant records with a depth' : 'sample-positions with at least 1 read'}; `
      + `${formatInt(set.missing)} ${set.missingText}.` + (ranged ? ' Showing the chosen depth range only.' : ''),
    partial: ranged,
  }
}
