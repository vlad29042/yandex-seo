#!/usr/bin/env python3
"""SERP parser and analysis tool for Yandex search results.

Features:
  - Extract top-N results with titles, URLs, domains, snippets, positions
  - Detect SERP features (ads, snippets, images, video, maps, knowledge panel)
  - Calculate domain frequency across results
  - Compare two SERPs for overlap analysis

Usage:
  python serp_parser.py analyze results.json
  python serp_parser.py domains results.json
  python serp_parser.py compare keyword1_results.json keyword2_results.json
  python serp_parser.py features results.json
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# SERP Feature Detection Patterns
# ---------------------------------------------------------------------------

# Known ad indicators in Yandex SERP
AD_DOMAINS = {
    "yabs.yandex.ru",
    "an.yandex.ru",
    "direct.yandex.ru",
}

# Domain patterns for SERP features
FEATURE_PATTERNS = {
    "images": [
        re.compile(r"yandex\.\w+/images", re.IGNORECASE),
        re.compile(r"images\.yandex\.", re.IGNORECASE),
    ],
    "video": [
        re.compile(r"yandex\.\w+/video", re.IGNORECASE),
        re.compile(r"youtube\.com", re.IGNORECASE),
        re.compile(r"rutube\.ru", re.IGNORECASE),
        re.compile(r"vk\.com/video", re.IGNORECASE),
    ],
    "maps": [
        re.compile(r"yandex\.\w+/maps", re.IGNORECASE),
        re.compile(r"maps\.yandex\.", re.IGNORECASE),
        re.compile(r"2gis\.", re.IGNORECASE),
    ],
    "knowledge_panel": [
        re.compile(r"wikipedia\.org", re.IGNORECASE),
        re.compile(r"wikidata\.org", re.IGNORECASE),
        re.compile(r"yandex\.\w+/encyclopedia", re.IGNORECASE),
    ],
    "news": [
        re.compile(r"yandex\.\w+/news", re.IGNORECASE),
        re.compile(r"dzen\.ru", re.IGNORECASE),
        re.compile(r"ria\.ru", re.IGNORECASE),
        re.compile(r"tass\.ru", re.IGNORECASE),
    ],
    "shopping": [
        re.compile(r"market\.yandex\.", re.IGNORECASE),
        re.compile(r"ozon\.ru", re.IGNORECASE),
        re.compile(r"wildberries\.ru", re.IGNORECASE),
    ],
}

# Snippet indicators (featured snippet / answer box)
SNIPPET_INDICATORS = [
    "passages",
    "headline",
]


# ---------------------------------------------------------------------------
# Core Functions
# ---------------------------------------------------------------------------

def load_serp(path: str) -> Dict[str, Any]:
    """Load a SERP results JSON file.

    Expected format:
    {
        "query": "...",
        "region": "...",
        "results": [{"position", "url", "title", "snippet", "domain"}, ...],
        "total_results": int,
        "search_time_ms": int
    }
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"SERP file not found: {path}")

    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)

    if "results" not in data:
        raise ValueError(f"Invalid SERP file: missing 'results' key in {path}")

    return data


def extract_results(
    serp: Dict[str, Any],
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Extract top-N results from a SERP dict."""
    results = serp.get("results", [])
    if limit:
        results = results[:limit]
    return results


def extract_domains(serp: Dict[str, Any]) -> List[str]:
    """Extract unique domains from SERP results, in order of appearance."""
    seen = set()
    domains = []
    for r in serp.get("results", []):
        d = r.get("domain", "")
        if not d and r.get("url"):
            try:
                d = urlparse(r["url"]).netloc
            except Exception:
                d = ""
        if d and d not in seen:
            seen.add(d)
            domains.append(d)
    return domains


def domain_frequency(serp: Dict[str, Any]) -> Dict[str, int]:
    """Calculate how many times each domain appears in results.

    Returns dict sorted by frequency (descending).
    """
    counter: Counter = Counter()
    for r in serp.get("results", []):
        d = r.get("domain", "")
        if not d and r.get("url"):
            try:
                d = urlparse(r["url"]).netloc
            except Exception:
                continue
        if d:
            counter[d] += 1
    return dict(counter.most_common())


def detect_features(serp: Dict[str, Any]) -> Dict[str, Any]:
    """Detect SERP features present in the results.

    Returns:
    {
        "has_ads": bool,
        "has_featured_snippet": bool,
        "features": {
            "images": bool,
            "video": bool,
            "maps": bool,
            "knowledge_panel": bool,
            "news": bool,
            "shopping": bool,
        },
        "feature_urls": {
            "images": ["url1", ...],
            ...
        }
    }
    """
    results = serp.get("results", [])
    has_ads = False
    has_featured_snippet = False
    features: Dict[str, bool] = {k: False for k in FEATURE_PATTERNS}
    feature_urls: Dict[str, List[str]] = {k: [] for k in FEATURE_PATTERNS}

    for r in results:
        url = r.get("url", "")
        domain = r.get("domain", "")
        snippet = r.get("snippet", "")

        # Check for ads
        if domain in AD_DOMAINS:
            has_ads = True

        # Check for featured snippet (result at position 0 or with special markup)
        pos = r.get("position", 0)
        if pos == 1 and snippet and len(snippet) > 200:
            has_featured_snippet = True

        # Check feature patterns
        for feature_name, patterns in FEATURE_PATTERNS.items():
            for pat in patterns:
                if pat.search(url) or pat.search(domain):
                    features[feature_name] = True
                    if url not in feature_urls[feature_name]:
                        feature_urls[feature_name].append(url)
                    break

    # Clean up empty feature_urls
    feature_urls = {k: v for k, v in feature_urls.items() if v}

    return {
        "has_ads": has_ads,
        "has_featured_snippet": has_featured_snippet,
        "features": features,
        "feature_urls": feature_urls,
    }


# ---------------------------------------------------------------------------
# SERP Comparison / Overlap
# ---------------------------------------------------------------------------

def compare_serps(
    serp1: Dict[str, Any],
    serp2: Dict[str, Any],
    top_n: int = 10,
) -> Dict[str, Any]:
    """Compare two SERPs for URL and domain overlap.

    Args:
        serp1: First SERP results dict
        serp2: Second SERP results dict
        top_n: Number of top results to compare (default 10)

    Returns:
    {
        "keyword1": str,
        "keyword2": str,
        "url_overlap": int (0-10),
        "domain_overlap": int (0-10),
        "overlap_urls": [str, ...],
        "overlap_domains": [str, ...],
        "unique_to_keyword1": [str, ...],
        "unique_to_keyword2": [str, ...],
        "recommendation": str  ("merge"|"cluster"|"crosslink"|"separate")
    }
    """
    results1 = serp1.get("results", [])[:top_n]
    results2 = serp2.get("results", [])[:top_n]

    urls1 = set()
    urls2 = set()
    domains1 = set()
    domains2 = set()

    for r in results1:
        url = _normalize_url(r.get("url", ""))
        if url:
            urls1.add(url)
        d = r.get("domain", "")
        if not d and r.get("url"):
            try:
                d = urlparse(r["url"]).netloc
            except Exception:
                d = ""
        if d:
            domains1.add(_normalize_domain(d))

    for r in results2:
        url = _normalize_url(r.get("url", ""))
        if url:
            urls2.add(url)
        d = r.get("domain", "")
        if not d and r.get("url"):
            try:
                d = urlparse(r["url"]).netloc
            except Exception:
                d = ""
        if d:
            domains2.add(_normalize_domain(d))

    overlap_urls = sorted(urls1 & urls2)
    overlap_domains = sorted(domains1 & domains2)
    unique_to_1 = sorted(urls1 - urls2)
    unique_to_2 = sorted(urls2 - urls1)

    # Scale overlap to 0-10 based on top_n
    max_possible = min(len(urls1), len(urls2), top_n)
    if max_possible > 0:
        url_overlap_score = round(len(overlap_urls) / max_possible * 10)
        domain_overlap_score = round(
            len(overlap_domains) / min(len(domains1), len(domains2), top_n) * 10
            if min(len(domains1), len(domains2), top_n) > 0
            else 0
        )
    else:
        url_overlap_score = 0
        domain_overlap_score = 0

    # Clamp to 0-10
    url_overlap_score = max(0, min(10, url_overlap_score))
    domain_overlap_score = max(0, min(10, domain_overlap_score))

    recommendation = _overlap_recommendation(url_overlap_score)

    return {
        "keyword1": serp1.get("query", ""),
        "keyword2": serp2.get("query", ""),
        "url_overlap": url_overlap_score,
        "domain_overlap": domain_overlap_score,
        "overlap_urls": overlap_urls,
        "overlap_domains": overlap_domains,
        "unique_to_keyword1": unique_to_1,
        "unique_to_keyword2": unique_to_2,
        "recommendation": recommendation,
    }


def _normalize_url(url: str) -> str:
    """Normalize URL for comparison (remove trailing slash, fragment, lowercase)."""
    if not url:
        return ""
    url = url.lower().rstrip("/")
    # Remove fragment
    idx = url.find("#")
    if idx >= 0:
        url = url[:idx]
    # Remove common tracking params
    idx = url.find("?utm_")
    if idx >= 0:
        url = url[:idx]
    return url


def _normalize_domain(domain: str) -> str:
    """Normalize domain for comparison (lowercase, strip www.)."""
    d = domain.lower().strip()
    if d.startswith("www."):
        d = d[4:]
    return d


def _overlap_recommendation(url_overlap_score: int) -> str:
    """Determine recommendation based on URL overlap score.

    7+: merge (same search intent, combine into one page)
    4-6: cluster (related intent, create content cluster)
    2-3: crosslink (different but related, link between pages)
    0-1: separate (completely different intent)
    """
    if url_overlap_score >= 7:
        return "merge"
    elif url_overlap_score >= 4:
        return "cluster"
    elif url_overlap_score >= 2:
        return "crosslink"
    else:
        return "separate"


# ---------------------------------------------------------------------------
# Analysis Summary
# ---------------------------------------------------------------------------

def analyze_serp(serp: Dict[str, Any]) -> Dict[str, Any]:
    """Full analysis of a SERP: results, domains, features.

    Returns combined analysis dict.
    """
    results = extract_results(serp)
    domains = domain_frequency(serp)
    features = detect_features(serp)

    return {
        "query": serp.get("query", ""),
        "region": serp.get("region", ""),
        "result_count": len(results),
        "total_results": serp.get("total_results", 0),
        "search_time_ms": serp.get("search_time_ms", 0),
        "top_domains": domains,
        "features": features,
        "results": results,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="SERP parser and analysis tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python serp_parser.py analyze results.json\n"
            "  python serp_parser.py domains results.json\n"
            "  python serp_parser.py features results.json\n"
            "  python serp_parser.py compare kw1_results.json kw2_results.json\n"
        ),
    )

    subparsers = parser.add_subparsers(dest="command", help="Command")
    subparsers.required = True

    # Analyze
    analyze_p = subparsers.add_parser("analyze", help="Full SERP analysis")
    analyze_p.add_argument("file", help="SERP results JSON file")
    analyze_p.add_argument("--limit", type=int, default=None, help="Limit results")

    # Domains
    domains_p = subparsers.add_parser("domains", help="Domain frequency analysis")
    domains_p.add_argument("file", help="SERP results JSON file")

    # Features
    features_p = subparsers.add_parser("features", help="Detect SERP features")
    features_p.add_argument("file", help="SERP results JSON file")

    # Compare
    compare_p = subparsers.add_parser("compare", help="Compare two SERPs for overlap")
    compare_p.add_argument("file1", help="First SERP results JSON file")
    compare_p.add_argument("file2", help="Second SERP results JSON file")
    compare_p.add_argument("--top", type=int, default=10, help="Top N results to compare")

    args = parser.parse_args()

    try:
        if args.command == "analyze":
            serp = load_serp(args.file)
            result = analyze_serp(serp)

        elif args.command == "domains":
            serp = load_serp(args.file)
            result = {
                "query": serp.get("query", ""),
                "domains": domain_frequency(serp),
            }

        elif args.command == "features":
            serp = load_serp(args.file)
            result = {
                "query": serp.get("query", ""),
                "features": detect_features(serp),
            }

        elif args.command == "compare":
            serp1 = load_serp(args.file1)
            serp2 = load_serp(args.file2)
            result = compare_serps(serp1, serp2, top_n=args.top)

        else:
            parser.print_help()
            sys.exit(1)

        print(json.dumps(result, indent=2, ensure_ascii=False))

    except FileNotFoundError as exc:
        print(json.dumps({"error": "file_not_found", "message": str(exc)}), file=sys.stderr)
        sys.exit(1)
    except ValueError as exc:
        print(json.dumps({"error": "invalid_data", "message": str(exc)}), file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(json.dumps({"error": "unknown", "message": str(exc)}), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
