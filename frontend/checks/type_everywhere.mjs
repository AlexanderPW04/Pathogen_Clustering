// Is every text of every page set in the site's fonts, sizes and weights? (test tooling; never shipped)
// Usage: node checks/type_everywhere.mjs <render output folder> [--base URL] [--only a,b] [--widths 1440,360]
//   Reads <render output folder>/pages/index.json for the page names; the pages must be served by serve.py
//   (default base http://127.0.0.1:5941). On every page of the site (the legacy pages too), at 1440 and
//   360 px in light, with every disclosure opened, every element that shows text of its own and every form
//   control is read from Chrome's computed style:
//     family  the first font named is IBM Plex Sans or IBM Plex Mono; also for the button a file field draws
//             itself ("Choose Files", the part ::file-selector-button), which does not inherit by itself
//     weight  400 or 600, the two weights that have a font file (anything else is thickened by the browser)
//     size    a size of the type scale (12, 14, 16, 18, 20, 24 or 28 px). An identifier in <code> is 0.88 of the
//             text it stands in and at least 12 px; a subscript or superscript keeps the browser's own
//             "smaller" and is at least 12 px
//   Not read: what a chart draws (Plotly's own text, frontend/src/charts), pictures, hidden parts, and the purple
//   strip "LOCAL UI PREVIEW" of the tool that renders the test pages (the site has none).
//   This reads what the stylesheet asks for. Which font file drew a single character is not seen here: the
//   arrows of the "Back" buttons and the sign for "at most" are not in the font files and come from the system.
//   Prints one line for each kind of text that is off, and the count. Exit code 1 when there is one.
import { chromium } from 'playwright-core'
import { readFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const [renderDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const only = option('--only', '')
const WIDTHS = option('--widths', '1440,360').split(',').map(Number)
const names = Object.keys(JSON.parse(readFileSync(path.join(renderDir, 'pages', 'index.json'), 'utf8')))
  .filter((n) => !n.startsWith('_') && (!only || only.split(',').includes(n)))  // the legacy pages too, since build step 3
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  '/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].find(existsSync)

// Runs in the page: every kind of text that is off, as "what is wrong | which element" with a count and an example.
const READ = () => {
  const SCALE = [12, 14, 16, 18, 20, 24, 28]
  const label = (el) => el.tagName.toLowerCase() + (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/)[0] : '')
  const off = {}
  let read = 0
  const note = (problem, el, text) => { const key = `${problem} | ${label(el)}`; (off[key] = off[key] || { count: 0, example: text.replace(/\s+/g, ' ').trim().slice(0, 40) }).count++ }
  const judge = (el, cs, text, part = '') => {
    read++
    const family = cs.fontFamily.split(',')[0].trim().replace(/"/g, '')
    if (family !== 'IBM Plex Sans' && family !== 'IBM Plex Mono') note(`family ${family}${part}`, el, text)
    if (cs.fontWeight !== '400' && cs.fontWeight !== '600') note(`weight ${cs.fontWeight}${part}`, el, text)
    const size = parseFloat(cs.fontSize)
    const around = parseFloat(getComputedStyle(el.parentElement).fontSize)
    if (el.tagName === 'CODE') {
      if (Math.abs(size - 0.88 * around) > 0.01 || size < 12) note(`size ${cs.fontSize} in ${around}px text${part}`, el, text)
    } else if (el.tagName === 'SUB' || el.tagName === 'SUP') {
      if (size >= around || size < 12) note(`size ${cs.fontSize} in ${around}px text${part}`, el, text)
    } else if (!SCALE.some((step) => Math.abs(step - size) < 0.01)) note(`size ${cs.fontSize}${part}`, el, text)
  }
  document.querySelectorAll('details').forEach((d) => { d.open = true })
  for (const el of document.querySelectorAll('body *')) {
    if (el.closest('svg, script, style, noscript, template, .js-plotly-plot, .plotly-notifier, body > div[style*="#5b2a86"]') || !el.getClientRects().length) continue
    if (getComputedStyle(el).visibility === 'hidden') continue
    const control = el.matches('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="range"]), select, textarea, button')
    const ownText = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(' ')
    if (!control && !ownText.trim()) continue
    judge(el, getComputedStyle(el), ownText.trim() || el.value || el.getAttribute('aria-label') || el.type || '')
    if (el.matches('input[type="file"]')) judge(el, getComputedStyle(el, '::file-selector-button'), 'the button of a file field', ' (::file-selector-button)')
  }
  return { read, off }
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
let views = 0, read = 0, kinds = 0
for (const width of WIDTHS) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: 'light' })
  const page = await context.newPage()
  for (const name of names) {
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    await page.evaluate(() => document.fonts.ready)
    await page.waitForFunction(() => document.querySelector('.shell-mount button') || !document.querySelector('.shell-mount'), null, { timeout: 15000 })
    const facts = await page.evaluate(READ)
    views++; read += facts.read
    for (const [what, { count, example }] of Object.entries(facts.off)) { kinds++; console.log(`${name} at ${width} px: ${what} (${count} time${count === 1 ? '' : 's'}, for example "${example}")`) }
  }
  await context.close()
}
await browser.close()
console.log(`${views} page views (${names.length} pages, ${WIDTHS.length} widths), ${read} texts and controls read; ${kinds} kinds of text off the fonts, weights or sizes of the scale`)
process.exit(kinds ? 1 : 0)
