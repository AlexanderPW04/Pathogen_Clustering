// Text that goes into a chart. Plotly reads its labels as a little HTML (<b>, <br>, <a href>), so every uploaded
// string placed in a trace name, hover text, tick label or annotation is escaped first: a site called
// "<b>North</b>" prints as those characters, and a name can never become a link. Numbers are only rounded for
// display; the values themselves stay as stored.

const ENTITIES: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&#34;', "'": '&#39;' }

/** Uploaded text made safe for Plotly; Plotly shows it as written. (Numeric entities for quotes: Plotly turns
 *  &#34; back into a quote, but would print "&quot;" as it stands.) */
export const plotText = (text: unknown): string => String(text ?? '').replace(/[&<>"']/g, (c) => ENTITIES[c])

/** Hover text: a bold title, then "label: value" lines; empty values are left out. */
export function hoverLines(title: string, pairs: [string, unknown][]): string {
  const lines = [`<b>${plotText(title)}</b>`]
  for (const [label, value] of pairs) {
    if (value === null || value === undefined || value === '') continue
    lines.push(`${plotText(label)}: ${plotText(value)}`)
  }
  return lines.join('<br>')
}

export const isNum = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)

export const formatInt = (value: unknown): string =>
  (isNum(value) ? Math.round(value).toLocaleString('en-US') : 'Not available')

export function formatNumber(value: unknown, digits = 3): string {
  if (!isNum(value)) return 'Not available'
  if (value !== 0 && Math.abs(value) < 0.001) return value.toExponential(2)
  return Number(value.toPrecision(digits)).toLocaleString('en-US', { maximumFractionDigits: 6 })
}

/** A p-value in context: very small values in scientific notation, never rounded to 0. */
export function formatP(value: unknown): string {
  if (!isNum(value)) return 'Not available'
  if (value === 0) return '0 (below the computable limit)'
  if (value < 0.001) return value.toExponential(2)
  return value.toPrecision(3)
}

export function formatSigned(value: unknown, digits = 3): string {
  if (!isNum(value)) return 'Not available'
  return (value > 0 ? '+' : '') + value.toFixed(digits)
}

/** A frequency stored as a fraction (0-1), shown in percent. */
export function formatFraction(value: unknown): string {
  if (!isNum(value)) return 'Not available'
  const percent = value * 100
  return `${percent === 0 ? '0' : percent < 0.1 ? percent.toPrecision(2) : percent.toFixed(percent < 10 ? 2 : 1)}%`
}

/** A value already in percent. */
export function formatPercent(value: unknown): string {
  if (!isNum(value)) return 'Not available'
  return `${value < 0.1 && value !== 0 ? value.toPrecision(2) : value.toFixed(value < 10 ? 2 : 1)}%`
}

/** "Reference:Position:Ref>Alt" -> "Position:Ref>Alt" (the reference is the same for one analysis). */
export const shortMutation = (key: unknown): string =>
  String(key || '').split(':').slice(1).join(':') || String(key || '')
