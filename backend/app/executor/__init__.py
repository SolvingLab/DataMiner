"""Code executor — protocol + result types."""

from __future__ import annotations
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator, Protocol

from app.constants import MAX_TOOL_OUTPUT_CHARS


class CodeExecutor(Protocol):
    """Protocol for code executors (subprocess or docker)."""

    async def execute_stream(
        self, language: str, code: str, timeout: int = 300,
    ) -> AsyncIterator[str]:
        ...


@dataclass
class ExecutionResult:
    """Accumulated result from streaming code execution."""
    lines: list[str] = field(default_factory=list)
    exit_code: int | None = None
    _workspace_before: set[str] = field(default_factory=set)

    def snapshot_workspace(self, outputs_dir: str | Path):
        """Take a snapshot of the outputs directory before execution."""
        p = Path(outputs_dir)
        if p.exists():
            self._workspace_before = {f.name for f in p.iterdir() if f.is_file()}
        else:
            self._workspace_before = set()

    def append(self, line: str):
        self.lines.append(line)
        if line.startswith("[exit] "):
            try:
                self.exit_code = int(line.split(" ", 1)[1])
            except (ValueError, IndexError):
                pass

    @property
    def stdout(self) -> str:
        return "\n".join(
            line.removeprefix("[out] ") for line in self.lines
            if not line.startswith("[err]") and not line.startswith("[exit]")
        )

    @property
    def stderr(self) -> str:
        return "\n".join(
            line.removeprefix("[err] ") for line in self.lines
            if line.startswith("[err]")
        )

    @property
    def success(self) -> bool:
        return self.exit_code == 0

    def to_tool_result(self, max_chars: int = MAX_TOOL_OUTPUT_CHARS, workspace: str | Path | None = None) -> str:
        """Format result for LLM context. If stdout exceeds max_chars, write full
        output to a file and tell the agent where to find it."""
        parts = []
        stdout = self.stdout
        stderr = self.stderr

        if stdout:
            if len(stdout) > max_chars and workspace:
                overflow_path = Path(workspace) / ".last_output.txt"
                overflow_path.write_text(stdout, encoding="utf-8")
                parts.append(stdout[:max_chars])
                parts.append(
                    f"\n...[stdout truncated at {max_chars} chars, full output ({len(stdout)} chars) "
                    f"saved to {overflow_path}]\n"
                    f"Use `head`, `tail`, or `cat` to read the full output if needed."
                )
            elif len(stdout) > max_chars:
                parts.append(stdout[:max_chars] + "\n...[stdout truncated]")
            else:
                parts.append(stdout)
        if stderr:
            truncated = stderr[:2000] if len(stderr) > 2000 else stderr
            parts.append(f"STDERR:\n{truncated}")
        if self.exit_code is not None and self.exit_code != 0:
            parts.append(f"Exit code: {self.exit_code}")

        return "\n".join(parts) if parts else "(no output)"

    def new_files_in(self, outputs_dir: str | Path) -> list[str]:
        """Return list of new files in the outputs directory since snapshot."""
        p = Path(outputs_dir)
        if not p.exists():
            return []
        current = {f.name for f in p.iterdir() if f.is_file()}
        new = current - self._workspace_before
        return sorted(str(p / name) for name in new)
