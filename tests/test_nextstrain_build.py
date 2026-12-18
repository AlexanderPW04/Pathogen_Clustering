"""The collaborator's public Nextstrain build (account group D): the reader of the build's file (step D4a) and the
tick box, the check and the one closed box on the study page (step D4b).

No test uses the network: the reader studies.fetch.fetch is replaced by a fake (tests/test_source_fetch.py checks
the reader itself), and the one test that lets the real reader refuse an address fails if a name is looked up.
The build is tests/fixtures/nextstrain/synthetic_build.json, made by hand: every name and label is invented.
"""

import html
import io
import json
import re
import sys
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from surveillance_fixtures import COHORT, CONTRACT_A  # noqa: E402
from test_study_integration import COHORT_FILES, text_of  # noqa: E402
from test_study_sources import ADDRESS, FORBIDDEN_WORDS, CheckCase  # noqa: E402

from studies import fetch as fetch_module  # noqa: E402
from studies import sources  # noqa: E402
from studies.config import BUILD_SECONDS, FETCH_MAX_BYTES  # noqa: E402
from studies.fetch import FetchRefused, TooLarge  # noqa: E402
from studies.models import Membership, Study, StudyChange, StudySource, User  # noqa: E402
from studies.nextstrain_build import (MAX_BRACKETS, MAX_SAMPLES, NOT_V2, TOO_LARGE, BuildRefused,  # noqa: E402
                                      read_build)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "nextstrain" / "synthetic_build.json"
BUILD = FIXTURE.read_bytes()
DATASET = "https://nextstrain.example.org/groups/synthetic-lab/harbor"
FIELD = "clade_membership"
# The fixture's tips in the order of the tree, with their labels in the field above.
TIPS = [["IND_A", "SYNTH-1"], ["IND_C", "SYNTH-2"], ["SYN-FAILED-005", "SYNTH-1"], ["ind_b", "SYNTH-2"],
        ["IND-D", "SYNTH-1"], ["OTHER_1", "SYNTH-3"]]
# The contract register with the genome IDs the build is compared with: four usable genomes (IND_A to IND_D) and
# SYN-FAILED-005, whose genome failed QC.
REGISTER = (CONTRACT_A.replace("DEMO-SEQ001", "IND_A").replace("DEMO-SEQ002", "IND_B")
            .replace("DEMO-SEQ003", "IND_C").replace("DEMO-SEQ004", "IND_D").replace("DEMO-SEQ005", "SYN-FAILED-005"))
NOT_READ = ("The Nextstrain connection was saved. It is a link: no data are sent to or fetched from the build.")
READ_NEXT = "The Nextstrain connection was saved. The build is read at the next check."
HALF = "\ud800"  # half of a character pair: JSON may hold it (written "\\ud800"), no page can send it


def build_of(tips, updated="2026-11-30", field=FIELD, tree_as_list=False):
    """A small v2 build with these [name, label] tips under one root."""

    nodes = [{"name": name, "node_attrs": {field: {"value": label}}} for name, label in tips]
    tree = nodes if tree_as_list else {"name": "root", "children": nodes}
    return json.dumps({"version": "v2", "meta": {"updated": updated, "colorings": [{"key": field}]},
                       "tree": tree}).encode()


def many_genomes(count):
    """A register of `count` usable genomes G-000, G-001, ... (the first row of the contract register, renamed)."""

    heading, first = CONTRACT_A.splitlines()[:2]
    rows = [first.replace("DEMO-SP001", f"SP-{number:03d}").replace("DEMO-SEQ001", f"G-{number:03d}")
            for number in range(count)]
    return "\n".join([heading, *rows]) + "\n"


def deep_build(depth):
    """A build whose tree is one line of `depth` nodes, written out without recursion."""

    return (b'{"version": "v2", "meta": {}, "tree": ' + b'{"name": "n", "children": [' * depth
            + b'{"name": "TIP"}' + b"]}" * depth + b"}")


class ReadBuildTest(unittest.TestCase):
    """Step D4a: read_build alone."""

    def test_names_labels_and_date_from_one_tree_and_from_a_list(self):
        read = read_build(BUILD, FIELD)
        self.assertEqual(read, {"updated": "2026-11-30", "samples": TIPS, "note": ""})
        self.assertIn(b"SYNTHETIC test build, not real data", BUILD)
        # The schema allows the tree to be a list of nodes (several subtrees).
        data = json.loads(BUILD)
        data["tree"] = data["tree"]["children"]
        self.assertEqual(read_build(json.dumps(data).encode(), FIELD)["samples"], TIPS)
        # Without a label field: names only.
        self.assertEqual(read_build(BUILD)["samples"], [[name, ""] for name, _ in TIPS])
        self.assertEqual(read_build(BUILD, "country")["samples"][-1], ["OTHER_1", "Elsewhere"])
        # A field the build does not have: read without labels, and the owner is told the fields it has.
        unknown = read_build(BUILD, "lineage")
        self.assertEqual(unknown["samples"], [[name, ""] for name, _ in TIPS])
        self.assertEqual(unknown["note"], "The build has no field named lineage. It has: clade_membership, country, "
                                          "num_date.")

    def test_a_very_deep_tree_is_read_or_refused_but_never_crashes(self):
        self.assertEqual(read_build(deep_build(400))["samples"], [["TIP", ""]])
        for depth in (5_000, 200_000):  # deeper than Python's recursion limit; 200,000 is under the bracket limit
            with self.subTest(depth=depth):
                with self.assertRaises(BuildRefused) as refused:
                    read_build(deep_build(depth))
                self.assertEqual(refused.exception.sentence, NOT_V2)

    def test_too_large_too_nested_and_other_versions_are_refused(self):
        def refused(content, field=""):
            with self.assertRaises(BuildRefused) as caught:
                read_build(content, field)
            return caught.exception.sentence

        self.assertEqual(refused(BUILD + b" " * (FETCH_MAX_BYTES - len(BUILD) + 1)), TOO_LARGE)
        read_build(BUILD + b" " * (FETCH_MAX_BYTES - len(BUILD)))  # exactly the limit is read
        # Too many brackets is refused before the file is parsed (parsing it is what needs the memory).
        with patch("studies.nextstrain_build.json.loads", side_effect=AssertionError("parsed")):
            self.assertEqual(refused(b"[" * (MAX_BRACKETS // 2 + 1) + b"{" * (MAX_BRACKETS // 2)), TOO_LARGE)
        self.assertEqual(refused(b"[" * MAX_BRACKETS), NOT_V2)  # at the limit it is parsed (and is no build)
        tips = [[f"S{number}", "x"] for number in range(MAX_SAMPLES)]
        self.assertEqual(len(read_build(build_of(tips))["samples"]), MAX_SAMPLES)
        self.assertEqual(refused(build_of(tips + [["ONE_MORE", "x"]])), TOO_LARGE)
        data = json.loads(BUILD)
        for name, content in [("not JSON", b"<html>a page</html>"), ("not UTF-8", b'{"version": "v2\xff"}'),
                              ("a list", b"[]"), ("version 1", json.dumps({**data, "version": "v1"}).encode()),
                              ("no version", json.dumps({key: data[key] for key in ("meta", "tree")}).encode()),
                              ("no meta", json.dumps({"version": "v2", "tree": data["tree"]}).encode()),
                              ("tree is text", json.dumps({**data, "tree": "IND_A"}).encode()),
                              ("empty", b"")]:
            with self.subTest(name):
                self.assertEqual(refused(content, FIELD), NOT_V2)

    def test_long_or_odd_names_labels_and_dates(self):
        tips = [["A" * 200, "kept"], ["B" * 201, "left out"], [42, 7], [1.5, True], [True, "a true name"],
                [["a", "list"], "x"], [None, "no name"], ["  SPACED  ", "  " + "L" * 300], ["OBJ", {"a": 1}],
                ["   ", "a blank name"], ["<script>alert(1)</script>", "<b>bold</b>"]]
        read = read_build(build_of(tips), FIELD)
        # A name is kept as the build gives it, spaces included: names are compared exactly. A label is trimmed
        # and cut.
        self.assertEqual(read["samples"], [["A" * 200, "kept"], ["42", "7"], ["1.5", ""], ["  SPACED  ", "L" * 200],
                                           ["OBJ", ""], ["<script>alert(1)</script>", "<b>bold</b>"]])
        for updated, shown in [("2026-XX-XX", "2026-XX-XX"), ("2026-11-30T10:00", "not stated"),
                               (20261130, "not stated"), ("30.11.2026", "not stated"), (None, "not stated"),
                               ("2026-11-30\n", "not stated")]:  # a final line break is not the schema's form
            with self.subTest(updated=updated):
                self.assertEqual(read_build(build_of([["A", "x"]], updated=updated))["updated"], shown)
        # Children that are not nodes, and a node with an empty list of children (a tip).
        odd = json.dumps({"version": "v2", "meta": {"colorings": "none"},
                          "tree": {"name": "root", "children": [1, "x", None, {"name": "T", "children": []}]}})
        self.assertEqual(read_build(odd.encode(), FIELD)["samples"], [["T", ""]])
        # A field name is cut at 200 characters in the sentence that lists the build's fields, as a label is.
        long_names = build_of([["A", "x"]], field="k" * 900)
        self.assertEqual(read_build(long_names, "lineage")["note"],
                         "The build has no field named lineage. It has: " + "k" * 200 + ".")

    def test_half_of_a_character_pair_is_never_kept(self):
        """Such text cannot be sent in a page or written as UTF-8 (the study page answered with an error): in a
        label and in a field name it becomes "?"; a name with it is left out, as a name that is too long is."""

        data = {"version": "v2", "meta": {"colorings": [{"key": "odd" + HALF}]},
                "tree": {"name": "root", "children": [
                    {"name": "IND_A", "node_attrs": {FIELD: {"value": "SYN" + HALF}, "attr" + HALF: {"value": "x"}}},
                    {"name": "IND_C" + HALF, "node_attrs": {FIELD: {"value": "SYNTH-2"}}}]}}
        content = json.dumps(data).encode()
        self.assertIn(b"\\ud800", content)
        read = read_build(content, FIELD)
        self.assertEqual(read["samples"], [["IND_A", "SYN?"]])
        unknown = read_build(content, "lineage")
        self.assertEqual(unknown["note"], "The build has no field named lineage. It has: odd?, clade_membership, "
                                          "attr?.")
        for kept in (read, unknown):
            json.dumps(kept, ensure_ascii=False).encode("utf-8")  # raises if half a pair is left


# ---------------------------------------------------------------------------------------------
# Step D4b: the tick box, the check and the box on the study page
# ---------------------------------------------------------------------------------------------

def box_of(page):
    """The build's box on a study page: (whole element, summary text, inner text), or None."""

    found = re.search(r'<details[^>]*id="nextstrain-build"[^>]*>(.*?)</details>', page, re.S)
    if not found:
        return None
    summary = re.search(r"<summary>(.*?)</summary>", found.group(1), re.S).group(1)
    return found.group(0), html.unescape(summary.strip()), html.unescape(text_of(found.group(1)))


class BuildCase(CheckCase):
    def setUp(self):
        super().setUp()
        self.build_served, self.build_fetched = [BUILD], []

    def fake_fetch(self, address, **options):
        """The register as CheckCase serves it; the build's address gets the next item of self.build_served."""

        if not address.startswith("https://nextstrain."):
            return super().fake_fetch(address, **options)
        self.build_fetched.append((address, options))
        item = self.build_served.pop(0) if len(self.build_served) > 1 else self.build_served[0]
        if callable(item):
            item = item(address, **options)
        if isinstance(item, BaseException):
            raise item
        return fetch_module.Fetched(item, "0" * 64)

    def connect(self, read=True, field=FIELD, url=DATASET, **fields):
        """Save the Nextstrain section of the settings; returns the sentence shown afterwards."""

        form = {"_csrf": self.token, "section": "nextstrain", "url": url, "build_field": field, **fields}
        if read:
            form["read_build"] = "on"
        response = self.client.post(f"/studies/{self.study_id}/settings", data=form)
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:300])
        page = self.client.get(response.headers["Location"]).get_data(as_text=True)
        return html.unescape(re.search(r'<div class="notice-box panel" role="status"><p>(.*?)</p>', page,
                                       re.S).group(1))

    def build_row(self):
        with self.db.session() as session:
            row = sources.source_row(session, self.study_id, "nextstrain")
            if row is not None:
                session.expunge(row)
            return row

    def owner_replaced(self):
        """A second owner signs in and the first becomes a viewer; the test goes on as the second. Returns the
        second owner's id."""

        with self.db.session() as session:
            second = User(username="second", password_hash=session.get(User, self.owner_id).password_hash)
            session.add(second)
            session.flush()
            session.add(Membership(study_id=self.study_id, user_id=second.id, role="owner"))
            session.scalar(select(Membership).where(Membership.study_id == self.study_id,
                                                    Membership.user_id == self.owner_id)).role = "viewer"
            second_id = second.id
        self.client, self.token = self.login("second")
        return second_id

    def pressed(self):
        """Press the button; returns every sentence shown afterwards."""

        response = self.client.post(f"/studies/{self.study_id}/source/check", data={"_csrf": self.token})
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:300])
        page = self.client.get(response.headers["Location"]).get_data(as_text=True)
        notice = re.search(r'role="status">(.*?)</div>', page, re.S).group(1)
        return [html.unescape(sentence) for sentence in re.findall(r"<p>(.*?)</p>", notice, re.S)]


class BoxTest(BuildCase):
    def test_only_exact_names_match(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.assertEqual(self.connect(), READ_NEXT)
        self.assertIn("Check the source now</button>", self.study_page())  # also when only a build is read
        self.assertEqual(self.pressed(), ["Nextstrain build: read; updated 2026-11-30; 6 sample(s)."])
        self.assertEqual(self.fetched, [])  # this study has no register source: only the build was read
        whole, summary, inner = box_of(self.study_page())
        opening = whole[:whole.index(">") + 1]
        self.assertNotIn("open", opening)  # closed by default
        self.assertIn("no-print", opening)  # never printed
        self.assertEqual(summary, "Nextstrain build updated 2026-11-30: 2 of this study's 4 usable genomes are in it")
        rows = re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td></tr>", whole)
        self.assertEqual(rows, [("IND_A", "SYNTH-1"), ("IND_C", "SYNTH-2")])  # ind_b, IND-D: not the same name
        self.assertIn(f"Label in the build ({FIELD})", inner)
        self.assertIn("These labels are as given by the Nextstrain build. They are not this study's typing and are "
                      "not used in the composition.", inner)
        self.assertRegex(inner, r"Read \d{4}-\d\d-\d\d \d\d:\d\d UTC\. Names are compared exactly\. Date and site "
                                r"filters do not change this box\.")
        for name in ("SYN-FAILED-005", "ind_b", "IND-D", "OTHER_1"):  # failed QC, other spelling, not in the study
            self.assertNotIn(name, whole)
        # A selection of the overview does not change the box.
        self.assertEqual(box_of(self.study_page("?site=Site+B"))[1], summary)
        viewer, _ = self.login("viewer")
        self.assertEqual(box_of(self.study_page(client=viewer))[1], summary)
        self.assertNotIn("Check the source now</button>", self.study_page(client=viewer))
        # Exactly: a name with a space, a line break or a no-break space around it is another name.
        self.build_served = [build_of([["IND_A ", "x"], [" IND_C", "x"], ["IND_B\n", "x"], ["IND_D\u00a0", "x"],
                                       ["\u3000IND_A", "x"], ["IND_C\x1f", "x"]])]
        self.assertEqual(self.pressed(), ["Nextstrain build: read; updated 2026-11-30; 6 sample(s)."])
        whole, summary, inner = box_of(self.study_page())
        self.assertEqual(summary, "Nextstrain build updated 2026-11-30: 0 of this study's 4 usable genomes are in it")
        self.assertNotIn("<table", whole)
        self.assertNotIn(sources.LABELS, inner)  # no label is shown, so nothing is said about labels

    def test_a_build_with_half_of_a_character_pair_leaves_the_study_page_readable(self):
        """It made the study page answer with an error for every member: once as the label of a genome of the
        study, once as a field name in the sentence about an unknown label field."""

        self.send("batch-A", "2026-12-02", REGISTER)
        odd = json.dumps({"version": "v2", "meta": {"colorings": [{"key": "field" + HALF}]},
                          "tree": {"name": "root", "children": [
                              {"name": "IND_A", "node_attrs": {FIELD: {"value": "SYN" + HALF}}}]}}).encode()
        viewer, _ = self.login("viewer")
        for field, shown in ((FIELD, "SYN?"), ("lineage", "It has: field?, clade_membership.")):
            with self.subTest(field):
                self.build_served = [odd]
                self.connect(field=field)
                self.assertEqual(self.pressed(), ["Nextstrain build: read; update date not stated; 1 sample(s)."])
                for client in (self.client, viewer):
                    response = client.get(f"/studies/{self.study_id}")
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(shown, box_of(response.get_data(as_text=True))[2])

    def test_fifty_rows_a_name_twice_an_unknown_field_and_an_archived_study(self):
        self.send("sixty", "2026-12-02", many_genomes(60))
        tips = [[f"G-{number:03d}", f"L{number}"] for number in range(60)] + [["G-000", "SECOND"]]
        self.build_served = [build_of(tips)]
        self.connect()
        self.pressed()
        whole, summary, inner = box_of(self.study_page())
        self.assertEqual(summary, "Nextstrain build updated 2026-11-30: 60 of this study's 60 usable genomes are in "
                                  "it")
        # The first 50 by name, and how many more; a name the build holds twice shows its first label.
        self.assertEqual(re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td></tr>", whole),
                         [(f"G-{number:03d}", f"L{number}") for number in range(50)])
        self.assertIn(" and 10 more. ", inner)
        self.assertIn(sources.LABELS, inner)
        # A label field the build does not have: the sentence that says so, and no label column.
        self.connect(field="lineage")
        self.pressed()
        whole, _, inner = box_of(self.study_page())
        self.assertIn("The build has no field named lineage. It has: clade_membership.", inner)
        self.assertNotIn("Label in the build", whole)
        self.assertEqual(re.findall(r"<tr><td>(.*?)</td></tr>", whole), [f"G-{number:03d}" for number in range(50)])
        self.assertNotIn(sources.LABELS, inner)
        # An archived study keeps the box of its last read, and says that the build is no longer read.
        with self.db.session() as session:
            session.get(Study, self.study_id).archived_at = datetime.now(timezone.utc)
        inner = box_of(self.study_page())[2]
        self.assertIn(sources.ARCHIVED, inner)
        self.assertIn("G-049", inner)

    def test_the_button_waits_for_data_when_only_a_build_is_read(self):
        """The box is shown with the overview, so a study without any batch has no place for it. Pressing the
        button said "read" and the page showed nothing: the button is not offered for a build alone until the
        study has data. A register source is checked from the first day (its file makes the first revision)."""

        self.connect()
        page = self.study_page()
        self.assertNotIn("Check the source now</button>", page)
        self.assertIsNone(box_of(page))
        self.saved(ADDRESS)
        self.assertIn("Check the source now</button>", self.study_page())
        self.saved("", name="")
        self.assertNotIn("Check the source now</button>", self.study_page())
        self.send("batch-A", "2026-12-02", REGISTER)
        page = self.study_page()
        self.assertIn("Check the source now</button>", page)
        self.assertEqual(box_of(page)[1], "Nextstrain build: not read yet.")

    def test_labels_stay_in_the_one_box(self):
        self.send("accessions-feb", "2027-03-01", (COHORT, "lab_accessions_feb.csv"), COHORT_FILES)

        def numbers_and_rows():
            """Metrics, genotype rows and summary, and the overview CSV without the link's own rows. After the tick
            the CSV is built now, not taken from the retained report, so its Analysis_Time words differ."""

            table = self.overview_csv(self.study_page())
            return self.numbers(), table[~table["Record_Type"].isin(["provenance", "nextstrain"])].drop(
                columns="Analysis_Time")

        before = numbers_and_rows()
        self.build_served = [build_of([["ISO-000417", "SYNTH-1"], ["ISO-KX0102", "SYNTH-1"],
                                       ["ISO-KX0103", "SYNTH-2"]])]
        self.connect()
        self.assertEqual(self.pressed(), ["Nextstrain build: read; updated 2026-11-30; 3 sample(s)."])
        after = numbers_and_rows()
        self.assertEqual(after[0], before[0])
        self.assertTrue(after[1].equals(before[1]))
        self.analyze()
        page = self.study_page()
        whole, summary, _ = box_of(page)
        self.assertEqual(summary, "Nextstrain build updated 2026-11-30: 3 of this study's 5 usable genomes are in it")
        self.assertIn("SYNTH-1", whole)
        # Nowhere else: not on the printed page (the box is not printed), not in any page or file a member reaches.
        study_path, files = f"/studies/{self.study_id}", 0
        run = re.search(r'href="/results/([A-Za-z0-9_-]+)/', page).group(1)  # the run's files; its JSON is not linked
        seen, waiting = set(), [study_path, study_path + "/history", f"/results/{run}/analysis_summary.json",
                                study_path + "/overview/surveillance_overview.csv"]
        while waiting:
            link = waiting.pop()
            if link in seen or "/source/check" in link:
                continue
            seen.add(link)
            response = self.client.get(link)
            self.assertEqual(response.status_code, 200, link)
            content = response.data
            if link.split("?")[0] == study_path:  # the study page, also with a selection: only its box
                box = box_of(response.get_data(as_text=True))
                self.assertNotIn("SYNTH", response.get_data(as_text=True).replace(box[0], ""), link)
            else:
                if content[:4] == b"%PDF":
                    content = self.pdf_text(link).encode()  # the text the PDF writes
                if content[:2] == b"PK":  # a workbook or an archive: every member file
                    with zipfile.ZipFile(io.BytesIO(content)) as archive:
                        content = b"".join(archive.read(name) for name in archive.namelist())
                self.assertNotIn(b"SYNTH", content, link)
                files += bool(response.headers.get("Content-Disposition"))
            if response.mimetype == "text/html":
                waiting += [found.replace("&amp;", "&") for found in re.findall(
                    rf'href="(/(?:studies/{self.study_id}|results)/[^"#]*)"', response.get_data(as_text=True))]
        self.assertGreaterEqual(files, 3)  # the exports, the run's files and the retained reports were among them
        self.assertTrue(any("/batches/" in link for link in seen) and any("/reports/" in link for link in seen))
        self.assertTrue(any(link.endswith("analysis_summary.json") for link in seen))

    def test_the_box_escapes_labels(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.build_served = [build_of([["IND_A", "<script>alert(1)</script>"], ["IND_C", '"><b>x</b>']])]
        self.connect()
        self.pressed()
        whole, _, inner = box_of(self.study_page())
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", whole)
        self.assertNotIn("<script>alert", whole)
        self.assertNotIn("<b>x</b>", whole)
        self.assertIn('"><b>x</b>', inner)


class SettingsTest(BuildCase):
    def test_nothing_is_fetched_until_the_owner_ticks_the_box(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.assertEqual(self.connect(read=False, build_label="weekly"), NOT_READ)  # a link saved as before
        self.saved(ADDRESS)
        self.served = [REGISTER]
        for _ in range(2):
            self.pressed()
            self.command(str(self.study_id))
        self.assertEqual((len(self.fetched), self.build_fetched), (4, []))
        self.assertIsNone(self.build_row())
        self.assertIsNone(box_of(self.study_page()))
        # A label field typed without the tick is not kept; the form says when the field is used.
        self.assertEqual(self.connect(read=False, field="country", build_label="weekly"), "Nothing changed.")
        self.assertIsNone(self.build_row())
        settings = self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)
        self.assertIn("for example clade_membership. Used only when the box above is ticked.", text_of(settings))
        self.assertIn('name="build_field" maxlength="200" value=""', settings)
        self.connect()
        self.assertEqual(box_of(self.study_page())[1], "Nextstrain build: not read yet.")
        self.assertEqual(self.build_fetched, [])  # ticking reads nothing either
        self.pressed()
        address, options = self.build_fetched[0]
        self.assertEqual(address, DATASET)
        self.assertEqual(options["accept"], "application/vnd.nextstrain.dataset.main+json, application/json;q=0.9")
        self.connect(read=False)  # unticked: the row is gone, nothing is read again
        self.assertIsNone(self.build_row())
        self.pressed()
        self.command(str(self.study_id))
        self.assertEqual(len(self.build_fetched), 1)
        self.assertIsNone(box_of(self.study_page()))

    def test_ticking_the_box_keeps_the_supplied_date(self):
        details = {"build_label": "weekly", "build_date": "2026-11-30"}
        self.connect(read=False, **details)
        with self.db.session() as session:
            supplied = session.get(Study, self.study_id).nextstrain["updated_at"]

        def note():
            page = text_of(self.study_page())
            return "the retained report of this revision was made before the settings changed" in page

        self.send("batch-A", "2026-12-02", REGISTER)
        self.assertFalse(note())  # its report was made after the connection
        self.assertEqual(self.connect(**details), READ_NEXT)
        self.assertTrue(note())  # the overview now prints another sentence about the link
        self.send("batch-B", "2026-12-02", REGISTER.replace("Site A", "Site C"))
        self.assertFalse(note())
        self.assertEqual(self.connect(field="country", **details), READ_NEXT)
        self.assertFalse(note())  # no overview prints the label field
        self.assertEqual(self.connect(field="country", **details), "Nothing changed.")
        with self.db.session() as session:
            self.assertEqual(session.get(Study, self.study_id).nextstrain["updated_at"], supplied)
            changes = session.scalars(select(StudyChange).where(StudyChange.study_id == self.study_id)
                                      .order_by(StudyChange.id)).all()
            # The tick with the connection; the label field on its own, when it is first given and when it changes.
            self.assertEqual([change.kind for change in changes],
                             ["nextstrain", "nextstrain", "nextstrain_label", "nextstrain_label"])
            self.assertEqual((changes[1].before.get("read_public_file"), changes[1].after["read_public_file"]),
                             (None, True))
            self.assertEqual([(change.before, change.after) for change in changes[2:]],
                             [({}, {"label_field": FIELD}), ({"label_field": FIELD}, {"label_field": "country"})])
        settings = text_of(self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True))
        self.assertIn("supplied by the study owner", text_of(self.study_page()))
        self.assertIn("read public file: not specified → yes", settings)

    def test_another_address_or_label_hides_the_earlier_read(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect()
        for change in ({"field": "country"}, {"url": DATASET + "-2"}):
            with self.subTest(change):
                self.pressed()
                self.assertIn("updated 2026-11-30", box_of(self.study_page())[1])
                self.connect(**{"field": FIELD, **change})
                row = self.build_row()
                self.assertEqual((row.kept, row.last_checked_at, row.last_result), (None, None, None))
                self.assertEqual(box_of(self.study_page())[1], "Nextstrain build: not read yet.")
        # Saved again while the build is being read: the late read writes nothing on the new values.
        real = sources.read_build

        def saved_while_reading(content, field):
            with self.db.session() as session:  # what the settings form does when another label is saved
                row = sources.source_row(session, self.study_id, "nextstrain")
                row.label_field = "num_date"
                sources.forget_checks(row)
            return real(content, field)

        with patch("studies.sources.read_build", side_effect=saved_while_reading):
            self.assertEqual(self.pressed(), ["Nextstrain build: the connection was changed while the build was "
                                              "being read. Nothing was kept."])
        row = self.build_row()
        self.assertEqual((row.label_field, row.kept, row.check_started_at), ("num_date", None, None))
        self.assertEqual(box_of(self.study_page())[1], "Nextstrain build: not read yet.")

    def test_an_owner_who_saves_the_ticked_form_keeps_the_build(self):
        """The build is read only while the member who keeps its row is an active owner. Another owner who saves
        the ticked form becomes that member in the same save, whatever else the save changed. Before, a save
        with one changed build detail said "The build is read at the next check." while it was still not read."""

        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect(build_label="weekly")
        self.pressed()
        second_id = self.owner_replaced()
        page = self.study_page()
        self.assertIn(sources.FORMER_OWNER, box_of(page)[2])
        self.assertNotIn("Check the source now</button>", page)
        # The same values saved again: only the keeper changes.
        self.assertEqual(self.connect(build_label="weekly"), sources.TAKEN_OVER)
        self.assertEqual(self.build_row().updated_by_id, second_id)
        self.assertEqual(self.connect(build_label="weekly"), "Nothing changed.")
        # One build detail changed (same address, same label field) while the keeper is a former owner.
        with self.db.session() as session:
            sources.source_row(session, self.study_id, "nextstrain").updated_by_id = self.owner_id
        self.assertEqual(self.connect(build_label="monthly"), READ_NEXT)
        self.assertEqual(self.build_row().updated_by_id, second_id)
        page = self.study_page()
        _, summary, inner = box_of(page)
        self.assertNotIn(sources.FORMER_OWNER, inner)
        self.assertIn("Check the source now</button>", page)
        self.assertIn("updated 2026-11-30", summary)  # the address and the label field stayed: so did the read
        self.assertEqual(self.pressed(), ["Nextstrain build: read; updated 2026-11-30; 6 sample(s)."])

    def test_removing_the_connection_removes_the_build_although_the_box_is_ticked(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect()
        self.pressed()
        self.assertIsNotNone(self.build_row())
        self.assertEqual(self.connect(url="", field=""), "The Nextstrain connection was removed.")  # still ticked
        self.assertIsNone(self.build_row())
        self.assertIsNone(box_of(self.study_page()))
        self.assertEqual(self.command(str(self.study_id))[1][0], f"Study {self.study_id} has no source to check.")
        self.assertEqual(len(self.build_fetched), 1)

    def test_a_build_ticked_by_a_former_owner_is_not_read(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect()
        with self.db.session() as session:  # the owner who ticked the box is now a viewer
            session.scalar(select(Membership).where(Membership.study_id == self.study_id,
                                                    Membership.user_id == self.owner_id)).role = "viewer"
        uploader, _ = self.login("uploader")
        page = self.study_page(client=uploader)
        self.assertNotIn("Check the source now</button>", page)  # no source of this study is read now
        _, summary, inner = box_of(page)
        self.assertEqual(summary, "Nextstrain build: not read yet.")
        self.assertIn(sources.FORMER_OWNER, inner)
        code, lines = self.command(str(self.study_id))
        self.assertEqual((code, lines[0]), (1, f"Study {self.study_id} Nextstrain build: {sources.FORMER_OWNER}"))
        self.assertEqual(self.build_fetched, [])

    def test_the_sentences_change_only_where_reading_is_on(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        old_help = ("It is a link only: nothing is sent to the build or fetched from it, and a build may show a "
                    "filtered subset of the genomes.")
        old_text = "Collaborator's Nextstrain dataset (opens the external site; a link only, no data exchange)"
        new_text = ("Collaborator's Nextstrain dataset (opens the external site; its public file is read when this "
                    "study's source is checked)")

        def texts():
            page = self.study_page()
            table = self.overview_csv(page)
            label = table[table["Record_Type"].eq("nextstrain")]["Metric"].iloc[0]
            settings = text_of(self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True))
            return text_of(page), label, settings

        self.assertEqual(self.connect(read=False), NOT_READ)
        page, label, settings = texts()
        self.assertIn(old_text, page)
        self.assertEqual(label, "Nextstrain dataset (a link; no data exchange)")
        self.assertIn(old_help, settings)
        self.connect()
        page, label, settings = texts()
        self.assertIn(new_text, page)
        self.assertNotIn("no data exchange", page)
        self.assertEqual(label, "Nextstrain dataset (a link; its public file is read for the study page only)")
        self.assertNotIn(old_help, settings)
        self.assertIn("Its public file is read when this study's source is checked", settings)
        self.assertEqual(box_of(self.study_page())[1], "Nextstrain build: not read yet.")
        self.assertIn(sources.READ_WHEN, box_of(self.study_page())[2])
        self.pressed()
        for page in (self.study_page(), self.client.get(f"/studies/{self.study_id}/settings").get_data(as_text=True)):
            page = page.replace("it is not a live feed.", "")  # the overview's own sentence, not changed here
            words = text_of(page).lower()
            for word in FORBIDDEN_WORDS:
                self.assertIsNone(re.search(rf"\b{word}\b", words), word)
        self.connect(read=False)  # unticked: every sentence of before is back
        page, label, settings = texts()
        self.assertIn(old_text, page)
        self.assertEqual(label, "Nextstrain dataset (a link; no data exchange)")
        self.assertIn(old_help, settings)


class FailureTest(BuildCase):
    def test_a_first_read_that_fails_is_shown(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect()
        self.build_served = [FetchRefused("The host nextstrain.example.org could not be found.")]
        self.assertEqual(self.pressed(), ["Nextstrain build: could not be read. The host nextstrain.example.org "
                                          "could not be found."])
        _, summary, inner = box_of(self.study_page())
        self.assertRegex(summary, r"^Nextstrain build: could not be read \(\d{4}-\d\d-\d\d \d\d:\d\d UTC\)\.$")
        self.assertIn("The host nextstrain.example.org could not be found.", inner)
        self.build_served = [TooLarge()]  # over 10 MB: only the link is shown
        self.assertEqual(self.pressed(), ["Nextstrain build: could not be read. " + TOO_LARGE])
        self.assertIn(TOO_LARGE, box_of(self.study_page())[2])
        self.build_served = [b'{"version": "v1"}']
        self.pressed()
        self.assertIn(NOT_V2, box_of(self.study_page())[2])
        # A wrong address is refused by the real reader before any name is looked up.
        self.connect(url="https://nextstrain.example.org:8443/groups/synthetic-lab/harbor")
        self.build_served = [lambda address, **options: fetch_module.fetch(address, **options)]
        with patch("studies.fetch.socket.getaddrinfo", side_effect=AssertionError("looked up")):
            self.assertEqual(self.pressed(), ["Nextstrain build: could not be read. Only the standard https port is "
                                              "used; remove :8443 from the address."])
        self.assertIn("remove :8443 from the address.", box_of(self.study_page())[2])
        self.assertIsNone(self.build_row().kept)

    def test_a_failed_read_keeps_the_earlier_one_with_its_error(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect()
        self.pressed()
        read_at = re.search(r"Read (\S+ \S+) UTC", box_of(self.study_page())[2]).group(1)
        self.build_served = [FetchRefused("nextstrain.example.org answered HTTP 503.")]
        self.pressed()
        _, summary, inner = box_of(self.study_page())
        self.assertEqual(summary, "Nextstrain build updated 2026-11-30: 2 of this study's 4 usable genomes are in it")
        self.assertRegex(inner, r"The build could not be read at the last check \(\d{4}-\d\d-\d\d \d\d:\d\d UTC\)\. "
                                r"nextstrain\.example\.org answered HTTP 503\.")
        self.assertIn(f"Read {read_at} UTC.", inner)
        self.assertIn("SYNTH-1", inner)
        self.build_served = [BUILD]
        self.pressed()
        self.assertNotIn("could not be read", box_of(self.study_page())[2])

    def test_a_build_check_that_is_already_running_reads_nothing(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect()
        with self.db.session() as session:  # another check holds the claim of the build's row
            sources.source_row(session, self.study_id, "nextstrain").check_started_at = datetime.now(timezone.utc)
        self.assertEqual(self.pressed(), ["Nextstrain build: " + sources.CHECK_RUNNING])
        code, lines = self.command(str(self.study_id))
        self.assertEqual((code, lines[0]), (1, f"Study {self.study_id} Nextstrain build: {sources.CHECK_RUNNING}"))
        self.assertEqual(self.build_fetched, [])
        self.assertIsNone(self.build_row().kept)

    def test_a_tick_that_stops_counting_during_the_read_keeps_nothing(self):
        """Looked at again after the build was read, as the register's check does: the study may have been
        archived, or the member who ticked the box may have stopped being an active owner, meanwhile."""

        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect()

        def while_reading(change):
            def reading(address, **options):
                with self.db.session() as session:
                    change(session)
                return BUILD
            return reading

        def archive(session):
            session.get(Study, self.study_id).archived_at = datetime.now(timezone.utc)

        def demote(session):
            session.scalar(select(Membership).where(Membership.study_id == self.study_id,
                                                    Membership.user_id == self.owner_id)).role = "viewer"

        for change, reason in ((archive, sources.ARCHIVED), (demote, sources.FORMER_OWNER)):
            with self.subTest(change.__name__):
                with self.db.session() as session:
                    session.get(Study, self.study_id).archived_at = None
                self.build_served, self.build_fetched = [while_reading(change)], []
                self.assertEqual(self.pressed(), ["Nextstrain build: " + reason])
                self.assertEqual(len(self.build_fetched), 1)
                row = self.build_row()
                self.assertEqual((row.kept, row.last_checked_at, row.last_result, row.check_started_at),
                                 (None, None, None, None))

    def test_the_command_counts_the_builds_in_its_last_line(self):
        """After a build that could not be read the last line said "Checked 0 source(s): 0 imported, 0 unchanged,
        0 with a problem." while the exit status was 1: it now names the builds too."""

        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect()
        first = self.study_id
        self.build_served = [FetchRefused("nextstrain.example.org answered HTTP 404.")]
        self.assertEqual(self.command(str(first)), (1, [
            f"Study {first} Nextstrain build: could not be read. nextstrain.example.org answered HTTP 404.",
            "Checked 0 source(s): 0 imported, 0 unchanged, 0 with a problem; 1 Nextstrain build(s): 0 read, 1 not "
            "read."]))
        # A second study with a build only; the first gets a register too: --all names every study once.
        with self.db.session() as session:
            study = Study(name="Second study")
            session.add(study)
            session.flush()
            session.add(Membership(study_id=study.id, user_id=self.owner_id, role="owner"))
            session.add(StudySource(study_id=study.id, kind="nextstrain", address=DATASET + "-2",
                                    updated_by_id=self.owner_id))
            second = study.id
        self.saved(ADDRESS)
        self.served, self.build_served = [REGISTER], [BUILD]
        read = "Nextstrain build: read; updated 2026-11-30; 6 sample(s)."
        self.assertEqual(self.command("--all"), (0, [
            f"Study {first} source file: " + sources.NO_OP.format(host="files.example.org"),
            f"Study {first} {read}", f"Study {second} {read}",
            "Checked 1 source(s): 0 imported, 1 unchanged, 0 with a problem; 2 Nextstrain build(s): 2 read, 0 not "
            "read."]))
        # An error in one study's build check is one line; the next study is still checked.
        real = sources.check_build

        def stops_in_the_first(db, study_id, **options):
            if study_id == first:
                raise RuntimeError(f"an error whose text names {DATASET}")
            return real(db, study_id, **options)

        with patch("studies.sources.check_build", side_effect=stops_in_the_first):
            code, lines = self.command("--all")
        self.assertEqual((code, lines[1:]), (1, [
            f"Study {first} Nextstrain build: the check stopped with an error (RuntimeError).",
            f"Study {second} {read}",
            "Checked 1 source(s): 0 imported, 1 unchanged, 0 with a problem; 2 Nextstrain build(s): 1 read, 1 not "
            "read."]))

    def test_a_slow_register_leaves_the_build_its_own_time(self):
        self.send("batch-A", "2026-12-02", REGISTER)
        self.connect()
        self.saved(ADDRESS)
        clock = [1000.0]
        deadlines = {}

        def slow_register():
            clock[0] += 59  # the register took almost all of its 60 seconds
            return FetchRefused("files.example.org did not send the file within the time limit.")

        def build(address, **options):
            deadlines["build"] = options["deadline"] - clock[0]
            return BUILD

        self.served, self.build_served = [slow_register], [build]
        with patch("studies.sources.time") as fake_time:
            fake_time.monotonic.side_effect = lambda: clock[0]
            shown = self.pressed()
            self.assertEqual(deadlines["build"], BUILD_SECONDS)
            self.assertEqual(shown, ["files.example.org did not send the file within the time limit. The study is "
                                     "unchanged.", "Nextstrain build: read; updated 2026-11-30; 6 sample(s)."])
            deadlines.clear()
            code, lines = self.command(str(self.study_id))
            self.assertEqual(deadlines["build"], BUILD_SECONDS)
        self.assertEqual(lines, [f"Study {self.study_id} source file: files.example.org did not send the file within "
                                 "the time limit. The study is unchanged.",
                                 f"Study {self.study_id} Nextstrain build: read; updated 2026-11-30; 6 sample(s).",
                                 "Checked 1 source(s): 0 imported, 0 unchanged, 1 with a problem; 1 Nextstrain "
                                 "build(s): 1 read, 0 not read."])
        self.assertEqual(code, 1)
        self.assertNotIn("files.example.org", box_of(self.study_page())[2])  # the register's problem is its own
        # A study with only a build: the command reads it and exits 0.
        self.saved("", name="")
        self.assertEqual(self.command("--all"), (0, [
            f"Study {self.study_id} Nextstrain build: read; updated 2026-11-30; 6 sample(s).",
            "Checked 0 source(s): 0 imported, 0 unchanged, 0 with a problem; 1 Nextstrain build(s): 1 read, 0 not "
            "read."]))


if __name__ == "__main__":
    unittest.main()
