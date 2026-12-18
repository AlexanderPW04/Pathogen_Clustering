"""Every reference by id on the upload and review pages points at an element that exists (build step 3, increment 5).

A label's "for", aria-labelledby, aria-describedby and aria-controls name other elements by their id. When the id
names nothing, assistive tools announce the element without its name: the upload section's aria-labelledby named
"data-question", an id no element had (ruling F13). It now names the page's question, "upload-title". The pages
are read with the standard library's HTML parser, through the real routes, for every data type of the upload page
and for review pages with and without problems.
"""

import io
import os
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import STAGED, app  # noqa: E402

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "integrated"
REFERRING = ("aria-labelledby", "aria-describedby", "aria-controls")


class References(HTMLParser):
    """The ids of a page, and every id that an attribute of REFERRING or a label's "for" names."""

    def __init__(self):
        super().__init__()
        self.ids, self.wanted = set(), []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        for name in REFERRING:
            for wanted in (attrs.get(name) or "").split():
                self.wanted.append((tag, name, wanted))
        if tag == "label" and attrs.get("for"):
            self.wanted.append((tag, "for", attrs["for"]))

    def missing(self):
        return [item for item in self.wanted if item[2] not in self.ids]


def references(page):
    parser = References()
    parser.feed(page)
    return parser


def example(*names):
    return [(io.BytesIO((EXAMPLE / name).read_bytes()), name) for name in names]


class ReferencesTest(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {"GEONAMES_USERNAME": ""})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(STAGED.clear)
        self.client = app.test_client()

    def assert_all_found(self, page, least):
        found = references(page)
        self.assertEqual(found.missing(), [])
        self.assertGreaterEqual(len(found.wanted), least)  # the page really holds references

    def test_the_upload_page_in_each_data_type(self):
        pages = {"auto (GET /)": self.client.get("/").get_data(as_text=True)}
        for mode in ("auto", "individual", "pooled", "combined"):
            pages[mode] = self.client.post("/back", data={"target": "upload", "intended_mode": mode}).get_data(as_text=True)
        for mode, page in pages.items():
            with self.subTest(mode=mode):
                self.assertIn('<section class="panel" id="upload" aria-labelledby="upload-title">', page)
                self.assertIn('<h2 class="question" id="upload-title">Upload your data</h2>', page)
                self.assertNotIn("data-question", page)
                self.assert_all_found(page, 10)

    def test_the_upload_page_with_an_error(self):
        page = self.client.post("/review", data={"intended_mode": "auto"}).get_data(as_text=True)
        self.assertIn('class="error" role="alert"', page)
        self.assert_all_found(page, 10)

    def review(self, mode, *names):
        page = self.client.post("/review", data={"intended_mode": mode, "files": example(*names)},
                                content_type="multipart/form-data").get_data(as_text=True)
        self.assertIn('id="review-title"', page)
        return page

    def test_the_review_page_ready_and_with_problems(self):
        ready = self.review("combined", "synthetic_individual_sequences.fasta", "synthetic_individual_metadata.csv",
                            "synthetic_reference.fasta", "synthetic_pooled_snvs.csv")
        self.assertIn("Ready to analyze", ready)
        missing = self.review("individual", "synthetic_individual_metadata.csv")  # the FASTA is missing
        odd = self.client.post("/review", content_type="multipart/form-data", data={
            "intended_mode": "auto", "files": [(io.BytesIO(b"Box,Shelf\nA1,3\n"), "freezer_inventory.csv")]}
        ).get_data(as_text=True)
        self.assertRegex(odd, r'class="review-status needs"')
        for name, page in (("ready", ready), ("missing", missing), ("problems", odd)):
            with self.subTest(review=name):
                self.assert_all_found(page, 1)  # the section names its title (aria-labelledby="review-title")

    def test_the_check_finds_a_missing_target(self):
        found = references('<section aria-labelledby="nowhere"><h2 id="here">x</h2><label for="gone">y</label></section>')
        self.assertEqual(found.missing(), [("section", "aria-labelledby", "nowhere"), ("label", "for", "gone")])


if __name__ == "__main__":
    unittest.main()
