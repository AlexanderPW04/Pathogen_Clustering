// The one place for the colours and the layout every chart shares (DESIGN.md 5.3). Colours that Python fixes (site
// palettes in the chart data, base and category colours, the PCoA scale ...) are not here: they come with the data
// and stay the same in both themes (rulings F4). The theme changes only the chart's own roles below.
// The same values are the --chart-* tokens of styles/tokens.css; charts.test.ts keeps the two equal.
import { useSyncExternalStore } from 'react'
import type * as PlotlyTypes from 'plotly.js'
import { subscribe } from '../appearance/store'
import type { ChartMeta } from './types'

export type ChartTheme = {
  paper: string; ink: string; muted: string; grid: string; zero: string; hoverBg: string; hoverBorder: string
  select: string; selectFill: string; highlight: string; unknown: string; excluded: string
  band1: string; band2: string; meanBand: string
  bandAlpha: number  // the opacity of a band drawn in a series' own colour (a model's confidence band)
  font: string
}

// The page's own text face (tokens.css --font-sans): IBM Plex Sans from the site's files, then system faces.
const FONT = '"IBM Plex Sans", "IBM Plex Sans Fallback", system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'

export const LIGHT: ChartTheme = {
  paper: '#ffffff', ink: '#1b2430', muted: '#556270', grid: '#e6eaee', zero: '#8a96a3', hoverBg: '#ffffff',
  hoverBorder: '#b9c6d2', select: '#0d6b75', selectFill: 'rgba(13,107,117,0.12)', highlight: '#e34948',
  unknown: '#8a8985', excluded: '#c9c8c3', band1: '#e6eaee', band2: '#d3d2cd', meanBand: 'rgba(27,36,48,0.10)',
  bandAlpha: 0.12, font: FONT,
}

export const DARK: ChartTheme = {
  paper: '#16202a', ink: '#e6ecf2', muted: '#a7b4c2', grid: '#26333f', zero: '#6f8293', hoverBg: '#1d2935',
  hoverBorder: '#3e5062', select: '#7fd4db', selectFill: 'rgba(127,212,219,0.16)', highlight: '#e34948',
  unknown: '#8a8985', excluded: '#6b7480', band1: '#1d2935', band2: '#26333f', meanBand: 'rgba(230,236,242,0.14)',
  bandAlpha: 0.22, font: FONT,
}

// The theme the page shows now. One subscription to the appearance store for all the charts of a page (made
// when the first chart is drawn, ended when the last one goes); a change redraws every chart with the new theme.
const listeners = new Set<() => void>()
let stop: (() => void) | null = null
function onThemeChange(listener: () => void): () => void {
  listeners.add(listener)
  if (!stop) stop = subscribe(() => listeners.forEach((each) => each()))
  return () => {
    listeners.delete(listener)
    if (!listeners.size && stop) { stop(); stop = null }
  }
}
export const pageTheme = (): ChartTheme => (document.documentElement.getAttribute('data-theme') === 'dark' ? DARK : LIGHT)

/** For a chart: the theme of the page, redrawn when the visitor (or the system) changes it. */
export function useChartTheme(): ChartTheme {
  return useSyncExternalStore(onThemeChange, pageTheme)
}

type Axis = Partial<PlotlyTypes.LayoutAxis>
type Layout = Partial<PlotlyTypes.Layout> & Record<string, unknown>

/** The layout every chart starts from, with the anatomy of DESIGN 5.3: the x axis a line in the zero colour with
 *  ticks outside and no grid; the y axis a grid and a zero line; text 12 px (hover 13 px) in the page's face;
 *  a legend and a mode bar without a background of their own. A chart's own settings go in `extra`. */
export function baseLayout(theme: ChartTheme, extra: Partial<PlotlyTypes.Layout> = {}): Partial<PlotlyTypes.Layout> {
  const layout: Layout = {
    font: { family: theme.font, size: 12, color: theme.ink },
    paper_bgcolor: theme.paper, plot_bgcolor: theme.paper, hovermode: 'closest', dragmode: 'zoom',
    hoverlabel: { bgcolor: theme.hoverBg, bordercolor: theme.hoverBorder, font: { family: theme.font, color: theme.ink, size: 13 }, align: 'left' },
    margin: { l: 64, r: 16, t: 16, b: 60 },
    modebar: { bgcolor: 'rgba(0,0,0,0)', color: theme.muted, activecolor: theme.select },
    newselection: { line: { color: theme.select, width: 1, dash: 'dot' } },  // a box selection's outline
    ...extra,
    legend: { orientation: 'h', y: -0.2, x: 0, ...extra.legend, bgcolor: 'rgba(0,0,0,0)', font: { size: 12, color: theme.ink } },
  }
  for (const key of Object.keys(layout)) {
    const axisOf = layout[key] as Axis
    if (/^xaxis\d*$/.test(key)) {
      layout[key] = { ...axisOf, showgrid: false, showline: true, linecolor: theme.zero, zerolinecolor: theme.zero, ticks: 'outside',
                      tickcolor: theme.zero, ticklen: 4 }
    } else if (/^yaxis\d*$/.test(key)) {
      layout[key] = { ...axisOf, showgrid: axisOf.showgrid ?? true, gridcolor: theme.grid, zerolinecolor: theme.zero, showline: false }
    }
  }
  return layout
}

/** An axis with its title (12 px, ink) and ticks (12 px, muted); today's tick formats come in `extra`. */
export function axis(theme: ChartTheme, title: string, extra: Axis = {}): Axis {
  return { title: { text: title, font: { size: 12, color: theme.ink } }, automargin: true, ...extra,
           tickfont: { size: 12, color: theme.muted, ...extra.tickfont } }
}

/** Readable ticks for a log10 axis drawn on log10 values: 1, 10, 100, 1,000 ... (a short range also 2x and 5x). */
export function logTicks(minimum: number, maximum: number) {
  const values: number[] = []
  const text: string[] = []
  const steps = maximum - minimum < 2.5 ? [1, 2, 5] : [1]
  for (let power = Math.floor(minimum); power <= Math.ceil(maximum); power += 1) {
    for (const step of steps) {
      const value = Math.log10(step) + power
      if (value < minimum - 1e-9 || value > maximum + 1e-9) continue
      values.push(value)
      text.push((step * Math.pow(10, power)).toLocaleString('en-US'))
    }
  }
  return { tickmode: 'array' as const, tickvals: values, ticktext: text }
}

const SYMBOLS = ['circle', 'square', 'diamond', 'triangle-up', 'triangle-down', 'pentagon', 'hexagon', 'star']

/** One fixed colour and marker per sampling site in every chart, in the order the server lists the sites. */
export function siteStyles(meta: ChartMeta, theme: ChartTheme) {
  const palette = meta.categorical
  const styles = new Map<string, { color: string; symbol: string }>()
  meta.sites.forEach((site, index) => {
    styles.set(site, { color: palette[index % palette.length],
                       symbol: SYMBOLS[Math.floor(index / palette.length) % SYMBOLS.length] })
  })
  return (site: string) => styles.get(site) || { color: meta.other_gray || theme.unknown, symbol: 'circle' }
}

/** The 1 px edge of a mark filled with a colour Python fixes: muted, so its lightest and darkest steps stay visible
 *  on the paper of either theme (DESIGN 5.3; the colour itself is never changed). */
export const edge = (theme: ChartTheme) => ({ color: theme.muted, width: 1 })

/** Ticks 0..top in percent with no negative labels (unknown markers sit below 0 without a label). */
export function percentTicks(top: number) {
  const steps = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 25, 50]
  const step = steps.find((value) => top / value <= 6) || 50
  const values: number[] = []
  for (let value = 0; value <= top + 1e-9; value += step) values.push(Number(value.toFixed(6)))
  return { tickmode: 'array' as const, tickvals: values, ticktext: values.map((value) => `${value}%`) }
}
