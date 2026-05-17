"""GDC (Genomic Data Commons) / TCGA direct API tools.

Use when UCSC Xena doesn't have what you need (latest GDC data, specific file types).

Usage:
    from gdc import search_gdc_projects, search_gdc_files, download_gdc_file
"""

from __future__ import annotations
import os
import json

try:
    import requests
except ImportError:
    requests = None  # type: ignore

import pandas as pd

from acquire import download_file

GDC_BASE = "https://api.gdc.cancer.gov"
SHARED_DIR = os.environ.get("SHARED", "/shared")


def search_gdc_projects(query: str | None = None, disease_type: str | None = None,
                        max_results: int = 50) -> list[dict]:
    """Search GDC projects (TCGA, TARGET, etc.).

    Returns list of dicts: project_id, name, disease_type, primary_site,
    program_name, summary (case_count, file_count, data_categories).
    """
    if requests is None:
        return [{"error": "requests library not available"}]

    try:
        filters = None
        conditions = []
        if query:
            conditions.append({
                "op": "=", "content": {
                    "field": "project_id", "value": f"*{query}*"
                }
            })
        if disease_type:
            conditions.append({
                "op": "=", "content": {
                    "field": "disease_type", "value": f"*{disease_type}*"
                }
            })

        params: dict = {
            "fields": "project_id,name,disease_type,primary_site,program.name,summary.case_count,summary.file_count,summary.data_categories.data_category",
            "size": str(max_results),
            "sort": "summary.case_count:desc",
        }
        if conditions:
            if len(conditions) == 1:
                filters = conditions[0]
            else:
                filters = {"op": "and", "content": conditions}
            params["filters"] = json.dumps(filters)

        resp = requests.get(f"{GDC_BASE}/projects", params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        results = []
        for hit in data.get("data", {}).get("hits", []):
            summary = hit.get("summary", {})
            results.append({
                "project_id": hit.get("project_id", ""),
                "name": hit.get("name", ""),
                "disease_type": hit.get("disease_type", ""),
                "primary_site": hit.get("primary_site", ""),
                "program_name": hit.get("program", {}).get("name", ""),
                "case_count": summary.get("case_count", 0),
                "file_count": summary.get("file_count", 0),
            })
        return results

    except Exception as e:
        print(f"GDC project search failed: {e}")
        return []


def search_gdc_files(project: str | None = None, data_type: str | None = None,
                     data_format: str | None = None, access: str = "open",
                     max_results: int = 50) -> list[dict]:
    """Search GDC files by project, data type, and format.

    Common data_type values: "Gene Expression Quantification",
        "Masked Somatic Mutation", "Copy Number Segment", "Clinical Supplement"
    Common data_format values: "TSV", "MAF", "XLSX"
    """
    if requests is None:
        return [{"error": "requests library not available"}]

    try:
        conditions = []
        if project:
            conditions.append({
                "op": "=", "content": {"field": "cases.project.project_id", "value": project}
            })
        if data_type:
            conditions.append({
                "op": "=", "content": {"field": "data_type", "value": data_type}
            })
        if data_format:
            conditions.append({
                "op": "=", "content": {"field": "data_format", "value": data_format}
            })
        conditions.append({
            "op": "=", "content": {"field": "access", "value": access}
        })

        filters = {"op": "and", "content": conditions} if conditions else None

        params: dict = {
            "fields": "file_id,file_name,data_type,data_format,data_category,file_size,access,cases.project.project_id",
            "size": str(max_results),
            "sort": "file_size:desc",
        }
        if filters:
            params["filters"] = json.dumps(filters)

        resp = requests.get(f"{GDC_BASE}/files", params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        results = []
        for hit in data.get("data", {}).get("hits", []):
            cases = hit.get("cases", [])
            project_id = cases[0].get("project", {}).get("project_id", "") if cases else ""
            results.append({
                "file_id": hit.get("file_id", ""),
                "file_name": hit.get("file_name", ""),
                "data_type": hit.get("data_type", ""),
                "data_format": hit.get("data_format", ""),
                "data_category": hit.get("data_category", ""),
                "file_size_mb": round(hit.get("file_size", 0) / 1024 / 1024, 1),
                "project_id": project_id,
            })

        print(f"GDC: found {len(results)} files" +
              (f" for project {project}" if project else ""))
        return results

    except Exception as e:
        print(f"GDC file search failed: {e}")
        return []


def download_gdc_file(file_uuid: str, dest_dir: str | None = None) -> str | None:
    """Download a single open-access file from GDC by UUID.

    Returns local file path or None on failure.
    """
    try:
        if requests is None:
            print("ERROR: requests library not available")
            return None

        resp = requests.get(f"{GDC_BASE}/files/{file_uuid}",
                           params={"fields": "file_name,file_size"},
                           timeout=15)
        resp.raise_for_status()
        meta = resp.json().get("data", {})
        filename = meta.get("file_name", f"{file_uuid}.dat")

        dest = dest_dir or os.path.join(SHARED_DIR, "downloads", "gdc")
        os.makedirs(dest, exist_ok=True)
        dest_path = os.path.join(dest, filename)

        url = f"{GDC_BASE}/data/{file_uuid}"
        return download_file(url, dest_path, timeout=300)

    except Exception as e:
        print(f"GDC download failed for {file_uuid}: {e}")
        return None


def get_gdc_expression_guide(project: str) -> dict:
    """Check what expression data is available for a GDC project and advise.

    GDC stores one file per sample — bulk downloading hundreds of files is slow.
    This function checks availability and returns guidance on the best approach.
    """
    try:
        files = search_gdc_files(
            project=project,
            data_type="Gene Expression Quantification",
            data_format="TSV",
            max_results=10,
        )
        n_files = len(files)
        guide = {
            "project": project,
            "expression_files_found": n_files,
            "recommended_approach": "xena",
            "xena_example": (
                f'from xena import download_xena, parse_xena_expression\n'
                f'path = download_xena("https://gdc.xenahubs.net", "{project}.htseq_counts.tsv")\n'
                f'expr, report = parse_xena_expression(path)'
            ),
        }
        if n_files > 0:
            print(f"GDC has {n_files}+ expression files for {project} (one per sample).")
            print(f"Recommended: Use UCSC Xena for pre-aggregated matrices.")
        else:
            print(f"No expression files found on GDC for {project}.")
            guide["recommended_approach"] = "check_xena_or_cbio"
        return guide
    except Exception as e:
        print(f"GDC expression check failed: {e}")
        return {"project": project, "error": str(e)}
