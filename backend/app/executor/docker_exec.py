"""Docker executor — per-session containers, streaming stdout."""

from __future__ import annotations
import asyncio
import logging
import time
from pathlib import Path
from typing import AsyncIterator

logger = logging.getLogger("dataminer.docker")

_DOCKER_PYTHON_PREAMBLE = "from _dm_init import *\n"

_containers: dict[str, dict] = {}


class DockerExecutor:

    def __init__(
        self,
        session_id: str,
        workspace: Path,
        shared_dir: Path,
        global_dir: Path,
        libs_dir: Path,
        annotations_dir: Path,
        image: str = "dataminer-sandbox",
        mem_limit: str = "4g",
        cpu_count: int = 2,
        idle_timeout: int = 600,
        network: str = "bridge",
    ):
        self.session_id = session_id
        self.workspace = workspace
        self.shared_dir = shared_dir
        self.global_dir = global_dir
        self.libs_dir = libs_dir
        self.annotations_dir = annotations_dir
        self.image = image
        self.mem_limit = mem_limit
        self.cpu_count = cpu_count
        self.idle_timeout = idle_timeout
        self.network = network

        from app.config import DATA_DIR
        self._pool_dir = DATA_DIR / ".pool"
        self._pool_dir.mkdir(parents=True, exist_ok=True)

        for d in (workspace, shared_dir, global_dir):
            d.mkdir(parents=True, exist_ok=True)
        (workspace / "outputs").mkdir(exist_ok=True)

    @staticmethod
    def _glm_env_flag() -> list[str]:
        import os
        key = os.environ.get("GLM_API_KEY", "")
        return ["-e", f"GLM_API_KEY={key}"] if key else []

    async def _ensure_container(self) -> str:
        """Create or reuse a container for this session."""
        entry = _containers.get(self.session_id)
        if entry:
            container_id = entry["id"]
            proc = await asyncio.create_subprocess_exec(
                "docker", "inspect", "-f", "{{.State.Running}}", container_id,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            if stdout.strip() == b"true":
                entry["last_used"] = time.time()
                return container_id
            else:
                _containers.pop(self.session_id, None)

        name = f"dm-{self.session_id[:12]}"

        await self._cleanup_old(name)

        cmd = [
            "docker", "run", "-d",
            "--name", name,
            "--memory", self.mem_limit,
            "--cpus", str(self.cpu_count),
            "--pids-limit", "256",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--network", self.network,
            "-v", f"{self.workspace}:/workspace",
            "-v", f"{self.shared_dir}:/shared",
            "-v", f"{self.global_dir}:/global",
            "-v", f"{self.libs_dir}:/libs:ro",
            "-v", f"{self.annotations_dir}:/annotations:ro",
            "-v", f"{self._pool_dir}:/pool:ro",
            "-e", "PYTHONPATH=/libs",
            "-e", "WORKSPACE=/workspace",
            "-e", "SHARED=/shared",
            "-e", "GLOBAL=/global",
            "-e", "LIBS=/libs",
            "-e", "ANNOTATIONS=/annotations",
            "-e", "POOL=/pool",
            *self._glm_env_flag(),
            self.image,
            "sleep", "infinity",
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(f"Failed to create container: {stderr.decode()}")

        container_id = stdout.decode().strip()
        _containers[self.session_id] = {"id": container_id, "name": name, "last_used": time.time()}
        logger.info("Created container %s for session %s", name, self.session_id)
        return container_id

    async def _cleanup_old(self, name: str):
        proc = await asyncio.create_subprocess_exec(
            "docker", "rm", "-f", name,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()

    async def execute_stream(
        self, language: str, code: str, timeout: int = 300,
    ) -> AsyncIterator[str]:
        container_id = await self._ensure_container()

        ext = {"python": ".py", "r": ".R", "bash": ".sh"}[language]
        runner = {"python": "python3", "r": "Rscript", "bash": "bash"}[language]
        tmp_path = f"/workspace/.tmp_exec{ext}"

        write_proc = await asyncio.create_subprocess_exec(
            "docker", "exec", container_id,
            "bash", "-c", f"cat > {tmp_path}",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        full_code = (_DOCKER_PYTHON_PREAMBLE + code) if language == "python" else code
        await write_proc.communicate(input=full_code.encode("utf-8"))

        exec_cmd = [
            "docker", "exec", container_id,
            runner, tmp_path,
        ]

        proc = await asyncio.create_subprocess_exec(
            *exec_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def _pump(stream: asyncio.StreamReader, prefix: str):
            while True:
                line = await stream.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").rstrip()
                await queue.put(f"[{prefix}] {text}")
            await queue.put(None)

        pump_out = asyncio.create_task(_pump(proc.stdout, "out"))
        pump_err = asyncio.create_task(_pump(proc.stderr, "err"))

        finished = 0
        timed_out = False

        try:
            async with asyncio.timeout(timeout):
                while finished < 2:
                    item = await queue.get()
                    if item is None:
                        finished += 1
                    else:
                        yield item
        except asyncio.TimeoutError:
            timed_out = True
            await asyncio.create_subprocess_exec(
                "docker", "exec", container_id, "kill", "-9", "-1",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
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

        cleanup_proc = await asyncio.create_subprocess_exec(
            "docker", "exec", container_id, "rm", "-f", tmp_path,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        await cleanup_proc.communicate()


async def cleanup_idle_containers(max_idle: int = 600):
    """Background task: remove containers idle longer than max_idle seconds."""
    now = time.time()
    to_remove = []
    for sid, entry in list(_containers.items()):
        if now - entry["last_used"] > max_idle:
            to_remove.append(sid)

    for sid in to_remove:
        entry = _containers.pop(sid, None)
        if entry:
            proc = await asyncio.create_subprocess_exec(
                "docker", "rm", "-f", entry["name"],
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            await proc.communicate()
            logger.info("Removed idle container %s", entry["name"])
