"""A study's source with files for the detailed analysis (account group D, step D3b).

Beside the register, an owner may save one address per kind of scientific file. One check reads them all with
the one 10 MB budget and the one deadline, and imports them with the register as ONE batch through the feed
channel; one file that cannot be read means nothing is imported. Two rules hold for the feed only (by hand
today's rules stay, shown here by sending the same files by hand): a record taken out of use by hand does not
come back (R3), and a pooled file must name its sample (R4). A third rule of the feed only is checked before
anything is staged: the further files of one check may hold at most 50,000 rows or records together.

No test uses the network: studies.sources.fetch is replaced by a fake that serves the bytes chosen for each address
(tests/test_source_fetch.py checks the reader itself). Where the real reader runs, its lookup is replaced so that
every host has a loopback address (refused before any connection) and its connect fails the test if called.
"""

import hashlib
import io
import json
import logging
import re
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_study_sources as base  # noqa: E402
from surveillance_fixtures import POOLED_CALLS, POOLED_REGISTER, REFERENCE_FASTA, as_xlsx, to_csv  # noqa: E402
from test_study_integration import text_of  # noqa: E402

import study_views  # noqa: E402
from genomics.input_inspection import ROLE_LABELS  # noqa: E402
from studies import fetch as reader  # noqa: E402
from studies import sources  # noqa: E402
from studies.fetch import Fetched, FetchRefused, TooLarge  # noqa: E402
from studies.ingest import commit_batch, stage_batch  # noqa: E402
from studies.models import Artifact, ImportBatch, StudyChange  # noqa: E402

TOKEN = base.TOKEN
REGISTER_AT = base.ADDRESS  # its secret in a middle part of the path, its last part and the query
DAY = "2026-12-01"  # the register's Snapshot_Date (a past day; the feed refuses a date after tomorrow)
SNV_AT = f"https://calls.example.org/s/{TOKEN}snv/calls-{TOKEN}snvb.csv?key={TOKEN}snvq"
DEPTH_AT = f"https://depth.example.org/s/{TOKEN}pos/depth.csv?key={TOKEN}posq"
REFERENCE_AT = f"https://refs.example.org/s/{TOKEN}ref/reference.fasta"
REGISTER = base.dated(POOLED_REGISTER, DAY)
DEPTH = ("Sample_ID,Reference_ID,Position,Depth\n"
         "PL-0901-a,TESTREF-HARBOR,21,400\nPL-0901-a,TESTREF-HARBOR,64,500\n"
         "PL-0901-b,TESTREF-HARBOR,21,400\nPL-0901-b,TESTREF-HARBOR,64,480\n")
NO_SAMPLE_VCF = ("##fileformat=VCFv4.2\n##contig=<ID=TESTREF-HARBOR,length=130>\n"
                 "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
                 "TESTREF-HARBOR\t21\t.\tT\tC\t.\tPASS\tDP=400;AF=0.2\n"
                 "TESTREF-HARBOR\t64\t.\tC\tT\t.\tPASS\tDP=500;AF=0.1\n")
WITHDRAWN = ("It holds record(s) that were taken out of use in this study by hand: {ids}. Take them out of the source "
             "file, or import them by hand.")
NO_SAMPLE = "The pooled file names no sample. Add a sample column, or the sample's name in the VCF."
ROLES = [role for role, *_ in study_views.ROLE_FIELDS]
EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "integrated" / "synthetic_mixture_base_counts.csv"


def calls_of(libraries, renamed=None):
    """The pooled calls of these libraries, optionally under other library names ({old: new})."""

    table = pd.read_csv(io.StringIO(POOLED_CALLS), dtype=str, keep_default_na=False)
    table = table[table["Sample_ID"].isin(libraries)].copy()
    table["Sample_ID"] = table["Sample_ID"].map(lambda name: (renamed or {}).get(name, name))
    return to_csv(table)


class FilesCase(base.CheckCase):
    def setUp(self):
        super().setUp()
        self.by_address, self.calls, self.pause = {}, [], 0

    def fake_fetch(self, address, **options):
        """The bytes chosen for this address; an exception or a function is raised or called. The budget is kept
        as the real reader keeps it: more bytes than `max_bytes` is TooLarge."""

        self.fetched.append(address)
        self.calls.append((address, options["max_bytes"], options["deadline"], time.monotonic()))
        time.sleep(self.pause)  # a slow host: the clock moves on between two files
        item = self.by_address[address]
        if callable(item):
            item = item(address, **options)
        if isinstance(item, BaseException):
            raise item
        content = item.encode("utf-8") if isinstance(item, str) else item
        if len(content) > options["max_bytes"]:
            raise TooLarge()
        return Fetched(content, hashlib.sha256(content).hexdigest())

    def save_files(self, files, address=REGISTER_AT, client=None, token=None):
        """Save the register address with these file addresses ({role: address}); returns the sentence shown."""

        form = {"_csrf": token or self.token, "section": "source", "source_address": address,
                "source_namespace": "HARBOR-LIMS", "source_mode": "delta",
                **{f"source_file_{role}": value for role, value in files.items()}}
        response = (client or self.client).post(f"/studies/{self.study_id}/settings", data=form)
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:300])
        page = (client or self.client).get(response.headers["Location"]).get_data(as_text=True)
        return re.search(r'<div class="notice-box panel" role="status"><p>(.*?)</p>', page, re.S).group(1)

    def saved_files(self, files):
        self.assertEqual(self.save_files(files), sources.SAVED)

    def serve(self, **files):
        """The register and these files ({role: content}) at their addresses."""

        self.by_address = {REGISTER_AT: REGISTER, **{ADDRESSES[role]: content for role, content in files.items()}}

    def by_hand(self, key, files, mode="add", channel="manual", **options):
        """A batch of scientific files sent by hand: (status, problems and conflicts as text)."""

        batch_id = stage_batch(self.db, self.store, self.study_id, self.owner_id, "HARBOR-LIMS", key, "delta",
                               "2026-11-20", [(content.encode(), name, *role) for content, name, *role in files],
                               channel, scientific_mode=mode, **options)
        with self.db.session() as session:
            batch = session.get(ImportBatch, batch_id)
            status, summary = batch.status, batch.summary
        if status != "staged":
            return status, " | ".join(summary["problems"] + summary["conflicts"])
        return commit_batch(self.db, self.store, batch_id)[:2]

    def artifact_id(self, name):
        with self.db.session() as session:
            return session.scalars(select(Artifact.id).join(ImportBatch, Artifact.batch_id == ImportBatch.id)
                                   .where(Artifact.filename == name, ImportBatch.status == "committed")
                                   .order_by(Artifact.id.desc())).first()

    def feed_files(self):
        """(file name, role) of every file of the study's feed batches, in order."""

        with self.db.session() as session:
            return [(artifact.filename, artifact.role) for artifact in session.scalars(
                select(Artifact).join(ImportBatch, Artifact.batch_id == ImportBatch.id)
                .where(ImportBatch.study_id == self.study_id, ImportBatch.channel == "feed").order_by(Artifact.id))]

    def libraries(self):
        """The pooled libraries active in the newest revision."""

        with self.db.session() as session:
            number = study_views.latest_revision(session, self.study_id).number
            state = sources.ingest.study_state(session, self.store, self.study_id, number)
        return sorted({key for holder in state["holders"] if holder["role"] == "snv" for key in holder["active"]})


ADDRESSES = {"snv": SNV_AT, "positions": DEPTH_AT, "reference": REFERENCE_AT}


class FeedRulesTest(FilesCase):
    def test_a_withdrawn_record_does_not_come_back_through_the_feed(self):
        """R3, a rule of the feed only: a record taken out of use by hand (withdrawn alone, or left out of a
        replacement file) is refused when a source file would bring it back; by hand both still can."""

        self.assertEqual(self.by_hand("calls-1", [(POOLED_CALLS, "calls.csv"), (REFERENCE_FASTA, "ref.fasta",
                                                                                 "reference")])[0], "committed")
        extra = calls_of(["PL-0902-a"], {"PL-0902-a": "PL-0903-a"})
        self.assertEqual(self.by_hand("calls-2", [(extra, "calls_run2.csv")])[0], "committed")
        withdrawn = self.by_hand("withdraw", [], mode="replace", note="contaminated run",
                                 replaces=[self.artifact_id("calls_run2.csv")])
        self.assertEqual(withdrawn[0], "committed", withdrawn)  # PL-0903-a is withdrawn alone
        smaller = calls_of(["PL-0901-a", "PL-0901-b"])
        replaced = self.by_hand("new-export", [(smaller, "calls_v2.csv")], mode="replace", note="new export",
                                replaces=[self.artifact_id("calls.csv")])
        self.assertEqual(replaced[0], "committed", replaced)  # PL-0902-a is left out of the replacement
        self.assertEqual(self.libraries(), ["PL-0901-a", "PL-0901-b"])
        self.saved_files({"snv": SNV_AT})
        held = self.held()
        for library, content in (("PL-0903-a", extra), ("PL-0902-a", calls_of(["PL-0902-a"]))):
            with self.subTest(library):
                self.serve(snv=content)
                sentence = self.press()
                self.assertEqual(sentence, "Not imported from files.example.org: "
                                 + WITHDRAWN.format(ids=library) + base.UNCHANGED)
                self.assertEqual(self.batches()[-1][2:4], ("feed", "rejected"))
                self.assertEqual(self.held(), held)
        # Records still in use (in the replacement file) pass, although the replaced file holds them too.
        self.serve(snv=calls_of(["PL-0901-a", "PL-0901-b"]))
        self.assertTrue(self.press().startswith("Imported from files.example.org. Revision 5: 3 new"))
        # By hand both still can, on the upload page and when a one-off analysis is kept in the study.
        for library, content, channel in (("PL-0903-a", extra, "manual"),
                                          ("PL-0902-a", calls_of(["PL-0902-a"]), "one-off")):
            with self.subTest(by_hand=library):
                status, message = self.by_hand(f"again-{library}", [(content, f"{library}.csv")], channel=channel)
                self.assertEqual(status, "committed", message)
        self.assertEqual(self.libraries(), ["PL-0901-a", "PL-0901-b", "PL-0902-a", "PL-0903-a"])

    def test_the_sentence_names_at_most_six_withdrawn_records(self):
        names = [f"PL-10{number:02d}-a" for number in range(8)]
        heading = POOLED_CALLS.split("\n", 1)[0] + "\n"
        many = heading + "".join(calls_of(["PL-0902-a"], {"PL-0902-a": name}).split("\n", 1)[1] for name in names)
        self.assertEqual(self.by_hand("calls-1", [(POOLED_CALLS, "calls.csv"), (REFERENCE_FASTA, "ref.fasta",
                                                                                 "reference")])[0], "committed")
        self.assertEqual(self.by_hand("calls-2", [(many, "calls_many.csv")])[0], "committed")
        withdrawn = self.by_hand("withdraw", [], mode="replace", note="contaminated run",
                                 replaces=[self.artifact_id("calls_many.csv")])
        self.assertEqual(withdrawn[0], "committed", withdrawn)
        self.saved_files({"snv": SNV_AT})
        self.serve(snv=many)
        self.assertTrue(self.press().startswith("Not imported from files.example.org: It holds record(s)"))
        with self.db.session() as session:
            summary = session.scalars(select(ImportBatch.summary).where(ImportBatch.channel == "feed")).one()
        self.assertIn(WITHDRAWN.format(ids=", ".join(names[:6]) + " (+2 more)"), summary["conflicts"])

    def test_a_pooled_file_without_a_sample_name_is_refused_in_the_feed(self):
        """R4, a rule of the feed only: by hand the library takes the name of the uploaded file; in the feed that
        name is ours ("snv"), so a pooled file must name its sample."""

        self.saved_files({"snv": SNV_AT})
        self.serve(snv=NO_SAMPLE_VCF)
        held = self.held()
        self.assertEqual(self.press(), f"Not imported from files.example.org: {NO_SAMPLE}{base.UNCHANGED}")
        self.assertEqual(self.batches()[-1][2:4], ("feed", "rejected"))
        self.assertEqual(self.feed_files(), [("register.csv", "register"), ("snv.vcf", "snv")])
        self.assertEqual(self.held(), held)
        self.assertEqual(self.by_hand("by-hand", [(NO_SAMPLE_VCF, "WW-0412.vcf")])[0], "committed")
        with self.db.session() as session:
            summary = session.scalars(select(ImportBatch.summary).where(ImportBatch.batch_key == "by-hand")).one()
        self.assertEqual(summary["scientific"]["file_name_ids"], ["WW-0412"])  # by hand: the uploaded file's name
        # The same when a one-off analysis is kept in the study: the rule is the feed's alone.
        other = NO_SAMPLE_VCF.replace("AF=0.2", "AF=0.3")
        self.assertEqual(self.by_hand("kept", [(other, "WW-0500.vcf")], channel="one-off")[0], "committed")


class NamesAndCountsTest(unittest.TestCase):
    def test_a_further_file_is_named_by_its_role_and_its_bytes(self):
        mark = b"\xef\xbb\xbf"  # a byte order mark, as spreadsheet programs write it
        for content, name in ((b"LOCUS       TESTREF-HARBOR 130 bp DNA\n", "annotation.gb"),
                              (b"##gff-version 3\nTESTREF-HARBOR\t.\tgene\t1\t9\n", "annotation.gff3"),
                              (mark + b"\r\n\n>SEQ-1\r\nACGT\r\n", "annotation.fasta"),
                              (mark + b"##fileformat=VCFv4.2\n", "annotation.vcf"),
                              (b"a\tb\tc\n1\t2\t3\n", "annotation.tsv"), (b"a,b\n1,2\n", "annotation.csv"),
                              (b"PK\x03\x04", "annotation.xlsx")):
            with self.subTest(name):
                self.assertEqual(sources.file_name("annotation", content), name)

    def test_what_is_counted_in_a_further_file(self):
        """The sequences of a FASTA file, else the lines (line breaks of any kind); the lines of a VCF times its
        sample columns and those of a wide matrix times its mutation columns, because each of those cells becomes
        a record; the rows of a workbook."""

        lines = POOLED_CALLS.count("\n")
        self.assertEqual(sources.file_rows("fasta.fasta", b">A\nACGT\nACGT\n>B\nACGT\n>C\nAC\n"), 3)
        for name, line_break in (("LF", "\n"), ("CR LF", "\r\n"), ("CR", "\r")):
            with self.subTest(name):
                content = POOLED_CALLS.replace("\n", line_break).encode()
                self.assertEqual(sources.file_rows("snv.csv", content), lines)
        self.assertEqual(sources.file_rows("snv.vcf", NO_SAMPLE_VCF.encode()), NO_SAMPLE_VCF.count("\n"))
        two_samples = NO_SAMPLE_VCF.replace("INFO\n", "INFO\tFORMAT\tLIB-1\tLIB-2\n")
        self.assertEqual(sources.file_rows("snv.vcf", two_samples.encode()), 2 * NO_SAMPLE_VCF.count("\n"))
        # A narrow heading line before the real one does not hide the sample columns (the reader uses the last).
        hidden = two_samples.replace("#CHROM", "#CHROM\tPOS\n#CHROM", 1)
        self.assertEqual(sources.file_rows("snv.vcf", hidden.encode()), 2 * hidden.count("\n"))
        wide = "Sample_ID,A21C,T64C,G70A,C88T\nPL-1,0.1,0.2,,0.4\nPL-2,0.3,,,\n"
        self.assertEqual(sources.file_rows("snv.csv", wide.encode()), 3 * 4)
        self.assertEqual(sources.file_rows("snv.tsv", ("a note\n" + wide.replace(",", "\t")).encode()), 4 * 4)
        self.assertEqual(sources.file_rows("snv.xlsx", as_xlsx(wide)), 2 * 4)
        self.assertEqual(sources.file_rows("positions.xlsx", as_xlsx(DEPTH)), 4)
        self.assertEqual(sources.file_rows("positions.xlsx", b"PK\x03\x04 not a workbook"), 0)  # left to the import
        # A genome annotation is not rows of the study; the same bytes in another role are counted.
        genbank = b"LOCUS       TESTREF-HARBOR\n" + b"        1 acgtacgtac\n" * 9
        self.assertEqual([sources.file_rows(name, genbank) for name in ("annotation.gb", "snv.gb")], [0, 10])
        gff = b"##gff-version 3\n" + b"TESTREF-HARBOR\t.\tgene\t1\t9\t.\t+\t.\tID=g\n" * 4
        self.assertEqual([sources.file_rows(name, gff) for name in ("annotation.gff3", "metadata.gff3")], [0, 5])
        # The number: above the project's own synthetic per-position example, which has 24,000 rows.
        self.assertEqual(sources.FEED_MAX_FILE_ROWS, 50_000)
        self.assertEqual(sources.file_rows("positions.csv", EXAMPLE.read_bytes()), 24_001)


class FeedFilesTest(FilesCase):
    def test_further_files_with_too_many_rows_are_refused_in_the_feed_only(self):
        """A validation rule of the feed only, like the register's 20,000 rows: the further files of one check
        may hold at most FEED_MAX_FILE_ROWS rows or records together. More is refused before anything is staged
        (a file of very many records held the server for most of a minute). By hand today's rules stay."""

        self.saved_files({"snv": SNV_AT, "positions": DEPTH_AT})
        self.serve(snv=POOLED_CALLS, positions=DEPTH)
        rows = POOLED_CALLS.count("\n") + DEPTH.count("\n")
        held = self.held()
        with patch.object(sources, "FEED_MAX_FILE_ROWS", rows - 1), \
                patch("studies.sources.ingest.import_batch", side_effect=AssertionError("staged")):
            self.assertEqual(self.press(), "Not imported from files.example.org: the files for the detailed "
                             f"analysis hold {rows} rows or records together; a source may bring at most {rows - 1} "
                             "in one check." + base.UNCHANGED)
        self.assertEqual((self.batches(), self.held()), ([], held))
        self.assertIsNone(self.row().last_sha256)  # the next check tries again
        with patch.object(sources, "FEED_MAX_FILE_ROWS", 1):  # by hand the same files are imported
            status, message = self.by_hand("by-hand", [(calls_of(["PL-0902-a"]), "calls.csv"), (DEPTH, "depth.csv")])
            self.assertEqual(status, "committed", message)
        with patch.object(sources, "FEED_MAX_FILE_ROWS", rows):  # exactly the limit is imported
            self.assertTrue(self.press().startswith("Imported from files.example.org."))
        settings = text_of(self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True))
        self.assertIn(f"together they may hold at most {sources.FEED_MAX_FILE_ROWS:,} rows or records", settings)

    def test_new_pooled_samples_are_added(self):
        self.assertEqual(self.by_hand("calls-1", [(POOLED_CALLS, "calls.csv"), (REFERENCE_FASTA, "ref.fasta",
                                                                                 "reference")])[0], "committed")
        self.saved_files({"snv": SNV_AT, "positions": DEPTH_AT, "reference": REFERENCE_AT})
        extra = calls_of(["PL-0902-a"], {"PL-0902-a": "PL-0904-a"})
        self.serve(snv=extra, positions=DEPTH, reference=REFERENCE_FASTA)
        sentence = self.press()
        self.assertTrue(sentence.startswith("Imported from files.example.org. Revision 2: 3 new and 0 changed "
                                            "specimen"), sentence)
        self.assertEqual(self.fetched, [REGISTER_AT, REFERENCE_AT, SNV_AT, DEPTH_AT])  # the order of the form
        [(_, _, channel, status, feed)] = self.batches()[1:]
        self.assertEqual((channel, status, feed), ("feed", "committed", {"host": base.HOST, "trigger": "button"}))
        # Named by role, with an ending chosen from the bytes; never from the address.
        self.assertEqual(self.feed_files(), [("register.csv", "register"), ("reference.fasta", "reference"),
                                             ("snv.csv", "snv"), ("positions.csv", "positions")])
        self.assertEqual(self.libraries(), ["PL-0901-a", "PL-0901-b", "PL-0902-a", "PL-0904-a"])
        # The hash that decides "same file" covers every file.
        self.fetched.clear()
        self.assertEqual(self.press(), base.sources.SAME.format(host=base.HOST))
        self.serve(snv=calls_of(["PL-0902-a"], {"PL-0902-a": "PL-0905-a"}), positions=DEPTH, reference=REFERENCE_FASTA)
        self.assertTrue(self.press().startswith("Imported from files.example.org. Revision 3: 0 new and 0 changed"))
        self.assertIn("PL-0905-a", self.libraries())

    def test_one_unreadable_file_imports_nothing(self):
        self.saved_files({"snv": SNV_AT, "positions": DEPTH_AT})
        held, last = self.held(), self.row().last_sha256
        label = ROLE_LABELS["positions"]
        for name, item, reason in (
                ("refused by the reader", FetchRefused("depth.example.org answered HTTP 404."),
                 f"{label}: depth.example.org answered HTTP 404."),
                ("damaged gzip", b"\x1f\x8b\x08\x00broken", "Not imported from files.example.org: "
                 + sources.DAMAGED)):
            with self.subTest(name):
                self.serve(snv=POOLED_CALLS, positions=item)
                self.assertEqual(self.press(), reason + base.UNCHANGED)
                self.assertEqual(self.batches(), [])
                self.assertEqual(self.held(), held)
                self.assertEqual(self.row().last_sha256, last)  # the next check tries again
                self.assertEqual(self.row().last_message, reason)

    def test_all_files_share_one_limit_and_one_deadline(self):
        self.saved_files({"snv": SNV_AT, "positions": DEPTH_AT})
        self.serve(snv=POOLED_CALLS, positions=DEPTH)
        self.pause = 0.05
        self.assertTrue(self.press().startswith("Imported from"))
        sizes = [len(REGISTER.encode()), len(POOLED_CALLS.encode())]
        limit = base.sources.FETCH_MAX_BYTES
        self.assertEqual([call[1] for call in self.calls], [limit, limit - sizes[0], limit - sum(sizes)])
        self.assertEqual(len({call[2] for call in self.calls}), 1)  # one deadline for every file
        self.assertGreater(self.calls[2][3], self.calls[0][3])  # although the clock moved on
        self.assertLessEqual(self.calls[0][2] - self.calls[0][3], sources.FETCH_SECONDS)
        self.calls.clear()
        with patch.object(sources, "FETCH_MAX_BYTES", sum(sizes) + len(DEPTH) - 1):  # one byte short in total
            self.serve(snv=POOLED_CALLS + "\n", positions=DEPTH)
            held = self.held()
            self.assertEqual(self.press(), f"{ROLE_LABELS['positions']}: {reader.TOO_LARGE}{base.UNCHANGED}")
        self.assertEqual(self.held(), held)
        self.assertEqual(len(self.batches()), 1)

    def test_changed_content_of_a_known_record_is_refused(self):
        self.saved_files({"snv": SNV_AT})
        self.serve(snv=POOLED_CALLS)
        self.assertTrue(self.press().startswith("Imported from"))
        changed = POOLED_CALLS.replace("PL-0901-a,PW-0901,TESTREF-HARBOR,21,T,C,0.2000",
                                       "PL-0901-a,PW-0901,TESTREF-HARBOR,21,T,C,0.2100")
        self.assertNotEqual(changed, POOLED_CALLS)
        held = self.held()
        self.serve(snv=changed)
        sentence = self.press()
        self.assertTrue(sentence.startswith("Not imported from files.example.org: Pooled library PL-0901-a: already "
                                            "in the study with different content"), sentence)
        self.assertEqual(self.held(), held)
        # The sentence says "stage these files again as a correction": the refused batch under History keeps the
        # files, and an uploader stages them again there by hand.
        self.assertIn("stage these files again as a correction", sentence)
        refused = self.batches()[-1]
        self.assertEqual(refused[2:4], ("feed", "rejected"))
        self.assertIn("Stage these files again</button>", self.batch_page(refused[0]))
        response = self.client.post(f"/studies/{self.study_id}/batches/{refused[0]}/restage", data={
            "_csrf": self.token, "scientific_mode": "correct", "note": "the laboratory corrected one frequency"})
        self.assertEqual(response.status_code, 302)
        again = int(response.headers["Location"].rsplit("/", 1)[1])
        self.assertIn("Revision 2", text_of(self.commit(again)))
        self.assertEqual(self.batches()[-1][2:4], ("manual", "committed"))


class FilesPrivacyTest(FilesCase):
    def test_the_file_addresses_never_appear_outside_the_owners_form(self):
        """For every role: not on a page, in a file name, a log line, the change history or a download; the
        owner's settings form shows each address in its own field only."""

        records = []
        handler = logging.Handler(logging.DEBUG)
        handler.emit = records.append
        root = logging.getLogger()
        root.addHandler(handler)
        self.addCleanup(root.removeHandler, handler)

        def blocked(address, **options):  # the real reader, with a lookup that answers a loopback address
            def connect(*arguments):
                self.fail("the reader opened a connection")

            with patch.object(reader.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]), \
                    patch.object(reader, "connect", side_effect=connect):
                return reader.fetch(address, **options)  # not patched: the real one

        # A further address is checked as the register address is, before anything is saved.
        self.assertEqual(self.save_files({"snv": f"https://127.0.0.1/{TOKEN}.csv"}), "Not saved. "
                         f"{ROLE_LABELS['snv']}: The address must name a public host, such as files.example.org.")
        self.assertIsNone(self.row())
        viewer, _ = self.login("viewer")
        for role in ROLES:
            address = f"https://{role.replace('_', '-')}.example.org/s/{TOKEN}{role}/f-{TOKEN}x.csv?key={TOKEN}q"
            with self.subTest(role):
                self.assertEqual(self.save_files({role: address}), sources.SAVED)
                self.by_address = {REGISTER_AT: REGISTER, address: blocked}
                host = f"{role.replace('_', '-')}.example.org"
                self.assertEqual(self.press(), f"{ROLE_LABELS[role]}: The host {host} has a private, local or "
                                 "reserved network address, so it is not contacted." + base.UNCHANGED)
                settings_page = self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
                field = re.escape(address.replace("&", "&amp;"))
                self.assertEqual(len(re.findall(f'name="source_file_{role}" maxlength="500" value="{field}"',
                                                settings_page)), 1)
                self.assertIn(host, settings_page)  # the printed summary and the change history name the host
                settings_page = re.sub(r'name="source_[a-z_]+" maxlength="500" value="[^"]*"', "", settings_page)
                self.assertNotIn(TOKEN, settings_page)
                for client in (self.client, viewer):
                    pages = [self.study_page(client=client),
                             client.get(f"/studies/{self.study_id}/history").get_data(as_text=True)]
                    self.assertIn(host, pages[0])  # the problem line names the host
                    for page in pages:
                        self.assertNotIn(TOKEN, page)
        # One check that imports, then every link of the pages is fetched: file names and downloads.
        self.save_files({"snv": SNV_AT, "positions": DEPTH_AT})
        self.serve(snv=POOLED_CALLS, positions=DEPTH)
        self.assertTrue(self.press().startswith("Imported from"))
        for client in (self.client, viewer):
            pages = [self.study_page(client=client), client.get(f"/studies/{self.study_id}/history").get_data(
                as_text=True)] + [self.batch_page(batch[0], client) for batch in self.batches()]
            fetched = base.PrivacyTest.downloads(self, client, pages)
            self.assertGreaterEqual(len([item for item in fetched if item[2]]), 3)
            for page in pages:
                self.assertNotIn(TOKEN, page)
            for link, _, disposition, content in fetched:
                self.assertNotIn(TOKEN, link + disposition, link)
                self.assertNotIn(TOKEN.encode(), content, link)
        with self.db.session() as session:
            changes = [json.dumps([change.before, change.after]) for change in session.scalars(
                select(StudyChange).where(StudyChange.study_id == self.study_id))]
            names = list(session.scalars(select(Artifact.filename).where(Artifact.study_id == self.study_id)))
            summaries = [json.dumps(batch.summary) for batch in session.scalars(
                select(ImportBatch).where(ImportBatch.study_id == self.study_id))]
        self.assertEqual(len(changes), len(ROLES) + 1)
        self.assertTrue(any("calls.example.org" in change for change in changes))
        for text in changes + names + summaries:
            self.assertNotIn(TOKEN, text)
        texts = [record.getMessage() for record in records]
        texts += [str(record.exc_info[1]) for record in records if record.exc_info]
        for text in texts:
            self.assertNotIn(TOKEN, text)
        self.assertNotIn(TOKEN, base.html.unescape(self.study_page()))


if __name__ == "__main__":
    unittest.main()
