"""Claude API access: structured calls, a tool-using agent loop, transcripts and token accounting.

Every request streams (long thinking + long outputs would otherwise hit HTTP timeouts), uses
adaptive thinking with an explicit effort, server-side refusal fallbacks, and prompt caching
on the large repository context that every stage shares.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, TypeVar

import anthropic
from pydantic import BaseModel

from .config import ModelConfig

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 64000

# USD per million tokens; used only for the cost estimate in the run report.
PRICES = {
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_write": 5.0, "cache_read": 0.20},
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_write": 2.5, "cache_read": 0.10},
}

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


class Refused(LLMError):
    pass


@dataclass
class UsageLedger:
    """Token totals per stage, shared by all threads."""

    rows: dict[str, dict[str, int]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, stage: str, usage: Any) -> None:
        with self._lock:
            row = self.rows.setdefault(stage, {"requests": 0, "input": 0, "output": 0, "cache_write": 0, "cache_read": 0})
            row["requests"] += 1
            row["input"] += getattr(usage, "input_tokens", 0) or 0
            row["output"] += getattr(usage, "output_tokens", 0) or 0
            row["cache_write"] += getattr(usage, "cache_creation_input_tokens", 0) or 0
            row["cache_read"] += getattr(usage, "cache_read_input_tokens", 0) or 0

    def cost(self, model: str) -> float:
        p = PRICES.get(model)
        if not p:
            return float("nan")
        total = 0.0
        for row in self.rows.values():
            total += sum(row[k] * p[k] for k in ("input", "output", "cache_write", "cache_read")) / 1e6
        return round(total, 2)


def text_of(content: list) -> str:
    return "\n".join(b.text for b in content if getattr(b, "type", None) == "text")


class LLM:
    def __init__(self, cfg: ModelConfig, log_dir: Path):
        self.cfg = cfg
        self.model = cfg.name
        self.client = anthropic.Anthropic(max_retries=6, timeout=900.0)
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.ledger = UsageLedger()
        self._n = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------ plumbing
    def _log(self, label: str, record: dict) -> None:
        with self._lock:
            self._n += 1
            n = self._n
        (self.log_dir / f"{n:04d}-{label}.json").write_text(json.dumps(record, indent=1, default=str))

    def _stream(self, stage: str, **kwargs):
        kwargs.setdefault("model", self.model)
        kwargs.setdefault("max_tokens", MAX_TOKENS)
        kwargs.setdefault("betas", [FALLBACK_BETA])
        kwargs.setdefault("fallbacks", "default")
        kwargs.setdefault("cache_control", {"type": "ephemeral"})
        t0 = time.time()
        with self.client.beta.messages.stream(**kwargs) as stream:
            msg = stream.get_final_message()
        self.ledger.add(stage, msg.usage)
        if msg.stop_reason == "refusal":
            details = getattr(msg, "stop_details", None)
            raise Refused(f"model declined ({getattr(details, 'category', None)}): {getattr(details, 'explanation', '')}")
        return msg, round(time.time() - t0, 1)

    @staticmethod
    def system(*blocks: str, cache_first: bool = True) -> list[dict]:
        """System prompt blocks; the first (large, shared repository context) is cached."""
        out = []
        for i, b in enumerate(blocks):
            block = {"type": "text", "text": b}
            if i == 0 and cache_first:
                block["cache_control"] = {"type": "ephemeral"}
            out.append(block)
        return out

    # ---------------------------------------------------------- structured
    def structured(self, stage: str, system: list[dict], prompt: str, schema: type[T], effort: str) -> T:
        msg, secs = self._stream(
            stage,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            output_config={"effort": effort},
        )
        parsed = getattr(msg, "parsed_output", None)
        if parsed is None:
            parsed = schema.model_validate_json(text_of(msg.content))
        self._log(stage, {"stage": stage, "seconds": secs, "stop_reason": msg.stop_reason,
                          "usage": msg.usage.model_dump(), "prompt": prompt[:20000],
                          "output": parsed.model_dump(mode="json")})
        return parsed

    def text(self, stage: str, system: list[dict], prompt: str, effort: str) -> str:
        msg, secs = self._stream(
            stage, system=system, messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort},
        )
        out = text_of(msg.content)
        self._log(stage, {"stage": stage, "seconds": secs, "stop_reason": msg.stop_reason,
                          "usage": msg.usage.model_dump(), "prompt": prompt[:20000], "output": out})
        return out

    # --------------------------------------------------------------- agent
    def agent(self, stage: str, system: list[dict], tools: list[dict],
              handlers: dict[str, Callable[[dict], tuple[str, bool]]], effort: str,
              transcript: Path) -> "AgentSession":
        return AgentSession(self, stage, system, tools, handlers, effort, transcript)


class AgentSession:
    """A manual tool-use loop whose conversation survives between `run` calls, so the
    pipeline can send verification feedback into the same session."""

    def __init__(self, llm: LLM, stage: str, system: list[dict], tools: list[dict],
                 handlers: dict[str, Callable[[dict], tuple[str, bool]]], effort: str, transcript: Path):
        self.llm, self.stage, self.system, self.tools = llm, stage, system, tools
        self.handlers, self.effort, self.transcript = handlers, effort, transcript
        self.messages: list[dict] = []
        self.turns = 0
        transcript.parent.mkdir(parents=True, exist_ok=True)

    def _record(self, kind: str, data: Any) -> None:
        with open(self.transcript, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": round(time.time(), 1), "kind": kind, "data": data}, default=str) + "\n")

    def run(self, user_text: str, max_turns: int) -> str:
        self.messages.append({"role": "user", "content": user_text})
        self._record("user", user_text)
        for _ in range(max_turns):
            self.turns += 1
            msg, secs = self.llm._stream(
                self.stage, system=self.system, tools=self.tools, messages=self.messages,
                output_config={"effort": self.effort},
            )
            self.messages.append({"role": "assistant", "content": msg.content})
            said = text_of(msg.content)
            if said:
                self._record("assistant", said)
            tool_uses = [b for b in msg.content if getattr(b, "type", None) == "tool_use"]

            if msg.stop_reason == "max_tokens":
                results = [{"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                            "content": "Your reply hit the output limit before this call was complete; it was not run. Make smaller edits."}
                           for b in tool_uses]
                note = {"type": "text", "text": "Your last reply was cut off by the output limit. Continue, using smaller steps."}
                self.messages.append({"role": "user", "content": results + [note]})
                self._record("system", "max_tokens; asked to continue")
                continue
            if not tool_uses:
                return said

            results = []
            for b in tool_uses:
                handler = self.handlers.get(b.name)
                inp = b.input if isinstance(b.input, dict) else {}
                if handler is None:
                    out, is_error = f"Unknown tool {b.name}", True
                else:
                    try:
                        out, is_error = handler(inp)
                    except Exception as exc:  # a broken tool call must not end the run
                        out, is_error = f"Tool error: {type(exc).__name__}: {exc}", True
                self._record("tool", {"name": b.name, "input": _short(inp), "is_error": is_error, "output": out[:3000]})
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out, "is_error": is_error})
            self.messages.append({"role": "user", "content": results})
        raise LLMError(f"agent did not finish within {max_turns} turns")


def _short(inp: dict) -> dict:
    return {k: (v[:400] + "…" if isinstance(v, str) and len(v) > 400 else v) for k, v in inp.items()}
