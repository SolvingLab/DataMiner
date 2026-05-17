#!/usr/bin/env python3
"""Import DataHub metadata JSONs into unified datasets table.

Scans DataHub/metadata/*.json (excluding _schema.json, _example.json),
parses each file, and upserts into datasets table.
Skips cbioportal records (already imported by import_cbioportal.py).
"""

import json
import os
import re
import glob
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
DATAHUB_METADATA_DIR = os.environ.get(
    "DATAHUB_METADATA_DIR",
    "/mnt/sdb/lzq/0dataforllm/DataHub/metadata"
)

SKIP_FILES = {"_schema.json", "_example.json"}

SPECIES_TO_ORGANISM = {
    "human": "human",
    "mouse": "mouse",
    "rat": "rat",
    "drosophila": "drosophila",
    "zebrafish": "zebrafish",
    "celegans": "celegans",
    "c. elegans": "celegans",
}


def normalize_source(source_db: str) -> str:
    """Normalize source_db to lowercase identifier."""
    if not source_db:
        return "unknown"
    s = str(source_db).lower().replace(" ", "_").replace("-", "_")
    s = re.sub(r"[^a-z0-9_]", "", s)
    if "cbioportal" in s or s == "cbioportal":
        return "cbioportal"
    return s or "unknown"


def species_to_organism(species) -> str | None:
    """Map species field to organism (human, mouse, etc)."""
    if not species:
        return None
    if isinstance(species, str):
        species = [species]
    if isinstance(species, list) and species:
        first = str(species[0]).lower().strip()
        return SPECIES_TO_ORGANISM.get(first, first)
    return None


def parse_datahub_json(filepath: str) -> dict | None:
    """Parse a DataHub metadata JSON and return a datasets table record, or None if skipped."""
    with open(filepath, "r") as f:
        d = json.load(f)

    dataset_id = d.get("dataset_id", "")
    source_db = d.get("source_db", "")
    source = normalize_source(source_db)

    # Skip cbioportal (already imported by import_cbioportal.py)
    if source == "cbioportal":
        return None

    name = d.get("name", "")
    summary = d.get("summary", "")
    data_type = d.get("data_type", "")
    disease = d.get("disease")
    tissue = d.get("tissue")
    capabilities = d.get("capabilities") or {}
    files = d.get("files") or []
    tags = d.get("tags") or []
    quality = d.get("quality")
    entities = d.get("entities")
    related_datasets = d.get("related_datasets")

    # sample_size: total or n_samples or n_patients or integer
    sample_size = d.get("sample_size")
    n_samples = None
    if isinstance(sample_size, int):
        n_samples = sample_size
    elif isinstance(sample_size, dict):
        n_samples = sample_size.get("total") or sample_size.get("n_samples") or sample_size.get("n_patients")

    # diseases: [disease] if string, disease if list
    diseases = []
    if isinstance(disease, str) and disease:
        diseases = [disease]
    elif isinstance(disease, list):
        diseases = [str(x) for x in disease if x]

    # tissues: [tissue] if string, tissue if list
    tissues = []
    if isinstance(tissue, str) and tissue:
        tissues = [tissue]
    elif isinstance(tissue, list):
        tissues = [str(x) for x in tissue if x]

    # has_survival
    has_survival = False
    if isinstance(capabilities.get("survival_analysis"), bool):
        has_survival = capabilities["survival_analysis"]
    elif capabilities.get("survival_analysis") is not None:
        has_survival = True

    # has_clinical: clinical-related capabilities or files
    has_clinical = (
        data_type == "clinical_only"
        or any("clinical" in str(f.get("role", "")).lower() for f in files)
        or any("clinical" in str(k).lower() for k in capabilities.keys())
    )

    # has_expression
    has_expression = bool(
        capabilities.get("differential_expression")
        or capabilities.get("gene_expression_lookup")
        or (data_type and "expression" in str(data_type).lower())
    )

    # metadata_json: quality, entities, related_datasets
    metadata_obj = {}
    if quality is not None:
        metadata_obj["quality"] = quality
    if entities is not None:
        metadata_obj["entities"] = entities
    if related_datasets is not None:
        metadata_obj["related_datasets"] = related_datasets

    return {
        "id": f"datahub:{dataset_id}",
        "source": source,
        "source_id": dataset_id,
        "title": name,
        "summary": summary,
        "organism": species_to_organism(d.get("species")),
        "platform": d.get("platform"),
        "data_type": data_type or None,
        "n_samples": n_samples,
        "n_genes": (sample_size.get("n_genes") if isinstance(sample_size, dict) and isinstance(sample_size.get("n_genes"), int) else None),
        "diseases": diseases,
        "tissues": tissues,
        "cell_types": [],
        "study_type": None,
        "comparison": None,
        "disease_ontology_ids": [],
        "tissue_ontology_ids": [],
        "has_expression": has_expression,
        "has_clinical": has_clinical,
        "has_survival": has_survival,
        "has_mutation": bool(capabilities.get("mutation_analysis")),
        "gene_id_type": None,
        "standardization_level": 2,
        "phenotype_file": None,
        "pool_status": "not_cached",
        "pool_path": None,
        "file_paths": None,
        "keywords": tags,
        "metadata_json": json.dumps(metadata_obj) if metadata_obj else None,
    }


def main():
    pattern = os.path.join(DATAHUB_METADATA_DIR, "*.json")
    json_files = sorted(glob.glob(pattern))
    json_files = [f for f in json_files if os.path.basename(f) not in SKIP_FILES]

    if not json_files:
        print(f"No JSON files found in {DATAHUB_METADATA_DIR}")
        return

    print(f"Found {len(json_files)} DataHub metadata files")

    records = []
    errors = []
    skipped_cbioportal = 0
    for fp in json_files:
        try:
            rec = parse_datahub_json(fp)
            if rec is None:
                skipped_cbioportal += 1
                continue
            records.append(rec)
        except Exception as e:
            errors.append((os.path.basename(fp), str(e)))

    print(f"Parsed: {len(records)} OK, {skipped_cbioportal} skipped (cbioportal), {len(errors)} errors")
    if errors:
        for fn, err in errors[:10]:
            print(f"  ERROR {fn}: {err}")

    if not records:
        print("No records to insert.")
        return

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
            source = EXCLUDED.source,
            source_id = EXCLUDED.source_id,
            title = EXCLUDED.title,
            summary = EXCLUDED.summary,
            organism = EXCLUDED.organism,
            platform = EXCLUDED.platform,
            data_type = EXCLUDED.data_type,
            n_samples = EXCLUDED.n_samples,
            n_genes = EXCLUDED.n_genes,
            diseases = EXCLUDED.diseases,
            tissues = EXCLUDED.tissues,
            has_expression = EXCLUDED.has_expression,
            has_clinical = EXCLUDED.has_clinical,
            has_survival = EXCLUDED.has_survival,
            has_mutation = EXCLUDED.has_mutation,
            standardization_level = EXCLUDED.standardization_level,
            keywords = EXCLUDED.keywords,
            metadata_json = EXCLUDED.metadata_json
    """

    batch_size = 200
    inserted = 0
    for i in range(0, len(records), batch_size):
        batch = records[i : i + batch_size]
        for rec in batch:
            try:
                vals = [rec[c] for c in cols]
                cur.execute(insert_sql, vals)
                inserted += 1
            except Exception as e:
                conn.rollback()
                print(f"  INSERT ERROR {rec['id']}: {e}")
                continue
        conn.commit()
        print(f"  Committed batch {i // batch_size + 1} ({len(batch)} records)")

    cur.execute("SELECT count(*) FROM datasets WHERE id LIKE 'datahub:%'")
    total_datahub = cur.fetchone()[0]
    cur.execute("SELECT source, count(*) FROM datasets WHERE id LIKE 'datahub:%' GROUP BY source ORDER BY count(*) DESC")
    by_source = cur.fetchall()

    print(f"\nImported {inserted} DataHub records")
    print(f"Total datahub:* in DB: {total_datahub}")
    print("By source:")
    for src, cnt in by_source:
        print(f"  {src}: {cnt}")

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
