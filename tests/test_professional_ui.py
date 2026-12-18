"""Professional UI overhaul: data-first wording, the evidence support score, and pages that show only what ran.

SYNTHETIC data and mocked services only (in-memory articles, the offline mock provider, fake MAFFT):
no NCBI, PubTator, GeoNames, or Claude request is sent, and nothing is billed.
"""

import copy
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402
from test_homepage_sprint4_ui import QUOTE, analyzed_session  # noqa: E402
from test_literature_eligibility import FakeSource, ten_record_source, ten_records  # noqa: E402
from test_sprint4_interface import ACCESSION, article  # noqa: E402

import literature_view  # noqa: E402
from app import STAGED, app, plain_label  # noqa: E402
from literature.evidence_score import CONTRADICTED, SCORE_NOTE, evidence_score  # noqa: E402
from literature.providers import MockProvider  # noqa: E402
from literature.review import review_summary  # noqa: E402
from literature.workflow import find_literature, new_session, run_analysis  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "integrated"
REFERENCE = (EXAMPLE / "synthetic_reference.fasta").read_text(encoding="utf-8").split("\n", 1)[1].replace("\n", "")


def session_with_facts(facts_by_article, articles, links):
    """A session analyzed by the offline mock provider with the given (invented) answers."""

    session = new_session(individual=ten_records([ACCESSION, "QB228093"]))
    find_literature(session, FakeSource(articles, links))
    with tempfile.TemporaryDirectory() as folder:
        mock = Path(folder) / "mock.json"
        mock.write_text(json.dumps({"extraction": facts_by_article}), encoding="utf-8")
        run_analysis(session, MockProvider(mock), {**literature_view.ai_settings(), "max_articles": 5,
                                                   "max_requests": 10, "max_input_tokens": 60000})
    return session


def location_fact(article_id, sample, value, quote):
    return {"Sample_ID": f"{sample}.1", "Field": "Location", "Value": value, "Location_Role": "Sample collection site",
            "Geographic_Level": "City or town", "Passage_ID": f"{article_id}#p1", "Evidence_Quote": quote,
            "Evidence_Type": "Directly stated", "Ambiguity": "", "Reasoning_Summary": "Named."}


class EvidenceScoreTest(unittest.TestCase):
    def setUp(self):
        self.session = analyzed_session()
        self.fact = next(fact for fact in self.session["facts"] if fact["Approvable"])

    def score(self, fact=None):
        return evidence_score(fact or self.fact, self.session["publications"], self.session["facts"])

    def test_the_score_is_the_sum_of_documented_components_and_is_reproducible(self):
        first, second = self.score(), self.score()
        self.assertEqual(first, second)  # same inputs, same score
        self.assertEqual(first["score"], sum(item["points"] for item in first["components"]))
        self.assertEqual(sum(item["maximum"] for item in first["components"]), 100)
        self.assertTrue(0 <= first["score"] <= 100)
        self.assertEqual([item["name"] for item in first["components"]],
                         ["Sample–publication association", "Value tied to this sample",
                          "Quotation verified in the publication", "Publication date compatible with collection",
                          "Consistent with the original metadata", "Corroboration"])
        self.assertEqual(first["note"], SCORE_NOTE)
        self.assertIn("not a probability", SCORE_NOTE)

    def test_a_directly_named_verified_value_scores_high(self):
        result = self.score()
        self.assertGreaterEqual(result["score"], 80)
        self.assertEqual(result["band"], "High")
        self.assertEqual(result["blocked"], [])

    def test_the_score_never_changes_approval(self):
        before = copy.deepcopy(self.session["facts"])
        for fact in self.session["facts"]:
            self.score(fact)
        self.assertEqual(before, self.session["facts"])  # nothing is written back to the proposals

    def test_contradicting_evidence_is_named_and_blocked_whatever_the_total(self):
        fact = {**self.fact, "Evidence_Status": "Contradictory", "Metadata_Comparison": "Conflicts with original",
                "Approvable": False}
        result = self.score(fact)
        self.assertEqual(result["band"], CONTRADICTED)
        self.assertGreaterEqual(result["contradictions"], 1)
        self.assertIn("Contradictory collection information.", result["blocked"])
        states = {item["name"]: item["state"] for item in result["components"]}
        self.assertEqual(states["Consistent with the original metadata"], "contradicts")

    def test_missing_information_is_not_reported_as_contradiction(self):
        fact = {**self.fact, "Sample_Article_Linkage": "Verified study-publication association",
                "Second_Stage": "Not run"}
        result = self.score(fact)
        states = {item["name"]: item["state"] for item in result["components"]}
        self.assertEqual(states["Sample–publication association"], "missing")
        self.assertEqual(states["Corroboration"], "missing")
        self.assertEqual(result["contradictions"], 0)

    def test_an_unsupported_quotation_and_a_predating_article_block_the_proposal(self):
        unsupported = {**self.fact, "Evidence_Start": None, "Evidence_Status": "Unsupported", "Approvable": False}
        result = self.score(unsupported)
        self.assertIn("Unsupported quotation.", result["blocked"])
        self.assertEqual(result["band"], CONTRADICTED)
        publications = self.session["publications"].copy()
        publications["Predates_Collection"] = True
        result = evidence_score(self.fact, publications, self.session["facts"])
        self.assertIn("The publication predates the sample's collection.", result["blocked"])
        self.assertEqual(result["band"], CONTRADICTED)

    def test_scores_are_per_sample_and_field(self):
        one = f"Sample {ACCESSION} was collected in Brookings, South Dakota."
        other = "Sample QB228093 was collected at a farm in Fresno County, California."
        first, first_item = article(9400021, one)
        second, second_item = article(9400022, other)
        session = session_with_facts(
            {first: {"facts": [location_fact(first, ACCESSION, "Brookings, South Dakota, USA", one)],
                     "insufficient_evidence_samples": [], "notes": ""},
             second: {"facts": [location_fact(second, "QB228093", "Fresno County, California, USA", other)],
                      "insufficient_evidence_samples": [], "notes": ""}},
            {first: first_item, second: second_item},
            {ACCESSION: [(first, "direct")], "QB228093": [(second, "direct")]})
        scores = {fact["Sample_ID"]: evidence_score(fact, session["publications"], session["facts"])
                  for fact in session["facts"]}
        self.assertEqual(set(scores), {f"{ACCESSION}.1", "QB228093.1"})
        self.assertEqual(scores[f"{ACCESSION}.1"]["band"], "High")
        self.assertEqual(scores["QB228093.1"]["band"], CONTRADICTED)  # South Dakota is recorded, not California


class PublicationPageTest(unittest.TestCase):
    def setUp(self):
        os.environ["AI_ENRICHMENT_ENABLED"] = "false"
        self.addCleanup(STAGED.clear)

    def test_no_score_is_shown_when_the_ai_review_did_not_run(self):
        session = new_session(individual=ten_records())
        find_literature(session, ten_record_source())
        view = literature_view.view("token", session)
        self.assertEqual(view["facts"], [])
        summary = review_summary(session)
        self.assertEqual(summary["claude_line"], "AI review not performed: no eligible sample-specific evidence was found.")
        self.assertEqual(summary["headline"], "No supported location improvements. The article was published before "
                                              "these samples were collected. Original metadata unchanged.")

    def test_proposal_view_carries_the_score_and_original_value(self):
        view = literature_view.view("token", analyzed_session())
        fact = next(item for item in view["facts"] if item["approvable"])
        self.assertEqual(fact["score"]["band"], "High")
        self.assertEqual(fact["proposed"], "Brookings, South Dakota, USA")
        self.assertIn(QUOTE, fact["quote"])

    def test_a_place_named_for_the_study_is_labelled_general_information(self):
        identifier, item = article(9400002, "Samples for this program came from Maryland and Arizona.")
        session = new_session(individual=ten_records([ACCESSION]))
        find_literature(session, FakeSource({identifier: item}, {ACCESSION: [(identifier, "study")]}))
        card = review_summary(session)["cards"][0]
        self.assertEqual((card["location"], card["applies"], card["claude"]), ("Yes", "No", "Not performed"))
        with app.test_request_context():
            from flask import render_template
            page = render_template("_literature.html", enrichment=literature_view.view("token", session),
                                   is_synthetic_example=False)
        self.assertIn("Location mentioned: <strong>Maryland, Arizona</strong>", page)
        self.assertIn("General study information only", page)


class PageWordingTest(unittest.TestCase):
    def setUp(self):
        os.environ["AI_ENRICHMENT_ENABLED"] = "false"
        self.client = app.test_client()
        self.addCleanup(STAGED.clear)

    def test_home_asks_what_data_and_names_no_sprint_in_the_choice(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Upload your data", page)
        self.assertIn("Analyze pathogen sequences, genetic variation, and sequencing evidence to support public health "
                      "surveillance.", page)
        choice = page[page.index('id="upload"'):page.index('id="examples"')]
        self.assertNotIn("Sprint", choice)
        # Group A ruling (d): the Auto-detect box is required only without a register, and its badge says so.
        for level in ["Required without a register", "Optional"]:
            self.assertIn(f">{level}</span>", choice)
        self.assertIn('value="auto" checked><span>Auto-detect</span>', page)
        progress = page[page.index('aria-label="Progress"'):page.index("</ol>", page.index('aria-label="Progress"'))]
        self.assertEqual(re.findall(r'step-number">(\d)</span> (\w+)', progress),
                         [("1", "Upload"), ("2", "Review"), ("3", "Analyze"), ("4", "Results")])

    def test_plain_labels_drop_sprint_numbers_only(self):
        self.assertEqual(plain_label("Gene and protein annotation (Sprint 5 Phase 4)"), "Gene and protein annotation")
        self.assertEqual(plain_label("Distance (km)"), "Distance (km)")
        self.assertEqual(plain_label("Sprint 2 + 3 cross-source comparisons"),
                         "Shared-variant comparison (individual and pooled)")

    def test_review_puts_the_status_and_the_run_button_before_the_details(self):
        files = [(io.BytesIO((EXAMPLE / name).read_bytes()), name)
                 for name in ["synthetic_pooled_snvs.csv", "synthetic_reference.fasta"]]
        page = self.client.post("/review", data={"files": files, "intended_mode": "pooled"},
                                content_type="multipart/form-data").get_data(as_text=True)
        self.assertLess(page.index("Ready to analyze"), page.index("Files recognized</h3>"))
        self.assertLess(page.index(">Run analysis</button>"), page.index("Files recognized</h3>"))
        self.assertIn("Analyses that will run", page)
        self.assertRegex(page, r'<summary>Why each analysis runs, and \d+ not available</summary>')
        self.assertNotIn("Sprint 3 + 5)", page[page.index('id="analysis-readiness"'):page.index('id="readiness"')])

    def test_results_lead_with_the_data_type_numbers_and_one_download_action(self):
        with patch.dict(os.environ, {"GEONAMES_USERNAME": ""}), \
                patch("align_sequences.shutil.which", return_value="mafft"), \
                patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE)), \
                redirect_stdout(io.StringIO()):
            page = self.client.post("/", data={"snv_file": (io.BytesIO((EXAMPLE / "synthetic_pooled_snvs.csv")
                                                                         .read_bytes()), "synthetic_pooled_snvs.csv")},
                                    content_type="multipart/form-data").get_data(as_text=True)
        overview = page[page.index('id="overview"'):page.index("Main findings")]
        self.assertIn("Pooled Pathogen Sequencing", overview)
        self.assertNotIn("— Sprint", overview)
        self.assertNotIn("Sprint", overview)  # final integration: no project sprint names in the results
        self.assertRegex(overview, r'metric-value">9</span><span class="metric-label">pooled samples analyzed')
        self.assertIn('class="button-link primary-download no-print" href="#downloads">Download results', overview)
        nav = page[page.index('<nav class="sections"'):page.index("</nav>", page.index('<nav class="sections"'))]
        self.assertNotIn("Sprint", nav)
        self.assertRegex(page, r'<details class="more" id="unavailable-analyses">\s*<summary>Unavailable analyses')


if __name__ == "__main__":
    unittest.main()
