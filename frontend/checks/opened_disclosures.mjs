// Does a page scroll sideways once every disclosure on it is opened? (test tooling; never shipped)
// Usage: node checks/opened_disclosures.mjs <render output folder> [--base URL] [--only a,b] [--fix-probe]
//   Reads <render output folder>/pages/index.json for the page names; the pages must be served by serve.py
//   (default base http://127.0.0.1:5941). For every page at 1440, 1100, 900, 899, 640 and 360 px (light; the
//   layout does not depend on the theme): the sideways scrolling of the page as it loads, and again after every
//   <details> on it was opened. A wide table belongs in a box that scrolls by itself (".scroll"); it must not
//   make the whole page wider than the window. The legacy pages are included since build step 3.
//   Prints one line for each page view that scrolls sideways, and the count. Exit code 1 when there is one.
import { chromium } from 'playwright-core'
import { readFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const [renderDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const only = option('--only', '')
const names = Object.keys(JSON.parse(readFileSync(path.join(renderDir, 'pages', 'index.json'), 'utf8')))
  .filter((n) => !n.startsWith('_') && (!only || only.split(',').includes(n)))  // the legacy pages too, since build step 3
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  '/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].find(existsSync)
const WIDTHS = [1440, 1100, 900, 899, 640, 360]

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
let views = 0, opened = 0, bad = 0
for (const width of WIDTHS) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: 'light' })
  const page = await context.newPage()
  for (const name of names) {
    await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
    await page.evaluate(() => document.fonts.ready)
    const facts = await page.evaluate(() => {
      const sideways = () => document.documentElement.scrollWidth - document.documentElement.clientWidth
      const atRest = sideways()
      const all = [...document.querySelectorAll('details')]
      all.forEach((d) => { d.open = true })
      const whenOpen = sideways()
      // the widest thing that is not inside a box that scrolls or cuts sideways
      const inScroller = (el) => { for (let p = el.parentElement; p; p = p.parentElement) { if (getComputedStyle(p).overflowX !== 'visible') return true } return false }
      const wide = document.documentElement.clientWidth
      const widest = whenOpen > 0 ? [...document.querySelectorAll('body *')].filter((el) => el.getBoundingClientRect().right > wide + 1 && !inScroller(el))
        .sort((a, b) => b.getBoundingClientRect().right - a.getBoundingClientRect().right)[0] : null
      return { atRest, whenOpen, disclosures: all.length,
        widest: widest ? `${widest.tagName.toLowerCase()}${typeof widest.className === 'string' && widest.className ? '.' + widest.className.trim().split(/\s+/).join('.') : ''} ends at ${Math.round(widest.getBoundingClientRect().right)} px` : '' }
    })
    views++; opened += facts.disclosures
    if (facts.atRest > 0 || facts.whenOpen > 0) { bad++; console.log(`${name} at ${width} px: sideways ${facts.atRest} px as loaded, ${facts.whenOpen} px with its ${facts.disclosures} disclosures open; ${facts.widest}`) }
  }
  await context.close()
}
await browser.close()
console.log(`${views} page views (${names.length} pages, ${WIDTHS.length} widths), ${opened} disclosures opened; ${bad} scroll sideways`)
process.exit(bad ? 1 : 0)
