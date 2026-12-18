// The focus outline and the fill of a control that stands on a chart area, in light and in dark, in the installed
// Chrome (test tooling; never shipped). Ruling F22, confirmation C5: while a chart area was white in dark, the dark
// theme's pale focus colour was 1.7:1 there and needed a rule of its own. Since increment 10 (build step 4) the chart
// area is the chart paper of the theme (dark in dark), so the page's own focus outline and button colours are used
// there; this check still measures both against what is behind them. contrast_sweep.mjs cannot see this: the only
// such control, the button "Clear filters", appears when a chart's filters leave nothing to show.
// Usage: node checks/chart_focus.mjs <output folder> [--base URL] [--page results_combined]
//   The pages must be served by serve.py (default base http://127.0.0.1:5941). On the page's first chart every
//   number field is set far outside the data; the chart area then shows a sentence and the button. The Tab key
//   is pressed until the button has the focus, and its outline and its fill are measured against the chart area
//   behind it (3:1 or more each; the outline 2px solid). Writes one picture per theme. Exit code 1 on a failure.
import { chromium } from 'playwright-core'
import { existsSync, mkdirSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const NAME = option('--page', 'results_combined')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
mkdirSync(outDir, { recursive: true })

// Runs in the page, on the focused button: what its outline looks like and what lies behind it.
const FACTS = (button) => {
  const rgb = (text) => text.match(/[\d.]+/g).map(Number)
  const lum = (text) => { const [r, g, b] = rgb(text).slice(0, 3).map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b }
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return Math.round(((x + 0.05) / (y + 0.05)) * 100) / 100 }
  let behind = 'rgb(255, 255, 255)'
  for (let el = button.parentElement; el; el = el.parentElement) {
    const colour = getComputedStyle(el).backgroundColor, parts = rgb(colour)
    if (!(parts.length === 4 && parts[3] === 0)) { behind = colour; break }
  }
  const cs = getComputedStyle(button)
  return { text: button.textContent.trim(), focused: document.activeElement === button, focusVisible: button.matches(':focus-visible'),
    outline: `${cs.outlineWidth} ${cs.outlineStyle} ${cs.outlineColor}`, offset: cs.outlineOffset, behind, ratio: ratio(cs.outlineColor, behind),
    fill: cs.backgroundColor, fillRatio: ratio(cs.backgroundColor, behind),
    theme: document.documentElement.getAttribute('data-theme'), inChartArea: !!button.closest('.ichart-plot') }
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
let failures = 0
try {
  for (const theme of ['light', 'dark']) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: theme })
    const page = await context.newPage()
    await page.goto(`${BASE}/page/${NAME}`, { waitUntil: 'load' })
    const chart = page.locator('.ichart[data-chart]').first()
    await page.evaluate(() => document.querySelector('.ichart[data-chart]').parentElement.scrollIntoView({ block: 'center', behavior: 'instant' }))
    await page.waitForFunction(() => { const c = document.querySelector('.ichart[data-chart]'); return c && c.dataset.state && c.dataset.state !== 'loading' }, null, { timeout: 60000 })
    const fields = chart.locator('.ichart-toolbar input[type="number"]')
    const count = await fields.count()
    for (let i = 0; i < count; i++) { await fields.nth(i).fill('99999999'); await fields.nth(i).dispatchEvent('change') }
    await page.waitForTimeout(600)
    const button = chart.locator('.ichart-plot button').first()
    if (!count || !(await button.count())) {
      console.log(`${theme}: FAIL no button appeared in the chart area (${count} number fields were set)`)
      failures++; await context.close(); continue
    }
    await fields.nth(count - 1).focus()
    for (let i = 0; i < 12 && !(await button.evaluate((b) => document.activeElement === b)); i++) await page.keyboard.press('Tab')
    const facts = await button.evaluate(FACTS)
    const ok = facts.theme === theme && facts.inChartArea && facts.focused && facts.focusVisible && facts.outline.startsWith('2px solid')
      && facts.ratio >= 3 && facts.fillRatio >= 3
    if (!ok) failures++
    console.log(`${theme}: ${ok ? 'ok' : 'FAIL'} the focus outline of "${facts.text}" on the chart area is ${facts.ratio}:1, its fill ${facts.fillRatio}:1 (at least 3:1 each)`, JSON.stringify(facts))
    await button.scrollIntoViewIfNeeded()
    const box = await chart.locator('.ichart-plot').boundingBox()
    await page.screenshot({ path: path.join(outDir, `chart_focus_${theme}.png`), clip: { x: Math.max(0, box.x - 8), y: Math.max(0, box.y - 8), width: Math.min(box.width + 16, 1440), height: Math.min(box.height + 16, 500) } })
    await context.close()
  }
} finally {
  await browser.close()
}
console.log(failures ? `${failures} failure(s)` : '2 of 2 checks passed')
process.exitCode = failures ? 1 : 0
