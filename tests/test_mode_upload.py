"""Mode-specific upload fields: declared roles, conflicts, and each analysis mode.

MAFFT is mocked with tests/fake_mafft.py and GeoNames is disabled, so these
tests check the upload and review behavior, not the external tools. Mode
switching in the browser (JavaScript) was checked separately in a browser.
"""

import io
import os
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402

from app import STAGED, UPLOAD_FIELDS, app  # noqa: E402
from genomics.input_inspection import apply_declared_role, empty_info  # noqa: E402

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "integrated"
REFERENCE = (EXAMPLE / "synthetic_reference.fasta").read_text(encoding="utf-8").split("\n", 1)[1].replace("\n", "")
_SAMPLES = pd.read_csv(EXAMPLE / "synthetic_pooled_snvs.csv").drop_duplicates("Sample_ID")
# Pooled metadata must list every pooled sample (an existing review rule).
POOLED_METADATA = _SAMPLES.assign(Genome_Coverage_Percent=95)[
    ["Sample_ID", "Collection_Date", "Location_Name", "Genome_Coverage_Percent"]].to_csv(index=False).encode()


def example(name):
    return (io.BytesIO((EXAMPLE / name).read_bytes()), name)


def token_of(page):
    match = re.search(r'name="token" value="([^"]+)"', page)
    return match.group(1) if match else None


class ModeUploadTest(unittest.TestCase):
    def setUp(self):
        patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": ""}),
                   patch("align_sequences.shutil.which", return_value="mafft"),
                   patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE))]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(STAGED.clear)
        self.client = app.test_client()

    def review(self, mode, **fields):
        data = {"intended_mode": mode}
        for key, value in fields.items():
            data[key] = value if isinstance(value, list) else [value]
        page = self.client.post("/review", data=data, content_type="multipart/form-data").get_data(as_text=True)
        return page, token_of(page)

    def run_reviewed(self, token):
        with redirect_stdout(io.StringIO()):
            return self.client.post("/run", data={"token": token}).get_data(as_text=True)

    # Page --------------------------------------------------------------------------
    def test_home_shows_the_automatic_box_and_hides_mode_fields(self):
        page = self.client.get("/").get_data(as_text=True)
        # The automatic box is shown (not hidden); Auto-detect has no hint of its own since ruling (g) of group A.
        self.assertIn('data-modes="auto" data-status="{&#34;auto&#34;: &#34;optional&#34;}" >', page)
        # Ruling (d), design A step 4: the box is no longer `required` (a register alone can be uploaded); an empty
        # upload gets the server's message (test_an_upload_with_no_file_gets_a_plain_message).
        self.assertIn('id="files" type="file" name="files" multiple accept=', page)
        for field in UPLOAD_FIELDS:
            self.assertIn(f'name="file_{field["role"]}"', page)
        # Mode fields start hidden and are not required while Automatic detection is chosen.
        fasta_block = page[page.index('data-modes="individual combined"'):]
        self.assertIn("hidden", fasta_block[:fasta_block.index(">")])
        self.assertNotIn('name="file_fasta" accept=".fasta,.fa,.fna,.gz" multiple required', page)
        self.assertIn("<summary>More optional files</summary>", page)
        self.assertIn("Raw FASTQ reads are not accepted", page)
        self.assertIn("same verified reference", page)
        self.assertIn("Kept but not uploaded for this data type", page)  # the switching script

    def test_required_and_optional_status_per_mode(self):
        status = {field["role"]: field["modes"] for field in UPLOAD_FIELDS}
        self.assertEqual(status["fasta"], {"individual": "required", "combined": "required"})
        self.assertEqual(status["metadata"], {"individual": "required", "combined": "required"})
        self.assertEqual(status["reference"], {"individual": "optional", "pooled": "recommended", "combined": "required"})
        self.assertEqual(status["snv"], {"pooled": "required", "combined": "required"})
        for role in ["pooled_metadata", "positions", "masked_sites", "signatures"]:
            self.assertEqual(status[role], {"pooled": "optional", "combined": "optional"})
        # Design A step 4: the register is optional in every mode, Auto-detect included, and no longer hidden
        # under "More optional files".
        self.assertEqual(status["register"], {"auto": "optional", "individual": "optional", "pooled": "optional",
                                              "combined": "optional"})
        advanced = {field["role"] for field in UPLOAD_FIELDS if field.get("advanced")}
        self.assertEqual(advanced, {"masked_sites", "signatures"})

    # Design A step 4: the register field in Auto-detect -------------------------------
    def register_block(self, page):
        """(the register group from its opening tag to the field, the register field from its opening tag on)."""

        start = page.index('class="field-group g-register"')
        field = page.rindex('<div class="upload-field"', 0, page.index('id="file_register"'))
        return page[start:field], page[field:]

    def test_register_field_is_visible_in_auto_detect(self):
        page = self.client.get("/").get_data(as_text=True)
        group, field = self.register_block(page)
        # One name and one "optional" (repair review S-1, ruling g): no group heading, no "(optional)" in the label.
        self.assertNotIn("<h3>", group)
        self.assertNotIn("hidden", group[:group.index(">")])
        self.assertIn('data-modes="auto individual pooled combined"', group)
        self.assertNotIn("hidden", field[:field.index(">")])
        self.assertIn('<label for="file_register">Surveillance sample register</label>', field[:600])
        self.assertIn('<span class="level optional" data-badge>Optional</span>', field[:600])
        self.assertNotIn("required", re.search(r'<input id="file_register"[^>]*>', field).group(0))
        # Not inside a closed "More optional files" disclosure.
        self.assertNotIn("advanced-inputs", page[page.index('class="field-group g-register"'):page.index('id="file_register"')])
        self.assertIn("On its own it gives only the specimen overview; sequences or a variant table add the detailed "
                      "analyses.", page)
        self.assertNotIn("Not needed for any existing analysis", page)
        # The format list no longer says the field appears only after choosing a data type.
        self.assertNotIn("shown after you choose a data type", page)
        self.assertIn("upload it in the register field, or choose “Surveillance sample register” for it in the "
                      "review; you then choose its columns there.", page)

    def test_the_auto_box_is_not_required_and_its_badge_says_so_truthfully(self):
        # Critique S4 / ruling (d): no `required` in the HTML (the script reads data-status and leaves it off),
        # and a badge that is true for an upload of a register alone.
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="files" type="file" name="files" multiple accept=', page)
        box = page[page.rindex('<div class="upload-field"', 0, page.index('id="files"')):page.index('id="files"')]
        self.assertIn("data-status=", box)
        self.assertIn("&#34;auto&#34;: &#34;optional&#34;", box)
        # Repair browser S1: shorter than "Required unless you upload a register" (which squeezed the label at
        # 360 px) and still true.
        self.assertIn('<span class="level required">Required without a register</span>', box)
        self.assertNotIn("data-badge", box)  # the script does not rewrite this badge

    def test_v_a1_register_field_alone_reaches_review(self):
        # Rule V-A1 (design step 2) through the register field shown in Auto-detect.
        register = (EXAMPLE.parent / "surveillance" / "synthetic_surveillance_register.csv").read_bytes()
        page, token = self.review("auto", file_register=(io.BytesIO(register), "lab.csv"))
        self.assertIsNotNone(token)
        self.assertIn("Ready to analyze", page)
        self.assertIn("lab.csv (surveillance sample register): This register alone gives the Surveillance overview "
                      "only", page)
        self.assertNotIn("disabled>Run analysis", page)

    def test_an_upload_with_no_file_gets_a_plain_message(self):
        # The browser no longer stops an empty Auto-detect upload, so the server says what to do.
        response = self.client.post("/review", data={"intended_mode": "auto"}, content_type="multipart/form-data")
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Choose one or more files to upload. Uploaded files are kept for 30 minutes while you review "
                      "them.", page)
        self.assertIn('id="upload-form"', page)  # the upload step again
        self.assertIsNone(token_of(page))
        # Repair review S-6: nothing was analyzed, so the box does not say that an analysis failed.
        self.assertIn("<strong>The files were not reviewed.</strong>", page)
        self.assertNotIn("Analysis could not be completed", page)

    def test_run_waits_when_the_slot_is_taken_and_keeps_the_files(self):
        # Critique S7: the busy case of /run, which the extraction of the run step must keep.
        import app as app_module
        page, token = self.review("pooled", file_snv=example("synthetic_pooled_snvs.csv"))
        self.assertTrue(app_module.ANALYSIS_SLOT.acquire(blocking=False))
        try:
            busy = self.run_reviewed(token)
        finally:
            app_module.ANALYSIS_SLOT.release()
        self.assertIn("Another analysis is running on this server. Your files are still here: wait a minute, then "
                      "try again.", busy)
        self.assertEqual(token_of(busy), token)
        self.assertIn("9 pooled samples analyzed", self.run_reviewed(token))

    def test_a_chosen_mode_is_shown_again_after_going_back(self):
        page = self.client.post("/back", data={"target": "upload", "intended_mode": "pooled"}).get_data(as_text=True)
        self.assertIn('value="pooled" checked', page)
        self.assertIn('name="file_snv" accept=".csv,.tsv,.txt,.xlsx,.vcf,.gz" multiple required', page)
        self.assertNotIn('id="files" type="file" name="files" multiple required', page)

    # No files ----------------------------------------------------------------------
    def test_no_files_in_any_mode_is_a_clear_message(self):
        for mode in ["auto", "individual", "pooled", "combined"]:
            page, token = self.review(mode)
            self.assertIn("Choose one or more files to upload", page)
            self.assertIsNone(token)

    # Individual (Sprint 2) -----------------------------------------------------------
    def test_individual_required_files_only(self):
        page, token = self.review("individual", file_fasta=example("synthetic_individual_sequences.fasta"),
                                  file_metadata=example("synthetic_individual_metadata.csv"))
        self.assertEqual(page.count("Wrong type? Use this file as"), 2)
        self.assertNotIn("uploaded as:", page)
        self.assertIn('<option value="fasta" selected>Individual sequences</option>', page)
        self.assertIn("recognized as <strong>individual pathogen sequences</strong>", page)
        self.assertIn("Ready to analyze", page)
        self.assertIn("5 sequences", page)
        self.assertNotIn("disabled>Run analysis", page)
        result = self.run_reviewed(token)
        self.assertIn("Pairwise comparisons:</strong> 6", result)
        self.assertIn("Individual Pathogen Sequences", result)

    def test_individual_with_the_optional_reference(self):
        page, token = self.review("individual", file_fasta=example("synthetic_individual_sequences.fasta"),
                                  file_metadata=example("synthetic_individual_metadata.csv"),
                                  file_reference=example("synthetic_reference.fasta"))
        self.assertEqual(page.count("Wrong type? Use this file as"), 3)
        result = self.run_reviewed(token)
        self.assertIn("4 placed on the reference genome", result)

    # Pooled (Sprint 3) ---------------------------------------------------------------
    def test_pooled_required_only_and_with_optional_files(self):
        page, token = self.review("pooled", file_snv=example("synthetic_pooled_snvs.csv"))
        self.assertIn("recognized as <strong>pooled sequencing data</strong>", page)
        result = self.run_reviewed(token)
        self.assertIn("9 pooled samples analyzed", result)
        self.assertIn("Exploratory alternative", result)  # no A/C/G/T counts: not the paper's PCoA
        page, token = self.review("pooled", file_snv=example("synthetic_pooled_snvs.csv"),
                                  file_reference=example("synthetic_reference.fasta"),
                                  file_pooled_metadata=(io.BytesIO(POOLED_METADATA), "pooled_meta.csv"),
                                  file_positions=example("synthetic_pooled_base_counts.csv"),
                                  file_signatures=example("synthetic_variant_signatures.csv"))
        self.assertEqual(page.count("Wrong type? Use this file as"), 5)
        result = self.run_reviewed(token)
        self.assertIn("Paper method: Yue-Clayton PCoA", result)

    # Combined (Sprint 2 + 3) -----------------------------------------------------------
    def test_combined_mode_reports_missing_files_and_runs_with_all(self):
        page, _ = self.review("combined", file_fasta=example("synthetic_individual_sequences.fasta"),
                              file_metadata=example("synthetic_individual_metadata.csv"),
                              file_snv=example("synthetic_pooled_snvs.csv"))
        self.assertIn("Not found for individual and pooled data: reference genome FASTA", page)
        page, token = self.review("combined", file_fasta=example("synthetic_individual_sequences.fasta"),
                                  file_metadata=example("synthetic_individual_metadata.csv"),
                                  file_reference=example("synthetic_reference.fasta"),
                                  file_snv=example("synthetic_pooled_snvs.csv"),
                                  file_positions=example("synthetic_pooled_base_counts.csv"))
        self.assertIn("recognized as <strong>individual and pooled data</strong>", page)
        result = self.run_reviewed(token)
        self.assertIn("2 variants observed in both sources", result)
        self.assertIn('id="shared-variant-example"', result)

    # Wrong or ambiguous roles ----------------------------------------------------------
    def test_a_file_in_the_wrong_field_is_a_conflict_not_a_guess(self):
        page, _ = self.review("individual", file_fasta=example("synthetic_individual_metadata.csv"),
                              file_metadata=example("synthetic_individual_sequences.fasta"))
        self.assertEqual(page.count("but the contents look like"), 2)  # one plain question per file
        self.assertIn("Uploaded as &#39;Individual sequences (FASTA)&#39;, but the content looks like", page)
        self.assertIn("Say what this file contains", page)
        self.assertIn("disabled>Run analysis", page)

    def test_declared_role_is_kept_when_the_content_fits(self):
        # A one-sequence FASTA described as a reference would be detected as the
        # reference; uploaded in the reference field it is simply kept.
        info = apply_declared_role({**empty_info("x.fasta"), "kind": "FASTA", "candidates": ["reference", "fasta"]},
                                   "fasta")
        self.assertEqual((info["suggested_role"], info["role_status"]), ("fasta", "declared"))
        info = apply_declared_role({**empty_info("x.csv"), "kind": "table", "candidates": ["snv"]}, "metadata")
        self.assertEqual((info["suggested_role"], info["role_status"]), (None, "conflict"))
        page, _ = self.review("pooled", file_reference=example("synthetic_reference.fasta"),
                              file_snv=example("synthetic_pooled_snvs.csv"))
        self.assertEqual(page.count("Wrong type? Use this file as"), 2)

    def test_ambiguous_files_in_the_automatic_box_still_need_a_choice(self):
        lone = (io.BytesIO(b">S1 sample\nACGTACGTACGTACGTACGT\n"), "one.fasta")
        page, _ = self.review("auto", files=[lone])
        self.assertIn("One sequence: is it the reference genome or one individual sequence?", page)
        self.assertIn("could be the reference genome or a single individual sequence", page)
        # The same file in a role field is not ambiguous.
        page, _ = self.review("individual", file_reference=(io.BytesIO(b">S1 sample\nACGTACGTACGTACGTACGT\n"), "one.fasta"))
        self.assertIn("Wrong type? Use this file as", page)
        self.assertNotIn("is it the reference genome or one individual sequence", page)

    def test_automatic_box_and_role_fields_are_combined(self):
        page, token = self.review("auto", files=[example("synthetic_individual_sequences.fasta")],
                                  file_metadata=example("synthetic_individual_metadata.csv"))
        self.assertEqual(page.count("Wrong type? Use this file as"), 2)
        self.assertIn("recognized as <strong>individual pathogen sequences</strong>", page)


if __name__ == "__main__":
    unittest.main()
