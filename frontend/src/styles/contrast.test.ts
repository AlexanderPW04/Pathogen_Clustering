// The contrast gate: every pair of contrast.ts, computed from tokens.css as written (4.5:1 text, 3:1 edges and
// the focus outline). Dark must pass everywhere. So must light since increment 4 (ruling F21): its list of known
// failures is empty, and it is still checked both ways.
import { describe, expect, it } from 'vitest'
import tokensCss from './tokens.css?raw'
import { KNOWN_LIGHT_FAILURES, PAIRS, colourOf, contrast, failingPairs, readTokens } from './contrast'

const { light, dark } = readTokens(tokensCss)

describe('contrast of the design tokens', () => {
  it('reads both sets from tokens.css', () => {
    expect(light['--ink']).toBe('#1b2430')
    expect(dark['--ink']).toBe('#e6ecf2')
    expect(dark['--figure-surface']).toBe(light['--figure-surface'])  // not repeated in dark: the light value holds
    expect(Object.keys(dark).sort()).toEqual(Object.keys(light).sort())  // dark adds no name of its own
    expect(PAIRS.length).toBeGreaterThan(50)
  })

  it('computes the WCAG ratio', () => {
    expect(contrast([0, 0, 0], [255, 255, 255])).toBeCloseTo(21, 5)
    expect(contrast(colourOf('#767676'), colourOf('#ffffff'))).toBeCloseTo(4.54, 2)
    expect(contrast(colourOf('#ffffff'), colourOf('#767676'))).toBeCloseTo(4.54, 2)  // the order does not matter
    expect(colourOf('0 0 0 3px rgba(0, 0, 0, 0.5)', [255, 255, 255])).toEqual([127.5, 127.5, 127.5])  // laid over white
    expect(colourOf('#7fd4db')).toEqual([127, 212, 219])
  })

  it('dark: every pair passes', () => {
    expect(failingPairs(dark)).toEqual({})
  })

  it('light: exactly the known pairs fail, and none is known since increment 4', () => {
    expect(failingPairs(light)).toEqual(KNOWN_LIGHT_FAILURES)
    expect(KNOWN_LIGHT_FAILURES).toEqual({})
  })

  it('the score meter has three different band colours in each theme (ruling F17 item 2)', () => {
    for (const tokens of [light, dark]) {
      const bands = [tokens['--accent'], tokens['--score-moderate'], tokens['--score-low'], tokens['--error-border']]
      expect(new Set(bands).size).toBe(4)  // high, moderate, low and contradicted
      // high, moderate and low also step in lightness (a reader who does not see hue still tells them apart):
      // each is at least 1.2:1 against the next
      const [high, moderate, low] = bands.map((value) => colourOf(value))
      expect(contrast(high, moderate)).toBeGreaterThanOrEqual(1.2)
      expect(contrast(moderate, low)).toBeGreaterThanOrEqual(1.2)
    }
  })
})
