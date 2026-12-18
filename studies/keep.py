"""Keeping a one-off analysis as a saved study (group C): the name of a kept upload set and what it holds.

No Flask and no app here; app.py calls these plain functions after a run, and the keep page reads the record.
"""

import re
import secrets

import pandas as pd

from studies.ingest import SCIENTIFIC_ROLES, register_mapping

# The address of the keep page and the batch key of the copy. It is not a secret: the page checks the owner.
NAME = re.compile(r"one-off-[0-9]{8}-[0-9]{6}-[0-9a-f]{8}")


def run_name(now):
    """A new name for a kept upload set, made at its first kept run (`now` is a UTC datetime)."""

    return f"one-off-{now:%Y%m%d-%H%M%S}-{secrets.token_hex(4)}"


def keep_record(review, choices, simulated, now):
    """What a study would receive from this run: the reviewed files with their roles, and the register's facts.

    `review` is the run's review (review_dataset), `choices` the posted column choices ({file index: {field:
    column}}). The register's choices are carried only when they decide something, exactly as the import tests
    it; otherwise (None) the study proposes the mapping it last confirmed, as for the batch form.
    """

    files, left_out, mapping = [], [], None
    for entry in review["files"]:
        role, info = entry["role"], entry["info"]
        if not info["refused"] and (role in SCIENTIFIC_ROLES or role == "register"):
            files.append((entry["index"], info["name"], role))
        else:
            left_out.append(info["name"])
    register = review.get("register") or {}
    for index, _, role in files:
        picks = choices.get(index) if role == "register" else None
        if picks and register_mapping(pd.DataFrame(columns=register.get("original_headers") or []),
                                      picks)["origin"] == "choice":
            mapping = picks
    return {"run_at": now, "files": files, "left_out": left_out, "simulated": bool(simulated),
            "snapshot": register.get("snapshot"), "mapping": mapping}
