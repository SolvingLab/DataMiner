# execute_code — Sandbox API Reference

Run Python/R/Bash in an isolated sandbox with internet access.

## Environment Variables (use os.environ)
- `WORKSPACE` — session directory
- `SHARED` — user-level cross-session cache
- `GLOBAL` — all-users shared directory
- `ANNOTATIONS` — genome/GPL reference files

Output files → `os.path.join(os.environ["WORKSPACE"], "outputs")`

## Available Packages
- **Python**: pandas numpy requests biopython openpyxl scipy bs4 scanpy anndata h5py
- **R**: data.table GEOquery tidyverse
- **Bash**: curl wget jq

## Auto-imported Functions (call directly, NO import needed)

### Search & Discovery
- `search_geo(query, organism=None, max_results=20)` → list[dict]
- `get_geo_info(gse_id)` → dict|None (detailed GSE metadata + suppl_files)
- `search_cohorts(query, source=None)` → list[dict]
- `list_cohorts(source=None)` → list[dict]
- `web_search(query)` → list[dict]

### Data Pool (cache)
- `check_data_pool(dataset_id)` → dict|None
- `copy_from_pool(dataset_id)` → list[str]
- `save_to_pool(dataset_id, files, source, organism, n_samples=0)` → bool

### GEO
- `detect_geo_type(gse_id)` → {"type": "microarray"|"rnaseq"|"mixed"|"unknown", ...}
- `download_geo(gse_id)` → {"matrix_paths": [...]}
- `download_geo_suppl(gse_id, pattern=None)` → list[str]
- `download_geo_rnaseq(gse_id)` → {"counts_path":..., "id_type":...}|None
- `parse_geo_phenotype(matrix_path)` → DataFrame
- `parse_geo_expression(matrix_path)` → (gene_df, report)
- `fetch_gpl_annotation(platform)` → DataFrame|None

### Xena (hubs: "tcga" "gdc" "toil" "public" "pcawg" "pancanatlas" "icgc" "singlecell")
- `list_xena_cohorts(hub=None)` → list[dict]
- `list_xena_datasets(cohort, hub=None)` → list[dict]
- `search_xena_datasets(query, hub=None)` → list[dict]
- `download_xena(hub, dataset)` → str|None
- `parse_xena_phenotype(path)` → DataFrame
- `parse_xena_expression(path, organism="human")` → (gene_df, report)

### cBioPortal
- `list_cbio_studies()` → list[dict]
- `search_cbio_studies(query)` → list[dict]
- `fetch_cbio_clinical(study_id)` → DataFrame|None
- `fetch_cbio_expression(study_id, molecular_profile_id=None)` → DataFrame|None
- `fetch_cbio_mutations(study_id)` → DataFrame|None

### GDC
- `search_gdc_projects(query=None, disease_type=None)` → list[dict]
- `search_gdc_files(project=None, data_type=None, data_format=None)` → list[dict]
- `download_gdc_file(file_uuid)` → str|None
- `get_gdc_expression_guide(project)` → dict

### ID Conversion (all return (gene_df, report))
- `auto_convert_ids(expr_df, organism="human")` — auto-detect & convert to gene symbols
- `probe_to_gene(expr_df, gpl_df, method="mean")`
- `entrez_to_symbol(expr_df)`
- `ensembl_to_symbol(expr_df, organism="human")`

### Data Export
- `export_dataset(expression, phenotype, dataset_id, fmt="csv")` — supports csv/tsv/rds/h5ad

### Clinical Standardization
- `lookup_alias(value, field)` → dict|None
- `detect_common_missing(series)` → Series
- `write_data_dictionary(mappings, path)`
- `append_alias_growth(field_name, raw_value, standard_value, ...)`

### Annotation Management
- `check_local_annotation(platform)` → str|None
- `list_local_annotations()` → dict
- `get_annotation_path(filename)` → str|None
- `save_new_annotation(platform, probe_df)` → str

### General
- `download_file(url, dest)` → str|None (cached HTTP download with retry)

## Critical Rules

1. **Each call runs in a FRESH isolated environment.** Variables do NOT persist between calls. Save to file (CSV/JSON) in outputs/ or SHARED/, then read in the next call.
2. Output files MUST go to `outputs/` subdirectory of WORKSPACE.
3. Do NOT print large DataFrames — write to file, print shape and head only.
4. stdout truncated at 20K chars — large output → write to file.
5. Downloads → `SHARED/downloads/` for cross-session reuse.
6. Use `os.environ` for paths, never hardcode absolute paths.
