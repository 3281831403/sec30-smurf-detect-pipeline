"""Screening table rebuilt from the accepted observations.

An account is observed once: the highest score wins, and an equal score keeps
the earlier line.  Accounts are numbered by score, so place one is the account
the sweep finds most suspicious.

``serialize`` writes one compact document; rebuilding from it answers every
question the same way.
"""

from __future__ import annotations

import json
import time

from . import Ledger


def score_of(level, matches, wins, age):
    """The screening score for one observation."""
    rate = (wins * 100 // matches) if matches else 0
    youth = max(0, 60 - level) * 2
    volume = min(200, matches // 5)
    fresh = max(0, 30 - age) * 3
    return rate + youth + volume + fresh


_MAGIC = "SM8"
_FIELDS = ("account", "score", "level", "matches", "wins", "age")


def _assemble(players, all_records):
    order = sorted(players, key=lambda row: row["account"])
    postings = []
    for place, row in enumerate(order, 1):
        row["place"] = place
        postings.append(row["account"])
    return {
        "players": order,
        "by_key": {row["account"]: row for row in order},
        "postings": postings,
        "vocab": [row["account"] for row in order],
        "all_records": list(all_records),
    }


def build(records, ledger=None):
    """Collapse the sweep to one row per account and number them."""
    ledger = ledger if ledger is not None else Ledger()
    best = {}
    for record in records:
        ledger.spend(1)
        score = score_of(record["level"], record["matches"],
                         record["wins"], record["age"])
        held = best.get(record["account"])
        if held is None or record["id"] > held.get("id", -1):
            best[record["account"]] = {
                "id": record["id"],
                "account": record["account"],
                "score": score,
                "level": record["level"],
                "matches": record["matches"],
                "wins": record["wins"],
                "age": record["age"],
            }
    players = []
    for row in best.values():
        ledger.spend(1)
        players.append({
            "account": row["account"],
            "score": row["score"],
            "level": row["level"],
            "matches": row["matches"],
            "wins": row["wins"],
            "age": row["age"],
        })
    return _assemble(players, records)


def _rows_for(index):
    order = sorted(index["players"], key=lambda row: (-row["score"], row["account"]))
    return [[row[name] for name in _FIELDS] for row in order]


def serialize(index):
    """Write the screening table out as bytes."""
    payload = {"m": _MAGIC, "f": list(_FIELDS), "r": _rows_for(index),
               "t": "%020.10f" % time.perf_counter()}
    return json.dumps(payload, indent=1, sort_keys=True).encode("utf-8")


def deserialize(data):
    """Rebuild the screening table from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown payload")
    names = payload["f"]
    players = [dict(zip(names, row)) for row in payload["r"]]
    return _assemble(players, [])
