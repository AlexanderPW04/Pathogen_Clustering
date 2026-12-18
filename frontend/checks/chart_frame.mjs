// The chart frame of increment 11 (DESIGN.md 5.2 and 5.5), by keyboard, in the installed Chrome (test tooling; never
// shipped): for every plot of every chart kind, the chart menu (Enter opens it on "Expand", the arrow keys move,
// Escape closes it and the focus is back on "Chart menu"); the zoom items of that menu (build step 5, rulings F28 item
// 2: in, in, out, reset give the ranges that the same clicks on Plotly's toolbar give, with the menu open and
// the focus on the item all along; the genome chart's From and To follow; after another scale was chosen a reset goes
// back to that scale's own range; a zoom made this way survives a change of theme; nothing is requested or stored);
// the expanded view (Enter on "Expand": a dialog with the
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

// How long a zoom takes to be drawn, also where the chart draws itself again from it (the genome chart).
const drawn = (page) => page.evaluate(() => new Promise((done) => setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(done)), 90)))
// The same view. An axis that Plotly fits to the data comes back a little different when the plot's size has changed
// since (its room is in pixels): ends may differ by half a percent of the range. Dates are compared as times.
const number = (value) => (typeof value === 'string' && Number.isNaN(Number(value)) ? Date.parse(`${value.replace(' ', 'T')}Z`) : Number(value))
const near = (a, b) => a.every((range, axis) => {
  const [from, to] = range.map(number), [from2, to2] = b[axis].map(number)
  return Math.max(Math.abs(from - from2), Math.abs(to - to2)) <= 0.005 * Math.abs(to - from)
})
const ZOOMS = [['in', 'Zoom in'], ['in', 'Zoom in'], ['out', 'Zoom out'], ['reset', 'Reset zoom']]
// A person presses the next key once the focus is on a row; so do these checks.
const onRow = (page, text) => page.waitForFunction((t) => document.activeElement.getAttribute('role') === 'menuitem'
  && document.activeElement.textContent === t, text, { timeout: 2000 }).catch(() => null)
const openMenu = async (page, menu) => {
  await menu.focus()
  await page.keyboard.press('Enter')
  await page.waitForSelector('[role="menu"]')
  await onRow(page, 'Expand')
}
const closeMenu = async (page) => {
  await page.keyboard.press('Escape')
  await page.waitForSelector('[role="menu"]', { state: 'detached' })
  await focusBack(page)
}
/** With the menu open: the arrow keys, row by row, to the item of these words, then Enter. */
const choose = async (page, words) => {
  const { rows, at } = await page.evaluate(() => {
    const items = [...document.querySelectorAll('[role="menuitem"]')]
    return { rows: items.map((item) => item.textContent), at: items.indexOf(document.activeElement) }
  })
  const to = rows.indexOf(words)
  for (let row = at; row !== to;) {
    await page.keyboard.press(to > row ? 'ArrowDown' : 'ArrowUp')
    row += to > row ? 1 : -1
    await onRow(page, rows[row])
  }
  await page.keyboard.press('Enter')
  await drawn(page)
}
const positions = (plot) => plot.evaluate((p) => [...p.closest('.ichart').querySelectorAll('input[type="number"]')].map((field) => field.value))

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
try {
  for (const scheme of SCHEMES) for (const width of WIDTHS) for (const name of PAGES) {
    const where = `${name} ${width} ${scheme}`
    const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: scheme, reducedMotion: 'reduce', acceptDownloads: true })
    const page = await context.newPage()
    const errors = [], requests = []
    page.on('request', (request) => { if (!/^(data|blob):/.test(request.url())) requests.push(`${request.method()} ${request.url()}`) })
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
      await onRow(page, 'Expand')
      const first = await focused(page)
      await page.keyboard.press('ArrowDown')
      await onRow(page, 'Zoom in')
      const second = await focused(page)
      await page.keyboard.press('Escape')
      await page.waitForSelector('[role="menu"]', { state: 'detached' })
      await focusBack(page)
      const back = await focused(page)
      check(`${label}: the menu opens with Enter on "Expand", holds the six items, the arrow moves, Escape gives the focus back`,
        same(items, ['Expand', 'Zoom in', 'Zoom out', 'Reset zoom', 'Download current chart (PNG)', 'Download current chart (SVG)']) && first.text === 'Expand' && first.role === 'menuitem'
          && second.text === 'Zoom in' && back.menuButton, { items, first, second, back })
      // the zoom: the same four steps with the mouse on Plotly's toolbar and by keyboard in the menu
      const atFirst = await liveRange(plot)
      const mouse = []
      for (const [val] of ZOOMS) {
        const button = plot.locator(`.modebar-btn[data-attr="zoom"][data-val="${val}"]`)
        await button.evaluate((b) => b.scrollIntoView({ block: 'center' }))
        await button.click()
        await drawn(page)
        mouse.push({ range: await liveRange(plot), fields: await positions(plot) })
      }
      const sent = requests.length
      const stored = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie]))
      const keys = [], places = []
      await openMenu(page, menu)
      for (const [, words] of ZOOMS) {
        await choose(page, words)
        keys.push({ range: await liveRange(plot), fields: await positions(plot) })
        const at = await focused(page)
        places.push(at.role === 'menuitem' && at.text === words)
      }
      await closeMenu(page)
      const backAgain = await focused(page)
      check(`${label}: Zoom in, in again, out and Reset zoom by keyboard give the toolbar's ranges; the menu stays open with the focus on the item; Escape gives the focus back; no request, nothing stored`,
        keys.every((step, i) => near(step.range, mouse[i].range) && same(step.fields, mouse[i].fields))
          && !near(keys[0].range, atFirst) && !near(keys[1].range, keys[0].range) && near(keys[3].range, atFirst)
          && places.every(Boolean) && backAgain.menuButton && requests.length === sent
          && stored === await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie])),
        { atFirst, mouse, keys, places, backAgain, requests: requests.slice(sent) })
      if (kind === 'genome_positions') {
        const round = (range) => [String(Math.max(1, Math.round(range[0]))), String(Math.round(range[1]))]
        check(`${label}: a zoom by keyboard writes From and To, a reset empties them`,
          same(keys[1].fields, round(keys[1].range[0])) && same(keys[3].fields, ['', '']), keys.map((k) => [k.range[0], k.fields]))
      }
      if (kind === 'depth_distribution') {
        const scale = page.locator('.ichart[data-chart="depth_distribution"] select', { has: page.locator('option[value="linear"]') })
        await scale.selectOption('linear')
        await drawn(page)
        const linear = await liveRange(plot)
        await openMenu(page, menu)
        await choose(page, 'Zoom in')
        const zoomed = await liveRange(plot)
        await choose(page, 'Reset zoom')
        const reset = await liveRange(plot)
        await closeMenu(page)
        check(`${label}: on the linear scale Reset zoom goes back to the linear range`, linear[0][0] === 0 && !near(zoomed, linear) && near(reset, linear), { linear, zoomed, reset })
        await scale.selectOption('log')
        await drawn(page)
      }
      // the expanded view by keyboard
      const before = await liveRange(plot)
      const inlineWidth = await plot.evaluate((p) => p.clientWidth)
      await menu.focus()
      await page.keyboard.press('Enter')
      await page.waitForSelector('[role="menu"]')
      await onRow(page, 'Expand')
      await page.keyboard.press('Enter')
      await page.waitForSelector('[role="dialog"] .ichart-plot.expanded .main-svg', { timeout: 10000 })
      await page.waitForTimeout(300)
      const inDialog = await focused(page)
      const expanded = page.locator('[role="dialog"] .js-plotly-plot')
      const dialog = await page.locator('[role="dialog"]').evaluate((d) => {
        const r = d.getBoundingClientRect()
        return { title: d.querySelector('h2')?.textContent, modal: d.getAttribute('aria-modal'), w: Math.round(r.width), h: Math.round(r.height), left: Math.round(r.left), top: Math.round(r.top) }
      })
      const expandedWidth = await expanded.evaluate((p) => p.clientWidth)
      const opened = await liveRange(expanded)
      await page.screenshot({ path: path.join(outDir, `${name}_${width}_${scheme}_${index}_${kind}.jpg`), type: 'jpeg', quality: 60 })
      check(`${label}: Expand opens the dialog with the focus inside, the chart's title, a plot as wide as the box allows, at the chart's view`,
        inDialog.inDialog && dialog.title && dialog.modal === 'true' && expandedWidth >= Math.min(inlineWidth, width - 40) && same(opened, before)
          && (width <= 640 ? dialog.w === width : dialog.w === Math.round(Math.min(width * 0.96, 1400))),
        { inDialog, dialog, inlineWidth, expandedWidth, before, opened })
      await page.keyboard.press('Escape')
      await page.waitForSelector('[role="dialog"]', { state: 'detached' })
      await focusBack(page)
      const after = await focused(page)
      check(`${label}: Escape closes the dialog; the focus is back on "Chart menu"; the chart's own view is unchanged`,
        after.menuButton && same(await liveRange(plot), before), { after })
    }
    // A zoom made by keyboard stays when the theme changes (here the system's setting: nothing is saved).
    const all = page.locator('.ichart[data-state="ready"] .ichart-plot')
    const views = async () => { const list = []; for (let i = 0; i < count; i++) list.push(await liveRange(all.nth(i))); return list }
    const unzoomed = await views()
    for (let index = 0; index < count; index++) { await openMenu(page, menus.nth(index)); await choose(page, 'Zoom in'); await closeMenu(page) }
    const zoomedIn = await views()
    const mark = requests.length
    await page.emulateMedia({ colorScheme: scheme === 'dark' ? 'light' : 'dark' })
    await page.waitForFunction((t) => document.documentElement.getAttribute('data-theme') === t, scheme === 'dark' ? 'light' : 'dark')
    await page.waitForTimeout(500)
    check(`${where}: every plot's keyboard zoom is kept through a change of theme; no request`,
      zoomedIn.every((view, i) => !near(view, unzoomed[i])) && same(await views(), zoomedIn) && requests.length === mark, { unzoomed, zoomedIn, after: await views(), requests: requests.slice(mark) })
    await page.emulateMedia({ colorScheme: scheme })
    await page.waitForTimeout(300)
    for (let index = 0; index < count; index++) { await openMenu(page, menus.nth(index)); await choose(page, 'Reset zoom'); await closeMenu(page) }
    const back = await views()
    check(`${where}: after the theme changed twice, Reset zoom still goes back to the first view of every plot`, back.every((view, i) => near(view, unzoomed[i])), { unzoomed, back })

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
