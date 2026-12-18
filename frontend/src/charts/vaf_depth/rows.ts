// What the depth and uncertainty chart displays, as rows for its data table and CSV (the observations selected
// with the box-select tool or a click, otherwise all in the depth range), and the sentence over the plot.
import { formatInt, shortMutation } from '../plotText'
import type { ChartView } from '../types'
import type { DepthRow, VafDepthState } from './buildFigure'

const HEADER = ['Sample_ID', 'Variant_Key', 'Location_Name', 'Collection_Date', 'Total_Depth', 'Alt_Read_Count', 'VAF',
                'Wilson_Lower', 'Wilson_Upper', 'Interval_Width', 'Alt_Count_Source', 'Count_Reconstruction', 'Interval_Status'] as const

export function vafDepthView(state: VafDepthState, chosen: DepthRow[] | null, visible: DepthRow[]): ChartView {
  const list = chosen && chosen.length ? chosen : visible
  return {
    title: 'Sequencing depth and frequency uncertainty',
    notes: [chosen && chosen.length ? `Selected observations: ${chosen.length}` : 'All observations in the depth range',
            `Depth: ${state.from || 'lowest'} to ${state.to || 'highest'}`],
    header: [...HEADER],
    rows: list.map((row) => HEADER.map((name) => row[name] ?? null)),
  }
}

export function vafDepthScope(state: VafDepthState, shown: number, all: number, marked: number) {
  return {
    text: `${formatInt(shown)} of ${formatInt(all)} observations with a read-sampling interval`
      + (state.sample ? `; sample ${state.sample} highlighted (${marked})` : '')
      + (state.mutation ? `; ${shortMutation(state.mutation)} highlighted (${marked})` : '') + '.',
    partial: shown < all,
  }
}
