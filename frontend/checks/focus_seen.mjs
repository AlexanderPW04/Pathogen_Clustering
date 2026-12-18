// Can the reader see where the keyboard is, at every stop of the Tab key? (test tooling; never shipped)
// Usage: node checks/focus_seen.mjs <render output folder> [--base URL] [--only a,b] [--widths 1440,360] [--counts]
//   Reads <render output folder>/pages/index.json for the page names; the pages must be served by serve.py
//   (default base http://127.0.0.1:5941). On every page of the site (the legacy pages too), at 1440, 1100,
//   900, 641 and 360 px in light (the layout does not depend on the theme), the Tab key is pressed until it comes
//   round again. The browser brings each stop into view by itself; then, at every stop:
//     outline  the focused element shows the focus outline (2 px or more). contrast_sweep.mjs measures its colour
//              with the focus forced; this walk also reaches stops that cannot be forced, such as the calendar
//              button inside a date field
//     covered  the middle of the element is the element itself, not something that sticks to the window or is
//              fixed over it (the action bar at the bottom of the review and publication pages). WCAG 2.2,
//              2.4.11 "Focus Not Obscured"; components.css keeps the room free with "scroll-padding-bottom"
//   A stop that fails one of the three is printed, and the exit code is 1.
//     cut      (build step 3) the outline is not cut off by a box around the element that scrolls or hides its
//              overflow (ruling F23 item 9): on any side where such a box clips, the outline (its width and offset
//              outside the element) must lie inside the box's padding edge. Chrome does not scroll a partly
//              visible element into view by itself; app.js does it inside a table's box (.scroll) and the
//              results pages' section bar (nav.sections), src/lib/focus-in-view.ts. A stop is read after that
//   "Reduce motion" is asked for, so the page's smooth scrolling has ended when a stop is read. Charts are
//   loaded before the walk (each is brought into view once), so their controls are stops on every run.
//   --counts prints the number of stops of each page view.
import { chromium } from 'playwright-core'
import { readFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const [renderDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const only = option('--only', '')
const WIDTHS = option('--widths', '1440,1100,900,641,360').split(',').map(Number)
const names = Object.keys(JSON.parse(readFileSync(path.join(renderDir, 'pages', 'index.json'), 'utf8')))
  .filter((n) => !n.startsWith('_') && (!only || only.split(',').includes(n)))  // the legacy pages too, since build step 3
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  '/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].find(existsSync)
const MOST_STOPS = 800

// Runs in the page after each Tab: what has the focus, and what is wrong with how it shows.
const STOP = () => {
  const label = (el) => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).join('.') : '')
  const focused = document.activeElement
  if (!focused || focused === document.body) return { none: true }
  // Round again: the first stop once more, coming from another element (a date field is four stops in a row).
  if (focused === window.__firstStop && window.__lastStop !== focused) return { again: true }
  window.__firstStop = window.__firstStop || focused
  window.__lastStop = focused
  // The rendering tool's purple strip "LOCAL UI PREVIEW" is not part of the site.
  if (focused.closest('body > div[style*="#5b2a86"]')) return { skipped: true }
  // The radio buttons of the upload page's mode switch are out of sight; their focus is drawn on the label beside them.
  const shown = focused.matches('.mode-option input') && focused.nextElementSibling ? focused.nextElementSibling : focused
  const box = shown.getBoundingClientRect()
  if (!box.width || !box.height) return { skipped: true }
  const cs = getComputedStyle(shown)
  const problems = []
  const width = parseFloat(cs.outlineWidth) || 0, offset = parseFloat(cs.outlineOffset) || 0
  if (cs.outlineStyle === 'none' || width < 2) problems.push(`no outline (${cs.outlineStyle} ${cs.outlineWidth})`)
  // covered: what a click in the middle of the element would meet
  const x = Math.min(Math.max(box.left + box.width / 2, 0), window.innerWidth - 1)
  const y = Math.min(Math.max(box.top + box.height / 2, 0), window.innerHeight - 1)
  const hit = document.elementFromPoint(x, y)
  if (hit && !shown.contains(hit) && !hit.contains(shown) && !focused.contains(hit)) {
    for (let el = hit; el && el !== document.body; el = el.parentElement) {
      if (/sticky|fixed/.test(getComputedStyle(el).position)) { problems.push(`covered by ${label(el)}`); break }
    }
  }
  // cut: an outline drawn outside the element (offset 0 or more) reaches "grow" px beyond it; one drawn inside
  // (negative offset) is cut only where the element itself is
  const grow = Math.max(offset + width, 0)
  if (width >= 2) {
    for (let el = shown.parentElement; el && el !== document.body; el = el.parentElement) {
      const es = getComputedStyle(el)
      const clipsX = es.overflowX !== 'visible', clipsY = es.overflowY !== 'visible'
      if (!clipsX && !clipsY) continue
      const b = el.getBoundingClientRect()
      const sides = []
      if (clipsX && box.left - grow < b.left + parseFloat(es.borderLeftWidth) - 0.5) sides.push('left')
      if (clipsX && box.right + grow > b.right - parseFloat(es.borderRightWidth) + 0.5) sides.push('right')
      if (clipsY && box.top - grow < b.top + parseFloat(es.borderTopWidth) - 0.5) sides.push('top')
      if (clipsY && box.bottom + grow > b.bottom - parseFloat(es.borderBottomWidth) + 0.5) sides.push('bottom')
      if (sides.length) { problems.push(`outline cut at the ${sides.join(' and ')} by ${label(el)}`); break }
    }
  }
  return { what: label(focused), text: (focused.innerText || focused.getAttribute('aria-label') || focused.name || '').replace(/\s+/g, ' ').trim().slice(0, 40),
    top: Math.round(box.top), bottom: Math.round(box.bottom), problems }
}

// As in contrast_sweep.mjs: bring each chart into view and wait until none is still loading; then back to the top.
async function loadCharts(page) {
  if (!(await page.locator('.ichart[data-chart]').count())) return
  await page.evaluate(async () => {
    const wait = (ms) => new Promise((r) => setTimeout(r, ms))
    const charts = () => [...document.querySelectorAll('.ichart[data-chart]')]
    for (const chart of charts()) {
      chart.parentElement.scrollIntoView({ block: 'center' })
      for (let i = 0; i < 20 && !chart.dataset.state; i++) await wait(100)
    }
    for (let i = 0; i < 240 && charts().some((c) => c.dataset.state === 'loading'); i++) await wait(250)
    scrollTo(0, 0)
  })
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const counts = { views: 0, stops: 0, outline: 0, covered: 0, cut: 0 }
for (const width of WIDTHS) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: 'light', reducedMotion: 'reduce' })
  for (const name of names) {
    const page = await context.newPage()
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    await page.evaluate(() => document.fonts.ready)
    await page.waitForFunction(() => document.querySelector('.shell-mount button') || !document.querySelector('.shell-mount'), null, { timeout: 15000 })
    await loadCharts(page)
    await page.waitForTimeout(300)  // the page's own scroll to its outcome (publication review) has been made
    counts.views++
    const stopsBefore = counts.stops
    for (let i = 0, empty = 0; i < MOST_STOPS; i++) {
      await page.keyboard.press('Tab')
      const stop = await page.evaluate(STOP)
      if (stop.again) break
      if (stop.none) { if (++empty > 3) break; continue }
      if (stop.skipped) continue
      counts.stops++
      for (const problem of stop.problems) {
        const kind = problem.startsWith('no outline') ? 'outline' : problem.startsWith('covered') ? 'covered' : 'cut'
        counts[kind]++
        console.log(`${name} at ${width} px: stop ${i + 1} ${stop.what} "${stop.text}" (y ${stop.top} to ${stop.bottom}): ${problem}`)
      }
    }
    if (rest.includes('--counts')) console.log(`${name} at ${width} px: ${counts.stops - stopsBefore} stops`)
    await page.close()
  }
  await context.close()
}
await browser.close()
console.log(`${counts.views} page views (${names.length} pages, ${WIDTHS.length} widths), ${counts.stops} Tab stops; ${counts.outline} without an outline, ${counts.covered} covered by something that sticks to the window, ${counts.cut} with the outline cut by a box that scrolls or clips`)
process.exit(counts.outline + counts.covered + counts.cut ? 1 : 0)
