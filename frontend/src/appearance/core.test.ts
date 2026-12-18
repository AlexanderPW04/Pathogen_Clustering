// The appearance rules, run twice: from the source (core.ts) and from the BUILT static/app/theme-init.js, the
// file a page really loads. If the build is stale or drops a case, the second run fails.
// Every case gets a fresh page (an empty iframe of the jsdom document) with its own listeners. jsdom has no
// matchMedia, so each case supplies the system's setting itself.
import { afterEach, describe, expect, it, vi } from 'vitest'
import builtScript from '../../../static/app/theme-init.js?raw'
import { STORAGE_KEY, initTheme, parsePreference, resolveTheme } from './core'

type Page = Window & typeof globalThis

const RUNS: Array<[string, (page: Page) => void]> = [
  ['source core.ts', (page) => initTheme(page)],
  ['built theme-init.js', (page) => { page.eval(builtScript) }],
]

function freshPage(): Page {
  const frame = document.createElement('iframe')
  document.body.append(frame)
  return frame.contentWindow as Page
}

/** Gives the page a system setting, as matchMedia('(prefers-color-scheme: dark)') would; set() changes it live. */
function systemOf(page: Page, dark: boolean) {
  const listeners: Array<() => void> = []
  const setting = { matches: dark, addEventListener: (_type: string, listener: () => void) => { listeners.push(listener) } }
  page.matchMedia = ((query: string) => {
    expect(query).toBe('(prefers-color-scheme: dark)')
    return setting
  }) as unknown as typeof page.matchMedia
  return { set(value: boolean) { setting.matches = value; listeners.forEach((listener) => listener()) } }
}

/** [data-theme, data-theme-preference] of the page. */
const seen = (page: Page) => [page.document.documentElement.getAttribute('data-theme'),
  page.document.documentElement.getAttribute('data-theme-preference')]

/** What another tab of the site does when its visitor makes a choice: save it; the browser then tells this page. */
function otherTabSaves(page: Page, value: string | null) {
  if (value === null) localStorage.removeItem(STORAGE_KEY)
  else localStorage.setItem(STORAGE_KEY, value)
  page.dispatchEvent(new page.StorageEvent('storage', { key: STORAGE_KEY, newValue: value }))
}

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
  document.body.replaceChildren()
})

describe.each(RUNS)('appearance, %s', (_name, run) => {
  it.each([
    // stored value,  system is dark,  [data-theme, data-theme-preference]
    [null, false, ['light', 'system']],
    [null, true, ['dark', 'system']],
    ['light', true, ['light', 'light']],
    ['dark', false, ['dark', 'dark']],
    ['system', true, ['dark', 'system']],
    ['system', false, ['light', 'system']],
    ['purple', false, ['light', 'system']],  // an unknown word means "system"
    ['purple', true, ['dark', 'system']],
    ['', true, ['dark', 'system']],
    ['DARK', false, ['light', 'system']],
  ])('stored %j, system dark %j gives %j', (stored, systemDark, expected) => {
    if (stored !== null) localStorage.setItem(STORAGE_KEY, stored)
    const page = freshPage()
    systemOf(page, systemDark)
    run(page)
    expect(seen(page)).toEqual(expected)
  })

  it('storage that throws means "system", and nothing is thrown into the page', () => {
    for (const systemDark of [true, false]) {
      const blocked = freshPage()  // reading window.localStorage itself throws (storage blocked by the browser)
      Object.defineProperty(blocked, 'localStorage', { get() { throw new Error('SecurityError') } })
      systemOf(blocked, systemDark)
      expect(() => run(blocked)).not.toThrow()
      expect(seen(blocked)).toEqual([systemDark ? 'dark' : 'light', 'system'])
    }
    const broken = freshPage()  // the storage is there but getItem throws
    localStorage.setItem(STORAGE_KEY, 'dark')
    vi.spyOn(Object.getPrototypeOf(broken.localStorage), 'getItem').mockImplementation(() => { throw new Error('broken') })
    systemOf(broken, false)
    expect(() => run(broken)).not.toThrow()
    expect(seen(broken)).toEqual(['light', 'system'])
  })

  it('a browser without matchMedia: "system" is light, a stored choice still applies, nothing is thrown', () => {
    const plain = freshPage()
    expect(plain.matchMedia).toBeUndefined()  // jsdom has none
    expect(() => run(plain)).not.toThrow()
    expect(seen(plain)).toEqual(['light', 'system'])
    localStorage.setItem(STORAGE_KEY, 'dark')
    const stored = freshPage()
    expect(() => run(stored)).not.toThrow()
    expect(seen(stored)).toEqual(['dark', 'dark'])
  })

  it('if setting the theme fails, the page stays light and nothing is thrown', () => {
    const page = freshPage()
    systemOf(page, true)
    vi.spyOn(page.document.documentElement, 'setAttribute').mockImplementation(() => { throw new Error('no') })
    expect(() => run(page)).not.toThrow()
    expect(seen(page)).toEqual([null, null])  // no data-theme: the light set applies
  })

  it('follows a change of the system setting while the choice is "system"', () => {
    const page = freshPage()
    const system = systemOf(page, false)
    run(page)
    expect(seen(page)).toEqual(['light', 'system'])
    system.set(true)
    expect(seen(page)).toEqual(['dark', 'system'])
    system.set(false)
    expect(seen(page)).toEqual(['light', 'system'])
  })

  it.each([['light', true], ['dark', false]])('ignores the system setting while %j is chosen', (stored, systemTurnsDark) => {
    localStorage.setItem(STORAGE_KEY, stored)
    const page = freshPage()
    const system = systemOf(page, !systemTurnsDark)
    run(page)
    system.set(systemTurnsDark)
    expect(seen(page)).toEqual([stored, stored])
  })

  it('follows a choice saved in another tab', () => {
    const page = freshPage()
    const system = systemOf(page, false)
    run(page)
    otherTabSaves(page, 'dark')
    expect(seen(page)).toEqual(['dark', 'dark'])
    system.set(false)  // a stored choice now: the system is ignored
    expect(seen(page)).toEqual(['dark', 'dark'])
    otherTabSaves(page, 'system')
    expect(seen(page)).toEqual(['light', 'system'])
    system.set(true)  // and followed again
    expect(seen(page)).toEqual(['dark', 'system'])
    otherTabSaves(page, 'light')
    expect(seen(page)).toEqual(['light', 'light'])
    otherTabSaves(page, null)  // the other tab removed the choice
    expect(seen(page)).toEqual(['dark', 'system'])
  })

  it('ignores storage events about other keys, and treats a cleared storage as "system"', () => {
    localStorage.setItem(STORAGE_KEY, 'dark')
    const page = freshPage()
    systemOf(page, false)
    run(page)
    localStorage.setItem(STORAGE_KEY, 'light')  // changed without this page being told about OUR key
    page.dispatchEvent(new page.StorageEvent('storage', { key: 'something.else', newValue: 'x' }))
    expect(seen(page)).toEqual(['dark', 'dark'])
    localStorage.clear()
    page.dispatchEvent(new page.StorageEvent('storage', { key: null }))  // what localStorage.clear() sends
    expect(seen(page)).toEqual(['light', 'system'])
  })

  it('never writes to storage, sets no timer, and puts only the two attributes on <html>', () => {
    localStorage.setItem(STORAGE_KEY, 'dark')
    localStorage.setItem('kept', 'as it was')
    const page = freshPage()
    const storage = Object.getPrototypeOf(page.localStorage)
    const writes = [vi.spyOn(storage, 'setItem'), vi.spyOn(storage, 'removeItem'), vi.spyOn(storage, 'clear')]
    const reads = vi.spyOn(storage, 'getItem')
    const timers = [vi.spyOn(page, 'setTimeout'), vi.spyOn(page, 'setInterval'), vi.spyOn(page, 'requestAnimationFrame')]
    const system = systemOf(page, false)
    run(page)
    system.set(true)
    page.dispatchEvent(new page.StorageEvent('storage', { key: STORAGE_KEY, newValue: 'dark' }))
    for (const spy of [...writes, ...timers]) expect(spy).not.toHaveBeenCalled()
    expect(new Set(reads.mock.calls.map((call) => call[0]))).toEqual(new Set([STORAGE_KEY]))  // the one key only
    expect({ ...localStorage }).toEqual({ [STORAGE_KEY]: 'dark', kept: 'as it was' })
    const html = page.document.documentElement
    expect(html.getAttributeNames().sort()).toEqual(['data-theme', 'data-theme-preference'])
    expect(html.style.cssText).toBe('')
  })
})

describe('the built init script', () => {
  it('is one classic script: no import or export, wrapped in a function, and it names the storage key', () => {
    expect(builtScript).not.toMatch(/\b(import|export)\b/)
    expect(builtScript.trim()).toMatch(/^\(function\(\)\{[\s\S]*\}\)\(\);$/)
    expect(builtScript).toContain(STORAGE_KEY)
    expect(STORAGE_KEY).toBe('ugs.appearance')
  })
})

describe('the small rules', () => {
  it('parsePreference accepts the three words only', () => {
    expect(['light', 'dark', 'system'].map(parsePreference)).toEqual(['light', 'dark', 'system'])
    for (const other of [null, undefined, '', 'Dark', ' dark', 'auto', 0, {}, []]) expect(parsePreference(other)).toBe('system')
  })

  it('resolveTheme uses the system only for "system"', () => {
    expect(resolveTheme('system', true)).toBe('dark')
    expect(resolveTheme('system', false)).toBe('light')
    expect([resolveTheme('light', true), resolveTheme('dark', false)]).toEqual(['light', 'dark'])
  })
})
