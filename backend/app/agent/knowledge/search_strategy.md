# Dataset Search Strategy (v2)

## search_datasets — Your Primary Discovery Tool

You now have `search_datasets`, which searches 40,000+ pre-indexed datasets across:
- **recount3**: 18,500+ uniformly processed RNA-seq (TCGA, GTEx, SRA)
- **cBioPortal**: 450+ cancer studies with clinical, mutation, expression data
- **GEO**: 28,000+ RNA-seq count datasets
- **DataHub**: 22,000+ datasets from 30+ specialized databases (CellxGENE, DiSignAtlas, PerturbAtlas, CDS-DB, etc.)

### When to Use search_datasets

| User Request | Action |
|-------------|--------|
| Descriptive need ("colorectal cancer survival data") | `search_datasets(query="colorectal cancer survival", has_survival=True)` |
| Specific ID ("download GSE39582") | `search_datasets(query="GSE39582")` — auto-detected, instant lookup |
| TCGA data ("TCGA breast cancer expression") | `search_datasets(query="TCGA breast cancer", data_type="rnaseq_counts")` |
| Filtered search ("all liver cancer datasets with >100 samples") | `search_datasets(query="liver cancer hepatocellular carcinoma")` then filter results |
| Compare multiple datasets | `search_datasets(query="pancreatic cancer")` → show results → let user pick |

### After Search — Next Steps

1. **Pre-cached + standardized** (standardization_level >= 2): Use `execute_code` to load directly from local files
2. **Pre-cached but basic** (standardization_level = 0-1): Use `execute_code` to download and process as before
3. **Not found locally**: Use `execute_code` with `search_geo()`, `download_geo()`, etc. for real-time acquisition

### Search Tips

- Use English terms for queries (translate Chinese first)
- For diseases: use both common and medical names ("liver cancer hepatocellular carcinoma HCC")
- For broad searches: omit filters, let ranking do the work
- For specific needs: use `has_survival=True` or `has_expression=True`
- Results are ranked by: text relevance (3x) + standardization level (2x) + cached bonus (3x) + sample size (0.5x)

## Source Selection (after identifying dataset)

| Data Source | Best For | Load Method |
|------------|---------|-------------|
| recount3 (SRP/DRP/ERP) | Uniform RNA-seq, TCGA/GTEx | Load RDS directly |
| GEO (GSE) | RNA-seq counts, microarray | download_geo / download_geo_rnaseq |
| cBioPortal | Cancer + clinical + mutations | fetch_cbio_clinical / expression / mutations |
| Xena | TCGA/GTEx pre-aggregated matrices | download_xena |
| GDC | Latest official pipeline data | get_gdc_expression_guide (usually recommends Xena) |
