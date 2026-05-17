#!/usr/bin/env python3
"""Retry GEO GSEs that were in the checkpoint but missing from the database.

Run AFTER import_geo_basic.py finishes. Finds GSEs in checkpoint (marked
as "processed") but NOT in the datasets table — these are network errors
that need retry.
"""

import json
import os
import sys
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

sys.path.insert(0, str(Path(__file__).parent))
from import_geo_basic import (
    DATABASE_URL, CHECKPOINT_FILE, load_api_keys, fetch_gse_metadata,
    NCBI_KEYS_CSV,
)

def main():
    checkpoint_path = Path(CHECKPOINT_FILE)
    if not checkpoint_path.exists():
        print("No checkpoint file found.")
        return

    with open(checkpoint_path) as f:
        checkpoint_data = json.load(f)
    processed = set(checkpoint_data.get("processed", []))
    print(f"Checkpoint has {len(processed)} processed GSEs")

    conn = psycopg2.connect(DATABASE_URL)
    cur = conn.cursor()
    cur.execute("SELECT source_id FROM datasets WHERE source = 'geo'")
    in_db = {row[0] for row in cur.fetchall()}
    print(f"Database has {len(in_db)} GEO records")

    missing = [g for g in processed if g not in in_db]
    print(f"Missing from DB (network errors to retry): {len(missing)}")

    if not missing:
        print("Nothing to retry.")
        cur.close()
        conn.close()
        return

    keys = load_api_keys(NCBI_KEYS_CSV)
    if not keys:
        print("ERROR: No API keys")
        return

    cols = ["id","source","source_id","title","summary","organism","platform",
            "data_type","n_samples","n_genes","diseases","tissues","cell_types",
            "study_type","comparison","disease_ontology_ids","tissue_ontology_ids",
            "has_expression","has_clinical","has_survival","has_mutation",
            "gene_id_type","standardization_level","phenotype_file","pool_status",
            "pool_path","file_paths","keywords","metadata_json"]
    placeholders = ",".join(["%s"] * len(cols))
    insert_sql = (
        f"INSERT INTO datasets ({','.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT (id) DO UPDATE SET title=EXCLUDED.title, summary=EXCLUDED.summary, "
        f"organism=EXCLUDED.organism, n_samples=EXCLUDED.n_samples, diseases=EXCLUDED.diseases, "
        f"tissues=EXCLUDED.tissues, standardization_level=EXCLUDED.standardization_level"
    )

    inserted = 0
    still_failed = []

    for i, gse_id in enumerate(missing):
        if i > 0 and i % 100 == 0:
            print(f"  Progress: {i}/{len(missing)}, inserted {inserted}, still failing {len(still_failed)}")

        time.sleep(0.3)
        rec = fetch_gse_metadata(gse_id, keys)

        if rec is None:
            continue
        if "error" in rec:
            still_failed.append(gse_id)
            continue

        try:
            cur.execute(insert_sql, [rec[c] for c in cols])
            conn.commit()
            inserted += 1
        except Exception as e:
            conn.rollback()
            print(f"  INSERT ERROR {gse_id}: {e}")
            conn = psycopg2.connect(DATABASE_URL)
            conn.autocommit = False
            cur = conn.cursor()

    print(f"\nDone. Retried {len(missing)}, inserted {inserted}, still failing {len(still_failed)}")
    if still_failed:
        fail_path = Path(__file__).parent / "geo_still_failed.json"
        with open(fail_path, "w") as f:
            json.dump(still_failed, f)
        print(f"Still-failed GSEs saved to {fail_path}")

    cur.close()
    conn.close()

if __name__ == "__main__":
    main()
