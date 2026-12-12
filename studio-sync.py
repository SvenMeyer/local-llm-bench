#!/home/sum/.unsloth/studio/unsloth_studio/bin/python
"""Write a model profile (profiles/<name>.json) into Unsloth Studio's per-model launch settings, using Studio's own
set_model_override (same validation as the Settings API). Run with Studio CLOSED (it caches settings).
Usage: ./studio-sync.py <name> [--dry-run]      ./studio-sync.py --show   (print every stored per-model entry)"""
import json, subprocess, sys
from pathlib import Path

BACKEND = Path("/home/sum/.unsloth/studio/unsloth_studio/lib/python3.13/site-packages/studio/backend")
sys.path.insert(0, str(BACKEND))
from utils.openai_auto_switch_settings import get_model_overrides, normalize_model_override, set_model_override  # noqa: E402


def studio_running() -> bool:
    out = subprocess.run(["pgrep", "-af", "studio/backend|unsloth studio|unsloth-desktop|/usr/lib/Unsloth"],
                         capture_output=True, text=True).stdout
    return any("studio-sync" not in line for line in out.splitlines())


def to_studio(d: dict) -> dict:
    o = {"custom_context_length": d["ctx"], "kv_cache_dtype": d["kv"], "n_parallel": d.get("parallel", 1),
         "llama_extra_args": d.get("extra_args", [])}
    if d.get("n_cpu_moe") or "gpu_layers" in d:   # pin the placement; Studio's auto-fit may otherwise move layers to the CPU
        o.update(gpu_memory_mode="manual", gpu_layers=d.get("gpu_layers", 99), n_cpu_moe=d.get("n_cpu_moe", 0))
    if d.get("vision") is False:
        o["disable_vision"] = True
    s = d.get("spec")
    if s:
        # Studio only auto-finds a drafter inside the model's own repo and silently drops spec_draft_model from another
        # repo ("MTP requested but this GGUF has no MTP head or drafter", 2026-12-07). An explicit --spec-type in the
        # extra args wins over its auto-emit, so pass the drafter there.
        ct = s.get("cache_type", d["kv"])
        o["llama_extra_args"] = o["llama_extra_args"] + ["--model-draft", s["model"], "--spec-type", s["type"],
                                                         "--spec-draft-n-max", str(s["n_max"]), "-ctkd", ct, "-ctvd", ct]
    return o


def main() -> int:
    if sys.argv[1:2] == ["--show"]:
        print(json.dumps(get_model_overrides(), indent=1)); return 0
    name = sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__)
    d = json.load(open(Path(__file__).parent / "profiles" / f"{name}.json"))
    if d["engine"] != "llama.cpp":
        print(f"{name}: engine {d['engine']} - not a Studio llama.cpp model. {d.get('studio', '')}"); return 0
    o = to_studio(d)
    want = normalize_model_override({**o})
    if "--dry-run" in sys.argv:
        print(json.dumps({d["studio_model_id"]: want}, indent=1)); return 0
    if studio_running():
        sys.exit("Unsloth Studio is running - close it first (it caches these settings).")
    llama_extra = o.pop("llama_extra_args")
    set_model_override(d["studio_model_id"], llama_extra, **o)
    got = get_model_overrides().get(d["studio_model_id"])
    print(json.dumps({d["studio_model_id"]: got}, indent=1))
    missing = sorted(set(want) - set(got or {}))
    if missing:
        print("NOT STORED:", missing); return 1
    print("ok - stored; start Studio and load", d["studio_model_id"]); return 0


if __name__ == "__main__":
    sys.exit(main())
