"""Smurf screening over one season of account observations.

Contract:

    Record = {"id": int, "account": str, "level": int, "matches": int,
              "wins": int, "age": int}
    Player = {"place": int, "account": str, "score": int, "level": int,
              "matches": int, "wins": int, "age": int}
    Spec   = {"min_score": int, "take": int}

``score`` weights a high win rate, a low level, a busy match count and a young
account.  One account holds one row; the highest score wins and an equal score
keeps the earlier line.  Place numbers every account from the highest score
down.
"""

from __future__ import annotations

__all__ = ["Ledger", "LEVEL_MAX", "MATCH_MAX", "AGE_MAX", "FLAG_SCORE",
           "SCORE_MAX", "TAKE_MAX", "__version__"]

__version__ = "8"

LEVEL_MAX = 500
MATCH_MAX = 2000
AGE_MAX = 3650
FLAG_SCORE = 200
SCORE_MAX = 600
TAKE_MAX = 25


class Ledger:
    """Accumulates abstract work units for the stages that touch rows."""

    __slots__ = ("units",)

    def __init__(self):
        self.units = 0

    def spend(self, amount=1):
        amount = int(amount)
        if amount > 0:
            self.units += amount

    def reset(self):
        self.units = 0
