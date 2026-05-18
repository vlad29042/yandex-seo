"""Integration tests that call real Yandex Search API.

These tests are skipped unless YANDEX_SEARCH_API_KEY and YANDEX_FOLDER_ID
are set in environment variables.

Run with: pytest tests/e2e/test_api_integration.py -v -m integration
"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))

SKIP_REASON = "YANDEX_SEARCH_API_KEY or YANDEX_FOLDER_ID not set"
HAS_API_KEY = bool(os.getenv("YANDEX_SEARCH_API_KEY") and os.getenv("YANDEX_FOLDER_ID"))


@pytest.mark.integration
@pytest.mark.skipif(not HAS_API_KEY, reason=SKIP_REASON)
class TestYandexAPIIntegration:
    """Tests that make real API calls to Yandex Search."""

    @pytest.fixture(autouse=True)
    def setup_config(self):
        from config import Config
        self.config = Config.load()
        self.config.validate()

    def test_web_search_russian(self):
        """Search Yandex for a Russian keyword, verify results structure."""
        from yandex_search import web_search

        result = web_search(
            query="купить iPhone 15",
            region="ru",
            limit=10,
            config=self.config,
            use_cache=False,
        )

        assert "results" in result
        assert len(result["results"]) > 0

        for r in result["results"]:
            assert "url" in r
            assert "title" in r
            assert "snippet" in r
            assert r["url"].startswith("http")

        # At least some results should be relevant
        titles = " ".join(r["title"].lower() for r in result["results"])
        assert "iphone" in titles or "айфон" in titles or "apple" in titles

    def test_web_search_returns_10_results(self):
        """Verify we get expected number of results."""
        from yandex_search import web_search

        result = web_search(
            query="купить ноутбук",
            region="ru",
            limit=10,
            config=self.config,
            use_cache=False,
        )

        assert len(result["results"]) == 10

    def test_ai_search_russian(self):
        """Test Yazeka generative search in Russian."""
        from yandex_search import ai_search

        result = ai_search(
            query="как выбрать ноутбук для работы",
            region="ru",
            config=self.config,
            use_cache=False,
        )

        assert "answer" in result
        assert len(result["answer"]) > 50  # Non-trivial answer

        # Answer should be in Russian
        russian_chars = sum(1 for c in result["answer"] if "\u0400" <= c <= "\u04ff")
        assert russian_chars > 10, "Answer does not appear to be in Russian"

        # Sources should be valid URLs
        assert "sources" in result
        for url in result["sources"]:
            assert url.startswith("http"), f"Invalid source URL: {url}"

    def test_serp_overlap_real_related(self):
        """Related keywords should have high SERP overlap."""
        from yandex_search import web_search
        from serp_cluster import compute_overlap, _normalize_url

        serp1 = web_search("купить диван", region="ru", limit=10, config=self.config, use_cache=False)
        serp2 = web_search("купить диван недорого", region="ru", limit=10, config=self.config, use_cache=False)

        urls1 = [_normalize_url(r["url"]) for r in serp1["results"]]
        urls2 = [_normalize_url(r["url"]) for r in serp2["results"]]

        overlap = compute_overlap(urls1, urls2)
        # Related keywords should have some overlap
        assert overlap >= 3, f"Expected overlap >= 3 for related keywords, got {overlap}"

    def test_serp_overlap_real_unrelated(self):
        """Unrelated keywords should have low SERP overlap."""
        from yandex_search import web_search
        from serp_cluster import compute_overlap, _normalize_url

        serp1 = web_search("купить диван", region="ru", limit=10, config=self.config, use_cache=False)
        serp2 = web_search("рецепт борща", region="ru", limit=10, config=self.config, use_cache=False)

        urls1 = [_normalize_url(r["url"]) for r in serp1["results"]]
        urls2 = [_normalize_url(r["url"]) for r in serp2["results"]]

        overlap = compute_overlap(urls1, urls2)
        assert overlap <= 1, f"Expected overlap <= 1 for unrelated keywords, got {overlap}"

    def test_full_cluster_real(self):
        """Full clustering with real SERP data for sofa keywords."""
        from serp_cluster import run_clustering_pipeline, fetch_serps_batch

        keywords = [
            "купить диван",
            "купить диван недорого",
            "диван угловой",
            "диван кровать",
            "купить диван в москве",
        ]

        serps = fetch_serps_batch(self.config, keywords, limit=10)
        result = run_clustering_pipeline(keywords=keywords, serps=serps)

        # All 5 should be present
        assert result["stats"]["total_keywords"] == 5

        # Should cluster together (all sofa-related)
        assert result["stats"]["clusters"] >= 1

        # Each cluster should have a pillar
        for cluster in result["clusters"]:
            assert cluster["pillar_keyword"], f"Cluster {cluster['id']} has no pillar"
            pillar_entries = [e for e in cluster["keywords"] if e["role"] == "pillar"]
            assert len(pillar_entries) == 1

        # Pillar should be the broadest keyword (likely "купить диван" or "диван")
        if result["stats"]["clusters"] == 1:
            pillar = result["clusters"][0]["pillar_keyword"]
            # Broadest keyword is typically the shortest/most generic
            assert len(pillar.split()) <= 3


@pytest.mark.integration
@pytest.mark.skipif(not HAS_API_KEY, reason=SKIP_REASON)
class TestYandexAPIErrorHandling:
    """Test API error handling with real calls."""

    def test_invalid_api_key_raises(self):
        """Invalid API key should raise AuthError."""
        from config import Config
        from yandex_search import web_search, AuthError

        bad_config = Config(api_key="invalid-key-12345", folder_id="invalid-folder")
        with pytest.raises((AuthError, Exception)):
            web_search("test", config=bad_config, use_cache=False)

    def test_empty_query_returns_results(self):
        """Even an unusual query should return some structure."""
        from yandex_search import web_search
        from config import Config

        config = Config.load()
        # Single char query — Yandex should still respond
        result = web_search("а", region="ru", limit=10, config=config, use_cache=False)
        assert "results" in result
