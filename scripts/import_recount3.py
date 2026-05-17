#!/usr/bin/env python3
"""Import recount3 project_index.csv into unified datasets table.

Loads DATABASE_URL from backend/.env, reads project_index.csv,
filters status=='success', and upserts into datasets with full metadata.
"""

import json
import os
from pathlib import Path

_env_path = Path(__file__).resolve().parent.parent / "backend" / ".env"
if _env_path.exists():
    for line in _env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

import pandas as pd
import psycopg2
from psycopg2.extras import Json

DB_URL = os.environ.get("DATABASE_URL", "postgresql://dataminer:chudian123@localhost:5434/dataminer")
INDEX_PATH = os.environ.get("RECOUNT3_INDEX", "/mnt/sdb/lzq/0dataforllm/recount3/project_index.csv")

SOURCE_MAP = {"sra": "SRA", "tcga": "TCGA", "gtex": "GTEx"}

# All ~33 TCGA cancer types: code -> (disease_name, tissue)
TCGA_MAP = {
    "ACC": ("adrenocortical carcinoma", "adrenal gland"),
    "BLCA": ("bladder cancer", "bladder"),
    "BRCA": ("breast cancer", "breast"),
    "CESC": ("cervical cancer", "cervix"),
    "CHOL": ("cholangiocarcinoma", "bile duct"),
    "COAD": ("colon adenocarcinoma", "colon"),
    "DLBC": ("diffuse large B-cell lymphoma", "lymph node"),
    "ESCA": ("esophageal cancer", "esophagus"),
    "GBM": ("glioblastoma", "brain"),
    "HNSC": ("head and neck squamous cell carcinoma", "head and neck"),
    "KICH": ("renal chromophobe carcinoma", "kidney"),
    "KIRC": ("renal clear cell carcinoma", "kidney"),
    "KIRP": ("renal papillary carcinoma", "kidney"),
    "LAML": ("acute myeloid leukemia", "blood"),
    "LGG": ("lower grade glioma", "brain"),
    "LIHC": ("hepatocellular carcinoma", "liver"),
    "LUAD": ("lung adenocarcinoma", "lung"),
    "LUSC": ("lung squamous cell carcinoma", "lung"),
    "MESO": ("mesothelioma", "pleura"),
    "OV": ("ovarian cancer", "ovary"),
    "PAAD": ("pancreatic adenocarcinoma", "pancreas"),
    "PCPG": ("pheochromocytoma", "adrenal gland"),
    "PRAD": ("prostate adenocarcinoma", "prostate"),
    "READ": ("rectal adenocarcinoma", "rectum"),
    "SARC": ("sarcoma", "soft tissue"),
    "SKCM": ("skin cutaneous melanoma", "skin"),
    "STAD": ("stomach adenocarcinoma", "stomach"),
    "TGCT": ("testicular germ cell tumor", "testis"),
    "THCA": ("thyroid carcinoma", "thyroid"),
    "THYM": ("thymoma", "thymus"),
    "UCEC": ("uterine corpus endometrial carcinoma", "uterus"),
    "UCS": ("uterine carcinosarcoma", "uterus"),
    "UVM": ("uveal melanoma", "eye"),
}

GTEX_TISSUES = {
    "ADIPOSE_TISSUE": "adipose tissue",
    "ADRENAL_GLAND": "adrenal gland",
    "BLADDER": "bladder",
    "BLOOD": "blood",
    "BLOOD_VESSEL": "blood vessel",
    "BONE_MARROW": "bone marrow",
    "BRAIN": "brain",
    "BREAST": "breast",
    "CERVIX_UTERI": "cervix",
    "COLON": "colon",
    "ESOPHAGUS": "esophagus",
    "FALLOPIAN_TUBE": "fallopian tube",
    "HEART": "heart",
    "KIDNEY": "kidney",
    "LIVER": "liver",
    "LUNG": "lung",
    "MUSCLE": "muscle",
    "NERVE": "nerve",
    "OVARY": "ovary",
    "PANCREAS": "pancreas",
    "PITUITARY": "pituitary",
    "PROSTATE": "prostate",
    "SALIVARY_GLAND": "salivary gland",
    "SKIN": "skin",
    "SMALL_INTESTINE": "small intestine",
    "SPLEEN": "spleen",
    "STOMACH": "stomach",
    "TESTIS": "testis",
    "THYROID": "thyroid",
    "UTERUS": "uterus",
    "VAGINA": "vagina",
}


def build_record(row):
    pid = str(row["project_id"])
    organism = str(row["organism"]) if pd.notna(row["organism"]) else "human"
    file_source = str(row["file_source"]).lower()
    n_samples = int(row["n_samples"]) if pd.notna(row["n_samples"]) else None
    n_genes = int(row["n_genes"]) if pd.notna(row["n_genes"]) else None
    source_name = SOURCE_MAP.get(file_source, file_source.upper())

    diseases = []
    tissues = []
    has_clinical = file_source in ("tcga", "gtex")
    has_survival = file_source == "tcga"
    standardization_level = 2 if file_source in ("tcga", "gtex") else 0

    if file_source == "tcga":
        tcga_key = pid if pid.startswith("TCGA-") else (pid if pid in TCGA_MAP else f"TCGA-{pid}"[:9])
        if tcga_key.startswith("TCGA-"):
            tcga_code = tcga_key.split("-")[1]
        else:
            tcga_code = pid
        info = TCGA_MAP.get(tcga_code) or TCGA_MAP.get(tcga_key)
        if info:
            diseases.append(info[0])
            tissues.append(info[1])

    elif file_source == "gtex":
        for gtex_key, tissue_name in GTEX_TISSUES.items():
            if gtex_key in pid or pid in gtex_key:
                tissues.append(tissue_name)
                break

    title = f"{pid} - {source_name} {organism} RNA-seq"
    summary = f"Uniformly processed RNA-seq from recount3. {n_samples or '?'} samples, {n_genes or '?'} genes."
    keywords = [pid, source_name]
    if file_source == "tcga":
        keywords.append("TCGA")
    elif file_source == "gtex":
        keywords.append("GTEx")

    file_size = row.get("file_size_mb")
    if pd.notna(file_size):
        try:
            file_size = float(file_size)
        except (TypeError, ValueError):
            file_size = None
    download_date = str(row.get("download_date", "")) if pd.notna(row.get("download_date")) else ""

    metadata = {
        "file_source": file_source,
        "file_size_mb": file_size,
        "download_date": download_date,
    }

    return {
        "id": f"recount3:{pid}",
        "source": "recount3",
        "source_id": pid,
        "title": title,
        "summary": summary,
        "organism": organism,
        "platform": "RNA-seq (recount3 uniform pipeline)",
        "data_type": "rnaseq_counts",
        "n_samples": n_samples,
        "n_genes": n_genes,
        "diseases": diseases,
        "tissues": tissues,
        "cell_types": [],
        "study_type": None,
        "comparison": None,
        "disease_ontology_ids": [],
        "tissue_ontology_ids": [],
        "has_expression": True,
        "has_clinical": has_clinical,
        "has_survival": has_survival,
        "has_mutation": False,
        "gene_id_type": "ensembl",
        "standardization_level": standardization_level,
        "phenotype_file": None,
        "pool_status": "not_cached",
        "pool_path": None,
        "file_paths": {"original_path": str(row.get("file_path", ""))},
        "keywords": keywords,
        "metadata_json": metadata,
    }


def main():
    df = pd.read_csv(INDEX_PATH)
    df = df[df["status"] == "success"].copy()
    total = len(df)
    print(f"Loaded {total} successful recount3 projects")
    print(f"  Sources: {df['file_source'].value_counts().to_dict()}")
    print(f"  Organisms: {df['organism'].value_counts().to_dict()}")

    records = []
    for _, row in df.iterrows():
        try:
            records.append(build_record(row))
        except Exception as e:
            print(f"  PARSE ERROR {row.get('project_id', '?')}: {e}")

    print(f"Built {len(records)} records")

    cols = [
        "id", "source", "source_id", "title", "summary", "organism", "platform", "data_type",
        "n_samples", "n_genes", "diseases", "tissues", "cell_types", "study_type", "comparison",
        "disease_ontology_ids", "tissue_ontology_ids", "has_expression", "has_clinical", "has_survival",
        "has_mutation", "gene_id_type", "standardization_level", "phenotype_file", "pool_status",
        "pool_path", "file_paths", "keywords", "metadata_json",
    ]
    update_cols = [c for c in cols if c != "id"]
    set_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in update_cols)

    insert_sql = f"""
        INSERT INTO datasets ({", ".join(cols)})
        VALUES ({", ".join(["%s"] * len(cols))})
        ON CONFLICT (id) DO UPDATE SET {set_clause}
    """

    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    batch_size = 500
    inserted = 0
    errors = 0
    for i in range(0, len(records), batch_size):
        batch = records[i : i + batch_size]
        for rec in batch:
            try:
                vals = [
                    rec["id"],
                    rec["source"],
                    rec["source_id"],
                    rec["title"],
                    rec["summary"],
                    rec["organism"],
                    rec["platform"],
                    rec["data_type"],
                    rec["n_samples"],
                    rec["n_genes"],
                    rec["diseases"],
                    rec["tissues"],
                    rec["cell_types"],
                    rec["study_type"],
                    rec["comparison"],
                    rec["disease_ontology_ids"],
                    rec["tissue_ontology_ids"],
                    rec["has_expression"],
                    rec["has_clinical"],
                    rec["has_survival"],
                    rec["has_mutation"],
                    rec["gene_id_type"],
                    rec["standardization_level"],
                    rec["phenotype_file"],
                    rec["pool_status"],
                    rec["pool_path"],
                    Json(rec["file_paths"]),
                    rec["keywords"],
                    Json(rec["metadata_json"]),
                ]
                cur.execute(insert_sql, vals)
                inserted += 1
            except Exception as e:
                errors += 1
                print(f"  INSERT ERROR {rec['id']}: {e}")
        conn.commit()
        done = min(i + batch_size, len(records))
        print(f"  Progress: {done}/{len(records)}")

    cur.execute("SELECT count(*) FROM datasets WHERE source = 'recount3'")
    db_total = cur.fetchone()[0]
    cur.execute(
        """
        SELECT metadata_json->>'file_source', count(*)
        FROM datasets WHERE source = 'recount3'
        GROUP BY metadata_json->>'file_source'
        ORDER BY count(*) DESC
        """
    )
    by_source = cur.fetchall()

    print(f"\n--- Final stats ---")
    print(f"Processed: {inserted} records")
    if errors:
        print(f"Errors: {errors}")
    print(f"Total recount3 in DB: {db_total}")
    for src, cnt in by_source:
        print(f"  {src}: {cnt}")

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
