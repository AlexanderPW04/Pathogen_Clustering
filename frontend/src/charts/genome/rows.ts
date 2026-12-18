// What the genome chart displays, as rows for its data table and CSV (the variant positions the filters leave), and
// the sentence over the plot.
import { formatInt } from '../plotText'
import type { ChartView } from '../types'
import type { GenomeRow, GenomeState } from './buildFigure'

const HEADER = ['Variant_Key', 'Position', 'Ref', 'Alt', 'Pooled_Samples', 'Individual_Carriers', 'Genes', 'Gene_Or_Annotation',
                'Amino_Acid_Changes', 'Published_Amino_Acid_Change', 'Median_Reported_Frequency', 'Multiple_Alt_At_Position'] as const

export function genomeView(state: GenomeState, visible: GenomeRow[]): ChartView {
  return {
    title: 'Variants along the reference genome',
    notes: [`Positions: ${state.from || 'start'} to ${state.to || 'end'}`, `Alternative bases: ${[...state.bases].join(', ')}`,
            `Sources: ${[state.pooled && 'pooled samples', state.individual && 'individual sequences'].filter(Boolean).join(', ')}`],
    header: [...HEADER],
    rows: visible.map((row) => HEADER.map((name) => row[name] ?? null)),
  }
}

export function genomeScope(state: GenomeState, shown: number, all: number, extent: [number, number]) {
  return {
    text: `${formatInt(shown)} of ${formatInt(all)} variant positions shown`
      + (state.from || state.to ? ` (positions ${formatInt(state.from || extent[0])}–${formatInt(state.to || extent[1])})` : '') + '.',
    partial: shown < all,
  }
}
