// Changes over time: the estimated change per mutation and one mutation's time course, as two linked figures.
// Model statistics (slope, confidence interval, trend p-value, Benjamini-Hochberg adjusted p-value, status) come from
// the server's model and appear only in the model summary and the fitted-line hover; a single observation has no
// p-value of its own. View controls never change a model result: they only choose what is drawn.
// Pooled samples show the observed frequency (VAF); individual sequences show the share of callable sequences that
// carry the mutation (100 * Carriers / Callable_Sequences, the one sum done here): two kinds of evidence, never in
// one figure.
import type * as PlotlyTypes from 'plotly.js'
import { formatInt, formatP, formatPercent, formatSigned, hoverLines, isNum, plotText, shortMutation } from '../plotText'
import { axis, baseLayout, percentTicks, type ChartTheme } from '../theme'
import type { Cell, ChartMeta, Columns, Figure, Longitudinal, LongitudinalEntry, RerunSettings } from '../types'

export const UNKNOWN_USE = 'Not modeled: no known value (not treated as 0)'
const DETECTED = 'Mutation detected'
const CATEGORY_SYMBOLS: Record<string, string> = {
  Increasing: 'triangle-up', Decreasing: 'triangle-down', 'Increasing among known values': 'triangle-up-open',
  'Decreasing among known values': 'triangle-down-open', 'No supported change': 'circle', 'Site trajectories differ': 'diamond',
}
export const SORTS: [string, string][] = [['data', 'Amount of data'], ['change', 'Estimated change'], ['p', 'Adjusted p-value']]
export const LIMITS: [string, string][] = [['10', '10'], ['30', '30'], ['50', '50'], ['100', '100'], ['all', 'All']]

export type Row = Record<string, Cell>
/** One set of model results: the original analysis, or a re-run with the settings that produced it. */
export type Version = {
  list: Row[]; rows: Map<Cell, Row>; families: Longitudinal['families']
  curves: Record<string, Partial<Columns<string>>> | null; settings: RerunSettings | null; isRerun: boolean
}
export type CourseState = { sites: Set<string> | null; start: string | null; end: string | null
                            showObs: boolean; showFit: boolean; showUnc: boolean; sample: Cell }
export type EstimateState = { search: string; sort: string; limit: string }
/** What both figures and the summary show: the selected mutation, its source, its loaded values, the results used. */
export type Model = { selected: Cell; source: string; entry: LongitudinalEntry; version: Version }

export const START_COURSE: CourseState = { sites: null, start: null, end: null, showObs: true, showFit: true, showUnc: true, sample: null }

/** Column arrays -> rows; a missing or empty table gives no rows. */
export function rowsOf(columns: Partial<Columns<string>> | undefined | null): Row[] {
  const names = Object.keys(columns || {})
  const length = names.length ? columns![names[0]]!.length : 0
  return Array.from({ length }, (_, index) => Object.fromEntries(names.map((name) => [name, columns![name]![index]])))
}

export function makeVersion(columns: Columns<string>, families: Longitudinal['families'],
                            curves: Version['curves'], settings: RerunSettings | null): Version {
  const list = rowsOf(columns)
  return { list, rows: new Map(list.map((row) => [row.Id, row])), families, curves, settings, isRerun: Boolean(settings) }
}

function rgba(hex: string, alpha: number) {
  const value = parseInt(hex.slice(1), 16)
  return `rgba(${(value >> 16) & 255},${(value >> 8) & 255},${value & 255},${alpha})`
}

function niceTop(values: unknown[]) {
  const finite = values.filter(isNum)
  const top = finite.length ? Math.max(...finite) : 5
  return Math.min(100, Math.max(5, Math.ceil((top * 1.15) / 5) * 5))
}

export const inRange = (date: Cell | undefined, start: string | null, end: string | null) => {
  if (!date) return !start && !end
  return (!start || String(date) >= start) && (!end || String(date) <= end)
}

/** "Position:Ref>Alt (change)", with "— individual sequences" when both sources are in the result. */
export function label(row: Row, sources: string[]): string {
  const change = row.Amino_Acid_Change || row.Gene
  return shortMutation(row.Variant_Key) + (change ? ` (${change})` : '')
    + (sources.length > 1 && row.Source !== 'Pooled samples' ? ' — individual sequences' : '')
}

/** The same words as a label inside the plot, where Plotly reads a little HTML: the uploaded gene or change is escaped. */
function plotLabel(row: Row, sources: string[]): string {
  const change = row.Amino_Acid_Change || row.Gene
  return shortMutation(row.Variant_Key) + (change ? ` (${plotText(change)})` : '')
    + (sources.length > 1 && row.Source !== 'Pooled samples' ? ' — individual sequences' : '')
}

export function familyTests(version: Version, row: Row): unknown {
  const family = version.families[String(row.Source)]
  return typeof family === 'number' ? family : family?.tests
}

/** Whether two re-run settings ask for the same models, field by field (the server answers the fields in another order
 *  than the page sends them). The order in which the sites were ticked does not matter; no choice of sites (null: all
 *  of them) is not the same as an empty one. */
export function sameSettings(a: RerunSettings, b: RerunSettings): boolean {
  const sameSites = a.sites && b.sites
    ? a.sites.length === b.sites.length && a.sites.every((site) => b.sites!.includes(site))
    : a.sites === b.sites
  return sameSites && a.start === b.start && a.end === b.end && a.min_depth === b.min_depth
}

export function describeSettings(settings: RerunSettings, meta: ChartMeta): string {
  const total = (meta.sites || []).length
  const sites = settings.sites ? `${settings.sites.length} of ${total} sites` : 'all sites'
  const dates = settings.start || settings.end ? `dates ${settings.start || 'first'} to ${settings.end || 'last'}` : 'all dates'
  const depth = settings.min_depth ? `minimum read depth ${formatInt(settings.min_depth)}` : 'no extra depth minimum'
  return `${sites}, ${dates}, ${depth}`
}

export const versionLabel = (version: Version, meta: ChartMeta) =>
  (version.isRerun ? `Re-run: ${describeSettings(version.settings!, meta)}` : 'Original analysis')

/** The model summary (the only place, with the fitted-line hover, that shows model statistics). */
export function modelSummary(model: Model, original: Version, index: Longitudinal, sources: string[], meta: ChartMeta) {
  const { version, selected } = model
  const row = version.rows.get(selected)
  if (!row) {
    return { takeaway: `${label(original.rows.get(selected)!, sources)}: not part of this re-run (no observations remain with its settings).`,
             help: `Results from: ${versionLabel(version, meta)}.`, pairs: null }
  }
  const fitted = row.Status === 'Fitted'
  const category = String(row.Change_Category)
  const takeaway = fitted ? (index.takeaways[category] || category)
    + (category === 'No supported change' ? ' (not proof that the frequency is stable)' : '')
    : `Not fitted: ${row.Reason_Not_Fitted || 'no model result'}`
  const pairs: [string, string][] = [
    ['Estimated slope', fitted ? `${formatSigned(row.Slope_Log_Odds_Per_30_Days)} log-odds per 30 days` : 'Not available (no fitted model)'],
    ['95% confidence interval', fitted ? `${formatSigned(row.Slope_CI_Lower)} to ${formatSigned(row.Slope_CI_Upper)}` : 'Not available'],
    ['Fitted change', fitted && isNum(row.Fitted_Change_Percentage_Points)
      ? `${formatSigned(row.Fitted_Change_Percentage_Points, 1)} percentage points (95% CI ${formatSigned(row.Fitted_Change_CI_Lower, 1)} to ${formatSigned(row.Fitted_Change_CI_Upper, 1)})`
      : 'Not available'],
    ['Trend p-value', fitted ? formatP(row.P_Value) : 'Not available'],
    ['BH-adjusted p-value', fitted ? `${formatP(row.Q_Value_BH)} (${formatInt(familyTests(version, row))} tests, ${String(row.Source).toLowerCase()})` : 'Not available'],
    ['Model status', fitted ? `Fitted: ${category}` : 'Not fitted'],
    ['Data', `${formatInt(row.Biological_Observations)} observation(s), ${formatInt(row.Units)} site(s), ${formatInt(row.Dates)} date(s)`
      + (row.Unknown_Observations ? `; ${formatInt(row.Unknown_Observations)} unknown` : '')],
    ['Results from', versionLabel(version, meta)],
  ]
  const help = row.Site_Trajectory_Note && category === 'Site trajectories differ' ? String(row.Site_Trajectory_Note) : null
  return { takeaway: `${label(row, sources)}: ${takeaway}`, pairs, help }
}

function modelHover(version: Version, row: Row | undefined): [string, unknown][] {
  if (!row || row.Status !== 'Fitted') return [['Model status', row ? `Not fitted: ${row.Reason_Not_Fitted}` : 'Not in this re-run']]
  return [
    ['Estimated slope', `${formatSigned(row.Slope_Log_Odds_Per_30_Days)} log-odds per 30 days (95% CI ${formatSigned(row.Slope_CI_Lower)} to ${formatSigned(row.Slope_CI_Upper)})`],
    ['Trend p-value', formatP(row.P_Value)],
    ['BH-adjusted p-value', `${formatP(row.Q_Value_BH)} (${formatInt(familyTests(version, row))} tests)`],
    ['Model status', `Fitted: ${row.Change_Category}`],
  ]
}

/** Whether a re-run used this observation (its sites, dates and minimum depth); in the original analysis, all are used. */
export function usedByRerun(version: Version, observation: Row): boolean {
  if (!version.isRerun) return true
  const settings = version.settings!
  if (settings.sites && !settings.sites.includes(String(observation.Location_Name))) return false
  if (!inRange(observation.Collection_Date, settings.start, settings.end)) return false
  return !(settings.min_depth && (observation.Usable_Depth as number) < settings.min_depth)
}

export type CourseRows = { row: Row; counts?: Row[]; all?: Row[]; observations: Row[]; unknown: Row[]; curves: Row[]; band: LongitudinalEntry['band'] }

/** What the time course can show with the view filters: pooled observations (used, unknown) or individual counts. */
export function courseRows(model: Model, original: Version, course: CourseState): CourseRows {
  const { entry, version, selected } = model
  const row = original.rows.get(selected)!
  const visibleSite = (site: Cell) => !course.sites || course.sites.has(String(site))
  const curves = rowsOf(version.isRerun ? (version.curves![String(selected)] || {}) : entry.curves)
  if (row.Source !== 'Pooled samples') {
    const counts = rowsOf(entry.counts).filter((item) => inRange(item.Collection_Date, course.start, course.end))
    return { row, counts, observations: [], unknown: [], curves: curves.filter((item) => inRange(item.Date, course.start, course.end)), band: null }
  }
  const all = rowsOf(entry.observations)
  const dated = (item: Row) => inRange(item.Collection_Date, course.start, course.end)
  return {
    row, all,
    observations: all.filter((item) => item.Model_Use === 'Included' && visibleSite(item.Location_Name) && dated(item)),
    unknown: all.filter((item) => item.Model_Use === UNKNOWN_USE && item.Collection_Date && visibleSite(item.Location_Name) && dated(item)),
    curves: curves.filter((item) => visibleSite(item.Unit) && inRange(item.Date, course.start, course.end)),
    band: version.isRerun ? null : entry.band,
  }
}

type Styles = (site: string) => { color: string; symbol: string }

function pooledFigure(data: CourseRows, model: Model, course: CourseState, meta: ChartMeta, siteStyle: Styles, theme: ChartTheme) {
  const traces: Figure['data'] = []
  const row = model.version.rows.get(model.selected)
  const sites = (meta.sites || []).filter((site) => data.observations.some((item) => item.Location_Name === site)
    || data.curves.some((item) => item.Unit === site))
  const percent = (value: Cell) => (value as number) * 100
  const top = niceTop([
    ...data.observations.flatMap((item) => [percent(item.VAF), isNum(item.Wilson_Upper) ? item.Wilson_Upper * 100 : null]),
    ...(course.showFit || course.showUnc ? data.curves.map((item) => item.Upper_Percent) : []),
    ...(data.band ? data.band.Upper_Percent : [])])
  for (const site of sites) {
    const style = siteStyle(site)
    const curve = data.curves.filter((item) => item.Unit === site)
    const dates = curve.map((item) => item.Date as string)
    if (curve.length && course.showUnc) {
      traces.push({ x: dates, y: curve.map((item) => item.Lower_Percent as number), mode: 'lines',
                    line: { width: 0, color: style.color }, hoverinfo: 'skip', showlegend: false, legendgroup: site })
      traces.push({ x: dates, y: curve.map((item) => item.Upper_Percent as number), mode: 'lines',
                    fill: 'tonexty', fillcolor: rgba(style.color, theme.bandAlpha), line: { width: 0, color: style.color },
                    hoverinfo: 'skip', showlegend: false, legendgroup: site })
    }
    if (curve.length && course.showFit) {
      traces.push({ x: dates, y: curve.map((item) => item.Fitted_Percent as number), mode: 'lines',
                    line: { color: style.color, width: 2 }, legendgroup: site, showlegend: false, name: `${plotText(site)} fit`,
                    hovertemplate: '%{text}<extra></extra>',
                    text: curve.map((item) => hoverLines(`Fitted value (count model, ${site})`, [
                      ['Date', item.Date], ['Fitted value', formatPercent(item.Fitted_Percent)],
                      ['95% model confidence interval', `${formatPercent(item.Lower_Percent)} to ${formatPercent(item.Upper_Percent)}`],
                      ...modelHover(model.version, row)])) })
    }
    // One legend entry per site in its fixed colour and marker (point styles vary within a site).
    traces.push({ x: [null], y: [null], mode: 'markers', type: 'scatter', name: plotText(site), legendgroup: site, hoverinfo: 'skip',
                  marker: { color: style.color, symbol: style.symbol, size: 9, line: { color: theme.muted, width: 1 } } } as Figure['data'][number])
    if (course.showObs) {
      const points = data.observations.filter((item) => item.Location_Name === site)
      const used = points.map((item) => usedByRerun(model.version, item))
      traces.push({
        x: points.map((item) => item.Collection_Date as string), y: points.map((item) => percent(item.VAF)), mode: 'markers',
        type: 'scatter', name: plotText(site), legendgroup: site, showlegend: false,
        customdata: points.map((item) => ({ sample: item.Sample_ID })) as unknown as string[],
        marker: { size: points.map((item) => (item.Sample_ID === course.sample ? 14 : 9)),
                  color: points.map((item, position) => (!used[position] ? theme.paper : item.Observation_State === DETECTED ? style.color : theme.paper)),
                  symbol: style.symbol,
                  // the edge: muted around a filled (detected) point, the site's colour around an open one, grey when unused
                  line: { color: points.map((item, position) => (!used[position] ? theme.unknown
                    : item.Observation_State === DETECTED ? theme.muted : style.color)) as unknown as string,
                          width: points.map((item, position) => (item.Sample_ID === course.sample ? 3
                            : used[position] && item.Observation_State === DETECTED ? 1 : 1.6)) as unknown as number } },
        error_y: { type: 'data', symmetric: false, visible: course.showUnc, color: style.color, thickness: 1.2, width: 0,
                   array: points.map((item) => (isNum(item.Wilson_Upper) ? (item.Wilson_Upper - (item.VAF as number)) * 100 : NaN)),
                   arrayminus: points.map((item) => (isNum(item.Wilson_Lower) ? ((item.VAF as number) - item.Wilson_Lower) * 100 : NaN)) },
        hovertemplate: '%{text}<extra></extra>',
        text: points.map((item, position) => hoverLines(`Observation: ${item.Sample_ID}`, [
          ['Site', item.Location_Name], ['Date', item.Collection_Date],
          ['Specimen', item.Specimen_ID !== item.Sample_ID ? item.Specimen_ID : ''],
          ['Library', item.Library_ID],
          ['Observed frequency', formatPercent(percent(item.VAF))],
          ['Read depth', `${formatInt(item.Usable_Depth)} (${formatInt(item.Alt_Reads)} alternative reads)`],
          ['95% read-sampling interval', isNum(item.Wilson_Lower) ? `${formatPercent(item.Wilson_Lower * 100)} to ${formatPercent((item.Wilson_Upper as number) * 100)}` : 'Not available'],
          ['Observation state', item.Observation_State], ['Counts', item.Count_Source],
          ['Re-run', used[position] ? '' : 'not used by this re-run (outside its sites, dates, or minimum depth)']])),
      } as Figure['data'][number])
    }
  }
  // A value that is not known sits below the axis (7% of it), never at 0.
  if (data.unknown.length && course.showObs) {
    traces.push({ x: data.unknown.map((item) => item.Collection_Date as string), y: data.unknown.map(() => -0.07 * top),
                  mode: 'markers', name: 'Frequency unknown (not 0)', marker: { symbol: 'x', size: 8, color: theme.unknown },
                  customdata: data.unknown.map((item) => ({ sample: item.Sample_ID })) as unknown as string[],
                  hovertemplate: '%{text}<extra></extra>',
                  text: data.unknown.map((item) => hoverLines(`Frequency unknown: ${item.Sample_ID}`, [
                    ['Site', item.Location_Name], ['Date', item.Collection_Date], ['Observation', item.Observation_State],
                    ['Note', 'No known value; not treated as 0']])) })
  }
  if (data.band && (course.showFit || course.showUnc)) {
    const source = data.band
    const band = rowsOf({ Date: source.Date, Mean_Percent: source.Mean_Percent, Lower_Percent: source.Lower_Percent, Upper_Percent: source.Upper_Percent })
    const dates = band.map((item) => item.Date as string)
    if (course.showUnc) {
      traces.push({ x: dates, y: band.map((item) => item.Lower_Percent as number), mode: 'lines',
                    line: { width: 0 }, hoverinfo: 'skip', showlegend: false, legendgroup: 'mixed' })
      traces.push({ x: dates, y: band.map((item) => item.Upper_Percent as number), mode: 'lines',
                    fill: 'tonexty', fillcolor: theme.meanBand, line: { width: 0 }, hoverinfo: 'skip', showlegend: false, legendgroup: 'mixed' })
    }
    if (course.showFit) {
      traces.push({ x: dates, y: band.map((item) => item.Mean_Percent as number), mode: 'lines',
                    name: 'Mixed-effects mean', legendgroup: 'mixed', line: { color: theme.ink, width: 3 },
                    hovertemplate: '%{text}<extra></extra>',
                    text: band.map((item) => hoverLines('Mixed-effects mean (all sites)', [
                      ['Date', item.Date], ['Fitted value', formatPercent(item.Mean_Percent)],
                      ['95% site-bootstrap band', `${formatPercent(item.Lower_Percent)} to ${formatPercent(item.Upper_Percent)}`],
                      ['Bootstrap', `${source.rounds} site resamples, ${source.failures} failed`]])) })
    }
  }
  const layout = baseLayout(theme, {
    height: 430, showlegend: true,
    xaxis: axis(theme, 'Collection date', { type: 'date' }),
    yaxis: axis(theme, 'Observed frequency (VAF, %)', { range: [-0.12 * top, top], ...percentTicks(top) }),
    shapes: [{ type: 'line', xref: 'paper', x0: 0, x1: 1, y0: 0, y1: 0, line: { color: theme.muted, width: 1 } }],
  })
  return { figure: { data: traces, layout }, points: data.observations.length + data.unknown.length }
}

/** Individual sequences: the share of callable sequences carrying the mutation on each date, with the server's
 *  Wilson bounds. Not pooled VAF and not prevalence. */
function individualFigure(data: CourseRows, model: Model, course: CourseState, meta: ChartMeta, theme: ChartTheme) {
  const counts = data.counts!
  const row = model.version.rows.get(model.selected)
  const color = meta.categorical[2]
  const share = counts.map((item) => (100 * (item.Carriers as number)) / (item.Callable_Sequences as number))
  const top = niceTop([...counts.map((item) => (item.Wilson_Upper as number) * 100), ...share, ...data.curves.map((item) => item.Upper_Percent)])
  const traces: Figure['data'] = []
  const dates = data.curves.map((item) => item.Date as string)
  if (data.curves.length && course.showUnc) {
    traces.push({ x: dates, y: data.curves.map((item) => item.Lower_Percent as number), mode: 'lines',
                  line: { width: 0 }, hoverinfo: 'skip', showlegend: false })
    traces.push({ x: dates, y: data.curves.map((item) => item.Upper_Percent as number), mode: 'lines',
                  fill: 'tonexty', fillcolor: rgba(color, theme.bandAlpha), line: { width: 0 }, hoverinfo: 'skip', showlegend: false })
  }
  if (data.curves.length && course.showFit) {
    traces.push({ x: dates, y: data.curves.map((item) => item.Fitted_Percent as number), mode: 'lines',
                  name: 'Fitted carrier proportion', line: { color, width: 2 }, hovertemplate: '%{text}<extra></extra>',
                  text: data.curves.map((item) => hoverLines('Fitted carrier proportion', [
                    ['Date', item.Date], ['Fitted value', formatPercent(item.Fitted_Percent)],
                    ['95% model confidence interval', `${formatPercent(item.Lower_Percent)} to ${formatPercent(item.Upper_Percent)}`],
                    ...modelHover(model.version, row)])) })
  }
  if (course.showObs) {
    traces.push({ x: counts.map((item) => item.Collection_Date as string), y: share, mode: 'markers', name: 'Carriers among callable sequences',
                  marker: { color, size: 9, line: { color: theme.muted, width: 1 } },
                  error_y: { type: 'data', symmetric: false, visible: course.showUnc, color, thickness: 1.2, width: 0,
                             array: counts.map((item, position) => (item.Wilson_Upper as number) * 100 - share[position]),
                             arrayminus: counts.map((item, position) => share[position] - (item.Wilson_Lower as number) * 100) },
                  hovertemplate: '%{text}<extra></extra>',
                  text: counts.map((item, position) => hoverLines(`Sequences collected ${item.Collection_Date}`, [
                    ['Carriers', `${formatInt(item.Carriers)} of ${formatInt(item.Callable_Sequences)} callable sequences`],
                    ['Share', formatPercent(share[position])],
                    ['95% Wilson interval', `${formatPercent((item.Wilson_Lower as number) * 100)} to ${formatPercent((item.Wilson_Upper as number) * 100)}`]])) })
  }
  return {
    figure: { data: traces, layout: baseLayout(theme, { height: 400, xaxis: axis(theme, 'Collection date', { type: 'date' }),
      yaxis: axis(theme, 'Carriers among callable sequences (%)', { range: [-0.04 * top, top], ...percentTicks(top) }) }) },
    points: counts.length,
  }
}

/** The time course of the selected mutation, with its notes. */
export function courseFigure(model: Model, original: Version, course: CourseState, index: Longitudinal, meta: ChartMeta,
                             siteStyle: Styles, theme: ChartTheme) {
  const data = courseRows(model, original, course)
  const drawn = data.counts ? individualFigure(data, model, course, meta, theme) : pooledFigure(data, model, course, meta, siteStyle, theme)
  const notes: string[] = []
  const { entry, version } = model
  if (data.counts) {
    notes.push('Share of callable individual sequences carrying the mutation on each date (95% Wilson bars); not pooled VAF and not prevalence.')
  } else {
    notes.push('Filled markers: detected; open markers: supported non-detection. Bars: 95% read-sampling intervals. Lines: count-model site fits; shaded bands: 95% model confidence bands, drawn within the observed dates only.')
    if (data.unknown.length) notes.push('Gray crosses below the axis: frequency unknown (not 0%).')
    if (!version.isRerun && entry.band_status) notes.push(`Mixed-effects band: ${entry.band_status}`)
    if (version.isRerun) notes.push('Mixed-effects bands are not computed in re-runs.')
    if (!version.isRerun && index.band_note && entry.band === null && /time limit/.test(entry.band_status || '')) notes.push(index.band_note)
  }
  return { figure: drawn.figure as Figure, empty: !drawn.points, notes: notes.join(' '), data }
}

/** The fitted mutations of the chosen source, searched, sorted and cut to the chosen number; the selected one is
 *  added at the end when the cut leaves it out. */
export function estimateRows(model: Model, est: EstimateState, sources: string[]) {
  const { version } = model
  const fitted = version.list.filter((row) => row.Source === model.source && row.Status === 'Fitted' && isNum(row.Slope_Log_Odds_Per_30_Days))
  const matches = est.search ? fitted.filter((row) => `${label(row, sources)} ${row.Variant_Key} ${row.Gene || ''}`.toLowerCase()
    .includes(est.search)) : fitted
  const n = (value: Cell) => value as number
  const order: Record<string, (a: Row, b: Row) => number> = {
    data: (a, b) => (n(b.Biological_Observations) - n(a.Biological_Observations)) || (n(b.Dates) - n(a.Dates))
      || String(a.Variant_Key).localeCompare(String(b.Variant_Key)),
    change: (a, b) => n(b.Slope_Log_Odds_Per_30_Days) - n(a.Slope_Log_Odds_Per_30_Days),
    p: (a, b) => ((isNum(a.Q_Value_BH) ? a.Q_Value_BH : 2) - (isNum(b.Q_Value_BH) ? b.Q_Value_BH : 2)) || (n(a.P_Value) - n(b.P_Value)),
  }
  const sorted = [...matches].sort(order[est.sort])
  const limit = est.limit === 'all' ? sorted.length : Number(est.limit)
  const shown = sorted.slice(0, limit)
  const selected = version.rows.get(model.selected)
  const pinned = Boolean(selected && selected.Status === 'Fitted' && selected.Source === model.source && !shown.includes(selected))
  if (pinned) shown.push(selected!)
  return { fitted, matches, shown, pinned }
}

export function estimateFigure(model: Model, est: EstimateState, index: Longitudinal, sources: string[], theme: ChartTheme) {
  const { version } = model
  const { fitted, matches, shown, pinned } = estimateRows(model, est, sources)
  const family = fitted.length ? familyTests(version, fitted[0]) : 0
  const notFitted = version.list.filter((row) => row.Source === model.source && row.Status !== 'Fitted').length
  const scope = {
    text: `Showing ${shown.length - (pinned ? 1 : 0)} of ${matches.length}${est.search ? ' matching' : ''} fitted mutations`
      + `${pinned ? ' plus the selected one' : ''}; adjusted p-values come from all ${formatInt(family)} slope tests in the ${model.source.toLowerCase()} family`
      + (notFitted ? `. ${formatInt(notFitted)} mutation(s) without a fitted slope are not drawn; find them with Mutation above.` : '.'),
    partial: shown.length < fitted.length,
  }
  const labels = shown.map((row) => plotLabel(row, sources) + (pinned && row === shown[shown.length - 1] ? ' (selected)' : ''))
  const traces: Figure['data'] = []
  const slope = (row: Row) => row.Slope_Log_Odds_Per_30_Days as number
  for (const category of [...new Set(shown.map((row) => String(row.Change_Category)))]) {
    const positions = shown.map((row, position) => (String(row.Change_Category) === category ? position : -1)).filter((value) => value >= 0)
    const color = index.category_colors[category] || theme.unknown
    traces.push({
      type: 'scatter', mode: 'markers', name: category,
      x: positions.map((position) => slope(shown[position])), y: positions.map((position) => labels[position]),
      customdata: positions.map((position) => shown[position].Id as string),
      marker: { color, size: 9, symbol: CATEGORY_SYMBOLS[category] || 'circle', line: { color: theme.muted, width: 1 } },
      error_x: { type: 'data', symmetric: false, color, thickness: 1.4, width: 0,
                 array: positions.map((position) => (shown[position].Slope_CI_Upper as number) - slope(shown[position])),
                 arrayminus: positions.map((position) => slope(shown[position]) - (shown[position].Slope_CI_Lower as number)) },
      hovertemplate: '%{text}<extra></extra>',
      text: positions.map((position) => {
        const row = shown[position]
        return hoverLines(label(row, sources), [
          ['Estimated slope', `${formatSigned(row.Slope_Log_Odds_Per_30_Days)} log-odds per 30 days`],
          ['95% confidence interval', `${formatSigned(row.Slope_CI_Lower)} to ${formatSigned(row.Slope_CI_Upper)}`],
          ['Trend p-value', formatP(row.P_Value)],
          ['BH-adjusted p-value', `${formatP(row.Q_Value_BH)} (${formatInt(familyTests(version, row))} tests)`],
          ['Model status', `Fitted: ${row.Change_Category}`],
          ['Data', `${formatInt(row.Biological_Observations)} observation(s), ${formatInt(row.Units)} site(s), ${formatInt(row.Dates)} date(s)`]])
      }),
    } as Figure['data'][number])
  }
  const selectedPosition = shown.findIndex((row) => row.Id === model.selected)
  const shapes: Partial<PlotlyTypes.Shape>[] = [{ type: 'line', x0: 0, x1: 0, yref: 'paper', y0: 0, y1: 1, line: { color: theme.muted, width: 1 } }]
  if (selectedPosition >= 0) {
    shapes.unshift({ type: 'rect', xref: 'paper', x0: 0, x1: 1, y0: selectedPosition - 0.5, y1: selectedPosition + 0.5,
                     fillcolor: theme.selectFill, line: { width: 0 }, layer: 'below' })
    const row = shown[selectedPosition]
    traces.push({ type: 'scatter', mode: 'markers', x: [slope(row)], y: [labels[selectedPosition]],
                  name: 'Selected', hoverinfo: 'skip', customdata: [row.Id as string],
                  marker: { size: 17, color: 'rgba(0,0,0,0)', line: { color: theme.ink, width: 2 } } })
  }
  const figure: Figure = {
    data: traces,
    layout: baseLayout(theme, {
      height: Math.max(240, shown.length * 22 + 120), margin: { l: 10, r: 16, t: 10, b: 70 },
      xaxis: axis(theme, 'Estimated slope, log-odds per 30 days (95% CI)', { zeroline: false }),
      yaxis: axis(theme, '', { type: 'category', autorange: 'reversed', categoryorder: 'array', categoryarray: labels,
                               tickfont: { color: theme.ink } }),
      shapes,
    }),
  }
  return { figure, scope, shown: shown.length }
}
