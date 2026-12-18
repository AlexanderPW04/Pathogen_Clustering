// Entry of static/app/theme-init.js, built by vite.init.config.ts as one plain script (no import, no module).
// templates/_styles.html loads it first in <head>, without async or defer, so the theme is set before the page
// is painted for the first time.
import { initTheme } from './appearance/core'

initTheme(window)
