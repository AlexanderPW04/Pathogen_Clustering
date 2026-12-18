// Our own small wrapper around Plotly. Plotly is the one copy the site already serves
// (static/vendor/plotly-basic-2.35.2.min.js, read here as window.Plotly); no Plotly package is bundled.
// The plot element is the Plotly chart itself; React draws only what is passed as children (the "nothing to show"
// overlay) next to what Plotly draws inside it.
import { useEffect, useRef, type ReactNode, type Ref } from 'react'
import type * as PlotlyTypes from 'plotly.js'
import type { Figure } from './types'

declare global {
  interface Window { Plotly?: typeof PlotlyTypes }
}

/** What startHere below reads and writes of one of Plotly's axes (the range its "Reset axes" button goes back to). */
type PlotAxis = { range: unknown[]; autorange?: boolean | string; _autorangeInitial?: boolean | string; _rangeInitial0?: unknown; _rangeInitial1?: unknown }

/** The element Plotly draws into, with what Plotly adds to it. */
export type PlotElement = HTMLDivElement & {
  data: PlotlyTypes.Data[]
  layout: Partial<PlotlyTypes.Layout>
  _fullLayout?: { margin?: { b?: number }; xaxis?: PlotAxis; yaxis?: PlotAxis }
  on(event: 'plotly_click', handler: (event: PlotlyTypes.PlotMouseEvent) => void): void
  on(event: 'plotly_selected', handler: (event: PlotlyTypes.PlotSelectionEvent | undefined) => void): void
  on(event: 'plotly_relayout', handler: (event: PlotlyTypes.PlotRelayoutEvent) => void): void
  removeAllListeners(event: string): void
}

// responsive is off on purpose: Plotly's own window-resize handler removes the height a chart was given (every
// chart then shrank to its box's minimum height after a resize). The ResizeObserver below follows the box instead.
// The image button is removed: the chart's own download buttons write the filters into the picture.
// The mode bar is always shown (not only on hover), so a touch user finds zoom and reset too. Its buttons cannot be
// reached with the keyboard (Plotly draws them as links without an address): a keyboard user zooms from the chart
// menu (pressZoom below). Moving the view sideways and the box selection have no keyboard way: the data table lists
// the values.
export const PLOT_CONFIG: Partial<PlotlyTypes.Config> = {
  responsive: false, displaylogo: false, scrollZoom: false, displayModeBar: true,
  modeBarButtonsToRemove: ['toImage', 'lasso2d', 'autoScale2d', 'hoverCompareCartesian', 'hoverClosestCartesian',
                           'toggleSpikelines'],
}

export type Zoom = 'in' | 'out' | 'reset'

/** Plotly's toolbar links have no name, so a screen reader would read them as empty links. They are hidden from it:
 *  the chart menu is the way for a keyboard and a screen reader (rulings F27 item 5). A mouse still uses them. */
export function hideToolbarFromReaders(plot: PlotElement | null) {
  plot?.querySelector('.modebar')?.setAttribute('aria-hidden', 'true')
}

/** What "Zoom in", "Zoom out" and "Reset zoom" of the chart menu do: a click on that button of the plot's own toolbar
 *  (data-attr and data-val are Plotly's names for it), so every kind of axis zooms exactly as it does with the mouse. */
export function pressZoom(plot: PlotElement | null, zoom: Zoom) {
  plot?.querySelector<HTMLElement>(`.modebar-btn[data-attr="zoom"][data-val="${zoom}"]`)?.click()
}

/** The ranges a reset (the toolbar's, the menu's, a double click) goes back to are those of the view drawn now. Plotly
 *  itself keeps the ranges of its very first drawing, so after a control gave the chart another scale or another range
 *  (a linear axis after a logarithmic one, a mutation with higher frequencies) a reset would show the wrong part. This
 *  is Plotly's own rule for the first drawing: an end that is found from the data is left open. */
function startHere(plot: PlotElement) {
  for (const axis of [plot._fullLayout?.xaxis, plot._fullLayout?.yaxis]) {
    if (!axis?.range) continue
    const auto = axis.autorange
    axis._autorangeInitial = auto
    axis._rangeInitial0 = auto === true || auto === 'min' || auto === 'max reversed' ? undefined : axis.range[0]
    axis._rangeInitial1 = auto === true || auto === 'max' || auto === 'min reversed' ? undefined : axis.range[1]
  }
}

const NARROW_PLOT = 560  // below this width (CSS pixels) the legend goes under the chart
// The legend's text size under NARROW_PLOT stays the 10 px it was (DESIGN 5.3): 12 px was to come only if the stress
// pages (more than eight sites, 80-character names) showed every legend wrapping without being cut, and at 360 px
// the PCoA legend cuts its seven longest names (one name alone is wider than the plot) at 12 px and at 10 px alike.
const NARROW_LEGEND_FONT = 10
const LEGEND_ROW = 20  // height of one row of the legend at that size
const MODE_BAR = 32  // the room the mode bar takes above the plot

const isNarrow = (plot: HTMLElement) => (plot.clientWidth || window.innerWidth) < NARROW_PLOT

/** The legend's entries: the named traces that are not left out of it and have something to draw (Plotly leaves a
 *  trace without points out of its legend). */
const legendNames = (figure: Figure) =>
  figure.data.filter((trace) => trace.name && trace.showlegend !== false && (trace.x ?? trace.y ?? [0]).length > 0)
    .map((trace) => String(trace.name))

/** About how many rows a horizontal legend of these names takes in this width (a name's width from its letters,
 *  plus the symbol and the gap Plotly draws). */
export function legendRows(names: string[], width: number, size = NARROW_LEGEND_FONT): number {
  let rows = 1
  let used = 0
  for (const name of names) {
    const text = name.replace(/<[^>]*>/g, '').replace(/&(#\d+|\w+);/g, 'x')
    const item = text.length * size * 0.56 + 44
    if (used && used + item > width) { rows += 1; used = 0 }
    used += item
  }
  return rows
}

/** An x-axis title that is wider than the narrow plot is broken into two lines at the space nearest its middle (the
 *  same words; Plotly draws <br> as a line break), so its end is not cut off. `room` is the plot's width in pixels. */
export function fitTitle(axis: Partial<PlotlyTypes.LayoutAxis> | undefined, room: number): Partial<PlotlyTypes.LayoutAxis> | undefined {
  const title = axis?.title as { text?: string } | undefined
  const text = title?.text
  if (!text || text.includes('<br>') || text.length * 12 * 0.56 <= room) return axis
  const middle = text.length / 2
  const spaces = [...text.matchAll(/ /g)].map((match) => match.index!)
  if (!spaces.length) return axis
  const at = spaces.reduce((best, index) => (Math.abs(index - middle) < Math.abs(best - middle) ? index : best))
  return { ...axis, title: { ...title, text: `${text.slice(0, at)}<br>${text.slice(at + 1)}` } } as Partial<PlotlyTypes.LayoutAxis>
}

/**
 * The layout for the plot's present width (DESIGN 5.2 item 4 and 5.3). A legend only for two or more entries: above
 * the plot, from its left edge and under the mode bar, when the plot is at least NARROW_PLOT wide; under it on a narrow plot, where the
 * chart grows by one LEGEND_ROW per row of the legend, the axes get fewer ticks and the left margin is at most 48 px.
 * With `grow` false (the expanded view, whose height is the room the dialog has) the chart keeps its height and the
 * legend's room is taken from the plot. `uirevision` is the chart's view key: Plotly keeps a zoom or a box selection as long as it is the same (a theme
 * change, a refit), and starts afresh when the chart makes a new view (a control changed). Always a new object that
 * asks for the container's width ("autosize"): Plotly writes into the layout it holds, and the chart's must stay.
 */
export function fitNarrow(narrow: boolean, figure: Figure, viewKey = 0, width = 0, grow = true): Partial<PlotlyTypes.Layout> {
  const { layout } = figure
  const names = legendNames(figure)
  const margin = layout.margin || {}
  // The mode bar is always shown at the top right: keep the room for it above the plot.
  const fitted: Partial<PlotlyTypes.Layout> = { ...layout, autosize: true, uirevision: viewKey, showlegend: names.length >= 2,
                                                 margin: { ...margin, t: Math.max(margin.t ?? 16, MODE_BAR) } }
  if (!narrow) {
    // The legend is a row of its own under the mode bar's row (else the mode bar lies over the legend's last
    // entries), placed from the top of the chart: Plotly then moves the plot down under it. The chart grows by the
    // mode bar's row so the plot keeps its height. yref is always set: Plotly would keep a narrow layout's 'container'.
    const height = (layout.height || 400) + (fitted.showlegend && grow ? MODE_BAR : 0)
    return { ...fitted, height,
             legend: { ...layout.legend, orientation: 'h', x: 0, xanchor: 'left', yref: 'container', y: 1 - MODE_BAR / height,
                       yanchor: 'top' } as Partial<PlotlyTypes.Legend> }
  }
  // Plotly 2.35 draws a legend under the plot at most as tall as the plot and scrolls the rest, so the room made for it
  // is never more than that (else a long legend left a blank band above it). In the expanded view (grow false) the
  // plot and the legend share the fixed height, so the legend gets at most half of it.
  const plotHeight = (layout.height || 400) - (fitted.margin?.t ?? MODE_BAR) - (margin.b ?? 60)
  const rows = LEGEND_ROW * (names.length >= 2 ? legendRows(names, (width || NARROW_PLOT) - 16) : 0)
  const room = Math.max(0, Math.min(rows, Math.floor(grow ? plotHeight : plotHeight / 2)))
  const yaxis = layout.yaxis || {}
  return { ...fitted, height: (layout.height || 400) + (grow ? room : 0),
           legend: { ...layout.legend, orientation: 'h', x: 0, xanchor: 'left', yref: 'container', y: 0, yanchor: 'bottom',
                     font: { ...layout.legend?.font, size: NARROW_LEGEND_FONT } } as Partial<PlotlyTypes.Legend>,
           margin: { ...fitted.margin, l: Math.min(margin.l ?? 64, 48), r: 8, b: (margin.b ?? 60) + room },
           xaxis: { ...fitTitle(layout.xaxis, (width || NARROW_PLOT) - 64), nticks: 4 },
           // A category axis keeps every name (nticks would let Plotly leave out most of them); listed tick names are
           // shortened to a little over half the plot's width (the hover and the data table keep the whole name).
           yaxis: { ...yaxis, ...(yaxis.type === 'category' ? {} : { nticks: 5 }),
                    ...(Array.isArray(yaxis.ticktext) ? { ticktext: yaxis.ticktext.map((text) => shortLabel(String(text), (width || NARROW_PLOT) * 0.55)) } : {}) } }
}

/** A tick name cut at its end with an ellipsis when it is wider than `room` pixels (12 px text, about 6 px a letter). The name is already
 *  escaped for Plotly (plotText), so an entity such as &amp; counts as one letter and is never cut in two. */
export function shortLabel(text: string, room: number): string {
  const letters = text.match(/&(#\d+|\w+);|[\s\S]/g) || []
  const most = Math.max(12, Math.floor(room / 6))
  return letters.length <= most ? text : `${letters.slice(0, most - 1).join('').trimEnd()}\u2026`
}

/**
 * The chart's view key (the zoom rule of DESIGN 5.3): a number that goes up whenever one of `inputs` changes (the
 * data and the state a chart's figure is made from: a control, a filter, Reset view, new data), and never with the
 * theme. It is the plot's uirevision, so a zoom survives a theme change, a refit and the expanded view, and is
 * reset exactly where the charts redrew before.
 */
export function useViewKey(inputs: unknown[]): number {
  const last = useRef<{ key: number; inputs: unknown[] }>({ key: 0, inputs: [] })
  const changed = last.current.key === 0 || inputs.length !== last.current.inputs.length
    || inputs.some((input, index) => !Object.is(input, last.current.inputs[index]))
  if (changed) last.current = { key: last.current.key + 1, inputs }
  return last.current.key
}

type PlotProps = {
  figure: Figure
  label: string                 // the plot's accessible name (role img)
  describedBy: string           // the id of the sentence that says what the plot shows now
  onClick?: (event: PlotlyTypes.PlotMouseEvent) => void
  onSelected?: (event: PlotlyTypes.PlotSelectionEvent | undefined) => void  // box select (undefined: cleared)
  onRelayout?: (event: PlotlyTypes.PlotRelayoutEvent) => void               // a zoom by the person, or a resize
  className?: string            // 'ichart-plot' (default) or 'ichart-plot compact'
  viewKey?: number              // the chart's view key (uirevision): see fitNarrow
  fixedHeight?: boolean         // the layout's height is all the room there is: the legend does not add to it
  onDrawn?: () => void          // after every drawing
  onError?: (error: unknown) => void
  plotRef?: Ref<PlotElement | null>
  children?: ReactNode
}

export function Plot({ figure, label, describedBy, onClick, onSelected, onRelayout, onDrawn, onError, plotRef,
                      viewKey = 0, fixedHeight = false, className = 'ichart-plot', children }: PlotProps) {
  const element = useRef<PlotElement | null>(null)
  // What is drawn now and at which width, so that a change of the box's width can fit it again.
  const shown = useRef<{ figure: Figure; narrow: boolean; width: number } | null>(null)
  const latest = useRef({ onClick, onSelected, onRelayout, onDrawn, onError, viewKey })
  latest.current = { onClick, onSelected, onRelayout, onDrawn, onError, viewKey }
  // While Plotly draws the same view again (a theme change, a refit), the selection and zoom events it sends on the
  // way (some while it is still being called) are its own, not the visitor's: they are not passed on (else a box
  // selection's table would be emptied).
  const drawnKey = useRef<number | null>(null)
  const keeping = useRef(0)
  const keep = (draw: () => Promise<unknown>) => {
    keeping.current += 1
    const done = () => setTimeout(() => { keeping.current -= 1 })
    const drawing = draw()
    drawing.then(done, done)
    return drawing
  }

  // Draw whenever the figure changes: a control changed (a new view key, so the zoom is reset as it always was), or
  // the theme did (the same view key, so the zoom stays).
  useEffect(() => {
    const plot = element.current!
    const narrow = isNarrow(plot)
    const width = Math.round(plot.clientWidth)
    shown.current = { figure, narrow, width }
    const sameView = drawnKey.current === latest.current.viewKey
    drawnKey.current = latest.current.viewKey
    const draw = () => window.Plotly!.react(plot, figure.data as PlotlyTypes.Data[],
                                            fitNarrow(narrow, figure, latest.current.viewKey, width, !fixedHeight), PLOT_CONFIG)
    const drawing = sameView ? keep(draw) : draw().then(() => startHere(plot))
    drawing.then(() => { hideToolbarFromReaders(plot); latest.current.onDrawn?.() }, (error) => latest.current.onError?.(error))
  }, [figure])

  // Once: the event handlers, and a watcher of the box's width (opening a disclosure, a navigation that changes
  // shape or a turned phone change it without a window resize). Removed again when the chart goes.
  useEffect(() => {
    const plot = element.current!
    const Plotly = window.Plotly!
    plot.on('plotly_click', (event) => latest.current.onClick?.(event))
    plot.on('plotly_selected', (event) => { if (!keeping.current) latest.current.onSelected?.(event) })
    plot.on('plotly_relayout', (event) => { if (!keeping.current) latest.current.onRelayout?.(event) })
    let timer: ReturnType<typeof setTimeout> | undefined
    const refit = () => {
      const view = shown.current
      const width = Math.round(plot.clientWidth)
      // Hidden, gone, not drawn yet, or only the height changed: nothing to do.
      if (!view || !width || width === view.width || !plot.isConnected || !plot._fullLayout) return
      view.width = width
      if (isNarrow(plot) !== view.narrow) {
        // Crossing the narrow width moves the legend under (or back beside) the chart: draw it with that layout.
        view.narrow = !view.narrow
        keep(() => Plotly.react(plot, view.figure.data as PlotlyTypes.Data[],
                                fitNarrow(view.narrow, view.figure, latest.current.viewKey, width, !fixedHeight), PLOT_CONFIG))
      } else if (view.narrow) {
        // Narrow: the legend's rows may change with the width, and with them the room under the chart.
        keep(() => Plotly.react(plot, view.figure.data as PlotlyTypes.Data[], fitNarrow(true, view.figure, latest.current.viewKey, width, !fixedHeight), PLOT_CONFIG))
      } else {
        // Only the width is given: asking Plotly to "autosize" would also drop the height the layout set.
        keep(() => Plotly.relayout(plot, { width }))
      }
    }
    const sizeWatcher = new ResizeObserver(() => {
      clearTimeout(timer)  // one fit after the size settles, not one for every frame of a drag
      timer = setTimeout(refit, 120)
    })
    sizeWatcher.observe(plot)
    return () => {
      clearTimeout(timer)
      sizeWatcher.disconnect()
      for (const event of ['plotly_click', 'plotly_selected', 'plotly_relayout']) plot.removeAllListeners(event)
      Plotly.purge(plot)
    }
  }, [])

  const setElement = (node: HTMLDivElement | null) => {
    element.current = node as PlotElement | null
    if (typeof plotRef === 'function') plotRef(node as PlotElement | null)
    else if (plotRef) plotRef.current = node as PlotElement | null
  }
  return (
    <div className={className} role="img" aria-label={label} aria-describedby={describedBy} ref={setElement}>
      {children}
    </div>
  )
}
