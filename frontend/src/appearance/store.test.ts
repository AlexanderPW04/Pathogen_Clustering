// The appearance store: what the header control calls. It must write only the one key, only on a choice, and
// leave every listener to theme-init.js (initTheme of core.ts), which each test starts first, as a page does.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { STORAGE_KEY, applyTheme, initTheme } from './core'
import { getPreference, savePreference, setPreference, showSavedPreferenceIfNoneShown, subscribe } from './store'

const html = document.documentElement
/** [data-theme, data-theme-preference] of the page. */
const seen = () => [html.getAttribute('data-theme'), html.getAttribute('data-theme-preference')]
/** Lets a MutationObserver deliver what it saw. */
const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0))

/** Gives the page a system setting (jsdom has no matchMedia); set() changes it as the system would. */
function systemIs(dark: boolean) {
  const listeners: Array<() => void> = []
  const setting = { matches: dark, addEventListener: vi.fn((_type: string, listener: () => void) => { listeners.push(listener) }) }
  window.matchMedia = (() => setting) as unknown as typeof window.matchMedia
  return { setting, set(value: boolean) { setting.matches = value; listeners.forEach((listener) => listener()) } }
}

beforeEach(() => {
  localStorage.clear()
  html.removeAttribute('data-theme')
  html.removeAttribute('data-theme-preference')
})

afterEach(() => {
  vi.restoreAllMocks()
  Reflect.deleteProperty(window, 'matchMedia')
})

describe('the appearance store', () => {
  it('a choice applies both attributes at once and writes only the key ugs.appearance', () => {
    systemIs(false)
    initTheme(window)
    localStorage.setItem('kept', 'as it was')
    const written = vi.spyOn(Storage.prototype, 'setItem')
    const removed = [vi.spyOn(Storage.prototype, 'removeItem'), vi.spyOn(Storage.prototype, 'clear')]
    for (const choice of ['dark', 'light', 'system'] as const) {
      setPreference(choice)
      expect(seen()).toEqual([choice === 'dark' ? 'dark' : 'light', choice])  // no waiting: already applied
      expect(getPreference()).toBe(choice)
    }
    expect(written.mock.calls).toEqual([[STORAGE_KEY, 'dark'], [STORAGE_KEY, 'light'], [STORAGE_KEY, 'system']])
    for (const spy of removed) expect(spy).not.toHaveBeenCalled()
    expect({ ...localStorage }).toEqual({ [STORAGE_KEY]: 'system', kept: 'as it was' })
    expect(sessionStorage.length).toBe(0)
    expect(document.cookie).toBe('')
    expect(html.getAttributeNames().sort()).toEqual(['data-theme', 'data-theme-preference'])  // and nothing else
    expect(html.style.cssText).toBe('')
  })

  it('writes nothing until a choice is made', async () => {
    localStorage.setItem(STORAGE_KEY, 'dark')
    systemIs(false)
    initTheme(window)
    const written = vi.spyOn(Storage.prototype, 'setItem')
    const stop = subscribe(() => {})
    expect(getPreference()).toBe('dark')
    showSavedPreferenceIfNoneShown()
    await settle()
    stop()
    expect(written).not.toHaveBeenCalled()
  })

  it('storage that throws: the choice still applies to this page, and nothing is thrown', () => {
    systemIs(false)
    initTheme(window)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('QuotaExceededError') })
    expect(() => setPreference('dark')).not.toThrow()
    expect(seen()).toEqual(['dark', 'dark'])
    vi.restoreAllMocks()
    vi.spyOn(window, 'localStorage', 'get').mockImplementation(() => { throw new Error('SecurityError') })
    expect(() => setPreference('light')).not.toThrow()
    expect(seen()).toEqual(['light', 'light'])
    expect(() => savePreference('dark')).not.toThrow()
  })

  it('"system" follows a change of the system setting; "light" and "dark" do not', () => {
    const system = systemIs(false)
    initTheme(window)  // theme-init.js owns the listener; the store only writes what that listener reads
    setPreference('system')
    expect(seen()).toEqual(['light', 'system'])
    system.set(true)
    expect(seen()).toEqual(['dark', 'system'])
    setPreference('light')
    system.set(false)
    system.set(true)
    expect(seen()).toEqual(['light', 'light'])
    setPreference('dark')
    system.set(false)
    expect(seen()).toEqual(['dark', 'dark'])
    setPreference('system')  // back to the system: its setting of this moment, at once
    expect(seen()).toEqual(['light', 'system'])
    system.set(true)
    expect(seen()).toEqual(['dark', 'system'])
  })

  it('adds no listener of its own, makes no request and starts no timer', () => {
    const system = systemIs(true)
    initTheme(window)
    system.setting.addEventListener.mockClear()  // the one listener initTheme added
    // jsdom's own localStorage uses a timer to tell other pages about a write; with the write replaced by a
    // recorder, any timer seen below would be the store's.
    const written = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {})
    const spies = [vi.spyOn(window, 'addEventListener'), vi.spyOn(document, 'addEventListener'),
      vi.spyOn(window, 'setTimeout'), vi.spyOn(window, 'setInterval'), vi.spyOn(window, 'requestAnimationFrame'),
      vi.spyOn(XMLHttpRequest.prototype, 'open')]
    const fetched = vi.fn()
    vi.stubGlobal('fetch', fetched)
    // A choice makes no element either: an <img>, <script>, <link> or <iframe> whose address carried the choice
    // would be a request under another name. A list of forbidden words cannot name every such way; "nothing is
    // made at all" can. (The proof in a real browser is the request log of checks/appearance_control.mjs.)
    const made = [vi.spyOn(document, 'createElement'), vi.spyOn(document, 'createElementNS')]
    const image = vi.fn()
    vi.stubGlobal('Image', image)
    const stop = subscribe(() => {})
    setPreference('light')
    setPreference('system')
    showSavedPreferenceIfNoneShown()
    stop()
    for (const spy of [...spies, ...made, image, system.setting.addEventListener, fetched]) expect(spy).not.toHaveBeenCalled()
    expect(written.mock.calls).toEqual([[STORAGE_KEY, 'light'], [STORAGE_KEY, 'system']])
    vi.unstubAllGlobals()
  })

  it('subscribe reports every change of the shown choice, whoever made it, until it is stopped', async () => {
    systemIs(false)
    initTheme(window)
    const changed = vi.fn()
    const stop = subscribe(changed)
    setPreference('dark')
    await settle()
    expect(changed).toHaveBeenCalledTimes(1)
    applyTheme(document, 'light', 'light')  // what theme-init.js does when another tab saves a choice
    await settle()
    expect(changed).toHaveBeenCalledTimes(2)
    expect(getPreference()).toBe('light')
    stop()
    setPreference('system')
    await settle()
    expect(changed).toHaveBeenCalledTimes(2)
  })

  it('if theme-init.js did not run, the saved choice is shown late; if it did, nothing is touched', () => {
    localStorage.setItem(STORAGE_KEY, 'dark')
    systemIs(false)
    expect(seen()).toEqual([null, null])  // no init script on this page
    showSavedPreferenceIfNoneShown()
    expect(seen()).toEqual(['dark', 'dark'])
    localStorage.setItem(STORAGE_KEY, 'light')  // storage changed behind the page's back
    showSavedPreferenceIfNoneShown()
    expect(seen()).toEqual(['dark', 'dark'])  // the page already shows a choice: left alone
  })

  it('if theme-init.js did not run, the page still follows the system and other tabs afterwards', () => {
    const system = systemIs(false)
    const added = vi.spyOn(window, 'addEventListener')
    showSavedPreferenceIfNoneShown()  // does what theme-init.js would have done, listeners included
    showSavedPreferenceIfNoneShown()  // a second call finds the choice shown and adds nothing
    expect(seen()).toEqual(['light', 'system'])
    expect(system.setting.addEventListener).toHaveBeenCalledTimes(1)
    expect(added.mock.calls.filter(([type]) => type === 'storage')).toHaveLength(1)
    system.set(true)  // "System" is live
    expect(seen()).toEqual(['dark', 'system'])
    setPreference('light')
    system.set(false)
    system.set(true)
    expect(seen()).toEqual(['light', 'light'])  // a choice of light or dark is not overridden by the system
    localStorage.setItem(STORAGE_KEY, 'dark')  // another tab saves a choice; the browser tells this page
    window.dispatchEvent(new StorageEvent('storage', { key: STORAGE_KEY, newValue: 'dark' }))
    expect(seen()).toEqual(['dark', 'dark'])
  })
})
