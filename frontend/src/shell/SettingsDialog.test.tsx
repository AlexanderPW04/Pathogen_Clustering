// The Settings button and its dialog, drawn into an empty mount in a jsdom page (as ShellControls.test.tsx does
// for the Appearance control). Three things are proved here:
//   1. the dialog opens and closes as a dialog should, and holds the words of DESIGN.md section 3.4;
//   2. its Appearance group and the header menu are two views of ONE choice (appearance/store.ts);
//   3. every planned setting is text that does nothing: every element of every planned group is clicked and
//      keyed while every way of doing something is watched.
// jsdom has no layout: where the dialog stands, its size, the colours and the real Tab key are checked in Chrome
// (checks/settings_dialog.mjs), which also records every request the browser makes.
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { STORAGE_KEY, applyTheme } from '../appearance/core'
import plannedRowSource from './PlannedRow.tsx?raw'
import plannedListSource from './planned.ts?raw'
import { PLANNED_GROUPS } from './planned'
import { ShellControls } from './ShellControls'

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
// Radix measures the menu's button with a ResizeObserver, which jsdom does not have.
vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })

const html = document.documentElement
const NEXTSTRAIN_NOTE = "A saved study's owner can add an optional Nextstrain link in Study settings."
let mount: HTMLElement
let root: Root

const headerButton = (name: string) =>
  [...mount.querySelectorAll('button')].find((b) => !b.closest('[role="dialog"]') && b.textContent!.startsWith(name)) as HTMLButtonElement
const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]')
const closeButton = () => dialog()!.querySelector('button[aria-label="Close"]') as HTMLButtonElement
/** The part under the title row: the one that scrolls, a named region (ruling F23 item 5). */
const scrollPart = () => dialog()!.querySelector('[role="region"]') as HTMLElement
const radios = () => [...dialog()!.querySelectorAll<HTMLElement>('[role="radio"]')]
const radio = (label: string) => radios().find((element) => element.textContent === label) as HTMLElement
const checked = () => radios().map((element) => element.getAttribute('aria-checked'))
const plannedRows = () => [...dialog()!.querySelectorAll<HTMLElement>('[role="group"][aria-disabled="true"]')]
/** The four planned groups: each a heading and its rows. (The first group of the dialog is Appearance.) */
const plannedGroups = () => [...dialog()!.querySelectorAll<HTMLElement>('.shell-dialog-group')].slice(1)
const menuItems = () => [...document.querySelectorAll<HTMLElement>('[role="menuitemradio"]')]

/** Runs one step, lets React draw, and then waits for Radix's zero-delay timers (it gives the focus back to the
 *  button in one). Without the second wait such a timer would fire in the middle of the next step. */
async function step(action: () => void) {
  await act(async () => { action() })
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)) })
}
const click = (element: HTMLElement) => step(() => element.click())
/** A key goes to the element that has the focus, as it does for a person at the keyboard. */
const press = (element: HTMLElement, key: string, more: KeyboardEventInit = {}) =>
  step(() => {
    if (!element.contains(document.activeElement)) element.focus()
    element.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...more }))
  })
async function draw(savedStudies?: boolean) {
  root = createRoot(mount)
  await step(() => root.render(savedStudies === undefined ? <ShellControls /> : <ShellControls savedStudies={savedStudies} />))
}
const openSettings = () => click(headerButton('Settings'))

/** What React was told to do with an element's events: the names of its handler properties (onClick, ...). */
function handlersOf(element: Element): string[] {
  const key = Object.keys(element).find((name) => name.startsWith('__reactProps$'))
  const props = key ? (element as unknown as Record<string, Record<string, unknown>>)[key] : {}
  return Object.keys(props).filter((name) => /^on[A-Z]/.test(name))
}

beforeEach(async () => {
  localStorage.clear()
  applyTheme(document, 'light', 'system')  // what theme-init.js has set before app.js runs
  document.body.innerHTML = '<header><div class="shell-mount no-print" data-island="shell-controls"></div></header><main id="main"><input name="typed" value="kept"></main>'
  mount = document.querySelector('.shell-mount') as HTMLElement
  await draw(true)
})

afterEach(async () => {
  await step(() => root.unmount())
  vi.restoreAllMocks()
})

describe('the Settings button and its dialog', () => {
  it('the header has two buttons, Appearance and Settings, and no dialog until it is asked for', () => {
    expect([...mount.querySelectorAll('button')].map((b) => b.textContent)).toEqual(['Appearance: System', 'Settings'])
    expect(headerButton('Settings').getAttribute('type')).toBe('button')
    expect(headerButton('Settings').getAttribute('aria-haspopup')).toBe('dialog')
    expect(headerButton('Settings').getAttribute('aria-expanded')).toBe('false')
    expect(dialog()).toBeNull()
    // None of the dialog's words is in the page before it is opened.
    expect(document.body.textContent).not.toContain('Planned')
    expect({ ...localStorage }).toEqual({})
  })

  it('opens a dialog named "Settings" with its sentence; the focus moves into it', async () => {
    headerButton('Settings').focus()
    await openSettings()
    expect(headerButton('Settings').getAttribute('aria-expanded')).toBe('true')
    const box = dialog()!
    expect(box).not.toBeNull()
    expect(mount.contains(box)).toBe(true)  // drawn in the header's own element: print and the busy script leave it alone
    expect(document.getElementById(box.getAttribute('aria-labelledby')!)!.textContent).toBe('Settings')
    expect(box.getAttribute('aria-modal')).toBe('true')
    expect(document.getElementById(box.getAttribute('aria-describedby')!)!.textContent)
      .toBe('Appearance works now. The settings marked Planned do nothing yet.')
    expect(box.contains(document.activeElement)).toBe(true)
    // The close control is an icon, so its name is written on the button.
    expect(closeButton().textContent).toBe('')
    expect(closeButton().querySelector('svg')!.getAttribute('aria-hidden')).toBe('true')
    // The group headings, in order.
    expect([...box.querySelectorAll('h3')].map((h) => h.textContent))
      .toEqual(['Appearance', 'Display defaults', 'Reports and exports', 'Updates and notifications', 'External analysis'])
  })

  it('Escape closes it and the focus returns to the Settings button; so does the close button', async () => {
    headerButton('Settings').focus()
    await openSettings()
    await press(dialog()!, 'Escape')
    expect(dialog()).toBeNull()
    expect(document.activeElement).toBe(headerButton('Settings'))
    await openSettings()
    await click(closeButton())
    expect(dialog()).toBeNull()
    expect(document.activeElement).toBe(headerButton('Settings'))
    expect(headerButton('Settings').getAttribute('aria-expanded')).toBe('false')
  })

  it('the Tab key stays inside the open dialog', async () => {
    await openSettings()
    // The close button, the part that scrolls (ruling F23 item 5), then the radio group (its chosen segment).
    const stops = [closeButton(), scrollPart(), radio('System')]
    await step(() => stops[2].focus())
    await press(stops[2], 'Tab')  // from the last stop: round to the first
    expect(document.activeElement).toBe(stops[0])
    await press(stops[0], 'Tab', { shiftKey: true })  // and back from the first to the last
    expect(document.activeElement).toBe(stops[2])
    // Nothing else in the dialog can be stopped on: the planned rows are text. (The radio group itself is in the
    // list because Radix lets it take the focus only to hand it to its chosen segment.)
    const reachable = [...dialog()!.querySelectorAll<HTMLElement>('*')].filter((element) => element.tabIndex >= 0)
    expect(reachable).toEqual([closeButton(), scrollPart(), dialog()!.querySelector('[role="radiogroup"]'), radio('System')])
  })

  it('the part under the title row is a named region and a Tab stop, so the keyboard can scroll it; it does nothing itself', async () => {
    headerButton('Settings').focus()
    await openSettings()
    // The focus still starts on the close button.
    expect(document.activeElement).toBe(closeButton())
    const part = scrollPart()
    expect(part.getAttribute('role')).toBe('region')
    expect(part.getAttribute('aria-label')).toBe('All settings')  // its own name; not a word shown on the page
    expect(part.tabIndex).toBe(0)
    expect(part.classList.contains('shell-dialog-body')).toBe(true)  // the rule that makes it scroll (shell.css)
    expect(handlersOf(part)).toEqual([])  // the browser scrolls it; no key of its own
    // It holds every group: Appearance and the four planned ones; the title row is outside it.
    expect(part.querySelectorAll('.shell-dialog-group')).toHaveLength(5)
    expect(part.contains(closeButton())).toBe(false)
    // Keys pressed on it change nothing: no choice, no row, nothing stored.
    for (const key of ['ArrowDown', 'PageDown', 'End', 'Home', 'ArrowUp', ' ']) await press(part, key)
    expect(checked()).toEqual(['false', 'false', 'true'])
    expect({ ...localStorage }).toEqual({})
    expect(dialog()).not.toBeNull()
    // The arrow keys of the Appearance segments are still theirs.
    await press(radio('System'), 'ArrowLeft')
    expect(checked()).toEqual(['false', 'true', 'false'])
    // Escape from the region closes the dialog and gives the focus back to "Settings".
    await press(scrollPart(), 'Escape')
    expect(dialog()).toBeNull()
    expect(document.activeElement).toBe(headerButton('Settings'))
  })

  it('holds one working group, Appearance: the three choices of the header menu and where the choice is kept', async () => {
    await openSettings()
    const group = dialog()!.querySelector('[role="radiogroup"]')!
    expect(document.getElementById(group.getAttribute('aria-labelledby')!)!.textContent).toBe('Appearance')
    expect(radios().map((element) => element.textContent)).toEqual(['Light', 'Dark', 'System'])
    expect(checked()).toEqual(['false', 'false', 'true'])
    const text = dialog()!.textContent!
    expect(text).toContain("System follows your device's light or dark setting.")
    expect(text).toContain('Saved in this browser only. Other browsers and devices keep their own choice.')
  })

  it('every button of the dialog is type="button"; it has no form, field or link, and no Save button', async () => {
    await openSettings()
    const buttons = [...dialog()!.querySelectorAll('button')]
    expect(buttons.map((b) => b.getAttribute('aria-label') ?? b.textContent)).toEqual(['Close', 'Light', 'Dark', 'System'])
    for (const element of buttons) expect(element.getAttribute('type')).toBe('button')
    expect(document.querySelectorAll('.shell-mount form, .shell-mount input, .shell-mount select, .shell-mount textarea, .shell-mount a, .shell-mount iframe')).toHaveLength(0)
    expect(dialog()!.textContent).not.toMatch(/\b(Save|Saved!|Apply|Submit|Update|Done|OK)\b(?! in this browser)/)
    expect(dialog()!.querySelectorAll('[role="button"], [role="switch"], [role="checkbox"], [role="combobox"], [role="status"], [role="alert"]')).toHaveLength(0)
  })
})

describe('the Appearance group of the dialog and the header menu share one choice', () => {
  it('a choice made in the dialog applies at once, saves only the key, and shows in the header button and its menu', async () => {
    const written = vi.spyOn(Storage.prototype, 'setItem')
    await openSettings()
    await click(radio('Dark'))
    expect([html.getAttribute('data-theme'), html.getAttribute('data-theme-preference')]).toEqual(['dark', 'dark'])
    expect(written.mock.calls).toEqual([[STORAGE_KEY, 'dark']])
    expect({ ...localStorage }).toEqual({ [STORAGE_KEY]: 'dark' })
    expect(checked()).toEqual(['false', 'true', 'false'])
    expect(dialog()).not.toBeNull()  // choosing does not close the dialog
    expect(headerButton('Appearance').textContent).toBe('Appearance: Dark')  // the header shows it while the dialog is open
    await click(closeButton())
    await press(headerButton('Appearance'), 'Enter')
    expect(menuItems().map((element) => element.getAttribute('aria-checked'))).toEqual(['false', 'true', 'false'])
  })

  it('a choice made in the header menu shows in the dialog', async () => {
    await press(headerButton('Appearance'), 'Enter')
    await click(menuItems().find((element) => element.textContent === 'Light')!)
    await openSettings()
    expect(checked()).toEqual(['true', 'false', 'false'])
  })

  it('a choice made elsewhere (another tab, the system) shows in the open dialog at once', async () => {
    await openSettings()
    await step(() => applyTheme(document, 'dark', 'dark'))  // what theme-init.js does after another tab's choice
    expect(checked()).toEqual(['false', 'true', 'false'])
  })

  it('the arrow keys choose, as in any radio group', async () => {
    const written = vi.spyOn(Storage.prototype, 'setItem')
    await openSettings()
    radio('System').focus()
    await press(radio('System'), 'ArrowLeft')
    // Radix moves the focus to the neighbour and chooses it, as a browser does for radio buttons.
    expect(document.activeElement).toBe(radio('Dark'))
    expect(checked()).toEqual(['false', 'true', 'false'])
    expect(written.mock.calls).toEqual([[STORAGE_KEY, 'dark']])
  })

  it('choosing in the dialog writes one key and makes no request, no element and no history entry', async () => {
    await openSettings()
    const written = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {})
    const opened = vi.spyOn(XMLHttpRequest.prototype, 'open')
    const fetched = vi.fn(), beacon = vi.fn(), image = vi.fn()
    vi.stubGlobal('fetch', fetched)
    vi.stubGlobal('Image', image)
    Object.defineProperty(navigator, 'sendBeacon', { value: beacon, configurable: true })
    const submitted = vi.fn()
    document.addEventListener('submit', submitted)
    const entries = history.length
    await click(radio('Dark'))
    await click(radio('Light'))
    await click(radio('System'))
    expect(written.mock.calls).toEqual([[STORAGE_KEY, 'dark'], [STORAGE_KEY, 'light'], [STORAGE_KEY, 'system']])
    for (const spy of [opened, fetched, beacon, image, submitted]) expect(spy).not.toHaveBeenCalled()
    expect(history.length).toBe(entries)
    expect(sessionStorage.length).toBe(0)
    expect(document.cookie).toBe('')
    expect((document.querySelector('main input') as HTMLInputElement).value).toBe('kept')
    document.removeEventListener('submit', submitted)
    Reflect.deleteProperty(navigator, 'sendBeacon')
    vi.unstubAllGlobals()
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  })
})

describe('the planned settings', () => {
  it('are the list of planned.ts, in order: every row has its name, the word "Planned" and its purpose', async () => {
    await openSettings()
    const listed = PLANNED_GROUPS.flatMap((group) => group.settings)
    expect(PLANNED_GROUPS.map((group) => group.title)).toEqual(['Display defaults', 'Reports and exports', 'Updates and notifications', 'External analysis'])
    expect(PLANNED_GROUPS.map((group) => group.settings.length)).toEqual([5, 3, 3, 1])
    expect(plannedGroups().map((group) => group.querySelector('h3')!.textContent)).toEqual(PLANNED_GROUPS.map((group) => group.title))
    expect(plannedGroups().map((group) => group.querySelectorAll('[role="group"]').length)).toEqual([5, 3, 3, 1])
    const rows = plannedRows()
    expect(rows).toHaveLength(12)
    rows.forEach((row, index) => {
      // Named by the setting, described by its purpose, and marked as not available.
      expect(document.getElementById(row.getAttribute('aria-labelledby')!)!.textContent).toBe(listed[index].name)
      expect(document.getElementById(row.getAttribute('aria-describedby')!)!.textContent).toBe(listed[index].purpose)
      // Exactly one "Planned" on the row, as visible text (not a title or a label for assistive tools only).
      expect([...row.querySelectorAll('span')].filter((span) => span.textContent === 'Planned')).toHaveLength(1)
      expect(row.textContent!.split('Planned')).toHaveLength(2)
      expect(row.querySelector('[title], [hidden]')).toBeNull()
    })
    // "Planned" stands on the planned rows and in the dialog's opening sentence, and nowhere in the working group.
    expect(dialog()!.textContent!.split('Planned')).toHaveLength(12 + 1 + 1)
    expect(dialog()!.querySelector('.shell-dialog-group')!.textContent).not.toContain('Planned')
  })

  it('the wording is that of the design, word for word', () => {
    expect(PLANNED_GROUPS.flatMap((group) => group.settings.map((setting) => [setting.name, setting.purpose]))).toEqual([
      ['Default study or landing view', 'Open a chosen study or page first, instead of the upload page.'],
      ['Default reporting period', 'Start every overview with the same date range.'],
      ['Preferred date format', 'Choose how dates are written on pages and in tables.'],
      ['Display timezone', 'Show times in a chosen time zone instead of UTC.'],
      ['Table density and default columns', 'Choose compact or regular table rows and which columns show first.'],
      ['Preferred export format', 'Pick the format offered first when you download a chart or table.'],
      ['Default figure size', 'Set the width and height of downloaded chart images.'],
      ['Report heading and branding', "Add your organization's name to downloaded reports."],
      ['Refresh interval', "Reload a study's overview automatically at a chosen interval."],
      ['Analysis-completion notifications', 'Tell you when a long analysis has finished.'],
      ['Reporting digest', 'Send a regular summary of new results.'],
      ['Preferred Nextstrain dataset', 'Choose one Nextstrain dataset to open from one-off analyses.'],
    ])
    // One setting has a second sentence, and no setting is a security switch.
    expect(PLANNED_GROUPS.flatMap((group) => group.settings).filter((setting) => setting.withSavedStudies).map((setting) => [setting.name, setting.withSavedStudies]))
      .toEqual([['Preferred Nextstrain dataset', NEXTSTRAIN_NOTE]])
    expect(JSON.stringify(PLANNED_GROUPS)).not.toMatch(/security|password|two-factor|remember me/i)
  })

  it('clicking and pressing keys on every element of every planned group does nothing at all', async () => {
    await openSettings()
    const elements = plannedGroups().flatMap((group) => [group, ...group.querySelectorAll<HTMLElement>('*')])
    expect(elements.length).toBeGreaterThan(12 * 5)  // each row: the group, two paragraphs, two spans
    expect(elements.filter((element) => element.textContent === NEXTSTRAIN_NOTE)).toHaveLength(1)  // the extra sentence is tried too

    // Every way of doing something is watched from here on.
    const written = vi.spyOn(Storage.prototype, 'setItem')
    const removed = [vi.spyOn(Storage.prototype, 'removeItem'), vi.spyOn(Storage.prototype, 'clear')]
    const timers = [vi.spyOn(window, 'setTimeout'), vi.spyOn(window, 'setInterval'), vi.spyOn(window, 'requestAnimationFrame')]
    const opened = vi.spyOn(XMLHttpRequest.prototype, 'open')
    const made = [vi.spyOn(document, 'createElement'), vi.spyOn(document, 'createElementNS')]  // an <img>, <script>, <link> or <iframe> would be a request
    const fetched = vi.fn(), beacon = vi.fn(), image = vi.fn(), socket = vi.fn(), stream = vi.fn()
    const notification = Object.assign(vi.fn(), { requestPermission: vi.fn(), permission: 'default' })
    vi.stubGlobal('fetch', fetched)
    vi.stubGlobal('Image', image)
    vi.stubGlobal('Notification', notification)
    vi.stubGlobal('WebSocket', socket)
    vi.stubGlobal('EventSource', stream)
    Object.defineProperty(navigator, 'sendBeacon', { value: beacon, configurable: true })
    const submitted = vi.fn()
    document.addEventListener('submit', submitted)

    const page = () => ({ html: html.outerHTML, storage: { ...localStorage }, session: { ...sessionStorage }, cookie: document.cookie,
      address: location.href, entries: history.length, title: document.title, focus: document.activeElement })
    const before = page()
    act(() => {
      for (const element of elements) {
        for (const type of ['pointerdown', 'mousedown', 'pointerup', 'mouseup']) element.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true }))
        element.click()
        element.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, cancelable: true }))
        element.focus()  // text cannot take the focus, so this changes nothing either
        for (const key of ['Enter', ' ', 'ArrowDown', 'ArrowRight', 'a']) {
          for (const type of ['keydown', 'keyup']) element.dispatchEvent(new KeyboardEvent(type, { key, bubbles: true, cancelable: true }))
        }
        for (const type of ['change', 'input']) element.dispatchEvent(new Event(type, { bubbles: true }))
      }
    })
    // Read at once, before anything else could use a timer.
    for (const spy of [written, ...removed, ...timers, opened, ...made, fetched, beacon, image, socket, stream, notification, notification.requestPermission, submitted]) {
      expect(spy).not.toHaveBeenCalled()
    }
    expect(page()).toEqual(before)  // the whole document, storage, cookies, the address, history, the title, the focus
    expect(dialog()).not.toBeNull()  // still open, still showing System
    expect(checked()).toEqual(['false', 'false', 'true'])
    document.removeEventListener('submit', submitted)
    Reflect.deleteProperty(navigator, 'sendBeacon')
    vi.unstubAllGlobals()
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  })

  it('drawing the controls and opening the dialog starts nothing: no timer for later, no request, no notification, nothing stored', async () => {
    // The test above watches clicks and keys. This one watches what a planned setting could start by merely
    // being there (an automatic refresh, a subscription): from before the controls are drawn until the dialog
    // has stood open for a moment.
    await step(() => root.unmount())
    const written = vi.spyOn(Storage.prototype, 'setItem')
    const repeating = vi.spyOn(window, 'setInterval')
    const later = vi.spyOn(window, 'setTimeout')
    const opened = vi.spyOn(XMLHttpRequest.prototype, 'open')
    const fetched = vi.fn(), beacon = vi.fn(), image = vi.fn(), socket = vi.fn(), stream = vi.fn()
    const notification = Object.assign(vi.fn(), { requestPermission: vi.fn(), permission: 'default' })
    vi.stubGlobal('fetch', fetched)
    vi.stubGlobal('Image', image)
    vi.stubGlobal('Notification', notification)
    vi.stubGlobal('WebSocket', socket)
    vi.stubGlobal('EventSource', stream)
    Object.defineProperty(navigator, 'sendBeacon', { value: beacon, configurable: true })

    await draw(true)
    await openSettings()
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 50)) })  // left open for a moment
    expect(plannedRows()).toHaveLength(12)
    for (const spy of [written, repeating, opened, fetched, beacon, image, socket, stream, notification, notification.requestPermission]) {
      expect(spy).not.toHaveBeenCalled()
    }
    // React, Radix and this test wait with timers of no delay (and the 50 ms above); nothing is set for later.
    expect(later.mock.calls.map(([, delay]) => Number(delay ?? 0)).filter((delay) => delay > 50)).toEqual([])
    expect(document.body.querySelectorAll('img, script, link, iframe, object, embed')).toHaveLength(0)  // each would be a request
    expect({ ...localStorage }).toEqual({})
    expect(document.cookie).toBe('')
    Reflect.deleteProperty(navigator, 'sendBeacon')
    vi.unstubAllGlobals()
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  })

  it('no element of a planned group has a handler, can take the focus, or is a control', async () => {
    await openSettings()
    // The check can see handlers: the working controls of the same dialog have them.
    expect(handlersOf(closeButton())).toContain('onClick')
    expect(handlersOf(radio('Dark'))).toContain('onClick')
    for (const group of plannedGroups()) {
      for (const element of [group, ...group.querySelectorAll<HTMLElement>('*')]) {
        expect(handlersOf(element)).toEqual([])
        expect(element.getAttributeNames().filter((name) => name.startsWith('on') || name === 'tabindex' || name === 'name' || name === 'href' || name === 'contenteditable')).toEqual([])
        expect(element.tabIndex).toBe(-1)
        expect(['DIV', 'H3', 'P', 'SPAN']).toContain(element.tagName)
        expect([null, 'group']).toContain(element.getAttribute('role'))
      }
    }
  })

  it('the source of a planned row has no handler, state, effect or call that could do something', () => {
    for (const source of [plannedRowSource, plannedListSource]) {
      const code = source.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, '')  // without the comments
      expect(code).not.toMatch(/\bon[A-Z]\w*\s*=/)  // onClick=, onKeyDown=, ...
      expect(code).not.toMatch(/\buse(State|Effect|LayoutEffect|Reducer|Ref|Callback|Memo|SyncExternalStore)\b/)
      expect(code).not.toMatch(/fetch|XMLHttpRequest|sendBeacon|localStorage|sessionStorage|cookie|setTimeout|setInterval|Notification|addEventListener|location|<(button|input|select|textarea|a|form)\b/)
    }
    expect(plannedRowSource.match(/^import .*$/gm)).toEqual(["import { useId } from 'react'", "import type { PlannedSetting } from './planned'"])
    expect(plannedListSource).not.toMatch(/^import /m)
  })

  it('the sentence about a saved study\'s Nextstrain link is shown only where saved studies are switched on', async () => {
    await openSettings()
    const row = () => plannedRows().find((element) => element.textContent!.includes('Preferred Nextstrain dataset'))!
    expect(row().textContent).toContain(NEXTSTRAIN_NOTE)
    expect(dialog()!.textContent!.split(NEXTSTRAIN_NOTE)).toHaveLength(2)  // once
    for (const savedStudies of [false, undefined]) {  // switched off, and nothing said
      await step(() => root.unmount())
      await draw(savedStudies)
      await openSettings()
      expect(row().textContent).toBe('Preferred Nextstrain datasetPlannedChoose one Nextstrain dataset to open from one-off analyses.')
      expect(document.body.textContent).not.toContain('saved study')
      expect(plannedRows()).toHaveLength(12)
    }
  })
})
