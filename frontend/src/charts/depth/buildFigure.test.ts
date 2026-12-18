// The read-depth chart's figure from the stored depth counts: exact bin sums, the excluded bars, the threshold line
// with its words, and nothing counted that is not stored (a record without a depth is never a bar at 0).
import { describe, expect, it } from 'vitest'
import { LIGHT } from '../theme'
import type { DepthDistribution } from '../types'
import { START, binCounts, buildFigure, depthSets, edges } from './buildFigure'
import { depthScope, depthView } from './rows'
import combinedMeta from '../__fixtures__/combined/meta.json'
import combinedDepth from '../__fixtures__/combined/depth_distribution.json'
import studyMeta from '../__fixtures__/study/meta.json'
import studyDepth from '../__fixtures__/study/depth_distribution.json'

const sets = depthSets(combinedDepth, combinedMeta, LIGHT)

describe('depth_distribution buildFigure', () => {
  it('stacks the retained and the excluded records, the excluded ones in their grey, with the paper minimum line', () => {
    const { figure } = buildFigure(sets.records, START, LIGHT)
    expect(figure.data.map((trace) => [trace.name, (trace.marker as { color: string }).color]))
      .toEqual([['Retained records', '#2a78d6'], ['Excluded by QC', '#c9c8c3']])
    expect(figure.layout.barmode).toBe('stack')
    const annotation = figure.layout.annotations![0]
    expect(annotation.text).toBe('20x paper minimum')
    expect(annotation.x).toBeCloseTo(Math.log10(20))
    expect(figure.layout.shapes![0]).toMatchObject({ type: 'line', x0: Math.log10(20), line: { color: '#1b2430', dash: 'dash' } })
  })

  it('counts each stored depth by its stored count, in the linear scale all of them', () => {
    const linear = { ...START, log: false }
    const { totals, total, bounds } = buildFigure(sets.records, linear, LIGHT)
    expect(total).toBe(22)
    expect(totals[0].reduce((a, b) => a + b, 0)).toBe(18)  // retained: 2+2+1+2+3+3+2+3
    expect(totals[1].reduce((a, b) => a + b, 0)).toBe(4)   // excluded: 1+1+2
    expect(bounds).toHaveLength(31)
    expect(bounds[0]).toBe(0)
    expect(bounds[30]).toBe(260)  // the largest depth (or twice the line, when higher)
  })

  it('the first log view counts the records at the largest depth too (finding PRE-B5-1, rulings F28 item 3)', () => {
    // Before, the last log edge came out as 259.9999999999999 for a largest depth of 260: the three records at 260
    // were in no bin, and the bars summed to 19.
    const { totals, bounds, figure } = buildFigure(sets.records, START, LIGHT)
    expect([bounds[0], bounds[30]]).toEqual([20, 260])
    expect(totals.flat().reduce((a, b) => a + b, 0)).toBe(22)
    expect(totals[0][29]).toBe(3)
    expect((figure.data[0].hovertext as string[])[29]).toContain('to 260 reads')
    expect(depthView(sets.records, START, bounds, totals).rows[29][1]).toBe(260)
  })

  it('in every data set, scale, number of bins and range, the bars sum to the records with a depth inside the range', () => {
    const files = [['combined', depthSets(combinedDepth, combinedMeta, LIGHT)], ['study', depthSets(studyDepth, studyMeta, LIGHT)]] as const
    // any range a visitor can type, also one whose ends are stored depths, and one past the largest depth
    const ranges = [[null, null], [150, 200], [20, 260], [1, 150], [7, null], [null, 180], [3, 100000]] as const
    const wrong: string[] = []
    let tried = 0
    for (const [file, all] of files) for (const [key, set] of Object.entries(all)) {
      const stored = set.series.flatMap(([, counts]) => counts.value.map((value, at) => [value, counts.count[at]]))
      const depths = stored.map(([value]) => value)
      for (const log of [true, false]) for (let bins = 10; bins <= 80; bins += 5) for (const [from, to] of ranges) {
        const { totals, bounds } = buildFigure(set, { set: key, log, bins, from, to }, LIGHT)
        const low = from ?? Math.min(...depths), high = to ?? Math.max(...depths)
        const inside = stored.filter(([value]) => value >= low && value <= high).reduce((sum, [, count]) => sum + count, 0)
        const drawn = totals.flat().reduce((sum, count) => sum + count, 0)
        tried += 1
        if (drawn !== inside || bounds.some((bound, at) => at > 0 && bound <= bounds[at - 1])) {
          wrong.push(`${file} ${key} ${log ? 'log' : 'linear'} ${bins} bins ${from} to ${to}: ${drawn} of ${inside}`)
        }
      }
    }
    expect(tried).toBe(3 * 2 * 15 * 7)  // two sets of the combined example, one of the saved study
    expect(wrong).toEqual([])
  })

  it('the first and the last edge are the given depths themselves, whatever they are', () => {
    for (let low = 1; low <= 60; low += 1) for (let high = low + 1; high <= 3000; high += 7) {
      const bounds = edges(low, high, 30, true)
      expect([bounds[0], bounds[30]]).toEqual([low, high])
    }
  })

  it('never counts a value that is not stored: no values gives no bar above 0 and the "nothing in range" state', () => {
    const none: DepthDistribution = { records: { retained: { value: [], count: [] }, excluded: { value: [], count: [] },
                                                 without_depth: 4, total: 4 }, minimum: 20 }
    const set = depthSets(none, combinedMeta, LIGHT).records
    const shown = buildFigure(set, START, LIGHT)
    expect(shown.empty).toBe(true)
    expect(shown.total).toBe(0)
    expect(depthScope(set, START, shown.total).text)
      .toBe('0 variant records with a depth; 4 record(s) without a depth are not drawn.')
  })

  it('a chosen range: only the values inside count, and the sentence says so', () => {
    const state = { ...START, log: false, from: 150, to: 200 }
    const shown = buildFigure(sets.records, state, LIGHT)
    expect([shown.bounds[0], shown.bounds[30]]).toEqual([150, 200])
    expect(shown.totals.flat().reduce((a, b) => a + b, 0)).toBe(1 + 2 + 3 + 3)  // depths 150, 160, 180, 200
    expect(depthScope(sets.records, state, shown.total))
      .toEqual({ text: '22 variant records with a depth; 0 record(s) without a depth are not drawn. Showing the chosen depth range only.', partial: true })
  })

  it('the listed positions: their own line, and positions with 0 reads named, not drawn', () => {
    const state = { ...START, set: 'positions' }
    const shown = buildFigure(sets.positions, state, LIGHT)
    expect(shown.figure.layout.annotations![0].text).toBe('10x')
    expect(depthScope(sets.positions, state, shown.total).text)
      .toBe('940 sample-positions with at least 1 read; 20 sample-position(s) with 0 reads are not drawn (no log value).')
  })

  it('the table and CSV rows: bin edges and the count of each series', () => {
    const shown = buildFigure(sets.records, { ...START, log: false, bins: 10 }, LIGHT)
    const view = depthView(sets.records, { ...START, log: false, bins: 10 }, shown.bounds, shown.totals)
    expect(view.header).toEqual(['Depth_From', 'Depth_To', 'Retained records', 'Excluded by QC'])
    expect(view.rows).toHaveLength(10)
    expect(view.notes).toEqual(['Scale: linear; 10 bins from 0 to 260 reads', '0 record(s) without a depth are not drawn.'])
  })

  it('bins edges: [edge, next edge), the last bin closed', () => {
    expect(binCounts({ value: [0, 5, 10], count: [1, 2, 3] }, edges(0, 10, 2, false))).toEqual([1, 5])
  })
})
