"""cBioPortal REST API v2 tools — mounted at /libs, importable by Agent code.

Public cBioPortal instance, no authentication needed.

Usage in Agent-generated code:
    from cbio import list_cbio_studies, search_cbio_studies
    from cbio import fetch_cbio_clinical, fetch_cbio_expression, fetch_cbio_mutations
"""

from __future__ import annotations
import json

import pandas as pd
import requests

BASE_URL = "https://www.cbioportal.org/api"

_session: requests.Session | None = None


def _get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update({
            "Accept": "application/json",
            "Content-Type": "application/json",
        })
    return _session


def _api_get(endpoint: str, params: dict | None = None, timeout: int = 60):
    """GET from cBioPortal API, return parsed JSON or None on error."""
    url = f"{BASE_URL}{endpoint}"
    try:
        resp = _get_session().get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"cBioPortal GET {endpoint} failed: {e}")
        return None


def _api_post(endpoint: str, body: dict | list, timeout: int = 120):
    """POST to cBioPortal API, return parsed JSON or None on error."""
    url = f"{BASE_URL}{endpoint}"
    try:
        resp = _get_session().post(url, json=body, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"cBioPortal POST {endpoint} failed: {e}")
        return None


# ══════════════════════════════════════════════════════════════════
#  Study listing & search
# ══════════════════════════════════════════════════════════════════

def _effective_sample_count(study: dict) -> int:
    """Compute effective sample count from all available *SampleCount fields.

    The ``allSampleCount`` field is unreliable (returns 1 in some API versions).
    Fall back to the maximum of the per-assay counts.
    """
    count = study.get("allSampleCount", 0) or 0
    if count > 1:
        return count
    per_assay_keys = [
        "sequencedSampleCount", "cnaSampleCount", "completeSampleCount",
        "mrnaRnaSeqSampleCount", "mrnaRnaSeqV2SampleCount",
        "mrnaMicroarraySampleCount", "miRnaSampleCount",
        "methylationHm27SampleCount", "rppaSampleCount",
        "massSpectrometrySampleCount",
    ]
    candidates = [study.get(k, 0) or 0 for k in per_assay_keys]
    return max(candidates) if candidates else count


def list_cbio_studies() -> list[dict]:
    """List all public studies on cBioPortal.

    Returns
    -------
    List of dicts: studyId, name, description, cancerTypeId, allSampleCount.
    """
    raw = _api_get("/studies", params={"projection": "DETAILED"})
    if raw is None:
        return []

    results: list[dict] = []
    for s in raw:
        results.append({
            "studyId": s.get("studyId", ""),
            "name": s.get("name", ""),
            "description": s.get("description", ""),
            "cancerTypeId": s.get("cancerTypeId", ""),
            "allSampleCount": _effective_sample_count(s),
        })

    print(f"cBioPortal: {len(results)} studies available")
    return results


def search_cbio_studies(query: str) -> list[dict]:
    """Search studies by keyword in name + description.  Case-insensitive."""
    studies = list_cbio_studies()
    q = query.strip().lower()
    if not q:
        return studies

    matched = []
    for s in studies:
        searchable = " ".join([
            s.get("name", ""),
            s.get("description", ""),
            s.get("cancerTypeId", ""),
            s.get("studyId", ""),
        ]).lower()
        if q in searchable:
            matched.append(s)

    matched.sort(key=lambda x: x.get("allSampleCount", 0), reverse=True)
    print(f"Search '{query}': {len(matched)} studies matched")
    return matched


# ══════════════════════════════════════════════════════════════════
#  Clinical data
# ══════════════════════════════════════════════════════════════════

def fetch_cbio_clinical(study_id: str) -> pd.DataFrame | None:
    """Fetch merged patient + sample clinical data for a study.

    Returns a wide-format DataFrame with patientId as index and clinical
    attributes as columns, or None on failure.
    """
    patient_data = _api_get(
        f"/studies/{study_id}/clinical-data",
        params={"clinicalDataType": "PATIENT", "projection": "SUMMARY"},
    )
    sample_data = _api_get(
        f"/studies/{study_id}/clinical-data",
        params={"clinicalDataType": "SAMPLE", "projection": "SUMMARY"},
    )

    if patient_data is None and sample_data is None:
        print(f"No clinical data found for {study_id}")
        return None

    frames: list[pd.DataFrame] = []

    if patient_data:
        pdf = pd.DataFrame(patient_data)
        if not pdf.empty and "patientId" in pdf.columns and "clinicalAttributeId" in pdf.columns:
            pivot = pdf.pivot_table(
                index="patientId",
                columns="clinicalAttributeId",
                values="value",
                aggfunc="first",
            )
            frames.append(pivot)

    if sample_data:
        sdf = pd.DataFrame(sample_data)
        if not sdf.empty and "sampleId" in sdf.columns and "clinicalAttributeId" in sdf.columns:
            pivot = sdf.pivot_table(
                index="patientId" if "patientId" in sdf.columns else "sampleId",
                columns="clinicalAttributeId",
                values="value",
                aggfunc="first",
            )
            existing_cols = set(frames[0].columns) if frames else set()
            new_cols = [c for c in pivot.columns if c not in existing_cols]
            if new_cols:
                frames.append(pivot[new_cols])

    if not frames:
        print(f"No clinical data could be parsed for {study_id}")
        return None

    merged = pd.concat(frames, axis=1)
    merged.index.name = "patientId"
    print(f"Clinical data: {merged.shape[0]} patients × {merged.shape[1]} attributes for {study_id}")
    return merged


# ══════════════════════════════════════════════════════════════════
#  Molecular profiles helper
# ══════════════════════════════════════════════════════════════════

def _get_molecular_profiles(study_id: str) -> list[dict]:
    """Fetch all molecular profiles for a study."""
    raw = _api_get(f"/studies/{study_id}/molecular-profiles")
    return raw if isinstance(raw, list) else []


def _find_profile(profiles: list[dict], datatypes: list[str]) -> dict | None:
    """Find the first profile whose molecularAlterationType matches any of datatypes."""
    for dt in datatypes:
        dt_upper = dt.upper()
        for p in profiles:
            alt_type = (p.get("molecularAlterationType") or "").upper()
            if dt_upper in alt_type:
                return p
    return None


# ══════════════════════════════════════════════════════════════════
#  Expression data
# ══════════════════════════════════════════════════════════════════

def fetch_cbio_expression(
    study_id: str,
    molecular_profile_id: str | None = None,
) -> pd.DataFrame | None:
    """Fetch mRNA expression matrix for a study.

    If molecular_profile_id is not given, auto-detects the mRNA expression
    profile.  Returns a genes × samples DataFrame, or None if unavailable.
    """
    profiles = _get_molecular_profiles(study_id)
    if not profiles:
        print(f"No molecular profiles found for {study_id}")
        return None

    if molecular_profile_id:
        profile = next((p for p in profiles if p.get("molecularProfileId") == molecular_profile_id), None)
    else:
        profile = _find_profile(profiles, ["MRNA_EXPRESSION", "RNA_SEQ_V2_MRNA", "RNA_SEQ_MRNA"])

    if profile is None:
        available = [p.get("molecularAlterationType", "") for p in profiles]
        print(f"No mRNA expression profile found for {study_id}. Available types: {available}")
        return None

    profile_id = profile["molecularProfileId"]
    sample_list_id = f"{study_id}_all"
    print(f"Fetching expression from profile: {profile_id} ...")

    raw = _api_post(
        f"/molecular-profiles/{profile_id}/molecular-data/fetch",
        body={
            "sampleListId": sample_list_id,
        },
    )

    if not raw:
        print(f"No expression data returned for {profile_id}")
        return None

    df = pd.DataFrame(raw)
    required = {"sampleId", "value"}
    if not required.issubset(df.columns):
        print(f"Unexpected response columns: {list(df.columns)}")
        return None

    gene_col = "hugoGeneSymbol" if "hugoGeneSymbol" in df.columns else "entrezGeneId"
    if gene_col not in df.columns:
        print(f"No gene identifier column found in response")
        return None

    df["value"] = pd.to_numeric(df["value"], errors="coerce")

    matrix = df.pivot_table(
        index=gene_col,
        columns="sampleId",
        values="value",
        aggfunc="first",
    )
    matrix.index.name = "gene_symbol" if gene_col == "hugoGeneSymbol" else "entrez_id"

    print(f"Expression: {matrix.shape[0]} genes × {matrix.shape[1]} samples from {profile_id}")
    return matrix


# ══════════════════════════════════════════════════════════════════
#  Mutation data
# ══════════════════════════════════════════════════════════════════

def fetch_cbio_mutations(study_id: str) -> pd.DataFrame | None:
    """Fetch mutation data for a study.

    Returns a DataFrame of mutations (one row per mutation event), or None.
    """
    profiles = _get_molecular_profiles(study_id)
    if not profiles:
        print(f"No molecular profiles found for {study_id}")
        return None

    profile = _find_profile(profiles, ["MUTATION_EXTENDED", "MUTATION"])
    if profile is None:
        available = [p.get("molecularAlterationType", "") for p in profiles]
        print(f"No mutation profile found for {study_id}. Available types: {available}")
        return None

    profile_id = profile["molecularProfileId"]
    sample_list_id = f"{study_id}_all"
    print(f"Fetching mutations from profile: {profile_id} ...")

    raw = _api_get(
        f"/molecular-profiles/{profile_id}/mutations",
        params={
            "sampleListId": sample_list_id,
            "projection": "SUMMARY",
        },
        timeout=120,
    )

    if not raw:
        print(f"No mutation data returned for {profile_id}")
        return None

    df = pd.DataFrame(raw)

    keep_cols = [
        "hugoGeneSymbol", "entrezGeneId", "sampleId", "patientId",
        "mutationType", "proteinChange", "mutationStatus",
        "startPosition", "endPosition", "chr",
        "referenceAllele", "variantAllele", "variantType",
        "keyword", "ncbiBuild",
    ]
    available = [c for c in keep_cols if c in df.columns]
    df = df[available] if available else df

    print(f"Mutations: {len(df)} events across {df['sampleId'].nunique() if 'sampleId' in df.columns else '?'} samples from {profile_id}")
    return df
