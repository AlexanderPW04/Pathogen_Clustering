// Ruling F23 item 9: the focus outline must not be cut off by a box that scrolls sideways (a wide table, the results
// pages' section bar). Chrome brings a focused element into view only when none of it is in view, so a link or
// "File details" standing half outside such a box keeps half its outline out of sight. When the focus arrives
// inside one of these boxes, the box is scrolled just enough to show the element whole; `scroll-margin` in
// components.css adds the outline's room. Without JavaScript the box stays where it is.

/** The boxes that scroll sideways and can hold something the keyboard stops on. */
export const SIDEWAYS_BOXES = '.scroll, nav.sections'

/** Listens on the page for focus arriving inside one of SIDEWAYS_BOXES and shows the focused element whole. */
export function keepFocusInView(page: Document): void {
  page.addEventListener('focusin', (event) => {
    const target = event.target
    if (target instanceof Element && target.closest(SIDEWAYS_BOXES)) {
      target.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }
  })
}
