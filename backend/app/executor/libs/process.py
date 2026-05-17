"""Data processing utilities — mounted at /libs, importable by Agent code.

Usage in Agent-generated code:
    from process import lookup_alias, write_data_dictionary, detect_common_missing
    from process import probe_to_gene, entrez_to_symbol, ensembl_to_symbol, auto_convert_ids
"""

from __future__ import annotations
import os
import re
import csv
from pathlib import Path

import pandas as pd
import numpy as np


LIBS_DIR = os.environ.get("LIBS", "/libs")
GLOBAL_DIR = os.environ.get("GLOBAL", "/global")
ANNOTATIONS_DIR = os.environ.get("ANNOTATIONS", "/annotations")


def lookup_alias(
    value: str,
    field_name: str,
    dict_path: str | None = None,
    growth_path: str | None = None,
) -> dict | None:
    """Look up a raw clinical value in the alias dictionary.

    Checks the growth dictionary first (user corrections), then the seed dictionary.
    Returns dict with keys: standard_value, ontology_system, ontology_code, confidence
    or None if not found.
    """
    if dict_path is None:
        dict_path = os.path.join(LIBS_DIR, "alias_dict.csv")
    if growth_path is None:
        growth_path = os.path.join(GLOBAL_DIR, "alias_growth.csv")

    value_lower = value.strip().lower()

    for path in (growth_path, dict_path):
        if not os.path.exists(path):
            continue
        try:
            df = pd.read_csv(path)
            mask = (
                (df["field_name"].str.lower() == field_name.lower())
                & (df["raw_value"].str.lower() == value_lower)
            )
            matches = df[mask]
            if not matches.empty:
                row = matches.iloc[0]
                return {
                    "standard_value": row.get("standard_value", ""),
                    "ontology_system": row.get("ontology_system", ""),
                    "ontology_code": row.get("ontology_code", ""),
                    "confidence": "high",
                }
        except Exception:
            continue

    return None


def append_alias_growth(
    field_name: str,
    raw_value: str,
    standard_value: str,
    ontology_system: str = "",
    ontology_code: str = "",
    confidence: str = "high",
    path: str | None = None,
):
    """Append a new alias mapping to the growth dictionary."""
    if path is None:
        path = os.path.join(GLOBAL_DIR, "alias_growth.csv")

    p = Path(path)
    file_exists = p.exists() and p.stat().st_size > 0

    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow([
                "field_name", "raw_value", "standard_value",
                "ontology_system", "ontology_code", "confidence",
            ])
        writer.writerow([
            field_name, raw_value, standard_value,
            ontology_system, ontology_code, confidence,
        ])


def write_data_dictionary(
    mappings: list[dict],
    output_path: str,
):
    """Write a data_dictionary.csv from a list of mapping dicts.

    Each dict should have: field_name, raw_value, standard_value,
    ontology_system, ontology_code, confidence, count.
    """
    cols = [
        "field_name", "raw_value", "standard_value",
        "ontology_system", "ontology_code", "confidence", "count",
    ]
    df = pd.DataFrame(mappings)
    for c in cols:
        if c not in df.columns:
            df[c] = ""
    df = df[cols]
    df.to_csv(output_path, index=False)
    print(f"Data dictionary written: {output_path} ({len(df)} entries)")


def detect_common_missing(series: pd.Series) -> pd.Series:
    """Detect and unify common missing value representations.

    Converts various missing patterns to pd.NA:
    - Empty strings, whitespace-only
    - "NA", "N/A", "n/a", "na", "NaN", "nan", "null", "NULL", "None"
    - "--", "-", ".", "?"
    - "unknown", "not available", "not reported", "undetermined"
    """
    missing_patterns = {
        "", "na", "n/a", "nan", "null", "none", "--", "-", ".", "?",
        "unknown", "not available", "not reported", "undetermined",
        "not done", "not evaluated", "indeterminate", "equivocal",
    }

    def _is_missing(val) -> bool:
        if pd.isna(val):
            return True
        s = str(val).strip().lower()
        return s in missing_patterns

    return series.map(lambda x: pd.NA if _is_missing(x) else x)


# ---------------------------------------------------------------------------
# Gene ID conversion utilities
# ---------------------------------------------------------------------------

def probe_to_gene(
    expr_df: pd.DataFrame,
    gpl_df: pd.DataFrame,
    method: str = "mean",
) -> tuple[pd.DataFrame, dict]:
    """Convert probe-level expression matrix to gene-level.

    Parameters
    ----------
    expr_df : DataFrame with probe_id index and sample columns.
    gpl_df  : DataFrame with columns ``probe_id`` and ``gene_symbol``.
    method  : Aggregation for duplicate genes — "mean", "max", or "median".

    Returns
    -------
    (gene_df, report) where report summarises the mapping.
    """
    total_probes = len(expr_df)

    gpl = gpl_df[["probe_id", "gene_symbol"]].copy()
    gpl["probe_id"] = gpl["probe_id"].astype(str).str.strip()
    gpl["gene_symbol"] = gpl["gene_symbol"].astype(str).str.strip()

    gpl = gpl[
        gpl["gene_symbol"].notna()
        & (gpl["gene_symbol"] != "")
        & (gpl["gene_symbol"] != "nan")
        & (gpl["gene_symbol"] != "---")
    ]

    has_multi = gpl["gene_symbol"].str.contains("///", na=False)
    gpl.loc[has_multi, "gene_symbol"] = (
        gpl.loc[has_multi, "gene_symbol"].str.split("///").str[0].str.strip()
    )

    probe2gene = dict(zip(gpl["probe_id"], gpl["gene_symbol"]))

    df = expr_df.copy()
    df.index = df.index.astype(str).str.strip()
    df["_gene_symbol"] = df.index.map(probe2gene)
    df = df.dropna(subset=["_gene_symbol"])
    mapped_probes = len(df)

    agg_func = {"mean": "mean", "max": "max", "median": "median"}[method]
    gene_df = df.drop(columns=["_gene_symbol"]).groupby(df["_gene_symbol"]).agg(agg_func)
    gene_df.index.name = "gene_symbol"

    final_genes = len(gene_df)
    rate = mapped_probes / total_probes if total_probes else 0.0
    print(
        f"Probe→Gene: {mapped_probes}/{total_probes} probes mapped to "
        f"{final_genes} genes (rate={rate:.1%})"
    )

    report = {
        "total_probes": total_probes,
        "mapped_probes": mapped_probes,
        "final_genes": final_genes,
        "mapping_rate": round(rate, 4),
        "method": method,
    }
    return gene_df, report


def _map_and_dedup(
    expr_df: pd.DataFrame,
    id2sym: dict,
    label: str,
    strip_version: str = r"\.0$",
) -> tuple[pd.DataFrame, dict]:
    """Map expression index to gene symbols and collapse duplicates by max-mean.

    Shared logic for entrez_to_symbol / ensembl_to_symbol.
    """
    total = len(expr_df)
    df = expr_df.copy()
    df.index = df.index.astype(str).str.strip().str.replace(strip_version, "", regex=True)
    df["_sym"] = df.index.map(id2sym)
    df = df[df["_sym"].notna() & (df["_sym"] != "") & (df["_sym"] != "nan")]
    mapped = len(df)

    symbols = df.pop("_sym")
    if symbols.duplicated().any():
        df["_mean"] = df.mean(axis=1)
        df["_sym"] = symbols
        df = df.sort_values("_mean", ascending=False).drop_duplicates(subset="_sym", keep="first")
        symbols = df.pop("_sym")
        df = df.drop(columns=["_mean"])
    df.index = symbols.values
    df.index.name = "gene_symbol"

    rate = mapped / total if total else 0.0
    print(f"{label}: {mapped}/{total} IDs mapped to {len(df)} genes (rate={rate:.1%})")
    report = {
        "total_probes": total, "mapped_probes": mapped,
        "final_genes": len(df), "mapping_rate": round(rate, 4), "method": "max_mean",
    }
    return df, report


def entrez_to_symbol(
    expr_df: pd.DataFrame,
    xref_path: str | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Convert Entrez Gene ID index to Gene Symbol.

    Parameters
    ----------
    expr_df   : DataFrame with Entrez Gene ID index.
    xref_path : Path to ncbi_trans2gene.csv.  Defaults to
                ``ANNOTATIONS/ncbi_trans2gene.csv``.

    Returns
    -------
    (symbol_df, report)
    """
    if xref_path is None:
        xref_path = os.path.join(ANNOTATIONS_DIR, "ncbi_trans2gene.csv")

    xref = pd.read_csv(xref_path, low_memory=False)
    xref["ncbi_gene_id"] = xref["ncbi_gene_id"].astype(str).str.strip()
    xref["symbol"] = xref["symbol"].astype(str).str.strip()
    id2sym = dict(zip(xref["ncbi_gene_id"], xref["symbol"]))

    return _map_and_dedup(expr_df, id2sym, "Entrez→Symbol", strip_version=r"\.0$")


def ensembl_to_symbol(
    expr_df: pd.DataFrame,
    anno_path: str | None = None,
    organism: str = "human",
) -> tuple[pd.DataFrame, dict]:
    """Convert Ensembl Gene ID index to Gene Symbol.

    Parameters
    ----------
    expr_df   : DataFrame with Ensembl ID index (ENSG… / ENSMUSG…).
    anno_path : Path to annotation CSV.  Defaults by *organism*:
                human → ``anno_grch38.csv``, mouse → ``anno_gc_vm32.csv``.
    organism  : "human" or "mouse".

    Returns
    -------
    (symbol_df, report)
    """
    if anno_path is None:
        fname = "anno_grch38.csv" if organism == "human" else "anno_gc_vm32.csv"
        anno_path = os.path.join(ANNOTATIONS_DIR, fname)

    anno = pd.read_csv(anno_path)
    anno["ensembl_gene_id"] = anno["ensembl_gene_id"].astype(str).str.strip()
    anno["gene_symbol"] = anno["gene_symbol"].astype(str).str.strip()
    ens2sym = dict(zip(anno["ensembl_gene_id"], anno["gene_symbol"]))

    return _map_and_dedup(expr_df, ens2sym, "Ensembl→Symbol", strip_version=r"\.\d+$")


_PROBE_PATTERNS = [
    re.compile(r"^\d+_at$", re.IGNORECASE),      # Affymetrix
    re.compile(r"^ILMN_\d+$", re.IGNORECASE),     # Illumina
    re.compile(r"^A_\d+_P\d+$", re.IGNORECASE),   # Agilent
    re.compile(r"^TC\d+$", re.IGNORECASE),         # Transcriptome Cluster
]


def auto_convert_ids(
    expr_df: pd.DataFrame,
    organism: str = "human",
    gpl_df: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Auto-detect ID type and convert to gene symbols.

    Detection uses the first 50 index values:
    - All numeric → Entrez
    - ENSG / ENSMUSG pattern → Ensembl
    - Known probe patterns → Probe (requires *gpl_df*)
    - Otherwise → already gene symbols, returned as-is.

    Returns
    -------
    (converted_df, report) where report includes ``detected_type``.
    """
    sample = expr_df.index[:50].astype(str).str.strip()

    is_numeric = sample.str.replace(r"\.\d+$", "", regex=True).str.match(r"^\d+$")
    if is_numeric.all():
        nums = sample.str.replace(r"\.\d+$", "", regex=True).astype(int)
        start = int(nums[0])
        is_sequential = (nums.values == np.arange(start, start + len(nums))).all()
        if is_sequential and start <= 1:
            print("Auto-detect: IDs look like sequential row numbers, not Entrez — treating as-is.")
            report = {
                "total_probes": len(expr_df), "mapped_probes": len(expr_df),
                "final_genes": len(expr_df), "mapping_rate": 1.0,
                "method": "none", "detected_type": "row_index_skipped",
            }
            return expr_df.copy(), report
        print("Auto-detect: Entrez Gene IDs")
        df, report = entrez_to_symbol(expr_df)
        report["detected_type"] = "entrez"
        return df, report

    ensembl_pat = re.compile(r"^ENS(MUS)?G\d+(\.\d+)?$", re.IGNORECASE)
    if sample.map(lambda x: bool(ensembl_pat.match(x))).sum() > len(sample) * 0.5:
        print("Auto-detect: Ensembl Gene IDs")
        df, report = ensembl_to_symbol(expr_df, organism=organism)
        report["detected_type"] = "ensembl"
        return df, report

    probe_hits = sum(
        1 for val in sample
        if any(p.match(val) for p in _PROBE_PATTERNS)
    )
    if probe_hits > len(sample) * 0.5:
        print("Auto-detect: Probe IDs")
        if gpl_df is None:
            raise ValueError(
                "Probe IDs detected but no gpl_df provided. "
                "Please supply the GPL annotation DataFrame."
            )
        df, report = probe_to_gene(expr_df, gpl_df)
        report["detected_type"] = "probe"
        return df, report

    print("Auto-detect: IDs appear to be gene symbols already — no conversion needed.")
    report = {
        "total_probes": len(expr_df),
        "mapped_probes": len(expr_df),
        "final_genes": len(expr_df),
        "mapping_rate": 1.0,
        "method": "none",
        "detected_type": "symbol",
    }
    return expr_df.copy(), report
