"""Light, dark and system appearance: the init script and the dark token set (increment 1c of
.claude/specs/frontend/DESIGN.md; rulings F5, F6, F16 R3 and F21 of RULINGS.md), and the application script with
the empty place in the header where it draws the Appearance control (increment 1d). Since increment 2 that place
is written by the shared header, templates/_header.html, as an item of the header's row, and the script tag
carries "async" (rulings F22); where the place stands in each header is tested in tests/test_frontend_header.py.

Every page that includes templates/_styles.html loads /static/app/theme-init.js first in <head>. The script reads
one browser-storage key and the system's light/dark setting and writes data-theme on <html> before the page is
painted; the dark set of frontend/src/styles/tokens.css keys on that attribute, for screens only. With JavaScript
off, and on paper, a page is light.

These tests check the page markup, the stylesheet source and the built script with the standard library and
Flask's test client. What the script decides is tested with vitest (frontend/src/appearance/core.test.ts), the
colour contrast with vitest (frontend/src/styles/contrast.test.ts), and the first paint in a real browser
(frontend/checks/first_paint.mjs). The control itself is tested with vitest (frontend/src/appearance/store.test.ts,
frontend/src/shell/ShellControls.test.tsx) and in a real browser (frontend/checks/appearance_control.mjs).
"""

import io
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_studies import StudyCase  # noqa: E402

import app as web  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "frontend" / "src" / "styles"
TEMPLATES = ROOT / "templates"
BUILT_SCRIPT = ROOT / "static" / "app" / "theme-init.js"
EXAMPLES = ROOT / "examples" / "integrated"
INIT_SRC = "/static/app/theme-init.js"
APP_SRC = "/static/app/app.js"
APP_TAG = ("""<script nonce="{{ csp_nonce }}" type="module" async """
           """src="{{ url_for('static', filename='app/app.js') }}"></script>""")
# The place of the header controls: empty (the script fills it). Its one data attribute tells the script whether
# saved studies are switched on (increment 3; tests/test_frontend_settings.py); they are on in these tests.
MOUNT = '<div class="shell-mount no-print" data-island="shell-controls" data-studies-enabled="yes"></div>'
MOUNT_IN_THE_TEMPLATE = MOUNT.replace("yes", "{{ 'yes' if studies_enabled else 'no' }}")
DARK = '[data-theme="dark"]'  # the one way the stylesheets write it, always as :root[data-theme="dark"]
# Any other way of writing a selector for the dark theme ([data-theme=dark], [data-theme='dark'], ~=, ...).
ANY_DARK = re.compile(r"""\[\s*data-theme\s*[~|^$*]?=\s*["']?dark""")
# ":not(" with a data-theme selector inside its brackets (one more pair of brackets may stand in between); the
# attribute data-theme-preference, which the same script sets, counts too.
NOT_A_THEME = re.compile(r":not\((?:[^()]|\([^()]*\))*?\[\s*data-theme")
# Colour tokens the dark set does not repeat, and why the light value is right in dark too.
SAME_IN_DARK = {
    "--figure-surface": "figures (the PNG images) stay a white surface in dark (rulings F4)",
    "--figure-ink": "text on that white surface stays dark",
    "--chart-highlight": "a highlighted sample or mutation: the same red in both themes (DESIGN.md 2.2)",
    "--chart-unknown": "Python's grey for an unknown value (OTHER_GRAY), the same in both themes (rulings F4)",
    "--sprint4": "no rule uses it (the design removes it later)",
}


class HeadParser(HTMLParser):
    """The script and stylesheet tags of a page, in document order, each with whether it stands in <head>."""

    def __init__(self):
        super().__init__()
        self.in_head = False
        self.tags = []  # (tag, [(attribute, value), ...] in the order written, in head)

    def handle_starttag(self, tag, attrs):
        if tag == "head":
            self.in_head = True
        elif tag == "script" or (tag == "link" and ("rel", "stylesheet") in attrs):
            self.tags.append((tag, attrs, self.in_head))

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False


def head_tags(page):
    parser = HeadParser()
    parser.feed(page)
    return parser.tags


def without_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def blocks_around(css, position):
    """The opening lines of the blocks that enclose `position`, outermost first (e.g. ["@media screen"])."""
    stack, start = [], 0
    for index, character in enumerate(css[:position]):
        if character == "{":
            stack.append(" ".join(css[start:index].split()))
            start = index + 1
        elif character == "}":
            stack.pop()
            start = index + 1
        elif character == ";":
            start = index + 1
    return stack


def token_block(css, opening):
    """{token: value} of the first block that `opening` (a regular expression) starts."""
    block = re.search(opening + r"\s*\{([^}]*)\}", without_comments(css))
    return dict((name, value.strip()) for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block.group(1)))


class InitScriptOnEveryPageTest(StudyCase):
    """The init script is the first script of every page that includes _styles.html, and stands before the
    stylesheet, so the theme is known when the page is first painted."""

    def pages(self):
        visitor = web.app.test_client()
        names = ["synthetic_individual_sequences.fasta", "synthetic_individual_metadata.csv",
                 "synthetic_reference.fasta"]
        files = [(io.BytesIO((EXAMPLES / name).read_bytes()), name) for name in names]
        member, _ = self.login("owner")
        return {"upload": visitor.get("/"),
                "review": visitor.post("/review", data={"files": files}, content_type="multipart/form-data"),
                "sign-in": web.app.test_client().get("/studies/login"),
                "my studies": member.get("/studies/"),
                "a saved study": member.get(f"/studies/{self.study_id}"),
                "study settings": member.get(f"/studies/{self.study_id}/settings"),
                # Build step 3, increment 14: a legacy page has the shared stylesheet, scripts and header too.
                "legacy page": visitor.get("/wastewater")}

    def test_the_init_script_is_first_in_head_before_the_stylesheet_with_the_page_nonce(self):
        for name, response in self.pages().items():
            with self.subTest(page=name):
                self.assertEqual(response.status_code, 200)
                page = response.get_data(as_text=True)
                nonce = response.headers["Content-Security-Policy"].split("'nonce-")[1].split("'")[0]
                self.assertGreaterEqual(len(nonce), 16)  # a real per-response value, never empty
                tags = head_tags(page)
                scripts = [tag for tag in tags if tag[0] == "script"]
                # The first script of the document: nonce first, then src, and nothing else (no async, no defer,
                # no type="module": each of those would let the page paint before the script has run).
                self.assertEqual(scripts[0], ("script", [("nonce", nonce), ("src", INIT_SRC)], True))
                self.assertEqual(page.count(INIT_SRC), 1)
                self.assertEqual(page.count(f'<script nonce="{nonce}" src="{INIT_SRC}"></script>'), 1)
                stylesheets = [index for index, tag in enumerate(tags) if tag[0] == "link"]
                self.assertEqual(len(stylesheets), 1)
                self.assertLess(tags.index(scripts[0]), stylesheets[0])  # before the stylesheet link
                self.assertTrue(tags[stylesheets[0]][2], "the stylesheet link stands in <head>")
                # Every script tag that carries a nonce carries this page's own. (The two chart tags of a results
                # page have none and stay as they are until increment 9h: rulings F17 item 7.)
                self.assertEqual(page.count("<script nonce="), page.count(f'<script nonce="{nonce}"'))
                # The server writes no theme: with JavaScript off there is no data-theme, and the page is light.
                self.assertNotIn("data-theme", page)

    def test_the_sign_in_page_has_exactly_that_one_script(self):
        # Rulings F6 and F16 R3: the sign-in page follows the appearance chosen elsewhere and loads nothing else.
        response = web.app.test_client().get("/studies/login")
        page = response.get_data(as_text=True)
        nonce = response.headers["Content-Security-Policy"].split("'nonce-")[1].split("'")[0]
        self.assertEqual(re.findall(r"<script\b.*?</script>", page, re.S),
                         [f'<script nonce="{nonce}" src="{INIT_SRC}"></script>'])  # external, so no inline script
        self.assertEqual(page.count("<script"), 1)
        self.assertNotIn("/static/app/app.js", page)
        # Increment 1d: no application script, so no place for the header control either. (Increment 2: the
        # sign-in page has the shared header, which leaves the place out for it.)
        for word in ("app.js", "shell-mount", "data-island", "Appearance"):
            self.assertNotIn(word, page)


class HeaderControlOnEveryPageTest(StudyCase):
    """Increment 1d: every page that includes _styles.html, except the sign-in page, loads the application script
    once and has one empty element in its header, which the script fills with the Appearance control."""

    pages = InitScriptOnEveryPageTest.pages  # the same seven pages

    def test_the_application_script_is_in_head_once_as_an_async_module_with_the_nonce_first(self):
        for name, response in self.pages().items():
            if name == "sign-in":
                continue
            with self.subTest(page=name):
                page = response.get_data(as_text=True)
                nonce = response.headers["Content-Security-Policy"].split("'nonce-")[1].split("'")[0]
                scripts = [tag for tag in head_tags(page) if tag[0] == "script"]
                loading = [tag for tag in scripts if ("src", APP_SRC) in tag[1]]
                # Once, in <head>, nonce first, a module, from this application. "async" (rulings F22): the
                # browser does not wait for it before it says the page has been read, so a slow app.js holds
                # back neither the paint nor the page's other scripts (the charts).
                self.assertEqual(loading, [("script", [("nonce", nonce), ("type", "module"), ("async", None),
                                                       ("src", APP_SRC)], True)])
                self.assertEqual(page.count(APP_SRC), 1)
                self.assertEqual(page.count(f'<script nonce="{nonce}" type="module" async src="{APP_SRC}"></script>'), 1)
                self.assertGreater(scripts.index(loading[0]), 0)  # the init script stays the first script
                # Only the application script is async: the init script must run before the first paint.
                self.assertEqual([tag for tag in scripts if ("async", None) in tag[1]], loading)

    def test_the_place_for_the_control_is_one_empty_element_in_the_header(self):
        for name, response in self.pages().items():
            if name == "sign-in":
                continue
            with self.subTest(page=name):
                page = response.get_data(as_text=True)
                self.assertEqual(page.count("data-island="), 1)
                self.assertEqual(page.count('class="shell-mount'), 1)
                self.assertEqual(page.count(MOUNT), 1)  # written whole, so nothing stands inside it
                # Inside the page's one header. (Since increment 2 it is an item of the header's row and no
                # longer the last thing of the header on every page: tests/test_frontend_header.py.)
                self.assertEqual(page.count("<header"), 1)
                self.assertLess(page.index("<header"), page.index(MOUNT))
                self.assertLess(page.index(MOUNT), page.index("</header>"))
                # The server writes no label for it: without JavaScript there is no control (and the page is light).
                self.assertNotIn("Appearance:", page)

    def test_one_partial_holds_the_script_tag_and_the_page_templates_include_it(self):
        partial = (TEMPLATES / "_app_scripts.html").read_text(encoding="utf-8")
        markup = re.sub(r"\{#.*?#\}", "", partial, flags=re.S)  # without the Jinja comment
        self.assertEqual(markup.strip(), APP_TAG)  # exactly that one tag and nothing else
        including = [template.relative_to(TEMPLATES).as_posix() for template in sorted(TEMPLATES.rglob("*.html"))
                     if '"_app_scripts.html"' in template.read_text(encoding="utf-8")]
        # Build step 3, increment 14 (ruling F14): the two legacy page templates include it too.
        self.assertEqual(including, ["environmental.html", "index.html", "studies/_layout.html", "wastewater.html"])
        for template in sorted(TEMPLATES.rglob("*.html")):
            text = template.read_text(encoding="utf-8")
            if template.name != "_app_scripts.html":
                self.assertNotIn("app/app.js", text, template.name)  # no second way to load it
            # The place of the control is written once, by the shared header.
            self.assertEqual(text.count("data-island="), 1 if template.name == "_header.html" else 0, template.name)
        # The sign-in template empties the layout's script block and asks the shared header for no place.
        login = (TEMPLATES / "studies" / "login.html").read_text(encoding="utf-8")
        self.assertIn("{% block app_bundle %}{% endblock %}", login)
        self.assertIn("{% set header_kind = 'sign_in' %}", login)
        header = (TEMPLATES / "_header.html").read_text(encoding="utf-8")
        self.assertIn("{% if header_kind != 'sign_in' %}" + MOUNT_IN_THE_TEMPLATE + "{% endif %}", header)


class BuiltApplicationScriptTest(unittest.TestCase):
    """static/app/app.js and anything it loads later: served by this application, with no code made from text."""

    def built_scripts(self):
        chunks = ROOT / "static" / "app" / "chunks"
        return [ROOT / "static" / "app" / "app.js"] + (sorted(chunks.rglob("*.js")) if chunks.is_dir() else [])

    def test_no_built_script_makes_code_from_text(self):
        # The Content-Security-Policy has no 'unsafe-eval'; a script that needed it would fail in the browser.
        for script in self.built_scripts():
            text = script.read_text(encoding="utf-8")
            with self.subTest(file=script.name):
                self.assertNotIn("eval(", text)
                self.assertNotIn("new Function(", text)
                # The build writes "new Function(x)" as "Function(x)" (the same call), so the word "new" is not
                # what to look for: no call of Function itself, with or without "new". A name that only ends in
                # the word (isFunction(...)) or a property (x.Function(...)) is not that call.
                self.assertIsNone(re.search(r"(?<![\w$.])Function\s*\(", text))
        # And no source asks for it (tests left out: they run the built init script from its text on purpose).
        for source in sorted((ROOT / "frontend" / "src").rglob("*.ts*")):
            if ".test." not in source.name:
                with self.subTest(source=source.name):
                    self.assertIsNone(re.search(r"(?<![\w$.])(?:eval|Function)\s*\(", source.read_text(encoding="utf-8")))

    def test_the_built_script_stores_the_one_key_and_loads_nothing_from_another_host(self):
        text = (ROOT / "static" / "app" / "app.js").read_text(encoding="utf-8")
        self.assertIn("ugs.appearance", text)
        self.assertEqual(text.count(".setItem("), 1)  # one place writes to storage: savePreference of store.ts
        self.assertEqual(text.count(".getItem("), 1)  # one place reads it: readPreference of core.ts
        # No way to send anything anywhere: a request, a beacon, a socket, an event stream, or an image whose
        # address carries the data ("new Image().src = ...").
        for forbidden in ("sessionStorage", "document.cookie", "fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket",
                          "EventSource", "new Image"):
            self.assertNotIn(forbidden, text, forbidden)
        # Since build step 4 app.js loads code later, but only the chart code of this application: every import()
        # names a file under static/app/chunks/ (the charts' own chunks), never another host.
        imports = re.findall(r"import\(([^)]*)\)", text)
        self.assertTrue(imports)
        for call in imports:
            self.assertRegex(call, r"^`\./chunks/[\w-]+\.js`$")
        # The chunks: no storage, cookie, beacon, socket, stream or image either, and no further import(); their one
        # request is the chart files' loader (frontend/src/charts/data.ts: GET /results/<id>/chart-data/<name>.json).
        chunks = sorted((ROOT / "static" / "app" / "chunks").glob("*.js"))
        self.assertTrue(chunks)
        fetches = 0
        for chunk in chunks:
            code = chunk.read_text(encoding="utf-8")
            for forbidden in ("localStorage", "sessionStorage", "document.cookie", "XMLHttpRequest", "sendBeacon",
                              "WebSocket", "EventSource", "new Image", "import("):
                self.assertNotIn(forbidden, code, (chunk.name, forbidden))
            fetches += code.count("fetch(")
        self.assertEqual(fetches, 1)

    def test_the_application_serves_the_script_as_a_module_can_load_it(self):
        response = web.app.test_client().get(APP_SRC)
        self.assertEqual(response.status_code, 200)
        self.assertIn("javascript", response.mimetype)  # a browser refuses a module with another type
        self.assertEqual(response.headers["Cache-Control"], "no-cache")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")


class DarkSetIsForScreensOnlyTest(unittest.TestCase):
    """tokens.css: the dark values exist once, under the data-theme attribute, inside a screen-only block."""

    def sources(self):
        return {name: without_comments((STYLES / name).read_text(encoding="utf-8"))
                for name in ("tokens.css", "components.css", "shell.css", "app.css")}

    def test_the_dark_selector_stands_only_inside_a_screen_block(self):
        sources = self.sources()
        self.assertEqual(sources["tokens.css"].count(DARK), 1)  # one dark set, written once
        self.assertEqual(sources["app.css"].count(DARK), 0)
        for name, css in sources.items():
            # Every rule that asks for the theme, however its selector is written: paper never sees it, so a
            # page prints light whatever was chosen. (In app.css the only one is the dark variant of utilities,
            # which the next test pins word for word; its screen block stands inside "@custom-variant".)
            for found in re.finditer(r"data-theme", css):
                with self.subTest(file=name, at=css[max(found.start() - 6, 0):found.start() + 60]):
                    media = [block for block in blocks_around(css, found.start()) if block.startswith("@media")]
                    self.assertEqual([block.split(" and ")[0] for block in media], ["@media screen"])
            if name != "app.css":
                # The dark theme is named in one way only, on :root, so the checks of this class cannot miss a rule.
                with self.subTest(file=name):
                    self.assertEqual(len(ANY_DARK.findall(css)), css.count(":root" + DARK))
            for found in re.finditer(re.escape(DARK), css):
                with self.subTest(file=name, at=css[found.start() - 6:found.start() + 60]):
                    self.assertEqual(blocks_around(css, found.start()), ["@media screen"])
        self.assertNotIn("data-theme", sources["tokens.css"].replace(DARK, ""))  # no data-theme="light" rule

    def test_the_dark_selector_check_knows_other_spellings(self):
        for selector in (':root[data-theme="dark"] .a', ":root[data-theme=dark] .a", "[data-theme='dark'] .a",
                         'html[data-theme~="dark"] .a', "[ data-theme = dark ] .a", '[data-theme^="dark"]'):
            self.assertIsNotNone(ANY_DARK.search(selector), selector)
        for selector in (":root[data-theme] .a", '[data-theme="light"]', ".dark", "[data-theme-preference=dark]"):
            self.assertIsNone(ANY_DARK.search(selector), selector)

    def test_no_stylesheet_selects_a_page_by_the_theme_it_does_not_have(self):
        # ':root:not([data-theme="light"]) .x' is true on a page without JavaScript (it has no data-theme at all)
        # and on paper, so such a rule would change the page that must stay the light one, and the checks above
        # would not see it: its selector never says "dark" (hole C2 of build_2/verify_confirm.md). No stylesheet
        # writes ":not(" in front of a data-theme selector.
        for name, css in self.sources().items():
            with self.subTest(file=name):
                self.assertIsNone(NOT_A_THEME.search(css))
        for selector in (':root:not([data-theme="light"]) .a', ":not([data-theme]) .a", "html:not( [ data-theme=dark ] )",
                         ':root:not(.x, [data-theme="light"])', ":not(:is(.a, .b)[data-theme])",
                         ':root:not([data-theme-preference="dark"]) .a'):
            self.assertIsNotNone(NOT_A_THEME.search(selector), selector)
        for selector in (':root[data-theme="dark"] .a:not(.b)', ":root[data-theme] li:not([aria-current])",
                         ".steps li:not([aria-current]) .step-label-long"):
            self.assertIsNone(NOT_A_THEME.search(selector), selector)

    def test_the_dark_variant_of_utilities_is_for_screens_only_and_follows_the_attribute(self):
        # Increment 1d (DESIGN 3.3): were a component ever to use a dark: utility, it would follow data-theme
        # like the tokens, on screens only. Tailwind's own default would ask the system setting instead.
        variant = "@custom-variant dark { @media screen { &:where([data-theme=dark], [data-theme=dark] *) { @slot; } } }"
        self.assertEqual(self.sources()["app.css"].count("@custom-variant"), 1)
        self.assertIn(variant, " ".join(self.sources()["app.css"].split()))
        # Nothing uses it so far: the control takes its colours from the tokens, which change with the theme.
        used = [path.name for path in sorted((ROOT / "frontend" / "src").rglob("*.ts*"))
                if re.search(r"tw:(?:[^\s:\"']+:)*dark:", path.read_text(encoding="utf-8"))]
        self.assertEqual(used, [])

    def test_the_header_control_rules_change_nothing_on_paper_or_without_javascript(self):
        # shell.css. Until increment 2 the control stood in a corner of the header, in room that rules for
        # screens with data-theme made for it. Since increment 2 it is an item of the header's own row (rulings
        # F22). Ruling F23 item 2: with JavaScript on (the init script has set data-theme) the empty place keeps
        # the box the drawn controls will have, so nothing moves when they arrive; without JavaScript, and on
        # paper, the place has no box and nothing is kept free, as before. (Rewritten in the F23 follow-up: the
        # old version refused any data-theme rule and any size here; the meaning "paper and a page without
        # JavaScript are as before" is kept.)
        shell = self.sources()["shell.css"]
        self.assertIn(".shell-mount:empty { display: none; }", shell)  # no JavaScript: no box
        for gone in (":has(", "padding-top"):
            self.assertNotIn(gone, shell)  # no reserved row above the header, no rule asking whether the place exists
        self.assertIsNone(NOT_A_THEME.search(shell))
        # Every rule that keeps room asks for data-theme, and stands in a screen block (so never on paper).
        mount_rules = re.findall(r"([^{}]*\.shell-mount(?::empty)?) \{([^}]*)\}", shell)
        self.assertEqual([" ".join(selector.split()) for selector, _ in mount_rules],
                         [".shell-mount:empty", ".shell-mount", ":root[data-theme] .shell-mount",
                          ":root[data-theme] .shell-mount:empty"])
        for selector, declarations in mount_rules:
            if "data-theme" not in selector:
                for kept_free in ("height", "width", "padding", "inset", "top", "right", "display: block"):
                    self.assertNotIn(kept_free, declarations, selector)
            else:
                at = shell.index(selector.strip() + " {")
                self.assertEqual(blocks_around(shell, at), ["@media screen"], selector)
        reserved = dict(mount_rules)
        self.assertEqual(" ".join(reserved[next(s for s in reserved if s.strip() == ":root[data-theme] .shell-mount")].split()),
                         "flex: none; min-height: 2.2rem; width: 15.25rem;")
        self.assertEqual(" ".join(reserved[next(s for s in reserved if s.strip() == ":root[data-theme] .shell-mount:empty")].split()),
                         "display: block;")
        self.assertNotIn(".header-inner", shell)  # the header's own rules (components.css) are not touched here
        self.assertIsNone(ANY_DARK.search(shell))  # no colour of its own per theme: tokens only

    def test_the_kept_room_is_the_size_of_the_drawn_controls(self):
        # Ruling F23 item 2: the empty place and the two drawn buttons are one box. The buttons have fixed widths
        # in rem (AppearanceMenu.tsx, SettingsDialog.tsx), the gap between them is ShellControls.tsx's 0.5rem,
        # and their height is the page's small secondary button (components.css button.small, 2.2rem). Chrome
        # measures the same with IBM Plex and with the fallback face (frontend/checks/header.mjs, group A).
        source = ROOT / "frontend" / "src"
        appearance = (source / "shell" / "AppearanceMenu.tsx").read_text(encoding="utf-8")
        settings = (source / "shell" / "SettingsDialog.tsx").read_text(encoding="utf-8")
        controls = (source / "shell" / "ShellControls.tsx").read_text(encoding="utf-8")
        button = (source / "components" / "ui" / "button.tsx").read_text(encoding="utf-8")
        widths = [float(re.search(r'<Button size="header" className="tw:w-\[([\d.]+)rem\]">' + word, text).group(1))
                  for word, text in (("Appearance: ", appearance), ("Settings<", settings))]
        self.assertEqual(widths, [10, 4.75])
        self.assertIn('className="tw:flex tw:flex-wrap tw:justify-end tw:gap-2"', controls)  # gap-2 is 0.5rem
        self.assertIn("header: 'tw:min-h-[2.2rem] ", button)
        self.assertIn("button.small, a.button-link { font-size: var(--text-sm); min-height: 2.2rem;",
                      self.sources()["components.css"])
        self.assertIn(f"width: {sum(widths) + 0.5:g}rem;", self.sources()["shell.css"])
        # The built stylesheet holds the same rules.
        built = (ROOT / "static" / "app" / "app.css").read_text(encoding="utf-8")
        self.assertIn(":root[data-theme] .shell-mount {", built)
        self.assertIn(":root[data-theme] .shell-mount:empty {", built)

    def test_the_block_check_reads_nesting(self):
        css = "@media screen { :root[x] { a: b; } } @media print { .p { c: d; } .q { e: f; } }"
        self.assertEqual(blocks_around(css, css.index(":root")), ["@media screen"])
        self.assertEqual(blocks_around(css, css.index("a: b")), ["@media screen", ":root[x]"])
        self.assertEqual(blocks_around(css, css.index(".q")), ["@media print"])

    def test_no_stylesheet_asks_the_system_setting_itself(self):
        # The script reads the system setting and sets data-theme, so the dark values are written once; a
        # prefers-color-scheme block would be a second copy, and would turn a no-JavaScript page dark.
        for name, css in self.sources().items():
            self.assertNotIn("prefers-color-scheme", css, name)
        built = (ROOT / "static" / "app" / "app.css").read_text(encoding="utf-8")
        self.assertNotIn("prefers-color-scheme", built)
        self.assertEqual(built.count(DARK), sum(css.count(DARK) for css in self.sources().values()))
        self.assertEqual(len(ANY_DARK.findall(built)), built.count(DARK))  # and in no other spelling

    def test_color_scheme_is_set_in_dark_only(self):
        tokens = (STYLES / "tokens.css").read_text(encoding="utf-8")
        light = re.search(r":root\s*\{([^}]*)\}", without_comments(tokens)).group(1)
        dark = re.search(re.escape(":root" + DARK) + r"\s*\{([^}]*)\}", without_comments(tokens)).group(1)
        self.assertIn("color-scheme: dark;", dark)  # native controls and scroll bars follow
        self.assertNotIn("color-scheme", light)  # light keeps computing as before this increment (ruling F21)
        self.assertEqual(sum(css.count("color-scheme") for css in self.sources().values()), 1)

    def test_every_colour_token_has_a_dark_value_or_a_reason(self):
        tokens = (STYLES / "tokens.css").read_text(encoding="utf-8")
        light = token_block(tokens, r":root")
        dark = token_block(tokens, re.escape(":root" + DARK))
        self.assertEqual(sorted(set(dark) - set(light)), [])  # dark adds no name of its own
        colours = {name for name, value in light.items() if "#" in value or "rgb" in value}
        self.assertIn("--accent", colours)
        self.assertEqual(sorted(colours - set(dark) - set(SAME_IN_DARK)), [],
                         "Give the token a dark value in tokens.css, or add it to SAME_IN_DARK with the reason.")
        self.assertEqual(sorted(name for name in SAME_IN_DARK if name in dark or name not in light), [])  # no stale entry
        self.assertEqual(sorted(name for name in dark if dark[name] == light[name]), [])  # a dark value differs

    def test_what_lies_on_a_chart_area_is_drawn_for_the_chart_paper_of_the_theme(self):
        # Increment 10: the chart area is the chart paper of the theme (DESIGN.md 4 item 2), dark in dark, no longer
        # the white figure surface (which the PNG figures keep). Text laid over it is the chart ink of the same
        # theme, and the "nothing to show" message lies on the chart veil. So no dark-only rule changes the ink,
        # the edge of a button ("Clear filters") or the focus outline there any more: the page's own colours hold on
        # the dark chart paper, and the contrast gate (frontend/src/styles/contrast.ts) checks the focus outline,
        # the button's fill and the text against the chart paper and the veil in both themes.
        rules = " ".join(self.sources()["components.css"].split())
        plot = re.search(r"\} \.ichart-plot \{([^}]*)\}", rules).group(1)
        self.assertIn("background: var(--chart-paper);", plot)
        self.assertIn("color: var(--chart-ink);", plot)
        self.assertIn("background: var(--chart-veil);", re.search(r"\} \.ichart-empty \{([^}]*)\}", rules).group(1))
        self.assertNotRegex(rules, r"\.ichart-(plot|empty)[^{}]*\{[^}]*--figure-")
        self.assertNotRegex(rules, re.escape(":root" + DARK) + r" \.ichart-plot")
        pairs = (ROOT / "frontend" / "src" / "styles" / "contrast.ts").read_text(encoding="utf-8")
        for pair in ("['--focus-color', '--chart-paper', EDGE]", "['--accent', '--chart-veil', EDGE]",
                     "['--chart-ink', '--chart-veil', TEXT]", "['--chart-ink', '--chart-paper', TEXT]"):
            self.assertIn(pair, pairs)

    def test_a_colour_swatch_beside_a_legend_word_has_an_edge_in_dark(self):
        # Rulings F26 item 7 (F22 dark S5): the swatches keep the colours Python fixes (#6250d6 is 2.86:1 on the dark
        # card); in dark they get a 1px edge of a token that reaches 3:1 on the card (--neutral-border, in the
        # contrast gate), by the stylesheet alone. The colour itself is not changed (KEPT_LITERALS).
        rules = " ".join(self.sources()["components.css"].split())
        self.assertIn(":root" + DARK + " .swatch, :root" + DARK + " .ichart-swatch { border: 1px solid var(--neutral-border); }", rules)
        self.assertIn(".overlap { background: #6250d6; }", rules)
        pairs = (ROOT / "frontend" / "src" / "styles" / "contrast.ts").read_text(encoding="utf-8")
        self.assertIn("['--neutral-border', '--surface', EDGE]", pairs)

    def test_the_shadows_of_the_sticky_bars_have_the_same_shape_in_dark_as_in_light(self):
        # The action bar sticks to the bottom of the window, so its shadow (--shadow-up) rises above it; a shadow
        # that pointed down would fall where nothing shows it. The results page's section bar sticks to the top,
        # so its shadow (--shadow-1) falls below it. Dark changes the colour of each only.
        tokens = (STYLES / "tokens.css").read_text(encoding="utf-8")
        rules = " ".join(self.sources()["components.css"].split())
        for name, selector, rises in (("--shadow-up", ".action-bar {", True), ("--shadow-1", "nav.sections {", False)):
            with self.subTest(token=name):
                light = token_block(tokens, r":root")[name]
                dark = token_block(tokens, re.escape(":root" + DARK))[name]
                self.assertEqual(dark.split("rgb")[0].split(), light.split("rgb")[0].split())  # offsets, blur
                self.assertNotEqual(dark, light)  # the colour is the dark one
                self.assertEqual(light.split()[1].startswith("-"), rises)
                rule = re.search(r"\} " + re.escape(selector) + r"([^}]*)\}", rules).group(1)  # the rule of its own
                self.assertIn(f"box-shadow: var({name});", rule)


class BuiltInitScriptTest(unittest.TestCase):
    """static/app/theme-init.js, the file a page loads, and the tag that loads it."""

    def test_the_built_script_reads_one_key_and_does_nothing_else(self):
        script = BUILT_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("ugs.appearance", script)
        self.assertEqual(script.count("getItem"), 1)
        # No request, no code from text, nothing written to storage, no timer, and not a module.
        for forbidden in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "eval(", "Function(", "setItem",
                          "removeItem", "sessionStorage", "cookie", "setTimeout", "setInterval", "import", "export",
                          "innerHTML", "http:", "https:", "//"):
            self.assertNotIn(forbidden, script, forbidden)
        self.assertLess(len(script), 2000)  # a few hundred bytes: it runs before the page is shown

    def test_the_source_of_the_script_has_no_imports_of_its_own(self):
        core = (ROOT / "frontend" / "src" / "appearance" / "core.ts").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^\s*import\b", core, re.M))
        self.assertIn("export const STORAGE_KEY = 'ugs.appearance'", core)
        entry = (ROOT / "frontend" / "src" / "theme-init.ts").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^import .*$", entry, re.M), ["import { initTheme } from './appearance/core'"])

    def test_the_application_serves_the_script_and_asks_browsers_to_check_it_every_time(self):
        response = web.app.test_client().get(INIT_SRC)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-cache")  # a rebuilt script is picked up at once
        self.assertIn("javascript", response.mimetype)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.get_data(), BUILT_SCRIPT.read_bytes())

    def test_the_shared_partial_loads_it_first_with_the_nonce_first(self):
        partial = (TEMPLATES / "_styles.html").read_text(encoding="utf-8")
        markup = re.sub(r"\{#.*?#\}", "", partial, flags=re.S)  # without the Jinja comments
        tag = """<script nonce="{{ csp_nonce }}" src="{{ url_for('static', filename='app/theme-init.js') }}"></script>"""
        self.assertEqual(re.findall(r"<script\b.*?</script>", markup, re.S), [tag])
        self.assertTrue(markup.lstrip().startswith(tag), "the init script comes before the stylesheet link")
        for script in re.findall(r"<script\b[^>]*>", markup):  # every script tag of the partial: nonce first
            self.assertTrue(script.startswith('<script nonce="{{ csp_nonce }}"'), script)
        for word in ("async", "defer", "type="):
            self.assertNotIn(word, tag)
        # No other template loads the script or writes a theme: the partial is the one place.
        for template in sorted(TEMPLATES.rglob("*.html")):
            if template.name != "_styles.html":
                text = template.read_text(encoding="utf-8")
                self.assertNotIn("theme-init", text, template.name)
                self.assertNotIn("data-theme", text, template.name)


if __name__ == "__main__":
    unittest.main()
