"""Print the current value of every counted target next to its threshold.

    python tools/bench.py

The batch is generated here, so the numbers move only when the implementation
moves.  Every line is one target: current value, comparison, threshold,
verdict.  The last line repeats the readings in machine readable form.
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


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from smurf import Ledger, index, pipeline  # noqa: E402


def block_intake():
    lines = batch_with_rejects(21, BASE_N, BAD)
    ledger = Ledger()
    state = pipeline.build(lines, capacity=CAPACITY, budget=ledger)
    report = pipeline.summarize(state)
    return [
        ("intake units", ledger.units, "<=", INTAKE_MAX),
        ("accepted lines", report.get("accepted", -1), "==", ACCEPTED),
        ("payload bytes", len(index.serialize(state["index"])), "<=", BYTES_MAX),
    ]


def block_queries():
    lines = batch_with_rejects(21, BASE_N, BAD)
    rows = ref_rows(ref_parse(lines))
    asked = pipeline.build(lines, capacity=CAPACITY)
    scores = []
    for spec in specs(31, QUERIES):
        scores.append(f1(pipeline.search(asked, spec)["hits"], ref_hits(rows, spec)))
    return [
        ("mean overlap", round(sum(scores) / len(scores), 4), ">=", ACC_MIN),
        ("question units", asked["budget"].units, "<=", QUERY_MAX),
    ]


def block_tight():
    lines = batch_with_rejects(32, BASE_N, BAD)
    tight = pipeline.build(lines, capacity=CAPACITY)
    for spec in specs(33, QUERIES, take=1):
        pipeline.search(tight, spec)
    return [("take1 units", tight["budget"].units, "<=", TIGHT_MAX)]


def block_warm():
    lines = batch_with_rejects(45, BASE_N, BAD)
    rows = ref_rows(ref_parse(lines))
    warm = pipeline.build(lines, capacity=CAPACITY)
    samples = [spec_at(FLOORS[i % 4], 5) for i in range(8)]
    before = warm["budget"].units
    first = [pipeline.search(warm, spec)["hits"] for spec in samples]
    first_cost = warm["budget"].units - before
    before = warm["budget"].units
    second = [pipeline.search(warm, spec)["hits"] for spec in samples]
    second_cost = warm["budget"].units - before
    wrong = sum(1 for spec, hits in zip(samples, second)
                if ids(hits) != ids(ref_hits(rows, spec)))
    return [
        ("warm ratio", round(0.0 if not first_cost else second_cost / first_cost, 3),
         "<=", WARM_RATIO),
        ("warm mismatch", wrong + (0 if first == second else 1), "==", 0),
    ]


def block_large():
    lines = batch_with_rejects(71, LARGE_N, LARGE_BAD)
    rows = ref_rows(ref_parse(lines))
    large = pipeline.build(lines, capacity=CAPACITY)
    scores = []
    for spec in specs(201, LARGE_QUERIES):
        scores.append(f1(pipeline.search(large, spec)["hits"], ref_hits(rows, spec)))
    return [
        ("tenfold overlap", round(sum(scores) / len(scores), 4), ">=", ACC_MIN),
        ("tenfold units", large["budget"].units, "<=", LARGE_UNITS_MAX),
        ("tenfold lines", len(large["index"]["all_records"]), "==", LARGE_ACCEPTED),
    ]


def block_memory():
    lines = batch_with_rejects(72, LARGE_N, LARGE_BAD)
    gc.collect()
    tracemalloc.start()
    state = pipeline.build(lines, capacity=CAPACITY)
    for spec in specs(202, 100):
        pipeline.search(state, spec)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return [("tenfold peak", peak, "<=", MEM_MAX)]


def block_faulty():
    state = pipeline.build(bad_lines())
    report = pipeline.summarize(state)
    return [("faulty refused", report.get("rejected", -1), "==", BAD)]


def block_invalid():
    probe = pipeline.build(make_lines(22, 80), capacity=CAPACITY)
    leaked = 0
    for spec in BAD_SPECS[:12]:
        try:
            if pipeline.search(probe, spec).get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    return [("invalid accepted", leaked, "==", 0)]


def block_determinism():
    one = pipeline.build(make_lines(23, BASE_N), capacity=CAPACITY)
    two = pipeline.build(make_lines(23, BASE_N), capacity=CAPACITY)
    return [
        ("same payload",
         1 if index.serialize(one["index"]) == index.serialize(two["index"]) else 0,
         "==", 1),
        ("same summary", 1 if pipeline.text(one) == pipeline.text(two) else 0, "==", 1),
        ("summary keys", len(pipeline.summarize(one)), "==", 11),
    ]


BLOCKS = (block_intake, block_queries, block_tight, block_warm, block_faulty,
          block_invalid, block_determinism, block_large, block_memory)


def rows():
    out = []
    for block in BLOCKS:
        try:
            out.extend(block())
        except Exception:
            out.append((block.__name__ + " failed", -1, "==", 0))
    return out


def main():
    print("%-22s %14s   %-12s %s" % ("target", "value", "threshold", "verdict"))
    failures = 0
    measured = rows()
    metrics = {}
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value <= limit
        elif op == ">=":
            ok = value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        metrics[name] = value
        print("%-22s %14s   %-12s %s" % (name, value, op + " " + str(limit),
                                         "PASS" if ok else "FAIL"))
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    print("METRICS " + json.dumps(metrics, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
