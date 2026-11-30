"""Which stage a running analysis is in, for the "working" banner (no invented percentages).

The request that runs an analysis registers a progress ID (`track`); the analysis code reports plain-language
stages (`stage`); the page polls `/progress/<id>` for the current stage and the server-measured elapsed time.
Only a few recent entries are kept, in memory, and nothing else about the analysis.
"""

from collections import OrderedDict
from contextvars import ContextVar
from threading import Lock
from time import monotonic

PROGRESS = OrderedDict()
PROGRESS_LOCK = Lock()
PROGRESS_LIMIT = 20
CURRENT = ContextVar("analysis_progress_id", default=None)


def track(progress_id):
    """Start reporting stages for this request under `progress_id`; returns a token for `finish`."""

    if not progress_id:
        return None
    with PROGRESS_LOCK:
        PROGRESS[progress_id] = {"stage": "Starting the analysis", "started": monotonic(), "done": False}
        PROGRESS.move_to_end(progress_id)
        while len(PROGRESS) > PROGRESS_LIMIT:
            PROGRESS.popitem(last=False)
    return CURRENT.set(progress_id)


def stage(text):
    """Record the stage the current analysis has reached (does nothing when no ID is tracked)."""

    progress_id = CURRENT.get()
    if progress_id is None:
        return
    with PROGRESS_LOCK:
        if progress_id in PROGRESS:
            PROGRESS[progress_id]["stage"] = text


def finish(token):
    if token is None:
        return
    progress_id = CURRENT.get()
    with PROGRESS_LOCK:
        if progress_id in PROGRESS:
            PROGRESS[progress_id]["done"] = True
            PROGRESS[progress_id]["stage"] = "Finished; loading the results page"
    CURRENT.reset(token)


def snapshot(progress_id):
    """{stage, elapsed_seconds, done} for the page, or None when the server has not started this run (yet)."""

    with PROGRESS_LOCK:
        item = PROGRESS.get(progress_id)
        if item is None:
            return None
        return {"stage": item["stage"], "elapsed_seconds": round(monotonic() - item["started"]), "done": item["done"]}
