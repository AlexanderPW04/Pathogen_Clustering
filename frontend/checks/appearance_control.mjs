// The Appearance control of the header, in the installed Chrome (test tooling; never shipped).
// Usage: node checks/appearance_control.mjs <output folder> [--base URL] [--only A,B,...]
//   The pages must be served by serve.py from pages rendered AFTER the header got its mount element (default base
//   http://127.0.0.1:5941). Groups:
//   A. Mouse. On five pages (upload, review, results, a saved study, my studies): text is typed, a radio button
//      chosen and a disclosure opened; then Dark is chosen. It must apply at once, rename the button, save only
//      "ugs.appearance", make no request, not reload, add no history entry, keep what was typed and chosen, and
//      leave the busy banner hidden. Then: reload, another page, the sign-in page (follows, no control), Light,
//      System with a dark system, and the system turning light.
//   B. Keyboard only. Tab to the button, open with Enter, arrows, Enter; Space and Escape; ArrowDown and End.
//   C. Looks. The states the utility classes rely on apply as Tailwind wrote them (hover, the open button, the
//      highlighted and the chosen row), the page's own button rule is overridden in every property it sets, the
//      focus outline, no animation, and the contrast of the control's colours, in light and in dark.
//   D. Placement. Widths 1440, 1100, 900, 899, 640 and 360, light and dark, longest label: the control and the
//      Settings button beside it (measured together, as one box) overlap nothing in the header, stay inside the
//      header and the window, stand on one line, add no sideways scrolling, and the open menu is inside the
//      window. They are an item of the header's row (increment 2): neither their place nor the header is
//      positioned, and the header keeps no padding free above its content. One picture each.
//      (The Settings button and its dialog themselves: checks/settings_dialog.mjs.)
//      (The header's height with and without the control, and the Tab order, are measured by checks/header.mjs.)
//   E. Without the application script (blocked): the page is themed and has no control (its empty place keeps
//      its box, ruling F23 item 2). Without the init
//      script: the application script applies the saved choice itself. With the application script but no mount
//      element in the page: nothing is drawn and nothing fails.
//   F. JavaScript off: no control, light.   G. Print: no control, and no room kept for it.
//   H. Two tabs: a choice made in one tab shows in the other (theme and button name) without a reload.
//   Writes report.json (every check with what was measured, and the requests of each run) and pictures; prints
//   one line per check; exit code 1 when a check fails.
import { chromium } from 'playwright-core'
import { mkdirSync, writeFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const ONLY = option('--only', 'A,B,C,D,E,F,G,H').split(',')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const KEY = 'ugs.appearance'
const PAGE_COLOUR = { light: 'rgb(244, 246, 248)', dark: 'rgb(15, 22, 29)' }  // --page of tokens.css
const PAGES = ['upload', 'review_combined', 'results_combined', 'study_overview_only', 'studies_list']
const SIGN_IN = 'login_password'
const WIDTHS = [1440, 1100, 900, 899, 640, 360]
const BUTTON = '.shell-mount button'  // the first button of the place: the Appearance control
const BUTTONS = 2  // the place holds two buttons since the Settings dialog (increment 3): Appearance, then Settings

mkdirSync(outDir, { recursive: true })
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const report = [], runs = []
let failures = 0
const check = (group, name, ok, detail) => {
  report.push({ group, name, ok, detail })
  if (!ok) failures++
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${group}: ${name}${ok ? '' : ' ' + JSON.stringify(detail).slice(0, 900)}`)
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

/** A fresh browser profile. `stored` is a choice saved on an earlier visit. Everything the page asks for, every
 *  console error and every Content-Security-Policy violation is collected for the whole run. */
const open = async ({ stored = null, ...options } = {}) => {
  const storageState = stored === null ? undefined
    : { cookies: [], origins: [{ origin: BASE, localStorage: [{ name: KEY, value: stored }] }] }
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, storageState, ...options })
  const requests = [], errors = [], csp = []
  if (options.javaScriptEnabled !== false) {
    await context.exposeFunction('__cspSeen', (text) => csp.push(text))
    await context.addInitScript(`document.addEventListener('securitypolicyviolation', (e) => window.__cspSeen(e.violatedDirective + ' ' + e.blockedURI))`)
  }
  const page = await context.newPage()
  page.on('request', (r) => requests.push(`${r.method()} ${r.url().replace(BASE, '')}`))
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push('exception: ' + e.message))
  return { context, page, requests, errors, csp }
}
const visit = async (page, name, { control = true } = {}) => {
  await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
  if (control) await page.waitForSelector(BUTTON, { timeout: 5000 })
}
const item = (page, label) => page.getByRole('menuitemradio', { name: label, exact: true })

// What a page looks like to its visitor right now (read without waiting for anything).
const STATE = `(() => { const html = document.documentElement, button = document.querySelector('${BUTTON}'), busy = document.getElementById('working')
  const touched = window.__touched || {}
  return { theme: html.getAttribute('data-theme'), preference: html.getAttribute('data-theme-preference'),
    background: getComputedStyle(document.body).backgroundColor, label: button ? button.textContent : null,
    menuOpen: !!document.querySelector('[role="menu"]'), focusOnButton: !!button && document.activeElement === button,
    storage: { ...localStorage }, session: { ...sessionStorage }, cookie: document.cookie, history: history.length,
    loads: performance.getEntriesByType('navigation').length, marker: window.__marker || null,
    busyBannerHidden: busy ? (busy.hidden || getComputedStyle(busy).display === 'none') : 'no banner',
    field: touched.field ? touched.field.value : 'no field', radio: touched.radio ? touched.radio.checked : 'no radio',
    disclosure: touched.disclosure ? touched.disclosure.open : 'no disclosure', scrollY: window.scrollY } })()`
// Leaves traces a reload or a form reset would wipe: typed text, a chosen radio button, an opened disclosure.
const TOUCH = `(() => { const shown = (e) => e.getClientRects().length > 0 && !e.disabled && !e.readOnly
  const all = (selector) => [...document.querySelectorAll(selector)].filter(shown)
  const field = all('main input[type="text"], main input[type="search"], main input[type="number"], main input:not([type]), main textarea')[0]
  if (field) { field.value = '42'; field.dispatchEvent(new Event('input', { bubbles: true })) }
  const radio = [...document.querySelectorAll('main input[type="radio"]')].find((e) => !e.checked && !e.disabled)
  if (radio) radio.click()
  const disclosure = all('main details:not([open])')[0]
  if (disclosure) disclosure.querySelector('summary').click()
  window.__touched = { field, radio, disclosure }; window.__marker = 'kept'
  // When the theme changes, and when the choice was clicked or keyed, to measure "at once".
  window.__timing = {}
  for (const type of ['click', 'keydown']) document.addEventListener(type, (e) => { if (e.target.closest && e.target.closest('[role="menuitemradio"]')) window.__timing.chosen = performance.now() }, true)
  new MutationObserver(() => { window.__timing.themed = performance.now() }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-theme-preference'] })
  return { field: !!field, radio: !!radio, disclosure: !!disclosure } })()`
const MENU = `(() => { const menu = document.querySelector('[role="menu"]'); if (!menu) return null
  const rows = [...menu.querySelectorAll('[role="menuitemradio"]')], box = menu.getBoundingClientRect()
  const note = document.getElementById(menu.getAttribute('aria-describedby'))
  return { rows: rows.map((e) => e.textContent), checked: rows.map((e) => e.getAttribute('aria-checked')), note: note ? note.textContent : null,
    active: document.activeElement ? document.activeElement.textContent : null, activeRole: document.activeElement ? document.activeElement.getAttribute('role') : null,
    box: [box.left, box.top, box.right, box.bottom].map(Math.round), window: [window.innerWidth, window.innerHeight],
    buttons: [...document.querySelectorAll('button')].filter((b) => b.closest('.shell-mount, [role="menu"]')).map((b) => b.getAttribute('type')),
    forms: document.querySelectorAll('.shell-mount form, [role="menu"] form, [role="menu"] input, [role="menu"] a').length } })()`
const until = (page, theme) => page.waitForFunction((t) => document.documentElement.getAttribute('data-theme') === t, theme, { timeout: 3000 }).then(() => true, () => false)
/** A person presses the next key after the menu has opened and the focus is on a row; so does this check. */
const rowHasFocus = (page, label = null) => page.waitForFunction((text) => { const e = document.activeElement
  return !!e && e.getAttribute('role') === 'menuitemradio' && (text === null || e.textContent === text) }, label, { timeout: 2000 }).then(() => true, () => false)
const focusBack = (page) => page.waitForFunction((s) => document.activeElement === document.querySelector(s), BUTTON, { timeout: 2000 }).then(() => true, () => false)
/** The checks every "Dark was just chosen" moment shares. `before` is the page just before the menu was opened. */
const afterChoice = (group, name, before, after, newRequests, want) => {
  check(group, `${name}: ${want.label} applies at once (theme, page colour, button name), and the menu closes`,
    after.theme === want.theme && after.preference === want.preference && after.background === PAGE_COLOUR[want.theme] && after.label === want.label && !after.menuOpen, after)
  check(group, `${name}: only "${KEY}" is saved; session storage and cookies are as before`,
    same(after.storage, { [KEY]: want.preference }) && same(after.session, before.session) && after.cookie === before.cookie, { storage: after.storage, session: after.session, cookie: after.cookie })
  check(group, `${name}: no request, no reload, no history entry`,
    newRequests.length === 0 && after.loads === 1 && after.marker === 'kept' && after.history === before.history, { newRequests, loads: after.loads, history: [before.history, after.history] })
  check(group, `${name}: typed text, the chosen radio button and the open disclosure are kept; the busy banner stays hidden; the page did not scroll`,
    after.field === before.field && after.radio === before.radio && after.disclosure === before.disclosure && same(after.busyBannerHidden, before.busyBannerHidden) && after.scrollY === before.scrollY,
    { before: [before.field, before.radio, before.disclosure, before.busyBannerHidden, before.scrollY], after: [after.field, after.radio, after.disclosure, after.busyBannerHidden, after.scrollY] })
}
const clean = (group, name, run) => {
  check(group, `${name}: no Content-Security-Policy violation, no console error, every request to this server`,
    run.csp.length === 0 && run.errors.length === 0 && run.requests.every((r) => /^GET (\/|data:|blob:)/.test(r)), { csp: run.csp, errors: run.errors, foreign: run.requests.filter((r) => !/^GET (\/|data:|blob:)/.test(r)) })
  runs.push({ group, name, requests: run.requests })
}

try {
  // A. mouse ------------------------------------------------------------------------------------------------------
  if (ONLY.includes('A')) for (const name of PAGES) {
    const run = await open({ colorScheme: 'light' })
    const { context, page, requests } = run
    await visit(page, name)
    const touched = await page.evaluate(TOUCH)
    await page.waitForTimeout(1500)  // charts in view have fetched their data by now
    const before = await page.evaluate(STATE)
    check('A mouse', `${name}: starts as "Appearance: System", light, nothing stored (touched: ${Object.keys(touched).filter((k) => touched[k]).join(', ') || 'nothing to touch'})`,
      before.label === 'Appearance: System' && before.theme === 'light' && before.preference === 'system' && same(before.storage, {}), before)
    let mark = requests.length
    await page.click(BUTTON)
    const menu = await page.evaluate(MENU)
    check('A mouse', `${name}: the menu holds Light, Dark, System (System marked) and "Saved in this browser."`,
      menu !== null && same(menu.rows, ['Light', 'Dark', 'System']) && same(menu.checked, ['false', 'false', 'true']) && menu.note === 'Saved in this browser.', menu)
    check('A mouse', `${name}: both buttons of the header's place (Appearance, Settings) are type="button"; no form, field or link in it or in the menu`,
      menu !== null && menu.buttons.length === BUTTONS && menu.buttons.every((t) => t === 'button') && menu.forms === 0, menu)
    await page.screenshot({ path: path.join(outDir, `A_${name}__menu_open_light.jpg`), type: 'jpeg', quality: 60 })
    await item(page, 'Dark').click()
    const dark = await page.evaluate(STATE)
    const timing = await page.evaluate(() => window.__timing)
    afterChoice('A mouse', name, before, dark, requests.slice(mark), { theme: 'dark', preference: 'dark', label: 'Appearance: Dark' })
    check('A mouse', `${name}: the theme changed ${Math.round((timing.themed - timing.chosen) * 10) / 10} ms after the click`, timing.themed - timing.chosen < 50, timing)
    const back = await focusBack(page)
    await page.waitForTimeout(700)
    check('A mouse', `${name}: still no request 700 ms later, and the focus is back on the button`, requests.length === mark && back, { newRequests: requests.slice(mark), back })
    await page.screenshot({ path: path.join(outDir, `A_${name}__dark_chosen.jpg`), type: 'jpeg', quality: 60 })

    await page.reload({ waitUntil: 'load' })
    await page.waitForSelector(BUTTON)
    const reloaded = await page.evaluate(STATE)
    check('A mouse', `${name}: a reload keeps it (dark, "Appearance: Dark")`, reloaded.theme === 'dark' && reloaded.preference === 'dark' && reloaded.label === 'Appearance: Dark' && reloaded.background === PAGE_COLOUR.dark && same(reloaded.storage, { [KEY]: 'dark' }), reloaded)
    const other = name === 'studies_list' ? 'upload' : 'studies_list'
    await visit(page, other)
    const moved = await page.evaluate(STATE)
    check('A mouse', `${name}: another page (${other}) is dark and its button reads "Appearance: Dark"`, moved.theme === 'dark' && moved.label === 'Appearance: Dark' && moved.background === PAGE_COLOUR.dark, moved)
    mark = requests.length
    await visit(page, SIGN_IN, { control: false })
    await page.waitForTimeout(400)
    const signIn = await page.evaluate(`({ ...${STATE}, scripts: [...document.scripts].map((s) => s.getAttribute('src')), mounts: document.querySelectorAll('.shell-mount, [data-island]').length, words: document.body.innerText.includes('Appearance') })`)
    check('A mouse', `${name}: the sign-in page follows (dark) and shows no control: one script, no mount, app.js not asked for`,
      signIn.theme === 'dark' && signIn.background === PAGE_COLOUR.dark && signIn.label === null && signIn.mounts === 0 && !signIn.words && same(signIn.scripts, ['/static/app/theme-init.js']) && !requests.slice(mark).some((r) => r.includes('app.js')),
      { ...signIn, requests: requests.slice(mark) })

    await visit(page, name)
    await page.click(BUTTON)
    await item(page, 'Light').click()
    const light = await page.evaluate(STATE)
    check('A mouse', `${name}: Light applies at once and is saved`, light.theme === 'light' && light.preference === 'light' && light.label === 'Appearance: Light' && light.background === PAGE_COLOUR.light && same(light.storage, { [KEY]: 'light' }), light)
    await page.emulateMedia({ colorScheme: 'dark' })
    await page.waitForTimeout(300)
    const held = await page.evaluate(STATE)
    check('A mouse', `${name}: with Light chosen, a system that turns dark changes nothing`, held.theme === 'light' && held.background === PAGE_COLOUR.light, held)
    await page.click(BUTTON)
    await item(page, 'System').click()
    const system = await page.evaluate(STATE)
    check('A mouse', `${name}: System applies at once: the system is dark, so the page is dark; "system" is saved`,
      system.theme === 'dark' && system.preference === 'system' && system.label === 'Appearance: System' && system.background === PAGE_COLOUR.dark && same(system.storage, { [KEY]: 'system' }), system)
    await page.emulateMedia({ colorScheme: 'light' })
    const followed = await until(page, 'light')
    const end = await page.evaluate(STATE)
    check('A mouse', `${name}: the system turns light and the page follows without a reload; the button still reads System`, followed && end.label === 'Appearance: System' && end.loads === 1 && end.background === PAGE_COLOUR.light, end)
    clean('A mouse', name, run)
    await context.close()
  }

  // B. keyboard only ----------------------------------------------------------------------------------------------
  if (ONLY.includes('B')) for (const name of PAGES) {
    const run = await open({ colorScheme: 'light' })
    const { context, page, requests } = run
    await visit(page, name)
    await page.evaluate(TOUCH)
    await page.waitForTimeout(1200)
    const before = await page.evaluate(STATE)
    const onButton = () => page.evaluate((s) => document.activeElement === document.querySelector(s), BUTTON)
    await page.evaluate(() => { if (document.activeElement) document.activeElement.blur(); window.scrollTo(0, 0) })
    let tabs = 0
    while (tabs < 80 && !(await onButton())) { await page.keyboard.press('Tab'); tabs++ }
    const ring = await page.evaluate((s) => { const b = document.querySelector(s), cs = getComputedStyle(b)
      return { matches: b.matches(':focus-visible'), outline: `${cs.outlineWidth} ${cs.outlineStyle} ${cs.outlineColor}`, offset: cs.outlineOffset, shadow: cs.boxShadow } }, BUTTON)
    check('B keyboard', `${name}: Tab reaches the button (${tabs} presses from the top) and it shows the focus outline`,
      (await onButton()) && ring.matches && /^2px solid rgb/.test(ring.outline) && ring.offset === '2px' && ring.shadow === 'none', { tabs, ring })
    await page.screenshot({ path: path.join(outDir, `B_${name}__focus_on_button.jpg`), type: 'jpeg', quality: 60, clip: { x: 0, y: 0, width: 1440, height: 260 } })
    const mark = requests.length
    await page.keyboard.press('Enter')
    await rowHasFocus(page)
    const opened = await page.evaluate(MENU)
    check('B keyboard', `${name}: Enter opens the menu and the focus is on its first row (${opened && opened.active})`, opened !== null && opened.activeRole === 'menuitemradio' && opened.active === 'Light', opened)
    await page.keyboard.press('ArrowDown')
    await rowHasFocus(page, 'Dark')
    const onDark = await page.evaluate(`(() => { const row = document.activeElement, cs = getComputedStyle(row)
      return { ...${MENU}, highlighted: row.hasAttribute('data-highlighted'), fill: cs.backgroundColor, outline: cs.outlineWidth + ' ' + cs.outlineStyle, offset: cs.outlineOffset } })()`)
    check('B keyboard', `${name}: ArrowDown moves to Dark, which is highlighted and outlined`, onDark.active === 'Dark' && onDark.highlighted && onDark.outline === '2px solid' && onDark.offset === '-2px', onDark)
    await page.screenshot({ path: path.join(outDir, `B_${name}__row_dark_has_focus.jpg`), type: 'jpeg', quality: 60, clip: { x: 0, y: 0, width: 1440, height: 260 } })
    await page.keyboard.press('Enter')
    const dark = await page.evaluate(STATE)
    afterChoice('B keyboard', name, before, dark, requests.slice(mark), { theme: 'dark', preference: 'dark', label: 'Appearance: Dark' })
    check('B keyboard', `${name}: the focus goes back to the button`, await focusBack(page), await page.evaluate(STATE))
    await page.keyboard.press('Space')
    await rowHasFocus(page)
    const again = await page.evaluate(MENU)
    await page.keyboard.press('Escape')
    await page.waitForSelector('[role="menu"]', { state: 'detached' })
    const escaped = await page.evaluate(STATE)
    check('B keyboard', `${name}: Space opens it (Dark is marked), Escape closes it with nothing changed and the focus on the button`,
      same(again.checked, ['false', 'true', 'false']) && escaped.theme === 'dark' && same(escaped.storage, { [KEY]: 'dark' }) && (await focusBack(page)), { again, escaped })
    await page.keyboard.press('ArrowDown')
    await rowHasFocus(page)
    await page.keyboard.press('End')
    await rowHasFocus(page, 'System')
    const last = await page.evaluate(MENU)
    await page.keyboard.press('Enter')
    const system = await page.evaluate(STATE)
    check('B keyboard', `${name}: ArrowDown opens it, End goes to System, Enter chooses it (the system is light, so the page is light)`,
      last.active === 'System' && system.theme === 'light' && system.preference === 'system' && system.label === 'Appearance: System' && same(system.storage, { [KEY]: 'system' }) && requests.length === mark, { last, system, newRequests: requests.slice(mark) })
    await focusBack(page)
    await page.keyboard.press('Tab')
    check('B keyboard', `${name}: Tab then leaves the control (the focus is not held)`, !(await onButton()) && (await page.evaluate(() => document.activeElement !== document.body)), await page.evaluate(() => document.activeElement.outerHTML.slice(0, 120)))
    clean('B keyboard', name, run)
    await context.close()
  }

  // C. looks ------------------------------------------------------------------------------------------------------
  if (ONLY.includes('C')) for (const theme of ['light', 'dark']) for (const name of ['upload', 'results_combined']) {
    const run = await open({ colorScheme: theme })
    const { context, page } = run
    await visit(page, name)
    // Helpers for reading colours, defined through the debugger (a script tag without the nonce would be refused).
    await page.evaluate(() => { window.__look = {
      token: (name) => { const probe = document.createElement('i'); probe.style.color = 'var(' + name + ')'; document.body.append(probe); const c = getComputedStyle(probe).color; probe.remove(); return c },
      rgb: (text) => (text.match(/[\d.]+/g) || []).slice(0, 4).map(Number),
      behind: (element) => { for (let e = element; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor; const p = window.__look.rgb(c); if (!(p.length === 4 && p[3] === 0)) return c } return 'rgb(255, 255, 255)' },
      ratio: (a, b) => { const lum = (c) => { const [r, g, bl] = window.__look.rgb(c).slice(0, 3).map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * bl }
        const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return Math.round(((hi + 0.05) / (lo + 0.05)) * 100) / 100 },
      style: (element, names) => Object.fromEntries(names.map((n) => [n, getComputedStyle(element)[n]])) } })
    const NAMES = ['backgroundColor', 'borderTopColor', 'borderTopStyle', 'borderTopWidth', 'borderTopLeftRadius', 'color', 'cursor', 'fontWeight', 'fontSize', 'minHeight', 'paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft', 'display', 'whiteSpace', 'transitionDuration', 'animationName']
    const buttonLook = () => page.evaluate(([s, names]) => { const b = document.querySelector(s), L = window.__look
      return { ...L.style(b, names), behind: L.behind(b.parentElement), type: b.getAttribute('type'), state: b.getAttribute('data-state'), height: Math.round(b.getBoundingClientRect().height),
        tokens: Object.fromEntries(['--surface', '--surface-alt', '--surface-raised', '--ink', '--ink-muted', '--heading', '--accent', '--accent-strong', '--accent-soft', '--on-accent', '--focus-color', '--control-border'].map((t) => [t, L.token(t)])), width: Math.round(b.getBoundingClientRect().width * 100) / 100,
        radius: getComputedStyle(document.documentElement).getPropertyValue('--radius-small').trim() } }, [BUTTON, NAMES])
    const label = `${name}, ${theme}`
    await page.mouse.move(5, 600)
    const atRest = await buttonLook()
    const T = atRest.tokens
    // The page's own rule is: button { background: accent; border: 1px solid accent; border-radius; color: on-accent;
    // cursor: pointer; font-weight: 600; min-height: 2.5rem; padding: 0.5rem 1rem }. Each is set again by a utility.
    // Ruling F23 item 4: the edge of every secondary control (--control-border) and the height of the page's small
    // secondary button (2.2rem, 35.2 px); item 2: one width, 10rem, for all three words.
    check('C looks', `${label}: at rest the button is the quiet kind (surface fill, the secondary controls' edge, heading text), 35.2 px high and 160 px wide, and none of the page's own button rule shows through`,
      atRest.backgroundColor === T['--surface'] && atRest.borderTopColor === T['--control-border'] && atRest.color === T['--heading'] && atRest.borderTopStyle === 'solid' && atRest.borderTopWidth === '1px' &&
      atRest.borderTopLeftRadius === atRest.radius && atRest.cursor === 'pointer' && atRest.fontWeight === '600' && atRest.fontSize === '14px' && atRest.minHeight === '35.2px' && atRest.height === 35 && atRest.width === 160 &&
      atRest.paddingTop === '0px' && atRest.paddingBottom === '0px' && atRest.paddingLeft === '10px' && atRest.paddingRight === '10px' && atRest.whiteSpace === 'nowrap' && atRest.type === 'button' &&
      atRest.backgroundColor !== T['--accent'] && atRest.color !== T['--on-accent'], atRest)
    check('C looks', `${label}: nothing on the control is animated (transition ${atRest.transitionDuration}, animation ${atRest.animationName})`, atRest.transitionDuration === '0s' && atRest.animationName === 'none', atRest)
    await page.hover(BUTTON)
    const hovered = await buttonLook()
    check('C looks', `${label}: hover applies as written (alternate fill, accent edge, strong accent text)`,
      hovered.backgroundColor === T['--surface-alt'] && hovered.borderTopColor === T['--accent'] && hovered.color === T['--accent-strong'], hovered)
    await page.click(BUTTON)
    await page.mouse.move(5, 600)
    const opened = await buttonLook()
    check('C looks', `${label}: the open button keeps the alternate fill (data-state="open")`, opened.state === 'open' && opened.backgroundColor === T['--surface-alt'] && opened.borderTopColor === T['--control-border'], opened)
    const menuLook = () => page.evaluate(() => { const L = window.__look, menu = document.querySelector('[role="menu"]'), rows = [...menu.querySelectorAll('[role="menuitemradio"]')]
      const note = menu.querySelector('p'), tick = menu.querySelector('svg'), wrapper = menu.parentElement
      const names = ['backgroundColor', 'color', 'fontWeight', 'fontSize', 'transitionDuration', 'animationName', 'outlineStyle']
      return { menu: { ...L.style(menu, ['backgroundColor', 'borderTopColor', 'borderTopStyle', 'borderTopWidth', 'boxShadow', 'zIndex', 'color', 'fontSize', 'transitionDuration', 'animationName', 'outlineStyle']), wrapperPosition: getComputedStyle(wrapper).position, wrapperZ: getComputedStyle(wrapper).zIndex,
        classes: menu.className.split(' ').filter((c) => !c.startsWith('tw:')), box: (({ width, height }) => [Math.round(width), Math.round(height)])(menu.getBoundingClientRect()) },
        rows: rows.map((row) => ({ text: row.textContent, checked: row.getAttribute('aria-checked'), highlighted: row.hasAttribute('data-highlighted'), ...L.style(row, names), height: Math.round(row.getBoundingClientRect().height) })),
        note: L.style(note, ['color', 'fontSize']), tick: tick ? { color: getComputedStyle(tick).color, inRow: tick.closest('[role="menuitemradio"]').textContent, size: Math.round(tick.getBoundingClientRect().width) } : null } })
    const menu = await menuLook()
    const row = (text, from = menu) => from.rows.find((r) => r.text === text)
    check('C looks', `${label}: the menu is drawn above the page on the raised surface with a visible edge and a shadow`,
      menu.menu.backgroundColor === T['--surface-raised'] && menu.menu.borderTopColor === T['--ink-muted'] && menu.menu.borderTopStyle === 'solid' && menu.menu.borderTopWidth === '1px' && menu.menu.boxShadow !== 'none' &&
      menu.menu.wrapperPosition === 'fixed' && Number(menu.menu.wrapperZ) >= 50 && menu.menu.color === T['--ink'] && menu.menu.classes.includes('no-print') && menu.menu.transitionDuration === '0s' && menu.menu.animationName === 'none', menu.menu)
    check('C looks', `${label}: the chosen row is semibold with the check mark; the others are regular; rows are 36 px high`,
      row('System').fontWeight === '600' && row('Light').fontWeight === '400' && row('Dark').fontWeight === '400' && menu.tick !== null && menu.tick.inRow === 'System' && menu.tick.color === T['--accent'] && menu.rows.every((r) => r.height === 36), { rows: menu.rows, tick: menu.tick })
    await item(page, 'Dark').hover()
    const pointed = await menuLook()
    check('C looks', `${label}: the row under the pointer is highlighted (data-highlighted, accent-soft fill), the others are not`,
      row('Dark', pointed).highlighted && row('Dark', pointed).backgroundColor === T['--accent-soft'] && !row('Light', pointed).highlighted && row('Light', pointed).backgroundColor !== T['--accent-soft'], pointed.rows)
    // Contrast of every colour pair the control shows (4.5:1 text, 3:1 edges, the check mark and the focus outline).
    const header = await page.evaluate(() => window.__look.behind(document.querySelector('.shell-mount')))
    const pairs = await page.evaluate(([T, header, page]) => { const r = window.__look.ratio
      return { 'button text on its fill': [r(T['--heading'], T['--surface']), 4.5], 'button text on its hover fill': [r(T['--accent-strong'], T['--surface-alt']), 4.5],
        'button edge against the header': [r(T['--control-border'], header), 3], 'button hover edge against the header': [r(T['--accent'], header), 3],
        'menu text on the menu': [r(T['--ink'], T['--surface-raised']), 4.5], 'the sentence on the menu': [r(T['--ink-muted'], T['--surface-raised']), 4.5],
        'text on the highlighted row': [r(T['--ink'], T['--accent-soft']), 4.5], 'check mark on the menu': [r(T['--accent'], T['--surface-raised']), 3], 'check mark on the highlighted row': [r(T['--accent'], T['--accent-soft']), 3],
        'menu edge against the header': [r(T['--ink-muted'], header), 3], 'menu edge against the page': [r(T['--ink-muted'], page), 3], 'menu edge against the menu': [r(T['--ink-muted'], T['--surface-raised']), 3],
        'focus outline against the header': [r(T['--focus-color'], header), 3], 'focus outline against the menu': [r(T['--focus-color'], T['--surface-raised']), 3], 'focus outline against the highlighted row': [r(T['--focus-color'], T['--accent-soft']), 3] } },
    [T, header, PAGE_COLOUR[theme]])
    const low = Object.entries(pairs).filter(([, [ratio, least]]) => ratio < least)
    check('C looks', `${label}: every colour pair of the control passes (lowest ${Math.min(...Object.values(pairs).map(([ratio]) => ratio))}:1; header ${header})`, low.length === 0, { low, pairs })
    report[report.length - 1].detail = { low, pairs, header }
    await page.screenshot({ path: path.join(outDir, `C_${name}__${theme}_menu_pointer_on_dark.jpg`), type: 'jpeg', quality: 70, clip: { x: 900, y: 0, width: 540, height: 260 } })
    await page.keyboard.press('Escape')
    clean('C looks', label, run)
    await context.close()
    // The same control for a visitor who asked the system for less motion: still nothing animated.
    const calm = await open({ colorScheme: theme, reducedMotion: 'reduce' })
    await visit(calm.page, name)
    await calm.page.click(BUTTON)
    const still = await calm.page.evaluate((s) => [document.querySelector(s), document.querySelector('[role="menu"]'), ...document.querySelectorAll('[role="menuitemradio"]')]
      .map((e) => { const cs = getComputedStyle(e); return [cs.transitionDuration, cs.transitionProperty, cs.animationName] }), BUTTON)
    check('C looks', `${label}: with "reduce motion" asked for, the button, the menu and its rows have no transition and no animation`,
      still.every(([duration, property, animation]) => (duration === '0s' || property === 'none') && animation === 'none'), still)
    await calm.context.close()
  }

  // D. placement --------------------------------------------------------------------------------------------------
  if (ONLY.includes('D')) for (const name of PAGES) for (const width of WIDTHS) for (const theme of ['light', 'dark']) {
    const run = await open({ colorScheme: theme, viewport: { width, height: 900 } })
    const { context, page } = run
    await visit(page, name)
    const place = await page.evaluate((s) => { const header = document.querySelector('header'), inner = header.querySelector('.header-inner'), mount = header.querySelector('.shell-mount'), button = document.querySelector(s)
      const box = (r) => [r.left, r.top, r.right, r.bottom].map((v) => Math.round(v * 10) / 10)
      // The Appearance button and the Settings button together: the smallest box around both.
      const boxes = [...mount.querySelectorAll('button')].map((b) => b.getBoundingClientRect()), others = []
      const c = { left: Math.min(...boxes.map((r) => r.left)), top: Math.min(...boxes.map((r) => r.top)), right: Math.max(...boxes.map((r) => r.right)), bottom: Math.max(...boxes.map((r) => r.bottom)) }
      const walker = document.createTreeWalker(header, NodeFilter.SHOW_TEXT)
      for (let node; (node = walker.nextNode());) { if (mount.contains(node) || !node.textContent.trim()) continue
        const range = document.createRange(); range.selectNodeContents(node)
        for (const r of range.getClientRects()) if (r.width > 0 && r.height > 0) others.push([node.textContent.trim().slice(0, 32), r]) }
      for (const e of header.querySelectorAll('a, button, input, select, svg, img, li, .step-number')) { if (mount.contains(e)) continue
        const r = e.getBoundingClientRect(); if (r.width > 0 && r.height > 0) others.push(['<' + e.tagName.toLowerCase() + '> ' + e.textContent.trim().slice(0, 24), r]) }
      const distance = (r) => Math.max(r.left - c.right, c.left - r.right, r.top - c.bottom, c.top - r.bottom)  // below 0: the boxes overlap
      const nearest = others.reduce((best, [what, r]) => (best === null || distance(r) < best[1] ? [what, Math.round(distance(r) * 10) / 10, box(r)] : best), null)
      const h = header.getBoundingClientRect(), root = document.documentElement
      return { label: button.textContent, buttons: boxes.length, oneLine: boxes.every((r) => r.top === boxes[0].top), control: box(c), header: box(h), inner: box(inner.getBoundingClientRect()), innerClass: inner.className, innerPaddingTop: getComputedStyle(inner).paddingTop,
        innerPosition: getComputedStyle(inner).position, mountPosition: getComputedStyle(mount).position,
        overlaps: others.filter(([, r]) => distance(r) < 0).map(([what, r]) => [what, box(r)]), nearest, parts: others.length,
        insideHeader: c.left >= h.left && c.right <= h.right && c.top >= h.top && c.bottom <= h.bottom, insideWindow: c.left >= 0 && c.right <= root.clientWidth && c.top >= 0,
        scrollWidth: root.scrollWidth, clientWidth: root.clientWidth } }, BUTTON)
    let sideways = place.scrollWidth <= place.clientWidth
    if (!sideways) {  // would the page scroll sideways anyway? compare with the page without JavaScript (no control)
      const plain = await open({ colorScheme: theme, viewport: { width, height: 900 }, javaScriptEnabled: false })
      await visit(plain.page, name, { control: false })
      place.scrollWidthWithoutControl = await plain.page.evaluate(() => document.documentElement.scrollWidth)
      await plain.context.close()
      sideways = place.scrollWidth <= place.scrollWidthWithoutControl
    }
    const where = `${name} ${width} ${theme}`
    check('D placement', `${where}: "${place.label}" and Settings, on one line at ${place.control}, overlap nothing of ${place.parts} header parts (nearest: ${place.nearest ? place.nearest[1] + ' px, ' + JSON.stringify(place.nearest[0]) : 'none'}); header padding-top ${place.innerPaddingTop}`,
      place.label === 'Appearance: System' && place.buttons === BUTTONS && place.oneLine && place.overlaps.length === 0 && place.parts > 0, place)
    check('D placement', `${where}: inside the header and the window; no sideways scrolling added (page ${place.scrollWidth} px wide in a ${place.clientWidth} px window)`, place.insideHeader && place.insideWindow && sideways, place)
    check('D placement', `${where}: an item of the header's row: the control's place is ${place.mountPosition}, the header ${place.innerPosition} with padding-top ${place.innerPaddingTop}`,
      place.mountPosition === 'static' && place.innerPosition === 'static' && place.innerPaddingTop === '0px', place)
    await page.click(BUTTON)
    const menu = await page.evaluate(MENU)
    check('D placement', `${where}: the open menu ${menu && menu.box} is inside the window`, menu !== null && menu.box[0] >= 0 && menu.box[1] >= 0 && menu.box[2] <= menu.window[0] && menu.box[3] <= menu.window[1], menu)
    report[report.length - 1].detail = { menu, place }
    await page.screenshot({ path: path.join(outDir, `D_${name}__${width}_${theme}.jpg`), type: 'jpeg', quality: 60, clip: { x: 0, y: 0, width, height: Math.min(900, Math.max(260, Math.ceil(place.header[3]) + 40)) } })
    clean('D placement', where, run)
    await context.close()
  }

  // E. one of the two scripts does not arrive -----------------------------------------------------------------------
  if (ONLY.includes('E')) for (const name of PAGES) {
    const run = await open({ colorScheme: 'light', stored: 'dark' })
    const { context, page, errors } = run
    await page.route('**/static/app/app.js', (route) => route.abort())
    await visit(page, name, { control: false })
    await page.waitForTimeout(800)
    const bare = await page.evaluate(`(() => { const mount = document.querySelector('.shell-mount'), inner = document.querySelector('.header-inner')
      return { ...${STATE}, mountChildren: mount.childNodes.length, mountDisplay: getComputedStyle(mount).display, forms: document.forms.length, links: document.links.length,
        innerPaddingTop: getComputedStyle(inner).paddingTop, headerHeight: Math.round(document.querySelector('header').getBoundingClientRect().height) } })()`)
    const onlyTheBlockedFile = errors.every((e) => /Failed to load resource|ERR_FAILED/.test(e))
    // Ruling F23 item 2: with JavaScript on, the empty place keeps the box of the controls also when app.js never
    // arrives (an empty box, accepted by F23); checks/header.mjs (group A) measures that it overlaps nothing.
    check('E a script missing', `${name}: app.js blocked: the page is dark from the init script, has no control (the empty place keeps its box: ${bare.mountDisplay}), ${bare.forms} forms and ${bare.links} links; the only error is the blocked file; header padding-top ${bare.innerPaddingTop}`,
      bare.theme === 'dark' && bare.background === PAGE_COLOUR.dark && bare.label === null && bare.mountChildren === 0 && bare.mountDisplay === 'block' && onlyTheBlockedFile && run.csp.length === 0, { ...bare, errors })
    await page.screenshot({ path: path.join(outDir, `E_${name}__app_js_blocked.jpg`), type: 'jpeg', quality: 60, clip: { x: 0, y: 0, width: 1440, height: 300 } })
    await context.close()
    const second = await open({ colorScheme: 'light', stored: 'dark' })
    await second.page.route('**/static/app/theme-init.js', (route) => route.abort())
    await visit(second.page, name)
    const late = await second.page.evaluate(STATE)
    await second.page.click(BUTTON)
    await item(second.page, 'Light').click()
    const chosen = await second.page.evaluate(STATE)
    check('E a script missing', `${name}: theme-init.js blocked: app.js applies the saved choice itself (dark, "Appearance: Dark"), and the control works (Light)`,
      late.theme === 'dark' && late.preference === 'dark' && late.label === 'Appearance: Dark' && late.background === PAGE_COLOUR.dark && chosen.theme === 'light' && chosen.label === 'Appearance: Light' && same(chosen.storage, { [KEY]: 'light' }), { late, chosen })
    await second.context.close()
    // A page that loads app.js but has no mount element (the server's answer is passed on without it).
    const third = await open({ colorScheme: 'light', stored: 'dark' })
    await third.page.route(`**/page/${name}`, async (route) => { const response = await route.fetch()
      await route.fulfill({ response, body: (await response.text()).replace(/<div class="shell-mount[^>]*><\/div>/, '') }) })
    await visit(third.page, name, { control: false })
    await third.page.waitForTimeout(600)
    const none = await third.page.evaluate(`({ ...${STATE}, mounts: document.querySelectorAll('.shell-mount').length, appScript: !!document.querySelector('script[src$="/app/app.js"]') })`)
    check('E a script missing', `${name}: app.js on a page without the mount element: nothing is drawn and nothing fails`,
      none.mounts === 0 && none.appScript && none.label === null && none.theme === 'dark' && third.errors.length === 0 && third.csp.length === 0, { ...none, errors: third.errors, csp: third.csp })
    await third.context.close()
  }

  // F. JavaScript off, G. print -------------------------------------------------------------------------------------
  const HEADER = `(() => { const mount = document.querySelector('.shell-mount'), inner = document.querySelector('.header-inner'), header = document.querySelector('header')
    return { theme: document.documentElement.getAttribute('data-theme'), background: getComputedStyle(document.body).backgroundColor, mountDisplay: getComputedStyle(mount).display, mountChildren: mount.childNodes.length,
      innerPosition: getComputedStyle(inner).position, innerPaddingTop: getComputedStyle(inner).paddingTop, headerHeight: Math.round(header.getBoundingClientRect().height * 10) / 10, words: header.innerText.includes('Appearance') } })()`
  if (ONLY.includes('F') || ONLY.includes('G')) for (const name of PAGES) for (const width of [1440, 360]) {
    const off = await open({ colorScheme: 'dark', stored: 'dark', javaScriptEnabled: false, viewport: { width, height: 900 } })
    await visit(off.page, name, { control: false })
    const plain = await off.page.evaluate(HEADER)
    if (ONLY.includes('F')) check('F JavaScript off', `${name} ${width}: light, no control, no room kept for it (header padding-top ${plain.innerPaddingTop}, ${plain.innerPosition}, ${plain.headerHeight} px high)`,
      plain.theme === null && plain.background === PAGE_COLOUR.light && plain.mountDisplay === 'none' && plain.mountChildren === 0 && plain.innerPosition === 'static' && !plain.words, plain)
    await off.context.close()
    if (!ONLY.includes('G')) continue
    const paper = await open({ colorScheme: 'dark', stored: 'dark', viewport: { width, height: 900 } })
    await visit(paper.page, name)
    const onScreen = await paper.page.evaluate(HEADER)
    await paper.page.emulateMedia({ media: 'print' })
    const printed = await paper.page.evaluate(`({ ...${HEADER}, buttonDisplay: getComputedStyle(document.querySelector('${BUTTON}')).display })`)
    check('G print', `${name} ${width}: on paper the control is not printed and no room is kept for it (padding-top ${printed.innerPaddingTop} as without JavaScript; on screen ${onScreen.innerPaddingTop})`,
      printed.mountDisplay === 'none' && printed.innerPosition === 'static' && printed.innerPaddingTop === plain.innerPaddingTop, { printed, plain, onScreen })
    await paper.context.close()
  }

  // H. two tabs ---------------------------------------------------------------------------------------------------
  if (ONLY.includes('H')) {
    const run = await open({ colorScheme: 'light' })
    const { context, page: first, requests } = run
    await visit(first, 'upload')
    const second = await context.newPage()
    await visit(second, 'studies_list')
    const mark = requests.length
    await second.click(BUTTON)
    await item(second, 'Dark').click()
    const followed = await until(first, 'dark')
    await first.waitForFunction((s) => document.querySelector(s).textContent === 'Appearance: Dark', BUTTON, { timeout: 2000 }).catch(() => {})
    const other = await first.evaluate(STATE)
    check('H two tabs', 'Dark chosen in one tab: the other open tab turns dark and its button reads "Appearance: Dark", without a reload or a request',
      followed && other.label === 'Appearance: Dark' && other.background === PAGE_COLOUR.dark && other.loads === 1 && requests.length === mark, { other, newRequests: requests.slice(mark) })
    clean('H two tabs', 'upload and studies_list', run)
    await context.close()
  }
} finally {
  await browser.close()
}

writeFileSync(path.join(outDir, 'report.json'), JSON.stringify({ base: BASE, checks: report, runs }, null, 1))
const groups = [...new Set(report.map((r) => r.group))]
for (const group of groups) console.log(`${group}: ${report.filter((r) => r.group === group && r.ok).length} of ${report.filter((r) => r.group === group).length} checks passed`)
console.log(`${report.length - failures} of ${report.length} checks passed; report: ${path.join(outDir, 'report.json')}`)
process.exit(failures ? 1 : 0)
