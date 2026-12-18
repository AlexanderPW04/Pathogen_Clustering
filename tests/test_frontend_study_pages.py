"""The saved-study pages, sign-in and the legacy pages after the frontend's build step 3 (increments 12 and 14).

Increment 12 restyles the saved-study pages and sign-in through the stylesheet; its only template edits are the
class "danger" on the three buttons that discard or archive (ruling F18). Increment 14 gives the three legacy pages
(/environmental, /wastewater, /wastewater-data) the shared stylesheet, scripts and header in place of their own
style blocks (ruling F14). So:
- the sign-in error has a rule in the stylesheet source (rulings F13, F17 item 9);
- exactly the three destructive buttons carry "danger", and the stylesheet draws that kind;
- the legacy pages, with and without a result, load the shared files with the page's nonce, have the shared header
  with the skip link and main#main, keep their own link back and title, and have no style block of their own;
- the classes left for the account work still to come (ruling F17 item 6) have rules and are named in
  frontend/README.md.
What a viewer, an uploader and an owner see, the sign-out click and sign-in in dark are checked in Chrome by
frontend/checks/study_roles.mjs.
"""

import io
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_frontend_build_fresh import stylesheet_source  # noqa: E402

import app as web  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
COMPONENTS = ROOT / "frontend" / "src" / "styles" / "components.css"


def rules():
    """The page rules without their comments."""
    return re.sub(r"/\*.*?\*/", "", COMPONENTS.read_text(encoding="utf-8"), flags=re.S)


def declarations(css, selector):
    """The declarations of every rule whose selector list names `selector` exactly."""
    found = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if selector in [part.strip() for part in selectors.split(",")]:
            found.append(body)
    return " ".join(found)


class SignInErrorStyleTest(unittest.TestCase):
    def test_the_class_of_the_sign_in_error_has_a_rule_in_the_attention_colours(self):
        login = (TEMPLATES / "studies" / "login.html").read_text(encoding="utf-8")
        tags = re.findall(r'<p class="([^"]+)" role="alert">', login)
        self.assertEqual(tags, ["problem"])  # the error sentence of the sign-in page
        css = rules()
        selector = "p." + tags[0]
        body = declarations(css, selector)
        self.assertIn("background: var(--error-bg);", body)
        self.assertIn("color: var(--error-ink);", body)
        self.assertIn("border-color: var(--error-border);", body)
        self.assertRegex(declarations(css, selector), r"border-width: 1px 1px 1px 4px;")  # the notice's rule on the left


class DangerElements(HTMLParser):
    """(tag, words) of every element whose class list holds "danger"."""

    def __init__(self):
        super().__init__()
        self.found, self.open = [], None

    def handle_starttag(self, tag, attrs):
        if self.open is None and "danger" in (dict(attrs).get("class") or "").split():
            self.open = [tag, ""]

    def handle_data(self, data):
        if self.open is not None:
            self.open[1] += data

    def handle_endtag(self, tag):
        if self.open is not None and tag == self.open[0]:
            self.found.append((tag, self.open[1].strip()))
            self.open = None


class DangerButtonTest(unittest.TestCase):
    # Ruling F18: a kind of button for the three actions that discard or archive; no new confirmation step.
    EXPECTED = {"studies/batch.html": "Discard",
                "studies/history.html": "Archive study (read-only)",
                "studies/settings.html": "Label as simulated records (cannot be undone)"}

    def test_exactly_the_three_destructive_buttons_carry_the_class(self):
        # Every element of any kind whose class list holds "danger", whatever the order of its attributes.
        found = {}
        for template in sorted(TEMPLATES.rglob("*.html")):
            parser = DangerElements()
            parser.feed(template.read_text(encoding="utf-8"))
            if parser.found:
                found[template.relative_to(TEMPLATES).as_posix()] = parser.found
        self.assertEqual(found, {name: [("button", words)] for name, words in self.EXPECTED.items()})
        # Each stays a secondary button (its size and form unchanged); "danger" only gives it the attention colours.
        for name, words in self.EXPECTED.items():
            self.assertIn(f'class="secondary', (TEMPLATES / name).read_text(encoding="utf-8").split(words)[0][-60:])

    def test_the_stylesheet_draws_the_kind_after_the_secondary_button(self):
        css = rules()
        self.assertIn("border-color: var(--error-border);", declarations(css, "button.danger"))
        self.assertIn("color: var(--error-ink);", declarations(css, "button.danger"))
        self.assertIn("background: var(--error-bg);", declarations(css, "button.danger:hover"))
        # The same weight as "button.secondary", so it must come later to win.
        self.assertLess(css.index("button.secondary, a.button-link {"), css.index("button.danger {"))


class LegacyPagesTest(unittest.TestCase):
    def pages(self):
        client = web.app.test_client()
        pooled = (ROOT / "examples" / "integrated" / "synthetic_pooled_snvs.csv").read_bytes()
        return {"environmental": client.get("/environmental"),
                "environmental result": client.post("/environmental", data={"run_example": "yes"}),
                "wastewater data": client.get("/wastewater-data"),
                "wastewater": client.get("/wastewater"),
                "wastewater result": client.post("/wastewater", content_type="multipart/form-data",
                                                 data={"snv_file": (io.BytesIO(pooled), "synthetic_pooled_snvs.csv")})}

    def test_the_legacy_pages_use_the_shared_files_header_and_main(self):
        for name, response in self.pages().items():
            with self.subTest(page=name):
                self.assertEqual(response.status_code, 200)
                page = response.get_data(as_text=True)
                nonce = response.headers["Content-Security-Policy"].split("'nonce-")[1].split("'")[0]
                self.assertNotIn("<style", page)  # the page's own style block is gone
                self.assertNotIn(" style=", page)
                self.assertEqual(page.count('<link rel="stylesheet" href="/static/app/app.css">'), 1)
                scripts = re.findall(r"<script\b[^>]*>", page)
                self.assertEqual(scripts, [f'<script nonce="{nonce}" src="/static/app/theme-init.js">',
                                           f'<script nonce="{nonce}" type="module" async src="/static/app/app.js">'])
                self.assertEqual(page.count('<header class="page app-header">'), 1)
                self.assertEqual(page.count('<a class="skip-link no-print" href="#main">Skip to content</a>'), 1)
                self.assertEqual(page.count('<main id="main" class="legacy-page" tabindex="-1">'), 1)
                self.assertEqual(page.count('data-island="shell-controls"'), 1)
                # Their own link back and their own title stay at the top of their content.
                main = page.split('<main id="main" class="legacy-page" tabindex="-1">')[1]
                self.assertTrue(main.lstrip().startswith('<p><a href="/">← Individual-genome cluster analysis</a></p>'))
                self.assertRegex(main, r"^\s*<p>.*?</p>\s*<h1>[^<]+</h1>")

    def test_a_result_keeps_its_image_tables_and_download(self):
        pages = self.pages()
        environmental = pages["environmental result"].get_data(as_text=True)
        self.assertIn('<img alt="Feature counts by sample, samples over collection dates, and available measurement '
                      'trends by date and location" src="data:image/png;base64,', environmental)
        self.assertIn('class="download" href="/environmental/download/', environmental)
        wastewater = pages["wastewater result"].get_data(as_text=True)
        self.assertIn('class="download" href="/wastewater/download/', wastewater)
        self.assertGreaterEqual(wastewater.count("<table>"), 3)

    def test_every_class_the_legacy_pages_write_has_a_rule(self):
        css = rules()
        for selector in (".legacy-page .synthetic", ".legacy-page .metrics", ".legacy-page .metrics p",
                         ".legacy-page .button-form", ".legacy-page a.download", ".legacy-page section > img"):
            with self.subTest(selector=selector):
                self.assertTrue(declarations(css, selector).strip())
        # The chart image stands on the white figure surface, with the stronger edge in dark.
        self.assertIn("background: var(--figure-surface);", declarations(css, ".legacy-page section > img"))
        self.assertIn(':root[data-theme="dark"] .legacy-page section > img { border-color: var(--border-strong); }',
                      stylesheet_source())


class PlacesForTheAccountWorkTest(unittest.TestCase):
    # Ruling F17 item 6: later builds add markup only.
    def test_each_place_has_a_rule_and_a_line_in_the_frontend_readme(self):
        css = rules()
        readme = (ROOT / "frontend" / "README.md").read_text(encoding="utf-8")
        for name in ("keep-analysis", "study-sources", "settings-section"):
            with self.subTest(place=name):
                self.assertTrue(re.search(r"(^|\n)\s*\." + name + r"[ >{]", css))
                self.assertIn(f"`.{name}`", readme)


if __name__ == "__main__":
    unittest.main()
