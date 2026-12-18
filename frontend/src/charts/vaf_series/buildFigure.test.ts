// The frequency-over-time figure: observed values at their dates, the server's interval bounds drawn as bars (never
// computed here), a dash per mutation, and unknown values as crosses below 0 (8% of the axis), never at 0.
import { describe, expect, it } from 'vitest'
import { rowsOf } from '../data'
import { LIGHT, siteStyles } from '../theme'
import { isSeriesChunk, isVafSeries, type SeriesEntry } from '../types'
import { DASHES, MAX_MUTATIONS, buildFigure, sitesFor, type SeriesState } from './buildFigure'
import { seriesScope, seriesView } from './rows'
import meta from '../__fixtures__/combined/meta.json'
import index from '../__fixtures__/combined/vaf_series.json'
import chunk from '../__fixtures__/combined/vaf_series/0.json'

const style = siteStyles(meta, LIGHT)
const series = [{ Variant_Key: 'R:1:A>G', Location_Name: 'North' }, { Variant_Key: 'R:2:C>T', Location_Name: 'North' }]
const one: SeriesEntry = {
  points: { Sample_ID: ['S2', 'S1', 'S3'], Location_Name: ['North', 'North', 'North'], Collection_Date: ['2026-03-08', '2026-03-01', null],
            VAF: [0.2, 0.1, 0.3], Alt_Read_Count: [20, null, 1], Total_Depth: [100, 100, 3], Wilson_Lower: [0.13, 0.05, null],
            Wilson_Upper: [0.29, 0.18, null], Interval_Status: ['ok', 'ok', 'ok'], State: ['Detected', 'Not detected', 'Detected'],
            BetaBinomial_Lower: [0.1, null, null], BetaBinomial_Upper: [0.35, null, null] } as SeriesEntry['points'],
  unknown: { Sample_ID: ['S4'], Location_Name: ['North'], Collection_Date: ['2026-03-15'], Status: ['Reported but excluded by QC'] },
}
const START: SeriesState = { keys: ['R:1:A>G'], sites: null, start: null, end: null, showUnc: true }

describe('vaf_series buildFigure', () => {
  it('draws the dated values in date order with the server\'s Wilson bounds as bars', () => {
    const { figure, undated } = buildFigure([one], series, START, style, LIGHT)
    const line = figure.data.find((trace) => trace.name === '1:A>G · North')!
    expect(line.x).toEqual(['2026-03-01', '2026-03-08'])
    expect(line.y).toEqual([10, 20])
    expect(line.error_y).toMatchObject({ visible: true })
    expect((line.error_y as { array: number[] }).array.map((v) => +v.toFixed(9))).toEqual([8, 9])       // (upper - VAF) * 100
    expect((line.error_y as { arrayminus: number[] }).arrayminus.map((v) => +v.toFixed(9))).toEqual([5, 7])
    expect((line.marker as { color: string[] }).color).toEqual([LIGHT.paper, style('North').color])  // open: not detected
    expect(undated).toBe(1)  // the value without a date is counted, not drawn
  })

  it('draws the calibrated beta-binomial bars only where the server sent them, and only with uncertainty shown', () => {
    const { figure } = buildFigure([one], series, START, style, LIGHT)
    const pale = figure.data.find((trace) => trace.name === '1:A>G · North: calibrated interval')!
    expect((pale.error_y as { array: number[] }).array.map((v) => (Number.isNaN(v) ? 'NaN' : +v.toFixed(9)))).toEqual(['NaN', 15])
    const hidden = buildFigure([one], series, { ...START, showUnc: false }, style, LIGHT)
    expect(hidden.figure.data.some((trace) => String(trace.name).endsWith('calibrated interval'))).toBe(false)
    expect(hidden.figure.data[0].error_y).toMatchObject({ visible: false })
  })

  it('puts an unknown value below 0 at 8% of the axis, never at 0, and lists it with an empty VAF', () => {
    const { figure, shownRows } = buildFigure([one], series, START, style, LIGHT)
    const cross = figure.data.find((trace) => trace.name === '1:A>G: frequency unknown')!
    const top = Math.min(100, Math.max(5, 35 * 1.15))
    expect(cross).toMatchObject({ x: ['2026-03-15'], y: [-0.08 * top], marker: { symbol: 'x', color: LIGHT.unknown } })
    expect(cross).not.toHaveProperty('unknown')
    expect((cross.y as number[])[0]).toBeLessThan(0)
    const rows = seriesView(START, shownRows).rows
    expect(rows[rows.length - 1]).toEqual(['R:1:A>G', 'S4', 'North', '2026-03-15', null, null, null, null, null, null,
                                           'Frequency unknown (Reported but excluded by QC)'])
  })

  it('a missing frequency is not drawn at 0', () => {
    const blank: SeriesEntry = { ...one, points: { ...one.points, VAF: [null, 0.1, 0.3] } }
    const line = buildFigure([blank], series, START, style, LIGHT).figure.data.find((trace) => trace.name === '1:A>G · North')!
    expect(line.y).toEqual([10, null])
  })

  it('tells mutations apart by dash, up to four; filters leave the empty state, not a zero line', () => {
    expect(MAX_MUTATIONS).toBe(4)
    const two = buildFigure([one, one], series, { ...START, keys: ['R:1:A>G', 'R:2:C>T'] }, style, LIGHT)
    expect(two.figure.data.filter((trace) => trace.mode === 'lines+markers').map((trace) => (trace.line as { dash: string }).dash))
      .toEqual([DASHES[0], DASHES[1]])
    const none = buildFigure([one], series, { ...START, sites: new Set(['South']) }, style, LIGHT)
    expect(none.empty).toBe(true)
    expect(seriesScope({ ...START, sites: new Set(['South']) }, 2, 1))
      .toEqual({ text: '1 mutation(s) of 2 with dated values; 1 selected site(s). 1 value(s) without a collection date are not drawn.', partial: true })
  })

  it('reads the saved preview files', () => {
    expect(isVafSeries(index)).toBe(true)
    expect(isSeriesChunk(chunk)).toBe(true)
    const rows = rowsOf(index.series) as { Variant_Key: string; Location_Name: string }[]
    const key = index.default[0][0]
    const { figure } = buildFigure([(chunk as unknown as Record<string, SeriesEntry>)[key]], rows, { ...START, keys: [key] }, style, LIGHT)
    expect(figure.data.filter((trace) => trace.mode === 'lines+markers').map((trace) => trace.name))
      .toEqual(sitesFor(rows, [key]).map((site) => `${key.split(':').slice(1).join(':')} · ${site}`))
  })
})

// Review findings B5-BT-3 and B5-BT-4 (build step 4 repair).
describe('vaf_series: exactly the stored series, and uploaded site names printed as written', () => {
  it('the saved files draw one line per site of the mutation and nothing computed in the browser', () => {
    const rows = rowsOf(index.series) as { Variant_Key: string; Location_Name: string }[]
    const key = index.default[0][0]
    const { figure } = buildFigure([(chunk as unknown as Record<string, SeriesEntry>)[key]], rows, { ...START, keys: [key] }, style, LIGHT)
    expect(figure.data.map((trace) => [trace.name, trace.mode]))
      .toEqual([['15:T>C · North Synthetic Sewershed', 'lines+markers'], ['15:T>C · South Synthetic Sewershed', 'lines+markers']])
  })

  it('a site name with markup is escaped in the trace name', () => {
    const named = { ...one, points: { ...one.points, Location_Name: ['<b>North</b>', '<b>North</b>', '<b>North</b>'] } } as SeriesEntry
    const rows = [{ Variant_Key: 'R:1:A>G', Location_Name: '<b>North</b>' }]
    const { figure } = buildFigure([named], rows, START, siteStyles(meta, LIGHT), LIGHT)
    const names = figure.data.map((trace) => String(trace.name))
    expect(names).toContain('1:A>G · &lt;b&gt;North&lt;/b&gt;')
    expect(names.some((name) => name.includes('<b>'))).toBe(false)
  })
})
