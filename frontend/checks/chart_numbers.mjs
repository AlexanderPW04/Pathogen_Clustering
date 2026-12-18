// What the interactive results charts show, as numbers and words, before and after a change (test tooling; never
// shipped). Build step 4 moves the seven browser charts to a new engine; this check proves that every number,
// word, control, link between charts and CSV stays the same (RULINGS F26).
//
// Record:  node checks/chart_numbers.mjs <render output folder> <out folder> [--base URL] [--only a,b]
//                [--width 1440] [--scheme light] [--steps all|initial] [--no-blocked] [--jobs 1]
//   --jobs 3 opens three pages at a time (about 3.5 minutes for the 8 results pages; the same numbers as --jobs 1)
//   The pages must be served by serve.py (default base http://127.0.0.1:5941). Every rendered page with an
//   interactive chart (.ichart[data-chart]) is opened in the installed Chrome, once per step below, each time in
//   a fresh window: all charts are brought into view and drawn ("settled"), the step acts on one chart like a
//   person would (a filter, a selection), the charts settle again, and then every chart of the page is read:
//     state      data-state, whether the static PNG beside it shows, the PNG link's words, the failure sentence
//     plots      every Plotly chart in it: the traces as Plotly holds them (type, name, x, y, base, width, error
//                bars, text, hovertext, customdata, marker, line ...), the layout (axis titles, ticks set by the
//                chart, ranges, shapes, annotations ...), what Plotly worked out itself (autorange ranges) and
//                every text drawn in the SVG (tick labels, titles, legend, annotations), the empty overlay
//     dom        every text outside the plot (scope sentences, notes, model summary, selection panel), every
//                control with its label, value and options, every dl list, the scroll regions, the data table
//                (opened, read, closed) and the CSV that "Download displayed data (CSV)" downloads
//   Steps: initial (also "Download current chart (PNG/SVG)": the file names; since build step 4 these are items of
//   each plot's chart menu), one filter or control change per
//   chart, an empty state, and the linked selections between charts (a sample found in the sampling timeline or
//   the PCoA, a point clicked, a mutation found in the changes over time or the genome, "Show its frequencies
//   over time"). Steps whose chart is not on a page are skipped. Then (unless --no-blocked) two failure cases:
//   the Plotly file blocked, and the chart files blocked: every chart must end "failed" with its PNG shown.
//   Writes <out>/<page>/<step>.json, the downloaded files under <out>/<page>/files/, and <out>/index.json (chart
//   states, Content-Security-Policy violations, console errors, failed requests, window.ichartTimings).
//
// Compare: node checks/chart_numbers.mjs compare <before out> <after out> [--allow theme,style,computed]
//                [--max 60] [--every file.jsonl] [--only a,b]     (--only: these pages only, on both sides)
//   Lists every difference with its path, the value before and after, and its kind:
//     data       a number, date, name, bin, error bar, hover text, customdata, symbol, CSV, state: may NEVER change
//     python     a colour that Python fixes (meta.categorical, other_gray, category_colors, base_colors, the width
//                and PCoA scales): may never change (RULINGS F4)
//     words      a text or control outside the plot, an axis title, legend or annotation text: may change only by
//                the new words the builders list (chart menu, data table, loading line, "not available")
//     theme      a colour of the chart's own roles (ink, muted, grid, paper, hover, selection ...): increment 10
//     style      sizes, widths, opacity, fonts, margins, legend place, height: increment 10 (anatomy)
//     computed   what Plotly works out itself (autorange ranges, tick labels it chose): follows anatomy changes
//   Exit code 1 when a difference of a kind not named in --allow is found (default: any difference).
import { chromium } from 'playwright-core'
import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const args = process.argv.slice(2)
const option = (list, name, fallback) => { const i = list.indexOf(name); return i < 0 ? fallback : list[i + 1] }
if (args[0] === 'compare') process.exit(compare(args[1], args[2], args.slice(3)))

const [renderDir, outDir, ...rest] = args
const BASE = option(rest, '--base', 'http://127.0.0.1:5941')
const ONLY = option(rest, '--only', '')
const WIDTH = Number(option(rest, '--width', '1440'))
const SCHEME = option(rest, '--scheme', 'light')
const ALL_STEPS = option(rest, '--steps', 'all') === 'all'
const BLOCKED = !rest.includes('--no-blocked')
const JOBS = Number(option(rest, '--jobs', '1'))
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const pageIndex = JSON.parse(readFileSync(path.join(renderDir, 'pages', 'index.json'), 'utf8'))
const chartsOf = (name) => [...readFileSync(path.join(renderDir, 'pages', name + '.html'), 'utf8')
  .matchAll(/data-chart="([a-z_]+)"/g)].map((m) => m[1])
const names = Object.keys(pageIndex).filter((n) => !n.startsWith('_') && (!ONLY || ONLY.split(',').includes(n)) && chartsOf(n).length)
const CSV_BUTTON = 'Download displayed data (CSV)'

// Colours Python fixes (RULINGS F4): read from the chart files the page uses, plus the two scales in the scripts.
function fixedColours(name) {
  const html = readFileSync(path.join(renderDir, 'pages', name + '.html'), 'utf8')
  const colours = new Set(['#0d366b', '#3987e5', '#cde2fb'])  // vaf_depth WIDTH_COLORS, the PCoA colour scale
  for (const id of new Set([...html.matchAll(/data-results="([^"]+)"/g)].map((m) => m[1]))) {
    const folder = path.join(renderDir, 'chartdata', id)
    const read = (file) => (existsSync(path.join(folder, file)) ? JSON.parse(readFileSync(path.join(folder, file), 'utf8')) : {})
    const meta = read('meta.json')
    for (const c of [...(meta.categorical || []), meta.other_gray].filter(Boolean)) colours.add(c)
    for (const c of Object.values(read('longitudinal.json').category_colors || {})) colours.add(c)
    for (const c of Object.values(read('genome_positions.json').base_colors || {})) colours.add(c)
  }
  return [...colours].map((c) => c.toLowerCase()).sort()
}

// ------------------------------------------------------------------------------------------------------------------
// Reading a page (runs in the page)
// ------------------------------------------------------------------------------------------------------------------
async function capturePage() {
  const clean = (value, depth = 0) => {
    if (value === undefined) return '(undefined)'
    if (value === null || typeof value === 'string' || typeof value === 'boolean') return value
    if (typeof value === 'number') return Number.isFinite(value) ? value : String(value)  // NaN stays "NaN", not null
    if (typeof value !== 'object' || depth > 12) return String(value)
    if (ArrayBuffer.isView(value)) return Array.from(value, (v) => clean(v))
    if (Array.isArray(value)) return value.map((v) => clean(v, depth + 1))
    const out = {}
    for (const key of Object.keys(value).sort()) {  // Plotly's own private keys and the random trace ids are left out
      if (key.startsWith('_') || key === 'uid' || value[key] === undefined || typeof value[key] === 'function') continue
      out[key] = clean(value[key], depth + 1)
    }
    return out
  }
  const text = (node) => (node ? node.textContent.replace(/\s+/g, ' ').trim() : null)
  const shown = (el) => !!el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden'
  const inPlot = (node) => !!(node.nodeType === 1 ? node : node.parentElement).closest('.plot-container')
  const masked = (href) => (href || '').replace(/(\/results\/)[A-Za-z0-9_-]{8,}/, '$1<id>').replace(/^data:([^,;]+)[^,]*,.*/, 'data:$1,...')
  const result = {}
  for (const container of document.querySelectorAll('.ichart[data-chart]')) {
    const name = container.dataset.chart
    const figure = container.parentElement
    const staticFigure = figure.querySelector(':scope > .static-figure')
    const png = figure.querySelector(':scope > figcaption a.static-png')
    const labelOf = (el) => {
      if (el.getAttribute('aria-label')) return el.getAttribute('aria-label')
      if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) return text(l) }
      const wrap = el.closest('label'); if (wrap) return text(wrap)
      const field = el.closest('.ichart-field'); if (field && field.firstElementChild) return text(field.firstElementChild)
      return ''
    }
    const plots = [...container.querySelectorAll('.js-plotly-plot')].map((gd) => {
      const box = gd.closest('.ichart-plot') || gd
      const described = (box.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean)
        .map((id) => { const t = document.getElementById(id); return t ? `${t.className}: ${text(t)}` : 'MISSING' })
      const full = gd._fullLayout || {}
      const computed = {}
      for (const key of Object.keys(full).filter((k) => /^[xy]axis\d*$/.test(k)).sort()) {
        computed[key] = clean({ autorange: full[key].autorange, range: full[key].range, type: full[key].type })
      }
      const drawn = [...gd.querySelectorAll('svg text')].filter((t) => text(t))
        .map((t) => `${(t.getAttribute('class') || t.parentElement.getAttribute('class') || 'text').replace(/cb[0-9a-f]{6}/g, 'cb')}: ${text(t)}`)  // the colour bar's random id
      // Tick labels (Plotly picks them for the size) apart from the other words, so a tick more or less does not
      // shift the titles, legend entries and annotations in the comparison.
      const svgText = { ticks: drawn.filter((t) => /^[^:]*tick/.test(t)), words: drawn.filter((t) => !/^[^:]*tick/.test(t)) }
      const empty = box.querySelector('.ichart-empty')
      return { role: box.getAttribute('role'), label: box.getAttribute('aria-label'), describedBy: described,
               data: clean(gd.data || []), layout: clean(gd.layout || {}), computed, svgText,
               empty: empty ? { text: text(empty), buttons: [...empty.querySelectorAll('button')].map(text), shown: shown(empty) } : null }
    })
    const texts = []
    const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT)
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (inPlot(node) || node.parentElement.closest('option, script, style')) continue
      const t = node.nodeValue.replace(/\s+/g, ' ').trim()
      if (t) texts.push((shown(node.parentElement) ? '' : '(hidden) ') + t)
    }
    const controls = [...container.querySelectorAll('input, select, textarea, button')].filter((el) => !inPlot(el)).map((el) => {
      const c = { tag: el.tagName.toLowerCase(), type: el.getAttribute('type') || '', label: labelOf(el), shown: shown(el) }
      if (el.tagName === 'BUTTON') c.text = text(el)
      if (el.tagName === 'SELECT') { c.value = el.value; c.options = [...el.options].map((o) => `${o.value}=${text(o)}`) }
      else if (el.type === 'checkbox' || el.type === 'radio') c.checked = el.checked
      else if (el.tagName !== 'BUTTON') c.value = el.value
      for (const attr of ['placeholder', 'min', 'max', 'step']) if (el.hasAttribute(attr)) c[attr] = el.getAttribute(attr)
      if (el.disabled) c.disabled = true
      if (el.list) c.list = [...el.list.options].map((o) => o.value)
      return c
    })
    const lists = [...container.querySelectorAll('dl')].filter((dl) => !inPlot(dl)).map((dl) =>
      [...dl.querySelectorAll('dt')].map((dt) => `${text(dt)}: ${text(dt.nextElementSibling)}`))
    const scopes = [...container.querySelectorAll('.ichart-scope')].map((p) => ({ text: text(p), partial: p.classList.contains('partial') }))
    const regions = [...container.querySelectorAll('[role="region"]')].map((r) =>
      ({ className: r.className, label: r.getAttribute('aria-label'), tabindex: r.getAttribute('tabindex') }))
    // The data tables: opened, read and closed again (opening one fills it).
    const tables = []
    for (const details of [...container.querySelectorAll('details')].filter((d) => /^Data table/.test(text(d.querySelector('summary')) || ''))) {
      const wasOpen = details.open
      details.open = true
      await new Promise((r) => setTimeout(r, 250))
      const table = details.querySelector('table')
      tables.push({ sentence: [...details.querySelectorAll('p')].map(text),
                    rows: table ? [...table.rows].map((row) => [...row.cells].map((cell) => cell.textContent)) : null })
      details.open = wasOpen
    }
    result[name] = {
      state: container.dataset.state || 'not mounted', hidden: container.hidden,
      figure: { staticShown: shown(staticFigure), imageShown: shown(staticFigure && staticFigure.querySelector('img')),
                imageLoaded: !!(staticFigure && staticFigure.querySelector('img') && staticFigure.querySelector('img').naturalWidth > 0),
                pngLink: png ? `${text(png)} -> ${masked(png.getAttribute('href'))}` : null },
      plots, dom: { texts, controls, lists, scopes, regions, tables },
    }
  }
  return result
}

// ------------------------------------------------------------------------------------------------------------------
// Acting on a chart like a person
// ------------------------------------------------------------------------------------------------------------------
const box = (page, chart) => page.locator(`.ichart[data-chart="${chart}"]`)
const exact = (words) => new RegExp(`^\\s*${words.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*$`)
const field = (page, chart, label) => box(page, chart).locator('.ichart-field').filter({ has: page.locator('label, span', { hasText: exact(label) }) }).first()
async function choose(page, chart, label, pick) {  // a select: pick(options) returns the value to choose
  const select = field(page, chart, label).locator('select')
  const options = await select.evaluate((s) => [...s.options].map((o) => o.value))
  await select.selectOption(pick(options))
}
async function typeNumber(page, chart, label, value) {
  const input = field(page, chart, label).locator('input')
  await input.fill(String(value))
  await input.press('Tab')  // the change event, as when a person leaves the field
}
async function search(page, chart, label, pick) {  // a search box over a list: pick(list values) returns the words to find
  const input = field(page, chart, label).locator('input')
  const list = await input.evaluate((i) => (i.list ? [...i.list.options].map((o) => o.value) : []))
  const words = pick(list)
  if (words === undefined) throw new Error(`nothing to find in "${label}" of ${chart}`)
  await input.fill(words)
  await input.press('Enter')
  // Leaving the box fires its "change" event, which picks the item a second time and draws the selection panel
  // again; done here, so that a later click on a button in that panel is not lost (it would be, in today's code,
  // if the box still had the focus: the panel is replaced between the press and the release of the mouse).
  await input.evaluate((i) => i.blur())
  return words
}
const listOf = (page, chart, label) => field(page, chart, label).locator('input').evaluate((i) => (i.list ? [...i.list.options].map((o) => o.value) : []))
async function picker(page, chart, summaryWords, what) {  // the "Sites" checklist: open it, then a checkbox or a button
  const details = box(page, chart).locator('details.ichart-picker').filter({ has: page.locator('summary', { hasText: new RegExp(`^${summaryWords}`) }) }).first()
  await details.locator('summary').click()
  if (what === 'first') await details.locator('.picker-items input[type="checkbox"]').first().click()
  else await details.getByRole('button', { name: what, exact: true }).click()
}
const button = (page, chart, words) => box(page, chart).getByRole('button', { name: words, exact: true }).first()
async function clickPoint(page, chart, trace = 0, point = 0) {  // a real mouse click on a drawn point
  const at = await box(page, chart).locator('.js-plotly-plot').first().evaluate((gd, [t, p]) => {
    const dot = gd.querySelectorAll('.scatterlayer .trace')[t]?.querySelectorAll('.points path')[p]
    if (!dot) return null
    dot.scrollIntoView({ block: 'center' })
    const r = dot.getBoundingClientRect()
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 }
  }, [trace, point])
  if (!at) throw new Error(`no point ${trace}/${point} in ${chart}`)
  await page.mouse.move(at.x, at.y)
  await page.waitForTimeout(200)
  await page.mouse.click(at.x, at.y)
}
const annotationNumber = (page, chart) => box(page, chart).locator('.js-plotly-plot').first()
  .evaluate((gd) => parseInt(String(gd.layout.annotations?.[0]?.text || ''), 10))
// Samples that the sampling timeline, the PCoA and the depth chart all know, in the PCoA's order.
// Without a drawn PCoA (the saved study today): the samples of the timeline that the depth chart knows.
async function sharedSamples(page) {
  const pcoaDrawn = await box(page, 'pcoa').evaluate((c) => c.dataset.state === 'ready').catch(() => false)
  const [sampling, depth] = await Promise.all([listOf(page, 'sampling_timeline', 'Find sample'), listOf(page, 'vaf_depth', 'Highlight sample')])
  const pcoa = pcoaDrawn ? await listOf(page, 'pcoa', 'Find sample') : sampling
  return pcoa.filter((id) => sampling.includes(id) && depth.includes(id))
}

const STEPS = [
  // [name, charts it needs drawn, what a person does]
  ['initial', [], async () => {}],
  ['depth_distribution.linear_scale', ['depth_distribution'], (p) => choose(p, 'depth_distribution', 'Scale', () => 'linear')],
  ['depth_distribution.depth_from', ['depth_distribution'], async (p) => typeNumber(p, 'depth_distribution', 'Depth from', await annotationNumber(p, 'depth_distribution'))],
  ['depth_distribution.positions', ['depth_distribution'], async (p) => {
    if (!(await field(p, 'depth_distribution', 'Data').count())) return 'skip'
    await choose(p, 'depth_distribution', 'Data', (o) => o[1])
  }],
  ['sampling_timeline.first_site_off', ['sampling_timeline'], (p) => picker(p, 'sampling_timeline', 'Sites', 'first')],
  ['sampling_timeline.no_site', ['sampling_timeline'], (p) => picker(p, 'sampling_timeline', 'Sites', 'None')],
  ['sampling_timeline.find_sample', ['sampling_timeline'], (p) => search(p, 'sampling_timeline', 'Find sample', (l) => l[0])],
  ['sampling_timeline.click_point', ['sampling_timeline'], (p) => clickPoint(p, 'sampling_timeline')],
  ['pcoa.colour_by_date', ['pcoa'], (p) => choose(p, 'pcoa', 'Color by', () => 'date')],
  ['pcoa.third_axis', ['pcoa'], async (p) => {
    const count = await field(p, 'pcoa', 'X axis').locator('option').count()
    if (count < 3) return 'skip'
    await choose(p, 'pcoa', 'X axis', (o) => o[2])
  }],
  ['vaf_depth.frequency_view', ['vaf_depth'], (p) => choose(p, 'vaf_depth', 'View', () => 'vaf')],
  ['vaf_depth.depth_from', ['vaf_depth'], async (p) => typeNumber(p, 'vaf_depth', 'Depth from', await annotationNumber(p, 'vaf_depth'))],
  ['vaf_depth.click_point', ['vaf_depth'], (p) => clickPoint(p, 'vaf_depth')],
  ['genome_positions.first_base_off', ['genome_positions'], (p) => box(p, 'genome_positions').locator('.ichart-checks input[type="checkbox"]').first().click()],
  ['genome_positions.first_region', ['genome_positions'], async (p) => {
    if ((await field(p, 'genome_positions', 'Region').locator('option').count()) < 2) return 'skip'
    await choose(p, 'genome_positions', 'Region', (o) => o[1])
  }],
  ['vaf_series.add_mutation', ['vaf_series'], (p) => search(p, 'vaf_series', 'Add mutation', (l) => l[1] ?? l[0])],
  ['vaf_series.uncertainty_off', ['vaf_series'], (p) => box(p, 'vaf_series').locator('label.ichart-check', { hasText: 'Show uncertainty' }).locator('input').click()],
  ['longitudinal.sort_by_change', ['longitudinal'], (p) => choose(p, 'longitudinal', 'Sort by', () => 'change')],
  ['longitudinal.first_site_off', ['longitudinal'], (p) => picker(p, 'longitudinal', 'Sites', 'first')],
  ['longitudinal.search_nothing', ['longitudinal'], async (p) => {
    const input = box(p, 'longitudinal').locator('input[aria-label="Search mutations"]')
    await input.fill('zzzz-no-such-mutation')
  }],
  ['longitudinal.other_source', ['longitudinal'], async (p) => {  // individual sequences: the carrier share figure
    if (!(await field(p, 'longitudinal', 'Source').count())) return 'skip'
    await choose(p, 'longitudinal', 'Source', (o) => o.find((v) => v !== 'Pooled samples'))
  }],
  // Linked selections (DESIGN 5.4): a sample found in one chart is marked in the others, a mutation likewise.
  ['link.sample_from_sampling', ['sampling_timeline', 'vaf_depth'], async (p) => {
    const [first] = await sharedSamples(p)
    if (!first) return 'skip'
    await search(p, 'sampling_timeline', 'Find sample', () => first)
  }],
  ['link.sample_from_pcoa', ['sampling_timeline', 'pcoa', 'vaf_depth'], async (p) => {
    const shared = await sharedSamples(p)
    if (!shared.length) return 'skip'
    await search(p, 'pcoa', 'Find sample', () => shared[1] ?? shared[0])
  }],
  ['link.mutation_from_longitudinal', ['longitudinal', 'genome_positions', 'vaf_series'], async (p) => {
    const current = await field(p, 'longitudinal', 'Mutation').locator('input').inputValue()
    await search(p, 'longitudinal', 'Mutation', (l) => l.find((v) => v !== current))
  }],
  ['link.mutation_from_genome', ['longitudinal', 'genome_positions', 'vaf_series'], (p) => search(p, 'genome_positions', 'Find variant', (l) => l[0])],
  ['link.series_from_genome', ['longitudinal', 'genome_positions', 'vaf_series'], async (p) => {
    // A mutation with pooled frequencies other than the one the series shows first, so that the series changes.
    const series = await listOf(p, 'vaf_series', 'Add mutation')
    const wanted = series[1] ?? series[0]
    await search(p, 'genome_positions', 'Find variant', (l) => l.find((v) => v === wanted || v.startsWith(wanted + ' ')))
    await p.waitForTimeout(300)
    await button(p, 'genome_positions', 'Show its frequencies over time').click()
  }],
]

// ------------------------------------------------------------------------------------------------------------------
// Running the steps
// ------------------------------------------------------------------------------------------------------------------
const CSP = () => {
  window.__csp = []
  document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI} ${e.sourceFile}:${e.lineNumber}`))
}

async function settle(page) {
  await page.evaluate(async () => {
    const wait = (ms) => new Promise((r) => setTimeout(r, ms))
    const charts = () => [...document.querySelectorAll('.ichart[data-chart]')]
    for (const chart of charts()) {
      chart.parentElement.scrollIntoView({ block: 'center' })
      for (let i = 0; i < 40 && (!chart.dataset.state || chart.dataset.state === 'loading'); i++) await wait(100)
    }
    for (let i = 0; i < 240 && charts().some((c) => c.dataset.state === 'loading'); i++) await wait(250)
  })
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.waitForTimeout(700)
}

async function open(browser, name, block) {
  const context = await browser.newContext({ viewport: { width: WIDTH, height: 900 }, colorScheme: SCHEME, reducedMotion: 'reduce', acceptDownloads: true })
  const page = await context.newPage()
  const log = { console: [], failed: [] }
  page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') log.console.push(`${m.type()}: ${m.text()}`) })
  page.on('pageerror', (e) => log.console.push('exception: ' + e.message))
  page.on('response', (r) => { if (r.status() >= 400) log.failed.push(`${r.status()} ${r.url().replace(BASE, '')}`) })
  page.on('requestfailed', (r) => log.failed.push(`failed ${r.url().replace(BASE, '')}`))
  await page.addInitScript(CSP)
  if (block) await page.route(block, (route) => route.abort())
  await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
  await settle(page)
  return { context, page, log }
}

async function downloads(page, filesDir, stepName, wanted) {
  const found = {}
  for (const chart of await page.evaluate(() => [...document.querySelectorAll('.ichart[data-chart]')].map((c) => c.dataset.chart))) {
    for (const words of wanted) {
      const buttons = box(page, chart).getByRole('button', { name: words, exact: true })
      // Since increment 11 the PNG and SVG downloads are items of each plot's chart menu (DESIGN.md 5.2); the menu's
      // n-th button stands for the n-th download, as the buttons under the chart did.
      if (words !== CSV_BUTTON && !(await buttons.count())) {
        const menus = box(page, chart).locator('button.ichart-menu')
        for (let i = 0; i < await menus.count(); i++) {
          const key = `${chart} ${i} ${words}`
          await menus.nth(i).evaluate((b) => b.scrollIntoView({ block: 'center' }))
          await menus.nth(i).click()
          try {
            const [file] = await Promise.all([page.waitForEvent('download', { timeout: 15000 }), page.getByRole('menuitem', { name: words, exact: true }).click()])
            const saved = path.join(filesDir, `${stepName}__${chart}__${i}__${file.suggestedFilename()}`)
            await file.saveAs(saved)
            found[key] = { filename: file.suggestedFilename(), bytes: statSync(saved).size > 0 ? 'more than 0' : '0' }
          } catch (error) {
            found[key] = { error: 'no download: ' + error.message.split('\n')[0] }
          }
        }
        continue
      }
      for (let i = 0; i < await buttons.count(); i++) {
        if (!(await buttons.nth(i).isVisible())) continue
        const key = `${chart} ${i} ${words}`
        let file
        // In the middle of the window: at the edges the bar of section links that sticks to the top can cover it.
        await buttons.nth(i).evaluate((b) => b.scrollIntoView({ block: 'center' }))
        try {
          [file] = await Promise.all([page.waitForEvent('download', { timeout: 15000 }), buttons.nth(i).click()])
        } catch (error) {
          const status = await buttons.nth(i).evaluate((b) => b.parentElement.querySelector('[role="status"]')?.textContent || '')
          found[key] = { error: 'no download: ' + error.message.split('\n')[0], status }
          continue
        }
        const saved = path.join(filesDir, `${stepName}__${chart}__${i}__${file.suggestedFilename()}`)
        await file.saveAs(saved)
        found[key] = words === CSV_BUTTON
          ? { filename: file.suggestedFilename(), text: readFileSync(saved, 'utf8') }
          : { filename: file.suggestedFilename(), bytes: statSync(saved).size > 0 ? 'more than 0' : '0' }
      }
    }
  }
  return found
}

mkdirSync(outDir, { recursive: true })
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const index = { made: new Date().toISOString(), base: BASE, width: WIDTH, scheme: SCHEME, renderDir: path.resolve(renderDir), pages: {} }
let problems = 0
// One page: every step in a fresh window, then the two failure cases.
async function record(name) {
  {
    const present = chartsOf(name)
    const pageDir = path.join(outDir, name), filesDir = path.join(pageDir, 'files')
    mkdirSync(filesDir, { recursive: true })
    const fixed = fixedColours(name)
    index.pages[name] = { charts: present, steps: {} }
    for (const [stepName, needs, act] of ALL_STEPS ? STEPS : STEPS.slice(0, 1)) {
      if (!needs.every((chart) => present.includes(chart))) continue
      const { context, page, log } = await open(browser, name)
      let outcome = 'done'
      // A step needs its charts drawn; one that is not (the saved study's PCoA today) is recorded by "initial".
      const notReady = await page.evaluate((list) => list.filter((c) => document.querySelector(`.ichart[data-chart="${c}"]`).dataset.state !== 'ready'), needs)
      if (notReady.length) {
        index.pages[name].steps[stepName] = { outcome: `skipped: ${notReady.join(', ')} not ready` }
        console.log(name, stepName, index.pages[name].steps[stepName].outcome)
        await context.close()
        continue
      }
      try {
        if ((await act(page)) === 'skip') outcome = 'skip'
      } catch (error) {
        outcome = 'action failed: ' + error.message.split('\n')[0]
        problems++
      }
      if (outcome === 'skip') { await context.close(); continue }
      await settle(page)
      const charts = await page.evaluate(capturePage)
      const files = await downloads(page, filesDir, stepName.replace(/[^a-z0-9_.]/gi, '_'),
        stepName === 'initial' ? [CSV_BUTTON, 'Download current chart (PNG)', 'Download current chart (SVG)'] : [CSV_BUTTON])
      const csp = await page.evaluate(() => window.__csp)
      const timings = await page.evaluate(() => window.ichartTimings || null)
      writeFileSync(path.join(pageDir, stepName + '.json'), JSON.stringify({ page: name, step: stepName, outcome, width: WIDTH, scheme: SCHEME,
        fixedColours: fixed, charts, downloads: files, csp, console: log.console }, null, 1))
      index.pages[name].steps[stepName] = { outcome, states: Object.fromEntries(Object.entries(charts).map(([c, v]) => [c, v.state])),
        csp: csp.length, console: log.console.length, failed: log.failed, timings }
      if (csp.length || log.console.length || outcome !== 'done') problems++
      console.log(name, stepName, outcome, JSON.stringify(index.pages[name].steps[stepName].states), `csp ${csp.length} console ${log.console.length}`)
      await context.close()
    }
    if (!BLOCKED) return
    // The two failure cases: the chart library cannot be loaded; the chart files cannot be loaded.
    for (const [stepName, block] of [['blocked.plotly', '**/vendor/plotly-basic-2.35.2.min.js'], ['blocked.chart_data', '**/chart-data/**']]) {
      const { context, page, log } = await open(browser, name, block)
      const charts = await page.evaluate(capturePage)
      const csp = await page.evaluate(() => window.__csp)
      writeFileSync(path.join(pageDir, stepName + '.json'), JSON.stringify({ page: name, step: stepName, outcome: 'done', width: WIDTH, scheme: SCHEME,
        fixedColours: fixed, charts, csp }, null, 1))
      const states = Object.fromEntries(Object.entries(charts).map(([c, v]) => [c, v.state]))
      index.pages[name].steps[stepName] = { states, csp: csp.length, console: log.console, failed: log.failed.length }
      const allFailedWithPng = Object.values(charts).every((c) => c.state === 'failed' && c.figure.imageShown && c.figure.imageLoaded)
      if (!allFailedWithPng || csp.length) problems++
      console.log(name, stepName, JSON.stringify(states), allFailedWithPng ? 'every PNG shown' : 'A CHART DID NOT FAIL WITH ITS PNG', `csp ${csp.length}`)
      await context.close()
    }
  }
}

try {  // --jobs pages at a time, each in its own windows
  const queue = [...names]
  await Promise.all(Array.from({ length: JOBS }, async () => { while (queue.length) await record(queue.shift()) }))
} finally {
  await browser.close()
}
writeFileSync(path.join(outDir, 'index.json'), JSON.stringify(index, null, 1))
console.log(`${names.length} pages; ${problems} problem(s) (a step that could not act, a CSP violation, a console error, or a failure case without its PNG)`)
process.exit(problems ? 1 : 0)

// ------------------------------------------------------------------------------------------------------------------
// Comparing two records
// ------------------------------------------------------------------------------------------------------------------
function kindOf(where, before, after, doc) {
  const p = where.split('.')
  const last = p[p.length - 1]
  const colourWord = (key) => /colou?r$|colorscale|^fillcolor$|bgcolor$|bordercolor$/i.test(key)
  const isFixed = (value) => [value].flat(Infinity).every((v) => typeof v === 'string' && doc.fixedColours.includes(v.toLowerCase()))
  const colour = () => (isFixed(before) ? 'python' : 'theme')
  if (p[0] === 'downloads') return 'data'
  if (p[0] !== 'charts') return 'data'
  const part = p[2]
  if (part !== 'plots') return part === 'dom' ? (p[3] === 'tables' ? 'data' : 'words') : 'data'
  const kind = p[4]
  if (kind === 'computed') return 'computed'
  if (kind === 'svgText') return p[5] === 'ticks' ? 'computed' : 'words'
  if (kind === 'data') {
    const t = p.slice(6)
    if (t.includes('colorbar')) return ['ticktext', 'tickvals', 'text'].some((k) => t.includes(k)) ? 'data' : 'style'
    if (t.includes('colorscale')) return 'python'
    if (t.some(colourWord)) return colour()
    if (t.some((k) => ['size', 'opacity', 'thickness', 'textfont', 'hoverlabel', 'font'].includes(k))) return 'style'
    if (t[0] !== 'width' && t.includes('width')) return 'style'  // a line's width; the bar "width" at the top is data
    return 'data'
  }
  if (kind === 'layout') {
    const l = p.slice(5)
    if (/^[xy]axis\d*$/.test(l[0])) {
      // A range Plotly worked out (autorange) follows sizes and fonts; a range the chart set comes from the data.
      const auto = doc.charts?.[p[1]]?.plots?.[p[3]]?.computed?.[l[0]]?.autorange
      if (l[1] === 'range' || l[1] === 'autorange') return auto === true || l[1] === 'autorange' ? 'computed' : 'data'
      if (l[1] === 'title') return l.includes('text') ? 'words' : (l.some(colourWord) ? 'theme' : 'style')
      if (['tickvals', 'ticktext', 'tickmode', 'tickformat', 'ticksuffix', 'type', 'categoryarray', 'categoryorder'].includes(l[1])) return 'data'
      return l.some(colourWord) ? 'theme' : 'style'
    }
    if (l[0] === 'shapes' || l[0] === 'annotations') {
      if (['x0', 'x1', 'y0', 'y1', 'x', 'y', 'type', 'xref', 'yref', 'showarrow'].includes(last)) return 'data'
      if (last === 'text') return 'words'
      return l.some(colourWord) ? colour() : 'style'
    }
    if (['barmode'].includes(l[0])) return 'data'
    return l.some(colourWord) ? 'theme' : 'style'
  }
  return 'data'
}

function compare(beforeDir, afterDir, options) {
  const allow = new Set(option(options, '--allow', '').split(',').filter(Boolean))
  const max = Number(option(options, '--max', '60'))
  const every = option(options, '--every', '')
  const only = option(options, '--only', '').split(',').filter(Boolean)
  const files = (dir) => readdirSync(dir, { recursive: true }).map((f) => f.replaceAll('\\', '/'))
    .filter((f) => f.endsWith('.json') && f !== 'index.json' && !f.includes('/files/') && (!only.length || only.includes(f.split('/')[0]))).sort()
  const before = files(beforeDir), after = new Set(files(afterDir))
  const counts = {}, lines = [], everyLine = []
  const add = (file, where, kind, a, b) => {
    counts[kind] = (counts[kind] || 0) + 1
    const show = (v) => { const s = JSON.stringify(v); return s === undefined ? '(absent)' : s.length > 160 ? s.slice(0, 157) + '...' : s }
    const line = `${kind.padEnd(8)} ${file} ${where}: ${show(a)} -> ${show(b)}`
    if (lines.length < max) lines.push(line)
    if (every) everyLine.push(JSON.stringify({ kind, file, where, before: a, after: b }))
  }
  let compared = 0
  for (const file of before) {
    if (!after.has(file)) { add(file, '(file)', 'data', 'present', 'missing'); continue }
    after.delete(file)
    compared++
    const a = JSON.parse(readFileSync(path.join(beforeDir, file), 'utf8'))
    const b = JSON.parse(readFileSync(path.join(afterDir, file), 'utf8'))
    const walk = (x, y, where) => {
      if (where === 'width' || where === 'scheme' || where === 'fixedColours') return
      // Texts and controls outside the plot: what was taken away and what was added, so that one new element
      // (a menu button, a loading line) does not make every later item look changed.
      if (/^charts\.[^.]+\.dom\.(texts|controls)$/.test(where) && Array.isArray(x) && Array.isArray(y)) {
        const left = y.map((v) => JSON.stringify(v))
        const gone = []
        for (const v of x.map((item) => JSON.stringify(item))) { const i = left.indexOf(v); if (i < 0) gone.push(v); else left.splice(i, 1) }
        for (const v of gone) add(file, where + ' (taken away)', 'words', JSON.parse(v), undefined)
        for (const v of left) add(file, where + ' (added)', 'words', undefined, JSON.parse(v))
        return
      }
      if (x !== null && y !== null && typeof x === 'object' && typeof y === 'object' && Array.isArray(x) === Array.isArray(y)) {
        for (const key of new Set([...Object.keys(x), ...Object.keys(y)])) walk(x[key], y[key], where ? `${where}.${key}` : key)
        return
      }
      if (JSON.stringify(x) !== JSON.stringify(y)) add(file, where, kindOf(where, x, y, a), x, y)
    }
    walk(a, b, '')
  }
  for (const file of after) add(file, '(file)', 'data', 'missing', 'present')
  if (every) writeFileSync(every, everyLine.join('\n') + (everyLine.length ? '\n' : ''))
  for (const line of lines) console.log(line)
  const total = Object.values(counts).reduce((s, n) => s + n, 0)
  const refused = Object.entries(counts).filter(([kind]) => !allow.has(kind))
  console.log(`${compared} files compared; ${total} difference(s)` + (total ? ` (${Object.entries(counts).map(([k, n]) => `${k} ${n}`).join(', ')})` : '') +
    (allow.size ? `; allowed kinds: ${[...allow].join(', ')}` : '') + (refused.length ? '; NOT ALLOWED: ' + refused.map(([k]) => k).join(', ') : ''))
  return refused.length ? 1 : 0
}
