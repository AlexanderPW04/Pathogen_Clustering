# frontend/ — the source of the site's built stylesheet and scripts

The website is still the Flask application with its Jinja templates. This folder holds the source of the files
the templates link from `static/app/` (one stylesheet, `app.css`; the small script `theme-init.js`; and one
application script, `app.js`, which draws the Appearance control and the Settings button with its dialog in the
header). Node is needed only to *build* them; the server never runs Node, and the Docker image never copies this folder (it copies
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
(the control comes in increment 1d). The legacy single-source pages (`environmental.html`, `wastewater.html`) had
their own styles, did not include `_styles.html`, and stayed light until build step 3 (increment 14, below). Light looks exactly as before: the snapshot
comparison of all 32 rendered pages found no difference in any mode. See "How the theme is chosen" below.

Increment 1d: the Appearance control. Every page that includes `_styles.html`, except the sign-in page, has one
button in its header, "Appearance: System" (or Light, or Dark), with a menu of the three choices. It is the first
part of a page drawn by React; see "The header control and how an island is built" below. In light, a page differs
from before only by the control and by the room its header makes for it (listed in that section); with JavaScript
off and on paper nothing differs.

Increment 2: one shared header, `templates/_header.html`, included by `index.html` and `studies/_layout.html`. It
starts every page with the link "Skip to content", which leads to `<main id="main">`; it holds the brand, the
progress steps or the study links with the sign-out form (all as before, word for word), and the empty place of
the Appearance control, which is now an item of the header's own row (no corner, no reserved row). The sign-in
page gets the same header without that place. Page titles name the step or page, the study link of the page being
shown carries `aria-current="page"`, the brand mark has its own `width` and `height`, `app.js` is loaded with
`async`, and the page's "busy" script leaves the control's button alone. See "The shared header" below.

Increment 3: the Settings button and its dialog. Beside the Appearance control the header now has a second
button, "Settings". It opens a dialog with one group that works (Appearance: the same three choices, through the
same store, so a choice made in either place shows in the other at once) and four groups of planned settings,
each row marked "Planned": text only, with nothing to click, type into or save. The server pages hold no word of
the dialog; the header's empty element only says whether saved studies are switched on
(`data-studies-enabled="yes"` or `"no"`). In light with the dialog closed a page differs from increment 2 only by
the Settings button and the room the header makes for it; with JavaScript off and on paper nothing differs. See
"The Settings dialog" below.

Increment 4: type and shape. The pages are set in IBM Plex Sans (identifiers and code in IBM Plex Mono), served
as files of the application from `static/app/assets/`. Sizes, line heights, corners and shadows come from a
short scale of tokens. The light colours that were too faint are fixed: the edges of fields and of the neutral
and warning marks, the focus indicator (now an outline, the same on every element), the row under the pointer,
the arrow between an original and a proposed value, the score bands, and buttons that cannot be pressed. So
light mode looks different on purpose from this increment on (`LIGHT_VALUES` in `tests/test_frontend_tokens.py`
records the new set), and the contrast gate excuses no pair any more (`KNOWN_LIGHT_FAILURES` is empty). No
template, word, form or number changed. See "Type and shape" below.

Follow-up of ruling F23 (after build step 2): with JavaScript on, the place of the header controls has their box
from the first paint, so nothing in the header moves when `app.js` draws them (with JavaScript off and in print
it has no box, as before); the Appearance button has one width for its three words; the brand of the saved-study
headers gives way so that brand, links and controls share one row where they fit; the two header buttons, the
dialog's close button and the segments have the secondary controls' edge (`--control-border`) and the header
buttons the height of "Sign out ..."; the part of the Settings dialog that scrolls is a Tab stop named "All
settings"; `--measure` is `63ch` (the old line length); and a fallback face ("IBM Plex Sans Fallback", Arial at
Plex's width) keeps headers from changing height when the font files arrive late. No template changed.

Build step 3, first part (increments 5 and 6, and the shared components): the rules every page shares are those
of `.claude/specs/frontend/DESIGN.md` 2.6, written once in `components.css` (see "Shared components" below): buttons
in four kinds (primary, secondary, danger, disabled) with a pressed state, text fields and selects 40 px high on a
field fill of their own (`--field-bg`: white in light, the sunken fill in dark), labels and notes as 14 px compact
text, 18 px checkboxes and radios, notices with a 4 px rule on the left, badges without letter spacing, tables with
6 x 8 px cells, boxes that scroll sideways with 4 px of room inside, a busy banner that is as wide as its words on
a phone. The upload page's section now names its title (`aria-labelledby="upload-title"`; it named an id no element
had). The evidence score meter's track has the controls' edge. Three tokens are new: `--accent-active`,
`--field-bg`, `--ink-disabled`. No other template, word, form or number changed.

Build step 3, second part (increments 7 and 8): the results page, the overview and the study header are restyled
through the stylesheet alone (`templates/_surveillance_overview.html` and `templates/_study_header.html` are not
edited): every chart image stands on the white figure surface with 8 px of white around it and 8 px corners (a
stronger edge in dark), a metric's number on a results page has the overview tiles' size (28 px; 24 px at 760 px
and narrower), a flashed message in the study header stands apart from the study's name, and a report that could
not be prepared ("could not be prepared: ...") is an attention notice. Under each image-only figure `app.js` adds
an "Expand" button with a dialog that shows the same image, larger, with its caption (see "The figure Expand
button" below). The overview's charts and figures with an interactive chart get no button. No template, word,
form or number changed.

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

`npm run build` empties and rewrites `static/app/` only (never `static/vendor/`): the first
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
also covers the JavaScript that Vite writes for `app.js`. (`shell.css` no longer uses the `:has()` selector since
increment 2; the skip link and the header's row use nothing newer than `clip-path` and flexbox.) The utility classes of the control are written flat (its hover styles inside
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
- Since increment 4 the build output includes six font files under `static/app/assets/` (byte for byte the files
  of the two Fontsource packages; a hash of the content is part of each name) and the fonts' licence texts under
  `static/app/licenses/` (copied from `public/licenses/`). `build-manifest.txt` lists them all.
- Tests that pin CSS text read the source (`tokens.css`, `components.css`, `app.css`) through
  `stylesheet_source()` in `tests/test_frontend_build_fresh.py`, never the built file. `shell.css` (the shared
  header and its control) is not part of that text; the same test file ties it to the built stylesheet on its own.
- If `static/app/` is missing or does not load, the pages show unstyled. (Since increment 2 the header's brand
  mark carries its own `width="36" height="36"`, so it no longer fills the screen then; the skip link shows as an
  ordinary first link.) Commit `static/app/` with `frontend/`.

## Files

| File | What it is for |
|---|---|
| `package.json`, `package-lock.json` | the packages below, at exact versions, and the `build`, `typecheck` and `test` commands |
| `.npmrc` | `ignore-scripts=true` (no install script of any package runs), `save-exact=true` (no version ranges) |
| `tsconfig.json` | TypeScript settings for the type check (strict; `jsx: react-jsx` for the `.tsx` files; nothing is emitted by `tsc`, Vite builds) |
| `vite.config.ts` | the main build: entry `src/main.ts`, output `../static/app/`, fixed names `app.js` and `app.css`, later chunks and fonts with a hash in their names, URLs under `/static/app/`; the React plugin for the `.tsx` files; and the settings of the unit tests (`test:`: jsdom, files `src/**/*.test.ts` and `.test.tsx`; `server.fs.allow`: besides this folder the tests may read `../static/app`, because one of them reads the built `theme-init.js`) |
| `vite.init.config.ts` | the second build: `src/theme-init.ts` as ONE classic script `static/app/theme-init.js` (format IIFE, target es2017, fixed name, no import), written into `static/app/` without emptying it |
| `build/source-hash.mjs` | runs after the build and writes `static/app/build-manifest.txt`: one hash of the source (with the `tw:` classes of `templates/`), one per built file (line endings CRLF and LF count the same) |
| `src/main.ts` | entry of `app.js`: brings in the stylesheet, and draws the header controls into their mount element when the page has one. It looks for that element only once the page has been read, because `app.js` is loaded with `async` and can run earlier. It reads the one thing the server tells it, the element's `data-studies-enabled` (only the word `yes` means that saved studies are on) |
| `src/lib/ready.ts` | `whenPageIsRead`: runs a task at once when the page has been read, otherwise at the browser's `DOMContentLoaded` |
| `src/main.test.ts` | unit tests of that timing: `app.js` starting while the page is still being read (the place of the control does not exist yet), after it, and on a page without the place; and of what the element says about saved studies (`yes`, `no`, nothing, any other word) |
| `src/styles/app.css` | entry of `app.css`: the order of the layers (Tailwind theme, tokens, page rules, Tailwind utilities), the `tw:` prefix, the folders Tailwind may scan, the utility colour names mapped onto the site's tokens (`@theme inline`; Tailwind's own palette is switched off), what a `tw:dark:` utility would mean (the `data-theme` attribute, screens only), and at the end the one rule kept outside every layer (`.upload-fields [hidden]`, so the no-JavaScript rule of `_upload.html` still wins) |
| `src/styles/fonts.css` | the six `@font-face` rules: IBM Plex Sans 400 and 600 and IBM Plex Mono 400, each as a latin and a latin-ext file, with `font-display: swap` and the package's own `unicode-range`. The files come from the two Fontsource packages; the build copies them to `static/app/assets/` |
| `src/styles/tokens.css` | design tokens (CSS variables): the light set (`:root`; since increment 4 with the design's values for edges, focus, hover, score bands, corners and shadows, and with the type scale: `--font-sans`, `--font-mono`, `--text-*`, `--line-*`) and the dark set (`@media screen { :root[data-theme="dark"] { ... } }`); `--surface-raised` (increment 1d) is the fill of the menu and of the Settings dialog; `--overlay-scrim` (increment 3) is the dimmed layer behind the dialog. The only file that gives a token a value |
| `src/styles/shell.css` | the rules of the shared header that are not page rules or utility classes: the skip link, the row that holds the control on the upload and review headers (`.header-top`), the control's place (with JavaScript on, the empty place keeps the box of the drawn controls; with JavaScript off and on paper it has no box), the underline of the current study link, the menu's shadow, the Settings dialog (dimmed layer, box, title row, the lines between groups, the full-window sheet at 640 px and below, the stacked segments at 420 px and below); of focus only two things since increment 4: no outline on `<main>`, and the outline of a menu row drawn inside the row; since build step 5 `<main>` stops 8 px below the window's top after the skip link |
| `src/styles/components.css` | the page rules of the former `_styles.html`, same order (media blocks depend on the order). Since increment 4 every size, weight, line height, corner and shadow in it comes from a token (three sizes do not: the body's 16 px, as before, `code` at 0.88em of its surroundings, and a subscript, which keeps the browser's own "smaller"), and one rule draws the focus outline of every element (a second shows it on a date field while its calendar button has the focus). Near the end, before the print rules, the rules that apply in dark only |
| `src/appearance/core.ts` | the appearance rules, written once: the storage key, how a saved word is read, how light or dark is decided, what is set on `<html>`, and `initTheme` |
| `src/theme-init.ts` | entry of `theme-init.js`: calls `initTheme(window)` and nothing else |
| `src/appearance/core.test.ts` | unit tests of those rules, each run twice: against the source and against the built `static/app/theme-init.js` |
| `src/styles/contrast.ts`, `contrast.test.ts` | the contrast gate: the colour pairs the design relies on, computed from `tokens.css` (text 4.5:1; control edges, the focus outline on every surface and the score bands 3:1; neighbouring score bands differ by at least 1.2:1). Since increment 4 no pair is excused in light |
| `src/appearance/store.ts` | what the control calls: `setPreference` (apply and save a choice), `usePreference` (the current choice, for React), `savePreference` (the one place that writes to storage; the one place that reads it is `readPreference` of `core.ts`), and the fallback that runs `initTheme` when `theme-init.js` did not |
| `src/appearance/store.test.ts` | unit tests of the store: only the one key is written, blocked storage is survived, no listener, request or timer is added and no element or image is made (`fetch`, `XMLHttpRequest`, timers, `document.createElement`, `createElementNS` and `Image` are watched); and when `theme-init.js` did not run, the page still follows the system and other tabs. A unit test can only watch the ways of making a request that it names. The real proof that a choice makes no request is the request log of `checks/appearance_control.mjs` (every request Chrome makes is recorded, and none may follow a choice): run that check whenever `store.ts` or the control changes |
| `src/figures/FigureExpand.tsx`, `FigureExpand.test.tsx` | build step 3, increment 8: finds the image-only figures, makes an empty `div.figure-tools.no-print` after each one's image box and draws the "Expand" button and its dialog there; the tests: which figures get it (none in the overview, none beside an interactive chart, whatever its state), the dialog (focus in, Escape, focus back, the same image and alt text, the caption as text), the server's markup left as it was, nothing sent or stored |
| `src/lib/focus-in-view.ts`, `focus-in-view.test.ts` | build step 3: when the focus arrives inside a box that scrolls sideways (`.scroll`, `nav.sections`), the box is scrolled to show the element whole, so its outline is not cut (ruling F23 item 9); one listener on the page, nothing else |
| `src/charts/` | the interactive results charts (build step 4; section "The interactive charts" below): `mount.ts`, `data.ts`, `types.ts`, `selection.ts`, `plotText.ts`, `theme.ts`, `Plot.tsx`, `ChartFrame.tsx`, `ChartMenu.tsx`, `ExpandDialog.tsx`, `DataTable.tsx`, `controls.tsx`, `export.ts`, and per chart `<kind>/buildFigure.ts`, `rows.ts`, `<Kind>Chart.tsx`; tests beside them; `__fixtures__/` holds the saved chart files of two preview results (synthetic) |
| `src/lib/cn.ts` | joins class names; of two utilities for the same property the later one wins (the shadcn helper; see "Packages" for why it is kept) |
| `src/components/ui/button.tsx` | the button of React-drawn controls: always `type="button"`, and every property the page's own `button` rule sets is set again by a utility |
| `src/components/ui/dropdown-menu.tsx` | Radix's dropdown menu (keyboard, focus, Escape, placement) with the site's classes |
| `src/components/ui/dialog.tsx` | Radix's dialog (focus moves in and stays in, Escape, the close button, focus back to the button that opened it, the page behind cannot be scrolled or clicked; `aria-modal="true"`, written here once for every dialog, since build step 5) with the site's classes: a dimmed layer and a box with a title row that stays in view. The close button is an icon with the name "Close". No portal: see "The Settings dialog". Since build step 3 the sentence under the title is optional (the figure dialog is described by its caption instead) and a class can be added to the box (the figure dialog is wider) |
| `src/components/ui/radio-group.tsx` | Radix's radio group drawn as a row of 40 px segments (arrow keys choose, Tab reaches the group once); the chosen segment has the accent fill; in forced colours (Windows High Contrast), which drop that fill, it has a 3 px edge instead of 1 px (`shell.css`, repair of build step 5; no system colour, which `tests/test_frontend_tokens.py` forbids) |
| `src/shell/AppearanceMenu.tsx` | the control: the button "Appearance: ..." and its menu of three choices with the sentence "Saved in this browser."; `APPEARANCE_LABELS`, the three words, which the dialog uses too |
| `src/shell/SettingsDialog.tsx` | the button "Settings" and its dialog: the Appearance group (the same store as the menu) and the planned groups |
| `src/shell/PlannedRow.tsx` | one planned setting: its name, the word "Planned", its purpose. Text only: no control, no handler, no state, nothing the keyboard stops on |
| `src/shell/planned.ts` | the list of planned settings, word for word from `.claude/specs/frontend/DESIGN.md` section 3.4: four groups, twelve rows, and the one sentence shown only where saved studies are on |
| `src/shell/ShellControls.tsx` | what is drawn into the header's mount element: one row that wraps, with the Appearance control and the Settings button |
| `src/shell/ShellControls.test.tsx` | unit tests of the Appearance control in a jsdom page: its button and name, the menu, a choice by click and by keyboard, no form, no request |
| `src/shell/SettingsDialog.test.tsx` | unit tests of the dialog in a jsdom page: two buttons in the header; opening, the focus, Tab staying inside, Escape and the close button; one choice shared with the menu both ways; and the planned settings: the design's words, and every element of every planned group clicked and keyed while `fetch`, `XMLHttpRequest`, `sendBeacon`, storage, timers, `Notification`, `document.createElement` and `Image` are watched (nothing may be called and the page must not change), no handler, nothing focusable, no control, no Save button; and from before the controls are drawn until the dialog has stood open, no timer set for later, no request, no notification and nothing stored. As with the store, the real proof is Chrome's request log in `checks/settings_dialog.mjs` |
| `public/favicon.svg` | the brand mark the header draws, copied as is to `static/app/favicon.svg` |
| `public/licenses/` | the licence texts of the two fonts (SIL Open Font License 1.1), copied from the packages; the build copies them to `static/app/licenses/`, so the licence travels with the font files the site hands out |
| `checks/` | test tools, never shipped (below) |

Tailwind's reset (Preflight) is left out on purpose: it would change markup that has not been restyled. New
markup may use Tailwind classes, always written with the prefix, for example `tw:flex`. Tailwind reads every file
under `src/` as text, comments included: a class name written in a comment is built into `app.css`, so comments
describe classes in words.

## Packages

Nothing from npm is fetched by a page; a visitor's browser only gets what the build wrote into `static/app/`.
The packages under `devDependencies` are tools (build, type check, tests). Those under `dependencies` are the
ones whose code is built into `app.js` (increment 1d). `npm audit` after adding them: 0 vulnerabilities
(2026-12-08, 177 packages). After adding the two font packages of increment 4: 0 vulnerabilities
(2026-12-09, 179 packages).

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
- **@types/plotly.js 2.35.18** — the type descriptions of Plotly 2.35 for the type check (build step 4, increment 9a).
  Types only, no code: the charts use the one Plotly the site already serves (`static/vendor/plotly-basic-2.35.2.min.js`, read as `window.Plotly`); `npm audit` after adding it: 0 vulnerabilities (2026-12-10).
- **@fontsource/ibm-plex-sans 5.3.1**, **@fontsource/ibm-plex-mono 5.3.2** — the font files of IBM Plex Sans and
  IBM Plex Mono as `.woff2` (SIL Open Font License 1.1).
  No code of theirs runs and none of their stylesheets is used: `src/styles/fonts.css` names six of their files
  and the build copies those into `static/app/assets/`. They are here so that the fonts are files of this
  application and no page asks another host for a font.

Built into `app.js` (`dependencies`):

- **react 19.3.1** — draws a part of a page from a function and redraws it when its data changes.
  Used for the header control only; the pages themselves stay server-written HTML.
- **react-dom 19.3.1** — puts what React draws into the page (`createRoot` in `src/main.ts`).
  It is the largest part of `app.js`.
- **radix-ui 1.8.3** — ready-made accessible behaviour without any styling; here its dropdown menu, and since
  increment 3 its dialog and its radio group (the same package: nothing was added to `package.json`).
  It handles the arrow keys, Escape, where the focus goes, and keeping the menu inside the window.
- **class-variance-authority 0.7.1** — names the looks of a component (`button.tsx`: variant, size) as class lists.
  It only joins strings.
- **clsx 2.1.1** — joins class names, skipping empty ones.
  Used by `src/lib/cn.ts`.
- **tailwind-merge 3.7.3** — when two utilities set the same property, keeps the later one.
  So a caller of `Button` can override one of its classes without both ending up in the markup.
- **lucide-react 1.88.0** — icons as React components; two are used, the check mark of the chosen row and the
  cross of the dialog's close button (since build step 4 also the chart menu's chevron and the sort arrows of a
  chart's data table, each beside its words).
  Only the icons that are imported are built in.
- **@tanstack/react-table 9.3.1** — sorts the rows of the data table under a chart (build step 4, increment 11;
  `src/charts/DataTable.tsx`): all displayed rows, before the first 300 are listed.
  It brings `@tanstack/table-core`, `@tanstack/react-store`, `@tanstack/store` and `use-sync-external-store` with it
  (its own internals: nothing in `src/` imports them, so no state library is used by the site's code); built into the
  charts' shared chunk, not into `app.js`. `npm audit` after adding it: 0 vulnerabilities (2026-12-10).

Three of these do little work. Until increment 3 no caller passed a `className`, `variant` or `size` to `Button`
or to the menu parts; now one does: the dialog's close button passes a narrower padding, and `tailwind-merge`
drops the button's own padding class for it (the radio group passes a margin the same way). `variant` and `size`
still have one value each. They are kept on purpose as the shadcn pattern (ruling F21 lists them for increment
1d), so that the next islands (chart menu) add a look or override a class without new plumbing. The cost, as the checker of
this step measured it in a scratch build (`.claude/specs/frontend/build_2/verify_boundary_tests.md`, SF7): about
32 kB of `app.js` for the three (about 10 kB gzipped), and 3 kB more for `lucide-react`'s one icon. If the later
islands turn out not to need them, drop them then.

The testing-library packages were not added: the tests of the control, and those of the charts' menu, dialog and
table, need nothing beyond React's own `act`.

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

1. **The server writes one empty element.** The shared header (`templates/_header.html`) writes
   `<div class="shell-mount no-print" data-island="shell-controls" data-studies-enabled="yes"></div>` (or
   `"no"`) once, where the controls are seen, and
   `index.html` and `studies/_layout.html` include `templates/_app_scripts.html` in `<head>`: one tag,
   `<script nonce type="module" async src="/static/app/app.js">`. It never delays the first paint, and with
   `async` it delays nothing else either: the browser fetches it while it reads the page and runs it when it has
   arrived. It carries the page's nonce, so the Content-Security-Policy is unchanged. The sign-in page
   (`login.html`) empties the script block and sets `header_kind` to `sign_in`, so it has no application script
   and no place for the control, and only follows the choice made elsewhere.
2. **`src/main.ts` looks for the element and draws into it**, and does nothing when the page has none. Because of
   `async` the script can run before the browser has read the header, so it looks only once the page has been
   read (`src/lib/ready.ts`). Without JavaScript, or when `app.js` does not arrive, the element stays empty and
   has no box, and the page works as before.
3. **An island never submits or navigates.** Every button is `type="button"` (`components/ui/button.tsx` sets it
   last, so a caller cannot change it), no island contains a form, and nothing in it makes a request.
4. **Colours come from the tokens**, through utility classes such as the one for the surface fill, which
   `app.css` maps onto `var(--surface)`. So an island follows light and dark without a rule of its own.
5. **State that the page already holds is not copied.** The control reads the choice from the
   `data-theme-preference` attribute that `theme-init.js` set, and is told about changes by watching that
   attribute. `theme-init.js` alone listens to the system setting and to other tabs; the island adds no listener.
   (Only if `theme-init.js` did not run does `app.js` run the same `initTheme` itself, once, late.)
6. **Tests**: vitest for what is drawn and what a choice does (`*.test.tsx` in a jsdom page), Python for the
   page markup (`tests/test_frontend_appearance.py`, `tests/test_frontend_header.py`,
   `tests/test_frontend_settings.py`), and Chrome for everything a person sees (`checks/appearance_control.mjs`,
   `checks/header.mjs`, `checks/settings_dialog.mjs`).
7. **A button of an island stays usable while a form is being sent.** The page's "busy" script
   (`templates/index.html`) dims every button and marks it `aria-disabled` while a submission is on its way; it
   skips buttons inside `.shell-mount`. The Settings dialog is drawn inside that element for this reason (and for
   print), so its buttons are skipped too (`checks/settings_dialog.mjs`, group F). A later island that draws
   buttons outside that element (a menu or dialog placed at the end of `<body>`) is not skipped by that line and
   must be looked at when it is built.
8. **What the server must tell an island goes into one `data-` attribute of its element**, written by the
   template from a variable the page already has, as escaped text with a fixed set of values. The header's
   element has one: `data-studies-enabled`. No inline script, no JSON in the page, no request.

What the control does when a choice is made (`src/appearance/store.ts`, `setPreference`): it sets `data-theme` and
`data-theme-preference` on `<html>`, which changes the colours at once, and writes the chosen word (`light`,
`dark` or `system`) under the one key `ugs.appearance` in the browser's local storage. That is all: no request to
the server, no cookie, no reload, no change to a form or to the address. The choice is kept in that browser only,
for this site's address; clearing the site's data forgets it. If the browser blocks storage, the choice still
applies to the open page and is forgotten on the next one.

## The shared header (increment 2)

`templates/_header.html` is the one header. `index.html` and `studies/_layout.html` set `header_kind` and include
it right after `<body>`; no view passes anything new (it uses `step`, `wide`, `studies_enabled`, `current_user`,
`csrf_token` and `request`, which the pages already had).

| `header_kind` | Pages | What the header holds |
|---|---|---|
| `one_off` | upload, review, publication review, results of a one-off analysis | brand, progress steps, the link to the saved studies, the screening sentence |
| `study` | the results page of a saved study | brand, the links "My saved studies" and "New one-off analysis", Sign out |
| `studies` | the saved-study pages | brand, the links "New one-off analysis" and "My studies", Sign out |
| `sign_in` | the sign-in page | as `studies`, without the place of the control (`login.html` sets it) |

Every sentence, link target, form, field name and CSRF field of the two former headers is kept. What is new:

- **Skip link.** The first element of `<body>` is `<a class="skip-link no-print" href="#main">Skip to content</a>`,
  and every page's `<main>` has `id="main"` and `tabindex="-1"`. The link is out of sight (a 1 px box, clipped)
  until the Tab key reaches it; then it shows in the top left corner. Enter moves the focus to `<main>`, and the
  next Tab goes to the first link or field of the content. It is out of the page's flow, so it moves nothing, and
  it is not printed. Its three words are counted by the word ceilings of `tests/test_usability_pass.py` (raised by
  exactly 3).
- **Titles.** `Review · Integrated Genomic Surveillance`, `Publication review · ...`, `Results · ...`,
  `System status · ...`, and for a saved study its name first. The upload page keeps the site's name alone: the
  title is counted as words of the page, and the ceilings of the upload page were raised for the skip link only.
  The saved-study pages already had titles of their own.
- **`aria-current="page"`** on the link "My studies" when that page is shown (the progress steps already had
  `aria-current="step"`). `shell.css` draws that link's underline 2 px thick.
- **The brand mark** has `width="36" height="36"`, the size the stylesheet gives it, so it keeps that size when
  the stylesheet does not arrive.

Where the controls sit (`src/styles/shell.css`). The controls are an item of the header's own row. Nothing is
pinned to a corner, no row is kept above the header, and no rule uses `:has()` or `padding-top` for them.

- On the results page (`.header-inner.wide`) and on the saved-study pages (`.study-bar`) the header already is
  one row that wraps: brand, then the steps or the links. The place of the controls is the row's last item.
- On the saved-study pages the brand gives way (ruling F23 item 3; the rule is in `components.css` beside
  `.study-bar`): `.header-inner.study-bar > .brand { flex: 1 1 16rem; min-width: 0; }`. It may shrink and wrap
  its sentence, and it takes the free room, so the links and the controls stay together at the right and share
  the first row with the brand where they fit: at 1440 and 1100 px on my studies, study settings, the specimen
  and history pages and a saved study's results. No rule of the one-off headers changed for it.
- On the upload, review and publication pages the header is a column. Its first line, the brand, is wrapped in
  `<div class="header-top">`, a row of two items: the brand and the place of the controls.
- When the row is too narrow for the controls, they go to a line of their own, at the right end. They never
  overlap anything and no page scrolls sideways from 360 px.
- The place is written where the controls are seen, so the Tab key reaches the header's parts in the order they
  are seen (`checks/header.mjs`, group C).

**Room from the first paint** (ruling F23 item 2). With JavaScript on, the init script has set `data-theme` on
`<html>` before the first paint, and the empty place keeps the box the drawn controls will have:

```css
.shell-mount:empty { display: none; }                      /* JavaScript off: no box, no gap */
@media screen {
  :root[data-theme] .shell-mount { flex: none; min-height: 2.2rem; width: 15.25rem; }
  :root[data-theme] .shell-mount:empty { display: block; }  /* JavaScript on: the box, before app.js arrives */
}
```

15.25rem is the two buttons and the gap between them: the Appearance button is 10rem wide whatever its word
(the longest, "Appearance: System", is 134.03 px of text in IBM Plex Sans and 128.19 px in the fallback face, in
138 px of room), the Settings button 4.75rem (53.45 px and 51.48 px of text in 54 px), the gap 0.5rem; 2.2rem is
their height, that of the page's small secondary button. Measured in Chrome 158 with Plex and with the font
files blocked: the empty place and the drawn controls are the same box (244 x 35.19 px) on all seven kinds of
header at 1440 and 360 px. Print shows no box (`no-print`). If `app.js` never arrives although JavaScript is on,
the empty box stays at the end of the row or on a line of its own; it overlaps nothing (accepted by F23).
`tests/test_frontend_appearance.py` fails when the reservation is taken out, when it would apply without
`data-theme` or outside a screen block, or when its size is not the buttons' (proved by mutation in a copy).

Header height in px, light, Chrome 158, `checks/header.mjs` group A with `app.js` held back 3 s. Before this
follow-up: first paint -> with the controls; now: first paint = with the controls (dark gives the same):

| Page | 1440 | 1100 | 900 | 899 | 640 | 360 |
|---|---|---|---|---|---|---|
| upload | 170.34 -> 170.34; now 170.34 | 170.34 -> 170.34; now 170.34 | 191.34 -> 212.34; now 212.34 | 191.34 -> 212.34; now 212.34 | 199.16 -> 220.16; now 220.16 | 238.16 -> 274.16; now 281.34 |
| review | 170.34 -> 170.34; now 170.34 | 170.34 -> 170.34; now 170.34 | 170.34 -> 191.34; now 191.34 | 170.34 -> 191.34; now 191.34 | 181.16 -> 202.16; now 202.16 | 220.16 -> 256.16; now 263.34 |
| publication review | as review | as review | as review | as review | as review | as review |
| results | 96.59 -> 96.59; now 96.59 | 125.59 -> 132.59; now 139.78 | 113.16 -> 149.16; now 156.34 | 113.16 -> 149.16; now 156.34 | 88.17 -> 124.17; now 131.36 | 117.17 -> 153.17; now 160.36 |
| a saved study's results | 75.59 -> 96.59; now 96.59 | 96.59 -> 132.59; now 117.59 | 117.59 -> 153.59; now 160.78 | 117.59 -> 153.59; now 160.78 | 96.98 -> 132.98; now 140.17 | 138.56 -> 174.56; now 181.75 |
| my studies, study settings | 75.59 -> 115.59; now 96.59 | 75.59 -> 115.59; now 96.59 | 122.78 -> 122.78; now 143.78 | 122.78 -> 122.78; now 143.78 | 118.78 -> 158.78; now 165.97 | 181.36 -> 221.36; now 228.55 |
| sign-in (no controls) | 75.59 | 75.59 | 75.59 | 75.59 | 107.59 -> now 92.59 | 133.38 |

So the header no longer changes when the controls arrive: 0 px in height, and the brand, the steps, the links and
the note move by 0 px, with a layout-shift score of 0 for that arrival, on 84 page loads (7 headers, 6 widths,
light and dark; before: up to 40 px higher, parts moving up to 271.5 px sideways, scores up to 0.17 for that
arrival). Where a header is higher than its final height before, it is because the buttons are 7.2 px taller
(35.2 px, ruling F23 item 4) where they stand on a line of their own, and at 900 and 899 px on the saved-study
pages because the brand now shares the first row with the links and wraps its sentence there, while the
controls take the second row (the brand cannot give way enough for all three to fit at 900 px).

The publication review page scrolls itself to its outcome while it is read. The controls no longer move it
afterwards; where the page is long enough, the outcome stands 0.2 to 0.5 px below the window's top edge, as in
the tree before build step 2 (0.2 px). On the one-publication page at 1440, 900 and 899 px and the no-publication
page the page ends before the outcome can reach the top, in both trees; there the outcome stands where the page's
end puts it (19.5 px now, 3.2 px before build step 2), which follows from the length of the page below it (the
new type), not from the header.

Known behaviour (measured in Chrome; none of it changes a form or a result):

- **`app.js` does not load or fails**: the theme is still right (from `theme-init.js`), there are no controls,
  and their empty place keeps its box at the end of the header's row or on a line of its own (ruling F23 item
  2; pictures `A_*_app_js_never_arrives.png` of `checks/header.mjs`). With JavaScript off there is no box.
- **`theme-init.js` does not load or fails**: the page is first painted light; when `app.js` runs it sets the
  theme (the same `initTheme`, so "System" stays live and other tabs are followed). The sign-in page, which has
  no `app.js`, stays light.
- **A slow `app.js` delays nothing else.** The tag has `async`, so the browser does not wait for it before the
  page's "ready" moment and the deferred chart scripts. With `app.js` held back 3 s on the results page
  (`checks/header.mjs`, group D): page read after 143 ms, first chart ready after 747 ms, control drawn after
  3129 ms. Before increment 2 the same hold-back delayed the page's ready moment to 3094 ms and the first chart
  to 3741 ms.
- **`app.js` arrives before the header has been read** (possible with `async`, for example from the cache): it
  waits for the page to be read and then draws the control (`src/lib/ready.ts`; `checks/header.mjs`, group E).
- **While a form is being sent**, the page's "busy" script dims every other button; the control's button is left
  alone, stays usable, and a choice still applies (`checks/header.mjs`, group F). The submission is not
  disturbed.
- **The publication review page scrolls itself before the controls are drawn.** Since the F23 follow-up their
  place has its size from the first paint, so the outcome block stays where the page's own scroll put it.
- On the test pages of `checks/render_pages.py` a purple strip "LOCAL UI PREVIEW" with one link stands before
  the skip link (the preview application of `validation/local_ui_preview.py` adds it after `<body>`). The real
  site has no strip, and there the skip link is the first thing the Tab key reaches.

How light pages differ from before increment 2 (`snapshot.mjs`, `diff_snapshots.mjs --added skip-link --wrapper
header-top`, every single difference sorted by `.claude/specs/frontend/build_3/sort_differences.mjs`; the counts
are in `.claude/specs/frontend/build_3/progress.md`):

- with JavaScript off and in print: the two added elements (the skip link, which print does not show, and
  `.header-top`), and values of the brand that draw nothing different: as a row item it reports `flex-basis`,
  `flex-grow`, `min-height` and `min-block-size` differently, and on `.study-bar` headers its box is wider (its
  content stays where it was); and the 2 px underline of the link "My studies" on its own page. Nothing has
  moved.
- with JavaScript on: the same, and the control's new place: `.header-inner` is no longer `position: relative`
  and has no `padding-top`; headers are as high as the table above says instead of 36 px higher, and everything
  below a header stands higher or lower by exactly that header's change.

Since increment 4 the focus outline of the control is the one every element has (2 px in `--focus-color`, the
rule in `components.css`; see "Type and shape"); `shell.css` only draws it inside the rows of the menu, where an
outline outside the row would be cut off by the menu's edge. The control has no transition and no animation.

## The Settings dialog (increment 3)

The header island draws two buttons in one row: "Appearance: ..." and "Settings" (the same look: 35.2 px high,
the height of the page's small secondary button "Sign out ...", with the edge of every secondary control,
`--control-border`; ruling F23 item 4). Settings opens a dialog. The server writes none of it: no page and no template holds a word
of the dialog (`tests/test_frontend_settings.py`).

What the dialog holds, in order (the words are those of `.claude/specs/frontend/DESIGN.md` section 3.4):

- the title "Settings", the sentence "Appearance works now. The settings marked Planned do nothing yet.", and a
  close button (an icon; its name for assistive tools is "Close");
- **Appearance**, the one group that works: three segments, "Light", "Dark" and "System", and two sentences,
  "System follows your device's light or dark setting." and "Saved in this browser only. Other browsers and
  devices keep their own choice.";
- four groups of planned settings, twelve rows: Display defaults (5), Reports and exports (3), Updates and
  notifications (3), External analysis (1). Each row is the setting's name, the word "Planned" in a dashed
  outline, and one sentence that says what the setting will be for. Where saved studies are switched on, the
  last row ("Preferred Nextstrain dataset") has a second sentence about a saved study's Nextstrain link.

**One choice, two views.** The segments and the header menu both read the choice with `usePreference()` and
change it with `setPreference()` of `src/appearance/store.ts`; neither keeps a copy. So a choice made in one
shows in the other at once, and a choice made in another tab of the site shows in an open dialog too. A choice
writes the one key `ugs.appearance` and nothing else, as before.

**A planned row does nothing, by construction.** `PlannedRow.tsx` draws text: a `div role="group"` named by the
setting, described by its purpose and marked `aria-disabled="true"`. It has no button, field or link, no handler
of any event, no state and no effect, and the keyboard cannot stop on it. The dialog has no Save button: the one
working setting applies when it is chosen. So a planned setting cannot make a request, store anything, start a
timer, ask for notifications or change how the application behaves. Three kinds of test keep it so:

- `src/shell/SettingsDialog.test.tsx` clicks and keys every element of every planned group while every way of
  doing something is watched; a second test watches what merely drawing the controls and opening the dialog
  starts (no timer set for later, no request, no notification, nothing stored);
- `tests/test_frontend_settings.py` reads the built script (no repeating timer, no `Notification`, no reload, one
  `setItem`, no "Save") and the source of the row;
- `checks/settings_dialog.mjs` does it in Chrome, with the browser's own request log, storage, cookies, timers,
  the address, the history and every change of the document watched.

**What the server tells it.** Only whether saved studies are switched on. `templates/_header.html` writes
`data-studies-enabled="{{ 'yes' if studies_enabled else 'no' }}"` on the island's element; `studies_enabled` is
given to every template by the application itself, so no view changed. `main.ts` takes the word `yes` as on and
anything else as off.

**No portal.** shadcn's dialog normally draws at the end of `<body>` (Radix's Portal). This one is drawn where it
is written, inside `.shell-mount`, for two reasons: that element carries `no-print`, so paper never shows an open
dialog, and the page's "busy" script leaves that element's buttons alone, so the dialog still closes while a form
is being sent. It still covers the whole window, because the dimmed layer and the box are `position: fixed` with
`z-index: 50` (the highest of the pages' own is 30, the skip link), and no ancestor of the header clips,
transforms or filters. A later rule that gives the header or one of its ancestors a `transform`, `filter` or
`contain` would cut the dialog to that element; `checks/settings_dialog.mjs` (groups A and D) fails then.

Looks (`shell.css`, the classes in `dialog.tsx`, `radio-group.tsx`, `SettingsDialog.tsx` and `PlannedRow.tsx`;
measured by `checks/settings_dialog.mjs`, group C, in light and dark):

| Part | Sizes | Colours (tokens) |
|---|---|---|
| Settings button | 76 x 35.2 px (4.75rem x 2.2rem), 14 px / 600, padding 0 10 px, radius 4 px (`--radius-small`), 8 px after the Appearance button (160 x 35.2 px, 10rem wide for all three of its words) | fill `--surface`, edge `--control-border`, text `--heading`; pointed at: fill `--surface-alt`, edge `--accent`, text `--accent-strong` |
| dimmed layer | the whole window | `--overlay-scrim`: `rgba(15, 22, 29, 0.45)` in light, `rgba(0, 0, 0, 0.6)` in dark |
| box, window wider than 640 px | min(40rem, window - 32 px) wide, as high as its content up to 85% of the window, in the middle; 1 px edge, radius 8 px (`--radius`), shadow `--shadow-2` | fill `--surface-raised`, edge `--ink-muted`, text `--ink` |
| box, 640 px and narrower | a sheet that fills the window: no edge, no radius, no shadow | fill `--surface-raised` |
| title row | padding 12 px 16 px, 73 px high (93 px at 360, where the sentence takes two lines); stays at the top: only the part under it scrolls; 1 px line below | fill `--surface-raised`, line `--border`; title 20 px / 600 in `--heading`; sentence 14 px in `--ink-muted` |
| close button | 30 x 28 px, padding 0 6 px, icon 16 x 16 px | as the Settings button |
| content (the part that scrolls) | padding 0 16 px 16 px; each group 12 px padding above; 16 px and a 1 px line between groups. A region named "All settings" and a Tab stop (ruling F23 item 5); its focus outline is drawn 2 px inside its edge | line `--border` |
| group heading | 16 px / 600 | `--heading` |
| segment | 40 px high, 14 px / 600, padding 0 12 px, radius 4 px, 8 px apart, equal widths; side by side, under each other at 420 px and narrower | not chosen: fill `--surface`, edge `--control-border`, text `--heading` (pointed at: fill `--surface-alt`); chosen: fill and edge `--accent`, text `--on-accent` |
| sentence under the segments | 14 px / 400, 8 px above | `--ink-muted` |
| planned row | 12 px above; name 14 px / 600; purpose 14 px / 400 | name `--ink`, purpose `--ink-muted` |
| the word "Planned" | 12 px / 600, padding 0 8 px, 1 px dashed edge, fully rounded (about 64 x 18 px), 8 px after the name | text `--ink-muted`, edge `--neutral-border` (since increment 4; before, the muted ink), no fill |
| focus outline | 2 px solid, 2 px away | `--focus-color` |

Lowest contrast measured: text 6.22:1 in light (the chosen segment's text on its fill) and 7:1 in dark (muted
text on the dialog); the dashed edge of "Planned" 3.54:1 in light and 3.72:1 in dark, the other edges and the
icon at least 6.22:1 in light and 6.31:1 in dark; the focus outline 6.22:1 in light and 8.69:1 in dark. The pairs are in `src/styles/contrast.ts`. The sizes in the table are those measured after
increment 4 (the corners went from 6 and 10 px to 4 and 8 px; the Settings button is 2 px wider in IBM Plex
Sans). Since increment 4 the dashed outline of "Planned" is the design's `--neutral-border`, like the page's own
"experimental" mark (increment 3 drew it in the muted ink, because the light value of `--neutral-border` then
reached only 1.74:1; it is 3.54:1 now). Since the F23 follow-up the two header buttons, the close button and
the segments have the edge of every secondary control, `--control-border` (3.54:1 on white in light; 5.02:1 on
`--surface` and 4.5:1 on `--surface-raised` in dark; the pairs are in `contrast.ts`). The menu box and the dialog
box are surfaces, not controls, and keep the muted ink as their edge.

How it behaves (measured in Chrome, `checks/settings_dialog.mjs`):

- A click, Enter or Space on Settings opens it; the focus goes to the close button. Tab and Shift+Tab stay
  inside (three stops: the close button, the part that scrolls, the segments); the arrow keys choose a segment.
- **Scrolling with the keyboard** (ruling F23 item 5). The title row stays at the top and the part under it
  scrolls. That part is a region named "All settings" and a Tab stop of its own (`dialog.tsx`: `role="region"`,
  `aria-label`, `tabIndex={0}`, no handler). With the focus on it the browser's own keys scroll it: the arrows,
  PageUp and PageDown, Home and End (`checks/settings_dialog.mjs`, group B, at 1440 x 700 and 360 x 740: End
  brings the last planned group into view). The name is not shown on the page; "All settings" says what the
  part holds and is not the dialog's own name "Settings", so a screen reader announces something different
  when the focus moves there. The segments keep their own arrow keys (Radix's radio group takes PageUp,
  PageDown, Home and End there too, so from a segment one Shift+Tab leads to the part that scrolls). The mouse
  wheel and touch scroll it wherever the focus is.
- A click on text in the dialog puts the focus on the part that scrolls (the nearest element that can take the
  focus); the keys above then scroll it.
  A double click on a planned row selects a word, as on any text, and does nothing else.
- Escape, the close button and a click beside the box close it, and the focus is back on the Settings button.
- While it is open the page behind cannot be scrolled or clicked, and nothing the reader sees of the page is
  changed: text typed into a form before is still there after, and the page is where it was, also when it was
  scrolled a little.
- What Radix's dialog adds outside the header's element while it is open (measured with a scratch script): on
  `<body>` the attribute `data-scroll-locked` and the inline style `pointer-events: none`; in `<head>` one
  `<style>` element that stops the page's scrolling; in `<body>` two empty, invisible elements that keep the
  focus inside (0 x 0 px, opacity 0); and `aria-hidden` on the other parts of the page, for assistive tools.
  The site's policy allows inline styles (`style-src 'self' 'unsafe-inline'`), and no violation was reported.
  All of it is taken away on closing; what stays is an empty `style` attribute on `<body>`, which changes
  nothing.
- Nothing is animated: the layer and the box appear and go at once, also with "reduce motion".
- The page never scrolls sideways because of it, and the box never scrolls sideways itself, from 360 px.
- Print with the dialog open: paper shows the page as with the dialog closed. Back on screen the dialog is still
  open; Chrome may have taken the focus off its (hidden) button meanwhile, and the next Tab is inside it again.
- When the box is scrolled down and Tab moves to the segments, Chrome brings the focused segment fully into view
  below the title row.
- With `app.js` blocked or JavaScript off there is no Settings button and no word of the dialog (with `app.js`
  blocked the controls' place stays an empty box; with JavaScript off it has none).
- On the harness pages that have the purple strip "LOCAL UI PREVIEW" (upload, review, my studies) it lies under
  the dimmed layer like the rest of the page (measured with a scratch script: the layer is what a click there
  meets).

How pages with the dialog closed differ from increment 2 (`snapshot.mjs`, then `diff_snapshots.mjs
--allow-added-custom-properties`, every single difference sorted by
`.claude/specs/frontend/build_3/sort_differences_3.mjs`; the counts are in
`.claude/specs/frontend/build_3/progress.md`):

- with JavaScript off and in print: nothing. (Left out by that option, and printed by it: five variables that
  exist only now, `--overlay-scrim` and Tailwind's `--tw-text-xl`, `--tw-text-xl--line-height`, `--tw-text-base`,
  `--tw-text-base--line-height`. Every element inherits a variable; these are used by three rules only, the
  dimmed layer and the two text sizes of the dialog, and no template has a class that uses them.)
- with JavaScript on: the header's parts stand or measure differently where the wider pair of buttons takes
  room (places and sizes only: no colour, font or border), headers are as high as the table in "The shared
  header" says, and everything below a header stands lower by exactly that header's change. The snapshot tool
  does not record what is inside the place of the controls; the two buttons themselves are measured by
  `appearance_control.mjs`, `header.mjs` and `settings_dialog.mjs`.

Size of the built files (2026-12-09): `app.js` 359 kB (about 114 kB gzipped), `app.css` 76 kB (about 13 kB gzipped), `theme-init.js` 0.8 kB;
no later chunk yet. The dialog and the radio group added about 15 kB to `app.js` and 3 kB to `app.css`. React and
Radix are most of `app.js`; it is loaded as a module after the page, from the browser's cache on later pages.
Since increment 4: `app.css` 81 kB (about 14 kB gzipped); `app.js` is as large as before (one class name of the
word "Planned" changed in it); `theme-init.js` did not change by a byte; and six font files, 107 kB together, of
which a page fetches two or three (see "Type and shape").

## Type and shape (increment 4)

**Fonts.** IBM Plex Sans for text, IBM Plex Mono for code and identifiers (both under the SIL Open Font License
1.1). They are files of this application: `src/styles/fonts.css` names six `.woff2` files of the two Fontsource
packages, the build copies them unchanged to `static/app/assets/` with a hash in each name, and the built
stylesheet asks for them at `/static/app/assets/...`, which the site's policy already allows
(`default-src 'self'`). No page asks another host for anything, and no template changed.

| File in `static/app/assets/` | Size |
|---|---|
| `ibm-plex-sans-latin-400-normal-*.woff2` | 22,588 B |
| `ibm-plex-sans-latin-600-normal-*.woff2` | 24,252 B |
| `ibm-plex-sans-latin-ext-400-normal-*.woff2` | 15,980 B |
| `ibm-plex-sans-latin-ext-600-normal-*.woff2` | 16,448 B |
| `ibm-plex-mono-latin-400-normal-*.woff2` | 14,648 B |
| `ibm-plex-mono-latin-ext-400-normal-*.woff2` | 13,356 B |

- All six together are 107,272 B. A browser fetches a file only when the page shows a character of that file's
  range in that face and weight (`unicode-range`). Measured in Chrome 158: the upload page fetched the two latin
  Sans files, 46,840 B; a results page also the latin Mono file, 61,488 B in all. No page of the synthetic
  examples fetched a latin-ext file (those hold letters such as ő and ł, for names).
- `font-display: swap`: text shows at once in the fallback face and is drawn again when the file arrives, so a
  first visit can show a short change of face. Nothing is preloaded.
- **The fallback face** (ruling F23 item 7). `fonts.css` declares "IBM Plex Sans Fallback": Arial, a font of
  the visitor's own system (`src: local("Arial")` and `local("Arial Bold")`: no file, no address), drawn at
  about the width of Plex (`size-adjust` 101.2% in regular, 96.8% in semibold) and with Plex's line metrics
  (`ascent-override` 102.5%, `descent-override` 27.5%, `line-gap-override` 0%). It stands second in
  `--font-sans`. Before it, the text waiting for Plex was drawn in the system font (Segoe UI on Windows), which
  is narrower, so a header's sentence could take one line less and the header grew when Plex arrived: with the
  font files held back 2.5 s (Chrome 158, a scratch script of the follow-up) my studies and study settings grew
  by 40 px at 1440 px before the follow-up and by 21 px after its header changes, the upload page and a saved
  study's overview by 21 px at 900 px (layout-shift score up to 0.68 for that arrival). With the
  fallback face no header of 12 pages at 1440, 1100, 900, 899, 640 and 360 px changes its height when Plex
  arrives. Where Arial is not installed the next font of `--font-sans` is used, as before. Mono has no fallback
  face (no header uses it).
- **Late fonts still move page content below the header** (measured in the repair after the confirmation of
  build step 2, Chrome 158, font files held back 2.5 s, 29 pages at the six widths; the confirmation's
  `fonts.mjs` and `cls.mjs`, two runs each). The header's height changes by 0 px on all 174 page views. The
  fallback face is not exactly as wide as Plex, so a paragraph can take one line more or less when Plex
  arrives. Layout-shift scores after the fonts arrive: the publication review without a publication at 360 px
  0.1845 (the outcome and all below it move 24 px), a saved study's results at 1100 px 0.0455 ("Last committed
  import" moves 23 px and back), upload and pooled upload at 640 px 0.0361 (the header link "See an example
  dashboard" moves 18 px inside the header, whose height stays), a new import batch at 1100 px 0.026, the
  publication review with proposals at 900 px 0.0219.
  Inside a header whose height stays, a part can still move when Plex arrives (second confirmation, same
  method): at 640 px the link "See an example dashboard" on the two upload pages changes its line (467 px
  sideways, 18 px up); other header parts move at most 7.9 px at 900 and 899 px and 6.3 px on the results
  pages at 1440 px. Accepted by ruling F24: the fallback face is tuned for header heights, not for every line.
- **The publication review's own scroll at 360 px** (accepted as it is by ruling F24; the measurements are in
  `.claude/specs/frontend/build_3/progress.md` section 35). The page's script (`templates/index.html`) scrolls its outcome to the top while the
  page is still being read, so in the fallback face, and the scroll is smooth (`html { scroll-behavior: smooth }`),
  so its end point is fixed before Plex arrives. At 360 px a paragraph above the outcome takes one line more in
  Plex, and the outcome ends 22 px below the window's top (0.2 px before build step 2; at 1440, 1100, 900, 899
  and 640 px it ends within 1.5 px of the top). Preloading the two latin Sans files (`<link rel="preload">`) was
  tried and does not settle it: in 4 of 6 loads the fonts still came after the scroll had been aimed.
- Only the weights 400 and 600 exist as files, so the rules use only those two (`b` and `strong` are set to 600).
  There is no italic file: the few slanted words are slanted by the browser.
- Numbers in columns. The six files do not carry the OpenType feature `tnum`, but every digit of the three faces
  already has the same width (measured in Chrome: ten different digits are exactly as wide as ten times one
  digit, with and without `font-variant-numeric: tabular-nums`). So columns of numbers line up; the rule stays
  on tables and stat values for the fallback font.
- If a font file does not arrive, the page stays in the fallback face (Sans) or the system font (Mono);
  `--font-sans` and `--font-mono` end with the fallbacks the pages had before.
- Form controls take the page's font from `input, button, select, textarea { font: inherit; }`. The button a
  file field draws itself ("Choose Files") is a part of its own that this does not reach; it was drawn in Arial
  until the rule of `input[type="file"]::file-selector-button` said `font: inherit` too.
  `checks/type_everywhere.mjs` asks every text and every control on every page for its font, weight and size.
- A character the files do not hold is drawn by the system font. The left and right arrows (in "← Back to
  upload", "Follow one shared variant step by step →", between an original and a proposed value) and the signs
  "≤" and "≥" are such characters: the latin files hold the up and down arrows only, and no file of the two
  packages holds the others (read from the files' character maps). On Windows they are drawn in Segoe UI. Not
  changed: it would need another font file or other characters in the pages.
- A page on paper can ask for a font file the screen did not need (opened panels with identifiers in Mono).
- The charts keep their own font: they were drawn by `static/charts/`, which this work did not touch; since build
  step 4 they are drawn by `src/charts/` with the same font until the chart theme step (increment 10).

**The scale** (`tokens.css`; in rem, so the browser's text size setting still applies; `--text-md` is `1rem`):

| Tokens | Size / line | Used for |
|---|---|---|
| `--text-xs`, `--line-xs` | 12 / 16 px | badges, step numbers, the small upper-case labels, notes under numbers |
| `--text-sm`, `--line-sm` | 14 / 20 px | tables, help text, `h4`, `h5` (a table's title under an `h4`; 600 like every heading), most secondary text |
| `--text-md`, `--line-md` | 16 / 24 px | body text, `h3` |
| `--text-lg` | 18 px | the brand name (`h1`), step titles, the headline of a result |
| `--text-xl`, `--line-xl` | 20 / 28 px | section headings (`h2`) |
| `--text-2xl`, `--line-2xl` | 24 / 32 px | the page's question (18 px at 640 px and narrower), the large metric |
| `--text-num`, `--line-num` | 28 / 36 px | the numbers of the surveillance overview (24 px at 760 px and narrower) |

The body's line height is 1.5 (it was 1.55). A fixed line height is set only where the design names one
(headings, tables, help text, the numbers); other text keeps the body's 1.5. The `--line-*` tokens are this
build's own names; the design gives the values without naming tokens.

**Shape.** `--radius` is 8 px (cards, panels, the dialog; was 10 px) and `--radius-small` 4 px (buttons, fields,
code, small boxes; was 6 px); round marks stay fully round. Cards and sections have an edge and no shadow. Three
shadows remain: `--shadow-1` under the jump bar when it sticks, `--shadow-2` under the menu, the picker list and
the dialog, and `--shadow-up` above the action bar at the bottom of the window. `--shadow-up` is this build's own
token: it keeps the upward shape that bar always had, where the design's `--shadow-1` would fall onto the bar
itself.

**Focus.** One rule in `components.css` draws it for every element the keyboard stops on:
`:focus-visible { outline: 2px solid var(--focus-color); outline-offset: 2px; }` (1 px away on fields). Before,
the indicator was a 3 px glow at 35% that could not be seen on light fills. The outline is drawn inside the
element where an outline outside would be cut off: on the rows of the Appearance menu, and on the segments of the
upload page's mode switch (on the chosen segment in that segment's text colour). On a chart area it is the same
outline: since build step 4 the chart area is the chart paper of the theme, on which the focus colour holds
(before, the area stayed white in dark and the outline took the chart's dark ink; `checks/chart_focus.mjs` puts
the focus there and measures it). Two elements show no outline on purpose: `<main>`, the skip link's target, and the
result box that the page's own script moves the focus to after an analysis (`.conclusion:focus`; that rule is
older than this work and now leaves the box without any indicator, where it used to get the glow).

Two more rules belong to it, both found by walking every page with the Tab key (`checks/focus_seen.mjs`):

- A date field has a second stop of the Tab key, its calendar button, where the field itself does not count as
  focused for `:focus-visible`. `input[type="date"]:focus-within` shows the same outline there (before, that
  stop showed only Chrome's own thin ring around the small calendar picture and not the site's outline: 115
  such stops at five widths, in the date fields of the chart toolbars on the results pages and in those of the
  saved-study pages).
- The action bar of the review and publication pages sticks to the bottom of the window, and a stop that the
  browser brought into view at the window's lower edge lay under it (74 stops before, at 641 px and wider).
  `html:has(.action-bar.sticky, .action-bar:not(.top-actions)) { scroll-padding-bottom: 12rem; }` makes the
  browser keep that much of the window free when it brings the focus into view, on the pages that have such a
  bar and only there; 12rem is the highest bar measured (168 px: three lines of buttons on the publication
  review between 641 and 700 px wide) and its gap. At 640 px and narrower the bar does not stick and nothing is
  kept free. Mouse scrolling and the page's own scripts are not changed by it, and a browser without `:has()`
  behaves as before.

Inside a box that scrolls sideways the outline of a focused element could be cut at the box's side, because
Chrome does not scroll a box sideways for an element that is already partly in view (before build step 3: 66
stops, "File details" in the files table at 360 px and the last visible link of the results pages' section bar).
Build step 3: `src/lib/focus-in-view.ts` (in `app.js`) scrolls such a box (`.scroll`, `nav.sections`) just enough
to show the focused element whole when the focus arrives inside it, `scroll-margin` leaves the outline's room, and
`.scroll` has 4 px of room inside its edges. `focus_seen.mjs` now fails on a cut outline. With JavaScript off the
box is not scrolled, and such an outline can still be cut.

**Width of a line of text.** `--measure` is `63ch` (ruling F23 item 6; it was `70ch`). `ch` is the width of the
digit 0, and that digit is wider in IBM Plex Sans (9.6 px at the usual text size) than in the system font, so
`70ch` made a paragraph 672 px wide in Plex where it had been 604 px. `63ch` gives it the old line length again:
a `.purpose` paragraph of a results page is 604.8 px wide at 1440 px, 603.75 px before build step 2 (measured
in Chrome). A paragraph in smaller text keeps the measure in its own `ch` (the saved-study pages' 14 px notes:
453.6 px, 483.2 px before build step 2). In print the measure stays `100ch`.

**A wide table inside a form.** `form > * { min-width: 0; }` lets a part of a form be narrower than the widest
thing inside it. A form is a grid, and without this rule an opened file preview on the review page made the
whole page wider than the window (by 150 px in a 900 px window before this increment, by 180 px with the wider
letters of the new font; `checks/opened_disclosures.mjs` found it on the four review pages and on the
publication step, from 1100 px down). Now the table scrolls inside its own box (`.scroll`), as tables outside
a form already did. Nothing changes on a page whose disclosures are closed.

**Colours changed on purpose.** Light (`LIGHT_VALUES` records each):

| Token | Before | Now | What it draws; contrast now |
|---|---|---|---|
| `--control-border`, `--neutral-border` | `#b9c6d2` | `#7b8a99` | edges of fields, of the file boxes and of the neutral mark; 3.54:1 on white, at least 3.23:1 on the pale fills (was 1.74:1) |
| `--warn-border` | `#e3c372` | `#b08318` | edge of warning boxes and marks; 3.44:1 on white, at least 3.14:1 on the pale fills |
| `--row-hover` | `#fafcfd` | `#f6f9fb` | the table row under the pointer |
| `--score-moderate` | `#3f8f99` | `#2c7e88` | the middle score band; 4.05:1 on the bar's track |
| `--score-low` | `#93a4b3` | `#758594` | the low score band; 3.25:1 on the track |
| `--disabled-fill` | `#a7b3be` | `#e9eef3` | a button that cannot be pressed: pale fill, `--border-strong` edge, `--ink-muted` text (it was white text on grey) |
| `--focus-color` | (new) | `#0d6b75` | the focus outline; at least 5.3:1 on every light surface |
| `--radius`, `--radius-small` | 10 px, 6 px | 8 px, 4 px | corners |
| `--shadow-1` | an upward shadow | `0 1px 2px` at 8% | the sticking jump bar |
| `--shadow-2` | `0 6px 24px` black at 25% | `0 4px 16px` navy at 16% | menu, picker list, dialog |

The arrow between an original and a proposed value is `--ink-muted` in both themes. Dark: `--surface-alt`
`#1a2530` -> `#1c2834` (1.10:1 on the surface, so striped and pale areas can be told apart), `--disabled-fill`
`#2a3846` -> `#1c2834`, `--focus-color` `#7fd4db` (new; at least 7.2:1 on every dark surface), and the dark
shadows in the shapes above. `--on-disabled` and `--surface-blocked` are gone (nothing uses them). `--focus`,
`--shadow` and `--sprint4`, no longer used since then, went in build step 5 (below).

Where this differs from the design, and why, is listed in `.claude/specs/frontend/build_3/progress.md`
(section 19, and the section "Repair" for what an independent check found later: the size of the metric
numbers on a results page, the corners of some notices, the heights of buttons and fields, the weight of a
field's text, the spacing of letters in badges; these are left as they were for the increments that restyle
those pages). What keeps it so: `tests/test_frontend_type.py` (the font files, the scale and every heading
level, the focus rules, the shadows and corners, the rule for wide tables in a form, no other host in a
stylesheet source), `tests/test_frontend_tokens.py` (every light value), the contrast gate
(`src/styles/contrast.test.ts`), `checks/contrast_sweep.mjs` in light and in dark, `checks/chart_focus.mjs`,
`checks/opened_disclosures.mjs`, `checks/focus_seen.mjs` and `checks/type_everywhere.mjs`.

## Shared components (build step 3)

The page rules of `components.css` that every page uses, with the values of DESIGN.md 2.6 unless said:

| Component | Rule (selectors) | Looks |
|---|---|---|
| Primary button | `button` | accent fill, on-accent text 600, 40 px (`.big` 48 px), 4 px corners; pointed at `--accent-strong`; pressed `--accent-active` |
| Secondary button, link drawn as a button | `button.secondary`, `a.button-link` | surface, `--control-border` edge, heading text; pointed at surface-alt with the accent edge; pressed `--surface-sunken` |
| Small button | `button.small`, `a.button-link` | 14 px text, 2.2rem (35.2 px) high: the header's own buttons are 2.2rem (ruling F23 item 4), so the design's 32 px is not used |
| Danger button | `button.danger` | surface, `--error-border` edge, `--error-ink` text; pointed at `--error-bg`; pressed: the edge in `--error-ink`. A kind of button, not a status (ruling F18): it is on exactly three buttons, each also `secondary`, the actions that discard or archive: "Discard" (`studies/batch.html`), "Archive study (read-only)" (`studies/history.html`), "Label as simulated records (cannot be undone)" (`studies/settings.html`). No confirmation step was added |
| Disabled button | `button:disabled` | as before (increment 4) |
| Text field, select, text area | `input[type=text|number|password|url|date|search|email]`, `select`, `textarea` | 40 px, `--field-bg`, `--control-border`, value 400 at 16 px also inside a label; pointed at: `--ink-muted` edge; disabled: disabled fill, `--border-strong`, `--ink-disabled`; read-only: surface-alt |
| Checkbox, radio | `input[type=checkbox|radio]` | native, 18 px (24 px at 420 px and narrower), accent colour; `label.check` keeps the box level with the first line |
| File field | `input[type=file]` | dashed `--control-border` on surface-alt, 14 px; its button as a secondary button, 35.2 px; pointed at: the accent |
| Label, help, note | `label`, `.help`, `.note` | 14 px / 20 px; labels 600, help and notes muted 400 (settled here, F23 item 9) |
| Notice | `.notice-box` (information, also the flashed messages), `.synthetic-note`, `.warn` (limited), `.error`, `p.problem` (attention), `.review-status.ready / .needs`, `.statement`, `.unavailable` | the kind's pale fill, a 4 px rule on the left in the kind's colour, 4 px corners; the first words say what it is |
| Badge | `.badge`, `.level`, `.state` | pill, 12 px / 18 px, 600, no letter spacing; the word is the label |
| Table | `table`, `th`, `td` | 14 px, tabular numbers, header on surface-alt and sticky in its box, 6 x 8 px cells, a 1 px line between rows, the row under the pointer `--row-hover` |
| Box that scrolls sideways | `.scroll` (and the results pages' `nav.sections`) | 4 px of room inside its edges; its own outline is drawn inside it; a focused element inside is scrolled into view whole by `app.js` (`src/lib/focus-in-view.ts`, with `scroll-margin`); "File details" in a table cell is only as wide as its words |
| Disclosure | `details summary` | 600; pointed at: the strong accent |
| Busy banner, spinner | `#working`, `.spinner` | inverse colours at the bottom, centred by its insets (no longer half the window wide on a phone), as wide as its words up to 40rem; the server's words and clock only, no percentage; the spinner 20 px and still with "reduce motion" |
| Evidence score meter | `.score-meter` | the sunken track with the controls' edge (3.03:1 against the track's fill, 3.54:1 on white); the three bands as before, each at least 3:1 on the track |

`src/styles/contrast.ts` holds the pairs of the new tokens (pressed button, field fill, the meter's edge).

## The figure Expand button (build step 3, increment 8)

`src/figures/FigureExpand.tsx`. When the page has been read, `app.js` looks for the image-only figures: a
`<figure>` whose image box (`.static-figure`, written by the results page's figure macro) holds an image, with no
interactive chart (`.ichart[data-chart]`) beside that box or beside any box the figure sits in. The chart's state
does not matter: an image beside a chart is the chart's fallback (ruling F17 item 4), and the figures of the
"Changes over time" panel are the fallback of its chart. The overview's charts (`.sv-chart`) have no image box, so
they never get a button (F17 item 3); the retained report holds only the overview and gets none.

For each such figure `app.js` makes an empty `<div class="figure-tools no-print">` right after the image box and
draws into it one button, "Expand" (its accessible name "Expand: <the figure's title>"; `type="button"`). The
button opens the shared dialog (`components/ui/dialog.tsx`, class `figure-dialog`: up to 72rem wide; at 640 px and
narrower the full-window sheet, where the image keeps a width of 40rem and its part of the dialog scrolls
sideways). The dialog shows the figure's title, the same image (the same address, the same alt text) and the
paragraphs of its caption copied as text; the caption describes the dialog. No link, disclosure, form or field is
copied. Nothing is sent, stored or read from the image's pixels.

What the server page holds is unchanged: without JavaScript, on paper (the row is `no-print`) and when `app.js`
does not arrive, the figure is the server's, with no gap. When `app.js` arrives late, what is in the window moves
by at most one button row, 43.2 px (`checks/figure_expand.mjs`, group D). While a form of the page is being sent,
the page's "busy" script marks these buttons as unavailable like every other button outside the header (rule 7 of
"The header control and how an island is built"): a click on them then opens no dialog, and in a dialog that is
already open the Close button is dimmed too, while Escape still closes it (measured in Chrome after build step 3).

## The interactive charts (build step 4, increments 9a to 9h)

The seven browser charts of the results pages moved one by one from the old modules in `static/charts/` onto one
shared chart frame in `src/charts/` (DESIGN.md section 5, rulings F3, F9, F26): `depth_distribution` (9a),
`sampling_timeline` (9b), `pcoa` (9c), `vaf_depth` (9d), `genome_positions` (9e), `vaf_series` (9f),
`longitudinal` (9g). While they moved, `static/charts/main.js` mounted only the names still in its `MODULES`
table, so no chart was ever drawn by both. Increment 9h deleted `static/charts/` and its script tag; the vendored
Plotly tag carries the page's nonce. Up to 9h the charts looked exactly as before; increments 10 and 11 (below)
gave them the theme and the frame.

How a chart is drawn:
1. The server writes an empty, hidden `div.ichart[data-chart][data-results]` beside each chart's static PNG
   (`templates/index.html`, macro `show_figure`); those lines did not change.
2. `main.ts` calls `mountCharts(document)` inside its one wait for the page. `charts/mount.ts` watches the
   figure of each chart it knows (IntersectionObserver, 400 px ahead) and, when Plotly has loaded, imports that
   chart's own chunk (`static/app/chunks/<Kind>Chart-<hash>.js`, with a shared chunk for the frame).
3. The chunk's `load()` asks for `meta.json` and the chart's own files (`data.ts`: GET
   `/results/<id>/chart-data/<name>.json`, the existing route; `vaf_series` and `longitudinal` also the chunk file
   of the shown mutation, `<name>/<n>.json`) and checks their form (`types.ts`). The one other request is the
   changes-over-time re-run (`postJSON`: POST `/results/<id>/longitudinal/rerun` with today's JSON body); `data.ts`
   is the only file that calls `fetch`.
4. React draws the chart into the container; after Plotly's first drawing the container gets `data-state="ready"`,
   the static PNG is hidden and its link reads "Download report version of this chart (PNG, full analysis)".
   Otherwise `data-state="failed"`, the PNG stays and one sentence says why (the same sentences as before; for a
   PCoA with no axis the sentence of ruling F20 below).

The files: `types.ts` (the chart files' forms and their guards; null means missing, never 0), `data.ts` (loading
with one request per file and page), `mount.ts` (the container contract above), `selection.ts` (the window events
`ichart:sample` and `ichart:mutation` that link the charts, also with the old modules), `plotText.ts` (uploaded
text escaped before it goes into Plotly; rounding for display), `theme.ts` (the chart colours, `LIGHT` and `DARK`,
and the shared layout), `Plot.tsx` (our own wrapper over `window.Plotly`: `Plotly.react` when the figure changes,
one ResizeObserver with a 120 ms pause, the legend and the narrow layout, the view key, Plotly's resize handler and
image button off, `Plotly.purge` on unmount; since the repair of build step 5 Plotly's toolbar, whose links have no
name, is `aria-hidden` for screen readers, which use the chart menu), `ChartFrame.tsx` (toolbar with the chart menu, the scope sentence
that describes the plot, the plot with its "nothing to show" overlay, the CSV download, the "Data table"
disclosure), `ChartMenu.tsx`, `ExpandDialog.tsx`, `DataTable.tsx` (increment 11, below), `controls.tsx` (the
toolbar fields; typed values act on the browser's "change" event, as before), `export.ts` (the PNG, SVG and CSV
downloads). Per chart: `buildFigure.ts` (a pure function from the chart file and the chart's state to Plotly's
data and layout), `rows.ts` (the displayed rows for the table and the CSV, and the sentences), `<Kind>Chart.tsx`
(the state and the controls). The changes-over-time chart (`longitudinal/`) has two figures in two frames (the
time course, and the estimated changes in a named scroll box, `ChartFrame`'s `scrollLabel`), the model summary and
the "Analysis settings" re-run panel. Pooled frequencies (VAF) and individual carrier shares (100 x Carriers /
Callable_Sequences, the one sum done here) are always separate figures.

What each chart keeps as React state (for the theme, menu and table steps): depth `{set, log, bins, from, to}`;
sampling `{sites, start, end, selected}`; pcoa `{x, y, color, selected}`; vaf_depth `{view, sample, mutation, from,
to}` plus `chosen` (the box-selected rows, which do not redraw the plot); genome `{bases, pooled, individual, from,
to, selected}` plus the Region value; vaf_series `{keys, sites, start, end, showUnc}` plus the loaded mutations;
longitudinal `model {selected, source, entry, version}` (redraws both figures), `course` and `est` (each its own
figure), and the re-run's `pending` settings. A new state object makes a new figure and a new view key
(`useViewKey` in `Plot.tsx`), so the zoom is reset where the old charts also redrew; see "The chart theme" below.

The old modules' words are kept: `__fixtures__/chart_strings.json` holds every sentence, label and note of
`static/charts/*.js`, extracted before 9h deleted them, and `charts.test.ts` checks that each is in the sources with
their comments taken out (a word kept only in a comment does not count). Known limit: this reads the code's text,
not what is drawn; `checks/chart_numbers.mjs` compares the drawn words with the baseline. Each chart's test also pins
the exact list of series it draws from the saved files, so a series computed in the browser cannot be added unseen.

What changes for a reader, on purpose: uploaded names in trace names, tick labels and hover text now print as
written (a site called `<b>North</b>` shows those characters instead of bold text; a quote shows as a quote, where
hover text showed `&quot;` before); the saved study's PCoA, which has no axis with a positive eigenvalue, says so
instead of reporting a program error ("The interactive chart is not available: no PCoA axis has a positive
eigenvalue for this result, so there are no axes to draw. The static chart below shows the stored result.").

How a move is proved: `checks/chart_numbers.mjs` on the rendered pages against the record made before step 4
(`compare` must say "0 difference(s)" apart from the F20 sentence), the tests in `src/charts/**/*.test.ts(x)`,
`tests/test_frontend_charts.py` and `tests/test_frontend_chart_page.py` (every script tag of a results page
carries the nonce first; no `/static/charts/`).

## The chart theme (build step 4, increment 10)

The charts follow Light, Dark and System like the rest of the page (DESIGN.md 5.3; rulings F4, F9, F22, F23 item
9, F26). `theme.ts` holds the chart's own colours twice, `LIGHT` and `DARK`, and `tokens.css` holds the same values
as `--chart-*` tokens (with `--chart-veil`, the "nothing to show" overlay); `theme.test.tsx` keeps them equal, and
the contrast gate (`src/styles/contrast.ts`) checks the chart pairs: text and tick labels on the chart paper and
in the hover label (4.5:1), the axis and zero line, the selected and highlighted rings, the focus outline and the
"Clear filters" button on the paper and its veil (3:1). The colours Python fixes (site palette, base and category
colours, `WIDTH_COLORS`, the PCoA date scale, the consequence colours) are not tokens and are the same in both
themes; a mark filled with one gets a 1 px edge in the muted chart colour, so its lightest and darkest steps show on
either paper. The chart area (`.ichart-plot`) is the chart paper: white in light, the card's colour in dark, with
round corners; the PNG figures keep the white figure surface. In dark a colour swatch beside a legend's word
(`.swatch`, `.ichart-swatch`) gets a 1 px edge in `--neutral-border` (ruling F26 item 7: `#6250d6` is 2.86:1 on the
dark card, 3:1 or more with the edge).

The anatomy (`baseLayout` in `theme.ts`, the same for every chart): IBM Plex Sans, the page's face; 12 px axis
titles, ticks, legend and notes, 13 px hover text; the x axis a line in the zero colour with ticks outside and no
grid; the y axis a grid and a zero line; markers at least 8 px; lines 2 px; legend and mode bar without a
background of their own; the mode bar always shown (room is kept for it above the plot), for mouse and touch: its
buttons (zoom, pan, box select, zoom in and out, reset) are links without an address that the keyboard cannot reach.
The keyboard zooms from the chart menu instead (below); moving the view sideways and the box selection have no
keyboard way, the data table lists the values. Today's tick formats and axis words
are kept; a count axis whose top is 10 or less has one tick per count. The legend (`fitNarrow` in `Plot.tsx`) is
shown only for two or more entries: above the plot from its left edge, in a row of its own under the mode bar's row
(the chart grows by that row; the legend is placed in the chart's own coordinates, so Plotly moves the plot down
under it whatever its number of rows), or, on a plot under 560 px wide, under the plot, where the chart grows by
20 px per legend row, the axes get 4 and 5 ticks, the left margin is at most 48 px and an x-axis title wider than
the plot is broken into two lines (same words). There the legend's room is at most the plot's height (Plotly 2.35
draws a legend under the plot no taller than the plot and scrolls the rest; a 44-entry legend left a 600 px blank
band before), a category axis keeps every name (no tick limit: the estimated-change chart named 4 of 12 mutations),
and listed tick names longer than 55 % of the plot's width are cut at their end with an ellipsis (the sampling
chart's 80-character sites ran off the left edge; the hover and the data table keep the whole name)
(`narrow.test.ts`). Its text stays 10 px there: at 360 px the stress pages' PCoA legend
cuts its seven 80-character names at 12 px and at 10 px alike (DESIGN 5.3 keeps 10 px then). A box selection's
outline is the theme's selection colour; a genome band name that does not fit at 10 px is left out of the band (its
hover names it).

A change of theme redraws each chart once (`useChartTheme`: one subscription to the appearance store for the whole
page). The zoom rule: each chart has a view key (`useViewKey`), the plot's `uirevision`; it goes up only when the
chart's data or state changes, exactly where the old charts redrew, so a zoom, a box selection or a series hidden in
the legend survive a theme change, a refit and the expanded view, and are reset by a control as before. While Plotly
draws the same view again, the selection and zoom events it sends on the way are not taken for the visitor's.

Saved pictures are always light (rulings F9): `export.ts` draws the chart again from the same state with `LIGHT`,
off the page, and takes only the present view from the plot on the page (axis ranges, box selection, hidden
series); the page's theme and the saved choice are not touched. Known limit (ruling F26 item 8): Plotly makes the
PNG from its SVG through an image, which cannot load the page's font files, so a saved PNG's text is in the first
face of the list installed on the computer (measured on Windows: Segoe UI, through `system-ui`;
`checks/chart_theme.mjs` records it). A saved SVG names the same list of faces and embeds none, so a program that
opens it uses the first one installed. Every trace is a scatter or a bar, so the SVG is vector throughout.

## The chart frame (build step 4, increment 11)

- **Chart menu** (`ChartMenu.tsx`): a quiet button at the end of each chart's toolbar (one per plot; the
  changes-over-time chart has two) with "Expand", "Zoom in", "Zoom out", "Reset zoom", "Download current chart (PNG)"
  and "Download current chart (SVG)". The two downloads were buttons under the chart; they moved into the menu with
  their words (ruling F18).
  "Download displayed data (CSV)" stays under the chart. Radix menu: Enter or a click opens it, arrows move, Enter
  chooses, Escape closes, the focus returns to the button.
- **Zoom by keyboard** (build step 5, ruling F28 item 2): the three zoom items click the zoom-in, zoom-out and reset
  buttons of their own plot's toolbar (`pressZoom` in `Plot.tsx`; Plotly names them `data-attr="zoom"` and
  `data-val="in"`, `"out"`, `"reset"`), so every axis (linear, dates, rows) zooms as with the mouse, the genome chart
  writes the range into From and To, and the zoom survives a change of theme. The menu stays open with the focus on
  the item. A reset (this item, the toolbar's button, a double click on the plot) goes back to the range of the view
  drawn now: Plotly keeps the ranges of its first drawing only, so `startHere` in `Plot.tsx` writes each new view's
  ranges over them (three private fields of Plotly's axes; `tests/test_frontend_chart_frame.py` checks that the
  vendored file still has them). Before, "Reset axes" after "Scale: Linear" showed 1.3 to 2.4 reads, and after a
  reset the genome chart's From and To, its sentence and its table still held the old zoom.
- **Expanded view** (`ExpandDialog.tsx`): the app's one dialog (`components/ui/dialog.tsx`), min(96vw, 1400px) wide
  and 85% of the window high, a sheet filling the window at 640 px and below, put at the end of `<body>` (inside a
  section the sticky bar of section links would lie over it) and marked "no-print". It holds a second plot of the
  same figure at the chart's present view and with its view key; it can be zoomed on its own; the chart on the
  page keeps its zoom. Escape or the close button closes it and the focus goes back to "Chart menu". Its height is
  the room the sheet has; on a narrow sheet the legend's rows are taken from it (`fixedHeight`), at most half of the plot's room, so the whole chart
  stays inside the sheet.
- **Data table** (`DataTable.tsx`, TanStack Table): the column names are buttons; Enter or a click sorts all
  displayed rows ascending, descending, then back to the chart's own order (`aria-sort` on the sorted column), and
  then the first 300 are listed. A missing value shows "—" and goes last both ways; 0 shows 0; a stored true or
  false shows "true" or "false", the CSV's own words (ruling F28 item 6; a false was an empty cell before). The sentence above
  it is word for word the old one. No pages, no hidden columns, no filter of its own. The CSV keeps its bytes and the
  chart's row order whatever the table's sort (ruling F26 item 5).
- **Read-depth bars** (ruling F28 item 3): the first and the last bin edge are the smallest and largest depth
  themselves (`edges` in `depth/buildFigure.ts`). Worked out through the logarithm the last edge of 260 reads was
  259.9999999999999 and the records at the largest depth were in no bin; now the bars of every scale, number of bins
  and range sum to the records inside the range (`depth/buildFigure.test.ts`).
- **Re-run settings** (ruling F28 item 4): `sameSettings` in `longitudinal/buildFigure.ts` compares them field by
  field, so "Settings changed ..." goes away once the results shown come from the chosen settings.
- **Focus kept in view** (`keepFocusSteady` in `mount.ts`, ruling F25 item 13): a chart drawn above the focused
  element (its PNG replaced by the larger chart) moved a Tab stop the browser had just shown below the window or
  under the section bar. While the keyboard's focus was in view, and for 1.5 s after a Tab while the page's smooth
  scroll may still be moving to it, the page scrolls back the shortest way at once when a chart's size changes and
  again when that scroll has ended (`scrollend`); a focus the visitor scrolled away from (wheel, touch, mouse, a key
  other than Tab) is left alone. `checks/focus_while_charts_load.mjs` walks every page with reduced motion and with
  the default (smooth) motion.
- No loading line: nothing shows while a chart loads (its PNG is in place until it is drawn), as before.

## Saved-study pages, sign-in and the legacy pages (build step 3, increments 12 and 14)

The saved-study pages (`templates/studies/*.html`) and the sign-in page use the shared components above; the
section "Saved-study pages and sign-in" of `components.css` adds only spacing, and every rule there starts with
`.study-pages` (their `<main>`), so the header and the results page are not touched: a section's first heading
without the space above it (study settings), a batch's facts as label and value side by side, the one-row forms
(find a specimen, add a member, record the retention period) with their fields and button on one line that wraps,
room above Commit and Discard, the batch's "Fix before importing" box as an attention notice, and the sign-in
card in the middle of the page. The flashed messages keep the one information style (`.notice-box`): the server
gives them no category (DESIGN.md section 10). The sign-in error is `p.problem`, an attention notice;
`tests/test_frontend_study_pages.py` checks that the class the sign-in page writes has that rule. The history
tables stay server tables with no sorting in the browser (ruling F17 item 5). The only template change of
increment 12 is the class `danger` on three buttons (table above).

Places for the account work (ruling F17 item 6). These classes have rules; a later build adds markup only.
Since account group C (2026-12-17) `.keep-analysis` is used by `templates/_keep_in_study.html`;
since account group D (2026-12-17 and 18) `.study-sources` is used by `templates/_study_header.html` and
`.settings-section` by the section "Register source file" of `templates/studies/settings.html`. The
comment in `src/styles/components.css` that says no page uses them is corrected at the next build of
`frontend/` (changing it now would change the build hash; ruling D7 of group C; group D did not rebuild):

| Class | For | Looks |
|---|---|---|
| `.keep-analysis` | the box under the overview of a one-off result that offers "Keep this in my studies" (used since group C) | an information notice (accent-soft fill, 4 px accent rule) holding its sentence and, in a `div.button-row`, the link "Keep this in my studies"; 8 px between its parts; hidden in print (`no-print`) |
| `.study-sources` | the source lines of the study header (a `<ul>`; used since group D for the register's file link: a line with the host and the last check, and a line that says when it is read or why not) | 14 px muted lines without bullets; a long name wraps |
| `.settings-section` | a further section of the study settings (a `<section>` with an `<h3>` first; used since group D by "Register source file") | as the existing sections: the heading without space above, its form actions below its fields |

The legacy pages (`templates/environmental.html` for `/environmental` and `/wastewater-data`, and
`templates/wastewater.html` for `/wastewater`; ruling F14) include `_styles.html`, `_app_scripts.html` and the
shared header (`header_kind` `legacy`: the study bar with "New one-off analysis", and the Appearance and
Settings controls; `_header.html` draws every kind other than `one_off` this way, so it needs no edit and its
comment does not name `legacy`), and their `<main>` is `main#main.legacy-page`, the skip link's target. Their own `<style>`
blocks are gone. The few classes of their own are drawn by the section "Legacy pages" of `components.css`
(`.synthetic` as a limited notice, `.metrics` as tiles, `a.download` as the primary button, the chart image on
the white figure surface). Every word, form, link, table and image stays; their own link back to the analysis and
their title stay at the top of their content (so the page has the header's `h1`, the site's name, and its own).

## Print, reduced motion, the skip link and the cleanup (build step 5, ruling F28 items 8 to 12)

All in the stylesheets and two lines of chart code; one table of `templates/_literature.html` (item 8). Measured in
Chrome; the numbers and commands are in `.claude/specs/frontend/build_6/progress.md` (builder B).

- **Print** (the end of the print block in `components.css`, and one block after it). An open dialog, an open menu,
  the dimmed layer and every browser chart (`.ichart`) never print; each chart prints as the server's picture beside
  it, as before. Pictures print without the 8 px of white room the dark screen gives them. The current step of a
  publication review prints black on white, not as a dark pill. A legacy page prints the note inside its upload form
  (the fields and the button do not print) and not its download button; its chart stays on one page with its heading
  and note. A table's heading row no longer stands alone at the foot of a page (it still repeats on the next), and a
  cell's words and numbers stay whole while they fit (before, `feature_alpha` or `0.002` could break inside). On a page
  30rem or narrower (the 360 px print emulation of the checks) tables get 7pt text and narrower cell padding, and a
  cell may break anywhere, so nothing is wider than the page. A dark page prints light (the dark set is screen-only).
- **Reduced motion.** The rule of increment 1 (`html` jumps instead of scrolling smoothly; no animation or transition)
  already covered the stylesheet, the spinner, the menus and the dialogs (Radix animates nothing here) and Plotly's
  own CSS transitions (the toolbar's fade). Two charts scrolled the page by script with `behavior: 'smooth'`
  (`vaf_series` and `longitudinal`, when another chart opens them); they now give no behaviour, so the page's rule
  decides. Left as they are: Plotly's zoom box and its tip "Double-click to zoom back out" fade in by script (opacity
  only, nothing moves). The busy banner still says in words that it waits; only its spinner stands still.
- **Skip link.** `main#main { scroll-margin-top: 0.5rem; }` in `shell.css`: after the skip link the outline of the
  next Tab stops is whole inside the window (before, 2.6 to 4.4 px of it were above the window's top).
- **Score table** (item 8). The first cell of each row of `table.score-components` is `<th scope="row">`, drawn as
  the other cells (normal weight, left, no fill). No word and no header row were added.
- **Cleanup** (item 12). Rules no page used are gone: `.step-title`, `.pathway`, `.pathway li`, `.dot` and its three
  colours, `.review-table td label`, `.where`, `.where a`, `.findings.connected li`, `.steps li:not([aria-current])
  .step-label-long`; and the tokens `--sprint4`, `--shadow`, `--focus`. `--space-6` and the status classes written
  from data stay. The computed styles of every page were the same before and after, except that the three removed
  custom properties are no longer listed (`snapshot.mjs`, `diff_snapshots.mjs --every`).
- Tests: `tests/test_frontend_print.py`, `test_frontend_motion.py`, `test_frontend_score_table.py`,
  `test_frontend_cleanup.py`, and one test in `test_frontend_header.py` (the skip link's room).
- **Forms with content print** (ruling F29 item 3, after the print rules above). Every form is hidden on paper,
  except a form that holds a table (`form:has(table)`): of all templates only the file review's form and the
  publication review's proposals (`#review-form`) do, so the upload page, sign-in, settings, filters and one-button
  forms still print nothing. Inside such a form buttons, file fields (with their label), the lines that only name a
  button to press (a `span.help` with an `<em>`, the review status's help, the note after the action bar), the
  mapping-profile box (unless it lists what a loaded profile did) and the score bar (its number is printed beside it)
  do not print; fields, selects, ticks and radio buttons print black on white, so the chosen values show; a settings
  box is not split across pages; the score table keeps "30/30" and "Supports" whole; at 30rem the file previews'
  column-name headings may break. Sentences that also say something else (for example "Each choice is recorded in
  import_provenance.csv ... Press Update review after a change.") print whole. Test: `tests/test_frontend_print.py`.
- **Three more print rules** (ruling F30 item 2, added by the coordinator after the finishing round, at the end of
  the print block): in a form that prints, an empty field prints empty (its grey placeholder is made transparent),
  the settings box that holds a select (the genetic code) takes the whole width so the chosen text is not cut off,
  and a publication's title (`.pub-title`) stays with its facts. Printed again with Chrome's page.pdf (59 pages, A4
  and Letter, light and dark choice, 236 PDFs): only the review pages and the two publication pages changed. Test:
  `tests/test_frontend_print.py`.
- **Headings** (ruling F29 item 2). "Metadata that could be improved" and "Uncertainty and limitations" in
  `templates/_literature.html` are `<h3 class="as-h4">` (they sat as h4 under the h2); every computed property is
  as before. Test: `tests/test_frontend_headings.py` (no heading level skipped on the pages the test clients make).

## Checks (`checks/`)

Tools to prove that a change of the stylesheet changes nothing it should not. They render the real pages and
compare every element's full computed style (every property Chrome lists, custom properties included), that of its
`::before`, `::after`, `::marker` and `::placeholder`, and its box and position, before and after.

| Script | What it does |
|---|---|
| `render_pages.py` | renders 92 pages with Flask's test client (since step D3b of group D, 2026-12-17: a simulated study whose source has two further file addresses, with its settings form, the study page after an import and after a check where one file could not be read, and that batch's page; since the second half of group D, 2026-12-17: a simulated study with the collaborator's Nextstrain link not ticked, ticked and not read yet, its first read failed, read, read before and its last read failed, and its settings form with the box ticked; since group D, 2026-12-17: a simulated study whose register is read from a file link, with its header lines not checked yet, after an import, with the same file, a refused file, a file that could not be read, as a viewer, with a former owner and archived, its settings form, the batch page with "Read from" and History; since group C, 2026-12-17: the box under a one-off overview in six states and the keep page in six; since build step 3: the upload page in each data type, with a notice and an error; reviews ready, with problems, with a missing file and with the server busy; the system status page with made-up diagnostics; the publication review's confirmation, running, applied states and results with the enrichment report, the two before/after tables with a stress row; the legacy pages with an error and a result; sign-in with an error and in the wait; saved-study pages as owner, viewer and uploader, my studies empty) into an output folder; imports the application read-only. The module's docstring lists the states and what it cannot render |
| `serve.py` | serves those pages on 127.0.0.1 with the application's exact Content-Security-Policy and a fresh nonce per response; `/static/` comes from the repository folder you name. `/page/<name>?pause_after_head=1500` sends the page up to `</head>`, waits that many milliseconds and sends the rest (a page whose header arrives late). A form sent to it (POST) is read, held for 4 seconds and answered with "204 No Content", so a check can look at a page while its submission is on its way |
| `chart_numbers.mjs` | build step 4: what every interactive chart of every results page shows, as numbers and words, so that a chart moved to the new chart code can be compared with the old one. For each page and each step (the first view; one filter or control per chart; an empty state; the linked selections between charts) it opens a fresh window, waits until every chart is drawn, acts like a person and reads every chart: its state, the PNG beside it, Plotly's traces and layout, the SVG words, the texts and controls outside the plot, the data tables and the CSV of "Download displayed data (CSV)"; then the same page with the Plotly file blocked and with the chart files blocked. `compare <before> <after>` lists every difference with its kind (data, python, words, theme, style, computed) and exits 1 for a kind not named in `--allow`. Options `--only`, `--jobs 3`, `--width`, `--scheme dark`, `--steps initial`, `--no-blocked`. The header comment of the script says the rest |
| `snapshot.mjs` | opens every page in headless Chrome at 1440 and 360 px wide, with JavaScript on, JavaScript off and print emulation, and at 1440 with hover, focus, focus-visible and active forced on every interactive element ("forced"); writes the computed styles of `<html>`, `<body>` and every element, their boxes to 1/100 px, CSP violations, console errors and failed requests (about 400 MB for the 32 pages at two widths). Options: `--widths 1440,1100,900,899,640,360` (other widths: the header control changes place at 900 px, the page rules at 640 px; about three times the time and space), `--modes print,nojs` (only these modes), `--scheme dark` (the system setting the browser reports; default light), `--store dark` (a saved appearance choice), `--shots` (a picture of each page), `--full` (with `--shots`: the whole page, not only the window). `index.json` also records `sideways`: by how many px a page is wider than the window (0 when it does not scroll sideways). Compare only snapshots made by the same version of the tool |
| `diff_snapshots.mjs` | compares two snapshot folders and lists every difference; exit code 1 when anything differs. An element's position and size are reported as `box x`, `box y`, `box w`, `box h` (before the repair of build step 1, part 2, the position was never compared: the computed values of the CSS properties `x` and `y` were written over it, so a page that moved showed only the sizes that changed). `--allow-added-custom-properties` hides only custom properties (`--name`) whose name the BEFORE snapshot does not have at all, i.e. tokens a change adds; standard properties and custom properties present on both sides are still compared, and the hidden names are printed. Elements are matched by their place in the page, so a change that adds an element before or around existing ones needs `--added skip-link` (an added element: listed, not compared, not counted among its siblings) and `--wrapper header-top` (an added element around existing ones: its children are compared as children of its parent); everything else is still compared in full. `--every file.jsonl` writes every single difference as one line, so that each can be sorted into a kind |
| `page_facts.mjs` | opens every rendered page in Chrome with JavaScript off and writes, as one text file per page, what must not change when only the looks change: the title, every heading, every link with its target, every form with its method, action, CSRF field and fields (tag, type, name, value), every table's header cells, number of rows and (since build step 3) every row's cells, every image with its alt, every id a label, aria attribute or in-page link names (MISSING when none has it), the text Chrome shows at 1440 and 360 px, and every piece of text in the page. Values that differ from run to run (the CSRF value, clock times, random parts of addresses) are written as a word in angle brackets, so two renders of the same tree give the same files. Two folders of facts are compared with `diff -r` |
| `contrast_sweep.mjs` | opens every page in one theme (default dark, asked for the way a visitor's system does) at 1440 and 360 px, saves a picture of each, and measures the WCAG contrast of every visible text, field, control border and focus outline in three states (as shown with every disclosure opened; with hover and keyboard focus forced; with every hidden part shown). Writes `report.json` and `INDEX.md`; exit code 1 when anything is below 4.5:1 (text) or 3:1 (large text, borders of controls, focus outline). `--theme light` sweeps light. Since increment 4 the focus indicator must be an outline: an element the Tab key stops on that shows none fails ("no focus outline"); the outline is compared with what lies outside it, or with the element's own fill when it is drawn inside; and an outline that an enclosing scroll box cuts off fails ("cut"). It does not see an outline inside a chart area (nothing there can be focused until a chart is used; `chart_focus.mjs` does that). A page that does not include `_styles.html` would be listed as not themed (since build step 3 every rendered page includes it). No focus ring is asked of two elements, named in the script, that the Tab key never stops on: `<main tabindex="-1">`, the target of the skip link (`shell.css` gives it no ring on purpose: with `tabindex="-1"` a click in the text also puts the focus on `<main>`, and a ring around the whole content would then appear at the next key press), and the result box `.conclusion[tabindex="-1"]` that the page's script moves the focus to; any other element with `tabindex="-1"` is measured. The link in the purple strip "LOCAL UI PREVIEW" is left out too: the strip belongs to the tool that renders the test pages, and the site has none |
| `chart_focus.mjs` | the focus outline on a chart area, in light and in dark, on a results page: filters the first chart until it shows "No variants match these filters.", reaches its button "Clear filters" with the Tab key, and requires a 2 px outline of at least 3:1 against the chart area behind it, and the button's fill at least 3:1 against it too (since build step 4 the area is the chart paper of the theme; before, it stayed white in dark and the outline took the chart's dark ink). Writes a picture for each theme; exit code 1 when a check fails |
| `chart_theme.mjs` | build step 4, increment 10: on a results page and a saved study's results (system dark), a sample found, a depth typed and a base switched off, then a zoom drawn with the mouse on the PCoA and a box selection on the depth/frequency chart; then Light, Dark, System and Light from the header control: every chart in the new theme's paper, the zoom, the selection, the found sample, the filters and the typed values kept, no request, only `ugs.appearance` stored. On the dark page every chart's PNG and SVG are saved (through the chart menu): the PNG's four corners white, the SVG's paper white with none of the dark chart colours, the page still dark, the choice still "dark", the view unchanged. Records which face a saved PNG's text is drawn in. `--pages`, `--width`. Exit code 1 when a check fails |
| `chart_frame.mjs` | build step 4, increment 11, by keyboard, at 1440, 1100, 900, 768, 640 and 360 px in light and dark: the layout of every drawn plot (no legend entry under Plotly's mode bar, no axis title cut at the plot's edge); for every plot, the chart menu (Enter opens it on "Expand", ArrowDown moves, Escape closes, the focus is back on "Chart menu"), since build step 5 its zoom items (in, in, out, reset give the ranges that the same mouse clicks on the toolbar give; the menu stays open with the focus on the item; From and To of the genome chart follow; on the linear read-depth scale a reset gives the linear range; the zoom is kept through a change of theme; no request, nothing stored), the expanded view (`aria-modal`, focus inside, the chart's title, a wider plot at the chart's view; Escape gives the focus back; the chart's own view unchanged), and the data table (sorted ascending, descending and back by Enter, `aria-sort`, "—" last both ways, the same rows and sentence; the CSV the same bytes after the sort). No form, every button `type="button"`. Exit code 1 when a check fails |
| `focus_while_charts_load.mjs` | build step 4 (ruling F25 item 13): the eight results pages at 1440 and 360 px in light and dark, with reduced motion and with the default (smooth) scrolling, are walked with the Tab key from the moment they have loaded, so the charts are drawn during the walk (unlike `focus_seen.mjs`, which draws them first). Every stop and its outline must lie inside the window and not under the section bar that sticks to the top (read once the page's scroll has come to rest, and again 250 ms later before it counts). Exit code 1 when a stop is out of view |
| `opened_disclosures.mjs` | every rendered page of the site (the legacy pages too, since build step 3) at 1440, 1100, 900, 899, 640 and 360 px: the page must not scroll sideways as it loads, nor after every disclosure (`<details>`) on it was opened. A wide table belongs in a box that scrolls by itself. Prints each page view that scrolls sideways with the widest thing on it; exit code 1 when there is one |
| `focus_seen.mjs` | walks every rendered page of the site with the Tab key, as a person does, at 1440, 1100, 900, 641 and 360 px (charts loaded first, the page's smooth scrolling off so that a stop is measured where it ends). At every stop: an outline of at least 2 px must show (on the element, or on the field around it), and the middle of the element must not lie under something that sticks to the window (the action bar at the bottom, the jump bar at the top). Since build step 3 also: the outline must not be cut by a box around the element that scrolls or hides its overflow, on any side (ruling F23 item 9). `--only a,b` and `--widths` pick pages and widths, `--counts` prints the number of stops of each page view. Exit code 1 when a stop has no outline, is covered or is cut |
| `figure_expand.mjs` | the "Expand" button of image-only figures (build step 3, increment 8) on two results pages and a retained report, light and dark, 1440 and 360 px. A: the buttons stand exactly under the figures with an image box and no interactive chart (none in the overview, none on the retained report); Enter opens the dialog with the focus inside, Tab stays inside, the dialog shows the figure's image (same address and alt) and caption, Escape gives the focus back; every image of the server page stays; no sideways scrolling. B: JavaScript off: no button and no row, every figure complete. C: print: no button, the same figures print with their captions as without JavaScript. D: `app.js` held back 3 s: what is in the window moves by at most one button row (43.2 px), at the top of the page and with a figure at the top of the window. CSP violations 0. Exit code 1 when a check fails |
| `results_page.mjs` | the results page around its charts (increment 7). A: the jump bar on a one-off and a saved study's results at 1600, 1440 and 360 px: `--jump-bar-height` is 0px where the bar is a sidebar (1500 px and wider) and the bar's height where it runs across the page, and after each of its links the target's top lies just below the bar. B: the report links, answered by the check itself (a file, then an error page): the page's own success sentence in the status line, and "could not be prepared: ..." with "Try again" in the attention notice, text 4.5:1 on its fill, light and dark, 1440 and 360 px. C: the overview with every disclosure open at 1440 and 360 px on six pages (results, saved study, overview only, retained report): no sideways scrolling. Exit code 1 when a check fails |
| `study_app.py`, `study_roles.mjs` | `study_app.py <repository> <new folder> <port>` runs that repository's application on 127.0.0.1 with a throwaway study database (owner, viewer, uploader and a user without a study; one committed batch with its detailed analysis and one staged batch) until it is stopped. `study_roles.mjs <out> --base <url> --study-folder <that folder> --record <file>` or `--expect <file>`: A, each role signs in through the real form and opens my studies, the study, both batches, the history, the settings and the first retained report with JavaScript off, and lists every form (method, action, fields, button words) and link drawn as a button; `--record` writes the list (run it against the tree before a change), `--expect` fails on any difference. B, the owner clicks the header's sign-out button and is signed out. C, the sign-in page with "dark" saved and the system light (and the reverse) is drawn in the saved theme at its first paint, with one script (theme-init.js with the nonce), the autocomplete attributes, no CSP violation. Exit code 1 when a check fails |
| `upload_modes.mjs` | the upload page's data-type switch (build step 3): with JavaScript on each of the four types shows exactly its fields, groups and hints, disables the others' file fields, shows the right badges, follows the arrow keys and sends nothing; with JavaScript off every field is shown; sending the form shows the busy banner with the page's own words, no percentage or progress bar, inside the window and wide enough at 360 px; no sideways scrolling. 1440 and 360 px, light and dark. Exit code 1 when a check fails |
| `type_everywhere.mjs` | every rendered page of the site at 1440 and 360 px with every disclosure opened: each element that holds text of its own and each form control (also the button a file field draws) must name IBM Plex Sans or IBM Plex Mono first, have the weight 400 or 600, and a size of the scale (12, 14, 16, 18, 20, 24, 28 px); `code` must be 0.88 of the text it stands in and at least 12 px, a subscript smaller than its text and at least 12 px. Charts are left out (since build step 4 they name IBM Plex Sans first themselves, `src/charts/theme.ts`, at 12 px, the hover text 13 px and the narrow legend 10 px; `checks/chart_theme.mjs` and `theme.test.tsx` cover them), and so is the purple strip of the tool that renders the test pages. It reads what the stylesheet asks for, not which font file drew a character. Exit code 1 when a kind of text is off |
| `first_paint.mjs` | proves the theme is set before the first paint: delays the stylesheet, records when `data-theme` appears and when Chrome first paints, for each combination of system setting and saved choice; then a live change of the system setting, a choice saved in another tab, JavaScript off, and print while dark is shown. Exit code 1 when a check fails |
| `appearance_control.mjs` | uses the Appearance control like a person, on the upload, review, results, saved-study and study-list pages: with the mouse and with the keyboard alone (applies at once, saves only `ugs.appearance`, no request, no reload, typed text kept, reload and other pages keep the choice, the sign-in page follows and has no control); the looks of every state in light and dark with the contrast of each colour pair; that the two header buttons stand on one line and overlap nothing in the header at 1440, 1100, 900, 899, 640 and 360 px and the menu stays inside the window; and the page with `app.js` blocked, with `theme-init.js` blocked, with JavaScript off, and in print. Exit code 1 when a check fails. The number of buttons it expects in the header's place is one constant (`BUTTONS`), here and in `header.mjs` |
| `header.mjs` | the shared header. A (ruling F23 item 2): on the upload, review, publication review, results, saved study's results, my-studies and study-settings headers at 1440, 1100, 900, 899, 640 and 360 px, light and dark, with `app.js` held back 3 s: the empty place already has the controls' box, the header's height changes by 0 px and its parts move by at most 1 px when they are drawn, Chrome's layout-shift score for that arrival is 0, no sideways scrolling; on the study bar (a saved study's results, my studies, study settings) at 1440 and 1100 px the brand, the study links and the controls share one row (ruling F23 item 3); in light also `app.js` never arriving (the empty box overlaps nothing), JavaScript off (no box) and print (no box), with pictures. B (on the upload, review, results, my-studies, saved-study and sign-in pages): the skip link (first reached by Tab, out of sight until then, visible and outlined when focused, Enter moves the focus to `<main>`, the next Tab is inside the content; JavaScript off; print). C: the Tab key reaches the header's parts in the order they are seen. D: `app.js` held back 3 s delays neither the page's ready moment nor Plotly; until it arrives the first chart's
static PNG shows, and once it has arrived the chart becomes ready (since build step 4 the charts are drawn by
`app.js`). E: `app.js` that runs before the header has been read still draws one control. F: while a form is being sent the control is not dimmed and still works. Exit code 1 when a check fails |
| `settings_dialog.mjs` | the Settings button and its dialog on the upload page, a results page and a saved-study page (`--pages` names others, `--only` picks groups). A: by mouse at 1440 and 360 px in light and dark: opens over the whole window with the focus inside and the design's words; every element of every planned group is clicked and keyed while requests, storage, cookies, timers, the address, the history and every change of the document are watched (nothing may happen); a choice in the dialog applies at once, saves only `ugs.appearance`, survives a reload and shows in the header menu, and the other way round; the close button, Escape and a click beside the box close it with the focus back on Settings and the typed text kept. B: the same by keyboard alone, at 1440 x 700 and 360 x 740 (Tab order Close, "All settings", the segment; focus kept inside; arrow keys choose; with the focus on "All settings" ArrowDown, End, Home and PageDown scroll it and End brings the last planned group into view). C: sizes, colours and the contrast of every text (4.5:1) and of every edge, the icon and the focus outline (3:1), at rest and pointed at; nothing animated. D: place and size at 1440, 1100, 900, 899, 641, 640, 420 and 360 px and in two low windows; no sideways scrolling; the page behind does not scroll. E: print with the dialog open (measured once the fonts that only paper asks for have arrived). F: while a form is being sent the dialog's buttons are not dimmed and work. G: a choice made in another tab shows in the open dialog; no button without `app.js` or without JavaScript; a server without saved studies. Writes `report.json` (with tables of sizes and colours) and pictures; exit code 1 when a check fails |

What only Chrome can show. The Python tests and vitest read the source and the built files: they pin the rules
that make the Settings dialog's body scroll (`overflow-y: auto` under a box with `max-height: 85vh` and
`overflow: hidden`), the edge `--control-border` of the header buttons, the close button and the Appearance
segments, and the study bar's brand rule (`tests/test_frontend_settings.py`, `tests/test_frontend_header.py`).
Whether the body really scrolls from the keyboard, which colour an edge has on screen and its contrast, and
whether brand, links and controls really share one row are checked only by `settings_dialog.mjs` (groups B, C,
D), `appearance_control.mjs` and `header.mjs` (group A). Run them after a change to the header or the dialog.

Example (Git Bash, from the repository folder; `OUT` is any folder outside the repository, or `frontend/checks/output/`):

```
export PATH="/c/Tools/mafft-win:$PATH"
.venv/Scripts/python.exe -B frontend/checks/render_pages.py . "$OUT/render"
.venv/Scripts/python.exe -B frontend/checks/serve.py "$OUT/render" . 5941 &     # stop it afterwards
cd frontend && node checks/snapshot.mjs "$OUT/render" "$OUT/snapshots"
node checks/diff_snapshots.mjs <earlier snapshots> "$OUT/snapshots"
node checks/contrast_sweep.mjs "$OUT/render" "$OUT/dark" --base http://127.0.0.1:5941
node checks/contrast_sweep.mjs "$OUT/render" "$OUT/light" --base http://127.0.0.1:5941 --theme light
node checks/first_paint.mjs "$OUT/first_paint" --base http://127.0.0.1:5941
node checks/appearance_control.mjs "$OUT/control" --base http://127.0.0.1:5941
node checks/header.mjs "$OUT/header" --base http://127.0.0.1:5941
node checks/settings_dialog.mjs "$OUT/settings" --base http://127.0.0.1:5941
node checks/chart_focus.mjs "$OUT/chart_focus" --base http://127.0.0.1:5941
node checks/chart_theme.mjs "$OUT/chart_theme" --base http://127.0.0.1:5941
node checks/chart_frame.mjs "$OUT/chart_frame" --base http://127.0.0.1:5941
node checks/focus_while_charts_load.mjs "$OUT/focus_while_charts_load.jsonl" --base http://127.0.0.1:5941
node checks/opened_disclosures.mjs "$OUT/render" --base http://127.0.0.1:5941
node checks/focus_seen.mjs "$OUT/render" --base http://127.0.0.1:5941
node checks/type_everywhere.mjs "$OUT/render" --base http://127.0.0.1:5941
node checks/page_facts.mjs "$OUT/render" "$OUT/facts" --base http://127.0.0.1:5941
node checks/upload_modes.mjs "$OUT/upload_modes" --base http://127.0.0.1:5941
node checks/figure_expand.mjs "$OUT/figure_expand" --base http://127.0.0.1:5941
node checks/results_page.mjs "$OUT/results_page" --base http://127.0.0.1:5941
```

`render_pages.py` needs a folder that does not exist yet (it makes a temporary database there). Its pages come
from the preview application of `validation/local_ui_preview.py`, which adds a purple strip "LOCAL UI PREVIEW"
at the top of each page; the real site has none.
