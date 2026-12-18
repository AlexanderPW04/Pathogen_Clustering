// The PCoA chart's figure from the stored axes: points at the stored coordinates, the share of each axis as stored
// (x 100, one decimal), the fixed date scale, the selected sample in the highlight colour, the method note with the
// exploratory label, and the honest "not available" state of a result without axes (ruling F20, PRE1).
import { describe, expect, it, vi } from 'vitest'
import { LIGHT } from '../theme'
import type { Pcoa } from '../types'
import { NO_AXES, buildFigure, pcoaSamples, startState } from './buildFigure'
import { load } from './PcoaChart'
import { methodNote, pcoaScope, pcoaView, sampleFacts } from './rows'
import combinedMeta from '../__fixtures__/combined/meta.json'
import combinedPcoa from '../__fixtures__/combined/pcoa.json'
import studyPcoa from '../__fixtures__/study/pcoa.json'
import studyMeta from '../__fixtures__/study/meta.json'

const data = combinedPcoa as Pcoa
const samples = pcoaSamples(data)

describe('pcoa buildFigure', () => {
  it('draws each sample at its stored coordinates on the chosen axes, one trace per site in the site colours', () => {
    const state = startState(data)
    expect(state).toEqual({ x: 0, y: 1, color: 'site', selected: null })
    const figure = buildFigure(data, samples, state, combinedMeta, LIGHT)
    const xs = figure.data.flatMap((trace) => trace.x as number[])
    const ys = figure.data.flatMap((trace) => trace.y as number[])
    const positions = figure.data.flatMap((trace) => trace.customdata as number[])
    expect(positions.map((p) => data.axes[0][p])).toEqual(xs)
    expect(positions.map((p) => data.axes[1][p])).toEqual(ys)
    expect(figure.data.map((trace) => (trace.marker as { color: string }).color))
      .toEqual(figure.data.map((trace) => combinedMeta.categorical[combinedMeta.sites.indexOf(String(trace.name))]))
    expect((figure.layout.xaxis as { title: { text: string } }).title.text)
      .toBe(`PCoA axis 1 (${(data.explained[0] * 100).toFixed(1)}% of positive eigenvalues)`)
  })

  it('colours by date with the fixed scale, an undated sample open and grey', () => {
    const undated = { ...data, samples: { ...data.samples, Collection_Date: [null, ...data.samples.Collection_Date.slice(1)] } }
    const figure = buildFigure(undated, pcoaSamples(undated), { ...startState(undated), color: 'date' }, combinedMeta, LIGHT)
    const [dated, open] = figure.data
    expect((dated.marker as { colorscale: unknown }).colorscale).toEqual([[0, '#cde2fb'], [0.5, '#3987e5'], [1, '#0d366b']])
    expect(open).toMatchObject({ name: 'No collection date', customdata: [0], marker: { symbol: 'circle-open', color: '#556270' } })
  })

  it('marks the selected sample with the highlight ring, and the panel lists every stored axis', () => {
    const figure = buildFigure(data, samples, { ...startState(data), selected: samples[2] }, combinedMeta, LIGHT)
    const ring = figure.data[figure.data.length - 1]
    expect(ring).toMatchObject({ name: 'Selected', x: [data.axes[0][2]], y: [data.axes[1][2]], hoverinfo: 'skip',
                                 marker: { size: 22, symbol: 'circle-open', color: '#e34948' } })
    expect(sampleFacts(data, samples[2]).map(([name]) => name)).toEqual(['Site', 'Collection date', ...data.axes.map((_, i) => `Axis ${i + 1}`)])
  })

  it('says what the method is, that it is exploratory, and that distances show no transmission', () => {
    expect(methodNote(data)).toBe(`${data.method}. Axes use positive eigenvalues only; ${data.negative_eigenvalues} negative `
      + 'eigenvalue(s) were reported, not corrected. Distances describe similarity of frequency profiles; they do not show transmission or clusters.')
    const exploratory = { ...data, method: 'Exploratory: PCoA of Jaccard distances', exploratory: true, negative_eigenvalues: 0 }
    expect(methodNote(exploratory)).toBe("Exploratory: PCoA of Jaccard distances — exploratory, not the paper's Yue-Clayton PCoA. "
      + 'Axes use positive eigenvalues only. Distances describe similarity of frequency profiles; they do not show transmission or clusters.')
    expect(pcoaScope(data, samples, startState(data)).text)
      .toBe(`${samples.length} samples; axes 1 and 2 of the ${data.axes.length} stored. Open markers: no collection date.`)
    const view = pcoaView(data, samples, startState(data))
    expect(view.header).toEqual(['Sample_ID', 'Location_Name', 'Collection_Date', ...data.axes.map((_, i) => `PCoA_${i + 1}`)])
    expect(view.rows[0]).toEqual([samples[0].id, samples[0].site, samples[0].date, ...data.axes.map((axis) => axis[0])])
  })

  it('a stored null coordinate stays missing: "Not available" in the panel, empty in the table, never 0', () => {
    const gap = { ...data, axes: data.axes.map((axis, i) => (i === 0 ? [null, ...axis.slice(1)] : axis)) }
    expect(sampleFacts(gap, pcoaSamples(gap)[0])[2]).toEqual(['Axis 1', 'Not available'])
    expect(pcoaView(gap, pcoaSamples(gap), startState(gap)).rows[0][3]).toBeNull()
    expect(buildFigure(gap, pcoaSamples(gap), startState(gap), combinedMeta, LIGHT).data.flatMap((t) => t.x as unknown[])).toContain(null)
  })
})

describe('a PCoA without axes (the saved study: 3 samples, no positive eigenvalue)', () => {
  it('is not drawn: load() ends with the honest sentence, marked "unavailable", so the static chart stays', async () => {
    expect(studyPcoa.axes).toEqual([])
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) =>
      new Response(JSON.stringify(String(url).endsWith('/meta.json') ? studyMeta : studyPcoa), { status: 200 }))
    const failure = await load('STUDY').then(() => null, (error) => error)
    expect(failure).toMatchObject({ message: NO_AXES, unavailable: true })
    expect(NO_AXES).toBe('The interactive chart is not available: no PCoA axis has a positive eigenvalue for this result, '
      + 'so there are no axes to draw. The static chart below shows the stored result.')
    vi.restoreAllMocks()
  })
})

// Review finding B5-BT-3 (build step 4 repair): exactly the stored series, nothing computed in the browser.
describe('pcoa: exactly the stored series', () => {
  it('the saved file draws one series per site and nothing else', () => {
    const figure = buildFigure(data, samples, startState(data), combinedMeta, LIGHT)
    expect(figure.data.map((trace) => [trace.name, trace.mode])).toEqual([['North Synthetic Sewershed', 'markers'], ['South Synthetic Sewershed', 'markers']])
  })
})
