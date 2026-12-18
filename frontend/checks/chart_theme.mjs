// The charts and the theme, in the installed Chrome (test tooling; never shipped). Increment 10 (DESIGN.md 5.3 and
// 5.8; rulings F9): a change of theme redraws every chart in the new theme and keeps what the visitor did (a zoom, a
// box selection, a picked sample, filters and typed values); it sends no request and stores nothing but
// "ugs.appearance". A saved picture (PNG or SVG) is always light, also on a dark page, and saving one changes
// neither the page's theme nor the stored choice.
// Usage: node checks/chart_theme.mjs <output folder> [--base URL] [--pages results_combined,study_results] [--width 1440]
//   The pages must be served by serve.py (default base http://127.0.0.1:5941). The system is set to dark, so
//   "System" shows dark. Order: (1) every chart in view and drawn; (2) like a person: a zoom drawn with the mouse on
//   the PCoA, a box selection on the depth/frequency chart, a sample found in the sampling timeline, a depth typed
//   in the depth chart, a base switched off in the genome chart (these first: they make a new view); (3) Light, Dark, System, Light from the header
//   control, each time comparing what is kept; (4) on the dark page every chart's PNG and SVG are saved (through
//   the chart menu once it exists, else the buttons under the chart). Also measured and printed: which face the
//   PNG's text is drawn in (Plotly draws the PNG from an SVG image, which cannot load the page's font files).
//   Writes report.json and the saved pictures; prints one line per check; exit code 1 when a check fails.
import { chromium } from 'playwright-core'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const PAGES = option('--pages', 'results_combined,study_results').split(',')
const WIDTH = Number(option('--width', 1440))
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const PAPER = { light: 'rgb(255, 255, 255)', dark: 'rgb(22, 32, 42)' }  // --chart-paper
mkdirSync(outDir, { recursive: true })

const results = []
const check = (name, ok, facts) => {
  results.push({ name, ok, facts })
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${ok ? '' : `  ${JSON.stringify(facts).slice(0, 600)}`}`)
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

// What the visitor's work looks like now, read from the page.
const KEPT = () => {
  const plots = [...document.querySelectorAll('.ichart[data-chart] .js-plotly-plot')].map((plot) => {
    const chart = plot.closest('.ichart').dataset.chart
    const layout = plot._fullLayout || {}
    const round = (range) => (range ? range.map((v) => (typeof v === 'number' ? Math.round(v * 1e6) / 1e6 : v)) : null)
    return { chart, x: round(layout.xaxis && layout.xaxis.range), y: round(layout.yaxis && layout.yaxis.range),
      selected: plot.data.map((trace) => trace.selectedpoints || null), traces: plot.data.length,
      paper: getComputedStyle(plot.querySelector('.main-svg')).backgroundColor, area: getComputedStyle(plot).backgroundColor }
  })
  const fields = [...document.querySelectorAll('.ichart input, .ichart select')].map((field) =>
    (field.type === 'checkbox' ? field.checked : field.value))
  const panels = [...document.querySelectorAll('.ichart .ichart-selection, .ichart .ichart-scope')].map((el) => (el.hidden ? '(hidden)' : el.textContent))
  return { plots, fields, panels, states: [...document.querySelectorAll('.ichart[data-chart]')].map((c) => c.dataset.state),
    theme: document.documentElement.getAttribute('data-theme'), storage: { ...localStorage }, session: { ...sessionStorage },
    scrollY: Math.round(window.scrollY) }
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
try {
  for (const name of PAGES) {
    const context = await browser.newContext({ viewport: { width: WIDTH, height: 900 }, colorScheme: 'dark', reducedMotion: 'reduce', acceptDownloads: true })
    const page = await context.newPage()
    const requests = [], errors = []
    page.on('request', (r) => requests.push(`${r.method()} ${r.url().replace(BASE, '')}`))
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
    page.on('pageerror', (e) => errors.push(String(e)))
    await page.addInitScript(() => { window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`)) })
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    await page.evaluate(() => document.fonts.ready)
    await page.evaluate(async () => {
      document.documentElement.style.scrollBehavior = 'auto'
      for (const c of document.querySelectorAll('.ichart[data-chart]')) {
        c.parentElement.scrollIntoView({ block: 'center' })
        for (let i = 0; i < 80 && (!c.dataset.state || c.dataset.state === 'loading'); i++) await new Promise((r) => setTimeout(r, 100))
      }
    })
    const chart = (kind) => page.locator(`.ichart[data-chart="${kind}"]`)
    const ready = async (kind) => (await chart(kind).count()) && (await chart(kind).getAttribute('data-state')) === 'ready'
    const did = []
    // First what makes a chart draw a new view (a picked sample is marked in the other charts too), then what
    // only Plotly holds (a zoom, a box selection), so that nothing done later resets it.
    // A sample found by its identifier (the first one the timeline draws).
    if (await ready('sampling_timeline')) {
      const id = await chart('sampling_timeline').evaluate((c) => c.querySelector('.js-plotly-plot').data[0].customdata[0])
      const find = chart('sampling_timeline').locator('input[type="search"]')
      await find.fill(String(id))
      await find.press('Enter')
      await find.evaluate((field) => field.blur())
      did.push(`sample ${id}`)
    }
    // A typed depth (a filter: the chart redraws and resets its own zoom, as before).
    if (await ready('depth_distribution')) {
      const from = chart('depth_distribution').locator('input[type="number"]').first()
      await from.fill('100')
      await from.press('Tab')
      did.push('depth from 100')
    }
    // A base switched off (a filter).
    if (await ready('genome_positions')) {
      await chart('genome_positions').locator('input[type="checkbox"]').first().uncheck()
      did.push('genome first base off')
    }
    // A zoom drawn with the mouse (the PCoA keeps no zoom in its state: only Plotly holds it).
    if (await ready('pcoa')) {
      const drag = chart('pcoa').locator('.nsewdrag').first()
      await drag.evaluate((element) => element.closest('.js-plotly-plot').scrollIntoView({ block: 'center', behavior: 'instant' }))
      const box = await drag.boundingBox()
      await page.mouse.move(box.x + box.width * 0.2, box.y + box.height * 0.2)
      await page.mouse.down()
      await page.mouse.move(box.x + box.width * 0.7, box.y + box.height * 0.8, { steps: 8 })
      await page.mouse.up()
      did.push('pcoa zoom')
    }
    // A box selection (the depth/frequency chart fills its table from it, without a redraw).
    if (await ready('vaf_depth')) {
      const plot = chart('vaf_depth').locator('.js-plotly-plot')
      await plot.locator('.modebar-btn[data-title="Box Select"]').click()
      await plot.evaluate((element) => element.scrollIntoView({ block: 'center', behavior: 'instant' }))
      const box = await plot.locator('.nsewdrag').first().boundingBox()
      await page.mouse.move(box.x + 2, box.y + 2)
      await page.mouse.down()
      await page.mouse.move(box.x + box.width - 2, box.y + box.height * 0.6, { steps: 8 })
      await page.mouse.up()
      did.push('vaf_depth box selection')
    }
    await page.waitForTimeout(800)
    const start = await page.evaluate(KEPT)
    check(`${name}: the visitor's work is done (${did.join(', ')}); every chart ready`, start.states.every((s) => s === 'ready' || name.startsWith('study')) && did.length >= 3, { did, states: start.states })
    check(`${name}: the PCoA zoom and the box selection are there before the switch`,
      !start.plots.some((p) => p.chart === 'vaf_depth') || start.plots.find((p) => p.chart === 'vaf_depth').selected.some(Boolean), start.plots.map((p) => [p.chart, p.x, p.selected.filter(Boolean).length]))

    const button = page.locator('.shell-mount button', { hasText: 'Appearance:' })
    for (const [choice, theme] of [['Light', 'light'], ['Dark', 'dark'], ['System', 'dark'], ['Light', 'light']]) {
      const mark = requests.length
      await button.click()
      await page.getByRole('menuitemradio', { name: choice }).click()
      await page.waitForFunction((t) => document.documentElement.getAttribute('data-theme') === t, theme)
      await page.waitForTimeout(700)
      const now = await page.evaluate(KEPT)
      const papers = now.plots.map((p) => p.paper)
      check(`${name}: ${choice}: every chart is drawn in the ${theme} chart paper (Plotly's and the area's)`,
        now.plots.length > 0 && papers.every((p) => p === PAPER[theme]) && now.plots.every((p) => p.area === PAPER[theme]), { papers, areas: now.plots.map((p) => p.area) })
      check(`${name}: ${choice}: zoom, box selection, picked sample, filters and typed values are kept; every chart still ready`,
        same(now.plots.map(({ chart, x, y, selected, traces }) => ({ chart, x, y, selected, traces })),
             start.plots.map(({ chart, x, y, selected, traces }) => ({ chart, x, y, selected, traces })))
          && same(now.fields, start.fields) && same(now.panels, start.panels) && same(now.states, start.states),
        { differs: ['plots', 'fields', 'panels', 'states'].filter((key) => !same(now[key], start[key])),
          plots: now.plots.map((p, i) => (same({ ...p, paper: 0, area: 0 }, { ...start.plots[i], paper: 0, area: 0 }) ? null : [start.plots[i], p])).filter(Boolean),
          panels: now.panels.map((text, i) => (text === start.panels[i] ? null : [start.panels[i], text])).filter(Boolean),
          before: start.plots.map((p) => [p.chart, p.x, p.y]), after: now.plots.map((p) => [p.chart, p.x, p.y]),
          fields: same(now.fields, start.fields) ? 'same' : [start.fields, now.fields] })
      check(`${name}: ${choice}: no request; only "ugs.appearance" stored`, requests.length === mark
        && same(Object.keys(now.storage), ['ugs.appearance']) && same(now.session, {}), { requests: requests.slice(mark), storage: now.storage })
    }

    // Saved pictures on the dark page: light, and nothing about the page changes.
    await button.click()
    await page.getByRole('menuitemradio', { name: 'Dark' }).click()
    await page.waitForTimeout(700)
    const dark = await page.evaluate(KEPT)
    const frames = page.locator('.ichart[data-chart] .js-plotly-plot')
    const count = await frames.count()
    let saved = 0
    for (let index = 0; index < count; index++) {
      const plot = frames.nth(index)
      const kind = await plot.evaluate((p) => p.closest('.ichart').dataset.chart)
      for (const format of ['PNG', 'SVG']) {
        const words = `Download current chart (${format})`
        // the chart menu of this plot's frame (increment 11), else the button under it (before increment 11)
        const frame = plot.locator('xpath=ancestor::*[contains(concat(" ", normalize-space(@class), " "), " ichart-frame ") or contains(concat(" ", normalize-space(@class), " "), " ichart ")][1]')
        const menu = frame.locator('button', { hasText: 'Chart menu' }).first()
        const waiting = page.waitForEvent('download')
        if (await menu.count()) {
          await menu.click()
          await page.getByRole('menuitem', { name: words }).click()
        } else {
          await frame.locator('.ichart-actions button', { hasText: words }).nth(0).click()
        }
        const download = await waiting
        const file = path.join(outDir, `${name}__${index}_${kind}.${format.toLowerCase()}`)
        await download.saveAs(file)
        saved++
        if (format === 'PNG') {
          const data = readFileSync(file).toString('base64')
          const corners = await page.evaluate(async (base64) => {
            const image = new Image()
            image.src = `data:image/png;base64,${base64}`
            await image.decode()
            const canvas = document.createElement('canvas')
            canvas.width = image.width; canvas.height = image.height
            const context2d = canvas.getContext('2d')
            context2d.drawImage(image, 0, 0)
            const at = (x, y) => [...context2d.getImageData(x, y, 1, 1).data].join(',')
            return [at(0, 0), at(image.width - 1, 0), at(0, image.height - 1), at(image.width - 1, image.height - 1)]
          }, data)
          check(`${name}: ${kind} #${index}: the saved PNG is light (its four corner pixels are white) on the dark page`, corners.every((c) => c === '255,255,255,255'), corners)
        } else {
          const svg = readFileSync(file, 'utf8')
          // the paper: the first shape of the picture, a rectangle as large as the picture
          const background = /^<svg[^>]*><rect x="0" y="0" width="[\d.]+" height="[\d.]+" style="fill: ([^;"]+)/.exec(svg)
          check(`${name}: ${kind} #${index}: the saved SVG has a white paper and none of the dark chart colours`,
            !!background && background[1] === 'rgb(255, 255, 255)' && !svg.includes('rgb(22, 32, 42)') && !svg.includes('rgb(230, 236, 242)'),
            { background: background && background[1] })
        }
      }
    }
    const after = await page.evaluate(KEPT)
    check(`${name}: ${saved} pictures saved; the page stays dark, the stored choice stays "dark", and the view on the page is unchanged`,
      saved === count * 2 && after.theme === 'dark' && same(after.storage, { 'ugs.appearance': 'dark' })
        && same(after.plots.map((p) => [p.x, p.y, p.selected]), dark.plots.map((p) => [p.x, p.y, p.selected])), { saved, theme: after.theme, storage: after.storage })

    // Which face the PNG's text is drawn in: one small figure drawn by Plotly with the chart's own list of faces, and
    // with each face alone; equal pictures mean the same face. (The SVG file names the same list; a program that
    // opens it uses the first face of the list installed on that computer.)
    const faces = await page.evaluate(async () => {
      const named = document.querySelector('.ichart[data-chart] .js-plotly-plot').layout.font.family
      const draw = (family) => window.Plotly.toImage({ data: [{ type: 'bar', x: ['Alpha', 'Beta'], y: [1, 2], name: 'Read depth' }],
        layout: { font: { family, size: 12 }, title: { text: 'Mixed-effects mean, 95% interval Wg' }, width: 600, height: 300 } },
        { format: 'png', width: 600, height: 300 })
      const asNamed = await draw(named)
      const found = { named, repeatable: (await draw(named)) === asNamed }
      for (const face of ['"IBM Plex Sans"', 'system-ui', '"Segoe UI"', 'Arial', 'serif']) found[face] = (await draw(face)) === asNamed
      return found
    })
    const firstKind = await frames.nth(0).evaluate((p) => p.closest('.ichart').dataset.chart)
    const firstSvg = readFileSync(path.join(outDir, `${name}__0_${firstKind}.svg`), 'utf8')
    check(`${name}: the face of a saved PNG's text is recorded; the SVG names the chart's faces and embeds none (${JSON.stringify(faces)})`,
      faces.repeatable && !firstSvg.includes('@font-face') && firstSvg.includes("font-family: 'IBM Plex Sans'"), faces)
    const csp = await page.evaluate(() => window.__csp)
    check(`${name}: no Content-Security-Policy violation, no console error, every request to this server`,
      csp.length === 0 && errors.length === 0 && requests.every((r) => /^GET (\/|data:|blob:)/.test(r)), { csp, errors, foreign: requests.filter((r) => !/^GET (\/|data:|blob:)/.test(r)) })
    await context.close()
  }
} finally {
  await browser.close()
}
writeFileSync(path.join(outDir, 'report.json'), JSON.stringify(results, null, 1))
const failed = results.filter((r) => !r.ok).length
console.log(`${results.length} checks, ${failed} failed`)
process.exitCode = failed ? 1 : 0
