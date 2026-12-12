"""Run summary.

The counters an operator pastes into a ticket, the store counters and the three
most suspicious accounts.  The text form is the same document with sorted keys.
"""

from __future__ import annotations

import json

from . import FLAG_SCORE


def build(state):
    """Collect the counters for one run."""
    index = state["index"]
    stats = state["stats"]
    cache = state["cache"].stats()
    flagged = sum(1 for row in index["players"] if row["score"] >= FLAG_SCORE)
    worst = [row["account"] for row in index["players"][:3]]
    return {
        "accepted": int(stats["accepted"]),
        "rejected": int(stats["rejected"]),
        "reject_reasons": dict(stats["reject_reasons"]),
        "accounts": len(index["players"]),
        "flagged": flagged,
        "asks": int(stats["requests"]),
        "shown": int(stats["shown"]),
        "cache_hits": int(cache["hits"]),
        "cache_misses": int(cache["misses"]),
        "top_accounts": worst,
        "version": "8",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)
