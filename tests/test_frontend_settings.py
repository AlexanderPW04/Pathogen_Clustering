"""The Settings dialog (frontend overhaul, build step 2, increment 3), seen from the server.

The dialog is drawn by static/app/app.js inside the header's empty element; the server writes none of it. These
tests pin what the server and the built files must keep true:

- no server page and no template holds a word of the dialog, and no page has a Settings button of its own;
- the one thing the server tells the dialog, whether saved studies are switched on, is the word "yes" or "no" in
  one data attribute, whatever the value behind it;
- the sign-in page has no place for the controls, no settings and exactly one script;
- the built script holds the planned settings word for word and has no means for the things a planned setting
  must never do (a request, a second storage key, a repeating timer, a notification, a reload);
- the dialog stays inside the header's element (which print leaves out and the page's "busy" script leaves
  alone) and nothing of it is animated.

What a click or a key does to a planned setting (nothing) is tested where the dialog runs:
frontend/src/shell/SettingsDialog.test.tsx and, in Chrome, frontend/checks/settings_dialog.mjs.
"""

import io
import os
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

import flask
from markupsafe import Markup, escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_studies import StudyCase  # noqa: E402

import app as web  # noqa: E402
import study_views  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
SOURCE = ROOT / "frontend" / "src"
EXAMPLES = ROOT / "examples" / "integrated"
BUILT_SCRIPT = ROOT / "static" / "app" / "app.js"
# The dialog's own sentences (frontend/src/shell/SettingsDialog.tsx), besides the planned list.
DIALOG_SENTENCES = ["Appearance works now. The settings marked Planned do nothing yet.",
                    "System follows your device's light or dark setting.",
                    "Saved in this browser only. Other browsers and devices keep their own choice."]
STUDIES_SENTENCE = "A saved study's owner can add an optional Nextstrain link in Study settings."


def without_comments(source):
    """A TypeScript or CSS source without its comments (none of these files has "//" inside a string)."""
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)


def planned_list():
    """frontend/src/shell/planned.ts as {"titles": [...], "names": [...], "purposes": [...], "extra": [...]}."""
    code = without_comments((SOURCE / "shell" / "planned.ts").read_text(encoding="utf-8"))

    def strings(key):
        found = re.findall(key + r""":\s*(?:'([^'\n]*)'|"([^"\n]*)")""", code)
        return [single or double for single, double in found]

    return {"titles": strings("title"), "names": strings("name"), "purposes": strings("purpose"),
            "extra": strings("withSavedStudies")}


def dialog_texts():
    planned = planned_list()
    return planned["titles"] + planned["names"] + planned["purposes"] + planned["extra"] + DIALOG_SENTENCES


class Elements(HTMLParser):
    """Every start tag of a page as (tag, {attribute: value}), and the text directly inside each .shell-mount."""

    def __init__(self):
        super().__init__()
        self.tags = []
        self.inside_mount = 0
        self.mount_content = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.tags.append((tag, attributes))
        if self.inside_mount:
            self.inside_mount += 1
            self.mount_content.append(tag)
        elif "shell-mount" in (attributes.get("class") or "").split():
            self.inside_mount = 1

    def handle_endtag(self, tag):
        if self.inside_mount:
            self.inside_mount -= 1

    def handle_data(self, data):
        if self.inside_mount and data.strip():
            self.mount_content.append(data)


def elements(page):
    parser = Elements()
    parser.feed(page)
    return parser


def mounts(page):
    return [attributes for tag, attributes in elements(page).tags if "data-island" in attributes]


def header_alone(**variables):
    """templates/_header.html rendered on its own, for a visitor who is not signed in."""
    with web.app.test_request_context("/"):
        return flask.render_template("_header.html", **variables)


class ServerPagesHoldNothingOfTheDialogTest(StudyCase):
    """Six real pages with saved studies switched on: upload, review, sign-in, my studies, a study, its settings."""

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

    def test_the_planned_list_is_read_whole(self):
        # The checks below are only as good as this reading of planned.ts: four groups, twelve settings.
        planned = planned_list()
        self.assertEqual(planned["titles"], ["Display defaults", "Reports and exports", "Updates and notifications",
                                             "External analysis"])
        self.assertEqual(len(planned["names"]), 12)
        self.assertEqual(len(planned["purposes"]), 12)
        self.assertEqual(planned["names"][0], "Default study or landing view")
        self.assertEqual(planned["purposes"][7], "Add your organization's name to downloaded reports.")
        self.assertEqual(planned["extra"], [STUDIES_SENTENCE])
        self.assertEqual(len(set(dialog_texts())), 4 + 12 + 12 + 1 + 3)

    def test_no_page_holds_a_word_of_the_dialog(self):
        for name, page in self.pages().items():
            with self.subTest(page=name):
                for text in dialog_texts():
                    self.assertNotIn(text, page)
                    self.assertNotIn(str(escape(text)), page)  # nor with its apostrophe written as &#39;
                parsed = elements(page)
                # No dialog, no dimmed layer and no word "Planned" written by the server.
                self.assertEqual([tag for tag, attributes in parsed.tags
                                  if attributes.get("role") in ("dialog", "alertdialog")], [])
                self.assertEqual([tag for tag, _ in parsed.tags if tag == "dialog"], [])
                for word in ("shell-dialog", "shell-scrim", "shell-segments", "Planned", "Saved in this browser"):
                    self.assertNotIn(word, page)
                # No Settings button or link of the server's own in the header: the script draws the one there is.
                # (The link "Study settings" of a saved study is another thing and stands outside the header.)
                header = page[page.index("<header"):page.index("</header>")]
                self.assertNotIn("Settings", header)
                self.assertNotIn("settings", header)
                # The place of the controls is empty: nothing stands inside it until the script runs.
                self.assertEqual(parsed.mount_content, [])

    def test_no_template_holds_a_word_of_the_dialog(self):
        for template in sorted(TEMPLATES.rglob("*.html")):
            text = template.read_text(encoding="utf-8")
            with self.subTest(template=template.relative_to(TEMPLATES).as_posix()):
                for words in dialog_texts():
                    self.assertNotIn(words, text)
                self.assertNotIn("Saved in this browser", text)
                self.assertIsNone(re.search(r"\bPlanned\b", re.sub(r"\{#.*?#\}", "", text, flags=re.S)))
                # The one attribute is written in one template, once.
                self.assertEqual(text.count("data-studies-enabled"), 2 if template.name == "_header.html" else 0)
        # (Twice in _header.html: once in its comment, once on the element.)
        header = re.sub(r"\{#.*?#\}", "", (TEMPLATES / "_header.html").read_text(encoding="utf-8"), flags=re.S)
        self.assertEqual(header.count("data-studies-enabled"), 1)

    def test_every_page_with_the_place_says_that_saved_studies_are_on(self):
        for name, page in self.pages().items():
            with self.subTest(page=name):
                if name == "sign-in":
                    self.assertEqual(mounts(page), [])
                    continue
                self.assertEqual(mounts(page), [{"class": "shell-mount no-print", "data-island": "shell-controls",
                                                 "data-studies-enabled": "yes"}])

    def test_the_sign_in_page_has_no_place_no_settings_and_exactly_one_script(self):
        page = self.pages()["sign-in"]
        scripts = [attributes for tag, attributes in elements(page).tags if tag == "script"]
        self.assertEqual(len(scripts), 1)
        self.assertEqual(scripts[0].get("src"), "/static/app/theme-init.js")
        self.assertEqual(page.count("<script"), 1)
        for word in ("shell-mount", "data-island", "data-studies-enabled", "app.js", "Settings", "settings",
                     "Appearance", "Planned", 'role="dialog"', "shell-dialog"):
            self.assertNotIn(word, page)
        # The template asks the shared header for no place and empties the layout's script block.
        login = (TEMPLATES / "studies" / "login.html").read_text(encoding="utf-8")
        self.assertIn("{% set header_kind = 'sign_in' %}", login)
        self.assertIn("{% block app_bundle %}{% endblock %}", login)


class WithoutSavedStudiesTest(unittest.TestCase):
    def test_a_page_of_a_server_without_saved_studies_says_no(self):
        # STUDIES_ENABLED=false is how a server is run without saved studies (studies/config.py).
        before = dict(study_views.STATE)
        with patch.dict(os.environ, {"STUDIES_ENABLED": "false"}):
            study_views.STATE.update(db=None, store=None, settings=None)
            try:
                page = web.app.test_client().get("/").get_data(as_text=True)
            finally:
                study_views.STATE.update(before)
        self.assertEqual(mounts(page), [{"class": "shell-mount no-print", "data-island": "shell-controls",
                                         "data-studies-enabled": "no"}])
        self.assertEqual(elements(page).mount_content, [])
        self.assertNotIn(STUDIES_SENTENCE, page)


class ThePlaceSaysOnlyYesOrNoTest(unittest.TestCase):
    """The attribute data-studies-enabled of the header's element: two possible values, never the value behind it."""

    HOSTILE = '"><script>alert(1)</script><img src=x onerror=alert(2)> \' onmouseover=alert(3) x="'

    def test_the_two_values(self):
        cases = [(True, "yes"), (False, "no"), (None, "no"), (0, "no"), ("", "no"), ([], "no"), (1, "yes"),
                 ("no", "yes"),  # any text counts as "on", and none is ever written out
                 (self.HOSTILE, "yes"), (Markup(self.HOSTILE), "yes"), ({"x": self.HOSTILE}, "yes")]
        for kind, wide in (("one_off", False), ("one_off", True), ("studies", False), ("study", True)):
            for value, written in cases:
                with self.subTest(header_kind=kind, value=value):
                    page = header_alone(header_kind=kind, wide=wide, step=1, studies_enabled=value)
                    self.assertEqual(mounts(page), [{"class": "shell-mount no-print", "data-island": "shell-controls",
                                                     "data-studies-enabled": written}])
                    self.assertEqual(re.findall(r'data-studies-enabled="([^"]*)"', page), [written])
                    self.assertEqual(page.count("data-studies-enabled"), 1)
                    # Nothing of the value reaches the page, as markup or as escaped text.
                    for piece in ("alert", "onerror", "onmouseover", "<script", "&lt;script", "<img"):
                        self.assertNotIn(piece, page)
                    self.assertEqual(elements(page).mount_content, [])
        # The sign-in header has no place, so no attribute, whatever the value.
        for value in (True, False, self.HOSTILE):
            self.assertNotIn("data-studies-enabled", header_alone(header_kind="sign_in", studies_enabled=value))

    def test_the_template_writes_it_as_escaped_text_from_a_variable_every_page_has(self):
        header = (TEMPLATES / "_header.html").read_text(encoding="utf-8")
        self.assertIn("""data-studies-enabled="{{ 'yes' if studies_enabled else 'no' }}">""", header)
        self.assertNotIn("|safe", header)
        self.assertNotIn("autoescape", header)
        self.assertTrue(web.app.select_jinja_autoescape("_header.html"))  # escaping is on for this template
        # studies_enabled is given to every template by the application itself, not by single views.
        with web.app.test_request_context("/"):
            given = {}
            for processor in web.app.template_context_processors[None]:
                given.update(processor())
        self.assertIn("studies_enabled", given)
        self.assertIsInstance(given["studies_enabled"], bool)

    def test_the_script_reads_only_the_word_yes(self):
        main = without_comments((SOURCE / "main.ts").read_text(encoding="utf-8"))
        self.assertIn("shellMount.getAttribute('data-studies-enabled') === 'yes'", main)
        self.assertEqual(main.count("data-studies-enabled"), 1)
        # No other file of the source reads the page for it, and none reads another data attribute for settings.
        for path in sorted(SOURCE.rglob("*.ts*")):
            if path.name.endswith((".test.ts", ".test.tsx")) or path.name == "main.ts":
                continue
            self.assertNotIn("data-studies-enabled", path.read_text(encoding="utf-8"), path.name)


class BuiltScriptAndSourcesTest(unittest.TestCase):
    def test_the_built_script_holds_the_dialog_word_for_word(self):
        built = BUILT_SCRIPT.read_text(encoding="utf-8")
        for text in dialog_texts():
            self.assertEqual(built.count(text), 1, text)  # each once: one list, no second copy of a row
        self.assertIn("Settings", built)
        # "Planned" twice: the word on a row (written once, in PlannedRow.tsx) and the dialog's opening sentence.
        self.assertEqual(len(re.findall(r"\bPlanned\b", built)), 2)

    def test_the_built_script_has_no_save_button_and_no_means_to_do_what_a_planned_setting_must_not(self):
        built = BUILT_SCRIPT.read_text(encoding="utf-8")
        # No Save, Apply or Submit word in any text of the script ("Saved in this browser" is another word).
        for word in ("Save", "Apply", "Submit"):
            self.assertEqual(re.findall(r"[`'\"]%s\b[^`'\"]*[`'\"]" % word, built), [], word)
        self.assertIsNone(re.search(r"\bSave\b", built))
        # No repeating timer or automatic refresh, no notification, no worker, no reload, no second store. (One
        # storage key and no request at all: tests/test_frontend_appearance.py, BuiltApplicationScriptTest.)
        for forbidden in ("setInterval(", "Notification", "serviceWorker", "PushManager", "requestPermission",
                          "location.reload", "location.assign", "indexedDB", "mailto:",
                          "createElement(`img`)", 'createElement("img")', "createElement('img')"):
            self.assertNotIn(forbidden, built, forbidden)
        self.assertEqual(built.count(".setItem("), 1)

    def test_a_planned_row_is_text_without_a_handler(self):
        row = without_comments((SOURCE / "shell" / "PlannedRow.tsx").read_text(encoding="utf-8"))
        self.assertIsNone(re.search(r"\bon[A-Z]\w*\s*=", row))  # onClick=, onKeyDown=, ...
        self.assertIsNone(re.search(r"<(button|input|select|textarea|a|form|label)\b", row))
        self.assertNotIn("tabIndex", row)
        self.assertEqual(re.findall(r"\buse[A-Z]\w*", row), ["useId", "useId", "useId"])  # the import and two ids
        self.assertEqual(row.count(">Planned<"), 1)
        self.assertIn('aria-disabled="true"', row)
        # The dialog shows every planned setting through that one component, and has no button besides its own
        # close button, the Settings button and the three Appearance segments.
        dialog = without_comments((SOURCE / "shell" / "SettingsDialog.tsx").read_text(encoding="utf-8"))
        self.assertEqual(dialog.count("<PlannedRow "), 1)
        self.assertEqual(re.findall(r"<Button\b[^>]*>([^<]*)<", dialog), ["Settings"])
        self.assertEqual(re.findall(r"\bon[A-Z]\w*\s*=", dialog), ["onValueChange="])  # the Appearance choice
        self.assertIsNone(re.search(r"<(button|input|select|textarea|a|form)\b", dialog))

    def test_the_dialog_stays_inside_the_headers_element_and_nothing_is_animated(self):
        # No portal: the dialog is drawn inside .shell-mount, which carries "no-print" (so paper never shows an
        # open dialog) and whose buttons the page's "busy" script leaves alone (tests/test_frontend_header.py).
        dialog = without_comments((SOURCE / "components" / "ui" / "dialog.tsx").read_text(encoding="utf-8"))
        self.assertNotIn("Portal", dialog)
        self.assertIn('aria-label="Close"', dialog)  # the close control is an icon with a name (rulings F18)
        self.assertIn("<X size={16} aria-hidden=\"true\" />", dialog)
        self.assertNotIn("×", dialog)
        # Nothing of the dialog moves or fades (DESIGN.md 2.4), in the stylesheet or through a utility class.
        shell = without_comments((SOURCE / "styles" / "shell.css").read_text(encoding="utf-8"))
        for word in ("animation", "transition", "@keyframes"):
            self.assertNotIn(word, shell)
        for path in sorted(SOURCE.rglob("*.tsx")):
            if not path.name.endswith(".test.tsx"):
                code = without_comments(path.read_text(encoding="utf-8"))
                self.assertIsNone(re.search(r"tw:[\w\[\]=:-]*(animate|transition|duration|fade)", code), path.name)
        # On a narrow window the box is a sheet that fills the window; on a very narrow one the segments stack.
        self.assertRegex(shell, r"@media screen and \(max-width: 640px\) \{\s*\.shell-dialog \{[^}]*height: auto;"
                                r"[^}]*max-height: none;[^}]*width: auto;[^}]*\}\s*\}")
        self.assertRegex(shell, r"@media screen and \(max-width: 420px\) \{\s*\.shell-segments \{ flex-direction: column; \}\s*\}")
        # The dialog's colours are tokens: no colour is written in shell.css itself.
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", shell), [])
        for rule in (r"\.shell-scrim \{ background: var\(--overlay-scrim\);", r"\.shell-dialog \{ background: var\(--surface-raised\);"):
            self.assertRegex(shell, rule)

    def test_the_dialog_body_scrolls_and_the_controls_have_the_edge_of_every_secondary_control(self):
        # Until the repair after the confirmation of build step 2 only Chrome pinned these (checks/settings_dialog.mjs
        # groups B, C and D; checks/appearance_control.mjs). The box keeps its title row in view and its body
        # scrolls when the box is taller than the window (ruling F23 item 5).
        shell = without_comments((SOURCE / "styles" / "shell.css").read_text(encoding="utf-8"))
        box = re.search(r"\.shell-dialog \{([^}]*)\}", shell).group(1)
        for declaration in ("display: flex;", "flex-direction: column;", "max-height: 85vh;", "overflow: hidden;"):
            self.assertIn(declaration, box)
        self.assertIn(".shell-dialog-body { flex: 1 1 auto; min-height: 0; overflow-y: auto; }", shell)
        # Ruling F23 item 4: the header buttons, the close button and the Appearance segments have the edge of
        # every secondary control (--control-border); the menu box and the dialog box are surfaces and keep theirs.
        button = without_comments((SOURCE / "components" / "ui" / "button.tsx").read_text(encoding="utf-8"))
        self.assertRegex(button, r"secondary: '[^']*tw:border-control-border ")
        self.assertIn("defaultVariants: { variant: 'secondary',", button)
        segments = without_comments((SOURCE / "components" / "ui" / "radio-group.tsx").read_text(encoding="utf-8"))
        self.assertIn(" tw:border-control-border ", segments)
        for name in ("shell/AppearanceMenu.tsx", "shell/SettingsDialog.tsx", "components/ui/dialog.tsx", "components/ui/radio-group.tsx"):
            code = without_comments((SOURCE / name).read_text(encoding="utf-8"))
            self.assertNotIn("variant=", code, name)  # every <Button> there is the secondary one
            self.assertEqual(re.findall(r"tw:border-(?!control-border\b|solid\b|accent\b)[\w-]+", code), [], name)
        built = (ROOT / "static" / "app" / "app.css").read_text(encoding="utf-8")
        self.assertRegex(built, r"\.tw\\:border-control-border \{\s*border-color: var\(--control-border\);\s*\}")

    def test_the_chosen_appearance_segment_is_marked_in_forced_colours(self):
        # Repair after the step 5 checks (C-S1): forced colours drop the accent fill, the only mark of the chosen
        # segment, so it gets a thicker edge (no colour: system colours are not allowed, test_frontend_tokens), in the
        # source and in the built stylesheet.
        rule = (r'@media \(forced-colors: active\) \{\s*\.shell-segments \[role="radio"\]\[data-state="checked"\] '
                r'\{\s*border-width: 3px !important;\s*\}')
        shell = without_comments((SOURCE / "styles" / "shell.css").read_text(encoding="utf-8"))
        self.assertRegex(shell, rule)
        built = (ROOT / "static" / "app" / "app.css").read_text(encoding="utf-8")
        self.assertRegex(built, rule)


if __name__ == "__main__":
    unittest.main()
