// The theme at the first paint, and what follows it afterwards, in the installed Chrome (test tooling; never shipped).
// Usage: node checks/first_paint.mjs <output folder> [--base URL] [--pages a,b]
//   The pages must be served by serve.py (default base http://127.0.0.1:5941; default pages: upload,
//   results_combined, login_password, studies_list, study_overview_only).
//   A. First paint. The stylesheet is held back for 600 ms, so the page cannot be painted before that. For seven
//      combinations of "the system is dark" and "what is stored" it checks that data-theme was already on <html>
//      while the stylesheet was still on its way (nothing painted yet), when <body> was created, and at the first
//      animation frame, where the page background must already be the theme's; that the attribute was set before
//      Chrome's own "first-paint" time; and that the script wrote nothing to storage and asked for no file.
//      How it is measured: a script injected before any page script watches the document (MutationObserver,
//      requestAnimationFrame); it is test code and no part of the page.
//   B. The system changes while the page is open: followed while "system" is the choice (no reload, typed text
//      kept, no request), ignored while light or dark is stored.
//   C. Another tab saves a choice: this tab follows without a reload.
//   D. JavaScript off with a dark system: no data-theme, the page is light.
//   E. Print with dark stored: the light tokens and black on white.
//   Writes report.json and pictures; prints one line per check; exit code 1 when a check fails.
import { chromium } from 'playwright-core'
import { mkdirSync, writeFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const PAGES = option('--pages', 'upload,results_combined,login_password,studies_list,study_overview_only').split(',')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const KEY = 'ugs.appearance'
const PAGE_COLOUR = { light: 'rgb(244, 246, 248)', dark: 'rgb(15, 22, 29)' }  // --page of tokens.css
const DELAY = 600
// [the system is dark, stored value or null, expected data-theme, expected data-theme-preference]
const CASES = [[true, null, 'dark', 'system'], [false, null, 'light', 'system'], [false, 'dark', 'dark', 'dark'],
  [true, 'light', 'light', 'light'], [true, 'purple', 'dark', 'system'], [false, 'purple', 'light', 'system'],
  [true, 'system', 'dark', 'system']]

// Injected before any script of the page. `stored` is put into storage first, as an earlier visit would have.
const watcher = (stored) => `(() => {
  try { ${stored === null ? '' : `if (!sessionStorage.getItem('__seeded')) { localStorage.setItem('${KEY}', '${stored}'); sessionStorage.setItem('__seeded', '1') }`} } catch (e) {}
  const seen = window.__seen = { themeAtBody: undefined, themeSetAt: null, firstFrame: null, csp: [] }
  const theme = () => document.documentElement ? document.documentElement.getAttribute('data-theme') : null
  new MutationObserver(() => {
    if (seen.themeSetAt === null && theme() !== null) seen.themeSetAt = performance.now()
    if (seen.themeAtBody === undefined && document.body) seen.themeAtBody = theme()
  }).observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-theme'] })
  requestAnimationFrame(() => { seen.firstFrame = { at: performance.now(), theme: theme(), background: document.body ? getComputedStyle(document.body).backgroundColor : null } })
  document.addEventListener('securitypolicyviolation', (e) => seen.csp.push(e.violatedDirective + ' ' + e.blockedURI))
})()`
const STATE = `({ theme: document.documentElement.getAttribute('data-theme'), preference: document.documentElement.getAttribute('data-theme-preference'),
  background: document.body ? getComputedStyle(document.body).backgroundColor : null, storage: { ...localStorage } })`

mkdirSync(outDir, { recursive: true })
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const report = []
let failures = 0
const check = (group, name, ok, detail) => {
  report.push({ group, name, ok, detail })
  if (!ok) failures++
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${group}: ${name}${ok ? '' : ' ' + JSON.stringify(detail)}`)
}
const open = async (options, stored) => {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, ...options })
  await context.addInitScript(watcher(stored))
  const page = await context.newPage()
  const requests = [], errors = []
  page.on('request', (r) => requests.push(r.url().replace(BASE, '')))
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push('exception: ' + e.message))
  return { context, page, requests, errors }
}
const until = (page, theme) => page.waitForFunction((t) => document.documentElement.getAttribute('data-theme') === t, theme, { timeout: 3000 }).then(() => true, () => false)

try {
  // A. first paint ---------------------------------------------------------------------------------------------
  for (const name of PAGES) {
    for (const [systemDark, stored, theme, preference] of CASES) {
      const label = `${name}, system ${systemDark ? 'dark' : 'light'}, stored ${JSON.stringify(stored)}`
      const { context, page, requests, errors } = await open({ colorScheme: systemDark ? 'dark' : 'light' }, stored)
      let initStatus = null
      page.on('response', (r) => { if (r.url().endsWith('/static/app/theme-init.js')) initStatus = r.status() })
      await page.route('**/static/app/app.css', async (route) => { await new Promise((r) => setTimeout(r, DELAY)); await route.continue() })
      const loaded = page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
      await page.waitForFunction(() => document.documentElement && document.documentElement.hasAttribute('data-theme'), null, { timeout: 5000 }).catch(() => {})
      const early = await page.evaluate(`({ ...${STATE}, at: performance.now(), paints: performance.getEntriesByType('paint').length, sheets: document.styleSheets.length })`)
      await loaded
      await page.waitForTimeout(300)
      const seen = await page.evaluate(() => window.__seen)
      const paints = await page.evaluate(() => Object.fromEntries(performance.getEntriesByType('paint').map((e) => [e.name, e.startTime])))
      const end = await page.evaluate(STATE)
      const expectedStorage = stored === null ? {} : { [KEY]: stored }
      const detail = { early, seen, paints, end, initStatus }
      check('A first paint', `${label}: data-theme="${theme}" while the stylesheet was still loading, nothing painted yet`,
        early.theme === theme && early.paints === 0 && early.at < DELAY, detail)
      check('A first paint', `${label}: already set when <body> was created`, seen.themeAtBody === theme, detail)
      check('A first paint', `${label}: first frame shows ${theme} (${PAGE_COLOUR[theme]})`,
        seen.firstFrame && seen.firstFrame.theme === theme && seen.firstFrame.background === PAGE_COLOUR[theme], detail)
      check('A first paint', `${label}: set at ${Math.round(seen.themeSetAt)} ms, before the first paint at ${Math.round(paints['first-paint'])} ms`,
        seen.themeSetAt !== null && paints['first-paint'] >= DELAY && seen.themeSetAt < paints['first-paint'], detail)
      check('A first paint', `${label}: ends as ${theme} / ${preference}`, end.theme === theme && end.preference === preference && end.background === PAGE_COLOUR[theme], detail)
      check('A first paint', `${label}: storage untouched, script served 200, no CSP violation, no console error`,
        JSON.stringify(end.storage) === JSON.stringify(expectedStorage) && initStatus === 200 && seen.csp.length === 0 && errors.length === 0,
        { storage: end.storage, initStatus, csp: seen.csp, errors })
      check('A first paint', `${label}: every request goes to this server`, requests.every((url) => url.startsWith('/') || url.startsWith('data:') || url.startsWith('blob:')), requests.filter((url) => !url.startsWith('/')))
      if (stored === null || stored === 'dark') await page.screenshot({ path: path.join(outDir, `${name}__system_${systemDark ? 'dark' : 'light'}__stored_${stored}.jpg`), type: 'jpeg', quality: 60 })
      await context.close()
    }
  }

  // B. the system changes while the page is open ------------------------------------------------------------------
  for (const name of PAGES.slice(0, 2)) {
    const { context, page, requests } = await open({ colorScheme: 'light' }, null)
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    await page.evaluate(() => { window.__marker = 'kept'; const field = document.querySelector('input[type="text"], input[type="search"], input[type="number"]'); if (field) { field.value = '42'; window.__field = field } })
    await page.waitForTimeout(1500)  // charts in view have fetched their data by now
    const before = requests.length
    await page.emulateMedia({ colorScheme: 'dark' })
    const turnedDark = await until(page, 'dark')
    const dark = await page.evaluate(`({ ...${STATE}, marker: window.__marker, field: window.__field ? window.__field.value : 'no field', navigations: performance.getEntriesByType('navigation').length, working: document.getElementById('working') ? document.getElementById('working').hidden : 'no banner' })`)
    await page.screenshot({ path: path.join(outDir, `${name}__live_switch_to_dark.jpg`), type: 'jpeg', quality: 60 })
    check('B system change', `${name}: nothing stored, the system turns dark: the page turns dark`, turnedDark && dark.preference === 'system' && dark.background === PAGE_COLOUR.dark, dark)
    check('B system change', `${name}: no reload, typed text kept, busy banner still hidden, no request, nothing stored`,
      dark.marker === 'kept' && dark.navigations === 1 && ['42', 'no field'].includes(dark.field) && [true, 'no banner'].includes(dark.working) && requests.length === before && Object.keys(dark.storage).length === 0,
      { ...dark, newRequests: requests.slice(before) })
    await page.emulateMedia({ colorScheme: 'light' })
    check('B system change', `${name}: the system turns light again: the page turns light`, await until(page, 'light'), await page.evaluate(STATE))
    await context.close()
    for (const [stored, systemNow] of [['light', 'dark'], ['dark', 'light']]) {
      const fixed = await open({ colorScheme: stored }, stored)
      await fixed.page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
      await fixed.page.emulateMedia({ colorScheme: systemNow })
      await fixed.page.waitForTimeout(500)
      const after = await fixed.page.evaluate(`({ ...${STATE}, systemIsDark: matchMedia('(prefers-color-scheme: dark)').matches })`)
      check('B system change', `${name}: "${stored}" is stored, the system turns ${systemNow}: the page stays ${stored}`,
        after.theme === stored && after.preference === stored && after.systemIsDark === (systemNow === 'dark') && after.background === PAGE_COLOUR[stored], after)
      await fixed.context.close()
    }
  }

  // C. another tab saves a choice ---------------------------------------------------------------------------------
  {
    const { context, page } = await open({ colorScheme: 'light' }, null)
    await page.goto(`${BASE}/page/${PAGES[0]}`, { waitUntil: 'load' })
    await page.evaluate(() => { window.__marker = 'kept' })
    const other = await context.newPage()
    await other.goto(`${BASE}/page/${PAGES[2] || PAGES[0]}`, { waitUntil: 'load' })
    await other.evaluate((key) => localStorage.setItem(key, 'dark'), KEY)  // what the appearance control will do
    const followed = await until(page, 'dark')
    const state = await page.evaluate(`({ ...${STATE}, marker: window.__marker })`)
    check('C other tab', 'a choice saved in another tab is followed without a reload', followed && state.preference === 'dark' && state.marker === 'kept' && state.background === PAGE_COLOUR.dark, state)
    await other.evaluate((key) => localStorage.removeItem(key), KEY)
    check('C other tab', 'the choice removed in another tab: back to the system (light)', await until(page, 'light') && (await page.evaluate(STATE)).preference === 'system', await page.evaluate(STATE))
    await context.close()
  }

  // D. JavaScript off ---------------------------------------------------------------------------------------------
  for (const name of PAGES) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: 'dark', javaScriptEnabled: false })
    const page = await context.newPage()
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    const html = await page.locator('html').getAttribute('data-theme')
    const background = await page.locator('body').evaluate((body) => getComputedStyle(body).backgroundColor)  // test code still runs
    await page.screenshot({ path: path.join(outDir, `${name}__no_javascript_dark_system.jpg`), type: 'jpeg', quality: 60 })
    check('D no JavaScript', `${name}: dark system, JavaScript off: no data-theme, light page`, html === null && background === PAGE_COLOUR.light, { html, background })
    await context.close()
  }

  // E. print with dark stored -------------------------------------------------------------------------------------
  for (const name of PAGES.slice(0, 2)) {
    const { context, page } = await open({ colorScheme: 'dark' }, 'dark')
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    const screen = await page.evaluate(STATE)
    await page.emulateMedia({ media: 'print', colorScheme: 'dark' })
    const print = await page.evaluate(() => { const root = getComputedStyle(document.documentElement), body = getComputedStyle(document.body)
      return { theme: document.documentElement.getAttribute('data-theme'), ink: root.getPropertyValue('--ink').trim(), page: root.getPropertyValue('--page').trim(),
        surface: root.getPropertyValue('--surface').trim(), colorScheme: root.colorScheme, background: body.backgroundColor, color: body.color,
        heading: getComputedStyle(document.querySelector('h1')).color } })
    check('E print', `${name}: dark on screen (${screen.background}), light tokens and black on white on paper`,
      screen.theme === 'dark' && print.theme === 'dark' && print.ink === '#1b2430' && print.page === '#f4f6f8' && print.surface === '#ffffff' && print.colorScheme === 'normal' &&
      print.background === 'rgb(255, 255, 255)' && print.color === 'rgb(0, 0, 0)' && print.heading === 'rgb(18, 41, 63)', { screen, print })
    await context.close()
  }
} finally {
  await browser.close()
}
writeFileSync(path.join(outDir, 'report.json'), JSON.stringify(report, null, 1))
console.log(`${report.length} checks, ${failures} failed`)
process.exitCode = failures ? 1 : 0
