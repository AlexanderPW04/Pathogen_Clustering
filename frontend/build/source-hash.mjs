// Runs after "vite build" and writes static/app/build-manifest.txt:
//   source <sha256>      one hash over the frontend source files the build reads and the "tw:" classes found in
//                        templates/ (Tailwind writes the classes it finds there; other template text is not hashed,
//                        so editing a template without changing its tw: classes needs no rebuild)
//   <sha256>  <file>     one line per built file in static/app/
// tests/test_frontend_build_fresh.py (Python, no Node needed) computes the same values and fails when the
// committed static/app/ is older than the source or was edited by hand. Keep the two in step.
//
// Text files are read with every CRLF taken as LF, so a Windows checkout (Git may turn LF into CRLF) and a
// Linux checkout give the same hashes. Binary files (fonts, images) are hashed byte for byte.
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const FRONTEND = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const BUILT = path.resolve(FRONTEND, '..', 'static', 'app')
const TEMPLATES = path.resolve(FRONTEND, '..', 'templates')
// A "tw:" class word; the same pattern as TW_CLASS in the Python test (explicit ASCII classes, so both agree).
const TW_CLASS = /(?<![A-Za-z0-9_:-])tw:[^ \t\n\r\f\v"'<>{}]+/g
const MANIFEST = 'build-manifest.txt'
// Top-level entries of frontend/ that are not input of the build: installed packages, outputs, the check tools
// (with their output folder) and the README.
const SKIPPED_SOURCES = new Set(['node_modules', 'dist', 'coverage', 'checks', 'README.md'])
const BINARY = new Set(['.woff2', '.woff', '.ttf', '.otf', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.avif', '.ico'])

// Every file under `folder`, as paths relative to it written with "/", sorted. `skip` names top-level entries.
function filesUnder(folder, skip = new Set()) {
  const found = []
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      if ((dir === folder && skip.has(name)) || name.endsWith('.tsbuildinfo')) continue
      const full = path.join(dir, name)
      if (statSync(full).isDirectory()) walk(full)
      else found.push(path.relative(folder, full).split(path.sep).join('/'))
    }
  }
  walk(folder)
  return found.sort()
}

function contentOf(file) {
  const bytes = readFileSync(file)
  if (BINARY.has(path.extname(file).toLowerCase())) return bytes
  return Buffer.from(bytes.toString('latin1').replaceAll('\r\n', '\n'), 'latin1')
}

export function sourceHash() {
  const hash = createHash('sha256')
  for (const name of filesUnder(FRONTEND, SKIPPED_SOURCES)) {
    hash.update(Buffer.from(name + '\0', 'utf8'))
    hash.update(contentOf(path.join(FRONTEND, name)))
    hash.update(Buffer.from('\0'))
  }
  const classes = new Set()
  for (const name of filesUnder(TEMPLATES)) {
    for (const found of readFileSync(path.join(TEMPLATES, name), 'utf8').match(TW_CLASS) ?? []) classes.add(found)
  }
  hash.update(Buffer.from('templates tw: classes\0' + [...classes].sort().join('\n') + '\0', 'utf8'))
  return hash.digest('hex')
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const lines = ['# Written by frontend/build/source-hash.mjs after the build; checked by tests/test_frontend_build_fresh.py.',
    `source ${sourceHash()}`]
  for (const name of filesUnder(BUILT).filter((name) => name !== MANIFEST)) {
    lines.push(`${createHash('sha256').update(contentOf(path.join(BUILT, name))).digest('hex')}  ${name}`)
  }
  writeFileSync(path.join(BUILT, MANIFEST), lines.join('\n') + '\n')
  console.log(`${MANIFEST}: ${lines.length - 2} built files, source ${lines[1].slice(7, 19)}...`)
}
