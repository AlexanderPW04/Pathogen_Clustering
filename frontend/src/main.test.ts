// app.js is loaded with "async" (templates/_app_scripts.html), so it can run before the browser has read the
// header. These tests start main.ts at both moments: while the page is still being read (the control's place
// does not exist yet) and after. The stylesheet import is left out; it has nothing to do with the timing.
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('./styles/app.css', () => ({}))

const PLACE = '<div class="shell-mount no-print" data-island="shell-controls"></div>'
const control = () => document.querySelector('.shell-mount button')  // the first button: the Appearance control
const buttons = () => [...document.querySelectorAll<HTMLElement>('.shell-mount button')].map((button) => button.textContent)

/** Starts main.ts afresh, as a page load does. `state` is what document.readyState reports at that moment. */
async function startApplicationScript(state: DocumentReadyState) {
  vi.resetModules()
  vi.spyOn(document, 'readyState', 'get').mockReturnValue(state)
  await import('./main')
}

afterEach(() => {
  vi.restoreAllMocks()
  document.body.innerHTML = ''
  for (const name of ['data-theme', 'data-theme-preference']) document.documentElement.removeAttribute(name)
  localStorage.clear()
})

describe('when the application script looks for the place of the header control', () => {
  it('arrives while the page is still being read: waits, then draws the control into the place read later', async () => {
    document.body.innerHTML = ''  // the browser has not reached the header yet
    await startApplicationScript('loading')
    expect(document.documentElement.getAttribute('data-theme-preference')).toBe('system')  // the theme does not wait

    document.body.innerHTML = `<header>${PLACE}</header>`  // now the browser has read the header
    await new Promise((resolve) => setTimeout(resolve, 30))
    expect(control()).toBeNull()  // still waiting for the browser's word that the page has been read

    document.dispatchEvent(new Event('DOMContentLoaded'))
    await vi.waitFor(() => expect(control()?.textContent).toBe('Appearance: System'))

    document.dispatchEvent(new Event('DOMContentLoaded'))  // a second such event draws nothing twice
    await new Promise((resolve) => setTimeout(resolve, 30))
    expect(buttons()).toEqual(['Appearance: System', 'Settings'])  // the two controls, once each
  })

  it.each(['interactive', 'complete'] as const)('arrives when the page has been read (%s): draws the control at once', async (state) => {
    document.body.innerHTML = `<header>${PLACE}</header>`
    await startApplicationScript(state)
    await vi.waitFor(() => expect(control()?.textContent).toBe('Appearance: System'))
  })

  // The server writes on the place whether saved studies are switched on (templates/_header.html); the Settings
  // dialog shows one sentence only then. Only the word "yes" counts.
  it.each([['yes', true], ['no', false], ['YES', false], ['true', false], ['', false], [null, false]] as const)(
    'tells the dialog whether saved studies are switched on (data-studies-enabled=%s: %s)', async (written, shown) => {
      const attribute = written === null ? '' : ` data-studies-enabled="${written}"`
      document.body.innerHTML = `<header>${PLACE.replace('></div>', attribute + '></div>')}</header>`
      await startApplicationScript('complete')
      await vi.waitFor(() => expect(buttons()).toEqual(['Appearance: System', 'Settings']))
      const settings = [...document.querySelectorAll<HTMLElement>('.shell-mount button')][1]
      settings.click()
      await vi.waitFor(() => expect(document.querySelector('[role="dialog"]')).not.toBeNull())
      const text = document.querySelector('[role="dialog"]')!.textContent!
      expect(text).toContain('Preferred Nextstrain dataset')
      expect(text.includes("A saved study's owner can add an optional Nextstrain link in Study settings.")).toBe(shown)
      settings.click()  // closed again, so the next test starts from a page without a dialog
    })

  it('finds no place (the sign-in page, were it ever to load the script): draws nothing and does not fail', async () => {
    document.body.innerHTML = '<header></header><main id="main"></main>'
    await startApplicationScript('complete')
    await new Promise((resolve) => setTimeout(resolve, 30))
    expect(document.querySelector('button')).toBeNull()
  })
})
