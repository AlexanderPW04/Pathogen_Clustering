// Finds the interactive charts of a results page and draws each when it comes near the window.
// The server writes for each chart an EMPTY, hidden <div class="ichart" data-chart="<name>" data-results="<id>">
// beside the static PNG of the same chart (templates/index.html). The PNG stays the chart for print, for a page
// without JavaScript and whenever the interactive chart cannot be drawn. The container's data-state tells what
// happened: loading, then ready or failed.
import type { ReactElement } from 'react'
import { createRoot, type Root } from 'react-dom/client'

/** What a chart's own chunk hands back once its files are loaded: the element React draws, told how to report
 *  its first drawing (or a failure). A chart that has nothing it can draw throws an error marked `unavailable`;
 *  its message is then shown as it stands. */
export type DrawChart = (done: { onDrawn: () => void; onError: (error: unknown) => void }) => ReactElement
export type ChartChunk = { load: (results: string) => Promise<DrawChart> }

// Each chart is its own chunk (static/app/chunks/), fetched only when its chart is on the page and in view.
const CHARTS: Record<string, () => Promise<ChartChunk>> = {
  depth_distribution: () => import('./depth/DepthChart'),
  sampling_timeline: () => import('./sampling/SamplingChart'),
  pcoa: () => import('./pcoa/PcoaChart'),
  vaf_depth: () => import('./vaf_depth/VafDepthChart'),
  genome_positions: () => import('./genome/GenomeChart'),
  vaf_series: () => import('./vaf_series/VafSeriesChart'),
  longitudinal: () => import('./longitudinal/LongitudinalChart'),
}

declare global {
  interface Window { ichartTimings?: Record<string, { load: number; draw: number }> }
}

function staticPart(container: HTMLElement): HTMLElement | null {
  return container.parentElement!.querySelector(':scope > .static-figure')
}

/** The interactive chart is not shown: one sentence in its place, and the static chart stays visible. */
function keepStatic(container: HTMLElement, message: string): void {
  container.hidden = false
  const notice = document.createElement('p')
  notice.className = 'ichart-notice'
  notice.setAttribute('role', 'status')
  notice.textContent = message
  container.replaceChildren(notice)
  const fallback = staticPart(container)
  if (fallback) fallback.hidden = false
}

export function failureSentence(error: unknown): string {
  const { message, expired, unavailable } = error as { message?: string; expired?: boolean; unavailable?: boolean }
  if (unavailable) return String(message)
  return expired
    ? `${message} The static chart below still shows the original result.`
    : `The interactive chart could not be shown (${message}). The static chart below shows the same result.`
}

async function mount(container: HTMLElement): Promise<void> {
  if (container.dataset.state) return
  container.dataset.state = 'loading'
  const name = container.dataset.chart!
  const started = performance.now()
  let root: Root | null = null
  let ready = false
  const fail = (error: unknown) => {
    container.dataset.state = 'failed'
    root?.unmount()
    root = null
    keepStatic(container, failureSentence(error))
  }
  try {
    if (!window.Plotly) throw new Error('the chart library did not load')
    const { load } = await CHARTS[name]()
    const draw = await load(container.dataset.results!)
    const loaded = performance.now()
    container.hidden = false
    await new Promise<void>((resolve, reject) => {
      // An error while drawing, also later (after a control was used), ends in the same fallback.
      const failLater = (error: unknown) => (ready ? setTimeout(() => fail(error)) : reject(error))
      root = createRoot(container, { onUncaughtError: failLater })
      root.render(draw({ onDrawn: resolve, onError: failLater }))
    })
    ready = true
    const fallback = staticPart(container)
    if (fallback) fallback.hidden = true
    const link = container.parentElement!.querySelector(':scope > figcaption a.static-png')
    if (link) link.textContent = 'Download report version of this chart (PNG, full analysis)'
    container.dataset.state = 'ready'
    window.ichartTimings![name] = { load: Math.round(loaded - started), draw: Math.round(performance.now() - loaded) }
  } catch (error) {
    fail(error)
  }
}

/**
 * Keeps the keyboard's focus in view while the charts are drawn (rulings F25 item 13). A chart drawn above the
 * focused element (its PNG replaced by the larger interactive chart), or one that grows later, moves everything under
 * it, so a Tab stop the browser had just brought into view could end under the bar of section links that sticks to
 * the top, or below the window. When that happens to a focus that the keyboard put there, the page is scrolled back
 * the shortest way, at once. That holds for a focus that was in view, and also for one the browser is still scrolling
 * to (with the page's smooth scrolling the chart can grow during that scroll, which then ends at its old place): for
 * a moment after the Tab key, and once that scroll has ended. A focus the visitor has scrolled away from is left alone.
 */
export function keepFocusSteady(page: Document, containers: HTMLElement[]): void {
  const view = page.defaultView!
  const bar = () => parseFloat(getComputedStyle(page.documentElement).getPropertyValue('--jump-bar-height')) || 0
  const OUTLINE = 4  // the focus outline (2px) and its offset (2px) belong to what must be seen
  const JUST_MOVED = 1500  // ms after a keyboard focus change in which its scroll may still be running
  const keyboardFocus = () => {
    const element = page.activeElement
    if (!element || element === page.body || !element.matches(':focus-visible')) return null
    return containers.some((container) => container.contains(element)) ? null : element
  }
  const partlySeen = (element: Element) => {
    const box = element.getBoundingClientRect()
    return box.bottom > bar() && box.top < view.innerHeight
  }
  let steady = false  // the keyboard's focus was in view after the last focus change or scroll
  let movedAt = -Infinity  // when the keyboard last moved the focus (the visitor's own scrolling ends this)
  const look = () => { const element = keyboardFocus(); steady = !!element && partlySeen(element) }
  const bringBack = () => {
    const element = keyboardFocus()
    if (!element || !(steady || performance.now() - movedAt < JUST_MOVED)) return
    const box = element.getBoundingClientRect()
    const above = box.top - OUTLINE - bar()
    const below = view.innerHeight - (box.bottom + OUTLINE)
    if (box.height + 2 * OUTLINE > view.innerHeight - bar()) return  // taller than the room: leave it
    if (above < 0) view.scrollBy({ top: above, behavior: 'instant' })
    else if (below < 0) view.scrollBy({ top: -below, behavior: 'instant' })
  }
  page.addEventListener('focusin', () => { movedAt = performance.now(); view.requestAnimationFrame(look) })
  for (const own of ['wheel', 'touchmove', 'mousedown']) view.addEventListener(own, () => { movedAt = -Infinity }, { passive: true })
  page.addEventListener('keydown', (event) => { if (event.key !== 'Tab') movedAt = -Infinity })
  view.addEventListener('scroll', look, { passive: true })
  view.addEventListener('scrollend', bringBack)
  const watcher = new ResizeObserver(bringBack)
  containers.forEach((container) => watcher.observe(container))
}

/** Starts the interactive charts of this page (each container whose chart is in CHARTS). */
export function mountCharts(page: Document): void {
  window.ichartTimings = window.ichartTimings || {}
  const containers = [...page.querySelectorAll<HTMLElement>('.ichart[data-chart]')]
    .filter((container) => container.dataset.chart! in CHARTS)
  if (!containers.length) return
  if ('ResizeObserver' in window) keepFocusSteady(page, containers)
  const begin = () => {
    if (!('IntersectionObserver' in window)) {
      containers.forEach(mount)
      return
    }
    // A hidden container has no size, so its figure (or panel) is watched instead.
    const owner = new Map(containers.map((container) => [container.parentElement!, container]))
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          observer.unobserve(entry.target)
          mount(owner.get(entry.target as HTMLElement)!)
        }
      }
    }, { rootMargin: '400px 0px' })
    owner.forEach((_, target) => observer.observe(target))
  }
  // Plotly's script is deferred; if it has not run yet, wait for the page's load event (then a missing library
  // shows the static charts with the reason).
  if (window.Plotly || page.readyState === 'complete') begin()
  else window.addEventListener('load', begin, { once: true })
}
