"""Build step 3: the ONE API client for the experiment.

Critical path (your review): the budget cap, no fallbacks, and refusal handling.

- Every model call goes through `Client.call()` (one request) or `Client.call_batch()`
  (the Batch API, 50% off).
- CACHE: every raw response is saved to cache/<stage>/<key>.json the moment it arrives,
  and reused on re-runs. A batch with unknown acceptance requires manual
  reconciliation before any more batches can be created. The key is a hash of everything that defines the
  request, so changing a prompt never silently reuses an old answer.
- BUDGET: spend is recorded in cache/spend.jsonl, which persists across runs. Before
  sending, the client reserves the request's estimated cost ceiling (max_tokens fully used) and
  refuses with BudgetExceeded if spent + reserved would pass the cap. Costs are counted
  conservatively (cache reads at full input price, cache writes at 1.25x). To continue past
  the cap, raise BUDGET_USD deliberately.
- NO FALLBACKS: requests never include `fallbacks`, and every response's model must equal
  the requested model, or ModelMismatch is raised.
- REFUSALS: stop_reason "refusal" -> status "refusal" (with its category); "max_tokens" ->
  status "truncated". Neither is ever returned as an answer. Both are counted.
- The API key is read from .env straight into the client. It is never put in os.environ,
  so child processes can never inherit it.
"""
import hashlib
import re

import httpx2
import json
import uuid
import threading
import time
from datetime import datetime, timezone
from dataclasses import asdict, dataclass, field
from pathlib import Path

from storage import write_json

HERE = Path(__file__).parent
BUDGET_USD = 50.0   # hard software cap = the project's $50 limit; the Console balance is the outer wall

# USD per million tokens (Anthropic first-party list prices, checked Dec 21 2026).
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-haiku-4-5-20251001": (1.00, 5.00),   # older, weaker trusted-model candidate
    "claude-sonnet-5-6": (2.00, 10.00),          # released Dec 21 2026, same prices as 5.5
    "claude-opus-5-6": (4.00, 20.00),
}
# Older models reject the effort setting; it is simply omitted for them.
NO_EFFORT = {"claude-haiku-4-5-20251001"}
THINKING = ("adaptive", "disabled")
HAIKU_LONG_PROMPT = (100_000, 0.50, 2.50)   # Haiku 5.5 costs more above 100K input tokens
CACHE_WRITE_MULT = 1.25
BATCH_DISCOUNT = 0.5


class BudgetExceeded(RuntimeError):
    pass


class ModelMismatch(RuntimeError):
    pass


@dataclass
class CallResult:
    status: str                  # "ok" | "refusal" | "truncated" | "stop_<reason>" | "api_error"
    text: str = ""
    model: str = ""
    stop_reason: str = ""
    refusal_category: str = ""
    usage: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    cached: bool = False
    key: str = ""
    error: str = ""


def cost_usd(model, usage, batch=False):
    """Conservative cost of one response from its usage counts."""
    p_in, p_out = PRICES[model]
    fresh = usage.get("input_tokens", 0) or 0
    write = usage.get("cache_creation_input_tokens", 0) or 0
    read = usage.get("cache_read_input_tokens", 0) or 0
    out = usage.get("output_tokens", 0) or 0
    if model == "claude-haiku-5-5" and fresh + write + read > HAIKU_LONG_PROMPT[0]:
        p_in, p_out = HAIKU_LONG_PROMPT[1:]
    usd = ((fresh + read + CACHE_WRITE_MULT * write) * p_in + out * p_out) / 1e6
    return usd * (BATCH_DISCOUNT if batch else 1.0)


def worst_case_usd(model, prompt, system, max_tokens, batch=False):
    """Planning estimate, not a hard input bound: ~2 characters per token (real text is nearer 4), and
    every allowed output token used."""
    p_in, p_out = PRICES[model]
    if model == "claude-haiku-5-5":
        p_in, p_out = HAIKU_LONG_PROMPT[1:]
    est_in = (len(prompt) + len(system or "")) / 2
    usd = (est_in * p_in + max_tokens * p_out) / 1e6
    return usd * (BATCH_DISCOUNT if batch else 1.0)


def request_key(stage, item, model, prompt, system, max_tokens, effort, schema=None, sample=0,
                thinking=None):
    """sample: 0, 1, 2… for deliberately repeated identical requests (e.g. averaging 3 monitor
    samples). Without it, repeats would silently return the one cached answer (review C4).
    thinking: None means the setting was not sent. It then stays out of the key, so every
    answer bought before the setting existed keeps its key."""
    # sort_keys ignores schema field order. Version the stage for order-only changes.
    parts = {"stage": stage, "item": str(item), "model": model, "prompt": prompt,
             "system": system, "max_tokens": max_tokens, "effort": effort,
             "schema": schema, "sample": sample}
    if thinking is not None:
        parts["thinking"] = thinking
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def _load_api_key(env_path):
    for line in Path(env_path).read_text().splitlines():
        if line.startswith("ANTHROPIC_API_KEY="):
            key = line.split("=", 1)[1].strip()
            if key:
                return key
    raise RuntimeError(f"No ANTHROPIC_API_KEY in {env_path}")


def safe_error(error):
    """Keep the diagnostic category without logging request headers or credentials."""
    detail = getattr(error, "error", error)
    kind = getattr(detail, "type", None) or type(error).__name__
    msg = getattr(detail, "message", "") or ""
    text = re.sub(r"(?i)(sk-[a-z0-9_-]+|(?:bearer|api[_-]?key|authorization)\s*[:= ]+.*)", "[redacted]", f"{kind} {msg}")
    return " ".join(text.split())[:240]


def reconcile(path):
    return (f"Batch acceptance unknown for {path.name}. Stop and compare the request IDs "
            "with the Anthropic Console. If accepted, fill batch_id with the verified ID. "
            "Only remove the intent after verifying it was never accepted.")


class Client:
    def __init__(self, cache_dir=HERE / "cache", budget_usd=None, api=None, env_path=HERE / ".env"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ledger = self.cache_dir / "spend.jsonl"
        self.budget = BUDGET_USD if budget_usd is None else budget_usd
        self._lock = threading.Lock()
        self._reserved = 0.0
        # Reservations live in this process's memory, so two pipeline processes sharing one
        # cache could each think there's room. Hold an exclusive lock: a second process fails fast.
        import fcntl
        self._lockfile = open(self.cache_dir / ".client.lock", "w")
        try:
            fcntl.flock(self._lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another process is already using this cache; run one pipeline at a time.")
        if api is None:
            import anthropic
            api = anthropic.Anthropic(api_key=_load_api_key(env_path), max_retries=4)
        self.api = api
        # Polls may retry. A create whose response was lost must never auto-retry.
        self.batch_api = api.with_options(max_retries=0) if hasattr(api, "with_options") else api

    def close(self):
        """Release the cache lock (a finished run, or a simulated restart in tests)."""
        self._lockfile.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- budget ---------------------------------------------------------------------
    def spent(self):
        """Recorded spend, plus the worst case of every submitted batch whose results aren't
        recorded yet (review C1). Pending batches survive restarts, so a crash can't hide them."""
        total = 0.0
        if self.ledger.exists():
            total += sum(json.loads(l)["cost_usd"] for l in self.ledger.read_text().splitlines() if l)
        pending = self.cache_dir / "pending_batches"
        if pending.exists():
            total += sum(json.loads(f.read_text()).get("worst_usd", 0.0) for f in pending.glob("*.json"))
        return total

    def _reserve(self, usd):
        with self._lock:
            spent = self.spent()
            if spent + self._reserved + usd > self.budget:
                raise BudgetExceeded(
                    f"spent ${spent:.4f} + in flight ${self._reserved:.4f} + this ${usd:.4f}"
                    f" > cap ${self.budget:.2f}. Raise BUDGET_USD deliberately to continue.")
            self._reserved += usd

    def _release(self, usd):
        with self._lock:
            self._reserved -= usd

    def _record(self, stage, key, model, usage, usd, status):
        with self._lock:
            with open(self.ledger, "a") as f:
                f.write(json.dumps({"t": time.time(), "stage": stage, "key": key, "model": model,
                                    "status": status, "usage": usage, "cost_usd": usd}) + "\n")

    # ---- cache ----------------------------------------------------------------------
    def _cache_path(self, stage, key):
        return self.cache_dir / stage / f"{key}.json"

    def _cached(self, stage, key):
        path = self._cache_path(stage, key)
        if path.exists():
            result = CallResult(**json.loads(path.read_text())["result"])
            result.cached = True
            return result
        return None

    def _save(self, stage, key, request, raw, result):
        path = self._cache_path(stage, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"request": request, "raw": raw, "result": asdict(result)}))
        tmp.replace(path)   # atomic: a crash never leaves a half-written cache file

    # ---- turning a response into a result --------------------------------------------
    def _process(self, stage, key, request, message, batch):
        raw = message.model_dump(mode="json")
        usage = raw.get("usage") or {}
        usd = cost_usd(request["model"], usage, batch)
        if raw.get("model") != request["model"]:
            self._record(stage, key, raw.get("model"), usage, usd, "model_mismatch")
            raise ModelMismatch(f"asked for {request['model']}, got {raw.get('model')}")
        stop = raw.get("stop_reason") or ""
        text = "".join(b.get("text", "") for b in raw.get("content", []) if b.get("type") == "text")
        if stop == "refusal":
            details = raw.get("stop_details") or {}
            result = CallResult("refusal", "", raw["model"], stop, details.get("category") or "")
        elif stop == "max_tokens":
            result = CallResult("truncated", "", raw["model"], stop)
        elif stop in ("end_turn", "stop_sequence"):
            result = CallResult("ok", text, raw["model"], stop)
        else:   # e.g. schema_enforcement_failed, pause_turn, context window (review round 4, C5)
            result = CallResult(f"stop_{stop or 'unknown'}", "", raw["model"], stop)
        result.usage, result.cost_usd, result.key = usage, usd, key
        self._record(stage, key, raw["model"], usage, usd, result.status)
        self._save(stage, key, request, raw, result)
        return result

    @staticmethod
    def _params(request):
        params = {"model": request["model"], "max_tokens": request["max_tokens"],
                  "messages": [{"role": "user", "content": request["prompt"]}]}
        if request.get("system"):
            params["system"] = request["system"]
        config = {}
        if request.get("effort") and request["model"] not in NO_EFFORT:
            config["effort"] = request["effort"]
        if request.get("schema"):   # structured output: the reply is guaranteed-valid JSON
            config["format"] = {"type": "json_schema", "schema": request["schema"]}
        if config:
            params["output_config"] = config
        if request.get("thinking") is not None:   # "adaptive" or "disabled"; not sent unless asked for
            if request["thinking"] not in THINKING:
                raise ValueError(f"thinking must be one of {THINKING}, got {request['thinking']!r}")
            params["thinking"] = {"type": request["thinking"]}
        return params   # deliberately never includes "fallbacks"

    # ---- one request -----------------------------------------------------------------
    def call(self, stage, item, model, prompt, system=None, max_tokens=16000, effort=None, schema=None,
             sample=0, thinking=None):
        if any((self.cache_dir / "pending_batches").glob(f"{stage}-*.json")):
            raise RuntimeError(f"{stage} has pending batches. Resume in batch mode.")
        request = {"model": model, "prompt": prompt, "system": system, "max_tokens": max_tokens,
                   "effort": effort, "schema": schema, "item": str(item), "sample": sample, "thinking": thinking}
        key = request_key(stage, item, model, prompt, system, max_tokens, effort, schema, sample, thinking)
        hit = self._cached(stage, key)
        if hit:
            return hit
        worst = worst_case_usd(model, prompt, system, max_tokens)
        self._reserve(worst)
        try:
            message = self.api.messages.create(**self._params(request))
            return self._process(stage, key, request, message, batch=False)
        except (BudgetExceeded, ModelMismatch):
            raise
        except Exception as e:   # API errors are not cached, so a re-run retries them
            return CallResult("api_error", key=key, error=safe_error(e))
        finally:
            self._release(worst)

    # ---- Batch API (50% off, single-stage jobs only) -----------------------------------
    def call_batch(self, stage, requests, poll_s=30, max_chunk_usd=None, check_wave=None):
        """requests: list of dicts with item, model, prompt, and optional system, max_tokens,
        effort, schema, sample, thinking. Returns {label: CallResult}, where label is the item (or
        "item#sample" for sample > 0). Labels must be unique (review C4).

        Robustness (review C1/C6):
        - Batches already submitted for this stage are resumed first, by batch id, for
          whichever of their requests are still unrecorded, even if the request list changed.
        - Plan chunks by cache key using estimated input cost and maximum output. A single
          request may exceed the chunk target. Persist the reservation before submission,
          and keep it until the result stream is complete.
        - Every result is recorded before any ModelMismatch is raised.
        """
        out, todo, labels = {}, {}, {}
        for r in requests:
            r = {"system": None, "max_tokens": 16000, "effort": None, "schema": None, "sample": 0,
                 "thinking": None, **r, "item": str(r["item"])}
            label = r["item"] if r["sample"] == 0 else f"{r['item']}#{r['sample']}"
            if label in labels:
                raise ValueError(f"duplicate request label {label!r} in one batch call")
            key = request_key(stage, r["item"], r["model"], r["prompt"], r["system"],
                              r["max_tokens"], r["effort"], r["schema"], r["sample"], r["thinking"])
            labels[label] = key
            hit = self._cached(stage, key)
            if hit:
                out[label] = hit
            else:
                todo[key[:60]] = (key, r, label)
        pending_dir = self.cache_dir / "pending_batches"
        pending_dir.mkdir(exist_ok=True)
        mismatches = []

        for f in pending_dir.glob("*.json"):
            if not json.loads(f.read_text()).get("batch_id"):
                raise RuntimeError(reconcile(f))

        # Resume EVERY batch submitted earlier for this stage, by id. Each pending file stores
        # its own requests (key, params, label), so every paid result gets recorded, even if
        # today's request list is different (review round 5, BF-1/BF-2).
        for f in sorted(pending_dir.glob(f"{stage}-*.json")):
            rec = json.loads(f.read_text())
            if rec.get("stage", stage) != stage:
                continue
            entries = {cid: (e["key"], e["request"], e["label"]) for cid, e in rec["requests"].items()}
            mismatches += self._collect(stage, rec["batch_id"], entries, out, labels, poll_s)
            f.unlink(missing_ok=True)
        if check_wave and not mismatches:
            check_wave(out)
        # Return resumed errors to the stage retry loop so its retry limit still applies.
        todo = {cid: v for cid, v in todo.items() if v[2] not in out}

        # Submit the rest in deterministic, budget-sized chunks.
        cap = max_chunk_usd if max_chunk_usd is not None else max(0.01, min(10.0, self.budget / 4))
        chunk, chunk_usd, chunks = [], 0.0, []
        for cid, (key, r, label) in sorted(todo.items()):
            w = worst_case_usd(r["model"], r["prompt"], r["system"], r["max_tokens"], batch=True)
            if chunk and (chunk_usd + w > cap or len(chunk) >= 10_000):
                chunks.append((chunk, chunk_usd))
                chunk, chunk_usd = [], 0.0
            chunk.append(cid)
            chunk_usd += w
        if chunk:
            chunks.append((chunk, chunk_usd))
        # Submit as many chunks as the budget allows at once (they run in parallel), collect
        # them, then submit the rest: actual spend is usually far below the worst case.
        first_wave = True
        while chunks and not mismatches:     # stop spending once a model mismatch is seen (BF-9)
            submitted = []
            # The first wave is a single chunk (a canary): a mismatch or a systematic error
            # shows up before the rest of the stage is paid for.
            for ids, worst in (chunks[:1] if first_wave else chunks):
                try:
                    self._reserve(worst)
                except BudgetExceeded:
                    break
                try:
                    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
                    from anthropic.types.messages.batch_create_params import Request
                    payload = [Request(custom_id=cid,
                                       params=MessageCreateParamsNonStreaming(**self._params(todo[cid][1])))
                               for cid in ids]
                    pending = pending_dir / f"{stage}-{uuid.uuid4().hex}.json"
                    intent = {
                        "stage": stage, "batch_id": None, "worst_usd": worst,
                        "started_utc": datetime.now(timezone.utc).isoformat(), "request_count": len(ids),
                        "requests": {cid: {"key": todo[cid][0], "request": todo[cid][1], "label": todo[cid][2]}
                                     for cid in ids}}
                    write_json(pending, intent)
                    batch = self._create_once_accepted(payload, pending, poll_s)
                    intent["batch_id"] = batch.id
                    try:
                        write_json(pending, intent)
                    except OSError as exc:
                        raise RuntimeError(f"Batch accepted as {batch.id}. Check {pending.name} before "
                                           "resuming. Do not resubmit.") from exc
                finally:
                    self._release(worst)    # the pending file now carries the reservation
                submitted.append((batch.id, pending, {cid: todo[cid] for cid in ids}))
            if not submitted:               # not even one chunk fits: a real budget stop
                self._reserve(chunks[0][1])
            for batch_id, pending, entries in submitted:
                mismatches += self._collect(stage, batch_id, entries, out, labels, poll_s)
                pending.unlink(missing_ok=True)
            if check_wave and not mismatches:
                check_wave(out)
            chunks = chunks[len(submitted):]
            first_wave = False
        if mismatches:
            raise ModelMismatch("; ".join(mismatches[:5]))
        return out

    def _create_once_accepted(self, payload, pending, poll_s, tries=60):
        """Only retry a connection that never opened or a definite rate rejection."""
        for attempt in range(tries):
            try:
                return self.batch_api.messages.batches.create(requests=payload)
            except Exception as exc:
                code = getattr(exc, "status_code", None)
                # A 529 signals overload but does not establish non-acceptance.
                # A negative listing is not proof either (timing/visibility).
                refused = isinstance(code, int) and 400 <= code < 500 and code != 408
                headers = getattr(getattr(exc, "response", None), "headers", {})
                may_retry = headers.get("x-should-retry") != "false"
                unsent = isinstance(exc.__cause__, (httpx2.ConnectError, httpx2.ConnectTimeout))
                if may_retry and (unsent or code == 429) and attempt + 1 < tries:
                    retry_after = headers.get("retry-after", "")
                    delay = int(retry_after) if retry_after.isdecimal() else 0
                    time.sleep(max(poll_s, delay))
                    continue
                if refused or unsent:
                    pending.unlink()
                    raise RuntimeError(f"Batch not accepted ({code}): {safe_error(exc)}") from None
                request_id = getattr(exc, "request_id", None)
                raise RuntimeError(f"{reconcile(pending)} HTTP {code}, request ID {request_id}. "
                                   f"{safe_error(exc)}") from None

    @staticmethod
    def _transient(e):
        if isinstance(e, httpx2.TransportError):
            return True
        status, name = getattr(e, "status_code", None), type(e).__name__
        return ("Connection" in name or "Timeout" in name or status == 429
                or (isinstance(status, int) and status >= 500))

    def _patient(self, fn, poll_s, tries=60):
        """A main run waits on batches for hours. The SDK's own retries last ~15 s, so a longer
        network drop would crash the run (safe to resume, but it would sit idle until someone
        re-ran it). Retry transient errors for up to tries x poll_s (30 min at 30 s); anything
        else (auth, bad request) is raised at once."""
        for attempt in range(tries):
            try:
                return fn()
            except Exception as e:
                if not self._transient(e) or attempt == tries - 1:
                    raise
                time.sleep(poll_s)

    def _collect(self, stage, batch_id, entries, out, labels, poll_s):
        """Wait for a batch, then record EVERY paid result before reporting any mismatch.
        entries: {custom_id: (key, request, label)} for that batch. Results are returned in
        `out` only for labels the caller asked for this time."""
        batches = self.api.messages.batches
        while self._patient(lambda: batches.retrieve(batch_id).processing_status, poll_s) != "ended":
            time.sleep(poll_s)
        # Read every result first (re-read whole on a blip), then record them.
        results = self._patient(lambda: list(batches.results(batch_id)), poll_s)
        ids = [res.custom_id for res in results]
        if len(ids) != len(entries) or set(ids) != set(entries):
            raise RuntimeError(f"Batch {batch_id}: missing, duplicate or unknown result IDs. "
                               "Reservation retained for reconciliation.")
        mismatches = []
        for res in results:
            key, r, label = entries[res.custom_id]
            hit = self._cached(stage, key)
            if hit:                          # recorded already (an earlier, partial collection)
                result = hit
            elif res.result.type == "succeeded":
                try:
                    result = self._process(stage, key, r, res.result.message, batch=True)
                except ModelMismatch as e:
                    mismatches.append(str(e))
                    result = CallResult("model_mismatch", key=key, error=str(e))
            else:   # errored / canceled / expired: not cached, so a re-run retries
                err = getattr(res.result, "error", None)
                reason = res.result.type + (f"/{safe_error(err)}" if err else "")
                status = "canceled" if res.result.type == "canceled" else "api_error"
                result = CallResult(status, key=key, error=reason)
            if labels.get(label) == key:
                out[label] = result
        return mismatches
