"""No page skips a heading level (build step 5, ruling F29 item 2).

Two headings of the publication review, "Metadata that could be improved" and "Uncertainty and limitations", sat
under an h2 as h4s, so a screen reader's outline jumped a level. They are now h3s with the class as-h4 (the class
templates/index.html already uses: an h3 for the outline, drawn as an h4); no word and no look changed (every
computed property compared in Chrome, .claude/specs/frontend/build_6/progress.md). The test asks Flask's test
clients for the pages they can make cheaply (MAFFT mocked, the synthetic literature collection, no request to any
other host) and reads each page's headings in order. Every page kind of frontend/checks/render_pages.py was read
the same way in Chrome. Standard library and the app only.
"""

import io
import os
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402
from test_studies import StudyCase  # noqa: E402

import app as web  # noqa: E402
from literature.sources import LocalCorpusSource  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTEGRATED = ROOT / "examples" / "integrated"
LITERATURE = ROOT / "examples" / "literature"
LIT_FIRST = (LITERATURE / "synthetic_literature_sequences.fasta").read_text(encoding="utf-8").split("\n")[1]
TEMPLATE = (ROOT / "templates" / "_literature.html").read_text(encoding="utf-8")


def heading_levels(page):
    """(level, words) of every heading the browser shows or reads, in document order."""
    page = re.sub(r"(?s)<(script|style|template)\b.*?</\1>", "", page)
    return [(int(level), re.sub(r"<[^>]+>|\s+", " ", words).strip())
            for level, words in re.findall(r"(?s)<h([1-6])\b[^>]*>(.*?)</h\1>", page)]


def skips(page):
    """Each heading that is more than one level below the heading before it (the first must be an h1)."""
    found, before = [], 0
    for level, words in heading_levels(page):
        if level > before + 1:
            found.append(f"h{before} -> h{level} {words!r}")
        before = level
    return found


def upload(folder, name):
    return (io.BytesIO((folder / name).read_bytes()), name)


def token_after(page, marker):
    return re.search(r'name="token" value="([^"]+)"', page[page.index(marker):]).group(1)


class HeadingsTemplateTest(unittest.TestCase):
    def test_the_two_literature_headings_are_h3s_drawn_as_h4s(self):
        for words in ("Metadata that could be improved", "Uncertainty and limitations"):
            self.assertIn(f'<h3 class="as-h4">{words}</h3>', TEMPLATE)
            self.assertNotIn(f"<h4>{words}</h4>", TEMPLATE)


class NoHeadingLevelSkippedTest(StudyCase):
    """Upload, review, the publication review before the analysis (before and after its search), a results page
    with the publication review, sign-in, my studies, a saved study and its settings."""

    def setUp(self):
        super().setUp()
        patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": "", "AI_ENRICHMENT_ENABLED": "",
                                           "ANTHROPIC_API_KEY": ""}),
                   patch("literature.config.ENV_FILE", ROOT / "missing.env"),
                   patch("align_sequences.shutil.which", return_value="mafft"),
                   patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(LIT_FIRST)),
                   patch("literature_view.literature_source",
                         return_value=LocalCorpusSource(INTEGRATED / "synthetic_integrated_articles.json")),
                   patch.dict(web.app.config, {"LITERATURE_INLINE_JOBS": True})]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(web.STAGED.clear)

    def pages(self):
        visitor = web.app.test_client()
        files = [upload(INTEGRATED, name) for name in ("synthetic_individual_sequences.fasta",
                                                       "synthetic_individual_metadata.csv")]
        review = visitor.post("/review", data={"files": files, "enrich": "on", "enrich_shown": "1"},
                              content_type="multipart/form-data").get_data(as_text=True)
        before_search = visitor.post("/enrich/start", data={"token": token_after(review, 'id="review"'),
                                                            "enrich": "on", "enrich_shown": "1"})
        token = token_after(before_search.get_data(as_text=True), 'id="literature"')
        with redirect_stdout(io.StringIO()):
            results = web.app.test_client().post("/", data={"run_literature_example": "1"})
        member, _ = self.login("owner")
        responses = {"upload": visitor.get("/"),
                     "publication review before its search": before_search,
                     "publication review after its search": visitor.post("/literature/find", data={"token": token}),
                     "results with the publication review": results,
                     "sign-in": web.app.test_client().get("/studies/login"),
                     "my studies": member.get("/studies/"),
                     "a saved study": member.get(f"/studies/{self.study_id}"),
                     "study settings": member.get(f"/studies/{self.study_id}/settings")}
        pages = {"review": review}
        for name, response in responses.items():
            self.assertEqual(response.status_code, 200, name)
            pages[name] = response.get_data(as_text=True)
        return pages

    def test_no_page_skips_a_heading_level(self):
        pages = self.pages()
        for name, page in pages.items():
            with self.subTest(page=name):
                self.assertTrue(heading_levels(page), name)
                self.assertEqual(skips(page), [])
        # the two headings are on the pages that had the skips
        for name in ("publication review after its search", "results with the publication review"):
            self.assertIn((3, "Uncertainty and limitations"), heading_levels(pages[name]))
        self.assertIn((3, "Metadata that could be improved"),
                      heading_levels(pages["publication review after its search"]))


if __name__ == "__main__":
    unittest.main()
