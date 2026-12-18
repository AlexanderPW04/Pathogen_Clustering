// The narrow layout (fitNarrow, under 560 px) with dense data: many legend entries, many category rows and
// 80-character site names (findings D-2, D-3 and D-4 of the step-5 dense check, 2026-12-17).
import { describe, expect, it } from 'vitest'
import { fitNarrow, shortLabel } from './Plot'
import { plotText } from './plotText'
import { LIGHT } from './theme'
import { buildFigure as samplingFigure, sampleRows, siteOrder, START as SAMPLING_START } from './sampling/buildFigure'
import combinedMeta from './__fixtures__/combined/meta.json'
import type { ChartMeta } from './types'

const longName = (index: number) =>
  `Synthetic Sewershed ${String(index).padStart(2, '0')} with a deliberately long invented descriptive name with a`

describe('the legend of a narrow plot with many entries', () => {
  it('gets no more room than the plot is tall, which is all Plotly draws of it (the rest scrolls)', () => {
    const data = Array.from({ length: 44 }, (_, index) => ({ name: `${index % 4}:A>G at ${longName(index)}`, x: [1] }))
    const figure = { data, layout: { height: 430, margin: { t: 32, b: 60 } } }
    const plotHeight = 430 - 32 - 60
    const narrow = fitNarrow(true, figure, 0, 330)
    expect(narrow.height).toBe(430 + plotHeight)  // before: 430 + 20 px x 44 rows = 1310
    expect(narrow.margin!.b).toBe(60 + plotHeight)
    // the expanded view keeps its height: plot and legend get half of it each
    const expanded = fitNarrow(true, figure, 0, 330, false)
    expect(expanded.height).toBe(430)
    expect(expanded.margin!.b).toBe(60 + Math.floor(plotHeight / 2))
    // a short legend keeps one row of 20 px per legend row, as before
    expect(fitNarrow(true, { data: data.slice(0, 2).map((trace, index) => ({ ...trace, name: `s${index}` })), layout: figure.layout }, 0, 330).height)
      .toBe(450)
  })
})

describe('the y axis of a narrow plot', () => {
  it('keeps every name of a category axis (the estimated-change chart), and fewer ticks on a number axis', () => {
    const labels = Array.from({ length: 12 }, (_, index) => `${index * 8 + 5}:A>G`)
    const category = fitNarrow(true, { data: [], layout: { yaxis: { type: 'category', categoryarray: labels } } }, 0, 330)
    expect(category.yaxis).not.toHaveProperty('nticks')
    expect(category.yaxis!.categoryarray).toEqual(labels)
    expect(fitNarrow(true, { data: [], layout: { yaxis: { title: { text: 'VAF' } } } }, 0, 330).yaxis!.nticks).toBe(5)
  })

  it('shortens listed site names to 55 % of the plot width from their end, so 80-character sites stay apart', () => {
    const rows = sampleRows(Array.from({ length: 14 }, (_, index) => ({
      Sample_ID: `S${index}`, Sample_Type: 'Pooled sample', Collection_Date: '2026-03-01', Location_Name: longName(index) })))
    const { figure } = samplingFigure(rows, siteOrder(rows), SAMPLING_START, combinedMeta as unknown as ChartMeta, LIGHT)
    const wide = fitNarrow(false, figure, 0, 1200).yaxis!.ticktext as string[]
    expect(wide).toEqual(siteOrder(rows).map(plotText))  // wide: the whole names, as before
    const ticks = fitNarrow(true, figure, 0, 330).yaxis!.ticktext as string[]
    expect(ticks[0]).toBe('Synthetic Sewershed 00 with a…')
    expect(new Set(ticks).size).toBe(14)  // every site still has its own label
    expect(ticks.every((text) => text.length * 6 <= 330 * 0.55 + 6)).toBe(true)
    expect(figure.layout.yaxis!.ticktext).toEqual(wide)  // the chart's own layout is not changed
  })

  it('never cuts an escaped letter in two and leaves a short name as it is', () => {
    expect(shortLabel('North', 162)).toBe('North')
    const escaped = plotText(`${'a'.repeat(25)}<b>&tail of a long name`)
    expect(shortLabel(escaped, 162)).toBe(`${'a'.repeat(25)}&lt;…`)  // 26 of 27 letters, "&lt;" being one
  })
})
