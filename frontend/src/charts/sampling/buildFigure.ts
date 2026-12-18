// Sampling dates and sites: one row per site, a point per dated sample at its actual collection date. Individual
// sequences sit a little above the site's line (+0.15), pooled samples a little below (-0.15); a sample excluded by
// quality control is an open marker. A sample without a date is not drawn (it is in the data table).
import { hoverLines, plotText } from '../plotText'
import { axis, baseLayout, edge, type ChartTheme } from '../theme'
import type { Cell, ChartMeta, Figure, SamplingColumn } from '../types'

export const NO_SITE = '(no location)'
const TYPES: [string, string, number, number][] = [  // [sample type, marker, offset, colour index]
  ['Individual sequence', 'triangle-up', 0.15, 2], ['Pooled sample', 'circle', -0.15, 0]]

export type SampleRow = Partial<Record<SamplingColumn, Cell>> & { Site: string }
export type SamplingState = { sites: Set<string> | null; start: string | null; end: string | null; selected: Cell | null }
export const START: SamplingState = { sites: null, start: null, end: null, selected: null }

/** The rows of the chart file, each with its site (or "(no location)"). */
export function sampleRows(rows: Partial<Record<SamplingColumn, Cell>>[]): SampleRow[] {
  return rows.map((row) => ({ ...row, Site: String(row.Location_Name || NO_SITE) }))
}

/** The sites of the dated samples, by name, "(no location)" last. */
export function siteOrder(dated: SampleRow[]): string[] {
  return [...new Set(dated.map((row) => row.Site))]
    .sort((a, b) => Number(a === NO_SITE) - Number(b === NO_SITE) || a.localeCompare(b))
}

const inRange = (date: Cell | undefined, start: string | null, end: string | null) => {
  if (!date) return !start && !end
  return (!start || String(date) >= start) && (!end || String(date) <= end)
}

/** The dated samples the filters leave. */
export function visibleRows(dated: SampleRow[], state: SamplingState): SampleRow[] {
  return dated.filter((row) => (!state.sites || state.sites.has(row.Site)) && inRange(row.Collection_Date, state.start, state.end))
}

const included = (row: SampleRow) => (row.Analysis_Included === false ? 'No (excluded by QC)' : 'Yes')

export function buildFigure(dated: SampleRow[], sites: string[], state: SamplingState, meta: ChartMeta, theme: ChartTheme) {
  const shown = visibleRows(dated, state)
  const shownSites = sites.filter((site) => shown.some((row) => row.Site === site))
  const position = new Map(shownSites.map((site, index) => [site, index]))
  const data: Figure['data'] = []
  for (const [type, symbol, offset, colorIndex] of TYPES) {
    for (const kept of [true, false]) {
      const group = shown.filter((row) => row.Sample_Type === type && (row.Analysis_Included !== false) === kept)
      if (!group.length) continue
      const color = meta.categorical[colorIndex]
      data.push({ type: 'scatter', mode: 'markers', name: `${type}${kept ? '' : ' (excluded by QC)'}`,
                  x: group.map((row) => row.Collection_Date as string), y: group.map((row) => position.get(row.Site)! + offset),
                  customdata: group.map((row) => row.Sample_ID as string), hovertemplate: '%{text}<extra></extra>',
                  text: group.map((row) => hoverLines(`Sample ${row.Sample_ID}`, [
                    ['Type', row.Sample_Type], ['Site', row.Site], ['Collection date', row.Collection_Date],
                    ['Date as supplied', row.Collection_Date_Original], ['Date precision', row.Collection_Date_Status],
                    ['Location precision', row.Geographic_Precision], ['Included in the analysis', included(row)]])),
                  marker: { symbol: kept ? symbol : `${symbol}-open`, size: shown.length > 400 ? 8 : 10, color,
                            line: kept ? edge(theme) : { color, width: 1.6 } } })
    }
  }
  const chosen = shown.filter((row) => row.Sample_ID === state.selected)
  if (chosen.length) {
    data.push({ type: 'scatter', mode: 'markers', name: 'Selected', showlegend: false, hoverinfo: 'skip',
                x: chosen.map((row) => row.Collection_Date as string),
                y: chosen.map((row) => position.get(row.Site)! + (row.Sample_Type === 'Individual sequence' ? 0.15 : -0.15)),
                marker: { symbol: 'circle-open', size: 20, color: theme.select, line: { width: 3 } } })
  }
  const figure: Figure = {
    data,
    layout: baseLayout(theme, {
      height: Math.max(260, shownSites.length * 28 + 130), margin: { l: 10, r: 16, t: 10, b: 60 },
      xaxis: axis(theme, 'Collection date', { type: 'date',
        range: state.start || state.end ? [state.start || undefined, state.end || undefined] : undefined }),
      yaxis: axis(theme, '', { tickmode: 'array', tickvals: shownSites.map((_, index) => index),
                               ticktext: shownSites.map(plotText), autorange: 'reversed', zeroline: false }),
    }),
  }
  return { figure, shown, shownSites }
}

// As the old panel wrote it: nothing for a missing value (the "Not recorded" words are given where they apply).
const asText = (value: Cell | undefined) => (value === null || value === undefined || value === false ? '' : String(value))

/** The selection panel's facts about one sample. */
export function sampleFacts(row: SampleRow): [string, string][] {
  return [['Type', asText(row.Sample_Type)], ['Site', row.Site],
          ['Collection date', String(row.Collection_Date || 'Not recorded')],
          ['Date as supplied', String(row.Collection_Date_Original || 'Not recorded')],
          ['Date precision', String(row.Collection_Date_Status || 'Not recorded')],
          ['Location precision', String(row.Geographic_Precision || 'Not recorded')],
          ['Included in the analysis', included(row)]]
}
