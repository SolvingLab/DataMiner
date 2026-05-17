"""Global Data Pool — company-level public dataset cache.

Clean data produced by any user automatically enters the pool.
When another user requests the same dataset, serve from pool instantly.
Users never see the pool directly — they just experience fast results.

Storage: DATA_DIR/.pool/{dataset_id}/
  - metadata.json  (dataset_id, source, organism, files, processed_at, ...)
  - <data files>   (cleaned CSVs, data_dictionary.csv, etc.)

Concurrency: writes use temp dir + atomic rename to avoid corruption.
"""

from __future__ import annotations
import json
import logging
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import DATA_DIR

logger = logging.getLogger("dataminer.pool")

POOL_DIR = DATA_DIR / ".pool"


class DataPool:

    def __init__(self, pool_dir: Path | None = None):
        self._dir = pool_dir or POOL_DIR
        self._dir.mkdir(parents=True, exist_ok=True)

    def get_metadata(self, dataset_id: str) -> dict[str, Any] | None:
        """Check if a dataset exists in the pool. Returns metadata or None."""
        meta_path = self._dir / _safe_id(dataset_id) / "metadata.json"
        if not meta_path.exists():
            return None
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Failed to read pool metadata for %s: %s", dataset_id, e)
            return None

    def get_files(self, dataset_id: str) -> list[Path]:
        """Get all data files for a dataset (excluding metadata.json)."""
        ds_dir = self._dir / _safe_id(dataset_id)
        if not ds_dir.exists():
            return []
        return sorted(f for f in ds_dir.iterdir() if f.is_file() and f.name != "metadata.json")

    def put(
        self,
        dataset_id: str,
        files: list[Path],
        source: str = "",
        organism: str = "",
        n_samples: int = 0,
        extra_metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Add or update a dataset in the pool. Uses atomic write (temp dir + rename).
        Returns True on success, False on failure (never raises)."""
        safe_id = _safe_id(dataset_id)
        target = self._dir / safe_id

        tmp: Path | None = None
        try:
            tmp = Path(tempfile.mkdtemp(prefix=f".pool_tmp_{safe_id}_", dir=self._dir))

            for src in files:
                if src.exists() and src.is_file():
                    shutil.copy2(src, tmp / src.name)

            metadata = {
                "dataset_id": dataset_id,
                "source": source,
                "organism": organism,
                "n_samples": n_samples,
                "files": [f.name for f in files if f.exists()],
                "processed_at": datetime.now(timezone.utc).isoformat(),
                **(extra_metadata or {}),
            }
            (tmp / "metadata.json").write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            if target.exists():
                old_tmp = target.with_suffix(".old")
                target.rename(old_tmp)
                tmp.rename(target)
                shutil.rmtree(old_tmp, ignore_errors=True)
            else:
                tmp.rename(target)

            logger.info("Pool: added %s (%d files)", dataset_id, len(files))
            return True

        except Exception as e:
            logger.error("Pool: failed to add %s: %s", dataset_id, e)
            if tmp and tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)
            return False

    def list_datasets(self) -> list[dict[str, Any]]:
        """List all datasets in the pool with metadata."""
        results = []
        for d in sorted(self._dir.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                meta = self.get_metadata(d.name)
                if meta:
                    results.append(meta)
        return results

    def copy_to_outputs(self, dataset_id: str, outputs_dir: Path) -> list[str]:
        """Copy pool files to a session's outputs directory. Returns list of copied filenames."""
        files = self.get_files(dataset_id)
        if not files:
            return []
        outputs_dir.mkdir(parents=True, exist_ok=True)
        copied = []
        for f in files:
            dest = outputs_dir / f.name
            shutil.copy2(f, dest)
            copied.append(f.name)
        logger.info("Pool: copied %d files from %s to %s", len(copied), dataset_id, outputs_dir)
        return copied


def _safe_id(dataset_id: str) -> str:
    """Sanitize dataset ID for use as directory name."""
    result = dataset_id.replace("/", "_").replace("\\", "_").replace("..", "_").strip(".")
    if not result:
        raise ValueError(f"Invalid dataset_id: {dataset_id!r}")
    return result
