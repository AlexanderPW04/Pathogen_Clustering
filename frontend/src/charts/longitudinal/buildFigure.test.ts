// The changes-over-time figures, from the saved synthetic preview files: pooled frequencies and individual carrier
// shares stay in separate figures, the carrier share is the one sum done here, unknown values sit below the axis,
// the model statistics come from the server's results as stored, and a re-run greys out what it did not use.
import { describe, expect, it } from 'vitest'
import { LIGHT, siteStyles } from '../theme'
import { isLongitudinal, isLongitudinalChunk, type Longitudinal, type LongitudinalEntry, type RerunSettings } from '../types'
import {
  START_COURSE, courseFigure, estimateFigure, estimateRows, makeVersion, modelSummary, sameSettings, usedByRerun, type Model,
} from './buildFigure'
import { courseScope, courseView, estimateView } from './rows'
import meta from '../__fixtures__/combined/meta.json'
import saved from '../__fixtures__/combined/longitudinal.json'
import chunk from '../__fixtures__/combined/longitudinal/0.json'

const index = saved as unknown as Longitudinal
const entries = chunk as unknown as Record<string, LongitudinalEntry>
const original = makeVersion(index.results, index.families, null, null)
const sources = ['Pooled samples', 'Individual sequences']
const style = siteStyles(meta, LIGHT)
const model = (id: string, version = original): Model =>
  ({ selected: id, source: String(original.rows.get(id)!.Source), entry: entries[id], version })
const EST = { search: '', sort: 'data', limit: '30' }

describe('the settings of a re-run', () => {
  const asked: RerunSettings = { sites: ['North', 'South'], start: '2026-03-01', end: null, min_depth: 20 }

  it('are compared field by field: the order of the fields and of the ticked sites does not matter (rulings F28 item 4)', () => {
    const answered = JSON.parse('{"end":null,"min_depth":20,"sites":["South","North"],"start":"2026-03-01"}') as RerunSettings
    expect(sameSettings(asked, answered)).toBe(true)
    expect(sameSettings({ ...asked, sites: null }, { ...answered, sites: null })).toBe(true)
  })

  it('a difference in any one field is a change; no site chosen is not the same as all sites', () => {
    const others: Partial<RerunSettings>[] = [{ sites: null }, { sites: [] }, { sites: ['North'] }, { sites: ['North', 'East'] },
                                              { start: null }, { end: '2026-03-31' }, { min_depth: null }, { min_depth: 21 }]
    for (const other of others) {
      expect(sameSettings(asked, { ...asked, ...other }), JSON.stringify(other)).toBe(false)
      expect(sameSettings({ ...asked, ...other }, asked), JSON.stringify(other)).toBe(false)
    }
    expect(sameSettings({ ...asked, sites: [] }, { ...asked, sites: null })).toBe(false)
  })
})

describe('longitudinal buildFigure', () => {
  it('reads the saved preview files', () => {
    expect(isLongitudinal(saved)).toBe(true)
    expect(isLongitudinalChunk(chunk)).toBe(true)
  })

  it('pooled samples: the observed frequency (VAF) in percent, never the carrier share', () => {
    const id = 'Pooled samples|SYNREF.1:15:T>C'
    const { figure, empty } = courseFigure(model(id), original, START_COURSE, index, meta, style, LIGHT)
    expect(empty).toBe(false)
    expect((figure.layout.yaxis!.title as { text: string }).text).toBe('Observed frequency (VAF, %)')
    const observed = entries[id].observations!
    const drawn = figure.data.filter((trace) => trace.customdata && trace.mode === 'markers')
    const pairs = drawn.flatMap((trace) => (trace.x as string[]).map((x, i) => `${x} ${(trace.y as number[])[i]}`)).sort()
    expect(pairs).toEqual(observed.Collection_Date!.map((date, i) => `${date} ${(observed.VAF![i] as number) * 100}`).sort())
    expect(figure.data.some((trace) => trace.name === 'Carriers among callable sequences')).toBe(false)
  })

  it('individual sequences: 100 * Carriers / Callable_Sequences with the server\'s Wilson bounds, in a figure of its own', () => {
    const id = 'Individual sequences|SYNREF.1:42:T>A'
    const { figure, notes } = courseFigure(model(id), original, START_COURSE, index, meta, style, LIGHT)
    const counts = entries[id].counts!
    const share = figure.data.find((trace) => trace.name === 'Carriers among callable sequences')!
    expect(share.y).toEqual(counts.Carriers!.map((carriers, i) => (100 * (carriers as number)) / (counts.Callable_Sequences![i] as number)))
    expect(share.y).toEqual([0, 0, 100, 0])
    expect((share.error_y as { array: number[] }).array).toEqual(counts.Wilson_Upper!.map((upper, i) => (upper as number) * 100 - (share.y as number[])[i]))
    expect((figure.layout.yaxis!.title as { text: string }).text).toBe('Carriers among callable sequences (%)')
    expect(notes).toContain('not pooled VAF and not prevalence')
    expect(figure.data.every((trace) => !String(trace.name || '').includes('VAF'))).toBe(true)
    const view = courseView(model(id), original, START_COURSE, meta)
    expect(view.header).toEqual(['Collection_Date', 'Carriers', 'Callable_Sequences', 'Wilson_Lower', 'Wilson_Upper'])
  })

  it('an unknown value is a cross below the axis (7% of it), never at 0, and is listed with an empty VAF', () => {
    const id = 'Pooled samples|SYNREF.1:30:G>T'
    const { figure, notes } = courseFigure(model(id), original, START_COURSE, index, meta, style, LIGHT)
    const cross = figure.data.find((trace) => trace.name === 'Frequency unknown (not 0)')!
    const top = (figure.layout.yaxis!.range as number[])[1]
    expect((cross.y as number[]).every((y) => y === -0.07 * top && y < 0)).toBe(true)
    expect(notes).toContain('Gray crosses below the axis: frequency unknown (not 0%).')
    const rows = courseView(model(id), original, START_COURSE, meta).rows
    const unknown = rows.find((row) => row[10] === 'Not modeled: no known value (not treated as 0)')!
    expect(unknown[5]).not.toBe(0)
  })

  it('the model summary shows the stored statistics, and "Not available" where there is no fitted model', () => {
    const fitted = modelSummary(model('Pooled samples|SYNREF.1:15:T>C'), original, index, sources, meta)
    expect(fitted.takeaway).toBe('15:T>C: Statistically supported increase over time')
    expect(fitted.pairs!.find(([name]) => name === 'BH-adjusted p-value')![1]).toBe('0.00234 (2 tests, pooled samples)')
    expect(fitted.pairs!.find(([name]) => name === 'Results from')![1]).toBe('Original analysis')
    const none = modelSummary(model('Pooled samples|SYNREF.1:42:T>A'), original, index, sources, meta)
    expect(none.pairs!.slice(0, 4).map(([, value]) => value))
      .toEqual(['Not available (no fitted model)', 'Not available', 'Not available', 'Not available'])
  })

  it('estimates: fitted slopes of the chosen source with their stored intervals; the selected one is pinned when cut', () => {
    const { figure, scope } = estimateFigure(model('Pooled samples|SYNREF.1:15:T>C'), EST, index, sources, LIGHT)
    expect(scope.text).toContain('Showing 2 of 2 fitted mutations')
    const increasing = figure.data.find((trace) => trace.name === 'Increasing')!
    expect(increasing.x).toEqual([index.results.Slope_Log_Odds_Per_30_Days[0]])
    expect((increasing.marker as { color: string }).color).toBe(index.category_colors.Increasing)
    const cut = estimateRows(model('Pooled samples|SYNREF.1:75:G>A'), { ...EST, sort: 'change', limit: '1' }, sources)
    expect(cut.shown.map((row) => row.Id)).toEqual(['Pooled samples|SYNREF.1:15:T>C', 'Pooled samples|SYNREF.1:75:G>A'])
    expect(cut.pinned).toBe(true)
    expect(estimateView(model('Pooled samples|SYNREF.1:75:G>A'), { ...EST, search: 'x' }, sources, meta).notes[1])
      .toBe('Sorted by: Amount of data; shown: 30; search "x"')
  })

  it('a re-run: its own settings, points it did not use are grey (not dropped), and the course says so', () => {
    const settings = { sites: ['North Synthetic Sewershed'], start: null, end: null, min_depth: 150 }
    const rerun = makeVersion(index.results, { 'Pooled samples': 2 }, {}, settings)
    const id = 'Pooled samples|SYNREF.1:15:T>C'
    const observed = entries[id].observations!
    const used = observed.Sample_ID!.map((_, i) => usedByRerun(rerun, Object.fromEntries(Object.entries(observed).map(([k, v]) => [k, v![i]]))))
    expect(used).toContain(false)
    const { figure, notes } = courseFigure(model(id, rerun), original, START_COURSE, index, meta, style, LIGHT)
    const points = figure.data.filter((trace) => trace.customdata && trace.mode === 'markers')
    expect(points.flatMap((trace) => (trace.marker as { line: { color: string[] } }).line.color)).toContain(LIGHT.unknown)
    expect(points.flatMap((trace) => trace.x as string[]).length).toBe(observed.Sample_ID!.length)
    expect(notes).toContain('Mixed-effects bands are not computed in re-runs.')
    expect(courseScope(START_COURSE, rerun).text).toBe('Fitted lines come from the re-run; points not used by it are gray.')
  })
})

// Review findings B5-BT-3 and B5-BT-4 (build step 4 repair): the exact series drawn from the saved files, so a series
// computed in the browser (a mean line, a smoothing) cannot be added unnoticed; and uploaded names escaped for Plotly.
describe('longitudinal: exactly the series the stored results give, and uploaded names printed as written', () => {
  const series = (figure: { data: Record<string, unknown>[] }) => figure.data.map((trace) => [trace.name ?? null, trace.mode ?? null])

  it('the pooled course: per site its stored fit band (two edges), the fit line, a legend entry and its points; nothing else', () => {
    const { figure } = courseFigure(model('Pooled samples|SYNREF.1:15:T>C'), original, START_COURSE, index, meta, style, LIGHT)
    const site = (name: string) => [[null, 'lines'], [null, 'lines'], [`${name} fit`, 'lines'], [name, 'markers'], [name, 'markers']]
    expect(series(figure)).toEqual([...site('North Synthetic Sewershed'), ...site('South Synthetic Sewershed')])
  })

  it('the individual course (no fitted model): only the carrier share, no fit and no line computed here', () => {
    const { figure } = courseFigure(model('Individual sequences|SYNREF.1:42:T>A'), original, START_COURSE, index, meta, style, LIGHT)
    expect(series(figure)).toEqual([['Carriers among callable sequences', 'markers']])
  })

  it('the estimates: one series per stored change category and the selected ring', () => {
    const { figure } = estimateFigure(model('Pooled samples|SYNREF.1:15:T>C'), EST, index, sources, LIGHT)
    expect(series(figure)).toEqual([['Increasing', 'markers'], ['No supported change', 'markers'], ['Selected', 'markers']])
  })

  it('an uploaded site name or gene is printed as written (escaped), never read as markup', () => {
    const id = 'Pooled samples|SYNREF.1:15:T>C'
    const rename = (value: unknown) => (value === 'North Synthetic Sewershed' ? '<b>North</b>' : value)
    const entry = JSON.parse(JSON.stringify(entries[id])) as LongitudinalEntry
    const observations = entry.observations as Record<string, unknown[]>
    observations.Location_Name = observations.Location_Name.map(rename)
    const curves = entry.curves as Record<string, unknown[]>
    if (curves.Unit) curves.Unit = curves.Unit.map(rename)
    const renamed = { ...meta, sites: meta.sites.map(rename) as string[] }
    const { figure } = courseFigure({ ...model(id), entry }, original, START_COURSE, index, renamed, siteStyles(renamed, LIGHT), LIGHT)
    const names = figure.data.map((trace) => trace.name)
    expect(names).toContain('&lt;b&gt;North&lt;/b&gt;')
    expect(names).toContain('&lt;b&gt;North&lt;/b&gt; fit')
    expect(names.some((name) => String(name).includes('<b>'))).toBe(false)
    const row = { ...original.rows.get(id)!, Amino_Acid_Change: '<i>p.X1Y</i>' }
    const version = { ...original, rows: new Map([...original.rows].map(([key, value]) => [key, key === id ? row : value])),
                      list: original.list.map((item) => (item.Id === id ? row : item)) }
    const estimates = estimateFigure(model(id, version), EST, index, sources, LIGHT).figure
    const labels = estimates.data.flatMap((trace) => (trace.y || []) as string[])
    expect(labels).toContain('15:T>C (&lt;i&gt;p.X1Y&lt;/i&gt;)')
    expect(labels.some((text) => String(text).includes('<i>'))).toBe(false)
  })
})
