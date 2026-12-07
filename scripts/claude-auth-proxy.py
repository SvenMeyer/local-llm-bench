#!/usr/bin/env python3
"""Host-side auth proxy for the BenchKit Claude Code agent (claude_agent.py). 2026-12-06.

The sandbox proxy (BENCHKIT_PROXY_MODE=anthropic) forwards /v1/messages here; this adds the
user's current Claude login (read from ~/.claude/.credentials.json on every request, never
written or refreshed here except by running the host claude CLI) and forwards to
api.anthropic.com. So no credential enters the sandbox.

Subscription window used up (HTTP 429 with a usage-limit rejection): the request is held
until the reset time, then retried; the frozen interval is appended to FREEZE_FILE so the
runner can leave it out of the task timeout. Short 429s (retry-after <= 120 s) and other
errors pass through to the CLI, which retries on its own.

Usage: claude-auth-proxy.py BIND_IP PORT MODEL FREEZE_FILE LOG_FILE
Only clients from BIND_IP or 127.0.0.1 are served (rootless podman reaches the host from
the host's own LAN address).
"""

import http.client
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BIND, PORT, MODEL, FREEZE_FILE, LOG_FILE = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
CREDS = os.path.expanduser("~/.claude/.credentials.json")
UPSTREAM = "api.anthropic.com"
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
       "transfer-encoding", "upgrade", "host", "authorization", "x-api-key", "content-length"}
REFRESH_LOCK = threading.Lock()
FREEZE_LOCK = threading.Lock()
FREEZE = {"until": 0.0, "start": None}


def log(**rec):
    rec["t"] = round(time.time(), 3)
    rec["ts"] = time.strftime("%H:%M:%S")
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(rec) + "\n")


def token():
    with open(CREDS) as f:
        o = json.load(f)["claudeAiOauth"]
    if o.get("expiresAt", 0) / 1000 - time.time() < 900:
        refresh()
        with open(CREDS) as f:
            o = json.load(f)["claudeAiOauth"]
    return o["accessToken"]


def refresh():
    # The host CLI refreshes and stores the token itself (same path as the user's sessions).
    with REFRESH_LOCK:
        with open(CREDS) as f:
            if json.load(f)["claudeAiOauth"].get("expiresAt", 0) / 1000 - time.time() > 900:
                return
        r = subprocess.run(["claude", "-p", "Reply with OK", "--model", "haiku"], capture_output=True,
                           text=True, timeout=180, stdin=subprocess.DEVNULL, cwd="/tmp")
        log(event="refresh", rc=r.returncode, out=(r.stdout or r.stderr)[-200:])


def freeze_until(reset):
    """Mark the freeze (shared by all request threads) and sleep until reset."""
    with FREEZE_LOCK:
        if FREEZE["start"] is None:
            FREEZE["start"] = time.time()
            log(event="freeze_start", reset=reset, reset_hms=time.strftime("%H:%M:%S", time.localtime(reset)))
        FREEZE["until"] = max(FREEZE["until"], reset)
    while time.time() < FREEZE["until"]:
        time.sleep(min(30, max(1, FREEZE["until"] - time.time())))


def end_freeze():
    with FREEZE_LOCK:
        if FREEZE["start"] is not None:
            with open(FREEZE_FILE, "a") as f:
                f.write(json.dumps({"start": FREEZE["start"], "end": time.time()}) + "\n")
            log(event="freeze_end", frozen_s=round(time.time() - FREEZE["start"]))
            FREEZE["start"] = None


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _plain(self, code, body, ctype="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _allowed(self):
        return self.client_address[0] in (BIND, "127.0.0.1")

    def do_GET(self):
        if not self._allowed():
            return self._plain(403, b"forbidden")
        if self.path.split("?")[0] in ("/v1/models", "/models"):
            return self._plain(200, json.dumps({"object": "list", "data": [{"id": MODEL, "object": "model"}]}).encode(), "application/json")
        if self.path == "/health":
            return self._plain(200, b'{"status":"ok"}', "application/json")
        self._plain(404, b"not found")

    def do_POST(self):
        if not self._allowed():
            return self._plain(403, b"forbidden")
        route = self.path.split("?")[0]
        if route not in ("/v1/messages", "/v1/messages/count_tokens"):
            return self._plain(404, b"route unavailable")
        body = self.rfile.read(int(self.headers.get("content-length", "0") or 0))
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        beta = headers.get("anthropic-beta", "")
        if "oauth-2025-04-20" not in beta:
            headers["anthropic-beta"] = ",".join(x for x in (beta, "oauth-2025-04-20") if x)
        try:
            model = json.loads(body or b"{}").get("model")
        except ValueError:
            model = None
        for attempt in range(1000):
            while time.time() < FREEZE["until"]:
                time.sleep(15)
            headers["Authorization"] = f"Bearer {token()}"
            conn = http.client.HTTPSConnection(UPSTREAM, 443, timeout=900)
            t0 = time.time()
            try:
                conn.request("POST", self.path, body=body, headers=headers)
                resp = conn.getresponse()
            except (OSError, http.client.HTTPException) as e:
                conn.close()
                log(event="upstream_error", err=str(e)[:200], model=model)
                if attempt < 5:
                    time.sleep(10 * (attempt + 1))
                    continue
                return self._plain(502, f"upstream error: {e}".encode())
            if resp.status == 401 and attempt < 2:
                data = resp.read(); conn.close()
                log(event="401", body=data[:300].decode("utf-8", "replace"))
                with open(CREDS) as f:
                    pass
                refresh()
                continue
            if resp.status == 429:
                data = resp.read(); conn.close()
                h = {k.lower(): v for k, v in resp.getheaders()}
                status = h.get("anthropic-ratelimit-unified-status", "")
                reset = h.get("anthropic-ratelimit-unified-reset", "")
                retry_after = float(h.get("retry-after", "0") or 0)
                text = data[:400].decode("utf-8", "replace")
                log(event="429", model=model, unified_status=status, reset=reset, retry_after=retry_after, body=text)
                long_limit = status == "rejected" or retry_after > 120 or "limit" in text.lower() and "usage" in text.lower()
                if long_limit:
                    try:
                        until = float(reset) if reset else time.time() + max(retry_after, 600)
                    except ValueError:
                        until = time.time() + 600
                    until = min(until + 60, time.time() + 6 * 3600)
                    freeze_until(until)
                    continue
                # short rate limit: hand it to the CLI (it backs off and retries)
                self.send_response(429)
                for k, v in resp.getheaders():
                    if k.lower() not in HOP:
                        self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)
                self.close_connection = True
                return
            end_freeze()
            self.send_response(resp.status, resp.reason)
            for k, v in resp.getheaders():
                if k.lower() not in HOP:
                    self.send_header(k, v)
            self.send_header("Connection", "close")
            self.end_headers()
            n = 0
            usage = {}
            buf = b""
            try:
                while chunk := resp.read1(65536):
                    self.wfile.write(chunk)
                    self.wfile.flush()
                    n += len(chunk)
                    if len(buf) < 4096:
                        buf += chunk[:4096]
            except OSError as e:
                log(event="stream_cut", err=str(e)[:200])
            finally:
                conn.close()
                self.close_connection = True
            h = {k.lower(): v for k, v in resp.getheaders()}
            log(event="call", route=route, model=model, status=resp.status, bytes=n, s=round(time.time() - t0, 1),
                util5h=h.get("anthropic-ratelimit-unified-5h-utilization"), util7d=h.get("anthropic-ratelimit-unified-7d-utilization"),
                unified=h.get("anthropic-ratelimit-unified-status"), reset=h.get("anthropic-ratelimit-unified-reset"),
                err=buf[:300].decode("utf-8", "replace") if resp.status >= 400 else None)
            return


if __name__ == "__main__":
    log(event="start", bind=BIND, port=PORT, model=MODEL)
    loop = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    threading.Thread(target=loop.serve_forever, daemon=True).start()
    ThreadingHTTPServer((BIND, PORT), H).serve_forever()
