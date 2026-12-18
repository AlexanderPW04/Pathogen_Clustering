// The chart islands in a jsdom page, with a stand-in for window.Plotly that records what it is asked to draw.
// Proved here: the container contract of mount.ts (loading, then ready with the static chart hidden, or failed with
// it shown and the same sentences as before), that an island holds no form and only type="button" buttons, and that
// Plot.tsx draws with the shared settings, follows its box and cleans up after itself.
// What a person sees, and that every number equals the old charts', is checked in Chrome (checks/chart_numbers.mjs).
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Plot, PLOT_CONFIG } from './Plot'
import { mountCharts } from './mount'
import { DepthChart } from './depth/DepthChart'
import { DARK, LIGHT } from './theme'
import combinedMeta from './__fixtures__/combined/meta.json'
import combinedDepth from './__fixtures__/combined/depth_distribution.json'

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })

/** A stand-in for Plotly: react() marks the element as drawn and gives it the event methods Plotly adds. */
function fakePlotly() {
  const drawn: { data: unknown; layout: Record<string, unknown>; config: unknown }[] = []
  const plotly = {
    drawn,
    react: vi.fn((element: HTMLElement & Record<string, unknown>, data: unknown, layout: Record<string, unknown>, config: unknown) => {
      drawn.push({ data, layout, config })
      element.data = data
      element.layout = layout
      element._fullLayout = { margin: {} }
      element.on ??= vi.fn()
      element.removeAllListeners ??= vi.fn()
      return Promise.resolve(element)
    }),
    relayout: vi.fn(() => Promise.resolve()),
    purge: vi.fn(),
    toImage: vi.fn(() => Promise.resolve('data:image/png;base64,')),
  }
  return plotly
}

let observers: { observe: ReturnType<typeof vi.fn>; disconnect: ReturnType<typeof vi.fn>; fire: () => void }[] = []
class FakeResizeObserver {
  observe = vi.fn()
  disconnect = vi.fn()
  constructor(callback: () => void) { observers.push({ observe: this.observe, disconnect: this.disconnect, fire: callback }) }
}

async function settle() {
  for (let i = 0; i < 5; i += 1) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)) })
}

let plotly: ReturnType<typeof fakePlotly>
beforeEach(() => {
  plotly = fakePlotly()
  observers = []
  vi.stubGlobal('Plotly', plotly)
  vi.stubGlobal('ResizeObserver', FakeResizeObserver)
  document.body.innerHTML = ''
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** A page with one depth chart as templates/index.html writes it (macro show_figure). */
const FIGURE = '<figure class="has-ichart"><p class="figure-title"><strong>Read depth</strong></p>' +
  '<div class="ichart no-print" data-chart="depth_distribution" data-results="R1" data-title="Read depth" hidden></div>' +
  '<div class="static-figure"><img src="data:image/png;base64," alt="Read depth. c"></div>' +
  '<figcaption><p>c</p><a class="no-print static-png" href="/results/R1/depth.png">Download chart (PNG)</a></figcaption></figure>'

function serveFiles(files: Record<string, unknown>) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
    const name = String(url).replace(/^.*\/chart-data\/(.*)\.json$/, '$1')
    return name in files ? new Response(JSON.stringify(files[name]), { status: 200 })
      : new Response(JSON.stringify({ error: 'These results are no longer available.', expired: true }), { status: 404 })
  })
}

describe('mount.ts: the container contract', () => {
  it('draws the chart, hides the static chart and renames its link; asks only for the two chart files', async () => {
    const fetched = serveFiles({ meta: combinedMeta, depth_distribution: combinedDepth })
    document.body.innerHTML = FIGURE
    mountCharts(document)  // jsdom has no IntersectionObserver: every chart is drawn at once
    await settle()
    const container = document.querySelector<HTMLElement>('.ichart')!
    expect(container.dataset.state).toBe('ready')
    expect(container.hidden).toBe(false)
    expect(document.querySelector<HTMLElement>('.static-figure')!.hidden).toBe(true)
    expect(document.querySelector('a.static-png')!.textContent).toBe('Download report version of this chart (PNG, full analysis)')
    expect(fetched.mock.calls.map(([url]) => String(url)).sort())
      .toEqual(['/results/R1/chart-data/depth_distribution.json', '/results/R1/chart-data/meta.json'])
    expect(plotly.react).toHaveBeenCalledTimes(1)
    expect(window.ichartTimings!.depth_distribution).toBeDefined()
  })

  it('keeps the static chart with the old sentence when the library did not load', async () => {
    vi.stubGlobal('Plotly', undefined)
    document.body.innerHTML = FIGURE
    mountCharts(document)
    await settle()
    const container = document.querySelector<HTMLElement>('.ichart')!
    expect(container.dataset.state).toBe('failed')
    expect(container.textContent).toBe('The interactive chart could not be shown (the chart library did not load). The static chart below shows the same result.')
    expect(document.querySelector<HTMLElement>('.static-figure')!.hidden).toBe(false)
    expect(document.querySelector('a.static-png')!.textContent).toBe('Download chart (PNG)')
  })

  it('keeps the static chart with the server\'s own words when the result has expired', async () => {
    serveFiles({})
    document.body.innerHTML = FIGURE.replace('R1', 'R2')  // another result: the files of R1 are kept from the first test
    mountCharts(document)
    await settle()
    expect(document.querySelector<HTMLElement>('.ichart')!.dataset.state).toBe('failed')
    expect(document.querySelector('.ichart-notice')!.textContent)
      .toBe('These results are no longer available. The static chart below still shows the original result.')
    expect(document.querySelector<HTMLElement>('.static-figure')!.hidden).toBe(false)
  })

  it('leaves alone a container whose chart it does not know', async () => {
    serveFiles({ meta: combinedMeta })
    document.body.innerHTML = FIGURE.replace('depth_distribution', 'not_a_chart')
    mountCharts(document)
    await settle()
    expect(document.querySelector<HTMLElement>('.ichart')!.dataset.state).toBeUndefined()
  })
})

describe('an island never sends a form', () => {
  it('the depth chart: no <form>, every button type="button", every field labelled', async () => {
    document.body.innerHTML = '<div id="island"></div>'
    const root = createRoot(document.getElementById('island')!)
    await act(async () => {
      root.render(createElement(DepthChart, { meta: combinedMeta, data: combinedDepth, onDrawn: () => {}, onError: () => {} }))
    })
    await settle()
    const island = document.getElementById('island')!
    expect(island.querySelector('form')).toBeNull()
    const buttons = [...island.querySelectorAll('button')]
    // Reset view, Chart menu, the CSV download (since increment 11 the PNG and SVG downloads are items of the chart
    // menu, drawn only while it is open: chartframe.test.tsx)
    expect(buttons.map((button) => button.textContent)).toEqual(['Reset view', 'Chart menu', 'Download displayed data (CSV)'])
    for (const button of buttons) expect(button.getAttribute('type')).toBe('button')
    for (const field of island.querySelectorAll<HTMLElement>('input, select')) {
      const labelled = field.getAttribute('aria-label') || (field.id && island.querySelector(`label[for="${field.id}"]`))
      expect(labelled, field.outerHTML).toBeTruthy()
    }
    await act(async () => root.unmount())
  })
})

describe('Plot.tsx', () => {
  it('draws with the shared settings, names the plot by the scope sentence, follows its box, and cleans up', async () => {
    document.body.innerHTML = '<div id="island"></div><p id="scope">What it shows</p>'
    const root = createRoot(document.getElementById('island')!)
    const figure = { data: [{ type: 'bar' as const, name: 'a', x: [1], y: [2] }], layout: { height: 300 } }
    await act(async () => { root.render(createElement(Plot, { figure, label: 'A chart', describedBy: 'scope' })) })
    await settle()
    const element = document.querySelector<HTMLElement>('.ichart-plot')!
    expect(element.getAttribute('role')).toBe('img')
    expect(element.getAttribute('aria-label')).toBe('A chart')
    expect(element.getAttribute('aria-describedby')).toBe('scope')
    expect(plotly.drawn[0].config).toBe(PLOT_CONFIG)
    expect(plotly.drawn[0].layout).toMatchObject({ height: 300, autosize: true })
    expect(observers).toHaveLength(1)
    expect(observers[0].observe).toHaveBeenCalledWith(element)

    // The same figure again: no new drawing (a redraw would reset the zoom a person chose).
    await act(async () => { root.render(createElement(Plot, { figure, label: 'A chart', describedBy: 'scope' })) })
    expect(plotly.react).toHaveBeenCalledTimes(1)

    // A wider box: after the pause only the width is given to Plotly.
    vi.useFakeTimers()
    Object.defineProperty(element, 'clientWidth', { configurable: true, value: 900 })
    observers[0].fire()
    vi.advanceTimersByTime(119)
    expect(plotly.relayout).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1)
    expect(plotly.relayout).toHaveBeenCalledWith(element, { width: 900 })
    vi.useRealTimers()

    const on = (element as unknown as { on: ReturnType<typeof vi.fn> }).on
    expect(on).toHaveBeenCalledWith('plotly_click', expect.any(Function))
    await act(async () => root.unmount())
    expect(plotly.purge).toHaveBeenCalledWith(element)
    expect(observers[0].disconnect).toHaveBeenCalled()
    expect((element as unknown as { removeAllListeners: ReturnType<typeof vi.fn> }).removeAllListeners).toHaveBeenCalledWith('plotly_click')
  })
})

describe('what a reset of the zoom goes back to', () => {
  // As Plotly 2.35.2 does: the ranges of the first drawing are kept on the axis, whatever is drawn after it.
  type Axis = { range: unknown[]; autorange?: boolean | string; _rangeInitial0?: unknown; _rangeInitial1?: unknown }
  const axis = (kept: Axis | undefined, next: Axis): Axis => ({ _rangeInitial0: kept ? kept._rangeInitial0 : next.range[0],
                                                               _rangeInitial1: kept ? kept._rangeInitial1 : next.range[1], ...next })
  let drawnAxes: { xaxis: Axis; yaxis: Axis }
  const start = (name: 'xaxis' | 'yaxis') => [drawnAxes[name]._rangeInitial0, drawnAxes[name]._rangeInitial1]

  it('is the view drawn now: after a control gave the chart another range, not the first range; a theme change keeps it', async () => {
    let next: { xaxis: Axis; yaxis: Axis } = { xaxis: { range: [1.3, 2.4] }, yaxis: { range: [0, 3], autorange: true } }
    let kept: typeof drawnAxes | undefined
    const react = plotly.react.getMockImplementation()!
    plotly.react.mockImplementation((element, data, layout, config) => {
      const drawing = react(element, data, layout, config)
      drawnAxes = { xaxis: axis(kept?.xaxis, next.xaxis), yaxis: axis(kept?.yaxis, next.yaxis) }
      kept = drawnAxes
      Object.assign(element._fullLayout as object, drawnAxes)
      return drawing
    })
    document.body.innerHTML = '<div id="island"></div>'
    const root = createRoot(document.getElementById('island')!)
    const draw = async (viewKey: number) => {
      await act(async () => { root.render(createElement(Plot, { figure: { data: [], layout: {} }, viewKey, label: 'A chart', describedBy: 'scope' })) })
      await settle()
    }
    await draw(1)
    expect([start('xaxis'), start('yaxis')]).toEqual([[1.3, 2.4], [undefined, undefined]])
    next = { xaxis: { range: [0, 260] }, yaxis: { range: [0, 90], autorange: false } }  // "Scale: Linear", another mutation
    await draw(2)
    expect([start('xaxis'), start('yaxis')]).toEqual([[0, 260], [0, 90]])
    next = { xaxis: { range: [65, 195], autorange: false }, yaxis: next.yaxis }  // zoomed in, then the theme changes
    await draw(2)
    expect(start('xaxis')).toEqual([0, 260])
    next = { xaxis: { range: ['2026-03-05', '2026-03-31'], autorange: 'max' }, yaxis: next.yaxis }  // only a first date chosen
    await draw(3)
    expect(start('xaxis')).toEqual(['2026-03-05', undefined])
    await act(async () => root.unmount())
  })
})

// ---------------------------------------------------------------------------------------------------------------
// All seven charts on one page, from the saved synthetic preview files (results_combined).
// ---------------------------------------------------------------------------------------------------------------
import combinedSampling from './__fixtures__/combined/sampling_timeline.json'
import combinedPcoa from './__fixtures__/combined/pcoa.json'
import combinedVafDepth from './__fixtures__/combined/vaf_depth.json'
import combinedGenome from './__fixtures__/combined/genome_positions.json'
import combinedSeries from './__fixtures__/combined/vaf_series.json'
import combinedSeriesChunk from './__fixtures__/combined/vaf_series/0.json'
import combinedLongitudinal from './__fixtures__/combined/longitudinal.json'
import combinedLongitudinalChunk from './__fixtures__/combined/longitudinal/0.json'

const SEVEN = ['longitudinal', 'genome_positions', 'vaf_series', 'sampling_timeline', 'depth_distribution', 'vaf_depth', 'pcoa']
const ALL_FILES = {
  meta: combinedMeta, depth_distribution: combinedDepth, sampling_timeline: combinedSampling, pcoa: combinedPcoa,
  vaf_depth: combinedVafDepth, genome_positions: combinedGenome, vaf_series: combinedSeries, 'vaf_series/0': combinedSeriesChunk,
  longitudinal: combinedLongitudinal, 'longitudinal/0': combinedLongitudinalChunk,
}
/** Waits until no chart is loading any more (each loads its own code and files). */
async function allSettled() {
  for (let i = 0; i < 100 && [...document.querySelectorAll<HTMLElement>('.ichart')].some((chart) => chart.dataset.state === 'loading'); i += 1) await settle()
  await settle()
}
const sevenFigures = (results: string) => SEVEN.map((name) => FIGURE.replace('depth_distribution', name).replace('R1', results)).join('')

describe('the seven charts on one page', () => {
  it('all are drawn, none holds a form, every button is type="button" and every field is labelled', async () => {
    serveFiles(ALL_FILES)
    document.body.innerHTML = sevenFigures('R7')
    mountCharts(document)
    await allSettled()
    const states = [...document.querySelectorAll<HTMLElement>('.ichart')].map((chart) => `${chart.dataset.chart} ${chart.dataset.state}`)
    expect(states).toEqual(SEVEN.map((name) => `${name} ready`))
    expect(document.querySelector('.ichart form')).toBeNull()
    for (const button of document.querySelectorAll('.ichart button')) expect(button.getAttribute('type'), button.outerHTML).toBe('button')
    for (const field of document.querySelectorAll<HTMLElement>('.ichart input, .ichart select')) {
      const labelled = field.getAttribute('aria-label') || (field.id && document.querySelector(`label[for="${field.id}"]`)) || field.closest('label')
      expect(labelled, field.outerHTML).toBeTruthy()
    }
  })

  it('every scroll box is a named region the keyboard reaches, and every plot is described by its sentence', async () => {
    serveFiles(ALL_FILES)
    document.body.innerHTML = sevenFigures('R8')
    mountCharts(document)
    await allSettled()
    const boxes = [...document.querySelectorAll<HTMLElement>('.ichart-scroll')]
    expect(boxes.length).toBe(1)  // the estimated changes of the changes-over-time chart
    for (const box of boxes) {
      expect(box.getAttribute('role')).toBe('region')
      expect(box.getAttribute('tabindex')).toBe('0')
      expect((box.getAttribute('aria-label') || '').length).toBeGreaterThanOrEqual(8)
    }
    const plots = [...document.querySelectorAll<HTMLElement>('.ichart-plot')]
    expect(plots.length).toBe(8)  // the changes-over-time chart has two
    for (const plot of plots) {
      const sentence = document.getElementById(plot.getAttribute('aria-describedby') || '')
      expect(sentence, plot.getAttribute('aria-label')!).not.toBeNull()
      expect(sentence!.classList.contains('ichart-scope')).toBe(true)
      expect(sentence!.textContent!.length).toBeGreaterThan(8)
    }
  })
})

// Review finding B5-BT-5 (build step 4 repair): a saved picture is light (rulings F9) for EVERY chart, also while the
// page is dark: each chart hands the export its LIGHT figure, not the one drawn on the page.
describe('a zoom of the genome chart and its fields', () => {
  it('a zoom in or out writes From and To; a reset empties them and shows the whole genome (toolbar, menu, double click)', async () => {
    serveFiles(ALL_FILES)
    for (const [index, reset] of [{ 'xaxis.range': [12.45, 102.55], 'yaxis.range': [0, 6.48] }, { 'xaxis.autorange': true }].entries()) {
      document.body.innerHTML = FIGURE.replace('depth_distribution', 'genome_positions').replace('R1', `R2${index}`)
      mountCharts(document)
      await allSettled()
      const chart = document.querySelector<HTMLElement>('.ichart')!
      const region = chart.querySelector('select')!
      await act(async () => {
        region.value = '0'
        region.dispatchEvent(new Event('change', { bubbles: true }))
      })
      const on = (chart.querySelector('.ichart-plot') as unknown as { on: ReturnType<typeof vi.fn> }).on
      const relayout = on.mock.calls.find(([name]) => name === 'plotly_relayout')![1] as (event: object) => void
      const fields = () => [...chart.querySelectorAll<HTMLInputElement>('input[type="number"]')].map((field) => field.value)
      const shown = () => (plotly.drawn.at(-1)!.layout.xaxis as { range: number[] }).range
      await act(async () => relayout({ 'xaxis.range[0]': 34.975, 'xaxis.range[1]': 80.025, 'yaxis.range[0]': 1.6, 'yaxis.range[1]': 4.9 }))
      expect(fields()).toEqual(['35', '80'])
      expect(shown()).toEqual([35, 80])
      await act(async () => relayout(reset))
      expect(fields()).toEqual(['', ''])
      expect(region.value).toBe('')
      expect(shown()[0]).toBeLessThan(35)
      expect(shown()[1]).toBeGreaterThan(80)
    }
  })
})

describe('the note under the sampling timeline', () => {
  it('a sample without a date is neither drawn nor listed, and the note says so (rulings F28 item 5)', async () => {
    const columns = combinedSampling.samples as Record<string, unknown[]>
    const samples = Object.fromEntries(Object.entries(columns).map(([name, values]) =>
      [name, [...values, name === 'Sample_ID' ? 'NO-DATE' : name === 'Collection_Date' ? null : values[0]]]))
    serveFiles({ ...ALL_FILES, sampling_timeline: { ...combinedSampling, samples } })
    document.body.innerHTML = FIGURE.replace('depth_distribution', 'sampling_timeline').replace('R1', 'R30')
    mountCharts(document)
    await allSettled()
    const note = [...document.querySelectorAll('.ichart > p.help')].find((p) => p.textContent!.startsWith('Triangles:'))!
    expect(note.textContent).toMatch(/ 1 sample\(s\) without a date are not drawn and not listed in the data table\.$/)
    const details = document.querySelector<HTMLDetailsElement>('details.more')!
    await act(async () => { details.open = true; details.dispatchEvent(new Event('toggle')) })
    expect(details.textContent).not.toContain('NO-DATE')
    expect(details.querySelectorAll('tbody tr').length).toBe(columns.Sample_ID.length)
  })
})

describe('a picture saved from a dark page', () => {
  afterEach(() => document.documentElement.removeAttribute('data-theme'))

  it('is drawn in the light theme for every plot of the seven charts, while the plots on the page are dark', async () => {
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    document.documentElement.setAttribute('data-theme', 'dark')
    serveFiles(ALL_FILES)
    document.body.innerHTML = sevenFigures('R9')
    mountCharts(document)
    await allSettled()
    const menus = [...document.querySelectorAll<HTMLButtonElement>('button.ichart-menu')]
    expect(menus.length).toBe(8)  // the changes-over-time chart has two plots
    for (const plot of document.querySelectorAll<HTMLElement & { layout: Record<string, unknown> }>('.ichart-plot')) {
      expect(plot.layout.paper_bgcolor).toBe(DARK.paper)
    }
    for (const [index, menu] of menus.entries()) {
      menu.focus()
      await act(async () => { menu.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })) })
      await settle()
      const png = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((item) => item.textContent === 'Download current chart (PNG)')!
      await act(async () => png.click())
      await settle()
      expect(plotly.toImage).toHaveBeenCalledTimes(index + 1)
      const [figure] = plotly.toImage.mock.calls[index] as unknown as [{ layout: Record<string, any> }]  // eslint-disable-line @typescript-eslint/no-explicit-any
      const chart = menu.closest<HTMLElement>('.ichart')!.dataset.chart
      expect(figure.layout.paper_bgcolor, chart).toBe(LIGHT.paper)
      expect(figure.layout.plot_bgcolor, chart).toBe(LIGHT.paper)
      expect(figure.layout.font.color, chart).toBe(LIGHT.ink)
    }
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')  // the page is not changed
  })
})

describe('the changes-over-time re-run', () => {
  const answer = { settings: { end: null, min_depth: 150, sites: null, start: null }, results: combinedLongitudinal.results,
                   curves: {}, families: { 'Pooled samples': 2 }, removed: 0, elapsed_seconds: 1.2 }

  async function page(results: string, reply: () => Promise<Response>) {
    const fetched = serveFiles(ALL_FILES)
    const original = fetched.getMockImplementation()!
    fetched.mockImplementation(async (url, init) => (init?.method === 'POST' ? reply() : original(url, init)))
    document.body.innerHTML = FIGURE.replace('depth_distribution', 'longitudinal').replace('R1', results)
    mountCharts(document)
    await allSettled()
    const settings = document.querySelector<HTMLElement>('.ichart-settings')!
    const depth = settings.querySelector<HTMLInputElement>('input[type="number"]')!
    depth.value = '150'
    await act(async () => { depth.dispatchEvent(new Event('change')) })
    return { fetched, settings }
  }
  const button = (root: ParentNode, words: string) =>
    [...root.querySelectorAll<HTMLButtonElement>('button')].find((item) => item.textContent === words)!

  it('sends the chosen settings to the existing route, says what it is doing, and labels the results it then shows', async () => {
    let answerNow: (response: Response) => void = () => {}
    const { fetched, settings } = await page('R9', () => new Promise((resolve) => { answerNow = resolve }))
    expect(settings.querySelector('.ichart-notice')!.textContent)
      .toBe('Settings changed. Press "Re-run analysis" to fit the models with them; the results shown still come from: Original analysis.')
    await act(async () => { button(settings, 'Re-run analysis').click() })
    const post = fetched.mock.calls.find(([, init]) => init?.method === 'POST')!
    expect(post[0]).toBe('/results/R9/longitudinal/rerun')
    expect(post[1]).toMatchObject({ method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
                                    body: '{"sites":null,"start":null,"end":null,"min_depth":150}' })
    expect(button(settings, 'Re-run analysis').disabled).toBe(true)
    expect(settings.querySelector('[role="status"]')!.textContent)
      .toBe('Re-running the models on the server… 0 s. The current results stay visible.')
    await act(async () => { answerNow(new Response(JSON.stringify(answer), { status: 200 })) })
    await settle()
    expect(button(settings, 'Re-run analysis').disabled).toBe(false)
    expect(settings.querySelector('[role="status"]')!.textContent).toBe('Re-run finished in 1.2 s with all sites, all dates, minimum read depth 150.')
    const note = document.querySelector<HTMLElement>('.ichart-notice.rerun')!
    expect(note.hidden).toBe(false)
    expect(note.textContent).toBe('Showing re-run results. Settings: all sites, all dates, minimum read depth 150. Benjamini-Hochberg adjusted '
      + "p-values use this re-run's 2 tests (pooled samples). The report, the workbook, and the other charts still describe the original "
      + 'analysis. Show original analysis')
    expect(document.querySelector('.model-summary')!.textContent).toContain('Results fromRe-run: all sites, all dates, minimum read depth 150')
    expect(button(settings, 'Show original analysis').hidden).toBe(false)
    // The results shown come from the chosen settings: "Settings changed" is gone (rulings F28 item 4) ...
    const changed = settings.querySelector<HTMLElement>('.ichart-notice')!
    expect(changed.hidden).toBe(true)
    await act(async () => { button(note, 'Show original analysis').click() })
    expect(note.hidden).toBe(true)
    expect(changed.hidden).toBe(false)  // ... and is back beside the original results, which they did not make
    expect(document.querySelector('.model-summary')!.textContent).toContain('Results fromOriginal analysis')
    expect(button(settings, 'Show re-run results').hidden).toBe(false)
  })

  it('a refused re-run keeps the results shown and says why in the server\'s words', async () => {
    const { settings } = await page('R10', async () =>
      new Response(JSON.stringify({ error: 'The start date is after the end date.' }), { status: 400 }))
    await act(async () => { button(settings, 'Re-run analysis').click() })
    await settle()
    expect(settings.querySelector('[role="status"]')!.textContent).toBe('The start date is after the end date. The results shown are unchanged.')
    expect(document.querySelector<HTMLElement>('.ichart-notice.rerun')!.hidden).toBe(true)
    expect(button(settings, 'Re-run analysis').disabled).toBe(false)
  })
})

import { ChartFrame } from './ChartFrame'
import chartStrings from './__fixtures__/chart_strings.json'

describe('the data table under a chart', () => {
  it('says how many rows are displayed, in the old words, and lists at most 300 (missing as "—", 0 as 0)', async () => {
    for (const [count, sentence] of [[301, chartStrings.sentences[0]], [2, chartStrings.sentences[1]]] as const) {
      document.body.innerHTML = '<div id="island"></div>'
      const root = createRoot(document.getElementById('island')!)
      const rows = Array.from({ length: count }, (_, i) => [i === 0 ? null : i, 0])
      await act(async () => {
        root.render(createElement(ChartFrame, { label: 'A chart', toolbar: null, scope: { text: 'All rows.', partial: false },
          figure: { data: [], layout: {} }, lightFigure: () => ({ data: [], layout: {} }), viewKey: 1,
          view: () => ({ title: 't', notes: [], header: ['a', 'b'], rows }) }))
      })
      const details = document.querySelector<HTMLDetailsElement>('details.more')!
      await act(async () => { details.open = true; details.dispatchEvent(new Event('toggle')) })
      expect(details.querySelector('p.help')!.textContent).toBe(sentence)
      expect(details.querySelectorAll('tbody tr').length).toBe(Math.min(count, 300))
      expect([...details.querySelectorAll('tbody tr')[0].children].map((cell) => cell.textContent)).toEqual(['—', '0'])
      await act(async () => root.unmount())
    }
  })
})
