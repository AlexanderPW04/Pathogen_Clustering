// The depth and uncertainty chart's figure: points at log10 of the stored depth, the server's expected-width lines
// drawn as sent, the three interval classes in their fixed colours, a highlighted sample or mutation on top, and a
// missing value never drawn or listed as 0.
import { describe, expect, it } from 'vitest'
import { rowsOf } from '../data'
import { LIGHT } from '../theme'
import { isVafDepth, type VafDepth } from '../types'
import { START, WIDTH_COLORS, buildFigure, depthRows, type DepthRow } from './buildFigure'
import { vafDepthScope, vafDepthView } from './rows'
import meta from '../__fixtures__/combined/meta.json'
import combined from '../__fixtures__/combined/vaf_depth.json'
import study from '../__fixtures__/study/vaf_depth.json'

const file = (points: Record<string, unknown[]>): VafDepth => ({
  points: points as VafDepth['points'], width_classes: [0.05, 0.1], minimum: 20,
  expected: [{ vaf: 0.02, depth: [100, 1000], width: [0.06, 0.02] }],
})
const small = file({
  Sample_ID: ['A', 'B', 'C', 'D', 'E'], Variant_Key: ['R:1:A>G', 'R:1:A>G', 'R:2:C>T', 'R:2:C>T', 'R:3:G>A'],
  Total_Depth: [100, 1000, 0, null, 400], Alt_Read_Count: [10, null, 1, 1, 40],
  VAF: [0.1, null, 0.5, 0.5, 0.2], Interval_Width: [0.12, 0.04, 0.2, 0.2, null],
})
const rows = depthRows(rowsOf(small.points) as DepthRow[])

describe('vaf_depth buildFigure', () => {
  it('places each observation with a depth above 0 at log10 of its depth, and draws the server\'s expected widths as sent', () => {
    expect(rows.map((row) => row.Sample_ID)).toEqual(['A', 'B', 'E'])  // depth 0 and a missing depth cannot be placed
    const { figure } = buildFigure(small, rows, START, meta, LIGHT)
    const [points, expected] = figure.data
    expect(points.x).toEqual([2, 3, Math.log10(400)])
    expect(points.y).toEqual([0.12, 0.04, null])  // a missing width is left out by Plotly, not put at 0
    expect(points.customdata).toEqual([0, 1, 2])
    expect(expected).toMatchObject({ name: 'Expected width, VAF = 0.02', x: [2, 3], y: [0.06, 0.02], line: { color: meta.categorical[0] } })
    expect(figure.layout.annotations![0].text).toBe('20x QC minimum')
  })

  it('the frequency view: three classes in their fixed colours; a missing frequency or width is in no class and never at 0', () => {
    const { figure } = buildFigure(small, rows, { ...START, view: 'vaf' }, meta, LIGHT)
    expect(figure.data.map((trace) => trace.name)).toEqual(['95% interval width ≤ 0.05', '95% interval 0.05 to 0.1', '95% interval width > 0.1'])
    expect(figure.data.map((trace) => (trace.marker as { color: string }).color)).toEqual(WIDTH_COLORS)
    expect(WIDTH_COLORS).toEqual(['#0d366b', '#3987e5', '#cde2fb'])
    expect(figure.data[0]).toMatchObject({ customdata: [1], y: [null] })   // B: width 0.04, frequency missing
    expect(figure.data[2]).toMatchObject({ customdata: [0], y: [10] })     // A: 10 %
    expect(figure.data.flatMap((trace) => trace.customdata as number[])).not.toContain(2)  // E: width missing
  })

  it('a highlighted sample is drawn last, on top, and counted in the sentence', () => {
    const state = { ...START, sample: 'B' }
    const { figure, shown, marked } = buildFigure(small, rows, state, meta, LIGHT)
    const last = figure.data[figure.data.length - 1]
    expect(last).toMatchObject({ name: 'Sample B', customdata: [1], marker: { color: LIGHT.highlight } })
    expect(vafDepthScope(state, shown.length, rows.length, marked.length).text)
      .toBe('3 of 3 observations with a read-sampling interval; sample B highlighted (1).')
  })

  it('missing values say "Not available" or "?" in the hover and stay empty in the table rows, never 0', () => {
    const { figure } = buildFigure(small, rows, START, meta, LIGHT)
    const hover = (figure.data[0].text as string[])[1]
    expect(hover).toContain('Observed frequency: Not available')
    expect(hover).toContain('Read depth: 1,000 (? alternative reads)')
    const view = vafDepthView(START, null, rows)
    expect(view.rows[1][view.header.indexOf('VAF')]).toBeNull()
    expect(view.notes).toEqual(['All observations in the depth range', 'Depth: lowest to highest'])
    expect(vafDepthView(START, [rows[2]], rows)).toMatchObject({ notes: ['Selected observations: 1', 'Depth: lowest to highest'] })
  })

  it('a depth range leaves the others out; nothing left gives an empty figure, not a zero', () => {
    const { shown } = buildFigure(small, rows, { ...START, from: 200, to: 500 }, meta, LIGHT)
    expect(shown.map((row) => row.Sample_ID)).toEqual(['E'])
    const none = buildFigure(small, rows, { ...START, from: 5000 }, meta, LIGHT)
    expect(none.shown).toEqual([])
    expect(none.figure.data[0]).toMatchObject({ x: [], y: [] })
  })

  it('reads the saved preview files: every observation is drawn once', () => {
    for (const saved of [combined, study]) {
      expect(isVafDepth(saved)).toBe(true)
      const data = saved as unknown as VafDepth
      const all = depthRows(rowsOf(data.points) as DepthRow[])
      const { figure } = buildFigure(data, all, START, meta, LIGHT)
      expect((figure.data[0].customdata as number[]).length).toBe(all.length)
      expect(all.length).toBe(data.points.Sample_ID.length)
    }
  })
})

// Review findings B5-BT-3 and B5-BT-4 (build step 4 repair).
describe('vaf_depth: exactly the stored series, and an uploaded sample ID printed as written', () => {
  it('the saved file draws the observations and the server\'s expected widths, or the three width classes; nothing else', () => {
    const data = combined as unknown as VafDepth
    const all = depthRows(rowsOf(data.points) as DepthRow[])
    expect(buildFigure(data, all, START, meta, LIGHT).figure.data.map((trace) => [trace.name, trace.mode])).toEqual([
      ['Observations', 'markers'], ['Expected width, VAF = 0.02', 'lines'], ['Expected width, VAF = 0.2', 'lines'],
      ['Expected width, VAF = 0.5', 'lines']])
    expect(buildFigure(data, all, { ...START, view: 'vaf' }, meta, LIGHT).figure.data.map((trace) => [trace.name, trace.mode])).toEqual([
      ['95% interval width ≤ 0.02', 'markers'], ['95% interval 0.02 to 0.1', 'markers'], ['95% interval width > 0.1', 'markers']])
  })

  it('a highlighted sample whose ID holds markup is named with the ID escaped', () => {
    const named = file({ ...small.points, Sample_ID: ['<b>A</b>', 'B', 'C', 'D', 'E'] } as Record<string, unknown[]>)
    const own = depthRows(rowsOf(named.points) as DepthRow[])
    const { figure } = buildFigure(named, own, { ...START, sample: '<b>A</b>' }, meta, LIGHT)
    expect(figure.data[figure.data.length - 1].name).toBe('Sample &lt;b&gt;A&lt;/b&gt;')
  })
})
