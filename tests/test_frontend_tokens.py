"""The page rules take their colours from the design tokens (increment 1b of .claude/specs/frontend/DESIGN.md).

frontend/src/styles/components.css names every colour through a token of tokens.css, so the dark set (and any
later light fix) changes one place. A few colours are literals on purpose (rulings F4, DESIGN 2.2 "Kept on
purpose"): they mirror colours Python draws with, or they are the print block's black on white. They are listed
in KEPT_LITERALS below, so a literal added later fails here until someone decides it belongs there.

Two more things are held here (repair of build step 1, part 2). LIGHT_VALUES records the light set value by value,
so a light value can only change on purpose, in tokens.css and here together: light mode did not change before
increment 4 (ruling F21), and that increment's changes are marked below. And only tokens.css may give a token a
value: a token set again in another
stylesheet would go around the literal check and around the contrast gate, which both read tokens.css.
Inside tokens.css only two blocks may do so, the light ":root" and the dark set (build step 2): the checks read
the first ":root" block, so a second one would go unseen.
Standard library only; no Node needed.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "frontend" / "src" / "styles"
TEMPLATES = ROOT / "templates"

# (text on the same line, literal, why it stays a literal)
KEPT_LITERALS = [
    (".synonymous", "#2a78d6", "consequence colour of genomics/figures.py CATEGORICAL (same in both themes)"),
    (".missense", "#eb6834", "consequence colour of genomics/figures.py CATEGORICAL"),
    (".other-coding", "#1baf7a", "consequence colour of genomics/figures.py CATEGORICAL"),
    (".overlap", "#6250d6", "consequence colour of genomics/figures.py CATEGORICAL"),
    (".noncoding", "#8a8985", "consequence colour of genomics/figures.py CATEGORICAL"),
    (".unverified", "#c9d1d9", "hatch of the unverified consequence (mirrors the figure)"),
    (".unverified", "#eef1f4", "hatch of the unverified consequence (mirrors the figure)"),
    ("body { background: #fff; color: #000; font-size: 10pt; }", "#fff", "print: black on white paper"),
    ("body { background: #fff; color: #000; font-size: 10pt; }", "#000", "print: black on white paper"),
    (".result-section { border-top: 1px solid #888;", "#888", "print: grey rule between sections on paper"),
    (".steps3 li[aria-current] { background: #fff;", "#fff", "print: the current step black on white (F28 item 9)"),
    (".steps3 li[aria-current] { background: #fff;", "#000", "print: the current step black on white (F28 item 9)"),
    ("form:has(table) :is(input, select, textarea) {", "#000", "print: a chosen value black on white (F29 item 3)"),
    ("form:has(table) :is(input, select, textarea) {", "#fff", "print: a chosen value black on white (F29 item 3)"),
]

# The light set of tokens.css, in the order written. The first 32 are the names the pages had before the overhaul
# (the former templates/_styles.html); the next were added in increments 1b to 3, each with the literal it
# replaced. Increment 4 ("type and shape") is the first step that changed light values, on purpose (ruling F21):
# each line it changed says "was". It also took out two tokens (--on-disabled #ffffff: a disabled button now has
# --ink-muted text; --surface-blocked #fbfbfc: a blocked proposal now stands on --surface-alt) and added
# --shadow-up, --focus-color, the type scale and --space-7. Build step 5 took out three that no rule used: --sprint4
# #0d6b75, --shadow (a pale shadow under sections) and --focus (a pale ring), ruling F28 item 12.
LIGHT_VALUES = {
    "--page": "#f4f6f8",
    "--surface": "#ffffff",
    "--surface-alt": "#f1f5f8",
    "--surface-sunken": "#e9eef3",
    "--border": "#d9e1e8",
    "--border-strong": "#b9c6d2",
    "--ink": "#1b2430",
    "--ink-muted": "#556270",
    "--heading": "#12293f",
    "--accent": "#0d6b75",
    "--accent-strong": "#0a5860",
    "--accent-soft": "#e3f1f2",
    "--individual": "#1f7a52",
    "--pooled": "#2d64a8",
    "--good-ink": "#12603c",
    "--good-bg": "#e5f3eb",
    "--warn-ink": "#7a4f00",
    "--warn-bg": "#fff5dc",
    "--warn-border": "#b08318",  # was #e3c372 (1.7:1 on white)
    "--error-bg": "#fdeceb",
    "--error-border": "#c94a46",
    "--error-ink": "#8a1f1c",
    "--neutral-bg": "#edf0f3",
    "--radius": "8px",  # was 10px
    "--radius-small": "4px",  # was 6px
    "--space-1": "0.25rem",
    "--space-2": "0.5rem",
    "--space-3": "0.75rem",
    "--space-4": "1rem",
    "--space-5": "1.5rem",
    "--space-6": "2rem",
    "--measure": "63ch",  # ruling F23 item 6: was 70ch; 63ch in IBM Plex is the line length 70ch gave in the system font
    # increment 1b: the literal each one replaced
    "--on-accent": "#ffffff",
    "--accent-soft-border": "#b8dbde",
    "--disabled-fill": "#e9eef3",  # was #a7b3be
    "--row-hover": "#f6f9fb",  # was #fafcfd
    "--score-moderate": "#2c7e88",  # was #3f8f99
    "--score-low": "#758594",  # was #93a4b3 (2.2:1 on the meter's track)
    "--figure-surface": "#ffffff",
    "--inverse-bg": "#12293f",
    "--inverse-ink": "#ffffff",
    "--inverse-track": "rgba(255, 255, 255, 0.35)",
    "--shadow-1": "0 1px 2px rgba(18, 41, 63, 0.08)",  # was 0 -2px 12px rgba(18, 41, 63, 0.08), now --shadow-up
    "--shadow-2": "0 4px 16px rgba(18, 41, 63, 0.16)",  # was 0 6px 24px rgba(0, 0, 0, 0.25)
    "--shadow-up": "0 -2px 12px rgba(18, 41, 63, 0.08)",  # new name; the value --shadow-1 had
    # increment 1c: three more names, so the dark set can differ
    "--control-border": "#7b8a99",  # was #b9c6d2 (1.7:1 on white)
    "--neutral-border": "#7b8a99",  # was #b9c6d2
    "--figure-ink": "#1b2430",
    # increment 1d: the menu's fill, the surface colour
    "--surface-raised": "#ffffff",
    # build step 2, increment 3: the dimmed layer behind the open Settings dialog (no page had one before)
    "--overlay-scrim": "rgba(15, 22, 29, 0.45)",
    # increment 4: the focus outline's colour (the pale ring of --focus is no longer used), then type
    "--focus-color": "#0d6b75",
    "--font-sans": '"IBM Plex Sans", "IBM Plex Sans Fallback", system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    "--font-mono": '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
    "--text-xs": "0.75rem",
    "--text-sm": "0.875rem",
    "--text-md": "1rem",
    "--text-lg": "1.125rem",
    "--text-xl": "1.25rem",
    "--text-2xl": "1.5rem",
    "--text-num": "1.75rem",
    "--line-xs": "1rem",
    "--line-sm": "1.25rem",
    "--line-md": "1.5rem",
    "--line-xl": "1.75rem",
    "--line-2xl": "2rem",
    "--line-num": "2.25rem",
    "--space-7": "3rem",
    # build step 3: the shared components (DESIGN.md 2.6): pressed primary button, field fill, disabled value
    "--accent-active": "#08474e",
    "--field-bg": "#ffffff",
    "--ink-disabled": "#7d8a97",
    # build step 4, increment 10: the interactive charts' own colours (DESIGN.md 2.2), the same values as LIGHT in
    # frontend/src/charts/theme.ts (charts.test.ts keeps the two equal). --chart-veil replaces --figure-veil
    # (rgba(255, 255, 255, 0.94), the same light value): the "nothing to show" message now lies on the chart paper of
    # the theme, which is no longer white in dark.
    "--chart-paper": "#ffffff",
    "--chart-ink": "#1b2430",
    "--chart-muted": "#556270",
    "--chart-grid": "#e6eaee",
    "--chart-zero": "#8a96a3",
    "--chart-hover-bg": "#ffffff",
    "--chart-hover-border": "#b9c6d2",
    "--chart-select": "#0d6b75",
    "--chart-select-fill": "rgba(13, 107, 117, 0.12)",
    "--chart-highlight": "#e34948",
    "--chart-unknown": "#8a8985",
    "--chart-excluded": "#c9c8c3",
    "--chart-band-1": "#e6eaee",
    "--chart-band-2": "#d3d2cd",
    "--chart-mean-band": "rgba(27, 36, 48, 0.1)",
    "--chart-veil": "rgba(255, 255, 255, 0.94)",
}

# The one place where a stylesheet other than tokens.css gives a token a value: (file, its line, why).
TOKENS_SET_ELSEWHERE = [
    ("components.css", ":root { --measure: 100ch; font-size: 12.5px; }", "print: prose may use more of the paper"),
]

# Every CSS named colour (CSS Color 4) and the system colours; "transparent", "currentColor" and "inherit" are not
# colours to replace.
NAMED_COLOURS = set("""
aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood
cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray
darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen
darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue
firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew
hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan
lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray
lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue
mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred
midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid
palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple
rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue
slateblue slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white
whitesmoke yellow yellowgreen
accentcolor accentcolortext activetext buttonborder buttonface buttontext canvas canvastext field fieldtext
graytext highlight highlighttext linktext mark marktext selecteditem selecteditemtext visitedtext
""".split())
# A declaration "property: value" that ends with ";" or "}" (selectors such as "a:hover {" do not).
DECLARATION = re.compile(r"(?<![\w-])([a-z-]+)\s*:\s*([^;{}]*)(?=[;}])")
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix)\([^)]*\)?"
                    r"|(?<![\w-])[A-Za-z]+(?![\w(-])")
VAR = re.compile(r"var\(\s*(--[\w-]+)\s*(,)?")


def without_comments(css):
    """The CSS with every comment blanked out, keeping line numbers and positions."""
    return re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group()), css, flags=re.S)


def colour_literals(css):
    """[(line number, line text, literal)] for every colour written as a literal in a declaration value."""
    css = without_comments(css)
    lines = css.split("\n")
    found = []
    for declaration in DECLARATION.finditer(css):
        if declaration.group(1).startswith("--"):
            continue  # a token definition, not a page rule
        for match in COLOUR.finditer(declaration.group(2)):
            literal = match.group()
            if literal[0] != "#" and "(" not in literal and literal.lower() not in NAMED_COLOURS:
                continue  # a keyword such as solid, none or transparent
            number = css.count("\n", 0, declaration.start(2) + match.start()) + 1
            found.append((number, lines[number - 1].strip(), literal))
    return found


def unexplained_literals(css):
    """Literals of `css` not on the kept list, and kept entries no longer found (so the list cannot go stale)."""
    used, unexplained = set(), []
    for number, line, literal in colour_literals(css):
        entry = next((e for e in KEPT_LITERALS if e[0] in line and e[1] == literal.lower()), None)
        if entry is None:
            unexplained.append(f"line {number}: {literal} in {line[:90]}")
        else:
            used.add(entry)
    stale = [f"kept entry not found: {e[0]} {e[1]}" for e in KEPT_LITERALS if e not in used]
    return unexplained + stale


def light_set():
    """[(token name, value), ...] in the order the first :root block of tokens.css (the light set) defines them."""
    tokens = without_comments((STYLES / "tokens.css").read_text(encoding="utf-8"))
    block = re.search(r":root\s*\{([^}]*)\}", tokens)
    return [(name, value.strip()) for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]*);", block.group(1))]


def light_tokens():
    """[token name, ...] of the light set, in the order written."""
    return [name for name, _ in light_set()]


class ColoursComeFromTokens(unittest.TestCase):
    def test_page_rules_hold_no_colour_literal_outside_the_kept_list(self):
        css = (STYLES / "components.css").read_text(encoding="utf-8")
        self.assertEqual(unexplained_literals(css), [],
                         "Use a token of tokens.css (or, for a colour Python fixes, add it to KEPT_LITERALS with "
                         "the reason).")
        # The rules of the header control (increment 1d) and the Tailwind set-up hold no colour literal at all.
        for name in ("shell.css", "app.css"):
            self.assertEqual(colour_literals((STYLES / name).read_text(encoding="utf-8")), [], name)

    def test_the_literal_check_finds_what_it_should(self):
        # The check itself, on fixed text: hex, functions and named colours in values; not selectors, comments,
        # token definitions or keywords.
        css = ("#working, a:hover { color: #FFF; border: 1px solid rgba(0, 0, 0, 0.2); }\n"
               "/* color: red */ .x { background: white; outline: none; fill: currentColor; }\n"
               ":root { --page: #f4f6f8; } .y { box-shadow: 0 1px hsl(0 0% 0%); color: transparent; }")
        self.assertEqual([(n, lit) for n, _, lit in colour_literals(css)],
                         [(1, "#FFF"), (1, "rgba(0, 0, 0, 0.2)"), (2, "white"), (3, "hsl(0 0% 0%)")])
        self.assertIn("line 2: white", " ".join(unexplained_literals(css)))

    def test_every_token_used_is_defined(self):
        defined = set(light_tokens())
        sources = {name: (STYLES / name).read_text(encoding="utf-8")
                   for name in ("components.css", "shell.css", "app.css")}
        for template in sorted(TEMPLATES.rglob("*.html")):  # style and SVG fill attributes
            sources[template.relative_to(ROOT).as_posix()] = template.read_text(encoding="utf-8")
        for source, text in sources.items():
            for name, fallback in VAR.findall(without_comments(text) if source.endswith(".css") else text):
                if fallback:
                    continue  # e.g. var(--jump-bar-height, 1rem): set by a script, with a value when it is not
                with self.subTest(source=source, token=name):
                    self.assertIn(name, defined)

    def test_the_light_set_defines_each_token_once(self):
        names = light_tokens()
        self.assertIn("--accent", names)
        self.assertEqual(sorted(n for n in set(names) if names.count(n) > 1), [])

    def test_the_light_set_is_the_recorded_one(self):
        # A light value changes only on purpose (ruling F21). The browser comparison of whole pages
        # (frontend/checks/snapshot.mjs) is run by hand; this holds the values in every test run.
        self.assertEqual(light_set(), list(LIGHT_VALUES.items()),
                         "A light value changed, or a token was added, removed or moved. If that is meant, "
                         "change LIGHT_VALUES with it and list the change in the report.")

    def test_tokens_css_sets_tokens_in_two_blocks_only(self):
        # light_set() above and the contrast gate (frontend/src/styles/contrast.ts) read the FIRST ":root" block.
        # A second one further down, for example ":root { --surface-alt: #f1f5f9; }" after the dark set, would
        # change a light value on every page while both went on reading the old one (hole C1 of
        # .claude/specs/frontend/build_2/verify_confirm.md). So tokens.css gives tokens a value in exactly two
        # blocks, the light ":root" and the dark set, each written once.
        tokens = without_comments((STYLES / "tokens.css").read_text(encoding="utf-8"))
        definition = re.compile(r"(?<![\w-])--[\w-]+\s*:")
        # Innermost blocks only: "selector { declarations }" with no block inside.
        setting = [" ".join(selector.split()) for selector, body in re.findall(r"([^{};]+)\{([^{}]*)\}", tokens)
                   if definition.search(body)]
        self.assertEqual(setting, [":root", ':root[data-theme="dark"]'],
                         "Give the token its value in the light set or in the dark set, not in a further block.")
        # And no definition stands anywhere else in the file (or twice in the dark set).
        dark = re.search(r':root\[data-theme="dark"\]\s*\{([^}]*)\}', tokens).group(1)
        dark_names = re.findall(r"(--[\w-]+)\s*:", dark)
        self.assertEqual(sorted(name for name in set(dark_names) if dark_names.count(name) > 1), [])
        self.assertEqual(len(definition.findall(tokens)), len(light_set()) + len(dark_names))

    def test_only_tokens_css_gives_a_token_a_value(self):
        # A token set again elsewhere (for example a dimmer dark --ink-muted at the end of components.css) would
        # be seen neither by the literal check above, which skips token definitions, nor by the contrast gate.
        defined = set(light_tokens())
        found = []
        for name in ("components.css", "shell.css", "app.css"):
            css = without_comments((STYLES / name).read_text(encoding="utf-8"))
            for line in css.split("\n"):
                found += [(name, line.strip()) for token in re.findall(r"(?<![\w-])(--[\w-]+)\s*:", line)
                          if token in defined]
        self.assertEqual(found, [(name, line) for name, line, _ in TOKENS_SET_ELSEWHERE],
                         "Give the token its value in tokens.css (light set or dark set), not here.")


if __name__ == "__main__":
    unittest.main()
