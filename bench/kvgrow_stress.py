
import json, urllib.request, glob, time, sys, os
eng = os.environ.get('ENGINES', os.path.expanduser('~/DEV/AI/engines'))
src = []
for f in sorted(glob.glob(f'{eng}/BenchKit/src/benchkit/**/*.py', recursive=True)):
    try: src.append('### ' + f.split('benchkit/')[-1] + '\n' + open(f).read())
    except Exception: pass
text = '\n\n'.join(src)
msgs = [{"role":"system","content":"You are a code reviewer."}]
pos = 0; step = 40000  # characters per step (~10k tokens)
for i in range(6):
    chunk = text[pos:pos+step]; pos += step
    if not chunk: break
    msgs.append({"role":"user","content":"Here is more code:\n"+chunk+"\n\nSummarise the last file in two sentences."})
    body = json.dumps({"model":"x","messages":msgs,"max_tokens":300,"temperature":0.6,"reasoning_effort":"low"}).encode()
    t0 = time.time()
    try:
        r = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8099/v1/chat/completions", body, {"Content-Type":"application/json"}), timeout=900))
    except Exception as e:
        print(f"step {i}: ERROR {e}", flush=True); sys.exit(1)
    u = r.get("usage", {}); c = (r["choices"][0]["message"].get("content") or "")
    msgs.append({"role":"assistant","content":c})
    print(f"step {i}: prompt {u.get('prompt_tokens')} gen {u.get('completion_tokens')} in {time.time()-t0:.0f}s ok", flush=True)
print("STRESS OK")
