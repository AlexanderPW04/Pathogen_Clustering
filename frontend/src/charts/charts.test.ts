// The shared pieces of the chart layer that need no page: the light theme (equal to the colours the charts used
// before, static/charts/core.js), the escaping of uploaded text, the Plotly settings, the narrow layout, the CSV,
// and the guards over the chart files the server stores (the saved files of the preview results in __fixtures__).
import { describe, expect, it } from 'vitest'
import { PLOT_CONFIG, fitNarrow } from './Plot'
import { csvText } from './export'
import { failureSentence } from './mount'
import { formatInt, hoverLines, plotText } from './plotText'
import { LIGHT, baseLayout, siteStyles } from './theme'
import { isChartMeta, isDepthDistribution, isPcoa, isSamplingTimeline } from './types'
import combinedMeta from './__fixtures__/combined/meta.json'
import combinedDepth from './__fixtures__/combined/depth_distribution.json'
import combinedSampling from './__fixtures__/combined/sampling_timeline.json'
import combinedPcoa from './__fixtures__/combined/pcoa.json'
import studyMeta from './__fixtures__/study/meta.json'
import studyDepth from './__fixtures__/study/depth_distribution.json'
import studySampling from './__fixtures__/study/sampling_timeline.json'
import studyPcoa from './__fixtures__/study/pcoa.json'

describe('the light chart theme', () => {
  it('has the colours the charts were drawn with before, except the two increment 10 changes (zero line, font)', () => {
    // Increment 10 (DESIGN.md 5.3): the x axis line and the zero line take DESIGN's --chart-zero #8a96a3 (it was the
    // grid colour #e6eaee, 1.2:1 on white), and the text is IBM Plex Sans, the page's face (rulings F23 item 9).
    // The old ring role ("#fff") is the paper now. theme.test.tsx holds LIGHT and DARK equal to the tokens.
    expect(LIGHT).toEqual({
      paper: '#ffffff', ink: '#1b2430', muted: '#556270', grid: '#e6eaee', zero: '#8a96a3', hoverBg: '#ffffff',
      hoverBorder: '#b9c6d2', select: '#0d6b75', selectFill: 'rgba(13,107,117,0.12)', highlight: '#e34948',
      unknown: '#8a8985', excluded: '#c9c8c3', band1: '#e6eaee', band2: '#d3d2cd', meanBand: 'rgba(27,36,48,0.10)',
      bandAlpha: 0.12,
      font: '"IBM Plex Sans", "IBM Plex Sans Fallback", system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    })
    const layout = baseLayout(LIGHT)
    expect(layout.font).toEqual({ family: LIGHT.font, size: 12, color: '#1b2430' })
    expect(layout.hoverlabel).toEqual({ bgcolor: '#ffffff', bordercolor: '#b9c6d2', font: { family: LIGHT.font, color: '#1b2430', size: 13 }, align: 'left' })
  })

  it('gives every site of the server\'s list its colour in order, and an unknown site the grey Python fixes', () => {
    const style = siteStyles({ charts: [], sites: ['A', 'B'], categorical: ['#111111', '#222222'], other_gray: '#8a8985' }, LIGHT)
    expect(style('A')).toEqual({ color: '#111111', symbol: 'circle' })
    expect(style('B')).toEqual({ color: '#222222', symbol: 'circle' })
    expect(style('elsewhere')).toEqual({ color: '#8a8985', symbol: 'circle' })
    const many = siteStyles({ charts: [], sites: ['A', 'B', 'C'], categorical: ['#111111', '#222222'] }, LIGHT)
    expect(many('C')).toEqual({ color: '#111111', symbol: 'square' })  // the palette repeats with the next symbol
  })
})

describe('text placed in a chart', () => {
  it('escapes uploaded text, so markup prints as written and never becomes a link', () => {
    expect(plotText('<a href="https://x">S</a><b>')).toBe('&lt;a href=&#34;https://x&#34;&gt;S&lt;/a&gt;&lt;b&gt;')
    expect(plotText("O'Hare & <North>")).toBe('O&#39;Hare &amp; &lt;North&gt;')
    expect(plotText(null)).toBe('')
  })

  it('writes hover text as a bold title and "label: value" lines, leaving out empty values but not 0', () => {
    expect(hoverLines('Sample <S1>', [['Site', 'A&B'], ['Count', 0], ['Missing', null], ['Blank', '']]))
      .toBe('<b>Sample &lt;S1&gt;</b><br>Site: A&amp;B<br>Count: 0')
  })

  it('says "Not available" for a missing number, never 0', () => {
    expect(formatInt(null)).toBe('Not available')
    expect(formatInt(undefined)).toBe('Not available')
    expect(formatInt(0)).toBe('0')
    expect(formatInt(1234.4)).toBe('1,234')
  })
})

describe('Plotly settings', () => {
  it('removes Plotly\'s own image button and keeps Plotly\'s own resize handler off', () => {
    expect(PLOT_CONFIG.modeBarButtonsToRemove).toEqual(['toImage', 'lasso2d', 'autoScale2d', 'hoverCompareCartesian',
                                                        'hoverClosestCartesian', 'toggleSpikelines'])
    expect(PLOT_CONFIG.responsive).toBe(false)
    expect(PLOT_CONFIG.displaylogo).toBe(false)
  })

  it('on a narrow plot puts the legend under the chart and makes room for each row of it (increment 10)', () => {
    // Before increment 10 the room was 20 px per legend ENTRY under a legend at y -0.14 (it could lie over the x
    // axis title), left margin 50; DESIGN 5.3: 20 px per legend ROW in the margin under the axis, left margin <= 48.
    const figure = { data: [{ name: 'a' }, { name: 'b' }, { name: 'c', showlegend: false }, {}], layout: { height: 380, margin: { l: 64, r: 16, t: 16, b: 60 } } }
    // wide: two legend entries, so the chart grows by the mode bar's row (the legend's own row, theme.test.tsx)
    expect(fitNarrow(false, figure)).toMatchObject({ ...figure.layout, height: 412, autosize: true, margin: { l: 64, r: 16, t: 32, b: 60 } })
    const narrow = fitNarrow(true, figure, 0, 300)
    expect(narrow.height).toBe(400)  // two short names: one row
    expect(narrow.margin).toEqual({ l: 48, r: 8, t: 32, b: 80 })
    expect(narrow.legend).toEqual({ orientation: 'h', x: 0, xanchor: 'left', yref: 'container', y: 0, yanchor: 'bottom', font: { size: 10 } })
    expect(figure.layout.height).toBe(380)  // the chart's own layout is not changed
  })
})

describe('the CSV of the displayed data', () => {
  it('writes notes, header and rows with CRLF; a missing value is an empty cell, 0 stays 0; formulas are disarmed', () => {
    expect(csvText(['Scale: log'], ['A', 'B'], [[0, null], ['=SUM(1)', 'x,"y"'], ['-5', '-x']]))
      .toBe('# Scale: log\r\nA,B\r\n0,\r\n\'=SUM(1),"x,""y"""\r\n-5,\'-x\r\n')
  })
})

describe('the sentence beside the static chart when the interactive one is not shown', () => {
  it('names the reason, says when the result has expired, and shows a "not available" sentence as it stands', () => {
    expect(failureSentence(new Error('the chart library did not load')))
      .toBe('The interactive chart could not be shown (the chart library did not load). The static chart below shows the same result.')
    expect(failureSentence(Object.assign(new Error('These results are no longer available.'), { expired: true })))
      .toBe('These results are no longer available. The static chart below still shows the original result.')
    expect(failureSentence(Object.assign(new Error('Nothing to draw.'), { unavailable: true }))).toBe('Nothing to draw.')
  })
})

describe('guards over the chart files the server stores', () => {
  it('accept the saved files of the preview results', () => {
    for (const meta of [combinedMeta, studyMeta]) expect(isChartMeta(meta)).toBe(true)
    for (const depth of [combinedDepth, studyDepth]) expect(isDepthDistribution(depth)).toBe(true)
    for (const sampling of [combinedSampling, studySampling]) expect(isSamplingTimeline(sampling)).toBe(true)
    for (const pcoa of [combinedPcoa, studyPcoa]) expect(isPcoa(pcoa)).toBe(true)
  })

  it('refuse a file of another form: wrong chart, columns of different lengths, an error answer', () => {
    expect(isDepthDistribution(combinedPcoa)).toBe(false)
    expect(isPcoa(combinedDepth)).toBe(false)
    expect(isSamplingTimeline({ samples: { ...combinedSampling.samples, Sample_ID: ['only one'] } })).toBe(false)
    expect(isChartMeta({ error: 'These results are no longer available.', expired: true })).toBe(false)
    expect(isChartMeta(null)).toBe(false)
  })
})

// The words of the old chart modules (static/charts, deleted in increment 9h), extracted before they were deleted.
import chartStrings from './__fixtures__/chart_strings.json'

/** The code without its comments, so that words kept only in a comment do not count as drawn (review finding
 *  B5-BT-6): block comments, JSX comments and line comments that start a line or follow a space. */
const withoutComments = (text: string) => text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '$1')

describe('the old charts\' words are all in the new chart code', () => {
  const sources = Object.entries(import.meta.glob('./**/*.{ts,tsx}', { query: '?raw', import: 'default', eager: true }) as Record<string, string>)
    .filter(([name]) => !name.includes('.test.')).map(([, text]) => withoutComments(text)).join('\n')
  const built = chartStrings.built as Record<string, string>
  const notCarried = chartStrings.not_carried as Record<string, string>

  it('every sentence, control label, CSV note line and failure text', () => {
    const all = Object.values(chartStrings.strings).flat()
    expect(all.length).toBeGreaterThan(400)
    const missing = all.filter((text) => !(text in notCarried) && !sources.includes(text in built ? built[text] : text))
    expect(missing).toEqual([])
    for (const reason of Object.values(notCarried)) expect(reason.length).toBeGreaterThan(20)
  })

  it('the failure sentences and the table sentence are there word for word', () => {
    for (const words of ['The interactive chart could not be shown (', '). The static chart below shows the same result.',
                         ' The static chart below still shows the original result.', 'the chart library did not load',
                         'Download report version of this chart (PNG, full analysis)', 'Preparing…', 'The chart could not be saved: ']) {
      expect(sources).toContain(words)
    }
  })
})
