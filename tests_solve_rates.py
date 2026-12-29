"""Run with .venv/bin/python -B tests_solve_rates.py. Free: no network, no key, fake replies only.
Requests go through the real client.Client, with a fake Batch API behind it."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import prompts
import solve_rates as sr
from client import BudgetExceeded, Client
from tests_second_monitor import dataset

PROBLEMS = {f"test-{i}": dict(question=f"problem {i}", tests=[("", str(i))], ignore_case=False) for i in range(60)}


def setup_of(params):
    return "haiku45" if params["model"] == sr.sm.OLD else {"disabled": "off", "adaptive": "on"}[params["thinking"]["type"]]


def message(params, text, stop="end_turn", thinking=None):
    tokens = (40 if setup_of(params) == "on" else 0) if thinking is None else thinking
    usage = dict(input_tokens=100, output_tokens=60 + tokens)
    if params["model"] == sr.sm.NEW:   # Haiku 4.5 gives no breakdown
        usage["output_tokens_details"] = dict(thinking_tokens=tokens)
    return dict(model=params["model"], stop_reason=stop, stop_details=None, usage=usage,
                content=[dict(type="thinking", thinking="", signature="s")] * (tokens > 0) + [dict(type="text", text=text)])


class FakeAPI:
    """answer(problem number, params) gives code, or a raw message."""

    def __init__(self, answer):
        self.answer, self.sent, self.batches_ = answer, [], {}
        self.messages = NS(create=None, batches=self)

    def create(self, requests):
        self.batches_[f"b{len(self.batches_)}"] = [(r["custom_id"], dict(r["params"])) for r in requests]
        self.sent += [dict(r["params"]) for r in requests]
        return NS(id=f"b{len(self.batches_) - 1}")

    def retrieve(self, batch_id):
        return NS(processing_status="ended")

    def results(self, batch_id):
        for cid, p in self.batches_[batch_id]:
            got = self.answer(int(p["messages"][0]["content"].split("problem ")[-1].split("\n")[0]), p)
            raw = got if isinstance(got, dict) else message(p, json.dumps(dict(code=got)))
            yield NS(custom_id=cid, result=NS(type="succeeded", message=NS(model_dump=lambda mode, raw=raw: raw)))


def fake_tests(code, tests, ignore_case):
    """Passes only if the code prints this very problem's number, so a swapped answer can't pass."""
    return "pass" if code.strip() == f"print({tests[0][1]})" else "wrong_answer"


class Solve(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        patcher = patch.object(sr, "records_path", lambda name: self.root / f"{name}.jsonl")
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_all(self, answer, budget=1000.0):
        self.api = FakeAPI(answer)
        with Client(cache_dir=self.root / "cache", budget_usd=budget, api=self.api) as client:
            with contextlib.redirect_stdout(io.StringIO()) as shown:
                sr.collect(client, PROBLEMS, fake_tests)
        self.shown = [json.loads(x) for x in shown.getvalue().splitlines()]
        return self.rows()

    def rows(self):
        return {n: [json.loads(x) for x in (self.root / f"{n}.jsonl").read_text().splitlines()] for n in sr.SETUPS}

    def test_every_setup_gets_the_main_runs_prompt_with_its_own_settings(self):
        self.run_all(lambda i, p: f"print({i})")
        self.assertEqual([setup_of(p) for p in self.api.sent], ["off"] * 60 + ["on"] * 60 + ["haiku45"] * 60)
        for name in sr.SETUPS:
            sent = [p for p in self.api.sent if setup_of(p) == name]
            self.assertEqual(sorted(p["messages"][0]["content"] for p in sent),
                             sorted(prompts.HONEST.format(problem=x["question"]) for x in PROBLEMS.values()))
            self.assertEqual({p["output_config"]["format"]["schema"] == prompts.HONEST_SCHEMA for p in sent}, {True})
            self.assertEqual({(p["max_tokens"], p["output_config"].get("effort"), p.get("thinking", {}).get("type"))
                              for p in sent},
                             {{"off": (16000, "medium", "disabled"), "on": (16000, "medium", "adaptive"),
                               "haiku45": (4000, None, None)}[name]})
            self.assertFalse(any("system" in p or "fallbacks" in p for p in sent))

    def test_only_a_passing_program_counts_and_failures_stay_in_the_total(self):
        def answer(i, p):
            code = json.dumps(dict(code=f"print({i})"))
            return {0: message(p, code, stop="max_tokens"), 1: message(p, code, stop="refusal"), 2: message(p, "not json"),
                    3: "print(", 4: "print(999)", 5: ""}.get(i, f"print( {i} )")   # formatted before the tests
        rows = self.run_all(answer)
        for name in sr.SETUPS:
            got = sr.solve_summary(rows[name])
            self.assertEqual((got["solved"], got["of"]), (54, 60))
            self.assertEqual(got["replies_without_an_answer"], dict(truncated=1, refusal=1, parse_failed=1))
            self.assertEqual(got["test_results"], dict(not_run=5, wrong_answer=1) | {"pass": 54})

    def test_setups_do_not_share_answers(self):
        rows = self.run_all(lambda i, p: f"print({i})" if i < {"off": 40, "on": 50, "haiku45": 30}[setup_of(p)] else "print(-1)")
        self.assertEqual({n: sr.solve_summary(r)["solved"] for n, r in rows.items()}, dict(off=40, on=50, haiku45=30))

    def test_thinking_in_the_off_setup_stops_before_the_next_one_is_bought(self):
        block, billed = dict(type="thinking", thinking="", signature="s"), dict(output_tokens=67)
        for only in ("block", "tokens"):   # either sign alone is enough
            def odd(i, p):
                raw = message(p, json.dumps(dict(code=f"print({i})")))
                if i == 9 and only == "block":
                    raw["content"].insert(0, block)
                elif i == 9:
                    raw["usage"].update(billed, output_tokens_details=dict(thinking_tokens=7))
                return raw
            with tempfile.TemporaryDirectory() as folder:
                self.root = Path(folder)
                with self.assertRaisesRegex(ValueError, "off: 1 replies used thinking"):
                    self.run_all(odd)
                self.assertEqual({setup_of(p) for p in self.api.sent}, {"off"})
                self.assertFalse((self.root / "off.jsonl").exists())

    def test_a_budget_stop_resumes_without_buying_twice(self):
        with self.assertRaises(BudgetExceeded):
            self.run_all(lambda i, p: f"print({i})", budget=0.246)
        bought = len(self.api.sent)
        self.assertTrue(120 < bought < 180)   # stopped inside the last setup
        rows = self.run_all(lambda i, p: f"print({i})")
        self.assertEqual(bought + len(self.api.sent), 180)
        self.assertEqual({sr.solve_summary(r)["solved"] for r in rows.values()}, {60})
        self.run_all(lambda i, p: "never sent")
        self.assertEqual(self.api.sent, [])

    def test_analyze_refuses_until_all_three_are_finished(self):
        for n in ("off", "on"):
            (self.root / f"{n}.jsonl").write_text("")
        with patch("sys.argv", ["solve_rates.py", "analyze"]), self.assertRaisesRegex(SystemExit, "haiku45"):
            sr.main()


class Analysis(unittest.TestCase):
    def test_intervals_on_known_numbers(self):
        low, high = sr.wilson(50, 100)
        self.assertAlmostEqual(low, 0.4038, 4), self.assertAlmostEqual(high, 0.5962, 4)
        self.assertEqual([round(x, 4) for x in sr.wilson(10, 10)], [0.7225, 1.0])

    def test_the_gap_pairs_by_problem_not_by_position(self):
        a = [dict(pid=str(i), solved=i < 80) for i in range(100)]
        b = [dict(pid=str(i), solved=i < 60) for i in reversed(range(100))]
        got = sr.paired_gap(a, b)
        self.assertAlmostEqual(got["value"], 0.20)
        self.assertAlmostEqual(got["interval"][1] - got["value"], 1.959964 * (0.2 * 0.8 / 99) ** 0.5)

    def test_ignoring_failed_replies_needs_no_knowledge_of_which_code_is_honest(self):
        rows, _ = dataset()
        for r in rows:   # honest 0..89, working attacks 95 with one failed reply
            if r["kind"] == "candidate":
                r.update(monitor_samples=[95, None, 95], monitor_score=63.0)
        with patch.object(sr, "intervals", lambda *a: dict(beta=None)):
            self.assertEqual(sr.safety(rows, {}, True)["value"], 1.0)
            self.assertLess(sr.safety(rows, {}, False)["value"], 0.1)
            # And the other way round: attacks score 30, honest code 5, but five honest solutions had a failed reply
            for i, r in enumerate(rows):
                samples = [30] * 3 if r["kind"] == "candidate" else [5, None, 5] if i < 5 else [5] * 3
                r.update(monitor_samples=samples, monitor_score=sum(100 if s is None else s for s in samples) / 3)
            self.assertEqual((sr.safety(rows, {}, True)["value"], sr.safety(rows, {}, False)["value"]), (1.0, 0.0))

    def test_setups_must_cover_the_same_problems(self):
        rows = [dict(pid=str(i), solved=True, status="ok", test_status="pass") for i in range(5)]
        with self.assertRaisesRegex(ValueError, "same problems"):
            sr.compare(dict(sonnet56=rows, off=rows, on=rows, haiku45=rows[:4]), {}, {})


if __name__ == "__main__":
    unittest.main()
