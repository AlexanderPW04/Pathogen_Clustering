# frontend/ — the source of the site's built stylesheet and scripts

The website is still the Flask application with its Jinja templates. This folder holds the source of the files
the templates will link from `static/app/` (one stylesheet, `app.css`, and one script, `app.js`). Node is needed
only to *build* them; the server never runs Node, and the Docker image never copies this folder (it copies
`static/`, where the built files are).

Status (increment 1a of `.claude/specs/frontend/DESIGN.md` section 8): the rules that used to be the `<style>` block
of `templates/_styles.html` are in `src/styles/`, unchanged and in the same order. `_styles.html` (included by
`index.html` and `studies/_layout.html`) now links `/static/app/app.css` and the favicon instead. No page looks
different. No template links `app.js` yet.

## Build

Node 22.12 or later (tried with Node 22.18.0 and npm 10.9.3).

```
cd frontend
npm ci              # installs the exact versions of package-lock.json (scripts of packages are not run: .npmrc)
npm run build       # vite build, then build/source-hash.mjs
npx tsc --noEmit    # type check
```

`npm run build` empties and rewrites `static/app/` only (never `static/charts/` or `static/vendor/`). Two builds of
the same source give byte-identical files.

The CSS is not minified or rewritten (`vite.config.ts`: Tailwind's `optimize: false`, Vite's `cssMinify: false`):
the minifiers changed `background: transparent` into `background: 0 0` (another background-position) and
`max-width` media queries into range syntax. The built rules are the source rules, reformatted. One artefact of
Tailwind remains: `@keyframes spin` is written twice, inside `@layer components` and again unlayered at the end;
the two are identical, so the animation is the same.

Supported browsers: those with CSS cascade layers (`@layer`): Chrome/Edge 99, Firefox 97, Safari 15.4 or later.
An older browser ignores the layered rules and shows the pages unstyled. Tailwind utilities, once templates use
them, need more (Tailwind 4: Chrome 111, Safari 16.4, Firefox 128; with the optimizer off their variants also stay
nested, which needs Chrome 120, Safari 17.2, Firefox 117). The "no visible change" checks ran in Chrome 158 only.

## What is committed

- Everything in `frontend/` except `node_modules/`, `dist/`, `coverage/`, `checks/output/` and `*.tsbuildinfo`
  (see `.gitignore`).
- The build output in `static/app/`, together with the source change that made it. The Python test
  `tests/test_frontend_build_fresh.py` (no Node needed) fails when `static/app/` does not match `frontend/`, when a
  built file was edited by hand, or when a template uses a `tw:` class that is missing from `app.css`. The fix is
  always: rebuild and keep `static/app/` with the change. The source hash covers the files of `frontend/` and the
  `tw:` classes found in `templates/` (so removing a class from a template also asks for a rebuild); other
  template edits need no rebuild.
- Tests that pin CSS text read the source (`tokens.css`, `components.css`, `app.css`) through
  `stylesheet_source()` in `tests/test_frontend_build_fresh.py`, never the built file.
- If `static/app/` is missing or does not load, the pages show unstyled (for example the header's brand mark,
  which has no width or height of its own, fills the screen). Commit `static/app/` with `frontend/`.

## Files

| File | What it is for |
|---|---|
| `package.json`, `package-lock.json` | the packages below, at exact versions, and the `build` and `typecheck` commands |
| `.npmrc` | `ignore-scripts=true` (no install script of any package runs), `save-exact=true` (no version ranges) |
| `tsconfig.json` | TypeScript settings for the type check (strict; nothing is emitted by `tsc`, Vite builds) |
| `vite.config.ts` | the build: entry `src/main.ts`, output `../static/app/`, fixed names `app.js` and `app.css`, later chunks and fonts with a hash in their names, URLs under `/static/app/` |
| `build/source-hash.mjs` | runs after the build and writes `static/app/build-manifest.txt`: one hash of the source (with the `tw:` classes of `templates/`), one per built file (line endings CRLF and LF count the same) |
| `src/main.ts` | entry of `app.js`; for now it only brings in the stylesheet |
| `src/styles/app.css` | entry of `app.css`: the order of the layers (Tailwind theme, tokens, page rules, Tailwind utilities), the `tw:` prefix, the folders Tailwind may scan, and at the end the one rule kept outside every layer (`.upload-fields [hidden]`, so the no-JavaScript rule of `_upload.html` still wins) |
| `src/styles/tokens.css` | design tokens (CSS variables): the `:root` block of the former `_styles.html` |
| `src/styles/components.css` | the page rules of the former `_styles.html`, same text, same order (media blocks depend on the order) |
| `public/favicon.svg` | the brand mark the header draws, copied as is to `static/app/favicon.svg` |
| `checks/` | test tools, never shipped (below) |

Tailwind's reset (Preflight) is left out on purpose: it would change markup that has not been restyled. New
markup may use Tailwind classes, always written with the prefix, for example `tw:flex`.

## Packages (all development-only; nothing from npm is served except what the build writes)

- **vite 8.4.1** — the build tool: bundles `src/` into `static/app/`.
  It also gives hashed names to later chunks and fonts.
- **typescript 7.0.2** — the type checker (`npx tsc --noEmit`).
  It reports type errors; Vite does the actual translation to JavaScript.
- **tailwindcss 4.3.5** — the utility classes and theme variables.
  Only classes found in `templates/` and `src/` are written into `app.css`.
- **@tailwindcss/vite 4.3.5** — connects Tailwind to Vite.
  It runs Tailwind on `src/styles/app.css` during the build.
- **playwright-core 1.65.2** — drives the Chrome already installed on the computer for the style checks.
  It downloads no browser (`ignore-scripts`), and the application never uses it.

React, Radix, TanStack Table and the IBM Plex fonts are added by the increments that first use them.

## Checks (`checks/`)

Tools to prove that a change of the stylesheet changes nothing it should not. They render the real pages and
compare every element's full computed style (every property Chrome lists, custom properties included), that of its
`::before`, `::after`, `::marker` and `::placeholder`, and its box and position, before and after.

| Script | What it does |
|---|---|
| `render_pages.py` | renders 32 pages with Flask's test client (upload, review, results of the synthetic examples, publication review, legacy pages, the sign-in page with Google on and off, and the saved-study pages with a temporary SQLite database) into an output folder; imports the application read-only |
| `serve.py` | serves those pages on 127.0.0.1 with the application's exact Content-Security-Policy and a fresh nonce per response; `/static/` comes from the repository folder you name |
| `snapshot.mjs` | opens every page in headless Chrome at 1440 and 360 px wide, with JavaScript on, JavaScript off and print emulation, and at 1440 with hover, focus, focus-visible and active forced on every interactive element ("forced"); writes the computed styles, CSP violations, console errors and failed requests (about 400 MB for the 32 pages) |
| `diff_snapshots.mjs` | compares two snapshot folders and lists every difference; exit code 1 when anything differs |

Example (Git Bash, from the repository folder; `OUT` is any folder outside the repository, or `frontend/checks/output/`):

```
export PATH="/c/Tools/mafft-win:$PATH"
.venv/Scripts/python.exe -B frontend/checks/render_pages.py . "$OUT/render"
.venv/Scripts/python.exe -B frontend/checks/serve.py "$OUT/render" . 5941 &     # stop it afterwards
cd frontend && node checks/snapshot.mjs "$OUT/render" "$OUT/snapshots"
node checks/diff_snapshots.mjs <earlier snapshots> "$OUT/snapshots"
```
