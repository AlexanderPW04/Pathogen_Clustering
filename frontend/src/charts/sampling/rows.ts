// What the sampling timeline displays, as rows for its data table and CSV (the dated samples the filters leave,
// with the columns of the chart file), and the sentence over the plot.
import type { ChartView } from '../types'
import type { SampleRow, SamplingState } from './buildFigure'

const HEADER = ['Sample_ID', 'Sample_Type', 'Location_Name', 'Collection_Date', 'Collection_Date_Original',
                'Collection_Date_Status', 'Geographic_Precision', 'Analysis_Included'] as const

export function samplingView(state: SamplingState, visible: SampleRow[]): ChartView {
  return {
    title: 'Sampling dates and sites',
    notes: [`Sites: ${state.sites ? [...state.sites].join('; ') : 'all'}`, `Dates: ${state.start || 'first'} to ${state.end || 'last'}`],
    header: [...HEADER],
    rows: visible.map((row) => HEADER.map((name) => row[name] ?? null)),
  }
}

export function samplingScope(shown: number, dated: number, sites: number) {
  return { text: `${shown} of ${dated} dated sample(s) shown across ${sites} site(s).`, partial: shown < dated }
}
