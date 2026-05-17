"""Data acquisition utilities — mounted at /libs, importable by Agent code.

Usage in Agent-generated code:
    from acquire import search_geo, check_local_annotation, web_search
    from acquire import list_local_annotations, get_annotation_path, save_new_annotation
    from acquire import get_geo_info, download_file, list_cohorts, search_cohorts
"""

from __future__ import annotations
import csv
import os
import io
import json
import re
import time
import urllib.error
import urllib.request
import urllib.parse
from pathlib import Path


ANNOTATIONS_DIR = os.environ.get("ANNOTATIONS", "/annotations")
SHARED_DIR = os.environ.get("SHARED", "/shared")
POOL_DIR = os.environ.get("POOL", "")
LIBS_DIR = os.environ.get("LIBS", str(Path(__file__).resolve().parent))
_GLM_API_KEY = os.environ.get("GLM_API_KEY", "")

_NCBI_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"

def _load_ncbi_keys() -> list[tuple[str, str]]:
    """Load NCBI API keys from _ncbi_keys.csv (not tracked in git)."""
    keys_path = Path(__file__).resolve().parent / "_ncbi_keys.csv"
    if not keys_path.exists():
        return []
    try:
        pairs = []
        with open(keys_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row.get("email", "").strip()
                api_key = row.get("api_key", "").strip()
                if email and api_key:
                    pairs.append((email, api_key))
        return pairs
    except Exception:
        return []


_NCBI_API_KEYS = _load_ncbi_keys()
_ncbi_key_idx = 0
_ncbi_bad_keys: set[int] = set()

_NCBI_MIN_INTERVAL = 0.15
_ncbi_last_ts: float = 0.0


def _ncbi_next_key() -> tuple[str, str] | None:
    """Round-robin select next NCBI API key, skipping known-invalid ones."""
    global _ncbi_key_idx
    if not _NCBI_API_KEYS:
        return None
    for _ in range(len(_NCBI_API_KEYS)):
        idx = _ncbi_key_idx % len(_NCBI_API_KEYS)
        _ncbi_key_idx += 1
        if idx not in _ncbi_bad_keys:
            return _NCBI_API_KEYS[idx]
    return None


def _ncbi_throttle() -> None:
    """Enforce global NCBI rate limit across all functions."""
    global _ncbi_last_ts
    now = time.monotonic()
    elapsed = now - _ncbi_last_ts
    if elapsed < _NCBI_MIN_INTERVAL:
        time.sleep(_NCBI_MIN_INTERVAL - elapsed)
    _ncbi_last_ts = time.monotonic()


# ══════════════════════════════════════════════════════════════════
#  Local annotation management — GPL/ directory + genome refs
# ══════════════════════════════════════════════════════════════════

def check_local_annotation(platform: str) -> str | None:
    """Check if a GPL platform exists as a local annotation file.

    Looks for SHARED/annotations/GPL/{platform}.csv first,
    then falls back to ANNOTATIONS/GPL/{platform}.csv.
    Returns the file path if found, else None.
    """
    norm = platform.upper().strip()

    search_dirs = [
        Path(SHARED_DIR) / "annotations" / "GPL",
        Path(ANNOTATIONS_DIR) / "GPL",
    ]

    for gpl_dir in search_dirs:
        if not gpl_dir.is_dir():
            continue

        candidate = gpl_dir / f"{norm}.csv"
        if candidate.exists():
            return str(candidate)

        if not norm.startswith("GPL"):
            candidate = gpl_dir / f"GPL{norm}.csv"
            if candidate.exists():
                return str(candidate)

    return None


def list_local_annotations() -> dict:
    """List all available local annotation resources.

    Returns a dict with keys:
    - gpl_platforms: list of GPL IDs with local annotation files
    - genome_annotations: list of genome annotation files
    - gene_crossrefs: list of gene cross-reference files
    """
    anno_path = Path(ANNOTATIONS_DIR)
    result: dict = {"gpl_platforms": [], "genome_annotations": [], "gene_crossrefs": []}

    gpl_dir = anno_path / "GPL"
    if gpl_dir.is_dir():
        for f in sorted(gpl_dir.glob("GPL*.csv")):
            result["gpl_platforms"].append(f.stem)

    for name in ("anno_grch38.csv", "anno_gc_vm32.csv"):
        if (anno_path / name).exists():
            result["genome_annotations"].append(name)

    for name in ("ncbi_trans2gene.csv",):
        if (anno_path / name).exists():
            result["gene_crossrefs"].append(name)

    return result


def get_annotation_path(filename: str) -> str | None:
    """Get the full path to an annotation file. Returns None if not found."""
    p = Path(ANNOTATIONS_DIR) / filename
    if p.exists():
        return str(p)
    p = Path(ANNOTATIONS_DIR) / "GPL" / filename
    if p.exists():
        return str(p)
    return None


def save_new_annotation(platform: str, probe_df) -> str:
    """Save a new GPL annotation (probe_id → gene_symbol) to SHARED/annotations/GPL/.

    Args:
        platform: GPL ID, e.g. "GPL12345"
        probe_df: DataFrame with columns [probe_id, gene_symbol]

    Returns: path where the file was saved.
    """
    import pandas as pd

    norm = platform.upper().strip()
    if not norm.startswith("GPL"):
        norm = f"GPL{norm}"

    gpl_dir = Path(SHARED_DIR) / "annotations" / "GPL"
    gpl_dir.mkdir(parents=True, exist_ok=True)

    out_path = gpl_dir / f"{norm}.csv"
    df = pd.DataFrame(probe_df)
    required = {"probe_id", "gene_symbol"}
    if not required.issubset(df.columns):
        raise ValueError(f"DataFrame must have columns {required}, got {set(df.columns)}")

    df[["probe_id", "gene_symbol"]].to_csv(out_path, index=False)
    print(f"Annotation saved: {out_path} ({len(df)} probe-gene pairs)")
    return str(out_path)


# ══════════════════════════════════════════════════════════════════
#  NCBI E-utilities helpers
# ══════════════════════════════════════════════════════════════════

def _ncbi_get(endpoint: str, params: dict, timeout: int = 30, max_retries: int = 3) -> dict | None:
    """Fire an NCBI E-utility GET request with retry, bad-key auto-detection, and rate limiting."""
    last_err = None
    attempts = 0
    max_total = max_retries + len(_NCBI_API_KEYS)
    loops = 0
    while attempts < max_retries and loops < max_total:
        loops += 1
        _ncbi_throttle()
        p = dict(params)
        p.setdefault("retmode", "json")
        p["tool"] = "DataMiner"
        cred = _ncbi_next_key()
        if cred:
            p["api_key"] = cred[1]
            p["email"] = cred[0]
        url = f"{_NCBI_BASE}{endpoint}?{urllib.parse.urlencode(p)}"
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as he:
            body = ""
            try:
                body = he.read().decode("utf-8", errors="replace")[:500]
            except Exception:
                pass
            if he.code == 400 and "api_key" in body.lower() and "invalid" in body.lower():
                if cred:
                    bad_idx = next(
                        (i for i, k in enumerate(_NCBI_API_KEYS) if k == cred), -1
                    )
                    if bad_idx >= 0:
                        _ncbi_bad_keys.add(bad_idx)
                        print(f"NCBI: API key for {cred[0]} is invalid — removed from rotation")
                continue
            last_err = he
            attempts += 1
            if attempts < max_retries:
                wait = 1.5 * attempts
                print(f"NCBI {endpoint} attempt {attempts} failed: {he} — retrying in {wait:.0f}s")
                time.sleep(wait)
        except Exception as e:
            last_err = e
            attempts += 1
            if attempts < max_retries:
                wait = 1.5 * attempts
                print(f"NCBI {endpoint} attempt {attempts} failed: {e} — retrying in {wait:.0f}s")
                time.sleep(wait)
    print(f"NCBI request failed ({endpoint}) after {attempts} attempts: {last_err}")
    return None


# ══════════════════════════════════════════════════════════════════
#  GEO search via NCBI E-utilities
# ══════════════════════════════════════════════════════════════════

def search_geo(
    query: str,
    organism: str | None = None,
    max_results: int = 20,
) -> list[dict]:
    """Search GEO for datasets matching the query.

    Returns list of dicts with keys: gse_id, title, summary, organism, n_samples, gpl, pdat.
    """
    term = query.strip()
    if re.match(r"^GSE\d+$", term, re.IGNORECASE):
        term = f"{term}[ACCN]"

    terms = [term]
    if organism:
        terms.append(f"{organism}[Organism]")
    term = " AND ".join(terms)

    search_data = _ncbi_get("esearch.fcgi", {
        "db": "gds",
        "term": term,
        "retmax": max_results,
        "usehistory": "y",
    })
    if search_data is None:
        print("GEO search failed: could not reach NCBI")
        return []

    id_list = search_data.get("esearchresult", {}).get("idlist", [])
    total_count = int(search_data.get("esearchresult", {}).get("count", 0))
    if not id_list:
        return []

    ids_str = ",".join(id_list)
    summary_data = _ncbi_get("esummary.fcgi", {"db": "gds", "id": ids_str})
    if summary_data is None:
        print(f"GEO esummary failed — search found {total_count} results but couldn't fetch details. "
              f"Try get_geo_info(gse_id) for specific datasets.")
        return []

    results = []
    for uid in id_list:
        doc = summary_data.get("result", {}).get(uid, {})
        if not doc or "error" in doc:
            continue

        accession = doc.get("accession", "")
        if not accession.startswith("GSE"):
            gse = doc.get("gse", "")
            accession = f"GSE{gse}" if gse else accession

        results.append({
            "gse_id": accession,
            "title": doc.get("title", ""),
            "summary": doc.get("summary", "")[:300],
            "organism": doc.get("taxon", ""),
            "n_samples": doc.get("n_samples", 0),
            "gpl": doc.get("gpl", ""),
            "pdat": doc.get("pdat", ""),
        })

    return results


# ══════════════════════════════════════════════════════════════════
#  GEO detailed info — single GSE lookup
# ══════════════════════════════════════════════════════════════════

def get_geo_info(gse_id: str) -> dict | None:
    """Precise lookup of a single GSE ID via NCBI E-utilities.

    Returns dict with: gse_id, title, summary, organism, n_samples,
    gpl (list), platform_type, pdat, suppl_files (list of filenames).
    Returns None if not found.
    """
    gse_id = gse_id.strip().upper()
    if not gse_id.startswith("GSE"):
        gse_id = f"GSE{gse_id}"

    search_data = _ncbi_get("esearch.fcgi", {
        "db": "gds",
        "term": f"{gse_id}[ACCN]",
        "retmax": 5,
    })
    if search_data is None:
        return None

    id_list = search_data.get("esearchresult", {}).get("idlist", [])
    if not id_list:
        return None

    summary_data = _ncbi_get("esummary.fcgi", {"db": "gds", "id": ",".join(id_list)})
    if summary_data is None:
        return None

    doc = None
    for uid in id_list:
        candidate = summary_data.get("result", {}).get(uid, {})
        if not candidate or "error" in candidate:
            continue
        acc = candidate.get("accession", "")
        if not acc.startswith("GSE"):
            gse_num = candidate.get("gse", "")
            acc = f"GSE{gse_num}" if gse_num else acc
        if acc.upper() == gse_id:
            doc = candidate
            break
    if doc is None and id_list:
        doc = summary_data.get("result", {}).get(id_list[0], {})

    if not doc or "error" in doc:
        return None

    accession = doc.get("accession", "")
    if not accession.startswith("GSE"):
        gse_num = doc.get("gse", "")
        accession = f"GSE{gse_num}" if gse_num else accession

    gpl_raw = doc.get("gpl", "")
    gpl_list = [g.strip() for g in gpl_raw.split(";") if g.strip()] if isinstance(gpl_raw, str) else [gpl_raw]
    gpl_list = [f"GPL{g}" if g and not g.upper().startswith("GPL") else g for g in gpl_list]

    info: dict = {
        "gse_id": accession,
        "title": doc.get("title", ""),
        "summary": doc.get("summary", ""),
        "organism": doc.get("taxon", ""),
        "n_samples": doc.get("n_samples", 0),
        "gpl": gpl_list,
        "platform_type": doc.get("ptechtype", ""),
        "pdat": doc.get("pdat", ""),
        "suppl_files": [],
    }

    info["suppl_files"] = _fetch_suppl_files(gse_id)
    return info


def list_ftp_dir(url: str, timeout: int = 60) -> list[str]:
    """List filenames in an NCBI FTP directory (HTML over HTTPS).

    Shared utility used by geo.py and acquire.py.
    Filters out parent-dir links, query strings, and external URLs.
    """
    import requests as _requests
    resp = _requests.get(url, timeout=timeout)
    resp.raise_for_status()
    links = re.findall(r'href="([^"]+)"', resp.text)
    return [
        link.rstrip("/") for link in links
        if link not in (".", "..", "../")
        and not link.startswith("?")
        and not link.startswith("/")
        and not link.startswith("http")
    ]


def _geo_nnn(accession: str) -> str:
    """Build the NCBI FTP nnn-folder segment: GSE39582 → GSE39nnn."""
    prefix = re.match(r"^[A-Za-z]+", accession)
    pfx = prefix.group() if prefix else ""
    num = re.sub(r"^[A-Za-z]+", "", accession)
    if len(num) <= 3:
        return f"{pfx}nnn"
    return f"{pfx}{num[:-3]}nnn"


def _fetch_suppl_files(gse_id: str) -> list[str]:
    """Fetch supplementary file list from the GEO FTP listing page."""
    gse_id = gse_id.upper()
    nnn = _geo_nnn(gse_id)
    url = f"https://ftp.ncbi.nlm.nih.gov/geo/series/{nnn}/{gse_id}/suppl/"
    try:
        return list_ftp_dir(url, timeout=20)
    except Exception:
        return []


# ══════════════════════════════════════════════════════════════════
#  Generic file download with retry & caching
# ══════════════════════════════════════════════════════════════════

def download_file(url: str, dest: str, timeout: int = 120, max_retries: int = 3) -> str | None:
    """Download a file from HTTP/FTP with cache check, atomic write, and retry.

    Returns dest path on success, None on failure.
    """
    import requests as _requests

    dest_path = Path(dest)
    if dest_path.exists() and dest_path.stat().st_size > 0:
        print(f"Found cached: {dest}")
        return str(dest_path)

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = str(dest_path) + ".tmp"

    backoff_base = 5
    last_err = ""

    for attempt in range(1, max_retries + 1):
        try:
            with _requests.get(url, stream=True, timeout=timeout) as r:
                r.raise_for_status()
                downloaded = 0
                progress_threshold = 10 * 1024 * 1024
                next_report = progress_threshold

                with open(tmp_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 64):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            if downloaded >= next_report:
                                print(f"  downloaded {downloaded // (1024 * 1024)} MB ...")
                                next_report += progress_threshold

            os.rename(tmp_path, str(dest_path))
            print(f"Downloaded: {dest} ({downloaded // 1024} KB)")
            return str(dest_path)

        except Exception as e:
            last_err = str(e)
            if Path(tmp_path).exists():
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            if attempt < max_retries:
                wait = backoff_base * (3 ** (attempt - 1))
                print(f"  retry {attempt}/{max_retries} in {wait}s — {last_err}")
                time.sleep(wait)

    print(f"Download failed after {max_retries} attempts: {last_err}")
    return None


# ══════════════════════════════════════════════════════════════════
#  Web search via ZhipuAI search_pro
# ══════════════════════════════════════════════════════════════════

def web_search(query: str, max_results: int = 10) -> list[dict]:
    """Search the web using ZhipuAI's search_pro engine.

    Returns list of dicts with: title, url, content, source.
    """
    if not _GLM_API_KEY:
        return [{"error": "GLM_API_KEY not configured for web search"}]

    api_url = "https://open.bigmodel.cn/api/paas/v4/tools"
    headers = {
        "Authorization": f"Bearer {_GLM_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = json.dumps({
        "request_id": "web_search",
        "tool": "web-search-pro",
        "messages": [{"role": "user", "content": query}],
        "stream": False,
    }).encode()

    try:
        req = urllib.request.Request(api_url, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
    except Exception as e:
        return [{"error": f"Web search failed: {e}"}]

    results = []
    choices = data.get("choices", [])
    for choice in choices:
        msg = choice.get("message", {})
        tool_calls = msg.get("tool_calls", [])
        for tc in tool_calls:
            search_results = tc.get("search_result", []) or []
            for sr in search_results[:max_results]:
                results.append({
                    "title": sr.get("title", ""),
                    "url": sr.get("link", ""),
                    "content": sr.get("content", "")[:500],
                    "source": sr.get("media", ""),
                })
    return results[:max_results]


# ══════════════════════════════════════════════════════════════════
#  Data Pool — check & retrieve from global clean data cache
# ══════════════════════════════════════════════════════════════════

def _safe_pool_id(dataset_id: str) -> str:
    return dataset_id.replace("/", "_").replace("\\", "_").replace("..", "_").strip(".")


def check_data_pool(dataset_id: str) -> dict | None:
    """Check if a dataset exists in the global data pool.

    Returns metadata dict if found (dataset_id, files, processed_at, ...),
    or None if not in pool.
    """
    if not POOL_DIR:
        return None
    meta_path = Path(POOL_DIR) / _safe_pool_id(dataset_id) / "metadata.json"
    if not meta_path.exists():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def copy_from_pool(dataset_id: str, dest_dir: str | None = None) -> list[str]:
    """Copy all data files from the pool to the outputs directory.

    Args:
        dataset_id: e.g. "GSE39582"
        dest_dir: target directory (defaults to WORKSPACE/outputs)

    Returns list of copied file paths, or empty list if not in pool.
    """
    import shutil
    if not POOL_DIR:
        return []
    src_dir = Path(POOL_DIR) / _safe_pool_id(dataset_id)
    if not src_dir.exists():
        return []

    target = Path(dest_dir) if dest_dir else Path(os.environ.get("WORKSPACE", ".")) / "outputs"
    target.mkdir(parents=True, exist_ok=True)

    copied = []
    for f in sorted(src_dir.iterdir()):
        if f.is_file() and f.name != "metadata.json":
            shutil.copy2(f, target / f.name)
            copied.append(str(target / f.name))
            print(f"Copied from pool: {f.name}")
    return copied


def save_to_pool(dataset_id: str, files: list[str], source: str = "",
                 organism: str = "", n_samples: int = 0) -> bool:
    """Request saving cleaned data files to the global data pool.

    In subprocess mode: writes directly to the pool directory.
    In Docker mode: pool is read-only, so this writes a manifest file
    to outputs/ that the host-side agent picks up after execution.

    Returns True on success.
    """
    import shutil
    import tempfile
    from datetime import datetime, timezone

    manifest = {
        "dataset_id": dataset_id,
        "source": source,
        "organism": organism,
        "n_samples": n_samples,
        "files": [],
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }

    existing_files = []
    for fp in files:
        src = Path(fp)
        if src.exists() and src.is_file():
            existing_files.append(src.name)
    manifest["files"] = existing_files

    if not POOL_DIR or not os.access(POOL_DIR, os.W_OK):
        workspace = os.environ.get("WORKSPACE", ".")
        manifest_path = Path(workspace) / "outputs" / ".pool_manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Data pool: manifest written for {dataset_id} ({len(existing_files)} files)")
        return True

    safe_id = _safe_pool_id(dataset_id)
    pool_base = Path(POOL_DIR)
    pool_base.mkdir(parents=True, exist_ok=True)
    target = pool_base / safe_id

    tmp = None
    try:
        tmp = Path(tempfile.mkdtemp(prefix=f".pool_tmp_{safe_id}_", dir=pool_base))
        for fp in files:
            src = Path(fp)
            if src.exists() and src.is_file():
                shutil.copy2(src, tmp / src.name)

        (tmp / "metadata.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        if target.exists():
            old_tmp = target.with_suffix(".old")
            target.rename(old_tmp)
            tmp.rename(target)
            shutil.rmtree(old_tmp, ignore_errors=True)
        else:
            tmp.rename(target)

        print(f"Data pool: saved {dataset_id} ({len(existing_files)} files)")
        return True
    except Exception as e:
        print(f"Data pool save failed: {e}")
        if tmp and Path(tmp).exists():
            shutil.rmtree(tmp, ignore_errors=True)
        return False


# ══════════════════════════════════════════════════════════════════
#  Cohort registry — list & search curated cohort datasets
# ══════════════════════════════════════════════════════════════════

def _load_cohort_registry() -> list[dict]:
    """Load cohort_registry.csv from the LIBS directory."""
    registry_path = Path(LIBS_DIR) / "cohort_registry.csv"
    if not registry_path.exists():
        return []
    try:
        with open(registry_path, "r", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except Exception as e:
        print(f"Failed to load cohort registry: {e}")
        return []


def list_cohorts(source: str | None = None) -> list[dict]:
    """List available curated cohorts from cohort_registry.csv.

    Args:
        source: optional filter by source (e.g. "GEO", "TCGA")

    Returns list of dicts with: source, cohort_id, name, description,
    organism, data_types, n_samples, access_url.
    """
    rows = _load_cohort_registry()
    if source:
        src_lower = source.strip().lower()
        rows = [r for r in rows if r.get("source", "").strip().lower() == src_lower]
    return rows


def search_cohorts(query: str, source: str | None = None) -> list[dict]:
    """Search cohort_registry.csv by keyword matching on name, description, data_types.

    Case-insensitive. Optionally filter by source.
    """
    rows = list_cohorts(source=source)
    q = query.strip().lower()
    if not q:
        return rows

    matched = []
    for row in rows:
        searchable = " ".join([
            row.get("name", ""),
            row.get("description", ""),
            row.get("data_types", ""),
        ]).lower()
        if q in searchable:
            matched.append(row)
    return matched
