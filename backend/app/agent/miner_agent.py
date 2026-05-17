"""MinerAgent — two-loop ReAct architecture.

Outer loop (run_stream): orchestration
  - Context overflow detection → compaction
  - ask_user → pause and return
  - Doom loop → abort with user message
  - **Intent-without-action detection → force retry**
  - Iteration limit guard

Inner processor (_TurnProcessor): single LLM call
  - Stream content_delta + tool_calls
  - Execute tools with structured error feedback
  - Return control signal: "continue" | "stop" | "compact" | "ask_user" | "doom"
"""

from __future__ import annotations
import asyncio
import json
import logging
import re
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path
from typing import AsyncGenerator, Any

from app.agent.prompts import build_system_prompt
from app.agent.tools import TOOL_SCHEMAS
from app.llm import chat_completion_stream
from app.config import (
    DATA_DIR, ANNOTATIONS_DIR, EXECUTOR_MODE,
    CODE_EXECUTION_TIMEOUT, MAX_DAILY_EXECUTIONS,
)
from app.constants import MAX_AGENT_ITERATIONS, MAX_TOOL_OUTPUT_CHARS
from app.executor import ExecutionResult

logger = logging.getLogger("dataminer.agent")

DOOM_LOOP_THRESHOLD = 3
COMPACTION_WARN_RATIO = 0.8
COMPACTION_CRITICAL_RATIO = 0.9
MAX_INTENT_RETRIES = 2

_TRAILING_COLON = re.compile(r"[：:]\s*$")

_FORCE_ACTION_MSG = (
    "You just said you would take action but did NOT call any tool. "
    "This is NOT allowed. You MUST call execute_code right now to do what you described. "
    "Do NOT repeat your plan — just call the tool immediately."
)


class MinerAgent:

    def __init__(self, session_id: str, user_id: str, role: str = "user"):
        self.session_id = session_id
        self.user_id = user_id
        self.role = role
        self.session_dir = DATA_DIR / user_id / "sessions" / session_id
        self.session_dir.mkdir(parents=True, exist_ok=True)
        (self.session_dir / "outputs").mkdir(exist_ok=True)
        self._memory = None
        self._shared_memory = None
        self._executor = None

    # ── Lazy singletons ──

    def _get_memory(self):
        if self._memory is None:
            from app.memory.miner_memory import MinerMemory
            self._memory = MinerMemory(self.session_dir)
            self._memory.load()
        return self._memory

    def _get_shared(self):
        if self._shared_memory is None:
            from app.memory.shared_memory import SharedMemory
            self._shared_memory = SharedMemory(self.session_dir)
            self._shared_memory.load()
        return self._shared_memory

    def _get_executor(self):
        if self._executor is None:
            libs_dir = Path(__file__).resolve().parent.parent / "executor" / "libs"
            shared_dir = DATA_DIR / self.user_id / "shared"
            global_dir = DATA_DIR / ".global"

            if EXECUTOR_MODE == "docker":
                from app.executor.docker_exec import DockerExecutor
                from app.config import (
                    SANDBOX_IMAGE, SANDBOX_MEM_LIMIT,
                    SANDBOX_CPU_COUNT, SANDBOX_IDLE_TIMEOUT,
                    SANDBOX_NETWORK,
                )
                self._executor = DockerExecutor(
                    session_id=self.session_id,
                    workspace=self.session_dir,
                    shared_dir=shared_dir,
                    global_dir=global_dir,
                    libs_dir=libs_dir,
                    annotations_dir=ANNOTATIONS_DIR,
                    image=SANDBOX_IMAGE,
                    mem_limit=SANDBOX_MEM_LIMIT,
                    cpu_count=SANDBOX_CPU_COUNT,
                    idle_timeout=SANDBOX_IDLE_TIMEOUT,
                    network=SANDBOX_NETWORK,
                )
            else:
                from app.executor.subprocess_exec import SubprocessExecutor
                self._executor = SubprocessExecutor(
                    workspace=self.session_dir,
                    shared_dir=shared_dir,
                    global_dir=global_dir,
                    libs_dir=libs_dir,
                    annotations_dir=ANNOTATIONS_DIR,
                )
        return self._executor

    # ══════════════════════════════════════════════════════════════
    #  OUTER LOOP — orchestration
    # ══════════════════════════════════════════════════════════════

    async def run_stream(
        self, query: str,
    ) -> AsyncGenerator[dict[str, Any], None]:
        memory = self._get_memory()
        shared = self._get_shared()

        if await self._over_daily_limit():
            yield {"type": "error", "message": f"Daily usage limit reached ({MAX_DAILY_EXECUTIONS}). Please try again tomorrow."}
            return

        memory.start_new_round(query)
        messages = self._build_messages(query, memory, shared)
        round_start_idx = len(messages) - 1
        recent_code_hashes: deque[int] = deque(maxlen=10)
        final_content = ""
        intent_retry_count = 0
        iteration = 0

        logger.info("Agent loop started | iterations_max=%d", MAX_AGENT_ITERATIONS)

        for iteration in range(MAX_AGENT_ITERATIONS):
            compaction_result = await self._maybe_compact(messages, memory, shared, query)
            if compaction_result == "rebuilt":
                messages = self._build_messages(query, memory, shared)

            processor = _TurnProcessor(
                agent=self,
                messages=messages,
                recent_code_hashes=recent_code_hashes,
            )
            async for event in processor.stream():
                yield event

            final_content = processor.accumulated_content or final_content

            logger.info(
                "Turn %d result=%s | content_len=%d tool_calls=%d",
                iteration, processor.result,
                len(processor.accumulated_content),
                processor.tool_call_count,
            )

            match processor.result:
                case "stop":
                    if _has_unfulfilled_intent(processor.accumulated_content) and intent_retry_count < MAX_INTENT_RETRIES:
                        intent_retry_count += 1
                        logger.warning(
                            "Intent-without-action detected (retry %d/%d): %s",
                            intent_retry_count, MAX_INTENT_RETRIES,
                            processor.accumulated_content[:200],
                        )
                        messages.append({"role": "assistant", "content": processor.accumulated_content})
                        messages.append({"role": "user", "content": _FORCE_ACTION_MSG})
                        continue
                    break
                case "compact":
                    await self._force_compact(messages, memory, shared, query)
                    messages = self._build_messages(query, memory, shared)
                    continue
                case "ask_user":
                    final_content = final_content or "[Waiting for user choice]"
                    break
                case "doom":
                    yield {
                        "type": "content_delta",
                        "content": (
                            "\n\nI seem to be repeating the same operation. "
                            "Could you try a different approach or provide more details?\n\n"
                            "我似乎在重复同样的操作。能否换一个思路或提供更多信息？"
                        ),
                    }
                    final_content = "[Stuck in loop]"
                    break
                case "continue":
                    intent_retry_count = 0
                    continue
                case "error":
                    break
        else:
            yield {
                "type": "content_delta",
                "content": (
                    "\n\nMax iterations reached. Please review the results or provide further instructions.\n\n"
                    "达到了最大迭代次数。请检查结果或提供进一步指示。"
                ),
            }
            final_content = final_content or "[Max iterations reached]"

        self._capture_round(memory, messages, round_start_idx, final_content)
        memory.complete_round(final_content)
        await self._save(memory, shared)
        logger.info("Agent loop finished | iterations=%d", iteration + 1)

    # ══════════════════════════════════════════════════════════════
    #  Context management
    # ══════════════════════════════════════════════════════════════

    def _build_messages(self, query: str, memory, shared) -> list[dict]:
        system_parts = [build_system_prompt()]

        profiles = shared.get_all_profiles_text()
        if profiles:
            system_parts.append(f"\n## Data Profiles\n{profiles}")

        files_info = shared.get_files_summary()
        if files_info:
            system_parts.append(f"\n## Uploaded Files\n{files_info}")

        workspace_info = shared.get_workspace_summary()
        if workspace_info:
            system_parts.append(f"\n## Output Files\n{workspace_info}")

        mid_term = memory.get_mid_term_text()
        if mid_term:
            system_parts.append(f"\n## Conversation History (Older)\n{mid_term}")

        messages: list[dict] = [{"role": "system", "content": "\n".join(system_parts)}]
        messages.extend(memory.get_short_term_messages())
        messages.append({"role": "user", "content": query})
        return messages

    async def _maybe_compact(
        self, messages: list[dict], memory, shared, query: str,
    ) -> str:
        tokens = _estimate_tokens(messages)
        limit = memory._max_context_tokens

        if tokens <= limit * COMPACTION_WARN_RATIO:
            return "ok"

        logger.warning("Context at %.0f%%, pruning old tool results", tokens / limit * 100)
        memory.prune_old_tool_results()

        rebuilt = self._build_messages(query, memory, shared)
        if _estimate_tokens(rebuilt) > limit * COMPACTION_CRITICAL_RATIO:
            await memory.compress_with_llm()

        return "rebuilt"

    async def _force_compact(
        self, messages: list[dict], memory, shared, query: str,
    ):
        memory.prune_old_tool_results()
        await memory.compress_with_llm()

    def _capture_round(
        self, memory, messages: list[dict],
        round_start_idx: int, final_content: str,
    ):
        round_msgs = list(messages[round_start_idx:])
        last = round_msgs[-1] if round_msgs else None
        if final_content and (
            not last
            or last.get("role") != "assistant"
            or last.get("tool_calls")
        ):
            round_msgs.append({"role": "assistant", "content": final_content})
        memory.set_round_messages(round_msgs)

    async def _save(self, memory, shared):
        if memory.needs_compression:
            await memory.compress_with_llm()
        await asyncio.to_thread(memory.save)
        await asyncio.to_thread(shared.save)

    # ══════════════════════════════════════════════════════════════
    #  Usage tracking
    # ══════════════════════════════════════════════════════════════

    async def _over_daily_limit(self) -> bool:
        if self.role == "admin":
            return False
        try:
            from app.db import get_pool
            pool = get_pool()
            count = await pool.fetchval(
                "SELECT count FROM usage_log WHERE user_id = $1 AND date = CURRENT_DATE",
                self.user_id,
            )
            return (count or 0) >= MAX_DAILY_EXECUTIONS
        except Exception as e:
            logger.warning("Usage check failed, proceeding: %s", e)
            return False

    async def _increment_usage(self):
        try:
            from app.db import get_pool
            pool = get_pool()
            await pool.execute(
                """INSERT INTO usage_log (user_id, date, count)
                   VALUES ($1, CURRENT_DATE, 1)
                   ON CONFLICT (user_id, date)
                   DO UPDATE SET count = usage_log.count + 1""",
                self.user_id,
            )
        except Exception as e:
            logger.warning("Failed to increment usage: %s", e)


# ══════════════════════════════════════════════════════════════════
#  INNER PROCESSOR — handles a single LLM turn
# ══════════════════════════════════════════════════════════════════

class _TurnProcessor:

    __slots__ = (
        "_agent", "_messages", "_recent_hashes",
        "result", "accumulated_content", "tool_call_count",
    )

    def __init__(
        self,
        agent: MinerAgent,
        messages: list[dict],
        recent_code_hashes: deque[int],
    ):
        self._agent = agent
        self._messages = messages
        self._recent_hashes = recent_code_hashes
        self.result: str = "continue"
        self.accumulated_content: str = ""
        self.tool_call_count: int = 0

    async def stream(self) -> AsyncGenerator[dict[str, Any], None]:
        tool_calls: list[dict] = []
        t0 = time.monotonic()

        async for event in chat_completion_stream(self._messages, tools=TOOL_SCHEMAS):
            if event["type"] == "content_delta":
                self.accumulated_content += event["content"]
                yield event
            elif event["type"] == "tool_call":
                tool_calls.append(event)
            elif event["type"] == "error":
                logger.error("LLM error: %s", event.get("message", "unknown"))
                yield {"type": "error", "message": "AI service temporarily unavailable. Please try again."}
                self.result = "error"
                return

        duration = int((time.monotonic() - t0) * 1000)
        self.tool_call_count = len(tool_calls)
        logger.info(
            "LLM response | duration_ms=%d content_len=%d tool_calls=%d",
            duration, len(self.accumulated_content), len(tool_calls),
        )

        if not tool_calls:
            self.result = "stop"
            return

        self._messages.append(_build_assistant_msg(self.accumulated_content, tool_calls))

        for tc in tool_calls:
            async for event in self._execute_tool_call(tc):
                yield event
            if self.result != "continue":
                return

    # ── Tool dispatch (v2 registry pattern) ──

    _TOOL_REGISTRY = {
        "execute_code": "_handle_execute_code",
        "search_datasets": "_handle_search_datasets",
        "ask_user": "_handle_ask_user",
    }

    async def _execute_tool_call(self, tc: dict) -> AsyncGenerator[dict[str, Any], None]:
        name = tc["name"]
        args, repair_err = _repair_tool_call(name, tc["arguments"])

        if repair_err:
            logger.warning("Tool call repair failed: %s", repair_err[:200])
            self._add_tool_result(tc["id"], repair_err)
            return

        name = name.lower().strip()

        handler_name = self._TOOL_REGISTRY.get(name)
        if not handler_name:
            self._add_tool_result(
                tc["id"],
                f"ERROR: Unknown tool '{name}'. Available tools: {', '.join(self._TOOL_REGISTRY.keys())}. "
                f"Use search_datasets to find data, execute_code to run code, ask_user to ask questions.",
            )
            return

        handler = getattr(self, handler_name)
        async for event in handler(tc["id"], args):
            yield event

    # ── search_datasets (host-side, no sandbox) ──

    async def _handle_search_datasets(
        self, call_id: str, args: dict,
    ) -> AsyncGenerator[dict[str, Any], None]:
        from app.services.dataset_index import DatasetIndexService

        query = args.get("query", "")
        logger.info("search_datasets | query=%s", query[:200])

        yield {"type": "tool_start", "name": "search_datasets", "language": "search"}

        try:
            organism_val = args.get("organism")
            if organism_val and organism_val.lower() == "any":
                organism_val = None
            data_type_val = args.get("data_type")
            if data_type_val and data_type_val.lower() == "any":
                data_type_val = None

            result = await DatasetIndexService.search(
                query=query,
                organism=organism_val,
                data_type=data_type_val,
                has_survival=args.get("has_survival"),
                has_expression=args.get("has_expression"),
                per_page=min(args.get("limit", 20), 50),
            )

            datasets_dicts = [asdict(d) for d in result.hits]

            yield {
                "type": "search_result",
                "datasets": datasets_dicts,
                "total_count": result.total,
                "query": query,
            }

            if result.hits:
                first = result.hits[0]
                first_disease = first.diseases[0] if first.diseases else None
                first_tissue = first.tissues[0] if first.tissues else None
                rec_dicts = []
                if first_disease or first_tissue:
                    recs = await DatasetIndexService.get_recommendations(
                        disease=first_disease,
                        tissue=first_tissue,
                        limit=6,
                    )
                    recs = [r for r in recs if r.id != first.id][:5]
                    rec_dicts = [asdict(r) for r in recs]
                if rec_dicts:
                    yield {
                        "type": "search_result",
                        "datasets": rec_dicts,
                        "total_count": len(rec_dicts),
                        "query": f"recommendations for {result.hits[0].source_id}",
                    }

            tool_output = self._format_search_result(result, query)
            self._add_tool_result(call_id, tool_output)

        except Exception as e:
            logger.error("search_datasets failed: %s", e, exc_info=True)
            self._add_tool_result(
                call_id,
                f"ERROR: Search failed: {e}. Try using execute_code with search_geo() instead.",
            )

        yield {"type": "tool_end", "name": "search_datasets", "success": True}

    @staticmethod
    def _format_search_result(result, query: str = "") -> str:
        if not result.hits:
            return f"No datasets found for query: {query}"

        lines = [f"Found {result.total} datasets (showing top {len(result.hits)}):\n"]
        for i, d in enumerate(result.hits, 1):
            diseases_str = ", ".join(d.diseases[:3]) if d.diseases else "N/A"
            tissues_str = ", ".join(d.tissues[:3]) if d.tissues else "N/A"
            std_label = {0: "basic", 1: "summary", 2: "phenotype", 3: "ontology"}.get(
                d.standardization_level, "unknown"
            )
            lines.append(
                f"{i}. **{d.source_id}** ({d.source}) | {d.organism} | "
                f"{d.n_samples} samples | std: {std_label}\n"
                f"   Title: {d.title[:120] if d.title else 'N/A'}\n"
                f"   Disease: {diseases_str} | Tissue: {tissues_str}\n"
                f"   Expression: {'Yes' if d.has_expression else 'No'} | "
                f"Survival: {'Yes' if d.has_survival else 'No'} | "
                f"Cached: {d.pool_status}\n"
            )
        return "\n".join(lines)

    # ── ask_user ──

    async def _handle_ask_user(
        self, call_id: str, args: dict,
    ) -> AsyncGenerator[dict[str, Any], None]:
        logger.info("ask_user | question=%s options=%d", args.get("question", "")[:100], len(args.get("options", [])))
        yield {
            "type": "user_choice",
            "question": args.get("question", ""),
            "options": args.get("options", []),
            "allow_multiple": args.get("allow_multiple", True),
        }
        self._add_tool_result(call_id, "Choices presented to user. Waiting for selection.")
        self.result = "ask_user"

    # ── execute_code ──

    async def _handle_execute_code(
        self, call_id: str, args: dict,
    ) -> AsyncGenerator[dict[str, Any], None]:
        language = args.get("language", "python")
        code = args.get("code", "")

        if self._is_doom_loop(language, code):
            self._add_tool_result(
                call_id,
                "ERROR: Repeated identical code detected (3x). "
                "You must try a DIFFERENT approach or ask the user for guidance.",
            )
            self.result = "doom"
            return

        logger.info("execute_code | language=%s code_len=%d", language, len(code))
        yield {"type": "tool_start", "name": "execute_code", "language": language}
        yield {"type": "code_block", "code": code, "language": language}

        executor = self._agent._get_executor()
        outputs_dir = self._agent.session_dir / "outputs"
        result = ExecutionResult()
        result.snapshot_workspace(outputs_dir)

        t0 = time.monotonic()
        async for line in executor.execute_stream(
            language=language, code=code, timeout=CODE_EXECUTION_TIMEOUT,
        ):
            result.append(line)
            yield {"type": "exec_output", "line": line}

        duration = int((time.monotonic() - t0) * 1000)
        logger.info(
            "Execution done | language=%s exit=%s duration_ms=%d stdout_len=%d",
            language, result.exit_code, duration, len(result.stdout),
        )

        tool_output = result.to_tool_result(
            max_chars=MAX_TOOL_OUTPUT_CHARS,
            workspace=self._agent.session_dir,
        )

        if len(tool_output) >= MAX_TOOL_OUTPUT_CHARS:
            tool_output += (
                "\n\n[Output truncated. If you need full output, "
                "write results to a file in the outputs directory and read from there.]"
            )

        self._add_tool_result(call_id, tool_output)
        yield {"type": "tool_end", "name": "execute_code", "success": result.success}

        for f in result.new_files_in(outputs_dir):
            yield {"type": "file_ready", "path": f, "name": Path(f).name}

        self._agent._get_memory().add_step(
            tool_name="execute_code",
            tool_args={"language": language},
            result_summary=f"exit={result.exit_code}, stdout_len={len(result.stdout)}",
            tool_call_id=call_id,
            success=result.success,
        )
        await self._agent._increment_usage()

        await _maybe_ingest_pool_manifest(outputs_dir)

        memory = self._agent._get_memory()
        token_est = _estimate_tokens(self._messages)
        if token_est > memory._max_context_tokens * COMPACTION_CRITICAL_RATIO:
            logger.warning("Context overflow after execution (%.0f%%)", token_est / memory._max_context_tokens * 100)
            self.result = "compact"

    # ── Doom loop detection ──

    def _is_doom_loop(self, language: str, code: str) -> bool:
        h = hash(language + code)
        self._recent_hashes.append(h)
        tail = list(self._recent_hashes)[-DOOM_LOOP_THRESHOLD:]
        return (
            len(tail) == DOOM_LOOP_THRESHOLD
            and all(x == h for x in tail)
        )

    # ── Helpers ──

    def _add_tool_result(self, call_id: str, content: str):
        self._messages.append({
            "role": "tool",
            "tool_call_id": call_id,
            "content": content,
        })


# ══════════════════════════════════════════════════════════════════
#  Pure functions
# ══════════════════════════════════════════════════════════════════

async def _maybe_ingest_pool_manifest(outputs_dir: Path) -> None:
    """Check if sandbox wrote a .pool_manifest.json and ingest into the global pool."""
    manifest_path = outputs_dir / ".pool_manifest.json"
    if not manifest_path.exists():
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        dataset_id = manifest.get("dataset_id")
        if not dataset_id:
            return
        file_paths = [outputs_dir / fn for fn in manifest.get("files", [])]
        existing = [p for p in file_paths if p.exists()]
        if not existing:
            return

        from app.services.data_pool import DataPool
        pool = DataPool()
        pool.put(
            dataset_id=dataset_id,
            files=existing,
            source=manifest.get("source", ""),
            organism=manifest.get("organism", ""),
            n_samples=manifest.get("n_samples", 0),
        )
        manifest_path.unlink(missing_ok=True)
        logger.info("Pool manifest ingested for %s", dataset_id)
    except Exception as e:
        logger.warning("Pool manifest ingestion failed: %s", e)


def _has_unfulfilled_intent(content: str) -> bool:
    """Detect if the LLM stated an intent to act but didn't call any tool.

    General heuristic — no hardcoded phrases:
    Content ends with a colon (：or :) — almost always means "about to do X".
    Minimum 6 chars to avoid noise (e.g. bare "ok:").
    """
    if not content:
        return False
    stripped = content.strip()
    if len(stripped) < 6:
        return False
    return bool(_TRAILING_COLON.search(stripped))


def _build_assistant_msg(content: str, tool_calls: list[dict]) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": content or None,
        "tool_calls": [
            {
                "id": tc["id"],
                "type": "function",
                "function": {"name": tc["name"], "arguments": tc["arguments"]},
            }
            for tc in tool_calls
        ],
    }


_tiktoken_enc = None

def _get_tiktoken_enc():
    global _tiktoken_enc
    if _tiktoken_enc is None:
        try:
            import tiktoken
            _tiktoken_enc = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _tiktoken_enc = False
    return _tiktoken_enc


def _estimate_tokens(messages: list[dict]) -> int:
    """Estimate token count using tiktoken (cl100k_base) with bytes//3 fallback."""
    enc = _get_tiktoken_enc()
    total = 0
    for msg in messages:
        content = msg.get("content") or ""
        if isinstance(content, list):
            content = " ".join(p.get("text", "") for p in content if isinstance(p, dict))
        text = str(content)
        if enc:
            total += len(enc.encode(text, disallowed_special=()))
        else:
            total += len(text.encode("utf-8")) // 3
        for tc in msg.get("tool_calls", []):
            args = str(tc.get("function", {}).get("arguments", ""))
            if enc:
                total += len(enc.encode(args, disallowed_special=()))
            else:
                total += len(args.encode("utf-8")) // 3
    return total


def _repair_tool_call(
    tool_name: str, arguments_str: str,
) -> tuple[dict, str | None]:
    if "<arg_key>" in arguments_str:
        logger.warning("Repairing XML-like tool call format")
        args: dict = {}
        for m in re.finditer(
            r"<arg_key>\s*(\w+)\s*</arg_key>\s*<arg_value>(.*?)</arg_value>",
            arguments_str, re.DOTALL,
        ):
            args[m.group(1)] = m.group(2)
        if args:
            return args, None

    try:
        args = json.loads(arguments_str)
    except json.JSONDecodeError:
        try:
            cleaned = re.sub(r'[\x00-\x1f]', ' ', arguments_str)
            args = json.loads(cleaned)
        except json.JSONDecodeError:
            return {}, (
                f"ERROR: Could not parse tool arguments as JSON.\n"
                f"Raw (first 300 chars): {arguments_str[:300]}\n"
                f"Please call the tool with valid JSON: "
                f'{{"language": "python", "code": "..."}}'
            )

    if not isinstance(args, dict):
        return {}, f"ERROR: Tool arguments must be a JSON object, got {type(args).__name__}"

    _rename_key(args, "code", ("script", "source", "content", "program", "command"))
    _rename_key(args, "language", ("lang", "type", "runtime"))

    lang = args.get("language", "")
    if lang and lang not in ("python", "r", "bash"):
        for valid in ("python", "r", "bash"):
            if lang.startswith(valid):
                args["language"] = valid
                break

    return args, None


def _rename_key(d: dict, target: str, alternatives: tuple[str, ...]):
    if target in d:
        return
    for alt in alternatives:
        if alt in d:
            d[target] = d.pop(alt)
            return
