// The contrast gate (rulings F4, F21): the colour pairs the design relies on (DESIGN.md 2.2 and the tokens added
// in increments 1b to 4), read from tokens.css as it is written. Used only by contrast.test.ts; no page loads it.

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
 *  "0 4px 16px rgba(18, 41, 63, 0.16)" gives its colour. */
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
const EDGE = 3  // the edge of a control, the focus outline, a meter bar: against what is next to it

/** [foreground token, background token, least ratio]. */
export const PAIRS: Array<[string, string, number]> = [
  // primary and muted text on every surface it is written on
  ['--ink', '--page', TEXT], ['--ink', '--surface', TEXT], ['--ink', '--surface-alt', TEXT],
  ['--ink', '--surface-sunken', TEXT], ['--ink', '--row-hover', TEXT],
  ['--ink', '--accent-soft', TEXT], ['--ink', '--good-bg', TEXT], ['--ink', '--warn-bg', TEXT], ['--ink', '--error-bg', TEXT],
  ['--ink-muted', '--page', TEXT], ['--ink-muted', '--surface', TEXT], ['--ink-muted', '--surface-alt', TEXT],
  ['--ink-muted', '--surface-sunken', TEXT], ['--ink-muted', '--row-hover', TEXT],
  ['--ink-muted', '--disabled-fill', TEXT],  // a disabled button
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
  // edges of controls and notices
  ['--control-border', '--surface', EDGE], ['--control-border', '--surface-alt', EDGE], ['--control-border', '--page', EDGE],
  ['--control-border', '--row-hover', EDGE],
  // the header's two buttons stand on --surface (above); the dialog's close button and its Appearance segments
  // on the dialog's --surface-raised (ruling F23 item 4)
  ['--control-border', '--surface-raised', EDGE],
  ['--neutral-border', '--surface', EDGE], ['--neutral-border', '--surface-raised', EDGE],
  ['--warn-border', '--surface', EDGE], ['--warn-border', '--surface-alt', EDGE], ['--warn-border', '--page', EDGE],
  ['--error-border', '--surface', EDGE],
  // the focus outline, on everything a focused element stands on. Two cases use another colour: the chosen
  // mode of the mode switch (--on-accent on --accent, listed above) and, in dark, whatever stands on a white
  // chart area (--figure-ink on --figure-surface, listed above).
  ['--focus-color', '--page', EDGE], ['--focus-color', '--surface', EDGE], ['--focus-color', '--surface-alt', EDGE],
  ['--focus-color', '--surface-sunken', EDGE], ['--focus-color', '--row-hover', EDGE], ['--focus-color', '--surface-raised', EDGE],
  ['--focus-color', '--accent-soft', EDGE], ['--focus-color', '--good-bg', EDGE], ['--focus-color', '--warn-bg', EDGE],
  ['--focus-color', '--error-bg', EDGE], ['--focus-color', '--neutral-bg', EDGE],
  // the evidence score meter: each band against the meter's track (ruling F17 item 2)
  ['--accent', '--surface-sunken', EDGE], ['--score-moderate', '--surface-sunken', EDGE],
  ['--score-low', '--surface-sunken', EDGE], ['--error-border', '--surface-sunken', EDGE],
  // the menu of the header control (increment 1d): its text, its muted sentence, and its check mark and focus
  // outline, on the raised surface. The button itself uses pairs listed above (its edge is --ink-muted).
  ['--ink', '--surface-raised', TEXT], ['--ink-muted', '--surface-raised', TEXT], ['--accent', '--surface-raised', TEXT],
  // the Settings dialog (increment 3), which stands on the raised surface too. New here: its title and group
  // headings. Everything else it shows is a pair listed above: setting names (--ink), sentences and the word
  // "Planned" (--ink-muted) with its dashed edge (--neutral-border), the edges of its close button and of the segments
  // (--ink-muted against --surface inside and --surface-raised outside), their text (--heading on --surface and
  // on --surface-alt when pointed at), the chosen segment (--on-accent on --accent, and --accent against
  // --surface-raised around it) and the focus outline (--focus-color).
  ['--heading', '--surface-raised', TEXT],
  // build step 3, the shared components (DESIGN.md 2.6): a pressed primary button; text fields on their own fill
  // (their value, the muted placeholder, their edge and the focus outline); the danger button's text on its fill
  // when pointed at is --error-ink on --error-bg, listed above
  ['--on-accent', '--accent-active', TEXT],
  ['--ink', '--field-bg', TEXT], ['--ink-muted', '--field-bg', TEXT],
  ['--control-border', '--field-bg', EDGE], ['--focus-color', '--field-bg', EDGE],
  // the evidence score meter's track has the controls' edge, so its length shows also where the bar is short
  // (increment 6; the track's fill alone is 1.17:1 on white)
  ['--control-border', '--surface-sunken', EDGE],
  // the interactive charts (increment 10, DESIGN.md 2.2): their text and tick labels on the chart paper and in the
  // hover label; the x axis and zero line, the ring of a selected point and a highlighted point against the paper;
  // the "nothing to show" message on its veil, with its "Clear filters" button (the accent fill and its text) and
  // the focus outline on the chart paper (these took dark-only rules while the chart area was white in dark)
  ['--chart-ink', '--chart-paper', TEXT], ['--chart-muted', '--chart-paper', TEXT], ['--chart-ink', '--chart-hover-bg', TEXT],
  ['--chart-zero', '--chart-paper', EDGE], ['--chart-select', '--chart-paper', EDGE], ['--chart-highlight', '--chart-paper', EDGE],
  ['--chart-ink', '--chart-veil', TEXT], ['--accent', '--chart-veil', EDGE], ['--focus-color', '--chart-paper', EDGE],
]

/** Pairs below their ratio in LIGHT, with the ratio measured. Empty since increment 4, which fixed the eleven
 *  that were listed (ruling F21): control, neutral and warning edges, the focus indicator, the "low" band of the
 *  score meter. The test fails when a pair outside this list fails, and when a pair on it passes or measures
 *  differently, so a pair can be put here only with its reason. Dark has no such list. */
export const KNOWN_LIGHT_FAILURES: Record<string, number> = {}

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
