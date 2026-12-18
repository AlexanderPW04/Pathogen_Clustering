// Contrast sweep of the real pages in one theme, in the installed Chrome (test tooling; never shipped).
// Usage: node checks/contrast_sweep.mjs <render output folder> <output folder> [--base URL] [--only a,b]
//          [--theme dark|light] [--widths 1440,360]
//   The pages must be served by serve.py (default base http://127.0.0.1:5941). The theme is asked for the way a
//   visitor's system does (prefers-color-scheme, nothing stored), so the init script sets it.
//   For every page and width it writes a screenshot of the page as loaded (<page>__<theme>_<width>.jpg, the whole
//   page up to 12000 px) and measures three states:
//     shown     as loaded, with every disclosure opened
//     forced    the same with hover, focus and focus-visible forced on links, buttons, fields and table rows
//     revealed  the same with every [hidden] element shown (busy banner, the other upload modes, ...)
//   What is measured (WCAG 2 contrast ratio):
//     text      every visible text node, and ::before / ::after text: its colour against the background behind
//               it (walking up to the first opaque background, compositing transparent layers and opacity).
//               4.5:1, or 3:1 for text of at least 24 px, or 18.66 px bold. SVG text uses its fill.
//     field     the text and placeholder of inputs, selects and text areas against their fill (4.5:1)
//     edge      the border of a field, button or button-like link against what is outside and inside it (3:1);
//               a control whose fill already differs 3:1 from the outside passes on its fill
//     focus     with focus-visible forced: the focus outline against what it is drawn on (3:1). That is what
//               lies outside the element, or the element's own fill when the outline is drawn inside it (a
//               negative outline-offset: the mode switch, the rows of the menu). An element without an outline
//               fails ("no focus outline"). A shadow is not taken for a focus indicator (increment 4 made every
//               one an outline; the action bar's buttons and the menu have shadows that mean something else).
//     cut       with focus-visible forced: an outline that an enclosing box with "overflow" cuts off on a side
//               where that box cannot be scrolled further (so the reader could never see that side of it)
//   Not measured: check boxes, radio buttons and sliders (drawn by the browser; look at the pictures), text on a
//   picture or gradient (listed as "image"), disabled controls (listed as "disabled", exempt in WCAG), and text
//   that is fully transparent at that moment (Plotly's chart toolbar until the pointer is over the chart).
//   The focus outline of two elements with tabindex="-1" is not asked for either (counted as "skipTarget"): the
//   Tab key never stops there. They are <main>, where the link "Skip to content" sends the focus, and the result
//   box of a publication review (.conclusion), where the page's script sends it. The stylesheet gives them no outline
//   on purpose: with tabindex="-1" a click in the text also puts the focus there, and an outline around the
//   whole content would then appear at the next key press. The skip link itself is measured like every link.
//   Nor is the link in the purple band "LOCAL UI PREVIEW" (counted as "previewBand"): that band is written by
//   the tool that renders the pages (validation/local_ui_preview.py), not by the application.
//   Writes report.json (every failure, grouped, with a count and an example) and INDEX.md. Exit code 1 when a
//   page has a failure.
import { chromium } from 'playwright-core'
import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const [renderDir, outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const THEME = option('--theme', 'dark')
const WIDTHS = option('--widths', '1440,360').split(',').map(Number)
const only = option('--only', '')
const pageIndex = JSON.parse(readFileSync(path.join(renderDir, 'pages', 'index.json'), 'utf8'))
const names = Object.keys(pageIndex).filter((n) => !n.startsWith('_') && (!only || only.split(',').includes(n)))
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const FORCED = 'a, button, summary, input, select, textarea, label, [tabindex], details, tr, li'

// Runs in the page. Returns { failures: [...], counts: {...} } for the page's current state.
const SWEEP = `((state) => {
  const parse = (text) => {
    let m = /rgba?\\(([^)]+)\\)/.exec(text)
    if (m) { const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1] }
    m = /color\\(srgb ([\\d.e-]+) ([\\d.e-]+) ([\\d.e-]+)(?: \\/ ([\\d.e-]+))?\\)/.exec(text)
    return m ? [m[1] * 255, m[2] * 255, m[3] * 255, m[4] === undefined ? 1 : Number(m[4])] : null
  }
  const over = (top, bottom) => [0, 1, 2].map((i) => top[i] * top[3] + bottom[i] * (1 - top[3])).concat(1)
  const lum = (c) => { const v = c.slice(0, 3).map((x) => { x /= 255; return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4 }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2] }
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }
  const hex = (c) => '#' + c.slice(0, 3).map((x) => Math.round(x).toString(16).padStart(2, '0')).join('')
  const canvas = getComputedStyle(document.documentElement).colorScheme.includes('dark') ? [18, 18, 18, 1] : [255, 255, 255, 1]
  // The colour behind an element: its own and its ancestors' backgrounds, up to the first opaque one.
  const behind = (el) => {
    const layers = []; let image = false, base = canvas
    for (let node = el; node && node.nodeType === 1; node = node.parentElement) {
      const cs = getComputedStyle(node)
      if (cs.backgroundImage !== 'none') image = true
      const c = parse(cs.backgroundColor)
      if (c && c[3] > 0) { if (c[3] >= 1) { base = c; break } layers.push(c) }
    }
    for (const layer of layers.reverse()) base = over(layer, base)
    return { color: base, image }
  }
  const opacity = (el) => { let o = 1; for (let n = el; n && n.nodeType === 1; n = n.parentElement) o *= Number(getComputedStyle(n).opacity); return o }
  const shown = (el) => { if (!el.getClientRects().length) return false; const cs = getComputedStyle(el); const r = el.getBoundingClientRect()
    return cs.visibility === 'visible' && r.width > 1 && r.height > 1 && !(cs.position === 'absolute' && cs.clip !== 'auto') }
  const name = (el) => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\\s+/).slice(0, 3).join('.') : '')
  const where = (el) => { const parts = []; for (let n = el; n && n.nodeType === 1 && parts.length < 4; n = n.parentElement) parts.unshift(name(n)); return parts.join(' > ') }
  const groups = new Map(); const counts = { text: 0, field: 0, edge: 0, focus: 0, native: 0, skipTarget: 0, previewBand: 0 }
  const fail = (kind, el, fg, bg, value, need, example, note) => {
    const key = [kind, name(el), hex(fg), hex(bg), note || ''].join('|')
    const g = groups.get(key) || { kind, element: name(el), where: where(el), colour: hex(fg), against: hex(bg), ratio: Math.round(value * 100) / 100, need, count: 0, example: String(example || '').trim().slice(0, 60), note: note || '' }
    g.count++; groups.set(key, g)
  }
  const disabled = (el) => !!el.closest('button:disabled, input:disabled, select:disabled, textarea:disabled, [aria-disabled="true"], .is-busy')
  // "own" is the style of a ::before / ::after box, which may bring a background of its own (a tooltip).
  const textCheck = (el, colourText, example, kind, own) => {
    const cs = getComputedStyle(el); const fg0 = parse(colourText)
    if (!fg0 || fg0[3] === 0) return
    const bg = behind(el); const fill = own ? parse(own.backgroundColor) : null
    if (fill && fill[3] > 0) bg.color = over(fill, bg.color)
    const alpha = fg0[3] * opacity(el) * (own ? Number(own.opacity) : 1)
    if (alpha === 0) return  // fully transparent, so not on screen (Plotly's toolbar until the pointer is over the chart)
    const fg = over([fg0[0], fg0[1], fg0[2], alpha], bg.color)
    const size = parseFloat(cs.fontSize); const large = size >= 24 || (size >= 18.66 && Number(cs.fontWeight) >= 700)
    const need = large ? 3 : 4.5; const value = ratio(fg, bg.color); counts[kind]++
    if (bg.image) return fail('image', el, fg, bg.color, value, need, example, 'text on a picture or gradient: not computed')
    if (value < need) fail(disabled(el) ? 'disabled' : kind, el, fg, bg.color, value, need, example)
  }
  // 1. text nodes
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const el = node.parentElement
    if (!node.nodeValue.trim() || !el || el.closest('script, style, noscript, option, optgroup, template, title') || !shown(el)) continue
    const range = document.createRange(); range.selectNodeContents(node)
    if (!range.getClientRects().length) continue
    const cs = getComputedStyle(el)
    if (el instanceof SVGElement) { if (cs.fill !== 'none') textCheck(el, cs.fill, node.nodeValue, 'text') } else textCheck(el, cs.color, node.nodeValue, 'text')
  }
  // 2. ::before / ::after text
  for (const el of document.querySelectorAll('body *')) {
    if (!shown(el)) continue
    for (const pseudo of ['::before', '::after']) {
      const cs = getComputedStyle(el, pseudo)
      if (cs.content === 'none' || cs.content === 'normal' || !/[^"\\s]/.test(cs.content.replace(/^"|"$/g, ''))) continue
      if (cs.display === 'none' || cs.visibility !== 'visible' || Number(cs.opacity) === 0) continue  // e.g. a tooltip not shown now
      textCheck(el, cs.color, pseudo + ' ' + cs.content, 'text', cs)
    }
  }
  // 3. fields, buttons and button-like links: text against the fill, edge against outside and inside
  for (const el of document.querySelectorAll('input:not([type="hidden"]), select, textarea, button, a.button-link, .ichart-picker > summary, .mode-switch')) {
    if (!shown(el)) continue
    const type = (el.getAttribute('type') || '').toLowerCase()
    if (el.tagName === 'INPUT' && ['checkbox', 'radio', 'range'].includes(type)) { counts.native++; continue }
    const cs = getComputedStyle(el); const outside = behind(el.parentElement).color
    const own = parse(cs.backgroundColor); const fill = own && own[3] > 0 ? over(own, outside) : outside
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) {
      const ink = parse(cs.color); counts.field++
      if (ink && ratio(over(ink, fill), fill) < 4.5) fail(disabled(el) ? 'disabled' : 'field', el, over(ink, fill), fill, ratio(over(ink, fill), fill), 4.5, el.value || type)
      if (el.getAttribute('placeholder')) { const p = parse(getComputedStyle(el, '::placeholder').color)
        if (p && ratio(over(p, fill), fill) < 4.5) fail('field', el, over(p, fill), fill, ratio(over(p, fill), fill), 4.5, el.getAttribute('placeholder'), 'placeholder') }
      if (type === 'file') { const b = getComputedStyle(el, '::file-selector-button'); const bf = parse(b.backgroundColor); const bfill = bf && bf[3] > 0 ? over(bf, fill) : fill
        const bi = parse(b.color); if (bi && ratio(over(bi, bfill), bfill) < 4.5) fail('field', el, over(bi, bfill), bfill, ratio(over(bi, bfill), bfill), 4.5, 'file button', '::file-selector-button')
        const be = parse(b.borderTopColor); if (be && Math.max(ratio(over(be, fill), fill), ratio(bfill, fill)) < 3) fail('edge', el, over(be, fill), fill, ratio(over(be, fill), fill), 3, 'file button', '::file-selector-button') }
    }
    const sides = ['Top', 'Right', 'Bottom', 'Left'].filter((s) => parseFloat(cs['border' + s + 'Width']) > 0 && cs['border' + s + 'Style'] !== 'none')
    const filled = ratio(fill, outside) >= 3; counts.edge++
    if (filled) continue
    if (sides.length < 4) { if (ratio(fill, outside) > 1.05 && /^(BUTTON|INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) fail(disabled(el) ? 'disabled' : 'edge', el, fill, outside, ratio(fill, outside), 3, el.textContent || type, 'no border: the fill is the edge'); continue }
    const edge = over(parse(cs.borderTopColor), outside)
    const worst = Math.min(ratio(edge, outside), ratio(edge, fill))
    if (worst < 3) fail(disabled(el) ? 'disabled' : 'edge', el, edge, ratio(edge, outside) <= ratio(edge, fill) ? outside : fill, worst, 3, el.textContent || el.value || type)
  }
  // 4. the focus outline (only when focus-visible is forced)
  // The name of the enclosing box that cuts off an outline reaching "grow" px beyond the element, or ''.
  const cutBy = (target, grow) => {
    const r = target.getBoundingClientRect()
    for (let n = target.parentElement; n && n !== document.body && n !== document.documentElement; n = n.parentElement) {
      const cs = getComputedStyle(n)
      if (cs.overflowX === 'visible' && cs.overflowY === 'visible') continue
      const b = n.getBoundingClientRect()
      const clip = { left: b.left + parseFloat(cs.borderLeftWidth), top: b.top + parseFloat(cs.borderTopWidth), right: b.right - parseFloat(cs.borderRightWidth), bottom: b.bottom - parseFloat(cs.borderBottomWidth) }
      if (r.left < clip.left || r.right > clip.right || r.top < clip.top || r.bottom > clip.bottom) continue  // partly scrolled out of view: the reader scrolls it in
      const sides = []
      if (cs.overflowX !== 'visible') {
        if (r.left - grow < clip.left - 0.5 && n.scrollLeft <= 0) sides.push('left')
        if (r.right + grow > clip.right + 0.5 && n.scrollLeft + n.clientWidth >= n.scrollWidth - 1) sides.push('right')
      }
      if (cs.overflowY !== 'visible') {
        if (r.top - grow < clip.top - 0.5 && n.scrollTop <= 0) sides.push('top')
        if (r.bottom + grow > clip.bottom + 0.5 && n.scrollTop + n.clientHeight >= n.scrollHeight - 1) sides.push('bottom')
      }
      if (sides.length) return name(n) + ' cuts it off at the ' + sides.join(', ')
    }
    return ''
  }
  if (state === 'forced') {
    for (const el of document.querySelectorAll('a[href], button, input:not([type="hidden"]), select, textarea, summary, [tabindex]')) {
      const target = el.matches('.mode-option input') ? el.nextElementSibling : el  // that outline is drawn on the label text
      if (!target || !shown(target) || el.disabled) continue
      if (el.matches('main[tabindex="-1"], .conclusion[tabindex="-1"]')) { counts.skipTarget++; continue }  // the two named at the head of this file; anything else with tabindex="-1" is still measured
      if (el.closest('body > div[style*="#5b2a86"]')) { counts.previewBand++; continue }  // the rendering tool's band, not the application's
      const cs = getComputedStyle(target); counts.focus++
      const drawn = cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0
      const offset = parseFloat(cs.outlineOffset) || 0
      const around = behind(offset < 0 ? target : target.parentElement).color  // what the outline is drawn on
      if (!drawn) { fail('focus', target, around, around, 1, 3, el.textContent || el.value, 'no focus outline'); continue }
      const colour = over(parse(cs.outlineColor), around)
      if (ratio(colour, around) < 3) fail('focus', target, colour, around, ratio(colour, around), 3, el.textContent || el.value, offset < 0 ? 'drawn inside the element' : '')
      const cut = offset < 0 ? '' : cutBy(target, offset + parseFloat(cs.outlineWidth))
      if (cut) fail('cut', target, colour, around, ratio(colour, around), 3, el.textContent || el.value, cut)
    }
  }
  return { failures: [...groups.values()], counts }
})`

async function settle(page) {
  // As in snapshot.mjs: bring each chart into view and wait until none is still loading.
  if (!(await page.locator('.ichart[data-chart]').count())) return page.waitForTimeout(400)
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
  await page.waitForTimeout(1200)
}

mkdirSync(outDir, { recursive: true })
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const report = {}
let failingFiles = 0
try {
  for (const name of names) {
    for (const width of WIDTHS) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: THEME })
      await context.addInitScript(`window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI))`)
      const page = await context.newPage()
      const consoleErrors = [], failed = []
      page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) })
      page.on('pageerror', (e) => consoleErrors.push('exception: ' + e.message))
      page.on('response', (r) => { if (r.status() >= 400) failed.push(`${r.status()} ${r.url().replace(BASE, '')}`) })
      await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
      await settle(page)
      const file = `${name}__${THEME}_${width}`
      const themed = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
      const height = await page.evaluate(() => document.documentElement.scrollHeight)
      await page.screenshot({ path: path.join(outDir, file + '.jpg'), type: 'jpeg', quality: 60, fullPage: true,
        clip: { x: 0, y: 0, width, height: Math.min(height, 12000) } })
      const entry = { page: name, width, theme: themed, states: {} }
      if (themed !== THEME) {
        entry.skipped = 'the page has no data-theme="' + THEME + '" (it does not load the shared stylesheet and init script)'
      } else {
        await page.evaluate(() => document.querySelectorAll('details').forEach((d) => { d.open = true }))
        entry.states.shown = await page.evaluate(`${SWEEP}('shown')`)
        const cdp = await context.newCDPSession(page)
        await cdp.send('DOM.enable'); await cdp.send('CSS.enable')
        const { root } = await cdp.send('DOM.getDocument', { depth: -1 })
        const { nodeIds } = await cdp.send('DOM.querySelectorAll', { nodeId: root.nodeId, selector: FORCED })
        for (const nodeId of nodeIds) await cdp.send('CSS.forcePseudoState', { nodeId, forcedPseudoClasses: ['hover', 'focus', 'focus-visible'] })
        await page.waitForTimeout(200)
        entry.states.forced = await page.evaluate(`${SWEEP}('forced')`)
        for (const nodeId of nodeIds) await cdp.send('CSS.forcePseudoState', { nodeId, forcedPseudoClasses: [] })
        await page.evaluate(() => document.querySelectorAll('body [hidden]').forEach((el) => el.removeAttribute('hidden')))
        await page.waitForTimeout(200)
        entry.states.revealed = await page.evaluate(`${SWEEP}('revealed')`)
      }
      entry.csp = await page.evaluate(() => window.__csp)
      entry.consoleErrors = consoleErrors; entry.failedRequests = failed
      const total = Object.values(entry.states).reduce((n, s) => n + s.failures.filter((f) => f.kind !== 'disabled').length, 0)
      if (total) failingFiles++
      report[file] = entry
      console.log(file, entry.skipped ? 'SKIPPED' : Object.entries(entry.states).map(([k, s]) => `${k}: ${s.failures.length} failing groups of ${s.counts.text} texts`).join('; '),
        `csp ${entry.csp.length}`, `console errors ${consoleErrors.length}`)
      await context.close()
    }
  }
} finally {
  await browser.close()
}
writeFileSync(path.join(outDir, 'report.json'), JSON.stringify(report, null, 1))
const lines = [`# Contrast sweep, theme ${THEME} (${new Date().toISOString()})`, '',
  'Made by frontend/checks/contrast_sweep.mjs. One picture per page and width (the page as loaded). "Failing groups" counts',
  'distinct (element, colour, background) groups below the WCAG ratio in each state; "disabled" groups are listed but exempt.', '',
  '| Picture | shown | forced | revealed | disabled (exempt) | CSP | console errors |', '|---|---|---|---|---|---|---|']
for (const [file, e] of Object.entries(report)) {
  const n = (state) => e.states[state] ? e.states[state].failures.filter((f) => f.kind !== 'disabled').length : '-'
  const exempt = Object.values(e.states).reduce((sum, s) => sum + s.failures.filter((f) => f.kind === 'disabled').length, 0)
  lines.push(`| ${file}.jpg | ${e.skipped ? 'skipped: not themed' : n('shown')} | ${n('forced')} | ${n('revealed')} | ${exempt} | ${e.csp.length} | ${e.consoleErrors.length} |`)
}
writeFileSync(path.join(outDir, 'INDEX.md'), lines.join('\n') + '\n')
console.log(`${Object.keys(report).length} page pictures, ${failingFiles} with failures`)
process.exitCode = failingFiles ? 1 : 0
