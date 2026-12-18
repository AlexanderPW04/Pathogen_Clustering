// Downloads made in the browser from what a chart shows now: the current chart as PNG or SVG with the active
// filters written under it, and the displayed data as CSV. Nothing is sent to the server.
// A picture is always in the light theme (rulings F9), whatever the page shows: the chart is drawn again from the
// same state with LIGHT, off the page, and only the present view (axis ranges, box selection, series hidden in
// the legend) is taken from the plot on the page. The page's theme and the saved choice are not touched.
// Plotly makes the PNG from its SVG through an image, which cannot load the page's font files: a picture's text
// is in the first face of the list the computer has itself (see frontend/README.md, "The interactive charts").
import { plotText } from './plotText'
import { LIGHT } from './theme'
import type { Cell, Figure } from './types'
import type { PlotElement } from './Plot'

/** A file name from a title. A chart of a run of simulated records is named SIMULATED_..., like the run's other
 *  downloads (the server marks those charts with data-simulated). */
export function safeName(text: string): string {
  const prefix = document.querySelector('.ichart[data-simulated]') ? 'SIMULATED_' : ''
  return prefix + (String(text).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 60) || 'chart')
}

function wrap(text: string, width = 150): string[] {
  const lines: string[] = []
  let line = ''
  for (const word of String(text).split(' ')) {
    if ((line + ' ' + word).trim().length > width) { lines.push(line.trim()); line = word } else line += ' ' + word
  }
  if (line.trim()) lines.push(line.trim())
  return lines
}

function save(href: string, name: string): HTMLAnchorElement {
  const anchor = document.createElement('a')
  anchor.href = href
  anchor.download = name
  document.body.append(anchor)
  anchor.click()
  return anchor
}

type Live = Record<string, { range?: unknown[] } | undefined>
type Trace = Record<string, unknown>
type ExportLayout = { legend?: object; margin?: { b?: number }; height?: number; width?: number; annotations?: object[]; [key: string]: unknown }

/** The light figure with the present view of the plot on the page: its axis ranges, a box selection and the series
 *  hidden through the legend. */
export function exportFigure(plot: Pick<PlotElement, 'data' | 'layout'>, light: Figure): { data: Trace[]; layout: ExportLayout } {
  const layout = JSON.parse(JSON.stringify(light.layout)) as ExportLayout
  const live = (plot.layout || {}) as unknown as Live
  for (const key of ['xaxis', 'yaxis', 'xaxis2', 'yaxis2']) {
    const range = live[key]?.range
    if (Array.isArray(range)) layout[key] = { ...(layout[key] as object), range: [...range], autorange: false }
  }
  const data = (JSON.parse(JSON.stringify(light.data)) as Trace[]).map((trace, index) => {
    const shown = (plot.data?.[index] || {}) as Trace
    for (const key of ['selectedpoints', 'visible']) if (shown[key] !== undefined) trace[key] = shown[key]
    return trace
  })
  return { data, layout }
}

/** The chart as it is drawn now (its present zoom), in the light theme, with the legend above and the title and
 *  notes underneath. */
export async function exportImage(plot: PlotElement, light: Figure, format: 'png' | 'svg', title: string, notes: string[]): Promise<void> {
  const Plotly = window.Plotly!
  const width = Math.max(plot.clientWidth || 900, 900)
  const height = Math.max(plot.clientHeight || 420, 360)
  const lines = [title, ...notes.flatMap((note) => wrap(note))]
  const footer = lines.length * 16 + 24
  const { data, layout } = exportFigure(plot, light)
  const bottom = plot._fullLayout?.margin?.b || layout.margin?.b || 60
  layout.legend = { ...(layout.legend || {}), orientation: 'h', x: 0, xanchor: 'left', y: 1.02, yanchor: 'bottom' }
  layout.margin = { ...(layout.margin || {}), b: bottom + footer }
  layout.height = height + footer
  layout.width = width
  layout.annotations = [...(layout.annotations || []), {
    xref: 'paper', yref: 'paper', x: 0, y: 0, yshift: -bottom, xanchor: 'left', yanchor: 'top',
    align: 'left', showarrow: false, font: { size: 12, color: LIGHT.muted }, text: lines.map(plotText).join('<br>'),
  }]
  // A figure (not the plot's element) is drawn by Plotly in an element of its own, off the page, removed after.
  const url = await Plotly.toImage({ data, layout } as never, { format, width, height: layout.height, scale: 2 })
  save(url, `${safeName(title)}.${format}`).remove()
}

/** Spreadsheets must not read uploaded text as a formula (the same rule as genomics/spreadsheet_safety.py). */
export function csvCell(value: Cell | undefined): string {
  if (value === null || value === undefined) return ''
  let text = String(value)
  if (typeof value === 'string' && text) {
    const first = text[0]
    if ('=@\t\r'.includes(first) || ('+-'.includes(first) && text.length > 1 && Number.isNaN(Number(text)))) {
      text = "'" + text
    }
  }
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

/** The CSV text: the notes as "# ..." lines, the header, the rows; CRLF line ends. */
export function csvText(notes: string[], header: string[], rows: (Cell | undefined)[][]): string {
  const lines = notes.map((note) => csvCell(`# ${note}`))
  lines.push(header.map(csvCell).join(','))
  for (const row of rows) lines.push(row.map(csvCell).join(','))
  return lines.join('\r\n') + '\r\n'
}

export function downloadCSV(title: string, notes: string[], header: string[], rows: (Cell | undefined)[][]): void {
  const blob = new Blob([csvText(notes, header, rows)], { type: 'text/csv;charset=utf-8' })
  const anchor = save(URL.createObjectURL(blob), `${safeName(title)}_displayed_data.csv`)
  setTimeout(() => { URL.revokeObjectURL(anchor.href); anchor.remove() }, 2000)
}
