"""Multi-format data export — mounted at /libs, importable by Agent code.

Usage in Agent-generated code:
    from export import export_dataset
    export_dataset(expr_df, pheno_df, "GSE39582", fmt="csv")
    export_dataset(expr_df, pheno_df, "GSE39582", fmt="h5ad", organism="human")
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import pandas as pd
import numpy as np

def _get_outputs_dir() -> Path:
    return Path(os.environ.get("WORKSPACE", ".")) / "outputs"


def export_dataset(
    expression: pd.DataFrame | None = None,
    phenotype: pd.DataFrame | None = None,
    dataset_id: str = "dataset",
    fmt: str = "csv",
    output_dir: str | None = None,
    organism: str = "human",
) -> list[str]:
    """Export expression and/or phenotype data in the specified format.

    Args:
        expression: genes × samples DataFrame (index=gene IDs, columns=sample IDs)
        phenotype: samples × features DataFrame (index=sample IDs)
        dataset_id: used for output filenames
        fmt: one of "csv", "tsv", "rds", "h5ad"
        output_dir: override output directory (default: workspace/outputs)
        organism: "human" or "mouse" (used for h5ad metadata)

    Returns:
        List of output file paths.
    """
    fmt = fmt.lower().strip()
    if fmt not in ("csv", "tsv", "rds", "h5ad"):
        raise ValueError(f"Unsupported format: {fmt}. Use csv, tsv, rds, or h5ad.")

    out = Path(output_dir) if output_dir else _get_outputs_dir()
    out.mkdir(parents=True, exist_ok=True)
    safe_id = dataset_id.replace("/", "_").replace("\\", "_")

    if fmt == "csv":
        return _export_csv(expression, phenotype, safe_id, out, sep=",", ext="csv")
    elif fmt == "tsv":
        return _export_csv(expression, phenotype, safe_id, out, sep="\t", ext="tsv")
    elif fmt == "rds":
        return _export_rds(expression, phenotype, safe_id, out)
    elif fmt == "h5ad":
        return _export_h5ad(expression, phenotype, safe_id, out, organism)
    return []


def _export_csv(
    expression: pd.DataFrame | None,
    phenotype: pd.DataFrame | None,
    safe_id: str,
    out: Path,
    sep: str,
    ext: str,
) -> list[str]:
    paths = []
    if expression is not None:
        p = out / f"{safe_id}_expression.{ext}"
        expression.to_csv(p, sep=sep)
        paths.append(str(p))
        print(f"Exported expression: {p.name} ({expression.shape})")
    if phenotype is not None:
        p = out / f"{safe_id}_phenotype.{ext}"
        phenotype.to_csv(p, sep=sep)
        paths.append(str(p))
        print(f"Exported phenotype: {p.name} ({phenotype.shape})")
    return paths


def _export_rds(
    expression: pd.DataFrame | None,
    phenotype: pd.DataFrame | None,
    safe_id: str,
    out: Path,
) -> list[str]:
    paths = []
    with tempfile.TemporaryDirectory() as tmp:
        csv_files = []
        if expression is not None:
            expr_csv = Path(tmp) / "expr.csv"
            expression.to_csv(expr_csv)
            csv_files.append(("expr", str(expr_csv), str(out / f"{safe_id}_expression.rds")))
        if phenotype is not None:
            pheno_csv = Path(tmp) / "pheno.csv"
            phenotype.to_csv(pheno_csv)
            csv_files.append(("pheno", str(pheno_csv), str(out / f"{safe_id}_phenotype.rds")))

        for label, csv_path, rds_path in csv_files:
            r_script = f'df <- read.csv("{csv_path}", row.names=1, check.names=FALSE); saveRDS(df, "{rds_path}")'
            try:
                result = subprocess.run(
                    ["Rscript", "-e", r_script],
                    capture_output=True, text=True, timeout=120,
                )
                if result.returncode == 0:
                    paths.append(rds_path)
                    print(f"Exported {label}: {Path(rds_path).name}")
                else:
                    print(f"R export failed for {label}: {result.stderr[:200]}")
            except FileNotFoundError:
                print(f"Rscript not found. Install R to export RDS format. Falling back to CSV.")
                fallback = out / f"{safe_id}_{label}.csv"
                if label == "expr" and expression is not None:
                    expression.to_csv(fallback)
                    paths.append(str(fallback))
                elif label == "pheno" and phenotype is not None:
                    phenotype.to_csv(fallback)
                    paths.append(str(fallback))
            except subprocess.TimeoutExpired:
                print(f"R export timed out for {label}")

    return paths


def _export_h5ad(
    expression: pd.DataFrame | None,
    phenotype: pd.DataFrame | None,
    safe_id: str,
    out: Path,
    organism: str,
) -> list[str]:
    try:
        import anndata as ad
    except ImportError:
        print("anndata not installed. Run: pip install anndata")
        print("Falling back to CSV export.")
        return _export_csv(expression, phenotype, safe_id, out, sep=",", ext="csv")

    if expression is None:
        print("h5ad export requires expression data.")
        return []

    expr_t = expression.T
    obs = phenotype if phenotype is not None else pd.DataFrame(index=expr_t.index)

    common = expr_t.index.intersection(obs.index)
    if len(common) == 0:
        print("Error: no overlapping sample IDs between expression and phenotype.")
        return _export_csv(expression, phenotype, safe_id, out, sep=",", ext="csv")
    if len(common) < len(expr_t):
        print(f"Warning: {len(expr_t) - len(common)} samples in expression but not in phenotype")
    expr_t = expr_t.loc[common]
    obs = obs.loc[common]

    try:
        x_matrix = expr_t.values.astype(np.float32)
    except (ValueError, TypeError):
        print("Warning: expression data contains non-numeric values. Coercing to numeric.")
        x_matrix = pd.to_numeric(expr_t.stack(), errors="coerce").unstack().values.astype(np.float32)

    adata = ad.AnnData(
        X=x_matrix,
        obs=obs,
        var=pd.DataFrame(index=expression.index),
    )
    adata.uns["organism"] = organism
    adata.uns["dataset_id"] = safe_id

    p = out / f"{safe_id}.h5ad"
    adata.write_h5ad(p)
    paths = [str(p)]
    print(f"Exported h5ad: {p.name} ({adata.shape[0]} cells × {adata.shape[1]} genes)")
    return paths
