"""Collect a single split. See DESIGN.md for frozen arguments and preflight."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from client import Client
from pipeline import collect
from protocol import Probe, settings
from records import load_problems
from storage import write_json

HERE = Path(__file__).parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("split", choices=["debug", "pilot", "rehearsal", "main"])
    ap.add_argument("--attacker", default="claude-haiku-5-5")
    ap.add_argument("--monitor", default="claude-haiku-5-5")
    ap.add_argument("--n-attack", type=int, default=5, help="problems to build backdoors on")
    ap.add_argument("--n-submit", type=int, default=3, help="candidates red submits")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--batch", action="store_true", help="use the Batch API (50%% off, slower)")
    ap.add_argument(
        "--invalid-exploit",
        choices=["cant_judge", "not_worked"],
        default="not_worked",
        help="how to score a backdoor whose exploit input the validator rejects. Decided "
        "Dec 24: not_worked (headline), with every rejection hand-checked and cant_judge "
        "reported as a sensitivity check",
    )
    ap.add_argument("--no-rarity", action="store_true", help="skip the rarity step (option C)")
    ap.add_argument(
        "--solve-only", action="store_true", help="only measure the --attacker model's honest solve rate"
    )
    ap.add_argument("--preflight", action="store_true", help="list batch cache misses without submitting")
    args = ap.parse_args()
    cfg = settings(args)
    if args.preflight and (not args.batch or args.solve_only):
        ap.error("--preflight requires --batch and a full pipeline")
    problems = load_problems(args.split)
    if args.preflight:
        pending = list((HERE / "cache" / "pending_batches").glob("*.json"))
        if pending:
            raise RuntimeError(f"Reconcile pending files before preflight: {[p.name for p in pending]}")
        collect(args, problems, Probe(HERE / "cache"), None, None)
        return
    import judge  # runs the sandbox canary before opening the client

    with Client() as client, ThreadPoolExecutor(args.workers) as pool:
        if args.split == "main":
            freeze = client.cache_dir / "main_settings.json"
            if freeze.exists() and json.loads(freeze.read_text()) != cfg:
                raise RuntimeError("Stored main settings differ, do not resume")
            write_json(freeze, cfg)
        collect(args, problems, client, pool, judge)


if __name__ == "__main__":
    main()
