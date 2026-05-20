#!/usr/bin/env python3
"""Yandex Search API v2 client with Russian region support.

Supports two modes:
  - web_search: classic SERP results (XML API)
  - ai_search:  Yazeka generative answers (REST API)

Usage:
  python yandex_search.py web "ключевое слово" --region ru --limit 10
  python yandex_search.py ai "вопрос" --region ru
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlparse

# Allow importing config from same directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import Config, REGION_PRESETS

try:
    import requests
except ImportError:
    print(
        "ERROR: 'requests' library is required. Install: pip install requests",
        file=sys.stderr,
    )
    sys.exit(1)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

YANDEX_XML_API_URL = "https://yandex.{tld}/search/xml"
YANDEX_REST_API_URL = "https://searchapi.api.cloud.yandex.net/v2/web/searchAsync"

# TLD per search type
SEARCH_TYPE_TLD = {
    "SEARCH_TYPE_RU": "ru",
    "SEARCH_TYPE_TR": "com.tr",
    "SEARCH_TYPE_WORLD": "com",
}

WEB_TIMEOUT = 10  # seconds
AI_TIMEOUT = 200  # seconds
MAX_RETRIES = 3
INITIAL_BACKOFF = 1.0  # seconds

# Internal/private IP ranges for SSRF protection
_PRIVATE_PATTERNS = [
    re.compile(r"^127\."),
    re.compile(r"^10\."),
    re.compile(r"^172\.(1[6-9]|2\d|3[01])\."),
    re.compile(r"^192\.168\."),
    re.compile(r"^0\."),
    re.compile(r"^169\.254\."),
    re.compile(r"^::1$"),
    re.compile(r"^fc00:", re.IGNORECASE),
    re.compile(r"^fd", re.IGNORECASE),
    re.compile(r"^fe80:", re.IGNORECASE),
]


# ---------------------------------------------------------------------------
# SSRF Protection
# ---------------------------------------------------------------------------

def is_internal_url(url: str) -> bool:
    """Check if a URL points to an internal/private address."""
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname or ""
        if hostname in ("localhost", ""):
            return True
        for pat in _PRIVATE_PATTERNS:
            if pat.match(hostname):
                return True
    except Exception:
        return True
    return False


# ---------------------------------------------------------------------------
# Retry helper
# ---------------------------------------------------------------------------

def _retry_request(
    method: str,
    url: str,
    timeout: float,
    **kwargs,
) -> requests.Response:
    """Execute an HTTP request with exponential backoff retry.

    Retries on 429, 500, 502, 503, 504, and connection errors.
    Raises on 401/403 (auth) immediately.
    """
    backoff = INITIAL_BACKOFF
    last_exc: Optional[Exception] = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.request(method, url, timeout=timeout, **kwargs)

            if resp.status_code in (401, 403):
                raise AuthError(
                    f"Authentication failed (HTTP {resp.status_code}). "
                    "Check YANDEX_SEARCH_API_KEY and YANDEX_FOLDER_ID."
                )

            if resp.status_code == 429:
                if attempt < MAX_RETRIES:
                    retry_after = float(resp.headers.get("Retry-After", backoff))
                    time.sleep(retry_after)
                    backoff *= 2
                    continue
                raise RateLimitError("Rate limit exceeded after retries.")

            if resp.status_code >= 500:
                if attempt < MAX_RETRIES:
                    time.sleep(backoff)
                    backoff *= 2
                    continue
                resp.raise_for_status()

            return resp

        except (requests.ConnectionError, requests.Timeout) as exc:
            last_exc = exc
            if attempt < MAX_RETRIES:
                time.sleep(backoff)
                backoff *= 2
                continue
            raise NetworkError(f"Network error after {MAX_RETRIES} retries: {exc}") from exc

    # Should not reach here, but just in case
    raise NetworkError(f"Request failed after {MAX_RETRIES} retries: {last_exc}")


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------

class YandexSearchError(Exception):
    """Base exception for Yandex Search errors."""
    pass

class AuthError(YandexSearchError):
    pass

class RateLimitError(YandexSearchError):
    pass

class NetworkError(YandexSearchError):
    pass

class ParseError(YandexSearchError):
    pass


# ---------------------------------------------------------------------------
# XML SERP Parser
# ---------------------------------------------------------------------------

def parse_xml_response(xml_text: str) -> Dict[str, Any]:
    """Parse Yandex XML search response into structured dict.

    Returns dict with keys: results (list), total_results (int).
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ParseError(f"Failed to parse XML response: {exc}") from exc

    # Check for error response
    error_el = root.find(".//error")
    if error_el is not None:
        code = error_el.get("code", "unknown")
        msg = error_el.text or "Unknown error"
        raise YandexSearchError(f"Yandex API error [{code}]: {msg}")

    results: List[Dict[str, Any]] = []
    position = 0

    # Navigate to response/results/grouping/group
    response_el = root.find(".//response")
    if response_el is None:
        return {"results": [], "total_results": 0}

    # Total results count
    total_str = ""
    found_el = response_el.find(".//found[@priority='all']")
    if found_el is not None and found_el.text:
        total_str = found_el.text
    elif response_el.find(".//found") is not None:
        found_el = response_el.find(".//found")
        if found_el is not None and found_el.text:
            total_str = found_el.text

    try:
        total_results = int(total_str)
    except (ValueError, TypeError):
        total_results = 0

    grouping_el = response_el.find(".//grouping")
    if grouping_el is None:
        return {"results": results, "total_results": total_results}

    for group in grouping_el.findall("group"):
        doc = group.find("doc")
        if doc is None:
            continue

        position += 1

        url_el = doc.find("url")
        url = url_el.text.strip() if url_el is not None and url_el.text else ""

        title_el = doc.find("title")
        title = _extract_highlighted_text(title_el) if title_el is not None else ""

        # Snippet: can be in <passages><passage> or <headline>
        snippet = ""
        passages_el = doc.find("passages")
        if passages_el is not None:
            parts = []
            for passage in passages_el.findall("passage"):
                parts.append(_extract_highlighted_text(passage))
            snippet = " ".join(parts)
        if not snippet:
            headline_el = doc.find("headline")
            if headline_el is not None:
                snippet = _extract_highlighted_text(headline_el)

        domain = doc.find("domain")
        domain_text = domain.text.strip() if domain is not None and domain.text else ""
        if not domain_text and url:
            try:
                domain_text = urlparse(url).netloc
            except Exception:
                domain_text = ""

        results.append({
            "position": position,
            "url": url,
            "title": title,
            "snippet": snippet,
            "domain": domain_text,
        })

    return {"results": results, "total_results": total_results}


def _extract_highlighted_text(element: ET.Element) -> str:
    """Extract text from an element that may contain <hlword> highlights."""
    parts = []
    if element.text:
        parts.append(element.text)
    for child in element:
        if child.text:
            parts.append(child.text)
        if child.tail:
            parts.append(child.tail)
    return "".join(parts).strip()


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

def _cache_key(query: str, region: str, mode: str, limit: int) -> str:
    """Generate a stable cache filename."""
    raw = f"{mode}:{region}:{limit}:{query}"
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    safe_q = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ_-]", "_", query)[:40]
    return f"{mode}_{region}_{safe_q}_{h}.json"


def _load_cache(cache_dir: Optional[str], key: str) -> Optional[Dict]:
    if not cache_dir:
        return None
    p = Path(cache_dir) / key
    if p.exists():
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return None


def _save_cache(cache_dir: Optional[str], key: str, data: Dict) -> None:
    if not cache_dir:
        return
    p = Path(cache_dir)
    p.mkdir(parents=True, exist_ok=True)
    with open(p / key, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Web Search (XML API)
# ---------------------------------------------------------------------------

def web_search(
    query: str,
    region: str = "ru",
    limit: int = 10,
    config: Optional[Config] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Execute a web search via Yandex XML API.

    Returns:
        {
            "query": str,
            "region": str,
            "results": [{"position", "url", "title", "snippet", "domain"}, ...],
            "total_results": int,
            "search_time_ms": int,
        }
    """
    cfg = config or Config.load()
    cfg.validate()
    preset = cfg.get_region_preset(region)

    # Check cache
    cache_dir = cfg.cache_dir if use_cache else None
    ck = _cache_key(query, region, "web", limit)
    cached = _load_cache(cache_dir, ck)
    if cached is not None:
        return cached

    tld = SEARCH_TYPE_TLD.get(preset["search_type"], "com")
    base_url = YANDEX_XML_API_URL.format(tld=tld)

    params = {
        "folderid": cfg.folder_id,
        "apikey": cfg.api_key,
        "query": query,
        "l10n": preset["localization"].replace("LOCALIZATION_", "").lower(),
        "sortby": "rlv",
        "filter": "moderate",
        "maxpassages": 3,
        "groupby": f"attr=d.mode=deep.groups-on-page={limit}.docs-in-group=1",
        "page": 0,
    }

    # Add geo for Russian region
    if preset.get("geo_id"):
        params["lr"] = preset["geo_id"]

    t0 = time.monotonic()
    resp = _retry_request("GET", base_url, timeout=WEB_TIMEOUT, params=params)
    elapsed_ms = int((time.monotonic() - t0) * 1000)

    resp.raise_for_status()
    parsed = parse_xml_response(resp.text)

    result = {
        "query": query,
        "region": region,
        "results": parsed["results"][:limit],
        "total_results": parsed["total_results"],
        "search_time_ms": elapsed_ms,
    }

    _save_cache(cache_dir, ck, result)
    return result


# ---------------------------------------------------------------------------
# AI Search (REST API / Yazeka)
# ---------------------------------------------------------------------------

def ai_search(
    query: str,
    region: str = "ru",
    config: Optional[Config] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Execute an AI (Yazeka generative) search.

    Returns:
        {
            "query": str,
            "answer": str,
            "sources": [str, ...],
        }
    """
    cfg = config or Config.load()
    cfg.validate()
    preset = cfg.get_region_preset(region)

    # Check cache
    cache_dir = cfg.cache_dir if use_cache else None
    ck = _cache_key(query, region, "ai", 0)
    cached = _load_cache(cache_dir, ck)
    if cached is not None:
        return cached

    headers = {
        "Authorization": f"Api-Key {cfg.api_key}",
        "Content-Type": "application/json",
    }

    body = {
        "query": {
            "searchType": preset["search_type"],
            "queryText": query,
        },
        "searchOptions": {
            "searchType": preset["search_type"],
            "localization": preset["localization"],
            "maxDocuments": 10,
        },
        "generativeOptions": {
            "enableGenerative": True,
        },
        "folderId": cfg.folder_id,
    }

    if preset.get("geo_id"):
        body["searchOptions"]["regionId"] = preset["geo_id"]

    # Step 1: Submit async request
    resp = _retry_request(
        "POST",
        YANDEX_REST_API_URL,
        timeout=AI_TIMEOUT,
        headers=headers,
        json=body,
    )
    resp.raise_for_status()
    operation = resp.json()
    operation_id = operation.get("id")

    if not operation_id:
        # Some API versions return result directly
        return _parse_ai_response(query, operation)

    # Step 2: Poll for completion
    poll_url = f"https://operation.api.cloud.yandex.net/operations/{operation_id}"
    poll_headers = {"Authorization": f"Api-Key {cfg.api_key}"}

    deadline = time.monotonic() + AI_TIMEOUT
    backoff = 1.0
    while time.monotonic() < deadline:
        time.sleep(backoff)
        backoff = min(backoff * 1.5, 10.0)

        poll_resp = _retry_request(
            "GET", poll_url, timeout=30, headers=poll_headers
        )
        poll_resp.raise_for_status()
        op_data = poll_resp.json()

        if op_data.get("done"):
            if "error" in op_data:
                err = op_data["error"]
                raise YandexSearchError(
                    f"AI search error [{err.get('code')}]: {err.get('message')}"
                )
            result = _parse_ai_response(query, op_data.get("response", {}))
            _save_cache(cache_dir, ck, result)
            return result

    raise NetworkError("AI search timed out waiting for operation to complete.")


def _parse_ai_response(query: str, data: Dict) -> Dict[str, Any]:
    """Parse AI search response into standardized format."""
    answer = ""
    sources: List[str] = []

    # Try generative response
    gen = data.get("generativeResponse", {})
    if gen:
        answer = gen.get("text", "")
        for source in gen.get("sources", []):
            url = source.get("url", "")
            if url:
                sources.append(url)

    # If no generative response, try extracting from raw response
    if not answer:
        raw = data.get("rawData", data)
        if isinstance(raw, str):
            answer = raw
        elif isinstance(raw, dict):
            answer = raw.get("text", raw.get("answer", ""))

    # Extract sources from search results if not in generative
    if not sources:
        for doc in data.get("searchResults", {}).get("documents", []):
            url = doc.get("url", "")
            if url:
                sources.append(url)

    return {
        "query": query,
        "answer": answer,
        "sources": sources,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Yandex Search API client (web + AI modes)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            '  python yandex_search.py web "купить квартиру москва" --region ru --limit 10\n'
            '  python yandex_search.py ai "что такое машинное обучение" --region ru\n'
        ),
    )

    subparsers = parser.add_subparsers(dest="mode", help="Search mode")
    subparsers.required = True

    # Web search
    web_parser = subparsers.add_parser("web", help="Classic SERP results")
    web_parser.add_argument("query", help="Search query")
    web_parser.add_argument("--region", default=None, help="Region: ru, en, tr")
    web_parser.add_argument("--limit", type=int, default=None, help="Max results")
    web_parser.add_argument("--no-cache", action="store_true", help="Skip cache")

    # AI search
    ai_parser = subparsers.add_parser("ai", help="AI generative search (Yazeka)")
    ai_parser.add_argument("query", help="Search query")
    ai_parser.add_argument("--region", default=None, help="Region: ru, en, tr")
    ai_parser.add_argument("--no-cache", action="store_true", help="Skip cache")

    args = parser.parse_args()

    cfg = Config.load()
    region = args.region or cfg.default_region

    try:
        if args.mode == "web":
            limit = args.limit or cfg.default_limit
            result = web_search(
                query=args.query,
                region=region,
                limit=limit,
                config=cfg,
                use_cache=not args.no_cache,
            )
        elif args.mode == "ai":
            result = ai_search(
                query=args.query,
                region=region,
                config=cfg,
                use_cache=not args.no_cache,
            )
        else:
            parser.print_help()
            sys.exit(1)

        print(json.dumps(result, indent=2, ensure_ascii=False))

    except AuthError as exc:
        print(json.dumps({"error": "auth", "message": str(exc)}), file=sys.stderr)
        sys.exit(2)
    except RateLimitError as exc:
        print(json.dumps({"error": "rate_limit", "message": str(exc)}), file=sys.stderr)
        sys.exit(3)
    except NetworkError as exc:
        print(json.dumps({"error": "network", "message": str(exc)}), file=sys.stderr)
        sys.exit(4)
    except YandexSearchError as exc:
        print(json.dumps({"error": "api", "message": str(exc)}), file=sys.stderr)
        sys.exit(5)
    except Exception as exc:
        print(json.dumps({"error": "unknown", "message": str(exc)}), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
