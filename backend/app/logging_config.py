"""Structured logging configuration for DataMiner.

Provides file + console dual output with JSON-structured file logs,
trace_id propagation for Agent request tracing, and rotating file handler.
"""

import logging
import logging.handlers
import json
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")
session_id_var: ContextVar[str] = ContextVar("session_id", default="")

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


class JSONFormatter(logging.Formatter):
    """Structured JSON log formatter for file output."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "trace_id": trace_id_var.get(""),
            "session_id": session_id_var.get(""),
        }
        if record.exc_info and record.exc_info[0]:
            entry["exception"] = self.formatException(record.exc_info)
        extra_keys = {"module_path", "func_name", "token_usage", "tool_name", "duration_ms"}
        for key in extra_keys:
            val = getattr(record, key, None)
            if val is not None:
                entry[key] = val
        return json.dumps(entry, ensure_ascii=False)


class ConsoleFormatter(logging.Formatter):
    """Compact colored console formatter."""

    COLORS = {
        "DEBUG": "\033[36m",
        "INFO": "\033[32m",
        "WARNING": "\033[33m",
        "ERROR": "\033[31m",
        "CRITICAL": "\033[1;31m",
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        trace = trace_id_var.get("")
        tid = f"[{trace[:8]}] " if trace else ""
        return f"{color}{record.levelname[0]}{self.RESET} {tid}{record.name}: {record.getMessage()}"


def new_trace_id() -> str:
    """Generate a new trace ID for a request."""
    return uuid.uuid4().hex[:16]


def setup_logging(level: str = "INFO") -> None:
    """Configure logging for the entire application. Call once at startup."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Clear existing handlers
    root.handlers.clear()

    # File handler — JSON structured, rotating
    file_handler = logging.handlers.RotatingFileHandler(
        LOGS_DIR / "dataminer.log",
        maxBytes=10 * 1024 * 1024,  # 10MB
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(JSONFormatter())
    file_handler.setLevel(logging.DEBUG)
    root.addHandler(file_handler)

    # Console handler — compact
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(ConsoleFormatter())
    console_handler.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.addHandler(console_handler)

    # Quiet noisy libraries
    for lib in ("httpx", "httpcore", "openai", "asyncio", "urllib3"):
        logging.getLogger(lib).setLevel(logging.WARNING)

    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
