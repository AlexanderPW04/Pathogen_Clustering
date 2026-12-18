// The upload page's data-type switch and its busy state in the installed Chrome (test tooling; never shipped).
// Usage: node checks/upload_modes.mjs <out folder> [--base URL]     (pages served by serve.py; default port 5941)
//   Build step 3, increment 5. On the rendered upload page, at 1440 and 360 px, light and dark:
//     A  JavaScript on: each of the four data types chosen by a click on its word shows exactly the fields, groups
//        and hints whose data-modes name it, hides the others, and leaves the file fields of the others disabled;
//        the badge of each shown field says Required, Recommended or Optional (or the page's own words); the arrow
//        keys move the choice like any radio group; nothing is sent and the address stays.
//     B  JavaScript off: every upload field, group and hint is shown (the page's noscript rule), none is
//        disabled, and the sentence "JavaScript is off, so every upload field is shown" is visible.
//     C  Sending the form (serve.py holds a POST for 4 seconds): the busy banner shows the page's own words
//        ("Working…", "Reviewing your files…" or a button's data-busy text) and a clock; no "%" and no progress
//        bar anywhere on the page; the banner stays inside the window and is at least 240 px wide at 360 px.
//   No page scrolls sideways at any point. Writes pictures; exit code 1 when a check fails.
import { chromium } from 'playwright-core'
import { existsSync, mkdirSync } from 'node:fs'
import path from 'node:path'

const [outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const MODES = ['auto', 'individual', 'pooled', 'combined']
mkdirSync(outDir, { recursive: true })
let checks = 0, failed = 0
const check = (ok, what) => { checks++; if (!ok) { failed++; console.log('FAIL ' + what) } }

// What the page shows: every block with data-modes, whether it is visible, and its file fields' state.
const STATE = () => [...document.querySelectorAll('#upload-form [data-modes]')].map((block) => ({
  // shown: not hidden by the switch (a block inside the closed "More optional files" disclosure counts as shown)
  modes: block.dataset.modes.split(' '), shown: ((el) => { for (; el; el = el.parentElement) if (getComputedStyle(el).display === 'none') return false; return true })(block),
  files: [...block.querySelectorAll('input[type=file]')].filter((input) => input.closest('[data-modes]') === block)
    .map((input) => ({ disabled: input.disabled })),
  badge: (block.querySelector('[data-badge]') && block.querySelector('[data-badge]').closest('[data-modes]') === block) ? block.querySelector('[data-badge]').textContent : null,
}))
const SIDEWAYS = () => document.documentElement.scrollWidth - document.documentElement.clientWidth

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
for (const theme of ['light', 'dark']) {
  for (const width of [1440, 360]) {
    const where = `${theme} ${width}`
    // A: JavaScript on
    const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: theme })
    const page = await context.newPage()
    const posts = []
    page.on('request', (r) => { if (r.method() === 'POST') posts.push(r.url()) })
    await page.goto(`${BASE}/page/upload`, { waitUntil: 'load' })
    await page.evaluate(() => document.fonts.ready)
    const address = page.url()
    for (const mode of MODES) {
      await page.locator(`.mode-option:has(input[value="${mode}"]) span`).click()
      const state = await page.evaluate(STATE)
      for (const block of state) {
        const wanted = block.modes.includes(mode)
        check(block.shown === wanted, `${where} A ${mode}: block for "${block.modes.join(' ')}" shown ${block.shown}`)
        for (const file of block.files) check(file.disabled === !wanted, `${where} A ${mode}: file field of "${block.modes.join(' ')}" disabled ${file.disabled}`)
        if (wanted && block.badge !== null) check(/^(Required|Recommended|Optional|Required without a register)$/.test(block.badge), `${where} A ${mode}: badge "${block.badge}"`)
      }
      check((await page.evaluate(SIDEWAYS)) === 0, `${where} A ${mode}: page scrolls sideways`)
      await page.screenshot({ path: path.join(outDir, `A_${mode}_${theme}_${width}.png`), fullPage: true })
    }
    // The arrow keys move the choice (a native radio group): from "Both" back to "Pooled data".
    await page.locator('input[name=intended_mode][value="combined"]').focus()
    await page.keyboard.press('ArrowLeft')
    check(await page.evaluate(() => document.querySelector('input[name=intended_mode]:checked').value === 'pooled'), `${where} A arrow key`)
    check(await page.evaluate(() => !document.querySelector('[data-modes="pooled"].mode-hint').hidden), `${where} A arrow key shows the pooled hint`)
    check(posts.length === 0 && page.url() === address, `${where} A: a choice sent nothing and kept the address`)
    // C: the busy state while the form is sent (serve.py holds the POST for 4 seconds); Auto-detect needs no file
    await page.locator('.mode-option:has(input[value="auto"]) span').click()
    await page.locator('#upload-form button[type=submit]').click()
    await page.waitForSelector('#working:not([hidden])', { timeout: 3000 }).catch(() => null)
    const banner = await page.evaluate(() => {
      const el = document.getElementById('working'), box = el.getBoundingClientRect()
      return { shown: !el.hidden && box.width > 0, text: el.innerText, left: box.left, right: box.right, width: box.width,
        percent: /\d\s*%/.test(document.body.innerText) || !!document.querySelector('progress, [role=progressbar]') }
    })
    check(banner.shown, `${where} C: the busy banner is shown`)
    check(/Working…|Reviewing|Uploading|Checking/.test(banner.text) && /\d+:\d\d|\d+ s/.test(banner.text) || banner.text.includes('Keep this page open'), `${where} C: banner words "${banner.text.slice(0, 80)}"`)
    check(!banner.percent, `${where} C: a percentage or a progress bar is on the page`)
    check(banner.left >= 0 && banner.right <= width && banner.width >= Math.min(240, width - 24), `${where} C: banner box ${Math.round(banner.left)}-${Math.round(banner.right)} (${Math.round(banner.width)} px)`)
    await page.screenshot({ path: path.join(outDir, `C_busy_${theme}_${width}.png`) })
    await context.close()
    // B: JavaScript off
    const off = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: theme, javaScriptEnabled: false })
    const plain = await off.newPage()
    await plain.goto(`${BASE}/page/upload`, { waitUntil: 'load' })
    const state = await plain.evaluate(STATE)
    check(state.length >= 8, `${where} B: ${state.length} blocks`)
    for (const block of state) {
      check(block.shown, `${where} B: block for "${block.modes.join(' ')}" hidden with JavaScript off`)
      for (const file of block.files) check(!file.disabled, `${where} B: a file field is disabled`)
    }
    check(await plain.evaluate(() => document.body.innerText.includes('JavaScript is off, so every upload field is shown')), `${where} B: the noscript sentence`)
    check((await plain.evaluate(SIDEWAYS)) === 0, `${where} B: page scrolls sideways`)
    await plain.screenshot({ path: path.join(outDir, `B_nojs_${theme}_${width}.png`), fullPage: true })
    await off.close()
  }
}
await browser.close()
console.log(`${checks - failed} of ${checks} checks passed`)
process.exit(failed ? 1 : 0)
