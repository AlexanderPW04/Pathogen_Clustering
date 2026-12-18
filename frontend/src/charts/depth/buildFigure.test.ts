// The read-depth chart's figure from the stored depth counts: exact bin sums, the excluded bars, the threshold line
// with its words, and nothing counted that is not stored (a record without a depth is never a bar at 0).
import { describe, expect, it } from 'vitest'
import { LIGHT } from '../theme'
import type { DepthDistribution } from '../types'
import { START, binCounts, buildFigure, depthSets, edges } from './buildFigure'
import { depthScope, depthView } from './rows'
import combinedMeta from '../__fixtures__/combined/meta.json'
import combinedDepth from '../__fixtures__/combined/depth_distribution.json'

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

  it('keeps the default log scale exactly as before, also the depth at the very top edge (finding PRE-B5-1)', () => {
    // The last log edge is computed as 259.99999999999994 for a largest depth of 260, so the records at 260 are
    // in no bin: the same numbers as the old chart, reported to the coordinator, not changed here.
    const { totals, bounds } = buildFigure(sets.records, START, LIGHT)
    expect(bounds[30]).toBeLessThan(260)
    expect(totals.flat().reduce((a, b) => a + b, 0)).toBe(22 - 3)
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
