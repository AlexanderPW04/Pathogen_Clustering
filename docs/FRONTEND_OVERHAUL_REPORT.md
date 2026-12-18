# Frontend overhaul: completion report

Written on December 17, 2026, from the records in `.claude/specs/frontend/` (`USER_REQUEST.md`, `DESIGN.md`,
`RULINGS.md` F1 to F30, and the notes of build steps 1 to 5). Each point of the owner's list (request section 19)
has its own heading below, in the owner's order.

## 1. What this is

The overhaul changed how the main system looks and behaves in the browser: every page of the guided workflow,
the results page and its charts, the saved-study pages, the sign-in page and the legacy pages now share one
stylesheet, one header, one typeface and a light and a dark colour set. The Surveillance overview block kept its
simple content; it was restyled through the stylesheet only and its template was not edited. Routes,
calculations, thresholds, sign-in, the security policy (`app.py` and its Content-Security-Policy) and stored data
did not change. It was built in five steps between December 7 and December 17, 2026 (step 5 on December 16 and 17).
When this report was written, all of it was local and uncommitted on the branch `feat/surveillance-continuity`
(HEAD `add09ce`), together with account groups A and B. On December 18, 2026 it was committed as the six commits
from `bb3f371` to `778b5a8` (after `4f10b42` and `d35f841` of groups A and B) and pushed to GitHub; nothing was
merged into `main`. The hosted staging site runs `8e7173d` since then; only the home page, the built files and the
saved-studies notice were observed there; no analysis was run on it.

## 2. The frontend stack actually used

Versions are those of `frontend/package.json` (exact versions, `package-lock.json`, npm). Node 22.12 or later is
needed to build; the server never runs Node.

| Part | Version | Where it really works |
|---|---|---|
| TypeScript | 7.0.2 | all of `frontend/src/`; `npx tsc --noEmit` |
| React, react-dom | 19.3.1 | "islands" drawn into empty places of the server pages: header controls, Settings dialog, 7 charts, figure Expand |
| Vite | 8.4.1 (+ @vitejs/plugin-react 6.3.1) | builds `static/app/` (`app.css`, `app.js`, `theme-init.js`, chunks, fonts) |
| Tailwind CSS | 4.3.5 (+ @tailwindcss/vite) | utilities of the islands; Preflight (its reset) left out on purpose |
| CSS variables | `src/styles/tokens.css` | every colour, size, corner and shadow; one light and one dark set |
| shadcn/ui pattern on radix-ui | radix-ui 1.8.3, class-variance-authority 0.7.1, clsx 2.1.1, tailwind-merge 3.7.3 | `components/ui/` button, dialog, dropdown menu, radio group |
| lucide-react | 1.88.0 | a few icons (check mark, close cross, chevron, sort arrows), each beside words or named |
| Plotly.js | the vendored `static/vendor/plotly-basic-2.35.2.min.js` (types: @types/plotly.js 2.35.18) | the 7 interactive charts through our own `charts/Plot.tsx` |
| TanStack Table | @tanstack/react-table 9.3.1 | sorting of the data table under each chart (`charts/DataTable.tsx`) |
| IBM Plex | @fontsource 5.3.1 (Sans), 5.3.2 (Mono) | six `.woff2` files served from `static/app/assets/` |
| Tests and checks | vitest 5.1.2, jsdom 29.1.1, playwright-core 1.65.2 | unit tests; headless Chrome checks in `frontend/checks/` |

Left out, with the reason recorded in `DESIGN.md` section 1 and the rulings:
- react-plotly.js: its documented import failed under Vite 8, and the newer version needs Plotly 3; a small own wrapper is used.
- An npm copy of Plotly: the site keeps its one vendored copy.
- TanStack Query: the only requests are the chart data files and one re-run POST; a 15-line loader does it.
- TanStack Table for the study history tables (increment 13): dropped by ruling F17 item 5; those short tables stay server tables, restyled.
- Testing-library packages, any state library, Radix Tabs and Tooltip, the shadcn command-line tool, Tailwind Preflight.

## 3. Important changed files

Taken from `git diff --name-only HEAD` and `git ls-files -o --exclude-standard`. Account groups A and B were in the
same uncommitted tree (now commits `4f10b42` and `d35f841`); their files are those of
`.claude/specs/checkpoints/Q_group_B.patch` (58 files, `git apply --numstat`). The overhaul's own files:

| Group | Files |
|---|---|
| `frontend/` (new, 128 files) | `package.json`, `package-lock.json`, `.npmrc`, `tsconfig.json`, `vite.config.ts`, `vite.init.config.ts`, `README.md`, `build/source-hash.mjs`, `public/` (favicon, font licences); `src/main.ts`, `src/theme-init.ts`, `src/appearance/`, `src/shell/`, `src/components/ui/`, `src/lib/`, `src/figures/`, `src/styles/` (`app.css`, `tokens.css`, `components.css`, `shell.css`, `fonts.css`, `contrast.ts`), `src/charts/` (shared frame, menu, dialog, table, theme, export, one folder per chart); 20 test files and 17 chart fixtures; 23 check tools in `checks/` |
| `static/app/` (new, 22 files, built output) | `app.css`, `app.js`, `theme-init.js`, `favicon.svg`, `build-manifest.txt`, `chunks/` (9), `assets/` (6 fonts), `licenses/` (2) |
| `static/charts/` (removed) | the 9 old chart scripts (`core.js`, `main.js` and one per chart) |
| `templates/` | new `_header.html`, `_app_scripts.html`; changed `_styles.html`, `_literature.html`, `environmental.html`, `wastewater.html`, `studies/_layout.html`, `studies/batch.html`, `studies/history.html`, `studies/settings.html` |
| `tests/` | 19 new `test_frontend_*.py`; changed `test_final_polish_navigation.py`, `test_interactive_charts.py`, `test_results_dashboard.py`, `test_results_layout.py` |
| Other | `.gitignore` (the frontend's local folders), `docs/INTERACTIVE_CHARTS_REPORT.md`, new `docs/FRONTEND_OVERHAUL_REPORT.md` (this report) and new `docs/frontend_evidence/` (the 24 JPEG pictures of section 14, copied from the step-5 picture set) |

Touched by both the overhaul and groups A and B (the overhaul's lines are on top of the patch):
`templates/index.html`, `templates/_upload.html` (one `aria-labelledby`), `templates/studies/login.html` (header
without controls), `tests/test_generality.py`, `tests/test_usability_pass.py` (script count 4 to 6, and three
word-count ceilings raised by 3 for the words "Skip to content"; F16 R4, F17 item 8), `tests/test_sso.py` (the
sign-in page now has exactly one script, `theme-init.js`, where the test asked for none) and, in `test_sso.py` and
`tests/test_sign_in_security.py`, the script nonce is ignored when two pages are compared; and the documents
`README.md`, `CLAUDE.md`, `INTEGRATION_IMPLEMENTATION_LOG.md`, `PROJECT_HANDOFF.md`, `docs/PERSISTENT_STUDIES.md`,
`docs/SURVEILLANCE_CAPABILITIES.md`. Every other Python file, migration and `studies/` file in the tree belongs to
groups A and B only.

## 4. Route and component coverage checklist

Condensed from `build_6/coverage.md` (December 17). Inventory from the routes of `app.py` and `study_views.py`
and the files of `templates/`. 59 pages were rendered by `frontend/checks/render_pages.py`, 7 more states in the
running application; each was seen light and dark at 1440 and 360 px. No view scrolled sideways.

| Area | Pages and states | Restyled | Seen L/D, 1440/360 |
|---|---|---|---|
| Upload (`/`) | auto-detect, each data type, info notice, error box, JavaScript off | yes | yes (JavaScript off: `upload_modes.mjs`) |
| Review (`/review`) | ready (4 kinds), problems, missing file, server busy | yes | yes |
| System status | MAFFT, GeoNames, Claude | yes | yes |
| Publication review | 8 states, before to applied | yes | yes; expired session (an unknown session id) in the dense check only |
| Results | combined, pooled, individual, with publication review, with enrichment report, every detailed section, chart blocked | yes | yes; "sequence comparison failed" and "integrated failed" made in the dense check only |
| Legacy pages | `/environmental`, `/wastewater-data`, `/wastewater`: form, error, result | yes | yes |
| Sign-in | password, Google and password, Google only, error, wait after failures | yes | yes; Google error texts in the dense check |
| Saved studies | list, empty list, study page (owner, viewer, uploader, overview only, empty), new batch, batch (staged, committed, roles), history, specimen, report, settings | yes | yes; rejected and failed batch (status set in the database), restore failed, flash after a redirect in the dense check only; no batch "no-op" page and no real freshness-warning page was made |
| Shared parts | header, Settings dialog, Appearance menu, upload and review partials, study header, overview block, literature partials, flash notices, empty and unavailable states | yes | yes; chart menu, dialogs and data tables by `chart_frame.mjs`, not pictured |
| Not pages | `/health`, downloads, JSON, `/progress` | unchanged | not applicable |
| Error pages | `error_page` (404 expired result, 413, 500), Werkzeug 400 to 410, a study of someone else | not restyled (plain page, white in dark) | accepted by F28 item 17 |

Named by the request, not in the site: registration (accounts are made by the administrator with
`manage_studies.py`, or at the first Google sign-in of an invited address), password recovery, a profile page and
profile editing (the header shows only "Sign out `name`"), styled error pages, a distinct expired-session message.

## 5. What changed visually and why

On every page: one shared header (skip link, brand, steps or study links, sign-out, Appearance, Settings), IBM
Plex from the site's own files, sizes from one type scale, and colours from named tokens. Light colours that were
too faint were fixed (field edges, focus outline, score bands, disabled buttons) so that the contrast check passes
in both themes. Why: one coherent look, readable in light and dark, usable by keyboard.

- **Upload and review.** Shared buttons, fields, notices and badges; the data-type switch and file fields are
  restyled; at 360 px the switch becomes two rows. Printing the review now gives the whole review with the chosen
  values, without buttons (F29 item 3); an empty field prints empty, the genetic-code choice is not cut off, and a
  publication's title is kept with its facts (F30 item 2).
- **Results page.** Tiles, notices and section menu on the shared rules; image figures stand on a white surface
  with an "Expand" button and dialog. The seven interactive charts moved to one shared React chart component with
  a light and a dark chart theme, a "Chart menu" (Expand, Zoom in, Zoom out, Reset zoom, PNG, SVG), a CSV download
  and a sortable "Data table". Zoom by keyboard was added in step 5 (F28 item 2).
- **Saved-study pages and sign-in.** The same header and components; delete-type buttons use the shared "danger"
  kind; the sign-in page has the header without the controls and follows the chosen appearance.
- **Publication review.** The score table's first cells are row headers (screen readers only); two headings moved
  from h4 to h3 with the same look, so no page skips a heading level (F29 item 2); printing now includes the
  proposals and score tables.
- **Legacy pages.** They left their own inline styles and use the shared stylesheet, scripts and header, so they
  also have a dark theme. In print their form note prints and the download buttons do not.
- **Print and motion.** Dark pages print light; interactive charts print as the server's picture; open dialogs and
  menus never print; table heading rows are not left alone at a page foot. With "reduce motion" nothing the site
  draws moves.

Corrections a reader could notice in numbers or words (all in the chart code; no stored or Python value changed):
1. **Read-depth histogram** (F28 item 3, F29 item 1): the first and last bin edges are now the exact smallest and
   largest depth, so the last bar counts the records at the largest depth. On the log scale (the chart's first
   view) the bars now sum to 22 instead of 19 on the synthetic example and 9 instead of 6 on the saved study, and
   "All listed positions" counts 940 instead of 826 (before, 940 only at 45 bins). On the linear scale the sums were
   already right. This was a drawing fault of the old chart script, not a change of data.
2. **Sampling timeline note** (F28 item 5): now reads "N sample(s) without a date are not drawn and not listed in
   the data table", which is what the table does.
3. **True and false in chart data tables** (F28 item 6): a stored false shows "false" (it was an empty cell), as
   the CSV already wrote it.
4. **Re-run notice** (F28 item 4): "Settings changed ..." now goes away after a finished re-run.
5. **Narrow charts under 560 px** (F30 item 1): the estimated-change chart names every mutation (it named 4 of 12);
   long site names on the sampling chart end in "…" ("Kingsbury County, South Da…"; the pop-up and table give the
   whole name); the legend sits right under its plot.
6. **Reset** (F29 item 1): the toolbar's reset and a double click go back to the view drawn now; on the genome
   chart they also empty Region, From and To.

## 6. How the frontend connects to the existing data and routes

Flask still writes every page with Jinja and keeps every route, form, redirect and decision. React draws only into
empty elements the server writes or the script adds, so every picture, table and form stays in the page as the
fallback without JavaScript, in print and on failure. The charts read the files the server already makes, through
the existing route `/results/<id>/chart-data/<name>.json`; the re-run uses the existing
`POST /results/<id>/longitudinal/rerun`. No route, endpoint or client-side routing was added. Built files are
linked from `templates/_styles.html` and `templates/_app_scripts.html`; every script tag carries the page's nonce,
so the Content-Security-Policy string is unchanged. When a chart's data cannot be loaded, the page says so and the
server's picture stays (see the "unavailable chart" pictures).

## 7. How the separate login and profile work is preserved

The sign-in, Google sign-in, sessions, roles and CSRF checks of groups A and B were not changed in Python. The
sign-out stays a server form inside the shared header ("Sign out `name`"), not a React menu. The study header
stays the server partial `_study_header.html`. The overhaul's edits to `templates/studies/login.html`,
`tests/test_sso.py` and `tests/test_sign_in_security.py` are presentation and nonce handling only (section 3).
Checked: in the running application, wrong password, sign-in, my studies, study page and sign-out (after which
`/studies/` asks for sign-in), and the viewer, uploader and owner roles (`verify_running_app.md`, `study_roles.mjs`;
RAN). There are no profile actions to keep: no profile page exists.

## 8. How appearance modes work and where the choice is stored

- `static/app/theme-init.js` runs in the `<head>` of every page before the stylesheet. It reads one key of the
  browser's local storage, `ugs.appearance` (`light`, `dark` or `system`; anything else means `system`). For
  `system` it asks the browser for `prefers-color-scheme`. It sets `data-theme` (what is shown) and
  `data-theme-preference` (what was chosen) on `<html>`, and follows a change of the system setting or of the
  choice in another tab without a reload. It writes nothing and makes no request.
- The stylesheet holds the light values in `:root` and the dark values only for screens and only when
  `data-theme="dark"`. Without JavaScript a page is light; print is always light.
- The choice is made in the header's "Appearance" menu or in Settings. Both use one store
  (`frontend/src/appearance/store.ts`), which writes only `ugs.appearance`. The choice is kept in this browser only;
  it is not sent to the server and not stored in a profile. Settings says so: "Saved in this browser only. Other
  browsers and devices keep their own choice."
- Charts change their colours with the theme without redrawing their data; zoom, filters and selections stay.

## 9. Placeholder settings, and the proof that they do nothing

The Settings dialog has one working group (Appearance) and twelve rows marked "Planned" in four groups
(`frontend/src/shell/planned.ts`): Display defaults (default study or landing view, default reporting period,
preferred date format, display timezone, table density and default columns); Reports and exports (preferred export
format, default figure size, report heading and branding); Updates and notifications (refresh interval,
analysis-completion notifications, reporting digest); External analysis (preferred Nextstrain dataset). Each is a
name and one sentence, with nothing to click, type into or save.

Shown by: `settings_dialog.mjs` "774 of 774" after the first repair (RAN; not run again after the later print and
narrow-chart changes); in the running application 12 rows, 61
clicks plus Space and Enter on each, with spies on fetch, XHR, sendBeacon, storage writes, timers, notifications
and cookies: 0 calls, no request, address, history and storage the same (`verify_running_app.md`, RAN).

## 10. Verification performed and results

RAN = a command or script was run; RENDERED = looked at in headless Chrome; CODE = read in the source. From
`build_6/verify_finish.md` (the newest table), updated with ruling F30.

| # | Confirmation (request section 18) | Result | How it was shown |
|---|---|---|---|
| 1 | Stack meaningfully used | confirmed | tsc, vitest, islands drawn in the running app (RAN) |
| 2 | Production build succeeds | confirmed | clean copy, `npm ci`, two builds byte-identical and equal to `static/app/` (RAN) |
| 3 | Type check | confirmed | `npx tsc --noEmit` exit 0 (RAN) |
| 4 | Every page treated | confirmed | 59 rendered pages by every tool; app pages walked (RAN) |
| 5 | Navigation and components consistent | confirmed | `header.mjs` 569 checks, `study_roles.mjs` (RAN) |
| 6 | Upload and review work | confirmed | walk of three data types and a refused file; `upload_modes.mjs` 732 (RAN) |
| 7 | Entry points connected | confirmed | upload, review, run, results; study "Run detailed analysis" (RAN) |
| 8 | Displayed values agree | confirmed | `chart_numbers.mjs`: differences only the corrections of section 5 (RAN) |
| 9 | Filtering keeps its meaning | confirmed, one open item | every "Showing N of M" and CSV against own counts, sort before cut, dense data (RAN); open: D-1 titles (section 12) |
| 10 | Login and logout | confirmed | walk, roles, `test_sso`, `test_sign_in_security` (RAN) |
| 11 | Profile actions | nothing to run | none exist (CODE) |
| 12 | Light, Dark, System across the site | confirmed | every page in both themes, also forced colours (RENDERED) |
| 13 | Choice survives refresh | confirmed | `appearance_control.mjs`, `first_paint.mjs` (RAN) |
| 14 | System follows the OS | confirmed | same tools, emulated system setting (RAN) |
| 15 | Theme change keeps work | confirmed | files, text, ticks, zoom, selections kept, no request; `chart_theme.mjs` 58 (RAN) |
| 16 | Planned settings inert | confirmed | section 9 (RAN) |
| 17 | Both themes readable | confirmed | `contrast_sweep.mjs` light and dark, 0 failures (RAN, RENDERED) |
| 18 | Keyboard and focus | confirmed | `focus_seen.mjs` 10025 Tab stops, 0 problems; chart zoom by keyboard (RAN) |
| 19 | Wide and narrow | confirmed | 1440 and 360 px, 0 sideways; `opened_disclosures.mjs` at 6 widths (RAN) |
| 20 | Dense, sparse, unavailable data | confirmed, one known limit | dense, equal, one-row, no-row runs and 20 state pages; narrow fixes seen in Chrome; the legend fix measured in Chrome by the repair agent (`legend360.mjs`: chart 1310 to 768 px tall), the independent check confirmed it by test only (RAN); D-5 left |
| 21 | Exports work | confirmed | PNG and SVG by menu, CSV bytes, every download link; print: Chrome page.pdf, 59 pages, A4 and Letter, light and dark choice, 472 PDFs with all 158 pages of the 10 changed pages looked at (RAN, RENDERED); after F30 item 2, 236 PDFs printed again and compared with the earlier ones, 6 of the changed pages looked at (RAN, RENDERED) |
| 22 | Backend unchanged | confirmed | sha256 of every file against the tree before each step: no Python outside `tests/` and `frontend/checks/`, `app.py` and the CSP unchanged; in step 5 only `frontend/`, `static/app/`, `tests/test_frontend_*.py` and three lines of `_literature.html` (RAN) |

Test results:
- After the last change (F30 item 2, December 17; the coordinator's own run, of which `RULINGS.md` F30 records
  only the print result): `npx tsc --noEmit` exit 0; `npx vitest run` 20 files, 212 tests passed; 36 quick Python
  frontend tests OK; printed again (236 PDFs): only the review pages and two publication pages differ.
- Final confirmation before that (`verify_finish.md`): 30 Python modules in one run, "Ran 529 tests ... OK"; check
  tools `chart_frame` 1056 and `figure_expand` 328 checks, 0 failed; `results_page` 252, 0 failed. These ran
  before the three print rules of F30 item 2.
- The whole Python suite (`python -m unittest discover -s tests`, through `.claude/specs/run_tests.sh` with no
  module named), started after the last change: Ran 1761 tests in 4408.576s
  OK (skipped=1)

## 11. Remaining frontend limitations, and what was not checked

Known limits (F29 item 5, F30):
- "Copy summary" is shown on the results page without JavaScript, where it cannot work (owner decision, section 12).
- Two neighbouring read-depth bars can name the same whole number in their pop-ups ("0 to 26", "26 to 52").
- An empty typed depth range lists 30 bins of 0 in the table and CSV; these are true counts (D-5).
- A box selection's outline goes away at a theme change; the selected points and the table stay.
- With "reduce motion", Plotly's own zoom box and tip still fade in (opacity only).
- No keyboard path to move the view sideways or to make a box selection; the data table lists the values.
- At 360 px "Kingsbury County, South Dakota, USA" reads "Kingsbury County, South Da…" (pop-up and table are whole).
- At 360 px the literature example's sampling chart first shows no tick name for its lowest site until the view
  is reset or a point is clicked (already so before).
- After a theme change with a box selection, Plotly 2.35.2 writes "unrecognized GUI edit" trace lines to the
  console (kept: the only switch would also hide its real warnings; F28 item 7).
- Print: two sentences that also mention "press Update review" print whole. A publication card's title
  now stays with its facts (F30 item 2: 8 titles alone at a page foot before, 0 after); in the long details list
  of the same page, the title of an article can still end a page (2 times on A4, once on Letter).
- Exported PNGs use the computer's own font face (not checked on other systems).
- Error pages are the plain server pages, white in dark.

Not checked: browsers other than Chrome; a real screen reader; touch; text-spacing overrides; a real print dialog
(only Chrome's page.pdf); real Windows High Contrast (Chrome's forced-colours emulation only); the Docker image;
the hosted site; dark pages compared with the tree before the overhaul; study history search with more matches
than its limit; the overview scope sentence against own counts; a real freshness-warning page; rejected or failed
batches made by the importer itself. Pages need a browser with CSS cascade layers, and the Appearance control
needs Chrome or Edge 111, Safari 16.4 or Firefox 128 (`frontend/README.md`); only Chrome was tried.

## 12. Dependencies that need a separate backend task, and the owner's open decisions

From `DESIGN.md` section 10, checked against the code on December 17. All still open:

| # | Backend item | State now |
|---|---|---|
| 1 | Styled error pages | `error_page()` and Werkzeug pages unchanged |
| 2 | A distinct "session expired" message | none; the existing redirect to sign-in |
| 3 | Categories on `flash()` | `study_views.py` calls `flash(message)` without a category |
| 4 | Validation errors keyed to fields | page-level messages, as before |
| 5 | Profile pages, personal settings route | none |
| 6 | Appearance choice in a profile | browser only (`ugs.appearance`) |
| 7 | Typed, searchable specimen rows for a study | existing search |
| 8 | Progress of a saved study's analysis | busy banner with words and a clock, no percentage |
| 9, 11 | Data behind image-only figures (and overview genotype shares) | these stay server pictures with captions |
| 10 | Picture links for the overview charts of retained reports | not built; DESIGN's fallback is "Expand only there" |
| 12, 13 | Dark versions of server pictures; theme genotype colours | pictures stay on a white surface |
| 14 | Font type and caching | `.woff2` is served as `application/octet-stream` (no `mimetypes` line in `app.py`; browsers use the fonts all the same); `/static/app/` is `no-cache`, not long-lived; no `/favicon.ico` route (a 404 was seen on Werkzeug pages) |
| 15 | `frontend/node_modules` in `.dockerignore` | not listed; the Dockerfile copies named folders and not `frontend/`, so the image does not hold it |
| 16 | Server PDF or spreadsheet styling | browser print only |
| 17 | The JSON re-run route has no CSRF check | unchanged (`app.py` line 1119) |
| 19 | `validation/local_ui_preview.py` `/preview/loading` adds a script without a nonce | developer preview tool only |

Item 18 (site names reaching chart labels unescaped) is solved in the browser by `charts/plotText.ts`.

Tests that need `frontend/`: these Python modules read files under `frontend/` and would fail without it:
`test_final_polish_navigation`, `test_generality`, `test_results_layout`, and `test_frontend_appearance`,
`_build_fresh`, `_chart_frame`, `_charts`, `_cleanup`, `_motion`, `_print`, `_score_table`, `_settings`,
`_study_pages`, `_tokens`, `_type`, `_header`, `_results`, `_components`, and `test_results_dashboard` (the last
three through helpers of `test_frontend_build_fresh` and `test_frontend_study_pages` that read the stylesheet
sources). Found by reading the code; no module was run without `frontend/`. The Docker image does not hold `tests/` (`.dockerignore`).

The owner decides:
1. The table titles "Mutation frequencies over time by site (first 30)" and "VAF, read support, and uncertainty per
   observation (first 25)" (`integrated_view.py` lines 785 and 790) name the rows shown first, while "Show more"
   lists up to 120 and 225 (D-1, so before the overhaul). A two-line change of display text; no number changes.
2. "Copy summary" without JavaScript: hide it (needs an edit of the overview template, or a CSS rule).
3. The overview block's own interactive chart (increment 16): not built; only on the owner's yes.
4. Not built and left to the owner: site symbols in charts (increment 17), styled error pages, profile pages.
5. The woff2 content type: one line of Python, outside this task (F23 item 10).

## 13. How to build, run and check it

```
cd frontend
npm ci                 # exact versions of package-lock.json; package scripts are not run (.npmrc)
npm run build          # writes static/app/ (app.css, app.js, theme-init.js, chunks, fonts, manifest)
npx tsc --noEmit       # type check
npx vitest run         # unit tests, after the build
cd ..
.\.venv\Scripts\python.exe -m unittest discover -s tests     # Python suite (does not run the two above)
.\.venv\Scripts\python.exe app.py                             # the site; Node is not needed to run it
```

Rendered-page checks (Git Bash, from the repository; `OUT` is a folder outside the repository):

```
export PATH="/c/Tools/mafft-win:$PATH"   # MAFFT for the results pages; "$OUT/render" must not exist yet
.venv/Scripts/python.exe -B frontend/checks/render_pages.py . "$OUT/render"
.venv/Scripts/python.exe -B frontend/checks/serve.py "$OUT/render" . 5941 &    # stop it afterwards
cd frontend && node checks/contrast_sweep.mjs "$OUT/render" "$OUT/dark" --base http://127.0.0.1:5941
node checks/settings_dialog.mjs "$OUT/settings" --base http://127.0.0.1:5941
```

The full list of tools is in `frontend/README.md`, section "Checks". The rendered pages carry a purple "LOCAL UI
PREVIEW" strip from the preview tool; the real site has none.

## 14. Pictures

Every picture shows synthetic data only: the synthetic examples of `examples/`, the throwaway study database of
`frontend/checks/study_app.py` (test accounts, study "Harbor surveillance (synthetic)"), and an empty study made
through the real "Create a study" form. A purple strip at the top belongs to the preview tool, not to the site.
Taken on December 17 at 1440 or 360 px with reduced motion. The later changes are a forced-colours edge, a
screen-reader attribute, print rules, the narrow-chart layout and a heading tag with the same look; none of these
pictures shows them.

| View | Light | Dark | Caption |
|---|---|---|---|
| Study navigation | [light](frontend_evidence/study_list_light_1440.jpg) | [dark](frontend_evidence/study_list_dark_1440.jpg) | My studies, signed in as the test account "owner"; one synthetic study |
| Upload | [light](frontend_evidence/upload_light_1440.jpg) | [dark](frontend_evidence/upload_dark_1440.jpg) | Upload page with the data-type switch, before any file is chosen |
| Review | [light](frontend_evidence/review_light_1440.jpg) | [dark](frontend_evidence/review_dark_1440.jpg) | File review of the synthetic combined example, ready to analyze |
| Results overview | [light](frontend_evidence/results_overview_light_1440.jpg) | [dark](frontend_evidence/results_overview_dark_1440.jpg) | Results of the synthetic integrated example; every value is invented |
| Detailed analysis | [light](frontend_evidence/detailed_analysis_charts_light_1440.jpg) | [dark](frontend_evidence/detailed_analysis_charts_dark_1440.jpg) | "Changes over time" with its interactive chart and Chart menu; synthetic sewersheds |
| Sign-in | [light](frontend_evidence/sign_in_light_1440.jpg) | [dark](frontend_evidence/sign_in_dark_1440.jpg) | Sign-in with Google and password, as rendered by the preview tool |
| Signed-in account | [light](frontend_evidence/signed_in_study_page_light_1440.jpg) | [dark](frontend_evidence/signed_in_study_page_dark_1440.jpg) | Synthetic study page; the account is the header's "Sign out owner" (no profile page exists) |
| Settings | [light](frontend_evidence/settings_dialog_light_1440.jpg) | [dark](frontend_evidence/settings_dialog_dark_1440.jpg) | Settings dialog: Appearance works, the rows marked Planned do nothing |
| Narrow upload | [light](frontend_evidence/upload_light_360.jpg) | [dark](frontend_evidence/upload_dark_360.jpg) | Upload page at 360 px |
| Narrow results | [light](frontend_evidence/results_overview_light_360.jpg) | [dark](frontend_evidence/results_overview_dark_360.jpg) | Results of the synthetic example at 360 px |
| Empty state | [light](frontend_evidence/empty_study_light_1440.jpg) | [dark](frontend_evidence/empty_study_dark_1440.jpg) | A synthetic study with no data yet |
| Unavailable chart | [light](frontend_evidence/unavailable_chart_light_1440.jpg) | [dark](frontend_evidence/unavailable_chart_dark_1440.jpg) | Chart data blocked on purpose: the notice and the server's static chart of the same synthetic result |

![Upload page in light mode, synthetic preview](frontend_evidence/upload_light_1440.jpg)

![Results overview of the synthetic integrated example in dark mode](frontend_evidence/results_overview_dark_1440.jpg)

![Settings dialog with the Planned rows, light mode](frontend_evidence/settings_dialog_light_1440.jpg)
