// Entry of app.js. templates/_app_scripts.html loads it as a module with "async": the browser fetches it while it
// reads the page and runs it as soon as it has arrived, which can be BEFORE the page has been read to its end.
// It brings in the stylesheet (Vite writes it to app.css) and mounts the React islands. An island is a React
// component drawn into an EMPTY element the server wrote for it; React never takes over server-written content,
// so a page without JavaScript loses nothing.
import { createElement } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/app.css'
import { showSavedPreferenceIfNoneShown } from './appearance/store'
import { whenPageIsRead } from './lib/ready'
import { ShellControls } from './shell/ShellControls'

showSavedPreferenceIfNoneShown()  // needs only <html>, which exists from the start

// The header controls. A page without the mount (for example the sign-in page, which does not load this file
// either) simply gets none. The mount is looked for only when the whole page has been read: earlier, the header
// might not be there yet.
whenPageIsRead(document, () => {
  const shellMount = document.querySelector('[data-island="shell-controls"]')
  if (!shellMount) return
  // The one thing the server tells the island (templates/_header.html writes "yes" or "no"): whether saved
  // studies are switched on. Anything but "yes" counts as no.
  const savedStudies = shellMount.getAttribute('data-studies-enabled') === 'yes'
  createRoot(shellMount).render(createElement(ShellControls, { savedStudies }))
})
