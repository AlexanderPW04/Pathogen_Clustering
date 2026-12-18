"""Final polish, Milestone 3: upload controls first, a review summary first, and result navigation.

Positions on screen were measured in a real browser (see docs/FINAL_POLISH_PROGRESS.md); these
tests pin the order of the page parts that produce them. SYNTHETIC example files only.
"""

import io
import os
import re
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from pathlib import Path

from app import STAGED, app

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "integrated"


class NavigationTest(unittest.TestCase):
    def setUp(self):
        os.environ["AI_ENRICHMENT_ENABLED"] = "false"
        self.client = app.test_client()
        self.addCleanup(STAGED.clear)

    def test_home_puts_the_analysis_choice_and_upload_before_the_extras(self):
        # Homepage + Sprint 4 UI pass (2026-11-16): the three analysis cards come first, then the
        # files of the chosen analysis; examples and "How this works" follow the upload.
        page = self.client.get("/").get_data(as_text=True)
        order = [page.index(text) for text in ['class="mode-switch"', 'id="files"', 'class="enrich-toggle"',
                                               "Review files</button>", 'id="examples"', 'id="file-details"',
                                               'id="how-it-works"']]
        self.assertEqual(order, sorted(order))
        self.assertIn("Analyze pathogen sequences, genetic variation, and sequencing evidence to support public "
                      "health surveillance.", page)
        cards = page[page.index('class="mode-switch"'):page.index('id="files"')]
        for text in ["Auto-detect", "Individual sequences", "Pooled data", "Both"]:
            self.assertIn(f"<span>{text}</span>", cards)
        self.assertNotIn("mini-flow", page)  # the page's step indicator already shows the workflow
        self.assertNotIn("Sprint", cards)  # the choice names the data, not the project sprint
        for question in ["FASTA — what is this?", "Variant table — what is this?", "Sample metadata — what is this?",
                         "Reference genome — what is this?", "Gene annotation — what is this?"]:
            self.assertIn(f"<summary>{question}</summary>", page)
        # Combined mode groups the fields by source; Sprint 4 stays an optional step, not a fourth mode.
        for group in ["Individual pathogen sequences</h3>", "Pooled sequencing data</h3>",
                      "Reference genome and gene annotation</h3>"]:
            self.assertIn(group, page)
        self.assertEqual(page.count('name="intended_mode"'), 4)
        how = page[page.index('id="how-it-works"'):]
        self.assertTrue(how.split(">", 2)[1].strip().startswith("<details") and "<details>" in how[:200])

    def upload_example(self):
        names = ["synthetic_individual_sequences.fasta", "synthetic_individual_metadata.csv",
                 "synthetic_reference.fasta", "synthetic_pooled_snvs.csv", "synthetic_pooled_base_counts.csv"]
        files = [(io.BytesIO((EXAMPLES / name).read_bytes()), name) for name in names]
        page = self.client.post("/review", data={"files": files}, content_type="multipart/form-data")
        page = page.get_data(as_text=True)
        return page, re.search(r'name="token" value="([^"]+)"', page).group(1)

    def test_review_summary_comes_first_and_links_to_run(self):
        page, token = self.upload_example()
        self.assertLess(page.index('id="review-status"'), page.index("Files recognized</h3>"))
        self.assertIn("Ready to analyze", page)
        self.assertIn('class="button-row action-bar top-actions"', page)  # the main action is at the top
        self.assertIn('id="run-analysis"', page)
        # A problem is listed at the top, once, before the long details.
        broken = self.client.post("/review", data={"token": token, "role_0": "ignore", "role_1": "ignore",
                                                   "role_2": "ignore", "role_3": "ignore", "role_4": "ignore"})
        text = broken.get_data(as_text=True)
        top = text[text.index('id="review-status"'):text.index("Files recognized</h3>")]
        self.assertIn("Some information needs your attention", top)
        self.assertEqual(text.count("Some information needs your attention"), 1)

    def test_results_navigation_reaches_every_part(self):
        _, token = self.upload_example()
        # MAFFT is made unavailable on purpose (it may be installed), so only the pooled sections have content.
        with redirect_stdout(io.StringIO()), patch("align_sequences.shutil.which", return_value=None):
            page = self.client.post("/run", data={"token": token}).get_data(as_text=True)
        nav = page[page.index('<nav class="sections"'):page.index("</nav>", page.index('<nav class="sections"'))]
        # One compact link per category that has content (results dashboard layout). MAFFT is not
        # available in this test, so only the pooled categories have content; the overview says why.
        categories = re.findall(r'<section id="([a-z-]+)" class="result-section', page)
        self.assertEqual(re.findall(r'href="#([a-z-]+)"', nav), categories)
        for target in ["overview", "variation", "temporal", "quality", "advanced", "downloads"]:
            self.assertIn(target, categories)
        self.assertIn("The sequence comparison did not complete", page)
        self.assertIn('id="downloads"', page)
        self.assertIn('id="provenance"', page)  # old links to the provenance anchor still land
        # Jump targets inside Sprint 5 are panels, not sections: they need the same offset below the
        # sticky bar, or their heading lands under it (found on staging, 2026-11-16).
        # The rule is in the linked stylesheet's source (frontend/src/styles/components.css).
        self.assertIn('<link rel="stylesheet" href="/static/app/app.css">', page)
        styles = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "styles" / "components.css")
        self.assertIn(".uncertainty-panel[id] { scroll-margin-top: calc(var(--jump-bar-height",
                      styles.read_text(encoding="utf-8"))
        self.assertIn('setProperty("--jump-bar-height"', page)
        self.assertLess(page.index("Main findings"), page.index("Genetic Variation</h2>"))


if __name__ == "__main__":
    unittest.main()
