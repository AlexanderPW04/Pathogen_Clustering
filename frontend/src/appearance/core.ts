// The appearance rules, written once. theme-init.ts runs them in <head> before the first paint; the header
// control (store.ts) imports the same functions, so the two can never decide differently.
// No imports: the init script must stay a few hundred bytes.
//
// What a page carries on <html>:  data-theme="light|dark"                    what is shown (the dark tokens key on it)
//                                 data-theme-preference="light|dark|system"   what was chosen
// Nothing else is set (no inline style), nothing is written to storage here, and no request is made.

export type Preference = 'light' | 'dark' | 'system'
export type Theme = 'light' | 'dark'

/** The only browser-storage key this application uses. */
export const STORAGE_KEY = 'ugs.appearance'
const SYSTEM_DARK = '(prefers-color-scheme: dark)'

/** Anything other than the three known words means "system". */
export function parsePreference(value: unknown): Preference {
  return value === 'light' || value === 'dark' || value === 'system' ? value : 'system'
}

/** The saved choice. Nothing saved, an unknown word or storage the browser blocks all mean "system". */
export function readPreference(win: Window): Preference {
  try {
    return parsePreference(win.localStorage.getItem(STORAGE_KEY))
  } catch {
    return 'system'
  }
}

/** The system's light/dark setting, or null in a browser without matchMedia (then "system" means light). */
export function systemSetting(win: Window): MediaQueryList | null {
  return typeof win.matchMedia === 'function' ? win.matchMedia(SYSTEM_DARK) : null
}

export function resolveTheme(preference: Preference, systemIsDark: boolean): Theme {
  if (preference === 'system') return systemIsDark ? 'dark' : 'light'
  return preference
}

export function applyTheme(doc: Document, theme: Theme, preference: Preference): void {
  doc.documentElement.setAttribute('data-theme', theme)
  doc.documentElement.setAttribute('data-theme-preference', preference)
}

/** The choice this page shows now (what applyTheme last wrote). */
export function shownPreference(doc: Document): Preference {
  return parsePreference(doc.documentElement.getAttribute('data-theme-preference'))
}

/** Sets the theme at once, then keeps it right while the page stays open. Never throws: if anything fails, the
 *  page simply stays light. */
export function initTheme(win: Window): void {
  try {
    const system = systemSetting(win)
    const show = (preference: Preference) =>
      applyTheme(win.document, resolveTheme(preference, system !== null && system.matches), preference)
    show(readPreference(win))
    // The system switches between light and dark: follow it, but only while "system" is the choice.
    if (system) {
      system.addEventListener('change', () => {
        if (shownPreference(win.document) === 'system') show('system')
      })
    }
    // Another tab of this site saved a choice (or cleared the storage): this tab follows.
    win.addEventListener('storage', (event) => {
      if (event.key === STORAGE_KEY || event.key === null) show(readPreference(win))
    })
  } catch {
    // no data-theme: the light set applies
  }
}
