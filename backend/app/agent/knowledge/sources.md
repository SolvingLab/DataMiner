# Data Sources — Decision Trees & Pitfalls

## GEO (Gene Expression Omnibus)

**Decision flow:**
1. detect_geo_type(gse_id) → check "type" field
2. **microarray** → download_geo(gse_id) → parse_geo_phenotype(matrix_path) + parse_geo_expression(matrix_path)
   - parse_geo_expression auto-handles probe→gene conversion (531 local GPL annotations + auto-fetch for new platforms)
3. **rnaseq** → download_geo_rnaseq(gse_id) → returns counts_path or None
   - If None: no processed counts available → suggest Xena, recount3, or manual supplementary download
   - If matrix file exists: parse_geo_phenotype for clinical data
   - Apply auto_convert_ids to counts DataFrame for gene symbol conversion
4. **mixed** → download_geo returns multiple matrix files (one per platform) → process each separately
5. **unknown** → try download_geo anyway; check supplementary files with download_geo_suppl

**Pitfalls:**
- search_geo returns summary only — ALWAYS call get_geo_info(gse_id) to verify platform, sample count, supplementary files before recommending
- series_matrix does NOT contain RNA-seq raw counts — only if submitter included processed values
- RNA-seq counts are in supplementary files — download_geo_rnaseq auto-detects them by filename keywords
- Multi-platform GSE → download_geo returns multiple matrix_paths, one per GPL — handle each
- mapping_rate < 0.3 with > 5000 probes → wrong GPL annotation or corrupt data; try fetch_gpl_annotation to re-fetch
- Targeted panels (< 2000 probes) naturally yield few genes — not a data quality issue

## UCSC Xena (TCGA, GTEx, PCAWG, TARGET, CCLE)

**Best for:** TCGA and consortium data. Pre-aggregated matrices — fastest route, no per-file download.

**Workflow:** list_xena_cohorts(hub) → find exact cohort name → list_xena_datasets(cohort, hub) → identify expression/clinical datasets → download_xena(hub, dataset_name) → parse_xena_phenotype / parse_xena_expression

**Hub shortcuts:** "tcga", "gdc", "toil", "public", "pcawg", "pancanatlas", "icgc", "singlecell"

**Pitfalls:**
- Cohort names differ across hubs — ALWAYS list_xena_cohorts first to get the exact name
- Cohort names use disease names, NOT composite terms: "Colon Cancer (COAD)" + "Rectal Cancer (READ)", NOT "colorectal". Search with TCGA project codes (COAD, READ, BRCA, LUAD...) or individual disease words, not composite clinical terms.
- "gdc" hub has latest GDC pipeline data; "tcga" hub has legacy data — prefer gdc for recent analysis
- Expression data may be log2(x+1) transformed — check the unit field from list_xena_datasets
- parse_xena_expression auto-converts gene IDs to symbols via auto_convert_ids

## cBioPortal

**Best for:** Cancer studies with rich clinical annotation + mutations. API-based, no file downloads.

**Workflow:** search_cbio_studies(query) → fetch_cbio_clinical(study_id) to verify fields → fetch_cbio_expression / fetch_cbio_mutations as needed

**Pitfalls:**
- fetch_cbio_expression can be very slow for large studies (>1000 samples) — for TCGA, Xena is faster
- Not all studies have expression profiles — if fetch_cbio_expression returns None, check available molecular profiles
- Clinical attribute names use cBioPortal conventions (e.g. OS_MONTHS, DFS_STATUS) — may differ from GEO/Xena naming

## GDC (Genomic Data Commons)

**Use sparingly.** GDC stores one file per sample — bulk download is slow.

**When to use:** latest official TCGA/TARGET pipeline outputs, specific file types (MAF, CNV segments), data not on Xena.

**Tip:** get_gdc_expression_guide(project) checks what's available and almost always recommends Xena for expression matrices.

## Search Strategy for Descriptive Requests

When user describes a need (e.g. "colorectal cancer with survival and treatment data"):
1. **Translate to English** for all API calls — search_geo, search_cohorts, search_cbio_studies all use English terms. Convert user's language (e.g. "结直肠癌" → "colorectal cancer", "肝癌" → "liver cancer") before calling.
2. search_cohorts(query) — check cross-source registry for known cohorts
3. search_geo(query, organism="Homo sapiens") — find GEO datasets
4. search_cbio_studies(query) — find cBioPortal studies
5. **Verify each candidate**: use get_geo_info / fetch_cbio_clinical / list_xena_datasets to confirm that requested data types (survival, treatment, expression) actually exist
6. Present verified top candidates to user via ask_user with key details: sample count, available data types, source
7. After user selects → proceed to download and processing immediately

## Other Databases (via web_search + download_file)

| Database | Data Types | Access |
|----------|-----------|--------|
| ArrayExpress | Microarray, RNA-seq | web_search for discovery |
| ENCODE | ChIP-seq, ATAC-seq | web_search + download_file |
| GTEx (standalone) | eQTL, tissue expression | prefer Xena |
| DepMap/CCLE | CRISPR, drug response | prefer Xena or web_search |
| ICGC/PCAWG | WGS mutations | prefer Xena (pcawg hub) |
| recount3 | Uniformly processed RNA-seq | web_search + download_file |
