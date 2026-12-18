// app.js is loaded "async", so it can run while the browser is still reading the page. Anything that looks for
// elements of the page waits here until all of them exist.

/** Runs `task` once the whole page has been read: at once when it already has been, otherwise when the browser
 *  says so (DOMContentLoaded). It never runs twice. */
export function whenPageIsRead(page: Document, task: () => void): void {
  if (page.readyState === 'loading') page.addEventListener('DOMContentLoaded', task, { once: true })
  else task()
}
