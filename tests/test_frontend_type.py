"""Type and shape (increment 4 of .claude/specs/frontend/DESIGN.md, sections 2.3 to 2.5).

The pages are set in IBM Plex Sans (identifiers in IBM Plex Mono). The font files are files of this application:
frontend/src/styles/fonts.css names six woff2 files of two development packages, the build copies them to
static/app/assets/ and the built stylesheet names them there, so no page asks another host for a font. A page
whose font files do not arrive is drawn in the system fonts the families list after the Plex names.

Every size in the page rules is a token of the type scale (rem, so text follows the reader's text size), the
weights are the two that have a file, keyboard focus is one outline, and sections have a border and no shadow.
What the pages then look like is checked in a real browser (frontend/checks/). Standard library and Flask's test
client only; no Node needed.
"""

import re
import unittest
from pathlib import Path

import app as web

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "frontend" / "src" / "styles"
BUILT = ROOT / "static" / "app"
# (family, weight, subset): what the design uses and nothing more. "latin-ext" holds further accented letters;
# a browser fetches a file only when the page shows one of its characters (unicode-range).
FACES = [
    ("IBM Plex Sans", "400", "latin"), ("IBM Plex Sans", "400", "latin-ext"),
    ("IBM Plex Sans", "600", "latin"), ("IBM Plex Sans", "600", "latin-ext"),
    ("IBM Plex Mono", "400", "latin"), ("IBM Plex Mono", "400", "latin-ext"),
]
BUILT_FONT = re.compile(r"^/static/app/assets/(ibm-plex-(?:sans|mono)-(?:latin|latin-ext)-(?:400|600)-normal)-[\w-]{8}\.woff2$")
ALL_FONTS_AT_MOST = 120_000  # bytes; the six files are 107,272
# Sizes that are not a token of the scale, and why: (text of the rule, value).
SIZES_OFF_THE_SCALE = [
    ("body {", "16px"),  # the root of the page's text; the sizes of the scale are rem and do not depend on it
    ("code {", "0.88em"),  # relative to the text the identifier stands in
]


def without_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def source(name):
    return without_comments((STYLES / name).read_text(encoding="utf-8"))


def light_tokens():
    block = re.search(r":root\s*\{([^}]*)\}", source("tokens.css")).group(1)
    return dict((name, value.strip()) for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block))


def declared(css, prop):
    """Every value the property is given in `css`, in order."""
    return [value.strip() for value in re.findall(r"(?<![\w-])" + re.escape(prop) + r"\s*:\s*([^;}]+)", css)]


class FontFilesTest(unittest.TestCase):
    def faces(self, css):
        found = []
        for body in re.findall(r"@font-face\s*\{([^}]*)\}", css):
            found.append({prop: value.strip() for prop, value in re.findall(r"([\w-]+)\s*:\s*([^;]+);", body)})
        return found

    def test_the_source_declares_the_six_faces_the_design_uses(self):
        # Since the F23 follow-up fonts.css also declares two fallback faces without a file (next test); the six
        # faces with a file are the same as before.
        faces = [face for face in self.faces(source("fonts.css")) if face["src"].startswith("url(")]
        self.assertEqual(len(faces), len(FACES))
        for face, (family, weight, subset) in zip(faces, FACES):
            with self.subTest(family=family, weight=weight, subset=subset):
                self.assertEqual(face["font-family"], f'"{family}"')
                self.assertEqual(face["font-weight"], weight)
                self.assertEqual(face["font-style"], "normal")
                self.assertEqual(face["font-display"], "swap")  # text shows at once in the next font of the family
                slug = family.lower().replace(" ", "-")
                self.assertEqual(face["src"], f'url("@fontsource/{slug}/files/{slug}-{subset}-{weight}-normal.woff2") '
                                              'format("woff2")')
                self.assertTrue(face["unicode-range"].startswith("U+0000-00FF" if subset == "latin" else "U+0100-02BA"))
        # The two packages are development packages at exact versions; the lock file holds their checksums.
        package = (ROOT / "frontend" / "package.json").read_text(encoding="utf-8")
        self.assertIn('"@fontsource/ibm-plex-sans": "5.3.1"', package)
        self.assertIn('"@fontsource/ibm-plex-mono": "5.3.2"', package)
        self.assertLess(package.index('"devDependencies"'), package.index("@fontsource/ibm-plex-mono"))

    def test_the_fallback_face_is_a_local_font_drawn_at_the_width_of_plex(self):
        # Ruling F23 item 7: until the Plex files arrive, text is drawn in Arial (a font of the visitor's system,
        # named with local(): no file, no address) at about Plex's width and with Plex's line metrics, so no
        # header changes its height when Plex arrives (measured in Chrome with the font files held back).
        fallback = [face for face in self.faces(source("fonts.css")) if not face["src"].startswith("url(")]
        self.assertEqual([(face["font-family"], face["font-weight"], face["src"], face["size-adjust"]) for face in fallback],
                         [('"IBM Plex Sans Fallback"', "400", 'local("Arial")', "101.2%"),
                          ('"IBM Plex Sans Fallback"', "600", 'local("Arial Bold")', "96.8%")])
        for face in fallback:
            self.assertEqual((face["ascent-override"], face["descent-override"], face["line-gap-override"]), ("102.5%", "27.5%", "0%"))
            self.assertNotIn("url(", " ".join(face.values()))
        # It stands right after Plex in the family, before the system fonts.
        self.assertTrue(light_tokens()["--font-sans"].startswith('"IBM Plex Sans", "IBM Plex Sans Fallback", '))

    def test_the_built_stylesheet_names_font_files_of_this_application_only(self):
        built = (BUILT / "app.css").read_text(encoding="utf-8")
        faces = [face for face in self.faces(built) if not face["src"].startswith("local(")]
        self.assertEqual(len(self.faces(built)) - len(faces), 2)  # the two fallback faces: no file, no address
        self.assertEqual([(f["font-family"].strip('"'), f["font-weight"]) for f in faces], [(a, b) for a, b, _ in FACES])
        addresses = re.findall(r"url\(\s*[\"']?([^\"')]+)", built)
        self.assertEqual(len(addresses), len(FACES))  # the font files are the only addresses in the stylesheet
        names = []
        for address, face, (family, weight, subset) in zip(addresses, faces, FACES):
            with self.subTest(address=address):
                self.assertIn(address, face["src"])
                self.assertEqual(face["font-display"], "swap")
                match = BUILT_FONT.match(address)  # a path on this server: no scheme, no host
                self.assertIsNotNone(match)
                self.assertEqual(match.group(1), f"{family.lower().replace(' ', '-')}-{subset}-{weight}-normal")
                data = (ROOT / address.lstrip("/")).read_bytes()
                self.assertEqual(data[:4], b"wOF2")
                names.append(address.rsplit("/", 1)[1])
        self.assertEqual(sorted(path.name for path in (BUILT / "assets").iterdir()), sorted(names))  # and no other file
        self.assertNotIn("@import", built)
        self.assertIsNone(re.search(r"(?:https?:)?//[\w.-]+\.\w+/", without_comments(built)))  # no other host at all
        total = sum((BUILT / "assets" / name).stat().st_size for name in names)
        self.assertLessEqual(total, ALL_FONTS_AT_MOST)

    def test_the_application_serves_each_font_file(self):
        client = web.app.test_client()
        for path in sorted((BUILT / "assets").iterdir()):
            with self.subTest(file=path.name):
                response = client.get(f"/static/app/assets/{path.name}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_data(), path.read_bytes())
                response.close()

    def test_the_licence_of_the_fonts_goes_with_them(self):
        # IBM Plex is under the SIL Open Font License 1.1, which asks that its text goes wherever the files go.
        # frontend/public/licenses/ holds the two texts as the packages bring them; the build copies them.
        for name in ("IBM-Plex-Sans-OFL.txt", "IBM-Plex-Mono-OFL.txt"):
            with self.subTest(file=name):
                kept = (ROOT / "frontend" / "public" / "licenses" / name).read_bytes().replace(b"\r\n", b"\n")
                shipped = (BUILT / "licenses" / name).read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(shipped, kept)
                self.assertRegex(shipped.decode("utf-8"), r"^Copyright 20\d\d IBM Corp\. All rights reserved\.")
                self.assertIn(b"SIL OPEN FONT LICENSE Version 1.1", shipped)

    def test_no_stylesheet_source_names_another_host(self):
        # The build leaves out an "@import" that does not come first and only prints a warning, so the built file
        # alone does not show that a source asked another host for a stylesheet or a font. Every source: it
        # imports Tailwind's two files and files of its own folder, and the only addresses are the six font
        # files of the two packages.
        imported, addresses = [], []
        for path in sorted(STYLES.glob("*.css")):
            css = without_comments(path.read_text(encoding="utf-8"))
            with self.subTest(file=path.name):
                self.assertIsNone(re.search(r"(?:https?:)?//[\w-]", css))  # no scheme and no host anywhere
            imported += re.findall(r"@import\s+([^;]+);", css)
            addresses += re.findall(r"url\(\s*[\"']?([^\"')]+)", css)
        self.assertEqual(len(imported), 6)  # Tailwind's theme and utilities; fonts, tokens, components, shell
        for line in imported:
            with self.subTest(imported=line):
                self.assertRegex(line, r'^"(?:tailwindcss/(?:theme|utilities)\.css|\./[\w-]+\.css)"(?: |$)')
                self.assertNotIn("url(", line)
        self.assertEqual(len(addresses), len(FACES))
        for address in addresses:
            with self.subTest(address=address):
                self.assertRegex(address, r"^@fontsource/ibm-plex-(?:sans|mono)/files/[\w-]+\.woff2$")

    def test_no_template_asks_for_a_font(self):
        # The stylesheet alone names the fonts; a template has no font link, preload or address of a font host.
        for template in sorted((ROOT / "templates").rglob("*.html")):
            text = template.read_text(encoding="utf-8")
            with self.subTest(template=template.name):
                self.assertIsNone(re.search(r"woff|fonts\.g|rel=\"preload\"|@font-face", text))


class TypeScaleTest(unittest.TestCase):
    def test_the_sizes_of_the_scale_are_rem_and_text_md_is_1rem(self):
        tokens = light_tokens()
        self.assertEqual(tokens["--text-md"], "1rem")  # the page's body size: 16 px unless the reader chose another
        sizes = [tokens[name] for name in ("--text-xs", "--text-sm", "--text-md", "--text-lg", "--text-xl",
                                           "--text-2xl", "--text-num")]
        self.assertEqual(sizes, ["0.75rem", "0.875rem", "1rem", "1.125rem", "1.25rem", "1.5rem", "1.75rem"])
        self.assertEqual(sorted(name for name in tokens if name.startswith("--text-")),
                         sorted(["--text-xs", "--text-sm", "--text-md", "--text-lg", "--text-xl", "--text-2xl", "--text-num"]))
        for name, value in tokens.items():
            if name.startswith(("--text-", "--line-")):
                self.assertRegex(value, r"^\d+(\.\d+)?rem$", name)  # follows the reader's text size; never px
        # The smallest text on a screen is 12 px at the usual text size.
        self.assertEqual(min(float(tokens[name][:-3]) for name in tokens if name.startswith("--text-")), 0.75)
        # A line is never shorter than its text: each --line-* is at least the size it goes with.
        for size, line in (("xs", "xs"), ("sm", "sm"), ("md", "md"), ("lg", "md"), ("xl", "xl"), ("2xl", "2xl"), ("num", "num")):
            self.assertGreaterEqual(float(tokens[f"--line-{line}"][:-3]), float(tokens[f"--text-{size}"][:-3]) * 1.2)

    def test_the_families_name_the_plex_fonts_first_and_system_fonts_after(self):
        tokens = light_tokens()
        self.assertEqual(tokens["--font-sans"], '"IBM Plex Sans", "IBM Plex Sans Fallback", system-ui, -apple-system, "Segoe UI", Roboto, '
                                                '"Helvetica Neue", Arial, sans-serif')
        self.assertEqual(tokens["--font-mono"], '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace')
        rules = source("components.css")
        self.assertEqual(declared(rules, "font-family"), ["var(--font-sans)", "var(--font-mono)"])
        self.assertRegex(rules, r"\n\s*body \{[^}]*font-family: var\(--font-sans\);")
        self.assertRegex(rules, r"\n\s*code \{[^}]*font-family: var\(--font-mono\);[^}]*font-weight: 400;")
        self.assertEqual(declared(source("shell.css"), "font-family"), [])
        # The shorthand gives form controls the page's font; none sets a family or a size of its own. The button
        # a file field draws itself ("Choose Files") is a part of its own that does not inherit: it is told too,
        # before its weight (the shorthand would set the weight back). It was drawn in Arial.
        self.assertEqual(declared(rules + source("shell.css"), "font"), ["inherit", "inherit"])
        self.assertIn("\n  input, button, select, textarea { font: inherit; }", rules)
        self.assertRegex(rules, r'\n\s*input\[type="file"\]::file-selector-button \{[^}]*font: inherit; font-weight: 600;')
        built = (BUILT / "app.css").read_text(encoding="utf-8")
        self.assertRegex(built, r'input\[type="file"\]::file-selector-button \{[^}]*font: inherit;\s*font-weight: 600;')

    def test_the_page_rules_take_every_size_from_the_scale(self):
        rules = source("components.css")
        screen, paper = rules[:rules.index("@media print")], rules[rules.index("@media print"):]
        off_the_scale = [value for value in declared(screen, "font-size") if not re.fullmatch(r"var\(--text-[\w]+\)", value)]
        self.assertEqual(off_the_scale, [value for _, value in SIZES_OFF_THE_SCALE])
        for rule, value in SIZES_OFF_THE_SCALE:
            self.assertRegex(screen, r"\n\s*" + re.escape(rule) + r"[^}]*font-size: " + re.escape(value) + ";")
        for value in declared(screen, "font-size"):
            if value.startswith("var("):
                self.assertIn(value[4:-1], light_tokens())
        # Paper has sizes of its own, in points, and its own root size (7pt: tables on a very narrow page, build
        # step 5, ruling F28 item 9).
        self.assertEqual(sorted(set(declared(paper, "font-size"))),
                         ["10pt", "11pt", "12.5px", "14pt", "7pt", "8pt", "inherit", "var(--text-2xl)"])
        self.assertEqual(declared(source("shell.css"), "font-size"), [])

    def test_only_the_two_weights_that_have_a_font_file_are_asked_for(self):
        # A weight of 700 would be drawn with the 600 file, and a browser may thicken it by itself.
        for name in ("components.css", "shell.css"):
            with self.subTest(file=name):
                self.assertEqual(sorted(set(declared(source(name), "font-weight")) - {"400", "600", "normal"}), [])
        rules = source("components.css")
        self.assertIn("b, strong { font-weight: 600; }", rules)  # the browser's own "bold" is 700
        self.assertRegex(rules, r"\n\s*h1, h2, h3, h4 \{[^}]*font-weight: 600;")
        self.assertNotIn("letter-spacing: -", rules)

    def test_every_heading_level_a_page_can_hold_has_a_size_and_a_weight_of_the_scale(self):
        # A heading the rules do not name keeps the browser's own size and its 700 (an h5 was 13.28px, thickened
        # by the browser). The deepest heading the templates write is h5: a table's title under an h4, written
        # as <h{{ level }}> by the macro show_table of index.html.
        rules = source("components.css")
        # Every template, the legacy pages included (they use the shared stylesheet since build step 3, increment 14).
        templates = "".join(path.read_text(encoding="utf-8") for path in sorted((ROOT / "templates").rglob("*.html")))
        written = set(re.findall(r"<h([1-6])[\s>]", templates))
        written |= set(re.findall(r"show_table\([^)]*level=([1-6])\)", templates))  # the levels asked of <h{{ level }}>
        self.assertIn("<h{{ level }}>", templates)
        self.assertEqual(max(written), "5")
        for level in sorted(written):
            with self.subTest(heading=f"h{level}"):
                rule = re.search(r"\n\s*h" + level + r" \{([^}]*)\}", rules)
                self.assertIsNotNone(rule)  # a rule of its own that gives the size
                self.assertRegex(rule.group(1), r"font-size: var\(--text-\w+\);")
                self.assertRegex(rule.group(1), r"line-height: var\(--line-\w+\);")
        self.assertRegex(rules, r"\n\s*h5 \{[^}]*font-weight: 600;")  # h1 to h4 share the weight in one rule (above)

    def test_numbers_line_up_in_tables_and_tiles(self):
        rules = source("components.css")
        for selector in ("table", ".sv-value", ".metric-value", ".score-value", ".summary-grid p.stat"):
            with self.subTest(selector=selector):
                self.assertRegex(rules, r"\n\s*" + re.escape(selector) + r" \{[^}]*font-variant-numeric: tabular-nums;")


class ShapeAndFocusTest(unittest.TestCase):
    def test_keyboard_focus_is_one_outline_for_every_element(self):
        rules = source("components.css")
        self.assertIn("\n  :focus-visible { outline: 2px solid var(--focus-color); outline-offset: 2px; }", rules)
        self.assertIn("input:focus-visible, select:focus-visible, textarea:focus-visible { outline-offset: 1px; }", rules)
        # The calendar button inside a date field is a Tab stop that :focus-visible does not reach (measured in
        # Chrome by frontend/checks/focus_seen.mjs); the field shows the same outline for it.
        self.assertIn('\n  input[type="date"]:focus-within { outline: 2px solid var(--focus-color); outline-offset: 1px; }', rules)
        shell = source("shell.css")
        # No rule takes the outline away, except from two things the script sends the focus to (they are not
        # controls): the result of a publication review and the page's main content.
        self.assertEqual(re.findall(r"([^{}\n]+)\{[^{}]*outline: (?:none|0)\b", rules + shell),
                         ["  .conclusion:focus ", "main:focus-visible "])
        # Every outline is 2px solid in the focus colour; the one other colour is for a fill the focus colour does
        # not show on (the chosen mode's accent fill). Since increment 10 a chart area is the chart paper of the
        # theme, on which the focus colour holds (contrast.ts: --focus-color on --chart-paper), so it needs no
        # colour of its own any more (before: --figure-ink on the white chart area in dark).
        self.assertEqual(sorted(set(declared(rules + shell, "outline"))), ["2px solid var(--focus-color)", "none"])
        self.assertEqual(sorted(set(declared(rules + shell, "outline-color"))), ["var(--on-accent)"])
        self.assertEqual(declared(shell, "outline"), ["none"])  # the header's controls and dialog use the page's outline
        self.assertEqual(light_tokens()["--focus-color"], light_tokens()["--accent"])
        # The former indicators are used by no rule: a pale ring drawn as a shadow, and a shadow under sections.
        for name in ("components.css", "shell.css", "app.css"):
            for gone in ("var(--focus)", "var(--shadow)"):
                self.assertNotIn(gone, source(name), name)

    def test_the_focus_is_kept_above_a_bar_that_sticks_to_the_bottom_of_the_window(self):
        # The action bar of the review and publication pages sticks to the bottom of the window. A Tab stop that
        # the browser brought into view at the window's lower edge was under that bar (WCAG 2.2, 2.4.11).
        # scroll-padding-bottom keeps that part of the window free on the pages that have such a bar, with the
        # selectors of the rule that makes the bar stick; where the bar does not stick, nothing is kept free.
        # frontend/checks/focus_seen.mjs walks every page with the Tab key in Chrome; this keeps the rules.
        rules = source("components.css")
        sticks = ".action-bar.sticky, .action-bar:not(.top-actions)"
        self.assertIn(f"\n  {sticks} {{ bottom: 0.6rem; margin-top: var(--space-4); position: sticky; z-index: 5; }}", rules)
        self.assertIn(f"\n  html:has({sticks}) {{ scroll-padding-bottom: 12rem; }}", rules)
        narrow = rules[rules.index("@media screen and (max-width: 640px) {"):]
        narrow = narrow[:narrow.index("\n  }")]
        self.assertIn(f"{sticks} {{ position: static; box-shadow: none; }}", narrow)
        self.assertIn(f"html:has({sticks}) {{ scroll-padding-bottom: 0; }}", narrow)
        self.assertEqual(declared(rules + source("shell.css"), "scroll-padding-bottom"), ["12rem", "0"])
        built = (BUILT / "app.css").read_text(encoding="utf-8")
        self.assertEqual(built.count("scroll-padding-bottom: 12rem;"), 1)
        self.assertEqual(built.count("scroll-padding-bottom: 0;"), 1)

    def test_sections_have_a_border_and_no_shadow(self):
        rules = source("components.css")
        section = re.search(r"\n\s*section, \.card, \.panel \{([^}]*)\}", rules).group(1)
        self.assertIn("border: 1px solid var(--border);", section)
        self.assertIn("border-radius: var(--radius);", section)
        self.assertNotIn("box-shadow", section)
        # A shadow is left to what lies above the page (menus, the dialog, the busy banner, an open list) and to
        # the two bars that stay in view while the page scrolls.
        shadows = set(declared(rules + source("shell.css"), "box-shadow"))
        self.assertEqual(sorted(shadows), ["none", "var(--shadow-1)", "var(--shadow-2)", "var(--shadow-up)"])

    def test_corners_come_from_the_two_radius_tokens(self):
        tokens = light_tokens()
        self.assertEqual((tokens["--radius"], tokens["--radius-small"]), ("8px", "4px"))
        radii = set(declared(source("components.css") + source("shell.css"), "border-radius"))
        # Besides the tokens: pills and circles, square corners, and the 2 to 3 px of small colour swatches and bars.
        self.assertEqual(sorted(radii), ["0", "2px", "3px", "50%", "999px", "var(--radius)", "var(--radius-small)"])

    def test_a_disabled_button_is_grey_on_grey_with_readable_text(self):
        rules = source("components.css")
        self.assertIn("button:disabled, button:disabled:hover { background: var(--disabled-fill); "
                      "border-color: var(--border-strong); color: var(--ink-muted); cursor: not-allowed; }", rules)
        self.assertEqual(light_tokens()["--disabled-fill"], light_tokens()["--surface-sunken"])

    def test_a_wide_table_in_an_opened_disclosure_does_not_widen_the_form(self):
        # A form is a grid, and a child of a grid is at least as wide as the widest thing inside it unless told
        # otherwise. An opened file preview on the review page made the whole page scroll sideways (150 px at a
        # 900 px window before this increment, 180 px with the wider letters of the new font).
        # frontend/checks/opened_disclosures.mjs measures it in Chrome; this only keeps the rule in place.
        rules = source("components.css")
        self.assertIn("form { display: grid;", rules)
        self.assertIn("form > * { min-width: 0; }", rules)
        self.assertIn(".scroll { overflow-x: auto;", rules)
        built = (BUILT / "app.css").read_text(encoding="utf-8")
        self.assertRegex(built, r"form > \*\s*\{\s*min-width: 0;\s*\}")


if __name__ == "__main__":
    unittest.main()
