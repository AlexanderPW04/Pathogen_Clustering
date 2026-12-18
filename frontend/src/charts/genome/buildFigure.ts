// Variants along the reference genome: one point per variant position and alternative base, at the number of pooled
// samples reporting it (filled circles, the server's colour for the base) and of individual sequences carrying it
// (open diamonds); a ring where pooled samples report more than one alternative base; the annotated regions as grey
// bands under the position axis. Above 300 points the pooled markers get smaller (crowding).
import { formatFraction, formatInt, hoverLines, isNum, plotText, shortMutation } from '../plotText'
import { axis, baseLayout, edge, type ChartTheme } from '../theme'
import type { Cell, Figure, GenomeColumn, GenomePositions } from '../types'

export type GenomeRow = Record<GenomeColumn, Cell>
export type GenomeState = {
  bases: Set<string>; pooled: boolean; individual: boolean; from: number | null; to: number | null; selected: Cell
}
export const startState = (bases: string[]): GenomeState =>
  ({ bases: new Set(bases), pooled: true, individual: true, from: null, to: null, selected: null })

// Counts as the old chart compared them: a missing count is not above 0.
const count = (value: Cell) => value as number

/** The alternative bases, by name. */
export const baseList = (rows: GenomeRow[]) => [...new Set(rows.map((row) => String(row.Alt)))].sort()

/** The first and last position to show: the variants and the ends of the annotated regions. */
export function extentOf(rows: GenomeRow[], data: GenomePositions): [number, number] {
  return [Math.min(...rows.map((row) => count(row.Position))),
          Math.max(...rows.map((row) => count(row.Position)), ...data.bands.map((band) => band[2]))]
}

/** "Position:Ref>Alt (protein change)". */
export function variantLabel(row: GenomeRow): string {
  const change = row.Amino_Acid_Changes || row.Published_Amino_Acid_Change
  return `${shortMutation(row.Variant_Key)}${change ? ` (${change})` : ''}`
}

export function visibleRows(rows: GenomeRow[], state: GenomeState): GenomeRow[] {
  return rows.filter((row) => state.bases.has(String(row.Alt)) && (!state.from || count(row.Position) >= state.from)
    && (!state.to || count(row.Position) <= state.to)
    && ((state.pooled && count(row.Pooled_Samples) > 0) || (state.individual && count(row.Individual_Carriers) > 0)))
}

function hover(row: GenomeRow): string {
  return hoverLines(variantLabel(row), [
    ['Position', formatInt(row.Position)], ['Reference > alternative', `${row.Ref} > ${row.Alt}`],
    ['Pooled samples reporting', formatInt(row.Pooled_Samples)],
    ['Individual sequences carrying', row.Individual_Carriers ? formatInt(row.Individual_Carriers) : '0'],
    ['Gene or region', row.Genes || row.Gene_Or_Annotation], ['Protein change', row.Amino_Acid_Changes || row.Published_Amino_Acid_Change],
    ['Consequence', row.Consequence_Category],
    ['Median reported frequency', isNum(row.Median_Reported_Frequency) ? formatFraction(row.Median_Reported_Frequency) : ''],
    ['More than one pooled alternative base here', row.Multiple_Alt_At_Position ? 'Yes' : ''],
    ['Published novelty flag', row.Published_Novelty], ['Changes over time', row.Time_Course ? 'Modeled: click to open' : '']])
}

export function buildFigure(data: GenomePositions, rows: GenomeRow[], bases: string[], extent: [number, number],
                            state: GenomeState, theme: ChartTheme) {
  const shown = visibleRows(rows, state)
  const traces: Figure['data'] = []
  const crowded = shown.length > 300
  for (const base of bases) {
    const color = data.base_colors[base] || theme.ink
    const pooled = state.pooled ? shown.filter((row) => row.Alt === base && count(row.Pooled_Samples) > 0) : []
    const carriers = state.individual ? shown.filter((row) => row.Alt === base && count(row.Individual_Carriers) > 0) : []
    if (pooled.length) {
      traces.push({ type: 'scatter', mode: 'markers', name: `Alternative base ${base} (pooled)`, legendgroup: base,
                    x: pooled.map((row) => count(row.Position)), y: pooled.map((row) => count(row.Pooled_Samples)),
                    customdata: pooled.map((row) => row.Variant_Key as string), hovertemplate: '%{text}<extra></extra>',
                    text: pooled.map(hover),
                    marker: { color, size: crowded ? 8 : 9, opacity: crowded ? 0.8 : 1, line: edge(theme) } })
    }
    if (carriers.length) {
      traces.push({ type: 'scatter', mode: 'markers', name: `Alternative base ${base} (individual)`, legendgroup: base,
                    x: carriers.map((row) => count(row.Position)), y: carriers.map((row) => count(row.Individual_Carriers)),
                    customdata: carriers.map((row) => row.Variant_Key as string), hovertemplate: '%{text}<extra></extra>',
                    text: carriers.map(hover), marker: { symbol: 'diamond-open', color, size: 10, line: { width: 2 } } })
    }
  }
  const multiple = state.pooled ? shown.filter((row) => row.Multiple_Alt_At_Position && count(row.Pooled_Samples) > 0) : []
  if (multiple.length) {
    traces.push({ type: 'scatter', mode: 'markers', name: 'More than one pooled alternative base', hoverinfo: 'skip',
                  x: multiple.map((row) => count(row.Position)), y: multiple.map((row) => count(row.Pooled_Samples)),
                  marker: { symbol: 'circle-open', size: crowded ? 11 : 16, color: theme.ink, line: { width: 1 } } })
  }
  const chosen = state.selected ? shown.filter((row) => row.Variant_Key === state.selected) : []
  if (chosen.length) {
    traces.push({ type: 'scatter', mode: 'markers', name: 'Selected', hoverinfo: 'skip', showlegend: false,
                  x: chosen.map((row) => count(row.Position)),
                  y: chosen.map((row) => Math.max(count(row.Pooled_Samples), count(row.Individual_Carriers))),
                  marker: { symbol: 'circle-open', size: 22, color: theme.select, line: { width: 3 } } })
  }
  const top = Math.max(1, ...shown.map((row) => Math.max(count(row.Pooled_Samples), count(row.Individual_Carriers))))
  const span = (state.to || extent[1]) - (state.from || extent[0])
  const padding = 0.03 * Math.max(1, extent[1] - extent[0])
  const fills = [theme.band1, theme.band2]
  data.bands.forEach((band, position) => {
    traces.push({ type: 'bar', orientation: 'h', base: [band[1]], x: [band[2] - band[1]], y: [0], yaxis: 'y2',
                  width: 0.8, marker: { color: fills[position % 2] }, showlegend: false,
                  text: [band[2] - band[1] >= 0.04 * span ? plotText(band[0]) : ''], textposition: 'inside', insidetextanchor: 'middle', textangle: 0,
                  textfont: { size: 12, color: theme.ink }, hovertemplate: `${plotText(band[0])}: ${formatInt(band[1])}–${formatInt(band[2])}<extra></extra>` } as Figure['data'][number])
  })
  const figure: Figure = {
    data: traces,
    layout: baseLayout(theme, {
      height: 460, barmode: 'overlay', showlegend: true,
      // A band name that does not fit at 10 px is left out (its hover still names it), not shrunk or turned.
      ...({ uniformtext: { mode: 'hide', minsize: 10 } } as object),  // (not in the Plotly types, in Plotly 2.35)
      xaxis: axis(theme, 'Reference position (1-based)', { range: [state.from ?? extent[0] - padding, state.to ?? extent[1] + padding],
                                                           tickformat: ',d' }),
      // The region bands sit under the position axis: the gap between them holds the tick labels and the axis title.
      yaxis: axis(theme, 'Samples with the variant', { domain: data.bands.length ? [0.27, 1] : [0, 1], range: [0, top * 1.08],
                                                       tickformat: ',d', ...(top <= 10 ? { dtick: 1 } : {}) }),
      yaxis2: { domain: [0, 0.1], visible: false, range: [-0.6, 0.6], fixedrange: true },
    }),
  }
  return { figure, shown }
}

/** The selection panel's facts about one variant ("Not annotated", "Not available" where nothing is known). */
export function variantFacts(row: GenomeRow): [string, string][] {
  return [['Position', formatInt(row.Position)], ['Reference > alternative', `${row.Ref} > ${row.Alt}`],
          ['Pooled samples reporting', formatInt(row.Pooled_Samples)], ['Individual sequences carrying', formatInt(row.Individual_Carriers || 0)],
          ['Gene or region', String(row.Genes || row.Gene_Or_Annotation || 'Not annotated')],
          ['Protein change', String(row.Amino_Acid_Changes || row.Published_Amino_Acid_Change || 'Not available')],
          ['Changes over time', row.Time_Course ? 'Modeled' : 'Not modeled (no repeated observations)']]
}
