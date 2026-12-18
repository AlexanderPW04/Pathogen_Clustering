// Increment 10, the chart theme (DESIGN.md 5.3 and 5.8): LIGHT and DARK equal the --chart-* tokens (one set of
// values, written for CSS and for Plotly); the colours Python fixes stay in both themes; the anatomy; a saved picture
// is LIGHT while the page is dark and keeps the present view; a theme change redraws with the same uirevision (the
// zoom stays) and a control change gives a new one (the zoom is reset as before).
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import tokensCss from '../styles/tokens.css?raw'
import { readTokens } from '../styles/contrast'
import { DARK, LIGHT, baseLayout, axis, pageTheme, type ChartTheme } from './theme'
import { exportFigure } from './export'
import { fitNarrow, legendRows } from './Plot'
import { DepthChart } from './depth/DepthChart'
import { buildFigure as pcoaFigure, pcoaSamples, startState as pcoaStart } from './pcoa/buildFigure'
import { buildFigure as vafDepthFigure, depthRows, START as VAF_DEPTH_START, WIDTH_COLORS } from './vaf_depth/buildFigure'
import { rowsOf } from './data'
import combinedMeta from './__fixtures__/combined/meta.json'
import combinedDepth from './__fixtures__/combined/depth_distribution.json'
import combinedPcoa from './__fixtures__/combined/pcoa.json'
import vafDepthFile from './__fixtures__/combined/vaf_depth.json'
import type { DepthRow } from './vaf_depth/buildFigure'
import type { VafDepth } from './types'

const combinedVafDepth = vafDepthFile as unknown as VafDepth
// Plotly's layout as a plain object, to read nested settings in the assertions
type Loose = Record<string, any>  // eslint-disable-line @typescript-eslint/no-explicit-any

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })

// theme.ts role -> token of tokens.css
const ROLE_TOKEN: Record<Exclude<keyof ChartTheme, 'font' | 'bandAlpha'>, string> = {
  paper: '--chart-paper', ink: '--chart-ink', muted: '--chart-muted', grid: '--chart-grid', zero: '--chart-zero',
  hoverBg: '--chart-hover-bg', hoverBorder: '--chart-hover-border', select: '--chart-select', selectFill: '--chart-select-fill',
  highlight: '--chart-highlight', unknown: '--chart-unknown', excluded: '--chart-excluded', band1: '--chart-band-1',
  band2: '--chart-band-2', meanBand: '--chart-mean-band',
}
// "rgba(13, 107, 117, 0.12)" and "rgba(13,107,117,.12)" are one colour
const colour = (value: string) => value.replace(/\s+/g, '').replace(/(\D)0?\.(\d)/g, '$10.$2').replace(/(\.\d*?)0+\)/, '$1)').toLowerCase()

describe('the chart theme and the tokens are one set of values', () => {
  const { light, dark } = readTokens(tokensCss)
  it('LIGHT equals the light --chart-* tokens and DARK the dark ones, role by role', () => {
    for (const [role, token] of Object.entries(ROLE_TOKEN)) {
      expect(colour(LIGHT[role as keyof typeof ROLE_TOKEN]), `${role} light`).toBe(colour(light[token]))
      expect(colour(DARK[role as keyof typeof ROLE_TOKEN]), `${role} dark`).toBe(colour(dark[token]))
    }
    // every --chart-* token but the veil (a CSS overlay only) has its role
    const names = Object.keys(light).filter((name) => name.startsWith('--chart-') && name !== '--chart-veil').sort()
    expect(names).toEqual(Object.values(ROLE_TOKEN).sort())
  })

  it('the chart text is the page\'s own face (IBM Plex Sans, the site\'s files), in both themes', () => {
    expect(LIGHT.font).toBe(light['--font-sans'])
    expect(DARK.font).toBe(light['--font-sans'])
    expect(LIGHT.font.startsWith('"IBM Plex Sans"')).toBe(true)
  })

  it('has the design\'s values (DESIGN.md 2.2)', () => {
    expect(LIGHT).toMatchObject({ paper: '#ffffff', ink: '#1b2430', muted: '#556270', grid: '#e6eaee', zero: '#8a96a3',
                                  select: '#0d6b75', highlight: '#e34948', unknown: '#8a8985', bandAlpha: 0.12 })
    expect(DARK).toMatchObject({ paper: '#16202a', ink: '#e6ecf2', muted: '#a7b4c2', grid: '#26333f', zero: '#6f8293',
                                 select: '#7fd4db', highlight: '#e34948', unknown: '#8a8985', bandAlpha: 0.22 })
  })

  it('pageTheme follows data-theme on <html>', () => {
    document.documentElement.setAttribute('data-theme', 'dark')
    expect(pageTheme()).toBe(DARK)
    document.documentElement.setAttribute('data-theme', 'light')
    expect(pageTheme()).toBe(LIGHT)
    document.documentElement.removeAttribute('data-theme')
    expect(pageTheme()).toBe(LIGHT)
  })
})

describe('the anatomy (DESIGN.md 5.3)', () => {
  it('x: a line in the zero colour, ticks outside, no grid; y: grid and zero line; 12 px text, 13 px hover', () => {
    for (const theme of [LIGHT, DARK]) {
      const layout = baseLayout(theme, { xaxis: axis(theme, 'X'), yaxis: axis(theme, 'Y'), xaxis2: axis(theme, ''),
                                         legend: { font: { size: 11 } } }) as Loose
      expect(layout.xaxis).toMatchObject({ showgrid: false, showline: true, linecolor: theme.zero, ticks: 'outside', zerolinecolor: theme.zero })
      expect(layout.xaxis2).toMatchObject({ showgrid: false, linecolor: theme.zero })
      expect(layout.yaxis).toMatchObject({ showgrid: true, gridcolor: theme.grid, zerolinecolor: theme.zero })
      expect(layout.xaxis.title).toEqual({ text: 'X', font: { size: 12, color: theme.ink } })
      expect(layout.xaxis.tickfont).toEqual({ size: 12, color: theme.muted })
      expect(layout.font).toEqual({ family: theme.font, size: 12, color: theme.ink })
      expect(layout.hoverlabel).toMatchObject({ bgcolor: theme.hoverBg, bordercolor: theme.hoverBorder, font: { size: 13, color: theme.ink } })
      expect(layout.legend).toMatchObject({ bgcolor: 'rgba(0,0,0,0)', font: { size: 12, color: theme.ink } })  // a chart's 11 px is not kept
      expect(layout.modebar).toEqual({ bgcolor: 'rgba(0,0,0,0)', color: theme.muted, activecolor: theme.select })
      expect([layout.paper_bgcolor, layout.plot_bgcolor]).toEqual([theme.paper, theme.paper])
    }
  })

  it('keeps every colour Python fixes in both themes, with the muted edge; the theme changes only its own roles', () => {
    const rows = depthRows(rowsOf(combinedVafDepth.points) as DepthRow[])
    // The 'Frequency by depth' view is the one that draws the three width classes (the default view draws none).
    const state = { ...VAF_DEPTH_START, view: 'vaf' as const }
    for (const theme of [LIGHT, DARK]) {
      const { figure } = vafDepthFigure(combinedVafDepth, rows, state, combinedMeta, theme)
      const classes = figure.data.filter((trace) => String(trace.name).startsWith('95% interval'))
      expect(classes).toHaveLength(3)
      expect(classes.map((trace) => (trace.marker as { color: string }).color)).toEqual(WIDTH_COLORS)
      for (const trace of classes) expect((trace.marker as { line: unknown }).line).toEqual({ color: theme.muted, width: 1 })
      const pcoa = pcoaFigure(combinedPcoa, pcoaSamples(combinedPcoa), pcoaStart(combinedPcoa), combinedMeta, theme)
      for (const trace of pcoa.data.filter((item) => item.name !== 'Selected')) {
        expect(combinedMeta.categorical).toContain((trace.marker as { color: string }).color)
        expect((trace.marker as { line: unknown }).line).toEqual({ color: theme.muted, width: 1 })
        expect((trace.marker as { size: number }).size).toBeGreaterThanOrEqual(8)
      }
    }
  })
})

describe('an x-axis title on a narrow plot', () => {
  it('is broken into two lines with the same words when it is wider than the plot, and left alone otherwise', () => {
    const title = 'Estimated slope, log-odds per 30 days (95% CI)'
    const narrow = fitNarrow(true, { data: [], layout: { xaxis: { title: { text: title, font: { size: 12 } } } } }, 0, 300)
    const text = (narrow.xaxis!.title as { text: string }).text
    expect(text).toBe('Estimated slope, log-odds<br>per 30 days (95% CI)')
    expect(text.replace('<br>', ' ')).toBe(title)
    expect((narrow.xaxis!.title as { font: object }).font).toEqual({ size: 12 })
    expect((fitNarrow(false, { data: [], layout: { xaxis: { title: { text: title } } } }).xaxis!.title as { text: string }).text).toBe(title)
    expect((fitNarrow(true, { data: [], layout: { xaxis: { title: { text: 'Collection date' } } } }, 0, 300).xaxis!.title as { text: string }).text)
      .toBe('Collection date')
  })
})

describe('the legend rows of a narrow plot (DESIGN.md 5.3; the layout itself: charts.test.ts)', () => {
  it('counts the rows the names take in the width', () => {
    expect(legendRows(['a', 'b'], 300)).toBe(1)
    expect(legendRows(['x'.repeat(40), 'y'.repeat(40), 'z'.repeat(40)], 300)).toBe(3)
    expect(fitNarrow(false, { data: [{ name: 'a' }], layout: {} }).showlegend).toBe(false)  // one entry: no legend
    // Wide: the legend is a row of its own under the mode bar's row (32 px from the chart's top), placed in the
    // chart's own coordinates, and the chart grows by that row; yref is always written, so a legend coming back from a
    // narrow layout is not left where the narrow one was.
    expect(fitNarrow(false, { data: [{ name: 'a' }, { name: 'b' }], layout: { height: 368 } }, 7))
      .toMatchObject({ uirevision: 7, showlegend: true, height: 400, margin: { t: 32 },
                       legend: { orientation: 'h', x: 0, xanchor: 'left', yref: 'container', y: 1 - 32 / 400, yanchor: 'top' } })
    expect(fitNarrow(false, { data: [{ name: 'a' }], layout: { height: 368 } }).height).toBe(368)  // no legend: no row
    // The expanded view (review findings S2/S9): its height is the room the sheet has; the legend does not add to it.
    const two = { data: [{ name: 'a' }, { name: 'b' }], layout: { height: 600 } }
    expect(fitNarrow(true, two, 0, 300).height).toBe(620)
    expect(fitNarrow(true, two, 0, 300, false).height).toBe(600)
    expect(fitNarrow(false, two, 0, 900, false).height).toBe(600)
    expect(fitNarrow(true, { data: [{ name: 'a' }, { name: 'b' }], layout: {} }, 3, 300))
      .toMatchObject({ uirevision: 3, xaxis: { nticks: 4 }, yaxis: { nticks: 5 } })
  })
})

describe('a saved picture is light (rulings F9) and shows the present view', () => {
  it('the export figure is the LIGHT one with the live axis ranges, box selection and hidden series of the page\'s plot', () => {
    const state = { ...VAF_DEPTH_START }
    const rows = depthRows(rowsOf(combinedVafDepth.points) as DepthRow[])
    const dark = vafDepthFigure(combinedVafDepth, rows, state, combinedMeta, DARK).figure
    const light = vafDepthFigure(combinedVafDepth, rows, state, combinedMeta, LIGHT).figure
    // the plot on the dark page, zoomed by the visitor, one series hidden, a box selection on the first trace
    const shown = { data: dark.data.map((trace, index) => ({ ...trace, ...(index === 0 ? { selectedpoints: [1, 2] } : {}),
                                                             ...(index === 1 ? { visible: 'legendonly' } : {}) })),
                    layout: { ...dark.layout, xaxis: { ...dark.layout.xaxis, range: [2, 2.3] }, yaxis: { ...dark.layout.yaxis, range: [0.05, 0.1] } } }
    const picture = exportFigure(shown as never, light) as { data: Record<string, unknown>[]; layout: Loose }
    expect(picture.layout.paper_bgcolor).toBe('#ffffff')
    expect(picture.layout.font.color).toBe(LIGHT.ink)
    expect(picture.layout.xaxis).toMatchObject({ range: [2, 2.3], autorange: false, linecolor: LIGHT.zero })
    expect(picture.layout.yaxis).toMatchObject({ range: [0.05, 0.1], autorange: false, gridcolor: LIGHT.grid })
    expect(picture.data[0].selectedpoints).toEqual([1, 2])
    expect(picture.data[1].visible).toBe('legendonly')
    expect(picture.data.map((trace) => trace.x)).toEqual(light.data.map((trace) => trace.x))  // the same numbers
    expect(JSON.stringify(picture)).not.toContain(DARK.paper)
  })
})

// The depth chart in jsdom with a stand-in for Plotly that records each drawing.
function fakePlotly() {
  const drawn: { layout: Loose }[] = []
  return {
    drawn,
    react: vi.fn((element: HTMLElement & Record<string, unknown>, data: unknown, layout: Record<string, unknown>) => {
      drawn.push({ layout })
      Object.assign(element, { data, layout, _fullLayout: { margin: {} } })
      element.on ??= vi.fn()
      element.removeAllListeners ??= vi.fn()
      return Promise.resolve(element)
    }),
    relayout: vi.fn(() => Promise.resolve()), purge: vi.fn(), toImage: vi.fn(() => Promise.resolve('data:,')),
  }
}
class NoResize { observe() {} disconnect() {} }
async function settle() {
  for (let i = 0; i < 5; i += 1) await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)) })
}

describe('a theme change keeps the view; a control change starts a new one', () => {
  let plotly: ReturnType<typeof fakePlotly>
  beforeEach(() => {
    plotly = fakePlotly()
    vi.stubGlobal('Plotly', plotly)
    vi.stubGlobal('ResizeObserver', NoResize)
    document.documentElement.setAttribute('data-theme', 'light')
    document.documentElement.setAttribute('data-theme-preference', 'light')
    document.body.innerHTML = '<div id="island"></div>'
  })
  afterEach(() => { vi.unstubAllGlobals(); document.documentElement.removeAttribute('data-theme') })

  it('redraws in DARK with the same uirevision, then a new uirevision when the scale changes; nothing is stored or fetched', async () => {
    const stored = vi.spyOn(Storage.prototype, 'setItem')
    const fetched = vi.spyOn(globalThis, 'fetch')
    const root = createRoot(document.getElementById('island')!)
    await act(async () => { root.render(createElement(DepthChart, { meta: combinedMeta, data: combinedDepth, onDrawn: () => {}, onError: () => {} })) })
    await settle()
    expect(plotly.drawn).toHaveLength(1)
    const first = plotly.drawn[0].layout
    expect(first.paper_bgcolor).toBe(LIGHT.paper)

    // the visitor (or the system) switches to dark: what core.ts writes on <html>
    await act(async () => {
      document.documentElement.setAttribute('data-theme', 'dark')
      document.documentElement.setAttribute('data-theme-preference', 'dark')
    })
    await settle()
    expect(plotly.drawn).toHaveLength(2)
    const dark = plotly.drawn[1].layout
    expect(dark.paper_bgcolor).toBe(DARK.paper)
    expect(dark.uirevision).toBe(first.uirevision)  // Plotly keeps the zoom and the box selection
    expect(dark.xaxis.range).toEqual(first.xaxis.range)  // and the view the state sets is the same

    // a control: the Scale select (the old chart redrew here and its zoom was reset)
    const scale = [...document.querySelectorAll('select')].find((select) => select.getAttribute('aria-label') === 'Scale'
      || select.closest('.ichart-field')?.textContent?.startsWith('Scale'))!
    await act(async () => { scale.value = 'linear'; scale.dispatchEvent(new Event('change', { bubbles: true })) })
    await settle()
    const changed = plotly.drawn[plotly.drawn.length - 1].layout
    expect(changed.uirevision).toBe(first.uirevision + 1)
    expect(changed.paper_bgcolor).toBe(DARK.paper)
    expect(stored).not.toHaveBeenCalled()
    expect(fetched).not.toHaveBeenCalled()
    await act(async () => root.unmount())
  })
})
