// The results page around its charts (increment 7) in the installed Chrome (test tooling; never shipped).
// Usage: node checks/results_page.mjs <out folder> [--base URL]     (pages served by serve.py; default port 5941)
//   A  The jump bar (nav.sections) on results_combined and study_results, light and dark, at 1600, 1440 and 360 px:
//      the page's own script sets --jump-bar-height to 0px where the bar is a sidebar (1500 px and wider) and to
//      the bar's height where it is a bar across the page (narrower); after a click on each of its links the
//      target's top lies below the bar (sidebar: inside the window).
//   B  The report links ("Download report (PDF)", "Download tables (Excel)"): the request is answered here, once
//      with a file and once with a server error page, so nothing is prepared and no other host is asked. Success:
//      the page's own sentence "... ready: the download has started." in the plain status line; failure: "could
//      not be prepared: <the error page's first paragraph>" in the attention notice with its "Try again" button.
//      Text 4.5:1 or more on its fill, in light and dark, at 1440 and 360 px; pictures of both.
//   C  The overview at 360 px (and 1440), light and dark, with every disclosure open, on the results pages, a saved
//      study, an overview-only study and a retained report: the page does not scroll sideways and the overview
//      section is not wider than its box.
//   Content-Security-Policy violations: 0. Exit code 1 when a check fails.
import { chromium } from 'playwright-core'
import { existsSync, mkdirSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
mkdirSync(outDir, { recursive: true })
let checks = 0, failed = 0
const check = (ok, what) => { checks++; if (!ok) { failed++; console.log('FAIL ' + what) } }
const CSP = () => { window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI)) }
const SIDEWAYS = () => document.documentElement.scrollWidth - document.documentElement.clientWidth
// WCAG contrast of an element's text on its own fill (both read from the computed style).
const CONTRAST = (selector) => {
  const el = document.querySelector(selector), style = getComputedStyle(el)
  const rgb = (text) => text.match(/[\d.]+/g).slice(0, 3).map(Number)
  const lum = ([r, g, b]) => [r, g, b].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0)
  let fill = el
  while (fill && /rgba\(0, 0, 0, 0\)|transparent/.test(getComputedStyle(fill).backgroundColor)) fill = fill.parentElement
  const [a, b] = [lum(rgb(style.color)), lum(rgb(getComputedStyle(fill || document.body).backgroundColor))]
  return Math.round(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) * 100) / 100
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
async function open(theme, width, name) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: theme, reducedMotion: 'reduce' })
  const page = await context.newPage()
  await page.addInitScript(CSP)
  await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
  await page.evaluate(() => document.fonts.ready)
  return { context, page }
}

// A: the jump bar --------------------------------------------------------------------------------------------------
for (const theme of ['light', 'dark']) for (const width of [1600, 1440, 360]) for (const name of ['results_combined', 'study_results']) {
  const where = `${name} ${theme} ${width}`
  const { context, page } = await open(theme, width, name)
  const bar = await page.evaluate(() => { const nav = document.querySelector('nav.sections')
    return { row: getComputedStyle(nav).flexDirection === 'row', height: nav.offsetHeight, value: document.documentElement.style.getPropertyValue('--jump-bar-height'),
      links: [...nav.querySelectorAll('a[href^="#"]')].map((a) => a.getAttribute('href')) } })
  check(bar.value === (bar.row ? `${bar.height}px` : '0px'), `${where} A: --jump-bar-height ${bar.value}, the bar is ${bar.row ? 'across the page' : 'a sidebar'} and ${bar.height} px high`)
  check(width >= 1500 ? !bar.row : bar.row, `${where} A: the bar is ${bar.row ? 'across the page' : 'a sidebar'}`)
  for (const href of bar.links) {
    await page.locator(`nav.sections a[href="${href}"]`).click()
    await page.waitForTimeout(150)
    const at = await page.evaluate((id) => { const target = document.getElementById(id.slice(1)), nav = document.querySelector('nav.sections')
      return { top: target.getBoundingClientRect().top, below: getComputedStyle(nav).flexDirection === 'row' ? nav.getBoundingClientRect().bottom : 0, end: scrollY + innerHeight >= document.documentElement.scrollHeight - 1 } }, href)
    check(at.top >= at.below - 0.5 && (at.top <= at.below + 40 || at.end), `${where} A ${href}: target top ${at.top.toFixed(1)} px, bar ends at ${at.below.toFixed(1)} px`)
  }
  check((await page.evaluate(() => window.__csp)).length === 0, `${where} A: CSP violations`)
  await context.close()
}

// B: the report links ----------------------------------------------------------------------------------------------
for (const theme of ['light', 'dark']) for (const width of [1440, 360]) for (const name of ['results_combined', 'study_results']) {
  for (const outcome of ['success', 'failure']) {
    const where = `${name} ${theme} ${width} ${outcome}`
    const { context, page } = await open(theme, width, name)
    const link = page.locator('a.report-link').first()
    const href = await link.getAttribute('href')
    await page.route((url) => url.pathname === new URL(href, BASE).pathname, (route) => outcome === 'success'
      ? route.fulfill({ status: 200, contentType: 'application/pdf', body: '%PDF-1.4 test file of the check' })
      : route.fulfill({ status: 410, contentType: 'text/html', body: '<!doctype html><title>Gone</title><h1>Gone</h1><p>These results are no longer available (a test answer of the check).</p>' }))
    await link.scrollIntoViewIfNeeded()
    const download = outcome === 'success' ? page.waitForEvent('download', { timeout: 5000 }).catch(() => null) : null
    await link.click()
    await page.waitForFunction((o) => { const s = document.getElementById('report-status'); return o === 'success' ? /ready: the download has started\./.test(s.textContent) : /could not be prepared/.test(s.textContent) }, outcome, { timeout: 5000 }).catch(() => {})
    const status = await page.evaluate(() => { const s = document.getElementById('report-status'); return { text: s.textContent, failed: s.classList.contains('failed'), retry: !!s.querySelector('button.secondary'), box: s.getBoundingClientRect().width } })
    if (outcome === 'success') {
      check(/ready: the download has started\./.test(status.text) && !status.failed, `${where} B: "${status.text}"`)
      check(!!(await download), `${where} B: the download started`)
    } else {
      check(status.failed && status.retry && status.text.includes('could not be prepared: These results are no longer available'), `${where} B: "${status.text}"`)
    }
    const ratio = await page.evaluate(CONTRAST, '#report-status')
    check(ratio >= 4.5, `${where} B: status text contrast ${ratio}:1`)
    check((await page.evaluate(SIDEWAYS)) === 0, `${where} B: sideways scrolling`)
    await page.locator('#report-status').locator('xpath=..').screenshot({ path: path.join(outDir, `B_${outcome}_${name}_${theme}_${width}.png`) })
    check((await page.evaluate(() => window.__csp)).length === 0, `${where} B: CSP violations`)
    await context.close()
  }
}

// C: the overview without sideways scrolling --------------------------------------------------------------------------
for (const theme of ['light', 'dark']) for (const width of [1440, 360]) {
  for (const name of ['results_combined', 'results_pooled', 'results_individual', 'study_results', 'study_overview_only', 'study_report']) {
    const where = `${name} ${theme} ${width}`
    const { context, page } = await open(theme, width, name)
    await page.evaluate(() => document.querySelectorAll('details').forEach((d) => { d.open = true }))
    await page.waitForTimeout(150)
    const wide = await page.evaluate(() => { const o = document.querySelector('#overview, .sv'); return o ? o.scrollWidth - o.clientWidth : -1 })
    check(wide === 0, `${where} C: the overview is ${wide} px wider than its box`)
    check((await page.evaluate(SIDEWAYS)) === 0, `${where} C: the page scrolls sideways`)
    if (width === 360) await page.locator('#overview, .sv').first().screenshot({ path: path.join(outDir, `C_overview_${name}_${theme}_360.png`) })
    await context.close()
  }
}
await browser.close()
console.log(`${checks} checks, ${failed} failed`)
process.exit(failed ? 1 : 0)
