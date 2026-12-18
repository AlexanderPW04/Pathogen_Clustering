// The sampling timeline's figure: one row per site, individual sequences at +0.15 and pooled samples at -0.15,
// an open marker for a sample excluded by quality control, the selected sample ringed, and samples without a date
// left out of the plot (never put at a made-up date).
import { describe, expect, it } from 'vitest'
import { rowsOf } from '../data'
import { LIGHT } from '../theme'
import type { SamplingTimeline } from '../types'
import { NO_SITE, START, buildFigure, sampleFacts, sampleRows, siteOrder } from './buildFigure'
import { samplingScope, samplingView } from './rows'
import combinedMeta from '../__fixtures__/combined/meta.json'
import combinedSampling from '../__fixtures__/combined/sampling_timeline.json'

const meta = combinedMeta
const timeline = (samples: Record<string, unknown[]>) => sampleRows(rowsOf((samples as SamplingTimeline['samples'])))
const rows = timeline({
  Sample_ID: ['I1', 'P1', 'P2', 'P3', 'U1'],
  Sample_Type: ['Individual sequence', 'Pooled sample', 'Pooled sample', 'Pooled sample', 'Pooled sample'],
  Collection_Date: ['2026-03-01', '2026-03-02', '2026-03-05', '2026-03-09', null],
  Location_Name: ['B site', 'B site', null, 'A site', 'A site'],
  Analysis_Included: [true, true, false, true, true],
})
const dated = rows.filter((row) => row.Collection_Date)
const sites = siteOrder(dated)

describe('sampling_timeline buildFigure', () => {
  it('orders the sites by name with "(no location)" last, and leaves the sample without a date out', () => {
    expect(sites).toEqual(['A site', 'B site', NO_SITE])
    const { shown } = buildFigure(dated, sites, START, meta, LIGHT)
    expect(shown.map((row) => row.Sample_ID)).toEqual(['I1', 'P1', 'P2', 'P3'])
    expect(samplingScope(shown.length, dated.length, sites.length).text).toBe('4 of 4 dated sample(s) shown across 3 site(s).')
  })

  it('puts individual sequences 0.15 above and pooled samples 0.15 below their site, excluded ones open', () => {
    const { figure } = buildFigure(dated, sites, START, meta, LIGHT)
    const byName = Object.fromEntries(figure.data.map((trace) => [trace.name, trace]))
    expect(Object.keys(byName)).toEqual(['Individual sequence', 'Pooled sample', 'Pooled sample (excluded by QC)'])
    expect(byName['Individual sequence'].y).toEqual([1 + 0.15])           // I1 at B site (row 1)
    expect(byName['Pooled sample'].y).toEqual([1 - 0.15, 0 - 0.15])       // P1 at B site, P3 at A site
    expect(byName['Pooled sample (excluded by QC)'].y).toEqual([2 - 0.15]) // P2 without a site
    expect(byName['Pooled sample (excluded by QC)'].marker).toMatchObject({ symbol: 'circle-open', line: { width: 1.6 } })
    expect(byName['Individual sequence'].marker).toMatchObject({ symbol: 'triangle-up', color: meta.categorical[2] })
    expect(byName['Pooled sample'].customdata).toEqual(['P1', 'P3'])
    expect(figure.layout.yaxis).toMatchObject({ tickvals: [0, 1, 2], ticktext: ['A site', 'B site', NO_SITE], autorange: 'reversed' })
  })

  it('rings the selected sample and escapes uploaded site names in the tick labels', () => {
    const marked = timeline({ Sample_ID: ['S1'], Sample_Type: ['Pooled sample'], Collection_Date: ['2026-01-01'],
                              Location_Name: ['<b>North</b> & co'], Analysis_Included: [true] })
    const { figure } = buildFigure(marked, siteOrder(marked), { ...START, selected: 'S1' }, meta, LIGHT)
    const ring = figure.data.find((trace) => trace.name === 'Selected')!
    expect(ring).toMatchObject({ x: ['2026-01-01'], y: [-0.15], showlegend: false, marker: { symbol: 'circle-open', color: '#0d6b75' } })
    expect((figure.layout.yaxis as { ticktext: string[] }).ticktext).toEqual(['&lt;b&gt;North&lt;/b&gt; &amp; co'])
  })

  it('filters by site and date; nothing left gives no point at all, and the CSV holds the shown rows', () => {
    const state = { ...START, sites: new Set(['A site']), start: '2026-03-08' }
    const { shown, shownSites } = buildFigure(dated, sites, state, meta, LIGHT)
    expect(shown.map((row) => row.Sample_ID)).toEqual(['P3'])
    expect(shownSites).toEqual(['A site'])
    const view = samplingView(state, shown)
    expect(view.notes).toEqual(['Sites: A site', 'Dates: 2026-03-08 to last'])
    expect(view.rows).toEqual([['P3', 'Pooled sample', 'A site', '2026-03-09', null, null, null, true]])
    const none = buildFigure(dated, sites, { ...START, sites: new Set() }, meta, LIGHT)
    expect(none.figure.data).toEqual([])
    expect(none.shown).toEqual([])
  })

  it('the selection panel says "Not recorded" for missing facts, never a made-up value', () => {
    expect(sampleFacts(rows[4])).toEqual([['Type', 'Pooled sample'], ['Site', 'A site'], ['Collection date', 'Not recorded'],
      ['Date as supplied', 'Not recorded'], ['Date precision', 'Not recorded'], ['Location precision', 'Not recorded'],
      ['Included in the analysis', 'Yes']])
  })

  it('reads the saved preview file: every dated sample is drawn once', () => {
    const all = sampleRows(rowsOf(combinedSampling.samples as unknown as SamplingTimeline['samples']))
    const withDate = all.filter((row) => row.Collection_Date)
    const { figure } = buildFigure(withDate, siteOrder(withDate), START, meta, LIGHT)
    expect(figure.data.flatMap((trace) => trace.customdata as string[]).sort())
      .toEqual(withDate.map((row) => String(row.Sample_ID)).sort())
  })
})

// Review finding B5-BT-3 (build step 4 repair): exactly the stored series, nothing computed in the browser.
describe('sampling_timeline: exactly the stored series', () => {
  it('the saved file draws one series per sample kind and nothing else', () => {
    const all = sampleRows(rowsOf(combinedSampling.samples as unknown as SamplingTimeline['samples']))
    const withDate = all.filter((row) => row.Collection_Date)
    const { figure } = buildFigure(withDate, siteOrder(withDate), START, meta, LIGHT)
    expect(figure.data.map((trace) => [trace.name, trace.mode]))
      .toEqual([['Individual sequence', 'markers'], ['Pooled sample', 'markers'], ['Pooled sample (excluded by QC)', 'markers']])
  })
})
