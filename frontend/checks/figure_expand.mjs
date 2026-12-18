// The "Expand" button of image-only figures (increment 8; src/figures/FigureExpand.tsx) in the installed Chrome
// (test tooling; never shipped).
// Usage: node checks/figure_expand.mjs <out folder> [--base URL]     (pages served by serve.py; default port 5941)
//   On two results pages and a retained report (results_combined, study_results, study_report), light and dark,
//   1440 and 360 px:
//     A  JavaScript on: the buttons stand exactly under the figures that have an image box and no interactive chart
//        (none in the overview, none beside a chart, none on the retained report, which holds only the overview);
//        each is a type="button" with the word Expand. On the first and the last: Enter opens the dialog with the
//        focus inside; Tab stays inside; the dialog shows the figure's image (same address, same alt) and the
//        caption's sentences; Escape closes it and the focus is back on the button. Every image of the server page
//        is still in the page, in its figure. No sideways scrolling, also with the dialog open.
//     B  JavaScript off: no button and no row; every figure has its image and its caption, the caption right under
//        the image box (no gap left for a button).
//     C  Print (JavaScript on, buttons drawn): no button or row has a box; every figure's image and caption print.
//     D  app.js held back 3 s: what is in the window when the buttons arrive moves by at most one button row (its
//        height measured), at the top of the page and with the first such figure at the top of the window.
//   Content-Security-Policy violations: 0. Writes pictures; exit code 1 when a check fails.
import { chromium } from 'playwright-core'
import { existsSync, mkdirSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const PAGES = (option('--pages', 'results_combined,study_results,study_report')).split(',')
mkdirSync(outDir, { recursive: true })
let checks = 0, failed = 0
const check = (ok, what) => { checks++; if (!ok) { failed++; console.log('FAIL ' + what) } }
const SIDEWAYS = () => document.documentElement.scrollWidth - document.documentElement.clientWidth
const CSP = () => { window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI)) }

// The figures that must get a button, found independently of the script: a figure with a direct image box holding
// an image, no interactive chart inside it, and not part of the longitudinal panel's fallback.
const EXPECTED = () => [...document.querySelectorAll('main figure')].filter((f) => f.querySelector(':scope > .static-figure img')
  && !f.querySelector(':scope > .ichart[data-chart]') && !f.closest('.longitudinal-panel')).map((f) => [...document.querySelectorAll('main figure')].indexOf(f))
const ACTUAL = () => [...document.querySelectorAll('.figure-tools')].map((row) => [...document.querySelectorAll('main figure')].indexOf(row.closest('figure')))
const IMAGES = () => [...document.querySelectorAll('main img')].filter((img) => !img.closest('[role=dialog]')).map((img) => img.getAttribute('alt'))

async function open(context, name) {
  const page = await context.newPage()
  await page.addInitScript(CSP)
  await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
  await page.evaluate(() => document.fonts.ready)
  return page
}
const serverImages = async (page, name) => {
  const html = await (await page.request.get(`${BASE}/page/${name}`)).text()
  const main = html.slice(html.indexOf('<main'), html.indexOf('</main>'))
  return (main.match(/<img\b/g) || []).length
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const rows = []
for (const theme of ['light', 'dark']) for (const width of [1440, 360]) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: theme, reducedMotion: 'reduce' })
  for (const name of PAGES) {
    const where = `${name} ${theme} ${width}`
    // A ------------------------------------------------------------------------------------------------------------
    const page = await open(context, name)
    await page.waitForFunction(() => document.querySelector('.shell-mount button'))  // app.js has run
    const expected = await page.evaluate(EXPECTED), actual = await page.evaluate(ACTUAL)
    check(JSON.stringify(expected) === JSON.stringify(actual), `${where} A: buttons under figures ${actual} (expected ${expected})`)
    if (name === 'study_report') check(actual.length === 0, `${where} A: the retained report gets no button`)
    else check(actual.length > 0, `${where} A: the page has image-only figures with a button`)
    const bad = await page.evaluate(() => ({
      overview: document.querySelectorAll('.sv-chart .figure-tools, .sv-panel .figure-tools, #overview .figure-tools').length,
      charted: document.querySelectorAll('figure.has-ichart .figure-tools').length,
      buttons: [...document.querySelectorAll('.figure-tools button')].filter((b) => b.type !== 'button' || b.textContent !== 'Expand' || b.closest('form')).length,
      rows: [...document.querySelectorAll('.figure-tools')].filter((r) => !r.classList.contains('no-print') || !r.previousElementSibling?.classList.contains('static-figure')).length,
    }))
    check(bad.overview === 0 && bad.charted === 0, `${where} A: a button in the overview (${bad.overview}) or beside a chart (${bad.charted})`)
    check(bad.buttons === 0 && bad.rows === 0, `${where} A: ${bad.buttons} buttons not type=button "Expand", ${bad.rows} rows misplaced`)
    const images = await page.evaluate(IMAGES)
    check(images.length === await serverImages(page, name), `${where} A: ${images.length} images in the page, the server wrote ${await serverImages(page, name)}`)
    check((await page.evaluate(SIDEWAYS)) === 0, `${where} A: sideways scrolling`)
    const buttons = page.locator('.figure-tools button')
    const count = await buttons.count()
    for (const index of [...new Set([0, count - 1])].filter((i) => i >= 0 && count)) {
      const button = buttons.nth(index)
      const figure = await button.evaluate((b) => { const f = b.closest('figure'), img = f.querySelector(':scope > .static-figure img')
        return { src: img.getAttribute('src'), alt: img.getAttribute('alt'), caption: [...f.querySelectorAll(':scope > figcaption > p')].map((p) => p.textContent.trim()).filter(Boolean) } })
      // a button inside a closed disclosure ("Additional figures") is reached after opening it, as a person does
      await button.evaluate((b) => { for (let d = b.closest('details'); d; d = d.parentElement.closest('details')) d.open = true })
      await button.focus()
      check(await button.evaluate((b) => document.activeElement === b), `${where} A #${index}: the button takes the focus`)
      await page.keyboard.press('Enter')
      await page.waitForSelector('[role=dialog]')
      const inside = await page.evaluate(() => document.querySelector('[role=dialog]').contains(document.activeElement))
      check(inside, `${where} A #${index}: the focus is in the dialog after Enter`)
      let kept = true
      for (let i = 0; i < 6; i++) { await page.keyboard.press('Tab'); kept = kept && await page.evaluate(() => document.querySelector('[role=dialog]').contains(document.activeElement)) }
      check(kept, `${where} A #${index}: Tab stays in the dialog`)
      const shown = await page.evaluate(() => { const d = document.querySelector('[role=dialog]'), img = d.querySelector('img'), r = img.getBoundingClientRect(), box = d.getBoundingClientRect()
        return { src: img.getAttribute('src'), alt: img.getAttribute('alt'), caption: [...d.querySelectorAll('.figure-dialog-caption p')].map((p) => p.textContent),
          title: d.querySelector('h2').textContent, inWindow: box.left >= 0 && box.right <= innerWidth + 0.5 && box.top >= 0 && box.bottom <= innerHeight + 0.5, imgWidth: r.width } })
      check(shown.src === figure.src && shown.alt === figure.alt, `${where} A #${index}: the dialog's image is the figure's (alt "${shown.alt.slice(0, 40)}")`)
      check(JSON.stringify(shown.caption) === JSON.stringify(figure.caption), `${where} A #${index}: the caption ${JSON.stringify(shown.caption).slice(0, 80)}`)
      check(shown.inWindow && shown.imgWidth > 100, `${where} A #${index}: the dialog is inside the window and shows the image (${Math.round(shown.imgWidth)} px wide)`)
      check((await page.evaluate(IMAGES)).length === images.length, `${where} A #${index}: the page's images stay while the dialog is open`)
      check((await page.evaluate(SIDEWAYS)) === 0, `${where} A #${index}: sideways scrolling with the dialog open`)
      if (index === 0) await page.screenshot({ path: path.join(outDir, `A_dialog_${name}_${theme}_${width}.png`) })
      await page.keyboard.press('Escape')
      await page.waitForSelector('[role=dialog]', { state: 'detached' })
      // Radix gives the focus back in a timer of its own: wait up to 1 s for it
      const back = await button.evaluate((b) => new Promise((done) => { const t0 = Date.now(); (function look() { if (document.activeElement === b) done(true); else if (Date.now() - t0 > 1000) done(false); else setTimeout(look, 20) })() }))
      check(back, `${where} A #${index}: Escape gives the focus back to the button`)
    }
    if (count) {
      await buttons.first().scrollIntoViewIfNeeded()
      const figure = page.locator('.figure-tools').first().locator('xpath=..')
      await figure.screenshot({ path: path.join(outDir, `A_figure_${name}_${theme}_${width}.png`) })
    }
    check((await page.evaluate(() => window.__csp)).length === 0, `${where} A: CSP violations ${await page.evaluate(() => window.__csp.join('; '))}`)
    // C: print with the buttons drawn ------------------------------------------------------------------------------
    // The figures that print are those whose image has a box on paper (bulk detail marked data-print="skip" and the
    // longitudinal panel's other mutations do not print, by the print rules); each prints with its caption, and the
    // same figures print as without JavaScript (B).
    const PRINTED = () => [...document.querySelectorAll('main figure')].filter((f) => { const img = f.querySelector('img'); return img && img.getBoundingClientRect().height > 0 })
      .map((f) => ({ alt: f.querySelector('img').getAttribute('alt'), caption: !f.querySelector('figcaption') || f.querySelector('figcaption').getClientRects().length > 0 }))
    await page.emulateMedia({ media: 'print' })
    const printed = await page.evaluate(PRINTED)
    const tools = await page.evaluate(() => [...document.querySelectorAll('.figure-tools, .figure-tools button')].filter((e) => e.getClientRects().length).length)
    check(tools === 0, `${where} C: ${tools} buttons or rows have a box in print`)
    check(printed.length > 0 && printed.every((f) => f.caption), `${where} C: ${printed.length} figures print, ${printed.filter((f) => !f.caption).length} without their caption`)
    if (width === 1440 && theme === 'dark') await page.pdf({ path: path.join(outDir, `C_print_${name}.pdf`) }).catch(() => {})
    await page.close()
    // B: JavaScript off ---------------------------------------------------------------------------------------------
    const off = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: theme, javaScriptEnabled: false })
    const plain = await off.newPage()
    await plain.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    const nojs = await plain.evaluate(() => ({
      tools: document.querySelectorAll('.figure-tools').length,
      gaps: [...document.querySelectorAll('main figure > .static-figure')].filter((b) => b.getClientRects().length && b.nextElementSibling?.tagName === 'FIGCAPTION')
        .map((b) => Math.round(b.nextElementSibling.getBoundingClientRect().top - b.getBoundingClientRect().bottom)),
      incomplete: [...document.querySelectorAll('main figure')].filter((f) => !f.querySelector('img') || !f.querySelector('figcaption')).length,
      images: document.querySelectorAll('main img').length,
    }))
    await plain.emulateMedia({ media: 'print' })
    const printedOff = await plain.evaluate(PRINTED)
    check(JSON.stringify(printedOff.map((f) => f.alt)) === JSON.stringify(printed.map((f) => f.alt)), `${where} C: ${printed.length} figures print with app.js, ${printedOff.length} without JavaScript`)
    check(nojs.tools === 0, `${where} B: ${nojs.tools} rows without JavaScript`)
    check(nojs.incomplete === 0, `${where} B: ${nojs.incomplete} figures without image or caption`)
    // the caption follows the image box directly; the only space is the caption's own first margin (0.4rem)
    check(nojs.gaps.every((gap) => gap <= 7), `${where} B: gaps between image box and caption ${[...new Set(nojs.gaps)]} px`)
    check(nojs.images === images.length, `${where} B: ${nojs.images} images without JavaScript, ${images.length} with`)
    await off.close()
  }
  await context.close()
}

// D: app.js held back 3 s -------------------------------------------------------------------------------------------
for (const theme of ['light', 'dark']) for (const width of [1440, 360]) for (const name of PAGES.filter((n) => n !== 'study_report')) {
  for (const at of ['top', 'figure']) {
    const where = `${name} ${theme} ${width} ${at}`
    const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: theme, reducedMotion: 'reduce' })
    const page = await context.newPage()
    await page.route('**/static/app/app.js', async (route) => { await new Promise((r) => setTimeout(r, 3000)); await route.continue().catch(() => {}) })
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'domcontentloaded' })
    await page.evaluate(() => document.fonts.ready)
    if (at === 'figure') await page.evaluate(() => {
      const f = [...document.querySelectorAll('main figure')].find((f) => f.querySelector(':scope > .static-figure img') && !f.querySelector(':scope > .ichart') && !f.closest('.longitudinal-panel'))
      if (f) window.scrollTo(0, f.getBoundingClientRect().top + scrollY - 60)
    })
    await page.waitForTimeout(300)
    // Every element with text or an image that is in the window, by its place in the page.
    const place = () => [...document.querySelectorAll('main h2, main h3, main p, main li, main img, main figcaption, main summary, main td')]
      .map((e, i) => [i, e.getBoundingClientRect().top]).filter(([, top]) => top > -50 && top < innerHeight)
    const before = new Map(await page.evaluate(place))
    await page.waitForSelector('.figure-tools button', { timeout: 10000 })
    await page.waitForTimeout(300)
    const after = new Map(await page.evaluate(() => [...document.querySelectorAll('main h2, main h3, main p, main li, main img, main figcaption, main summary, main td')].map((e, i) => [i, e.getBoundingClientRect().top])))
    const row = await page.evaluate(() => { const r = document.querySelector('.figure-tools'); return r.getBoundingClientRect().height + parseFloat(getComputedStyle(r).marginTop) })
    let most = 0
    for (const [i, top] of before) most = Math.max(most, Math.abs((after.get(i) ?? top) - top))
    rows.push(`${where}: row ${row.toFixed(1)} px, largest move in the window ${most.toFixed(1)} px`)
    check(most <= row + 1, `${where} D: something in the window moved ${most.toFixed(1)} px (one row is ${row.toFixed(1)} px)`)
    await context.close()
  }
}
await browser.close()
console.log(rows.join('\n'))
console.log(`${checks} checks, ${failed} failed`)
process.exit(failed ? 1 : 0)
