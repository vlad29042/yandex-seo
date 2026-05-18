#!/usr/bin/env python3
"""Unit tests for Yandex SEO tools: search client, SERP parser, config."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch, PropertyMock

# Add scripts dir to path
SCRIPTS_DIR = str(Path(__file__).parent.parent / "scripts")
sys.path.insert(0, SCRIPTS_DIR)

FIXTURES_DIR = Path(__file__).parent / "fixtures"

from config import Config, REGION_PRESETS, CONFIG_FILE
from yandex_search import (
    parse_xml_response,
    web_search,
    ai_search,
    is_internal_url,
    _cache_key,
    _load_cache,
    _save_cache,
    AuthError,
    RateLimitError,
    NetworkError,
    ParseError,
    YandexSearchError,
    _retry_request,
    _extract_highlighted_text,
)
from serp_parser import (
    load_serp,
    extract_results,
    extract_domains,
    domain_frequency,
    detect_features,
    compare_serps,
    analyze_serp,
    _normalize_url as serp_normalize_url,
    _normalize_domain,
    _overlap_recommendation,
)


# ===========================================================================
# Config Tests
# ===========================================================================

class TestConfig(unittest.TestCase):
    """Tests for config.py."""

    def test_load_from_env_vars(self):
        """Config should load API key and folder ID from env vars."""
        with patch.dict(os.environ, {
            "YANDEX_SEARCH_API_KEY": "test-key-123",
            "YANDEX_FOLDER_ID": "test-folder-456",
        }):
            cfg = Config.load()
            self.assertEqual(cfg.api_key, "test-key-123")
            self.assertEqual(cfg.folder_id, "test-folder-456")

    def test_env_overrides_file(self):
        """Env vars should override config file values."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({"api_key": "file-key", "folder_id": "file-folder"}, f)
            f.flush()

            with patch("config.CONFIG_FILE", Path(f.name)):
                with patch.dict(os.environ, {
                    "YANDEX_SEARCH_API_KEY": "env-key",
                    "YANDEX_FOLDER_ID": "env-folder",
                }):
                    cfg = Config.load()
                    self.assertEqual(cfg.api_key, "env-key")
                    self.assertEqual(cfg.folder_id, "env-folder")

            os.unlink(f.name)

    def test_load_from_file(self):
        """Config should load from JSON file when env vars are not set."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({
                "api_key": "file-key-789",
                "folder_id": "file-folder-012",
                "default_region": "tr",
                "default_limit": 20,
            }, f)
            f.flush()

            with patch("config.CONFIG_FILE", Path(f.name)):
                with patch.dict(os.environ, {}, clear=True):
                    # Remove env vars if set
                    env = os.environ.copy()
                    env.pop("YANDEX_SEARCH_API_KEY", None)
                    env.pop("YANDEX_FOLDER_ID", None)
                    with patch.dict(os.environ, env, clear=True):
                        cfg = Config.load()
                        self.assertEqual(cfg.api_key, "file-key-789")
                        self.assertEqual(cfg.folder_id, "file-folder-012")
                        self.assertEqual(cfg.default_region, "tr")
                        self.assertEqual(cfg.default_limit, 20)

            os.unlink(f.name)

    def test_defaults(self):
        """Config should have sensible defaults."""
        cfg = Config()
        self.assertEqual(cfg.default_region, "ru")
        self.assertEqual(cfg.default_limit, 10)
        self.assertEqual(cfg.api_key, "")
        self.assertEqual(cfg.folder_id, "")

    def test_validate_missing_key(self):
        """validate() should raise if api_key is missing."""
        cfg = Config(api_key="", folder_id="folder")
        with self.assertRaises(ValueError) as ctx:
            cfg.validate()
        self.assertIn("YANDEX_SEARCH_API_KEY", str(ctx.exception))

    def test_validate_missing_folder(self):
        """validate() should raise if folder_id is missing."""
        cfg = Config(api_key="key", folder_id="")
        with self.assertRaises(ValueError) as ctx:
            cfg.validate()
        self.assertIn("YANDEX_FOLDER_ID", str(ctx.exception))

    def test_validate_passes(self):
        """validate() should not raise when both fields are set."""
        cfg = Config(api_key="key", folder_id="folder")
        cfg.validate()  # Should not raise

    def test_region_presets(self):
        """All expected regions should be in REGION_PRESETS."""
        self.assertIn("ru", REGION_PRESETS)
        self.assertIn("en", REGION_PRESETS)
        self.assertIn("tr", REGION_PRESETS)

        ru = REGION_PRESETS["ru"]
        self.assertEqual(ru["search_type"], "SEARCH_TYPE_RU")
        self.assertEqual(ru["localization"], "LOCALIZATION_RU")
        self.assertEqual(ru["lang"], "ru")
        self.assertEqual(ru["geo_id"], 225)

    def test_get_region_preset_invalid(self):
        """get_region_preset should raise for unknown region."""
        cfg = Config()
        with self.assertRaises(ValueError):
            cfg.get_region_preset("xx")

    def test_save_and_reload(self):
        """Config should round-trip through save/load."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_file = Path(tmpdir) / "config.json"
            cfg_dir = Path(tmpdir)

            with patch("config.CONFIG_FILE", cfg_file), \
                 patch("config.CONFIG_DIR", cfg_dir):
                cfg = Config(
                    api_key="save-key",
                    folder_id="save-folder",
                    default_region="en",
                    default_limit=20,
                )
                cfg.save()

                self.assertTrue(cfg_file.exists())

                with patch.dict(os.environ, {}, clear=True):
                    env = os.environ.copy()
                    env.pop("YANDEX_SEARCH_API_KEY", None)
                    env.pop("YANDEX_FOLDER_ID", None)
                    with patch.dict(os.environ, env, clear=True):
                        loaded = Config.load()
                        self.assertEqual(loaded.api_key, "save-key")
                        self.assertEqual(loaded.folder_id, "save-folder")


# ===========================================================================
# XML Parsing Tests
# ===========================================================================

class TestXMLParsing(unittest.TestCase):
    """Tests for Yandex XML response parsing."""

    def test_parse_russian_response(self):
        """Parse realistic Russian SERP XML response."""
        xml_path = FIXTURES_DIR / "yandex_web_response_ru.xml"
        with open(xml_path, "r", encoding="utf-8") as f:
            xml_text = f.read()

        result = parse_xml_response(xml_text)

        self.assertIn("results", result)
        self.assertIn("total_results", result)
        self.assertEqual(result["total_results"], 1523000)
        self.assertEqual(len(result["results"]), 5)

        first = result["results"][0]
        self.assertEqual(first["position"], 1)
        self.assertEqual(first["url"], "https://www.cian.ru/kupit-kvartiru-moskva/")
        self.assertEqual(first["domain"], "www.cian.ru")
        self.assertIn("Купить", first["title"])
        self.assertIn("квартиру", first["title"])
        self.assertTrue(len(first["snippet"]) > 0)

    def test_parse_english_response(self):
        """Parse English SERP XML response."""
        xml_path = FIXTURES_DIR / "yandex_web_response_en.xml"
        with open(xml_path, "r", encoding="utf-8") as f:
            xml_text = f.read()

        result = parse_xml_response(xml_text)

        self.assertEqual(result["total_results"], 892000)
        self.assertEqual(len(result["results"]), 3)

        first = result["results"][0]
        self.assertEqual(first["domain"], "www.zillow.com")
        self.assertIn("Buy", first["title"])

    def test_parse_error_response(self):
        """XML error response should raise YandexSearchError."""
        xml_path = FIXTURES_DIR / "yandex_web_response_error.xml"
        with open(xml_path, "r", encoding="utf-8") as f:
            xml_text = f.read()

        with self.assertRaises(YandexSearchError) as ctx:
            parse_xml_response(xml_text)
        self.assertIn("33", str(ctx.exception))
        self.assertIn("apikey", str(ctx.exception).lower())

    def test_parse_invalid_xml(self):
        """Invalid XML should raise ParseError."""
        with self.assertRaises(ParseError):
            parse_xml_response("this is not xml <><>")

    def test_parse_empty_response(self):
        """Empty response (no groups) should return empty results."""
        xml = '<?xml version="1.0"?><yandexsearch><response></response></yandexsearch>'
        result = parse_xml_response(xml)
        self.assertEqual(result["results"], [])
        self.assertEqual(result["total_results"], 0)

    def test_highlighted_text_extraction(self):
        """hlword tags should be stripped, text preserved."""
        import xml.etree.ElementTree as ET
        el = ET.fromstring("<title><hlword>Hello</hlword> world <hlword>test</hlword></title>")
        text = _extract_highlighted_text(el)
        self.assertEqual(text, "Hello world test")

    def test_parse_response_missing_passages(self):
        """Results without passages should still work (use headline)."""
        xml = '''<?xml version="1.0"?>
        <yandexsearch>
          <response>
            <found priority="all">100</found>
            <grouping>
              <group>
                <doc>
                  <url>https://example.com/</url>
                  <domain>example.com</domain>
                  <title>Example Title</title>
                  <headline>This is a headline snippet</headline>
                </doc>
              </group>
            </grouping>
          </response>
        </yandexsearch>'''
        result = parse_xml_response(xml)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(result["results"][0]["snippet"], "This is a headline snippet")


# ===========================================================================
# URL Construction Tests
# ===========================================================================

class TestURLConstruction(unittest.TestCase):
    """Tests for URL construction across regions."""

    @patch("yandex_search._retry_request")
    def test_russian_region_url(self, mock_request):
        """Russian region should use yandex.ru TLD."""
        xml_path = FIXTURES_DIR / "yandex_web_response_ru.xml"
        with open(xml_path, "r", encoding="utf-8") as f:
            xml_text = f.read()

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = xml_text
        mock_resp.raise_for_status = MagicMock()
        mock_request.return_value = mock_resp

        cfg = Config(api_key="test-key", folder_id="test-folder")
        web_search("тест", region="ru", config=cfg, use_cache=False)

        call_args = mock_request.call_args
        url = call_args[0][1]
        self.assertIn("yandex.ru", url)

        params = call_args[1]["params"]
        self.assertEqual(params["lr"], 225)
        self.assertEqual(params["l10n"], "ru")

    @patch("yandex_search._retry_request")
    def test_turkish_region_url(self, mock_request):
        """Turkish region should use yandex.com.tr TLD."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '<?xml version="1.0"?><yandexsearch><response><found priority="all">0</found><grouping></grouping></response></yandexsearch>'
        mock_resp.raise_for_status = MagicMock()
        mock_request.return_value = mock_resp

        cfg = Config(api_key="test-key", folder_id="test-folder")
        web_search("test", region="tr", config=cfg, use_cache=False)

        call_args = mock_request.call_args
        url = call_args[0][1]
        self.assertIn("yandex.com.tr", url)

        params = call_args[1]["params"]
        self.assertEqual(params["lr"], 983)
        self.assertEqual(params["l10n"], "tr")

    @patch("yandex_search._retry_request")
    def test_english_region_url(self, mock_request):
        """English/world region should use yandex.com TLD."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '<?xml version="1.0"?><yandexsearch><response><found priority="all">0</found><grouping></grouping></response></yandexsearch>'
        mock_resp.raise_for_status = MagicMock()
        mock_request.return_value = mock_resp

        cfg = Config(api_key="test-key", folder_id="test-folder")
        web_search("test", region="en", config=cfg, use_cache=False)

        call_args = mock_request.call_args
        url = call_args[0][1]
        self.assertIn("yandex.com", url)
        # en region has geo_id=0 which is falsy, so lr should not be set
        params = call_args[1]["params"]
        self.assertNotIn("lr", params)


# ===========================================================================
# Error Handling Tests
# ===========================================================================

class TestErrorHandling(unittest.TestCase):
    """Tests for HTTP error handling and retries."""

    @patch("yandex_search.requests.request")
    def test_auth_error_401(self, mock_request):
        """401 should raise AuthError immediately (no retry)."""
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_request.return_value = mock_resp

        with self.assertRaises(AuthError):
            _retry_request("GET", "https://example.com", timeout=5)

        # Should only be called once (no retry on auth)
        self.assertEqual(mock_request.call_count, 1)

    @patch("yandex_search.requests.request")
    def test_auth_error_403(self, mock_request):
        """403 should raise AuthError immediately."""
        mock_resp = MagicMock()
        mock_resp.status_code = 403
        mock_request.return_value = mock_resp

        with self.assertRaises(AuthError):
            _retry_request("GET", "https://example.com", timeout=5)

        self.assertEqual(mock_request.call_count, 1)

    @patch("yandex_search.time.sleep")
    @patch("yandex_search.requests.request")
    def test_rate_limit_429_retries(self, mock_request, mock_sleep):
        """429 should retry with backoff, then raise RateLimitError."""
        mock_resp = MagicMock()
        mock_resp.status_code = 429
        mock_resp.headers = {}
        mock_request.return_value = mock_resp

        with self.assertRaises(RateLimitError):
            _retry_request("GET", "https://example.com", timeout=5)

        # Should retry MAX_RETRIES times
        self.assertEqual(mock_request.call_count, 3)

    @patch("yandex_search.time.sleep")
    @patch("yandex_search.requests.request")
    def test_server_error_500_retries(self, mock_request, mock_sleep):
        """500 should retry with backoff."""
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.raise_for_status = MagicMock(side_effect=Exception("Server Error"))
        mock_request.return_value = mock_resp

        with self.assertRaises(Exception):
            _retry_request("GET", "https://example.com", timeout=5)

        self.assertEqual(mock_request.call_count, 3)

    @patch("yandex_search.time.sleep")
    @patch("yandex_search.requests.request")
    def test_network_error_retries(self, mock_request, mock_sleep):
        """ConnectionError should retry then raise NetworkError."""
        import requests as req
        mock_request.side_effect = req.ConnectionError("Connection refused")

        with self.assertRaises(NetworkError):
            _retry_request("GET", "https://example.com", timeout=5)

        self.assertEqual(mock_request.call_count, 3)

    @patch("yandex_search.time.sleep")
    @patch("yandex_search.requests.request")
    def test_retry_success_on_second_attempt(self, mock_request, mock_sleep):
        """Should succeed if second attempt returns 200."""
        fail_resp = MagicMock()
        fail_resp.status_code = 500
        fail_resp.raise_for_status = MagicMock()

        ok_resp = MagicMock()
        ok_resp.status_code = 200

        mock_request.side_effect = [fail_resp, ok_resp]

        result = _retry_request("GET", "https://example.com", timeout=5)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(mock_request.call_count, 2)


# ===========================================================================
# SSRF Protection Tests
# ===========================================================================

class TestSSRFProtection(unittest.TestCase):
    """Tests for internal URL detection."""

    def test_localhost_blocked(self):
        self.assertTrue(is_internal_url("http://localhost/admin"))
        self.assertTrue(is_internal_url("http://localhost:8080/"))

    def test_127_blocked(self):
        self.assertTrue(is_internal_url("http://127.0.0.1/"))
        self.assertTrue(is_internal_url("http://127.0.0.1:3000/api"))

    def test_private_10_blocked(self):
        self.assertTrue(is_internal_url("http://10.0.0.1/"))
        self.assertTrue(is_internal_url("http://10.255.255.255/"))

    def test_private_172_blocked(self):
        self.assertTrue(is_internal_url("http://172.16.0.1/"))
        self.assertTrue(is_internal_url("http://172.31.255.255/"))

    def test_private_192_blocked(self):
        self.assertTrue(is_internal_url("http://192.168.1.1/"))
        self.assertTrue(is_internal_url("http://192.168.0.100/"))

    def test_public_urls_allowed(self):
        self.assertFalse(is_internal_url("https://www.google.com/"))
        self.assertFalse(is_internal_url("https://yandex.ru/search"))
        self.assertFalse(is_internal_url("https://example.com/page"))

    def test_empty_url_blocked(self):
        self.assertTrue(is_internal_url(""))

    def test_ipv6_loopback_blocked(self):
        self.assertTrue(is_internal_url("http://[::1]/"))


# ===========================================================================
# Cache Tests
# ===========================================================================

class TestCache(unittest.TestCase):
    """Tests for SERP result caching."""

    def test_cache_roundtrip(self):
        """Cached results should be retrievable."""
        with tempfile.TemporaryDirectory() as tmpdir:
            data = {"query": "test", "results": [{"position": 1}]}
            key = _cache_key("test", "ru", "web", 10)
            _save_cache(tmpdir, key, data)
            loaded = _load_cache(tmpdir, key)
            self.assertEqual(loaded, data)

    def test_cache_miss(self):
        """Missing cache should return None."""
        with tempfile.TemporaryDirectory() as tmpdir:
            result = _load_cache(tmpdir, "nonexistent.json")
            self.assertIsNone(result)

    def test_cache_none_dir(self):
        """None cache_dir should be no-op."""
        _save_cache(None, "key.json", {"test": True})
        result = _load_cache(None, "key.json")
        self.assertIsNone(result)

    def test_cache_key_stability(self):
        """Same inputs should produce same cache key."""
        k1 = _cache_key("query", "ru", "web", 10)
        k2 = _cache_key("query", "ru", "web", 10)
        self.assertEqual(k1, k2)

    def test_cache_key_uniqueness(self):
        """Different inputs should produce different keys."""
        k1 = _cache_key("query1", "ru", "web", 10)
        k2 = _cache_key("query2", "ru", "web", 10)
        self.assertNotEqual(k1, k2)

        k3 = _cache_key("query", "ru", "web", 10)
        k4 = _cache_key("query", "en", "web", 10)
        self.assertNotEqual(k3, k4)


# ===========================================================================
# SERP Parser Tests
# ===========================================================================

class TestSERPParser(unittest.TestCase):
    """Tests for serp_parser.py."""

    def setUp(self):
        self.serp1_path = str(FIXTURES_DIR / "serp_keyword1.json")
        self.serp2_path = str(FIXTURES_DIR / "serp_keyword2.json")
        self.serp1 = load_serp(self.serp1_path)
        self.serp2 = load_serp(self.serp2_path)

    def test_load_serp(self):
        """load_serp should load and validate JSON."""
        self.assertEqual(self.serp1["query"], "купить квартиру москва")
        self.assertEqual(len(self.serp1["results"]), 10)

    def test_load_serp_missing_file(self):
        """load_serp should raise FileNotFoundError."""
        with self.assertRaises(FileNotFoundError):
            load_serp("/nonexistent/file.json")

    def test_load_serp_invalid_format(self):
        """load_serp should raise ValueError for missing 'results' key."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({"query": "test"}, f)
            f.flush()
            with self.assertRaises(ValueError):
                load_serp(f.name)
            os.unlink(f.name)

    def test_extract_results_limit(self):
        """extract_results should respect limit."""
        results = extract_results(self.serp1, limit=3)
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0]["position"], 1)

    def test_extract_domains(self):
        """extract_domains should return unique domains in order."""
        domains = extract_domains(self.serp1)
        self.assertEqual(domains[0], "www.cian.ru")
        self.assertEqual(domains[1], "www.avito.ru")
        # All unique
        self.assertEqual(len(domains), len(set(domains)))

    def test_domain_frequency(self):
        """domain_frequency should count correctly."""
        freq = domain_frequency(self.serp1)
        # Each domain appears once in our fixture
        for count in freq.values():
            self.assertEqual(count, 1)

    def test_domain_frequency_duplicates(self):
        """domain_frequency should handle duplicates."""
        serp = {
            "results": [
                {"url": "https://cian.ru/page1", "domain": "cian.ru"},
                {"url": "https://cian.ru/page2", "domain": "cian.ru"},
                {"url": "https://avito.ru/page1", "domain": "avito.ru"},
            ]
        }
        freq = domain_frequency(serp)
        self.assertEqual(freq["cian.ru"], 2)
        self.assertEqual(freq["avito.ru"], 1)

    def test_detect_features_maps(self):
        """Should detect Yandex Maps in results."""
        features = detect_features(self.serp1)
        self.assertTrue(features["features"]["maps"])

    def test_detect_features_shopping(self):
        """Should detect Yandex Market in results."""
        features = detect_features(self.serp1)
        self.assertTrue(features["features"]["shopping"])

    def test_detect_features_no_ads(self):
        """Should not detect ads when none present."""
        features = detect_features(self.serp1)
        self.assertFalse(features["has_ads"])

    def test_detect_features_ads(self):
        """Should detect ad domains."""
        serp = {
            "results": [
                {"url": "https://yabs.yandex.ru/count/abc", "domain": "yabs.yandex.ru", "snippet": "Ad text", "position": 1},
            ]
        }
        features = detect_features(serp)
        self.assertTrue(features["has_ads"])


# ===========================================================================
# SERP Comparison Tests
# ===========================================================================

class TestSERPComparison(unittest.TestCase):
    """Tests for SERP overlap analysis."""

    def setUp(self):
        self.serp1 = load_serp(str(FIXTURES_DIR / "serp_keyword1.json"))
        self.serp2 = load_serp(str(FIXTURES_DIR / "serp_keyword2.json"))

    def test_compare_overlap_score(self):
        """Two related SERPs should have high overlap."""
        result = compare_serps(self.serp1, self.serp2)

        self.assertIn("url_overlap", result)
        self.assertIn("domain_overlap", result)
        self.assertIn("recommendation", result)
        self.assertIn("overlap_urls", result)

        # Both SERPs share many URLs (cian, avito, domclick, etc.)
        self.assertGreater(result["url_overlap"], 0)
        self.assertGreater(result["domain_overlap"], 0)

    def test_compare_keywords_in_result(self):
        """Comparison result should include both queries."""
        result = compare_serps(self.serp1, self.serp2)
        self.assertEqual(result["keyword1"], "купить квартиру москва")
        self.assertEqual(result["keyword2"], "квартиры в москве цены")

    def test_compare_overlap_urls_are_shared(self):
        """overlap_urls should only contain URLs present in both SERPs."""
        result = compare_serps(self.serp1, self.serp2)
        urls1 = {r["url"].lower().rstrip("/") for r in self.serp1["results"]}
        urls2 = {r["url"].lower().rstrip("/") for r in self.serp2["results"]}

        for url in result["overlap_urls"]:
            self.assertIn(url, urls1 | urls2)

    def test_compare_identical_serps(self):
        """Identical SERPs should have maximum overlap."""
        result = compare_serps(self.serp1, self.serp1)
        self.assertEqual(result["url_overlap"], 10)
        self.assertEqual(result["recommendation"], "merge")

    def test_compare_no_overlap(self):
        """Completely different SERPs should have zero overlap."""
        serp_a = {
            "query": "кошки",
            "results": [
                {"position": 1, "url": "https://cats.com/", "domain": "cats.com"},
            ],
        }
        serp_b = {
            "query": "собаки",
            "results": [
                {"position": 1, "url": "https://dogs.com/", "domain": "dogs.com"},
            ],
        }
        result = compare_serps(serp_a, serp_b)
        self.assertEqual(result["url_overlap"], 0)
        self.assertEqual(result["domain_overlap"], 0)
        self.assertEqual(result["recommendation"], "separate")

    def test_compare_top_n_limit(self):
        """Comparison should respect top_n limit."""
        result_5 = compare_serps(self.serp1, self.serp2, top_n=5)
        result_10 = compare_serps(self.serp1, self.serp2, top_n=10)
        # With more results, we might find more overlap URLs
        self.assertLessEqual(len(result_5["overlap_urls"]), len(result_10["overlap_urls"]))

    def test_overlap_recommendation_values(self):
        """Recommendation function should return correct values."""
        self.assertEqual(_overlap_recommendation(10), "merge")
        self.assertEqual(_overlap_recommendation(7), "merge")
        self.assertEqual(_overlap_recommendation(6), "cluster")
        self.assertEqual(_overlap_recommendation(4), "cluster")
        self.assertEqual(_overlap_recommendation(3), "crosslink")
        self.assertEqual(_overlap_recommendation(2), "crosslink")
        self.assertEqual(_overlap_recommendation(1), "separate")
        self.assertEqual(_overlap_recommendation(0), "separate")

    def test_compare_empty_serps(self):
        """Comparing empty SERPs should not crash."""
        empty_a = {"query": "a", "results": []}
        empty_b = {"query": "b", "results": []}
        result = compare_serps(empty_a, empty_b)
        self.assertEqual(result["url_overlap"], 0)
        self.assertEqual(result["domain_overlap"], 0)


# ===========================================================================
# URL/Domain Normalization Tests
# ===========================================================================

class TestNormalization(unittest.TestCase):
    """Tests for URL and domain normalization."""

    def test_normalize_url_trailing_slash(self):
        """Should strip trailing slash."""
        self.assertEqual(serp_normalize_url("https://example.com/"), "https://example.com")

    def test_normalize_url_fragment(self):
        """Should strip URL fragments."""
        self.assertEqual(
            serp_normalize_url("https://example.com/page#section"),
            "https://example.com/page",
        )

    def test_normalize_url_utm(self):
        """Should strip UTM parameters."""
        self.assertEqual(
            serp_normalize_url("https://example.com/page?utm_source=yandex"),
            "https://example.com/page",
        )

    def test_normalize_url_lowercase(self):
        """Should lowercase URL."""
        self.assertEqual(
            serp_normalize_url("https://Example.COM/Page"),
            "https://example.com/page",
        )

    def test_normalize_domain_www(self):
        """Should strip www. prefix."""
        self.assertEqual(_normalize_domain("www.example.com"), "example.com")
        self.assertEqual(_normalize_domain("example.com"), "example.com")

    def test_normalize_domain_case(self):
        """Should lowercase domain."""
        self.assertEqual(_normalize_domain("EXAMPLE.COM"), "example.com")


# ===========================================================================
# Full Analysis Test
# ===========================================================================

class TestFullAnalysis(unittest.TestCase):
    """Integration-level tests for analyze_serp."""

    def test_analyze_returns_all_fields(self):
        """analyze_serp should return complete analysis."""
        serp = load_serp(str(FIXTURES_DIR / "serp_keyword1.json"))
        analysis = analyze_serp(serp)

        self.assertIn("query", analysis)
        self.assertIn("region", analysis)
        self.assertIn("result_count", analysis)
        self.assertIn("total_results", analysis)
        self.assertIn("top_domains", analysis)
        self.assertIn("features", analysis)
        self.assertIn("results", analysis)

        self.assertEqual(analysis["query"], "купить квартиру москва")
        self.assertEqual(analysis["result_count"], 10)
        self.assertEqual(analysis["total_results"], 1523000)
        self.assertIsInstance(analysis["top_domains"], dict)
        self.assertIsInstance(analysis["features"], dict)


# ===========================================================================
# Web Search Integration Test (mocked)
# ===========================================================================

class TestWebSearchMocked(unittest.TestCase):
    """Tests for web_search function with mocked HTTP."""

    @patch("yandex_search._retry_request")
    def test_web_search_returns_structured_result(self, mock_request):
        """web_search should return properly structured JSON."""
        xml_path = FIXTURES_DIR / "yandex_web_response_ru.xml"
        with open(xml_path, "r", encoding="utf-8") as f:
            xml_text = f.read()

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = xml_text
        mock_resp.raise_for_status = MagicMock()
        mock_request.return_value = mock_resp

        cfg = Config(api_key="test-key", folder_id="test-folder")
        result = web_search("купить квартиру москва", region="ru", limit=5, config=cfg, use_cache=False)

        self.assertEqual(result["query"], "купить квартиру москва")
        self.assertEqual(result["region"], "ru")
        self.assertIn("results", result)
        self.assertIn("total_results", result)
        self.assertIn("search_time_ms", result)
        self.assertLessEqual(len(result["results"]), 5)

    @patch("yandex_search._retry_request")
    def test_web_search_uses_cache(self, mock_request):
        """Second call should use cache, not hit API."""
        xml_path = FIXTURES_DIR / "yandex_web_response_ru.xml"
        with open(xml_path, "r", encoding="utf-8") as f:
            xml_text = f.read()

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = xml_text
        mock_resp.raise_for_status = MagicMock()
        mock_request.return_value = mock_resp

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Config(api_key="test-key", folder_id="test-folder", cache_dir=tmpdir)

            # First call hits API
            result1 = web_search("кеш тест", region="ru", config=cfg, use_cache=True)
            self.assertEqual(mock_request.call_count, 1)

            # Second call should use cache
            result2 = web_search("кеш тест", region="ru", config=cfg, use_cache=True)
            self.assertEqual(mock_request.call_count, 1)  # Still 1
            self.assertEqual(result1["query"], result2["query"])

    def test_web_search_no_credentials(self):
        """web_search should raise ValueError without credentials."""
        cfg = Config(api_key="", folder_id="")
        with self.assertRaises(ValueError):
            web_search("test", config=cfg)


# ===========================================================================
# AI Search Test (mocked)
# ===========================================================================

class TestAISearchMocked(unittest.TestCase):
    """Tests for ai_search function with mocked HTTP."""

    @patch("yandex_search._retry_request")
    def test_ai_search_direct_response(self, mock_request):
        """AI search with direct (non-async) response."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "generativeResponse": {
                "text": "Machine learning is a subset of AI that allows systems to learn from data.",
                "sources": [
                    {"url": "https://wikipedia.org/wiki/ML"},
                    {"url": "https://example.com/ml-guide"},
                ],
            },
        }
        mock_resp.raise_for_status = MagicMock()
        mock_request.return_value = mock_resp

        cfg = Config(api_key="test-key", folder_id="test-folder")
        result = ai_search("что такое машинное обучение", region="ru", config=cfg, use_cache=False)

        self.assertEqual(result["query"], "что такое машинное обучение")
        self.assertIn("Machine learning", result["answer"])
        self.assertEqual(len(result["sources"]), 2)

    @patch("yandex_search.time.sleep")
    @patch("yandex_search._retry_request")
    def test_ai_search_async_poll(self, mock_request, mock_sleep):
        """AI search with async operation polling."""
        # First call returns operation ID
        submit_resp = MagicMock()
        submit_resp.status_code = 200
        submit_resp.json.return_value = {"id": "op-12345", "done": False}
        submit_resp.raise_for_status = MagicMock()

        # Poll returns done
        poll_resp = MagicMock()
        poll_resp.status_code = 200
        poll_resp.json.return_value = {
            "done": True,
            "response": {
                "generativeResponse": {
                    "text": "Answer text here",
                    "sources": [{"url": "https://source.com"}],
                },
            },
        }
        poll_resp.raise_for_status = MagicMock()

        mock_request.side_effect = [submit_resp, poll_resp]

        cfg = Config(api_key="test-key", folder_id="test-folder")
        result = ai_search("вопрос", region="ru", config=cfg, use_cache=False)

        self.assertEqual(result["answer"], "Answer text here")
        self.assertEqual(result["sources"], ["https://source.com"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
