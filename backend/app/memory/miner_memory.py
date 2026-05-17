"""Three-layer memory system for MinerAgent.

Short-term: Last N rounds with full message chains (tool calls + results)
Mid-term: Compressed summaries of older rounds
Long-term: User preferences from DATAMINER_PREFERENCES.md
"""

from __future__ import annotations
import json
import time
from collections import deque
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

from app.config import MAX_SHORT_TERM_ROUNDS, MAX_CONTEXT_TOKENS, COMPRESSION_THRESHOLD


@dataclass
class ExecutionStep:
    """A single tool execution step within a round."""
    tool_name: str
    tool_args: dict[str, Any]
    result_summary: str = ""
    tool_call_id: str = ""
    success: bool = True
    timestamp: float = field(default_factory=time.time)

    def to_summary_text(self) -> str:
        status = "OK" if self.success else "FAILED"
        return f"  - {self.tool_name}: {status} | {self.result_summary[:200]}"


@dataclass
class RoundHistory:
    """A complete conversation round: query → tool chain → response."""
    query: str
    steps: list[ExecutionStep] = field(default_factory=list)
    response: str = ""
    round_messages: list[dict] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)

    def to_summary_text(self) -> str:
        parts = [f"Q: {self.query[:200]}"]
        for step in self.steps:
            parts.append(step.to_summary_text())
        if self.response:
            resp_short = self.response[:300] + "..." if len(self.response) > 300 else self.response
            parts.append(f"A: {resp_short}")
        return "\n".join(parts)


class MinerMemory:
    """Three-layer memory manager with full message chain support."""

    def __init__(self, session_dir: str | Path):
        self.session_dir = Path(session_dir)
        self._short_term: deque[RoundHistory] = deque()
        self._mid_term_text: str = ""
        self._long_term_text: str = ""
        self._current_round: RoundHistory | None = None
        self._max_short_term = MAX_SHORT_TERM_ROUNDS
        self._max_context_tokens = MAX_CONTEXT_TOKENS
        self._compression_threshold = COMPRESSION_THRESHOLD
        self._needs_compression = False

    def start_new_round(self, query: str):
        if self._current_round and not self._current_round.response:
            self._current_round.response = "[incomplete]"
            self._push_round(self._current_round)
        self._current_round = RoundHistory(query=query)

    def add_step(self, tool_name: str, tool_args: dict, result_summary: str,
                 tool_call_id: str = "", success: bool = True):
        if self._current_round:
            self._current_round.steps.append(
                ExecutionStep(
                    tool_name=tool_name, tool_args=tool_args,
                    result_summary=result_summary,
                    tool_call_id=tool_call_id, success=success,
                )
            )

    def set_round_messages(self, messages: list[dict]):
        """Store the complete message chain for the current round."""
        if self._current_round:
            self._current_round.round_messages = self._sanitize_for_storage(messages)

    def complete_round(self, response: str):
        if self._current_round:
            self._current_round.response = response
            self._push_round(self._current_round)
            self._current_round = None

    def _push_round(self, round_hist: RoundHistory):
        self._short_term.append(round_hist)
        while len(self._short_term) > self._max_short_term:
            oldest = self._short_term.popleft()
            summary = oldest.to_summary_text()
            if self._mid_term_text:
                self._mid_term_text += "\n---\n" + summary
            else:
                self._mid_term_text = summary
            self._check_compression()

    def _check_compression(self):
        total_tokens = self._estimate_tokens(self._mid_term_text)
        threshold = int(self._max_context_tokens * self._compression_threshold * 0.3)
        if total_tokens > threshold:
            self._needs_compression = True

    def get_short_term_messages(self) -> list[dict]:
        """Reconstruct OpenAI-format messages from short-term rounds.

        Most recent round: full tool results preserved.
        Older rounds: tool results pruned for context efficiency.
        """
        rounds = list(self._short_term)
        if not rounds:
            return []

        all_messages: list[dict] = []
        for i, rh in enumerate(rounds):
            is_latest = (i == len(rounds) - 1)

            if rh.round_messages:
                for msg in rh.round_messages:
                    if is_latest:
                        all_messages.append(msg)
                    else:
                        all_messages.append(self._prune_message(msg))
            else:
                all_messages.append({"role": "user", "content": rh.query})
                if rh.response:
                    all_messages.append({"role": "assistant", "content": rh.response})

        return all_messages

    def get_mid_term_text(self) -> str:
        return self._mid_term_text

    def get_long_term_text(self) -> str:
        return self._long_term_text

    @property
    def needs_compression(self) -> bool:
        return self._needs_compression

    def prune_old_tool_results(self):
        """Zero-cost context reduction: clear old tool result content in short-term
        rounds while preserving structure. Run before expensive LLM compaction."""
        rounds = list(self._short_term)
        if len(rounds) < 2:
            return
        for rh in rounds[:-1]:
            for i, msg in enumerate(rh.round_messages):
                if msg.get("role") == "tool":
                    content = msg.get("content", "")
                    if len(content) > 500:
                        rh.round_messages[i] = {
                            **msg,
                            "content": content[:200] + "\n[Old tool output cleared to save context]",
                        }

    async def compress_with_llm(self):
        """Two-phase context reduction: prune first (free), then LLM compact if still needed."""
        self.prune_old_tool_results()

        if not self._mid_term_text or not self._needs_compression:
            return

        if self._estimate_tokens(self._mid_term_text) < 2000:
            self._needs_compression = False
            return

        from app.llm import simple_ask
        from app.agent.prompts import COMPRESSION_PROMPT

        prompt = COMPRESSION_PROMPT.format(memory_text=self._mid_term_text)
        try:
            compressed = await simple_ask(prompt)
            if compressed and len(compressed) < len(self._mid_term_text):
                self._mid_term_text = compressed
                self._needs_compression = False
        except Exception:
            pass

    @staticmethod
    def _sanitize_for_storage(messages: list[dict]) -> list[dict]:
        """Strip base64 images before persisting."""
        result = []
        for msg in messages:
            msg = dict(msg)
            if msg.get("role") == "user" and isinstance(msg.get("content"), list):
                text_parts = [
                    p.get("text", "") for p in msg["content"]
                    if p.get("type") == "text"
                ]
                msg["content"] = "\n".join(text_parts).strip()
            result.append(msg)
        return result

    @staticmethod
    def _prune_message(msg: dict) -> dict:
        """Prune a message from an older round to save context tokens."""
        msg = dict(msg)

        if msg.get("role") == "tool":
            content = msg.get("content", "")
            if len(content) > 2000:
                msg["content"] = content[:2000] + "\n...[pruned for context]"

        elif msg.get("role") == "assistant" and msg.get("tool_calls"):
            tool_calls = []
            for tc in msg["tool_calls"]:
                tc = dict(tc)
                func = dict(tc.get("function", {}))
                args_str = func.get("arguments", "")
                if len(args_str) > 500:
                    try:
                        args = json.loads(args_str)
                        if "code" in args:
                            lines = args["code"].split("\n")
                            args["code"] = "\n".join(lines[:10]) + "\n# ...[pruned]"
                        func["arguments"] = json.dumps(args, ensure_ascii=False)
                    except (json.JSONDecodeError, TypeError):
                        func["arguments"] = args_str[:500] + "...[pruned]"
                tc["function"] = func
                tool_calls.append(tc)
            msg["tool_calls"] = tool_calls

        return msg

    def _load_long_term(self):
        prefs_file = self.session_dir / "DATAMINER_PREFERENCES.md"
        if prefs_file.exists():
            self._long_term_text = prefs_file.read_text(encoding="utf-8")
        else:
            self._long_term_text = ""

    def save(self):
        data = {
            "short_term": [
                {
                    "query": r.query,
                    "response": r.response,
                    "timestamp": r.timestamp,
                    "steps": [asdict(s) for s in r.steps],
                    "round_messages": r.round_messages,
                }
                for r in self._short_term
            ],
            "mid_term_text": self._mid_term_text,
        }
        path = self.session_dir / "memory.json"
        path.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")

    def load(self):
        path = self.session_dir / "memory.json"
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self._mid_term_text = data.get("mid_term_text", "")
                self._short_term = deque()
                for rd in data.get("short_term", []):
                    rh = RoundHistory(
                        query=rd["query"],
                        response=rd.get("response", ""),
                        timestamp=rd.get("timestamp", time.time()),
                    )
                    for sd in rd.get("steps", []):
                        rh.steps.append(ExecutionStep(
                            tool_name=sd["tool_name"],
                            tool_args=sd["tool_args"],
                            result_summary=sd.get("result_summary", ""),
                            tool_call_id=sd.get("tool_call_id", ""),
                            success=sd.get("success", True),
                            timestamp=sd.get("timestamp", time.time()),
                        ))
                    rh.round_messages = rd.get("round_messages", [])
                    self._short_term.append(rh)
            except (json.JSONDecodeError, KeyError):
                pass
        self._load_long_term()

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        return len(text) // 4
