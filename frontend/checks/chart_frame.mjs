// The chart frame of increment 11 (DESIGN.md 5.2 and 5.5), by keyboard, in the installed Chrome (test tooling; never
// shipped): for every plot of every chart kind, the chart menu (Enter opens it on "Expand", the arrow keys move,
// Escape closes it and the focus is back on "Chart menu"); the expanded view (Enter on "Expand": a dialog with the
// focus inside, a second plot drawn wider than the chart, at the view the chart shows; Escape closes it, the focus is
// back on "Chart menu" and the chart's own view is unchanged); and the data table (opened from the keyboard, a column
// sorted ascending, descending and back by Enter on its name, with aria-sort; a missing value "—" last both ways; the
// CSV the same bytes before and after the sort). No form in a chart, every button type="button". The layout of every
// drawn plot: no legend entry lies under Plotly's mode bar, and every axis title lies inside its plot element (none
// cut off at the edge on a narrow screen).
// Usage: node checks/chart_frame.mjs <output folder> [--base URL] [--pages results_combined,study_results]
//        [--widths 1440,1100,900,768,640,360] [--schemes light,dark]
//   The pages must be served by serve.py (default base http://127.0.0.1:5941). Writes report.json and one picture of
//   each open dialog; prints one line per check; exit code 1 when a check fails.
import { chromium } from 'playwright-core'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const PAGES = option('--pages', 'results_combined,study_results').split(',')
const WIDTHS = option('--widths', '1440,1100,900,768,640,360').split(',').map(Number)
const SCHEMES = option('--schemes', 'light,dark').split(',')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
mkdirSync(outDir, { recursive: true })

const results = []
const check = (name, ok, facts) => {
  results.push({ name, ok, facts })
  if (!ok) console.log(`FAIL ${name}  ${JSON.stringify(facts).slice(0, 500)}`)
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
const focused = (page) => page.evaluate(() => {
  const e = document.activeElement
  return { text: (e.textContent || '').trim().slice(0, 60), role: e.getAttribute('role'), inDialog: !!e.closest('[role="dialog"]'), menuButton: e.classList.contains('ichart-menu') }
})
// The focus moves back a moment after a menu or a dialog has gone: wait for it (at most 2 seconds), then read it.
const focusBack = (page) => page.waitForFunction(() => document.activeElement.classList.contains('ichart-menu'), null, { timeout: 2000 }).catch(() => null)
const liveRange = (plot) => plot.evaluate((p) => [p._fullLayout.xaxis.range, p._fullLayout.yaxis.range]
  .map((r) => r.map((v) => (typeof v === 'number' ? Math.round(v * 1e6) / 1e6 : v))))

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
try {
  for (const scheme of SCHEMES) for (const width of WIDTHS) for (const name of PAGES) {
    const where = `${name} ${width} ${scheme}`
    const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: scheme, reducedMotion: 'reduce', acceptDownloads: true })
    const page = await context.newPage()
    const errors = []
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
    page.on('pageerror', (e) => errors.push(String(e)))
    await page.addInitScript(() => { window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`)) })
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    await page.evaluate(async () => {
      document.documentElement.style.scrollBehavior = 'auto'
      for (const c of document.querySelectorAll('.ichart[data-chart]')) {
        c.parentElement.scrollIntoView({ block: 'center' })
        for (let i = 0; i < 80 && (!c.dataset.state || c.dataset.state === 'loading'); i++) await new Promise((r) => setTimeout(r, 100))
      }
    })
    const forms = await page.evaluate(() => ({ forms: document.querySelectorAll('.ichart form').length,
      untyped: [...document.querySelectorAll('.ichart button')].filter((b) => b.getAttribute('type') !== 'button').length }))
    check(`${where}: no form in a chart, every button type="button"`, forms.forms === 0 && forms.untyped === 0, forms)
    const layout = await page.evaluate(() => [...document.querySelectorAll('.ichart[data-state="ready"] .js-plotly-plot')].map((plot) => {
      const box = (element) => element.getBoundingClientRect()
      const meets = (a, b) => !(a.right <= b.left || a.left >= b.right || a.bottom <= b.top || a.top >= b.bottom)
      const bar = plot.querySelector('.modebar')
      const under = bar ? [...plot.querySelectorAll('.legend .traces')].filter((item) => meets(box(item), box(bar))).map((item) => item.textContent) : []
      const edge = box(plot)
      const cut = [...plot.querySelectorAll('.g-xtitle text, .g-ytitle text, .g-x2title text, .g-y2title text')].filter((title) => {
        const b = box(title)
        return b.width && (b.left < edge.left - 0.5 || b.right > edge.right + 0.5 || b.top < edge.top - 0.5 || b.bottom > edge.bottom + 0.5)
      }).map((title) => title.textContent)
      return { chart: plot.closest('.ichart').dataset.chart, under, cut }
    }))
    check(`${where}: no legend entry under the mode bar, no axis title cut at the plot's edge`,
      layout.length > 0 && layout.every((plot) => !plot.under.length && !plot.cut.length), layout.filter((plot) => plot.under.length || plot.cut.length))
    const menus = page.locator('.ichart[data-state="ready"] button.ichart-menu')
    const count = await menus.count()
    check(`${where}: one "Chart menu" per plot of every drawn chart`, count > 0 && count === await page.locator('.ichart[data-state="ready"] .ichart-plot').count(), { count })
    for (let index = 0; index < count; index++) {
      const menu = menus.nth(index)
      const kind = await menu.evaluate((b) => b.closest('.ichart').dataset.chart)
      const plot = page.locator('.ichart[data-state="ready"] .ichart-plot').nth(index)  // one plot per menu, in the same order
      const label = `${where} ${kind} #${index}`
      // the menu by keyboard
      await menu.focus()
      await page.keyboard.press('Enter')
      await page.waitForSelector('[role="menu"]')
      const items = await page.locator('[role="menu"] [role="menuitem"]').allTextContents()
      // a person presses the next key once the focus is on a row; so does this check
      const onRow = (text) => page.waitForFunction((t) => document.activeElement.getAttribute('role') === 'menuitem'
        && document.activeElement.textContent === t, text, { timeout: 2000 }).catch(() => null)
      await onRow('Expand')
      const first = await focused(page)
      await page.keyboard.press('ArrowDown')
      await onRow('Download current chart (PNG)')
      const second = await focused(page)
      await page.keyboard.press('Escape')
      await page.waitForSelector('[role="menu"]', { state: 'detached' })
      await focusBack(page)
      const back = await focused(page)
      check(`${label}: the menu opens with Enter on "Expand", holds the three items, the arrow moves, Escape gives the focus back`,
        same(items, ['Expand', 'Download current chart (PNG)', 'Download current chart (SVG)']) && first.text === 'Expand' && first.role === 'menuitem'
          && second.text === 'Download current chart (PNG)' && back.menuButton, { items, first, second, back })
      // the expanded view by keyboard
      const before = await liveRange(plot)
      const inlineWidth = await plot.evaluate((p) => p.clientWidth)
      await menu.focus()
      await page.keyboard.press('Enter')
      await page.waitForSelector('[role="menu"]')
      await onRow('Expand')
      await page.keyboard.press('Enter')
      await page.waitForSelector('[role="dialog"] .ichart-plot.expanded .main-svg', { timeout: 10000 })
      await page.waitForTimeout(300)
      const inDialog = await focused(page)
      const expanded = page.locator('[role="dialog"] .js-plotly-plot')
      const dialog = await page.locator('[role="dialog"]').evaluate((d) => {
        const r = d.getBoundingClientRect()
        return { title: d.querySelector('h2')?.textContent, w: Math.round(r.width), h: Math.round(r.height), left: Math.round(r.left), top: Math.round(r.top) }
      })
      const expandedWidth = await expanded.evaluate((p) => p.clientWidth)
      const opened = await liveRange(expanded)
      await page.screenshot({ path: path.join(outDir, `${name}_${width}_${scheme}_${index}_${kind}.jpg`), type: 'jpeg', quality: 60 })
      check(`${label}: Expand opens the dialog with the focus inside, the chart's title, a plot as wide as the box allows, at the chart's view`,
        inDialog.inDialog && dialog.title && expandedWidth >= Math.min(inlineWidth, width - 40) && same(opened, before)
          && (width <= 640 ? dialog.w === width : dialog.w === Math.round(Math.min(width * 0.96, 1400))),
        { inDialog, dialog, inlineWidth, expandedWidth, before, opened })
      await page.keyboard.press('Escape')
      await page.waitForSelector('[role="dialog"]', { state: 'detached' })
      await focusBack(page)
      const after = await focused(page)
      check(`${label}: Escape closes the dialog; the focus is back on "Chart menu"; the chart's own view is unchanged`,
        after.menuButton && same(await liveRange(plot), before), { after })
    }
    // The data tables: sorted from the keyboard; the CSV does not follow the sort.
    const frames = page.locator('.ichart[data-state="ready"] details.more')
    for (let index = 0; index < await frames.count(); index++) {
      const details = frames.nth(index)
      const kind = await details.evaluate((d) => d.closest('.ichart').dataset.chart)
      const label = `${where} ${kind} table #${index}`
      const csvButton = details.locator('xpath=preceding-sibling::div[contains(@class,"ichart-actions")][1]//button')
      const csv = async () => {
        await csvButton.evaluate((b) => b.scrollIntoView({ block: 'center' }))
        const [file] = await Promise.all([page.waitForEvent('download'), csvButton.click()])
        const saved = path.join(outDir, `csv_${Date.now()}.csv`)
        await file.saveAs(saved)
        return readFileSync(saved, 'utf8')
      }
      const csvBefore = await csv()
      await details.locator('summary').focus()
      await page.keyboard.press('Enter')
      await details.locator('table').waitFor()
      const columns = await details.evaluate((d) => [...d.querySelectorAll('thead th')].map((th, i) =>
        ({ i, rows: d.querySelectorAll('tbody tr').length, missing: [...d.querySelectorAll('tbody tr')].filter((tr) => tr.cells[i].textContent === '—').length })))
      // a column with some values missing and some known, where "missing last" means something; else one with any
      const column = (columns.find((c) => c.missing > 0 && c.missing < c.rows) || columns.find((c) => c.missing > 0) || columns[0]).i
      const read = () => details.evaluate((d, i) => ({ sort: [...d.querySelectorAll('thead th')].map((th) => th.getAttribute('aria-sort')),
        cells: [...d.querySelectorAll('tbody tr')].map((tr) => tr.cells[i].textContent), sentence: d.querySelector('p.help').textContent }), column)
      const unsorted = await read()
      const button = details.locator('thead th').nth(column).locator('button')
      await button.focus()
      const states = []
      for (let press = 0; press < 3; press++) { await page.keyboard.press('Enter'); states.push(await read()) }
      const missingLast = (cells) => { const at = cells.indexOf('—'); return at < 0 || cells.slice(at).every((c) => c === '—') }
      const sortedSet = (cells) => [...cells].sort().join('\n')
      check(`${label}: Enter on a column name sorts ascending, descending, then back to the chart's order (aria-sort); "—" last both ways; the same rows and sentence`,
        states[0].sort[column] === 'ascending' && states[1].sort[column] === 'descending' && states[2].sort.every((s) => s === null)
          && missingLast(states[0].cells) && missingLast(states[1].cells) && same(states[2].cells, unsorted.cells)
          && states.every((s) => sortedSet(s.cells) === sortedSet(unsorted.cells) && s.sentence === unsorted.sentence),

        { column, missing: columns[column].missing, rows: columns[column].rows, sorts: states.map((s) => s.sort[column]), first: states.map((s) => s.cells.slice(0, 3)) })
      await page.keyboard.press('Enter')  // ascending again, then the CSV
      check(`${label}: the CSV is the same bytes after the table was sorted`, (await csv()) === csvBefore, {})
      await details.evaluate((d) => { d.open = false })
    }
    const csp = await page.evaluate(() => window.__csp)
    check(`${where}: no Content-Security-Policy violation, no console error`, csp.length === 0 && errors.length === 0, { csp, errors })
    await context.close()
  }
} finally {
  await browser.close()
}
writeFileSync(path.join(outDir, 'report.json'), JSON.stringify(results, null, 1))
const failed = results.filter((r) => !r.ok).length
console.log(`${results.length} checks, ${failed} failed`)
process.exitCode = failed ? 1 : 0
