"""File upload, preview, and output management for DataMiner sessions."""

from __future__ import annotations
import asyncio
import uuid
import shutil
from pathlib import Path
from datetime import datetime
from typing import Any
import pandas as pd
from app.config import ALLOWED_EXTENSIONS, MAX_UPLOAD_SIZE_MB


class FileService:
    """Handles file uploads, output listing, preview, and download per session."""

    def __init__(self, session_dir: str | Path):
        self.session_dir = Path(session_dir)
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir = self.session_dir / "uploads"
        self.uploads_dir.mkdir(exist_ok=True)
        self.outputs_dir = self.session_dir / "outputs"
        self.outputs_dir.mkdir(exist_ok=True)

    async def save_upload(self, filename: str, content: bytes) -> dict[str, Any]:
        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise ValueError(f"Unsupported file type: {ext}. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}")

        size_mb = len(content) / (1024 * 1024)
        if size_mb > MAX_UPLOAD_SIZE_MB:
            raise ValueError(f"File too large: {size_mb:.1f}MB (max {MAX_UPLOAD_SIZE_MB}MB)")

        file_id = uuid.uuid4().hex[:12]
        safe_name = f"{file_id}_{filename}"
        file_path = self.uploads_dir / safe_name
        await asyncio.to_thread(file_path.write_bytes, content)

        link_path = self.uploads_dir / filename
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
        link_path.symlink_to(file_path.name)

        preview = self._generate_preview(file_path, ext)

        return {
            "file_id": file_id,
            "filename": filename,
            "saved_as": safe_name,
            "path": f"uploads/{filename}",
            "size_bytes": len(content),
            "extension": ext,
            "uploaded_at": datetime.now().isoformat(),
            "preview": preview,
        }

    def list_output_files(self) -> list[dict]:
        """List all files in the outputs/ directory."""
        files = []
        if not self.outputs_dir.exists():
            return files
        for f in sorted(self.outputs_dir.iterdir()):
            if f.is_file() and not f.name.startswith("."):
                files.append({
                    "name": f.name,
                    "size_bytes": f.stat().st_size,
                    "modified_at": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
                })
        return files

    def get_output_preview(self, filename: str, max_rows: int = 50) -> dict[str, Any]:
        """Preview an output file (first N rows)."""
        file_path = (self.outputs_dir / filename).resolve()
        if not file_path.is_relative_to(self.outputs_dir.resolve()):
            return {"error": "Access denied"}
        if not file_path.exists():
            return {"error": f"File not found: {filename}"}
        return self._generate_preview(file_path, file_path.suffix.lower(), max_rows=max_rows)

    def get_output_path(self, filename: str) -> Path | None:
        """Resolve an output filename to its absolute path."""
        file_path = self.outputs_dir / filename
        resolved = file_path.resolve()
        if not resolved.is_relative_to(self.outputs_dir.resolve()):
            return None
        if resolved.exists():
            return resolved
        return None

    def get_upload_path(self, filename: str) -> Path | None:
        """Resolve an upload filename to its absolute path."""
        for f in self.uploads_dir.iterdir():
            if f.name.endswith(f"_{filename}") or f.name == filename:
                return f
        direct = (self.uploads_dir / filename).resolve()
        if not direct.is_relative_to(self.uploads_dir.resolve()):
            return None
        if direct.exists():
            return direct
        return None

    def _generate_preview(self, file_path: Path, ext: str, max_rows: int = 10) -> dict[str, Any]:
        try:
            if ext == ".csv":
                df = pd.read_csv(file_path, nrows=max_rows, on_bad_lines="warn")
            elif ext == ".tsv" or (ext == ".txt" and self._is_tsv(file_path)):
                df = pd.read_csv(file_path, sep="\t", nrows=max_rows, on_bad_lines="warn")
            elif ext in (".xlsx", ".xls"):
                df = pd.read_excel(file_path, nrows=max_rows)
            elif ext == ".txt":
                try:
                    df = pd.read_csv(file_path, sep=None, engine="python", nrows=max_rows, on_bad_lines="warn")
                except Exception:
                    return self._text_preview(file_path)
            elif ext == ".json":
                df = pd.read_json(file_path, lines=True, nrows=max_rows)
            elif ext in (".md", ".log"):
                return self._text_preview(file_path)
            else:
                return {"type": "unsupported", "message": f"Preview not available for {ext}"}

            full_shape = self._get_full_shape(file_path, ext)

            return {
                "type": "table",
                "columns": list(df.columns),
                "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
                "shape": full_shape,
                "rows": df.fillna("").to_dict(orient="records"),
            }
        except Exception as e:
            return self._text_preview(file_path, fallback_error=str(e))

    def _get_full_shape(self, file_path: Path, ext: str) -> list[int]:
        """Get full row/col count without reading entire file."""
        try:
            if ext == ".csv":
                with open(file_path, encoding="utf-8", errors="replace") as f:
                    nrows = sum(1 for _ in f) - 1
                ncols = len(pd.read_csv(file_path, nrows=0).columns)
            elif ext in (".tsv", ".txt"):
                with open(file_path, encoding="utf-8", errors="replace") as f:
                    nrows = sum(1 for _ in f) - 1
                ncols = len(pd.read_csv(file_path, sep="\t", nrows=0).columns)
            else:
                return [0, 0]
            return [max(nrows, 0), ncols]
        except Exception:
            return [0, 0]

    @staticmethod
    def _text_preview(file_path: Path, max_chars: int = 3000, fallback_error: str | None = None) -> dict[str, Any]:
        """Preview a plain text file (reports, logs, markdown, etc.)."""
        try:
            text = file_path.read_text(encoding="utf-8", errors="replace")[:max_chars]
            with open(file_path, encoding="utf-8", errors="replace") as f:
                total_lines = sum(1 for _ in f)
            truncated = len(text) >= max_chars
            return {
                "type": "text",
                "content": text + ("\n..." if truncated else ""),
                "total_lines": total_lines,
            }
        except Exception:
            return {"type": "error", "message": fallback_error or "Failed to read file"}

    @staticmethod
    def _is_tsv(file_path: Path) -> bool:
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                first_line = f.readline()
            return "\t" in first_line
        except Exception:
            return False

    def cleanup(self):
        if self.session_dir.exists():
            shutil.rmtree(self.session_dir)
