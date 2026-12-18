// The saved-study pages with real accounts (build step 3, increment 12), against checks/study_app.py.
//
// Usage: node checks/study_roles.mjs <output folder> --base http://127.0.0.1:<port> --study-folder <study_app.py's folder>
//        (--record <file> | --expect <file>)
//
// A. Each role (owner, viewer, uploader, and "newcomer" without a study) signs in through the real form and opens
//    my studies, the study, its committed and its staged batch, its history, its settings and its first
//    retained report, with JavaScript off (the controls the server writes, not those app.js draws). For every page: the HTTP status and every
//    control: each form (method, action, its fields' tag, type and name, and the words of its buttons; the CSRF
//    value is left out) and each link drawn as a button. --record writes that list (run it against the tree
//    before a change); --expect compares with it and fails on any difference.
// B. The owner, JavaScript on, clicks the header's "Sign out owner": the page that follows has no sign-out
//    button, and /studies/ then asks for sign-in.
// C. Sign-in follows a stored choice: with "dark" saved (the system light) and with "light" saved (the system
//    dark), the sign-in page is drawn in the saved theme at its first paint, has exactly one script (theme-init.js
//    with the page's nonce), keeps autocomplete="username" and "current-password", and has no CSP violation.
// Exit code 1 when a check fails. Writes report.json and pictures of C.
import { chromium } from 'playwright-core'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const args = process.argv.slice(2)
const out = args[0]
const option = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null)
const base = option('--base') || 'http://127.0.0.1:5941'
const record = option('--record')
const expect = option('--expect')
const PASSWORD = 'render-check-password' // the test word of study_app.py (a throwaway database)
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
mkdirSync(out, { recursive: true })

const failures = []
const check = (ok, what) => { if (!ok) failures.push(what); return ok }
const browser = await chromium.launch({ executablePath: CHROME, headless: true })

async function signIn (page, name) {
  await page.goto(`${base}/studies/login`)
  await page.fill('input[name="username"]', name)
  await page.fill('input[name="password"]', PASSWORD)
  await Promise.all([page.waitForNavigation(), page.click('main button[type="submit"]')])
}

// What the server writes as controls, in the order of the page.
const controls = () => ({
  forms: [...document.querySelectorAll('form')].map((form) => ({
    method: (form.getAttribute('method') || 'get').toLowerCase(),
    action: form.getAttribute('action'),
    fields: [...form.querySelectorAll('input, select, textarea')].map((field) =>
      `${field.tagName.toLowerCase()}:${field.getAttribute('type') || ''}:${field.getAttribute('name') || ''}`),
    buttons: [...form.querySelectorAll('button')].map((button) => button.textContent.trim().replace(/\s+/g, ' '))
  })),
  buttonLinks: [...document.querySelectorAll('a.button-link')].map((link) => `${link.textContent.trim()} -> ${link.getAttribute('href')}`)
})

// A
// study.txt of study_app.py's scratch folder (--study-folder) names the study and its batch.
const made = readFileSync(join(option('--study-folder'), 'study.txt'), 'utf8')
const study = Number(made.match(/study (\d+)/)[1])
const batch = Number(made.match(/batch (\d+)/)[1])
const staged = Number(made.match(/staged (\d+)/)[1])  // a batch staged and not committed
const seen = {}
for (const role of ['owner', 'viewer', 'uploader', 'newcomer']) {
  const context = await browser.newContext({ javaScriptEnabled: false, viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()
  await signIn(page, role)
  seen[role] = {}
  const paths = ['/studies/', `/studies/${study}`, `/studies/${study}/batches/${batch}`,
    `/studies/${study}/batches/${staged}`, `/studies/${study}/history`,
    `/studies/${study}/settings`]
  for (const path of paths) {
    const response = await page.goto(base + path)
    seen[role][path] = { status: response.status(), ...(await page.evaluate(controls)) }
  }
  const report = await page.goto(`${base}/studies/${study}/history`).then(() =>
    page.evaluate(() => document.querySelector('a[href*="/reports/"]')?.getAttribute('href')))
  if (report) {
    const response = await page.goto(base + report)
    seen[role]['first report'] = { status: response.status(), ...(await page.evaluate(controls)) }
  }
  await context.close()
}
if (record) writeFileSync(record, JSON.stringify(seen, null, 1))
if (expect) {
  const before = JSON.parse(readFileSync(expect, 'utf8'))
  for (const role of Object.keys(before)) {
    for (const path of Object.keys(before[role])) {
      check(JSON.stringify(before[role][path]) === JSON.stringify(seen[role]?.[path]),
        `A ${role} ${path}: the controls differ from the recorded list`)
    }
  }
  check(JSON.stringify(Object.keys(before)) === JSON.stringify(Object.keys(seen)), 'A: the same roles')
}

// B
{
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()
  await signIn(page, 'owner')
  await page.goto(`${base}/studies/${study}/history`)
  const signOut = page.locator('header form[action$="/studies/logout"] button')
  check(await signOut.count() === 1, 'B: one sign-out button, in the header')
  check((await signOut.textContent()).trim() === 'Sign out owner', 'B: its words')
  await Promise.all([page.waitForNavigation(), signOut.click()])
  check(await page.locator('form[action$="/studies/logout"]').count() === 0, 'B: no sign-out button after it')
  await page.goto(`${base}/studies/`)
  check(new URL(page.url()).pathname === '/studies/login', `B: /studies/ asks for sign-in (at ${page.url()})`)
  await context.close()
}

// C
const results = { A: seen, C: [] }
for (const [stored, system] of [['dark', 'light'], ['light', 'dark']]) {
  const context = await browser.newContext({ colorScheme: system, viewport: { width: 1440, height: 900 } })
  await context.addInitScript(({ value }) => {
    try { if (!sessionStorage.getItem('set')) { localStorage.setItem('ugs.appearance', value); sessionStorage.setItem('set', '1') } } catch {}
    window.__csp = []
    document.addEventListener('securitypolicyviolation', (event) => window.__csp.push(event.violatedDirective))
    // The theme at the first paint: the attribute as the body element appears.
    new MutationObserver((records, observer) => {
      if (document.body) { window.__firstTheme = document.documentElement.getAttribute('data-theme'); observer.disconnect() }
    }).observe(document, { childList: true, subtree: true })
  }, { value: stored })
  const page = await context.newPage()
  const response = await page.goto(`${base}/studies/login`)
  const nonce = response.headers()['content-security-policy'].match(/'nonce-([^']+)'/)[1]
  const facts = await page.evaluate(() => ({
    first: window.__firstTheme,
    theme: document.documentElement.getAttribute('data-theme'),
    scripts: [...document.scripts].map((s) => [s.getAttribute('nonce') === null ? null : 'nonce', s.getAttribute('src')]),
    nonces: [...document.scripts].map((s) => s.nonce),
    autocomplete: [...document.querySelectorAll('input[autocomplete]')].map((i) => `${i.name}:${i.getAttribute('autocomplete')}`),
    page: getComputedStyle(document.body).backgroundColor,
    token: getComputedStyle(document.documentElement).getPropertyValue('--page').trim(),
    csp: window.__csp
  }))
  results.C.push({ stored, system, ...facts })
  check(facts.first === stored && facts.theme === stored, `C stored ${stored}: drawn ${facts.first}/${facts.theme}`)
  check(JSON.stringify(facts.scripts) === JSON.stringify([['nonce', '/static/app/theme-init.js']]), `C stored ${stored}: one script`)
  check(facts.nonces[0] === nonce, `C stored ${stored}: the script carries the page's nonce`)
  check(JSON.stringify(facts.autocomplete) === JSON.stringify(['username:username', 'password:current-password']), `C stored ${stored}: autocomplete`)
  check(facts.csp.length === 0, `C stored ${stored}: no CSP violation`)
  await page.screenshot({ path: join(out, `sign_in_stored_${stored}.jpg`), type: 'jpeg', quality: 70 })
  await context.close()
}
await browser.close()

results.failures = failures
writeFileSync(join(out, 'report.json'), JSON.stringify(results, null, 1))
const pages = Object.values(seen).reduce((n, role) => n + Object.keys(role).length, 0)
console.log(`A: ${Object.keys(seen).length} roles, ${pages} pages${expect ? ' compared' : ''}${record ? ' recorded' : ''}; B: sign-out; C: ${results.C.length} sign-in pages`)
console.log(failures.length ? `FAILED (${failures.length}):\n  ${failures.join('\n  ')}` : 'all checks passed')
process.exit(failures.length ? 1 : 0)
