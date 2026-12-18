// The Settings button of the header and its dialog, in the installed Chrome (test tooling; never shipped).
// Usage: node checks/settings_dialog.mjs <output folder> [--base URL] [--only A,B,...] [--pages upload,...]
//   The pages must be served by serve.py from pages rendered with the Settings dialog built (default base
//   http://127.0.0.1:5941). Groups:
//   A. Mouse. On the upload page, a results page and a saved-study page, at 1440 and 360 px, light and dark: text
//      is typed into the page, then Settings is clicked. The dialog must open over the whole window with the focus
//      inside, hold the design's words and twelve planned rows, and let nothing of the page through. Then EVERY
//      element of every planned group is clicked (some twice) and keyed while requests, storage, cookies, timers,
//      the address, the history and every change of the document are watched: nothing may happen. Then Dark is
//      chosen in the dialog: it applies at once, the header button follows, only "ugs.appearance" is saved, and a
//      reload keeps it; the header menu and the dialog show the same choice both ways. The close button, Escape and
//      a click beside the dialog close it and give the focus back to the Settings button; what was typed is kept.
//   B. Keyboard only, same pages, widths and themes: Tab reaches Settings after Appearance, Enter opens, the focus
//      goes in and Tab and Shift+Tab stay in (Close, the part that scrolls, the chosen segment); the arrow keys
//      choose in the Appearance group; with the focus on the part that scrolls ("All settings", ruling F23 item 5)
//      ArrowDown, End, Home and PageDown scroll it, and End brings the last planned group into view (at 1440 x 700
//      and 360 x 740); Escape closes and the focus is back on Settings; Space opens, Enter on Close closes; Tab then
//      leaves.
//   C. Looks, light and dark, at 1440 and 360: the contrast of every text of the dialog against what is behind it
//      (4.5:1) and of every control edge, the icon and the focus outline (3:1), at rest and pointed at; sizes; the
//      page's own button, heading and paragraph rules do not show through; nothing is animated, also with
//      "reduce motion". The numbers are written to report.json (tables.looks).
//   D. Placement at 1440, 1100, 900, 899, 641, 640, 420 and 360 px on the three pages, light and dark, and in two
//      low windows: a centred box of min(40rem, window - 32px), at most 85% of the window's height, above 640 px;
//      a sheet that fills the window at 640 px and below; no sideways scrolling of the page or of the dialog; the
//      page behind does not scroll; the segments stand side by side, or under each other at 420 px and below.
//   E. Print with the dialog open: nothing of the dialog or of the header controls is on paper, and the page is
//      laid out and paged exactly as with the dialog closed.
//   F. Busy. While a form is being sent the Settings button and the dialog's buttons are not dimmed and work.
//   G. Two tabs: a choice made in another tab shows in this tab's open dialog. Without the application script and
//      with JavaScript off there is no Settings button and no word of the dialog (the empty place keeps its box
//      without the script, and has none with JavaScript off). A server without saved studies:
//      the dialog leaves out the sentence about a saved study's Nextstrain link.
//   Writes report.json (every check with what was measured, the requests of each run, tables of sizes and
//   colours) and pictures; prints one line per check; exit code 1 when a check fails.
import { chromium } from 'playwright-core'
import { mkdirSync, writeFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const ONLY = option('--only', 'A,B,C,D,E,F,G').split(',')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const KEY = 'ugs.appearance'
const PAGE_COLOUR = { light: 'rgb(244, 246, 248)', dark: 'rgb(15, 22, 29)' }  // --page of tokens.css
const PAGES = option('--pages', 'upload,results_combined,study_overview_only').split(',')
const APPEARANCE = '.shell-mount button[aria-haspopup="menu"]'
const SETTINGS = '.shell-mount button[aria-haspopup="dialog"]'
const BOX = '[role="dialog"]'
const CLOSE = '[role="dialog"] button[aria-label="Close"]'
// The part under the title row, the one that scrolls: a region named "All settings" and a Tab stop (ruling F23 item 5).
const SCROLLER = '[role="dialog"] [role="region"]'
const NEXTSTRAIN = "A saved study's owner can add an optional Nextstrain link in Study settings."
const HEADINGS = ['Appearance', 'Display defaults', 'Reports and exports', 'Updates and notifications', 'External analysis']

mkdirSync(outDir, { recursive: true })
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const report = [], runs = [], tables = { looks: {}, placement: [], planned: [] }
let failures = 0
const check = (group, name, ok, detail) => {
  report.push({ group, name, ok, detail })
  if (!ok) failures++
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${group}: ${name}${ok ? '' : ' ' + JSON.stringify(detail).slice(0, 1200)}`)
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

// Test code that runs before any script of the page: it notes every way a page can do something, while "on".
// (Chrome puts it into the page through the debugger, so the page's Content-Security-Policy does not apply to it.)
const WATCH = () => {
  const watch = window.__watch = { on: false, calls: [], changes: [] }
  const note = (what) => { if (watch.on) watch.calls.push(what) }
  const wrap = (object, name, label) => {
    const real = object && object[name]
    if (typeof real !== 'function') return
    object[name] = function (...args) { note(label + (typeof args[0] === 'string' ? ' ' + args[0].slice(0, 50) : typeof args[1] === 'number' ? ' ' + args[1] : '')); return real.apply(this, args) }
  }
  for (const name of ['setTimeout', 'setInterval', 'requestAnimationFrame', 'requestIdleCallback', 'fetch', 'open', 'postMessage']) wrap(window, name, name)
  wrap(XMLHttpRequest.prototype, 'open', 'XMLHttpRequest.open')
  wrap(Navigator.prototype, 'sendBeacon', 'sendBeacon')
  for (const name of ['setItem', 'removeItem', 'clear']) wrap(Storage.prototype, name, 'Storage.' + name)
  for (const name of ['pushState', 'replaceState', 'go', 'back']) wrap(History.prototype, name, 'history.' + name)
  for (const name of ['assign', 'replace', 'reload']) wrap(Location.prototype, name, 'location.' + name)
  for (const name of ['createElement', 'createElementNS']) wrap(Document.prototype, name, name)  // an <img> or <script> would be a request
  if (window.Notification) wrap(Notification, 'requestPermission', 'Notification.requestPermission')
  if (window.ServiceWorkerContainer) wrap(ServiceWorkerContainer.prototype, 'register', 'serviceWorker.register')
  if (window.PushManager) wrap(PushManager.prototype, 'subscribe', 'push subscribe')
  for (const name of ['WebSocket', 'EventSource', 'Image', 'Notification', 'Worker', 'SharedWorker', 'BroadcastChannel']) {
    if (typeof window[name] === 'function') window[name] = new Proxy(window[name], { construct(target, args) { note('new ' + name); return Reflect.construct(target, args) } })
  }
  const cookie = Object.getOwnPropertyDescriptor(Document.prototype, 'cookie')
  Object.defineProperty(Document.prototype, 'cookie', { configurable: true, get: cookie.get, set(value) { note('document.cookie = ' + String(value).slice(0, 30)); cookie.set.call(this, value) } })
  const seen = (records) => { if (!watch.on) return
    for (const r of records) watch.changes.push(r.type + ' ' + (r.attributeName || '') + ' on <' + (r.target.nodeName || '').toLowerCase() + ' ' + String(r.target.className || '').slice(0, 30) + '>') }
  const observer = new MutationObserver(seen)
  observer.observe(document, { subtree: true, childList: true, attributes: true, characterData: true })
  watch.start = () => { observer.takeRecords(); watch.calls.length = 0; watch.changes.length = 0; watch.on = true }
  watch.stop = () => { seen(observer.takeRecords()); watch.on = false; return { calls: [...watch.calls], changes: [...watch.changes] } }
}

/** A fresh browser profile. `stored` is a choice saved on an earlier visit. Everything the page asks for, every
 *  console error and every Content-Security-Policy violation is collected for the whole run. */
const open = async ({ stored = null, width = 1440, height = 900, ...options } = {}) => {
  const storageState = stored === null ? undefined
    : { cookies: [], origins: [{ origin: BASE, localStorage: [{ name: KEY, value: stored }] }] }
  const context = await browser.newContext({ viewport: { width, height }, storageState, ...options })
  const requests = [], errors = [], csp = []
  if (options.javaScriptEnabled !== false) {
    await context.exposeFunction('__cspSeen', (text) => csp.push(text))
    await context.addInitScript(`document.addEventListener('securitypolicyviolation', (e) => window.__cspSeen(e.violatedDirective + ' ' + e.blockedURI))`)
    await context.addInitScript(WATCH)
  }
  const page = await context.newPage()
  page.on('request', (r) => requests.push(`${r.method()} ${r.url().replace(BASE, '')}`))
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push('exception: ' + e.message))
  return { context, page, requests, errors, csp }
}
const visit = async (page, name, { control = true } = {}) => {
  await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
  if (control) await page.waitForSelector(SETTINGS, { timeout: 5000 })
}
const clean = (group, name, run) => {
  check(group, `${name}: no Content-Security-Policy violation, no console error, every request to this server`,
    run.csp.length === 0 && run.errors.length === 0 && run.requests.every((r) => /^(GET|POST) (\/|data:|blob:)/.test(r)), { csp: run.csp, errors: run.errors, foreign: run.requests.filter((r) => !/^(GET|POST) (\/|data:|blob:)/.test(r)) })
  runs.push({ group, name, requests: run.requests })
}
const opened = (page) => page.waitForSelector(BOX, { timeout: 3000 }).then(() => true, () => false)
const closed = (page) => page.waitForSelector(BOX, { state: 'detached', timeout: 3000 }).then(() => true, () => false)
const focusOn = (page, selector) => page.waitForFunction((s) => document.activeElement === document.querySelector(s), selector, { timeout: 2000 }).then(() => true, () => false)
const until = (page, theme) => page.waitForFunction((t) => document.documentElement.getAttribute('data-theme') === t, theme, { timeout: 3000 }).then(() => true, () => false)
const segment = (page, label) => page.locator(`${BOX} [role="radio"]`, { hasText: new RegExp(`^${label}$`) })

// What the page looks like to its visitor right now.
const STATE = `(() => { const html = document.documentElement, q = (s) => document.querySelector(s), busy = document.getElementById('working'), touched = window.__touched || {}
  const dialog = q('${BOX}'), radios = dialog ? [...dialog.querySelectorAll('[role="radio"]')] : []
  return { theme: html.getAttribute('data-theme'), preference: html.getAttribute('data-theme-preference'), background: getComputedStyle(document.body).backgroundColor,
    label: q('${APPEARANCE}') ? q('${APPEARANCE}').textContent : null, settings: q('${SETTINGS}') ? q('${SETTINGS}').textContent : null, expanded: q('${SETTINGS}') ? q('${SETTINGS}').getAttribute('aria-expanded') : null,
    open: !!dialog, checked: radios.map((e) => e.getAttribute('aria-checked')).join(','), focusOnSettings: document.activeElement === q('${SETTINGS}'),
    storage: { ...localStorage }, session: { ...sessionStorage }, cookie: document.cookie, history: history.length, address: location.href,
    loads: performance.getEntriesByType('navigation').length, marker: window.__marker || null,
    busyBannerHidden: busy ? (busy.hidden || getComputedStyle(busy).display === 'none') : 'no banner',
    field: touched.field ? touched.field.value : 'no field', radio: touched.radio ? touched.radio.checked : 'no radio',
    disclosure: touched.disclosure ? touched.disclosure.open : 'no disclosure', scrollY: window.scrollY } })()`
// Leaves traces a reload or a form reset would wipe: typed text, a chosen radio button, an opened disclosure.
const TOUCH = `(() => { const shown = (e) => e.getClientRects().length > 0 && !e.disabled && !e.readOnly
  const all = (selector) => [...document.querySelectorAll(selector)].filter(shown)
  const field = all('main input[type="text"], main input[type="search"], main input[type="number"], main input:not([type]), main textarea')[0]
  if (field) { field.value = '42'; field.dispatchEvent(new Event('input', { bubbles: true })) }  // a number: the first field may take only numbers
  const radio = [...document.querySelectorAll('main input[type="radio"]')].find((e) => !e.checked && !e.disabled)
  if (radio) radio.click()
  const disclosure = all('main details:not([open])')[0]
  if (disclosure) disclosure.querySelector('summary').click()
  window.__touched = { field, radio, disclosure }; window.__marker = 'kept'
  window.scrollTo(0, 0)
  // When the theme changes, and when the choice was clicked or keyed, to measure "at once".
  window.__timing = {}
  for (const type of ['click', 'keydown']) document.addEventListener(type, (e) => { if (e.target.closest && e.target.closest('[role="radio"]')) window.__timing.chosen = performance.now() }, true)
  new MutationObserver(() => { window.__timing.themed = performance.now() }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-theme-preference'] })
  return { field: !!field, radio: !!radio, disclosure: !!disclosure } })()`
// The open dialog: what it says, where it stands, what it holds.
const DIALOG = `(() => { const d = document.querySelector('${BOX}'); if (!d) return null
  const round = (v) => Math.round(v * 10) / 10, r = d.getBoundingClientRect(), s = document.querySelector('.shell-scrim'), sr = s ? s.getBoundingClientRect() : null, root = document.documentElement
  const sc = document.querySelector('${SCROLLER}') || d  // what scrolls
  const text = (id) => { const e = id && document.getElementById(id); return e ? e.textContent : null }
  const radios = [...d.querySelectorAll('[role="radio"]')], rows = [...d.querySelectorAll('[role="group"][aria-disabled="true"]')], active = document.activeElement
  const seen = (e) => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && getComputedStyle(e).visibility === 'visible' }
  return { name: text(d.getAttribute('aria-labelledby')), description: text(d.getAttribute('aria-describedby')), tag: d.tagName.toLowerCase(),
    box: [r.left, r.top, r.width, r.height].map(round), scrim: sr && [sr.left, sr.top, sr.width, sr.height].map(round), window: [root.clientWidth, window.innerHeight],
    inMount: !!d.closest('.shell-mount.no-print'), scroll: { top: sc.scrollTop, height: sc.scrollHeight, client: sc.clientHeight, width: sc.scrollWidth, clientWidth: sc.clientWidth, boxWidth: d.scrollWidth, boxClientWidth: d.clientWidth },
    region: sc === d ? null : { name: sc.getAttribute('aria-label'), tabIndex: sc.tabIndex },
    pageSideways: root.scrollWidth - root.clientWidth, pageScrollY: window.scrollY,
    headings: [...d.querySelectorAll('h3')].map((h) => h.textContent), radios: radios.map((e) => e.textContent), checked: radios.map((e) => e.getAttribute('aria-checked')).join(','),
    radioBoxes: radios.map((e) => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.width, b.height].map(round) }),
    rows: rows.length, planned: rows.filter((row) => [...row.querySelectorAll('span')].filter((e) => e.textContent === 'Planned' && seen(e)).length === 1).length,
    rowsNamed: rows.filter((row) => text(row.getAttribute('aria-labelledby')) && text(row.getAttribute('aria-describedby'))).length,
    studiesSentence: d.textContent.split(${JSON.stringify(NEXTSTRAIN)}).length - 1, mountSays: document.querySelector('.shell-mount').getAttribute('data-studies-enabled'),
    notes: ["System follows your device's light or dark setting.", 'Saved in this browser only. Other browsers and devices keep their own choice.'].every((t) => d.textContent.includes(t)),
    focusInside: d.contains(active), active: active === d ? 'the dialog box' : (active.getAttribute('aria-label') || active.textContent || '').slice(0, 30), activeRole: active.getAttribute('role') || active.tagName.toLowerCase(),
    buttons: [...d.querySelectorAll('button')].map((b) => (b.getAttribute('aria-label') || b.textContent) + ':' + b.getAttribute('type')).join(' '),
    others: d.querySelectorAll('form, input, select, textarea, a, iframe, [role="button"], [role="switch"], [role="checkbox"], [contenteditable], [tabindex="0"]:not([role="radio"]):not([role="radiogroup"]):not([role="region"])').length,
    saveWords: (d.innerText.match(/\\b(Save|Apply|Submit|Update|OK)\\b/g) || []).join(','),
    // Text outside the dialog that assistive tools can still read. (Radix leaves live regions readable on purpose: the page's "working" banner.)
    exposed: [...document.body.querySelectorAll('*')].filter((e) => !d.contains(e) && !e.closest('script, style, [aria-hidden="true"], [aria-live]') && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())).map((e) => e.outerHTML.slice(0, 80)) } })()`
// Nothing of the page may show through or be reachable: every point of a grid over the window belongs to the dialog
// or to the dimmed layer, and nothing visible outside the header's element is stacked as high as they are.
const COVER = (stacking) => `(() => { const d = document.querySelector('${BOX}'), s = document.querySelector('.shell-scrim'), mount = document.querySelector('.shell-mount'), through = []
  for (let x = 3; x < window.innerWidth; x += Math.max(20, Math.floor(window.innerWidth / 30))) for (let y = 3; y < window.innerHeight; y += 30) {
    const e = document.elementFromPoint(x, y); if (!(e === s || d.contains(e))) through.push([x, y, e ? e.tagName + '.' + String(e.className).slice(0, 30) : null]) }
  const above = !${stacking} ? [] : [...document.body.querySelectorAll('*')].filter((e) => { if (mount.contains(e)) return false
    const cs = getComputedStyle(e); return cs.position !== 'static' && Number(cs.zIndex) >= 50 && cs.display !== 'none' && cs.visibility === 'visible' && Number(cs.opacity) > 0 && e.getClientRects().length > 0 })
    .map((e) => e.tagName + '.' + String(e.className).slice(0, 30) + ' z ' + getComputedStyle(e).zIndex)
  const z = (e) => getComputedStyle(e).zIndex + ' ' + getComputedStyle(e).position
  return { through, above, levels: [z(s), z(d)] } })()`
// Every element of the four planned groups (each group, its heading, its rows and every part of a row).
const PLANNED = `[...document.querySelectorAll('${BOX} .shell-dialog-group')].slice(1).flatMap((g) => [g, ...g.querySelectorAll('*')])`
// The page as a whole, to see that nothing changed: the document as text, what is stored, where the focus is.
const SNAP = `(() => { const html = document.documentElement.outerHTML; let hash = 2166136261
  for (let i = 0; i < html.length; i++) { hash ^= html.charCodeAt(i); hash = Math.imul(hash, 16777619) }
  const d = document.querySelector('${BOX}'), a = document.activeElement
  return { document: html.length + ' characters, hash ' + (hash >>> 0), storage: JSON.stringify({ ...localStorage }), session: JSON.stringify({ ...sessionStorage }), cookie: document.cookie,
    address: location.href, history: history.length, title: document.title, loads: performance.getEntriesByType('navigation').length, marker: window.__marker || null,
    focus: a === d ? 'the dialog box' : a.outerHTML.slice(0, 70), open: !!d, permission: window.Notification ? Notification.permission : 'none' } })()`

/** Tries every planned element with the mouse and the keyboard while everything is watched. */
const tryPlanned = async (group, where, run) => {
  const { page, requests, context } = run
  // A click on text gives the focus to the nearest element around it that can take the focus: for the planned
  // rows that is the part that scrolls ("All settings", ruling F23 item 5). One such click is made first, on the
  // Appearance group's sentence in the same part, so that the watched part starts from that state and every later
  // change would be the planned rows' doing.
  const sentence = await page.evaluate(`(() => { const e = [...document.querySelectorAll('${SCROLLER} p')].find((p) => p.textContent.startsWith('System follows')); e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect(); return [r.left + 20, r.top + r.height / 2] })()`)
  await page.mouse.click(...sentence)
  await page.waitForTimeout(250)
  const count = await page.evaluate(`${PLANNED}.length`)
  // A quiet second first: what the page does on its own in that time must be nothing, or the watch proves little.
  await page.evaluate(() => window.__watch.start())
  let mark = requests.length
  await page.waitForTimeout(1000)
  const idle = await page.evaluate(() => window.__watch.stop())
  const idleRequests = requests.slice(mark)
  const cookiesBefore = JSON.stringify(await context.cookies())
  const before = await page.evaluate(SNAP)
  const touchedBefore = await page.evaluate(STATE)
  await page.evaluate(() => window.__watch.start())
  mark = requests.length
  const missed = [], kinds = {}
  for (let i = 0; i < count; i++) {
    const target = await page.evaluate(`(() => { const e = ${PLANNED}[${i}]; e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2
      const hit = document.elementFromPoint(x, y); return { x, y, on: !!hit && e.contains(hit), what: e.tagName.toLowerCase() + (e.getAttribute('role') ? '[' + e.getAttribute('role') + ']' : ''), text: e.textContent.slice(0, 24) } })()`)
    kinds[target.what] = (kinds[target.what] || 0) + 1
    if (!target.on) { missed.push(target); continue }
    await page.mouse.move(target.x, target.y)
    await page.mouse.click(target.x, target.y)
    if (i % 4 === 0) await page.mouse.dblclick(target.x, target.y)
    if (i % 3 === 0) await page.keyboard.press('Enter')  // goes to whatever has the focus after the click
  }
  // Keys sent to each element itself: a handler on a row would hear them. (The Tab key is tried for real below.)
  await page.evaluate(`(() => { for (const e of ${PLANNED}) { e.focus()
    for (const key of ['Enter', ' ', 'ArrowDown', 'ArrowRight', 'Home', 'a', 'Delete']) for (const type of ['keydown', 'keypress', 'keyup']) e.dispatchEvent(new KeyboardEvent(type, { key, bubbles: true, cancelable: true }))
    for (const type of ['change', 'input', 'contextmenu', 'pointerenter', 'mouseover', 'touchstart', 'touchend']) e.dispatchEvent(new Event(type, { bubbles: true, cancelable: true })) } })()`)
  await page.waitForTimeout(1200)  // anything started late would show by now
  const during = await page.evaluate(() => window.__watch.stop())
  const after = await page.evaluate(SNAP)
  const touchedAfter = await page.evaluate(STATE)
  const cookiesAfter = JSON.stringify(await context.cookies())
  const newRequests = requests.slice(mark)
  tables.planned.push({ where, elements: count, kinds, idle: { calls: idle.calls.length, changes: idle.changes.length, requests: idleRequests.length }, calls: during.calls, changes: during.changes, requests: newRequests })
  check(group, `${where}: the page itself is quiet for a second before the trial (no timer, request or change of its own)`, idle.calls.length === 0 && idle.changes.length === 0 && idleRequests.length === 0, { idle, idleRequests })
  check(group, `${where}: all ${count} elements of the four planned groups were under the pointer when clicked (${Object.entries(kinds).map(([k, n]) => `${n} ${k}`).join(', ')})`, count >= 65 && missed.length === 0, { count, missed })
  check(group, `${where}: clicking and keying every planned element makes no request, stores nothing, starts no timer and makes no element (0 calls of ${'fetch, XMLHttpRequest, sendBeacon, setTimeout, setInterval, requestAnimationFrame, Storage, cookie, history, location, Notification, WebSocket, Image, createElement'.split(', ').length} watched kinds)`,
    during.calls.length === 0 && newRequests.length === 0, { calls: during.calls.slice(0, 12), newRequests })
  check(group, `${where}: nothing in the document changes (0 changes seen; the same ${after.document})`, during.changes.length === 0 && after.document === before.document, { changes: during.changes.slice(0, 12), before: before.document, after: after.document })
  check(group, `${where}: storage, session storage, cookies, the address, the history, the title, the focus and the notification permission are as before; the dialog is still open and the page was not loaded again`,
    same({ ...after, document: 0 }, { ...before, document: 0 }) && cookiesAfter === cookiesBefore && after.open && after.loads === 1 && after.marker === 'kept', { before: { ...before, document: 0 }, after: { ...after, document: 0 }, cookiesBefore, cookiesAfter })
  check(group, `${where}: the theme, the chosen segment, and what was typed and chosen on the page behind are as before`,
    same({ ...touchedAfter, scrollY: 0 }, { ...touchedBefore, scrollY: 0 }), { touchedBefore, touchedAfter })
}

try {
  // A. mouse ------------------------------------------------------------------------------------------------------
  if (ONLY.includes('A')) for (const name of PAGES) for (const width of [1440, 360]) for (const theme of ['light', 'dark']) {
    const where = `${name} ${width} ${theme}`
    const run = await open({ colorScheme: theme, width, height: width === 360 ? 740 : 900 })
    const { context, page, requests } = run
    await visit(page, name)
    const touched = await page.evaluate(TOUCH)
    await page.waitForTimeout(1500)  // charts in view have fetched their data by now
    const before = await page.evaluate(STATE)
    // The page's content as text. (Without the empty style="" that this tool's own screenshots leave on every
    // field of a page: they hide the text cursor for the picture that way.)
    const MAIN = `document.querySelector('main').outerHTML.split(' style=""').join('')`
    const mainBefore = await page.evaluate(MAIN)
    check('A mouse', `${where}: the header shows "Appearance: System" and "Settings"; no dialog, nothing stored (touched: ${Object.keys(touched).filter((k) => touched[k]).join(', ') || 'nothing to touch'})`,
      before.label === 'Appearance: System' && before.settings === 'Settings' && before.expanded === 'false' && !before.open && same(before.storage, {}) && before.theme === theme, before)
    let mark = requests.length
    await page.click(SETTINGS)
    const isOpen = await opened(page)
    const dialog = await page.evaluate(DIALOG)
    check('A mouse', `${where}: a click opens a dialog named "Settings" with its sentence, and the focus is inside it (on "${dialog && dialog.active}")`,
      isOpen && dialog.name === 'Settings' && dialog.description === 'Appearance works now. The settings marked Planned do nothing yet.' && dialog.focusInside && dialog.active === 'Close' && dialog.inMount, dialog)
    check('A mouse', `${where}: it holds the five groups, the three Appearance choices (System marked) with both sentences, and ${dialog.rows} planned rows, each named, described and showing "Planned"`,
      same(dialog.headings, HEADINGS) && same(dialog.radios, ['Light', 'Dark', 'System']) && dialog.checked === 'false,false,true' && dialog.notes && dialog.rows === 12 && dialog.planned === 12 && dialog.rowsNamed === 12, dialog)
    check('A mouse', `${where}: its only buttons are Close and the three choices, each type="button"; no form, field, link or other control; no Save, Apply or Submit word`,
      dialog.buttons === 'Close:button Light:button Dark:button System:button' && dialog.others === 0 && dialog.saveWords === '', dialog)
    check('A mouse', `${where}: the sentence about a saved study's Nextstrain link is shown once, because the page says saved studies are on ("${dialog.mountSays}")`, dialog.mountSays === 'yes' && dialog.studiesSentence === 1, dialog)
    const cover = await page.evaluate(COVER(width === 1440 && theme === 'light'))
    check('A mouse', `${where}: the dimmed layer covers the window (${dialog.scrim}) and nothing of the page is reachable or stacked above it (levels ${cover.levels.join(' / ')}); everything else in the page is hidden from assistive tools`,
      same(dialog.scrim, [0, 0, dialog.window[0], dialog.window[1]]) && cover.through.length === 0 && cover.above.length === 0 && dialog.exposed.length === 0, { cover, scrim: dialog.scrim, window: dialog.window, exposed: dialog.exposed })
    check('A mouse', `${where}: no sideways scrolling of the page (${dialog.pageSideways}) or of the dialog (${dialog.scroll.width} in ${dialog.scroll.clientWidth}); opening made no request and stored nothing`,
      dialog.pageSideways <= 0 && dialog.scroll.width <= dialog.scroll.clientWidth && requests.length === mark && same((await page.evaluate(STATE)).storage, {}), { dialog, newRequests: requests.slice(mark) })
    await page.screenshot({ path: path.join(outDir, `A_${name}__${width}_${theme}_open.jpg`), type: 'jpeg', quality: 70 })
    // The wheel scrolls the dialog, not the page behind it.
    await page.mouse.move(dialog.box[0] + dialog.box[2] / 2, dialog.box[1] + dialog.box[3] / 2)
    await page.mouse.wheel(0, 240)
    await page.waitForTimeout(250)
    const wheeled = await page.evaluate(DIALOG)
    check('A mouse', `${where}: the wheel scrolls the dialog (${wheeled.scroll.top} of ${wheeled.scroll.height - wheeled.scroll.client} px) and the page behind stays where it was`,
      wheeled.scroll.top > 0 && wheeled.pageScrollY === dialog.pageScrollY, wheeled.scroll)

    await tryPlanned('A mouse', where, run)
    await page.screenshot({ path: path.join(outDir, `A_${name}__${width}_${theme}_after_planned_tried.jpg`), type: 'jpeg', quality: 70 })

    // The working group: Dark, chosen in the dialog.
    await page.evaluate(`document.querySelector('${SCROLLER}').scrollTop = 0`)
    mark = requests.length
    await segment(page, 'Dark').click()
    const dark = await page.evaluate(STATE)
    const timing = await page.evaluate(() => window.__timing)
    check('A mouse', `${where}: Dark, chosen in the dialog, applies at once (${Math.round((timing.themed - timing.chosen) * 10) / 10} ms): theme, page colour, the header button reads "${dark.label}", the segment is marked, and the dialog stays open`,
      dark.theme === 'dark' && dark.preference === 'dark' && dark.background === PAGE_COLOUR.dark && dark.label === 'Appearance: Dark' && dark.checked === 'false,true,false' && dark.open && timing.themed - timing.chosen < 50, { dark, timing })
    await page.waitForTimeout(600)
    check('A mouse', `${where}: only "${KEY}" is saved; no request, no reload, no history entry; session storage and cookies as before`,
      same(dark.storage, { [KEY]: 'dark' }) && same(dark.session, before.session) && dark.cookie === before.cookie && requests.length === mark && dark.loads === 1 && dark.marker === 'kept' && dark.history === before.history, { dark, newRequests: requests.slice(mark) })
    check('A mouse', `${where}: typed text, the chosen radio button and the open disclosure of the page behind are kept; the busy banner stays hidden`,
      dark.field === before.field && dark.radio === before.radio && dark.disclosure === before.disclosure && same(dark.busyBannerHidden, before.busyBannerHidden), { before, dark })
    await page.screenshot({ path: path.join(outDir, `A_${name}__${width}_${theme}_dark_chosen_in_the_dialog.jpg`), type: 'jpeg', quality: 70 })
    // Close with the close button: the focus returns to Settings and the page is as it was.
    await page.click(CLOSE)
    const shut = (await closed(page)) && (await focusOn(page, SETTINGS))
    const afterClose = await page.evaluate(STATE)
    const mainAfter = await page.evaluate(MAIN)
    const leftovers = await page.evaluate(() => ({ body: [...document.body.attributes].map((a) => `${a.name}="${a.value}"`).join(' '), marks: document.querySelectorAll('[data-aria-hidden], [inert], [data-scroll-locked], [data-radix-focus-guard]').length, scrim: document.querySelectorAll('.shell-scrim, [role="dialog"]').length,
      bodyLook: getComputedStyle(document.body).pointerEvents + ' ' + getComputedStyle(document.body).overflow + ' ' + getComputedStyle(document.body).position }))
    let at = 0
    while (at < mainBefore.length && mainBefore[at] === mainAfter[at]) at++
    const difference = mainAfter === mainBefore ? null : [mainBefore.slice(Math.max(0, at - 90), at + 70), mainAfter.slice(Math.max(0, at - 90), at + 70)]
    check('A mouse', `${where}: the close button closes it and the focus is back on the Settings button; the page did not scroll and its content is exactly as before the dialog was opened`,
      shut && afterClose.expanded === 'false' && afterClose.scrollY === before.scrollY && mainAfter === mainBefore && afterClose.field === before.field && leftovers.marks === 0 && leftovers.scrim === 0 && leftovers.bodyLook === 'auto visible static', { afterClose, leftovers, difference })
    report[report.length - 1].detail = { leftovers, difference }
    // The header menu shows the same choice, and a choice made there shows in the dialog.
    await page.click(APPEARANCE)
    const menu = await page.evaluate(() => [...document.querySelectorAll('[role="menuitemradio"]')].map((e) => e.textContent + ':' + e.getAttribute('aria-checked')).join(' '))
    await page.getByRole('menuitemradio', { name: 'Light', exact: true }).click()
    await page.click(SETTINGS)
    await opened(page)
    const viaMenu = await page.evaluate(STATE)
    check('A mouse', `${where}: the header menu marks Dark (${menu}); Light chosen there shows in the dialog (Light marked) and is what is saved`,
      menu === 'Light:false Dark:true System:false' && viaMenu.checked === 'true,false,false' && viaMenu.theme === 'light' && same(viaMenu.storage, { [KEY]: 'light' }), { menu, viaMenu })
    await segment(page, 'Dark').click()
    await page.keyboard.press('Escape')
    const escaped = (await closed(page)) && (await focusOn(page, SETTINGS))
    check('A mouse', `${where}: Escape closes it and the focus is back on the Settings button`, escaped, await page.evaluate(STATE))
    // A reload keeps the choice, and both places show it.
    await page.reload({ waitUntil: 'load' })
    await page.waitForSelector(SETTINGS)
    await page.click(SETTINGS)
    await opened(page)
    const reloaded = await page.evaluate(STATE)
    check('A mouse', `${where}: a reload keeps Dark: the page is dark, the header button reads "${reloaded.label}" and the dialog marks Dark`,
      reloaded.theme === 'dark' && reloaded.background === PAGE_COLOUR.dark && reloaded.label === 'Appearance: Dark' && reloaded.checked === 'false,true,false' && same(reloaded.storage, { [KEY]: 'dark' }), reloaded)
    // System, with the system's own setting turned round, then a click beside the dialog.
    await segment(page, 'System').click()
    const other = theme === 'light' ? 'dark' : 'light'
    await page.emulateMedia({ colorScheme: other })
    const followed = await until(page, other)
    const system = await page.evaluate(STATE)
    check('A mouse', `${where}: System, chosen in the dialog, follows the system when it turns ${other}, without a reload`, followed && system.preference === 'system' && system.checked === 'false,false,true' && system.label === 'Appearance: System' && same(system.storage, { [KEY]: 'system' }) && system.loads === 1, system)
    if (width > 640) {
      await page.mouse.click(40, 700)
      const beside = (await closed(page)) && (await focusOn(page, SETTINGS))
      check('A mouse', `${where}: a click beside the dialog closes it and the focus is back on the Settings button`, beside, await page.evaluate(STATE))
    }
    clean('A mouse', where, run)
    await context.close()
  }

  // B. keyboard only ----------------------------------------------------------------------------------------------
  if (ONLY.includes('B')) for (const name of PAGES) for (const width of [1440, 360]) for (const theme of ['light', 'dark']) {
    const where = `${name} ${width} ${theme}`
    // 1440 x 700 and 360 x 740: windows lower than the dialog's content (ruling F23 item 5 names these two)
    const run = await open({ colorScheme: theme, width, height: width === 360 ? 740 : 700 })
    const { context, page, requests } = run
    await visit(page, name)
    await page.evaluate(TOUCH)
    await page.waitForTimeout(1200)
    const before = await page.evaluate(STATE)
    const on = (selector) => page.evaluate((s) => document.activeElement === document.querySelector(s), selector)
    await page.evaluate(() => { if (document.activeElement) document.activeElement.blur(); window.scrollTo(0, 0) })
    let tabs = 0, viaAppearance = false
    while (tabs < 80 && !(await on(SETTINGS))) { viaAppearance = await on(APPEARANCE); await page.keyboard.press('Tab'); tabs++ }
    const ring = await page.evaluate((s) => { const b = document.querySelector(s), cs = getComputedStyle(b)
      return { matches: b.matches(':focus-visible'), outline: `${cs.outlineWidth} ${cs.outlineStyle} ${cs.outlineColor}`, offset: cs.outlineOffset } }, SETTINGS)
    check('B keyboard', `${where}: Tab reaches Settings (${tabs} presses from the top), directly after the Appearance button, and it shows the focus outline`,
      (await on(SETTINGS)) && viaAppearance && ring.matches && /^2px solid rgb/.test(ring.outline) && ring.offset === '2px', { tabs, viaAppearance, ring })
    const mark = requests.length
    await page.keyboard.press('Enter')
    const isOpen = (await opened(page)) && (await focusOn(page, CLOSE))
    const first = await page.evaluate(DIALOG)
    const closeRing = await page.evaluate((s) => { const b = document.querySelector(s), cs = getComputedStyle(b); return { matches: b.matches(':focus-visible'), outline: `${cs.outlineWidth} ${cs.outlineStyle}` } }, CLOSE)
    check('B keyboard', `${where}: Enter opens the dialog and the focus is on its close button, with the focus outline`, isOpen && first.active === 'Close' && closeRing.matches && closeRing.outline === '2px solid', { first, closeRing })
    await page.screenshot({ path: path.join(outDir, `B_${name}__${width}_${theme}_opened_by_keyboard.jpg`), type: 'jpeg', quality: 70 })
    // The focus stays inside: seven Tabs forward and five back, every stop is the close button, the part that
    // scrolls ("All settings", ruling F23 item 5) or the chosen segment.
    const stops = []
    for (const key of ['Tab', 'Tab', 'Tab', 'Tab', 'Tab', 'Tab', 'Tab', 'Shift+Tab', 'Shift+Tab', 'Shift+Tab', 'Shift+Tab', 'Shift+Tab']) {
      await page.keyboard.press(key)
      const stop = await page.evaluate(DIALOG)
      stops.push({ key, inside: stop.focusInside, on: stop.active, role: stop.activeRole })
    }
    const names = stops.map((s) => s.on)
    check('B keyboard', `${where}: Tab and Shift+Tab stay inside the dialog and stop only on Close, the part that scrolls and the chosen segment: ${names.join(' > ')}`,
      stops.every((s) => s.inside && ((s.on === 'Close' && s.role === 'button') || (s.on === 'All settings' && s.role === 'region') || (s.on === 'System' && s.role === 'radio'))) && same(names.slice(0, 7), ['All settings', 'System', 'Close', 'All settings', 'System', 'Close', 'All settings']) && same(names.slice(7), ['Close', 'System', 'All settings', 'Close', 'System']), stops)
    // The arrow keys choose, as in any radio group. The key is held for 60 ms, as a finger holds it: Radix moves
    // the focus a moment after the key goes down and chooses only while the key is still down.
    const HELD = { delay: 60 }
    await page.keyboard.press('ArrowLeft', HELD)  // the last Shift+Tab left the focus on the chosen segment
    const dark = await page.evaluate(STATE)
    const onDark = await page.evaluate(DIALOG)
    const timing = await page.evaluate(() => window.__timing)
    check('B keyboard', `${where}: ArrowLeft on the segments moves to Dark and chooses it at once (${Math.round((timing.themed - timing.chosen) * 10) / 10} ms): dark page, "${dark.label}" in the header, only "${KEY}" saved, no request`,
      onDark.active === 'Dark' && dark.theme === 'dark' && dark.background === PAGE_COLOUR.dark && dark.label === 'Appearance: Dark' && dark.checked === 'false,true,false' && same(dark.storage, { [KEY]: 'dark' }) && requests.length === mark && dark.loads === 1 && timing.themed - timing.chosen < 50, { dark, timing, newRequests: requests.slice(mark) })
    await page.keyboard.press('ArrowRight', HELD)
    await page.keyboard.press('ArrowRight', HELD)
    const light = await page.evaluate(STATE)
    check('B keyboard', `${where}: ArrowRight twice goes on to System and round to Light, which applies (light page, "light" saved)`, light.theme === 'light' && light.checked === 'true,false,false' && same(light.storage, { [KEY]: 'light' }) && light.label === 'Appearance: Light', light)
    // The dialog is taller than the window. With the focus on the part that scrolls (one Shift+Tab from the
    // segment), the browser's own keys scroll it: ArrowDown a little, End to its end, where the last planned group
    // is in view, Home back to the top, PageDown a page. The page behind stays, and the choice does not change.
    // (On a segment the arrow keys belong to the radio group, as in any radio group: tested above.)
    await page.keyboard.press('Shift+Tab')  // to the part that scrolls
    const onRegion = await page.evaluate(DIALOG)
    const regionRing = await page.evaluate((s) => { const e = document.querySelector(s), cs = getComputedStyle(e); return { matches: e.matches(':focus-visible'), outline: `${cs.outlineWidth} ${cs.outlineStyle}`, offset: cs.outlineOffset } }, SCROLLER)
    check('B keyboard', `${where}: Shift+Tab from the segment reaches the part that scrolls: a region named "${onRegion.region && onRegion.region.name}", with the focus outline inside its edge (${regionRing.outline}, offset ${regionRing.offset})`,
      onRegion.active === 'All settings' && onRegion.activeRole === 'region' && onRegion.region.tabIndex === 0 && regionRing.matches && regionRing.outline === '2px solid' && regionRing.offset === '-2px', { onRegion, regionRing })
    await page.keyboard.press('ArrowDown')
    await page.waitForTimeout(250)
    const nudged = await page.evaluate(DIALOG)
    await page.keyboard.press('End')
    await page.waitForTimeout(300)
    const scrolled = await page.evaluate(DIALOG)
    const lastGroup = await page.evaluate((s) => { const sc = document.querySelector(s), groups = sc.querySelectorAll('.shell-dialog-group'), last = groups[groups.length - 1].getBoundingClientRect(), box = sc.getBoundingClientRect()
      return { top: Math.round(last.top), bottom: Math.round(last.bottom), boxTop: Math.round(box.top), boxBottom: Math.round(box.bottom), heading: groups[groups.length - 1].querySelector('h3').textContent } }, SCROLLER)
    await page.screenshot({ path: path.join(outDir, `B_${name}__${width}_${theme}_end_by_keyboard.jpg`), type: 'jpeg', quality: 70 })
    check('B keyboard', `${where}: with the focus on that part, ArrowDown scrolls it (${nudged.scroll.top} px) and End takes it to its end (${scrolled.scroll.top} of ${scrolled.scroll.height - scrolled.scroll.client} px): the last planned group ("${lastGroup.heading}", y ${lastGroup.top} to ${lastGroup.bottom}) is in view (${lastGroup.boxTop} to ${lastGroup.boxBottom}); the choice and the page behind do not move`,
      nudged.scroll.top > 0 && scrolled.active === 'All settings' && Math.abs(scrolled.scroll.top - (scrolled.scroll.height - scrolled.scroll.client)) <= 1 && lastGroup.top >= lastGroup.boxTop && lastGroup.bottom <= lastGroup.boxBottom && scrolled.pageScrollY === first.pageScrollY && scrolled.checked === 'true,false,false', { nudged: nudged.scroll, scrolled: scrolled.scroll, lastGroup, checked: scrolled.checked })
    await page.keyboard.press('Home')
    await page.waitForTimeout(300)
    const home = await page.evaluate(DIALOG)
    await page.keyboard.press('PageDown')
    await page.waitForTimeout(300)
    const paged = await page.evaluate(DIALOG)
    check('B keyboard', `${where}: Home takes it back to the top (${home.scroll.top} px) and PageDown scrolls it by a page (${paged.scroll.top} px); the focus stays on it`,
      home.scroll.top === 0 && paged.scroll.top > nudged.scroll.top && paged.active === 'All settings' && paged.pageScrollY === first.pageScrollY && paged.checked === 'true,false,false', { home: home.scroll, paged: paged.scroll })
    await page.keyboard.press('Escape')
    const escaped = (await closed(page)) && (await focusOn(page, SETTINGS))
    const afterEscape = await page.evaluate(STATE)
    check('B keyboard', `${where}: Escape closes the dialog, the focus is back on the Settings button, the choice stays, and what was typed on the page is kept`,
      escaped && afterEscape.theme === 'light' && afterEscape.expanded === 'false' && afterEscape.field === before.field && afterEscape.radio === before.radio && afterEscape.disclosure === before.disclosure && afterEscape.loads === 1, afterEscape)
    await page.keyboard.press('Space')
    const again = (await opened(page)) && (await focusOn(page, CLOSE))
    await page.keyboard.press('Enter')
    const shut = (await closed(page)) && (await focusOn(page, SETTINGS))
    check('B keyboard', `${where}: Space opens it again (focus on Close) and Enter on Close closes it; the focus is back on Settings`, again && shut, await page.evaluate(STATE))
    await page.keyboard.press('Tab')
    check('B keyboard', `${where}: Tab then leaves the header controls (the focus is not held)`, !(await on(SETTINGS)) && !(await on(APPEARANCE)) && (await page.evaluate(() => document.activeElement !== document.body && !document.activeElement.closest('.shell-mount'))), await page.evaluate(() => document.activeElement.outerHTML.slice(0, 120)))
    check('B keyboard', `${where}: no request from the first key to the last`, requests.length === mark, requests.slice(mark))
    clean('B keyboard', where, run)
    await context.close()
  }

  // C. looks ------------------------------------------------------------------------------------------------------
  if (ONLY.includes('C')) for (const theme of ['light', 'dark']) for (const width of [1440, 360]) {
    const where = `upload ${width} ${theme}`
    const run = await open({ colorScheme: theme, width, height: width === 360 ? 740 : 900 })
    const { context, page } = run
    await visit(page, 'upload')
    await page.evaluate(() => { window.__look = {
      rgb: (text) => (text.match(/[\d.]+/g) || []).slice(0, 4).map(Number),
      behind: (element) => { for (let e = element; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor; const p = window.__look.rgb(c); if (!(p.length === 4 && p[3] === 0)) return c } return 'rgb(255, 255, 255)' },
      ratio: (a, b) => { const lum = (c) => { const [r, g, bl] = window.__look.rgb(c).slice(0, 3).map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * bl }
        const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return Math.round(((hi + 0.05) / (lo + 0.05)) * 100) / 100 },
      token: (name) => { const probe = document.createElement('i'); probe.style.color = 'var(' + name + ')'; document.body.append(probe); const c = getComputedStyle(probe).color; probe.remove(); return c } } })
    const tokens = await page.evaluate(() => Object.fromEntries(['--surface', '--surface-alt', '--surface-raised', '--ink', '--ink-muted', '--heading', '--accent', '--accent-strong', '--on-accent', '--border', '--page', '--focus-color', '--neutral-border', '--control-border'].map((t) => [t, window.__look.token(t)])))
    // The Settings button of the header: the quiet kind, as the Appearance button beside it.
    const buttonLook = (selector) => page.evaluate((s) => { const b = document.querySelector(s), cs = getComputedStyle(b), r = b.getBoundingClientRect()
      return { fill: cs.backgroundColor, edge: cs.borderTopColor, text: cs.color, height: Math.round(r.height * 10) / 10, width: Math.round(r.width * 10) / 10, font: cs.fontSize + ' ' + cs.fontWeight, padding: cs.paddingTop + ' ' + cs.paddingRight, state: b.getAttribute('data-state'), transition: cs.transitionDuration, animation: cs.animationName, behind: window.__look.behind(b.parentElement) } }, selector)
    await page.mouse.move(5, 600)
    const rest = await buttonLook(SETTINGS), beside = await buttonLook(APPEARANCE)
    const gap = await page.evaluate(([a, s]) => Math.round((document.querySelector(s).getBoundingClientRect().left - document.querySelector(a).getBoundingClientRect().right) * 10) / 10, [APPEARANCE, SETTINGS])
    // Ruling F23 item 4: the secondary controls' edge and the height of the page's small secondary button.
    check('C looks', `${where}: the Settings button looks as the Appearance button beside it (surface fill, the secondary controls' edge, heading text, 35.2 px high, 14 px semibold), ${rest.width} px wide, ${gap} px to its right`,
      rest.fill === tokens['--surface'] && rest.edge === tokens['--control-border'] && rest.text === tokens['--heading'] && rest.height === 35.2 && rest.width === 76 && rest.font === '14px 600' && rest.padding === '0px 10px' && same({ ...rest, width: 0, state: 0 }, { ...beside, width: 0, state: 0 }) && gap === 8, { rest, beside, gap })
    await page.hover(SETTINGS)
    const hovered = await buttonLook(SETTINGS)
    check('C looks', `${where}: pointed at, it has the alternate fill, the accent edge and the strong accent text`, hovered.fill === tokens['--surface-alt'] && hovered.edge === tokens['--accent'] && hovered.text === tokens['--accent-strong'], hovered)
    await page.click(SETTINGS)
    await opened(page)
    await page.mouse.move(5, 5)
    // Everything the dialog shows, with the colour behind it.
    const LOOK = `(() => { const L = window.__look, d = document.querySelector('${BOX}'), cs = (e) => getComputedStyle(e), px = (v) => Math.round(v * 10) / 10
      const text = [...d.querySelectorAll('*')].filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())).map((e) => ({ what: e.tagName.toLowerCase() + ' "' + e.textContent.trim().slice(0, 26) + '"', colour: cs(e).color, behind: L.behind(e), ratio: L.ratio(cs(e).color, L.behind(e)), font: cs(e).fontSize + ' ' + cs(e).fontWeight, margin: cs(e).marginTop + ' ' + cs(e).marginBottom }))
      const close = d.querySelector('button[aria-label="Close"]'), radios = [...d.querySelectorAll('[role="radio"]')], tags = [...d.querySelectorAll('span')].filter((e) => e.textContent === 'Planned'), head = d.querySelector('.shell-dialog-head'), scrim = document.querySelector('.shell-scrim')
      const control = (e) => ({ fill: cs(e).backgroundColor, edge: cs(e).borderTopColor, edgeStyle: cs(e).borderTopWidth + ' ' + cs(e).borderTopStyle, text: cs(e).color, around: L.behind(e.parentElement), box: [px(e.getBoundingClientRect().width), px(e.getBoundingClientRect().height)], minHeight: cs(e).minHeight, padding: [cs(e).paddingTop, cs(e).paddingRight, cs(e).paddingBottom, cs(e).paddingLeft].join(' '), font: cs(e).fontSize + ' ' + cs(e).fontWeight, radius: cs(e).borderTopLeftRadius, cursor: cs(e).cursor, state: e.getAttribute('data-state'), outline: cs(e).outlineWidth + ' ' + cs(e).outlineStyle + ' ' + cs(e).outlineColor, offset: cs(e).outlineOffset })
      const edges = []
      const edge = (what, a, b) => edges.push({ what, a, b, ratio: L.ratio(a, b) })
      const c = control(close)
      edge('close button: edge against the dialog', c.edge, c.around); edge('close button: icon on its fill', c.text, c.fill)
      for (const r of radios) { const k = control(r)
        if (r.getAttribute('aria-checked') === 'true') edge('chosen segment "' + r.textContent + '": fill against the dialog', k.fill, k.around)
        else { edge('segment "' + r.textContent + '": edge against the dialog', k.edge, k.around); if (k.fill !== k.around) edge('segment "' + r.textContent + '": edge against its fill', k.edge, k.fill) } }
      edge('the word "Planned": dashed edge against the dialog', cs(tags[0]).borderTopColor, L.behind(tags[0]))
      if (cs(d).borderTopWidth !== '0px') edge('the dialog: edge against its fill', cs(d).borderTopColor, cs(d).backgroundColor)  // the sheet has no edge
      const moving = [scrim, d, head, close, ...radios, ...tags.slice(0, 1), ...d.querySelectorAll('h2, h3, p')].filter((e) => !((cs(e).transitionDuration === '0s' || cs(e).transitionProperty === 'none') && cs(e).animationName === 'none')).map((e) => e.tagName + '.' + e.className.slice(0, 20))
      const box = d.getBoundingClientRect(), icon = close.querySelector('svg').getBoundingClientRect(), group = d.querySelectorAll('.shell-dialog-group')
      return { text, edges, moving, close: c, radios: radios.map(control), tag: { ...control(tags[0]), all: tags.length, same: tags.every((t) => cs(t).borderTopStyle === 'dashed' && cs(t).color === cs(tags[0]).color && cs(t).borderTopColor === cs(tags[0]).borderTopColor) },
        dialog: { fill: cs(d).backgroundColor, edge: cs(d).borderTopWidth + ' ' + cs(d).borderTopStyle + ' ' + cs(d).borderTopColor, radius: cs(d).borderTopLeftRadius, shadow: cs(d).boxShadow, text: cs(d).color, align: cs(d).textAlign, box: [px(box.left), px(box.top), px(box.width), px(box.height)], position: cs(d).position, z: cs(d).zIndex, maxHeight: cs(d).maxHeight, overflowY: cs(d).overflowY },
        scrim: { fill: cs(scrim).backgroundColor, position: cs(scrim).position, z: cs(scrim).zIndex }, head: { fill: cs(head).backgroundColor, line: cs(head).borderBottomWidth + ' ' + cs(head).borderBottomStyle + ' ' + cs(head).borderBottomColor, position: cs(head).position, padding: cs(head).paddingTop + ' ' + cs(head).paddingLeft, height: px(head.getBoundingClientRect().height) },
        icon: [px(icon.width), px(icon.height)], groupLine: cs(group[1]).borderTopWidth + ' ' + cs(group[1]).borderTopStyle + ' ' + cs(group[1]).borderTopColor, groupGap: cs(group[1]).marginTop + ' ' + cs(group[1]).paddingTop,
        rowGap: cs(d.querySelector('[role="group"][aria-disabled]')).marginTop, segmentsGap: cs(d.querySelector('[role="radiogroup"]')).gap, segmentsDirection: cs(d.querySelector('[role="radiogroup"]')).flexDirection, bodyPadding: cs(head.nextElementSibling).paddingLeft + ' ' + cs(head.nextElementSibling).paddingBottom } })()`
    const look = await page.evaluate(LOOK)
    const T = tokens
    const lowText = look.text.filter((t) => t.ratio < 4.5), lowEdges = look.edges.filter((e) => e.ratio < 3)
    const colours = [...new Set(look.text.map((t) => `${t.colour} on ${t.behind} = ${t.ratio}:1`))]
    check('C looks', `${where}: all ${look.text.length} texts of the dialog are at least 4.5:1 against what is behind them (lowest ${Math.min(...look.text.map((t) => t.ratio))}:1; ${colours.length} colour pairs)`, lowText.length === 0 && look.text.length >= 45, { lowText, colours })
    check('C looks', `${where}: every control edge, the icon and the dashed edge of "Planned" are at least 3:1 (lowest ${Math.min(...look.edges.map((e) => e.ratio))}:1 of ${look.edges.length})`, lowEdges.length === 0 && look.edges.length >= 6, { lowEdges, edges: look.edges })
    check('C looks', `${where}: the dialog stands on the raised surface with a visible edge and a shadow, text left-aligned, over a dimmed layer; both are fixed at level 50`,
      look.dialog.fill === T['--surface-raised'] && (width > 640 ? look.dialog.edge === `1px solid ${T['--ink-muted']}` : look.dialog.edge.startsWith('0px none')) && look.dialog.text === T['--ink'] && look.dialog.align === 'left' && look.dialog.position === 'fixed' && look.dialog.z === '50' && look.scrim.position === 'fixed' && look.scrim.z === '50' &&
      (width > 640 ? look.dialog.shadow !== 'none' && look.dialog.radius === '8px' : look.dialog.shadow === 'none' && look.dialog.radius === '0px') && /^rgba\(/.test(look.scrim.fill) && look.head.position === 'static' && look.dialog.overflowY === 'hidden' && look.head.fill === T['--surface-raised'], { dialog: look.dialog, scrim: look.scrim, head: look.head })
    const [light, darkSegment, system] = look.radios
    check('C looks', `${where}: the segments are 40 px high, 14 px semibold, with none of the page's own button rule showing; the chosen one has the accent fill and on-accent text, the others the surface fill, the secondary controls' edge and heading text`,
      look.radios.every((r) => r.box[1] === 40 && r.minHeight === '40px' && r.font === '14px 600' && r.padding === '0px 12px 0px 12px' && r.edgeStyle === '1px solid' && r.cursor === 'pointer' && r.radius === '4px') &&
      system.state === 'checked' && system.fill === T['--accent'] && system.text === T['--on-accent'] && system.edge === T['--accent'] && [light, darkSegment].every((r) => r.state === 'unchecked' && r.fill === T['--surface'] && r.edge === T['--control-border'] && r.text === T['--heading']) &&
      look.segmentsDirection === (width <= 420 ? 'column' : 'row'), { radios: look.radios, direction: look.segmentsDirection })
    check('C looks', `${where}: the close button is ${look.close.box.join(' x ')} px (at least 24 x 24) with a ${look.icon.join(' x ')} px icon; "Planned" is 12 px semibold in a dashed pill with the neutral edge colour on all ${look.tag.all} rows`,
      look.close.box[0] >= 24 && look.close.box[1] >= 24 && look.close.minHeight === '28px' && same(look.icon, [16, 16]) && look.close.fill === T['--surface'] && look.close.edge === T['--control-border'] && look.close.text === T['--heading'] &&
      look.tag.font === '12px 600' && look.tag.edgeStyle === '1px dashed' && look.tag.text === T['--ink-muted'] && look.tag.edge === T['--neutral-border'] && look.tag.all === 12 && look.tag.same, { close: look.close, icon: look.icon, tag: look.tag })
    const fonts = Object.fromEntries(look.text.map((t) => [t.what.split(' ')[0], t.font]))
    check('C looks', `${where}: title 20 px, group headings 16 px, everything else 14 px (12 px "Planned"); no heading or paragraph keeps the page's own bottom margin`,
      fonts.h2 === '20px 600' && fonts.h3 === '16px 600' && look.text.filter((t) => t.what.startsWith('p ')).every((t) => t.font === '14px 400' && t.margin.endsWith(' 0px')) && look.text.filter((t) => /^h[23] /.test(t.what)).every((t) => t.margin === '0px 0px'), look.text.map((t) => [t.what, t.font, t.margin]))
    check('C looks', `${where}: nothing of the dialog is animated or eased (the dimmed layer, the box, its title row, the buttons, the segments, the texts)`, look.moving.length === 0, look.moving)
    // Pointed at: the close button and a segment that is not chosen.
    await page.hover(CLOSE)
    const closeHover = (await page.evaluate(LOOK)).close
    await segment(page, 'Light').hover()
    const lightHover = (await page.evaluate(LOOK)).radios[0]
    await segment(page, 'System').hover()
    const systemHover = (await page.evaluate(LOOK)).radios[2]
    const ratio = (a, b) => page.evaluate(([x, y]) => window.__look.ratio(x, y), [a, b])
    const hoverPairs = { 'close button pointed at: icon on its fill': [await ratio(closeHover.text, closeHover.fill), 3], 'close button pointed at: edge against the dialog': [await ratio(closeHover.edge, closeHover.around), 3],
      'segment pointed at: text on its fill': [await ratio(lightHover.text, lightHover.fill), 4.5], 'segment pointed at: edge against the dialog': [await ratio(lightHover.edge, lightHover.around), 3] }
    check('C looks', `${where}: pointed at, the close button has the alternate fill, accent edge and strong accent icon, a segment the alternate fill; the chosen segment does not change; every pair passes (${Object.values(hoverPairs).map(([r]) => r).join(', ')}:1)`,
      closeHover.fill === T['--surface-alt'] && closeHover.edge === T['--accent'] && closeHover.text === T['--accent-strong'] && lightHover.fill === T['--surface-alt'] && lightHover.text === T['--heading'] && systemHover.fill === T['--accent'] && systemHover.text === T['--on-accent'] &&
      Object.values(hoverPairs).every(([r, least]) => r >= least), { closeHover, lightHover, systemHover, hoverPairs })
    // The focus outline, on the close button and on a segment, reached by keyboard (Tab goes round Close, the part
    // that scrolls and the chosen segment; at most three presses reach each).
    await page.mouse.move(5, 5)
    const tabTo = async (name) => { for (let i = 0; i < 4 && (await page.evaluate(DIALOG)).active !== name; i++) await page.keyboard.press('Tab') }
    await tabTo('System')
    const onSegment = (await page.evaluate(LOOK)).radios[2]
    await tabTo('Close')
    const onClose = (await page.evaluate(LOOK)).close
    const colour = (outline) => outline.replace(/^2px solid /, '')
    const focusPairs = { 'focus outline of the close button against the dialog': await ratio(colour(onClose.outline), onClose.around), 'focus outline of the chosen segment against the dialog': await ratio(colour(onSegment.outline), onSegment.around) }
    check('C looks', `${where}: the focus outline is 2 px solid in the focus colour, 2 px away, on the close button and on a segment (${Object.values(focusPairs).join(', ')}:1 against the dialog)`,
      /^2px solid rgb/.test(onClose.outline) && /^2px solid rgb/.test(onSegment.outline) && colour(onClose.outline) === T['--focus-color'] && colour(onSegment.outline) === T['--focus-color'] && onClose.offset === '2px' && onSegment.offset === '2px' && Object.values(focusPairs).every((r) => r >= 3), { onClose, onSegment, focusPairs })
    tables.looks[where] = { tokens, settingsButton: rest, gapBetweenTheTwoButtons: gap, dialog: look.dialog, scrim: look.scrim, head: look.head, closeButton: look.close, icon: look.icon, segments: look.radios, segmentsGap: look.segmentsGap, segmentsDirection: look.segmentsDirection,
      plannedTag: look.tag, groupLine: look.groupLine, groupGap: look.groupGap, rowGap: look.rowGap, bodyPadding: look.bodyPadding, fonts, textPairs: colours, edgePairs: look.edges, hoverPairs, focusPairs }
    await page.screenshot({ path: path.join(outDir, `C_upload__${width}_${theme}_focus_on_close.jpg`), type: 'jpeg', quality: 80 })
    clean('C looks', where, run)
    await context.close()
    // The same for a visitor who asked the system for less motion: still nothing moves.
    const calm = await open({ colorScheme: theme, width, reducedMotion: 'reduce' })
    await visit(calm.page, 'upload')
    await calm.page.click(SETTINGS)
    await opened(calm.page)
    const still = (await calm.page.evaluate(`(() => { window.__look = { rgb: () => [], behind: () => 'rgb(255, 255, 255)', ratio: () => 21 }; return ${LOOK} })()`)).moving
    check('C looks', `${where}: with "reduce motion" asked for, still nothing is animated`, still.length === 0, still)
    await calm.context.close()
  }

  // D. placement --------------------------------------------------------------------------------------------------
  const SIZES = [[1440, 900], [1100, 900], [900, 900], [899, 900], [641, 900], [640, 900], [420, 800], [360, 740], [1440, 420], [640, 360]]
  if (ONLY.includes('D')) for (const name of PAGES) for (const [width, height] of SIZES) for (const theme of ['light', 'dark']) {
    if (height < 700 && (name !== 'upload' || theme !== 'light')) continue  // the two low windows once
    const where = `${name} ${width}x${height} ${theme}`
    const run = await open({ colorScheme: theme, width, height })
    const { context, page } = run
    await visit(page, name)
    const pageBefore = await page.evaluate(() => ({ sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth, y: window.scrollY }))
    await page.click(SETTINGS)
    await opened(page)
    const d = await page.evaluate(DIALOG)
    const cover = await page.evaluate(COVER(false))
    const [left, top, w, h] = d.box
    const sheet = width <= 640
    const wanted = Math.min(640, width - 32)
    const placed = sheet ? same(d.box, [0, 0, d.window[0], d.window[1]])
      : Math.abs(w - wanted) <= 0.5 && Math.abs(left - (d.window[0] - w) / 2) <= 0.6 && Math.abs(top - (d.window[1] - h) / 2) <= 0.6 && h <= d.window[1] * 0.85 + 0.5 && top >= 0 && left >= 16 - 0.5
    check('D placement', `${where}: ${sheet ? 'a sheet that fills the window' : `a centred box ${w} px wide (min(40rem, window - 32 px) = ${wanted}) and ${h} px high (at most 85% = ${Math.round(d.window[1] * 0.85)})`}: ${d.box}`, placed, d)
    check('D placement', `${where}: the dimmed layer covers the window and lets nothing through; no sideways scrolling of the page (${d.pageSideways}; ${pageBefore.sideways} before it opened) or of the dialog; the page behind stayed at ${d.pageScrollY}`,
      same(d.scrim, [0, 0, d.window[0], d.window[1]]) && cover.through.length === 0 && d.pageSideways <= Math.max(0, pageBefore.sideways) && d.scroll.width <= d.scroll.clientWidth && d.pageScrollY === pageBefore.y, { d, cover, pageBefore })
    const tops = d.radioBoxes.map((b) => b[1]), widths = d.radioBoxes.map((b) => b[2])
    const stacked = width <= 420
    check('D placement', `${where}: the three segments ${stacked ? 'stand under each other, each as wide as the dialog allows' : 'stand side by side, equally wide'} (${widths.join(', ')} px wide, 40 px high)`,
      d.radioBoxes.every((b) => b[3] === 40) && Math.max(...widths) - Math.min(...widths) <= 0.5 && (stacked ? tops[0] < tops[1] && tops[1] < tops[2] && widths[0] >= w - 34 : tops[0] === tops[1] && tops[1] === tops[2]), d.radioBoxes)
    // Everything can be reached: the last planned row comes into view when the dialog is scrolled to its end.
    const end = await page.evaluate(`(() => { const d = document.querySelector('${BOX}'), sc = document.querySelector('${SCROLLER}'); sc.scrollTop = sc.scrollHeight; const rows = d.querySelectorAll('[role="group"][aria-disabled]'), last = rows[rows.length - 1].getBoundingClientRect(), box = d.getBoundingClientRect()
      const head = d.querySelector('.shell-dialog-head').getBoundingClientRect(); return { lastBottom: Math.round(last.bottom), boxBottom: Math.round(box.bottom), headTop: Math.round(head.top), boxTop: Math.round(box.top), scrollTop: sc.scrollTop } })()`)
    check('D placement', `${where}: scrolled to its end, the last planned row is inside the dialog and the title row with the close button is still at its top`, end.lastBottom <= end.boxBottom && end.headTop - end.boxTop <= 1, end)
    tables.placement.push({ page: name, window: `${width}x${height}`, theme, box: d.box, contentHeight: d.scroll.height, segments: d.radioBoxes })
    if (theme === 'light' || name === 'upload') {
      await page.evaluate(`document.querySelector('${SCROLLER}').scrollTop = 0`)
      await page.screenshot({ path: path.join(outDir, `D_${name}__${width}x${height}_${theme}.jpg`), type: 'jpeg', quality: 70 })
    }
    clean('D placement', where, run)
    await context.close()
  }

  // E. print ------------------------------------------------------------------------------------------------------
  const PAPER = `(() => { const q = (s) => document.querySelector(s), box = (e) => { if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 10) / 10) }
    return { mount: getComputedStyle(q('.shell-mount')).display, dialog: box(q('${BOX}')), scrim: box(q('.shell-scrim')), settings: box(q('${SETTINGS}')), header: box(q('header')), main: box(q('main')), pageHeight: document.documentElement.scrollHeight, pageWidth: document.documentElement.scrollWidth,
      words: ['Planned', 'Saved in this browser', 'Display defaults', 'Settings\\n'].filter((w) => document.body.innerText.includes(w)), background: getComputedStyle(document.body).backgroundColor } })()`
  const pagesOf = async (page) => ((await page.pdf({ format: 'A4' })).toString('latin1').match(/\/Type\s*\/Page[^s]/g) || []).length
  if (ONLY.includes('E')) for (const name of PAGES) for (const width of [1440, 360]) {
    const where = `${name} ${width}`
    const run = await open({ colorScheme: 'dark', stored: 'dark', width })
    const { context, page } = run
    await visit(page, name)
    await page.waitForTimeout(1200)
    // Paper can show text the screen did not (opened disclosures with identifiers), so a font file may be asked
    // for only now. Wait for it: the page is measured with its fonts, both times.
    await page.emulateMedia({ media: 'print' })
    await page.evaluate(() => document.fonts.ready)
    const plain = await page.evaluate(PAPER)
    const sheetsPlain = await pagesOf(page)
    await page.emulateMedia({ media: 'screen' })
    await page.click(SETTINGS)
    await opened(page)
    await page.emulateMedia({ media: 'print' })
    await page.evaluate(() => document.fonts.ready)
    const printed = await page.evaluate(PAPER)
    const sheets = await pagesOf(page)
    check('E print', `${where}: with the dialog open, nothing of it is on paper (the controls' place is "${printed.mount}"; dialog, dimmed layer and Settings button take no room; none of their words is in the printed text)`,
      printed.mount === 'none' && same(printed.dialog, [0, 0, 0, 0]) && same(printed.scrim, [0, 0, 0, 0]) && same(printed.settings, [0, 0, 0, 0]) && printed.words.length === 0, printed)
    check('E print', `${where}: the page prints as with the dialog closed: the same header, content and length (${printed.pageHeight} px), light, on ${sheets} sheets (${sheetsPlain} with the dialog closed)`,
      same({ ...printed, dialog: 0, scrim: 0 }, { ...plain, dialog: 0, scrim: 0 }) && sheets === sheetsPlain && sheets > 0 && printed.background === 'rgb(255, 255, 255)', { printed, plain, sheets, sheetsPlain })
    await page.emulateMedia({ media: 'screen' })
    // While paper hides the dialog, Chrome may take the focus off its hidden button (it then rests on <body>).
    // The dialog must still be open, the next Tab must be inside it again, and Escape must close it as always.
    const back = await page.evaluate(DIALOG)
    await page.keyboard.press('Tab')
    const tabbed = await page.evaluate(DIALOG)
    await page.keyboard.press('Escape')
    const shut = (await closed(page)) && (await focusOn(page, SETTINGS))
    check('E print', `${where}: back on screen the dialog is still open (the focus ${back.focusInside ? 'stayed inside it' : 'had left it while it was hidden'}); the next Tab is inside it (on "${tabbed.active}"), and Escape closes it and gives the focus back to the Settings button`,
      back !== null && tabbed.focusInside && ['Close', 'All settings', 'Dark'].includes(tabbed.active) && shut, { back: back && { focusInside: back.focusInside, active: back.active }, tabbed: { focusInside: tabbed.focusInside, active: tabbed.active }, shut })
    clean('E print', where, run)
    await context.close()
  }

  // F. busy ---------------------------------------------------------------------------------------------------------
  if (ONLY.includes('F')) {
    const run = await open({ colorScheme: 'light' })
    const { context, page } = run
    const posts = []
    page.on('request', (request) => { if (request.method() === 'POST') posts.push(request.url().replace(BASE, '')) })
    await visit(page, 'review_combined')
    const button = page.locator('main form button[type=submit]:not([data-no-busy]):visible').first()
    const pressed = (await button.textContent()).trim()
    await button.click({ noWaitAfter: true })  // serve.py holds every POST back for some seconds
    await page.waitForFunction(() => document.querySelectorAll('button.is-busy').length > 0, null, { timeout: 5000 })
    const LOOKS = `(() => { const look = (e) => ({ text: (e.getAttribute('aria-label') || e.textContent || '').trim().slice(0, 20), busy: e.classList.contains('is-busy'), disabled: e.getAttribute('aria-disabled'), opacity: getComputedStyle(e).opacity })
      const all = [...document.querySelectorAll('button, input[type=submit]')], banner = document.getElementById('working')
      return { ours: all.filter((e) => e.closest('.shell-mount')).map(look), others: all.filter((e) => !e.closest('.shell-mount')).map(look), bannerShown: !!banner && !banner.hidden, theme: document.documentElement.getAttribute('data-theme') } })()`
    const during = await page.evaluate(LOOKS)
    const free = (e) => !e.busy && e.disabled === null && e.opacity === '1'
    const dimmed = (e) => e.busy && e.disabled === 'true' && Number(e.opacity) < 1
    check('F busy', `review, "${pressed}" pressed and its answer held back: all ${during.others.length} buttons of the page are dimmed; Appearance and Settings are not`, posts.length === 1 && during.bannerShown && during.others.length > 0 && during.others.every(dimmed) && during.ours.length === 2 && during.ours.every(free), during)
    await page.click(SETTINGS)
    const isOpen = await opened(page)
    const inDialog = await page.evaluate(LOOKS)
    await segment(page, 'Dark').click()
    const chosen = await page.evaluate(STATE)
    await page.screenshot({ path: path.join(outDir, 'F_review__dialog_open_while_a_form_is_being_sent.jpg'), type: 'jpeg', quality: 70 })
    await page.keyboard.press('Escape')
    const shut = await closed(page)
    check('F busy', `review, while the form is being sent: Settings opens, none of the dialog's ${inDialog.ours.length - 2} buttons is dimmed or marked unavailable, Dark applies, Escape closes; the page's buttons stay dimmed`,
      isOpen && inDialog.ours.length === 6 && inDialog.ours.every((e) => !e.busy && e.disabled === null) && chosen.theme === 'dark' && shut && (await page.evaluate(LOOKS)).others.every(dimmed), { inDialog, chosen })
    await context.close()
    // The other order: a form is sent while the dialog is open (only a script can do that: the page is covered).
    const second = await open({ colorScheme: 'light' })
    await visit(second.page, 'review_combined')
    await second.page.click(SETTINGS)
    await opened(second.page)
    await second.page.evaluate(() => { const b = [...document.querySelectorAll('main form button[type=submit]:not([data-no-busy])')].find((e) => e.getClientRects().length > 0); b.form.requestSubmit(b) })
    await second.page.waitForFunction(() => document.querySelectorAll('button.is-busy').length > 0, null, { timeout: 5000 })
    const open2 = await second.page.evaluate(LOOKS)
    const usable = await second.page.evaluate(DIALOG)
    check('F busy', `review, a form sent while the dialog is open: the dialog's buttons and the two header buttons are left alone (${open2.ours.length}), the page's ${open2.others.length} are dimmed, and the dialog stays open with the focus inside`,
      open2.ours.length === 6 && open2.ours.every((e) => !e.busy && e.disabled === null) && open2.others.every(dimmed) && usable !== null && usable.focusInside, { open2 })
    await second.context.close()
  }

  // G. two tabs; no script; a server without saved studies ------------------------------------------------------------
  if (ONLY.includes('G')) {
    const run = await open({ colorScheme: 'light' })
    const { context, page: first, requests } = run
    await visit(first, 'upload')
    await first.click(SETTINGS)
    await opened(first)
    const second = await context.newPage()
    await visit(second, 'studies_list')
    const mark = requests.length
    await second.click(SETTINGS)
    await opened(second)
    await segment(second, 'Dark').click()
    const followed = await until(first, 'dark')
    await first.waitForFunction((s) => document.querySelector(s).textContent === 'Appearance: Dark', APPEARANCE, { timeout: 2000 }).catch(() => {})
    const other = await first.evaluate(STATE)
    check('G other cases', 'two tabs, both with the dialog open: Dark chosen in one shows in the other at once (dark page, Dark marked in its dialog, "Appearance: Dark" in its header), without a reload or a request',
      followed && other.checked === 'false,true,false' && other.label === 'Appearance: Dark' && other.open && other.loads === 1 && requests.length === mark, { other, newRequests: requests.slice(mark) })
    clean('G other cases', 'two tabs', run)
    await context.close()

    for (const name of PAGES) {
      const blocked = await open({ colorScheme: 'light' })
      await blocked.page.route('**/static/app/app.js', (route) => route.abort())
      await visit(blocked.page, name, { control: false })
      await blocked.page.waitForTimeout(500)
      const WORDS = `({ buttons: document.querySelectorAll('.shell-mount button').length, dialog: document.querySelectorAll('[role="dialog"], .shell-scrim').length, mountChildren: document.querySelector('.shell-mount').childNodes.length, mountDisplay: getComputedStyle(document.querySelector('.shell-mount')).display,
        words: ['Planned', 'Saved in this browser', 'Display defaults', 'Appearance works now'].filter((w) => document.body.textContent.includes(w)), headerWords: /Settings|Appearance/.test(document.querySelector('header').textContent) })`
      const bare = await blocked.page.evaluate(WORDS)
      await blocked.context.close()
      const off = await open({ colorScheme: 'light', javaScriptEnabled: false })
      await visit(off.page, name, { control: false })
      const plain = await off.page.evaluate(WORDS)
      await off.context.close()
      // Ruling F23 item 2: without the application script (JavaScript on) the empty place keeps its box; with
      // JavaScript off it takes no room.
      check('G other cases', `${name}: without the application script, and with JavaScript off, there is no Settings button, no dialog and no word of it; the controls' place is empty (${bare.mountDisplay} without the script, ${plain.mountDisplay} with JavaScript off)`,
        [bare, plain].every((p) => p.buttons === 0 && p.dialog === 0 && p.mountChildren === 0 && p.words.length === 0 && !p.headerWords) && bare.mountDisplay === 'block' && plain.mountDisplay === 'none', { bare, plain })
    }

    const without = await open({ colorScheme: 'light' })
    await visit(without.page, 'studies_disabled')
    await without.page.click(SETTINGS)
    await opened(without.page)
    const d = await without.page.evaluate(DIALOG)
    check('G other cases', `a server without saved studies (the page says "${d.mountSays}"): the dialog has the same twelve planned rows and leaves out the sentence about a saved study's Nextstrain link`,
      d.mountSays === 'no' && d.studiesSentence === 0 && d.rows === 12 && d.planned === 12 && same(d.headings, HEADINGS) && !/saved study/i.test(await without.page.evaluate(`document.querySelector('${BOX}').textContent`)), d)
    // The picture shows the end of the dialog, where the sentence would stand under the last row.
    await without.page.evaluate(`(() => { const part = document.querySelector('${SCROLLER}'); part.scrollTop = part.scrollHeight })()`)
    await without.page.screenshot({ path: path.join(outDir, 'G_studies_disabled__dialog_end.jpg'), type: 'jpeg', quality: 70 })
    clean('G other cases', 'studies_disabled', without)
    await without.context.close()
  }
} finally {
  await browser.close()
}

writeFileSync(path.join(outDir, 'report.json'), JSON.stringify({ base: BASE, tables, checks: report, runs }, null, 1))
const groups = [...new Set(report.map((r) => r.group))]
for (const group of groups) console.log(`${group}: ${report.filter((r) => r.group === group && r.ok).length} of ${report.filter((r) => r.group === group).length} checks passed`)
console.log(`${report.length - failures} of ${report.length} checks passed; report: ${path.join(outDir, 'report.json')}`)
process.exit(failures ? 1 : 0)
