// Mutation frequencies over time: observed values only (no model, no p-value). One line per mutation and site at
// the actual collection dates; line style tells mutations apart, colour and marker tell sites apart. The bars are
// the server's 95% Wilson read-sampling intervals and, where technical replicates exist, its calibrated
// beta-binomial intervals: drawn as sent, never computed here. A value that is not known is a grey cross below 0,
// never a point at 0.
import { formatFraction, formatInt, hoverLines, isNum, plotText, shortMutation } from '../plotText'
import { axis, baseLayout, percentTicks, type ChartTheme } from '../theme'
import type { Cell, Figure, SeriesEntry, SeriesPointColumn } from '../types'

export const MAX_MUTATIONS = 4
export const DASHES = ['solid', 'dash', 'dot', 'dashdot']
const DETECTED = 'Detected'

export type SeriesState = { keys: string[]; sites: Set<Cell> | null; start: string | null; end: string | null; showUnc: boolean }
export type SeriesRow = Partial<Record<SeriesPointColumn | 'Variant_Key' | 'Observation' | 'Status', Cell>>
type SiteStyle = (site: string) => { color: string; symbol: string }

export const inRange = (date: Cell | undefined, start: string | null, end: string | null) => {
  if (!date) return !start && !end
  return (!start || String(date) >= start) && (!end || String(date) <= end)
}

/** The sites where these mutations have dated values, by name. */
export function sitesFor(series: { Variant_Key: Cell; Location_Name: Cell }[], keys: string[]): Cell[] {
  return [...new Set(series.filter((row) => keys.includes(String(row.Variant_Key))).map((row) => row.Location_Name))]
    .sort((a, b) => String(a).localeCompare(String(b)))
}

const rowsOfColumns = (columns: Partial<Record<string, Cell[]>>): SeriesRow[] => {
  const names = Object.keys(columns)
  const length = names.length ? columns[names[0]]!.length : 0
  return Array.from({ length }, (_, index) => Object.fromEntries(names.map((name) => [name, columns[name]![index]])))
}

/** `entries` are the chosen mutations' values, in the order of `state.keys`. */
export function buildFigure(entries: SeriesEntry[], series: { Variant_Key: Cell; Location_Name: Cell }[], state: SeriesState,
                            siteStyle: SiteStyle, theme: ChartTheme) {
  const traces: (Figure['data'][number] & { unknown?: true })[] = []
  const tops: (number | null)[] = []
  const shownRows: SeriesRow[] = []
  let undated = 0
  const visibleSite = (site: Cell | undefined) => !state.sites || state.sites.has(site ?? null)
  entries.forEach((entry, position) => {
    const key = state.keys[position]
    const points = rowsOfColumns(entry.points)
    undated += points.filter((row) => !row.Collection_Date).length
    const unknown = rowsOfColumns(entry.unknown).filter((row) => visibleSite(row.Location_Name) && inRange(row.Collection_Date, state.start, state.end))
    for (const site of sitesFor(series, [key]).filter(visibleSite)) {
      const style = siteStyle(site as string)
      const rows = points.filter((row) => row.Location_Name === site && row.Collection_Date
        && inRange(row.Collection_Date, state.start, state.end))
        .sort((a, b) => String(a.Collection_Date).localeCompare(String(b.Collection_Date)))
      if (!rows.length) continue
      // A missing frequency is not drawn (null), never put at 0; the server sends those as `unknown`.
      const vaf = (row: SeriesRow) => (isNum(row.VAF) ? row.VAF * 100 : null)
      shownRows.push(...rows.map((row) => ({ ...row, Variant_Key: key, Observation: row.State })))
      tops.push(...rows.flatMap((row) => [vaf(row), isNum(row.Wilson_Upper) ? row.Wilson_Upper * 100 : null,
        state.showUnc && isNum(row.BetaBinomial_Upper) ? row.BetaBinomial_Upper * 100 : null]))
      const name = `${shortMutation(key)} · ${plotText(site)}`  // the uploaded site name is escaped for Plotly
      if (state.showUnc && rows.some((row) => isNum(row.BetaBinomial_Lower))) {
        traces.push({ type: 'scatter', mode: 'markers', name: `${name}: calibrated interval`, showlegend: false, hoverinfo: 'skip',
                      x: rows.map((row) => row.Collection_Date as string), y: rows.map(vaf), marker: { size: 1, color: style.color },
                      error_y: { type: 'data', symmetric: false, color: style.color, thickness: 7, width: 0, opacity: 0.25,
                                 array: rows.map((row) => (isNum(row.BetaBinomial_Upper) ? (row.BetaBinomial_Upper - (row.VAF as number)) * 100 : NaN)),
                                 arrayminus: rows.map((row) => (isNum(row.BetaBinomial_Lower) ? ((row.VAF as number) - row.BetaBinomial_Lower) * 100 : NaN)) } } as Figure['data'][number])
      }
      traces.push({
        type: 'scatter', mode: 'lines+markers', name, x: rows.map((row) => row.Collection_Date as string), y: rows.map(vaf),
        line: { color: style.color, width: 2, dash: DASHES[position] as 'solid' },
        // Detected: filled in the site's colour with the muted edge; otherwise open (the paper shows through) with
        // the site's colour as its edge.
        marker: { symbol: style.symbol, size: 9, color: rows.map((row) => (row.State === DETECTED ? style.color : theme.paper)),
                  line: { color: rows.map((row) => (row.State === DETECTED ? theme.muted : style.color)) as unknown as string,
                          width: rows.map((row) => (row.State === DETECTED ? 1 : 1.5)) as unknown as number } },
        error_y: { type: 'data', symmetric: false, visible: state.showUnc, color: style.color, thickness: 1.3, width: 0,
                   array: rows.map((row) => (isNum(row.Wilson_Upper) ? (row.Wilson_Upper - (row.VAF as number)) * 100 : NaN)),
                   arrayminus: rows.map((row) => (isNum(row.Wilson_Lower) ? ((row.VAF as number) - row.Wilson_Lower) * 100 : NaN)) },
        hovertemplate: '%{text}<extra></extra>',
        text: rows.map((row) => hoverLines(`${row.Sample_ID}: ${shortMutation(key)}`, [
          ['Site', site], ['Date', row.Collection_Date], ['Observed frequency', formatFraction(row.VAF)],
          ['Read depth', `${formatInt(row.Total_Depth)} (${isNum(row.Alt_Read_Count) ? formatInt(row.Alt_Read_Count) : '?'} alternative reads)`],
          ['95% read-sampling interval', isNum(row.Wilson_Lower) ? `${formatFraction(row.Wilson_Lower)} to ${formatFraction(row.Wilson_Upper)}` : 'Not available'],
          ['Interval', row.Interval_Status],
          ['Calibrated beta-binomial interval', isNum(row.BetaBinomial_Lower) ? `${formatFraction(row.BetaBinomial_Lower)} to ${formatFraction(row.BetaBinomial_Upper)}` : ''],
          ['Observation', row.State]])),
      } as Figure['data'][number])
    }
    if (unknown.length) {
      traces.push({ type: 'scatter', mode: 'markers', name: `${shortMutation(key)}: frequency unknown`, x: unknown.map((row) => row.Collection_Date as string),
                    y: [], unknown: true, marker: { symbol: 'x', size: 8, color: theme.unknown },
                    hovertemplate: '%{text}<extra></extra>',
                    text: unknown.map((row) => hoverLines(`Frequency unknown: ${row.Sample_ID || 'sample'}`, [
                      ['Mutation', shortMutation(key)], ['Site', row.Location_Name], ['Date', row.Collection_Date],
                      ['Status', row.Status], ['Note', 'No known value; not treated as 0']])) })
      shownRows.push(...unknown.map((row) => ({ ...row, Variant_Key: key, VAF: null, Observation: `Frequency unknown (${row.Status})` })))
    }
  })
  const finite = tops.filter(isNum)
  const top = Math.min(100, Math.max(5, finite.length ? Math.max(...finite) * 1.15 : 5))
  // The unknown values sit below 0 (8% of the axis), where no value can be: they are never drawn at 0.
  for (const trace of traces) {
    if (trace.unknown) { trace.y = (trace.x as string[]).map(() => -0.08 * top); delete trace.unknown }
  }
  const figure: Figure = {
    data: traces,
    layout: baseLayout(theme, {
      height: 430,
      xaxis: axis(theme, 'Collection date', { type: 'date' }),
      yaxis: axis(theme, 'Observed frequency (VAF, %)', { range: [-0.14 * top, top], ...percentTicks(top) }),
      shapes: [{ type: 'line', xref: 'paper', x0: 0, x1: 1, y0: 0, y1: 0, line: { color: theme.muted, width: 1 } }],
    }),
  }
  return { figure, shownRows, undated, empty: !traces.length }
}
