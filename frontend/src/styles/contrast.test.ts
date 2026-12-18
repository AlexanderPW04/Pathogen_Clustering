// The contrast gate: every pair of contrast.ts, computed from tokens.css as written (4.5:1 text, 3:1 edges and
// the focus ring). Dark must pass everywhere. Light keeps today's colours until increment 4 (ruling F21), so the
// pairs that fail today are listed by name with their ratio, and the list is checked both ways.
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
    expect(colourOf('0 0 0 3px #7fd4db')).toEqual([127, 212, 219])
  })

  it('dark: every pair passes', () => {
    expect(failingPairs(dark)).toEqual({})
  })

  it('light: exactly the known pairs fail, at the ratios recorded (fixed in increment 4)', () => {
    expect(failingPairs(light)).toEqual(KNOWN_LIGHT_FAILURES)
  })

  it('the score meter has three different band colours in each theme (ruling F17 item 2)', () => {
    for (const tokens of [light, dark]) {
      const bands = [tokens['--accent'], tokens['--score-moderate'], tokens['--score-low'], tokens['--error-border']]
      expect(new Set(bands).size).toBe(4)  // high, moderate, low and contradicted
    }
  })
})
