// Computed-style snapshots of real pages in the installed Chrome (test tooling; never shipped).
// Usage: node checks/snapshot.mjs <render output folder> <snapshot folder> [--base URL] [--only a,b] [--shots]
//   Reads <render output folder>/pages/index.json for the page names; the pages must be served by serve.py
//   (default base http://127.0.0.1:5941). For every page: widths 1440 and 360, each with JavaScript on ("js"),
//   JavaScript off ("nojs") and print emulation with JavaScript on ("print"), plus "forced" at 1440 (JavaScript on,
//   hover, focus, focus-visible and active forced on every interactive element at once). Writes one JSON file per
//   page, mode and width (every element's full computed style, that of its ::before, ::after, ::marker and
//   ::placeholder, its box and position, keyed by its DOM path) plus the console errors, CSP violations and failed
//   requests seen while loading it, and index.json.
import { chromium } from 'playwright-core'
import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const [renderDir, outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const pageIndex = JSON.parse(readFileSync(path.join(renderDir, 'pages', 'index.json'), 'utf8'))
const only = option('--only', '')
const names = Object.keys(pageIndex).filter((n) => !n.startsWith('_') && (!only || only.split(',').includes(n)))
const SHOTS = rest.includes('--shots')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const MODES = [['js', 1440], ['js', 360], ['nojs', 1440], ['nojs', 360], ['print', 1440], ['print', 360], ['forced', 1440]]
const FORCED = 'a, button, summary, input, select, textarea, label, [tabindex], details, tr, li'

// Every computed property Chrome lists (about 480; a short list missed a background-position change in build 1),
// for the element and its pseudo-elements, plus box and position. Each distinct style is stored once in `styles`
// (its values in the order of `props`, joined by \u0001) and elements refer to it by number, which keeps the files
// small. Plotly's random clip-path ids ("url(#clip1a2b3c)") are written as "url(#id)" so that two loads compare equal.
const SNAP = `(() => { const props = [...getComputedStyle(document.body)];
  const styles = [], seen = new Map();
  const style = (cs) => { const text = props.map((p) => cs.getPropertyValue(p)).join('\\u0001').replace(/url\\("?#[^)"]*"?\\)/g, 'url(#id)');
    if (!seen.has(text)) { seen.set(text, styles.length); styles.push(text) } return seen.get(text) };
  const path = (el) => { const parts = []; while (el && el.nodeType === 1 && el !== document.documentElement) { let i = 0, s = el; while ((s = s.previousElementSibling)) i++; parts.unshift(el.tagName.toLowerCase() + ':' + i); el = el.parentElement } return parts.join('/') };
  const name = (el) => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\\s+/).slice(0, 3).join('.') : (el.className && el.className.baseVal ? '.' + el.className.baseVal.trim().split(/\\s+/).slice(0, 2).join('.') : ''));
  const out = {};
  for (const el of [document.body, ...document.querySelectorAll('body *')]) { if (el.closest('script, style, .shell-mount, [data-radix-popper-content-wrapper]')) continue;
    const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
    const shown = el.getClientRects().length > 0;  /* an element that is not rendered has no position */
    const v = { n: name(el), x: shown ? Math.round(r.left + scrollX) : null, y: shown ? Math.round(r.top + scrollY) : null, w: Math.round(r.width), h: Math.round(r.height) };
    v.s = style(cs);
    for (const ps of ['::before', '::after', '::marker', '::placeholder']) {  /* only pseudo-elements that exist */
      const pcs = getComputedStyle(el, ps);
      if ((ps === '::before' || ps === '::after') && pcs.content === 'none') continue;
      if (ps === '::marker' && cs.display !== 'list-item' && el.tagName !== 'SUMMARY') continue;
      if (ps === '::placeholder' && !/^(INPUT|TEXTAREA)$/.test(el.tagName)) continue;
      v[ps] = style(pcs) }
    out[path(el)] = v }
  return { height: document.documentElement.scrollHeight, count: Object.keys(out).length, props, styles, els: out } })()`
// Collected before any page script runs; init scripts are not subject to the page's CSP and add no element.
const CSP_COLLECTOR = `window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push({ directive: e.violatedDirective, blocked: e.blockedURI, line: e.lineNumber }))`

async function settle(page, mode) {
  // Charts mount when their figure comes into view (static/charts/main.js). Bring each one into view, then wait
  // until none is still loading, so that two runs see the same charts mounted.
  if (mode === 'nojs' || !(await page.locator('.ichart[data-chart]').count())) return page.waitForTimeout(500)
  await page.evaluate(async () => {
    const wait = (ms) => new Promise((r) => setTimeout(r, ms))
    const charts = () => [...document.querySelectorAll('.ichart[data-chart]')]
    for (const chart of charts()) {
      // A chart inside a closed panel never comes into view; it is left unmounted after 2 seconds.
      chart.parentElement.scrollIntoView({ block: 'center' })
      for (let i = 0; i < 20 && !chart.dataset.state; i++) await wait(100)
    }
    for (let i = 0; i < 240 && charts().some((c) => c.dataset.state === 'loading'); i++) await wait(250)
    scrollTo(0, 0)
  })
  await page.waitForTimeout(1500)
}

const CHART_STATES = `[...document.querySelectorAll('.ichart[data-chart]')].map((c) => c.dataset.chart + ':' + (c.dataset.state || 'not mounted'))`

mkdirSync(outDir, { recursive: true })
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const summary = {}
try {
  for (const name of names) {
    for (const [mode, width] of MODES) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, javaScriptEnabled: mode !== 'nojs' })
      await context.addInitScript(CSP_COLLECTOR)
      const page = await context.newPage()
      const consoleErrors = [], failed = []
      page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') consoleErrors.push(`${m.type()}: ${m.text()}`) })
      page.on('pageerror', (e) => consoleErrors.push('exception: ' + e.message))
      page.on('response', (r) => { if (r.status() >= 400) failed.push(`${r.status()} ${r.url().replace(BASE, '')}`) })
      page.on('requestfailed', (r) => failed.push(`failed ${r.url().replace(BASE, '')}`))
      if (mode === 'print') await page.emulateMedia({ media: 'print' })
      await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
      await settle(page, mode)
      if (mode === 'forced') {
        const cdp = await context.newCDPSession(page)
        await cdp.send('DOM.enable'); await cdp.send('CSS.enable')
        const { root } = await cdp.send('DOM.getDocument', { depth: -1 })
        const { nodeIds } = await cdp.send('DOM.querySelectorAll', { nodeId: root.nodeId, selector: FORCED })
        for (const nodeId of nodeIds) {
          await cdp.send('CSS.forcePseudoState', { nodeId, forcedPseudoClasses: ['hover', 'focus', 'focus-visible', 'active'] })
        }
        await page.waitForTimeout(300)
      }
      const snap = await page.evaluate(SNAP)
      const csp = mode === 'nojs' ? null : await page.evaluate(() => window.__csp)
      const charts = mode === 'nojs' ? [] : await page.evaluate(CHART_STATES)
      const file = `${name}__${mode}_${width}`
      writeFileSync(path.join(outDir, file + '.json'), JSON.stringify({ page: name, mode, width, ...snap, charts, csp, consoleErrors, failed }))
      if (SHOTS && mode === 'js') await page.screenshot({ path: path.join(outDir, file + '.jpg'), type: 'jpeg', quality: 70 })
      summary[file] = { elements: snap.count, height: snap.height, charts: charts.join(' '), csp: csp ? csp.length : null, consoleErrors: consoleErrors.length, failed: failed.length }
      console.log(file, JSON.stringify(summary[file]))
      await context.close()
    }
  }
} finally {
  await browser.close()
}
// With --only, earlier entries of the same folder are kept.
const indexFile = path.join(outDir, 'index.json')
const earlier = existsSync(indexFile) ? JSON.parse(readFileSync(indexFile, 'utf8')).files : {}
writeFileSync(indexFile, JSON.stringify({ made: new Date().toISOString(), chrome: CHROME, base: BASE,
  renderDir: path.resolve(renderDir), files: { ...earlier, ...summary } }, null, 1))
