"""The committed build in static/app/ matches the frontend source it was built from (no Node needed).

frontend/build/source-hash.mjs writes static/app/build-manifest.txt after "vite build": one SHA-256 over the
frontend source files and the "tw:" classes of templates/ ("source ...") and one per built file
("<sha256>  <file>"). These tests compute the same
values with the standard library. Text files are read with every CRLF taken as LF (a Windows checkout may turn
LF into CRLF); binary files (fonts, images) are compared byte for byte. When a test fails, rebuild:
    cd frontend && npm ci && npm run build
and keep static/app/ together with the source change.

The third test checks the Tailwind classes used in templates: every class with the "tw:" prefix must exist in the
built app.css (Tailwind only writes the classes it finds), and arbitrary values ("tw:w-[13px]") and the dark
variant ("tw:dark:...") are refused (design rulings F16 R1; dark mode comes from the tokens, not from utilities).

StylesheetSourceTest checks the stylesheet moved out of templates/_styles.html (increment 1a) and the rules of the
shared header and its control added after it (shell.css, increments 1d and 2), and stylesheet_source() gives other
tests the CSS text to pin.
"""

import hashlib
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
BUILT = ROOT / "static" / "app"
MANIFEST = BUILT / "build-manifest.txt"
TEMPLATES = ROOT / "templates"
STYLES = FRONTEND / "src" / "styles"
NOSCRIPT_OVERRIDE = ".upload-fields [hidden] { display: none !important; }"
# The same lists as in frontend/build/source-hash.mjs.
SKIPPED_SOURCES = {"node_modules", "dist", "coverage", "checks", "README.md"}
BINARY = {".woff2", ".woff", ".ttf", ".otf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico"}
TW_CLASS = re.compile(r"(?<![A-Za-z0-9_:-])tw:[^ \t\n\r\f\v\"'<>{}]+")  # the same pattern as in source-hash.mjs
REBUILD = "Rebuild with: cd frontend && npm ci && npm run build (and keep static/app/ with the source change)."


def files_under(folder, skip=()):
    """Every file under folder as a "/" path relative to it, sorted; `skip` names top-level entries."""
    found = []
    for directory, subfolders, files in os.walk(folder):
        top = Path(directory) == folder
        subfolders[:] = [name for name in subfolders if not (top and name in skip)]
        for name in files:
            if (top and name in skip) or name.endswith(".tsbuildinfo"):
                continue
            found.append((Path(directory) / name).relative_to(folder).as_posix())
    return sorted(found)


def content_of(path):
    data = path.read_bytes()
    return data if path.suffix.lower() in BINARY else data.replace(b"\r\n", b"\n")


def template_tw_classes():
    """Every "tw:" class word in templates/ (Tailwind scans the whole folder; see @source in src/styles/app.css)."""
    found = set()
    for name in files_under(TEMPLATES):
        found |= tw_classes((TEMPLATES / name).read_text(encoding="utf-8"))
    return found


def source_hash(classes=None):
    """Hash of the frontend source files and of the "tw:" classes of templates/ (default: the current ones). Only
    the classes count, not the rest of the template text: other template edits never need a rebuild."""
    digest = hashlib.sha256()
    for name in files_under(FRONTEND, SKIPPED_SOURCES):
        digest.update(name.encode("utf-8") + b"\0" + content_of(FRONTEND / name) + b"\0")
    classes = template_tw_classes() if classes is None else classes
    digest.update(b"templates tw: classes\0" + "\n".join(sorted(classes)).encode("utf-8") + b"\0")
    return digest.hexdigest()


def read_manifest(manifest=MANIFEST):
    """(recorded source hash, {built file: recorded hash})"""
    if not manifest.is_file():  # a test failure with the fix, not a FileNotFoundError
        raise AssertionError(f"static/app/{manifest.name} is missing. " + REBUILD)
    source, built = None, {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if line.startswith("source "):
            source = line.split()[1]
        elif line and not line.startswith("#"):
            value, name = line.split("  ", 1)
            built[name] = value
    return source, built


def stylesheet_source():
    """The site's stylesheet as written: tokens.css, components.css, then app.css (which ends with the one unlayered
    rule). Tests that pin CSS text read this, not the built static/app/app.css; the tests below tie the built
    file to this source. Line endings are read as "\\n". shell.css (the shared header and its control,
    increments 1d and 2) is not part of it: the tests of its rules read that file themselves, and the tests below
    tie it to the built file on its own."""
    names = ("tokens.css", "components.css", "app.css")
    return "\n".join((STYLES / name).read_text(encoding="utf-8") for name in names)


def outside_blocks(css, position):
    """True when `position` in the built CSS is outside every {...} block (strings in the CSS hold no braces)."""
    return css[:position].count("{") == css[:position].count("}")


def tw_classes(text):
    """Every "tw:" class word in a template's text (inside class attributes or Jinja strings alike)."""
    return set(TW_CLASS.findall(text))


def css_selector(class_name):
    """The class as it appears in CSS: every character other than a letter, digit, "-" or "_" escaped."""
    return "." + re.sub(r"([^A-Za-z0-9_-])", r"\\\1", class_name)


def class_problems(class_name, css):
    if "[" in class_name or "]" in class_name:
        return "arbitrary values are not allowed; add a token or a component rule instead"
    if "dark" in class_name.split(":")[1:-1]:
        return "the dark variant is not allowed; dark mode comes from the tokens"
    if css_selector(class_name) not in css:
        return "not in static/app/app.css; " + REBUILD
    return None


class FrontendBuildIsFresh(unittest.TestCase):
    def test_the_build_was_made_from_the_current_frontend_source(self):
        recorded, _ = read_manifest()
        self.assertEqual(recorded, source_hash(),
                         "static/app/ was built from other frontend source than the one in frontend/. " + REBUILD)

    def test_every_built_file_is_listed_and_unchanged(self):
        _, recorded = read_manifest()
        present = [name for name in files_under(BUILT) if name != MANIFEST.name]
        self.assertEqual(sorted(recorded), present,
                         "static/app/ holds other files than the build listed in build-manifest.txt. " + REBUILD)
        for name in present:
            with self.subTest(file=name):
                self.assertEqual(recorded[name], hashlib.sha256(content_of(BUILT / name)).hexdigest(),
                                 f"static/app/{name} differs from what the build wrote. " + REBUILD)

    def test_tailwind_classes_in_templates_exist_and_follow_the_rules(self):
        css = (BUILT / "app.css").read_text(encoding="utf-8")
        for template in sorted(TEMPLATES.rglob("*.html")):
            for class_name in sorted(tw_classes(template.read_text(encoding="utf-8"))):
                with self.subTest(template=template.relative_to(ROOT).as_posix(), class_name=class_name):
                    self.assertIsNone(class_problems(class_name, css))

    def test_the_class_check_finds_and_refuses_what_it_should(self):
        # Templates use no "tw:" class yet, so the check above has nothing to look at; this proves it would work.
        text = '<p class="note tw:flex tw:md:grid tw:w-[13px] tw:dark:bg-red-500">{{ "tw:p-0.5" if x }}</p>'
        self.assertEqual(tw_classes(text), {"tw:flex", "tw:md:grid", "tw:w-[13px]", "tw:dark:bg-red-500",
                                            "tw:p-0.5"})
        css = r".tw\:flex{display:flex}.tw\:md\:grid{display:grid}.tw\:p-0\.5{padding:.125rem}"
        self.assertIsNone(class_problems("tw:flex", css))
        self.assertIsNone(class_problems("tw:md:grid", css))
        self.assertIsNone(class_problems("tw:p-0.5", css))
        self.assertIn("arbitrary", class_problems("tw:w-[13px]", css))
        self.assertIn("dark", class_problems("tw:dark:bg-red-500", css))
        self.assertIn("not in static/app/app.css", class_problems("tw:grid", css))

    def test_the_source_hash_covers_the_tailwind_classes_of_templates(self):
        # Tailwind writes the classes it finds in templates/, so a class removed from a template must make the
        # committed app.css stale (an added class is also caught by the class check above).
        self.assertEqual(source_hash(), source_hash(template_tw_classes()))
        self.assertNotEqual(source_hash(set()), source_hash({"tw:flex"}))

    def test_a_missing_manifest_fails_with_the_rebuild_message(self):
        with self.assertRaisesRegex(AssertionError, "Rebuild with"):
            read_manifest(BUILT / "no-such-manifest.txt")


class StylesheetSourceTest(unittest.TestCase):
    """Increment 1a: the rules of templates/_styles.html live in frontend/src/styles/ and are served as one file."""

    def test_the_noscript_override_rule_stays_outside_every_layer(self):
        # For "!important" a layered rule beats an unlayered one. Inside a layer this rule would beat the noscript
        # rule of _upload.html, and with JavaScript off the upload fields would stay hidden.
        upload = (TEMPLATES / "_upload.html").read_text(encoding="utf-8")
        self.assertIn("<noscript><style>.upload-fields [hidden], .mode-hint[hidden] { display: block !important; }",
                      upload)
        for layered in ("tokens.css", "components.css", "shell.css"):  # imported into the layers base and components
            text = (STYLES / layered).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"\.upload-fields \[hidden\]\s*\{", layered)
        app = (STYLES / "app.css").read_text(encoding="utf-8")
        self.assertEqual(app.count(NOSCRIPT_OVERRIDE), 1)
        self.assertIsNone(re.search(r"@layer[^;{]*\{", app), "app.css must not open a layer block")
        self.assertGreater(app.index(NOSCRIPT_OVERRIDE), max(app.rindex("@import"), app.rindex("@layer"),
                                                             app.rindex("@theme"), app.rindex("@custom-variant")))
        built = (BUILT / "app.css").read_text(encoding="utf-8")
        self.assertEqual(built.count(".upload-fields [hidden]"), 1)
        rule = re.search(r"\.upload-fields \[hidden\]\s*\{\s*display:\s*none\s*!important;?\s*\}", built)
        self.assertIsNotNone(rule)
        self.assertTrue(outside_blocks(built, rule.start()), "the built rule is inside a block")

    def test_the_build_keeps_the_rules_as_written(self):
        # vite.config.ts turns off Tailwind's optimizer and Vite's CSS minifier: both rewrote rules, e.g.
        # "background: transparent" -> "background: 0 0" (a different background-position) and "max-width: 640px"
        # -> "width<=640px" (which browsers before Chrome 104 / Safari 16.4 ignore).
        built = (BUILT / "app.css").read_text(encoding="utf-8")
        components = built[re.search(r"@layer components\s*\{", built).start():]
        self.assertNotIn("background:0 0", re.sub(r"\s", "", built))
        self.assertIsNone(re.search(r"\(\s*width\s*[<>]", components))
        source = (STYLES / "components.css").read_text(encoding="utf-8") + (STYLES / "shell.css").read_text(encoding="utf-8")
        for condition in sorted(set(re.findall(r"@media ([^{]+?)\s*\{", source))):
            self.assertIn("@media " + condition, components)
        # Tailwind's optimizer alone (minifier still off) also rewrites: rgba() colours into 8-digit hex, and the
        # layer-order statement into "@layer theme;". These three checks fail when only the optimizer is back on.
        written = stylesheet_source()
        eight_digit_hex = r"#[0-9a-fA-F]{8}\b"
        self.assertEqual(sorted(set(re.findall(eight_digit_hex, built))),
                         sorted(set(re.findall(eight_digit_hex, written))))
        colours = sorted(set(re.findall(r"rgba\([^)]*\)", written)))
        self.assertTrue(colours)
        for colour in colours:
            self.assertIn(colour, built)
        self.assertIn("@layer theme, base, components, utilities;", built)

    def test_the_built_stylesheet_holds_the_moved_rules(self):
        built = (BUILT / "app.css").read_text(encoding="utf-8")
        base = re.search(r"@layer base\s*\{", built).start()
        components = re.search(r"@layer components\s*\{", built).start()
        self.assertLess(base, components)
        tokens = (STYLES / "tokens.css").read_text(encoding="utf-8")
        names = re.findall(r"(--[\w-]+):", tokens)
        self.assertIn("--accent", names)
        for name in names:
            self.assertIn(name + ":", built[base:components], name)
        rules = re.sub(r"/\*.*?\*/", "", (STYLES / "components.css").read_text(encoding="utf-8"), flags=re.S)
        for class_name in sorted(set(re.findall(r"\.[A-Za-z][\w-]*", rules))):
            self.assertIn(class_name, built[components:], class_name)
        # The rules of the shared header and its control (increments 1d and 2) follow the page rules in the same
        # layer, so they win over a page rule of the same weight.
        shell = re.sub(r"/\*.*?\*/", "", (STYLES / "shell.css").read_text(encoding="utf-8"), flags=re.S)
        for class_name in sorted(set(re.findall(r"\.[A-Za-z][\w-]*", shell))):
            self.assertIn(class_name, built[components:], class_name)
        self.assertGreater(built.index(".shell-mount {"), built.rindex("@media print"))  # after the last page rules
        # No media block is lost or added by the build, layer by layer: base holds tokens.css (one block: the
        # screen-only dark set), components holds components.css and then shell.css. (Before increment 1d this
        # was one count over the whole file; the meaning is the same.)
        self.assertEqual(built[base:components].count("@media"), tokens.count("@media"))
        self.assertEqual(built[components:].count("@media"), rules.count("@media") + shell.count("@media"))
        # Before the base layer stand the utility classes Tailwind writes for the header control. Their only
        # media block: hover styles are for devices that can hover.
        self.assertEqual(set(re.findall(r"@media ([^{]+?)\s*\{", built[:base])), {"(hover: hover)"})

    def test_utility_classes_name_the_site_tokens_and_tailwind_brings_no_colour_of_its_own(self):
        # Increment 1d (app.css, "@theme inline"): bg-surface means var(--surface), so a utility follows the
        # theme like every page rule. Tailwind's own palette (red-500 ...) is switched off.
        app = (STYLES / "app.css").read_text(encoding="utf-8")
        self.assertIn("--color-*: initial;", app)
        built = (BUILT / "app.css").read_text(encoding="utf-8")
        utilities = built[re.search(r"@layer utilities\s*\{", built).start():re.search(r"@layer base\s*\{", built).start()]
        self.assertIn("background-color: var(--surface-raised);", utilities)
        before_tokens = built[:re.search(r"@layer base\s*\{", built).start()]
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|color-mix)\(", before_tokens), [])

    def test_the_shared_partial_links_the_built_files_only(self):
        partial = (TEMPLATES / "_styles.html").read_text(encoding="utf-8")
        self.assertEqual(partial.count("<link "), 2)
        self.assertIn("""<link rel="stylesheet" href="{{ url_for('static', filename='app/app.css') }}">""", partial)
        self.assertIn('<link rel="icon" type="image/svg+xml" '
                      """href="{{ url_for('static', filename='app/favicon.svg') }}">""", partial)
        self.assertNotIn("<style", partial)
        # One script, a built file too: the appearance init script (tests/test_frontend_appearance.py).
        self.assertEqual(re.findall(r"<script\b[^>]*>", partial),
                         ["""<script nonce="{{ csp_nonce }}" src="{{ url_for('static', filename='app/theme-init.js') }}">"""])
        self.assertTrue((BUILT / "theme-init.js").is_file())
        self.assertTrue((BUILT / "favicon.svg").is_file())
        for page in ("index.html", "studies/_layout.html", "environmental.html", "wastewater.html"):
            self.assertEqual((TEMPLATES / page).read_text(encoding="utf-8").count('{% include "_styles.html" %}'), 1,
                             page)


if __name__ == "__main__":
    unittest.main()
