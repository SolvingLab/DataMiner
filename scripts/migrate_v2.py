#!/usr/bin/env python3
"""DataMiner v2 database migration.

Creates all v2 tables, extensions, indexes, and triggers on top of
the existing v1 schema (users, sessions, messages, audit_logs, usage_log).

Usage:
    python scripts/migrate_v2.py              # uses DATABASE_URL from backend/.env
    python scripts/migrate_v2.py --dry-run    # print SQL without executing
    DATABASE_URL=postgresql://... python scripts/migrate_v2.py
"""

import argparse
import os
import sys
from pathlib import Path

# ── Load .env if available ──────────────────────────────────────────
_env_path = Path(__file__).resolve().parent.parent / "backend" / ".env"
if _env_path.exists():
    for line in _env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://dataminer:chudian123@localhost:5434/dataminer",
)

# ── SQL statements ──────────────────────────────────────────────────

EXTENSIONS_SQL = [
    "CREATE EXTENSION IF NOT EXISTS vector;",
    "CREATE EXTENSION IF NOT EXISTS pg_trgm;",
]

DATASETS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    title TEXT,
    summary TEXT,
    organism TEXT,
    platform TEXT,
    data_type TEXT,
    n_samples INTEGER,
    n_genes INTEGER,

    diseases TEXT[],
    tissues TEXT[],
    cell_types TEXT[],
    study_type TEXT,
    comparison TEXT,

    disease_ontology_ids TEXT[],
    tissue_ontology_ids TEXT[],

    has_expression BOOLEAN DEFAULT TRUE,
    has_clinical BOOLEAN DEFAULT FALSE,
    has_survival BOOLEAN DEFAULT FALSE,
    has_mutation BOOLEAN DEFAULT FALSE,
    gene_id_type TEXT,

    standardization_level INTEGER DEFAULT 0,
    phenotype_file TEXT,

    pool_status TEXT DEFAULT 'not_cached',
    pool_path TEXT,

    file_paths JSONB,

    search_vector tsvector,
    embedding vector(768),
    keywords TEXT[],

    metadata_json JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
"""

DATASETS_INDEXES_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_ds_source ON datasets(source);",
    "CREATE INDEX IF NOT EXISTS idx_ds_source_id ON datasets(source, source_id);",
    "CREATE INDEX IF NOT EXISTS idx_ds_organism ON datasets(organism);",
    "CREATE INDEX IF NOT EXISTS idx_ds_data_type ON datasets(data_type);",
    "CREATE INDEX IF NOT EXISTS idx_ds_std_level ON datasets(standardization_level);",
    "CREATE INDEX IF NOT EXISTS idx_ds_pool ON datasets(pool_status);",
    "CREATE INDEX IF NOT EXISTS idx_ds_has_survival ON datasets(has_survival) WHERE has_survival = TRUE;",
    "CREATE INDEX IF NOT EXISTS idx_ds_has_clinical ON datasets(has_clinical) WHERE has_clinical = TRUE;",
    "CREATE INDEX IF NOT EXISTS idx_ds_diseases ON datasets USING GIN(diseases);",
    "CREATE INDEX IF NOT EXISTS idx_ds_tissues ON datasets USING GIN(tissues);",
    "CREATE INDEX IF NOT EXISTS idx_ds_keywords ON datasets USING GIN(keywords);",
    "CREATE INDEX IF NOT EXISTS idx_ds_search ON datasets USING GIN(search_vector);",
    "CREATE INDEX IF NOT EXISTS idx_ds_trgm_title ON datasets USING GIN(title gin_trgm_ops);",
    "CREATE INDEX IF NOT EXISTS idx_ds_trgm_summary ON datasets USING GIN(summary gin_trgm_ops);",
]

DATASETS_TRIGGER_SQL = """
CREATE OR REPLACE FUNCTION datasets_search_vector_update() RETURNS trigger AS $$
BEGIN
    NEW.search_vector := to_tsvector('english',
        coalesce(NEW.title, '') || ' ' ||
        coalesce(NEW.summary, '') || ' ' ||
        coalesce(NEW.source_id, '') || ' ' ||
        coalesce(array_to_string(NEW.diseases, ' '), '') || ' ' ||
        coalesce(array_to_string(NEW.tissues, ' '), '') || ' ' ||
        coalesce(array_to_string(NEW.keywords, ' '), '')
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

DATASETS_TRIGGER_ATTACH_SQL = """
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_datasets_search'
    ) THEN
        CREATE TRIGGER trg_datasets_search
            BEFORE INSERT OR UPDATE ON datasets
            FOR EACH ROW EXECUTE FUNCTION datasets_search_vector_update();
    END IF;
END $$;
"""

UPDATED_AT_TRIGGER_SQL = """
CREATE OR REPLACE FUNCTION datasets_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at := NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

UPDATED_AT_TRIGGER_ATTACH_SQL = """
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_datasets_updated_at'
    ) THEN
        CREATE TRIGGER trg_datasets_updated_at
            BEFORE UPDATE ON datasets
            FOR EACH ROW EXECUTE FUNCTION datasets_updated_at();
    END IF;
END $$;
"""

SAMPLE_PHENOTYPES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sample_phenotypes (
    id BIGSERIAL PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    sample_id TEXT NOT NULL,
    group_label TEXT,
    disease TEXT,
    tissue TEXT,
    cell_type TEXT,
    age TEXT,
    sex TEXT,
    treatment TEXT,
    survival_time FLOAT,
    survival_status INTEGER,
    stage TEXT,
    grade TEXT,
    extra JSONB,
    UNIQUE(dataset_id, sample_id)
);
"""

SAMPLE_PHENOTYPES_INDEXES_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_sp_dataset ON sample_phenotypes(dataset_id);",
    "CREATE INDEX IF NOT EXISTS idx_sp_group ON sample_phenotypes(group_label);",
    "CREATE INDEX IF NOT EXISTS idx_sp_disease ON sample_phenotypes(disease);",
    "CREATE INDEX IF NOT EXISTS idx_sp_tissue ON sample_phenotypes(tissue);",
]

ONTOLOGY_TERMS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ontology_terms (
    id TEXT PRIMARY KEY,
    ontology TEXT NOT NULL,
    name TEXT NOT NULL,
    synonyms TEXT[],
    parent_id TEXT,
    search_vector tsvector
);
"""

ONTOLOGY_TERMS_INDEXES_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_ont_ontology ON ontology_terms(ontology);",
    "CREATE INDEX IF NOT EXISTS idx_ont_name ON ontology_terms(name);",
    "CREATE INDEX IF NOT EXISTS idx_ont_synonyms ON ontology_terms USING GIN(synonyms);",
    "CREATE INDEX IF NOT EXISTS idx_ont_search ON ontology_terms USING GIN(search_vector);",
]

ONTOLOGY_TRIGGER_SQL = """
CREATE OR REPLACE FUNCTION ontology_search_vector_update() RETURNS trigger AS $$
BEGIN
    NEW.search_vector := to_tsvector('english',
        coalesce(NEW.name, '') || ' ' ||
        coalesce(array_to_string(NEW.synonyms, ' '), '')
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

ONTOLOGY_TRIGGER_ATTACH_SQL = """
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_ontology_search'
    ) THEN
        CREATE TRIGGER trg_ontology_search
            BEFORE INSERT OR UPDATE ON ontology_terms
            FOR EACH ROW EXECUTE FUNCTION ontology_search_vector_update();
    END IF;
END $$;
"""

SRP_GSE_MAPPING_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS srp_gse_mapping (
    srp_id TEXT PRIMARY KEY,
    gse_id TEXT,
    bioproject_id TEXT,
    source TEXT DEFAULT 'bioproject_api',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
"""

SRP_GSE_MAPPING_INDEXES_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_sgm_gse ON srp_gse_mapping(gse_id);",
    "CREATE INDEX IF NOT EXISTS idx_sgm_bioproject ON srp_gse_mapping(bioproject_id);",
]

MIGRATION_LOG_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS migration_log (
    id SERIAL PRIMARY KEY,
    version TEXT NOT NULL UNIQUE,
    description TEXT,
    applied_at TIMESTAMPTZ DEFAULT NOW()
);
"""


def collect_all_sql() -> list[tuple[str, str]]:
    """Return (label, sql) pairs in execution order."""
    steps = []

    for ext_sql in EXTENSIONS_SQL:
        steps.append(("extension", ext_sql))

    steps.append(("migration_log table", MIGRATION_LOG_TABLE_SQL))
    steps.append(("datasets table", DATASETS_TABLE_SQL))
    for idx_sql in DATASETS_INDEXES_SQL:
        steps.append(("datasets index", idx_sql))
    steps.append(("datasets search_vector function", DATASETS_TRIGGER_SQL))
    steps.append(("datasets search_vector trigger", DATASETS_TRIGGER_ATTACH_SQL))
    steps.append(("datasets updated_at function", UPDATED_AT_TRIGGER_SQL))
    steps.append(("datasets updated_at trigger", UPDATED_AT_TRIGGER_ATTACH_SQL))

    steps.append(("sample_phenotypes table", SAMPLE_PHENOTYPES_TABLE_SQL))
    for idx_sql in SAMPLE_PHENOTYPES_INDEXES_SQL:
        steps.append(("sample_phenotypes index", idx_sql))

    steps.append(("ontology_terms table", ONTOLOGY_TERMS_TABLE_SQL))
    for idx_sql in ONTOLOGY_TERMS_INDEXES_SQL:
        steps.append(("ontology_terms index", idx_sql))
    steps.append(("ontology search_vector function", ONTOLOGY_TRIGGER_SQL))
    steps.append(("ontology search_vector trigger", ONTOLOGY_TRIGGER_ATTACH_SQL))

    steps.append(("srp_gse_mapping table", SRP_GSE_MAPPING_TABLE_SQL))
    for idx_sql in SRP_GSE_MAPPING_INDEXES_SQL:
        steps.append(("srp_gse_mapping index", idx_sql))

    return steps


def run_migration(dry_run: bool = False):
    import psycopg2

    steps = collect_all_sql()
    version = "v2.0.0"

    if dry_run:
        print(f"=== DRY RUN: {len(steps)} SQL statements ===\n")
        for label, sql in steps:
            print(f"-- [{label}]")
            print(sql.strip())
            print()
        print(f"\n-- [migration_log record]")
        print(f"INSERT INTO migration_log (version, description) VALUES ('{version}', 'DataMiner v2 initial schema');")
        return

    conn = psycopg2.connect(DATABASE_URL)
    conn.autocommit = False
    cur = conn.cursor()

    try:
        cur.execute("SELECT 1 FROM migration_log WHERE version = %s", (version,))
        if cur.fetchone():
            print(f"Migration {version} already applied. Skipping.")
            return

    except psycopg2.errors.UndefinedTable:
        conn.rollback()

    print(f"Running DataMiner v2 migration ({len(steps)} steps)...")

    for i, (label, sql) in enumerate(steps, 1):
        try:
            cur.execute(sql)
            conn.commit()
            print(f"  [{i}/{len(steps)}] {label} ... OK")
        except Exception as e:
            conn.rollback()
            print(f"  [{i}/{len(steps)}] {label} ... ERROR: {e}")
            raise

    cur.execute(
        "INSERT INTO migration_log (version, description) VALUES (%s, %s) ON CONFLICT (version) DO NOTHING",
        (version, "DataMiner v2 initial schema: datasets, sample_phenotypes, ontology_terms, srp_gse_mapping"),
    )
    conn.commit()

    cur.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;")
    tables = [r[0] for r in cur.fetchall()]
    print(f"\nMigration {version} applied successfully.")
    print(f"Tables in database: {', '.join(tables)}")

    cur.execute("SELECT extname, extversion FROM pg_extension ORDER BY extname;")
    exts = cur.fetchall()
    print(f"Extensions: {', '.join(f'{n} v{v}' for n, v in exts)}")

    cur.close()
    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DataMiner v2 database migration")
    parser.add_argument("--dry-run", action="store_true", help="Print SQL without executing")
    args = parser.parse_args()

    run_migration(dry_run=args.dry_run)
