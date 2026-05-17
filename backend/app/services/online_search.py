"""OnlineSearchProxy — async parallel search across external data APIs.

Falls back to online sources when local PG results are insufficient.
Reuses the search logic from acquire.py but converted to async (aiohttp).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, List, Optional
from urllib.parse import urlencode

import aiohttp

logger = logging.getLogger(__name__)

_NCBI_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
_GLM_API_KEY = os.getenv("GLM_API_KEY", "")
_NCBI_API_KEY = os.getenv("NCBI_API_KEY", "")
_NCBI_EMAIL = os.getenv("NCBI_EMAIL", "dataminer@example.com")
_REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)


@dataclass
class OnlineHit:
    """A dataset found via online search (not yet in local DB)."""

    source: str
    source_id: str
    title: str
    summary: str
    organism: str
    n_samples: int
    platform: str = ""
    data_type: str = ""
    diseases: List[str] = field(default_factory=list)
    tissues: List[str] = field(default_factory=list)
    url: str = ""


class OnlineSearchProxy:
    """Parallel async search across GEO, cBioPortal, and web search."""

    @staticmethod
    async def search(
        query: str,
        sources: Optional[List[str]] = None,
        max_per_source: int = 10,
    ) -> List[OnlineHit]:
        """Search online sources in parallel, merge and return results."""
        if sources is None:
            sources = ["geo", "web"]

        tasks = []
        if "geo" in sources:
            tasks.append(_search_geo_async(query, max_results=max_per_source))
        if "web" in sources and _GLM_API_KEY:
            tasks.append(_search_web_async(query, max_results=max_per_source))

        if not tasks:
            return []

        results: List[OnlineHit] = []
        gathered = await asyncio.gather(*tasks, return_exceptions=True)
        for r in gathered:
            if isinstance(r, Exception):
                logger.warning("Online search source failed: %s", r)
                continue
            results.extend(r)

        return results


async def _ncbi_get_async(
    session: aiohttp.ClientSession,
    endpoint: str,
    params: dict,
) -> Optional[dict]:
    """Async NCBI E-utility GET request."""
    p = dict(params)
    p.setdefault("retmode", "json")
    p["tool"] = "DataMiner"
    if _NCBI_API_KEY:
        p["api_key"] = _NCBI_API_KEY
        p["email"] = _NCBI_EMAIL
    url = f"{_NCBI_BASE}{endpoint}?{urlencode(p)}"

    for attempt in range(3):
        try:
            async with session.get(url, timeout=_REQUEST_TIMEOUT) as resp:
                if resp.status == 200:
                    return await resp.json(content_type=None)
                body = await resp.text()
                logger.warning("NCBI %s returned %s: %s", endpoint, resp.status, body[:200])
        except Exception as e:
            if attempt < 2:
                await asyncio.sleep(1.5 * (attempt + 1))
            else:
                logger.warning("NCBI %s failed after 3 attempts: %s", endpoint, e)
    return None


async def _search_geo_async(query: str, max_results: int = 10) -> List[OnlineHit]:
    """Search GEO via NCBI esearch + esummary (async)."""
    term = query.strip()
    if re.match(r"^GSE\d+$", term, re.IGNORECASE):
        term = f"{term}[ACCN]"

    async with aiohttp.ClientSession() as session:
        search_data = await _ncbi_get_async(session, "esearch.fcgi", {
            "db": "gds",
            "term": term,
            "retmax": max_results,
        })
        if not search_data:
            return []

        id_list = search_data.get("esearchresult", {}).get("idlist", [])
        if not id_list:
            return []

        summary_data = await _ncbi_get_async(session, "esummary.fcgi", {
            "db": "gds",
            "id": ",".join(id_list),
        })
        if not summary_data:
            return []

    hits: List[OnlineHit] = []
    for uid in id_list:
        doc = summary_data.get("result", {}).get(uid, {})
        if not doc or "error" in doc:
            continue

        accession = doc.get("accession", "")
        if not accession.startswith("GSE"):
            gse = doc.get("gse", "")
            accession = f"GSE{gse}" if gse else accession

        if not accession.startswith("GSE"):
            continue

        hits.append(OnlineHit(
            source="geo",
            source_id=accession,
            title=doc.get("title", ""),
            summary=(doc.get("summary", "") or "")[:300],
            organism=doc.get("taxon", ""),
            n_samples=int(doc.get("n_samples", 0) or 0),
            platform=doc.get("gpl", ""),
            url=f"https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={accession}",
        ))

    return hits


async def _search_web_async(query: str, max_results: int = 10) -> List[OnlineHit]:
    """Search web via ZhipuAI search_pro, extract dataset references."""
    if not _GLM_API_KEY:
        return []

    bio_query = f"bioinformatics dataset {query}"
    api_url = "https://open.bigmodel.cn/api/paas/v4/tools"
    headers = {
        "Authorization": f"Bearer {_GLM_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = json.dumps({
        "request_id": "online_search",
        "tool": "web-search-pro",
        "messages": [{"role": "user", "content": bio_query}],
        "stream": False,
    })

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                api_url, data=payload, headers=headers, timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    return []
                data = await resp.json()
    except Exception as e:
        logger.warning("Web search failed: %s", e)
        return []

    hits: List[OnlineHit] = []
    choices = data.get("choices", [])
    for choice in choices:
        msg = choice.get("message", {})
        tool_calls = msg.get("tool_calls", [])
        for tc in tool_calls:
            search_results = tc.get("search_result", []) or []
            for sr in search_results[:max_results]:
                gse_match = re.search(r"GSE\d+", sr.get("title", "") + " " + sr.get("content", ""))
                if gse_match:
                    hits.append(OnlineHit(
                        source="geo",
                        source_id=gse_match.group(0),
                        title=sr.get("title", ""),
                        summary=(sr.get("content", "") or "")[:300],
                        organism="",
                        n_samples=0,
                        url=sr.get("link", ""),
                    ))

    seen: set[str] = set()
    deduped: List[OnlineHit] = []
    for h in hits:
        if h.source_id not in seen:
            seen.add(h.source_id)
            deduped.append(h)
    return deduped
