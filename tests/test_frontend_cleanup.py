"""Rules and tokens no page used, taken out in build step 5 (ruling F28 item 12).

Before each went, a search of the templates, the Python modules, the scripts (frontend/src and the built files)
and the tests, and the 59 rendered pages, found no element with its class and no use of the token; the computed
styles of every page were the same before and after (frontend/checks/snapshot.mjs and diff_snapshots.mjs, screen,
JavaScript off, print and forced states; .claude/specs/frontend/build_6/progress.md). This keeps them out and
checks that no template, module or script starts to use one without a rule. --space-6 and the status classes
written from data (.badge.*, .state-*) stay. Standard library only.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "frontend" / "src" / "styles"
GONE_CLASSES = ["step-title", "pathway", "dot", "s23", "review-table", "where", "step-label-long"]
GONE_RULES = [".step-title {", ".pathway {", ".pathway li {", ".dot {", ".dot.s2 {", ".dot.s3 {", ".dot.s23 {",
              ".review-table td label {", ".where {", ".where a {", ".findings.connected li {",
              ".steps li:not([aria-current]) .step-label-long {"]
GONE_TOKENS = ["--sprint4", "--shadow", "--focus"]


def css(name):
    return (STYLES / name).read_text(encoding="utf-8")


class CleanupTest(unittest.TestCase):
    def test_the_rules_and_tokens_are_gone_from_the_sources_and_the_build(self):
        sources = "".join(css(name) for name in ("tokens.css", "components.css", "shell.css", "app.css"))
        built = re.sub(r"\s+", " ", (ROOT / "static" / "app" / "app.css").read_text(encoding="utf-8"))
        for rule in GONE_RULES:
            self.assertNotIn(rule, sources, rule)
            self.assertNotIn(rule, built, rule)
        for token in GONE_TOKENS:
            # defined or used ("--shadow-1", "--focus-color" are other tokens and stay)
            pattern = re.compile(re.escape(token) + r"(?![\w-])")
            self.assertIsNone(pattern.search(re.sub(r"/\*.*?\*/", "", sources, flags=re.S)), token)
            self.assertIsNone(pattern.search(built), token)
        self.assertIn("--space-6: 2rem;", css("tokens.css"))  # kept: ruling F28 item 12

    def test_no_template_or_script_writes_a_class_that_lost_its_rule(self):
        words = re.compile(r"\b(?:%s)\b" % "|".join(map(re.escape, GONE_CLASSES)))
        files = [*(ROOT / "templates").rglob("*.html"),
                 *[p for p in (ROOT / "frontend" / "src").rglob("*.ts*") if ".test." not in p.name]]
        for path in files:
            for value in re.findall(r'class(?:Name)?=["{]([^"}]*)', path.read_text(encoding="utf-8")):
                self.assertIsNone(words.search(value), f"{path.name}: {value}")
        # "connected" is a word of the text in several places; only the class pair .findings.connected is gone
        for path in (ROOT / "templates").rglob("*.html"):
            self.assertNotRegex(path.read_text(encoding="utf-8"), r'class="[^"]*\bfindings\b[^"]*\bconnected\b')


if __name__ == "__main__":
    unittest.main()
