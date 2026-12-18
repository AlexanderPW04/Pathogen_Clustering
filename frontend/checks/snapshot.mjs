// Computed-style snapshots of real pages in the installed Chrome (test tooling; never shipped).
// Usage: node checks/snapshot.mjs <render output folder> <snapshot folder> [--base URL] [--only a,b] [--shots]
//   Reads <render output folder>/pages/index.json for the page names; the pages must be served by serve.py
//   (default base http://127.0.0.1:5941). For every page: widths 1440 and 360, each with JavaScript on ("js"),
//   JavaScript off ("nojs") and print emulation with JavaScript on ("print"), plus "forced" at 1440 (JavaScript on,
//   hover, focus, focus-visible and active forced on every interactive element at once). Writes one JSON file per
//   page, mode and width (the full computed style of <html>, <body> and every element in it, that of its
//   ::before, ::after, ::marker and ::placeholder, its box and position to 1/100 px, keyed by its DOM path) plus
//   the console errors, CSP violations and failed requests seen while loading it, and index.json. Each file also
//   holds scrollWidth and clientWidth of the document; index.json lists their difference as "sideways" (above 0:
//   the page scrolls sideways at that width).
//     --widths 1440,1100,900,899,640,360   other window widths (the header control changes place at 900 px, the
//                                          page rules at 640 px); "forced" uses the first one
//   Compare only snapshots made by the same version of this file: <html> and the 1/100 px boxes were added in
//   the repair of build step 1, part 2 (before, a 36 px taller <html> and a move of half a pixel went unseen).
//   Options added in increment 1c, to prove that light and print do not depend on the appearance choice:
//     --modes print,nojs   only these modes
//     --scheme dark        the system setting the browser reports (default light)
//     --store dark         a saved appearance choice ("ugs.appearance"), put in place before the page's scripts run
//     --shots              a picture (JPEG, the window only) of each page with JavaScript on, and at the first width
//                          also with JavaScript off and in print
//     --full               with --shots: the pictures show the whole page, not only the window (build step 4)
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
const FULL = rest.includes('--full')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const onlyModes = option('--modes', '')
const WIDTHS = option('--widths', '1440,360').split(',').map(Number)
const MODES = [...['js', 'nojs', 'print'].flatMap((mode) => WIDTHS.map((width) => [mode, width])), ['forced', WIDTHS[0]]]
  .filter(([mode]) => !onlyModes || onlyModes.split(',').includes(mode))
const SCHEME = option('--scheme', 'light')
const STORED = option('--store', '')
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
  const out = {}; const px = (v) => Math.round(v * 100) / 100;
  for (const el of [document.documentElement, document.body, ...document.querySelectorAll('body *')]) { if (el.closest('script, style, .shell-mount, [data-radix-popper-content-wrapper]')) continue;
    const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
    const shown = el.getClientRects().length > 0;  /* an element that is not rendered has no position */
    const v = { n: name(el), x: shown ? px(r.left + scrollX) : null, y: shown ? px(r.top + scrollY) : null, w: px(r.width), h: px(r.height) };
    v.s = style(cs);
    for (const ps of ['::before', '::after', '::marker', '::placeholder']) {  /* only pseudo-elements that exist */
      const pcs = getComputedStyle(el, ps);
      if ((ps === '::before' || ps === '::after') && pcs.content === 'none') continue;
      if (ps === '::marker' && cs.display !== 'list-item' && el.tagName !== 'SUMMARY') continue;
      if (ps === '::placeholder' && !/^(INPUT|TEXTAREA)$/.test(el.tagName)) continue;
      v[ps] = style(pcs) }
    out[el === document.documentElement ? 'html' : path(el)] = v }
  /* scrollWidth above clientWidth means the page scrolls sideways (width: what the window shows) */
  const root = document.documentElement;
  return { height: root.scrollHeight, scrollWidth: root.scrollWidth, clientWidth: root.clientWidth, count: Object.keys(out).length, props, styles, els: out } })()`
// Collected before any page script runs; init scripts are not subject to the page's CSP and add no element.
const CSP_COLLECTOR = `window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push({ directive: e.violatedDirective, blocked: e.blockedURI, line: e.lineNumber }))`

async function settle(page, mode) {
  // Charts mount when their figure comes into view (frontend/src/charts/mount.ts). Bring each one into view, then wait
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
      const context = await browser.newContext({ viewport: { width, height: 900 }, javaScriptEnabled: mode !== 'nojs', colorScheme: SCHEME })
      await context.addInitScript(CSP_COLLECTOR)
      if (STORED) await context.addInitScript(`try { localStorage.setItem('ugs.appearance', ${JSON.stringify(STORED)}) } catch (e) {}`)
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
      // What the init script set on <html> (null when it did not run), so a run can show which theme it measured.
      const theme = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
      writeFileSync(path.join(outDir, file + '.json'), JSON.stringify({ page: name, mode, width, scheme: SCHEME, stored: STORED, theme, ...snap, charts, csp, consoleErrors, failed }))
      // Pictures: JavaScript on at every width; JavaScript off and print at the first width (build step 3).
      if (SHOTS && (mode === 'js' || (width === WIDTHS[0] && (mode === 'nojs' || mode === 'print')))) await page.screenshot({ path: path.join(outDir, file + '.jpg'), type: 'jpeg', quality: 70, fullPage: FULL })
      summary[file] = { elements: snap.count, height: snap.height, sideways: snap.scrollWidth - snap.clientWidth, theme, charts: charts.join(' '), csp: csp ? csp.length : null, consoleErrors: consoleErrors.length, failed: failed.length }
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
