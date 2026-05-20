#!/usr/bin/env python3
"""SERP-overlap keyword clustering engine for Yandex SEO.

Clusters keywords based on actual SERP overlap — if two keywords produce similar
top-10 results in Yandex, they belong together. This is NOT text-similarity based.

Thresholds:
  7+/10 overlap  -> MERGE (same page should target both)
  4-6/10 overlap -> CLUSTER (same topic cluster, separate pages, interlink)
  2-3/10 overlap -> CROSSLINK (different clusters, add cross-references)
  0-1/10 overlap -> SEPARATE (unrelated)

Usage:
  python serp_cluster.py --input keywords.json --output cluster_plan.json
  python serp_cluster.py --input keywords.json --site example.com
  echo '{"keywords": ["kw1", "kw2"]}' | python serp_cluster.py
"""

import argparse
import hashlib
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

# Allow importing config from same directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import Config

try:
    import requests
except ImportError:
    requests = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# SERP fetching (Yandex Search API or cache)
# ---------------------------------------------------------------------------

CACHE_SUBDIR = "serp"


def _cache_path(config: Config, keyword: str) -> Path:
    """Return the filesystem cache path for a given keyword's SERP."""
    h = hashlib.sha256(keyword.encode("utf-8")).hexdigest()[:16]
    cache_dir = config.ensure_cache_dir() / CACHE_SUBDIR
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / f"{h}.json"


def _load_cached_serp(config: Config, keyword: str) -> Optional[List[str]]:
    """Load cached SERP URLs if available and fresh (< 24h)."""
    p = _cache_path(config, keyword)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        cached_at = data.get("cached_at", 0)
        if time.time() - cached_at > 86400:
            return None  # stale
        return data.get("urls", [])
    except (json.JSONDecodeError, OSError):
        return None


def _save_cached_serp(config: Config, keyword: str, urls: List[str]) -> None:
    """Persist SERP URLs to disk cache."""
    p = _cache_path(config, keyword)
    data = {"keyword": keyword, "urls": urls, "cached_at": time.time()}
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalize_url(url: str) -> str:
    """Normalize a URL for overlap comparison (strip scheme, www, trailing slash)."""
    parsed = urlparse(url)
    host = parsed.netloc.lower().lstrip("www.")
    path = parsed.path.rstrip("/") or "/"
    return f"{host}{path}"


def fetch_serp(config: Config, keyword: str, limit: int = 10) -> List[str]:
    """Fetch top-N SERP URLs for *keyword* from Yandex Search API.

    Uses disk cache to avoid redundant API calls. Returns normalized URLs.
    """
    cached = _load_cached_serp(config, keyword)
    if cached is not None:
        return cached[:limit]

    if requests is None:
        raise RuntimeError(
            "The 'requests' library is required for live SERP fetching. "
            "Install it: pip install requests"
        )

    config.validate()
    region = config.get_region_preset()

    # Yandex XML Search API v2 endpoint
    url = "https://yandex.com/search/xml"
    params = {
        "folderid": config.folder_id,
        "apikey": config.api_key,
        "query": keyword,
        "lr": region["geo_id"],
        "l10n": region["localization"],
        "sortby": "rlv",
        "filter": "moderate",
        "maxpassages": 0,
        "groupby": f"attr=d.mode=deep.groups-on-page={limit}.docs-in-group=1",
    }

    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()

    # Parse XML response — extract URLs from <url> tags within <group>
    # Simple parsing without lxml dependency
    urls: List[str] = []
    content = resp.text
    pos = 0
    while len(urls) < limit:
        start = content.find("<url>", pos)
        if start == -1:
            break
        end = content.find("</url>", start)
        if end == -1:
            break
        raw_url = content[start + 5 : end].strip()
        urls.append(_normalize_url(raw_url))
        pos = end + 6

    _save_cached_serp(config, keyword, urls)
    return urls[:limit]


def fetch_serps_batch(
    config: Config, keywords: List[str], limit: int = 10
) -> Dict[str, List[str]]:
    """Fetch SERPs for a batch of keywords, respecting rate limits."""
    result: Dict[str, List[str]] = {}
    for kw in keywords:
        result[kw] = fetch_serp(config, kw, limit=limit)
        # Be polite — small delay between live API calls
        cached = _load_cached_serp(config, kw)
        if cached is None:
            time.sleep(0.5)
    return result


# ---------------------------------------------------------------------------
# Overlap matrix computation
# ---------------------------------------------------------------------------

def compute_overlap(urls_a: List[str], urls_b: List[str]) -> int:
    """Count how many normalized URLs appear in both SERP lists."""
    set_a = set(urls_a)
    set_b = set(urls_b)
    return len(set_a & set_b)


def build_overlap_matrix(
    serps: Dict[str, List[str]],
) -> Dict[str, Dict[str, int]]:
    """Build a pairwise overlap matrix for all keywords.

    Returns {kw_a: {kw_b: overlap_count, ...}, ...} (symmetric).
    """
    keywords = list(serps.keys())
    matrix: Dict[str, Dict[str, int]] = {kw: {} for kw in keywords}
    for i, kw_a in enumerate(keywords):
        for j in range(i + 1, len(keywords)):
            kw_b = keywords[j]
            overlap = compute_overlap(serps[kw_a], serps[kw_b])
            matrix[kw_a][kw_b] = overlap
            matrix[kw_b][kw_a] = overlap
    return matrix


# ---------------------------------------------------------------------------
# Clustering (connected-components at threshold)
# ---------------------------------------------------------------------------

MERGE_THRESHOLD = 7       # same page
CLUSTER_THRESHOLD = 4     # same topic cluster
CROSSLINK_THRESHOLD = 2   # different clusters, cross-reference


def classify_overlap(overlap: int) -> str:
    """Classify the relationship between two keywords by their SERP overlap."""
    if overlap >= MERGE_THRESHOLD:
        return "MERGE"
    elif overlap >= CLUSTER_THRESHOLD:
        return "CLUSTER"
    elif overlap >= CROSSLINK_THRESHOLD:
        return "CROSSLINK"
    return "SEPARATE"


def _find_connected_components(
    keywords: List[str],
    matrix: Dict[str, Dict[str, int]],
    threshold: int,
) -> List[Set[str]]:
    """Find connected components where edges have overlap >= threshold.

    Uses iterative BFS to avoid recursion limits on large keyword sets.
    """
    visited: Set[str] = set()
    components: List[Set[str]] = []

    for kw in keywords:
        if kw in visited:
            continue
        # BFS
        component: Set[str] = set()
        queue = [kw]
        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            component.add(current)
            for neighbor in keywords:
                if neighbor not in visited:
                    overlap = matrix.get(current, {}).get(neighbor, 0)
                    if overlap >= threshold:
                        queue.append(neighbor)
        components.append(component)

    return components


def _pick_pillar(cluster_keywords: Set[str], matrix: Dict[str, Dict[str, int]]) -> str:
    """Choose the pillar keyword — the one with highest average overlap to others.

    This heuristic selects the keyword with the broadest search-intent footprint:
    it shares the most SERP results with its siblings.
    """
    if len(cluster_keywords) == 1:
        return next(iter(cluster_keywords))

    best_kw = ""
    best_score = -1.0
    kw_list = sorted(cluster_keywords)

    for kw in kw_list:
        total = sum(matrix.get(kw, {}).get(other, 0) for other in kw_list if other != kw)
        avg = total / (len(kw_list) - 1) if len(kw_list) > 1 else 0
        # Tiebreaker: shorter keyword = more generic = better pillar
        score = avg * 1000 - len(kw)
        if score > best_score:
            best_score = score
            best_kw = kw

    return best_kw


def _volume_hint(keyword: str, pillar: str, overlap_with_pillar: int) -> str:
    """Rough search volume hint based on keyword length heuristic.

    Shorter keywords tend to have higher volume. This is a coarse proxy
    when actual volume data is unavailable.
    """
    word_count = len(keyword.split())
    if word_count <= 2:
        return "high"
    elif word_count <= 4:
        return "medium"
    return "low"


def cluster_keywords(
    serps: Dict[str, List[str]],
    matrix: Dict[str, Dict[str, int]],
) -> List[Dict[str, Any]]:
    """Cluster keywords using connected-components at CLUSTER_THRESHOLD.

    Returns a list of cluster dicts ready for JSON output.
    """
    keywords = list(serps.keys())
    components = _find_connected_components(keywords, matrix, CLUSTER_THRESHOLD)

    clusters: List[Dict[str, Any]] = []
    for idx, component in enumerate(sorted(components, key=lambda c: -len(c)), start=1):
        pillar = _pick_pillar(component, matrix)

        # Build keyword entries
        kw_entries: List[Dict[str, Any]] = []
        for kw in sorted(component):
            overlap_with_pillar = matrix.get(kw, {}).get(pillar, 0) if kw != pillar else 10
            role = "pillar" if kw == pillar else "spoke"
            entry: Dict[str, Any] = {
                "keyword": kw,
                "role": role,
                "search_volume_hint": _volume_hint(kw, pillar, overlap_with_pillar),
            }
            if role == "spoke":
                entry["overlap_with_pillar"] = overlap_with_pillar
            kw_entries.append(entry)

        # Sort: pillar first, then by overlap descending
        kw_entries.sort(key=lambda e: (0 if e["role"] == "pillar" else 1, -e.get("overlap_with_pillar", 10)))

        # Internal linking plan
        internal_links: List[Dict[str, str]] = []
        for entry in kw_entries:
            if entry["role"] == "spoke":
                internal_links.append({
                    "from": pillar,
                    "to": entry["keyword"],
                    "type": "hub_to_spoke",
                })
                internal_links.append({
                    "from": entry["keyword"],
                    "to": pillar,
                    "type": "spoke_to_hub",
                })

        # Merge candidates within this cluster (overlap 7+)
        merge_candidates: List[Dict[str, Any]] = []
        seen_pairs: Set[Tuple[str, str]] = set()
        kw_list = sorted(component)
        for i, kw_a in enumerate(kw_list):
            for j in range(i + 1, len(kw_list)):
                kw_b = kw_list[j]
                pair = (kw_a, kw_b)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                overlap = matrix.get(kw_a, {}).get(kw_b, 0)
                if overlap >= MERGE_THRESHOLD:
                    merge_candidates.append({
                        "keywords": [kw_a, kw_b],
                        "overlap": overlap,
                        "action": "target_on_single_page",
                    })

        # Cluster name: use pillar keyword, capitalized
        name = pillar.capitalize() if pillar else f"Cluster {idx}"

        clusters.append({
            "id": idx,
            "name": name,
            "pillar_keyword": pillar,
            "keywords": kw_entries,
            "internal_links": internal_links,
            "merge_candidates": merge_candidates,
        })

    return clusters


# ---------------------------------------------------------------------------
# Cross-cluster linking (CROSSLINK zone: overlap 2-3)
# ---------------------------------------------------------------------------

def find_crosslinks(
    clusters: List[Dict[str, Any]],
    matrix: Dict[str, Dict[str, int]],
) -> List[Dict[str, Any]]:
    """Find cross-cluster linking opportunities (CROSSLINK zone: overlap 2-3).

    Returns a list of suggested cross-references between clusters.
    """
    # Map keyword -> cluster id
    kw_to_cluster: Dict[str, int] = {}
    for cl in clusters:
        for entry in cl["keywords"]:
            kw_to_cluster[entry["keyword"]] = cl["id"]

    crosslinks: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, str]] = set()

    for kw_a, neighbors in matrix.items():
        for kw_b, overlap in neighbors.items():
            if overlap < CROSSLINK_THRESHOLD or overlap >= CLUSTER_THRESHOLD:
                continue
            pair = tuple(sorted([kw_a, kw_b]))
            if pair in seen:
                continue
            seen.add(pair)
            cl_a = kw_to_cluster.get(kw_a)
            cl_b = kw_to_cluster.get(kw_b)
            if cl_a is not None and cl_b is not None and cl_a != cl_b:
                crosslinks.append({
                    "from_cluster": cl_a,
                    "to_cluster": cl_b,
                    "from_keyword": kw_a,
                    "to_keyword": kw_b,
                    "overlap": overlap,
                    "action": "add_cross_reference",
                })

    return crosslinks


# ---------------------------------------------------------------------------
# Cannibalization detection
# ---------------------------------------------------------------------------

def detect_cannibalization(
    serps: Dict[str, List[str]],
    matrix: Dict[str, Dict[str, int]],
    site: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Detect keyword cannibalization risks.

    Two detection modes:
    1. If *site* is provided: check how many pages from the site appear in each
       keyword's SERP (true cannibalization — multiple own pages competing).
    2. Always: check for high-overlap keyword pairs that risk cannibalization
       if targeted on separate pages.
    """
    warnings: List[Dict[str, Any]] = []
    seen_pairs: Set[Tuple[str, str]] = set()

    # Mode 1: site-specific cannibalization
    if site:
        site_norm = site.lower().lstrip("www.")
        for kw, urls in serps.items():
            top10 = urls[:10]
            top20 = urls[:20]
            own_top10 = [u for u in top10 if site_norm in u]
            own_top20 = [u for u in top20 if site_norm in u]
            count_10 = len(own_top10)
            count_20 = len(own_top20)

            if count_10 >= 3:
                severity = "CRITICAL"
            elif count_10 >= 2:
                severity = "HIGH"
            elif count_20 >= 2:
                severity = "MEDIUM"
            else:
                continue

            warnings.append({
                "keyword": kw,
                "severity": severity,
                "competing_pages": own_top20,
                "recommendation": (
                    f"Multiple pages from {site} compete for '{kw}'. "
                    "Consolidate content into the strongest page and redirect others."
                ),
            })

    # Mode 2: high-overlap pair detection (potential cannibalization)
    keywords = list(serps.keys())
    for i, kw_a in enumerate(keywords):
        for j in range(i + 1, len(keywords)):
            kw_b = keywords[j]
            pair = (kw_a, kw_b)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            overlap = matrix.get(kw_a, {}).get(kw_b, 0)
            if overlap >= MERGE_THRESHOLD:
                risk = "high" if overlap >= 8 else "medium"
                warnings.append({
                    "keywords": [kw_a, kw_b],
                    "overlap": overlap,
                    "risk": risk,
                    "recommendation": (
                        f"Keywords '{kw_a}' and '{kw_b}' have {overlap}/10 SERP overlap. "
                        "Target on a single page to avoid self-competition."
                    ),
                })

    return warnings


# ---------------------------------------------------------------------------
# Full pipeline
# ---------------------------------------------------------------------------

def run_clustering_pipeline(
    keywords: List[str],
    config: Optional[Config] = None,
    serps: Optional[Dict[str, List[str]]] = None,
    site: Optional[str] = None,
) -> Dict[str, Any]:
    """Run the full clustering pipeline end-to-end.

    Parameters
    ----------
    keywords : list of str
        Keywords to cluster.
    config : Config, optional
        Configuration (for SERP fetching). Not needed if *serps* provided.
    serps : dict, optional
        Pre-fetched SERP data {keyword: [url, ...]}. Overrides live fetching.
    site : str, optional
        Domain to check for cannibalization.

    Returns
    -------
    dict
        Full clustering result with clusters, warnings, matrix, stats.
    """
    if not keywords:
        return {
            "clusters": [],
            "crosslinks": [],
            "cannibalization_warnings": [],
            "overlap_matrix": {},
            "stats": {
                "total_keywords": 0,
                "clusters": 0,
                "merge_candidates": 0,
                "cannibal_risks": 0,
            },
        }

    # Deduplicate while preserving order
    seen: Set[str] = set()
    unique_kws: List[str] = []
    for kw in keywords:
        normalized = kw.strip().lower()
        if normalized and normalized not in seen:
            seen.add(normalized)
            unique_kws.append(normalized)

    # 1. Fetch SERPs
    if serps is None:
        if config is None:
            config = Config.load()
        serps = fetch_serps_batch(config, unique_kws)
    else:
        # Ensure we only use keywords that have SERP data
        unique_kws = [kw for kw in unique_kws if kw in serps]

    # 2. Build overlap matrix
    matrix = build_overlap_matrix(serps)

    # 3. Cluster
    clusters = cluster_keywords(serps, matrix)

    # 4. Cross-cluster links
    crosslinks = find_crosslinks(clusters, matrix)

    # 5. Cannibalization detection
    cannibal_warnings = detect_cannibalization(serps, matrix, site=site)

    # 6. Stats
    total_merges = sum(len(c["merge_candidates"]) for c in clusters)

    # Serialize overlap matrix (only non-zero entries)
    matrix_out: Dict[str, Dict[str, int]] = {}
    for kw_a, neighbors in matrix.items():
        non_zero = {kw_b: ov for kw_b, ov in neighbors.items() if ov > 0}
        if non_zero:
            matrix_out[kw_a] = non_zero

    return {
        "clusters": clusters,
        "crosslinks": crosslinks,
        "cannibalization_warnings": cannibal_warnings,
        "overlap_matrix": matrix_out,
        "stats": {
            "total_keywords": len(unique_kws),
            "clusters": len(clusters),
            "merge_candidates": total_merges,
            "cannibal_risks": len(cannibal_warnings),
        },
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="SERP-overlap keyword clustering for Yandex SEO"
    )
    parser.add_argument(
        "--input", "-i",
        type=str,
        default=None,
        help='JSON file with {"keywords": [...]} (reads stdin if omitted)',
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        default=None,
        help="Output JSON file (prints to stdout if omitted)",
    )
    parser.add_argument(
        "--site", "-s",
        type=str,
        default=None,
        help="Domain to check for cannibalization (e.g. example.com)",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        default=True,
        help="Pretty-print JSON output (default: true)",
    )

    args = parser.parse_args()

    # Read input
    if args.input:
        with open(args.input, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        raw = sys.stdin.read()
        data = json.loads(raw)

    keywords = data.get("keywords", [])
    if not keywords:
        print('Error: no keywords found. Expected {"keywords": [...]}', file=sys.stderr)
        sys.exit(1)

    config = Config.load()
    try:
        config.validate()
    except ValueError as e:
        print(json.dumps({"error": "config", "message": str(e)}, ensure_ascii=False, indent=2))
        sys.exit(1)

    result = run_clustering_pipeline(keywords, config=config, site=args.site)

    # Output
    output_str = json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output_str)
        print(f"Wrote clustering result to {args.output}", file=sys.stderr)
    else:
        print(output_str)


if __name__ == "__main__":
    main()
