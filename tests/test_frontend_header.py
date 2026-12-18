"""The shared header of the site (increment 2 of .claude/specs/frontend/DESIGN.md section 3.1; rulings F16 R4
and R6, F20 and F22 of RULINGS.md).

templates/_header.html is the one header: the skip link, the brand, the progress steps of the one-off workflow or
the links of the saved-study pages (with the sign-out form), and the empty place where app.js draws the header
control. templates/index.html and templates/studies/_layout.html include it; the sign-in page gets it without the
place for the control. Every page's <main> is the target of the skip link, and every title names its page.

These tests read the templates and the pages Flask sends, with the standard library only. What a browser does
with them (the skip link showing on focus, the control standing in the header's row, the Tab order, a slow or an
early app.js, the busy state) is checked in the installed Chrome by frontend/checks/header.mjs.
"""

import io
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

import flask
from jinja2 import meta

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_studies import StudyCase  # noqa: E402

import app as web  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
EXAMPLES = ROOT / "examples" / "integrated"
SITE = "Integrated Genomic Surveillance"
SKIP_LINK = '<a class="skip-link no-print" href="#main">Skip to content</a>'
# The empty place of the header controls. Since increment 3 it says whether saved studies are switched on
# ("yes" or "no": tests/test_frontend_settings.py); they are on for every page a StudyCase test asks for.
MOUNT = '<div class="shell-mount no-print" data-island="shell-controls" data-studies-enabled="yes"></div>'
MOUNT_STUDIES_OFF = MOUNT.replace('="yes"', '="no"')
NAV = '<nav class="study-nav no-print" aria-label="Studies">'
VOID = {"input", "br", "img", "meta", "link", "hr", "rect", "path"}  # elements written without an end tag
FOCUSABLE = {"a", "button", "input", "select", "textarea", "summary"}


class Outline(HTMLParser):
    """The elements of a page as nested lists [tag, {attribute: value}, children], and the elements a keyboard can
    reach, in document order."""

    def __init__(self):
        super().__init__()
        self.root = ["document", {}, []]
        self.open = [self.root]
        self.focusable = []

    def handle_starttag(self, tag, attrs):
        node = [tag, dict(attrs), []]
        self.open[-1][2].append(node)
        if tag not in VOID:
            self.open.append(node)
        hidden = dict(attrs).get("type") == "hidden"
        if self.inside("body") and not hidden and (tag in FOCUSABLE or "tabindex" in dict(attrs)):
            self.focusable.append(node)

    def handle_startendtag(self, tag, attrs):
        self.open[-1][2].append([tag, dict(attrs), []])

    def handle_endtag(self, tag):
        if tag not in VOID and any(node[0] == tag for node in self.open[1:]):
            while self.open.pop()[0] != tag:
                pass

    def inside(self, tag):
        return any(node[0] == tag for node in self.open)


def outline(page):
    parser = Outline()
    parser.feed(page)
    return parser


def find(node, tag, class_word=None):
    """Every element under `node` with that tag (and that class word), in document order."""
    found = []
    for child in node[2]:
        if child[0] == tag and (class_word is None or class_word in child[1].get("class", "").split()):
            found.append(child)
        found.extend(find(child, tag, class_word))
    return found


def kinds(children):
    """A short name for each child: its tag and class words, e.g. "div.brand"."""
    return [".".join([child[0], *child[1].get("class", "").split()]) for child in children]


def header_alone(**variables):
    """templates/_header.html rendered on its own, for a visitor who is not signed in."""
    with web.app.test_request_context("/"):
        return flask.render_template("_header.html", **variables)


class SharedHeaderOnEveryPageTest(StudyCase):
    """Six real pages: upload, review, sign-in, my studies, a saved study, a study's settings."""

    def pages(self):
        visitor = web.app.test_client()
        names = ["synthetic_individual_sequences.fasta", "synthetic_individual_metadata.csv",
                 "synthetic_reference.fasta"]
        files = [(io.BytesIO((EXAMPLES / name).read_bytes()), name) for name in names]
        member, _ = self.login("owner")
        responses = {"upload": visitor.get("/"),
                     "review": visitor.post("/review", data={"files": files}, content_type="multipart/form-data"),
                     "sign-in": web.app.test_client().get("/studies/login"),
                     "my studies": member.get("/studies/"),
                     "a saved study": member.get(f"/studies/{self.study_id}"),
                     "study settings": member.get(f"/studies/{self.study_id}/settings")}
        for name, response in responses.items():
            self.assertEqual(response.status_code, 200, name)
        return {name: response.get_data(as_text=True) for name, response in responses.items()}

    def test_every_page_starts_with_the_skip_link_and_its_main_is_the_target(self):
        for name, page in self.pages().items():
            with self.subTest(page=name):
                # The first thing in <body>, directly before the one header.
                self.assertRegex(page, r"<body[^>]*>\s*" + re.escape(SKIP_LINK) + r'\s*<header class="page app-header">')
                self.assertEqual(page.count("Skip to content"), 1)
                self.assertEqual(page.count("<header"), 1)
                parsed = outline(page)
                # The first element the Tab key reaches is the skip link ...
                self.assertEqual(parsed.focusable[0][:2], ["a", {"class": "skip-link no-print", "href": "#main"}])
                # ... and it leads to the page's one <main>, which can take the focus for the jump.
                mains = find(parsed.root, "main")
                self.assertEqual(len(mains), 1)
                self.assertEqual(mains[0][1].get("id"), "main")
                self.assertEqual(mains[0][1].get("tabindex"), "-1")
                self.assertEqual(len(re.findall(r'\bid="main"', page)), 1)
                self.assertEqual(len(find(parsed.root, "h1")), 1)

    def test_each_title_names_its_page(self):
        pages = self.pages()
        wanted = {"upload": SITE,  # the site's name alone: see test_the_title_of_each_step below
                  "review": f"Review · {SITE}",
                  "sign-in": f"Sign in · {SITE}",
                  "my studies": f"My studies · {SITE}",
                  "a saved study": f"Contract study · {SITE}",
                  "study settings": f"Settings · Contract study · {SITE}"}
        for name, title in wanted.items():
            with self.subTest(page=name):
                self.assertEqual(re.findall(r"<title>(.*?)</title>", pages[name], re.S), [title])

    def test_the_place_of_the_control_is_an_item_of_the_headers_row(self):
        pages = self.pages()
        # Upload and review: the header is a column; its first line holds the brand, then the place of the control.
        for name in ("upload", "review"):
            with self.subTest(page=name):
                inner = find(outline(pages[name]).root, "div", "header-inner")[0]
                self.assertEqual(inner[1]["class"], "header-inner")
                self.assertEqual(kinds(inner[2])[:2], ["div.header-top", "ol.steps.progress"])
                self.assertEqual(kinds(inner[2][0][2]), ["div.brand", "div.shell-mount.no-print"])
                self.assertEqual(kinds(inner[2])[-1], "p.lead-note")
        # The saved-study pages: one row that wraps; the brand, the study links, then the place of the control.
        for name, classes in (("my studies", "header-inner study-bar"), ("study settings", "header-inner study-bar"),
                              ("a saved study", "header-inner wide study-bar")):
            with self.subTest(page=name):
                inner = find(outline(pages[name]).root, "div", "header-inner")[0]
                self.assertEqual(inner[1]["class"], classes)
                self.assertEqual(kinds(inner[2]), ["div.brand", "nav.study-nav.no-print", "div.shell-mount.no-print"])
        # The sign-in page: the same header without the place (it loads no application script).
        inner = find(outline(pages["sign-in"]).root, "div", "header-inner")[0]
        self.assertEqual(kinds(inner[2]), ["div.brand", "nav.study-nav.no-print"])
        for name, page in pages.items():
            with self.subTest(page=name):
                self.assertEqual(page.count(MOUNT), 0 if name == "sign-in" else 1)
                # Nothing a keyboard can reach stands inside the brand, so the place of the control comes in
                # the Tab order exactly where it is seen: after the brand, or after the last link of the row.
                self.assertEqual(find(find(outline(page).root, "div", "brand")[0], "a"), [])

    def test_the_results_header_is_one_row_with_the_place_of_the_control_last(self):
        for studies_enabled in (True, False):
            with self.subTest(studies_enabled=studies_enabled):
                page = header_alone(header_kind="one_off", wide=True, step=3, studies_enabled=studies_enabled)
                inner = find(outline(page).root, "div", "header-inner")[0]
                self.assertEqual(inner[1]["class"], "header-inner wide")
                link = ["p.study-link.no-print"] if studies_enabled else []
                self.assertEqual(kinds(inner[2]), ["div.brand", "ol.steps.progress", *link, "div.shell-mount.no-print"])
                self.assertNotIn("lead-note", page)
                self.assertEqual(page.count(MOUNT if studies_enabled else MOUNT_STUDIES_OFF), 1)
                self.assertEqual(page.count("shell-mount"), 1)

    def test_the_progress_steps_mark_the_current_step(self):
        # step: 1 upload, 2 review, 4 publication review (shown under Review), 3 results.
        for step, current, done in ((1, "Upload", 0), (2, "Review", 1), (4, "Review", 1), (3, "Results", 3)):
            with self.subTest(step=step):
                page = header_alone(header_kind="one_off", wide=False, step=step, studies_enabled=False)
                self.assertIn('<ol class="steps progress" aria-label="Progress">', page)
                steps = find(outline(page).root, "li")
                self.assertEqual(len(steps), 4)
                marked = [index for index, item in enumerate(steps) if item[1].get("aria-current") == "step"]
                self.assertEqual(marked, [["Upload", "Review", "Analyze", "Results"].index(current)])
                self.assertEqual([item[1]["class"] for item in steps], ["done"] * done + [""] * (4 - done))
                self.assertEqual(page.count("aria-current="), 1)
                self.assertEqual(page.count('<span class="step-sub"> · sample information</span>'), 1 if step == 4 else 0)
                # The sentence under the steps, and its link on the upload page only.
                self.assertEqual("Results are screening signals; they do not confirm transmission" in page, step != 3)
                self.assertEqual('<a href="#examples">See an example dashboard</a>' in page, step == 1)

    def test_the_study_links_the_sign_out_form_and_the_current_page(self):
        pages = self.pages()
        for name, page in pages.items():
            if name in ("upload", "review"):
                self.assertNotIn(NAV, page)
                continue
            with self.subTest(page=name):
                self.assertEqual(page.count(NAV), 1)
                nav = find(outline(page).root, "nav", "study-nav")[0]
                links = [(link[1]["href"], link[1].get("aria-current")) for link in find(nav, "a")]
                forms = find(nav, "form")
                if name == "sign-in":
                    self.assertEqual(links, [("/", None)])
                    self.assertEqual(forms, [])
                    continue
                if name == "a saved study":  # the results page of a study: its own two links, none is this page
                    self.assertEqual(links, [("/studies/", None), ("/", None)])
                    self.assertIn(">My saved studies</a>", page)
                else:  # only "My studies" itself marks its link as the page being shown
                    self.assertEqual(links, [("/", None), ("/studies/", "page" if name == "my studies" else None)])
                    self.assertIn(">My studies</a>", page)
                self.assertIn(">New one-off analysis</a>", page)
                # Signing out stays a server form with the CSRF field (rulings F16 R6: no account menu).
                self.assertEqual(len(forms), 1)
                self.assertEqual((forms[0][1]["method"], forms[0][1]["action"]), ("post", "/studies/logout"))
                fields = find(forms[0], "input")
                self.assertEqual([(field[1]["type"], field[1]["name"]) for field in fields], [("hidden", "_csrf")])
                self.assertGreaterEqual(len(fields[0][1]["value"]), 20)
                self.assertIn('<button type="submit" class="secondary small">Sign out owner</button>', page)

    def test_the_mark_carries_its_own_size(self):
        # Rulings F20: without the stylesheet an <svg> with no size fills the window.
        for name, page in self.pages().items():
            with self.subTest(page=name):
                marks = find(outline(page).root, "svg", "brand-mark")
                self.assertEqual(len(marks), 1)
                self.assertEqual((marks[0][1].get("width"), marks[0][1].get("height")), ("36", "36"))
                self.assertEqual(marks[0][1].get("viewbox"), "0 0 32 32")
                self.assertEqual(marks[0][1].get("aria-hidden"), "true")


class SharedHeaderTemplatesTest(unittest.TestCase):
    def source(self, name):
        return (TEMPLATES / name).read_text(encoding="utf-8")

    def test_the_page_templates_include_the_header_and_write_none_of_their_own(self):
        including = [template.relative_to(TEMPLATES).as_posix() for template in sorted(TEMPLATES.rglob("*.html"))
                     if '{% include "_header.html" %}' in template.read_text(encoding="utf-8")]
        # Build step 3, increment 14 (ruling F14): the two legacy page templates include it too.
        self.assertEqual(including, ["environmental.html", "index.html", "studies/_layout.html", "wastewater.html"])
        for name in including:
            text = self.source(name)
            self.assertEqual(text.count('{% include "_header.html" %}'), 1)
            for own in ("<header", "brand-mark", "skip-link", "shell-mount no-print", "study-nav", "steps progress"):
                self.assertNotIn(own, text, f"{name}: {own}")
            self.assertEqual(len(re.findall(r"<main\b", text)), 1)
            self.assertRegex(text, r'<main id="main"[^>]*tabindex="-1">')
        # Every saved-study page and the sign-in page take the header from the layout.
        for template in sorted((TEMPLATES / "studies").glob("*.html")):
            if template.name != "_layout.html" and not template.name.startswith("_"):
                self.assertIn('{% extends "studies/_layout.html" %}', template.read_text(encoding="utf-8"), template.name)

    def test_the_header_needs_nothing_new_from_the_views(self):
        # Rulings F1: no new template variable. Every name the header reads from outside itself: the pages had
        # them before the shared header, except header_kind, which the including template sets itself. (url_for
        # and request are Flask's own and are not listed; "stage" is listed only because the header sets it
        # inside the branch of the progress steps.)
        used = meta.find_undeclared_variables(web.app.jinja_env.parse(self.source("_header.html")))
        self.assertEqual(sorted(used - {"stage"}), ["csrf_token", "current_user", "header_kind", "step",
                                                    "studies_enabled", "wide"])
        self.assertIn("{% set stage = {1: 1, 2: 2, 4: 2, 3: 4}.get(step, 1) %}", self.source("_header.html"))
        self.assertIn("{% set header_kind = 'study' if study else 'one_off' %}", self.source("index.html"))
        self.assertIn("{% set header_kind = header_kind|default('studies') %}", self.source("studies/_layout.html"))
        self.assertIn("{% set header_kind = 'sign_in' %}", self.source("studies/login.html"))
        self.assertNotIn("|safe", self.source("_header.html"))

    def test_the_title_of_each_step(self):
        # The <title> line of index.html, rendered for every state with the values the views already pass.
        lines = [line for line in self.source("index.html").splitlines() if "<title>" in line]
        self.assertEqual(len(lines), 1)
        states = {f"Review · {SITE}": {"step": 2},
                  f"Publication review · {SITE}": {"step": 4},
                  f"Results · {SITE}": {"step": 3},
                  f"System status · {SITE}": {"step": 1, "system_status": [{"name": "MAFFT"}]},
                  f"Harbor study · {SITE}": {"step": 3, "study": {"name": "Harbor study"}},
                  # The upload page keeps the site's name alone. Its title counts as words of that page, and the
                  # page's word ceilings (tests/test_usability_pass.py) may grow by the three words of the skip
                  # link only (rulings F16 R4), so the design's "Upload ·" is left out.
                  SITE: {"step": 1}}
        with web.app.test_request_context("/"):
            for title, variables in states.items():
                with self.subTest(title=title):
                    self.assertEqual(flask.render_template_string(lines[0], **variables).strip(), f"<title>{title}</title>")
            # A name is written as text, never as markup.
            risky = flask.render_template_string(lines[0], step=3, study={"name": "<b>x</b>"})
            self.assertIn("&lt;b&gt;x&lt;/b&gt;", risky)

    def test_the_busy_script_leaves_the_header_control_alone(self):
        # Rulings F22: while a form is being sent every button is dimmed and marked unavailable, except the
        # buttons of the header control, which submits nothing (index.html, inline script, near "is-busy").
        script = self.source("index.html")
        marking = re.search(r'document\.querySelectorAll\("button, input\[type=submit\]"\)\.forEach\(function \(item\) \{\n'
                            r"(.*?)\n\s*\}\);", script, re.S)
        lines = [line.strip() for line in marking.group(1).splitlines()]
        self.assertEqual(len(lines), 3)
        self.assertRegex(lines[0], r'^if \(item\.closest\("\.shell-mount"\)\) \{ return; \}\s+// .+')
        self.assertEqual(lines[1:], ['item.classList.add("is-busy");', 'item.setAttribute("aria-disabled", "true");'])
        self.assertEqual(script.count('item.closest(".shell-mount")'), 1)
        # No second place marks every button busy. (One download link marks itself: "link.classList.add".)
        self.assertEqual(script.count('item.classList.add("is-busy")'), 1)
        self.assertEqual(script.count('querySelectorAll("button'), 1)

    def test_the_comment_on_the_results_workspace_names_the_stylesheet_source(self):
        index = self.source("index.html")
        self.assertIn('(see "Results workspace" in frontend/src/styles/components.css)', index)
        self.assertNotIn("in _styles.html)", index)
        self.assertIn("Results workspace", (ROOT / "frontend/src/styles/components.css").read_text(encoding="utf-8"))

    def test_the_skip_link_takes_no_room_and_is_not_printed(self):
        shell = re.sub(r"/\*.*?\*/", "", (ROOT / "frontend/src/styles/shell.css").read_text(encoding="utf-8"), flags=re.S)
        link = re.search(r"\.skip-link \{([^}]*)\}", shell).group(1)
        self.assertIn("position: absolute;", link)  # out of the page's flow: it moves nothing
        self.assertRegex(shell, r"\.skip-link:not\(:focus\) \{[^}]*clip-path: inset\(50%\);")  # shown on focus only
        self.assertIn("no-print", SKIP_LINK)
        components = (ROOT / "frontend/src/styles/components.css").read_text(encoding="utf-8")
        self.assertRegex(components, r"@media print \{[^@]*\.no-print[^{]*\{ display: none !important; \}")
        # The target takes the focus without an outline around the whole content.
        self.assertIn("main:focus-visible { outline: none; }", shell)

    def test_after_the_skip_link_the_next_outline_is_whole_inside_the_window(self):
        # Ruling F28 item 10. The jump puts <main> 8px below the window's top, so the outline (2px and its 2px
        # offset) of the Tab stops at its top edge is not cut there (measured in Chrome on every rendered page,
        # .claude/specs/frontend/build_6/progress.md: 2.6 to 4.4 px were above the window before).
        shell = re.sub(r"/\*.*?\*/", "", (ROOT / "frontend/src/styles/shell.css").read_text(encoding="utf-8"), flags=re.S)
        self.assertIn("main#main { scroll-margin-top: 0.5rem; }", shell)
        components = (ROOT / "frontend/src/styles/components.css").read_text(encoding="utf-8")
        self.assertIn("\n  :focus-visible { outline: 2px solid var(--focus-color); outline-offset: 2px; }", components)
        built = re.sub(r"\s+", " ", (ROOT / "static/app/app.css").read_text(encoding="utf-8"))
        self.assertIn("main#main { scroll-margin-top: 0.5rem; }", built)

    def test_the_brand_of_the_study_bar_gives_way_so_one_row_holds_brand_links_and_controls(self):
        # Ruling F23 item 3. Without this rule the brand keeps its full width and the controls stand alone on a
        # second row at 1440 and 1100 px. Chrome checks the row itself (frontend/checks/header.mjs, group A).
        components = (ROOT / "frontend/src/styles/components.css").read_text(encoding="utf-8")
        self.assertIn(".header-inner.study-bar > .brand { flex: 1 1 16rem; min-width: 0; }", components)
        self.assertRegex(components, r"\.study-bar \{[^}]*display: flex;[^}]*flex-wrap: wrap;")
        built = (ROOT / "static/app/app.css").read_text(encoding="utf-8")
        self.assertRegex(built, r"\.header-inner\.study-bar > \.brand \{\s*flex: 1 1 16rem;\s*min-width: 0;\s*\}")


if __name__ == "__main__":
    unittest.main()
