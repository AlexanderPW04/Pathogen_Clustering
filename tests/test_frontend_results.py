"""The results pages seen from the server, after the frontend's build step 3 (increments 7 and 8).

Increment 7 restyles the results page, the overview and the study header through the stylesheet only; increment 8
adds an "Expand" button under each image-only figure, made in the browser by static/app/app.js. So:
- every image the server writes is still in the server's page, in its figure, with its address and alt text, and
  no word or class of the browser-made button or dialog is in any server page or template;
- the study header's form still carries the session's CSRF token (DESIGN.md section 8, row 7), since the overhaul
  must not touch what that template writes;
- the stylesheet has the rules the restyle relies on (the figure surface, the button's row, the report-link notice).
What the button and its dialog do is tested in frontend/src/figures/FigureExpand.test.tsx and, in Chrome, in
frontend/checks/figure_expand.mjs; the jump bar and the report links in frontend/checks/results_page.mjs.
"""

import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_frontend_build_fresh import stylesheet_source  # noqa: E402
from test_studies import StudyCase  # noqa: E402

import app as web  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REGISTER = (ROOT / "examples" / "surveillance" / "synthetic_surveillance_register.csv").read_bytes()
SCIENTIFIC = ["synthetic_individual_sequences.fasta", "synthetic_individual_metadata.csv", "synthetic_reference.fasta",
              "synthetic_pooled_snvs.csv", "synthetic_pooled_base_counts.csv"]
# Words and classes that only the browser-made button and dialog have (frontend/src/figures/FigureExpand.tsx).
BROWSER_ONLY = ("figure-tools", "figure-dialog", ">Expand<", "Expand:", 'role="dialog"')


class Figures(HTMLParser):
    """Every <img> of <main> with the figure it stands in: (figure index or None, src kind, alt)."""

    def __init__(self):
        super().__init__()
        self.in_main, self.figures, self.open_figures, self.images = False, 0, [], []
        # Each <div> open in <main>: the index of its image box in self.boxes, or None. self.boxes holds, for every
        # div.static-figure, [PNG images directly in it (not in a box inside it), image boxes inside it].
        self.open_divs, self.boxes = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "main":
            self.in_main = True
        elif self.in_main and tag == "figure":
            self.open_figures.append(self.figures)
            self.figures += 1
        elif self.in_main and tag == "div":
            if "static-figure" in (attrs.get("class") or "").split():
                for box in [box for box in self.open_divs if box is not None][-1:]:
                    self.boxes[box][1] += 1
                self.open_divs.append(len(self.boxes))
                self.boxes.append([0, 0])
            else:
                self.open_divs.append(None)
        elif self.in_main and tag == "img":
            src = attrs.get("src") or ""
            boxes = [box for box in self.open_divs if box is not None]
            if boxes and src.startswith("data:image/png;base64,"):
                self.boxes[boxes[-1]][0] += 1
            self.images.append((self.open_figures[-1] if self.open_figures else None,
                                "data:image/png" if src.startswith("data:image/png;base64,") else src, attrs.get("alt")))

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main = False
        elif self.in_main and tag == "figure" and self.open_figures:
            self.open_figures.pop()
        elif self.in_main and tag == "div" and self.open_divs:
            self.open_divs.pop()


def images_of(page):
    parser = Figures()
    parser.feed(page)
    return parser.images


def run_example(client):
    """The bundled surveillance example (register, individual and pooled files) through /review and /run."""
    review = client.post("/", data={"run_surveillance_example": "1"}).get_data(as_text=True)
    token = re.search(r'name="token" value="([^"]+)"', review).group(1)
    return client.post("/run", data={"token": token, "intended_mode": "auto"}).get_data(as_text=True)


class ServerFiguresTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = run_example(web.app.test_client())

    def test_every_image_is_in_the_server_page_in_its_figure_with_its_alt(self):
        images = images_of(self.page)
        self.assertGreater(len(images), 10)
        for figure, src, alt in images:
            with self.subTest(alt=(alt or "")[:60]):
                self.assertIsNotNone(figure)  # every chart image stands in a <figure>
                self.assertEqual(src, "data:image/png")  # the PNG itself, in the page (no address to fetch)
                self.assertTrue(alt and alt.strip())
        # The image-only figures the browser gives a button: they have an image box and no interactive chart.
        image_only = re.findall(r'<figure>\s*<p class="figure-title"><strong>[^<]+</strong></p>\s*'
                                r'(?:\{#[^#]*#\}\s*)?<div class="static-figure">', self.page)
        self.assertGreater(len(image_only), 5)

    def test_every_image_box_holds_its_png_image(self):
        # Counting the images present would not notice one going missing: each image box holds exactly one PNG,
        # or (the "Changes over time" box) only the image boxes of its figures.
        parser = Figures()
        parser.feed(self.page)
        self.assertGreater(len(parser.boxes), 10)
        for number, (images, inner_boxes) in enumerate(parser.boxes):
            with self.subTest(box=number):
                self.assertEqual(images, 0 if inner_boxes else 1)

    def test_no_server_page_or_template_holds_the_button_or_the_dialog(self):
        for word in BROWSER_ONLY:
            self.assertNotIn(word, self.page)
        for template in sorted((ROOT / "templates").rglob("*.html")):
            text = template.read_text(encoding="utf-8")
            with self.subTest(template=template.name):
                for word in ("figure-tools", "figure-dialog", "Expand:", ">Expand<"):
                    self.assertNotIn(word, text)

    def test_the_stylesheet_has_the_figure_surface_and_the_rules_of_the_button_row(self):
        css = stylesheet_source()
        screen = css[:css.index("@media print")]
        # The image sits on the white figure surface, with room around it, in both themes (DESIGN.md 5.7).
        self.assertRegex(screen, r"\n  figure img \{ background: var\(--figure-surface\);[^}]*padding: var\(--space-2\); \}")
        self.assertRegex(screen, r':root\[data-theme="dark"\] figure img \{ border-color: var\(--border-strong\); \}')
        self.assertIn(".figure-tools { margin: var(--space-2) 0 0; }", screen)
        # Print hides the row with the other browser-only parts (.no-print) and prints every figure's image.
        printing = css[css.index("@media print"):]
        self.assertRegex(printing, r"\.no-print[^{]*\{ display: none !important; \}")
        self.assertIn(".static-figure[hidden] { display: block !important; }", printing)
        # A report that could not be prepared is an attention notice (its words come from the page's script).
        self.assertRegex(screen, r"\.report-status\.failed \{ background: var\(--error-bg\);[^}]*color: var\(--error-ink\);")


class StudyHeaderTest(StudyCase):
    def test_the_study_header_form_carries_the_sessions_csrf_token(self):
        # The register with the scientific files, so the study can run a detailed analysis (none has run yet).
        files = [((ROOT / "examples" / "integrated" / name).read_bytes(), name) for name in SCIENTIFIC]
        self.assertEqual(self.batch("files-1", "2026-03-30", REGISTER, extra=files)[1], "committed")
        client, _ = self.login("owner")
        page = client.get(f"/studies/{self.study_id}").get_data(as_text=True)
        header = re.search(r'<section class="study-header".*?</section>', page, re.S).group(0)
        # No detailed analysis yet: the header offers to run it, by a POST form with the CSRF field.
        form = re.search(r'<form method="post" action="/studies/%d/analysis" class="inline-form">'
                         r'<input type="hidden" name="_csrf" value="([^"]+)">' % self.study_id, header)
        self.assertIsNotNone(form, header[:2000])
        with client.session_transaction() as session:
            self.assertEqual(form.group(1), session["_csrf"])
        # Every CSRF field of the page carries that same token.
        self.assertEqual(set(re.findall(r'name="_csrf" value="([^"]+)"', page)), {form.group(1)})


if __name__ == "__main__":
    unittest.main()
