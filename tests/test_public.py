"""Smurf screening over one season of observations.

Targets:
  accuracy      overlap against an independent reading, places exact
  latency       answer units, warm re-asks nearly free, tenfold scale
  payload       serialized bytes, round trip, stability
  intake        units for the base batch, no work for refused lines
  consistency   store, table and the reading agree at every capacity
  robustness    broken lines and malformed questions refused, no trace
  determinism   two runs over one batch render identical bytes and text
  observability the summary carries every documented column
"""

from __future__ import annotations

import gc
import json
import random
import re
import sys
import tracemalloc
from pathlib import Path

NAME = "sec30-smurf-detect-pipeline"
BASE_N = 380
BAD = 24
QUERIES = 30
CAPACITY = 8
LARGE_N = 3800
LARGE_BAD = 240
LARGE_QUERIES = 300
ACC_MIN = 0.95
INTAKE_MAX = 1371
QUERY_MAX = 899
TIGHT_MAX = 899
WARM_RATIO = 0.05
BYTES_MAX = 6633
LARGE_UNITS_MAX = 1265
MEM_MAX = 1666703
ACCEPTED = 356
LARGE_ACCEPTED = 3560
CAPACITIES = (0, 2, 4, 6)

LEVEL_MAX = 500
MATCH_MAX = 2000
AGE_MAX = 3650
FLAG_SCORE = 200
SCORE_MAX = 600
TAKE_MAX = 25
FLOORS = (80, 130, 200, 300)
FIELDS = ("place", "account", "score", "level", "matches", "wins", "age")

BAD_LINES = [
    "no-semicolons-here",
    "A-00001;10;100;80",
    "A-00001;10;100;80;2;x",
    "A-1;10;100;80;2",
    "A-000011;10;100;80;2",
    "B-00001;10;100;80;2",
    "A-00001;x;100;80;2",
    "A-00001;;100;80;2",
    "A-00001;0;100;80;2",
    "A-00001;501;100;80;2",
    "A-00001;10;x;80;2",
    "A-00001;10;-1;80;2",
    "A-00001;10;2001;80;2",
    "A-00001;10;100;x;2",
    "A-00001;10;100;-1;2",
    "A-00001;10;50;80;2",
    "A-00001;10;100;101;2",
    "A-00001;10;100;80;x",
    "A-00001;10;100;80;-1",
    "A-00001;10;100;80;3651",
    "A-00001;10;100;80;",
    ";10;100;80;2",
    "A-00001;10;100;80;2;",
    "a-00001;10;100;80;2",
]

MALFORMED = BAD_LINES * 2
CODES = ("bad_fields", "bad_account", "bad_level", "bad_matches",
         "bad_wins", "bad_age")

EXPECTED_FIELDS = {
    "accepted", "rejected", "reject_reasons", "accounts", "flagged", "asks",
    "shown", "cache_hits", "cache_misses", "top_accounts", "version",
}

_ACCOUNT = re.compile(r"^A-[0-9]{5}$")


def score_of(level, matches, wins, age):
    rate = (wins * 100 // matches) if matches else 0
    youth = max(0, 60 - level) * 2
    volume = min(200, matches // 5)
    fresh = max(0, 30 - age) * 3
    return rate + youth + volume + fresh


def ref_parse(lines):
    records = []
    for line in lines:
        parts = line.strip().split(";")
        if len(parts) != 5:
            continue
        account, level, matches, wins, age = parts
        if not _ACCOUNT.match(account):
            continue
        if not level.isdigit() or not matches.isdigit() \
                or not wins.isdigit() or not age.isdigit():
            continue
        level, matches, wins, age = int(level), int(matches), int(wins), int(age)
        if not 1 <= level <= LEVEL_MAX:
            continue
        if not 0 <= matches <= MATCH_MAX:
            continue
        if wins > matches:
            continue
        if not 0 <= age <= AGE_MAX:
            continue
        records.append({"id": len(records), "account": account, "level": level,
                        "matches": matches, "wins": wins, "age": age})
    return records


def ref_rows(records):
    best = {}
    for row in records:
        score = score_of(row["level"], row["matches"], row["wins"], row["age"])
        held = best.get(row["account"])
        if held is None or (score, -row["id"]) > (held["score"], -held["id"]):
            best[row["account"]] = {"id": row["id"], "account": row["account"],
                                    "score": score, "level": row["level"],
                                    "matches": row["matches"],
                                    "wins": row["wins"], "age": row["age"]}
    rows = sorted(best.values(), key=lambda row: (-row["score"], row["account"]))
    for place, row in enumerate(rows, 1):
        row["place"] = place
        row.pop("id", None)
    return rows


def ref_hits(rows, spec):
    hits = [{name: row[name] for name in FIELDS}
            for row in rows if row["score"] >= spec["min_score"]]
    return hits[: spec["take"]]


def make_lines(seed, n):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        matches = rng.randrange(0, 300)
        wins = rng.randrange(0, matches + 1) if matches else 0
        out.append(";".join(("A-%05d" % rng.randrange(0, 300),
                             str(rng.randrange(1, 81)), str(matches),
                             str(wins), str(rng.randrange(0, 400)))))
    return out


def bad_lines():
    return list(BAD_LINES)


def batch_with_rejects(seed, total, broken):
    good = make_lines(seed, total - broken)
    half = len(good) // 2
    noisy = bad_lines() * (broken // len(BAD_LINES))
    return good[:half] + noisy + good[half:]


def spec_at(min_score, take):
    return {"min_score": min_score, "take": take}


def specs(seed, n, take=5):
    rng = random.Random(seed)
    return [spec_at(rng.choice(FLOORS), take) for _ in range(n)]


def f1(got, want):
    got_ids = {hit["account"] for hit in got}
    want_ids = {hit["account"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["account"] for hit in hits]


BAD_SPECS = [
    "not a question",
    None,
    17,
    {},
    {"min_score": 130},
    {"min_score": 130, "take": 5, "extra": 1},
    {"min_score": -1, "take": 5},
    {"min_score": 601, "take": 5},
    {"min_score": True, "take": 5},
    {"min_score": "130", "take": 5},
    {"min_score": 130, "take": True},
    {"min_score": 130, "take": 0},
    {"min_score": 130, "take": 26},
    {"min_score": 130, "take": -1},
    {"min_score": 130.0, "take": 5},
    {"min_score": None, "take": 5},
]


from smurf import pipeline  # noqa: E402


def test_batch_reports_clean_and_broken_lines():
    lines = make_lines(11, 46) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 46
    assert report["rejected"] == BAD
    assert sum(report["reject_reasons"].values()) == BAD
    rows = ref_rows(ref_parse(make_lines(11, 46)))
    assert report["accounts"] == len(rows)


def test_hit_shape_and_scores():
    lines = make_lines(12, 120)
    rows = ref_rows(ref_parse(lines))
    state = pipeline.build(lines)
    spec = spec_at(130, 5)
    answer = pipeline.search(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    want = ref_hits(rows, spec)
    assert isinstance(hits, list) and hits
    assert len(hits) <= 5
    for hit in hits:
        assert set(hit) == set(FIELDS)
        assert isinstance(hit["place"], int) and not isinstance(hit["place"], bool)
        assert hit["score"] >= 130
    assert [hit["place"] for hit in hits] == [hit["place"] for hit in want]
    assert ids(hits) == ids(want)


def test_floor_narrows_the_table():
    lines = make_lines(13, 160)
    rows = ref_rows(ref_parse(lines))
    state = pipeline.build(lines)
    spec = spec_at(200, 8)
    got = pipeline.search(state, spec)["hits"]
    want = ref_hits(rows, spec)
    assert ids(got) == ids(want)
    assert all(hit["score"] >= 200 for hit in got)


def test_broken_lines_stay_out_of_the_table():
    good = make_lines(14, 24)
    lines = good[:12] + bad_lines() + good[12:]
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 24
    assert report["rejected"] == BAD
    rows = ref_rows(ref_parse(good))
    assert report["accounts"] == len(rows)


def test_summary_column_set():
    lines = make_lines(15, 40)
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["version"] == "8"
    assert report["accepted"] == 40
    assert isinstance(report["top_accounts"], list)
    assert len(report["top_accounts"]) <= 3
    rendered = pipeline.text(state)
    assert json.loads(rendered)["accepted"] == 40
