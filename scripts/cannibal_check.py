#!/usr/bin/env python3
"""Standalone cannibalization detector for Yandex SEO.

Checks whether multiple pages from the same domain compete for the same keywords
in Yandex search results.

Severity levels:
  CRITICAL : 3+ own pages in top-10 for same keyword
  HIGH     : 2 own pages in top-10
  MEDIUM   : 2 own pages in top-20
  LOW      : pages targeting very similar keywords (SERP overlap 7+)

Usage:
  python cannibal_check.py --domain example.com --input keywords.json
  python cannibal_check.py --domain example.com --keywords "купить диван" "диван цена"
  echo '{"keywords":["kw1","kw2"]}' | python cannibal_check.py --domain example.com
"""

import argparse
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import Config
from serp_cluster import (
    _normalize_url,
    build_overlap_matrix,
    compute_overlap,
    fetch_serp,
)

try:
    import requests
except ImportError:
    requests = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Site-specific SERP fetch (extended to top-20)
# ---------------------------------------------------------------------------

def fetch_site_serp(
    config: Config,
    keyword: str,
    domain: str,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    """Fetch SERP for a keyword with positional info.

    Returns a list of {url, position, is_own} dicts.
    """
    # Fetch top-20 for broader cannibalization detection
    urls = fetch_serp(config, keyword, limit=limit)
    domain_norm = domain.lower().lstrip("www.")

    results: List[Dict[str, Any]] = []
    for pos, url in enumerate(urls, start=1):
        is_own = domain_norm in url
        results.append({
            "url": url,
            "position": pos,
            "is_own": is_own,
        })
    return results


def fetch_site_query_serp(
    config: Config,
    keyword: str,
    domain: str,
) -> List[Dict[str, Any]]:
    """Fetch SERP for 'site:domain keyword' to find all indexed pages.

    Falls back to filtering normal SERP if site: query fails.
    """
    site_query = f"site:{domain} {keyword}"
    try:
        urls = fetch_serp(config, site_query, limit=10)
    except Exception:
        # Fallback: filter normal SERP
        urls = []

    if not urls:
        # Use normal SERP, filter to domain
        all_urls = fetch_serp(config, keyword, limit=20)
        domain_norm = domain.lower().lstrip("www.")
        urls = [u for u in all_urls if domain_norm in u]

    results: List[Dict[str, Any]] = []
    for pos, url in enumerate(urls, start=1):
        results.append({"url": url, "position": pos})
    return results


# ---------------------------------------------------------------------------
# Cannibalization analysis
# ---------------------------------------------------------------------------

def _classify_severity(own_in_top10: int, own_in_top20: int) -> Optional[str]:
    """Classify cannibalization severity based on own-page counts."""
    if own_in_top10 >= 3:
        return "CRITICAL"
    elif own_in_top10 >= 2:
        return "HIGH"
    elif own_in_top20 >= 2:
        return "MEDIUM"
    return None


def check_cannibalization(
    config: Config,
    domain: str,
    keywords: List[str],
    serps: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    """Run full cannibalization check for a domain against a keyword list.

    Parameters
    ----------
    config : Config
        Yandex API configuration.
    domain : str
        The domain to check (e.g. "example.com").
    keywords : list of str
        Keywords to check.
    serps : dict, optional
        Pre-fetched SERP data. If None, fetches live.

    Returns
    -------
    dict
        Cannibalization report.
    """
    domain_norm = domain.lower().lstrip("www.")
    issues: List[Dict[str, Any]] = []
    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}

    # Phase 1: Direct cannibalization — multiple own pages per keyword
    for kw in keywords:
        if serps and kw in serps:
            all_urls = serps[kw]
        else:
            all_urls = fetch_serp(config, kw, limit=20)
            time.sleep(0.3)

        # Split into top-10 and top-20
        top10 = all_urls[:10]
        top20 = all_urls[:20]

        own_top10 = [
            {"url": u, "position": i + 1}
            for i, u in enumerate(top10)
            if domain_norm in u
        ]
        own_top20 = [
            {"url": u, "position": i + 1}
            for i, u in enumerate(top20)
            if domain_norm in u
        ]

        severity = _classify_severity(len(own_top10), len(own_top20))
        if severity:
            # Build recommendation
            if severity == "CRITICAL":
                rec = (
                    f"URGENT: {len(own_top10)} pages compete for '{kw}' in top-10. "
                    "Consolidate into the highest-ranking page. 301-redirect others."
                )
            elif severity == "HIGH":
                strongest = own_top10[0]["url"] if own_top10 else own_top20[0]["url"]
                weakest = own_top10[-1]["url"] if len(own_top10) > 1 else own_top20[-1]["url"]
                rec = (
                    f"Merge content to {strongest}, redirect {weakest}."
                )
            else:
                rec = (
                    f"Monitor: 2 pages found in top-20 for '{kw}'. "
                    "Consider canonicalization if they grow closer."
                )

            issues.append({
                "keyword": kw,
                "severity": severity,
                "competing_pages": own_top20,
                "recommendation": rec,
            })
            counts[severity] += 1

    # Phase 2: Cross-keyword cannibalization via SERP overlap
    # If the same domain page ranks for multiple keywords with overlap 7+,
    # those keywords should be merged onto one page.
    if serps is None:
        # Build serps dict from what we already fetched
        fetched_serps: Dict[str, List[str]] = {}
        for kw in keywords:
            fetched_serps[kw] = fetch_serp(config, kw, limit=10)
    else:
        fetched_serps = {kw: serps[kw][:10] for kw in keywords if kw in serps}

    matrix = build_overlap_matrix(fetched_serps)

    seen_pairs: set = set()
    for i, kw_a in enumerate(keywords):
        for j in range(i + 1, len(keywords)):
            kw_b = keywords[j]
            pair = tuple(sorted([kw_a, kw_b]))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            overlap = matrix.get(kw_a, {}).get(kw_b, 0)
            if overlap >= 7:
                # Check if domain has separate pages for these keywords
                urls_a = set(u for u in fetched_serps.get(kw_a, []) if domain_norm in u)
                urls_b = set(u for u in fetched_serps.get(kw_b, []) if domain_norm in u)
                if urls_a and urls_b and urls_a != urls_b:
                    # Different pages targeting overlapping keywords
                    issues.append({
                        "keyword": f"{kw_a} / {kw_b}",
                        "severity": "LOW",
                        "competing_pages": [
                            {"url": u, "position": 0} for u in urls_a | urls_b
                        ],
                        "recommendation": (
                            f"'{kw_a}' and '{kw_b}' have {overlap}/10 SERP overlap "
                            f"but are targeted by different pages. Consider merging."
                        ),
                    })
                    counts["LOW"] += 1

    # Sort by severity
    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    issues.sort(key=lambda x: severity_order.get(x["severity"], 99))

    return {
        "domain": domain,
        "cannibalization_issues": issues,
        "total_issues": len(issues),
        "critical": counts["CRITICAL"],
        "high": counts["HIGH"],
        "medium": counts["MEDIUM"],
        "low": counts["LOW"],
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Yandex SEO cannibalization checker"
    )
    parser.add_argument(
        "--domain", "-d",
        type=str,
        required=True,
        help="Domain to check (e.g. example.com)",
    )
    parser.add_argument(
        "--input", "-i",
        type=str,
        default=None,
        help='JSON file with {"keywords": [...]}',
    )
    parser.add_argument(
        "--keywords", "-k",
        nargs="+",
        type=str,
        default=None,
        help="Keywords to check (space-separated)",
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        default=None,
        help="Output JSON file (prints to stdout if omitted)",
    )

    args = parser.parse_args()

    # Gather keywords
    keywords: List[str] = []
    if args.keywords:
        keywords = args.keywords
    elif args.input:
        with open(args.input, "r", encoding="utf-8") as f:
            data = json.load(f)
        keywords = data.get("keywords", [])
    else:
        raw = sys.stdin.read().strip()
        if raw:
            data = json.loads(raw)
            keywords = data.get("keywords", [])

    if not keywords:
        print("Error: no keywords provided.", file=sys.stderr)
        sys.exit(1)

    config = Config.load()
    try:
        config.validate()
    except ValueError as e:
        print(json.dumps({
            "error": "config",
            "message": str(e),
        }, ensure_ascii=False, indent=2))
        sys.exit(1)

    result = check_cannibalization(config, args.domain, keywords)

    output_str = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output_str)
        print(f"Wrote cannibalization report to {args.output}", file=sys.stderr)
    else:
        print(output_str)


if __name__ == "__main__":
    main()
