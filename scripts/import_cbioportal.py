#!/usr/bin/env python3
"""Import cBioPortal llm_metadata JSONs into unified datasets table.

~451 studies with rich structured metadata.
"""

import json
import os
import sys
import glob
import time
from pathlib import Path

_env_path = Path(__file__).resolve().parent.parent / "backend" / ".env"
if _env_path.exists():
    for line in _env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

import psycopg2
import psycopg2.extras

DB_URL = os.environ.get("DATABASE_URL", "postgresql://dataminer:chudian123@localhost:5434/dataminer")
CBIO_DIR = os.environ.get("CBIO_METADATA_DIR", "/mnt/sdb/lzq/0dataforllm/cBioPortal/metadata/llm_metadata")

CANCER_TYPE_TO_DISEASE = {
    "brca": "breast cancer", "luad": "lung adenocarcinoma", "lusc": "lung squamous cell carcinoma",
    "coadread": "colorectal cancer", "coad": "colon adenocarcinoma", "read": "rectal adenocarcinoma",
    "paad": "pancreatic cancer", "lihc": "hepatocellular carcinoma", "stad": "gastric cancer",
    "ov": "ovarian cancer", "ucec": "uterine corpus endometrial carcinoma", "blca": "bladder cancer",
    "hnsc": "head and neck squamous cell carcinoma", "kirc": "renal clear cell carcinoma",
    "kirp": "renal papillary cell carcinoma", "thca": "thyroid cancer", "prad": "prostate cancer",
    "skcm": "melanoma", "gbm": "glioblastoma", "lgg": "lower grade glioma",
    "aml": "acute myeloid leukemia", "acc": "adrenocortical carcinoma", "chol": "cholangiocarcinoma",
    "dlbc": "diffuse large B-cell lymphoma", "esca": "esophageal cancer", "meso": "mesothelioma",
    "pcpg": "pheochromocytoma", "sarc": "sarcoma", "tgct": "testicular germ cell tumor",
    "thym": "thymoma", "ucs": "uterine carcinosarcoma", "uvm": "uveal melanoma",
    "cesc": "cervical cancer", "kich": "renal chromophobe", "laml": "acute myeloid leukemia",
    "nsc": "non-small cell lung cancer", "nsclc": "non-small cell lung cancer",
    "sclc": "small cell lung cancer", "all": "acute lymphoblastic leukemia",
    "cll": "chronic lymphocytic leukemia", "mm": "multiple myeloma", "mbl": "medulloblastoma",
    "nbl": "neuroblastoma", "rms": "rhabdomyosarcoma", "wt": "Wilms tumor",
    "mpn": "myeloproliferative neoplasm", "mds": "myelodysplastic syndrome",
    "mixed": "mixed cancer types", "pan_cancer": "pan-cancer",
}

CANCER_TYPE_TO_TISSUE = {
    "brca": "breast", "luad": "lung", "lusc": "lung", "coadread": "colon",
    "coad": "colon", "read": "rectum", "paad": "pancreas", "lihc": "liver",
    "stad": "stomach", "ov": "ovary", "ucec": "uterus", "blca": "bladder",
    "hnsc": "head and neck", "kirc": "kidney", "kirp": "kidney", "thca": "thyroid",
    "prad": "prostate", "skcm": "skin", "gbm": "brain", "lgg": "brain",
    "acc": "adrenal gland", "chol": "bile duct", "esca": "esophagus",
    "meso": "pleura", "sarc": "soft tissue", "tgct": "testis",
    "thym": "thymus", "ucs": "uterus", "uvm": "eye", "cesc": "cervix",
    "kich": "kidney", "nbl": "adrenal gland",
}


def parse_cbio_json(filepath):
    with open(filepath, "r") as f:
        d = json.load(f)

    study_id = d.get("study_id", "")
    cancer_type = d.get("cancer_type", "").lower()
    stats = d.get("statistics", {})
    clinical = d.get("clinical_data", {})
    expr_data = d.get("expression_data", {})
    caps = d.get("analysis_capabilities", {})
    clin_cols = list(clinical.get("columns", {}).keys())

    has_survival = caps.get("survival_analysis", False)
    if not has_survival:
        surv_indicators = ["OS_STATUS", "OS_MONTHS", "DFS_STATUS", "DFS_MONTHS",
                           "PFS_STATUS", "PFS_MONTHS", "DSS_STATUS"]
        has_survival = any(s in clin_cols for s in surv_indicators)

    has_expression = bool(expr_data and expr_data.get("available"))
    has_mutation = bool(d.get("mutation_data", {}).get("available"))

    gene_id_type = None
    if has_expression:
        gtype = expr_data.get("gene_id_type", "")
        if "hugo" in gtype.lower() or "symbol" in gtype.lower():
            gene_id_type = "symbol"
        elif "entrez" in gtype.lower():
            gene_id_type = "entrez"
        elif "ensembl" in gtype.lower():
            gene_id_type = "ensembl"

    diseases = []
    disease_name = CANCER_TYPE_TO_DISEASE.get(cancer_type)
    if disease_name:
        diseases.append(disease_name)
    elif cancer_type:
        diseases.append(cancer_type.replace("_", " "))

    tissues = []
    tissue_name = CANCER_TYPE_TO_TISSUE.get(cancer_type)
    if tissue_name:
        tissues.append(tissue_name)

    keywords = [cancer_type, study_id]
    if "tcga" in study_id.lower():
        keywords.append("TCGA")
    if "msk" in study_id.lower():
        keywords.append("MSK-IMPACT")

    return {
        "id": f"cbio:{study_id}",
        "source": "cbioportal",
        "source_id": study_id,
        "title": d.get("title", ""),
        "summary": d.get("description", ""),
        "organism": "human",
        "platform": None,
        "data_type": "multi_omics",
        "n_samples": stats.get("n_samples"),
        "n_genes": expr_data.get("n_genes") if has_expression else None,
        "diseases": diseases,
        "tissues": tissues,
        "cell_types": [],
        "study_type": "case_control",
        "comparison": None,
        "disease_ontology_ids": [],
        "tissue_ontology_ids": [],
        "has_expression": has_expression,
        "has_clinical": clinical.get("available", False),
        "has_survival": has_survival,
        "has_mutation": has_mutation,
        "gene_id_type": gene_id_type,
        "standardization_level": 2,
        "phenotype_file": None,
        "pool_status": "not_cached",
        "pool_path": None,
        "file_paths": json.dumps({
            "study_url": d.get("study_url", ""),
            "portal_url": d.get("portal_url", ""),
        }),
        "keywords": keywords,
        "metadata_json": json.dumps({
            "cancer_type": cancer_type,
            "pmid": d.get("pmid", ""),
            "citation": d.get("citation", ""),
            "capabilities": caps,
            "n_patients": stats.get("n_patients"),
            "clinical_columns": clin_cols[:50],
        }),
    }


def main():
    json_files = sorted(glob.glob(os.path.join(CBIO_DIR, "*.json")))
    if not json_files:
        print(f"No JSON files found in {CBIO_DIR}")
        return

    print(f"Found {len(json_files)} cBioPortal metadata files")

    records = []
    errors = []
    for fp in json_files:
        try:
            rec = parse_cbio_json(fp)
            records.append(rec)
        except Exception as e:
            errors.append((os.path.basename(fp), str(e)))

    print(f"Parsed: {len(records)} OK, {len(errors)} errors")
    if errors:
        for fn, err in errors[:5]:
            print(f"  ERROR {fn}: {err}")

    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    cols = [
        "id", "source", "source_id", "title", "summary", "organism", "platform",
        "data_type", "n_samples", "n_genes", "diseases", "tissues", "cell_types",
        "study_type", "comparison", "disease_ontology_ids", "tissue_ontology_ids",
        "has_expression", "has_clinical", "has_survival", "has_mutation",
        "gene_id_type", "standardization_level", "phenotype_file",
        "pool_status", "pool_path", "file_paths", "keywords", "metadata_json",
    ]

    insert_sql = f"""
        INSERT INTO datasets ({', '.join(cols)})
        VALUES ({', '.join(['%s'] * len(cols))})
        ON CONFLICT (id) DO UPDATE SET
            title = EXCLUDED.title,
            summary = EXCLUDED.summary,
            n_samples = EXCLUDED.n_samples,
            diseases = EXCLUDED.diseases,
            tissues = EXCLUDED.tissues,
            has_survival = EXCLUDED.has_survival,
            has_expression = EXCLUDED.has_expression,
            has_mutation = EXCLUDED.has_mutation,
            has_clinical = EXCLUDED.has_clinical,
            keywords = EXCLUDED.keywords,
            metadata_json = EXCLUDED.metadata_json,
            standardization_level = EXCLUDED.standardization_level
    """

    inserted = 0
    for rec in records:
        try:
            vals = [rec[c] for c in cols]
            cur.execute(insert_sql, vals)
            inserted += 1
        except Exception as e:
            conn.rollback()
            print(f"  INSERT ERROR {rec['id']}: {e}")
            continue

    conn.commit()
    cur.execute("SELECT count(*) FROM datasets WHERE source = 'cbioportal'")
    total = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM datasets WHERE source = 'cbioportal' AND has_survival = TRUE")
    surv = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM datasets WHERE source = 'cbioportal' AND has_expression = TRUE")
    expr = cur.fetchone()[0]

    print(f"\nImported {inserted} cBioPortal studies")
    print(f"Total in DB: {total}")
    print(f"  with survival: {surv}")
    print(f"  with expression: {expr}")

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
