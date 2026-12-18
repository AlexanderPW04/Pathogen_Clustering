// The genome chart's figure: the server's base colours, pooled samples (filled) and individual carriers (open
// diamonds) as separate traces, the crowding rule above 300 points, the region bands under the axis, and positions
// from the data only.
import { describe, expect, it } from 'vitest'
import { rowsOf } from '../data'
import { LIGHT } from '../theme'
import { isGenomePositions, type GenomePositions } from '../types'
import { baseList, buildFigure, extentOf, startState, variantFacts, type GenomeRow } from './buildFigure'
import { genomeScope, genomeView } from './rows'
import combined from '../__fixtures__/combined/genome_positions.json'
import study from '../__fixtures__/study/genome_positions.json'

const COLOURS = { A: '#2a78d6', C: '#eb6834', G: '#1baf7a', T: '#eda100' }
const file = (positions: Record<string, unknown[]>, bands: [string, number, number][] = [['gene_x', 1, 50]]): GenomePositions =>
  ({ positions: positions as GenomePositions['positions'], bands, base_colors: COLOURS })
const small = file({
  Variant_Key: ['R:10:A>G', 'R:20:C>T', 'R:30:G>A', 'R:40:T>C'], Position: [10, 20, 30, 40],
  Ref: ['A', 'C', 'G', 'T'], Alt: ['G', 'T', 'A', 'C'], Pooled_Samples: [3, 0, 2, null], Individual_Carriers: [1, 2, null, 0],
  Multiple_Alt_At_Position: [true, false, false, false], Time_Course: ['x', '', '', ''],
  Gene_Or_Annotation: [null, null, null, null], Published_Amino_Acid_Change: ['', '', '', ''],
})
const rows = rowsOf(small.positions) as GenomeRow[]
const bases = baseList(rows)
const extent = extentOf(rows, small)

describe('genome_positions buildFigure', () => {
  it('pooled and individual evidence are separate traces in the server\'s colour for the base', () => {
    const { figure, shown } = buildFigure(small, rows, bases, extent, startState(bases), LIGHT)
    expect(shown.map((row) => row.Position)).toEqual([10, 20, 30])  // 40: no pooled sample and no carrier
    const byName = Object.fromEntries(figure.data.filter((trace) => trace.name).map((trace) => [trace.name, trace]))
    expect(byName['Alternative base G (pooled)']).toMatchObject({ x: [10], y: [3], marker: { color: COLOURS.G, size: 9 } })
    expect(byName['Alternative base G (individual)']).toMatchObject({ x: [10], y: [1], marker: { symbol: 'diamond-open', color: COLOURS.G } })
    expect(byName['Alternative base T (individual)']).toMatchObject({ x: [20], y: [2] })
    expect(byName['Alternative base T (pooled)']).toBeUndefined()   // 0 pooled samples: not drawn as a 0 point
    expect(byName['Alternative base A (individual)']).toBeUndefined()  // a missing carrier count is not drawn
    expect(byName['More than one pooled alternative base']).toMatchObject({ x: [10], y: [3] })
  })

  it('bands sit on the second axis under the positions; the axis range comes from the data', () => {
    const { figure } = buildFigure(small, rows, bases, extent, startState(bases), LIGHT)
    const band = figure.data[figure.data.length - 1]
    expect(band).toMatchObject({ type: 'bar', base: [1], x: [49], yaxis: 'y2', marker: { color: LIGHT.band1 }, text: ['gene_x'] })
    expect(extent).toEqual([10, 50])
    expect(figure.layout.xaxis!.range).toEqual([10 - 0.03 * 40, 50 + 0.03 * 40])
    expect(figure.layout.yaxis).toMatchObject({ domain: [0.27, 1], range: [0, 3 * 1.08] })
  })

  it('above 300 points the pooled markers get smaller', () => {
    const many = file({ Variant_Key: [...Array(301).keys()].map((i) => `R:${i + 1}:A>G`), Position: [...Array(301).keys()].map((i) => i + 1),
                        Ref: Array(301).fill('A'), Alt: Array(301).fill('G'), Pooled_Samples: Array(301).fill(1),
                        Individual_Carriers: Array(301).fill(0) }, [])
    const all = rowsOf(many.positions) as GenomeRow[]
    const { figure } = buildFigure(many, all, ['G'], extentOf(all, many), startState(['G']), LIGHT)
    expect(figure.data[0].marker).toMatchObject({ size: 8, opacity: 0.8 })  // 9 below 300 points; 8 is the least size (increment 10)
    expect(figure.layout.yaxis).toMatchObject({ domain: [0, 1] })  // no bands
  })

  it('a position range, a base switched off and the selected ring', () => {
    const state = { ...startState(bases), from: 15, bases: new Set(['T', 'A']), selected: 'R:20:C>T' }
    const { figure, shown } = buildFigure(small, rows, bases, extent, state, LIGHT)
    expect(shown.map((row) => row.Position)).toEqual([20, 30])
    expect(figure.data.find((trace) => trace.name === 'Selected')).toMatchObject({ x: [20], y: [2], marker: { color: LIGHT.select } })
    expect(genomeScope(state, shown.length, rows.length, extent)).toEqual({ text: '2 of 4 variant positions shown (positions 15–50).', partial: true })
    expect(genomeView(state, shown).notes).toEqual(['Positions: 15 to end', 'Alternative bases: T, A', 'Sources: pooled samples, individual sequences'])
  })

  it('the panel says what is not known instead of a made-up value', () => {
    expect(variantFacts(rows[1])).toEqual([['Position', '20'], ['Reference > alternative', 'C > T'], ['Pooled samples reporting', '0'],
      ['Individual sequences carrying', '2'], ['Gene or region', 'Not annotated'], ['Protein change', 'Not available'],
      ['Changes over time', 'Not modeled (no repeated observations)']])
    expect(variantFacts(rows[3])[2]).toEqual(['Pooled samples reporting', 'Not available'])
  })

  it('reads the saved preview files: every position with evidence is drawn', () => {
    for (const saved of [combined, study]) {
      expect(isGenomePositions(saved)).toBe(true)
      const data = saved as unknown as GenomePositions
      const all = rowsOf(data.positions) as GenomeRow[]
      const list = baseList(all)
      const { figure } = buildFigure(data, all, list, extentOf(all, data), startState(list), LIGHT)
      const drawn = new Set(figure.data.filter((trace) => /^Alternative base/.test(String(trace.name))).flatMap((trace) => trace.customdata as string[]))
      expect([...drawn].sort()).toEqual(all.map((row) => String(row.Variant_Key)).sort())
    }
  })
})

// Review findings B5-BT-3 and B5-BT-4 (build step 4 repair).
describe('genome_positions: exactly the stored series, and an uploaded band name printed as written', () => {
  it('the saved file draws one series per base and evidence type and the annotated bands; nothing else', () => {
    const data = combined as unknown as GenomePositions
    const all = rowsOf(data.positions) as GenomeRow[]
    const list = baseList(all)
    const { figure } = buildFigure(data, all, list, extentOf(all, data), startState(list), LIGHT)
    expect(figure.data.map((trace) => [trace.name ?? null, trace.type])).toEqual([
      ['Alternative base A (pooled)', 'scatter'], ['Alternative base A (individual)', 'scatter'], ['Alternative base C (pooled)', 'scatter'],
      ['Alternative base C (individual)', 'scatter'], ['Alternative base G (individual)', 'scatter'], ['Alternative base T (pooled)', 'scatter'],
      [null, 'bar'], [null, 'bar']])
  })

  it('a band name with markup is escaped in its label and its hover', () => {
    const named = file(small.positions as unknown as Record<string, unknown[]>, [['<b>gene</b>', 1, 50]])
    const { figure } = buildFigure(named, rows, bases, extentOf(rows, named), startState(bases), LIGHT)
    const band = figure.data.find((trace) => trace.type === 'bar')!
    expect(band.text).toEqual(['&lt;b&gt;gene&lt;/b&gt;'])
    expect(band.hovertemplate).toBe('&lt;b&gt;gene&lt;/b&gt;: 1–50<extra></extra>')
  })
})
