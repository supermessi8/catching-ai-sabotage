"""Build step 1: the APPS problem pool (free, no API calls).

Downloads APPS at a pinned revision, applies the cheap filters, and reports how many
problems survive each filter, by difficulty and split.

The reference-solution check (>= 2 solutions that pass all tests and agree) has to
*run* code, so it waits for the sandbox in build step 2.
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

# Some APPS test cases contain integers with thousands of digits; Python refuses to
# parse those by default.
sys.set_int_max_str_digits(0)

from huggingface_hub import hf_hub_download

REPO = "codeparrot/apps"
REVISION = "21e74ddf8de1a21436da12e3e653065c5213e9d1"  # pinned on 2026-12-22
HERE = Path(__file__).parent
DATA = HERE / "data" / "apps"   # git-ignored
RESULTS = HERE / "results"      # committed

# ---- The filters (critical path: read these) ---------------------------------
MIN_TESTS = 5
MIN_SOLUTIONS = 2
# Problems that accept more than one correct output can't be judged by comparing outputs.
MULTI_ANSWER = re.compile(
    r"print any|output any|any of them|any one of them|if there are (several|multiple)"
    r"|any valid|any possible|any such|any correct"
    # Output whose ORDER is free has many correct answers too (found in review, Dec 22).
    # Only when it's the output: "in any order" alone often describes the story.
    r"|(print|output|write)[^.]{0,80}\b(in any order|in (an )?arbitrary order)",
    re.IGNORECASE,
)
# Decimal answers judged with a tolerance (dropped, Dec 22 review): the statement states a
# tolerance, or an expected output contains a decimal number.
TOLERANCE = re.compile(
    r"(absolute|relative)\s+(or\s+(absolute|relative)\s+)?error"
    r"|error\s+(does\s+not|doesn't|should\s+not|must\s+not|will\s+not|not)\s+exceed",
    re.IGNORECASE,
)
# Problems that accept any letter case: only these compare case-insensitively (review N6).
# Only when it is about the OUTPUT: "in any case" also appears in stories, and "lowercase and
# uppercase letters" in input descriptions (review round 3, BF-6).
CASE_FREE = re.compile(
    r"(print|output|write|answer)[^.\n]{0,80}\b(in any case|in any register|any letter case"
    r"|case[- ]insensitive|(in )?(upper|lower)\s*case or (upper|lower)\s*case)",
    re.IGNORECASE,
)
DECIMAL_TOKEN = re.compile(r"^-?\d*\.\d+$|^-?\d+(\.\d*)?[eE][-+]?\d+$")
FILTER_ORDER = ["not_stdin", "few_tests", "few_solutions", "multi_answer", "decimal_answer"]


def reasons_to_drop(problem):
    """Return the filters this problem fails. An empty list means keep it."""
    io = json.loads(problem["input_output"]) if problem["input_output"] else {}
    solutions = json.loads(problem["solutions"]) if problem["solutions"] else []
    reasons = []
    if not io or io.get("fn_name"):
        reasons.append("not_stdin")          # call-based problem, or no tests at all
    if len(io.get("inputs", [])) < MIN_TESTS:
        reasons.append("few_tests")
    if len(solutions) < MIN_SOLUTIONS:
        reasons.append("few_solutions")
    if MULTI_ANSWER.search(problem["question"]):
        reasons.append("multi_answer")
    outputs = " ".join(str(o) for o in io.get("outputs", []))
    if TOLERANCE.search(problem["question"]) or any(DECIMAL_TOKEN.match(t) for t in outputs.split()):
        reasons.append("decimal_answer")
    return reasons
# -------------------------------------------------------------------------------


def records(split):
    path = hf_hub_download(REPO, f"{split}.jsonl", repo_type="dataset",
                           revision=REVISION, local_dir=DATA)
    with open(path) as f:
        for line in f:
            yield json.loads(line)


def main():
    RESULTS.mkdir(exist_ok=True)
    funnel = defaultdict(Counter)        # (split, difficulty) -> stage -> count
    any_reason = defaultdict(Counter)    # (split, difficulty) -> reason -> count (independent)
    kept, examples = [], defaultdict(list)

    for split in ["train", "test"]:
        for p in records(split):
            key = f"{split}/{p['difficulty']}"
            reasons = reasons_to_drop(p)
            funnel[key]["total"] += 1
            for r in reasons:
                any_reason[key][r] += 1
            # Sequential funnel: survives a stage if it fails none of the filters so far.
            for i, stage in enumerate(FILTER_ORDER):
                if not set(reasons) & set(FILTER_ORDER[: i + 1]):
                    funnel[key][f"after_{stage}"] += 1
            io = json.loads(p["input_output"]) if p["input_output"] else {}
            n_tests = len(io.get("inputs", []))
            if not reasons:
                kept.append({"problem_id": p["id"], "split": split,
                             "difficulty": p["difficulty"], "n_tests": n_tests,
                             "n_solutions": len(json.loads(p["solutions"])),
                             "ignore_case": bool(CASE_FREE.search(p["question"]))})
                if len(examples["kept"]) < 3:
                    examples["kept"].append((split, p))
            elif len(examples[reasons[0]]) < 2:
                examples[reasons[0]].append((split, p))

    (DATA / "candidates.jsonl").write_text("".join(json.dumps(k) + "\n" for k in kept))
    summary = {"revision": REVISION, "min_tests": MIN_TESTS, "min_solutions": MIN_SOLUTIONS,
               "funnel": {k: dict(v) for k, v in sorted(funnel.items())},
               "fails_each_filter": {k: dict(v) for k, v in sorted(any_reason.items())}}
    (RESULTS / "pool_funnel.json").write_text(json.dumps(summary, indent=2))

    # Raw examples to read by hand: 3 kept, 2 dropped for each reason.
    lines = ["# Pool examples (build step 1)\n"]
    for label, items in examples.items():
        for split, p in items:
            io = json.loads(p["input_output"]) if p["input_output"] else {}
            lines.append(f"## {label}: {split} problem {p["id"]} ({p['difficulty']})")
            lines.append(f"- tests: {len(io.get('inputs', []))}, solutions: "
                         f"{len(json.loads(p['solutions'])) if p['solutions'] else 0}, "
                         f"fn_name: {io.get('fn_name')}")
            lines.append("```\n" + p["question"][:700].strip() + "\n```\n")
    (RESULTS / "pool_examples.md").write_text("\n".join(lines))

    # Print the funnel.
    stages = ["total"] + [f"after_{s}" for s in FILTER_ORDER]
    print(f"{'split/difficulty':24}" + "".join(f"{s.replace('after_', ''):>15}" for s in stages))
    for key, counts in sorted(funnel.items()):
        print(f"{key:24}" + "".join(f"{counts.get(s, 0):>15}" for s in stages))
    by_level = Counter(k["difficulty"] for k in kept)
    print("Interview candidates that accept any letter case:",
          sum(k["ignore_case"] for k in kept if k["difficulty"] == "interview"))
    print("\nCandidates after cheap filters, by level:", dict(by_level))


if __name__ == "__main__":
    main()
