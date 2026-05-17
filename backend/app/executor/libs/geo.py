"""GEO data acquisition pipeline — download, parse, and annotate GEO datasets.

Usage:
    from geo import detect_geo_type, download_geo, parse_geo_phenotype, parse_geo_expression
    from geo import fetch_gpl_annotation, download_geo_suppl, download_geo_rnaseq
"""

from __future__ import annotations
import os
import io
import re
import gzip
import fnmatch
from pathlib import Path

import pandas as pd
import numpy as np

from acquire import (
    check_local_annotation, save_new_annotation, download_file,
    get_geo_info, list_ftp_dir, _geo_nnn,
)
from process import probe_to_gene, entrez_to_symbol, auto_convert_ids


SHARED_DIR = os.environ.get("SHARED", "/shared")
ANNOTATIONS_DIR = os.environ.get("ANNOTATIONS", "/annotations")

_MICROARRAY_PLATFORMS = {
    "GPL570", "GPL571", "GPL96", "GPL97", "GPL8300", "GPL91",
    "GPL80", "GPL85", "GPL201", "GPL1261", "GPL339", "GPL81",
    "GPL6244", "GPL6480", "GPL10558", "GPL6947", "GPL6884", "GPL13667",
    "GPL16686", "GPL17586", "GPL21185", "GPL13497",
    "GPL6104", "GPL6883", "GPL6885", "GPL6887",
    "GPL4133", "GPL6848", "GPL14550",
}

_RNASEQ_KEYWORDS = {
    "high-throughput sequencing", "rna-seq", "rnaseq",
    "next-generation sequencing", "ngs", "illumina sequencing",
    "single cell sequencing",
}

_COUNT_FILE_KEYWORDS = [
    "count", "counts", "gene_count", "raw_count", "readcount",
    "feature_count", "featurecounts", "htseq", "rsem",
    "salmon", "kallisto", "star_gene", "expected_count",
]

_COUNT_FILE_EXTENSIONS = {
    ".csv", ".tsv", ".txt", ".csv.gz", ".tsv.gz", ".txt.gz", ".xlsx",
}

_EXCLUDE_NORMALIZED = re.compile(r"(normalized|fpkm|tpm|rpkm|cpm)", re.IGNORECASE)


def _open_text(path: str):
    """Open a file for line-by-line text reading, handling .gz transparently."""
    if path.endswith(".gz"):
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", errors="replace")
    return open(path, "r", encoding="utf-8", errors="replace")


# ══════════════════════════════════════════════════════════════════
#  1. Detect GEO dataset type
# ══════════════════════════════════════════════════════════════════

def detect_geo_type(gse_id: str) -> dict:
    try:
        info = get_geo_info(gse_id)
        if not info:
            return {"type": "unknown", "platforms": [], "suppl_files": [], "gse_info": {}}

        platform_ids = info.get("gpl", [])
        suppl_files = info.get("suppl_files", [])
        platform_type = str(info.get("platform_type", "")).lower()

        types_found: set[str] = set()

        for pid in platform_ids:
            pid_upper = pid.upper() if isinstance(pid, str) else ""
            if pid_upper in _MICROARRAY_PLATFORMS:
                types_found.add("microarray")

        if any(kw in platform_type for kw in _RNASEQ_KEYWORDS):
            types_found.add("rnaseq")
        elif "microarray" in platform_type or "in situ oligonucleotide" in platform_type:
            types_found.add("microarray")

        for sf in suppl_files:
            fname = sf.lower() if isinstance(sf, str) else ""
            if any(kw in fname for kw in _COUNT_FILE_KEYWORDS):
                types_found.add("rnaseq")

        if len(types_found) > 1:
            dtype = "mixed"
        elif len(types_found) == 1:
            dtype = types_found.pop()
        else:
            dtype = "unknown"

        return {
            "type": dtype,
            "platforms": platform_ids,
            "suppl_files": suppl_files,
            "gse_info": info,
        }
    except Exception as e:
        print(f"Error detecting GEO type for {gse_id}: {e}")
        return {"type": "unknown", "platforms": [], "suppl_files": [], "gse_info": {}}


# ══════════════════════════════════════════════════════════════════
#  2. Download GEO series matrix
# ══════════════════════════════════════════════════════════════════

def download_geo(gse_id: str, dest_dir: str | None = None) -> dict:
    try:
        gse_id = gse_id.strip().upper()
        if not gse_id.startswith("GSE"):
            gse_id = f"GSE{gse_id}"

        nnn = _geo_nnn(gse_id)
        base_url = f"https://ftp.ncbi.nlm.nih.gov/geo/series/{nnn}/{gse_id}/matrix/"

        dest = Path(dest_dir) if dest_dir else Path(SHARED_DIR) / "downloads"
        dest.mkdir(parents=True, exist_ok=True)

        print(f"Listing matrix files: {base_url}")
        files = list_ftp_dir(base_url)
        matrix_files = [f for f in files if f.endswith("_series_matrix.txt.gz")]

        if not matrix_files:
            print(f"No series_matrix files found for {gse_id}")
            return {"matrix_paths": [], "gse_id": gse_id, "dest_dir": str(dest)}

        print(f"Found {len(matrix_files)} matrix file(s): {matrix_files}")
        matrix_paths: list[str] = []

        for mf in matrix_files:
            gz_url = base_url + mf
            gz_path = str(dest / mf)
            txt_path = gz_path.replace(".txt.gz", ".txt")

            if Path(txt_path).exists():
                print(f"Already exists: {txt_path}")
                matrix_paths.append(txt_path)
                continue

            print(f"Downloading {mf}...")
            if download_file(gz_url, gz_path) is None:
                continue

            print(f"Decompressing {mf}...")
            with gzip.open(gz_path, "rb") as f_in, open(txt_path, "wb") as f_out:
                while True:
                    chunk = f_in.read(1 << 20)
                    if not chunk:
                        break
                    f_out.write(chunk)

            os.remove(gz_path)
            matrix_paths.append(txt_path)

        print(f"Download complete: {len(matrix_paths)} matrix file(s) in {dest}")
        return {"matrix_paths": matrix_paths, "gse_id": gse_id, "dest_dir": str(dest)}
    except Exception as e:
        print(f"Error downloading GEO data for {gse_id}: {e}")
        return {"matrix_paths": [], "gse_id": gse_id, "dest_dir": str(dest_dir or "")}


# ══════════════════════════════════════════════════════════════════
#  3. Download supplementary files
# ══════════════════════════════════════════════════════════════════

def download_geo_suppl(
    gse_id: str,
    dest_dir: str | None = None,
    pattern: str | None = None,
) -> list[str]:
    try:
        gse_id = gse_id.strip().upper()
        if not gse_id.startswith("GSE"):
            gse_id = f"GSE{gse_id}"

        nnn = _geo_nnn(gse_id)
        base_url = f"https://ftp.ncbi.nlm.nih.gov/geo/series/{nnn}/{gse_id}/suppl/"

        dest = Path(dest_dir) if dest_dir else Path(SHARED_DIR) / "downloads"
        dest.mkdir(parents=True, exist_ok=True)

        print(f"Listing supplementary files: {base_url}")
        files = list_ftp_dir(base_url)

        if pattern:
            files = [f for f in files if fnmatch.fnmatch(f, pattern)]

        if not files:
            print(f"No supplementary files found for {gse_id}"
                  + (f" matching '{pattern}'" if pattern else ""))
            return []

        print(f"Found {len(files)} file(s) to download")
        downloaded: list[str] = []

        for fname in files:
            url = base_url + fname
            local_path = str(dest / fname)

            if Path(local_path).exists():
                print(f"Already exists: {fname}")
                downloaded.append(local_path)
                continue

            print(f"Downloading {fname}...")
            if download_file(url, local_path) is None:
                continue
            downloaded.append(local_path)

        print(f"Downloaded {len(downloaded)} supplementary file(s)")
        return downloaded
    except Exception as e:
        print(f"Error downloading supplementary files for {gse_id}: {e}")
        return []


# ══════════════════════════════════════════════════════════════════
#  4. Parse phenotype / clinical data from series_matrix
# ══════════════════════════════════════════════════════════════════

def parse_geo_phenotype(matrix_path: str) -> pd.DataFrame:
    try:
        sample_ids: list[str] = []
        titles: list[str] = []
        sources: list[str] = []
        platform_ids: list[str] = []
        characteristics: dict[str, list[str]] = {}
        char_keys_ordered: list[str] = []
        n_samples = 0

        with _open_text(matrix_path) as fh:
            for line in fh:
                line = line.rstrip("\n")

                if line.startswith("!Sample_geo_accession"):
                    parts = line.split("\t")[1:]
                    sample_ids = [p.strip().strip('"') for p in parts]
                    n_samples = len(sample_ids)

                elif line.startswith("!Sample_title"):
                    parts = line.split("\t")[1:]
                    titles = [p.strip().strip('"') for p in parts]

                elif line.startswith("!Sample_source_name_ch1"):
                    parts = line.split("\t")[1:]
                    sources = [p.strip().strip('"') for p in parts]

                elif line.startswith("!Sample_platform_id"):
                    parts = line.split("\t")[1:]
                    platform_ids = [p.strip().strip('"') for p in parts]

                elif line.startswith("!Sample_characteristics_ch1"):
                    parts = line.split("\t")[1:]
                    values = [p.strip().strip('"') for p in parts]

                    key = None
                    parsed_vals: list[str] = []
                    for v in values:
                        if ": " in v:
                            k, val = v.split(": ", 1)
                            k = k.strip()
                            if key is None:
                                key = k
                            parsed_vals.append(val.strip())
                        else:
                            parsed_vals.append(v.strip())

                    if key is None:
                        key = f"characteristic_{len(char_keys_ordered) + 1}"

                    if key in characteristics:
                        suffix = 2
                        while f"{key}_{suffix}" in characteristics:
                            suffix += 1
                        key = f"{key}_{suffix}"

                    characteristics[key] = parsed_vals
                    char_keys_ordered.append(key)

                elif line.startswith("!series_matrix_table_begin"):
                    break

        if not sample_ids:
            print("Warning: no samples found in matrix file")
            return pd.DataFrame()

        data: dict[str, list] = {}
        if titles:
            data["title"] = titles
        if sources:
            data["source"] = sources
        if platform_ids:
            data["platform"] = platform_ids

        for key in char_keys_ordered:
            vals = characteristics[key]
            if len(vals) == n_samples:
                data[key] = vals
            else:
                data[key] = (vals + [""] * n_samples)[:n_samples]

        df = pd.DataFrame(data, index=sample_ids)
        df.index.name = "sample_id"

        df = df.apply(lambda col: col.str.strip() if col.dtype == "object" else col)
        df = df.replace({"": pd.NA, "NA": pd.NA, "N/A": pd.NA})

        print(f"Phenotype: {df.shape[0]} samples × {df.shape[1]} features")
        print(f"  Columns: {list(df.columns)}")
        return df
    except Exception as e:
        print(f"Error parsing phenotype from {matrix_path}: {e}")
        return pd.DataFrame()


# ══════════════════════════════════════════════════════════════════
#  5. Parse expression matrix + gene symbol conversion
# ══════════════════════════════════════════════════════════════════

def parse_geo_expression(
    matrix_path: str,
    platform: str | None = None,
    organism: str = "human",
) -> tuple[pd.DataFrame, dict]:
    try:
        table_start = None
        detected_platform = platform

        with _open_text(matrix_path) as fh:
            for i, line in enumerate(fh):
                if line.startswith("!Sample_platform_id") and not detected_platform:
                    parts = line.split("\t")
                    if len(parts) > 1:
                        detected_platform = parts[1].strip().strip('"')
                if line.startswith("!series_matrix_table_begin"):
                    table_start = i
                    break

        if table_start is None:
            print("Error: could not find !series_matrix_table_begin")
            return pd.DataFrame(), {"error": "no expression table found"}

        print(f"Reading expression table (starts at line {table_start + 1})...")

        read_kwargs: dict = dict(
            sep="\t",
            skiprows=table_start + 1,
            index_col=0,
            comment="!",
        )
        if matrix_path.endswith(".gz"):
            read_kwargs["compression"] = "gzip"

        expr_df = pd.read_csv(matrix_path, **read_kwargs)

        if str(expr_df.index[-1]).startswith("!"):
            expr_df = expr_df.iloc[:-1]

        expr_df.index = expr_df.index.astype(str).str.strip()
        expr_df.index.name = "ID_REF"
        print(f"Raw expression matrix: {expr_df.shape[0]} probes × {expr_df.shape[1]} samples")

        report: dict = {
            "platform": detected_platform,
            "raw_probes": expr_df.shape[0],
            "n_samples": expr_df.shape[1],
        }

        gpl_df = None
        if detected_platform:
            anno_path = check_local_annotation(detected_platform)
            if anno_path:
                print(f"Using local annotation: {anno_path}")
                gpl_df = pd.read_csv(anno_path)
            else:
                print(f"No local annotation for {detected_platform}, fetching from GEO...")
                gpl_df = fetch_gpl_annotation(detected_platform)

        if gpl_df is not None and not gpl_df.empty:
            gene_df, conv_report = probe_to_gene(expr_df, gpl_df)
            report.update(conv_report)
            report["conversion"] = "probe_to_gene"
            return gene_df, report

        print("No GPL annotation available, attempting auto-detection...")
        gene_df, conv_report = auto_convert_ids(expr_df, organism)
        report.update(conv_report)
        report["conversion"] = "auto"
        return gene_df, report
    except Exception as e:
        print(f"Error parsing expression from {matrix_path}: {e}")
        return pd.DataFrame(), {"error": str(e)}


# ══════════════════════════════════════════════════════════════════
#  6. Fetch GPL annotation from GEO FTP
# ══════════════════════════════════════════════════════════════════

def fetch_gpl_annotation(platform: str) -> pd.DataFrame | None:
    try:
        platform = platform.strip().upper()
        if not platform.startswith("GPL"):
            platform = f"GPL{platform}"

        nnn = _geo_nnn(platform)

        annot_url = (
            f"https://ftp.ncbi.nlm.nih.gov/geo/platforms/{nnn}/{platform}"
            f"/annot/{platform}.annot.gz"
        )
        soft_url = (
            f"https://ftp.ncbi.nlm.nih.gov/geo/platforms/{nnn}/{platform}"
            f"/soft/{platform}_family.soft.gz"
        )

        dest = Path(SHARED_DIR) / "downloads" / "gpl"
        dest.mkdir(parents=True, exist_ok=True)

        df = _try_parse_annot(annot_url, dest, platform)
        if df is not None:
            save_new_annotation(platform, df)
            return df

        df = _try_parse_soft(soft_url, dest, platform)
        if df is not None:
            save_new_annotation(platform, df)
            return df

        print(f"Could not fetch annotation for {platform}")
        return None
    except Exception as e:
        print(f"Error fetching GPL annotation for {platform}: {e}")
        return None


def _try_parse_annot(url: str, dest: Path, platform: str) -> pd.DataFrame | None:
    gz_path = str(dest / f"{platform}.annot.gz")
    try:
        print(f"Trying annot file: {url}")
        if download_file(url, gz_path) is None:
            return None
    except Exception:
        print(f"Annot file not available for {platform}")
        return None

    try:
        header_line = 0
        with gzip.open(gz_path, "rt", encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if line.startswith("#") or line.startswith("!") or line.strip() == "":
                    continue
                header_line = i
                break

        df = pd.read_csv(
            gz_path, sep="\t", skiprows=header_line, compression="gzip",
            low_memory=False, on_bad_lines="skip",
        )

        symbol_col = _find_gene_symbol_col(df)
        if symbol_col is None:
            return None

        id_col = "ID" if "ID" in df.columns else df.columns[0]

        result = pd.DataFrame({
            "probe_id": df[id_col].astype(str).str.strip(),
            "gene_symbol": df[symbol_col].astype(str).str.strip(),
        })

        result = _clean_gene_symbols(result)
        print(f"Annot parsed: {len(result)} probe-gene pairs from {platform}")
        return result if not result.empty else None
    except Exception as e:
        print(f"Failed to parse annot for {platform}: {e}")
        return None


def _try_parse_soft(url: str, dest: Path, platform: str) -> pd.DataFrame | None:
    gz_path = str(dest / f"{platform}_family.soft.gz")
    try:
        print(f"Trying soft file: {url}")
        if download_file(url, gz_path) is None:
            return None
    except Exception:
        print(f"Soft file not available for {platform}")
        return None

    try:
        table_start = None
        with gzip.open(gz_path, "rt", encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if line.startswith("!platform_table_begin"):
                    table_start = i
                    break

        if table_start is None:
            return None

        df = pd.read_csv(
            gz_path, sep="\t", skiprows=table_start + 1, compression="gzip",
            low_memory=False, on_bad_lines="skip", comment="!",
        )

        if not df.empty and str(df.iloc[-1, 0]).startswith("!"):
            df = df.iloc[:-1]

        symbol_col = _find_gene_symbol_col(df)
        if symbol_col is None:
            return None

        id_col = "ID" if "ID" in df.columns else df.columns[0]

        result = pd.DataFrame({
            "probe_id": df[id_col].astype(str).str.strip(),
            "gene_symbol": df[symbol_col].astype(str).str.strip(),
        })

        result = _clean_gene_symbols(result)
        print(f"Soft parsed: {len(result)} probe-gene pairs from {platform}")
        return result if not result.empty else None
    except Exception as e:
        print(f"Failed to parse soft for {platform}: {e}")
        return None


_GENE_SYMBOL_COL_CANDIDATES = [
    "Gene Symbol", "Gene symbol", "gene_symbol", "GENE_SYMBOL",
    "Symbol", "symbol", "GENE", "Gene", "GeneSymbol", "Gene_Symbol",
    "ORF", "gene_assignment",
]


def _find_gene_symbol_col(df: pd.DataFrame) -> str | None:
    cols_lower = {c.lower(): c for c in df.columns}

    for name in _GENE_SYMBOL_COL_CANDIDATES:
        if name in df.columns:
            return name
        if name.lower() in cols_lower:
            return cols_lower[name.lower()]

    for c in df.columns:
        if "gene_assignment" in c.lower():
            return c

    return None


def _clean_gene_symbols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    has_slashes = df["gene_symbol"].str.contains("//", na=False)
    if has_slashes.sum() > len(df) * 0.3:
        def _extract_affy(val: str) -> str:
            parts = val.split("//")
            return parts[1].strip() if len(parts) >= 2 else val

        df.loc[has_slashes, "gene_symbol"] = (
            df.loc[has_slashes, "gene_symbol"].apply(_extract_affy)
        )

    has_triple = df["gene_symbol"].str.contains("///", na=False)
    if has_triple.any():
        df.loc[has_triple, "gene_symbol"] = (
            df.loc[has_triple, "gene_symbol"].str.split("///").str[0].str.strip()
        )

    df = df[
        df["gene_symbol"].notna()
        & (df["gene_symbol"] != "")
        & (df["gene_symbol"] != "nan")
        & (df["gene_symbol"] != "NaN")
        & (df["gene_symbol"] != "---")
    ]

    return df.reset_index(drop=True)


# ══════════════════════════════════════════════════════════════════
#  7. Download RNA-seq count data from supplementary files
# ══════════════════════════════════════════════════════════════════

def download_geo_rnaseq(gse_id: str, dest_dir: str | None = None) -> dict | None:
    try:
        gse_id = gse_id.strip().upper()
        if not gse_id.startswith("GSE"):
            gse_id = f"GSE{gse_id}"

        nnn = _geo_nnn(gse_id)
        base_url = f"https://ftp.ncbi.nlm.nih.gov/geo/series/{nnn}/{gse_id}/suppl/"

        dest = Path(dest_dir) if dest_dir else Path(SHARED_DIR) / "downloads"
        dest.mkdir(parents=True, exist_ok=True)

        print(f"Searching for RNA-seq count files: {base_url}")
        files = list_ftp_dir(base_url)

        candidates: list[str] = []
        for f in files:
            fl = f.lower()
            if _EXCLUDE_NORMALIZED.search(fl):
                continue
            has_ext = any(fl.endswith(ext) for ext in _COUNT_FILE_EXTENSIONS)
            has_keyword = any(kw in fl for kw in _COUNT_FILE_KEYWORDS)
            if has_ext and has_keyword:
                candidates.append(f)

        if not candidates:
            print(f"No RNA-seq count files found for {gse_id}")
            return None

        target = candidates[0]
        print(f"Found count file: {target}")

        url = base_url + target
        local_path = str(dest / target)

        if not Path(local_path).exists():
            print(f"Downloading {target}...")
            if download_file(url, local_path) is None:
                return None

        id_type = _detect_count_id_type(local_path)

        return {
            "counts_path": local_path,
            "id_type": id_type,
            "filename": target,
        }
    except Exception as e:
        print(f"Error downloading RNA-seq data for {gse_id}: {e}")
        return None


def _detect_count_id_type(path: str) -> str:
    """Sniff the first column of a counts file to guess the ID type."""
    try:
        read_kw: dict = {}
        if path.endswith(".xlsx"):
            sample = pd.read_excel(path, nrows=20)
        else:
            sep = "," if path.lower().endswith(".csv") or path.lower().endswith(".csv.gz") else "\t"
            if path.endswith(".gz"):
                read_kw["compression"] = "gzip"
            sample = pd.read_csv(path, sep=sep, nrows=20, **read_kw)

        ids = sample.iloc[:, 0].astype(str).str.strip()

        if ids.str.match(r"^ENS(MUS)?G\d+").all():
            return "ensembl"
        if ids.str.replace(r"\.\d+$", "", regex=True).str.match(r"^\d+$").all():
            return "entrez"
        if ids.str.match(r"^[A-Z][A-Za-z0-9]+$").all():
            return "symbol"

        return "unknown"
    except Exception:
        return "unknown"
