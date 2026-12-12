"""Intake for one season of observations.

One line is one account as it stood when the sweep was taken::

    account;level;matches;wins;age

A win count above the match count is refused, because a rate that cannot exist
would poison every later reading.  An account may be observed more than once;
the screening layer decides which observation survives.  A line is taken whole
or refused under the code of the first rule it broke.
"""

from __future__ import annotations

import re

from . import AGE_MAX, LEVEL_MAX, MATCH_MAX, Ledger

_ACCOUNT = re.compile(r"^A-[0-9]{5}$")

CODES = ("bad_fields", "bad_account", "bad_level", "bad_matches",
         "bad_wins", "bad_age")


def read(lines, ledger=None):
    """Turn raw lines into accepted observations; returns ``(records, reasons)``."""
    ledger = ledger if ledger is not None else Ledger()
    records = []
    reasons = {code: 0 for code in CODES}

    def refuse(code):
        reasons[code] += 1

    for line in lines:
        ledger.spend(1)
        if not isinstance(line, str):
            refuse("bad_fields")
            continue
        parts = line.strip().split(";")
        if len(parts) != 5:
            refuse("bad_fields")
            continue
        account, level, matches, wins, age = parts
        if not _ACCOUNT.match(account):
            refuse("bad_account")
            continue
        if not level.isdigit():
            refuse("bad_level")
            continue
        level = int(level)
        if not 1 <= level <= LEVEL_MAX:
            refuse("bad_level")
            continue
        if not matches.isdigit():
            refuse("bad_matches")
            continue
        matches = int(matches)
        if not 0 <= matches <= MATCH_MAX:
            refuse("bad_matches")
            continue
        if not wins.isdigit():
            refuse("bad_wins")
            continue
        wins = int(wins)
        if not 0 <= wins <= matches:
            refuse("bad_wins")
            continue
        if not age.isdigit():
            refuse("bad_age")
            continue
        age = int(age)
        if not 0 <= age <= AGE_MAX:
            refuse("bad_age")
            continue
        ledger.spend(1)
        records.append({
            "id": len(records),
            "account": account,
            "level": level,
            "matches": matches,
            "wins": wins,
            "age": age,
        })
    return records, reasons
