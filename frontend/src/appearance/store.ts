// The appearance choice, for React. This file keeps no copy of the choice: what a page shows is written on <html>
// (data-theme-preference), and the choice is read there and changed through the same functions of core.ts that
// theme-init.js runs in <head>. So the control and the init script cannot disagree.
//
// Who listens to what:
//   theme-init.js (initTheme of core.ts)   the system's light/dark setting and a choice saved in another tab;
//                                          it then rewrites the attributes on <html>
//   this file                              only those attributes, to redraw the control
// One place reacts to the outside world, initTheme, and it is not written in this file. (If theme-init.js did not
// run, this file starts the same initTheme once: see showSavedPreferenceIfNoneShown.)
// No request, no timer, no other storage key, nothing about forms.
import { useSyncExternalStore } from 'react'
import {
  STORAGE_KEY, applyTheme, initTheme, resolveTheme, shownPreference, systemSetting, type Preference,
} from './core'

/** The one place of the application that writes to browser storage. (The one place that reads it is
 *  readPreference of core.ts, which theme-init.js runs.) */
export function savePreference(preference: Preference): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, preference)
  } catch {
    // storage is blocked or full: the choice still holds for this page, it is only not remembered
  }
}

function show(preference: Preference): void {
  const system = systemSetting(window)
  applyTheme(document, resolveTheme(preference, system !== null && system.matches), preference)
}

/** A visitor chose: the page changes at once, then the choice is remembered. Nothing else happens. */
export function setPreference(preference: Preference): void {
  show(preference)
  savePreference(preference)
}

/** The choice this page shows now. */
export function getPreference(): Preference {
  return shownPreference(document)
}

/** Calls onChange whenever the choice shown on <html> changes, whoever changed it. Returns how to stop. */
export function subscribe(onChange: () => void): () => void {
  const observer = new MutationObserver(onChange)
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme-preference'] })
  return () => observer.disconnect()
}

/** For a component: the current choice, redrawn when it changes. */
export function usePreference(): Preference {
  return useSyncExternalStore(subscribe, getPreference)
}

/** theme-init.js has normally run initTheme in <head>, before the first paint. If that file did not run (it was
 *  blocked or failed to load), the same function runs now: late, but the page and the control agree, and the
 *  page follows the system setting and other tabs as it would have. */
export function showSavedPreferenceIfNoneShown(): void {
  if (!document.documentElement.hasAttribute('data-theme-preference')) initTheme(window)
}
