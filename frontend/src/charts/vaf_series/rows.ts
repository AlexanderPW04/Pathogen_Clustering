// What the frequency-over-time chart displays, as rows for its data table and CSV (the values drawn, then the
// unknown ones with an empty VAF), and the sentence over the plot.
import { formatInt } from '../plotText'
import type { ChartView } from '../types'
import type { SeriesRow, SeriesState } from './buildFigure'

const HEADER = ['Variant_Key', 'Sample_ID', 'Location_Name', 'Collection_Date', 'VAF', 'Alt_Read_Count', 'Total_Depth',
                'Wilson_Lower', 'Wilson_Upper', 'Interval_Status', 'Observation'] as const

export function seriesView(state: SeriesState, shownRows: SeriesRow[]): ChartView {
  return {
    title: 'Mutation frequencies over time',
    notes: [`Mutations: ${state.keys.join('; ')}`, `Sites: ${state.sites ? [...state.sites].join('; ') : 'all'}`,
            `Dates: ${state.start || 'first'} to ${state.end || 'last'}`, 'Observed values only; no model.'],
    header: [...HEADER],
    rows: shownRows.map((row) => HEADER.map((name) => row[name] ?? null)),
  }
}

export function seriesScope(state: SeriesState, mutations: number, undated: number) {
  return {
    text: `${state.keys.length} mutation(s) of ${formatInt(mutations)} with dated values; `
      + `${state.sites ? `${state.sites.size} selected site(s)` : 'all their sites'}` + (state.start || state.end ? '; chosen dates' : '')
      + (undated ? `. ${undated} value(s) without a collection date are not drawn.` : '.'),
    partial: Boolean(state.sites) || Boolean(state.start || state.end),
  }
}
