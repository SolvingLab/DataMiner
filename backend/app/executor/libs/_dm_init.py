"""Auto-imported by every Python execution in the sandbox.

Provides utility functions and common stdlib modules in the global
namespace so the Agent never needs to write explicit imports.
"""

import os, sys, warnings  # noqa: E401
import json, re, glob, gzip, shutil, io, time  # noqa: E401
import zipfile, tarfile, csv, tempfile  # noqa: E401
from pathlib import Path  # noqa: E401
warnings.filterwarnings("ignore")

_init_errors: list[str] = []

try:
    import requests  # noqa: F401
except ImportError:
    _init_errors.append("requests")

try:
    import numpy as np  # noqa: F401
except ImportError:
    _init_errors.append("numpy")

try:
    import pandas as pd  # noqa: F401
except ImportError:
    _init_errors.append("pandas")

# ── acquire.py: core utilities, search, registry, pool ──
try:
    from acquire import (
        search_geo, get_geo_info, web_search,
        check_local_annotation, list_local_annotations,
        get_annotation_path, save_new_annotation,
        check_data_pool, copy_from_pool, save_to_pool,
        download_file, list_cohorts, search_cohorts,
    )
except Exception as _e:
    _init_errors.append(f"acquire: {_e}")

# ── geo.py: GEO download & parse ──
try:
    from geo import (
        detect_geo_type, download_geo, download_geo_suppl,
        parse_geo_phenotype, parse_geo_expression,
        fetch_gpl_annotation, download_geo_rnaseq,
    )
except Exception as _e:
    _init_errors.append(f"geo: {_e}")

# ── xena.py: UCSC Xena (TCGA, GTEx, PCAWG, TARGET, CCLE, ...) ──
try:
    from xena import (
        list_xena_cohorts, list_xena_datasets,
        search_xena_datasets, download_xena,
        parse_xena_phenotype, parse_xena_expression,
    )
except Exception as _e:
    _init_errors.append(f"xena: {_e}")

# ── cbio.py: cBioPortal ──
try:
    from cbio import (
        list_cbio_studies, search_cbio_studies,
        fetch_cbio_clinical, fetch_cbio_expression,
        fetch_cbio_mutations,
    )
except Exception as _e:
    _init_errors.append(f"cbio: {_e}")

# ── gdc.py: GDC/TCGA direct API ──
try:
    from gdc import (
        search_gdc_projects, search_gdc_files,
        download_gdc_file, get_gdc_expression_guide,
    )
except Exception as _e:
    _init_errors.append(f"gdc: {_e}")

# ── process.py: data processing & ID conversion ──
try:
    from process import (
        lookup_alias, append_alias_growth,
        write_data_dictionary, detect_common_missing,
        probe_to_gene, entrez_to_symbol,
        ensembl_to_symbol, auto_convert_ids,
    )
except Exception as _e:
    _init_errors.append(f"process: {_e}")

# ── export.py: multi-format data export ──
try:
    from export import export_dataset
except Exception as _e:
    _init_errors.append(f"export: {_e}")

if _init_errors:
    print(f"[_dm_init] Failed imports: {', '.join(_init_errors)}")
