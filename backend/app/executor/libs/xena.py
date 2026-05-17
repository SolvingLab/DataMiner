"""UCSC Xena data hub tools — mounted at /libs, importable by Agent code.

Xena covers TCGA (33 cancer types), GTEx, PCAWG, TARGET, CCLE, TREEHOUSE, etc.

Usage in Agent-generated code:
    from xena import list_xena_cohorts, list_xena_datasets, search_xena_datasets
    from xena import download_xena, parse_xena_phenotype, parse_xena_expression
"""

from __future__ import annotations
import gzip
import json
import os
import shutil
from pathlib import Path

import pandas as pd
import requests

from acquire import download_file

SHARED_DIR = os.environ.get("SHARED", "/shared")

XENA_HUBS = {
    "tcga": "https://tcga.xenahubs.net",
    "gdc": "https://gdc.xenahubs.net",
    "toil": "https://toil.xenahubs.net",
    "public": "https://ucscpublic.xenahubs.net",
    "pcawg": "https://pcawg.xenahubs.net",
    "atacseq": "https://atacseq.xenahubs.net",
    "icgc": "https://icgc.xenahubs.net",
    "pancanatlas": "https://pancanatlas.xenahubs.net",
    "singlecell": "https://singlecell.xenahubs.net",
    "treehouse": "https://xena.treehouse.gi.ucsc.edu",
}

DEFAULT_HUB = "https://ucscpublic.xenahubs.net"

# Xena .xq query templates (from xenaPython source)
_Q_ALL_COHORTS = """(fn [exclude]
 (map :cohort
  (query {:select [[#sql/call [:distinct #sql/call [:ifnull :cohort "(unassigned)"]] :cohort]]
          :from [:dataset]
          :where [:not [:in :type exclude]]})))"""

_Q_COHORT_SUMMARY = """(fn [exclude]
 (query {:select [:cohort [:%count.* :count]]
         :from [:dataset]
         :where [:not [:in :type exclude]]
         :group-by [:cohort]}))"""

_Q_DATASET_LIST = """(fn [cohorts] (let [count-table {:select [[:dataset.name :dname] [:%count.value :count]] :from [:dataset] :join [:field [:= :dataset.id :dataset_id] :code [:= :field.id :field_id]] :group-by [:dataset.name] :where [:= :field.name "sampleID"]}] (query {:select [:d.name :d.longtitle :count :d.type :d.datasubtype :d.probemap :d.text :d.status [:pm-dataset.text :pmtext]] :from [[:dataset :d]] :left-join [[:dataset :pm-dataset] [:= :pm-dataset.name :d.probemap] count-table [:= :dname :d.name]] :where [:in :d.cohort cohorts]})))"""

_Q_ALL_DATASETS = """(fn [exclude] (let [count-table {:select [[:dataset.name :dname] [:%count.value :count]] :from [:dataset] :join [:field [:= :dataset.id :dataset_id] :code [:= :field.id :field_id]] :group-by [:dataset.name] :where [:= :field.name "sampleID"]}] (query {:select [:d.name :d.longtitle :count :d.type :d.datasubtype :d.probemap :d.text :d.status [:pm-dataset.text :pmtext]] :from [[:dataset :d]] :left-join [[:dataset :pm-dataset] [:= :pm-dataset.name :d.probemap] count-table [:= :dname :d.name]] :where [:not [:in :d.type exclude]]})))"""

_EXCLUDE_TYPES = '["probeMap" "probemap" "genePredExt"]'


# ══════════════════════════════════════════════════════════════════
#  Low-level Xena query helper
# ══════════════════════════════════════════════════════════════════

def _xena_post(hub: str, query: str, timeout: int = 30):
    """POST a Xena query (Clojure S-expression) and return parsed JSON."""
    url = f"{hub.rstrip('/')}/data/"
    resp = requests.post(
        url,
        data=query.encode("utf-8"),
        headers={"Content-Type": "text/plain"},
        timeout=timeout,
    )
    resp.raise_for_status()
    return json.loads(resp.text)


def _xena_call(hub: str, query_template: str, *args, timeout: int = 30):
    """Build and execute a Xena query from a .xq-style lambda template.

    Wraps the template as: (template arg1 arg2 ...) — Clojure IIFE style.
    """
    parts = [query_template] + list(args)
    full_query = "(" + " ".join(parts) + ")"
    return _xena_post(hub, full_query, timeout=timeout)


def _parse_dataset_text(text: str | None) -> dict:
    """Extract metadata from the JSON-encoded 'text' field of a Xena dataset."""
    if not text:
        return {}
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {}


def _normalise_hub(hub: str | None) -> str:
    if hub is None:
        return DEFAULT_HUB
    lower = hub.lower().strip()
    if lower in XENA_HUBS:
        return XENA_HUBS[lower]
    if not lower.startswith("http"):
        return f"https://{lower}"
    return hub.rstrip("/")


# ══════════════════════════════════════════════════════════════════
#  Cohort listing
# ══════════════════════════════════════════════════════════════════

def list_xena_cohorts(hub: str | None = None) -> list[dict]:
    """List all cohorts available on a Xena hub.

    Parameters
    ----------
    hub : Xena hub URL or shortcut (tcga, gdc, toil, public, pcawg, etc.).
          Defaults to the public aggregated hub.

    Returns
    -------
    List of dicts with keys: cohort, count, hub.
    """
    hub = _normalise_hub(hub)
    try:
        raw = _xena_call(hub, _Q_COHORT_SUMMARY, _EXCLUDE_TYPES)
    except Exception as e:
        print(f"Failed to list cohorts from {hub}: {e}")
        return []

    if not isinstance(raw, list):
        print(f"Unexpected response format from {hub}")
        return []

    results: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        cohort = item.get("cohort", "")
        if not cohort or cohort == "(unassigned)":
            continue
        results.append({
            "cohort": cohort,
            "count": item.get("count", 0),
            "hub": hub,
        })

    results.sort(key=lambda x: x.get("count", 0), reverse=True)
    print(f"Found {len(results)} cohorts on {hub}")
    return results


# ══════════════════════════════════════════════════════════════════
#  Dataset listing & search
# ══════════════════════════════════════════════════════════════════

def list_xena_datasets(cohort: str, hub: str | None = None) -> list[dict]:
    """List all datasets for a given cohort.

    Parameters
    ----------
    cohort : Exact cohort name as returned by list_xena_cohorts().
    hub    : Xena hub URL or shortcut.

    Returns
    -------
    List of dicts: name, type, unit, description, cohort, hub.
    """
    hub = _normalise_hub(hub)
    cohort_arg = f'["{cohort}"]'
    try:
        raw = _xena_call(hub, _Q_DATASET_LIST, cohort_arg)
    except Exception as e:
        print(f"Failed to list datasets for cohort '{cohort}': {e}")
        return []

    if not isinstance(raw, list):
        return []

    results: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        meta = _parse_dataset_text(item.get("text"))
        results.append({
            "name": item.get("name", ""),
            "type": item.get("type", item.get("datasubtype", "")),
            "datasubtype": item.get("datasubtype", ""),
            "unit": meta.get("unit", ""),
            "label": meta.get("label", item.get("longtitle", "")),
            "description": item.get("longtitle", ""),
            "cohort": meta.get("cohort", cohort),
            "n_samples": item.get("count", 0),
            "status": item.get("status", ""),
            "hub": hub,
        })

    print(f"Found {len(results)} datasets for cohort '{cohort}'")
    return results


def search_xena_datasets(query: str, hub: str | None = None) -> list[dict]:
    """Search all datasets on a hub by keyword in name, description, or cohort.

    Case-insensitive substring matching.
    """
    hub = _normalise_hub(hub)
    try:
        raw = _xena_call(hub, _Q_ALL_DATASETS, _EXCLUDE_TYPES)
    except Exception as e:
        print(f"Failed to fetch dataset list from {hub}: {e}")
        return []

    if not isinstance(raw, list):
        return []

    q_lower = query.strip().lower()
    results: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        meta = _parse_dataset_text(item.get("text"))
        searchable = " ".join(filter(None, [
            item.get("name"),
            item.get("longtitle"),
            meta.get("cohort"),
            item.get("datasubtype"),
            meta.get("label"),
        ])).lower()
        if q_lower in searchable:
            meta = _parse_dataset_text(item.get("text"))
            results.append({
                "name": item.get("name", ""),
                "type": item.get("type", item.get("datasubtype", "")),
                "unit": meta.get("unit", ""),
                "description": item.get("longtitle", ""),
                "cohort": meta.get("cohort", ""),
                "n_samples": item.get("count", 0),
                "hub": hub,
            })

    print(f"Search '{query}': {len(results)} datasets matched on {hub}")
    return results


# ══════════════════════════════════════════════════════════════════
#  Dataset download
# ══════════════════════════════════════════════════════════════════

def download_xena(
    hub: str,
    dataset: str,
    dest_dir: str | None = None,
) -> str | None:
    """Download a Xena dataset file.

    Tries ``{hub}/download/{dataset}.gz`` first, falls back to uncompressed.
    Decompresses .gz automatically.

    Returns
    -------
    Local file path on success, or None on failure.
    """
    hub = _normalise_hub(hub)
    if dest_dir is None:
        dest_dir = os.path.join(SHARED_DIR, "xena")

    dest_base = Path(dest_dir)
    dest_base.mkdir(parents=True, exist_ok=True)

    safe_name = dataset.replace("/", "__")
    final_path = dest_base / safe_name

    if final_path.exists() and final_path.stat().st_size > 0:
        print(f"Found cached: {final_path}")
        return str(final_path)

    gz_url = f"{hub}/download/{dataset}.gz"
    gz_dest = str(final_path) + ".gz"

    try:
        result = download_file(gz_url, gz_dest)
        if isinstance(result, str) and Path(result).exists():
            with gzip.open(result, "rb") as f_in, open(str(final_path), "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
            os.remove(result)
            print(f"Downloaded and decompressed: {final_path}")
            return str(final_path)
    except Exception:
        if Path(gz_dest).exists():
            os.remove(gz_dest)

    try:
        plain_url = f"{hub}/download/{dataset}"
        result = download_file(plain_url, str(final_path))
        if isinstance(result, str) and Path(result).exists():
            return str(final_path)
    except Exception as e:
        print(f"Download failed for {dataset}: {e}")

    return None


# ══════════════════════════════════════════════════════════════════
#  Parsers
# ══════════════════════════════════════════════════════════════════

def parse_xena_phenotype(path: str) -> pd.DataFrame:
    """Parse a Xena phenotype/clinical TSV file.

    Sets the first column as index and replaces empty strings with NaN.
    """
    df = pd.read_csv(path, sep="\t", index_col=0, low_memory=False)
    df = df.replace(r"^\s*$", pd.NA, regex=True)
    print(f"Phenotype: {df.shape[0]} samples x {df.shape[1]} fields from {Path(path).name}")
    return df


def parse_xena_expression(
    path: str,
    organism: str = "human",
) -> tuple[pd.DataFrame, dict]:
    """Parse a Xena expression matrix TSV (rows=genes/probes, columns=samples).

    Auto-detects ID type and converts to gene symbols using
    ``process.auto_convert_ids``.

    Returns
    -------
    (gene_df, report)
    """
    from process import auto_convert_ids

    df = pd.read_csv(path, sep="\t", index_col=0, low_memory=False)
    df.index = df.index.astype(str).str.strip()
    df.index.name = "feature"

    non_numeric = df.select_dtypes(exclude="number").columns.tolist()
    if non_numeric:
        print(f"Dropping {len(non_numeric)} non-numeric column(s): {non_numeric[:5]}")
        df = df.drop(columns=non_numeric)

    df = df.apply(pd.to_numeric, errors="coerce")
    df = df.dropna(how="all")

    print(f"Expression matrix: {df.shape[0]} features x {df.shape[1]} samples from {Path(path).name}")

    gene_df, report = auto_convert_ids(df, organism=organism)
    return gene_df, report
