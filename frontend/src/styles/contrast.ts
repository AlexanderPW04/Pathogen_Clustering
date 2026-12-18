// The contrast gate (rulings F4, F21): the colour pairs the design relies on (DESIGN.md 2.2 and the tokens added
// in increments 1b to 1d), read from tokens.css as it is written. Used only by contrast.test.ts; no page loads it.

/** Token name -> value as written, e.g. { '--ink': '#1b2430' }. */
export type Tokens = Record<string, string>

/** The light set (the first :root block) and the dark set (the data-theme block over the light one). */
export function readTokens(css: string): { light: Tokens; dark: Tokens } {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, '')
  const block = (start: RegExp): Tokens => {
    const found = start.exec(text)
    if (!found) throw new Error(`tokens.css has no block ${start}`)
    return Object.fromEntries([...found[1].matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]))
  }
  const light = block(/:root\s*\{([^}]*)\}/)
  return { light, dark: { ...light, ...block(/:root\[data-theme="dark"\]\s*\{([^}]*)\}/) } }
}

type Rgb = [number, number, number]

/** The colour in a token value: "#rrggbb", or "rgba(r, g, b, a)" laid over `behind`. A shadow such as
 *  "0 0 0 3px rgba(13, 107, 117, 0.35)" gives its colour. */
export function colourOf(value: string, behind: Rgb = [255, 255, 255]): Rgb {
  const hex = /#([0-9a-f]{6})\b/i.exec(value)
  if (hex) return [0, 2, 4].map((i) => parseInt(hex[1].slice(i, i + 2), 16)) as Rgb
  const rgba = /rgba\(\s*(\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\s*\)/.exec(value)
  if (!rgba) throw new Error(`no colour in "${value}"`)
  const alpha = Number(rgba[4])
  return [1, 2, 3].map((i, n) => Number(rgba[i]) * alpha + behind[n] * (1 - alpha)) as Rgb
}

/** WCAG 2 contrast ratio of two colours, 1 to 21. */
export function contrast(a: Rgb, b: Rgb): number {
  const luminance = (colour: Rgb) => {
    const [r, g, bl] = colour.map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl
  }
  const [lighter, darker] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (lighter + 0.05) / (darker + 0.05)
}

const TEXT = 4.5  // text against its background
const EDGE = 3  // the edge of a control, the focus ring, a meter bar: against what is next to it

/** [foreground token, background token, least ratio]. */
export const PAIRS: Array<[string, string, number]> = [
  // primary and muted text on every surface it is written on
  ['--ink', '--page', TEXT], ['--ink', '--surface', TEXT], ['--ink', '--surface-alt', TEXT],
  ['--ink', '--surface-sunken', TEXT], ['--ink', '--row-hover', TEXT], ['--ink', '--surface-blocked', TEXT],
  ['--ink', '--accent-soft', TEXT], ['--ink', '--good-bg', TEXT], ['--ink', '--warn-bg', TEXT], ['--ink', '--error-bg', TEXT],
  ['--ink-muted', '--page', TEXT], ['--ink-muted', '--surface', TEXT], ['--ink-muted', '--surface-alt', TEXT],
  ['--ink-muted', '--surface-sunken', TEXT], ['--ink-muted', '--row-hover', TEXT], ['--ink-muted', '--surface-blocked', TEXT],
  ['--heading', '--surface', TEXT], ['--heading', '--surface-alt', TEXT], ['--heading', '--accent-soft', TEXT],
  // links, the primary button, the chosen mode, the current step
  ['--accent', '--page', TEXT], ['--accent', '--surface', TEXT], ['--accent', '--surface-alt', TEXT], ['--accent', '--accent-soft', TEXT],
  ['--accent-strong', '--surface', TEXT], ['--accent-strong', '--surface-alt', TEXT], ['--accent-strong', '--accent-soft', TEXT],
  ['--on-accent', '--accent', TEXT], ['--on-accent', '--accent-strong', TEXT],
  ['--individual', '--surface', TEXT], ['--pooled', '--surface', TEXT],
  ['--inverse-ink', '--inverse-bg', TEXT],
  ['--figure-ink', '--figure-surface', TEXT],
  // status colours: on their own background (badges, notices) and as plain text on a surface
  ['--good-ink', '--good-bg', TEXT], ['--warn-ink', '--warn-bg', TEXT], ['--error-ink', '--error-bg', TEXT],
  ['--ink-muted', '--neutral-bg', TEXT],
  ['--good-ink', '--surface', TEXT], ['--warn-ink', '--surface', TEXT], ['--warn-ink', '--surface-alt', TEXT],
  ['--error-ink', '--surface', TEXT], ['--error-ink', '--surface-alt', TEXT],
  // edges of controls and notices, and the focus ring
  ['--control-border', '--surface', EDGE], ['--control-border', '--surface-alt', EDGE], ['--control-border', '--page', EDGE],
  ['--neutral-border', '--surface', EDGE],
  ['--warn-border', '--surface', EDGE], ['--warn-border', '--surface-alt', EDGE], ['--error-border', '--surface', EDGE],
  ['--focus', '--page', EDGE], ['--focus', '--surface', EDGE], ['--focus', '--surface-alt', EDGE], ['--focus', '--accent-soft', EDGE],
  // the evidence score meter: each band against the meter's track (ruling F17 item 2)
  ['--accent', '--surface-sunken', EDGE], ['--score-moderate', '--surface-sunken', EDGE],
  ['--score-low', '--surface-sunken', EDGE], ['--error-border', '--surface-sunken', EDGE],
  // the menu of the header control (increment 1d): its text, its muted sentence, and its check mark and focus
  // outline, on the raised surface. The button itself uses pairs listed above (its edge is --ink-muted).
  ['--ink', '--surface-raised', TEXT], ['--ink-muted', '--surface-raised', TEXT], ['--accent', '--surface-raised', TEXT],
]

/** Pairs below their ratio in LIGHT today, with the ratio measured. Each is fixed in increment 4, the first step
 *  that may change how light mode looks (ruling F21). The test fails when a pair outside this list fails, and
 *  when a pair on it passes or measures differently, so the list cannot go stale. Dark has no such list. */
export const KNOWN_LIGHT_FAILURES: Record<string, number> = {
  '--control-border on --surface': 1.74,
  '--control-border on --surface-alt': 1.59,
  '--control-border on --page': 1.61,
  '--neutral-border on --surface': 1.74,
  '--warn-border on --surface': 1.71,
  '--warn-border on --surface-alt': 1.56,
  '--focus on --page': 1.7,
  '--focus on --surface': 1.72,
  '--focus on --surface-alt': 1.69,
  '--focus on --accent-soft': 1.67,
  '--score-low on --surface-sunken': 2.19,
}

/** Every pair below its ratio in one set: { "--a on --b": ratio rounded to two places }. */
export function failingPairs(tokens: Tokens): Record<string, number> {
  const failing: Record<string, number> = {}
  for (const [fg, bg, least] of PAIRS) {
    for (const name of [fg, bg]) if (!(name in tokens)) throw new Error(`tokens.css does not define ${name}`)
    const behind = colourOf(tokens[bg])
    const ratio = contrast(colourOf(tokens[fg], behind), behind)
    if (ratio < least) failing[`${fg} on ${bg}`] = Math.round(ratio * 100) / 100
  }
  return failing
}
