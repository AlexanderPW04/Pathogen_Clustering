// The shared header (templates/_header.html) in the installed Chrome (test tooling; never shipped).
// Usage: node checks/header.mjs <output folder> [--base URL] [--before URL] [--only A,B,...] [--themes light,dark]
//   The pages must be served by serve.py (default base http://127.0.0.1:5941). --before names a second server with
//   the pages as they were before a change; its numbers (groups D and F) are written beside the new ones and decide
//   nothing. Groups:
//   A. Room for the controls from the first paint (ruling F23 item 2). On every kind of header with the controls'
//      place (upload, review, publication review, results, a saved study's results, my studies, study settings)
//      at 1440, 1100, 900, 899, 640 and 360 px, light and dark, with app.js held back 3 s: before it arrives the
//      empty place already has the box of the drawn controls; when they are drawn the header keeps its height
//      (0 px) and the brand, the steps, the links and the note move by at most 1 px; Chrome's layout-shift score
//      for their arrival (the entries after app.js arrived) is 0; no sideways scrolling. On the study bar at 1440
//      and 1100 px the brand, the study links and the controls share one row (F23 item 3). In light also: app.js
//      never arrives (the empty box stays at the end of the row or on its own line, as high as the drawn controls,
//      overlapping nothing; pictures at 1440 and 360), JavaScript off (no box, no gap; pictures at 1440 and 360),
//      and print (no box). Pictures of the drawn controls at 1440, 900 and 360.
//   B. Skip link. The first thing the Tab key reaches (after the purple preview strip of the test harness, which
//      the site itself does not have); hidden until then; readable in light and dark; Enter moves the focus to
//      <main id="main"> without a ring around the whole content, and the next Tab is inside it. Also with
//      JavaScript off, and not printed.
//   C. Tab order. Through the header, the Tab key reaches things in the order they are seen (line by line, left
//      to right), with the two buttons of the control's place (Appearance, Settings) among them, at 1440 and 360.
//   D. A slow app.js (held back 3 s) on the results page: the browser's "page has been read" moment
//      (DOMContentLoaded) and Plotly do not wait for it; until it arrives the first chart's static PNG is shown
//      (the interactive charts are drawn by app.js since build step 4, increment 9h: before, they were drawn by
//      static/charts/main.js and this group measured that the first chart did not wait for app.js); once it has
//      arrived the chart becomes ready (and its PNG steps aside) and the control appears.
//   E. An early app.js: the server stops after </head> for 1.5 s (serve.py ?pause_after_head), so app.js runs
//      before the header exists. It must wait and still draw the control and the Settings button, once each.
//   F. Busy. A form is sent and its answer held back (serve.py holds every POST for 4 seconds): every button is
//      dimmed and aria-disabled except the two of the control's place; the control still works (Dark applies)
//      while the page waits. (The Settings dialog in that state: checks/settings_dialog.mjs, group F.)
//   Writes report.json and pictures; prints one line per check; exit code 1 when a check fails.
import { chromium } from 'playwright-core'
import { mkdirSync, writeFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const BEFORE = option('--before', '')
const ONLY = option('--only', 'A,B,C,D,E,F').split(',')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const PAGES = { upload: 'upload', review: 'review_combined', results: 'results_combined', 'my studies': 'studies_list',
  'a saved study': 'study_overview_only', 'sign-in': 'login_password' }
const WIDTHS = [1440, 1100, 900, 899, 640, 360]
const BUTTON = '.shell-mount button'  // the first one is the Appearance control
const BUTTONS = 2  // the header's buttons: Appearance and, since the Settings dialog (increment 3), Settings
// Group A: every kind of header that holds the controls' place (ruling F23 item 2).
const A_PAGES = { upload: 'upload', review: 'review_combined', 'publication review': 'publication_one_publication', results: 'results_combined',
  "a saved study's results": 'study_results', 'my studies': 'studies_list', 'study settings': 'study_settings' }
const THEMES = option('--themes', 'light,dark').split(',')

mkdirSync(outDir, { recursive: true })
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const report = [], tables = {}
let failures = 0
const check = (group, name, ok, detail) => {
  report.push({ group, name, ok, detail })
  if (!ok) failures++
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${group}: ${name}${ok ? '' : ' ' + JSON.stringify(detail).slice(0, 900)}`)
}
const open = async ({ base = BASE, width = 1440, stored = null, ...options } = {}) => {
  const storageState = stored === null ? undefined : { cookies: [], origins: [{ origin: base, localStorage: [{ name: 'ugs.appearance', value: stored }] }] }
  const context = await browser.newContext({ viewport: { width, height: 900 }, storageState, ...options })
  const errors = [], csp = []
  if (options.javaScriptEnabled !== false) {
    await context.exposeFunction('__cspSeen', (text) => csp.push(text))
    await context.addInitScript(`document.addEventListener('securitypolicyviolation', (e) => window.__cspSeen(e.violatedDirective + ' ' + e.blockedURI))`)
  }
  const page = await context.newPage()
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push('exception: ' + e.message))
  return { context, page, errors, csp, base }
}
const visit = async (run, name, { control = true, query = '' } = {}) => {
  await run.page.goto(`${run.base}/page/${name}${query}`, { waitUntil: 'load' })
  if (control) await run.page.waitForSelector(BUTTON, { timeout: 8000 })
}
// The header as its visitor sees it now.
const HEADER = `(() => { const header = document.querySelector('header'), mount = header.querySelector('.shell-mount')
  const inner = header.querySelector('.header-inner'), root = document.documentElement, px = (v) => Math.round(v * 100) / 100
  // Boxes in the page's own coordinates (not the window's): the publication review scrolls itself while it loads.
  const box = (e) => { const r = e.getBoundingClientRect(); return [r.left + scrollX, r.top + scrollY, r.right + scrollX, r.bottom + scrollY].map(px) }
  const parts = {}
  for (const [name, selector] of [['brand', '.brand'], ['steps', '.steps'], ['study link', '.study-link'], ['study links', '.study-nav'], ['note', '.lead-note']]) {
    const part = header.querySelector(selector); if (part && part.getClientRects().length) parts[name] = box(part) }
  const placeBox = mount && mount.getClientRects().length ? (() => { const r = mount.getBoundingClientRect(); return [r.left + scrollX, r.top + scrollY, r.width, r.height].map(px) })() : null
  // Things of the header whose boxes overlap the place's box.
  const overlaps = placeBox ? [...header.querySelectorAll('.brand h1, .brand .lead, .brand-mark, .steps li, .study-link, .study-nav a, .study-nav button, .lead-note')].filter((e) => { const r = e.getBoundingClientRect()
    return r.width && r.left + scrollX < placeBox[0] + placeBox[2] - 0.5 && placeBox[0] < r.right + scrollX - 0.5 && r.top + scrollY < placeBox[1] + placeBox[3] - 0.5 && placeBox[1] < r.bottom + scrollY - 0.5 }).map((e) => e.textContent.trim().slice(0, 20)) : []
  return { height: px(header.getBoundingClientRect().height), buttons: header.querySelectorAll('.shell-mount button').length, mountDisplay: mount ? getComputedStyle(mount).display : 'no mount', parts,
    studyBar: inner.classList.contains('study-bar'),
    placeBox, place: placeBox ? placeBox[2] : 0, overlaps, paddingTop: getComputedStyle(inner).paddingTop, sideways: root.scrollWidth - root.clientWidth } })()`
// Chrome's layout-shift entries (the "CLS" of a page load), each with when it happened and what moved.
const SHIFTS = `window.__shifts = []; new PerformanceObserver((list) => { for (const e of list.getEntries()) if (!e.hadRecentInput) window.__shifts.push({ t: Math.round(e.startTime), v: e.value,
  src: (e.sources || []).map((s) => (s.node && s.node.nodeType === 1 ? s.node.tagName.toLowerCase() + (typeof s.node.className === 'string' && s.node.className ? '.' + s.node.className.trim().split(/\\s+/).join('.') : '') : '#text')) }) }).observe({ type: 'layout-shift', buffered: true })`
// Errors and Content-Security-Policy violations of a run.
const clean = (group, where, run) => check(group, `${where}: no Content-Security-Policy violation and no console error`, run.csp.length === 0 && run.errors.filter((e) => !/ERR_ABORTED|ERR_FAILED/.test(e)).length === 0, { csp: run.csp, errors: run.errors })

try {
  // A. room for the controls from the first paint (ruling F23 item 2) ------------------------------------------------
  if (ONLY.includes('A')) {
    tables.arrival = []
    for (const [label, name] of Object.entries(A_PAGES)) for (const width of WIDTHS) for (const theme of THEMES) {
      const where = `${label} ${width} ${theme}`
      // JavaScript on, app.js held back 3 s: the header as first painted (the place empty), then with the controls.
      const held = await open({ width, stored: theme === 'dark' ? 'dark' : null })
      await held.context.addInitScript(SHIFTS)
      await held.page.route('**/static/app/app.js', async (route) => { await new Promise((r) => setTimeout(r, 3000)); await route.continue().catch(() => {}) })
      await held.page.goto(`${BASE}/page/${name}`, { waitUntil: 'domcontentloaded' })  // an async script holds back "load"
      await held.page.evaluate(() => document.fonts.ready)
      await held.page.waitForTimeout(300)
      const empty = await held.page.evaluate(HEADER)
      await held.page.waitForSelector(BUTTON, { timeout: 10000 })
      await held.page.waitForTimeout(400)
      const drawn = await held.page.evaluate(HEADER)
      const shifts = await held.page.evaluate(() => { const e = performance.getEntriesByType('resource').find((x) => x.name.includes('/app/app.js'))
        return { at: e ? Math.round(e.responseEnd) : null, all: window.__shifts } })
      if ([1440, 900, 360].includes(width) && theme === 'light') await held.page.screenshot({ path: path.join(outDir, `A_${name}__${width}_controls_drawn.png`), clip: { x: 0, y: 0, width, height: Math.min(900, Math.ceil(drawn.height) + 110) } })
      clean('A room', where, held)
      await held.context.close()
      const arrival = shifts.all.filter((x) => x.t >= shifts.at - 5)
      const score = Math.round(arrival.reduce((sum, x) => sum + x.v, 0) * 10000) / 10000
      const moves = Object.keys(empty.parts).filter((part) => drawn.parts[part]).map((part) => [part, ...[0, 1, 2, 3].map((i) => Math.round((drawn.parts[part][i] - empty.parts[part][i]) * 100) / 100)])
      const most = Math.max(0, ...moves.flatMap((m) => m.slice(1).map(Math.abs)))
      const change = Math.round((drawn.height - empty.height) * 100) / 100
      tables.arrival.push({ page: label, width, theme, heightFirstPaint: empty.height, heightWithControls: drawn.height, change, most, moves, place: [empty.place, drawn.place], score, arrival })
      check('A room', `${where}: before app.js arrives the empty place already has the controls' box (${empty.placeBox && empty.placeBox.slice(2).join(' x ')} px; drawn ${drawn.placeBox && drawn.placeBox.slice(2).join(' x ')} px)`,
        empty.buttons === 0 && drawn.buttons === BUTTONS && empty.placeBox && drawn.placeBox && empty.placeBox.every((v, i) => Math.abs(v - drawn.placeBox[i]) <= 0.5), { empty: empty.placeBox, drawn: drawn.placeBox })
      check('A room', `${where}: when the controls are drawn the header keeps its height (${empty.height} -> ${drawn.height} px, ${change}) and its parts move by at most ${most} px (${moves.map((m) => m[0]).join(', ')})`,
        Math.abs(change) <= 0.01 && most <= 1, { moves, change })
      check('A room', `${where}: Chrome's layout-shift score for the arrival of the controls is ${score}${arrival.length ? ` (${arrival.map((x) => x.src.join('|')).join('; ')})` : ''}; no sideways scrolling`,
        score === 0 && empty.sideways <= 0 && drawn.sideways <= 0, { arrival, sideways: [empty.sideways, drawn.sideways] })
      // Ruling F23 item 3: on the study bar, where there is room (1440 and 1100 px), the brand, the study links and
      // the controls share one row: their boxes overlap from top to bottom.
      if (drawn.studyBar && [1440, 1100].includes(width)) {
        const rows = [['brand', drawn.parts.brand], ['study links', drawn.parts['study links']],
          ['controls', drawn.placeBox && [0, drawn.placeBox[1], 0, drawn.placeBox[1] + drawn.placeBox[3]]]]
        const shared = rows.every(([, b]) => b) && Math.max(...rows.map(([, b]) => b[1])) < Math.min(...rows.map(([, b]) => b[3])) - 0.5
        check('A room', `${where}: study bar: brand, study links and controls share one row (${rows.map(([n, b]) => `${n} ${b ? b[1] + '-' + b[3] : 'missing'}`).join(', ')})`, shared, rows)
      }
      if (theme !== 'light') continue
      // app.js never arrives although JavaScript is on: the empty box stays (accepted by F23); nothing overlaps.
      const blocked = await open({ width })
      await blocked.page.route('**/static/app/app.js', (route) => route.abort())
      await blocked.page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
      await blocked.page.evaluate(() => document.fonts.ready)
      await blocked.page.waitForTimeout(300)
      const never = await blocked.page.evaluate(HEADER)
      if ([1440, 360].includes(width)) await blocked.page.screenshot({ path: path.join(outDir, `A_${name}__${width}_app_js_never_arrives.png`), clip: { x: 0, y: 0, width, height: Math.min(900, Math.ceil(never.height) + 110) } })
      await blocked.context.close()
      check('A room', `${where}: app.js never arrives: the empty box stays at the end of the header (${never.placeBox && never.placeBox.join(', ')}), the header is as high as with the controls (${never.height} px), nothing overlaps it (${never.overlaps.join('; ') || 'nothing'}), no sideways scrolling`,
        never.buttons === 0 && never.placeBox && Math.abs(never.height - drawn.height) <= 0.01 && never.overlaps.length === 0 && never.sideways <= 0, never)
      // JavaScript off: no box and no gap. Print: no box.
      const off = await open({ width, javaScriptEnabled: false })
      await off.page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
      const plain = await off.page.evaluate(HEADER)
      if ([1440, 360].includes(width)) await off.page.screenshot({ path: path.join(outDir, `A_${name}__${width}_javascript_off.png`), clip: { x: 0, y: 0, width, height: Math.min(900, Math.ceil(plain.height) + 110) } })
      await off.context.close()
      check('A room', `${where}: JavaScript off: the place has no box (display ${plain.mountDisplay}) and the header keeps no room for it (${plain.height} px)`,
        plain.mountDisplay === 'none' && plain.placeBox === null && plain.sideways <= 0, plain)
      const printed = await open({ width })
      await printed.page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
      await printed.page.waitForSelector(BUTTON, { timeout: 10000 })
      await printed.page.emulateMedia({ media: 'print' })
      const paper = await printed.page.evaluate(HEADER)
      await printed.context.close()
      check('A room', `${where}: print: the place has no box (display ${paper.mountDisplay})`, paper.mountDisplay === 'none' && paper.placeBox === null, paper.mountDisplay)
    }
  }

  // B. skip link ----------------------------------------------------------------------------------------------------
  // The preview strip of the test harness (validation/local_ui_preview.py) holds one link; the site has no strip.
  const SKIP = `(() => { const link = document.querySelector('a.skip-link'), r = link.getBoundingClientRect(), cs = getComputedStyle(link), main = document.querySelector('main')
    const strip = [...document.body.children].find((e) => e.tagName === 'DIV' && e.textContent.includes('LOCAL UI PREVIEW'))
    const reachable = [...document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, summary, [tabindex]')].filter((e) => !(strip && strip.contains(e)))
    const rgb = (text) => (text.match(/[\\d.]+/g) || []).slice(0, 3).map(Number)
    const lum = (c) => { const [r, g, b] = rgb(c).map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b }
    const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return Math.round(((hi + 0.05) / (lo + 0.05)) * 100) / 100 }
    const centre = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)
    return { text: link.textContent, href: link.getAttribute('href'), box: [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 10) / 10), clip: cs.clipPath, display: cs.display, position: cs.position,
      focused: document.activeElement === link, firstReachable: reachable[0] === link, firstInBody: document.body.firstElementChild === link || (strip && strip.nextElementSibling === link), strip: !!strip,
      onTop: centre === link, outline: cs.outlineWidth + ' ' + cs.outlineStyle, textOnFill: ratio(cs.color, cs.backgroundColor), edgeOnPage: ratio(cs.borderTopColor, getComputedStyle(document.body).backgroundColor),
      outlineOnPage: ratio(cs.outlineColor, getComputedStyle(document.body).backgroundColor), hash: location.hash,
      main: { focused: document.activeElement === main, id: main.id, shadow: getComputedStyle(main).boxShadow, outline: getComputedStyle(main).outlineStyle, radius: getComputedStyle(main).borderTopLeftRadius, top: Math.round(main.getBoundingClientRect().top) },
      inMain: main.contains(document.activeElement) && document.activeElement !== main, active: document.activeElement ? document.activeElement.tagName + ' ' + (document.activeElement.textContent || '').trim().slice(0, 30) : null } })()`
  if (ONLY.includes('B')) for (const [label, name] of Object.entries(PAGES)) {
    for (const theme of ['light', 'dark']) {
      const run = await open({ stored: theme })
      await visit(run, name, { control: label !== 'sign-in' })
      const rest = await run.page.evaluate(SKIP)
      check('B skip link', `${label}, ${theme}: "Skip to content" is the first thing in the page and the first the keyboard can reach; out of sight (${rest.box[2]} x ${rest.box[3]} px, ${rest.clip}) and out of the page's flow (${rest.position})`,
        rest.text === 'Skip to content' && rest.href === '#main' && rest.firstReachable && rest.firstInBody && rest.box[2] <= 2 && rest.box[3] <= 2 && rest.clip === 'inset(50%)' && rest.position === 'absolute', rest)
      await run.page.keyboard.press('Tab')
      if (rest.strip) await run.page.keyboard.press('Tab')  // the first Tab went to the link of the preview strip
      const shown = await run.page.evaluate(SKIP)
      check('B skip link', `${label}, ${theme}: the ${rest.strip ? 'second Tab (the first is the preview strip)' : 'first Tab'} shows it at ${shown.box.slice(0, 2)} (${shown.box[2]} x ${shown.box[3]} px), on top, with the focus outline (${shown.outline}); text ${shown.textOnFill}:1, edge ${shown.edgeOnPage}:1, outline ${shown.outlineOnPage}:1`,
        shown.focused && shown.box[2] > 80 && shown.box[3] >= 24 && shown.box[0] >= 0 && shown.box[1] >= 0 && shown.clip === 'none' && shown.onTop && shown.outline === '2px solid' && shown.textOnFill >= 4.5 && shown.edgeOnPage >= 3 && shown.outlineOnPage >= 3, shown)
      if (theme === 'light' || label === 'upload') await run.page.screenshot({ path: path.join(outDir, `B_${name}__${theme}_skip_link_shown.png`), clip: { x: 0, y: 0, width: 700, height: 200 } })
      await run.page.keyboard.press('Enter')
      await run.page.waitForTimeout(150)
      const jumped = await run.page.evaluate(SKIP)
      check('B skip link', `${label}, ${theme}: Enter moves the focus to <main id="main"> (${jumped.hash}); no ring around the whole content; the link is out of sight again`,
        jumped.main.focused && jumped.hash === '#main' && jumped.main.id === 'main' && jumped.main.shadow === 'none' && jumped.main.outline === 'none' && jumped.main.radius === '0px' && jumped.box[2] <= 2 && jumped.clip === 'inset(50%)' && jumped.main.top >= 0 && jumped.main.top < 900, jumped)
      await run.page.keyboard.press('Tab')
      const next = await run.page.evaluate(SKIP)
      check('B skip link', `${label}, ${theme}: the next Tab is inside the content (${next.active})`, next.inMain, next)
      check('B skip link', `${label}, ${theme}: no Content-Security-Policy violation and no console error`, run.csp.length === 0 && run.errors.length === 0, { csp: run.csp, errors: run.errors })
      await run.context.close()
    }
    const off = await open({ javaScriptEnabled: false })
    await visit(off, name, { control: false })
    const plain = await off.page.evaluate(SKIP)
    await off.page.keyboard.press('Tab')
    if (plain.strip) await off.page.keyboard.press('Tab')
    const shown = await off.page.evaluate(SKIP)
    await off.page.keyboard.press('Enter')
    await off.page.waitForTimeout(150)
    const jumped = await off.page.evaluate(SKIP)
    check('B skip link', `${label}, JavaScript off: first to be reached, shown on focus, and Enter moves the focus to <main>`,
      plain.firstReachable && plain.box[2] <= 2 && plain.clip === 'inset(50%)' && shown.focused && shown.box[2] > 80 && shown.clip === 'none' && jumped.main.focused && jumped.hash === '#main', { plain, shown, jumped })
    await off.page.emulateMedia({ media: 'print' })
    const printed = await off.page.evaluate(SKIP)
    check('B skip link', `${label}, print: not printed (display ${printed.display})`, printed.display === 'none', printed)
    await off.context.close()
  }

  // C. Tab order ----------------------------------------------------------------------------------------------------
  if (ONLY.includes('C')) for (const [label, name] of Object.entries(PAGES)) for (const width of [1440, 360]) {
    const run = await open({ width })
    await visit(run, name, { control: label !== 'sign-in' })
    await run.page.keyboard.press('Tab')
    if (await run.page.evaluate(() => !document.activeElement.matches('a.skip-link'))) await run.page.keyboard.press('Tab')  // the preview strip
    const stops = []
    for (let i = 0; i < 12; i++) {
      await run.page.keyboard.press('Tab')
      const stop = await run.page.evaluate(() => { const e = document.activeElement, r = e.getBoundingClientRect()
        return e.closest('header') ? { what: (e.textContent || '').trim().slice(0, 28), left: Math.round(r.left), top: Math.round(r.top), bottom: Math.round(r.bottom), control: !!e.closest('.shell-mount') } : null })
      if (!stop) break
      stops.push(stop)
    }
    const inDocument = await run.page.evaluate(() => [...document.querySelectorAll('header a[href], header button')].map((e) => (e.textContent || '').trim().slice(0, 28)))
    // "Seen later": on a lower line, or on the same line further right. Two things are on one line when they overlap in height.
    const later = (a, b) => (b.top >= a.bottom - 1) || (b.top < a.bottom && b.bottom > a.top && b.left > a.left)
    const outOfOrder = stops.slice(1).filter((stop, i) => !later(stops[i], stop)).map((s) => s.what)
    check('C Tab order', `${label} ${width}: Tab reaches the header's ${stops.length} things in the order they are seen: ${stops.map((s) => s.what).join(' > ') || '(none)'}`,
      outOfOrder.length === 0 && JSON.stringify(stops.map((s) => s.what)) === JSON.stringify(inDocument) && stops.filter((s) => s.control).length === (label === 'sign-in' ? 0 : BUTTONS), { stops, inDocument, outOfOrder })
    await run.context.close()
  }

  // D. a slow app.js ------------------------------------------------------------------------------------------------
  const slow = async (base) => {
    const run = await open({ base })
    let arrived = null
    const started = Date.now()
    await run.page.route('**/static/app/app.js', async (route) => { await new Promise((r) => setTimeout(r, 3000)); arrived = Date.now() - started; await route.continue() })
    await run.page.goto(`${base}/page/${PAGES.results}`, { waitUntil: 'domcontentloaded' })
    const read = Date.now() - started
    const timing = await run.page.evaluate(() => Math.round(performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd))
    await run.page.waitForFunction(() => typeof window.Plotly !== 'undefined', null, { timeout: 8000 })
    const plotly = Date.now() - started
    await run.page.evaluate(() => document.querySelector('.ichart[data-chart]').parentElement.scrollIntoView({ block: 'center' }))
    await run.page.waitForTimeout(500)
    // Before app.js: the first chart is not started and its static PNG is what the page shows.
    const waiting = await run.page.evaluate(() => {
      const chart = document.querySelector('.ichart[data-chart]')
      const png = chart.parentElement.querySelector(':scope > .static-figure img')
      return { at: 0, state: chart.dataset.state || null, pngShown: !!png && png.getClientRects().length > 0 && png.naturalWidth > 0,
               control: !!document.querySelector('.shell-mount button') }
    })
    waiting.at = Date.now() - started
    await run.page.waitForFunction(() => document.querySelector('.ichart[data-chart]').dataset.state === 'ready', null, { timeout: 12000 })
    const chart = Date.now() - started
    const pngAfter = await run.page.evaluate(() => document.querySelector('.ichart[data-chart]').parentElement.querySelector(':scope > .static-figure').getClientRects().length > 0)
    const controlThen = waiting.control  // the control was not there either while app.js was held back
    await run.page.waitForSelector(BUTTON, { timeout: 8000 })
    const control = Date.now() - started
    const label = await run.page.evaluate((s) => document.querySelector(s).textContent, BUTTON)
    await run.context.close()
    return { read, domContentLoaded: timing, plotly, waiting, chart, pngAfter, controlThen, arrived, control, label, errors: run.errors, csp: run.csp }
  }
  if (ONLY.includes('D')) {
    const now = await slow(BASE)
    const before = BEFORE ? await slow(BEFORE) : null
    tables.slowAppJs = { now, before }
    check('D slow app.js', `results, app.js held back 3 s: the page has been read after ${now.domContentLoaded} ms and Plotly is there after ${now.plotly} ms, both before app.js arrives (${now.arrived} ms); at ${now.waiting.at} ms the first chart's static PNG is shown (chart state: ${now.waiting.state || 'not started'})` +
      (before ? `; before the change: read ${before.domContentLoaded} ms, Plotly ${before.plotly} ms, chart ready ${before.chart} ms` : ''),
      now.domContentLoaded < 2500 && now.plotly < now.arrived && now.waiting.at < now.arrived && now.waiting.state === null && now.waiting.pngShown && !now.controlThen, now)
    check('D slow app.js', `results, app.js held back 3 s: the first chart is ready once app.js has arrived (${now.chart} ms) and its static PNG then steps aside`,
      now.chart >= now.arrived && !now.pngAfter, now)
    check('D slow app.js', `results, app.js held back 3 s: the control appears when app.js has arrived (${now.control} ms, "${now.label}"); no error`,
      now.control >= 3000 && now.label === 'Appearance: System' && now.errors.length === 0 && now.csp.length === 0, now)
  }

  // E. an early app.js ----------------------------------------------------------------------------------------------
  if (ONLY.includes('E')) for (const [label, name] of Object.entries(PAGES)) {
    if (label === 'sign-in') continue
    const run = await open({ stored: 'dark' })
    // Test code, run before any page script: notes when something asks to be told that the page has been read,
    // and whether the header existed at that moment.
    await run.context.addInitScript(() => { window.__asked = []
      const add = document.addEventListener.bind(document)
      document.addEventListener = (type, ...more) => { if (type === 'DOMContentLoaded') window.__asked.push({ state: document.readyState, header: !!document.querySelector('header'), body: !!document.body, at: Math.round(performance.now()) }); return add(type, ...more) } })
    await visit(run, name, { query: '?pause_after_head=1500' })
    const seen = await run.page.evaluate((s) => ({ asked: window.__asked, label: document.querySelector(s).textContent, theme: document.documentElement.getAttribute('data-theme'),
      appJsEnd: Math.round(performance.getEntriesByType('resource').find((e) => e.name.endsWith('/app/app.js')).responseEnd),
      read: Math.round(performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd), controls: document.querySelectorAll(s).length }), BUTTON)
    const early = seen.asked.filter((a) => a.state === 'loading' && !a.header)
    check('E early app.js', `${label}: app.js had arrived after ${seen.appJsEnd} ms and ran while the page was still being read, before the header existed (asked at ${early.map((a) => a.at).join(', ')} ms; the page was read at ${seen.read} ms); it waited and drew the control ("${seen.label}") and the Settings button once each (${seen.controls} buttons)`,
      early.length === 1 && seen.appJsEnd < 1500 && seen.read >= 1500 && seen.controls === BUTTONS && seen.label === 'Appearance: Dark' && seen.theme === 'dark' && run.errors.length === 0 && run.csp.length === 0, { ...seen, errors: run.errors, csp: run.csp })
    await run.context.close()
  }

  // F. busy ---------------------------------------------------------------------------------------------------------
  const busy = async (base) => {
    const run = await open({ base })
    const posts = []
    run.page.on('request', (request) => { if (request.method() === 'POST') posts.push(request.url().replace(base, '')) })
    await visit(run, PAGES.review)
    const button = run.page.locator('main form button[type=submit]:not([data-no-busy]):visible').first()
    const pressed = (await button.textContent()).trim()
    await button.click({ noWaitAfter: true })  // the answer is held back: do not wait for it
    await run.page.waitForFunction(() => document.querySelectorAll('button.is-busy').length > 0, null, { timeout: 5000 })
    const STATE = `(() => { const look = (e) => ({ text: (e.textContent || e.value || '').trim().slice(0, 30), busy: e.classList.contains('is-busy'), disabled: e.getAttribute('aria-disabled'), opacity: getComputedStyle(e).opacity, cursor: getComputedStyle(e).cursor })
      const all = [...document.querySelectorAll('button, input[type=submit]')], banner = document.getElementById('working')
      return { control: all.filter((e) => e.closest('.shell-mount')).map(look), others: all.filter((e) => !e.closest('.shell-mount')).map(look), bannerShown: !!banner && !banner.hidden, theme: document.documentElement.getAttribute('data-theme') } })()`
    const during = await run.page.evaluate(STATE)
    await run.page.screenshot({ path: path.join(outDir, `F_${base === BASE ? 'now' : 'before'}__form_being_sent.png`), clip: { x: 0, y: 0, width: 1440, height: 420 } })
    let after = null, label = null
    if (during.control.every((c) => c.disabled === null)) {  // a control marked unavailable cannot be used at all
      await run.page.click(BUTTON)
      await run.page.getByRole('menuitemradio', { name: 'Dark', exact: true }).click()
      after = await run.page.evaluate(STATE)
      label = await run.page.evaluate((s) => document.querySelector(s).textContent, BUTTON)
    }
    await run.context.close()
    return { pressed, posts, during, after, label, errors: run.errors.filter((e) => !/Failed to load resource|ERR_FAILED|ERR_ABORTED/.test(e)), csp: run.csp }
  }
  if (ONLY.includes('F')) {
    const now = await busy(BASE)
    const before = BEFORE ? await busy(BEFORE) : null
    tables.busy = { now: { pressed: now.pressed, control: now.during.control, others: now.during.others.length }, before: before && { control: before.during.control } }
    const dimmed = (e) => e.busy && e.disabled === 'true' && Number(e.opacity) < 1
    check('F busy', `review, "${now.pressed}" pressed and its answer held back: the busy banner shows and all ${now.during.others.length} other buttons are dimmed and aria-disabled`,
      now.posts.length === 1 && now.during.bannerShown && now.during.others.length > 0 && now.during.others.every(dimmed), now.during)
    check('F busy', `review, while the form is being sent: the control and the Settings button are neither dimmed nor aria-disabled (opacity ${now.during.control.map((c) => c.opacity)})` + (before ? `; before the change it was (${before.during.control.map((c) => `is-busy ${c.busy}, aria-disabled ${c.disabled}, opacity ${c.opacity}`)})` : ''),
      now.during.control.length === BUTTONS && now.during.control.every((c) => !c.busy && c.disabled === null && c.opacity === '1' && c.cursor === 'pointer'), now.during.control)
    check('F busy', `review, while the form is being sent: the control still works (Dark applies, "${now.label}"), the other buttons stay dimmed, nothing fails`,
      now.after !== null && now.after.theme === 'dark' && now.label === 'Appearance: Dark' && now.after.others.every(dimmed) && now.after.control.every((c) => !c.busy && c.disabled === null) && now.after.bannerShown && now.errors.length === 0 && now.csp.length === 0, { after: now.after, errors: now.errors, csp: now.csp })
  }
} finally {
  await browser.close()
}

writeFileSync(path.join(outDir, 'report.json'), JSON.stringify({ base: BASE, before: BEFORE || null, tables, checks: report }, null, 1))
if (tables.arrival) {
  console.log('\nHeader height in px when first painted | with the controls | change | most any part moved | layout-shift score of the arrival')
  for (const row of tables.arrival) console.log(`  ${row.page.padEnd(24)} ${String(row.width).padStart(4)} ${row.theme.padEnd(5)}: ${String(row.heightFirstPaint).padStart(7)} | ${String(row.heightWithControls).padStart(7)} | ${row.change} | ${row.most} | ${row.score}`)
}
const groups = [...new Set(report.map((r) => r.group))]
for (const group of groups) console.log(`${group}: ${report.filter((r) => r.group === group && r.ok).length} of ${report.filter((r) => r.group === group).length} checks passed`)
console.log(`${report.length - failures} of ${report.length} checks passed; report: ${path.join(outDir, 'report.json')}`)
process.exit(failures ? 1 : 0)
