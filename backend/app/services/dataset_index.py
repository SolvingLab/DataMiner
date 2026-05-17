"""DatasetIndexService - core search service for DataMiner v2."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from app.db import get_pool

logger = logging.getLogger(__name__)

# ID patterns for direct lookup: (regex, source)
ID_PATTERNS: List[Tuple[str, str]] = [
    (r"GSE\d+", "geo"),
    (r"SRP\d+|DRP\d+|ERP\d+", "recount3"),
    (r"TCGA-[A-Z]{2,6}", "cbioportal"),
]


@dataclass
class DatasetHit:
    """Single dataset search hit."""

    id: str
    source: str
    source_id: str
    title: str
    summary: str
    organism: str
    platform: str
    data_type: str
    n_samples: int
    n_genes: int
    diseases: List[str]
    tissues: List[str]
    cell_types: List[str]
    study_type: str
    comparison: str
    disease_ontology_ids: List[str]
    tissue_ontology_ids: List[str]
    has_expression: bool
    has_clinical: bool
    has_survival: bool
    has_mutation: bool
    gene_id_type: str
    standardization_level: int
    phenotype_file: str
    pool_status: str
    pool_path: str
    file_paths: Optional[Dict[str, Any]]
    keywords: List[str]
    metadata_json: Optional[Dict[str, Any]]
    created_at: Optional[str]
    updated_at: Optional[str]
    score: float = 0.0


@dataclass
class SearchResult:
    """Search result with hits and metadata."""

    hits: List[DatasetHit] = field(default_factory=list)
    total: int = 0
    page: int = 1
    per_page: int = 20


def _build_tsquery(query: str) -> str:
    """Split query into tokens and join with ' & ' for tsquery."""
    tokens = re.findall(r"\w+", query.lower())
    return " & ".join(tokens) if tokens else ""


def _truncate(text: str, max_len: int = 300) -> str:
    """Truncate summary to max_len chars."""
    if not text:
        return ""
    text = text.strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


def _row_to_hit(row: Any, score: float = 0.0) -> DatasetHit:
    """Convert asyncpg Record to DatasetHit."""
    return DatasetHit(
        id=row["id"] or "",
        source=row["source"] or "",
        source_id=row["source_id"] or "",
        title=row["title"] or "",
        summary=_truncate(row["summary"] or ""),
        organism=row["organism"] or "",
        platform=row["platform"] or "",
        data_type=row["data_type"] or "",
        n_samples=int(row["n_samples"] or 0),
        n_genes=int(row["n_genes"] or 0),
        diseases=list(row["diseases"] or []),
        tissues=list(row["tissues"] or []),
        cell_types=list(row["cell_types"] or []),
        study_type=row["study_type"] or "",
        comparison=row["comparison"] or "",
        disease_ontology_ids=list(row["disease_ontology_ids"] or []),
        tissue_ontology_ids=list(row["tissue_ontology_ids"] or []),
        has_expression=bool(row["has_expression"]),
        has_clinical=bool(row["has_clinical"]),
        has_survival=bool(row["has_survival"]),
        has_mutation=bool(row["has_mutation"]),
        gene_id_type=row["gene_id_type"] or "",
        standardization_level=int(row["standardization_level"] or 0),
        phenotype_file=row["phenotype_file"] or "",
        pool_status=row["pool_status"] or "",
        pool_path=row["pool_path"] or "",
        file_paths=row["file_paths"],
        keywords=list(row["keywords"] or []),
        metadata_json=row["metadata_json"],
        created_at=str(row["created_at"]) if row.get("created_at") else None,
        updated_at=str(row["updated_at"]) if row.get("updated_at") else None,
        score=score,
    )


class DatasetIndexService:
    """Core search service for DataMiner v2."""

    @staticmethod
    def _extract_ids(query: str) -> Optional[Tuple[str, str]]:
        """Detect GSE/SRP/TCGA IDs in query, return (id, source) or None."""
        q = query.strip().upper()
        for pattern, source in ID_PATTERNS:
            m = re.search(pattern, q, re.IGNORECASE)
            if m:
                return (m.group(0).upper() if "GSE" in pattern else m.group(0), source)
        return None

    @staticmethod
    async def search(
        query: str,
        page: int = 1,
        per_page: int = 20,
        organism: Optional[str] = None,
        source: Optional[str] = None,
        disease: Optional[str] = None,
        tissue: Optional[str] = None,
        data_type: Optional[str] = None,
        min_standardization: Optional[int] = None,
        has_survival: Optional[bool] = None,
        has_expression: Optional[bool] = None,
        search_online: bool = True,
    ) -> SearchResult:
        """Search datasets with full-text and structured filters.

        When search_online=True and local results < per_page/2, automatically
        queries online sources (GEO, web) to supplement results.
        """
        pool = get_pool()
        if not pool:
            logger.error("Database pool not available")
            return SearchResult(hits=[], total=0, page=page, per_page=per_page)

        # 1. Direct ID lookup (fast path)
        id_match = DatasetIndexService._extract_ids(query)
        if id_match:
            id_val, src = id_match
            try:
                async with pool.acquire() as conn:
                    if src == "geo":
                        row = await conn.fetchrow(
                            """
                            SELECT * FROM datasets
                            WHERE source = 'geo' AND (source_id = $1 OR source_id ILIKE $2)
                            LIMIT 1
                            """,
                            id_val,
                            id_val + "%",
                        )
                    elif src == "recount3":
                        row = await conn.fetchrow(
                            """
                            SELECT * FROM datasets
                            WHERE source = 'recount3' AND source_id ILIKE $1
                            LIMIT 1
                            """,
                            id_val + "%",
                        )
                    elif src == "cbioportal":
                        row = await conn.fetchrow(
                            """
                            SELECT * FROM datasets
                            WHERE source = 'cbioportal' AND source_id ILIKE $1
                            LIMIT 1
                            """,
                            id_val + "%",
                        )
                    else:
                        row = await conn.fetchrow(
                            """
                            SELECT * FROM datasets
                            WHERE source = $1 AND source_id = $2
                            LIMIT 1
                            """,
                            src,
                            id_val,
                        )
                    if row:
                        hit = _row_to_hit(row, score=10.0)
                        return SearchResult(hits=[hit], total=1, page=1, per_page=per_page)
            except Exception as e:
                logger.exception("Direct ID lookup failed: %s", e)

        # 2. Full-text search with tsvector
        tsq = _build_tsquery(query)
        offset = (page - 1) * per_page

        conditions: List[str] = []
        params: List[Any] = []
        idx = 1

        if organism:
            conditions.append(f"organism ILIKE ${idx}")
            params.append("%" + organism + "%")
            idx += 1
        if source:
            conditions.append(f"source = ${idx}")
            params.append(source)
            idx += 1
        if disease:
            conditions.append("$" + str(idx) + " = ANY(diseases)")
            params.append(disease)
            idx += 1
        if tissue:
            conditions.append("$" + str(idx) + " = ANY(tissues)")
            params.append(tissue)
            idx += 1
        if data_type:
            conditions.append(f"data_type ILIKE ${idx}")
            params.append("%" + data_type + "%")
            idx += 1
        if min_standardization is not None:
            conditions.append(f"standardization_level >= ${idx}")
            params.append(min_standardization)
            idx += 1
        if has_survival is not None:
            conditions.append(f"has_survival = ${idx}")
            params.append(has_survival)
            idx += 1
        if has_expression is not None:
            conditions.append(f"has_expression = ${idx}")
            params.append(has_expression)
            idx += 1

        where_clause = " AND ".join(conditions) if conditions else "TRUE"
        # For tsquery: $1=tsq, so filter params need $2..$n. Add offset to placeholders.
        def _offset_placeholders(clause: str, offset: int) -> str:
            # Replace in reverse order to avoid overwriting
            for i in range(idx - 1, 0, -1):
                clause = clause.replace("$" + str(i), "$" + str(i + offset))
            return clause

        try:
            async with pool.acquire() as conn:
                if tsq:
                    # ts_rank * 3.0 + standardization_level * 2.0 + cached_bonus * 3.0 + ln(n_samples+1) * 0.5
                    where_ts = _offset_placeholders(where_clause, 1)
                    limit_off = idx + 1
                    limit_off2 = idx + 2
                    sql = f"""
                    WITH ranked AS (
                        SELECT *,
                            (ts_rank(search_vector, plainto_tsquery('english', $1)) * 3.0
                             + COALESCE(standardization_level, 0) * 2.0
                             + CASE WHEN pool_status = 'cached' THEN 3.0 ELSE 0 END
                             + ln(COALESCE(n_samples, 0) + 1) * 0.5) AS score
                        FROM datasets
                        WHERE search_vector @@ plainto_tsquery('english', $1)
                          AND {where_ts}
                    )
                    SELECT * FROM ranked
                    ORDER BY score DESC
                    LIMIT ${limit_off} OFFSET ${limit_off2}
                    """
                    params_full = [tsq] + params + [per_page, offset]
                    rows = await conn.fetch(sql, *params_full)

                    count_sql = f"""
                    SELECT COUNT(*) FROM datasets
                    WHERE search_vector @@ plainto_tsquery('english', $1) AND {where_ts}
                    """
                    total = await conn.fetchval(count_sql, tsq, *params)
                else:
                    # Fallback: ILIKE when no valid tsquery ($1=query, filters=$2..)
                    ilike_cond = "title ILIKE $1 OR summary ILIKE $1 OR COALESCE(array_to_string(keywords, ' '), '') ILIKE $1"
                    where_ilike = _offset_placeholders(where_clause, 1)
                    limit_off = idx + 1
                    limit_off2 = idx + 2
                    params_full = ["%" + query + "%"] + params + [per_page, offset]
                    sql = f"""
                    WITH ranked AS (
                        SELECT *,
                            (COALESCE(standardization_level, 0) * 2.0
                             + CASE WHEN pool_status = 'cached' THEN 3.0 ELSE 0 END
                             + ln(COALESCE(n_samples, 0) + 1) * 0.5) AS score
                        FROM datasets
                        WHERE ({ilike_cond}) AND {where_ilike}
                    )
                    SELECT * FROM ranked
                    ORDER BY score DESC
                    LIMIT ${limit_off} OFFSET ${limit_off2}
                    """
                    rows = await conn.fetch(sql, *params_full)

                    count_sql = f"""
                    SELECT COUNT(*) FROM datasets
                    WHERE ({ilike_cond}) AND {where_ilike}
                    """
                    total = await conn.fetchval(count_sql, "%" + query + "%", *params)

                hits = [_row_to_hit(r, float(r.get("score", 0))) for r in rows]
                local_result = SearchResult(hits=hits, total=total or 0, page=page, per_page=per_page)

        except Exception as e:
            logger.exception("Full-text search failed, trying ILIKE fallback: %s", e)
            try:
                where_fb = _offset_placeholders(where_clause, 1)
                limit_off = idx + 1
                limit_off2 = idx + 2
                async with pool.acquire() as conn:
                    fallback_sql = f"""
                    SELECT *, 0.5 AS score FROM datasets
                    WHERE (title ILIKE $1 OR summary ILIKE $1) AND {where_fb}
                    ORDER BY standardization_level DESC NULLS LAST, n_samples DESC NULLS LAST
                    LIMIT ${limit_off} OFFSET ${limit_off2}
                    """
                    params_full = ["%" + query + "%"] + params + [per_page, offset]
                    rows = await conn.fetch(fallback_sql, *params_full)
                    total_sql = f"""
                    SELECT COUNT(*) FROM datasets
                    WHERE (title ILIKE $1 OR summary ILIKE $1) AND {where_fb}
                    """
                    total = await conn.fetchval(total_sql, "%" + query + "%", *params)
                    hits = [_row_to_hit(r, 0.5) for r in rows]
                    local_result = SearchResult(hits=hits, total=total or 0, page=page, per_page=per_page)
            except Exception as e2:
                logger.exception("ILIKE fallback failed: %s", e2)
                local_result = SearchResult(hits=[], total=0, page=page, per_page=per_page)

        if search_online and page == 1 and len(local_result.hits) < per_page // 2:
            local_result = await DatasetIndexService._supplement_online(
                local_result, query, per_page,
            )
        return local_result

    @staticmethod
    async def _supplement_online(
        local_result: SearchResult,
        query: str,
        per_page: int,
    ) -> SearchResult:
        """Supplement local results with online search when insufficient."""
        try:
            from app.services.online_search import OnlineSearchProxy

            needed = per_page - len(local_result.hits)
            online_hits = await OnlineSearchProxy.search(query, max_per_source=needed)
            if not online_hits:
                return local_result

            local_ids = {h.source_id for h in local_result.hits}
            new_hits: List[DatasetHit] = []
            for oh in online_hits:
                if oh.source_id in local_ids:
                    continue
                local_ids.add(oh.source_id)
                new_hits.append(DatasetHit(
                    id=f"{oh.source}:{oh.source_id}",
                    source=oh.source,
                    source_id=oh.source_id,
                    title=oh.title,
                    summary=oh.summary,
                    organism=oh.organism,
                    platform=oh.platform,
                    data_type=oh.data_type,
                    n_samples=oh.n_samples,
                    n_genes=0,
                    diseases=oh.diseases,
                    tissues=oh.tissues,
                    cell_types=[],
                    study_type="",
                    comparison="",
                    disease_ontology_ids=[],
                    tissue_ontology_ids=[],
                    has_expression=True,
                    has_clinical=False,
                    has_survival=False,
                    has_mutation=False,
                    gene_id_type="",
                    standardization_level=0,
                    phenotype_file="",
                    pool_status="not_cached",
                    pool_path="",
                    file_paths=None,
                    keywords=[],
                    metadata_json=None,
                    created_at=None,
                    updated_at=None,
                    score=0.1,
                ))

            combined = list(local_result.hits) + new_hits[:needed]
            return SearchResult(
                hits=combined,
                total=local_result.total + len(new_hits),
                page=local_result.page,
                per_page=local_result.per_page,
            )
        except Exception as e:
            logger.warning("Online search supplement failed: %s", e)
            return local_result

    @staticmethod
    async def get_recommendations(
        disease: Optional[str] = None,
        tissue: Optional[str] = None,
        limit: int = 10,
    ) -> List[DatasetHit]:
        """Recommend datasets based on disease/tissue overlap with array operators."""
        pool = get_pool()
        if not pool:
            return []

        conditions: List[str] = []
        params: List[Any] = []
        idx = 1
        if disease:
            conditions.append("$" + str(idx) + " = ANY(diseases)")
            params.append(disease)
            idx += 1
        if tissue:
            conditions.append("$" + str(idx) + " = ANY(tissues)")
            params.append(tissue)
            idx += 1
        where_clause = " AND ".join(conditions) if conditions else "TRUE"
        params.append(limit)
        limit_ph = idx
        idx += 1

        try:
            async with pool.acquire() as conn:
                sql = f"""
                SELECT *, (COALESCE(standardization_level, 0) * 2.0 + ln(COALESCE(n_samples, 0) + 1) * 0.5) AS score
                FROM datasets
                WHERE {where_clause}
                ORDER BY score DESC
                LIMIT ${limit_ph}
                """
                rows = await conn.fetch(sql, *params)
                return [_row_to_hit(r, float(r.get("score", 0))) for r in rows]
        except Exception as e:
            logger.exception("Recommendations failed: %s", e)
            return []

    @staticmethod
    async def get_stats() -> Dict[str, Any]:
        """Return counts by source, standardization level, etc."""
        pool = get_pool()
        if not pool:
            return {}

        try:
            async with pool.acquire() as conn:
                by_source = await conn.fetch(
                    "SELECT source, COUNT(*) AS cnt FROM datasets GROUP BY source"
                )
                by_std = await conn.fetch(
                    "SELECT standardization_level, COUNT(*) AS cnt FROM datasets GROUP BY standardization_level"
                )
                total = await conn.fetchval("SELECT COUNT(*) FROM datasets")
                return {
                    "total": total,
                    "by_source": {r["source"]: r["cnt"] for r in by_source},
                    "by_standardization_level": {r["standardization_level"]: r["cnt"] for r in by_std},
                }
        except Exception as e:
            logger.exception("Stats failed: %s", e)
            return {}
