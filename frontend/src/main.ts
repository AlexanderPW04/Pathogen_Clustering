// Entry of app.js (templates/_app_scripts.html loads it as a module, so it runs after the page has been read).
// It brings in the stylesheet (Vite writes it to app.css) and mounts the React islands. An island is a React
// component drawn into an EMPTY element the server wrote for it; React never takes over server-written content,
// so a page without JavaScript loses nothing.
import { createElement } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/app.css'
import { showSavedPreferenceIfNoneShown } from './appearance/store'
import { ShellControls } from './shell/ShellControls'

showSavedPreferenceIfNoneShown()

// The header controls. A page without the mount (for example the sign-in page, which does not load this file
// either) simply gets none.
const shellMount = document.querySelector('[data-island="shell-controls"]')
if (shellMount) createRoot(shellMount).render(createElement(ShellControls))
