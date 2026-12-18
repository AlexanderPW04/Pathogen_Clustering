// Compares two snapshot folders written by snapshot.mjs (test tooling; never shipped).
// Usage: node checks/diff_snapshots.mjs <before folder> <after folder> [--out report.json] [--ignore-charts]
//          [--allow-added-custom-properties]
//   For each snapshot file present in either folder: elements only in one of them (by DOM path), and every
//   property that differs, and every side of the element's box (position and size: "box x", "box y", "box w",
//   "box h"), grouped by element kind and property, with a count and one example.
//   --ignore-charts leaves out elements inside a mounted interactive chart (Plotly's own SVG), whose sizes can
//   vary from one load to the next; say so when you use it.
//   --allow-added-custom-properties skips a custom property ("--name") only when the BEFORE snapshot does not
//   know that name at all (a token the change adds, as in increment 1b). Every standard property, and every custom
//   property known on both sides, is still compared. The skipped names are printed and put in the report.
//   Exit code 0 when nothing differs, 1 otherwise.
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const [beforeDir, afterDir, ...rest] = process.argv.slice(2)
const outIndex = rest.indexOf('--out')
const ignoreCharts = rest.includes('--ignore-charts')
const allowAdded = rest.includes('--allow-added-custom-properties')
const addedNames = new Set()  // the custom properties that option skipped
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
  const groups = {}, onlyBefore = [], onlyAfter = []
  const beforeProps = new Set(A.props)
  // "--x" or "::before --x": a custom property whose name the before snapshot does not know
  const added = (prop) => { const name = prop.split(' ').pop(); return name.startsWith('--') && !beforeProps.has(name) }
  for (const [key, a] of Object.entries(A.els)) {
    if (ignoreCharts && inChart(A.els, key)) continue
    const b = B.els[key]
    if (!b) { onlyBefore.push(`${key} ${a.n}`); continue }
    for (const prop of new Set([...Object.keys(a), ...Object.keys(b)])) {  // a pseudo-element may exist on one side only
      if (prop === 'n' || a[prop] === b[prop]) continue  // n is a label (Plotly ids change per load)
      if (allowAdded && added(prop)) { addedNames.add(prop.split(' ').pop()); continue }
      const group = `${a.n.replace(/#[^.]*/, '')} | ${prop}`
      groups[group] = groups[group] || { count: 0, before: a[prop], after: b[prop], example: key }
      groups[group].count++
    }
  }
  for (const key of Object.keys(B.els)) {
    if (!(key in A.els) && !(ignoreCharts && inChart(B.els, key))) onlyAfter.push(`${key} ${B.els[key].n}`)
  }
  const differing = Object.keys(groups).length + onlyBefore.length + onlyAfter.length + (A.height !== B.height)
  total += differing ? 1 : 0
  report[file] = { elements: `${A.count} -> ${B.count}`, height: `${A.height} -> ${B.height}`,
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
if (allowAdded) console.log(`custom properties only on the after side, not compared (${addedNames.size}): ${[...addedNames].sort().join(' ')}`)
console.log(`${files.length} snapshot files compared, ${total} differ${ignoreCharts ? ' (elements inside charts ignored)' : ''}`)
process.exitCode = total ? 1 : 0
