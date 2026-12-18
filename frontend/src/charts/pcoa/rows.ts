// What the PCoA chart displays, as rows for its data table and CSV (every sample with all stored axes), the method
// note above the chart and the sentence over the plot.
import { formatNumber } from '../plotText'
import type { ChartView, Pcoa } from '../types'
import { share, type PcoaState, type Sample } from './buildFigure'

export function pcoaView(data: Pcoa, samples: Sample[], state: PcoaState): ChartView {
  return {
    title: 'Population structure PCoA',
    notes: [data.method + (data.exploratory ? ' (exploratory)' : ''), `Displayed axes: ${state.x + 1} and ${state.y + 1}`,
            `Explained (share of positive eigenvalues): ${data.explained.map((_, index) => `axis ${index + 1} ${share(data, index)}%`).join(', ')}`],
    header: ['Sample_ID', 'Location_Name', 'Collection_Date', ...data.axes.map((_, index) => `PCoA_${index + 1}`)],
    rows: samples.map((sample) => [sample.id, sample.site, sample.date, ...data.axes.map((values) => values[sample.position])]),
  }
}

export function methodNote(data: Pcoa): string {
  return `${data.method}${data.exploratory ? " — exploratory, not the paper's Yue-Clayton PCoA." : '.'} Axes use positive eigenvalues only`
    + (data.negative_eigenvalues ? `; ${data.negative_eigenvalues} negative eigenvalue(s) were reported, not corrected.` : '.')
    + ' Distances describe similarity of frequency profiles; they do not show transmission or clusters.'
}

export function pcoaScope(data: Pcoa, samples: Sample[], state: PcoaState) {
  return { text: `${samples.length} samples; axes ${state.x + 1} and ${state.y + 1} of the ${data.axes.length} stored. Open markers: no collection date.`,
           partial: false }
}

/** The selection panel's facts about one sample: its site, date and every stored axis. */
export function sampleFacts(data: Pcoa, sample: Sample): [string, string][] {
  return [['Site', sample.site], ['Collection date', String(sample.date || 'Not recorded')],
          ...data.axes.map((values, index): [string, string] => [`Axis ${index + 1}`, formatNumber(values[sample.position], 4)])]
}
