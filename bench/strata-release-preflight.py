#!/usr/bin/env python3
"""Fast preflight for evaluating a new Niko1221/Strata release on this RTX 4070 Laptop 8 GB box.

Checks:
  1. RTX 40xx gpu_unlock kernel module & PCI target (0000:01:00.0)
  2. Active GPU processes / VRAM usage / SEN6 & CPU temperatures
  3. Status & mergeability of our upstream PRs and open issues on Niko1221/Strata
  4. Upstream release tags, strata-feed.json engine/shape versions (detecting stale q4_lite/nemochonk)
  5. Git diff summary between previous local tag and target release across Qwen4 & NemoChonk paths
     (ignoring DeepSeek-V4.1 and Muse-Glimmer unless requested)

Usage:
  python3 bench/strata-release-preflight.py [--target v0.2.41] [--prev v0.2.40]
"""
import argparse, glob, json, os, subprocess, sys, urllib.request

STRATA_REPO = os.path.expanduser("~/DEV/AI/engines/Strata")
RELEVANT_PATHS = [
    "engine/src/core/",
    "engine/src/kernels/",
    "engine/src/program/",
    "engine/src/q4lite/",
    "engine/src/nemochonk/",
    "engine/include/strata/core/",
    "engine/include/strata/kernels/",
]


def sh(cmd, cwd=None, check=False):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"{cmd} failed ({p.returncode}): {p.stderr.strip()}")
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def check_hardware():
    print("=== 1. HARDWARE & GPU UNLOCK ===")
    rc, out, _ = sh(["lsmod"])
    has_unlock = any(l.startswith("gpu_unlock ") for l in out.splitlines())
    targets = ""
    try:
        targets = open("/sys/module/gpu_unlock/parameters/targets").read().strip()
    except OSError:
        pass
    print(f"  gpu_unlock: {'OK' if has_unlock and targets == '0000:01:00.0' else 'WARNING!'} (loaded={has_unlock}, targets={targets!r})")

    _, gpu, _ = sh(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader"])
    print(f"  GPU: {gpu}")
    _, procs, _ = sh(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader"])
    print(f"  Active compute processes: {procs or 'none'}")

    s6 = next((int(open(z + "/temp").read().strip()) / 1000.0 for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*"))
               if os.path.exists(z + "/type") and open(z + "/type").read().strip() == "SEN6"), None)
    cd = next((d for d in sorted(glob.glob("/sys/class/hwmon/hwmon*"))
               if os.path.exists(d + "/name") and open(d + "/name").read().strip() == "coretemp"), None)
    cpu = int(open(cd + "/temp1_input").read().strip()) / 1000.0 if cd and os.path.exists(cd + "/temp1_input") else None
    print(f"  Temps: SEN6={s6}C  CPU={cpu}C  (benchmark start gate: SEN6<=56C, CPU<=62C)")


def check_github(target):
    print("\n=== 2. UPSTREAM RELEASES & OUR PRs/ISSUES ===")
    _, rels, _ = sh(["gh", "release", "list", "-R", "Niko1221/Strata", "-L", "5"])
    for l in rels.splitlines():
        print(" ", l)
    if not target and rels.splitlines():
        for l in rels.splitlines():
            parts = l.split("\t")
            if len(parts) >= 3:
                target = parts[2]
                break

    _, pr_raw, _ = sh([
        "gh", "pr", "list", "-R", "Niko1221/Strata", "--author", "@me", "--state", "open", "--limit", "20",
        "--json", "number,title,state,mergeable,updatedAt,comments,reviews"
    ])
    if pr_raw:
        prs = json.loads(pr_raw)
        print(f"\n  Open PRs ({len(prs)}):")
        for p in prs:
            n_other_c = sum(1 for c in p.get("comments", []) if c["author"]["login"] not in ("SvenMeyer", "github-actions"))
            n_rev = len(p.get("reviews", []))
            print(f"    #{p['number']} mergeable={p.get('mergeable')} other_comments={n_other_c} reviews={n_rev} upd={p['updatedAt'][:16]} :: {p['title']}")
            for c in p.get("comments", [])[-2:]:
                if c["author"]["login"] not in ("SvenMeyer", "github-actions"):
                    print(f"      -> {c['author']['login']}: {c['body'][:160].replace(chr(10), ' ')}")

    _, iss_raw, _ = sh([
        "gh", "issue", "list", "-R", "Niko1221/Strata", "--author", "@me", "--state", "open", "--limit", "20",
        "--json", "number,title,updatedAt,comments"
    ])
    if iss_raw:
        issues = json.loads(iss_raw)
        print(f"\n  Open Issues ({len(issues)}):")
        for i in issues:
            print(f"    #{i['number']} comments={len(i.get('comments', []))} upd={i['updatedAt'][:16]} :: {i['title']}")

    return target


def check_feed(target):
    print(f"\n=== 3. FEED CHECK ({target}) ===")
    if not target:
        print("  no target tag")
        return
    url = f"https://github.com/Niko1221/Strata/releases/download/{target}/strata-feed.json"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            d = json.loads(r.read().decode())
    except Exception as e:
        print(f"  Could not fetch {url}: {e}")
        return
    print(f"  Feed sequence: {d.get('sequence')}  control={d.get('control', {}).get('version')}")
    eng_pkgs = [p for p in d.get("engine", {}).get("packages", []) if p.get("platform") == "linux-x86_64" and p.get("backend") == "cuda" and p.get("variant") == "cuda13"]
    for p in eng_pkgs:
        print(f"  main engine (flash_next): {p.get('version')} ({p.get('url')})")
    for shape in ("q4_lite", "nemochonk"):
        pkgs = [p for p in d.get("shape_engines", {}).get("packages", [])
                if p.get("shape") == shape and p.get("platform") == "linux-x86_64" and p.get("backend") == "cuda" and p.get("variant") == "cuda13"]
        vers = [p.get("version") for p in pkgs]
        latest = pkgs[-1] if pkgs else {}
        print(f"  shape {shape:10}: versions={vers} latest_url={latest.get('url')}")


def check_git_diff(prev, target):
    print(f"\n=== 4. GIT DIFF ({prev}..{target}) FOR QWEN4 / NEMOCHONK ===")
    if not os.path.isdir(STRATA_REPO):
        print(f"  Missing {STRATA_REPO}")
        return
    sh(["git", "fetch", "origin", "--tags"], cwd=STRATA_REPO)
    if not prev:
        _, prev, _ = sh(["git", "describe", "--tags", "--abbrev=0", "HEAD"], cwd=STRATA_REPO)
    _, total, _ = sh(["git", "rev-list", "--count", f"{prev}..{target}"], cwd=STRATA_REPO)
    print(f"  Range: {prev}..{target} ({total} total commits)")
    for label, paths in [
        ("Qwen4 / core / kernels / program", RELEVANT_PATHS[:4] + RELEVANT_PATHS[5:]),
        ("NemoChonk (ncx)", ["engine/src/nemochonk/"]),
    ]:
        _, log, _ = sh(["git", "log", "--oneline", f"{prev}..{target}", "--"] + paths, cwd=STRATA_REPO)
        lines = [l for l in log.splitlines() if l.strip()]
        print(f"\n  [{label}]: {len(lines)} commit(s)")
        for l in lines[:25]:
            print("   ", l)
        if len(lines) > 25:
            print(f"    ... (+{len(lines)-25} more)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="", help="Target release tag (default: latest GitHub release)")
    ap.add_argument("--prev", default="", help="Baseline tag (default: current HEAD tag in ~/DEV/AI/engines/Strata)")
    args = ap.parse_args()

    check_hardware()
    target = check_github(args.target)
    check_feed(target)
    if target:
        check_git_diff(args.prev, target)


if __name__ == "__main__":
    main()
