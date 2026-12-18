// Compares two snapshot folders written by snapshot.mjs (test tooling; never shipped).
// Usage: node checks/diff_snapshots.mjs <before folder> <after folder> [--out report.json] [--ignore-charts]
//          [--allow-added-custom-properties] [--added class,...] [--wrapper class,...] [--every file.jsonl]
//   For each snapshot file present in either folder: elements only in one of them (by DOM path), and every
//   property that differs, and every side of the element's box (position and size: "box x", "box y", "box w",
//   "box h"), grouped by element kind and property, with a count and one example.
//   --ignore-charts leaves out elements inside a mounted interactive chart (Plotly's own SVG), whose sizes can
//   vary from one load to the next; say so when you use it.
//   --allow-added-custom-properties skips a custom property ("--name") only when the BEFORE snapshot does not
//   know that name at all (a token the change adds, as in increment 1b). Every standard property, and every custom
//   property known on both sides, is still compared. The skipped names are printed and put in the report.
//   --added skip-link and --wrapper header-top are for a change that puts new elements around or before existing
//   ones (increment 2: the skip link, the row around the brand). Elements are matched by their DOM path, so without
//   these options every element after a new one would be compared with the wrong partner. An element of the AFTER
//   snapshot with a class word of --added is listed under "added", is not compared and is not counted among its
//   siblings. One with a class word of --wrapper is listed under "added" too, and its children are compared as
//   children of the wrapper's parent, in its place. Everything else is still compared in full.
//   --every writes every single difference as one JSON line (file, path of the element in the BEFORE snapshot, its
//   label, the property, before, after; "only before", "only after" and "added" elements; the document height), so
//   that each one can be sorted into a kind.
//   Exit code 0 when nothing differs (added elements alone do not count), 1 otherwise.
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const [beforeDir, afterDir, ...rest] = process.argv.slice(2)
const outIndex = rest.indexOf('--out')
const ignoreCharts = rest.includes('--ignore-charts')
const allowAdded = rest.includes('--allow-added-custom-properties')
const addedNames = new Set()  // the custom properties that option skipped
const words = (name) => { const i = rest.indexOf(name); return i < 0 ? [] : rest[i + 1].split(',') }
const ADDED = words('--added'), WRAPPERS = words('--wrapper')
const everyIndex = rest.indexOf('--every')
const every = []  // one line per single difference, for --every
const hasClass = (el, list) => list.some((word) => el.n.split('.').slice(1).includes(word))  // n: "tag#id.class.class"
// The elements of an AFTER snapshot under the paths they had before the change: see --added and --wrapper above.
// An element's path ends in "tag:position among its siblings"; positions keep their gaps (scripts are not recorded).
const asBefore = (els) => {
  if (!ADDED.length && !WRAPPERS.length) return { els, added: [] }
  const children = new Map()
  for (const key of Object.keys(els)) {
    if (key === 'html') continue
    const cut = key.lastIndexOf('/'), parent = cut < 0 ? '' : key.slice(0, cut)
    children.set(parent, [...(children.get(parent) || []), key])
  }
  const position = (key) => Number(key.slice(key.lastIndexOf(':') + 1))
  const tag = (key) => key.slice(key.lastIndexOf('/') + 1, key.lastIndexOf(':'))
  const out = { html: els.html }, added = []
  const place = (rawParent, newParent, base = null) => {
    // base: the children of a wrapper take the positions base, base + 1, ... in the wrapper's parent
    let shift = 0, rank = 0
    for (const key of (children.get(rawParent) || []).sort((a, b) => position(a) - position(b))) {
      const el = els[key]
      if (hasClass(el, ADDED)) { added.push(`${key} ${el.n}`); shift -= 1; continue }  // and whatever is inside it
      const at = base === null ? position(key) + shift : base + rank
      if (hasClass(el, WRAPPERS)) {
        added.push(`${key} ${el.n}`)
        const inside = place(key, newParent, at)
        if (base === null) shift += inside - 1; else rank += inside
        continue
      }
      const path = (newParent ? newParent + '/' : '') + `${tag(key)}:${at}`
      out[path] = el
      rank += 1
      place(key, path)
    }
    return rank
  }
  place('', '')
  return { els: out, added }
}
const snapshotFiles = (dir) => readdirSync(dir).filter((f) => f.endsWith('.json') && f !== 'index.json')
const files = [...new Set([...snapshotFiles(beforeDir), ...snapshotFiles(afterDir)])].sort()
const inChart = (els, key) => {
  // An element is inside a mounted chart when one of its ancestors is the Plotly graph div.
  const parts = key.split('/')
  for (let i = parts.length; i > 0; i--) {
    const el = els[parts.slice(0, i).join('/')]
    if (el && /\.(js-plotly-plot|ichart-plot)\b/.test(el.n)) return true
  }
  return false
}
// Snapshots store each distinct style once (`styles`, values in the order of `props`); elements refer to it by
// number under "s" (the element) and "::before", "::after", ... (its pseudo-elements). Turn those numbers back
// into one entry per property, e.g. "background-position" or "::before content".
// The element's box (x, y, w, h in the snapshot) is reported as "box x", "box y", "box w", "box h". It needs names
// of its own: "x" and "y" are also CSS properties (of SVG shapes), and until the repair of build step 1, part 2
// their computed values were written over the box position here, so a moved element was never reported.
const expand = (snap) => {
  if (!snap.styles) return snap
  const values = snap.styles.map((text) => text.split('\u0001'))
  for (const el of Object.values(snap.els)) {
    for (const side of ['x', 'y', 'w', 'h']) { el['box ' + side] = el[side]; delete el[side] }
    for (const key of Object.keys(el).filter((k) => k === 's' || k.startsWith('::'))) {
      values[el[key]].forEach((value, i) => { el[(key === 's' ? '' : key + ' ') + snap.props[i]] = value })
      delete el[key]
    }
  }
  return snap
}

const report = {}
let total = 0
for (const file of files) {
  let A, B
  try { A = expand(JSON.parse(readFileSync(path.join(beforeDir, file), 'utf8'))) } catch { A = null }
  try { B = expand(JSON.parse(readFileSync(path.join(afterDir, file), 'utf8'))) } catch { B = null }
  if (!A || !B) { report[file] = { missingIn: A ? 'after' : 'before' }; total++; continue }
  const placed = asBefore(B.els)
  B.els = placed.els
  const note = (line) => { if (everyIndex >= 0) every.push(JSON.stringify({ file: file.replace(/\.json$/, ''), ...line })) }
  for (const element of placed.added) note({ kind: 'added', element })
  const groups = {}, onlyBefore = [], onlyAfter = []
  const beforeProps = new Set(A.props)
  // "--x" or "::before --x": a custom property whose name the before snapshot does not know
  const added = (prop) => { const name = prop.split(' ').pop(); return name.startsWith('--') && !beforeProps.has(name) }
  for (const [key, a] of Object.entries(A.els)) {
    if (ignoreCharts && inChart(A.els, key)) continue
    const b = B.els[key]
    if (!b) { onlyBefore.push(`${key} ${a.n}`); note({ kind: 'only before', element: `${key} ${a.n}` }); continue }
    for (const prop of new Set([...Object.keys(a), ...Object.keys(b)])) {  // a pseudo-element may exist on one side only
      if (prop === 'n' || a[prop] === b[prop]) continue  // n is a label (Plotly ids change per load)
      if (allowAdded && added(prop)) { addedNames.add(prop.split(' ').pop()); continue }
      const group = `${a.n.replace(/#[^.]*/, '')} | ${prop}`
      groups[group] = groups[group] || { count: 0, before: a[prop], after: b[prop], example: key }
      groups[group].count++
      note({ key, n: a.n, prop, before: a[prop], after: b[prop] })
    }
  }
  for (const key of Object.keys(B.els)) {
    if (!(key in A.els) && !(ignoreCharts && inChart(B.els, key))) { onlyAfter.push(`${key} ${B.els[key].n}`); note({ kind: 'only after', element: `${key} ${B.els[key].n}` }) }
  }
  if (A.height !== B.height) note({ key: '(document)', n: 'document', prop: 'document height', before: A.height, after: B.height })
  const differing = Object.keys(groups).length + onlyBefore.length + onlyAfter.length + (A.height !== B.height)
  total += differing ? 1 : 0
  report[file] = { elements: `${A.count} -> ${B.count}`, height: `${A.height} -> ${B.height}`, added: placed.added,
    onlyBefore: onlyBefore.slice(0, 20), onlyBeforeCount: onlyBefore.length,
    onlyAfter: onlyAfter.slice(0, 20), onlyAfterCount: onlyAfter.length,
    differences: Object.fromEntries(Object.entries(groups).sort((x, y) => y[1].count - x[1].count)),
    cspAfter: B.csp, consoleErrorsAfter: B.consoleErrors, failedAfter: B.failed }
}
if (outIndex >= 0) {
  const skipped = allowAdded ? { addedCustomPropertiesNotCompared: [...addedNames].sort() } : {}
  writeFileSync(rest[outIndex + 1], JSON.stringify({ ...skipped, ...report }, null, 1))
}
for (const [file, r] of Object.entries(report)) {
  if (r.missingIn) { console.log(`${file}: missing in ${r.missingIn}`); continue }
  const groups = Object.keys(r.differences)
  const same = !groups.length && !r.onlyBeforeCount && !r.onlyAfterCount && r.height.split(' -> ')[0] === r.height.split(' -> ')[1]
  console.log(`${same ? 'same' : 'DIFF'} ${file}: elements ${r.elements}, height ${r.height}` +
    (same ? '' : `, ${groups.length} (kind | property) groups, ${r.onlyBeforeCount} only before, ${r.onlyAfterCount} only after`))
  for (const g of groups.slice(0, 15)) { const d = r.differences[g]; console.log(`    ${d.count}x ${g}: ${String(d.before).slice(0, 50)} -> ${String(d.after).slice(0, 50)}`) }
}
if (everyIndex >= 0) writeFileSync(rest[everyIndex + 1], every.map((line) => line + '\n').join(''))
if (ADDED.length || WRAPPERS.length) {
  const kinds = {}
  for (const r of Object.values(report)) for (const element of r.added || []) { const label = element.split(' ').slice(1).join(' '); kinds[label] = (kinds[label] || 0) + 1 }
  console.log(`added elements, not compared (--added ${ADDED.join(',') || '-'}; --wrapper ${WRAPPERS.join(',') || '-'}): ${Object.entries(kinds).map(([label, count]) => `${count}x ${label}`).join('; ') || 'none'}`)
}
if (allowAdded) console.log(`custom properties only on the after side, not compared (${addedNames.size}): ${[...addedNames].sort().join(' ')}`)
console.log(`${files.length} snapshot files compared, ${total} differ${ignoreCharts ? ' (elements inside charts ignored)' : ''}`)
process.exitCode = total ? 1 : 0
