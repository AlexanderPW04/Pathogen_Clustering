"""Print rules of build step 5 (ruling F28 item 9; DESIGN.md section 4, "Print rules").

The page's print block in frontend/src/styles/components.css: an open dialog or menu and every browser chart
are left off paper (each chart prints as the server's picture beside it), a picture prints without the white
room the dark screen gives it, the current step of a publication review prints without its dark fill, a legacy
page's upload form prints only its note, a legacy chart stays with its heading and note, a table's heading row
repeats and never stands alone at the foot of a page, a cell's words stay whole while they fit, and on a very
narrow page a table with many columns still fits. Since ruling F29 item 3 a form that holds a table (the file
review, the proposed changes) prints its content without its buttons, file fields and button-only lines.
Whether real PDFs look right was checked in Chrome (page.pdf, A4 and Letter, light and dark;
.claude/specs/frontend/build_6/progress.md); this keeps the rules and checks that the built
stylesheet has them. Standard library only.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = (ROOT / "frontend" / "src" / "styles" / "components.css").read_text(encoding="utf-8")
BUILT = (ROOT / "static" / "app" / "app.css").read_text(encoding="utf-8")


def block(css, opening):
    """The text of the at-rule block that starts with `opening`, up to its closing brace."""
    start = css.index(opening) + len(opening)
    depth, index = 1, start
    while depth:
        depth += {"{": 1, "}": -1}.get(css[index], 0)
        index += 1
    return css[start:index - 1]


def without_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


class PrintRulesTest(unittest.TestCase):
    def setUp(self):
        self.print = without_comments(block(RULES, "@media print {"))
        self.narrow = without_comments(block(RULES, "@media print and (max-width: 30rem) {"))

    def test_open_dialogs_menus_and_browser_charts_do_not_print(self):
        hidden = re.search(r"\n\s*([^{}\n]*\[role=\"dialog\"\][^{}\n]*)\{ display: none !important; \}", self.print)
        self.assertIsNotNone(hidden)
        names = [name.strip() for name in hidden.group(1).split(",")]
        for name in ('.ichart', '[role="dialog"]', '[role="menu"]', ".shell-scrim", ".legacy-page a.download"):
            self.assertIn(name, names)
        # each chart prints as the server's picture (the static figure the script hides on screen)
        self.assertIn(".static-figure[hidden] { display: block !important; }", self.print)

    def test_pictures_print_without_their_white_room_and_no_dark_fill_prints(self):
        self.assertIn("figure img, .legacy-page section > img { padding: 0; }", self.print)
        self.assertIn(".steps3 li[aria-current] { background: #fff; border: 1px solid #000; color: #000; }", self.print)

    def test_a_legacy_form_prints_its_note_and_nothing_else(self):
        self.assertIn(".legacy-page form:has(> .note) { display: block !important; }", self.print)
        self.assertIn(".legacy-page form:has(> .note) > :not(.note) { display: none !important; }", self.print)
        self.assertIn(".legacy-page section > :has(+ img) { break-after: avoid; break-inside: avoid; }", self.print)
        # the shared rule still hides every other form, every button and every field
        self.assertRegex(self.print, r"\n\s*\.steps, [^{}\n]*, button, form \{ display: none !important; \}")
        legacy = (ROOT / "templates" / "wastewater.html").read_text(encoding="utf-8")
        self.assertRegex(legacy, r"(?s)<form method=\"post\" enctype=\"multipart/form-data\">(?:(?!</form>).)*"
                                 r"<p class=\"note\">Metadata joins on Sample_ID")

    def test_tables_repeat_their_heading_row_and_keep_words_whole(self):
        self.assertIn("thead { display: table-header-group; }", self.print)
        self.assertIn("thead { break-after: avoid; }", self.print)
        self.assertIn(".scroll td { overflow-wrap: break-word; }", self.print)
        # the later rule wins over the earlier one that lets a cell break anywhere
        self.assertLess(self.print.index(".scroll th, .scroll td { min-width: 0; overflow-wrap: anywhere; }"),
                        self.print.index(".scroll td { overflow-wrap: break-word; }"))

    def test_a_very_narrow_page_fits_a_table_with_many_columns(self):
        self.assertIn("th, td { padding-left: 0.15rem; padding-right: 0.15rem; }", self.narrow)
        self.assertIn("table { font-size: 7pt; }", self.narrow)
        self.assertIn(".scroll td { overflow-wrap: anywhere; }", self.narrow)
        # it comes after the print block, so it wins there
        self.assertLess(RULES.index("@media print {"), RULES.index("@media print and (max-width: 30rem) {"))

    def test_a_form_that_holds_a_table_prints_its_content(self):
        # Ruling F29 item 3: the file review and the proposed changes print; their buttons, file fields, the lines
        # that only name a button and the score bar do not; a chosen value prints black on white.
        self.assertIn("form:has(table) { display: block !important; }", self.print)
        hidden = re.search(r"\n\s*form:has\(table\) :is\(([^{}\n]*)\) \{ display: none !important; \}", self.print)
        self.assertIsNotNone(hidden)
        for name in ('label:has(input[type="file"])', ".help:has(> em):not(p)", ".review-status .help:has(> em)",
                     ".action-bar + .note", "#mapping-profile:not(:has(.notes))", ".score-meter"):
            self.assertIn(name, hidden.group(1))
        self.assertIn("form:has(table) :is(input, select, textarea) { accent-color: #000; background: #fff; "
                      "border-color: #000; color: #000; }", self.print)
        self.assertIn("form:has(table) fieldset { break-inside: avoid; }", self.print)
        self.assertIn(".score-components td { overflow-wrap: break-word; }", self.print)
        self.assertIn("form:has(table) .scroll th { overflow-wrap: anywhere; }", self.narrow)
        # an empty field prints empty, the chosen genetic code is not cut off, a publication's title keeps its facts
        self.assertIn("form:has(table) ::placeholder { color: transparent; }", self.print)
        self.assertIn("form:has(table) fieldset:has(select) { grid-column: 1 / -1; }", self.print)
        self.assertIn(".pub-title { break-after: avoid; }", self.print)
        # buttons still never print, and the rule comes after the one that hides every form
        self.assertLess(self.print.index("button, form { display: none !important; }"),
                        self.print.index("form:has(table) { display: block !important; }"))
        # the page's own structure decides: of all forms, only the review form and the proposals hold a table
        holding = []
        for path in sorted((ROOT / "templates").rglob("*.html")):
            for attributes, body in re.findall(r"(?s)<form\b([^>]*)>(.*?)</form>", path.read_text(encoding="utf-8")):
                if "<table" in body:
                    holding.append((path.name, re.search(r"url_for\('(\w+)'\)", attributes).group(1)))
        self.assertEqual(holding, [("_literature.html", "enrich_run"), ("index.html", "review_upload")])

    def test_the_built_stylesheet_has_the_rules(self):
        built = re.sub(r"\s+", " ", without_comments(BUILT))  # the build writes each declaration on a line of its own
        for rule in ('[role="dialog"]', ".legacy-page form:has(> .note) > :not(.note) { display: none !important; }",
                     "thead { break-after: avoid; }", "@media print and (max-width: 30rem) {",
                     "figure img, .legacy-page section > img { padding: 0; }",
                     "form:has(table) { display: block !important; }"):
            self.assertIn(rule, built)


if __name__ == "__main__":
    unittest.main()
