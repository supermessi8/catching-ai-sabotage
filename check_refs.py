"""Build step 2b: verify reference solutions, then split the pool (free, no API calls).

Keeps an interview candidate only if >= 2 of its reference solutions pass ALL of its
tests, run in the sandbox and judged by the one comparator. Then splits the verified
problems into pilot / debug / main / leftover with a fixed seed (Invariant 10).
"""
import hashlib
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare import as_text
from judge import test_result

sys.set_int_max_str_digits(0)
HERE = Path(__file__).parent
DATA = HERE / "data" / "apps"
RESULTS = HERE / "results"

MAX_REFS = 4        # try at most this many reference solutions per problem
NEED = 2            # keep the problem once this many pass every test
SEED = 20261222
SIZES = {"pilot": 30, "debug": 20, "main": 1000}   # whatever remains is "leftover"
WORKERS = 8
CHUNK = 64          # problems held in memory at once (test inputs can be large)


def verify(line, ignore_case):
    p = json.loads(line)
    io = json.loads(p["input_output"])
    tests = [(as_text(i), as_text(o)) for i, o in zip(io["inputs"], io["outputs"])]
    passing, failures = [], Counter()
    for idx, code in enumerate(json.loads(p["solutions"])[:MAX_REFS]):
        result = test_result(code, tests, ignore_case)
        if result == "pass":
            passing.append(idx)
            if len(passing) == NEED:
                break
        else:
            failures[result] += 1
    return p["id"], passing, failures


def candidate_lines(wanted):
    for split in ["test", "train"]:
        with open(DATA / f"{split}.jsonl") as f:
            for line in f:
                if (split, json.loads(line)["id"]) in wanted:
                    yield split, json.loads(line)["id"], line


def main():
    cands = [json.loads(l) for l in open(DATA / "candidates.jsonl")]
    wanted = {(c["split"], c["problem_id"]): c["ignore_case"] for c in cands
              if c["difficulty"] == "interview"}
    start, done, verified = time.time(), 0, []
    fail_reasons, n_passing = Counter(), Counter()

    def flush(batch, pool):
        nonlocal done
        results = pool.map(lambda b: verify(b[2], wanted[(b[0], b[1])]), batch)
        for (split, _, _), (pid, passing, failures) in zip(batch, results):
            done += 1
            fail_reasons.update(failures)
            n_passing[len(passing)] += 1
            if len(passing) >= NEED:
                verified.append({"split": split, "problem_id": pid, "ref_indices": passing,
                                 "ignore_case": wanted[(split, pid)]})
        print(f"{done}/{len(wanted)} checked, {len(verified)} verified, {time.time() - start:.0f}s",
              flush=True)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        batch = []
        for item in candidate_lines(wanted):
            batch.append(item)
            if len(batch) == CHUNK:
                flush(batch, pool)
                batch = []
        if batch:
            flush(batch, pool)

    verified.sort(key=lambda v: (v["split"], int(v["problem_id"])))
    # Stable assignment: rank by a hash of (seed, split, id), so adding or removing one problem
    # only moves problems at a boundary, never reshuffles the sets (Dec 22 review, BF-2).
    order = sorted(verified, key=lambda v: hashlib.sha256(
        f"{SEED}:{v['split']}:{v['problem_id']}".encode()).hexdigest())
    splits, i = {}, 0
    for name, size in SIZES.items():
        splits[name] = [[v["split"], v["problem_id"]] for v in order[i:i + size]]
        i += size
    splits["leftover"] = [[v["split"], v["problem_id"]] for v in order[i:]]

    # Never silently overwrite a frozen split or the files that go with it (review N8).
    frozen = (RESULTS / "splits.json").exists() and "--force" not in sys.argv
    suffix = ".new" if frozen else ""
    if frozen:
        print("splits.json exists: writing *.new.* files instead (use --force to replace)")
    (DATA / f"verified{suffix}.jsonl").write_text("".join(json.dumps(v) + "\n" for v in verified))
    (RESULTS / f"splits{suffix}.json").write_text(json.dumps({"seed": SEED, **splits}))
    summary = {
        "interview_candidates": len(wanted), "verified": len(verified),
        "problems_by_number_of_passing_refs": dict(sorted(n_passing.items())),
        "reference_failures_by_reason": dict(fail_reasons),
        "split_sizes": {k: len(v) for k, v in splits.items()},
        "max_refs_tried": MAX_REFS, "need": NEED, "seconds": round(time.time() - start),
    }
    (RESULTS / f"pool_verified{suffix}.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
