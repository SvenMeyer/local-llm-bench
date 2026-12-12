#!/usr/bin/env python3
"""Reasoning probe (2026-12-05, Looped Qwen4 A/B): 10 exact-answer math / code-reading problems, thinking at the server default,
one sample each, answers checked against Python-computed values. Measures correct, completion tokens and wall time per problem.
Usage: LABEL=base python3 -I qwen4-reason-probe.py   (server on :8099)"""
import json, os, re, time, urllib.request
LABEL = os.environ.get("LABEL", "x"); MAXT = int(os.environ.get("MAX_TOKENS", "24000")); SEED = int(os.environ.get("SEED", "1"))
OUT = f"/home/sum/Downloads/AI-Runtime/qwen4-reason-probe-{LABEL}.jsonl"
CODE = '''x = []
for i in range(6):
    x.append(lambda i=i: i*i if i % 2 else -i)
r = 0
for f in x[::-1]:
    r = r*2 + f()
print(r)'''
P = [
 (1, 4001, "How many integers n with 1 <= n <= 10000 are divisible by 3 or by 5, but not by 7?"),
 (2, 954, "Find the remainder when 3^2026 + 5^2026 is divided by 1000."),
 (3, 8502, "A lattice path goes from (0,0) to (8,8) using unit steps right (1,0) or up (0,1). How many such paths never visit a point (x,y) with y > x + 2?"),
 (4, 38, "Find the sum of all positive integers n for which n^2 - 19n + 99 is a perfect square."),
 (5, 174195, "How many strings of 7 decimal digits (leading zeros allowed) have digit sum exactly 20?"),
 (6, 8120, "What is the smallest positive integer n such that n! ends in at least 2026 zeros (in base 10)?"),
 (7, 68, "In how many ways can 10 identical balls be placed into 4 distinct boxes so that no box contains more than 4 balls?"),
 (8, 756, "How many ordered pairs (a,b) of integers with 1 <= a <= 100 and 1 <= b <= 100 satisfy gcd(a,b) = 1 and 7 divides a + b?"),
 (9, 115, "What is the sum of the decimal digits of 2^100?"),
 (10, 802, "What does this Python 3 program print? Work it out by hand.\n\n" + CODE),
]
SUFFIX = "\n\nGive the final answer as a single integer in the form \\boxed{N}."
done = set()
if os.path.exists(OUT):
    done = {json.loads(l)["id"] for l in open(OUT)}
for pid, ans, q in P:
    if pid in done: continue
    body = json.dumps({"model": "x", "messages": [{"role": "user", "content": q + SUFFIX}], "max_tokens": MAXT, "seed": SEED}).encode()
    t0 = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8099/v1/chat/completions", body, {"Content-Type": "application/json"}), timeout=3600) as r:
            d = json.load(r)
        msg = d["choices"][0]["message"]; content = msg.get("content") or ""; reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
        ct = d.get("usage", {}).get("completion_tokens"); fin = d["choices"][0].get("finish_reason")
    except Exception as e:
        content, reasoning, ct, fin = "", "", None, f"error: {e}"
    dt = time.time() - t0
    m = re.findall(r"\\boxed\{\s*([-\d,\s]+?)\s*\}", content)
    got = int(m[-1].replace(",", "").replace(" ", "")) if m else None
    rec = dict(id=pid, label=LABEL, ok=(got == ans), got=got, want=ans, tokens=ct, secs=round(dt, 1), tps=round(ct / dt, 1) if ct else None,
               finish=fin, reasoning_chars=len(reasoning), content_tail=content[-200:])
    open(OUT, "a").write(json.dumps(rec) + "\n")
    print(f"[{LABEL}] p{pid:<2} {'OK  ' if rec['ok'] else 'FAIL'} got={got} want={ans} tokens={ct} {dt:6.1f}s {rec['tps']} t/s finish={fin}", flush=True)
rows = [json.loads(l) for l in open(OUT)]
print(f"[{LABEL}] TOTAL {sum(r['ok'] for r in rows)}/{len(rows)} correct, {sum(r['tokens'] or 0 for r in rows)} tokens, {sum(r['secs'] for r in rows)/60:.1f} min")
