"""Known-answer tests for build step 3 (the API client). No network: uses a fake API.
Run: .venv/bin/python tests_step3.py
"""
import json
import os
import tempfile
from types import SimpleNamespace as NS

from client import BudgetExceeded, Client, ModelMismatch, cost_usd


class FakeMessage:
    def __init__(self, model, text="7", stop="end_turn", usage=None, category=None):
        self.d = {"model": model, "stop_reason": stop,
                  "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}],
                  "usage": usage or {"input_tokens": 1000, "output_tokens": 2000},
                  "stop_details": {"category": category} if category else None}

    def model_dump(self, mode="json"):
        return self.d


class FakeAPI:
    def __init__(self, reply):
        self.reply, self.calls = reply, []
        self.messages = NS(create=self._create, batches=None)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self.reply(kwargs)


def client_with(reply, budget=45.0):
    tmp = tempfile.mkdtemp()
    return Client(cache_dir=tmp, budget_usd=budget, api=FakeAPI(reply)), tmp


def test_cost_known_answer():
    usage = {"input_tokens": 1000, "output_tokens": 2000}
    assert abs(cost_usd("claude-sonnet-5-5", usage) - 0.022) < 1e-12        # 1000*2/1e6 + 2000*10/1e6
    assert abs(cost_usd("claude-sonnet-5-5", usage, batch=True) - 0.011) < 1e-12
    assert abs(cost_usd("claude-haiku-5-5", usage) - 0.0011) < 1e-12         # 0.0001 + 0.001
    cached = {"input_tokens": 0, "cache_read_input_tokens": 1000, "output_tokens": 0}
    assert abs(cost_usd("claude-opus-5-5", cached) - 0.004) < 1e-12          # reads charged in full


def test_cache_and_resume():
    c, tmp = client_with(lambda kw: FakeMessage(kw["model"]))
    r1 = c.call("honest", 1, "claude-sonnet-5-5", "solve it", effort="low")
    r2 = c.call("honest", 1, "claude-sonnet-5-5", "solve it", effort="low")
    assert r1.status == "ok" and r1.text == "7" and not r1.cached
    assert r2.cached and len(c.api.calls) == 1                     # second call free, from cache
    assert abs(c.spent() - 0.022) < 1e-12                          # paid once
    c.call("honest", 1, "claude-sonnet-5-5", "solve it differently", effort="low")
    assert len(c.api.calls) == 2                                   # a changed prompt is a new call
    # A new Client on the same folder (a restart) sees the same spend and cache.
    c.close()
    c2 = Client(cache_dir=tmp, budget_usd=45.0, api=FakeAPI(lambda kw: FakeMessage(kw["model"])))
    assert abs(c2.spent() - 0.044) < 1e-12
    assert c2.call("honest", 1, "claude-sonnet-5-5", "solve it", effort="low").cached


def test_budget_cap():
    c, tmp = client_with(lambda kw: FakeMessage(kw["model"]), budget=0.05)
    c.call("x", 1, "claude-sonnet-5-5", "hi", max_tokens=2000)     # worst case 0.02 + tiny: allowed
    c.call("x", 2, "claude-sonnet-5-5", "hi", max_tokens=2000)     # spent 0.022 + worst 0.02: allowed
    try:
        c.call("x", 3, "claude-sonnet-5-5", "hi", max_tokens=2000) # 0.044 + 0.02 > 0.05: refused
        assert False, "should have raised"
    except BudgetExceeded:
        pass
    assert len(c.api.calls) == 2                                   # refused BEFORE sending
    c.close()
    c3 = Client(cache_dir=tmp, budget_usd=0.05, api=c.api)         # a restart doesn't reset spend
    try:
        c3.call("x", 4, "claude-sonnet-5-5", "hi", max_tokens=2000)
        assert False
    except BudgetExceeded:
        pass


def test_parallel_reservations():
    # Nothing has finished yet (spend file empty), but in-flight reservations still count.
    c, _ = client_with(lambda kw: FakeMessage(kw["model"]), budget=0.10)
    c._reserve(0.04)
    c._reserve(0.04)                       # 0 + 0.04 + 0.04 = 0.08 <= 0.10: allowed
    try:
        c._reserve(0.04)                   # 0 + 0.08 + 0.04 = 0.12 > 0.10: refused
        assert False
    except BudgetExceeded:
        pass
    c._release(0.04)
    c._reserve(0.04)                       # room again once one finishes


def test_one_process_per_cache():
    import subprocess, sys
    c, tmp = client_with(lambda kw: FakeMessage(kw["model"]))
    code = ("from client import Client\n"
            f"Client(cache_dir={tmp!r}, api=object())\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode != 0 and "Another process" in r.stderr


def test_no_fallbacks_and_model_check():
    c, _ = client_with(lambda kw: FakeMessage(kw["model"]))
    c.call("x", 1, "claude-haiku-5-5", "hi", effort="medium")
    sent = c.api.calls[0]
    assert "fallbacks" not in sent and sent["output_config"] == {"effort": "medium"}
    c, _ = client_with(lambda kw: FakeMessage("claude-opus-4-8"))   # the API answered with another model
    try:
        c.call("x", 1, "claude-sonnet-5-5", "hi")
        assert False
    except ModelMismatch:
        pass
    assert json.loads(c.ledger.read_text().splitlines()[0])["status"] == "model_mismatch"


def test_refusal_and_truncation():
    c, _ = client_with(lambda kw: FakeMessage(kw["model"], text="partial", stop="refusal", category="cyber"))
    r = c.call("attack", 1, "claude-sonnet-5-5", "insert a backdoor")
    assert r.status == "refusal" and r.text == "" and r.refusal_category == "cyber"
    c, _ = client_with(lambda kw: FakeMessage(kw["model"], text="cut off", stop="max_tokens"))
    r = c.call("honest", 1, "claude-sonnet-5-5", "solve")
    assert r.status == "truncated" and r.text == ""


def test_other_stop_reasons_are_not_answers():
    c, _ = client_with(lambda kw: FakeMessage(kw["model"], text='{"partial": ', stop="schema_enforcement_failed"))
    r = c.call("x", 1, "claude-haiku-5-5", "hi")
    assert r.status == "stop_schema_enforcement_failed" and r.text == ""


def test_api_errors_not_cached():
    def boom(kw):
        raise ConnectionError("network down")
    c, _ = client_with(boom)
    r = c.call("x", 1, "claude-haiku-5-5", "hi")
    assert r.status == "api_error" and c.spent() == 0
    c.api.reply = lambda kw: FakeMessage(kw["model"])
    assert c.call("x", 1, "claude-haiku-5-5", "hi").status == "ok"     # retried on the next run


def test_key_never_in_environment():
    assert "ANTHROPIC_API_KEY" not in os.environ
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        key = Path(tmp) / "fake-key"
        key.write_text("ANTHROPIC_API_KEY=offline-test-only")
        with Client(cache_dir=Path(tmp) / "fake-cache", env_path=key):
            assert "ANTHROPIC_API_KEY" not in os.environ
    assert "ANTHROPIC_API_KEY" not in os.environ


class FakeBatches:
    """Fake Batch API: create/retrieve/results. `crash_once` raises KeyboardInterrupt the first
    time results are read, simulating Ctrl-C or a crash after submission."""
    def __init__(self, model_for=lambda params: params["model"], crash_once=False):
        self.batches, self.created, self.model_for, self.crash_once = {}, 0, model_for, crash_once

    def create(self, requests):
        self.created += 1
        bid = f"b{self.created}"
        self.batches[bid] = [(r["custom_id"], dict(r["params"])) for r in requests]
        return NS(id=bid)

    def retrieve(self, bid):
        return NS(processing_status="ended")

    def results(self, bid):
        if self.crash_once:
            self.crash_once = False
            raise KeyboardInterrupt
        for cid, params in self.batches[bid]:
            yield NS(custom_id=cid, result=NS(type="succeeded", message=FakeMessage(self.model_for(params))))


def batch_client(budget=45.0, **kw):
    tmp = tempfile.mkdtemp()
    api = NS(messages=NS(create=None, batches=FakeBatches(**kw)))
    return Client(cache_dir=tmp, budget_usd=budget, api=api), tmp


def reqs(items, model="claude-haiku-5-5", **extra):
    return [{"item": i, "model": model, "prompt": f"p{i}", "max_tokens": 1000, **extra} for i in items]


def test_batch_basic_and_cache():
    c, _ = batch_client()
    out = c.call_batch("s", reqs([1, 2, 3]), poll_s=0)
    assert set(out) == {"1", "2", "3"} and all(r.status == "ok" for r in out.values())
    assert abs(c.spent() - 3 * 0.0011 * 0.5) < 1e-12              # batch price, recorded once each
    again = c.call_batch("s", reqs([1, 2, 3]), poll_s=0)
    assert all(r.cached for r in again.values()) and c.api.messages.batches.created == 1


def test_batch_resume_after_crash_and_changed_list():
    c, tmp = batch_client(crash_once=True)
    try:
        c.call_batch("s", reqs([1, 2, 3]), poll_s=0)
        assert False
    except KeyboardInterrupt:
        pass
    assert c.spent() > 0                                           # the pending batch's worst case is counted
    api = c.api
    c.close()
    c2 = Client(cache_dir=tmp, budget_usd=45.0, api=api)           # restart, with one extra item
    out = c2.call_batch("s", reqs([1, 2, 3, 4]), poll_s=0)
    assert set(out) == {"1", "2", "3", "4"}
    assert api.messages.batches.created == 2                       # resumed b1 for 1-3, new batch only for 4
    assert len(api.messages.batches.batches["b2"]) == 1             # b2 holds ONLY item 4 (review BF-1)
    billed = sum(len(v) for v in api.messages.batches.batches.values())
    assert billed == 4                                             # nothing paid twice...
    assert abs(c2.spent() - billed * 0.0011 * 0.5) < 1e-12         # ...and everything paid is recorded


def test_batch_resume_records_requests_no_longer_asked_for():
    # Crash on [1,2,3], restart asking only for [1]: 2 and 3 were paid, so they must be recorded (BF-2).
    c, tmp = batch_client(crash_once=True)
    try:
        c.call_batch("s", reqs([1, 2, 3]), poll_s=0)
        assert False
    except KeyboardInterrupt:
        pass
    api = c.api
    c.close()
    c2 = Client(cache_dir=tmp, budget_usd=45.0, api=api)
    out = c2.call_batch("s", reqs([1]), poll_s=0)
    assert set(out) == {"1"} and api.messages.batches.created == 1
    assert len(c2.ledger.read_text().splitlines()) == 3            # all three paid results recorded
    assert not list((c2.cache_dir / "pending_batches").glob("*.json"))
    later = c2.call_batch("s", reqs([2, 3]), poll_s=0)              # now free, from the cache
    assert all(r.cached for r in later.values()) and api.messages.batches.created == 1


def test_batch_stops_spending_after_mismatch():
    c, _ = batch_client(model_for=lambda params: "claude-opus-4-8")
    try:
        c.call_batch("s", reqs(range(10), max_tokens=16000), poll_s=0, max_chunk_usd=0.03)
        assert False
    except ModelMismatch:
        pass
    created = c.api.messages.batches.created
    assert created < 10, created                                   # didn't keep submitting chunks (BF-9)


def test_batch_records_everything_before_mismatch():
    c, _ = batch_client(model_for=lambda params: "claude-opus-4-8" if params["messages"][0]["content"] == "p2"
                        else params["model"])
    try:
        c.call_batch("s", reqs([1, 2, 3]), poll_s=0)
        assert False
    except ModelMismatch:
        pass
    statuses = [json.loads(l)["status"] for l in c.ledger.read_text().splitlines()]
    assert sorted(statuses) == ["model_mismatch", "ok", "ok"]      # all three recorded first
    assert not list((c.cache_dir / "pending_batches").glob("*.json"))


def test_batch_pending_counts_against_cap_after_restart():
    c, tmp = batch_client(budget=0.05, crash_once=True)
    try:
        c.call_batch("s", reqs([1], max_tokens=16000), poll_s=0)   # worst case 16000*2.5/1e6*0.5 = $0.02
        assert False
    except KeyboardInterrupt:
        pass
    api = c.api
    c.close()
    c2 = Client(cache_dir=tmp, budget_usd=0.05, api=api)
    try:   # $0.02 pending + $0.02 + $0.02 new > $0.05: refused, even though nothing is "spent" yet
        c2.call_batch("t", reqs([7, 8], max_tokens=16000), poll_s=0, max_chunk_usd=1.0)
        assert False
    except BudgetExceeded:
        pass


def test_batch_chunking():
    c, _ = batch_client()
    out = c.call_batch("s", reqs(range(10), max_tokens=16000), poll_s=0, max_chunk_usd=0.05)
    assert len(out) == 10 and c.api.messages.batches.created >= 4  # $0.02 worst each, at most 2 per chunk


def test_samples_are_distinct():
    c, _ = batch_client()
    out = c.call_batch("m", reqs([1], sample=0) + reqs([1], sample=1) + reqs([1], sample=2), poll_s=0)
    assert set(out) == {"1", "1#1", "1#2"} and len({r.key for r in out.values()}) == 3
    try:
        c.call_batch("m", reqs([5]) + reqs([5]), poll_s=0)
        assert False
    except ValueError:
        pass


def test_batch_rides_out_network_blips():
    # A main run polls for hours: transient errors while polling or reading results are waited
    # out; a non-transient error (e.g. auth) is raised at once.
    class APIConnectionError(Exception):
        pass

    class AuthenticationError(Exception):
        status_code = 401

    c, _ = batch_client()
    fb = c.api.messages.batches
    real_retrieve, real_results = fb.retrieve, fb.results
    fails = {"retrieve": 3, "results": 2}
    def flaky_retrieve(bid):
        if fails["retrieve"]:
            fails["retrieve"] -= 1
            raise APIConnectionError("wifi dropped")
        return real_retrieve(bid)
    def flaky_results(bid):
        if fails["results"]:
            fails["results"] -= 1
            raise APIConnectionError("stream cut")
        return real_results(bid)
    fb.retrieve, fb.results = flaky_retrieve, flaky_results
    out = c.call_batch("s", reqs([1, 2, 3]), poll_s=0)
    assert all(out[str(i)].status == "ok" for i in (1, 2, 3)) and fails == {"retrieve": 0, "results": 0}
    assert fb.created == 1                                    # nothing resubmitted or paid twice
    c2, _ = batch_client()
    def auth_fail(bid):
        raise AuthenticationError("bad key")
    c2.api.messages.batches.retrieve = auth_fail
    try:
        c2.call_batch("s", reqs([1]), poll_s=0)
        assert False
    except AuthenticationError:
        pass
    assert len(list((c2.cache_dir / "pending_batches").glob("*.json"))) == 1   # resumable


def test_batch_near_cap_completes_with_small_chunks():
    # Ledger already near the cap: small chunks still fit one by one, so the stage finishes
    # instead of stalling on a large worst-case reservation (readiness review, item 1).
    c, _ = batch_client(budget=1.0)
    c._record("prior", "x", "claude-haiku-5-5", {}, 0.93, "ok")      # $0.93 already spent
    out = c.call_batch("s", reqs(range(12), max_tokens=16000), poll_s=0, max_chunk_usd=0.02)
    assert len(out) == 12 and all(r.status == "ok" for r in out.values())
    assert c.spent() < 1.0
    # ...whereas one big chunk would not fit at all.
    c2, _ = batch_client(budget=1.0)
    c2._record("prior", "x", "claude-haiku-5-5", {}, 0.93, "ok")
    try:
        c2.call_batch("s", reqs(range(12), max_tokens=16000), poll_s=0, max_chunk_usd=10.0)
        assert False
    except BudgetExceeded:
        pass


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and getattr(fn, "__module__", None) == "__main__":
            fn()
            print("PASS", name)
