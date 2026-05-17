"""LLM wrapper — streaming with tool calling, retry, per-chunk timeout, web_search."""

from __future__ import annotations
import asyncio
import logging
import time
from typing import AsyncGenerator, Any
from openai import AsyncOpenAI, APIError, APITimeoutError, RateLimitError
from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

logger = logging.getLogger("dataminer.llm")

_client: AsyncOpenAI | None = None

RETRY_INITIAL_DELAY = 2.0
RETRY_MAX_DELAY = 30.0
RETRY_MAX_ATTEMPTS = 3
SSE_CHUNK_TIMEOUT = 120.0


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        import httpx
        http_client = httpx.AsyncClient(timeout=120.0, proxy=None)
        _client = AsyncOpenAI(
            api_key=LLM_API_KEY,
            base_url=LLM_BASE_URL,
            timeout=120.0,
            http_client=http_client,
        )
    return _client


def _build_tools(tools: list[dict] | None) -> list[dict] | None:
    """Return tools list (no provider-specific injection)."""
    return tools or None


def _is_retryable(err: Exception) -> bool:
    if isinstance(err, (APITimeoutError, RateLimitError)):
        return True
    if isinstance(err, APIError):
        return err.status_code in (429, 500, 502, 503, 529)
    return False


def _get_retry_delay(err: Exception, attempt: int) -> float:
    """Exponential backoff, honoring Retry-After header if present."""
    if isinstance(err, APIError):
        headers = getattr(err, "headers", None) or {}
        retry_after = headers.get("retry-after") or headers.get("Retry-After")
        retry_after_ms = headers.get("retry-after-ms") or headers.get("Retry-After-Ms")
        if retry_after_ms:
            return float(retry_after_ms) / 1000
        if retry_after:
            try:
                return float(retry_after)
            except ValueError:
                pass
    return min(RETRY_INITIAL_DELAY * (2 ** (attempt - 1)), RETRY_MAX_DELAY)


async def chat_completion(
    messages: list[dict],
    tools: list[dict] | None = None,
    model: str | None = None,
    temperature: float = 0.3,
) -> dict:
    client = _get_client()
    kwargs: dict[str, Any] = dict(
        model=model or LLM_MODEL,
        messages=messages,
        temperature=temperature,
    )
    merged_tools = _build_tools(tools)
    if merged_tools:
        kwargs["tools"] = merged_tools
        kwargs["tool_choice"] = "auto"

    last_err = None
    for attempt in range(1, RETRY_MAX_ATTEMPTS + 1):
        try:
            resp = await client.chat.completions.create(**kwargs)
            if not resp.choices:
                raise RuntimeError("LLM returned empty choices")
            msg = resp.choices[0].message
            result: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                result["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in msg.tool_calls
                ]
            return result
        except Exception as e:
            last_err = e
            if attempt < RETRY_MAX_ATTEMPTS and _is_retryable(e):
                delay = _get_retry_delay(e, attempt)
                logger.warning("LLM request failed (attempt %d/%d), retrying in %.1fs: %s",
                               attempt, RETRY_MAX_ATTEMPTS, delay, e)
                await asyncio.sleep(delay)
            else:
                logger.error("LLM chat_completion failed after %d attempts: %s", attempt, e)
                raise
    raise last_err  # type: ignore


async def chat_completion_stream(
    messages: list[dict],
    tools: list[dict] | None = None,
    model: str | None = None,
    temperature: float = 0.3,
) -> AsyncGenerator[dict, None]:
    client = _get_client()
    kwargs: dict[str, Any] = dict(
        model=model or LLM_MODEL,
        messages=messages,
        temperature=temperature,
        stream=True,
    )
    merged_tools = _build_tools(tools)
    if merged_tools:
        kwargs["tools"] = merged_tools
        kwargs["tool_choice"] = "auto"

    active_tool_calls: dict[int, dict] = {}
    has_yielded = False

    last_err: Exception | None = None
    for attempt in range(1, RETRY_MAX_ATTEMPTS + 1):
        try:
            stream = await client.chat.completions.create(**kwargs)
            last_chunk_time = time.monotonic()

            async for chunk in stream:
                now = time.monotonic()
                if now - last_chunk_time > SSE_CHUNK_TIMEOUT:
                    logger.error("SSE chunk timeout after %.0fs", SSE_CHUNK_TIMEOUT)
                    yield {"type": "error", "message": "LLM response stalled. Please retry."}
                    return
                last_chunk_time = now

                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta is None:
                    continue

                if delta.content:
                    has_yielded = True
                    yield {"type": "content_delta", "content": delta.content}

                if delta.tool_calls:
                    has_yielded = True
                    for tc_delta in delta.tool_calls:
                        idx = tc_delta.index
                        if idx not in active_tool_calls:
                            active_tool_calls[idx] = {
                                "id": tc_delta.id or "",
                                "name": tc_delta.function.name or "" if tc_delta.function else "",
                                "arguments": "",
                            }
                        if tc_delta.function:
                            if tc_delta.function.name:
                                active_tool_calls[idx]["name"] = tc_delta.function.name
                            if tc_delta.function.arguments:
                                active_tool_calls[idx]["arguments"] += tc_delta.function.arguments
                        if tc_delta.id:
                            active_tool_calls[idx]["id"] = tc_delta.id

                finish_reason = chunk.choices[0].finish_reason
                if finish_reason == "tool_calls":
                    for _, tc in sorted(active_tool_calls.items()):
                        yield {"type": "tool_call", **tc}
                    active_tool_calls.clear()

            if active_tool_calls:
                for _, tc in sorted(active_tool_calls.items()):
                    yield {"type": "tool_call", **tc}

            yield {"type": "done"}
            return

        except Exception as e:
            last_err = e
            active_tool_calls.clear()
            can_retry = (
                attempt < RETRY_MAX_ATTEMPTS
                and _is_retryable(e)
                and not has_yielded
            )
            if can_retry:
                delay = _get_retry_delay(e, attempt)
                logger.warning("LLM stream failed (attempt %d/%d, pre-yield), retrying in %.1fs: %s",
                               attempt, RETRY_MAX_ATTEMPTS, delay, e)
                await asyncio.sleep(delay)
            else:
                if has_yielded:
                    logger.error("LLM stream failed after yielding content, cannot retry: %s", e)
                else:
                    logger.error("LLM streaming failed after %d attempts: %s", attempt, e)
                yield {"type": "error", "message": "AI service temporarily unavailable. Please try again."}
                return


async def simple_ask(prompt: str, system: str | None = None, model: str | None = None) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    result = await chat_completion(messages, model=model)
    return result.get("content", "")
