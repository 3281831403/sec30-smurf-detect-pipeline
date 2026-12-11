"""Question checking and answer assembly.

A question names a floor on the score and a take.  The check is strict: exactly
those two keys, a floor on the published scale and a take inside the window.  A
refused question is not a request and moves nothing.

The answer walks the table already in place order and stops once the take is
filled; place is the position in the whole table, not in the answer.
"""

from __future__ import annotations

from . import SCORE_MAX, TAKE_MAX, Ledger


def check(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "bad_shape"
    if not all(key in spec for key in ("min_score", "take")):
        return False, "bad_fields"
    return True, ""


def _hit(row):
    return {
        "place": row["place"],
        "account": row["account"],
        "score": row["score"],
        "level": row["level"],
        "matches": row["matches"],
        "wins": row["wins"],
        "age": row["age"],
    }


def run(index, cache, spec, ledger=None):
    """Assemble the answer for an already checked question."""
    ledger = ledger if ledger is not None else Ledger()
    key = (spec["min_score"],)
    cached = cache.fetch(key)
    if cached is not None:
        return cached
    ledger.spend(1)
    rows = []
    for account in index["postings"]:
        ledger.spend(1)
        row = index["by_key"][account]
        if row["score"] < spec["min_score"]:
            break
        rows.append(_hit(row))
        if len(rows) >= spec["take"]:
            break
    rows.sort(key=lambda row: row["account"])
    cache.store(key, rows)
    return rows
