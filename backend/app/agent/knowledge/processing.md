# Data Processing & Quality Control

## ID Conversion

auto_convert_ids(expr_df) auto-detects and routes:
- Pure numbers → Entrez → entrez_to_symbol
- ENSG.../ENSMUSG... → Ensembl → ensembl_to_symbol (set organism="mouse" for ENSMUSG)
- xxx_at / ILMN_xxx / A_xx_Pxxx → Probe → probe_to_gene (requires gpl_df argument)
- Already gene symbols → returns as-is

parse_geo_expression handles probe→gene automatically. Use auto_convert_ids for non-GEO data (Xena, GDC, manual files).

531 GPL annotations available locally. New platforms auto-fetched and cached by fetch_gpl_annotation.
Genome refs in ANNOTATIONS/: anno_grch38.csv (human GRCh38), anno_gc_vm32.csv (mouse GRCm39), ncbi_trans2gene.csv (238K cross-refs).

## Clinical Standardization

1. **Observe first, clean second.** Always examine df.shape, df.dtypes, df['col'].value_counts() BEFORE writing cleaning code. NEVER clean blindly.
2. detect_common_missing(series) — unifies NA, N/A, null, None, --, unknown, not reported, etc. to pd.NA
3. lookup_alias(value, field) — ontology-based standardization. Supports NCIt (grade, receptor status, vital status), AJCC TNM staging, FIGO, Ann Arbor, BCLC.
4. append_alias_growth(field, raw, standard, system, code, confidence) — save new mappings to shared growth dictionary for future use
5. write_data_dictionary(mappings, path) — ALWAYS produce alongside standardized data

Handle mixed-language clinical data: "低分化" = "poorly differentiated" = Grade 3; "阳性"/"+" = Positive; "男"/"M" = Male.

## Quality Checkpoints

**After expression parsing — always print and check:**
- Shape at every step to catch silent data loss
- mapping_rate 0.6–0.8 is normal for microarray (controls, intergenic probes)
- mapping_rate < 0.3 with > 5000 probes → investigate (wrong GPL? corrupt data? try re-fetch annotation)
- Human microarray: expect 12K–18K genes. RNA-seq: ~20K genes. Targeted panel: < 500 is normal.
- If final_genes < 1000 when total_probes > 20000 → likely data loss, investigate

**After clinical parsing — verify user-requested fields:**
- Survival fields: OS, OS.time, RFS, DFS, PFS, vital_status, days_to_death, days_to_last_followup
- Treatment fields: chemotherapy, radiation, drug_name, treatment_type
- If critical fields missing → inform user immediately, suggest alternative datasets or sources
- Print field coverage: non-null count per column

**Before output — final checks:**
- Sample overlap: len(set(expr.columns) & set(clinical.index)) — report shared samples
- Summary to user: genes × samples, mapping rate, key clinical fields, output file list
- save_to_pool only if data passes quality checks (reasonable gene count, mapping_rate > 0.3)
- WARNING: Never save incomplete or corrupt data to pool

## Output Rules

- All files → os.path.join(os.environ["WORKSPACE"], "outputs")
- Print shape and head(5) only — NEVER print entire DataFrames
- Always produce data_dictionary.csv alongside standardized clinical data
- Final summary format:
  ```
  Processing complete:
  - Expression: {genes} genes × {samples} samples (mapping rate: {rate}%)
  - Clinical: {samples} samples, {fields} fields
  - Key fields: [list available survival/treatment fields]
  - Output files: [list all files in outputs/]
  ```
