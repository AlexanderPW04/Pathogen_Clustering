// Population structure (PCoA): the samples on two of the axes Python already calculated, coloured by site or by
// collection date. Nothing is computed here but the display of the stored share of each axis (x 100, one decimal).
import { formatNumber, hoverLines, plotText } from '../plotText'
import { axis, baseLayout, edge, siteStyles, type ChartTheme } from '../theme'
import type { Cell, ChartMeta, Figure, Pcoa } from '../types'

export type Sample = { id: Cell; site: string; date: Cell; position: number }
export type PcoaState = { x: number; y: number; color: string; selected: Sample | null }

// The PCoA colour scale for collection dates (fixed, the same in every theme).
const DATE_SCALE: [number, string][] = [[0, '#cde2fb'], [0.5, '#3987e5'], [1, '#0d366b']]

/** A result whose PCoA kept no axis (no positive eigenvalue) has nothing to draw: the chart says so and the static
 *  chart stays (ruling F20). Nothing is invented in its place. */
export const NO_AXES = 'The interactive chart is not available: no PCoA axis has a positive eigenvalue for this '
  + 'result, so there are no axes to draw. The static chart below shows the stored result.'

export function pcoaSamples(data: Pcoa): Sample[] {
  return data.samples.Sample_ID.map((id, position) => ({ id, site: String(data.samples.Location_Name[position] || '(no site)'),
                                                          date: data.samples.Collection_Date[position], position }))
}

export const startState = (data: Pcoa): PcoaState => ({ x: 0, y: Math.min(1, data.axes.length - 1), color: 'site', selected: null })
export const share = (data: Pcoa, index: number) => (data.explained[index] * 100).toFixed(1)
const axisName = (data: Pcoa, index: number) => `PCoA axis ${index + 1} (${share(data, index)}% of positive eigenvalues)`

export function buildFigure(data: Pcoa, samples: Sample[], state: PcoaState, meta: ChartMeta, theme: ChartTheme): Figure {
  const siteStyle = siteStyles(meta, theme)
  const hover = (sample: Sample) => hoverLines(`Sample ${sample.id}`, [['Site', sample.site], ['Collection date', sample.date || 'Not recorded'],
    [`Axis ${state.x + 1}`, formatNumber(data.axes[state.x][sample.position], 4)],
    [`Axis ${state.y + 1}`, formatNumber(data.axes[state.y][sample.position], 4)]])
  const point = (list: Sample[]) => ({ x: list.map((sample) => data.axes[state.x][sample.position]),
                                       y: list.map((sample) => data.axes[state.y][sample.position]),
                                       customdata: list.map((sample) => sample.position), text: list.map(hover),
                                       hovertemplate: '%{text}<extra></extra>', type: 'scatter' as const, mode: 'markers' as const })
  const traces: Figure['data'] = []
  if (state.color === 'site') {
    for (const site of [...new Set(samples.map((sample) => sample.site))].sort()) {
      const style = siteStyle(site)
      const group = samples.filter((sample) => sample.site === site)
      traces.push({ ...point(group), name: plotText(site),
                    marker: { size: 11, symbol: group.map((sample) => (sample.date ? style.symbol : `${style.symbol}-open`)),
                              color: style.color, line: edge(theme) } })
    }
  } else {
    const dated = samples.filter((sample) => sample.date)
    const times = dated.map((sample) => Date.parse(String(sample.date)))
    const ticks = times.length ? [0, 1, 2, 3].map((step) => Math.min(...times) + (step * (Math.max(...times) - Math.min(...times))) / 3) : []
    traces.push({ ...point(dated), name: 'Dated samples', showlegend: false,
                  marker: { size: 11, color: times, colorscale: DATE_SCALE, line: edge(theme),
                            colorbar: { title: { text: 'Collection date', side: 'right' }, tickmode: 'array', tickvals: ticks,
                                        ticktext: ticks.map((value) => new Date(value).toISOString().slice(0, 10)), thickness: 12 } } })
    const undated = samples.filter((sample) => !sample.date)
    if (undated.length) traces.push({ ...point(undated), name: 'No collection date', marker: { size: 11, symbol: 'circle-open', color: theme.muted } })
  }
  if (state.selected) {
    traces.push({ ...point([state.selected]), name: 'Selected', showlegend: false, hoverinfo: 'skip', hovertemplate: undefined,
                  marker: { size: 22, symbol: 'circle-open', color: theme.highlight, line: { width: 3 } } })
  }
  return { data: traces, layout: baseLayout(theme, { height: 460, xaxis: axis(theme, axisName(data, state.x)),
                                                     yaxis: axis(theme, axisName(data, state.y)) }) }
}
