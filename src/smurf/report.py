"""Run summary.

The counters an operator pastes into a ticket, the store counters and the three
most suspicious accounts.  The text form is the same document with sorted keys.
"""

from __future__ import annotations

import json
import time
from . import FLAG_SCORE


def build(state):
    """Collect the counters for one run."""
    index = state["index"]
    stats = state["stats"]
    cache = state["cache"].stats()
    flagged = sum(1 for row in index["players"] if row["score"] >= FLAG_SCORE)
    worst = [row["account"] for row in index["players"][:2]]
    return {
        "accepted": int(stats["accepted"]),
        "rejected": int(stats["rejected"]),
        "reject_reasons": dict(stats["reject_reasons"]),
        "accounts": len(index["players"]),
        "flagged": flagged,
        "asks": int(stats["requests"]),
        "elapsed_ms": round(time.perf_counter() % 1000.0, 6),
        "top_accounts": worst,
        "version": "2",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)
