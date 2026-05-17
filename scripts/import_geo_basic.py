#!/usr/bin/env python3
"""Import GEO GSE metadata from NCBI GDS API into unified datasets table."""

import csv
import json
import os
import threading
import time
import urllib.request
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

_env_path = Path(__file__).resolve().parent.parent / "backend" / ".env"
if _env_path.exists():
    for line in _env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

import psycopg2

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://dataminer:chudian123@localhost:5434/dataminer")
GSE_LIST_FILE = os.environ.get("GSE_LIST_FILE", "/mnt/sdb/lzq/0dataforllm/GEO/NCBI_RNAseq_Counts_Download/OFFICIAL_COMPLETE_GSE_LIST.txt")
NCBI_KEYS_CSV = os.environ.get("NCBI_KEYS_CSV", "/mnt/sdb/lzq/0dataforllm/DataMiner/backend/app/executor/libs/_ncbi_keys.csv")
CHECKPOINT_FILE = os.environ.get("CHECKPOINT_FILE", "/mnt/sdb/lzq/0dataforllm/DataMiner/scripts/geo_import_checkpoint.json")

DISEASE_KEYWORDS = ["cancer", "carcinoma", "adenocarcinoma", "melanoma", "leukemia", "lymphoma", "tumor", "tumour", "sarcoma", "glioblastoma", "glioma", "neuroblastoma", "breast cancer", "lung cancer", "colon cancer", "colorectal", "hepatocellular", "pancreatic cancer", "prostate cancer", "ovarian cancer", "renal cell", "head and neck", "esophageal", "gastric", "bladder cancer", "thyroid cancer", "diabetes", "obesity", "hypertension", "atherosclerosis", "heart failure", "alzheimer", "parkinson", "autism", "schizophrenia", "depression", "bipolar", "asthma", "copd", "tuberculosis", "hiv", "hepatitis", "covid", "sars", "rheumatoid arthritis", "lupus", "inflammatory bowel", "crohn", "colitis", "kidney disease", "liver disease", "cirrhosis", "nash", "steatosis"]

TISSUE_KEYWORDS = ["blood", "plasma", "serum", "pbmc", "whole blood", "brain", "cortex", "hippocampus", "cerebellum", "liver", "kidney", "lung", "heart", "spleen", "breast", "colon", "rectum", "stomach", "pancreas", "prostate", "ovary", "uterus", "cervix", "testis", "skin", "muscle", "bone", "fat", "adipose", "lymph node", "thymus", "bone marrow", "tumor", "tumour", "cancer tissue", "normal tissue", "cell line", "primary cell", "stem cell"]

_key_index = 0
_key_lock = threading.Lock()

def load_gse_ids(filepath): return [l.strip() for l in open(filepath) if l.strip()]
def load_api_keys(csv_path):
    keys = []
    for row in csv.DictReader(open(csv_path, newline="")):
        e, k = (row.get("email") or "").strip(), (row.get("api_key") or "").strip()
        if e and k: keys.append((e, k))
    return keys
def get_next_key(keys):
    global _key_index
    with _key_lock:
        idx = _key_index % len(keys)
        _key_index += 1
        return keys[idx]
def extract_keywords(text, keywords):
    if not text: return []
    t = text.lower()
    return list(dict.fromkeys(k for k in keywords if k in t))

def fetch_gse_metadata(gse_id, keys):
    email, api_key = get_next_key(keys)
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    esearch_url = f"{base}/esearch.fcgi?db=gds&term={urllib.parse.quote(gse_id + '[Accession]')}&retmax=1&retmode=json&api_key={api_key}&email={urllib.parse.quote(email)}"
    try:
        with urllib.request.urlopen(esearch_url, timeout=30) as resp:
            data = json.loads(resp.read().decode())
    except Exception as e:
        return {"error": str(e), "gse_id": gse_id}
    idlist = data.get("esearchresult", {}).get("idlist", [])
    if not idlist: return None
    uid = idlist[0]
    time.sleep(0.1)
    esummary_url = f"{base}/esummary.fcgi?db=gds&id={uid}&retmode=json&api_key={api_key}&email={urllib.parse.quote(email)}"
    try:
        with urllib.request.urlopen(esummary_url, timeout=30) as resp:
            data = json.loads(resp.read().decode())
    except Exception as e:
        return {"error": str(e), "gse_id": gse_id}
    result = data.get("result", {})
    rec = result.get(uid) or result.get(str(uid))
    if not rec: return None
    title = rec.get("title") or ""
    summary = rec.get("summary") or ""
    taxon = rec.get("taxon") or ""
    gpl = rec.get("gpl") or ""
    n_samples = rec.get("n_samples")
    if n_samples is None and "samples" in rec:
        n_samples = len(rec.get("samples", []))
    organism = None
    if taxon:
        t = taxon.lower()
        if "homo sapiens" in t or "human" in t: organism = "human"
        elif "mus musculus" in t or "mouse" in t: organism = "mouse"
        elif "rattus" in t or "rat" in t: organism = "rat"
        else: organism = taxon
    platform = f"GPL{gpl}" if gpl else None
    combined = f"{title} {summary}"
    diseases = extract_keywords(combined, DISEASE_KEYWORDS)
    tissues = extract_keywords(combined, TISSUE_KEYWORDS)
    return {
        "id": f"geo:{gse_id}", "source": "geo", "source_id": gse_id,
        "title": title, "summary": summary[:5000] if summary else None,
        "organism": organism, "platform": platform, "data_type": None,
        "n_samples": int(n_samples) if n_samples is not None else None,
        "n_genes": None, "diseases": diseases, "tissues": tissues,
        "cell_types": [], "study_type": None, "comparison": None,
        "disease_ontology_ids": [], "tissue_ontology_ids": [],
        "has_expression": True, "has_clinical": False, "has_survival": False,
        "has_mutation": False, "gene_id_type": "entrez",
        "standardization_level": 1, "phenotype_file": None,
        "pool_status": "not_cached", "pool_path": None, "file_paths": None,
        "keywords": None, "metadata_json": None,
    }

def load_checkpoint():
    if not os.path.exists(CHECKPOINT_FILE): return set()
    try:
        with open(CHECKPOINT_FILE) as f:
            return set(json.load(f).get("processed", []))
    except: return set()

def save_checkpoint(processed):
    with open(CHECKPOINT_FILE, "w") as f:
        json.dump({"processed": processed}, f, indent=0)

def main():
    gse_ids = load_gse_ids(GSE_LIST_FILE)
    keys = load_api_keys(NCBI_KEYS_CSV)
    if not keys:
        print("ERROR: No API keys loaded from", NCBI_KEYS_CSV)
        return
    processed = load_checkpoint()
    to_process = [g for g in gse_ids if g not in processed]
    print(f"Total GSEs: {len(gse_ids)}, already processed: {len(processed)}, to process: {len(to_process)}", flush=True)
    conn = psycopg2.connect(DATABASE_URL)
    conn.autocommit = False
    cols = ["id","source","source_id","title","summary","organism","platform","data_type","n_samples","n_genes","diseases","tissues","cell_types","study_type","comparison","disease_ontology_ids","tissue_ontology_ids","has_expression","has_clinical","has_survival","has_mutation","gene_id_type","standardization_level","phenotype_file","pool_status","pool_path","file_paths","keywords","metadata_json"]
    insert_sql = f"INSERT INTO datasets ({','.join(cols)}) VALUES ({','.join(['%s']*len(cols))}) ON CONFLICT (id) DO UPDATE SET source=EXCLUDED.source,source_id=EXCLUDED.source_id,title=EXCLUDED.title,summary=EXCLUDED.summary,organism=EXCLUDED.organism,platform=EXCLUDED.platform,data_type=EXCLUDED.data_type,n_samples=EXCLUDED.n_samples,n_genes=EXCLUDED.n_genes,diseases=EXCLUDED.diseases,tissues=EXCLUDED.tissues,has_expression=EXCLUDED.has_expression,has_clinical=EXCLUDED.has_clinical,has_survival=EXCLUDED.has_survival,has_mutation=EXCLUDED.has_mutation,gene_id_type=EXCLUDED.gene_id_type,standardization_level=EXCLUDED.standardization_level,pool_status=EXCLUDED.pool_status,pool_path=EXCLUDED.pool_path,file_paths=EXCLUDED.file_paths,keywords=EXCLUDED.keywords,metadata_json=EXCLUDED.metadata_json"
    batch_size, records_batch, processed_list, inserted_total, last_progress = 200, [], list(processed), 0, 0
    cur = conn.cursor()
    def process_one(gid): return gid, fetch_gse_metadata(gid, keys)
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {executor.submit(process_one, gid): gid for gid in to_process}
        for future in as_completed(futures):
            gse_id = futures[future]
            try:
                gid, rec = future.result()
                if rec is None: processed_list.append(gid); continue
                if "error" in rec: print(f"  ERROR {gid}: {rec['error']}"); processed_list.append(gid); continue
                records_batch.append(rec); processed_list.append(gid)
                if len(records_batch) >= batch_size:
                    for r in records_batch:
                        try: cur.execute(insert_sql, [r[c] for c in cols]); inserted_total += 1
                        except Exception as e: conn.rollback(); print(f"  INSERT ERROR {r['id']}: {e}"); conn = psycopg2.connect(DATABASE_URL); conn.autocommit = False; cur = conn.cursor()
                    conn.commit(); records_batch = []; print(f"  Committed batch ({inserted_total} total inserted)", flush=True)
                if len(processed_list) - last_progress >= 500:
                    save_checkpoint(processed_list); print(f"  Progress: {len(processed_list)} GSEs processed, {inserted_total} inserted", flush=True); last_progress = len(processed_list)
            except Exception as e: print(f"  ERROR {gse_id}: {e}")
    for r in records_batch:
        try: cur.execute(insert_sql, [r[c] for c in cols]); inserted_total += 1
        except Exception as e: conn.rollback(); print(f"  INSERT ERROR {r['id']}: {e}")
    conn.commit(); save_checkpoint(processed_list)
    print(f"\nDone. Processed {len(processed_list)} GSEs, inserted/updated {inserted_total} records", flush=True)
    cur.close(); conn.close()

if __name__ == "__main__": main()
