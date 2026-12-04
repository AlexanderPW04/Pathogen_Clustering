"""Saved studies: corrections and replacements of scientific files, their preview, and the analysis of a revision.

Every case goes through the import service with files (stage_batch / commit_batch / import_batch) or the web
routes; rows are inserted directly only to imitate data that was committed before corrections existed. The files
are the invented ones in tests/fixtures/surveillance and variants of them built here. Expected values are written
in the assertions. MAFFT is the project's fake (tests/fake_mafft.py) and GeoNames is switched off.
"""

import html
import io
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pandas as pd
from sqlalchemy import func, select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_mafft import make_fake_mafft  # noqa: E402
from test_studies import PASSWORD, StudyCase  # noqa: E402,F401

import app as web  # noqa: E402
import study_views  # noqa: E402
from studies.assembly import NO_INPUTS, assemble  # noqa: E402
from studies.ingest import ImportRefused, commit_batch, import_batch, restage_batch, stage_batch  # noqa: E402
from studies.models import (AnalysisRun, Artifact, DatasetRevision, ImportBatch, InputSupersession,  # noqa: E402
                            Report, SequenceRecord)
from studies.state import INTERRUPTED, freshness  # noqa: E402

FOLDER = Path(__file__).resolve().parent / "fixtures" / "surveillance"
EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "integrated"
GENOMES = (FOLDER / "harbor_isolate_genomes.fasta").read_text(encoding="utf-8")
SHEET = (FOLDER / "harbor_isolate_sheet.csv").read_text(encoding="utf-8")
REFERENCE_FASTA = (FOLDER / "harbor_backbone_reference.fasta").read_text(encoding="utf-8")
CALLS = (FOLDER / "harbor_pooled_calls.csv").read_text(encoding="utf-8")
COHORT = (FOLDER / "harbor_accessions_register.csv").read_text(encoding="utf-8")
REFERENCE = REFERENCE_FASTA.split("\n", 1)[1].replace("\n", "")
DEPTH = ("Sample_ID,Reference_ID,Position,Depth\n"
         "PL-0901-a,TESTREF-HARBOR,21,400\nPL-0901-a,TESTREF-HARBOR,64,500\n"
         "PL-0901-b,TESTREF-HARBOR,21,400\nPL-0901-b,TESTREF-HARBOR,64,480\n")
SITES_VCF = ("##fileformat=VCFv4.2\n##contig=<ID=TESTREF-HARBOR,length=130>\n"
             "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
             "TESTREF-HARBOR\t21\t.\tT\tC\t.\tPASS\tDP=400;AF={frequency}\n"
             "TESTREF-HARBOR\t64\t.\tC\tT\t.\tPASS\tDP=500;AF=0.1\n")
SOURCE = "HARBOR-LIMS"


def records_of(fasta):
    """{record ID: (description line, sequence)} of a FASTA text."""

    found = {}
    for block in fasta.strip().split(">")[1:]:
        header, *lines = block.splitlines()
        found[header.split()[0]] = (header, "".join(lines))
    return found


def fasta_of(records, only=None, width=None):
    lines = []
    for record_id, (header, sequence) in records.items():
        if only is None or record_id in only:
            pieces = [sequence] if not width else [sequence[i:i + width] for i in range(0, len(sequence), width)]
            lines += [">" + header] + pieces
    return "\n".join(lines) + "\n"


def with_base(fasta, record_id, position, base):
    """The FASTA with one base of one record changed (a corrected sequence)."""

    records = records_of(fasta)
    header, sequence = records[record_id]
    records[record_id] = (header, sequence[:position] + base + sequence[position + 1:])
    return records


def table(text):
    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)


def csv(frame):
    return frame.to_csv(index=False)


def xlsx(frame):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(list(frame.columns))
    for row in frame.itertuples(index=False):
        sheet.append(list(row))
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def data(value):
    return value if isinstance(value, bytes) else value.encode("utf-8")


class CorrectionCase(StudyCase):
    """A study plus short helpers that stage and commit batches of files."""

    first_files = [(GENOMES, "genomes.fasta"), (SHEET, "sheet.csv"), (REFERENCE_FASTA, "backbone.fasta", "reference"),
                   (CALLS, "calls.csv"), (DEPTH, "depth.csv", "positions")]

    def stage(self, key, files, mode="add", snapshot="2026-11-20", channel="cli", **options):
        files = [(data(item[0]),) + tuple(item[1:]) for item in files]
        return stage_batch(self.db, self.store, self.study_id, self.owner_id, SOURCE, key, "delta", snapshot, files,
                           channel, scientific_mode=mode, **options)

    def row(self, batch_id):
        with self.db.session() as session:
            return session.get(ImportBatch, batch_id)

    def send(self, key, files, mode="add", **options):
        """Stage and, when the preview accepts the batch, commit. Returns (batch id, status, messages as text)."""

        if mode != "add":
            options.setdefault("note", "corrected by the laboratory")
        batch_id = self.stage(key, files, mode, **options)
        batch = self.row(batch_id)
        if batch.status != "staged":
            return batch_id, batch.status, " | ".join(batch.summary["problems"] + batch.summary["conflicts"])
        status, message = commit_batch(self.db, self.store, batch_id)
        return batch_id, status, message

    def inputs(self, revision):
        with self.db.session() as session:
            return assemble(session, self.store, self.study_id, revision)

    def file_of(self, files, role):
        return [content.decode("utf-8") for content, _, file_role in files if file_role == role]

    def artifact_id(self, name):
        with self.db.session() as session:
            return session.scalars(select(Artifact.id).join(ImportBatch, Artifact.batch_id == ImportBatch.id)
                                   .where(Artifact.filename == name, ImportBatch.status == "committed")
                                   .order_by(Artifact.id.desc())).first()

    def revisions(self):
        return self.count(DatasetRevision)

    def first_batch(self):
        batch_id, status, message = self.send("files-1", self.first_files)
        self.assertEqual(status, "committed", message)
        return batch_id


class RecordCorrectionTest(CorrectionCase):
    """A corrected record of each kind: refused as new data, accepted as a correction, other records kept."""

    def check_correction(self, files, expected_id):
        """Common steps; returns (inputs of revision 2, manifest of revision 1 as it was before the correction)."""

        self.first_batch()
        before = self.inputs(1)[2]
        _, status, message = self.send("fix-as-new-data", files)
        self.assertEqual(status, "rejected")
        self.assertIn(expected_id, message)
        self.assertIn("already in the study with different content", message)
        self.assertIn("batch files-1, revision 1", message)
        self.assertIn("stage these files again as a correction", message)
        self.assertEqual(self.revisions(), 1)
        _, status, message = self.send("fix-1", files, mode="correct")
        self.assertEqual(status, "committed", message)
        self.assertIn("1 corrected", message)
        files_2, problems, manifest = self.inputs(2)
        self.assertEqual(problems, [])
        again = self.inputs(1)[2]
        self.assertEqual(again, before)  # the earlier revision resolves exactly as before
        self.assertEqual(again["inputs_digest"], before["inputs_digest"])
        self.assertNotEqual(manifest["inputs_digest"], before["inputs_digest"])
        return files_2, manifest

    def test_a_corrected_sequence_record(self):
        corrected = with_base(GENOMES, "ISO-KX0103", 0, "A")
        files, manifest = self.check_correction([(fasta_of(corrected, only={"ISO-KX0103"}), "kx0103_fixed.fasta")],
                                                "ISO-KX0103")
        assembled = records_of(self.file_of(files, "fasta")[0])
        self.assertEqual(sorted(assembled), sorted(records_of(GENOMES)))  # every record, each once
        self.assertEqual(assembled["ISO-KX0103"][1], corrected["ISO-KX0103"][1])
        for record_id in ["ISO-000417", "ISO-KX0102", "ISO-KX0104", "ISO-KX0105"]:
            self.assertEqual(assembled[record_id], records_of(GENOMES)[record_id])
        original = next(item for item in manifest["files"] if item["name"] == "genomes.fasta")
        self.assertEqual((original["units"], original["used"]), (5, 4))
        self.assertEqual(original["excluded"], [{"unit": "ISO-KX0103", "reason": "corrected by the laboratory",
                                                 "batch": "fix-1", "revision": 2}])
        self.assertEqual(self.count(SequenceRecord), 8)  # five sequences and three libraries; the correction adds none

    def test_a_corrected_metadata_row(self):
        sheet = table(SHEET)
        sheet.loc[sheet["Accession"].eq("ISO-KX0104"), "Collection_Date"] = "2027-02-11"
        files, _ = self.check_correction([(csv(sheet[sheet["Accession"].eq("ISO-KX0104")]), "sheet_fix.csv",
                                           "metadata")], "ISO-KX0104")
        assembled = table(self.file_of(files, "metadata")[0]).set_index("Accession")
        self.assertEqual(len(assembled), 5)
        self.assertEqual(assembled.loc["ISO-KX0104", "Collection_Date"], "2027-02-11")
        self.assertEqual(assembled.loc["ISO-KX0103", "Collection_Date"], "2027-02-09")

    def test_one_corrected_library_of_a_variant_table(self):
        calls = table(CALLS)
        library = calls[calls["Sample_ID"].eq("PL-0901-b")].copy()
        library = library[library["Position"].ne("97")]  # the re-call no longer reports this site
        library.loc[library["Position"].eq("21"), ["Alt_Frequency", "Alt_Depth"]] = ["0.3000", "120"]
        files, manifest = self.check_correction([(csv(library), "pl0901b_recall.csv")], "PL-0901-b")
        tables = [table(text) for text in self.file_of(files, "snv")]
        combined = pd.concat(tables)
        self.assertEqual(sorted(combined["Sample_ID"].unique()), ["PL-0901-a", "PL-0901-b", "PL-0902-a"])
        recalled = combined[combined["Sample_ID"].eq("PL-0901-b")]
        self.assertEqual(sorted(recalled["Position"]), ["21", "64"])  # no stale row of the earlier call
        self.assertEqual(recalled.set_index("Position").loc["21", "Alt_Frequency"], "0.3000")
        self.assertEqual(len(combined[combined["Sample_ID"].eq("PL-0901-a")]), 3)
        original = next(item for item in manifest["files"] if item["name"] == "calls.csv")
        self.assertEqual((original["units"], original["used"]), (3, 2))

    def test_corrected_depth_rows(self):
        depth = table(DEPTH)
        library = depth[depth["Sample_ID"].eq("PL-0901-b")].copy()
        library.loc[library["Position"].eq("64"), "Depth"] = "520"
        files, _ = self.check_correction([(csv(library), "depth_fix.csv", "positions")], "PL-0901-b|TESTREF-HARBOR")
        assembled = table(self.file_of(files, "positions")[0])
        self.assertEqual(len(assembled), 4)
        rows = assembled[assembled["Sample_ID"].eq("PL-0901-b")].set_index("Position")
        self.assertEqual((rows.loc["21", "Depth"], rows.loc["64", "Depth"]), ("400", "520"))


class RepeatTest(CorrectionCase):
    def test_a_record_active_in_two_files_is_corrected_in_both(self):
        records = records_of(GENOMES)
        first = fasta_of(records, only={"ISO-000417", "ISO-KX0102", "ISO-KX0103"})
        cumulative = fasta_of(records, only={"ISO-000417", "ISO-KX0102", "ISO-KX0103", "ISO-KX0104"})
        self.assertEqual(self.send("week-1", [(first, "export.fasta")])[1], "committed")
        batch_id, status, message = self.send("week-2", [(cumulative, "export.fasta")])
        self.assertEqual(status, "committed", message)  # three unchanged records repeat, one is new
        counts = self.row(batch_id).summary["scientific"]["counts"]
        self.assertEqual((counts["identical"], counts["new"], counts["conflicts"]), (3, 1, 0))
        self.assertEqual(self.count(SequenceRecord), 4)
        self.assertEqual(len(records_of(self.file_of(self.inputs(2)[0], "fasta")[0])), 4)  # never counted twice
        corrected = with_base(GENOMES, "ISO-KX0102", 5, "T")
        _, status, message = self.send("fix", [(fasta_of(corrected, only={"ISO-KX0102"}), "fix.fasta")], mode="correct")
        self.assertEqual(status, "committed", message)
        self.assertEqual(self.count(InputSupersession), 2)  # the old version was active in both exports
        files, problems, manifest = self.inputs(3)
        assembled = records_of(self.file_of(files, "fasta")[0])
        self.assertEqual(problems, [])
        self.assertEqual(len(assembled), 4)
        self.assertEqual(assembled["ISO-KX0102"][1], corrected["ISO-KX0102"][1])
        used = {item["name"] + str(item["revision"]): item["used"] for item in manifest["files"]}
        self.assertEqual(used, {"export.fasta1": 2, "export.fasta2": 1, "fix.fasta3": 1})

    def test_other_bytes_with_identical_records_change_nothing(self):
        self.first_batch()
        sheet = table(SHEET)
        reordered = sheet[list(reversed(sheet.columns))].iloc[::-1]
        rewrapped = fasta_of(records_of(GENOMES), width=40).replace("\n", "\r\n")
        for key, files in [("same-records-other-bytes", [(rewrapped, "genomes_wrapped.fasta"),
                                                          (xlsx(reordered), "sheet.xlsx", "metadata")]),
                           ("same-calls-other-order", [(csv(table(CALLS).iloc[::-1]), "calls_resorted.csv")])]:
            _, status, message = self.send(key, files)
            self.assertEqual(status, "no-op", message)
        self.assertEqual(self.revisions(), 1)
        self.assertEqual(self.count(SequenceRecord), 8)

    def test_a_repeated_correction_is_a_no_op_under_the_same_and_a_new_key(self):
        self.first_batch()
        fix = [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}), "fix.fasta")]
        self.assertEqual(self.send("fix-1", fix, mode="correct")[1], "committed")
        digest = self.inputs(2)[2]["inputs_digest"]
        self.assertEqual(self.send("fix-1", fix, mode="correct")[1], "no-op")
        self.assertEqual(self.send("fix-1-again", fix, mode="correct")[1], "no-op")
        self.assertEqual((self.revisions(), self.count(InputSupersession)), (2, 1))
        self.assertEqual(self.inputs(2)[2]["inputs_digest"], digest)

    def test_the_same_batch_key_with_another_declaration_is_a_conflict(self):
        self.first_batch()
        fix = [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}), "fix.fasta")]
        self.assertEqual(self.send("fix-1", fix, mode="correct")[1], "committed")
        _, status, message = self.send("fix-1", fix)  # the same files as new data under the used key
        self.assertEqual(status, "rejected")
        self.assertIn("already used for different content", message)
        self.assertIn("new batch key", message)


class ReplaceTest(CorrectionCase):
    def vcf(self, frequency="0.2"):
        return SITES_VCF.format(frequency=frequency)

    def libraries(self, revision):
        files, problems, manifest = self.inputs(revision)
        self.assertEqual(problems, [])
        return [name for _, name, role in files if role == "snv"], manifest

    def test_a_renamed_file_sent_as_a_correction_never_leaves_two_libraries(self):
        self.assertEqual(self.send("run-1", [(self.vcf(), "WW-0412.vcf")])[1], "committed")
        self.assertEqual(self.row(1).summary["scientific"]["file_name_ids"], ["WW-0412"])  # ID taken from the name
        _, status, message = self.send("recall", [(self.vcf("0.25"), "WW-0412_recall.vcf")], mode="correct")
        self.assertEqual(status, "rejected")
        self.assertIn("these are new records, not corrections", message)
        self.assertIn("replace the earlier file", message)
        self.assertEqual(self.libraries(1)[0], ["WW-0412.vcf"])
        batch_id, status, message = self.send("recall-2", [(self.vcf("0.25"), "WW-0412_recall.vcf")], mode="replace",
                                              replaces=[self.artifact_id("WW-0412.vcf")])
        self.assertEqual(status, "committed", message)
        names, manifest = self.libraries(2)
        self.assertEqual(names, ["WW-0412_recall.vcf"])  # exactly one library is active
        retired = next(item for item in manifest["files"] if item["name"] == "WW-0412.vcf")
        self.assertEqual((retired["used"], retired["excluded_count"]), (0, 1))
        self.assertIn("replaced as a whole", retired["excluded"][0]["reason"])
        self.assertEqual(self.row(batch_id).summary["scientific"]["withdrawn"], [{"role": "snv", "unit": "WW-0412.vcf"}])

    def test_a_replacement_needs_a_selected_file_and_a_note(self):
        self.assertEqual(self.send("run-1", [(self.vcf(), "WW-0412.vcf")])[1], "committed")
        _, status, message = self.send("recall", [(self.vcf("0.25"), "WW-0412.vcf")], mode="replace")
        self.assertEqual(status, "rejected")
        self.assertIn("Select the earlier file(s) this batch replaces", message)  # never matched by file name
        _, status, message = self.send("recall-2", [(self.vcf("0.25"), "WW-0412.vcf")], mode="replace", note=" ",
                                       replaces=[self.artifact_id("WW-0412.vcf")])
        self.assertEqual(status, "rejected")
        self.assertIn("needs a short note saying why", message)

    def test_a_replacement_without_upload_withdraws_a_file_and_lists_what_leaves(self):
        self.first_batch()
        calls = table(CALLS)
        extra = calls[calls["Sample_ID"].eq("PL-0902-a")].assign(Sample_ID="PL-0903-a")
        self.assertEqual(self.send("run-2", [(csv(extra), "calls_run2.csv")])[1], "committed")
        batch_id = self.stage("withdraw", [], mode="replace", note="contaminated run",
                              replaces=[self.artifact_id("calls_run2.csv")])
        batch = self.row(batch_id)
        self.assertEqual(batch.status, "staged", batch.summary)
        science = batch.summary["scientific"]
        self.assertEqual(science["withdrawn"], [{"role": "snv", "unit": "PL-0903-a"}])
        self.assertEqual(science["retired"][0]["file"], "calls_run2.csv")
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")
        names, manifest = self.libraries(3)
        self.assertEqual(names, ["calls.csv"])
        self.assertEqual(self.libraries(2)[0], ["calls.csv", "calls_run2.csv"])  # the earlier revision keeps both

    def test_a_replacement_with_some_libraries_lists_the_ones_only_in_the_replaced_file(self):
        self.first_batch()
        calls = table(CALLS)
        smaller = calls[calls["Sample_ID"].ne("PL-0902-a")].copy()
        smaller.loc[smaller["Sample_ID"].eq("PL-0901-a") & smaller["Position"].eq("21"), "Alt_Frequency"] = "0.2100"
        batch_id, status, message = self.send("new-export", [(csv(smaller), "calls_v2.csv")], mode="replace",
                                              replaces=[self.artifact_id("calls.csv")])
        self.assertEqual(status, "committed", message)
        self.assertEqual(self.row(batch_id).summary["scientific"]["withdrawn"], [{"role": "snv", "unit": "PL-0902-a"}])
        files = self.inputs(2)[0]
        self.assertEqual(sorted(table(self.file_of(files, "snv")[0])["Sample_ID"].unique()), ["PL-0901-a", "PL-0901-b"])

    def test_a_library_inside_a_whole_file_can_only_be_changed_by_replacing_that_file(self):
        self.assertEqual(self.send("run-1", [(self.vcf(), "WW-0412.vcf")])[1], "committed")
        row = "WW-0412,TESTREF-HARBOR,21,T,C,0.3,400,120\n"
        as_table = "Sample_ID,Reference_Genome,Position,Ref,Alt,Alt_Frequency,Read_Depth,Alt_Depth\n" + row
        for mode in ("add", "correct"):
            _, status, message = self.send(f"table-{mode}", [(as_table, "ww0412.csv")], mode=mode)
            self.assertEqual(status, "rejected", mode)
            self.assertIn("a file that can only be used whole", message)
            self.assertIn("replacement batch with that earlier file selected", message)


class ReferenceTest(CorrectionCase):
    other_sequence = REFERENCE[:10] + "A" + REFERENCE[11:]  # one base differs: another reference sequence

    def test_a_rewrapped_copy_is_the_same_reference(self):
        self.first_batch()
        wrapped = ">TESTREF-HARBOR another description\r\n" + "\r\n".join(
            REFERENCE[i:i + 30] for i in range(0, len(REFERENCE), 30)) + "\r\n"
        self.assertEqual(self.send("again", [(wrapped, "backbone_copy.fa", "reference")])[1], "no-op")
        self.assertEqual(self.revisions(), 1)

    def test_the_same_sequence_under_another_name_is_a_relabel_and_keeps_the_coordinate_files(self):
        self.first_batch()
        renamed = [(f">TESTREF-HARBOR.2 renamed\n{REFERENCE}\n", "backbone_v2.fasta", "reference")]
        _, status, message = self.send("rename", renamed)
        self.assertEqual(status, "rejected")
        self.assertIn("the same sequence under the name TESTREF-HARBOR", message)
        batch_id, status, message = self.send("rename-2", renamed, mode="correct")
        self.assertEqual(status, "committed", message)
        reference = self.row(batch_id).summary["scientific"]["reference"]
        self.assertEqual((reference["change"], reference["from"]["id"], reference["to"]["id"]),
                         ("relabel", "TESTREF-HARBOR", "TESTREF-HARBOR.2"))
        files, problems, manifest = self.inputs(2)
        self.assertEqual(manifest["reference"]["id"], "TESTREF-HARBOR.2")
        self.assertEqual(sorted(role for _, _, role in files), ["fasta", "metadata", "positions", "reference", "snv"])
        self.assertEqual(manifest["reference_declarations"][0]["from"]["id"], "TESTREF-HARBOR")
        self.assertEqual(self.inputs(1)[2]["reference"]["id"], "TESTREF-HARBOR")

    def test_a_different_sequence_is_refused_as_new_data_and_needs_a_declaration_as_a_correction(self):
        self.first_batch()
        other = [(f">TESTREF-HARBOR-B\n{self.other_sequence}\n", "backbone_b.fasta", "reference")]
        _, status, message = self.send("new-ref", other)
        self.assertEqual(status, "rejected")
        self.assertIn("The study's reference is TESTREF-HARBOR", message)
        self.assertIn("use two studies", message)
        _, status, message = self.send("new-ref-2", other, mode="correct")
        self.assertEqual(status, "rejected")
        self.assertIn("Say what happens to the files called against the earlier reference", message)
        self.assertEqual(self.revisions(), 1)

    def test_retire_stops_using_the_files_called_against_the_earlier_reference(self):
        self.first_batch()
        other = [(f">TESTREF-HARBOR-B\n{self.other_sequence}\n", "backbone_b.fasta", "reference")]
        batch_id, status, message = self.send("new-ref", other, mode="correct", reference_effect="retire")
        self.assertEqual(status, "committed", message)
        listed = self.row(batch_id).summary["scientific"]["reference"]["retired_files"]
        self.assertEqual(sorted(item["file"] for item in listed), ["calls.csv", "depth.csv"])  # shown in the preview
        files, problems, manifest = self.inputs(2)
        self.assertEqual(sorted(role for _, _, role in files), ["fasta", "metadata", "reference"])  # raw data stay
        self.assertEqual(manifest["reference"]["id"], "TESTREF-HARBOR-B")
        for name in ("calls.csv", "depth.csv"):
            entry = next(item for item in manifest["files"] if item["name"] == name)
            self.assertEqual(entry["used"], 0)
            self.assertEqual({item["reason"] for item in entry["excluded"]},
                             {"called against the earlier reference TESTREF-HARBOR"})
        self.assertEqual(sorted(role for _, _, role in self.inputs(1)[0]),
                         ["fasta", "metadata", "positions", "reference", "snv"])

    def test_keep_records_the_declaration_and_keeps_the_files(self):
        self.first_batch()
        other = [(f">TESTREF-HARBOR-B\n{self.other_sequence}\n", "backbone_b.fasta", "reference")]
        _, status, message = self.send("new-ref", other, mode="correct", reference_effect="keep",
                                       note="the first reference file was the wrong file")
        self.assertEqual(status, "committed", message)
        files, problems, manifest = self.inputs(2)
        self.assertEqual(sorted(role for _, _, role in files), ["fasta", "metadata", "positions", "reference", "snv"])
        declaration = manifest["reference_declarations"][0]
        self.assertEqual((declaration["effect"], declaration["user"], declaration["note"], declaration["batch"]),
                         ("keep", "owner", "the first reference file was the wrong file", "new-ref"))
        self.assertEqual((declaration["from"]["id"], declaration["to"]["id"]), ("TESTREF-HARBOR", "TESTREF-HARBOR-B"))


class StagingRulesTest(CorrectionCase):
    two_id_columns = ("Accession,Sample ID,Pathogen,Gene_Segment,Collection_Date,Location_Name\n"
                      "ISO-000417,ISO-KX0102,Synthetic test virus,Complete genome,2027-02-01,Harbor Clinic North\n"
                      "ISO-KX0102,ISO-000417,Synthetic test virus,Complete genome,2027-02-03,Harbor Clinic North\n")

    def test_an_id_column_that_stays_ambiguous_is_rejected_with_the_way_out(self):
        _, status, message = self.send("meta", [(self.two_id_columns, "sheet.csv", "metadata")])
        self.assertEqual(status, "rejected")
        self.assertIn("several columns could hold the record ID (Accession, Sample ID)", message)
        self.assertIn("name the ID column Accession, or include the sequences (FASTA) in the same batch", message)

    def test_the_same_table_is_accepted_when_the_batch_sequences_settle_the_column(self):
        sequences = fasta_of(records_of(GENOMES), only={"ISO-000417"})
        other = ("Accession,Sample ID,Pathogen,Gene_Segment,Collection_Date,Location_Name\n"
                 "ISO-000417,lab-17,Synthetic test virus,Complete genome,2027-02-01,Harbor Clinic North\n")
        batch_id, status, message = self.send("meta", [(other, "sheet.csv", "metadata"), (sequences, "one.fasta",
                                                                                         "fasta")])
        self.assertEqual(status, "committed", message)
        with self.db.session() as session:
            units = session.scalars(select(Artifact.units).where(Artifact.filename == "sheet.csv")).one()
        self.assertEqual((units["key_column"], list(units["units"])), ("Accession", ["ISO-000417"]))

    def test_a_file_that_needs_a_review_choice_is_rejected_with_the_reason(self):
        no_reference = "Sample_ID,Position,Ref,Alt,Alt_Frequency,Read_Depth\nPL-1,21,T,C,0.2,400\n"
        _, status, message = self.send("calls", [(no_reference, "calls.csv")])
        self.assertEqual(status, "rejected")
        self.assertIn("a saved study reads its files without the choices of the review page", message)
        self.assertIn("no reference-genome column", message)
        percent = CALLS.replace("0.2000", "20").replace("0.1000", "10")
        _, status, message = self.send("calls-2", [(percent, "calls.csv")])
        self.assertEqual(status, "rejected")
        self.assertIn("may be a percentage", message)
        self.assertEqual(self.count(DatasetRevision), 0)

    def test_a_single_corrected_record_needs_no_other_file_to_be_recognized(self):
        self.first_batch()
        one = fasta_of(with_base(GENOMES, "ISO-KX0105", 3, "T"), only={"ISO-KX0105"})
        batch_id = self.stage("fix", [(one, "one.fasta")], mode="correct", note="resequenced")
        batch = self.row(batch_id)
        self.assertEqual(batch.status, "staged", batch.summary["problems"])
        self.assertEqual(batch.summary["files"], [{"name": "one.fasta", "role": "fasta"}])

    def test_the_web_preview_says_what_the_analysis_would_refuse(self):
        records = fasta_of(records_of(GENOMES), only={"ISO-000417", "ISO-KX0102"})
        sheet = table(SHEET)
        batch_id = self.stage("files", [(records, "two.fasta"), (csv(sheet[sheet["Accession"].eq("ISO-000417")]),
                                                                "sheet.csv", "metadata")], channel="manual")
        batch = self.row(batch_id)
        self.assertEqual(batch.status, "staged")  # a warning, never a refusal: a later batch may complete the inputs
        check = batch.summary["analysis_check"]
        self.assertFalse(check["ready"])
        self.assertIn("ISO-KX0102", " ".join(check["problems"]))
        self.assertEqual(batch.summary["based_on_revision"], 0)


    def test_other_columns_in_a_later_metadata_file_are_said_at_the_preview_with_the_way_out(self):
        self.first_batch()
        records = records_of(GENOMES)
        header, sequence = records["ISO-KX0105"]
        extra = fasta_of({"ISO-KX0106": (header.replace("ISO-KX0105", "ISO-KX0106"), sequence[:-1] + "A")})
        sheet = table(SHEET)
        row = sheet[sheet["Accession"].eq("ISO-KX0105")].assign(Accession="ISO-KX0106", Sequencing_Run="run-9")
        batch_id = self.stage("week-2", [(extra, "one.fasta", "fasta"), (csv(row), "sheet_week2.csv", "metadata")],
                              channel="manual")
        batch = self.row(batch_id)
        self.assertEqual(batch.status, "staged")
        problem = " ".join(batch.summary["analysis_check"]["problems"])
        self.assertIn("have different columns, so their rows cannot be combined", problem)
        self.assertIn("sheet.csv (batch files-1, revision 1", problem)
        self.assertIn("Use the same columns in every batch, or replace the earlier file", problem)
        client, _ = self.login("owner")
        page = client.get(f"/studies/{self.study_id}/batches/{batch_id}").get_data(as_text=True)
        self.assertIn("The detailed analysis would currently refuse these inputs:", page)
        self.assertIn("Commit this batch", page)  # a warning: a later batch may complete or replace the inputs


class ConcurrencyTest(CorrectionCase):
    def test_the_second_of_two_corrections_staged_against_one_revision_is_refused(self):
        self.first_batch()
        first = self.stage("fix-p", [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}),
                                      "p.fasta")], mode="correct", note="first reading")
        second = self.stage("fix-q", [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "G"), only={"ISO-KX0103"}),
                                       "q.fasta")], mode="correct", note="second reading")
        self.assertEqual(commit_batch(self.db, self.store, first)[0], "committed")
        status, message = commit_batch(self.db, self.store, second)
        self.assertEqual(status, "rejected")
        self.assertIn("The study changed after this preview (revision 1 → 2)", message)
        self.assertIn("Stage the batch again", message)
        self.assertEqual((self.revisions(), self.count(InputSupersession)), (2, 1))
        assembled = records_of(self.file_of(self.inputs(2)[0], "fasta")[0])
        self.assertEqual(assembled["ISO-KX0103"][1][0], "A")  # nothing the second user did not see was applied

    def test_an_unrelated_commit_in_between_does_not_block_a_staged_correction(self):
        self.first_batch()
        staged = self.stage("fix", [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}),
                                     "fix.fasta")], mode="correct", note="resequenced")
        self.assertEqual(self.send("register", [(COHORT.replace("2027-03-01", ""), "register.csv")])[1], "committed")
        self.assertEqual(commit_batch(self.db, self.store, staged)[0], "committed")

    def test_a_correction_with_an_older_source_snapshot_is_a_conflict(self):
        self.first_batch()  # snapshot 2026-11-20
        fix = [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}), "fix.fasta")]
        _, status, message = self.send("old-export", fix, mode="correct", snapshot="2026-11-10")
        self.assertEqual(status, "rejected")
        self.assertIn("source snapshot (2026-11-10) is older than the snapshot (2026-11-20) of batch files-1", message)
        self.assertEqual(self.send("newer-export", fix, mode="correct", snapshot="2026-11-21")[1], "committed")

    def test_a_second_commit_request_changes_nothing(self):
        batch_id = self.stage("files-1", self.first_files)
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")
        status, message = commit_batch(self.db, self.store, batch_id)
        self.assertEqual(status, "not-staged")
        self.assertIn("not waiting to be committed", message)
        self.assertEqual(self.revisions(), 1)


class EarlierConflictTest(CorrectionCase):
    """Two committed files with different content for one ID: possible only for data imported before this change."""

    def setUp(self):
        super().setUp()
        records = records_of(GENOMES)
        self.assertEqual(self.send("first", [(fasta_of(records, only={"ISO-000417", "ISO-KX0102"}), "a.fasta")])[1],
                         "committed")
        self.changed = with_base(GENOMES, "ISO-KX0102", 7, "C")
        content = fasta_of(self.changed, only={"ISO-KX0102", "ISO-KX0103"}).encode("utf-8")
        key, digest, size = self.store.put(content)
        with self.db.session() as session:  # as the earlier version committed it: no comparison, no unit index
            batch = ImportBatch(study_id=self.study_id, source_namespace=SOURCE, batch_key="second", mode="delta",
                                source_snapshot="2026-11-21", status="committed", content_hash="0" * 64,
                                committed_at=datetime.now(timezone.utc), summary={})
            session.add(batch)
            session.flush()
            revision = DatasetRevision(study_id=self.study_id, number=2, batch_id=batch.id)
            session.add(revision)
            session.flush()
            batch.revision_id = revision.id
            session.add(Artifact(study_id=self.study_id, kind="upload", role="fasta", filename="b.fasta",
                                 media_type="text/plain", sha256=digest, size=size, storage_key=key, batch_id=batch.id))

    def test_it_is_reported_before_the_analysis_starts(self):
        files, problems, manifest = self.inputs(2)
        self.assertEqual(len(problems), 1)
        for text in ["Sequence record ISO-KX0102: two active versions with different content",
                     "a.fasta (batch first, revision 1", "b.fasta (batch second, revision 2",
                     "Stage one correction batch with the right version", "withdraw one of the two files"]:
            self.assertIn(text, problems[0])
        with web.app.test_request_context("/"):
            status, message = study_views.run_detailed_analysis(self.study_id, self.owner_id)
        self.assertEqual(status, "failed")
        with self.db.session() as session:
            run = session.scalars(select(AnalysisRun)).one()
            self.assertEqual(run.status, "failed")
            self.assertIn("two active versions with different content", run.error)

    def test_one_correction_batch_resolves_it(self):
        fix = [(fasta_of(self.changed, only={"ISO-KX0102"}), "decided.fasta")]
        _, status, message = self.send("decide", fix, mode="correct", snapshot="2026-11-22")
        self.assertEqual(status, "committed", message)
        files, problems, _ = self.inputs(3)
        self.assertEqual(problems, [])
        assembled = records_of(self.file_of(files, "fasta")[0])
        self.assertEqual(sorted(assembled), ["ISO-000417", "ISO-KX0102", "ISO-KX0103"])
        self.assertEqual(assembled["ISO-KX0102"][1], self.changed["ISO-KX0102"][1])

    def test_withdrawing_one_of_the_files_resolves_it(self):
        _, status, message = self.send("withdraw", [], mode="replace", snapshot="2026-11-22",
                                       replaces=[self.artifact_id("b.fasta")])
        self.assertEqual(status, "committed", message)
        files, problems, _ = self.inputs(3)
        self.assertEqual(problems, [])
        self.assertEqual(sorted(records_of(self.file_of(files, "fasta")[0])), ["ISO-000417", "ISO-KX0102"])


class RestageTest(CorrectionCase):
    def test_stage_these_files_again_as_a_correction_needs_no_second_upload(self):
        self.first_batch()
        fix = [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}), "fix.fasta")]
        rejected = self.stage("fix-1", fix)
        self.assertEqual(self.row(rejected).status, "rejected")
        again = restage_batch(self.db, self.store, rejected, self.owner_id, scientific_mode="correct",
                              note="base 1 was miscalled")
        batch = self.row(again)
        self.assertEqual((batch.status, batch.scientific_mode, batch.correction_note),
                         ("staged", "correct", "base 1 was miscalled"))
        self.assertEqual(batch.summary["scientific"]["changed"][0]["unit"], "ISO-KX0103")
        self.assertEqual(batch.summary["scientific"]["changed"][0]["replaces"][0]["file"], "genomes.fasta")
        self.assertEqual(commit_batch(self.db, self.store, again)[0], "committed")
        self.assertEqual(self.row(rejected).status, "rejected")  # the earlier attempt stays in the history


class RunCase(CorrectionCase):
    """Detailed analyses of study revisions with the fake aligner."""

    def setUp(self):
        super().setUp()
        patches = [patch.dict(os.environ, {"GEONAMES_USERNAME": ""}),
                   patch("align_sequences.shutil.which", return_value="mafft"),
                   patch("align_sequences.subprocess.run", side_effect=make_fake_mafft(REFERENCE))]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(web.STAGED.clear)

    def analyze(self, number=None):
        with web.app.test_request_context("/"), redirect_stdout(io.StringIO()):
            return study_views.run_detailed_analysis(self.study_id, self.owner_id, number)

    def runs(self):
        with self.db.session() as session:
            return session.scalars(select(AnalysisRun).order_by(AnalysisRun.id)).all()

    def report_checksums(self, run_id):
        with self.db.session() as session:
            return sorted(session.execute(select(Artifact.filename, Artifact.sha256)
                                          .where(Artifact.analysis_run_id == run_id)).all())


class RunTest(RunCase):
    def test_an_earlier_run_keeps_its_manifest_and_report_files_after_a_correction(self):
        _, status, message = import_batch(self.db, self.store, self.study_id, self.owner_id, SOURCE, "files-1", "delta",
                                          "2026-11-20", [(data(item[0]),) + tuple(item[1:]) for item in
                                                         [(COHORT.replace("2027-03-01", ""), "register.csv")]
                                                         + self.first_files])
        self.assertEqual(status, "committed", message)
        status, message = self.analyze()
        self.assertEqual(status, "succeeded", message)
        first = self.runs()[0]
        files_before = self.report_checksums(first.id)
        self.assertEqual(first.inputs_digest, first.input_manifest["inputs_digest"])
        self.assertEqual(first.input_manifest["units_used"], 16)  # 5 sequences, 5 rows, 1 reference, 3 + 2 libraries
        self.assertTrue(first.code_version)
        self.assertIsInstance(first.parameters["failed_steps"], list)  # optional steps are listed, not a failure
        with self.db.session() as session:  # the command-line channel froze the overview report of the commit too
            kinds = sorted(session.scalars(select(Report.kind)))
        self.assertEqual(kinds, ["analysis", "overview"])
        self.assertEqual(first.input_manifest["code_version"], first.code_version)
        fix = [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}), "fix.fasta")]
        self.assertEqual(self.send("fix-1", fix, mode="correct")[1], "committed")
        status, message = self.analyze()
        self.assertEqual(status, "succeeded", message)  # before corrections existed this failed for good
        first_again, second = self.runs()
        self.assertEqual(first_again.input_manifest, first.input_manifest)
        self.assertEqual(self.report_checksums(first.id), files_before)
        self.assertNotEqual(second.inputs_digest, first.inputs_digest)
        self.assertIn("fix.fasta", [item["name"] for item in second.input_manifest["files"] if item["used"]])
        manifest = self.inputs(1)[2]  # the inputs of revision 1 resolve exactly as that run stored them
        stored = {key: value for key, value in first.input_manifest.items() if key not in ("settings", "code_version")}
        self.assertEqual(manifest, stored)
        self.assertEqual(manifest["inputs_digest"], first.inputs_digest)
        # A re-run of revision 1 reads the same inputs with the stored settings of its first run.
        status, message = self.analyze(number=1)
        self.assertEqual(status, "succeeded", message)
        rerun = self.runs()[-1]
        self.assertEqual(rerun.inputs_digest, first.inputs_digest)
        self.assertEqual(rerun.parameters["settings"], first.parameters["settings"])
        with self.db.session() as session:
            self.assertEqual(freshness(session, self.study_id, 2)["analysis_revision"], 2)  # the page shows revision 2

    def test_a_register_only_study_starts_no_run(self):
        self.assertEqual(self.send("register", [(COHORT.replace("2027-03-01", ""), "register.csv")])[1], "committed")
        status, message = self.analyze()
        self.assertEqual((status, message), ("not-run", NO_INPUTS))
        self.assertEqual(self.runs(), [])

    def test_a_failed_integrated_analysis_is_a_failed_run(self):
        self.first_batch()
        with patch("app.run_integrated_analysis", side_effect=ValueError("Each sample/reference/position may appear "
                                                                         "only once.")):
            status, message = self.analyze()
        self.assertEqual(status, "failed")
        run = self.runs()[0]
        self.assertEqual(run.status, "failed")  # the sequence comparison alone completed; the run is still failed
        self.assertIn("may appear only once", run.error)
        with self.db.session() as session:
            self.assertIsNone(freshness(session, self.study_id, 1)["analysis_revision"])

    def test_a_crash_while_saving_the_results_is_a_recorded_failure(self):
        self.first_batch()
        with patch("study_views.persist_run", side_effect=RuntimeError("disk full")):
            status, message = self.analyze()
        self.assertEqual(status, "failed")
        self.assertEqual([(run.status, run.error) for run in self.runs()], [("failed", "RuntimeError: disk full")])

    def test_a_run_left_running_by_a_stopped_server_is_reported_as_interrupted(self):
        self.first_batch()
        with self.db.session() as session:
            revision = session.scalars(select(DatasetRevision)).one()
            session.add_all([AnalysisRun(study_id=self.study_id, revision_id=revision.id, status="running",
                                         started_at=datetime.now(timezone.utc) - timedelta(hours=5)),
                             AnalysisRun(study_id=self.study_id, revision_id=revision.id, status="running",
                                         started_at=datetime.now(timezone.utc) - timedelta(minutes=2))])
        with self.db.session() as session:
            state = freshness(session, self.study_id, 1)
        old, recent = self.runs()
        self.assertEqual((old.status, old.error), ("failed", INTERRUPTED))
        self.assertEqual(recent.status, "running")
        self.assertIn("A detailed analysis of revision 1 is running", state["text"])

    def test_inputs_beyond_the_study_limits_are_an_explained_failure(self):
        self.first_batch()
        with patch("study_views.ANALYSIS_MAX_FILES", 2):
            status, message = self.analyze()
        self.assertEqual(status, "failed")
        self.assertIn("more than one detailed analysis reads on this server (2 files", self.runs()[0].error)
        self.assertIn("Nothing is wrong with the data", self.runs()[0].error)


class WebFlowTest(RunCase):
    """The batch form, the preview, "Stage these files again as ...", and what the pages say afterwards."""

    def post_batch(self, client, token, key, files, **fields):
        """POST the batch form with {field name: (text, file name)}; returns the preview page and its batch id."""

        form = {"_csrf": token, "source_namespace": SOURCE, "batch_key": key, "source_snapshot": "2026-11-21",
                "mode": "delta", **fields}
        for field, (content, name) in files.items():
            form[field] = (io.BytesIO(data(content)), name)
        response = client.post(f"/studies/{self.study_id}/batches/new", data=form, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:300])
        batch_id = int(response.headers["Location"].rsplit("/", 1)[1])
        return flat(client.get(response.headers["Location"]).get_data(as_text=True)), batch_id

    def test_the_form_states_the_limits_and_offers_the_declaration(self):
        self.first_batch()
        client, _ = self.login("owner")
        page = flat(client.get(f"/studies/{self.study_id}/batches/new").get_data(as_text=True))
        for text in ["at most 20 files and 10 MB in one batch", 'name="scientific_mode"', 'name="note"',
                     'name="reference_effect"', 'name="file_fasta"', 'name="file_positions"', 'name="file_metadata"',
                     "This study has: HARBOR-LIMS", "Files are never matched by name",
                     "calls.csv: Pooled variant calls (SNV table, iVar, or VCF), batch files-1 (revision 1), 3 of 3"]:
            self.assertIn(text, page)
        self.assertEqual(len(re.findall(r'name="replaces" value="\d+"', page)), 5)  # the five files in use

    def test_a_correction_goes_from_the_refused_preview_to_a_commit_without_a_second_upload(self):
        self.first_batch()
        client, token = self.login("owner")
        fix = fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"})
        preview, rejected = self.post_batch(client, token, "fix-1", {"file_fasta": (fix, "kx0103.fasta")})
        for text in ["Fix before importing", "Sequence record ISO-KX0103: already in the study with different content",
                     "stage these files again as a correction", "Stage these files again as…"]:
            self.assertIn(text, preview)
        self.assertNotIn("Commit this batch", preview)
        response = client.post(f"/studies/{self.study_id}/batches/{rejected}/restage", data={
            "_csrf": token, "scientific_mode": "correct", "note": "base 1 was miscalled"})
        self.assertEqual(response.status_code, 302)
        preview = flat(client.get(response.headers["Location"]).get_data(as_text=True))
        for text in ["Correction of records already in the study. Note: base 1 was miscalled", "Corrected record",
                     "genomes.fasta (batch files-1, revision 1)", "compared with revision 1", "Commit this batch",
                     "pass the review of the detailed analysis"]:
            self.assertIn(text, preview)
        staged = int(response.headers["Location"].rsplit("/", 1)[1])
        commit = f"/studies/{self.study_id}/batches/{staged}/commit"
        self.assertEqual(client.post(commit, data={"_csrf": token}).status_code, 302)
        self.assertEqual(client.post(commit, data={"_csrf": token}).status_code, 302)  # a second click
        self.assertEqual(self.revisions(), 2)
        with self.db.session() as session:  # exactly one frozen overview report for the new revision
            second = session.scalars(select(DatasetRevision).where(DatasetRevision.number == 2)).one()
            self.assertEqual(session.scalar(select(func.count()).select_from(Report).where(
                Report.revision_id == second.id)), 1)
        self.assertEqual(self.row(rejected).status, "rejected")
        self.assertIn("Cumulative through revision 2", client.get(f"/studies/{self.study_id}").get_data(as_text=True))

    def test_a_new_reference_lists_the_retired_files_in_the_preview_the_history_and_the_report(self):
        self.first_batch()
        client, token = self.login("owner")
        other = f">TESTREF-HARBOR-B\n{ReferenceTest.other_sequence}\n"
        preview, staged = self.post_batch(client, token, "new-ref", {"file_reference": (other, "backbone_b.fasta")},
                                          scientific_mode="correct", note="moved to assembly B",
                                          reference_effect="retire")
        self.assertIn("Retired with the earlier reference TESTREF-HARBOR: calls.csv (snv, batch files-1, revision 1); "
                      "depth.csv (positions, batch files-1, revision 1)", preview)
        self.assertIn("No longer used after this batch (5)", preview)  # three libraries and two depth tables
        client.post(f"/studies/{self.study_id}/batches/{staged}/commit", data={"_csrf": token})
        status, message = self.analyze()
        self.assertEqual(status, "succeeded", message)
        history = flat(client.get(f"/studies/{self.study_id}/history").get_data(as_text=True))
        for text in ["Inputs used: 11 record(s) from 3 file(s), reference TESTREF-HARBOR-B",
                     "called against the earlier reference TESTREF-HARBOR (batch new-ref, revision 2)",
                     "Reference changed in revision 2 (batch new-ref, by owner): TESTREF-HARBOR → TESTREF-HARBOR-B; the "
                     "files called against TESTREF-HARBOR were retired. Note: moved to assembly B",
                     "One detailed analysis reads at most 200 combined input files"]:
            self.assertIn(text, history)
        with self.db.session() as session:
            report = session.scalars(select(Report).where(Report.kind == "analysis")).one()
        page = flat(client.get(f"/studies/{self.study_id}/reports/{report.id}").get_data(as_text=True))
        self.assertIn("Inputs used: 11 record(s) from 3 file(s)", page)
        self.assertIn("code version", page)

    def test_a_register_only_study_offers_no_run_and_says_which_files_enable_it(self):
        client, token = self.login("owner")
        preview, staged = self.post_batch(client, token, "register-1",
                                          {"register": (COHORT.replace("2027-03-01", ""), "register.csv")})
        self.assertIn("Commit this batch", preview)
        client.post(f"/studies/{self.study_id}/batches/{staged}/commit", data={"_csrf": token})
        page = flat(client.get(f"/studies/{self.study_id}").get_data(as_text=True))
        self.assertNotIn("Run detailed analysis", page)
        self.assertIn("To enable the detailed analysis, import individual sequences (FASTA, optionally with their "
                      "metadata) or a pooled variant table", page)
        self.assertIn("no detailed analysis has completed yet", page)
        response = client.post(f"/studies/{self.study_id}/analysis", data={"_csrf": token}, follow_redirects=True)
        self.assertIn("nothing for the detailed analysis to read", flat(response.get_data(as_text=True)))
        self.assertEqual(self.runs(), [])  # a normal state, not a failed analysis

    def test_too_many_files_get_a_message_that_says_so(self):
        client, token = self.login("owner")
        form = {"_csrf": token, "source_namespace": SOURCE, "batch_key": "many", "source_snapshot": "2026-11-21",
                "mode": "delta", "files": [(io.BytesIO(b">s%d\nACGT\n" % number), f"s{number}.fasta")
                                           for number in range(21)]}
        response = client.post(f"/studies/{self.study_id}/batches/new", data=form, content_type="multipart/form-data",
                               follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("A batch holds at most 20 files; this one had 21", flat(response.get_data(as_text=True)))
        self.assertEqual(self.count(ImportBatch), 0)

    def test_the_new_routes_follow_the_access_rules(self):
        self.first_batch()
        fix = [(fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}), "fix.fasta")]
        rejected = self.stage("fix-1", fix)
        restage = f"/studies/{self.study_id}/batches/{rejected}/restage"
        uploaded = self.artifact_id("genomes.fasta")
        outsider, token = self.login("outsider")
        self.assertEqual(outsider.post(restage, data={"_csrf": token, "scientific_mode": "correct"}).status_code, 404)
        self.assertEqual(outsider.get(f"/studies/{self.study_id}/files/{uploaded}").status_code, 404)
        self.assertEqual(outsider.post(f"/studies/{self.study_id}/synthetic", data={"_csrf": token}).status_code, 404)
        viewer, token = self.login("viewer")
        self.assertEqual(viewer.post(restage, data={"_csrf": token, "scientific_mode": "correct"}).status_code, 403)
        self.assertEqual(viewer.post(f"/studies/{self.study_id}/synthetic", data={"_csrf": token}).status_code, 403)
        batch_page = viewer.get(f"/studies/{self.study_id}/batches/1").get_data(as_text=True)
        self.assertIn(f"/studies/{self.study_id}/files/{uploaded}", batch_page)  # retained inputs are linked
        self.assertNotIn("Stage these files again", viewer.get(
            f"/studies/{self.study_id}/batches/{rejected}").get_data(as_text=True))
        download = viewer.get(f"/studies/{self.study_id}/files/{uploaded}")
        self.assertEqual((download.status_code, download.get_data(as_text=True)), (200, GENOMES))
        owner, token = self.login("owner")
        self.assertEqual(owner.post(restage, data={"scientific_mode": "correct", "note": "x"}).status_code, 400)
        self.assertEqual(owner.post(f"/studies/{self.study_id}/synthetic").status_code, 400)  # no CSRF token
        self.assertEqual(self.count(ImportBatch), 2)  # nothing was staged by the refused requests


class CommandLineTest(RunCase):
    def main(self, *arguments):
        import manage_studies

        output = io.StringIO()
        with redirect_stdout(output):
            code = manage_studies.main(["--database-url", self.url, "--artifact-dir", str(self.folder / "artifacts"),
                                        *arguments])
        return code, output.getvalue()

    def path(self, name, content):
        target = self.folder / name
        target.write_bytes(data(content))
        return str(target)

    def test_roles_corrections_replacements_and_an_analysis_from_the_command_line(self):
        base = ["import-batch", str(self.study_id), "--user", "owner", "--source", SOURCE]
        code, output = self.main(*base, "--key", "files-1", "--snapshot", "2026-11-20", self.path("genomes.fasta", GENOMES),
                                 self.path("sheet.csv", SHEET), self.path("calls.csv", CALLS),
                                 "--role", "reference=" + self.path("backbone.fasta", REFERENCE_FASTA))
        self.assertEqual(code, 0, output)
        fix = self.path("fix.fasta", fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}))
        code, output = self.main(*base, "--key", "fix-1", "--snapshot", "2026-11-21", "--role", f"fasta={fix}")
        self.assertEqual(code, 1)
        self.assertIn("stage these files again as a correction", output)
        code, output = self.main(*base, "--key", "fix-1", "--snapshot", "2026-11-21", "--role", f"fasta={fix}",
                                 "--scientific-mode", "correct", "--note", "base 1 was miscalled")
        self.assertEqual(code, 0, output)
        self.assertIn("1 corrected", output)
        code, output = self.main("inputs", str(self.study_id))
        calls_id = self.artifact_id("calls.csv")
        self.assertIn(f"artifact {calls_id}: calls.csv (snv), batch files-1, revision 1, 3 of 3 record(s) in use", output)
        self.assertIn("genomes.fasta (fasta), batch files-1, revision 1, 4 of 5 record(s) in use", output)
        code, output = self.main(*base, "--key", "withdraw-calls", "--snapshot", "2026-11-22", "--scientific-mode",
                                 "replace", "--replace", str(calls_id), "--note", "contaminated run")
        self.assertEqual(code, 0, output)
        self.assertIn("3 withdrawn", output)
        with self.db.session() as session:  # the command line freezes the overview report of every revision too
            self.assertEqual(session.scalar(select(func.count()).select_from(Report).where(Report.kind == "overview")),
                             3)
        code, output = self.main("analyze", str(self.study_id), "--user", "owner", "--revision", "2")
        self.assertEqual(code, 0, output)
        self.assertIn("Detailed analysis completed for revision 2", output)
        self.db = study_views.database()  # the command configured its own connection to the same files
        run = self.runs()[0]
        self.assertEqual(run.input_manifest["revision"], 2)
        self.assertIn("calls.csv", [item["name"] for item in run.input_manifest["files"] if item["used"]])
        with self.assertRaises(SystemExit):
            self.main("analyze", str(self.study_id), "--user", "viewer")  # a viewer may not start an analysis

    def test_a_study_is_marked_synthetic_at_creation(self):
        code, output = self.main("create-study", "Simulated cohort", "--owner", "owner", "--synthetic")
        self.assertEqual(code, 0)
        self.assertIn("(simulated records)", output)
        with self.db.session() as session:
            created = session.scalars(select(study_views.Study).order_by(study_views.Study.id.desc())).first()
            self.assertTrue(created.synthetic)


class ReviewFindingsTest(CorrectionCase):
    """Review batch 1, area A: corrections and history (each test reproduces one finding)."""

    other_vcf = ("##fileformat=VCFv4.2\n##contig=<ID=TESTREF-HARBOR,length=130>\n"
                 "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tPL-0901-a\n"
                 "TESTREF-HARBOR\t21\t.\tT\tC\t.\tPASS\tDP=400\tAF:DP\t0.9:400\n")

    def legacy_batch(self, key, number, snapshot, files):
        """A batch committed as the version before corrections wrote it: no comparison, no unit index."""

        with self.db.session() as session:
            batch = ImportBatch(study_id=self.study_id, source_namespace=SOURCE, batch_key=key, mode="delta",
                                source_snapshot=snapshot, status="committed", content_hash="0" * 64,
                                committed_at=datetime.now(timezone.utc), summary={})
            session.add(batch)
            session.flush()
            revision = DatasetRevision(study_id=self.study_id, number=number, batch_id=batch.id)
            session.add(revision)
            session.flush()
            batch.revision_id = revision.id
            for content, name, role in files:
                stored_key, digest, size = self.store.put(data(content))
                session.add(Artifact(study_id=self.study_id, kind="upload", role=role, filename=name,
                                     media_type="text/plain", sha256=digest, size=size, storage_key=stored_key,
                                     batch_id=batch.id))

    def test_corrections_1_a_reference_correction_supersedes_every_active_reference(self):
        self.first_batch()
        other = f">TESTREF-HARBOR-B\n{ReferenceTest.other_sequence}\n"
        self.legacy_batch("b2", 2, "2026-11-21", [(other, "backbone_b.fasta", "reference")])
        self.assertIn("two active versions with different content", " ".join(self.inputs(2)[1]))
        third = ("G" if REFERENCE[0] != "G" else "C") + REFERENCE[1:]
        batch_id, status, message = self.send("fix-c", [(f">TESTREF-HARBOR-C\n{third}\n", "backbone_c.fasta",
                                                         "reference")], mode="correct", reference_effect="keep",
                                              snapshot="2026-11-22")
        self.assertEqual(status, "committed", message)
        changed = self.row(batch_id).summary["scientific"]["changed"]
        self.assertEqual(sorted(item["file"] for item in changed[0]["replaces"]),
                         ["backbone.fasta", "backbone_b.fasta"])  # the preview lists every replaced reference
        files, problems, manifest = self.inputs(3)
        self.assertEqual(problems, [])
        self.assertEqual(manifest["reference"]["id"], "TESTREF-HARBOR-C")
        self.assertEqual(sorted(role for _, _, role in files), ["fasta", "metadata", "positions", "reference", "snv"])

    def test_corrections_2_a_retired_reference_takes_the_new_calls_of_the_same_correction_batch(self):
        self.first_batch()
        other = f">TESTREF-HARBOR-B\n{ReferenceTest.other_sequence}\n"
        calls_b = CALLS.replace("TESTREF-HARBOR", "TESTREF-HARBOR-B")
        batch_id, status, message = self.send("new-ref", [(other, "backbone_b.fasta", "reference"),
                                                          (calls_b, "calls_b.csv")],
                                              mode="correct", reference_effect="retire")
        self.assertNotIn("nothing active in the study has this ID", message)
        self.assertEqual(status, "committed", message)
        self.assertEqual(self.row(batch_id).summary["scientific"]["counts"]["new"], 3)  # three libraries, new data
        files, problems, manifest = self.inputs(2)
        self.assertEqual(problems, [])
        self.assertEqual(manifest["reference"]["id"], "TESTREF-HARBOR-B")
        self.assertEqual(sorted(name for _, name, role in files if role == "snv"), ["calls_b.csv"])

    def test_corrections_3_one_library_in_a_whole_file_and_a_table_of_one_batch_is_a_problem(self):
        files = self.first_files + [(self.other_vcf, "extra.vcf", "snv")]
        batch_id, status, message = self.send("files-1", files)
        self.assertEqual(status, "rejected", message)
        self.assertIn("Pooled library PL-0901-a is in two variant files of this batch, calls.csv and extra.vcf", message)
        self.assertEqual(self.revisions(), 0)
        # Without the second file the same batch is accepted.
        self.assertEqual(self.send("files-2", self.first_files)[1], "committed")

    def test_corrections_4_a_batch_with_an_upload_that_was_not_stored_cannot_be_staged_again(self):
        self.first_batch()
        fix = fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"})
        batch_id = self.stage("x1", [(fix, "fix.fasta"), (b"\x1f\x8bnot really gzip", "more_calls.csv.gz")],
                              mode="correct", note="n")
        self.assertEqual(self.row(batch_id).status, "rejected")
        with self.assertRaises(ImportRefused) as refused:
            restage_batch(self.db, self.store, batch_id, self.owner_id, scientific_mode="correct", note="n")
        self.assertIn("more_calls.csv.gz", str(refused.exception))
        self.assertIn("Upload it again in a new batch", str(refused.exception))
        self.assertEqual(self.count(ImportBatch), 2)  # nothing was staged
        client, token = self.login("owner")
        response = client.post(f"/studies/{self.study_id}/batches/{batch_id}/restage", follow_redirects=True,
                               data={"_csrf": token, "scientific_mode": "correct", "note": "n"})
        self.assertIn("more_calls.csv.gz", flat(response.get_data(as_text=True)))
        self.assertEqual(self.count(ImportBatch), 2)

    def test_corrections_5_a_register_only_batch_commits_beside_an_unreadable_retained_file(self):
        self.first_batch()
        with self.db.session() as session:  # a file committed before migration 0002 (no stored index), damaged
            artifact = session.scalars(select(Artifact).where(Artifact.filename == "calls.csv")).first()
            artifact.units = None
            key = artifact.storage_key
        self.store.path(key).write_bytes(b"damaged")
        register = "Specimen_ID,Sample_Kind\nNEW-1,individual\n"
        batch_id, status, message = self.send("reg-1", [(register, "register.csv")])
        self.assertEqual(status, "committed", message)
        # A batch that needs the file to be compared is still refused, with the reason.
        fix = fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"})
        _, status, message = self.send("fix-1", [(fix, "fix.fasta", "fasta")], mode="correct")
        self.assertEqual(status, "rejected")
        self.assertIn("could not be read back", message)

    def test_a_batch_staged_before_unit_indexes_is_checked_like_staging_at_commit(self):
        one = fasta_of(records_of(GENOMES), only={"ISO-000417", "ISO-KX0102"})
        batch_id = self.stage("old-staged", [(one, "one.fasta", "fasta")])
        self.assertEqual(self.row(batch_id).status, "staged")
        twice = one + one  # the same records twice: refused by today's staging rules
        stored_key, digest, size = self.store.put(data(twice))
        with self.db.session() as session:  # as a batch staged before migration 0002 left it: no unit index
            artifact = session.scalars(select(Artifact).where(Artifact.batch_id == batch_id)).one()
            artifact.units, artifact.storage_key, artifact.sha256, artifact.size = None, stored_key, digest, size
        status, message = commit_batch(self.db, self.store, batch_id)
        self.assertEqual(status, "rejected")
        self.assertIn("one.fasta: the sequence ID(s) ISO-000417, ISO-KX0102 appear more than once", message)
        self.assertEqual(self.revisions(), 0)

    def test_a_relabeled_depth_table_sent_as_a_correction_says_to_replace_the_earlier_file(self):
        self.first_batch()
        renamed = [(f">TESTREF-HARBOR-v2\n{REFERENCE}\n", "backbone_v2.fasta", "reference")]
        self.assertEqual(self.send("rename", renamed, mode="correct")[1], "committed")
        depth = DEPTH.replace("TESTREF-HARBOR", "TESTREF-HARBOR-v2")
        _, status, message = self.send("depth", [(depth, "depth_v2.csv", "positions")], mode="correct")
        self.assertEqual(status, "rejected")
        self.assertIn("PL-0901-a, PL-0901-b are active under the reference name TESTREF-HARBOR in depth.csv", message)
        self.assertIn("replace that file (a replacement batch with it selected and this table uploaded)", message)
        self.assertNotIn("Import them as new data", message)


class ReviewFindings2Test(RunCase):
    """Review batch 2, area D: study data layer (each test reproduces one finding)."""

    def test_d1_a_relabeled_depth_table_sent_as_new_data_is_a_conflict_not_a_second_copy(self):
        self.first_batch()
        renamed = [(f">TESTREF-HARBOR-v2\n{REFERENCE}\n", "backbone_v2.fasta", "reference")]
        self.assertEqual(self.send("rename", renamed, mode="correct")[1], "committed")
        depth = DEPTH.replace("TESTREF-HARBOR", "TESTREF-HARBOR-v2")
        _, status, message = self.send("depth", [(depth, "depth_v2.csv", "positions")])
        self.assertEqual(status, "rejected", message)
        self.assertIn("PL-0901-a, PL-0901-b are active under the reference name TESTREF-HARBOR in depth.csv", message)
        self.assertIn("replace that file (a replacement batch with it selected and this table uploaded)", message)
        self.assertEqual(self.revisions(), 2)
        # The way out the message names: a replacement of depth.csv with the relabeled table.
        _, status, message = self.send("depth-2", [(depth, "depth_v2.csv", "positions")], mode="replace",
                                       replaces=[self.artifact_id("depth.csv")])
        self.assertEqual(status, "committed", message)
        files = self.inputs(3)[0]
        self.assertEqual(sorted(name for _, name, role in files if role == "positions"), ["depth_v2.csv"])

    def test_d3_a_batch_with_an_upload_that_was_not_stored_offers_no_restage_and_names_the_file(self):
        self.first_batch()
        fix = fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"})
        batch_id = self.stage("x1", [(fix, "fix.fasta"), (b"\x1f\x8bnot really gzip", "more_calls.csv.gz")],
                              mode="correct", note="n")
        client, _ = self.login("owner")
        page = flat(client.get(f"/studies/{self.study_id}/batches/{batch_id}").get_data(as_text=True))
        self.assertNotIn("Stage these files again", page)
        self.assertNotIn("Apply mapping", page)
        self.assertIn("more_calls.csv.gz could not be read when this batch was staged, so it was not kept with the "
                      "batch. Upload it again in a new batch, with the other files of this batch.", page)

    def test_d2_the_preview_and_the_history_name_every_earlier_reference(self):
        self.first_batch()
        other = f">TESTREF-HARBOR-B\n{ReferenceTest.other_sequence}\n"
        ReviewFindingsTest.legacy_batch(self, "b2", 2, "2026-11-21", [(other, "backbone_b.fasta", "reference")])
        third = ("G" if REFERENCE[0] != "G" else "C") + REFERENCE[1:]
        batch_id, status, message = self.send("fix-c", [(f">TESTREF-HARBOR-C\n{third}\n", "backbone_c.fasta",
                                                         "reference")], mode="correct", reference_effect="retire",
                                              snapshot="2026-11-22")
        self.assertEqual(status, "committed", message)
        client, _ = self.login("owner")
        batch_page = flat(client.get(f"/studies/{self.study_id}/batches/{batch_id}").get_data(as_text=True))
        self.assertIn("Retired with the earlier reference TESTREF-HARBOR, TESTREF-HARBOR-B: calls.csv", batch_page)
        self.assertEqual(self.analyze()[0], "succeeded")
        history = flat(client.get(f"/studies/{self.study_id}/history").get_data(as_text=True))
        self.assertIn("TESTREF-HARBOR, TESTREF-HARBOR-B → TESTREF-HARBOR-C; the files called against "
                      "TESTREF-HARBOR, TESTREF-HARBOR-B were retired", history)


class ReviewFindings3Test(CorrectionCase):
    """Verification round, area G: study data layer (each test reproduces one finding)."""

    def two_active_references(self):
        """The first batch (TESTREF-HARBOR, depth.csv) and a legacy batch with TESTREF-HARBOR-B and its depth rows."""

        self.first_batch()
        other = f">TESTREF-HARBOR-B\n{ReferenceTest.other_sequence}\n"
        depth_b = ("Sample_ID,Reference_ID,Position,Depth\n"
                   "PL-0901-c,TESTREF-HARBOR-B,21,400\nPL-0901-c,TESTREF-HARBOR-B,64,500\n")
        ReviewFindingsTest.legacy_batch(self, "b2", 2, "2026-11-21", [(other, "backbone_b.fasta", "reference"),
                                                                    (depth_b, "depth_b.csv", "positions")])

    def test_g1_resending_one_of_two_active_references_keeps_the_declared_retire(self):
        self.two_active_references()
        again = [(REFERENCE_FASTA, "backbone_again.fasta", "reference")]
        _, status, message = self.send("fix-0", again, mode="correct", snapshot="2026-11-22")
        self.assertEqual(status, "rejected")
        self.assertIn("Say what happens to the files called against the earlier reference", message)
        batch_id, status, message = self.send("fix-a", again, mode="correct", reference_effect="retire",
                                              snapshot="2026-11-22")
        self.assertEqual(status, "committed", message)
        reference = self.row(batch_id).summary["scientific"]["reference"]
        self.assertEqual((reference["effect"], reference["earlier"], reference["to"]["id"]),
                         ("retire", "TESTREF-HARBOR-B", "TESTREF-HARBOR"))
        self.assertEqual([item["file"] for item in reference["retired_files"]], ["depth_b.csv"])
        files, problems, manifest = self.inputs(3)
        self.assertEqual(problems, [])
        depth = "".join(self.file_of(files, "positions"))
        self.assertIn("PL-0901-a,TESTREF-HARBOR,21,400", depth)  # the kept reference's depth rows stay
        self.assertNotIn("TESTREF-HARBOR-B", depth)  # the retired reference's rows leave
        self.assertEqual(sorted(name for _, name, role in files if role == "snv"), ["calls.csv"])
        self.assertEqual(manifest["reference"]["id"], "TESTREF-HARBOR")
        self.assertEqual(manifest["reference_declarations"][0]["effect"], "retire")

    def test_g1_resending_one_of_two_active_references_with_keep_keeps_every_file(self):
        self.two_active_references()
        batch_id, status, message = self.send("fix-k", [(REFERENCE_FASTA, "backbone_again.fasta", "reference")],
                                              mode="correct", reference_effect="keep", snapshot="2026-11-22")
        self.assertEqual(status, "committed", message)
        files, problems, manifest = self.inputs(3)
        self.assertEqual(problems, [])
        depth = "".join(self.file_of(files, "positions"))
        self.assertIn("PL-0901-a,TESTREF-HARBOR,21,400", depth)
        self.assertIn("PL-0901-c,TESTREF-HARBOR-B,21,400", depth)
        self.assertEqual(manifest["reference_declarations"][0]["effect"], "keep")

    def test_g11_g14_a_register_with_headings_only_beside_other_files_says_the_way_out(self):
        import studies.ingest as ingest
        from genomics import surveillance_register
        headings = "Specimen_ID,Sample_Kind\n"
        self.assertIs(ingest.NO_SPECIMEN_ROWS, surveillance_register.NO_SPECIMEN_ROWS)  # one shared sentence
        self.assertEqual(surveillance_register.parse_text(headings)["problems"], [ingest.NO_SPECIMEN_ROWS])
        _, status, message = self.send("empty-1", [(headings, "empty_week.csv"), (GENOMES, "genomes.fasta")])
        self.assertEqual(status, "rejected")
        self.assertIn("empty_week.csv has column headings but no rows, so it holds no specimen records to import. "
                      "Stage the batch again without empty_week.csv, or with its rows.", message)
        _, status, message = self.send("empty-2", [(headings, "empty_week.csv")])  # alone: nothing to fix
        self.assertEqual(status, "rejected")
        self.assertNotIn("Stage the batch again", message)

    def test_g15_a_new_accession_version_is_named_with_both_ids_in_the_preview(self):
        self.first_batch()
        fix = fasta_of(with_base(GENOMES, "ISO-KX0103", 0, "A"), only={"ISO-KX0103"}).replace(">ISO-KX0103",
                                                                                               ">ISO-KX0103.2")
        batch_id, status, message = self.send("fix-v2", [(fix, "fix_v2.fasta", "fasta")], mode="correct")
        self.assertEqual(status, "committed", message)
        self.assertIn("Sequence record ISO-KX0103.2 replaces ISO-KX0103: the two IDs differ only in the version "
                      "suffix (a record is identified by its ID without a trailing version number).",
                      self.row(batch_id).summary["scientific"]["notes"])
        client, _ = self.login("owner")
        page = flat(client.get(f"/studies/{self.study_id}/batches/{batch_id}").get_data(as_text=True))
        self.assertIn("Sequence record ISO-KX0103.2 replaces ISO-KX0103: the two IDs differ only in the version", page)

    def test_g13_the_gzip_budget_of_a_study_batch_says_to_split_the_batch(self):
        import gzip as gzip_module
        from genomics.file_formats import plain_copy
        packed = gzip_module.compress(GENOMES.encode("utf-8"))
        with patch("studies.ingest.MAX_DECOMPRESSED_BYTES", 100):
            _, status, message = self.send("big-1", [(packed, "genomes.fasta.gz")])
        self.assertEqual(status, "rejected")
        self.assertIn("genomes.fasta.gz expands to more than", message)
        self.assertIn("(the limit applies to all gzip files of one batch together); split the files over several "
                      "batches.", message)
        self.assertNotIn("run_integrated_analysis.py", message)
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ValueError) as raised:
            source = Path(folder) / "one_off.fasta.gz"
            source.write_bytes(packed)
            plain_copy(source, Path(folder) / "one_off.fasta", limit=100)  # the one-off upload keeps its message
        self.assertIn("analyze large files with run_integrated_analysis.py on your own computer.", str(raised.exception))


class ReviewFindings4Test(CorrectionCase):
    """Fix plan 4, area T: study data layer (each test reproduces one finding)."""

    def second_reference_with(self, files):
        """The first batch (TESTREF-HARBOR) and a legacy batch with TESTREF-HARBOR-B plus `files`."""

        self.first_batch()
        other = f">TESTREF-HARBOR-B\n{ReferenceTest.other_sequence}\n"
        ReviewFindingsTest.legacy_batch(self, "b2", 2, "2026-11-21", [(other, "backbone_b.fasta", "reference")]
                                        + files)

    def test_t1_keeping_one_reference_retires_coordinate_files_that_name_no_reference_or_both(self):
        profiles = (EXAMPLES / "synthetic_variant_signatures.csv").read_text(
            encoding="utf-8").replace("SYNREF.1", "TESTREF-HARBOR-B")
        unnamed = "Sample_ID,Position,Depth\nPL-0901-c,21,400\nPL-0901-c,64,500\n"  # no reference column
        both = ("Sample_ID,Reference_ID,Position,Depth\nPL-0901-c,TESTREF-HARBOR-B,21,400\n"
                "PL-0901-e,TESTREF-HARBOR,21,300\n")
        self.second_reference_with([(profiles, "profiles_b.csv", "signatures"),
                                    (unnamed, "depth_unnamed.csv", "positions"),
                                    (both, "depth_both.csv", "positions")])
        batch_id = self.stage("fix-s", [(REFERENCE_FASTA, "again.fasta", "reference")], mode="correct",
                              reference_effect="retire", snapshot="2026-11-22", note="x")
        scientific = self.row(batch_id).summary["scientific"]
        retired = {item["file"]: item.get("reason") for item in scientific["reference"]["retired_files"]}
        self.assertEqual(retired, {"profiles_b.csv": "called against TESTREF-HARBOR-B",  # plan 5, B1
                                   "depth_unnamed.csv": "records no reference name",
                                   "depth_both.csv": "also holds rows on TESTREF-HARBOR-B"})
        notes = " ".join(scientific["notes"])
        self.assertIn("New reference TESTREF-HARBOR (was TESTREF-HARBOR-B): 3 earlier file(s) that cannot be shown "
                      "to hold only positions on TESTREF-HARBOR are retired (listed below). Send a file again with "
                      "only those rows to keep using it. Sequences and their metadata stay.", notes)  # plan 5, B2
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")
        files, problems, _ = self.inputs(3)
        self.assertEqual(problems, [])
        names = sorted((role, name) for _, name, role in files)
        for name in retired:  # the commit retires exactly what the preview listed
            self.assertNotIn(name, [file_name for _, file_name in names])
        self.assertIn(("positions", "depth.csv"), names)  # the kept reference's own files stay
        self.assertIn(("snv", "calls.csv"), names)

    def test_t1_keep_still_keeps_every_coordinate_file(self):
        profiles = (EXAMPLES / "synthetic_variant_signatures.csv").read_text(
            encoding="utf-8").replace("SYNREF.1", "TESTREF-HARBOR-B")
        self.second_reference_with([(profiles, "profiles_b.csv", "signatures")])
        _, status, message = self.send("fix-k", [(REFERENCE_FASTA, "again.fasta", "reference")], mode="correct",
                                        reference_effect="keep", snapshot="2026-11-22")
        self.assertEqual(status, "committed", message)
        names = sorted(name for _, name, _ in self.inputs(3)[0])
        self.assertIn("profiles_b.csv", names)

    def test_t2_a_replaced_whole_file_gets_no_version_suffix_note(self):
        files = self.first_files + [("Reference_ID,Position\nTESTREF-HARBOR,10\n", "masked.csv", "masked_sites")]
        self.assertEqual(self.send("files-1", files)[1], "committed")
        batch_id, status, message = self.send("fix-m", [("Reference_ID,Position\nTESTREF-HARBOR,11\n",
                                                         "masked_v2.csv", "masked_sites")], mode="correct")
        self.assertEqual(status, "committed", message)
        notes = " ".join(self.row(batch_id).summary["scientific"]["notes"])
        self.assertNotIn("version suffix", notes)

    def test_t8_a_gzip_file_over_the_budget_is_the_only_reason_given(self):
        import gzip as gzip_module
        packed = gzip_module.compress(GENOMES.encode("utf-8"))
        with patch("studies.ingest.MAX_DECOMPRESSED_BYTES", 100):
            _, status, message = import_batch(self.db, self.store, self.study_id, self.owner_id, SOURCE, "big-1",
                                              "delta", "2026-11-20", [(packed, "genomes.fasta.gz")], channel="cli")
        self.assertEqual(status, "rejected")
        self.assertIn("stage the batch again. genomes.fasta.gz expands to more than", message)
        self.assertNotIn("Add a surveillance sample register or scientific files to import.", message)
        self.assertNotIn(".;", message)


class ReviewFindings5Test(CorrectionCase):
    """Fix plan 5, area B: study data layer (each test reproduces one finding)."""

    def kept_reference_correction(self, number):
        """Stage a correction that keeps TESTREF-HARBOR and retires the files of the other reference."""

        batch_id = self.stage("fix-s", [(REFERENCE_FASTA, "again.fasta", "reference")], mode="correct",
                              reference_effect="retire", snapshot="2026-11-22", note="x")
        scientific = self.row(batch_id).summary["scientific"]
        retired = {item["file"]: item.get("reason") for item in scientific["reference"]["retired_files"]}
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")
        files, problems, _ = self.inputs(number)
        self.assertEqual(problems, [])
        return batch_id, retired, sorted(name for _, name, _ in files)

    def test_b1_the_kept_references_own_masked_sites_and_profiles_stay_active(self):
        masked = "Reference_ID,Position\nTESTREF-HARBOR,10\n"
        profiles = (EXAMPLES / "synthetic_variant_signatures.csv").read_text(encoding="utf-8").replace(
            "SYNREF.1", "TESTREF-HARBOR")
        self.first_batch()
        _, status, message = self.send("own", [(masked, "masked_kept.csv", "masked_sites"),
                                               (profiles, "profiles_kept.csv", "signatures")])
        self.assertEqual(status, "committed", message)
        ReviewFindingsTest.legacy_batch(self, "b3", 3, "2026-11-21", [
            (f">TESTREF-HARBOR-B\n{ReferenceTest.other_sequence}\n", "backbone_b.fasta", "reference")])
        _, retired, active = self.kept_reference_correction(4)
        self.assertEqual(retired, {})
        self.assertIn("masked_kept.csv", active)
        self.assertIn("profiles_kept.csv", active)

    def test_b1_each_kind_of_coordinate_file_under_a_kept_reference(self):
        profiles = (EXAMPLES / "synthetic_variant_signatures.csv").read_text(encoding="utf-8").replace(
            "SYNREF.1", "TESTREF-HARBOR-B")
        masked_both = "Reference_ID,Position\nTESTREF-HARBOR,10\nTESTREF-HARBOR-B,12\n"
        unnamed = "Sample_ID,Position,Depth\nPL-0901-c,21,400\n"  # no reference column
        ReviewFindings4Test.second_reference_with(self, [(profiles, "profiles_b.csv", "signatures"),
                                                         (masked_both, "masked_both.csv", "masked_sites"),
                                                         (unnamed, "depth_unnamed.csv", "positions")])
        _, retired, active = self.kept_reference_correction(3)
        self.assertEqual(retired, {"profiles_b.csv": "called against TESTREF-HARBOR-B",
                                   "masked_both.csv": "also holds rows on TESTREF-HARBOR-B",
                                   "depth_unnamed.csv": "records no reference name"})
        for name in retired:  # the next revision's inputs agree with the preview
            self.assertNotIn(name, active)
        self.assertIn("depth.csv", active)  # names only the kept reference

    def test_b2_the_batch_page_lists_each_retired_file_once_with_its_reason(self):
        unnamed = "Sample_ID,Position,Depth\nPL-0901-c,21,400\n"
        both = ("Sample_ID,Reference_ID,Position,Depth\nPL-0901-c,TESTREF-HARBOR-B,21,400\n"
                "PL-0901-e,TESTREF-HARBOR,21,300\n")
        ReviewFindings4Test.second_reference_with(self, [(unnamed, "depth_unnamed.csv", "positions"),
                                                         (both, "depth_both.csv", "positions")])
        batch_id = self.stage("fix-s", [(REFERENCE_FASTA, "again.fasta", "reference")], mode="correct",
                              reference_effect="retire", snapshot="2026-11-22", note="x")
        client, _ = self.login("owner")
        address = f"/studies/{self.study_id}/batches/{batch_id}"
        listed = ("Retired with the earlier reference TESTREF-HARBOR-B: depth_unnamed.csv (positions, batch b2, "
                  "revision 2: records no reference name); depth_both.csv (positions, batch b2, revision 2: also "
                  "holds rows on TESTREF-HARBOR-B).")
        for state in ("staged", "committed"):
            page = flat(client.get(address).get_data(as_text=True))
            self.assertIn("New reference TESTREF-HARBOR (was TESTREF-HARBOR-B): 2 earlier file(s) that cannot be "
                          "shown to hold only positions on TESTREF-HARBOR are retired (listed below). Send a file "
                          "again with only those rows to keep using it. Sequences and their metadata stay.", page)
            self.assertIn(listed, page, state)
            self.assertEqual(page.count("records no reference name"), 1, state)  # not again in the note
            if state == "staged":
                self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")

    def test_b4_a_list_of_problems_has_no_full_stop_before_a_semicolon(self):
        import gzip as gzip_module
        from studies.ingest import shortened
        packed = gzip_module.compress(GENOMES.encode("utf-8"))
        with patch("studies.ingest.MAX_DECOMPRESSED_BYTES", 100):
            _, status, message = import_batch(self.db, self.store, self.study_id, self.owner_id, SOURCE, "big-2",
                                              "delta", "2026-11-20", [(packed, "genomes.fasta.gz"),
                                                                      (packed, "genomes2.fasta.gz")], channel="cli")
        self.assertEqual(status, "rejected")
        self.assertIn("genomes2.fasta.gz expands to more than", message)
        self.assertNotIn(".;", message)
        self.assertTrue(message.endswith(".") and not message.endswith(".."), message)
        self.assertEqual(shortened(["One.", "Two", "Three."]), "One; Two; Three.")
        self.assertEqual(shortened(["A.", "B.", "C."], limit=2), "A; B (+1 more).")
        self.assertEqual(shortened([]), "")

    def test_b1_the_index_of_profiles_and_masked_sites_records_their_reference_names(self):
        from studies.inputs import unit_index
        masked = unit_index("masked_sites", b"Reference_ID,Position\nR2,10\nR1,12\n", "masked.csv")
        self.assertEqual(masked["reference_ids"], ["R1", "R2"])
        self.assertIsNone(masked["problem"])
        profiles = unit_index("signatures", (EXAMPLES / "synthetic_variant_signatures.csv").read_bytes(), "p.csv")
        self.assertEqual(profiles["reference_ids"], ["SYNREF.1"])


class ReviewFindings6Test(RunCase):
    """Fix plan 6, row F2: the History and the retained reports give each retired file its real reason."""

    def test_f2_the_supersession_reason_of_a_file_retired_with_a_kept_reference_is_its_own(self):
        unnamed = "Sample_ID,Position,Depth\nPL-0901-c,21,400\n"  # no reference column
        both = ("Sample_ID,Reference_ID,Position,Depth\nPL-0901-c,TESTREF-HARBOR-B,21,400\n"
                "PL-0901-e,TESTREF-HARBOR,21,300\n")
        other = "Sample_ID,Reference_ID,Position,Depth\nPL-0901-c,TESTREF-HARBOR-B,64,500\n"
        ReviewFindings4Test.second_reference_with(self, [(unnamed, "depth_unnamed.csv", "positions"),
                                                         (both, "depth_both.csv", "positions"),
                                                         (other, "depth_b.csv", "positions")])
        batch_id = self.stage("fix-s", [(REFERENCE_FASTA, "again.fasta", "reference")], mode="correct",
                              reference_effect="retire", snapshot="2026-11-22", note="x")
        client, _ = self.login("owner")
        listed = ("Retired with the earlier reference TESTREF-HARBOR-B: depth_unnamed.csv (positions, batch b2, "
                  "revision 2: records no reference name); depth_both.csv (positions, batch b2, revision 2: also "
                  "holds rows on TESTREF-HARBOR-B); depth_b.csv (positions, batch b2, revision 2: called against "
                  "TESTREF-HARBOR-B).")
        self.assertIn(listed, flat(client.get(f"/studies/{self.study_id}/batches/{batch_id}").get_data(as_text=True)))
        self.assertEqual(commit_batch(self.db, self.store, batch_id)[0], "committed")
        self.assertIn(listed, flat(client.get(f"/studies/{self.study_id}/batches/{batch_id}").get_data(as_text=True)))
        status, message = self.analyze(3)
        self.assertEqual(status, "succeeded", message)
        expected = {"depth_unnamed.csv": "retired with the earlier reference TESTREF-HARBOR-B: records no reference "
                                         "name",
                    "depth_both.csv": "retired with the earlier reference TESTREF-HARBOR-B: also holds rows on "
                                      "TESTREF-HARBOR-B",
                    "depth_b.csv": "called against the earlier reference TESTREF-HARBOR-B"}
        run = self.runs()[-1]
        reasons = {entry["name"]: {item["reason"] for item in entry["excluded"]}  # one per library of the file
                   for entry in run.input_manifest["files"] if entry["name"] in expected}
        self.assertEqual(reasons, {name: {reason} for name, reason in expected.items()})
        with self.db.session() as session:
            report_id = session.scalars(select(Report.id).where(Report.analysis_run_id == run.id)).first()
        self.assertIsNotNone(report_id)
        history = flat(client.get(f"/studies/{self.study_id}/history").get_data(as_text=True))
        report = flat(client.get(f"/studies/{self.study_id}/reports/{report_id}").get_data(as_text=True))
        for page in (history, report):
            for reason in expected.values():
                self.assertIn(f"{reason} (batch fix-s, revision 3)", page)
            self.assertEqual(page.count("called against the earlier reference"), 1)


class ReviewRunTest(RunCase):
    def test_an_unexpected_error_while_assembling_the_inputs_is_a_recorded_failure(self):
        self.first_batch()
        with patch("study_views.assemble", side_effect=KeyError("units")):
            status, message = self.analyze()
        self.assertEqual(status, "failed")
        runs = self.runs()
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0].status, "failed")
        self.assertIn("The inputs of revision 1 could not be put together (KeyError: 'units')", runs[0].error)


def flat(page):
    """A page as one line of text with single spaces and plain characters (form controls keep their tags)."""

    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<(?!input|select|option)[^>]+>", " ", page)))


if __name__ == "__main__":
    unittest.main()
