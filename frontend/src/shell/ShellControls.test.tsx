// The header island, drawn into an empty mount in a jsdom page. jsdom has no layout and no real focus ring, so
// where the menu appears, how it looks, the Tab order and the colours are checked in Chrome
// (checks/appearance_control.mjs). Here: what is drawn, what a choice does, and what must never be there.
// These tests are about the Appearance control, the island's first button; the Settings button beside it and
// its dialog are tested in SettingsDialog.test.tsx.
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { STORAGE_KEY, applyTheme } from '../appearance/core'
import { ShellControls } from './ShellControls'

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
// Radix measures the button with a ResizeObserver, which jsdom does not have.
vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })

const html = document.documentElement
let mount: HTMLElement
let root: Root

const button = () => mount.querySelector('button') as HTMLButtonElement  // the first one: the Appearance control
const menu = () => document.querySelector<HTMLElement>('[role="menu"]')
const items = () => [...document.querySelectorAll<HTMLElement>('[role="menuitemradio"]')]
const item = (label: string) => items().find((element) => element.textContent === label) as HTMLElement
/** Runs one step, lets React draw, and then waits for Radix's zero-delay timers (it gives the focus back to the
 *  button in one). Without the second wait such a timer would fire in the middle of the next step. */
async function step(action: () => void) {
  await act(async () => { action() })
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)) })
}
/** A key goes to the element that has the focus, as it does for a person at the keyboard. */
const press = (element: HTMLElement, key: string) =>
  step(() => {
    if (!element.contains(document.activeElement)) element.focus()
    element.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
  })
const click = (element: HTMLElement) => step(() => element.click())

beforeEach(async () => {
  localStorage.clear()
  applyTheme(document, 'light', 'system')  // what theme-init.js has set before app.js runs
  document.body.innerHTML = '<header><div class="shell-mount no-print" data-island="shell-controls"></div></header>'
  mount = document.querySelector('.shell-mount') as HTMLElement
  root = createRoot(mount)
  await step(() => root.render(<ShellControls />))
})

afterEach(async () => {
  await step(() => root.unmount())
  vi.restoreAllMocks()
})

describe('the header island', () => {
  it('draws one button that names the current choice, and follows a change made elsewhere', async () => {
    // Two buttons in the island: this control, then Settings.
    expect([...mount.querySelectorAll('button')].map((element) => element.textContent)).toEqual(['Appearance: System', 'Settings'])
    expect(button().textContent).toBe('Appearance: System')
    expect(button().getAttribute('aria-haspopup')).toBe('menu')
    expect(button().getAttribute('aria-expanded')).toBe('false')
    expect(menu()).toBeNull()  // closed until asked for
    await step(() => applyTheme(document, 'dark', 'dark'))  // e.g. theme-init.js after another tab's choice
    expect(button().textContent).toBe('Appearance: Dark')
    await step(() => applyTheme(document, 'light', 'light'))
    expect(button().textContent).toBe('Appearance: Light')
  })

  it('drawing the control writes nothing to storage', () => {
    expect({ ...localStorage }).toEqual({})
  })

  it('opens a menu with the three choices and the sentence about where the choice is kept', async () => {
    await press(button(), 'Enter')
    expect(button().getAttribute('aria-expanded')).toBe('true')
    expect(menu()).not.toBeNull()
    expect(items().map((element) => element.textContent)).toEqual(['Light', 'Dark', 'System'])
    expect(items().map((element) => element.getAttribute('aria-checked'))).toEqual(['false', 'false', 'true'])
    const note = document.getElementById(menu()!.getAttribute('aria-describedby') as string)
    expect(note?.textContent).toBe('Saved in this browser.')
    expect(menu()!.contains(note)).toBe(true)
    expect(menu()!.getAttribute('aria-labelledby')).toBe(button().id)  // the menu is named by its button
    expect(menu()!.classList.contains('no-print')).toBe(true)
  })

  it('every button is type="button", and there is no form or field anywhere, closed or open', async () => {
    const check = () => {
      for (const element of document.querySelectorAll('button')) expect(element.getAttribute('type')).toBe('button')
      expect(document.querySelectorAll('form, input, select, textarea, a[href], iframe')).toHaveLength(0)
    }
    check()
    await press(button(), 'Enter')
    expect(menu()).not.toBeNull()
    check()
  })

  it('choosing with a click applies the choice, saves only the key, closes the menu and renames the button', async () => {
    const written = vi.spyOn(Storage.prototype, 'setItem')
    await press(button(), 'Enter')
    await click(item('Dark'))
    expect([html.getAttribute('data-theme'), html.getAttribute('data-theme-preference')]).toEqual(['dark', 'dark'])
    expect(written.mock.calls).toEqual([[STORAGE_KEY, 'dark']])
    expect(menu()).toBeNull()
    expect(button().textContent).toBe('Appearance: Dark')
    await press(button(), 'Enter')  // the menu now marks Dark
    expect(items().map((element) => element.getAttribute('aria-checked'))).toEqual(['false', 'true', 'false'])
  })

  it('choosing with the keyboard does the same, and Escape closes the menu without a choice', async () => {
    const written = vi.spyOn(Storage.prototype, 'setItem')
    await press(button(), 'ArrowDown')  // also opens the menu
    expect(menu()).not.toBeNull()
    await press(menu()!, 'Escape')
    expect(menu()).toBeNull()
    expect(written).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(button())  // focus is back on the button
    await press(button(), ' ')
    await press(item('Light'), 'Enter')
    expect([html.getAttribute('data-theme'), html.getAttribute('data-theme-preference')]).toEqual(['light', 'light'])
    expect(written.mock.calls).toEqual([[STORAGE_KEY, 'light']])
    expect(button().textContent).toBe('Appearance: Light')
  })

  it('choosing makes no request, submits nothing and adds no history entry', async () => {
    const requests = [vi.spyOn(XMLHttpRequest.prototype, 'open'), vi.fn()]
    vi.stubGlobal('fetch', requests[1])
    const submitted = vi.fn()
    document.addEventListener('submit', submitted)
    const entries = history.length
    await press(button(), 'Enter')
    await click(item('Dark'))
    await press(button(), 'Enter')
    await click(item('System'))
    for (const spy of requests) expect(spy).not.toHaveBeenCalled()
    expect(submitted).not.toHaveBeenCalled()
    expect(history.length).toBe(entries)
    document.removeEventListener('submit', submitted)
    vi.unstubAllGlobals()
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  })
})
