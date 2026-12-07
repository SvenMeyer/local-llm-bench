"""Claude Code adapter for the Pi task sandbox. Local addition (2026-12-06).

Runs ``claude -p --output-format stream-json`` in the same container, behind the
same restricted inference proxy, as the Pi harness, so the workspace, grading and
isolation are identical and only the agent differs. Enabled with
``BENCHKIT_AGENT=claude``. The proxy runs in Anthropic mode
(``BENCHKIT_PROXY_MODE=anthropic``, set here) and forwards the Messages API to a
host-side auth proxy (AI-Runtime/claude-auth-proxy.py) that adds the user's Claude
login, so no credential enters the sandbox. When the subscription window is used
up, that proxy holds requests until the reset and logs the frozen interval; the
task timeout counts only time outside those intervals.

Settings:
- ``BENCHKIT_CLAUDE_BIN``: host path of the claude executable (copied in).
- ``BENCHKIT_CLAUDE_MODEL`` (default claude-opus-5-5), ``BENCHKIT_CLAUDE_EFFORT`` (high).
- ``BENCHKIT_CLAUDE_FREEZE_FILE`` (optional): JSONL of {"start", "end"} freeze
  intervals written by the auth proxy.
- ``BENCHKIT_CLAUDE_ARGS`` (optional): extra arguments, split on whitespace.
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from benchkit.client import GenerationUpdate
from benchkit.evaluation import EvaluationResult, combine_attempts, repair_message
from benchkit.pi_agent import PiAgentRunner
from benchkit.sandbox import DockerTaskEnvironment, _run

CLAUDE_PATH = "/home/node/.local/bin/claude"


def enabled() -> bool:
    on = os.environ.get("BENCHKIT_AGENT", "pi").strip().lower() == "claude"
    if on:
        os.environ["BENCHKIT_PROXY_MODE"] = "anthropic"
    return on


def frozen_seconds(since: float, now: float) -> float:
    """Seconds of [since, now] (wall clock) spent in auth-proxy freeze intervals."""
    path = os.environ.get("BENCHKIT_CLAUDE_FREEZE_FILE", "")
    if not path:
        return 0.0
    total = 0.0
    with contextlib.suppress(OSError), open(path, encoding="utf-8") as handle:
        for line in handle:
            with contextlib.suppress(ValueError, TypeError, AttributeError, KeyError):
                record = json.loads(line)
                start = float(record["start"])
                end = float(record.get("end") or now)
                total += max(0.0, min(end, now) - max(start, since))
    return total


def _block_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            str(part.get("text") or "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    return ""


@dataclass
class _ClaudeTrace:
    """Normalize Claude Code stream-json events into BenchKit's generation shape."""

    final_response: str = ""
    thinking_parts: list[str] = field(default_factory=list)
    output_tokens: int = 0
    input_tokens: int = 0
    cache_read_tokens: int = 0
    turns: int = 0
    tool_calls_started: int = 0
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    done_reason: str = "stop"
    generation_time_s: float = 0.0
    status: str = ""
    cost_usd: float = 0.0
    call_usage: list[dict[str, Any]] = field(default_factory=list)
    _usage_by_id: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    _pending: dict[str, tuple[dict[str, Any], float]] = field(
        default_factory=dict, repr=False
    )

    def handle(self, event: dict[str, Any]) -> tuple[str, str]:
        kind = event.get("type")
        thinking_delta = text_delta = ""
        now = time.perf_counter()
        if kind == "assistant":
            message = event.get("message") or {}
            message_id = str(message.get("id") or len(self._usage_by_id))
            usage = message.get("usage") or {}
            if usage:
                self._usage_by_id[message_id] = {
                    "input": int(usage.get("input_tokens") or 0),
                    "cacheRead": int(usage.get("cache_read_input_tokens") or 0),
                    "cacheWrite": int(usage.get("cache_creation_input_tokens") or 0),
                    "output": int(usage.get("output_tokens") or 0),
                    "stop": str(message.get("stop_reason") or ""),
                }
            for block in message.get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "thinking" and block.get("thinking"):
                    self.thinking_parts.append(str(block["thinking"]))
                    thinking_delta += str(block["thinking"])
                elif block.get("type") == "text" and block.get("text"):
                    text_delta += str(block["text"])
                    self.final_response = str(block["text"])
                elif block.get("type") == "tool_use":
                    self.tool_calls_started += 1
                    entry = {
                        "name": str(block.get("name") or ""),
                        "arguments": block.get("input") or {},
                        "is_error": False,
                        "duration_s": 0.0,
                    }
                    self.tool_trace.append(entry)
                    self._pending[str(block.get("id") or "")] = (entry, now)
        elif kind == "user":
            message = event.get("message") or {}
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    continue
                pending = self._pending.pop(str(block.get("tool_use_id") or ""), None)
                if pending is None:
                    continue
                entry, began = pending
                entry["is_error"] = bool(block.get("is_error"))
                entry["duration_s"] = round(now - began, 3)
                text = _block_text(block.get("content"))
                if text:
                    entry["output_truncated"] = len(text) > 8000
                    entry["output"] = text[-8000:]
        elif kind == "result":
            self.status = str(event.get("subtype") or "done")
            if event.get("result"):
                self.final_response = str(event["result"])
            self.cost_usd = float(event.get("total_cost_usd") or 0.0)
            self.generation_time_s = float(event.get("duration_api_ms") or 0) / 1000
            if event.get("is_error") or self.status != "success":
                self.done_reason = self.status
        self.call_usage = list(self._usage_by_id.values())
        self.turns = len(self.call_usage)
        self.input_tokens = sum(
            c["input"] + c["cacheRead"] + c["cacheWrite"] for c in self.call_usage
        )
        self.cache_read_tokens = sum(c["cacheRead"] for c in self.call_usage)
        self.output_tokens = sum(c["output"] for c in self.call_usage)
        return thinking_delta, text_delta


@dataclass
class ClaudeAgentRunner(PiAgentRunner):
    """Run Claude Code in the Pi sandbox image instead of the Pi agent."""

    @property
    def version(self) -> str:
        binary = os.environ.get("BENCHKIT_CLAUDE_BIN", "")
        version = os.path.basename(os.path.realpath(binary)) if binary else ""
        return f"claude-code {version}".strip()

    def _install(self, environment: DockerTaskEnvironment) -> None:
        binary = os.path.realpath(os.environ["BENCHKIT_CLAUDE_BIN"])
        docker, name = environment.docker, environment.container_name
        _run([docker, "exec", name, "mkdir", "-p", os.path.dirname(CLAUDE_PATH)])
        _run([docker, "cp", binary, f"{name}:{CLAUDE_PATH}"], timeout=300)

    def _command(self, environment: DockerTaskEnvironment, attempt: int) -> list[str]:
        env = {
            "ANTHROPIC_BASE_URL": "http://inference:8080",
            # placeholder: the host auth proxy swaps in the real token
            "CLAUDE_CODE_OAUTH_TOKEN": "benchkit-sandbox",
            "API_TIMEOUT_MS": "25000000",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "DISABLE_AUTOUPDATER": "1",
            "DISABLE_TELEMETRY": "1",
            "DISABLE_ERROR_REPORTING": "1",
            "CLAUDE_CODE_MAX_RETRIES": "20",
        }
        command = [environment.docker, "exec", "--interactive"]
        for key, value in env.items():
            command.extend(["--env", f"{key}={value}"])
        command += [
            "--workdir",
            environment.workdir,
            environment.container_name,
            CLAUDE_PATH,
            "-p",
            "--output-format",
            "stream-json",
            "--verbose",
            "--model",
            os.environ.get("BENCHKIT_CLAUDE_MODEL", "claude-opus-5-5"),
            "--effort",
            os.environ.get("BENCHKIT_CLAUDE_EFFORT", "high"),
            "--dangerously-skip-permissions",
            # parity with Pi: no web access (the fix could be looked up upstream)
            "--disallowedTools",
            "WebSearch,WebFetch",
        ]
        command.extend(os.environ.get("BENCHKIT_CLAUDE_ARGS", "").split())
        if attempt:
            command.append("--continue")
        return command

    def generate(
        self,
        model: str,
        prompt: str,
        on_progress=None,
        cancel_event: threading.Event | None = None,
        verifier: Callable[[str], EvaluationResult] | None = None,
        repair_attempts: int = 0,
        workspace_setup: Callable[[DockerTaskEnvironment], None] | None = None,
        workspace_verifier: Callable[
            [DockerTaskEnvironment, list[dict[str, Any]]], EvaluationResult
        ]
        | None = None,
        repair_prompt_builder: Callable[[str, int, int], str] | None = None,
    ) -> dict:
        self.prepare()
        started = time.perf_counter()
        wall_started = time.time()
        try:
            timeout = max(0.1, float(os.environ.get("BENCHKIT_PI_TIMEOUT", "900")))
        except ValueError:
            timeout = 900.0
        generation_results: list[dict] = []
        attempts: list[tuple[dict, EvaluationResult]] = []
        feedback_sent: list[str] = []
        verification_time = 0.0
        timed_out = cancelled = False
        frozen_total = 0.0

        with DockerTaskEnvironment(
            self.client, model, self.image, owner_id=self.owner_id
        ) as environment:
            if workspace_setup is not None:
                workspace_setup(environment)
            self._install(environment)
            message = prompt
            for attempt in range(max(0, repair_attempts) + 1):
                trace = _ClaudeTrace()
                stderr_parts: list[str] = []
                events: queue.Queue[dict[str, Any] | None] = queue.Queue()
                turn_started = time.perf_counter()
                process = subprocess.Popen(
                    self._command(environment, attempt),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                )
                assert process.stdin and process.stdout and process.stderr
                process.stdin.write(message)
                process.stdin.close()

                def read_stdout(stream=process.stdout, sink=events) -> None:
                    for line in stream:
                        with contextlib.suppress(json.JSONDecodeError):
                            sink.put(json.loads(line))
                    sink.put(None)

                def read_stderr(stream=process.stderr, parts=stderr_parts) -> None:
                    for line in stream:
                        parts.append(line)
                        if sum(map(len, parts)) > 16000:
                            del parts[: len(parts) // 2]

                threading.Thread(target=read_stdout, daemon=True).start()
                threading.Thread(target=read_stderr, daemon=True).start()
                last_freeze_check = 0.0
                try:
                    while True:
                        now = time.perf_counter()
                        if now - last_freeze_check > 5:
                            frozen_total = frozen_seconds(wall_started, time.time())
                            last_freeze_check = now
                        elapsed = now - started - frozen_total
                        if cancel_event is not None and cancel_event.is_set():
                            cancelled = True
                            break
                        if elapsed >= timeout:
                            timed_out = True
                            break
                        try:
                            event = events.get(timeout=0.1)
                        except queue.Empty:
                            continue
                        if event is None:
                            break
                        thinking_delta, text_delta = trace.handle(event)
                        if on_progress is not None and (thinking_delta or text_delta):
                            on_progress(
                                GenerationUpdate(
                                    thinking=thinking_delta,
                                    response=text_delta,
                                    elapsed_s=elapsed,
                                    reasoning_channel_seen=bool(trace.thinking_parts),
                                    attempt=attempt,
                                )
                            )
                finally:
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            with contextlib.suppress(subprocess.TimeoutExpired):
                                process.wait(timeout=5)
                    # docker exec does not forward the kill; the container belongs
                    # to this task only, so stop everything but PID 1 before grading.
                    _run(
                        [
                            environment.docker,
                            "exec",
                            environment.container_name,
                            "sh",
                            "-c",
                            "for p in /proc/[0-9]*; do pid=$(basename $p); "
                            '[ "$pid" = 1 ] || [ "$pid" = "$$" ] || kill -9 "$pid" '
                            "2>/dev/null; done; true",
                        ],
                        check=False,
                        timeout=30,
                    )
                frozen_total = frozen_seconds(wall_started, time.time())
                turn_elapsed = time.perf_counter() - turn_started
                if on_progress is not None and not cancelled:
                    on_progress(
                        GenerationUpdate(
                            elapsed_s=time.perf_counter() - started,
                            reasoning_channel_seen=bool(trace.thinking_parts),
                            done=True,
                            attempt=attempt,
                        )
                    )
                error = "".join(stderr_parts).strip()
                if trace.call_usage and trace.call_usage[-1]["stop"] == "max_tokens":
                    trace.done_reason = "length"
                length_exceeded = trace.done_reason in ("length", "max_tokens")
                if not trace.status and not (cancelled or timed_out):
                    raise RuntimeError(
                        "claude exited without a result: "
                        + (error[-2000:] or "no result event")
                    )
                thinking = "\n\n".join(trace.thinking_parts)
                generation = {
                    "thinking": thinking,
                    "response": trace.final_response,
                    "trace_status": (
                        "observed"
                        if thinking
                        else "available_empty"
                        if trace.turns
                        else "unavailable"
                    ),
                    "tok_s": (
                        trace.output_tokens / trace.generation_time_s
                        if trace.generation_time_s > 0
                        else 0.0
                    ),
                    "eval_count": trace.output_tokens,
                    "eval_duration_ns": int(trace.generation_time_s * 1e9),
                    "response_time_s": turn_elapsed,
                    "frozen_s": round(frozen_total, 1),
                    "cost_usd_equivalent": trace.cost_usd,
                    "done_reason": (
                        "cancelled"
                        if cancelled
                        else "timeout"
                        if timed_out
                        else trace.done_reason
                    ),
                    "timed_out": timed_out,
                    "timeout_s": timeout,
                    "cancelled": cancelled,
                    "length_exceeded": length_exceeded,
                    "harness": "pi",
                    "harness_version": self.version,
                    "input_tokens": trace.input_tokens,
                    "model_turns": trace.turns,
                    "tool_calls": trace.tool_calls_started,
                    "tool_trace": trace.tool_trace,
                    "call_usage": trace.call_usage,
                    "workspace_evaluated": workspace_verifier is not None,
                    "pi_scaffold": {"agent": self.version},
                }
                generation_results.append(generation)
                active_verifier = (
                    (
                        lambda _response, current=trace: workspace_verifier(
                            environment, current.tool_trace
                        )
                    )
                    if workspace_verifier is not None
                    else verifier
                )
                if active_verifier is None:
                    break
                terminal = cancelled or timed_out or length_exceeded
                verification_started = time.perf_counter()
                evaluation = (
                    EvaluationResult(score=0.0)
                    if cancelled or (terminal and workspace_verifier is None)
                    else active_verifier(trace.final_response)
                )
                verification_time += time.perf_counter() - verification_started
                attempts.append((generation, evaluation))
                if terminal or evaluation.passed or evaluation.error:
                    break
                if attempt >= repair_attempts:
                    break
                feedback_sent.append(evaluation.feedback)
                builder = repair_prompt_builder or repair_message
                message = builder(evaluation.feedback, attempt + 1, repair_attempts)

            if generation_results:
                generation_results[-1]["upstream_calls"] = environment.upstream_calls()

        elapsed = time.perf_counter() - started
        accounted = sum(
            float(g.get("response_time_s") or 0.0) for g in generation_results
        )
        generation_results[-1]["response_time_s"] += max(
            0.0, elapsed - accounted - verification_time
        )
        if verifier is None and workspace_verifier is None:
            return generation_results[-1]
        return combine_attempts(attempts, feedback_sent)
