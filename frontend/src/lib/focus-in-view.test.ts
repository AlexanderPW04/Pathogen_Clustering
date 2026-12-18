// The focused element inside a box that scrolls sideways is brought into view whole; elsewhere nothing is scrolled.
import { afterEach, describe, expect, it } from 'vitest'
import { keepFocusInView } from './focus-in-view'

afterEach(() => { document.body.innerHTML = ''; delete (Element.prototype as Partial<Element>).scrollIntoView })

describe('keepFocusInView', () => {
  it('scrolls only the element that gets the focus inside a sideways box, to the nearest edge', () => {
    document.body.innerHTML = '<div class="scroll"><table><tr><td><a href="#a" id="inside">x</a></td></tr></table></div>' +
      '<nav class="sections"><a href="#b" id="bar">y</a></nav><a href="#c" id="outside">z</a>'
    const calls: Array<[string, unknown]> = []
    // jsdom does not lay pages out and has no scrollIntoView; a stand-in records each call
    Element.prototype.scrollIntoView = function (this: Element, options?: boolean | ScrollIntoViewOptions) { calls.push([this.id, options]) }
    keepFocusInView(document)
    for (const id of ['inside', 'bar', 'outside']) document.getElementById(id)!.focus()
    expect(calls).toEqual([['inside', { block: 'nearest', inline: 'nearest' }], ['bar', { block: 'nearest', inline: 'nearest' }]])
  })
})
