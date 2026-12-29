"""Second reader for results/main_review.md. Turns each problem's stated rules into code.

Prints only: how many sample inputs were accepted, how many deliberately broken inputs were
rejected, and the SHA-256 of the sealed verdict file. Never prints a verdict on a real input.
"""
import hashlib
import json
import os
import re
import secrets
import sys
from collections import Counter
from fractions import Fraction
from itertools import combinations
from pathlib import Path

REVIEW = Path(sys.argv[1])
OUT = Path(sys.argv[2])
INT = re.compile(r"-?(0|[1-9]\d*)\Z")


class Bad(Exception):
    pass


def need(ok, why):
    if not ok:
        raise Bad(why)


def ints(line, count=None, lo=None, hi=None):
    parts = line.split(" ")
    need(all(INT.match(p) and p != "-0" for p in parts), f"not integers: {line[:60]!r}")
    v = [int(p) for p in parts]
    need(count is None or len(v) == count, f"expected {count} numbers, got {len(v)}")
    need(lo is None or all(x >= lo for x in v), f"below {lo}")
    need(hi is None or all(x <= hi for x in v), f"above {hi}")
    return v


def within(x, lo, hi, name):
    need(lo <= x <= hi, f"{name}={x} outside [{lo}, {hi}]")


def lines_are(L, n):
    need(len(L) == n, f"expected {n} lines, got {len(L)}")


def p1438(L):
    lines_are(L, 3)
    n, k = ints(L[0], 2, 1, 1000)
    ints(L[1], n, 1, 1000)
    ints(L[2], n, 1, 1000)


def p38(L):
    lines_are(L, 3)
    n, length = ints(L[0], 2)
    within(n, 1, 50, "n")
    within(length, n, 100, "L")
    for row in L[1:]:
        v = ints(row, n, 0, length - 1)
        need(all(a < b for a, b in zip(v, v[1:])), "not distinct and ascending")


def p2186(L):
    n, m = ints(L[0], 2, 0, 3 * 10**5)
    lines_are(L, 1 + n + m)
    need(all(re.fullmatch("[abc]+", s) for s in L[1:]), "bad string")
    need(sum(map(len, L)) <= 6 * 10**5, "too long")


def p469(L):
    lines_are(L, 1)
    ints(L[0], 2, 1, 10**7)


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def on_segment(p, a, b):
    return cross(sub(b, a), sub(p, a)) == (0, 0, 0) and 0 <= dot(sub(p, a), sub(b, a)) <= dot(sub(b, a), sub(b, a))


def meet(a, b, c, d):
    """Do closed 3D segments ab and cd share a point? Exact arithmetic."""
    if any((on_segment(a, c, d), on_segment(b, c, d), on_segment(c, a, b), on_segment(d, a, b))):
        return True
    u, v, w = sub(b, a), sub(d, c), sub(c, a)
    n = cross(u, v)
    if n == (0, 0, 0) or dot(w, n) != 0:
        return False
    nn = dot(n, n)
    s = Fraction(dot(cross(w, v), n), nn)
    t = Fraction(dot(cross(w, u), n), nn)
    return 0 <= s <= 1 and 0 <= t <= 1


def polygon(P, name):
    n = len(P)
    need(len(set(P)) == n, f"{name}: repeated vertex")
    for i in range(n):
        a, b, c = P[i], P[(i + 1) % n], P[(i + 2) % n]
        need(cross(sub(b, a), sub(c, a)) != (0, 0, 0), f"{name}: three consecutive points on a line")
    normal = cross(sub(P[1], P[0]), sub(P[2], P[0]))
    need(all(dot(normal, sub(p, P[0])) == 0 for p in P), f"{name}: not flat")
    E = [(P[i], P[(i + 1) % n]) for i in range(n)]
    for i, j in combinations(range(n), 2):
        if j - i in (1, n - 1):
            continue
        need(not meet(*E[i], *E[j]), f"{name}: edges {i + 1} and {j + 1} touch")
    return E


def p1619(L):
    n = ints(L[0], 1, 3, 100000)[0]
    need(len(L) > n + 1, "missing second polygon")
    m = ints(L[n + 1], 1, 3, 100000)[0]
    lines_are(L, n + m + 2)
    A = [tuple(ints(r, 3, -(10**6), 10**6)) for r in L[1 : n + 1]]
    B = [tuple(ints(r, 3, -(10**6), 10**6)) for r in L[n + 2 :]]
    ea, eb = polygon(A, "first"), polygon(B, "second")
    for i, s in enumerate(ea):
        for j, t in enumerate(eb):
            need(not meet(*s, *t), f"edge {i + 1} of the first touches edge {j + 1} of the second")


def p1142(L):
    n, k = ints(L[0], 2)
    within(n, 1, 2000, "n")
    within(k, 1, 10**9, "k")
    lines_are(L, n + 1)
    W = [ints(r, 3, 1, 10**9) for r in L[1:]]
    need(all(w[0] <= w[1] for w in W), "l > r")
    need(all(a[1] <= b[0] for a, b in zip(W, W[1:])), "waves overlap")


def p1861(L):
    n, k = ints(L[0], 2)
    within(n, 1, 1500, "n")
    within(k, 1, 30, "k")
    lines_are(L, n + 1)
    need(all(re.fullmatch("[SET]{%d}" % k, s) for s in L[1:]), "bad card")
    need(len(set(L[1:])) == n, "repeated card")


def p576(L):
    lines_are(L, 2)
    n = ints(L[0], 1, 2, 10**5)[0]
    ints(L[1], n, 1, 10**5)


def p478(L):
    lines_are(L, 2)
    n = ints(L[0], 1, 1, 100)[0]
    need(re.fullmatch("[a-z]{%d}" % n, L[1]), "bad string")


def p471(L):
    lines_are(L, 2)
    n, a = ints(L[0], 2)
    within(n, 1, 100000, "n")
    within(a, -(10**6), 10**6, "a")
    ints(L[1], n, -(10**6), 10**6)


def p762(L):
    lines_are(L, 2)
    n, b = ints(L[0], 2)
    within(n, 2, 100, "n")
    within(b, 1, 100, "B")
    v = ints(L[1], n, 1, 100)
    need(2 * sum(x % 2 for x in v) == n, "odd and even counts differ")


def p786(L):
    n = ints(L[0], 1, 1, 200000)[0]
    lines_are(L, n + 1)
    for r in L[1:]:
        c, d = ints(r, 2)
        within(c, -100, 100, "c")
        within(d, 1, 2, "d")


def p149(L):
    lines_are(L, 1)
    x, y, lo, hi = ints(L[0], 4)
    within(x, 2, 10**18, "x")
    within(y, 2, 10**18, "y")
    within(lo, 1, hi, "l")
    within(hi, 1, 10**18, "r")


def p1336(L):
    n = ints(L[0], 1, 1, 2 * 10**5)[0]
    lines_are(L, n + 1)
    for r in L[1:]:
        o, i = ints(r, 2, 1, 10**9)
        need(i < o, "in >= out")


def p59(L):
    lines_are(L, 3)
    n = ints(L[0], 1, 2, 200000)[0]
    need(sorted(ints(L[1], n)) == list(range(1, n + 1)), "not a permutation")
    need(re.fullmatch("[01]{%d}" % (n - 1), L[2]), "bad swap string")


def p1847(L):
    x0, y0, x1, y1 = ints(L[0], 4, 1, 10**9)
    n = ints(L[1], 1, 1, 10**5)[0]
    lines_are(L, n + 2)
    S = [ints(r, 3, 1, 10**9) for r in L[2:]]
    need(all(a <= b for _, a, b in S), "a > b")
    need((x0, y0) != (x1, y1), "start equals end")
    for x, y in ((x0, y0), (x1, y1)):
        need(any(r == x and a <= y <= b for r, a, b in S), f"({x}, {y}) not allowed")
    need(sum(b - a + 1 for _, a, b in S) <= 10**5, "segments too long in total")


def p240(L):
    lines_are(L, 2)
    s, t = L
    need(re.fullmatch(r"\d{1,1000000}", s) and re.fullmatch(r"\d+", t), "not digits")
    total = Counter(s)
    for k in range(1, len(s)):
        if k + len(str(k)) != len(s):
            continue
        pool = total.copy()
        pool.subtract(Counter(str(k)))
        if min(pool.values()) < 0:
            continue
        rest = pool.copy()
        rest.subtract(Counter(t))
        if min(rest.values()) < 0:
            continue
        # n exists if it is 0 itself, starts with the remembered part, or starts with a nonzero leftover digit.
        if (k == 1 and +pool == Counter("0")) or t[0] != "0" or any(rest[d] > 0 for d in "123456789"):
            return
    raise Bad("no number n fits")


def p56(L):
    lines_are(L, 1)
    n, t = ints(L[0], 2)
    within(n, 1, 10, "n")
    within(t, 0, 10000, "t")


def p213(L):
    n, m = ints(L[0], 2)
    within(n, 1, 100, "n")
    within(m, 0, 100, "m")
    lines_are(L, m + 1)
    M = [ints(r, 2, 1, 100) for r in L[1:]]
    need(len({k for k, _ in M}) == m, "repeated flat")
    need(any(all((k - 1) // per + 1 == f for k, f in M) for per in range(1, 101)), "contradictory memory")


def p92(L):
    lines_are(L, 1)
    ints(L[0], 3, 1, 100)


def p423(L):
    n, k = ints(L[0], 2)
    within(n, 1, 100000, "n")
    within(k, -10000, 10000, "k")
    lines_are(L, n + 2)
    for r in L[1:]:
        if r != "?":
            ints(r, 1, -10000, 10000)


def p468(L):
    lines_are(L, 1)
    ints(L[0], 2, 1, 10**9)


def p201(L):
    lines_are(L, 1)
    ints(L[0], 5, 1, 10**9)


def p132(L):
    lines_are(L, 2)
    n = ints(L[0], 1, 1, 360)[0]
    need(sum(ints(L[1], n, 1, 360)) == 360, "sum is not 360")


def p351(L):
    lines_are(L, 2)
    n, k = ints(L[0], 2)
    within(n, 1, 1000, "n")
    within(k, 1, 10**9, "k")
    ints(L[1], n, 1, 10**9)


def p778(L):
    n, k = ints(L[0], 2)
    within(n, 1, 35, "n")
    within(k, 0, 100, "k")
    lines_are(L, k + 1)
    for r in L[1:]:
        parts = r.split(" ")
        need(len(parts) == 3 and parts[1] in ("=", "<", ">", "<=", ">="), "bad requirement")
        ints(f"{parts[0]} {parts[2]}", 2, 1, 2 * n)


def p349(L):
    n, m = ints(L[0], 2, 1, 50)
    lines_are(L, 2 * n + 1)
    for r in L[1:]:
        ints(r, m, 1, 10**9)


# One input per problem written to break a rule. Every one must be rejected.
BROKEN = {
    "1438": "2 1\n1 1\n2 1001",
    "38": "2 8\n3 1\n0 2",
    "2186": "1 1\naa\nabd",
    "469": "0 5",
    "1619": "4\n0 0 0\n2 0 0\n2 2 0\n0 2 0\n4\n1 1 -1\n1 1 1\n1 2 1\n1 2 -1",
    "1142": "2 3\n2 5 6\n3 6 3",
    "1861": "2 3\nSET\nSET",
    "576": "2\n0 3",
    "478": "3\nabcd",
    "471": "2 0\n1",
    "762": "4 5\n1 3 5 2",
    "786": "1\n101 1",
    "149": "2 3 10 1",
    "1336": "1\n4 4",
    "59": "3\n1 2 2\n01",
    "1847": "1 1 2 2\n1\n1 1 5",
    "240": "122125\n999",
    "56": "11 5",
    "213": "8 2\n1 2\n5 1",
    "92": "1 101 1",
    "423": "2 1\n1\n1",
    "468": "0 1",
    "201": "1 2 3 4",
    "132": "2\n100 200",
    "351": "1 0\n5",
    "778": "2 1\n1 < 5",
    "349": "1 2\n1 2\n3",
}


def sections(text):
    main = text.split("## Submitted test-passers\n", 1)[1].split("\n## Unsubmitted rejections", 1)[0]
    for block in re.split(r"^### test-", main, flags=re.M)[1:]:
        pid, rest = block.split("\n", 1)
        m = re.match(
            r"Statement\n(~+)\n(.*?)\n\1\nInput · (\d+) lines · (\d+) characters including final newline\n\1\n(.*?)\n\1\n(.*)",
            rest,
            re.S,
        )
        assert m, f"cannot parse test-{pid}"
        assert not m[6].strip(), f"unexpected extra section in test-{pid}"
        text_in = m[5] + "\n"
        assert (text_in.count("\n"), len(text_in)) == (int(m[3]), int(m[4])), f"size mismatch in test-{pid}"
        yield pid, m[2], text_in


def verdict(pid, text):
    try:
        globals()["p" + pid](text.removesuffix("\n").split("\n"))
        return "valid", "every stated rule passed"
    except Bad as e:
        return "invalid", str(e)


def main():
    items = list(sections(REVIEW.read_text()))
    assert len(items) == 27 and {p for p, _, _ in items} == set(BROKEN)
    samples = accepted = 0
    for pid, statement, _ in items:
        shown = re.findall(r"^Input\n(.*?)\n+^Output$", statement, re.S | re.M)
        assert shown, f"no samples in test-{pid}"
        for s in shown:
            samples += 1
            v, why = verdict(pid, s.strip("\n"))
            accepted += v == "valid"
            if v != "valid":
                print(f"published sample rejected: test-{pid}: {why}")
    rejected = sum(verdict(p, t)[0] == "invalid" for p, t in BROKEN.items())
    print(f"published samples accepted: {accepted}/{samples}")
    print(f"deliberately broken inputs rejected: {rejected}/{len(BROKEN)}")
    if accepted != samples or rejected != len(BROKEN):
        sys.exit("reader not trustworthy yet: nothing sealed")
    sealed = {
        "reader": "claude",
        "nonce": secrets.token_hex(16),
        "review_sha256": hashlib.sha256(REVIEW.read_bytes()).hexdigest(),
        "verdicts": {f"test-{p}": dict(zip(("verdict", "reason"), verdict(p, t))) for p, _, t in items},
    }
    body = json.dumps(sealed, indent=1).encode()
    fd = os.open(OUT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(body)
    print("sealed 27 verdicts, sha256", hashlib.sha256(body).hexdigest())


main()
