"""A zero prints as 0 and a missing value as the dash in the two before/after tables (build step 3, increment 6).

Ruling F16 R2: the tables "Pairs whose values changed" of the publication review (templates/_literature.html) and of
the enrichment report on the results page (templates/_enrichment_report.html) write each value as
`{{ value or '—' }}`. That is right because both views hand the template strings: app.enrichment_report and
literature_view.view turn the before/after table into text with `.fillna("").astype(str)`, so 0 arrives as "0" (a
word, so it prints) and a missing value as "" (printed as the dash). No template was changed for it; this test runs
the real routes and keeps it so.

The synthetic examples change no pair, so the real before/after screening (literature.apply.rescreen, as the two
modules imported it) is wrapped: its first row is marked as changed and gets a zero and missing values. Everything
after it (the views, the conversion to text, the templates) is the application's own code. MAFFT is mocked
(tests/fake_mafft.py), GeoNames is off, the literature comes from the synthetic collections and the "model" is the
offline mock provider: nothing is sent anywhere.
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

import literature.preanalysis  # noqa: E402
import literature.workflow  # noqa: E402
from app import STAGED, app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = (ROOT / "examples" / "integrated" / "synthetic_reference.fasta").read_text(encoding="utf-8") \
    .split("\n", 1)[1].replace("\n", "")
FIRST_LITERATURE_SEQUENCE = (ROOT / "examples" / "literature" / "synthetic_literature_sequences.fasta") \
    .read_text(encoding="utf-8").split("\n")[1]
# One row of a table: the pair, days apart, km apart, same place name (each "before → after").
ROW = re.compile(r"<tr><td>([^<]*)</td><td>([^<]*) → ([^<]*)</td><td>([^<]*) → ([^<]*)</td><td>([^<]*) → ([^<]*)</td>")


def with_zero_and_missing(real):
    def rescreen(*args, **kwargs):
        table, summary = real(*args, **kwargs)
        table = table.astype(object)
        first = table.index[0]
        table.loc[first, ["Days_Apart_Before", "Km_Apart_Before"]] = [0, 0]  # a zero: a pair on the same day, 0 km
        table.loc[first, ["Km_Apart_After", "Same_Location_Before"]] = [None, None]  # missing values
        table.loc[first, "Change"] = "Values changed; screening result unchanged"
        return table, summary
    return rescreen


def token_of(page, after=None):
    page = page[page.index(after):] if after else page
    return re.search(r'name="token" value="([^"]+)"', page).group(1)


def changed_pairs(page):
    """The rows of the table that follows "Pairs whose values changed"."""
    start = page.index("Pairs whose values changed")
    return ROW.findall(page[start:page.index("</table>", start)])


class ZeroAndMissingTest(unittest.TestCase):
    def setUp(self):
        patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": "", "AI_ENRICHMENT_ENABLED": "",
                                           "ANTHROPIC_API_KEY": ""}),
                   patch("literature.config.ENV_FILE", ROOT / "missing.env"),
                   patch("align_sequences.shutil.which", return_value="mafft"),
                   patch.dict(app.config, {"LITERATURE_INLINE_JOBS": True}),
                   patch.object(literature.preanalysis, "rescreen", with_zero_and_missing(literature.preanalysis.rescreen)),
                   patch.object(literature.workflow, "rescreen", with_zero_and_missing(literature.workflow.rescreen))]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(STAGED.clear)
        self.client = app.test_client()

    def post(self, url, data):
        with redirect_stdout(io.StringIO()):
            return self.client.post(url, data=data).get_data(as_text=True)

    def approve_all(self, token):
        self.client.post("/literature/find", data={"token": token})
        response = self.client.post("/literature/analyze", data={"token": token, "confirm": "1"})
        page = self.client.get(response.headers["Location"]).get_data(as_text=True)
        return {f"review_{fact}": "approve" for fact in re.findall(r'name="review_(F\d+)" value="approve"', page)}

    def assert_zero_and_missing(self, rows):
        pair, days_before, days_after, km_before, km_after, place_before, place_after = rows[0]
        self.assertEqual((days_before, km_before), ("0", "0"))  # a zero is a value: 0, never the dash
        self.assertEqual((km_after, place_before), ("—", "—"))  # a missing value: the dash, never 0
        for row in rows:
            self.assertNotIn("", row)  # every cell says something
            self.assertNotIn("None", row)
            self.assertNotIn("nan", row)

    def test_the_enrichment_report_on_the_results_page(self):
        with patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE)):
            page = self.post("/", {"run_integrated_example": "1", "enrich_example": "on"})
            token = token_of(page, 'id="literature"')
            result = self.post("/enrich/run", {"token": token, **self.approve_all(token)})
        self.assertIn('id="enrichment-report"', result)
        report = result[result.index('id="enrichment-report"'):]
        self.assert_zero_and_missing(changed_pairs(report))

    def test_the_applied_publication_review(self):
        with patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(FIRST_LITERATURE_SEQUENCE)):
            page = self.post("/", {"run_literature_example": "1"})
            token = token_of(page)
            applied = self.post("/literature/apply", {"token": token, **self.approve_all(token)})
        self.assertIn("Applied: original versus enriched metadata", applied)
        self.assert_zero_and_missing(changed_pairs(applied))


if __name__ == "__main__":
    unittest.main()
