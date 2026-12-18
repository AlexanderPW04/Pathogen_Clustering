"""A results page with interactive charts after build step 4, increment 9h (one chart engine).

The seven browser charts are drawn by the application's own bundle (static/app/app.js, which loads each chart's code
from static/app/chunks/); the old modules in static/charts/ are gone. tests/test_usability_pass.py checks on the
upload page that every script tag carries the page's nonce as its first attribute and that the page loads nothing
from another host; this module checks the same on a results page with all seven charts (the synthetic
changes-over-time example), where the vendored Plotly tag now carries the nonce too (RULINGS F17 item 7).
"""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_interactive_charts import PAGE, STAGED, run_longitudinal_example  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class ResultsPageScriptsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page, cls.id = run_longitudinal_example()

    @classmethod
    def tearDownClass(cls):
        STAGED.clear()
        # run_longitudinal_example() keeps its one run in PAGE, and the server keeps a run's files for ten minutes
        # only (and at most twelve runs). In the whole suite tests/test_interactive_charts.py runs much later than
        # this module: forget the run here, so that it makes its own instead of reusing one that is gone.
        PAGE.clear()

    def test_every_script_tag_carries_the_nonce_as_its_first_attribute(self):
        tags = re.findall(r"<script\b[^>]*>", self.page)
        self.assertGreaterEqual(len(tags), 3)  # the theme script, app.js, Plotly (and the page's own small scripts)
        for tag in tags:
            self.assertRegex(tag, r'^<script nonce="[^"]+"[ >]', tag)
        self.assertEqual(len(set(re.findall(r'<script nonce="([^"]+)"', self.page))), 1)  # one nonce per page

    def test_the_charts_come_from_the_application_bundle_and_the_one_vendored_plotly(self):
        self.assertEqual(len(re.findall(r'class="ichart[^"]*"[^>]*hidden></div>\s*<div class="static-figure">', self.page)), 7)
        sources = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', self.page)
        self.assertIn("/static/app/app.js", sources)
        self.assertEqual([src for src in sources if "plotly" in src], ["/static/vendor/plotly-basic-2.35.2.min.js"])
        self.assertNotIn("/static/charts/", self.page)
        self.assertFalse((ROOT / "static" / "charts").exists())
        self.assertIsNone(re.search(r'(?:src|href|action)="(?:https?:)?//', self.page))  # nothing from another host
        self.assertIsNone(re.search(r"\son[a-z]+=", self.page))  # no inline event handler


if __name__ == "__main__":
    unittest.main()
