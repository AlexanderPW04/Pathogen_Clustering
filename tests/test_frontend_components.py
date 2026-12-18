"""Repairs of the shared component rules after the checks of the frontend's build step 3.

Four things the independent checks measured in Chrome (notes: .claude/specs/frontend/build_4/progress.md, "Repair"):
- the notice rule ".unavailable" also drew its 4px left rule and margins on a badge with the same word;
- a fieldset stretched to its row's height stretched its fields with it (a 132px tall text field in the upload
  page's advanced settings);
- a radio or checkbox written before its words inside a label's <span> stood 4px above the middle of the words;
- after Tab, the browser scrolls a focused element's box into view, not its outline, so up to 5px of the outline
  lay below the window.
The measurements are Chrome's (scratch probes); these tests keep the rules that fixed them.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_frontend_study_pages import declarations, rules  # noqa: E402


class SharedComponentRepairsTest(unittest.TestCase):
    def setUp(self):
        self.css = rules()

    def test_a_badge_does_not_take_the_notice_rule_of_the_same_word(self):
        self.assertIn("border-left: 4px solid", declarations(self.css, ".unavailable"))  # the notice keeps its rule
        badge = declarations(self.css, ".badge.unavailable")
        self.assertIn("border-left: 0;", badge)
        self.assertIn("margin: 0;", badge)
        # The same weight as ".badge" rules, so the badge's rule must come after the notice rule.
        self.assertLess(self.css.index(".statement, .unavailable {"), self.css.index(".badge.unavailable { border-left: 0;"))

    def test_a_fieldset_keeps_its_fields_at_the_top(self):
        self.assertIn("align-content: start;", declarations(self.css, "fieldset"))

    def test_a_radio_before_its_words_is_level_with_them(self):
        # (written out: the helper splits selector lists at commas, and this one has a comma inside :is())
        selector = 'label > span > :is(input[type="radio"], input[type="checkbox"]) {'
        self.assertIn(selector, self.css)
        body = self.css[self.css.index(selector):].split("}")[0]
        self.assertIn("margin-block: 0;", body)
        self.assertIn("vertical-align: -0.25em;", body)

    def test_the_window_keeps_room_below_a_focused_element_for_its_outline(self):
        selector = ":is(a, button, input, select, textarea, summary, [tabindex]) {"
        self.assertIn(selector + " scroll-margin-bottom: 0.5rem; }", self.css)


if __name__ == "__main__":
    unittest.main()
