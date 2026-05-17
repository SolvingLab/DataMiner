"""DataMiner Configuration"""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

ANNOTATIONS_DIR = Path(os.getenv("ANNOTATIONS_DIR", str(BASE_DIR.parent / "GEO_Annotation")))

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://dataminer:dataminer@localhost:5432/dataminer")

LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o")

EXECUTOR_MODE = os.getenv("EXECUTOR_MODE", "subprocess")  # "subprocess" or "docker"
SANDBOX_IMAGE = os.getenv("SANDBOX_IMAGE", "dataminer-sandbox")
SANDBOX_MEM_LIMIT = os.getenv("SANDBOX_MEM_LIMIT", "16g")
SANDBOX_CPU_COUNT = int(os.getenv("SANDBOX_CPU_COUNT", "4"))
SANDBOX_IDLE_TIMEOUT = int(os.getenv("SANDBOX_IDLE_TIMEOUT", "600"))  # seconds
SANDBOX_NETWORK = os.getenv("SANDBOX_NETWORK", "bridge")  # "bridge" for internet, "none" to disable
CODE_EXECUTION_TIMEOUT = int(os.getenv("CODE_EXECUTION_TIMEOUT", "600"))

MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "2048"))
MAX_DAILY_EXECUTIONS = int(os.getenv("MAX_DAILY_EXECUTIONS", "3000"))
MAX_MONTHLY_SESSIONS = int(os.getenv("MAX_MONTHLY_SESSIONS", "60"))
MAX_SHORT_TERM_ROUNDS = int(os.getenv("MAX_SHORT_TERM_ROUNDS", "3"))
MAX_CONTEXT_TOKENS = int(os.getenv("MAX_CONTEXT_TOKENS", "120000"))
COMPRESSION_THRESHOLD = float(os.getenv("COMPRESSION_THRESHOLD", "0.8"))

# ── v2: Embedding & search ──────────────────────────────────────────
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", "")
EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL", "")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "bge-m3")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "768"))

# ── v2: Bulk data paths ─────────────────────────────────────────────
BULK_DATA_DIR = Path(os.getenv("BULK_DATA_DIR", str(BASE_DIR.parent.parent)))
RECOUNT3_DIR = Path(os.getenv("RECOUNT3_DIR", str(BULK_DATA_DIR / "recount3")))
GEO_COUNTS_DIR = Path(os.getenv("GEO_COUNTS_DIR", str(BULK_DATA_DIR / "GEO" / "NCBI_RNAseq_Counts_Data")))
CBIO_METADATA_DIR = Path(os.getenv("CBIO_METADATA_DIR", str(BULK_DATA_DIR / "cBioPortal" / "metadata")))
DATAHUB_METADATA_DIR = Path(os.getenv("DATAHUB_METADATA_DIR", str(BULK_DATA_DIR / "DataHub" / "metadata")))
DATA_REGISTRY_DIR = Path(os.getenv("DATA_REGISTRY_DIR", str(BULK_DATA_DIR / "data_registry")))

ALLOWED_EXTENSIONS = {
    ".csv", ".tsv", ".txt", ".xlsx", ".xls",
    ".rds", ".json", ".gz", ".tar.gz", ".zip",
    ".h5", ".h5ad", ".h5seurat", ".loom",
    ".mtx", ".bam", ".bed", ".vcf",
    ".parquet", ".feather", ".arrow",
}

ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:5176,http://localhost:5180,http://localhost:8893").split(",")

JWT_SECRET = os.getenv("JWT_SECRET", "")
if not JWT_SECRET or JWT_SECRET == "change-me-in-production":
    if os.getenv("ENV", "dev") == "production":
        raise RuntimeError("JWT_SECRET must be set in production! Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\"")
    import warnings
    warnings.warn("JWT_SECRET is not set! Using random secret (tokens will invalidate on restart).", stacklevel=2)
    import secrets
    JWT_SECRET = secrets.token_hex(32)
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = int(os.getenv("JWT_EXPIRE_HOURS", "72"))
