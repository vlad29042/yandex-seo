"""Pytest configuration and shared fixtures for Yandex SEO test suite."""

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

import pytest

# Ensure scripts/ is importable
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


# ---------------------------------------------------------------------------
# Markers
# ---------------------------------------------------------------------------

def pytest_configure(config):
    config.addinivalue_line("markers", "e2e: End-to-end tests")
    config.addinivalue_line("markers", "integration: Tests requiring real API access")
    config.addinivalue_line("markers", "unit: Unit tests")


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

def _load_fixture_json(name: str) -> Dict[str, Any]:
    path = FIXTURES_DIR / name
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_fixture_text(name: str) -> str:
    path = FIXTURES_DIR / name
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# SERP fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def serp_sofa() -> Dict[str, Any]:
    """Mock SERP results for 'купить диван'."""
    return _load_fixture_json("serp_results_sofa.json")


@pytest.fixture
def serp_sofa_cheap() -> Dict[str, Any]:
    """Mock SERP results for 'купить диван недорого'."""
    return _load_fixture_json("serp_results_sofa_cheap.json")


@pytest.fixture
def serp_borsch() -> Dict[str, Any]:
    """Mock SERP results for 'рецепт борща'."""
    return _load_fixture_json("serp_results_borsch.json")


@pytest.fixture
def serp_sofa_moscow() -> Dict[str, Any]:
    """Mock SERP results for 'купить диван в москве'."""
    return _load_fixture_json("serp_results_sofa_moscow.json")


@pytest.fixture
def all_serp_urls(serp_sofa, serp_sofa_cheap, serp_borsch, serp_sofa_moscow) -> Dict[str, List[str]]:
    """Pre-extracted normalized URL lists for all mock SERPs, keyed by keyword."""
    from serp_cluster import _normalize_url

    def extract_urls(serp_data: Dict) -> List[str]:
        return [_normalize_url(r["url"]) for r in serp_data["results"]]

    return {
        "купить диван": extract_urls(serp_sofa),
        "купить диван недорого": extract_urls(serp_sofa_cheap),
        "рецепт борща": extract_urls(serp_borsch),
        "купить диван в москве": extract_urls(serp_sofa_moscow),
    }


# ---------------------------------------------------------------------------
# Article fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def good_article() -> str:
    """Well-written SEO article about sofas."""
    return _load_fixture_text("sample_article_good.md")


@pytest.fixture
def bad_article() -> str:
    """Poorly written article with SEO issues."""
    return _load_fixture_text("sample_article_bad.md")


@pytest.fixture
def sample_brief() -> Dict[str, Any]:
    """Content brief for 'купить диван'."""
    return _load_fixture_json("sample_brief.json")


# ---------------------------------------------------------------------------
# Temp directory
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_dir():
    """Provide a temporary directory that is cleaned up after test."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


# ---------------------------------------------------------------------------
# Mock Yandex Search API
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_yandex_search(all_serp_urls, serp_sofa, serp_sofa_cheap, serp_borsch, serp_sofa_moscow):
    """Mock yandex_search.web_search to return fixture data instead of calling API."""
    serp_map = {
        "купить диван": serp_sofa,
        "купить диван недорого": serp_sofa_cheap,
        "рецепт борща": serp_borsch,
        "купить диван в москве": serp_sofa_moscow,
    }

    def fake_web_search(query, region="ru", limit=10, config=None, use_cache=True):
        if query in serp_map:
            return serp_map[query]
        # Return empty SERP for unknown queries
        return {
            "query": query,
            "region": region,
            "results": [],
            "total_results": 0,
            "search_time_ms": 0,
        }

    with patch("yandex_search.web_search", side_effect=fake_web_search) as mock:
        yield mock


@pytest.fixture
def mock_serp_fetch(all_serp_urls):
    """Mock serp_cluster.fetch_serp to return fixture URL lists."""
    def fake_fetch(config, keyword, limit=10):
        return all_serp_urls.get(keyword, [])[:limit]

    with patch("serp_cluster.fetch_serp", side_effect=fake_fetch) as mock:
        yield mock
