"""Subprocess executor — dev mode only, streaming stdout line-by-line."""

from __future__ import annotations
import asyncio
import os
import tempfile
from pathlib import Path
from typing import AsyncIterator

# Single-line preamble: all imports happen inside _dm_init.py,
# so Python tracebacks report correct line numbers for agent code.
_PYTHON_PREAMBLE = "from _dm_init import *\n"


class SubprocessExecutor:

    def __init__(
        self,
        workspace: Path,
        shared_dir: Path,
        global_dir: Path,
        libs_dir: Path,
        annotations_dir: Path,
    ):
        if os.getenv("ENV") == "production":
            raise RuntimeError("SubprocessExecutor is unsafe for production. Set EXECUTOR_MODE=docker.")
        self.workspace = workspace
        self.shared_dir = shared_dir
        self.global_dir = global_dir
        self.libs_dir = libs_dir
        self.annotations_dir = annotations_dir

        for d in (workspace, shared_dir, global_dir):
            d.mkdir(parents=True, exist_ok=True)
        (workspace / "outputs").mkdir(exist_ok=True)

    def _build_env(self) -> dict[str, str]:
        """Build a minimal, safe environment for the subprocess."""
        _SAFE_INHERIT = {"PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "TERM"}
        env = {k: v for k, v in os.environ.items() if k in _SAFE_INHERIT}
        glm_key = os.environ.get("GLM_API_KEY", "")
        from app.config import DATA_DIR
        pool_dir = str(DATA_DIR / ".pool")
        env.update({
            "PYTHONPATH": str(self.libs_dir),
            "WORKSPACE": str(self.workspace),
            "SHARED": str(self.shared_dir),
            "GLOBAL": str(self.global_dir),
            "LIBS": str(self.libs_dir),
            "ANNOTATIONS": str(self.annotations_dir),
            "POOL": pool_dir,
            **({"GLM_API_KEY": glm_key} if glm_key else {}),
        })
        return env

    async def execute_stream(
        self, language: str, code: str, timeout: int = 300,
    ) -> AsyncIterator[str]:
        """Yield stdout/stderr lines in real-time."""
        ext = {"python": ".py", "r": ".R", "bash": ".sh"}[language]
        cmd = {"python": ["python3"], "r": ["Rscript"], "bash": ["bash"]}[language]

        tmp_fd, tmp_path = tempfile.mkstemp(suffix=ext, prefix="dm_exec_")
        tmp_file = Path(tmp_path)
        os.close(tmp_fd)

        full_code = (_PYTHON_PREAMBLE + code) if language == "python" else code
        tmp_file.write_text(full_code, encoding="utf-8")

        proc = await asyncio.create_subprocess_exec(
            *cmd, str(tmp_file),
            cwd=str(self.workspace),
            env=self._build_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        queue: asyncio.Queue[str | None] = asyncio.Queue()
        pump_out = asyncio.create_task(self._pump_stream(proc.stdout, "out", queue))
        pump_err = asyncio.create_task(self._pump_stream(proc.stderr, "err", queue))

        finished_pumps = 0
        timed_out = False

        try:
            async with asyncio.timeout(timeout):
                while finished_pumps < 2:
                    item = await queue.get()
                    if item is None:
                        finished_pumps += 1
                    else:
                        yield item
        except asyncio.TimeoutError:
            timed_out = True
            proc.kill()
            yield "[err] Execution timed out"

        await proc.wait()

        for task in (pump_out, pump_err):
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        if not timed_out:
            while not queue.empty():
                item = queue.get_nowait()
                if item is not None:
                    yield item

        yield f"[exit] {proc.returncode}"

        try:
            tmp_file.unlink()
        except OSError:
            pass

    @staticmethod
    async def _pump_stream(
        stream: asyncio.StreamReader,
        prefix: str,
        queue: asyncio.Queue[str | None],
    ):
        """Read lines from an async stream and push to the queue."""
        while True:
            line = await stream.readline()
            if not line:
                break
            text = line.decode("utf-8", errors="replace").rstrip()
            await queue.put(f"[{prefix}] {text}")
        await queue.put(None)
