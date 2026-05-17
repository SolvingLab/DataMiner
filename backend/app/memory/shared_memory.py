"""SharedMemory — workspace file tracking for DataMiner sessions."""

from __future__ import annotations
import json
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path


@dataclass
class FileInfo:
    filename: str
    path: str
    extension: str
    columns: list[str] = field(default_factory=list)
    shape: tuple[int, int] = (0, 0)
    uploaded_at: float = field(default_factory=time.time)


@dataclass
class OutputFile:
    """A file produced by the agent in /workspace/outputs/."""
    filename: str
    path: str
    size_bytes: int = 0
    created_at: float = field(default_factory=time.time)


class SharedMemory:

    def __init__(self, session_dir: str | Path):
        self.session_dir = Path(session_dir)
        self.files: list[FileInfo] = []
        self.outputs: list[OutputFile] = []
        self.data_profiles: dict[str, str] = {}

    def add_file(self, filename: str, path: str, extension: str,
                 columns: list[str] | None = None, shape: tuple[int, int] = (0, 0)):
        self.files.append(FileInfo(
            filename=filename, path=path, extension=extension,
            columns=columns or [], shape=shape,
        ))

    def set_data_profile(self, filename: str, summary: str):
        self.data_profiles[filename] = summary

    def get_all_profiles_text(self) -> str:
        if not self.data_profiles:
            return ""
        parts = []
        for fn, summary in self.data_profiles.items():
            parts.append(f"### {fn}\n{summary}")
        return "\n\n".join(parts)

    def get_files_summary(self) -> str:
        if not self.files:
            return ""
        parts = []
        for f in self.files:
            cols = ", ".join(f.columns[:10]) if f.columns else "unknown"
            parts.append(
                f"- **{f.filename}** ({f.extension}): "
                f"{f.shape[0]}x{f.shape[1]}. Columns: [{cols}]"
            )
        return "\n".join(parts)

    def get_workspace_summary(self) -> str:
        """Scan /workspace/outputs/ and return summary of output files."""
        outputs_dir = self.session_dir / "outputs"
        if not outputs_dir.exists():
            return ""
        files = sorted(outputs_dir.iterdir())
        if not files:
            return ""
        parts = []
        for f in files:
            if f.is_file():
                size_kb = f.stat().st_size / 1024
                parts.append(f"- {f.name} ({size_kb:.1f} KB)")
        return "\n".join(parts)

    def save(self):
        data = {
            "files": [asdict(f) for f in self.files],
            "outputs": [asdict(o) for o in self.outputs],
            "data_profiles": self.data_profiles,
        }
        path = self.session_dir / "shared_memory.json"
        path.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")

    def load(self):
        path = self.session_dir / "shared_memory.json"
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self.files = [FileInfo(**f) for f in data.get("files", [])]
            self.outputs = [OutputFile(**o) for o in data.get("outputs", [])]
            self.data_profiles = data.get("data_profiles", {})
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            import logging
            logging.getLogger("dataminer").warning(
                "Failed to load shared_memory.json in %s: %s", self.session_dir, e
            )
