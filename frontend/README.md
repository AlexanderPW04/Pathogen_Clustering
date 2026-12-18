# frontend/ — the source of the site's built stylesheet and scripts

The website is still the Flask application with its Jinja templates. This folder holds the source of the files
the templates link from `static/app/` (one stylesheet, `app.css`; the small script `theme-init.js`; and one
application script, `app.js`, which draws the Appearance control in the header). Node is needed only to *build* them; the server never runs Node, and the Docker image never copies this folder (it copies
`static/`, where the built files are).

Status (increment 1a of `.claude/specs/frontend/DESIGN.md` section 8): the rules that used to be the `<style>` block
of `templates/_styles.html` are in `src/styles/`, unchanged and in the same order. `_styles.html` (included by
`index.html` and `studies/_layout.html`) now links `/static/app/app.css` and the favicon instead. No page looks
different.

Increment 1b: every colour the page rules wrote as a literal is now a token in `tokens.css` with the very same
light value (`--on-accent`, `--inverse-bg`, `--row-hover`, `--figure-surface`, `--shadow-1`, ...; the list and
which ones the design changes in increment 4 are in the comments there). The only colours left as literals in
`components.css` are those Python also draws with (consequence colours and hatch) and the print block's black on
white; `tests/test_frontend_tokens.py` keeps that list and fails on any other literal or on a `var(--name)` that
`tokens.css` does not define. The same test records the light set value by value (`LIGHT_VALUES`: light mode does
not change before increment 4, so a light value changes only on purpose, there and in `tokens.css` together), and
fails when another stylesheet gives a token a value (only `tokens.css` may; the one exception is the print
block's `--measure`).

Increment 1c: the dark colours and the script that chooses the theme. Every page that includes `_styles.html`
follows the system's light or dark setting from its first paint; nothing on a page lets the visitor choose yet
(the control comes in increment 1d). The legacy single-source pages (`environmental.html`, `wastewater.html`) have
their own styles, do not include `_styles.html`, and stay light. Light looks exactly as before: the snapshot
comparison of all 32 rendered pages found no difference in any mode. See "How the theme is chosen" below.

Increment 1d: the Appearance control. Every page that includes `_styles.html`, except the sign-in page, has one
button in its header, "Appearance: System" (or Light, or Dark), with a menu of the three choices. It is the first
part of a page drawn by React; see "The header control and how an island is built" below. In light, a page differs
from before only by the control and by the room its header makes for it (listed in that section); with JavaScript
off and on paper nothing differs.

## Build

Node 22.12 or later (tried with Node 22.18.0 and npm 10.9.3).

```
cd frontend
npm ci              # installs the exact versions of package-lock.json (scripts of packages are not run: .npmrc)
npm run build       # three steps: vite build (app.css, app.js), vite build -c vite.init.config.ts
                    # (theme-init.js), then build/source-hash.mjs
npx tsc --noEmit    # type check (also: npm run typecheck)
npx vitest run      # unit tests (also: npm test); run them after the build, they also load the built theme-init.js
```

The project's Python command (`python -m unittest discover -s tests`) does not run the last two. The contrast
gate and the tests of the appearance rules, the store and the control exist only there, so run both before a
commit: the Python suite, and `cd frontend && npx tsc --noEmit && npx vitest run`.

`npm run build` empties and rewrites `static/app/` only (never `static/charts/` or `static/vendor/`): the first
step empties the folder, the second adds `theme-init.js` to it without emptying it. Two builds of the same source
give byte-identical files.

The CSS is not minified or rewritten (`vite.config.ts`: Tailwind's `optimize: false`, Vite's `cssMinify: false`):
the minifiers changed `background: transparent` into `background: 0 0` (another background-position) and
`max-width` media queries into range syntax. The built rules are the source rules, reformatted. One artefact of
Tailwind remains: `@keyframes spin` is written twice, inside `@layer components` and again unlayered at the end;
the two are identical, so the animation is the same.

Supported browsers, for the pages: those with CSS cascade layers (`@layer`): Chrome/Edge 99, Firefox 97, Safari
15.4 or later. An older browser ignores the layered rules and shows the pages unstyled.

The Appearance control needs more: Tailwind 4's own floor (Chrome/Edge 111, Safari 16.4, Firefox 128). That floor
also covers the two other things the control uses, the `:has()` selector in `shell.css` and the JavaScript that
Vite writes for `app.js`. The utility classes of the control are written flat (its hover styles inside
`@media (hover: hover)`, its `data-[...]` variants as attribute selectors), so CSS nesting is not needed today;
with the optimizer off a later utility could be written nested, which would need Chrome 120, Safari 17.2,
Firefox 117. A browser between the two floors shows the pages as before, follows the system's setting through
`theme-init.js`, and may show no control or a badly placed one (not tried: every check ran in Chrome 158 only).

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
  `stylesheet_source()` in `tests/test_frontend_build_fresh.py`, never the built file. `shell.css` (the header
  control) is not part of that text; the same test file ties it to the built stylesheet on its own.
- If `static/app/` is missing or does not load, the pages show unstyled (for example the header's brand mark,
  which has no width or height of its own, fills the screen). Commit `static/app/` with `frontend/`.

## Files

| File | What it is for |
|---|---|
| `package.json`, `package-lock.json` | the packages below, at exact versions, and the `build`, `typecheck` and `test` commands |
| `.npmrc` | `ignore-scripts=true` (no install script of any package runs), `save-exact=true` (no version ranges) |
| `tsconfig.json` | TypeScript settings for the type check (strict; `jsx: react-jsx` for the `.tsx` files; nothing is emitted by `tsc`, Vite builds) |
| `vite.config.ts` | the main build: entry `src/main.ts`, output `../static/app/`, fixed names `app.js` and `app.css`, later chunks and fonts with a hash in their names, URLs under `/static/app/`; the React plugin for the `.tsx` files; and the settings of the unit tests (`test:`: jsdom, files `src/**/*.test.ts` and `.test.tsx`; `server.fs.allow`: besides this folder the tests may read `../static/app`, because one of them reads the built `theme-init.js`) |
| `vite.init.config.ts` | the second build: `src/theme-init.ts` as ONE classic script `static/app/theme-init.js` (format IIFE, target es2017, fixed name, no import), written into `static/app/` without emptying it |
| `build/source-hash.mjs` | runs after the build and writes `static/app/build-manifest.txt`: one hash of the source (with the `tw:` classes of `templates/`), one per built file (line endings CRLF and LF count the same) |
| `src/main.ts` | entry of `app.js`: brings in the stylesheet, and draws the header control into its mount element when the page has one |
| `src/styles/app.css` | entry of `app.css`: the order of the layers (Tailwind theme, tokens, page rules, Tailwind utilities), the `tw:` prefix, the folders Tailwind may scan, the utility colour names mapped onto the site's tokens (`@theme inline`; Tailwind's own palette is switched off), what a `tw:dark:` utility would mean (the `data-theme` attribute, screens only), and at the end the one rule kept outside every layer (`.upload-fields [hidden]`, so the no-JavaScript rule of `_upload.html` still wins) |
| `src/styles/tokens.css` | design tokens (CSS variables): the light set (`:root`: the values the pages always had, then the tokens added since, each with the value its rules had before) and the dark set (`@media screen { :root[data-theme="dark"] { ... } }`); `--surface-raised` (increment 1d) is the fill of the menu. The only file that gives a token a value |
| `src/styles/shell.css` | the few rules of the header control that are not utility classes: where the mount sits, the room a header makes for it, the menu's shadow, the focus outline |
| `src/styles/components.css` | the page rules of the former `_styles.html`, same order (media blocks depend on the order); near the end, before the print rules, the four rules that apply in dark only |
| `src/appearance/core.ts` | the appearance rules, written once: the storage key, how a saved word is read, how light or dark is decided, what is set on `<html>`, and `initTheme` |
| `src/theme-init.ts` | entry of `theme-init.js`: calls `initTheme(window)` and nothing else |
| `src/appearance/core.test.ts` | unit tests of those rules, each run twice: against the source and against the built `static/app/theme-init.js` |
| `src/styles/contrast.ts`, `contrast.test.ts` | the contrast gate: the colour pairs the design relies on, computed from `tokens.css` (text 4.5:1; control borders, focus ring and score bands 3:1) |
| `src/appearance/store.ts` | what the control calls: `setPreference` (apply and save a choice), `usePreference` (the current choice, for React), `savePreference` (the one place that writes to storage; the one place that reads it is `readPreference` of `core.ts`), and the fallback that runs `initTheme` when `theme-init.js` did not |
| `src/appearance/store.test.ts` | unit tests of the store: only the one key is written, blocked storage is survived, no listener, request or timer is added; and when `theme-init.js` did not run, the page still follows the system and other tabs |
| `src/lib/cn.ts` | joins class names; of two utilities for the same property the later one wins (the shadcn helper; see "Packages" for why it is kept) |
| `src/components/ui/button.tsx` | the button of React-drawn controls: always `type="button"`, and every property the page's own `button` rule sets is set again by a utility |
| `src/components/ui/dropdown-menu.tsx` | Radix's dropdown menu (keyboard, focus, Escape, placement) with the site's classes |
| `src/shell/AppearanceMenu.tsx` | the control: the button "Appearance: ..." and its menu of three choices with the sentence "Saved in this browser." |
| `src/shell/ShellControls.tsx` | what is drawn into the header's mount element (today the Appearance control alone) |
| `src/shell/ShellControls.test.tsx` | unit tests of the drawn control in a jsdom page: one button, its name, the menu, a choice by click and by keyboard, no form, no request |
| `public/favicon.svg` | the brand mark the header draws, copied as is to `static/app/favicon.svg` |
| `checks/` | test tools, never shipped (below) |

Tailwind's reset (Preflight) is left out on purpose: it would change markup that has not been restyled. New
markup may use Tailwind classes, always written with the prefix, for example `tw:flex`. Tailwind reads every file
under `src/` as text, comments included: a class name written in a comment is built into `app.css`, so comments
describe classes in words.

## Packages

Nothing from npm is fetched by a page; a visitor's browser only gets what the build wrote into `static/app/`.
The packages under `devDependencies` are tools (build, type check, tests). Those under `dependencies` are the
ones whose code is built into `app.js` (increment 1d). `npm audit` after adding them: 0 vulnerabilities
(2026-12-08, 177 packages).

Tools (`devDependencies`):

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
- **vitest 5.1.2** — runs the unit tests (`npx vitest run`).
  It reads the test settings from `vite.config.ts`; nothing of it is built into `static/app/`.
- **jsdom 29.1.1** — a pretend browser page inside Node, used by the unit tests.
  It gives each test a fresh page with `localStorage` and events, so the init script can be run without Chrome.
- **@vitejs/plugin-react 6.3.1** — lets Vite build `.tsx` files (JSX).
  Without it the build stops at the first `<Button>`.
- **@types/react 19.3.3**, **@types/react-dom 19.3.0** — the type descriptions of React for the type check.
  They hold no code that runs.

Built into `app.js` (`dependencies`):

- **react 19.3.1** — draws a part of a page from a function and redraws it when its data changes.
  Used for the header control only; the pages themselves stay server-written HTML.
- **react-dom 19.3.1** — puts what React draws into the page (`createRoot` in `src/main.ts`).
  It is the largest part of `app.js`.
- **radix-ui 1.8.3** — ready-made accessible behaviour without any styling; here its dropdown menu.
  It handles the arrow keys, Escape, where the focus goes, and keeping the menu inside the window.
- **class-variance-authority 0.7.1** — names the looks of a component (`button.tsx`: variant, size) as class lists.
  It only joins strings.
- **clsx 2.1.1** — joins class names, skipping empty ones.
  Used by `src/lib/cn.ts`.
- **tailwind-merge 3.7.3** — when two utilities set the same property, keeps the later one.
  So a caller of `Button` can override one of its classes without both ending up in the markup.
- **lucide-react 1.88.0** — icons as React components; one is used, the check mark of the chosen row.
  Only the icons that are imported are built in.

Three of these do little work yet. No caller passes a `className`, `variant` or `size` to `Button` or to the menu
parts so far, so `tailwind-merge`, `clsx` and `class-variance-authority` only pass one fixed class list through.
They are kept on purpose as the shadcn pattern (ruling F21 lists them for increment 1d), so that the next islands
(settings dialog, chart menu) add a look or override a class without new plumbing. The cost, as the checker of
this step measured it in a scratch build (`.claude/specs/frontend/build_2/verify_boundary_tests.md`, SF7): about
32 kB of `app.js` for the three (about 10 kB gzipped), and 3 kB more for `lucide-react`'s one icon. If the later
islands turn out not to need them, drop them then.

The testing-library packages were not added: the tests of the control need nothing beyond React's own `act`.
TanStack Table and the IBM Plex fonts are added by the increments that first use them.

## How the theme is chosen

`templates/_styles.html` (included in the `<head>` of every page of the main workflow and of the saved-study pages,
the sign-in page included) loads `/static/app/theme-init.js` first, before the stylesheet. The script:

1. reads ONE key of the browser's local storage, `ugs.appearance`. `light`, `dark` and `system` are the known
   words; nothing stored, any other word, or storage the browser blocks all mean `system`;
2. for `system`, asks the browser for the system's setting (`prefers-color-scheme: dark`);
3. sets two attributes on `<html>`: `data-theme` (`light` or `dark`: what is shown) and `data-theme-preference`
   (`light`, `dark` or `system`: what was chosen);
4. while the page stays open, follows a change of the system's setting (only while the choice is `system`) and a
   choice saved in another tab of the site (the browser's `storage` event). No reload is needed.

It writes nothing (only the Appearance control stores a choice; until a visitor uses it, every page follows the
system), makes no request, starts no timer, sets no inline style, and cannot throw: if anything fails, no
attribute is set and the page is light.

The stylesheet does the rest. `tokens.css` has the light values in `:root` and the dark values in
`@media screen { :root[data-theme="dark"] { color-scheme: dark; ... } }`. So:

- without JavaScript there is no `data-theme`, and the page is light whatever the system says (the stylesheet has
  no `prefers-color-scheme` rule on purpose: there is exactly one place that decides);
- print is always light, also while dark is shown on screen, because the dark values exist for screens only;
- light mode does not use `color-scheme` or any new value, so it computes exactly as before increment 1c;
- charts and figures stay on a white area in dark (`--figure-surface`, `--figure-veil` and `--figure-ink` have no
  dark value): the PNG figures and Plotly charts are drawn with light colours. Increment 6 gives charts a theme.

Four rules in `components.css` apply in dark only (the block "Dark theme" before the print rules): text laid over
a chart area keeps the dark ink; a button laid over a chart area (the "Clear filters" button of an empty chart)
gets the dark ink as its edge, because the dark theme's lighter accent fill is only 2.3:1 on white; the arrows of
"How this works" use the muted ink (their border colour is 2:1 on a dark surface); placeholder text uses the muted
ink (the browser's own grey is 3.6:1 on a dark field). Borders of controls use `--control-border` (and
experimental notices `--neutral-border`): in light both have the value the rules had before, in dark a value that
reaches 3:1. The shadow of the sticky action bar (`--shadow-1`) keeps today's shape in dark too (it rises above
the bar, which sticks to the bottom of the window), with the design's dark shadow colour; the design's own dark
shape (`0 1px 2px`) points down, where nothing shows it, and belongs with the light shape that increment 4
brings. `tests/test_frontend_appearance.py` keeps the two chart-area rules and the shadow's shape.

Why the script is not `defer`, `async` or a module: such scripts run only after the page has been read, and the
browser may draw the page before that, so a visitor with a dark system could see a white page flash before it
turns dark (with the script deferred, `checks/first_paint.mjs` fails 27 of its 58 checks on the upload page). A
plain script in `<head>`, before the stylesheet link, runs before anything is painted. It is tiny (under 1 kB), and the
server sends `/static/` with `Cache-Control: no-cache`, so the browser revalidates it and normally answers from
its cache. It carries the page's nonce, so the Content-Security-Policy is unchanged; it is an external file, so
no inline script was added.

The contrast gate (`npx vitest run`) fails when a dark pair of `src/styles/contrast.ts` falls below its ratio. In
light, the pairs that fail today are listed there by name with their measured ratio (`KNOWN_LIGHT_FAILURES`: the
borders of controls, the focus ring and one score band); they are fixed in increment 4, the first step that may
change how light looks, and the test fails both when a new pair fails and when a listed pair stops failing.

## The header control and how an island is built

An "island" is a small part of a server-written page that React draws. The Appearance control is the first one,
and later ones follow the same few rules.

1. **The server writes one empty element.** `templates/index.html` and `templates/studies/_layout.html` end their
   `.header-inner` with `<div class="shell-mount no-print" data-island="shell-controls"></div>`, and include
   `templates/_app_scripts.html` in `<head>`: one tag, `<script nonce type="module" src="/static/app/app.js">`. A
   module runs after the page has been read, so it never delays the first paint, and it carries the page's nonce,
   so the Content-Security-Policy is unchanged. The sign-in page empties both blocks (`login.html`): it has no
   application script and no control, and only follows the choice made elsewhere.
2. **`src/main.ts` looks for the element and draws into it**, and does nothing when the page has none. Without
   JavaScript, or when `app.js` does not arrive, the element stays empty and hidden, and the page works as before.
3. **An island never submits or navigates.** Every button is `type="button"` (`components/ui/button.tsx` sets it
   last, so a caller cannot change it), no island contains a form, and nothing in it makes a request.
4. **Colours come from the tokens**, through utility classes such as the one for the surface fill, which
   `app.css` maps onto `var(--surface)`. So an island follows light and dark without a rule of its own.
5. **State that the page already holds is not copied.** The control reads the choice from the
   `data-theme-preference` attribute that `theme-init.js` set, and is told about changes by watching that
   attribute. `theme-init.js` alone listens to the system setting and to other tabs; the island adds no listener.
   (Only if `theme-init.js` did not run does `app.js` run the same `initTheme` itself, once, late.)
6. **Tests**: vitest for what is drawn and what a choice does (`*.test.tsx` in a jsdom page), Python for the
   page markup (`tests/test_frontend_appearance.py`), and Chrome for everything a person sees
   (`checks/appearance_control.mjs`).

What the control does when a choice is made (`src/appearance/store.ts`, `setPreference`): it sets `data-theme` and
`data-theme-preference` on `<html>`, which changes the colours at once, and writes the chosen word (`light`,
`dark` or `system`) under the one key `ugs.appearance` in the browser's local storage. That is all: no request to
the server, no cookie, no reload, no change to a form or to the address. The choice is kept in that browser only,
for this site's address; clearing the site's data forgets it. If the browser blocks storage, the choice still
applies to the open page and is forgotten on the next one.

Where the control sits (`src/styles/shell.css`). It is pinned to the top right corner of `.header-inner`.
On the upload, review and publication pages from 900 px wide that corner is free and nothing else moves. On
headers whose corner is taken (the wide results header with its progress steps, and the saved-study headers with
their links and the Sign out button), and on every header below 900 px, the header makes one row of room above
its content (36 px) and the control sits in that row. The room is kept by the stylesheet from the first paint,
so nothing jumps when the control appears; it needs `data-theme` on `<html>`, so with JavaScript off there is no
room and no control, and print has neither.

Ruling F21 asked for the corner on every header from 900 px, with no sibling moved. On the wide results header
and the saved-study headers that is not possible without overlap. Measured on the pages before increment 1d, from
the header's top edge down to the first thing in the corner: 24.8 px to the Sign out button on the saved-study
headers (from 1000 px, or from 1300 px on a saved study's own page), 30.2 px to the link on the "studies are off"
page, and 32.4 px to the studies link on a results page from about 1540 px. The control is 28 px high and starts
16 px below that edge. So those headers are 36 px higher at every width with JavaScript on, which is a difference
from the pages before increment 1d that the ruling did not list; whether to keep the row or place the control
differently is the coordinator's decision (see `.claude/specs/frontend/build_2/progress.md`, "Repair").

Known behaviour of this placement (measured in Chrome; none of it changes a form or a result):

- **`app.js` does not load or fails**: the theme is still right (from `theme-init.js`), there is no control, and
  the headers that make a row show it empty. Reserving the row only once the control is drawn would instead move
  every page by 36 px a moment after it appears.
- **`theme-init.js` does not load or fails**: the page is first painted light and without the row; when `app.js`
  runs it sets the theme (the same `initTheme`, so "System" stays live and other tabs are followed), and the row
  appears then, so the page moves once. The sign-in page, which has no `app.js`, stays light.
- **A slow `app.js`** delays the page's "ready" moment and with it the charts, because a module script in
  `<head>` runs before the deferred chart scripts; the first paint is not delayed. A failing `app.js` delays
  nothing.
- **Tab order**: the mount is the last element of the header, so with the keyboard the control comes after the
  header's links although it is drawn above or beside them.
- **While a form is being sent**, the page's own script marks every button busy (dimmed, `aria-disabled`), the
  control's button included; the control still opens and applies a choice, and the submission is not disturbed.
- At 900 to about 985 px on the upload, review and publication header the lead text passes 2.6 px under the
  control (no overlap); from 1000 px the text ends before the control.

How light pages differ from before increment 1d (measured with `snapshot.mjs` and `diff_snapshots.mjs` on the 32
rendered pages): with JavaScript off and in print, nothing. With JavaScript on: the control itself; `.header-inner`
is `position: relative` on pages that have the mount (so Chrome reports its `top`, `right`, `bottom`, `left` and
the four logical insets as `0px` instead of `auto`; the box does not move); and where the row is used,
`.header-inner` has `padding-top: 36px`, and it, the header, `<body>` and `<html>` are 36 px higher, with
everything below 36 px lower. New custom properties exist (`--surface-raised`, and Tailwind's `--tw-spacing`,
`--tw-text-xs`, `--tw-text-sm`, their line heights, `--tw-font-weight-semibold`, `--tw-border-style`); no rule
that existed before uses them.

The focus outline of the control (2 px, accent colour) is drawn by `shell.css`, not by the page's `--focus` ring,
which is too faint in light until increment 4 changes it for every element. The control has no transition and no
animation.

Size of the built files (2026-12-08): `app.js` 343 kB (about 110 kB gzipped), `app.css` 73 kB (about 13 kB gzipped), `theme-init.js` 0.8 kB;
no later chunk yet. React and Radix are most of `app.js`; it is loaded as a module after the page, from the
browser's cache on later pages.

## Checks (`checks/`)

Tools to prove that a change of the stylesheet changes nothing it should not. They render the real pages and
compare every element's full computed style (every property Chrome lists, custom properties included), that of its
`::before`, `::after`, `::marker` and `::placeholder`, and its box and position, before and after.

| Script | What it does |
|---|---|
| `render_pages.py` | renders 32 pages with Flask's test client (upload, review, results of the synthetic examples, publication review, legacy pages, the sign-in page with Google on and off, and the saved-study pages with a temporary SQLite database) into an output folder; imports the application read-only |
| `serve.py` | serves those pages on 127.0.0.1 with the application's exact Content-Security-Policy and a fresh nonce per response; `/static/` comes from the repository folder you name |
| `snapshot.mjs` | opens every page in headless Chrome at 1440 and 360 px wide, with JavaScript on, JavaScript off and print emulation, and at 1440 with hover, focus, focus-visible and active forced on every interactive element ("forced"); writes the computed styles of `<html>`, `<body>` and every element, their boxes to 1/100 px, CSP violations, console errors and failed requests (about 400 MB for the 32 pages at two widths). Options: `--widths 1440,1100,900,899,640,360` (other widths: the header control changes place at 900 px, the page rules at 640 px; about three times the time and space), `--modes print,nojs` (only these modes), `--scheme dark` (the system setting the browser reports; default light), `--store dark` (a saved appearance choice). Compare only snapshots made by the same version of the tool |
| `diff_snapshots.mjs` | compares two snapshot folders and lists every difference; exit code 1 when anything differs. An element's position and size are reported as `box x`, `box y`, `box w`, `box h` (before the repair of build step 1, part 2, the position was never compared: the computed values of the CSS properties `x` and `y` were written over it, so a page that moved showed only the sizes that changed). `--allow-added-custom-properties` hides only custom properties (`--name`) whose name the BEFORE snapshot does not have at all, i.e. tokens a change adds; standard properties and custom properties present on both sides are still compared, and the hidden names are printed |
| `contrast_sweep.mjs` | opens every page in one theme (default dark, asked for the way a visitor's system does) at 1440 and 360 px, saves a picture of each, and measures the WCAG contrast of every visible text, field, control border and focus ring in three states (as shown with every disclosure opened; with hover and keyboard focus forced; with every hidden part shown). Writes `report.json` and `INDEX.md`; exit code 1 when anything is below 4.5:1 (text) or 3:1 (large text, borders of controls, focus ring). Pages that do not include `_styles.html` (the three legacy pages) are listed as not themed |
| `first_paint.mjs` | proves the theme is set before the first paint: delays the stylesheet, records when `data-theme` appears and when Chrome first paints, for each combination of system setting and saved choice; then a live change of the system setting, a choice saved in another tab, JavaScript off, and print while dark is shown. Exit code 1 when a check fails |
| `appearance_control.mjs` | uses the Appearance control like a person, on the upload, review, results, saved-study and study-list pages: with the mouse and with the keyboard alone (applies at once, saves only `ugs.appearance`, no request, no reload, typed text kept, reload and other pages keep the choice, the sign-in page follows and has no control); the looks of every state in light and dark with the contrast of each colour pair; that the control overlaps nothing in the header at 1440, 1100, 900, 899, 640 and 360 px and its menu stays inside the window; and the page with `app.js` blocked, with `theme-init.js` blocked, with JavaScript off, and in print. Exit code 1 when a check fails |

Example (Git Bash, from the repository folder; `OUT` is any folder outside the repository, or `frontend/checks/output/`):

```
export PATH="/c/Tools/mafft-win:$PATH"
.venv/Scripts/python.exe -B frontend/checks/render_pages.py . "$OUT/render"
.venv/Scripts/python.exe -B frontend/checks/serve.py "$OUT/render" . 5941 &     # stop it afterwards
cd frontend && node checks/snapshot.mjs "$OUT/render" "$OUT/snapshots"
node checks/diff_snapshots.mjs <earlier snapshots> "$OUT/snapshots"
node checks/contrast_sweep.mjs "$OUT/render" "$OUT/dark" --base http://127.0.0.1:5941
node checks/first_paint.mjs "$OUT/first_paint" --base http://127.0.0.1:5941
node checks/appearance_control.mjs "$OUT/control" --base http://127.0.0.1:5941
```
