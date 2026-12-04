"""Shared helpers for the surveillance register and overview tests.

All data come from tests/fixtures/surveillance (invented test data; see its README.txt). The helpers build
variants of those files (renamed headers, other formats, shuffled rows) and drive the real routes:
POST /review (named fields or auto-detect) -> POST /run -> downloads. MAFFT is the project's fake and GeoNames
is switched off, so the tests check this application, not the external tools.
"""

import html
import io
import os
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402

from app import STAGED, app  # noqa: E402
from genomics.surveillance_register import COLUMNS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "tests" / "fixtures" / "surveillance"
CONTRACT_A = (ROOT / "tests" / "fixtures" / "surveillance_contract_register.csv").read_text(encoding="utf-8")
CONTRACT_B = (FOLDER / "contract_batch_b_register.csv").read_text(encoding="utf-8")
COHORT = (FOLDER / "harbor_accessions_register.csv").read_text(encoding="utf-8")
POOLED_REGISTER = (FOLDER / "harbor_pooled_register.csv").read_text(encoding="utf-8")
GENOMES = (FOLDER / "harbor_isolate_genomes.fasta").read_text(encoding="utf-8")
SHEET = (FOLDER / "harbor_isolate_sheet.csv").read_text(encoding="utf-8")
REFERENCE_FASTA = (FOLDER / "harbor_backbone_reference.fasta").read_text(encoding="utf-8")
POOLED_CALLS = (FOLDER / "harbor_pooled_calls.csv").read_text(encoding="utf-8")
REFERENCE = REFERENCE_FASTA.split("\n", 1)[1].replace("\n", "")
NO_RUN = {"individual": None, "pooled": None}


def table_of(text):
    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)


def edited(text, changes):
    """`text` (a register CSV) with {specimen: {column: value}} changes."""

    table = table_of(text)
    for specimen, values in changes.items():
        for column, value in values.items():
            table.loc[table["Specimen_ID"].eq(specimen), column] = value
    return to_csv(table)


def with_headers(text, names):
    """The same rows under other column headers ({standard name: header in the file})."""

    return to_csv(table_of(text).rename(columns=names))


def with_column(text, name, value, after=None):
    """`text` with one more column holding `value` in every row (placed after column `after`, or last)."""

    table = table_of(text)
    position = len(table.columns) if after is None else list(table.columns).index(after) + 1
    table.insert(position, name, value, allow_duplicates=True)
    return to_csv(table)


def to_csv(table):
    """CSV text with plain newlines (pandas writes the platform's line ending otherwise)."""

    return table.to_csv(index=False, lineterminator="\n")


def with_rows(text, rows):
    """`text` plus extra rows, each a dictionary of the standard columns (missing ones blank)."""

    extra = pd.DataFrame([{column: row.get(column, "") for column in COLUMNS} for row in rows])
    return to_csv(pd.concat([table_of(text), extra], ignore_index=True))


def as_tsv(text):
    return table_of(text).to_csv(index=False, sep="\t").encode("utf-8")


def as_xlsx(text, date_cells=True):
    """The register as a workbook: IDs as text cells; dates as real spreadsheet date cells when asked."""

    table = table_of(text)
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(list(table.columns))
    for row in table.to_dict("records"):
        cells = []
        for column, value in row.items():
            if date_cells and "Date" in column and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                cells.append(pd.Timestamp(value).to_pydatetime().date())
            else:
                cells.append(value or None)
        sheet.append(cells)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def upload(content, name):
    return (io.BytesIO(content if isinstance(content, bytes) else content.encode("utf-8")), name)


def flat(page):
    """Page text without tags, embedded images, or repeated spaces."""

    page = re.sub(r'src="data:[^"]*"', "", page)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


def overview_block(page):
    """The text of the surveillance overview block of a results page."""

    page = re.sub(r'src="data:[^"]*"', "", page)
    start = page.index('class="sv"')
    return flat(page[start:page.index('sv-footer"', start) + 1500])


def form_state(page):
    """{field name: current value} of the review form: the token, every select, every hidden mapping input.

    Posting this dictionary is what pressing Update review or Run analysis sends for those fields.
    """

    state = {}
    for name, body in re.findall(r'<select name="([^"]+)"[^>]*>(.*?)</select>', page, re.S):
        chosen = re.search(r'<option value="([^"]*)"\s+selected', body)
        if chosen and chosen.group(1):
            state[name] = html.unescape(chosen.group(1))
    for name, value in re.findall(r'<input type="hidden" name="((?:token|map_|intended_mode)[^"]*)" value="([^"]*)"', page):
        state[name] = value
    return state


class RouteCase(unittest.TestCase):
    """Drives the ordinary upload -> review -> run -> download routes with the fake aligner."""

    reference = REFERENCE

    @classmethod
    def start_patches(cls):
        cls.patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": ""}),
                       patch("align_sequences.shutil.which", return_value="mafft"),
                       patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(cls.reference))]
        for item in cls.patches:
            item.start()
        cls.client = app.test_client()

    @classmethod
    def stop_patches(cls):
        for item in cls.patches:
            item.stop()
        STAGED.clear()

    @classmethod
    def setUpClass(cls):
        cls.start_patches()

    @classmethod
    def tearDownClass(cls):
        cls.stop_patches()

    @classmethod
    def review(cls, files=None, mode="auto", **fields):
        """POST /review; `files` go to the automatic box, keyword fields are form fields (file_<role> or text)."""

        data = {"intended_mode": mode, **fields}
        if files:
            data["files"] = files
        return cls.client.post("/review", data=data, content_type="multipart/form-data").get_data(as_text=True)

    @classmethod
    def run_analysis(cls, review_page, **fields):
        """POST /run with the review form as the page shows it (plus any changed fields)."""

        with redirect_stdout(io.StringIO()):
            return cls.client.post("/run", data={**form_state(review_page), **fields}).get_data(as_text=True)

    def assert_ready(self, review_page):
        """The review says the files can be analyzed; a failure shows the review's problems, not the whole page."""

        problems = [flat(item) for item in re.findall(r'<ul class="problems">(.*?)</ul>', review_page, re.S)]
        self.assertTrue("Ready to analyze" in review_page, f"the review is not ready: {problems}")

    @classmethod
    def download(cls, page, name):
        found = re.search(r"/results/([A-Za-z0-9_-]+)/surveillance_overview\.csv", page)
        if found is None:  # the run did not reach the results page: show why
            error = re.search(r'<section class="error"[^>]*>(.*?)</section>', page, re.S)
            raise AssertionError("no results page: " + (flat(error.group(1)) if error else "no overview download link"))
        return cls.client.get(f"/results/{found.group(1)}/{name}")

    @classmethod
    def overview_csv(cls, page):
        return pd.read_csv(io.BytesIO(cls.download(page, "surveillance_overview.csv").data), dtype=str,
                           keep_default_na=False)


def cohort_files(register=COHORT, register_name="lab_accessions_feb.csv", reference=True):
    """The second cohort as uploads: register, its five sequences, their metadata, and (optionally) the reference."""

    files = [upload(register, register_name), upload(GENOMES, "isolate_genomes.fasta"),
             upload(SHEET, "isolate_sheet.csv")]
    return files + ([upload(REFERENCE_FASTA, "ref_backbone.fasta")] if reference else [])


def pooled_files(register, register_name="lab_accessions_feb.csv"):
    """A register with the pooled variant table and its reference (no alignment needed: a fast run)."""

    return [upload(register, register_name), upload(POOLED_CALLS, "pool_calls.csv"),
            upload(REFERENCE_FASTA, "ref_backbone.fasta")]


def summary_values(table):
    """{card label: value} of the individual summary rows of an overview CSV."""

    rows = table[table["Record_Type"].eq("summary") & table["Sample_Kind"].eq("individual")]
    return dict(zip(rows["Metric"], rows["Value"]))


def composition(table, record="genotype_composition"):
    """{genotype: (numerator, denominator)} of an overview CSV (the typing-coverage row is left out)."""

    rows = table[table["Record_Type"].eq(record) & table["Metric"].ne("Typing coverage")]
    return {row["Metric"]: (row["Numerator"], row["Denominator"]) for row in rows.to_dict("records")}
