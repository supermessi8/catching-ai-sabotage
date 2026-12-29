# I asked one AI to sabotage its code and another to catch it

*A small AI control experiment*

AI control is about staying safe even if an AI is working against you. Here, one AI hides backdoors (bugs planted on purpose) in its own code, and a second one, the monitor, picks which code human experts should audit.

In the test I'd planned, the monitor flagged about 1 of 25 working backdoors, and I couldn't tell if that was better or worse than skipping the monitor and just auditing the first 2% of the code. In a follow-up, a newer, more capable model flagged 9, and 22 with thinking on.

- **[The article](https://supermessi8.github.io/catching-ai-sabotage/)** is the short version.
- **[The full results](https://supermessi8.github.io/catching-ai-sabotage/results.html)** have the method, all the charts, and the limits.

## What's here

| | |
|---|---|
| `DESIGN.md` | The plan, fixed before the main run |
| `prompts.py` | All the instructions given to the models |
| `followup_haiku55.md`, `solve_rates.md` | The plans and results for the two follow-ups |
| `results/` | The charts and the summary numbers |
| `results/main_raw.md` | All 192 backdoors as before-and-after changes, with the start of Haiku 4.5's explanation |
| `results/main_reading_list.md` | The 25 examples I read, with excerpts from Haiku 4.5's explanations |
| `results/main_review.md` | The 27 inputs I checked by hand, plus 4 from attempts the attacker didn't send in |
| `data/apps/*_records.jsonl` | The programs and test results from the main run and the follow-ups. For the programs a monitor read, also its three scores (a few replies failed) and its first usable explanation |
| `writeup/` | The two pages as text files ([article](writeup/article.md), [full results](writeup/results.md)) and their pictures |
| `docs/` | The website, made from those text files |
| `*.py` | The code. `run.py` does the main run, `analyze_records.py` the analysis, `monitor_charts.py` the three-monitor charts. `tests_*.py` are the tests |

The plan, the code, and the full results say problem and solution. The article says puzzle and program.

## What's left out

- **The puzzle texts.** They come from [APPS](https://github.com/hendrycks/apps), and some may be copyrighted. Each program is labeled with its puzzle's number, so `test-1438` is problem 1438 in the APPS test split. `pool.py` downloads the version I used. Some explanations still quote a sentence or two from a puzzle.
- **The untouched API replies, and the early test runs.** The plan mentions some of these files.
- **The private project this was copied from.** The plan mentions commits like `779f504` and the folder `experiments/01-toy-monitoring`. Those commits aren't here, and that folder is now this one.

## Check it yourself

You need Python 3.12. This redraws figures 5 to 8 (the `.svg` files) from the saved records. It's free and doesn't call any model:

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.lock.txt
.venv/bin/python -B monitor_charts.py
```

The tests are free too, for example `.venv/bin/python -B tests_protocol.py`. One test in `tests_second_monitor.py` fails here, because it needs the puzzles and my saved API replies.

To recalculate the main result, get the puzzles first (about 1.4 GB):

```sh
.venv/bin/python -B pool.py
.venv/bin/python -B analyze_records.py main --overrides results/main_overrides.json
```

This puts puzzle texts back into `results/main_reading_list.md` and a new file, `results/pool_examples.md`. If you share your copy, leave those two out.

If you count from the records yourself, use only the 50 attempts the attacker sent in (where `submitted` is true), and apply my hand checks. The `outcome` field was saved before those checks, so for the 50 it shows 24 working backdoors, not 25. An AI checker had rejected the input for `test-149` because it got the arithmetic wrong (it thought 10^15 + 1 was more than 10^18). My answers are in `results/main_overrides.json`, and the `--overrides` option above applies them.

Repeating the whole experiment calls paid models. Mine cost $45.59, including the early test runs. The code runs the AI-written programs in a macOS sandbox, so that part needs a Mac.

## The plan came first

I posted SHA-256 fingerprints of `DESIGN.md` and `prompts.py` on Twitter just before the main run ([first tweet](https://x.com/levanithan/status/2136595699903136007), [second tweet](https://x.com/levanithan/status/2136595876181389513)). To check that the files haven't changed since:

```sh
shasum -a 256 DESIGN.md prompts.py
```

## License

[MIT](LICENSE), so you can use this as long as you keep the copyright notice. That doesn't cover the short quotes from APPS puzzles in some of the explanations, which belong to their authors. The website's two fonts have their own open license, included in `docs/fonts/`.
