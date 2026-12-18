// What every rendered page says and asks for, as plain text files (test tooling; never shipped).
// Usage: node checks/page_facts.mjs <render output folder> <facts folder> [--base URL] [--only a,b]
//   The pages must be served by serve.py (default base http://127.0.0.1:5941). Each page is opened in the installed
//   Chrome with JavaScript OFF, so the facts are those of the server-written page: nothing a script draws (the
//   header control, the interactive charts) is in them. One file <page>.txt per page holds, in this order:
//     TITLE      the <title> text
//     HEADINGS   every h1 to h6 in document order, with its level
//     LINKS      every <a href>: the href as written, and its text
//     FORMS      every <form>: method, action, enctype, whether it holds the _csrf field, then every field
//                (tag, type, name, value, and the words checked, required, disabled, multiple when set)
//     TABLES     every <table>: its header cells and its number of rows, then every row's cells (build step 3)
//     IMAGES     every <img>: its address (a data address as its kind only) and its alt text (build step 3)
//     REFERENCES every label "for", aria-labelledby, -describedby, -controls, -owns and in-page link: the id it
//                names and the tag of the element with that id, or MISSING (build step 3)
//     VISIBLE TEXT at 1440 px and at 360 px   what Chrome shows (innerText), one line per line
//     ALL TEXT   every piece of text in <body>, also inside closed or hidden parts (scripts and styles left out)
//   Compare two fact folders with any text diff (for example "diff -r before after").
//   Values that differ from one run to the next are written as a word in angle brackets, so that two renders of
//   the same tree give the same files: the _csrf value and the "token" value of a staged upload (<set> or
//   <empty>), the random part of a result address (/results/<id>/...), the clock time at which a page or a
//   record was made ("2026-12-09 07:16" becomes "<clock time>"; dates without a clock time stay), and the
//   size and hash of a report file made during the run ("(<size> bytes, SHA-256 <hash>...)").
import { chromium } from 'playwright-core'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const [renderDir, outDir, ...rest] = process.argv.slice(2)
const option = (name, fallback) => { const i = rest.indexOf(name); return i < 0 ? fallback : rest[i + 1] }
const BASE = option('--base', 'http://127.0.0.1:5941')
const only = option('--only', '')
const pageIndex = JSON.parse(readFileSync(path.join(renderDir, 'pages', 'index.json'), 'utf8'))
const names = Object.keys(pageIndex).filter((n) => !n.startsWith('_') && (!only || only.split(',').includes(n)))
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)

// Runs in the page. Returns the lines of every section except the visible text.
const FACTS = `(() => {
  const clean = (text) => (text || '').replace(/\\s+/g, ' ').trim()
  // A result's address holds a random id: /results/<id>/..., /literature/status/<id>, ?token=<id>
  const address = (value) => value === null ? '(none)' : value
    .replace(/(\\/results\\/)[A-Za-z0-9_-]{8,}/g, '$1<id>')
    .replace(/(\\/download\\/)[A-Za-z0-9_-]{8,}/g, '$1<id>')  /* the legacy pages' downloads (build step 3) */
    .replace(/(\\/(?:status|progress)\\/)[A-Za-z0-9_-]{8,}/g, '$1<id>')
    .replace(/([?&]token=)[A-Za-z0-9_-]{8,}/g, '$1<id>')
  const VOLATILE = new Set(['_csrf', 'token', 'progress_id'])
  const lines = []
  lines.push('== TITLE', clean(document.title))
  lines.push('== HEADINGS')
  for (const h of document.querySelectorAll('h1, h2, h3, h4, h5, h6')) lines.push(h.tagName.toLowerCase() + ' ' + clean(h.textContent))
  lines.push('== LINKS')
  for (const a of document.querySelectorAll('a[href]')) lines.push(address(a.getAttribute('href')) + ' | ' + clean(a.textContent))
  lines.push('== FORMS')
  let number = 0
  for (const form of document.querySelectorAll('form')) {
    number += 1
    lines.push('form ' + number + ': method=' + (form.getAttribute('method') || '(none)') + ' action=' + address(form.getAttribute('action')) +
      ' enctype=' + (form.getAttribute('enctype') || '(none)') + ' csrf=' + (form.querySelector('input[name="_csrf"]') ? 'yes' : 'no'))
    for (const field of form.elements) {
      const name = field.getAttribute('name')
      let value = field.getAttribute('value')
      if (name && VOLATILE.has(name)) value = value ? '<set>' : '<empty>'
      const flags = ['checked', 'required', 'disabled', 'multiple', 'readonly'].filter((flag) => field.hasAttribute(flag))
      const options = field.tagName === 'SELECT' ? ' options=[' + [...field.options].map((o) => o.value + (o.hasAttribute('selected') ? '*' : '')).join(', ') + ']' : ''
      const formaction = field.hasAttribute('formaction') ? ' formaction=' + address(field.getAttribute('formaction')) : ''
      lines.push('  ' + field.tagName.toLowerCase() + ' type=' + (field.getAttribute('type') || '(none)') + ' name=' + (name === null ? '(none)' : name) +
        (value === null ? '' : ' value=' + address(value)) + options + formaction + (flags.length ? ' ' + flags.join(' ') : '') +
        (/^(BUTTON)$/.test(field.tagName) ? ' text=' + clean(field.textContent) : ''))
    }
  }
  // Fields that stand outside every form (none is expected to post; listed so that one cannot appear unseen).
  for (const field of document.querySelectorAll('input, select, textarea, button')) {
    if (!field.form) lines.push('outside a form: ' + field.tagName.toLowerCase() + ' type=' + (field.getAttribute('type') || '(none)') +
      ' name=' + (field.getAttribute('name') || '(none)') + ' text=' + clean(field.textContent).slice(0, 80))
  }
  lines.push('== TABLES')
  number = 0
  for (const table of document.querySelectorAll('table')) {
    number += 1
    lines.push('table ' + number + ': ' + table.rows.length + ' rows; headers: ' + [...table.querySelectorAll('th')].map((th) => clean(th.textContent)).join(' | '))
    for (const row of table.rows) lines.push('  | ' + [...row.cells].map((cell) => clean(cell.textContent)).join(' | '))
  }
  // Build step 3: every image with its alternative text, and every id that a label, an aria attribute or an
  // in-page link points at, with whether an element of that id exists.
  lines.push('== IMAGES')
  for (const img of document.querySelectorAll('img')) {
    const src = img.getAttribute('src') || ''
    lines.push('img ' + (src.startsWith('data:') ? src.slice(0, src.indexOf(',') + 1) + '...' : address(src)) +
      ' alt=' + (img.hasAttribute('alt') ? JSON.stringify(img.getAttribute('alt')) : '(none)'))
  }
  lines.push('== REFERENCES')
  const target = (id) => { const found = document.getElementById(id); return found ? found.tagName.toLowerCase() : 'MISSING' }
  for (const el of document.querySelectorAll('label[for], [aria-labelledby], [aria-describedby], [aria-controls], [aria-owns], a[href^="#"]')) {
    const name = el.tagName.toLowerCase()
    if (el.matches('label[for]')) lines.push(name + ' for=' + el.htmlFor + ' -> ' + target(el.htmlFor))
    for (const attr of ['aria-labelledby', 'aria-describedby', 'aria-controls', 'aria-owns']) {
      for (const id of (el.getAttribute(attr) || '').split(/\\s+/).filter(Boolean)) lines.push(name + ' ' + attr + '=' + id + ' -> ' + target(id))
    }
    const href = el.getAttribute('href')
    if (href && href.startsWith('#') && href.length > 1) lines.push(name + ' href=' + href + ' -> ' + target(decodeURIComponent(href.slice(1))))
  }
  lines.push('== ALL TEXT')
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.parentElement.closest('script, style')) continue
    const text = clean(node.nodeValue)
    if (text) lines.push(text)
  }
  return lines })()`
const VISIBLE = `document.body.innerText.split('\\n').map((line) => line.replace(/\\s+/g, ' ').trim()).filter(Boolean)`

mkdirSync(outDir, { recursive: true })
const browser = await chromium.launch({ executablePath: CHROME, headless: true })
try {
  for (const name of names) {
    const lines = ['PAGE ' + name + ' (' + pageIndex[name].how + '; HTTP ' + pageIndex[name].status + ')']
    for (const width of [1440, 360]) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, javaScriptEnabled: false })
      const page = await context.newPage()
      await page.goto(`${BASE}/page/${name}`, { waitUntil: 'load' })
      if (width === 1440) lines.push(...(await page.evaluate(FACTS)))
      const visible = await page.evaluate(VISIBLE)
      lines.splice(lines.indexOf('== ALL TEXT'), 0, `== VISIBLE TEXT at ${width} px`, ...visible)  // before ALL TEXT
      await context.close()
    }
    const text = lines.join('\n')
      .replace(/\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?::\d{2})?/g, '<clock time>')
      .replace(/\([\d,]+ bytes, SHA-256 [0-9a-f]+/g, '(<size> bytes, SHA-256 <hash>')
    writeFileSync(path.join(outDir, name + '.txt'), text + '\n')
    console.log(name, lines.length, 'lines')
  }
} finally {
  await browser.close()
}
