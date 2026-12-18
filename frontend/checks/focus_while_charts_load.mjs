// Does a Tab stop stay in view while the charts above it are being drawn? (test tooling; never shipped)
// Rulings F25 item 13 (build step 3's keyboard check, "larger misses next to charts loading"): unlike
// checks/focus_seen.mjs, which draws every chart first, this walk starts as soon as the page has loaded, so the
// charts are drawn while the Tab key moves down the page (each chart starts when it comes near the window, and its
// PNG is then replaced by the larger interactive chart). At every stop: the element and its outline (2px wide, 2px
// off) lie inside the window and not under the bar of section links that sticks to the top (src/charts/mount.ts,
// keepFocusSteady). A stop is read at once and, if it fails, again 250 ms later (a chart that has just been drawn);
// it counts only if it fails both times. An element taller than the room is left out.
// Each page is walked with reduced motion and with the default motion: with the default the page scrolls smoothly
// (components.css, html { scroll-behavior: smooth }), so a stop is read once that scroll has come to rest.
// Usage: node checks/focus_while_charts_load.mjs <output file.jsonl> [--base URL] [--pages a,b] [--widths 1440,360]
//        [--schemes light,dark] [--motions reduce,no-preference]
//   The pages must be served by serve.py (default base http://127.0.0.1:5941). Default pages: the eight results
//   pages with charts. Prints one line per page view with a failing stop; exit code 1 when any stop fails.
import { chromium } from 'playwright-core'
import { appendFileSync, existsSync, writeFileSync } from 'node:fs'

const [out, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const PAGES = option('--pages', 'results_combined,results_pooled,results_individual,results_sprint4,results_enriched,study_results,study_results_viewer,study_results_uploader').split(',')
const WIDTHS = option('--widths', '1440,360').split(',').map(Number)
const SCHEMES = option('--schemes', 'light,dark').split(',')
const MOTIONS = option('--motions', 'reduce,no-preference').split(',')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
writeFileSync(out, '')

// Runs in the page: where the focused element and its outline are, against the window and the sticking bar.
const STOP = () => {
  const element = document.activeElement
  if (!element || element === document.body) return null
  const box = element.getBoundingClientRect()
  const bar = document.querySelector('nav.sections')
  const barBox = bar && getComputedStyle(bar).position === 'sticky' ? bar.getBoundingClientRect() : null
  const top = barBox && barBox.top <= 1 && barBox.width > window.innerWidth / 2 ? barBox.bottom : 0  // the bar across the top
  const grow = 4
  const problems = []
  if (box.width && box.height && box.height + 2 * grow <= window.innerHeight - top) {
    if (box.top - grow < top - 0.5) problems.push(`above the room by ${Math.round(top - (box.top - grow))}px${top ? ' (under the section bar)' : ''}`)
    if (box.bottom + grow > window.innerHeight + 0.5) problems.push(`below the window by ${Math.round(box.bottom + grow - window.innerHeight)}px`)
  }
  const text = (element.textContent || element.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 40)
  return { what: `${element.tagName.toLowerCase()} "${text}"`, y: Math.round(box.top + window.scrollY), problems }
}

// Runs in the page: resolves once the page has not scrolled for four frames (a smooth scroll has ended).
const SCROLL_AT_REST = () => new Promise((done) => {
  let last = window.scrollY, still = 0, frames = 0
  const frame = () => {
    frames++
    if (window.scrollY === last) still++; else { still = 0; last = window.scrollY }
    if (still >= 4 || frames > 120) done(); else requestAnimationFrame(frame)
  }
  requestAnimationFrame(frame)
})

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
let failing = 0, views = 0, stopsSeen = 0
try {
  for (const motion of MOTIONS) for (const scheme of SCHEMES) for (const width of WIDTHS) for (const name of PAGES) {
    const context = await browser.newContext({ viewport: { width, height: 800 }, colorScheme: scheme, reducedMotion: motion })
    const page = await context.newPage()
    const errors = []
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
    await page.addInitScript(() => { window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`)) })
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    const stops = []
    let first = null
    for (let press = 0; press < 700; press++) {
      await page.keyboard.press('Tab')
      await page.evaluate(SCROLL_AT_REST)
      let stop = await page.evaluate(STOP)
      if (!stop) { if (stops.length) break; continue }
      if (stop.problems.length) { await page.waitForTimeout(250); stop = await page.evaluate(STOP) || stop }
      const key = `${stop.what}|${stop.y}`
      if (first && key === first && stops.length > 1) break
      first ??= key
      stops.push(stop)
    }
    const bad = stops.filter((stop) => stop.problems.length)
    const csp = await page.evaluate(() => window.__csp)
    views++
    stopsSeen += stops.length
    failing += bad.length + csp.length + errors.length
    const record = { name, width, scheme, motion, stops: stops.length, failing: bad, csp, errors,
      charts: await page.evaluate(() => [...document.querySelectorAll('.ichart[data-chart]')].map((c) => c.dataset.state || 'not started')) }
    appendFileSync(out, JSON.stringify(record) + '\n')
    if (bad.length || csp.length || errors.length) console.log(`${name} ${width} ${scheme} ${motion}: ${JSON.stringify(bad.slice(0, 3))} csp ${csp.length} console ${errors.length}`)
    await context.close()
  }
} finally {
  await browser.close()
}
console.log(`${views} page views, ${stopsSeen} Tab stops; ${failing} stop(s) out of view while the charts were drawn (or a CSP violation, a console error)`)
process.exitCode = failing ? 1 : 0
