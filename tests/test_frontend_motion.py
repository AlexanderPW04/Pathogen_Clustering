"""Reduced motion (build step 5, ruling F28 item 11).

With the visitor's setting "reduce motion" nothing the site draws moves: the page jumps instead of scrolling
smoothly, the spinner of the busy banner stands still (the banner still says in words that it waits), and no
transition or animation runs. The two charts that scroll the page by script (the mutation frequencies and the
changes over time) give no scroll behaviour of their own, so the page's rule decides: smooth, or a jump with
reduced motion. Plotly's own fades (the zoom box and the "Double-click to zoom back out" tip) change opacity only
and stay. All of it was measured in Chrome with the setting emulated (.claude/specs/frontend/build_6/progress.md);
this keeps the rules. Standard library only.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "frontend" / "src"
BUILT = ROOT / "static" / "app"
# A script that asks for smooth scrolling itself, whatever the visitor's setting ('smooth', "smooth" or `smooth`).
SMOOTH_BY_SCRIPT = re.compile(r"behavior\s*:\s*['\"`]smooth['\"`]")


class ReducedMotionTest(unittest.TestCase):
    def test_the_page_rule_stops_smooth_scrolling_animations_and_transitions(self):
        rules = (SOURCE / "styles" / "components.css").read_text(encoding="utf-8")
        self.assertIn("\n  html { scroll-behavior: smooth; }", rules)
        self.assertIn("\n  @media (prefers-reduced-motion: reduce) { html { scroll-behavior: auto; } "
                      "* { animation: none !important; transition: none !important; } }", rules)
        built = re.sub(r"\s+", " ", (BUILT / "app.css").read_text(encoding="utf-8"))
        self.assertRegex(built, r"@media \(prefers-reduced-motion: reduce\) \{ html \{ scroll-behavior: auto; \} "
                                r"\* \{ animation: none !important; transition: none !important; \} \}")

    def test_no_script_asks_for_smooth_scrolling_itself(self):
        sources = [path for path in SOURCE.rglob("*.ts*") if ".test." not in path.name]
        self.assertGreater(len(sources), 20)
        for path in sources:
            self.assertIsNone(SMOOTH_BY_SCRIPT.search(path.read_text(encoding="utf-8")), path.name)
        built = [BUILT / "app.js", *sorted((BUILT / "chunks").glob("*.js"))]
        for path in built:
            self.assertIsNone(SMOOTH_BY_SCRIPT.search(path.read_text(encoding="utf-8")), path.name)
        # the two charts still bring the chart into view, with the page's own behaviour
        for name in ("longitudinal/LongitudinalChart.tsx", "vaf_series/VafSeriesChart.tsx"):
            self.assertIn(".closest('.ichart')!.scrollIntoView({ block: 'start' })",
                          (SOURCE / "charts" / name).read_text(encoding="utf-8"))

    def test_the_pattern_finds_what_it_should(self):
        for text in ("x.scrollIntoView({ behavior: 'smooth' })", 'scrollTo({behavior:"smooth"})', "{behavior:`smooth`}"):
            self.assertIsNotNone(SMOOTH_BY_SCRIPT.search(text), text)
        for text in ("scrollBy({ top: 1, behavior: 'instant' })", "scroll-behavior: smooth"):
            self.assertIsNone(SMOOTH_BY_SCRIPT.search(text), text)


if __name__ == "__main__":
    unittest.main()
