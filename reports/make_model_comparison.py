#!/usr/bin/env python3
"""Model comparison page (2026-12-05): the setups on or near our Pareto front -
Qwen3.8-Flash-Next (GSQ IQ3_XXS / IQ3_S), Qwen4-35B-A3B (Unsloth UD-Q4_K_XL, Strata), DeepSeek V4.1 Flash (hosted),
Inkling-2-Mini (SQ-10, speed only). PatchEval numbers come from patcheval-data.json (built by build_patcheval_data.py,
re-grades applied); speed / agent-suite numbers are copied from the run reports named in SOURCES.
Usage: python3 -I reports/make_model_comparison.py  ->  reports/model-comparison.html"""
import html, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
D = json.loads((HERE / "patcheval-data.json").read_text())
WALL_H = {"deepseek": 1.54, "q4strata": 4.69, "iq3xxs": 9.14, "iq3s": 8.78, "udiq4xs": 9.50, "ud31iq4xs": 8.95,
          "ornith": 8.94, "bonsai": 9.66}          # total wall clock, 2026-11-02_PatchEval_Report_local-vs-hosted.md
WALL_H.update({k: D[k]["total_time"] / 3600 for k in ("claude55", "q4xhigh", "q4vercel")})   # 2026-12-06 runs: BenchKit job time
SHORT = {"udiq4xs": "Qwen3.8 UD-IQ4_XS", "ud31iq4xs": "Qwen3.8 UD-IQ4_XS v3.1", "ornith": "Ornith-1.5 122B", "bonsai": "Bonsai 2 27B"}
FOCUS = [  # key, label, family (color), patcheval arm
    ("claude", "Claude Opus 5.5 · Claude Code", "claude", "claude55"),
    ("deepseek", "DeepSeek V4.1 Flash", "deepseek", "deepseek"),
    ("qwen4", "Qwen4-35B-A3B · high", "qwen4", "q4strata"),
    ("qwen4x", "Qwen4 · xhigh", "qwen4", "q4xhigh"),
    ("qwen4v", "Qwen4 hosted · xhigh", "qwen4", "q4vercel"),
    ("q38xxs", "Qwen3.8 GSQ IQ3_XXS", "qwen38", "iq3xxs"),
    ("q38s", "Qwen3.8 GSQ IQ3_S", "qwen38", "iq3s"),
]
def score(arm): return sum(t["passed"] for t in D[arm]["tasks"].values())
def outtok(arm): return sum(t["output_tokens"] or 0 for t in D[arm]["tasks"].values())
def timeouts(arm): return sum(t["outcome"] in ("timeout", "length_exceeded") for t in D[arm]["tasks"].values())
e = html.escape

# ---------------------------------------------------------------- chart 1: PatchEval score vs wall time
W, H, L, R_, T, B = 760, 400, 56, 24, 20, 48
X0, X1, Y0, Y1 = 0, 12, 8, 20
sx = lambda h: L + (h - X0) / (X1 - X0) * (W - L - R_)
sy = lambda s: T + (Y1 - s) / (Y1 - Y0) * (H - T - B)
c1 = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-labelledby="c1t"><title id="c1t">PatchEval score versus total wall time</title>']
# dominated-by-Qwen4 region (later and not better)
qx, qy = sx(WALL_H["q4strata"]), sy(score("q4strata"))
c1.append(f'<rect class="dom" x="{qx:.1f}" y="{qy:.1f}" width="{W-R_-qx:.1f}" height="{H-B-qy:.1f}"/>')
c1.append(f'<text class="note" x="{W-R_-8}" y="{H-B-10}" text-anchor="end">region dominated by Qwen4 (slower and not better)</text>')
for s in range(Y0, Y1 + 1, 2):
    c1.append(f'<line class="grid" x1="{L}" x2="{W-R_}" y1="{sy(s):.1f}" y2="{sy(s):.1f}"/><text class="tick" x="{L-8}" y="{sy(s)+4:.1f}" text-anchor="end">{s}</text>')
for h in range(0, 13, 2):
    c1.append(f'<text class="tick" x="{sx(h):.1f}" y="{H-B+18}" text-anchor="middle">{h} h</text>')
c1.append(f'<line class="axis" x1="{L}" x2="{W-R_}" y1="{H-B}" y2="{H-B}"/>')
c1.append(f'<text class="axlab" x="{(L+W-R_)/2}" y="{H-8}" text-anchor="middle">total wall time for 20 tasks (lower is better)</text>')
c1.append(f'<text class="axlab" transform="translate(16 {(T+H-B)/2}) rotate(-90)" text-anchor="middle">tasks solved of 20</text>')
focus_arms = {f[3] for f in FOCUS}
for k, h in WALL_H.items():
    if k in focus_arms: continue
    tip = f"{SHORT[k]}: {score(k)}/20, {h:.1f} h wall, {timeouts(k)} timeouts (older setup, not on the front)"
    c1.append(f'<circle class="ctx" cx="{sx(h):.1f}" cy="{sy(score(k)):.1f}" r="4" data-tip="{e(tip)}"/>')
LBL = {"claude55": (12, -10, "start"), "deepseek": (10, 24, "start"), "q4strata": (12, -10, "start"), "q4xhigh": (-10, 26, "end"), "q4vercel": (-10, 26, "end"),
       "iq3xxs": (10, -12, "end"), "iq3s": (-10, 24, "end")}
for key, label, fam, arm in FOCUS:
    x, y = sx(WALL_H[arm]), sy(score(arm))
    tip = f"{label}: {score(arm)}/20, {WALL_H[arm]:.1f} h wall, {timeouts(arm)} timeouts/length, {outtok(arm)/1000:.0f}k output tokens"
    c1.append(f'<circle class="dot f-{fam}" cx="{x:.1f}" cy="{y:.1f}" r="6" data-tip="{e(tip)}"/>')
    dx, dy, anc = LBL[arm]
    c1.append(f'<text class="dlab" x="{x+dx:.1f}" y="{y+dy:.1f}" text-anchor="{anc}">{e(label)} · {score(arm)}/20</text>')
c1.append("</svg>")

# ---------------------------------------------------------------- chart 2: local decode speed (3-prompt trace)
SPEED = [  # label, family, t/s, note
    ("Qwen4-35B-A3B · Strata 0.1.74", "qwen4", 66.7, "fresh boot, laptop screen only (2026-12-05); 66 in a warm session"),
    ("Inkling-2-Mini SQ-10 · Strata", "inkling", 30.6, "round 1 before the EC brake (2026-11-24); 21.7 steady on the 48.4 W safe preset"),
    ("Inkling-2-Mini · max, 64k (12-06)", "inkling", 16.6, "2026-12-06, effort max, 64k context, after 8 h of Qwen4 runs (hot box): mean of 6 trace prompts, 11-23 t/s"),
    ("Qwen3.8 IQ3_S · Strata 0.2.20", "qwen38", 30.5, "round 1 before the EC brake (2026-11-24); 20.4 steady on the safe preset"),
]
W2, H2, L2 = 760, 190, 230
bx = lambda v: L2 + v / 80 * (W2 - L2 - 60)
c2 = [f'<svg viewBox="0 0 {W2} {H2}" role="img" aria-labelledby="c2t"><title id="c2t">Decode speed of the local models, 3-prompt trace</title>']
for v in range(0, 81, 20):
    c2.append(f'<line class="grid" x1="{bx(v):.1f}" x2="{bx(v):.1f}" y1="6" y2="{H2-26}"/><text class="tick" x="{bx(v):.1f}" y="{H2-8}" text-anchor="middle">{v}</text>')
for i, (lab, fam, v, note) in enumerate(SPEED):
    y = 14 + i * 38
    w = bx(v) - L2
    c2.append(f'<text class="rowlab" x="{L2-10}" y="{y+16}" text-anchor="end">{e(lab)}</text>')
    c2.append(f'<path class="bar f-{fam}" d="M{L2},{y+4} h{w-4:.1f} a4,4 0 0 1 4,4 v12 a4,4 0 0 1 -4,4 h-{w-4:.1f} z" data-tip="{e(lab)}: {v} t/s - {e(note)}"/>')
    c2.append(f'<text class="val" x="{bx(v)+8:.1f}" y="{y+19}">{v} t/s</text>')
c2.append("</svg>")

# ---------------------------------------------------------------- chart 3: per-task outcome grid
tasks = list(D["deepseek"]["tasks"].keys())
GL, CW, RH = 230, 27, 30
W3 = GL + CW * len(tasks) + 40
H3 = 120 + RH * len(FOCUS)
SYM = {"pass": ("pass", "✓"), "fail": ("fail", "✗"), "timeout": ("timeout", "⏱"), "length_exceeded": ("timeout", "⏱"), "loop_killed": ("fail", "↻")}
c3 = [f'<svg viewBox="0 0 {W3} {H3}" role="img" aria-labelledby="c3t"><title id="c3t">PatchEval outcome per task</title>']
for j, t in enumerate(tasks):
    x = GL + j * CW + CW / 2
    c3.append(f'<text class="tick" transform="translate({x+4:.1f} 108) rotate(-60)">{e(t)}</text>')
for i, (key, label, fam, arm) in enumerate(FOCUS):
    y = 116 + i * RH
    c3.append(f'<circle class="dot f-{fam}" cx="12" cy="{y+RH/2-2}" r="5"/><text class="rowlab" x="24" y="{y+RH/2+2}">{e(label.replace(" UD-Q4_K_XL", "").replace(" · Claude Code", ""))}</text>')
    for j, t in enumerate(tasks):
        r = D[arm]["tasks"][t]
        cls, sym = SYM.get(r["outcome"], ("fail", "?"))
        x = GL + j * CW
        tip = f"{label} · {t}: {r['outcome'].replace('_', ' ')}, {r['response_time_s']/60:.1f} min, {(r['output_tokens'] or 0)/1000:.1f}k tokens"
        c3.append(f'<rect class="cell s-{cls}" x="{x+1}" y="{y}" width="{CW-2}" height="{RH-4}" rx="4" data-tip="{e(tip)}"/>'
                  f'<text class="sym" x="{x+CW/2:.1f}" y="{y+RH/2+2}" text-anchor="middle">{sym}</text>')
c3.append("</svg>")


# ---------------------------------------------------------------- chart 4: score vs speed (Artificial-Analysis style)
import math, statistics as _st
def mtok(arm): return _st.mean([t["tok_s"] for t in D[arm]["tasks"].values() if t.get("tok_s")])
def scatter(title, points, lines, ymin, ymax, ylab, w=760, h=380, xmin=5, xmax=400, xticks=(5, 10, 20, 50, 100, 200, 400),
            xlab="output speed while streaming, tokens/s (log scale, faster is right)"):
    L_, R2, T2, B2 = 56, 24, 16, 48
    lx = lambda v: L_ + (math.log10(v) - math.log10(xmin)) / (math.log10(xmax) - math.log10(xmin)) * (w - L_ - R2)
    ly = lambda s: T2 + (ymax - s) / (ymax - ymin) * (h - T2 - B2)
    o = [f'<svg viewBox="0 0 {w} {h}" role="img"><title>{e(title)}</title>']
    step = 2 if ymax - ymin > 8 else 1
    for s in range(ymin, ymax + 1, step):
        o.append(f'<line class="grid" x1="{L_}" x2="{w-R2}" y1="{ly(s):.1f}" y2="{ly(s):.1f}"/><text class="tick" x="{L_-8}" y="{ly(s)+4:.1f}" text-anchor="end">{s}</text>')
    for v in xticks:
        if xmin <= v <= xmax:
            o.append(f'<line class="grid" x1="{lx(v):.1f}" x2="{lx(v):.1f}" y1="{T2}" y2="{h-B2}"/><text class="tick" x="{lx(v):.1f}" y="{h-B2+18}" text-anchor="middle">{v}</text>')
    o.append(f'<line class="axis" x1="{L_}" x2="{w-R2}" y1="{h-B2}" y2="{h-B2}"/>')
    o.append(f'<text class="axlab" x="{(L_+w-R2)/2}" y="{h-8}" text-anchor="middle">{e(xlab)}</text>')
    o.append(f'<text class="axlab" transform="translate(16 {(T2+h-B2)/2}) rotate(-90)" text-anchor="middle">{e(ylab)}</text>')
    for fam, pts in lines:
        d = " ".join(("M" if i == 0 else "L") + f"{lx(x):.1f},{ly(y):.1f}" for i, (x, y) in enumerate(pts))
        o.append(f'<path class="sweep s-{fam}" d="{d}"/>')
    for lab, fam, x, y, tip, (dx, dy, anc), hollow in points:
        cls = "ctx" if fam == "ctx" else f"dot f-{fam}" + (" hollow h-" + fam if hollow else "")
        o.append(f'<circle class="{cls}" cx="{lx(x):.1f}" cy="{ly(y):.1f}" r="{4 if fam == "ctx" else 6}" data-tip="{e(tip)}"/>')
        o.append(f'<text class="{"note" if fam == "ctx" else "plab"}" x="{lx(x)+dx:.1f}" y="{ly(y)+dy:.1f}" text-anchor="{anc}">{e(lab)}</text>')
    o.append("</svg>")
    return "".join(o)

def P_(arm, lab, fam, off, hollow=False, extra=""):
    return (lab, fam, mtok(arm), score(arm), f"{lab}: {score(arm)}/20 at {mtok(arm):.1f} tok/s{extra}", off, hollow)
pts20 = [
    P_("deepseek", "DeepSeek V4.1 Flash · think max", "deepseek", (-10, -12, "end")),
    P_("q4strata", "Qwen4-35B-A3B · high and xhigh", "qwen4", (0, 26, "middle"),
       extra=" at high (pi 0.84, 2026-12-05); xhigh (pi 1.8, 2026-12-06) also 17/20 at the same 41 tok/s"),
    P_("q4vercel", "Qwen4-35B hosted (Vercel) · xhigh", "qwen4", (-10, 22, "end"), hollow=True,
       extra=" (full weights on Alibaba via Vercel, pi 1.8, 5 req/min free tier: speed while streaming, not task time)"),
    P_("iq3xxs", "IQ3_XXS", "qwen38", (10, -10, "start"), extra=" (Qwen3.8, Strata 0.2.7)"),
    P_("iq3s", "IQ3_S", "qwen38", (-2, -14, "middle"), extra=" (Qwen3.8, Strata 0.2.7)"),
    P_("udiq4xs", "UD-IQ4_XS", "qwen38", (-10, 16, "end"), extra=" (Qwen3.8, Strata 0.2.7)"),
    P_("ud31iq4xs", "UD-IQ4_XS v3.1 (Strata 0.2.11)", "qwen38", (12, 5, "start"), hollow=True, extra=" (Qwen3.8, other engine, not part of the sweep)"),
    P_("ornith", "Ornith-1.5 122B", "ctx", (8, 4, "start")),
    P_("bonsai", "Bonsai 2 27B", "ctx", (8, 4, "start")),
]
line20 = [("qwen38", [(mtok(a), score(a)) for a in ("iq3xxs", "iq3s", "udiq4xs")])]
c4 = scatter("PatchEval score versus output speed, 20 tasks", pts20, line20, 8, 18, "tasks solved of 20")

PRIOR = [("0", 18.5, 4), ("0.5", 20.1, 4), ("1.5", 19.6, 6)]   # results 2026-11-09_{05-50-23,10-01-36,14-28-23}: mean per-task tok/s
pts6 = [(f"prior {p}", "qwen38", x, y, f"Qwen3.8 IQ3_S, STRATA_ROUTE_PRIOR={p}: {y}/6 at {x} tok/s (Strata 0.2.11, 50 min/task, 64k cap)",
         (12, 5, "start") if p == "1.5" else (0, -14 if p == "0" else 22, "middle"), False) for p, x, y in PRIOR]
# ---------------------------------------------------------------- chart 6: tasks 1-6, score vs agent time (2026-12-06)
FIRST6 = D["_order"][:6]
def t6(arm): return sum(D[arm]["tasks"][t]["passed"] for t in FIRST6 if t in D[arm]["tasks"])
def m6(arm): return sum(D[arm]["tasks"][t]["response_time_s"] for t in FIRST6 if t in D[arm]["tasks"]) / 60
def Q6(arm, lab, fam, off, tipx=""):
    return (lab, fam, m6(arm), t6(arm), f"{lab}: {t6(arm)}/6 in {m6(arm):.0f} min of agent time{tipx}", off, False)
pts6t = [
    Q6("claude55", "Claude Opus 5.5", "claude", (0, -14, "middle"), " (Claude Code, effort high)"),
    Q6("deepseek", "DeepSeek V4.1 Flash", "deepseek", (0, 22, "middle"), " (pi 0.84, think max)"),
    Q6("q4off6", "Qwen4 off", "qwen4", (10, 5, "start"), " (pi 1.8, 0 reasoning tokens)"),
    Q6("q4low6", "low", "qwen4", (0, -14, "middle"), " (Qwen4, pi 1.8)"),
    Q6("q4high6", "high", "qwen4", (10, 16, "start"), " (Qwen4, pi 1.8; 5/6 in 87 min on 2026-12-05 with pi 0.84)"),
    Q6("q4xhigh", "xhigh", "qwen4", (0, -14, "middle"), " (Qwen4, pi 1.8, first 6 tasks of the 20-task run)"),
    Q6("q4strata", "Qwen4 high (12-05)", "ctx", (10, 16, "start"), " (PR build, pi 0.84)"),
    Q6("iq3xxs", "Qwen3.8 IQ3_XXS", "ctx", (8, 16, "start")),
    Q6("iq3s", "Qwen3.8 IQ3_S", "ctx", (-10, 16, "end")),
    Q6("ink6", "Inkling-2-Mini max", "inkling", (-10, 5, "end"), " (2 loop kills, 3 timeouts)"),
    Q6("q4vercel", "Qwen4 hosted (throttled)", "ctx", (-10, -10, "end"), " (Vercel free tier, 5 req/min: time is mostly waiting)"),
]
line6 = [("qwen4", [(m6(a), t6(a)) for a in ("q4off6", "q4low6", "q4high6", "q4xhigh")])]
c6 = scatter("Tasks 1-6: score versus agent time", pts6t, line6, 0, 6, "tasks solved of 6", w=760, h=320, xmin=10, xmax=250,
             xticks=(10, 20, 50, 100, 200), xlab="agent time for the 6 tasks, minutes (log scale, faster is left)")
c5 = scatter("Route-prior sweep on tasks 1-6", pts6, [("qwen38", [(x, y) for _, x, y in PRIOR])], 0, 6, "tasks solved of 6", w=760, h=260, xmin=10, xmax=40, xticks=(10, 15, 20, 25, 30, 40))


# ---------------------------------------------------------------- failure breakdown + partial credit (raw BenchKit workspace results)
import re as _re
RESULTS_DIR = HERE.parent / "data" / "benchkit-results"
if not RESULTS_DIR.exists():
    RESULTS_DIR = HERE.parent / "benchkit-src" / "BenchKit" / "results"
_cache = {}
def raw_task(run, tid):
    if run not in _cache:
        J = [j for j in json.loads((RESULTS_DIR / run / "results.json").read_text()) if j.get("benchmark") == "patcheval"][0]
        _cache[run] = {t["task_id"]: t for t in J["tasks"]}
    return _cache[run].get(tid) or {}
def counts(out):
    line = (out or "").strip().splitlines()[-1] if (out or "").strip() else ""
    d = {k: int(n) for n, k in _re.findall(r"(\d+) (passed|failed|errors?)", line)}
    return d.get("passed", 0), d.get("passed", 0) + d.get("failed", 0) + d.get("error", 0) + d.get("errors", 0)
def breakdown(arm):
    b = dict(wrong=0, incomplete=0, broke=0, late=0, partial=0.0, late_ok=0, items=[])
    for tid, t in D[arm]["tasks"].items():
        if t["passed"]:
            b["partial"] += 1; continue
        w = raw_task(t["run"], tid).get("workspace") or {}
        hp, hn = counts(w.get("f2p_output")); reg_ok = w.get("regression_exit_code") == 0
        if t["outcome"] in ("timeout", "length_exceeded"):
            b["late"] += 1
            if hn and hp == hn and reg_ok: b["late_ok"] += 1
            kind = "out of time/output"
        elif not reg_ok:
            b["broke"] += 1; kind = "broke existing tests"
        elif hn and 0 < hp < hn:
            b["incomplete"] += 1; kind = "incomplete"
        else:
            b["wrong"] += 1; kind = "wrong"
        if reg_ok and hn: b["partial"] += hp / hn
        b["items"].append(f"{tid}: {kind} (hidden {hp}/{hn}{'' if reg_ok else ', existing tests broken'})")
    return b
trows = []
for key, label, fam, arm in FOCUS:
    b = breakdown(arm)
    tip = "; ".join(b["items"])
    trows.append(f'<tr data-tip="{e(tip)}"><th scope="row"><span class="sw f-{fam}"></span>{e(label)}</th><td>{score(arm)}/20</td>'
                 f'<td>{b["partial"]:.1f}/20</td><td>{b["wrong"]}</td><td>{b["incomplete"]}</td><td>{b["broke"]}</td><td>{b["late"]}</td><td>{b["late_ok"]}</td></tr>')
FAIL_TABLE = ("<table><thead><tr><th>Model</th><th>Score (pass/fail)</th><th>Partial credit</th><th>Wrong</th><th>Incomplete</th>"
              "<th>Broke existing tests</th><th>Out of time / output</th><th>…of which solved but late</th></tr></thead><tbody>" + "".join(trows) + "</tbody></table>")

# ---------------------------------------------------------------- summary table
ROWS = [
  # model, family, weights, runtime, ctx, patcheval, wall, median task, tok/s pe, agent suite, decode, cost, verdict
  ("Claude Opus 5.5 (effort high)", "claude", "hosted (Anthropic, subscription)", "Claude Code CLI 2.1.337 in the sandbox", "CLI default",
   f"{score('claude55')}/20", "1.2 h (43 min agent)", "1.7 min", "n/a", "not run", "n/a", "subscription (Pro)", "Best score; different agent (Claude Code)."),
  ("DeepSeek V4.1 Flash (1017)", "deepseek", "hosted (OpenRouter)", "pi 0.84.2, think max", "64k",
   f"{score('deepseek')}/20", "1.5 h", "2.5 min", "264", "not run", "~270 (server side)", "$0.97 / 20 tasks", "Fastest pi run; on the front. Code leaves the box."),
  ("Qwen4-35B-A3B (Unsloth UD-Q4_K_XL, 36.2 GB) · high", "qwen4", "35B total / 3B active + 10.2B PLE", "Strata PR #7790, pi 0.84.2 (2026-12-05)", "64k, KV int8",
   f"{score('q4strata')}/20", "4.7 h", "10.2 min", "41", "8/8 (seed 1, 8.3 min)", "66.7", "electricity", "Best local; on the front."),
  ("Qwen4-35B-A3B · xhigh", "qwen4", "same weights", "official Strata 0.1.74, pi 1.8.0 (2026-12-06)", "64k, KV int8",
   f"{score('q4xhigh')}/20", "8.0 h", "25.5 min", "41", "-", "66.7", "electricity", "Same score as high at ~2x the time; 4 passes at the deadline."),
  ("Qwen4-35B-A3B hosted · xhigh", "qwen4", "full weights (Alibaba)", "Vercel AI Gateway free tier, pi 1.8.0 (2026-12-06/07)", "64k (pi window)",
   f"{score('q4vercel')}/20", "11.5 h (61% rate-limit wait)", "28 min", "349", "-", "~350 (server side)", "$1.32 / 20 tasks", "Same 17/20 as the local Q4 quant: the quant costs no score here."),
  ("Qwen3.8-Flash-Next GSQ IQ3_XXS (75.8 GB)", "qwen38", "125B / 6B active + 51.2B PLE", "Strata 0.2.7 (PatchEval) / 0.2.11 (suite)", "64k, KV int8",
   f"{score('iq3xxs')}/20", "9.1 h", "30 min", "24", "24/24 (3 seeds, 71 min)", "28.9 (suite)", "electricity", "Former daily pick; now dominated by Qwen4 (-2 tasks, 2x time)."),
  ("Qwen3.8-Flash-Next GSQ IQ3_S", "qwen38", "125B / 6B active + 51.2B PLE", "Strata 0.2.7 / 0.2.20", "64k, KV int8",
   f"{score('iq3s')}/20", "8.8 h", "30 min", "18", "24/24 (3 seeds, 77 min)", "30.5 (trace)", "electricity", "Same score as IQ3_XXS, fewer tokens; dominated by Qwen4."),
  ("Inkling-2-Mini SQ-10 (9.75 GiB .strata) · max", "inkling", "n/a", "strata-inkling 0.1.73, pi 1.8.0 (2026-12-06)", "64k, KV int8",
   "1/6 (tasks 1-6)", "2.8 h (6 tasks)", "30.4 min", "11", "7/8 (seed 1, 79 min)", "16.6 (trace, hot box)", "electricity", "Passed the quick gates, failed PatchEval: out."),
]
tr = []
for r in ROWS:
    cells = "".join(f"<td>{e(c)}</td>" for c in r[3:12])
    tr.append(f'<tr><th scope="row"><span class="sw f-{r[1]}"></span>{e(r[0])}<div class="sub small">{e(r[2])}</div></th>{cells}</tr>')
TABLE = ("<table><thead><tr><th>Model</th><th>Runtime</th><th>Context</th><th>PatchEval</th><th>Wall (20 tasks)</th>"
         "<th>Median task</th><th>Stream tok/s (PatchEval)</th><th>Agent suite</th><th>Decode t/s (trace)</th><th>Cost</th></tr></thead><tbody>"
         + "".join(tr) + "</tbody></table>")

CSS = """
:root{--page:#f9f9f7;--card:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;--grid:#e1e0d9;--axis:#c3c2b7;--line:rgba(11,11,11,.10);
--qwen38:#2a78d6;--qwen4:#14b789;--deepseek:#eb6834;--inkling:#b8338a;--claude:#7a5af5;--ctx:#c3c2b7;--dom:rgba(20,183,137,.07);
--pass:#0ca30c;--fail:#d03b3b;--timeout:#fab219;color-scheme:light}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){--page:#0d0d0d;--card:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--muted:#898781;
--grid:#2c2c2a;--axis:#383835;--line:rgba(255,255,255,.10);--qwen38:#3987e5;--deepseek:#d95926;--inkling:#c94c9c;--claude:#9a82ff;--ctx:#4a4a46;--dom:rgba(20,183,137,.10);color-scheme:dark}}
:root[data-theme="dark"]{--page:#0d0d0d;--card:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--grid:#2c2c2a;--axis:#383835;--line:rgba(255,255,255,.10);
--qwen38:#3987e5;--deepseek:#d95926;--inkling:#c94c9c;--claude:#9a82ff;--ctx:#4a4a46;--dom:rgba(20,183,137,.10);color-scheme:dark}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:34px 0 6px}p{margin:6px 0 10px}.sub{color:var(--ink2)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:12px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}
.tile .lab{color:var(--ink2);font-size:13px}.tile .val{font-size:28px;font-weight:600}.tile .note{color:var(--ink2);font-size:13px}
.legend{display:flex;flex-wrap:wrap;gap:16px;font-size:13px;color:var(--ink2);margin:4px 0 8px}
.sw{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:baseline}
.sw.sq{border-radius:3px}
svg{width:100%;height:auto;display:block;font-family:inherit}
.grid{stroke:var(--grid);stroke-width:1}.axis{stroke:var(--axis);stroke-width:1}
.tick{fill:var(--muted);font-size:11px}.axlab{fill:var(--ink2);font-size:12px}.note{fill:var(--muted);font-size:11px}
.dlab{fill:var(--ink);font-size:13px;font-weight:600}.rowlab{fill:var(--ink);font-size:13px}.val{fill:var(--ink);font-size:13px;font-weight:600}
.dom{fill:var(--dom)}.ctx{fill:var(--ctx);stroke:var(--card);stroke-width:2}
.dot{stroke:var(--card);stroke-width:2}.plab{fill:var(--ink);font-size:12.5px;font-weight:600}
.sweep{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}.s-qwen38{stroke:var(--qwen38)}.s-qwen4{stroke:var(--qwen4)}
.hollow{fill:var(--card)!important;stroke-width:2.5}.h-qwen38{stroke:var(--qwen38)}.h-qwen4{stroke:var(--qwen4)}
.f-qwen38{fill:var(--qwen38);background:var(--qwen38)}.f-qwen4{fill:var(--qwen4);background:var(--qwen4)}
.f-deepseek{fill:var(--deepseek);background:var(--deepseek)}.f-inkling{fill:var(--inkling);background:var(--inkling)}.f-claude{fill:var(--claude);background:var(--claude)}
.s-pass{fill:var(--pass);background:var(--pass)}.s-fail{fill:var(--fail);background:var(--fail)}.s-timeout{fill:var(--timeout);background:var(--timeout)}
.sym{fill:#fff;font-size:13px;font-weight:700;pointer-events:none}
[data-tip]{cursor:default}[data-tip]:hover{opacity:.85}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--page);font-size:12px;padding:6px 8px;border-radius:6px;max-width:340px;display:none;z-index:9}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;vertical-align:top;padding:7px 8px;border-bottom:1px solid var(--line)}
thead th{color:var(--ink2);font-weight:600}tbody th{font-weight:600;min-width:200px}.small{font-size:12px;font-weight:400}
ul{margin:6px 0 10px 20px;padding:0}li{margin:3px 0}code{font-size:12.5px}
button.theme{float:right;background:none;border:1px solid var(--line);color:var(--ink2);border-radius:8px;padding:4px 10px;cursor:pointer}
"""
JS = """<script>
const tip=document.getElementById('tip');
document.addEventListener('mousemove',ev=>{const t=ev.target.closest('[data-tip]');
 if(!t){tip.style.display='none';return}tip.textContent=t.dataset.tip;tip.style.display='block';
 const x=Math.min(ev.clientX+14,innerWidth-tip.offsetWidth-8),y=ev.clientY+16+tip.offsetHeight>innerHeight?ev.clientY-tip.offsetHeight-10:ev.clientY+16;
 tip.style.left=x+'px';tip.style.top=y+'px'});
document.querySelector('button.theme').onclick=()=>{const r=document.documentElement;
 const dark=r.dataset.theme?r.dataset.theme==='dark':matchMedia('(prefers-color-scheme:dark)').matches;r.dataset.theme=dark?'light':'dark'};
</script>"""
LEG = ('<div class="legend"><span><span class="sw f-claude"></span>Claude Opus 5.5 (hosted, Claude Code)</span><span><span class="sw f-deepseek"></span>DeepSeek V4.1 Flash (hosted)</span>'
       '<span><span class="sw f-qwen4"></span>Qwen4-35B-A3B (local)</span><span><span class="sw f-qwen38"></span>Qwen3.8-Flash-Next (local)</span>'
       '<span><span class="sw" style="background:var(--ctx)"></span>other tested setups</span></div>')
SLEG = ('<div class="legend"><span><span class="sw sq s-pass"></span>✓ pass</span><span><span class="sw sq s-fail"></span>✗ fail</span>'
        '<span><span class="sw sq s-timeout"></span>⏱ timeout or output cap</span></div>')

page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Model comparison: the Pareto front on an 8 GB laptop (2026-12-06)</title><style>{CSS}</style></head><body><main>
<button class="theme" type="button">Light / dark</button>
<h1>Which model to use: the Pareto front on an 8 GB laptop</h1>
<p class="sub">2026-12-06 · Dell XPS 15 9530, RTX 4070 Laptop 8 GB + 125 GB RAM · PatchEval = 20 real bug fixes through the pi agent
(0.84.2 until 2026-12-05, 1.8.0 from 2026-12-06) or Claude Code, 30 min per task, hidden tests graded by BenchKit, re-grades applied.</p>

<div class="tiles">
<div class="card tile"><div class="lab">Best overall</div><div class="val">18/20 in 1.2 h</div><div class="note">Claude Opus 5.5 through Claude Code (subscription)</div></div>
<div class="card tile"><div class="lab">Best local</div><div class="val">17/20 in 4.7 h</div><div class="note">Qwen4-35B-A3B on Strata at high; xhigh: same 17/20 in 8 h</div></div>
<div class="card tile"><div class="lab">Cheapest hosted</div><div class="val">17/20 in 1.5 h</div><div class="note">DeepSeek V4.1 Flash, $0.97 for 20 tasks</div></div>
<div class="card tile"><div class="lab">Measured and out</div><div class="val">Inkling-2-Mini 1/6</div><div class="note">tasks 1-6 at effort max; agent suite 7/8</div></div>
</div>

<h2>Verdict</h2>
<ul>
<li><b>Claude Opus 5.5 scores highest: 18/20 in 43 min of agent time</b>, through Claude Code (a different agent than pi). Its one real
miss, <code>narwhals-3864</code>, was a scope choice: it fixed the issue's workaround helper instead of <code>nw.concat</code>.</li>
<li><b>Local: Qwen4-35B-A3B at high stays the pick.</b> It matches DeepSeek's 17/20 at about 3x the time. <b>xhigh</b> also scores 17/20
but takes ~2x as long as high, and 4 of its passes landed at the 30-min deadline.</li>
<li><b>If time does not matter, xhigh has the highest ceiling:</b> rerunning its three timeouts with 60 min per task turned two into passes
(<code>city2graph-121</code>, <code>pypdf-3982</code>); the third is the disputed <code>pygments-2816</code>. That is <b>19/20</b>, one more than Claude.</li>
<li><b>The local Q4 quant loses nothing:</b> hosted Qwen4-35B-A3B (full weights on Alibaba, via Vercel, xhigh, same pi and 64k window) also
scored 17/20 for $1.32. It differs on four tasks in both directions. Its wall time (11.5 h) is mostly the free tier's 5 requests/min limit.</li>
<li><b>Thinking level (Qwen4, tasks 1-6):</b> off 3/6, low 5/6, high 4/6 (5/6 a day earlier), xhigh 5/6. Off is clearly worse; low and high
are within noise and the fastest; xhigh costs ~2x the time.</li>
<li><b>Qwen3.8-Flash-Next is off the front.</b> Qwen4 solves 2 more tasks in half the time, decodes about 2x faster and needs half the disk
(36 GB vs 76 GB). Qwen3.8 was the best local model until 2026-12-05.</li>
<li><b>Inkling-2-Mini is out:</b> at effort max with 64k context it passed the agent suite (7/8) and the reasoning probe (9/10) but solved
only 1 of the 6 hard PatchEval tasks (two loop kills, three timeouts at ~11 tok/s).</li>
<li><b>Looped Qwen4 (Strata's loop adapter) adds nothing yet:</b> 40 vs 66 t/s, same scores on the easy tests
(see <code>2026-12-05_looped-qwen4-first-look.md</code>).</li>
</ul>

<h2>Score vs time</h2>
<p class="sub">Each dot is one full PatchEval run. Up and left is better. Hover for details.</p>
<div class="card">{LEG}{"".join(c1)}</div>

<h2>Score vs speed</h2>
<p class="sub">Like the Artificial Analysis charts: a line joins runs of one model where a single setting was swept, and each point is labelled
with the setting. Speed is the mean output rate while streaming in PatchEval (what the agent saw), not the 3-prompt trace below.
Only Qwen3.8 has sweeps with PatchEval scores; the other models ran at one setting each.</p>
<div class="card"><div class="legend"><span><span class="sw f-deepseek"></span>DeepSeek V4.1 Flash (hosted)</span>
<span><span class="sw f-qwen4"></span>Qwen4-35B-A3B (local)</span><span><span class="sw f-qwen38"></span>Qwen3.8-Flash-Next (local): line = quant sweep, Strata 0.2.7</span>
<span><span class="sw" style="background:var(--ctx)"></span>other tested models</span></div>{c4}</div>
<p class="sub">Quant sweep: going from IQ3_XXS to bigger quants made Qwen3.8 slower without solving more tasks. The v3.1 point (hollow) ran on a newer
engine and is not part of the sweep.</p>
<div class="card"><div class="legend"><span><span class="sw f-qwen38"></span>Qwen3.8 IQ3_S, STRATA_ROUTE_PRIOR swept 0 / 0.5 / 1.5 (Strata 0.2.11,
tasks 1-6, 50 min per task, 64k output cap - not comparable with the 20-task chart)</span></div>{c5}</div>
<p class="sub">The routing prior changes which experts stay in VRAM: speed hardly moves, and the 6/6 at 1.5 is within noise of 4/6 on six tasks
(both extra passes came close to the time limit). Kept at 1.5.</p>

<h2>Tasks 1-6: thinking level and the other models</h2>
<p class="sub">The six hardest-separating tasks, scored for every setup. x = agent time for the six tasks (log scale), y = tasks solved.
The green line joins Qwen4's thinking levels on 2026-12-06 (official engine, pi 1.8): off, low, high, xhigh. One task is 17 points
here, and Qwen4 high scored 5/6 a day earlier, so read the large gaps and the time axis.</p>
<div class="card"><div class="legend"><span><span class="sw f-claude"></span>Claude Opus 5.5 (Claude Code)</span>
<span><span class="sw f-deepseek"></span>DeepSeek V4.1 Flash</span><span><span class="sw f-qwen4"></span>Qwen4-35B-A3B: line = thinking level</span>
<span><span class="sw f-inkling"></span>Inkling-2-Mini</span><span><span class="sw" style="background:var(--ctx)"></span>earlier runs</span></div>{c6}</div>

<h2>Decode speed of the local models</h2>
<p class="sub">3-prompt trace (<code>strata-throttle-trace.py</code>: code / prose / long agent prompt, 700 tokens), clean samples before the
laptop's 400 MHz firmware brake. Hosted DeepSeek streams at ~270 t/s and is left out of this scale.</p>
<div class="card">{"".join(c2)}</div>

<h2>PatchEval per task</h2>
<p class="sub">pygments-2816 (disputed) fails everywhere. Claude also misses narwhals-3864 (wrong layer, not out of time); Qwen4 at xhigh
solves narwhals-3864 and typeguard-499 at the deadline but loses city2graph-121 and pypdf-3982 to the time limit.</p>
<div class="card scroll">{SLEG}{"".join(c3)}</div>

<h2>Why tasks fail, and partial credit</h2>
<p class="sub">From BenchKit's own test output per task (hover a row for the list). <b>Partial credit</b> = share of the hidden tests a patch passes,
counted only when it broke no existing test (a pass counts 1). <b>Wrong</b> = no hidden test passes; <b>incomplete</b> = some pass;
<b>broke existing tests</b> = the repository's own suite fails; <b>out of time / output</b> = 30 min or the output cap ran out, and
"solved but late" counts those whose final patch would have passed anyway.</p>
<div class="card scroll">{FAIL_TABLE}</div>
<p class="sub">Partial credit barely moves the ranking: most tasks have a single hidden test, so only <code>sqlit-260</code> (4 of 10 hidden
tests for DeepSeek and IQ3_S) adds a fraction.</p>
<div class="card">
<p><b>Disputed task: pygments-2816 (checked against upstream on 2026-12-05).</b> The issue: JSX text with an apostrophe (<code>I'm</code>)
produces an <code>Error</code> token. Upstream fixed it in <a href="https://github.com/pygments/pygments/pull/3214">pygments PR #3214</a> with a
2-line fallback rule, keeping the old tokens (<code>'I' Name.Other, "'" Text, 'm' Name.Other</code>); the hidden test is that exact expected
output. All four models instead lexed element text as plain text (<code>"I'm the Block view component!" Text</code>), which also removes the
error and matches what JSX text is. That changes two existing expected-output files. DeepSeek and Qwen4 saw both failures, regenerated
the files on purpose, got a fully green suite and said so in their answers, but PatchEval discards edits to test files, so the change
counts as breaking existing tests. Upstream's fix passes all 1,496 snippet and example tests, so a fix that changes nothing else existed:
the task rewards the minimal fix and cannot accept a disclosed behaviour change. It stays a fail here (every model fails it, so the
ranking does not change); on a stricter dataset it would be dropped or given a test that only checks for no <code>Error</code> token.
Reported upstream as <a href="https://github.com/DogukanUrker/BenchKit/issues/93">BenchKit issue #93</a>.</p>
<p><b>sqlit-260</b> is hard but fair: the issue asks to drop the trailing <code>;</code> that breaks Oracle's <code>ALTER SESSION</code>; the
hidden tests also keep <code>;</code> where PL/SQL needs it (<code>BEGIN … END;</code>, <code>CREATE PROCEDURE</code>). Stripping it everywhere
would break real code; the issue just does not say so.</p>
</div>

<h2>All numbers</h2>
<div class="card scroll">{TABLE}</div>

<h2>Read this before comparing</h2>
<ul>
<li>One PatchEval run per setup (20 tasks): a 1-2 task difference is within noise. Qwen3.8 ran on Strata 0.2.7 (Oct 30); Qwen4 high on the
PR #7790 build with pi 0.84.2 (Dec 5); Qwen4 xhigh, the tasks 1-6 sweep and Inkling on the official engines with pi 1.8.0 (Dec 6).</li>
<li>Claude Opus 5.5 ran in Claude Code, not pi: its score is model + agent. Its tok/s are not comparable and it is left out of the speed charts.</li>
<li>Output caps: DeepSeek 64k, local runs 16k (until Dec 5) or 32k (Dec 6), Claude Code its default; DeepSeek and Qwen3.8 count pygments-2828 after the hidden-test fix (re-grade).</li>
<li>Dec 6 local runs: not a fresh boot (CPU 64-100 C), and agent tools / test graders were pinned to the E-cores from 00:28 to 16:12, which slowed test-heavy tasks.</li>
<li>Wall times are for the laptop with fresh-boot conditions where noted; heat (27 C ambient) can cut local speed by 20-60% through the
SEN6 firmware brake.</li>
<li>Agent suite = 8 small tool-calling tasks (<code>llama-agent-eval.py</code>); Qwen4 and Qwen3.8 solve all of them, so it does not rank the strong models (Inkling 7/8).</li>
</ul>

<h2>Sources</h2>
<ul>
<li>PatchEval: <code>reports/patcheval-data.json</code>, <code>reports/2026-11-02_PatchEval_Report_local-vs-hosted.md</code></li>
<li>Qwen4: <code>2026-12-05_benchmark_qwen4-35b-a3b.md</code>, <code>2026-12-05_looped-qwen4-first-look.md</code></li>
<li>Inkling-2-Mini: <code>2026-11-24_benchmark_inkling2_mini_strata_0221.md</code>, <code>2026-12-06_benchmark_model-pick-day.md</code></li>
<li>2026-12-06 model day (xhigh run, sweep, Inkling, Claude): <code>2026-12-06_benchmark_model-pick-day.md</code>, <code>model-day-20261206.log</code></li>
<li>Qwen3.8 agent suite: <code>llama-agent-eval-strata0211-*-noskip-prior15.jsonl</code>; speed: <code>llama-speed-table.md</code></li>
<li>Generated by <code>reports/make_model_comparison.py</code></li>
</ul>
</main><div id="tip" role="tooltip"></div>{JS}</body></html>"""
(HERE / "model-comparison.html").write_text(page)
print("wrote", HERE / "model-comparison.html")
