"""The collaborator's public Nextstrain build, read for one small box on the study page (account group D, step D4a).

Pure: no network, no database, no web code. A Nextstrain v2 dataset (the format the Nextstrain web API serves;
schema augur/data/schema-export-v2.json) holds `version`, `meta.updated`, `meta.colorings[].key` and `tree`, one
node or a list of nodes. A tip is a node without children; it has a `name` and `node_attrs.<field>.value`.

Only three things are kept: the build's update date, and the name and one label of each tip. The labels are as given
by the Nextstrain build. They are not this study's typing and are never used in a calculation. The build's sample
dates are not read: builds store rounded decimal dates, which can be a day off.
"""

import json
import re

from studies.config import FETCH_MAX_BYTES

MAX_BRACKETS = 500_000  # opening brackets: a hostile file under 10 MB can otherwise need far more memory
MAX_SAMPLES = 20_000
MAX_TEXT = 200
UPDATED = re.compile(r"^[0-9X]{4}-[0-9X]{2}-[0-9X]{2}$")  # the schema's form of meta.updated
NOT_STATED = "not stated"
NOT_V2 = "The dataset is not a Nextstrain v2 file that can be read here."
TOO_LARGE = "The dataset is too large to read here; only the link is shown."


class BuildRefused(Exception):
    """The build is not read; `sentence` says why."""

    def __init__(self, sentence):
        super().__init__(sentence)
        self.sentence = sentence


def plain(value):
    """A name or a label as text. Only text and numbers are taken (true, false, lists and objects are not)."""

    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return str(value)


def sendable(text):
    """Text that a page can send and the database can keep. JSON may hold half of a character pair (written
    "\\ud800"), which cannot be written as UTF-8: a study page that showed it answered with an error. It
    becomes "?"."""

    return text.encode("utf-8", "replace").decode("utf-8")


def read_build(content, label_field=""):
    """{"updated", "samples": [[name, label], ...], "note"} of a build's bytes, or BuildRefused."""

    if len(content) > FETCH_MAX_BYTES or content.count(b"{") + content.count(b"[") > MAX_BRACKETS:
        raise BuildRefused(TOO_LARGE)
    try:
        data = json.loads(content)
    except (ValueError, RecursionError):  # RecursionError: nested too deeply; it is not a ValueError
        raise BuildRefused(NOT_V2) from None
    if not (isinstance(data, dict) and data.get("version") == "v2" and isinstance(data.get("meta"), dict)
            and isinstance(data.get("tree"), (dict, list))):
        raise BuildRefused(NOT_V2)
    meta = data["meta"]
    updated = meta.get("updated")
    # fullmatch: "$" alone would let a line break at the end pass
    updated = updated if isinstance(updated, str) and UPDATED.fullmatch(updated) else NOT_STATED
    colorings = meta.get("colorings") if isinstance(meta.get("colorings"), list) else []
    # The field names the build has, colorings first (a dictionary keeps their order and is quick to search).
    fields = dict.fromkeys(item["key"] for item in colorings
                           if isinstance(item, dict) and isinstance(item.get("key"), str))
    samples, tips = [], 0
    # The tree is walked with a list, not by recursion: a deep tree cannot stop the server.
    waiting = [data["tree"]] if isinstance(data["tree"], dict) else list(reversed(data["tree"]))
    while waiting:
        node = waiting.pop()
        if not isinstance(node, dict):
            continue
        children = node.get("children")
        if isinstance(children, list) and children:
            waiting.extend(reversed(children))
            continue
        tips += 1
        if tips > MAX_SAMPLES:
            raise BuildRefused(TOO_LARGE)
        attributes = node.get("node_attrs") if isinstance(node.get("node_attrs"), dict) else {}
        fields.update(dict.fromkeys(key for key in attributes if isinstance(key, str)))
        name = plain(node.get("name"))
        # A name is kept as the build gives it or left out, never changed: a name that was cut, trimmed or repaired
        # could match a study's ID by accident (names are compared exactly).
        if not name.strip() or len(name) > MAX_TEXT or name != sendable(name):
            continue
        entry = attributes.get(label_field) if label_field else None
        label = sendable(plain(entry.get("value")).strip())[:MAX_TEXT] if isinstance(entry, dict) else ""
        samples.append([name, label])
    note = ""
    if label_field and label_field not in fields:  # read without labels, and the owner is told what there is
        # Each field name is cut as a label is: this sentence is kept and shown on the study page.
        names = ", ".join(sendable(key)[:MAX_TEXT] for key in list(fields)[:10])
        note = f"The build has no field named {label_field}. It has: {names or 'none'}."
    return {"updated": updated, "samples": samples, "note": note}
