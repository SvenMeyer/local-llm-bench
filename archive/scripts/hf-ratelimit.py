#!/usr/bin/python
"""Run the hf CLI with a global download cap (token bucket on socket/SSL reads).
Usage: HF_RATE_BYTES=5000000 hf-ratelimit.py download ...   (Xet disabled so bytes flow through Python sockets)"""
import os, socket, ssl, sys, threading, time
RATE = float(os.environ.get("HF_RATE_BYTES", "5000000"))   # 40 Mbit/s = 5,000,000 B/s
BURST = RATE / 4
_lock = threading.Lock(); _tokens = [BURST]; _last = [time.monotonic()]
def _take(n):
    while True:
        with _lock:
            now = time.monotonic()
            _tokens[0] = min(BURST, _tokens[0] + (now - _last[0]) * RATE); _last[0] = now
            if _tokens[0] >= n or _tokens[0] >= BURST:
                _tokens[0] -= n; return
            wait = (min(n, BURST) - _tokens[0]) / RATE
        time.sleep(wait)
def _wrap(cls, name, idx_size):
    orig = getattr(cls, name)
    def f(self, *a, **k):
        # cap the request size so a single call can't exceed the bucket
        a = list(a)
        if len(a) > idx_size and isinstance(a[idx_size], int) and a[idx_size] > 65536: a[idx_size] = 65536
        r = orig(self, *a, **k)
        n = r if isinstance(r, int) else len(r)
        if n: _take(n)
        return r
    setattr(cls, name, f)
_wrap(ssl.SSLSocket, "recv", 0); _wrap(ssl.SSLSocket, "read", 0); _wrap(ssl.SSLSocket, "recv_into", 1)
os.environ["HF_HUB_DISABLE_XET"] = "1"
from huggingface_hub.cli.hf import main
sys.argv[0] = "hf"
sys.exit(main())
