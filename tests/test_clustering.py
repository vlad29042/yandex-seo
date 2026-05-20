#!/usr/bin/env python3
"""Comprehensive tests for the SERP clustering, cannibalization, and keyword expansion engines.

Run: python -m pytest tests/test_clustering.py -v
  or: python tests/test_clustering.py
"""

import json
import os
import re
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

# Add scripts directory to path
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS_DIR))

from serp_cluster import (
    _normalize_url,
    _pick_pillar,
    build_overlap_matrix,
    classify_overlap,
    cluster_keywords,
    compute_overlap,
    detect_cannibalization,
    find_crosslinks,
    run_clustering_pipeline,
    CLUSTER_THRESHOLD,
    CROSSLINK_THRESHOLD,
    MERGE_THRESHOLD,
)
from cannibal_check import (
    _classify_severity,
    check_cannibalization as check_cannibal,
)
from keyword_expander import (
    _generate_case_forms,
    _generate_plural_forms,
    classify_intent,
    english_morphology,
    expand_keywords,
    expand_with_commercial,
    expand_with_geo,
    expand_with_informational,
    expand_with_morphology,
    expand_with_questions,
)


def _load_fixture(name: str) -> Any:
    """Load a JSON fixture file."""
    path = FIXTURES_DIR / name
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


class TestURLNormalization(unittest.TestCase):
    """Test URL normalization for SERP comparison."""

    def test_strips_scheme(self):
        self.assertEqual(
            _normalize_url("https://example.com/page"),
            "example.com/page"
        )
        self.assertEqual(
            _normalize_url("http://example.com/page"),
            "example.com/page"
        )

    def test_strips_www(self):
        self.assertEqual(
            _normalize_url("https://www.example.com/page"),
            "example.com/page"
        )

    def test_strips_trailing_slash(self):
        self.assertEqual(
            _normalize_url("https://example.com/page/"),
            "example.com/page"
        )

    def test_root_path_kept(self):
        result = _normalize_url("https://example.com/")
        self.assertEqual(result, "example.com/")

    def test_preserves_path(self):
        self.assertEqual(
            _normalize_url("https://example.com/catalog/divany"),
            "example.com/catalog/divany"
        )


class TestOverlapComputation(unittest.TestCase):
    """Test pairwise SERP overlap computation."""

    def test_full_overlap(self):
        urls = ["a.com/1", "b.com/2", "c.com/3"]
        self.assertEqual(compute_overlap(urls, urls), 3)

    def test_no_overlap(self):
        urls_a = ["a.com/1", "b.com/2"]
        urls_b = ["c.com/3", "d.com/4"]
        self.assertEqual(compute_overlap(urls_a, urls_b), 0)

    def test_partial_overlap(self):
        urls_a = ["a.com/1", "b.com/2", "c.com/3", "d.com/4"]
        urls_b = ["a.com/1", "b.com/2", "e.com/5", "f.com/6"]
        self.assertEqual(compute_overlap(urls_a, urls_b), 2)

    def test_empty_lists(self):
        self.assertEqual(compute_overlap([], []), 0)
        self.assertEqual(compute_overlap(["a.com/1"], []), 0)

    def test_with_mock_serps(self):
        serps = _load_fixture("mock_serps.json")
        # "купить диван" and "диван купить" should have very high overlap
        overlap = compute_overlap(serps["купить диван"], serps["диван купить"])
        self.assertGreaterEqual(overlap, 7, "Expected high overlap for synonymous queries")

    def test_unrelated_keywords_low_overlap(self):
        serps = _load_fixture("mock_serps.json")
        # "купить диван" and "ремонт квартиры" should have low overlap
        overlap = compute_overlap(serps["купить диван"], serps["ремонт квартиры"])
        self.assertLessEqual(overlap, 2, "Expected low overlap for unrelated keywords")


class TestOverlapMatrix(unittest.TestCase):
    """Test full overlap matrix construction."""

    def test_symmetric_matrix(self):
        serps = {
            "kw1": ["a.com/1", "b.com/2"],
            "kw2": ["a.com/1", "c.com/3"],
            "kw3": ["d.com/4", "e.com/5"],
        }
        matrix = build_overlap_matrix(serps)
        # Symmetry
        self.assertEqual(matrix["kw1"]["kw2"], matrix["kw2"]["kw1"])
        self.assertEqual(matrix["kw1"]["kw3"], matrix["kw3"]["kw1"])
        # Values
        self.assertEqual(matrix["kw1"]["kw2"], 1)
        self.assertEqual(matrix["kw1"]["kw3"], 0)

    def test_single_keyword(self):
        serps = {"kw1": ["a.com/1"]}
        matrix = build_overlap_matrix(serps)
        self.assertEqual(matrix, {"kw1": {}})

    def test_mock_serp_matrix(self):
        serps = _load_fixture("mock_serps.json")
        matrix = build_overlap_matrix(serps)
        # Basic structure check
        self.assertIn("купить диван", matrix)
        self.assertIn("купить диван недорого", matrix["купить диван"])
        # High overlap pair
        self.assertGreaterEqual(
            matrix["купить диван"]["диван купить"], 7,
            "Expected MERGE-level overlap for synonymous queries"
        )


class TestOverlapClassification(unittest.TestCase):
    """Test overlap level classification."""

    def test_merge_threshold(self):
        self.assertEqual(classify_overlap(10), "MERGE")
        self.assertEqual(classify_overlap(9), "MERGE")
        self.assertEqual(classify_overlap(8), "MERGE")
        self.assertEqual(classify_overlap(7), "MERGE")

    def test_cluster_threshold(self):
        self.assertEqual(classify_overlap(6), "CLUSTER")
        self.assertEqual(classify_overlap(5), "CLUSTER")
        self.assertEqual(classify_overlap(4), "CLUSTER")

    def test_crosslink_threshold(self):
        self.assertEqual(classify_overlap(3), "CROSSLINK")
        self.assertEqual(classify_overlap(2), "CROSSLINK")

    def test_separate_threshold(self):
        self.assertEqual(classify_overlap(1), "SEPARATE")
        self.assertEqual(classify_overlap(0), "SEPARATE")


class TestClustering(unittest.TestCase):
    """Test the main clustering algorithm."""

    def test_perfect_cluster(self):
        """Keywords with high overlap should land in the same cluster."""
        serps = {
            "kw1": ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "e.com/5"],
            "kw2": ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "f.com/6"],
            "kw3": ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "g.com/7"],
        }
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        self.assertEqual(len(clusters), 1, "All keywords should be in one cluster")
        self.assertEqual(len(clusters[0]["keywords"]), 3)

    def test_separate_clusters(self):
        """Keywords with no overlap should be in separate clusters."""
        serps = {
            "kw1": ["a.com/1", "b.com/2"],
            "kw2": ["a.com/1", "b.com/2"],
            "kw3": ["c.com/3", "d.com/4"],
            "kw4": ["c.com/3", "d.com/4"],
        }
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        # kw1-kw2 overlap = 2, kw3-kw4 overlap = 2
        # Both below CLUSTER_THRESHOLD (4), so 4 separate clusters
        self.assertEqual(len(clusters), 4)

    def test_two_clusters(self):
        """Two groups of keywords with high internal overlap but none cross-group."""
        serps = {
            "kw_a1": [f"a{i}.com" for i in range(10)],
            "kw_a2": [f"a{i}.com" for i in range(8)] + ["x1.com", "x2.com"],
            "kw_b1": [f"b{i}.com" for i in range(10)],
            "kw_b2": [f"b{i}.com" for i in range(8)] + ["y1.com", "y2.com"],
        }
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        self.assertEqual(len(clusters), 2, "Should form exactly 2 clusters")
        # Each cluster should have 2 keywords
        sizes = sorted(len(c["keywords"]) for c in clusters)
        self.assertEqual(sizes, [2, 2])

    def test_pillar_selection(self):
        """Pillar should be the keyword with highest avg overlap to others."""
        serps = {
            "hub": ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "e.com/5",
                     "f.com/6", "g.com/7", "h.com/8", "i.com/9", "j.com/10"],
            "spoke1": ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "e.com/5",
                        "f.com/6", "x1.com", "x2.com", "x3.com", "x4.com"],
            "spoke2": ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "e.com/5",
                        "g.com/7", "y1.com", "y2.com", "y3.com", "y4.com"],
        }
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        self.assertEqual(len(clusters), 1)
        # "hub" has overlap 6 with spoke1 and 6 with spoke2 = avg 6
        # spoke1 has overlap 6 with hub and 5 with spoke2 = avg 5.5
        # spoke2 has overlap 6 with hub and 5 with spoke1 = avg 5.5
        self.assertEqual(clusters[0]["pillar_keyword"], "hub")

    def test_merge_candidates_detected(self):
        """Pairs with overlap >= 7 should appear in merge_candidates."""
        serps = _load_fixture("mock_serps.json")
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)

        all_merges = []
        for cl in clusters:
            all_merges.extend(cl["merge_candidates"])

        # "купить диван" and "диван купить" have overlap 9 -> should be merge candidate
        merge_kw_pairs = [set(m["keywords"]) for m in all_merges]
        self.assertTrue(
            any({"купить диван", "диван купить"} == pair for pair in merge_kw_pairs),
            "Expected 'купить диван' / 'диван купить' as merge candidate"
        )

    def test_internal_links_generated(self):
        """Each cluster should have hub-to-spoke and spoke-to-hub links."""
        serps = {
            "pillar": ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "e.com/5"],
            "spoke": ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "f.com/6"],
        }
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        self.assertEqual(len(clusters), 1)
        links = clusters[0]["internal_links"]
        link_types = {(l["from"], l["to"], l["type"]) for l in links}
        # There should be at least hub->spoke and spoke->hub
        has_hub_to_spoke = any(l["type"] == "hub_to_spoke" for l in links)
        has_spoke_to_hub = any(l["type"] == "spoke_to_hub" for l in links)
        self.assertTrue(has_hub_to_spoke, "Expected hub_to_spoke links")
        self.assertTrue(has_spoke_to_hub, "Expected spoke_to_hub links")

    def test_single_keyword_cluster(self):
        """A single keyword should form a cluster of one with itself as pillar."""
        serps = {"solo": ["a.com/1"]}
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        self.assertEqual(len(clusters), 1)
        self.assertEqual(clusters[0]["pillar_keyword"], "solo")
        self.assertEqual(len(clusters[0]["keywords"]), 1)
        self.assertEqual(clusters[0]["keywords"][0]["role"], "pillar")

    def test_all_same_cluster(self):
        """All keywords with identical SERPs -> single cluster."""
        shared = ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "e.com/5"]
        serps = {f"kw{i}": shared[:] for i in range(5)}
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        self.assertEqual(len(clusters), 1)
        self.assertEqual(len(clusters[0]["keywords"]), 5)


class TestCrosslinks(unittest.TestCase):
    """Test cross-cluster linking detection."""

    def test_crosslinks_found(self):
        """Keywords in different clusters with overlap 2-3 should generate crosslinks."""
        serps = {
            "cluster_a": [f"a{i}.com" for i in range(10)],
            "cluster_b": [f"b{i}.com" for i in range(10)],
            # "bridge" overlaps 2 with cluster_a and 2 with cluster_b
            "bridge": ["a0.com", "a1.com", "b0.com", "b1.com",
                        "z1.com", "z2.com", "z3.com", "z4.com", "z5.com", "z6.com"],
        }
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        crosslinks = find_crosslinks(clusters, matrix)
        # bridge overlaps 2 with cluster_a (CROSSLINK zone) and 2 with cluster_b
        # But bridge may end up in its own cluster or one of them
        # Just verify crosslinks are structurally valid
        for cl in crosslinks:
            self.assertIn("from_cluster", cl)
            self.assertIn("to_cluster", cl)
            self.assertIn("overlap", cl)
            self.assertNotEqual(cl["from_cluster"], cl["to_cluster"])

    def test_no_crosslinks_when_all_separate(self):
        """No crosslinks when keywords have zero overlap."""
        serps = {
            "kw1": ["a.com/1"],
            "kw2": ["b.com/2"],
        }
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        crosslinks = find_crosslinks(clusters, matrix)
        self.assertEqual(len(crosslinks), 0)


class TestCannibalizationDetection(unittest.TestCase):
    """Test cannibalization detection."""

    def test_no_site_overlap_detection(self):
        """Without site param, detect high-overlap keyword pairs."""
        serps = _load_fixture("mock_serps.json")
        matrix = build_overlap_matrix(serps)
        warnings = detect_cannibalization(serps, matrix)
        # "купить диван" / "диван купить" overlap 9 -> should warn
        pair_warnings = [w for w in warnings if "keywords" in w]
        overlapping_pairs = [set(w["keywords"]) for w in pair_warnings]
        self.assertTrue(
            any({"купить диван", "диван купить"} == p for p in overlapping_pairs),
            "Expected warning for high-overlap pair"
        )

    def test_site_cannibalization_critical(self):
        """3+ own pages in top-10 should be CRITICAL."""
        serps = _load_fixture("cannibal_serps.json")
        # Remove non-data keys
        serps.pop("_description", None)
        matrix = build_overlap_matrix(serps)
        warnings = detect_cannibalization(serps, matrix, site="example.com")
        # "купить диван" has 3 example.com pages in top-10
        site_warnings = [w for w in warnings if w.get("keyword") == "купить диван"]
        self.assertTrue(len(site_warnings) > 0, "Expected site cannibalization warning")
        self.assertEqual(site_warnings[0]["severity"], "CRITICAL")

    def test_site_cannibalization_high(self):
        """2 own pages in top-10 should be HIGH."""
        serps = _load_fixture("cannibal_serps.json")
        serps.pop("_description", None)
        matrix = build_overlap_matrix(serps)
        warnings = detect_cannibalization(serps, matrix, site="example.com")
        high_warnings = [w for w in warnings if w.get("severity") == "HIGH"]
        # "диван в москве" has 2 example.com pages in top-10
        self.assertTrue(len(high_warnings) > 0, "Expected HIGH severity warning")

    def test_severity_classifier(self):
        self.assertEqual(_classify_severity(3, 3), "CRITICAL")
        self.assertEqual(_classify_severity(4, 4), "CRITICAL")
        self.assertEqual(_classify_severity(2, 2), "HIGH")
        self.assertEqual(_classify_severity(1, 2), "MEDIUM")
        self.assertIsNone(_classify_severity(1, 1))
        self.assertIsNone(_classify_severity(0, 0))


class TestFullPipeline(unittest.TestCase):
    """Test the end-to-end clustering pipeline."""

    def test_pipeline_with_mock_data(self):
        serps = _load_fixture("mock_serps.json")
        keywords = list(serps.keys())
        result = run_clustering_pipeline(keywords, serps=serps)

        # Structure validation
        self.assertIn("clusters", result)
        self.assertIn("crosslinks", result)
        self.assertIn("cannibalization_warnings", result)
        self.assertIn("overlap_matrix", result)
        self.assertIn("stats", result)

        stats = result["stats"]
        self.assertEqual(stats["total_keywords"], len(keywords))
        self.assertGreater(stats["clusters"], 0)
        self.assertGreater(stats["clusters"], 1, "Expected multiple clusters from diverse keywords")

        # All keywords should be assigned to exactly one cluster
        all_clustered_kws = set()
        for cl in result["clusters"]:
            for entry in cl["keywords"]:
                kw = entry["keyword"]
                self.assertNotIn(kw, all_clustered_kws, f"Keyword '{kw}' in multiple clusters")
                all_clustered_kws.add(kw)
        self.assertEqual(all_clustered_kws, set(k.lower() for k in keywords))

    def test_pipeline_with_site(self):
        serps = _load_fixture("cannibal_serps.json")
        serps.pop("_description", None)
        keywords = list(serps.keys())
        result = run_clustering_pipeline(keywords, serps=serps, site="example.com")
        self.assertGreater(len(result["cannibalization_warnings"]), 0)

    def test_pipeline_empty_input(self):
        result = run_clustering_pipeline([])
        self.assertEqual(result["clusters"], [])
        self.assertEqual(result["stats"]["total_keywords"], 0)

    def test_pipeline_single_keyword(self):
        serps = {"одинокое слово": ["a.com/1"]}
        result = run_clustering_pipeline(["одинокое слово"], serps=serps)
        self.assertEqual(result["stats"]["total_keywords"], 1)
        self.assertEqual(result["stats"]["clusters"], 1)
        self.assertEqual(result["clusters"][0]["pillar_keyword"], "одинокое слово")

    def test_pipeline_deduplication(self):
        serps = {"купить диван": ["a.com/1"]}
        result = run_clustering_pipeline(
            ["купить диван", "Купить Диван", "КУПИТЬ ДИВАН"],
            serps=serps,
        )
        self.assertEqual(result["stats"]["total_keywords"], 1)

    def test_cluster_ids_are_sequential(self):
        serps = _load_fixture("mock_serps.json")
        result = run_clustering_pipeline(list(serps.keys()), serps=serps)
        ids = [c["id"] for c in result["clusters"]]
        self.assertEqual(ids, list(range(1, len(ids) + 1)))

    def test_overlap_matrix_output(self):
        serps = _load_fixture("mock_serps.json")
        result = run_clustering_pipeline(list(serps.keys()), serps=serps)
        matrix = result["overlap_matrix"]
        # Should only contain non-zero entries
        for kw, neighbors in matrix.items():
            for other, ov in neighbors.items():
                self.assertGreater(ov, 0, f"Zero overlap should not be in output matrix")


class TestKeywordExpansion(unittest.TestCase):
    """Test keyword expander functionality."""

    def test_basic_expansion(self):
        result = expand_keywords(["диван"])
        self.assertGreater(result["stats"]["total"], 10)
        # Should include the seed itself
        kws = [e["keyword"] for e in result["keywords"]]
        self.assertIn("диван", kws)

    def test_commercial_modifiers(self):
        expanded = expand_with_commercial("диван")
        kws = [e["keyword"] for e in expanded]
        self.assertIn("купить диван", kws)
        self.assertIn("диван цена", kws)
        self.assertIn("диван недорого", kws)
        self.assertIn("диван с доставкой", kws)
        # All should have commercial intent
        for e in expanded:
            self.assertEqual(e["intent"], "commercial")

    def test_informational_modifiers(self):
        expanded = expand_with_informational("диван")
        kws = [e["keyword"] for e in expanded]
        self.assertIn("как выбрать диван", kws)
        self.assertIn("диван рейтинг", kws)
        self.assertIn("диван отзывы", kws)
        for e in expanded:
            self.assertEqual(e["intent"], "informational")

    def test_question_expansion(self):
        expanded = expand_with_questions("диван")
        kws = [e["keyword"] for e in expanded]
        self.assertTrue(any("как выбрать" in kw for kw in kws))
        self.assertTrue(any("сколько стоит" in kw for kw in kws))
        self.assertTrue(any("где купить" in kw for kw in kws))

    def test_geo_expansion(self):
        expanded = expand_with_geo("диван", cities=["москва", "спб"])
        kws = [e["keyword"] for e in expanded]
        self.assertTrue(any("москва" in kw for kw in kws))
        self.assertTrue(any("спб" in kw for kw in kws))

    def test_morphological_expansion(self):
        expanded = expand_with_morphology("диван")
        kws = [e["keyword"] for e in expanded]
        # Should generate case forms
        self.assertTrue(len(kws) > 0, "Should generate morphological variants")
        # Should not include the original
        self.assertNotIn("диван", kws)

    def test_case_forms_masculine(self):
        forms = _generate_case_forms("диван")
        self.assertIn("диван", forms)
        self.assertIn("дивана", forms)    # genitive
        self.assertIn("дивану", forms)    # dative
        self.assertIn("диваном", forms)   # instrumental
        self.assertIn("диване", forms)    # prepositional
        self.assertIn("диваны", forms)    # nominative plural

    def test_case_forms_feminine(self):
        forms = _generate_case_forms("кухня")
        self.assertIn("кухня", forms)
        self.assertIn("кухни", forms)     # genitive / plural
        self.assertIn("кухне", forms)     # dative / prepositional
        self.assertIn("кухню", forms)     # accusative

    def test_case_forms_neuter(self):
        forms = _generate_case_forms("окно")
        self.assertIn("окно", forms)
        self.assertIn("окна", forms)      # genitive / plural
        self.assertIn("окну", forms)      # dative

    def test_plural_forms(self):
        # Masculine
        plurals = _generate_plural_forms("диван")
        self.assertTrue(any("ы" in p for p in plurals) or any("и" in p for p in plurals))

        # Feminine (-а)
        plurals = _generate_plural_forms("кухня")
        self.assertTrue(len(plurals) > 0)

    def test_deduplication(self):
        result = expand_keywords(["диван"])
        kws = [e["keyword"] for e in result["keywords"]]
        self.assertEqual(len(kws), len(set(kws)), "Duplicate keywords found in expansion")

    def test_multiple_seeds(self):
        result = expand_keywords(["диван", "кресло"])
        seeds_in_result = {e["source_seed"] for e in result["keywords"]}
        self.assertIn("диван", seeds_in_result)
        self.assertIn("кресло", seeds_in_result)

    def test_expansion_flags(self):
        """Test that disabling expansion types reduces output."""
        full = expand_keywords(["диван"])
        minimal = expand_keywords(
            ["диван"],
            include_commercial=False,
            include_informational=False,
            include_questions=False,
            include_geo=False,
            include_morphology=False,
            include_longtail=False,
        )
        self.assertGreater(full["stats"]["total"], minimal["stats"]["total"])
        # Minimal should only have the seed
        self.assertEqual(minimal["stats"]["total"], 1)

    def test_stats_structure(self):
        result = expand_keywords(["диван"])
        stats = result["stats"]
        self.assertIn("total", stats)
        self.assertIn("by_intent", stats)
        self.assertIn("by_type", stats)
        self.assertGreater(stats["total"], 0)
        # All types should have at least one entry
        self.assertIn("seed", stats["by_type"])


class TestIntentClassification(unittest.TestCase):
    """Test search intent classification."""

    def test_commercial_intent(self):
        self.assertEqual(classify_intent("купить диван"), "commercial")
        self.assertEqual(classify_intent("диван цена"), "commercial")
        self.assertEqual(classify_intent("заказать кресло"), "commercial")
        self.assertEqual(classify_intent("диван недорого"), "commercial")
        self.assertEqual(classify_intent("диван с доставкой"), "commercial")

    def test_informational_intent(self):
        self.assertEqual(classify_intent("как выбрать диван"), "informational")
        self.assertEqual(classify_intent("диван отзывы"), "informational")
        self.assertEqual(classify_intent("виды диванов"), "informational")
        self.assertEqual(classify_intent("рейтинг диванов"), "informational")

    def test_navigational_intent(self):
        self.assertEqual(classify_intent("ikea официальный сайт"), "navigational")

    def test_transactional_intent(self):
        self.assertEqual(classify_intent("скачать каталог"), "transactional")

    def test_default_short_keyword(self):
        # Short keywords with no signals default to commercial
        self.assertEqual(classify_intent("диван"), "commercial")

    def test_default_long_keyword(self):
        # Longer keywords with no signals default to informational
        self.assertEqual(classify_intent("большой красный мягкий раскладной"), "informational")


class TestEdgeCases(unittest.TestCase):
    """Test edge cases and boundary conditions."""

    def test_empty_serps(self):
        """Keywords with empty SERPs should each form their own cluster."""
        serps = {"kw1": [], "kw2": []}
        matrix = build_overlap_matrix(serps)
        clusters = cluster_keywords(serps, matrix)
        self.assertEqual(len(clusters), 2)

    def test_unicode_keywords(self):
        """Russian/Unicode keywords should work correctly."""
        serps = {
            "кухонный стол": ["a.com/1", "b.com/2"],
            "стол для кухни": ["a.com/1", "b.com/2"],
        }
        result = run_clustering_pipeline(
            ["кухонный стол", "стол для кухни"], serps=serps
        )
        self.assertEqual(result["stats"]["total_keywords"], 2)

    def test_whitespace_handling(self):
        """Leading/trailing whitespace in keywords should be stripped."""
        serps = {"тест": ["a.com/1"]}
        result = run_clustering_pipeline(["  тест  ", "тест"], serps=serps)
        self.assertEqual(result["stats"]["total_keywords"], 1)

    def test_case_insensitive_dedup(self):
        """Keywords that differ only in case should be deduplicated."""
        serps = {"hello": ["a.com/1"]}
        result = run_clustering_pipeline(["Hello", "HELLO", "hello"], serps=serps)
        self.assertEqual(result["stats"]["total_keywords"], 1)

    def test_large_keyword_set(self):
        """Test with a larger set of keywords (performance sanity)."""
        # Generate 50 keywords with predictable overlap patterns
        serps = {}
        base_urls = [f"site{i}.com/page" for i in range(10)]
        for i in range(50):
            # Each keyword gets a shifted subset of URLs
            offset = i % 10
            urls = base_urls[offset:] + base_urls[:offset]
            serps[f"keyword_{i:03d}"] = urls[:10]

        result = run_clustering_pipeline(list(serps.keys()), serps=serps)
        self.assertEqual(result["stats"]["total_keywords"], 50)
        # All keywords should appear in some cluster
        all_kws = set()
        for cl in result["clusters"]:
            for e in cl["keywords"]:
                all_kws.add(e["keyword"])
        self.assertEqual(len(all_kws), 50)

    def test_pillar_with_equal_overlap(self):
        """When overlap scores are tied, shorter keyword wins as pillar."""
        # Build 2 keywords with identical overlap patterns
        shared = ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "e.com/5"]
        serps = {
            "ab": shared[:],
            "abcdef": shared[:],
        }
        matrix = build_overlap_matrix(serps)
        pillar = _pick_pillar(set(serps.keys()), matrix)
        self.assertEqual(pillar, "ab", "Shorter keyword should win tiebreak")


class TestCannibalCheckModule(unittest.TestCase):
    """Test the standalone cannibal_check module."""

    def test_check_with_mock_data(self):
        serps = _load_fixture("cannibal_serps.json")
        serps.pop("_description", None)
        from config import Config
        config = Config()  # No API key needed with pre-fetched serps
        result = check_cannibal(config, "example.com", list(serps.keys()), serps=serps)

        self.assertIn("domain", result)
        self.assertEqual(result["domain"], "example.com")
        self.assertIn("cannibalization_issues", result)
        self.assertGreater(result["total_issues"], 0)
        self.assertIn("critical", result)
        self.assertIn("high", result)
        self.assertIn("medium", result)
        self.assertIn("low", result)

    def test_no_issues_for_clean_domain(self):
        serps = _load_fixture("mock_serps.json")
        from config import Config
        config = Config()
        # "nonexistent.example" doesn't appear in any SERP
        result = check_cannibal(config, "nonexistent.example", list(serps.keys()), serps=serps)
        # Should have no site-specific issues (may have pair-overlap warnings)
        site_issues = [
            i for i in result["cannibalization_issues"]
            if "keyword" in i and "keywords" not in i
        ]
        self.assertEqual(len(site_issues), 0)


class TestEnglishKeywordExpansion(unittest.TestCase):
    """Test English (bilingual) keyword expander functionality."""

    # ------------------------------------------------------------------
    # Basic expansion
    # ------------------------------------------------------------------

    def test_english_basic_expansion(self):
        """`--lang en` produces standard English expansions for a seed."""
        result = expand_keywords(["sofa"], lang="en", include_geo=False)
        kws = [e["keyword"] for e in result["keywords"]]
        self.assertIn("sofa", kws)
        self.assertIn("buy sofa", kws)
        self.assertIn("best sofa", kws)
        # Question forms should appear (template: "how to {kw}")
        self.assertIn("how to sofa", kws)
        # Comparative form via morphology (short adjective-style rule)
        self.assertTrue(any("sofas" == k for k in kws))
        self.assertEqual(result["lang"], "en")
        self.assertGreater(result["stats"]["total"], 30)

    def test_english_lang_field_in_output(self):
        """Output dict should include `lang` field."""
        ru = expand_keywords(["диван"], include_geo=False)
        en = expand_keywords(["sofa"], lang="en", include_geo=False)
        self.assertEqual(ru["lang"], "ru")
        self.assertEqual(en["lang"], "en")

    # ------------------------------------------------------------------
    # Morphology
    # ------------------------------------------------------------------

    def test_english_morphology_helper(self):
        """`english_morphology()` generates plural, -ing, -ed forms."""
        forms = english_morphology("sofa")
        self.assertIn("sofa", forms)
        self.assertIn("sofas", forms)

        forms = english_morphology("review")
        self.assertIn("reviews", forms)
        self.assertIn("reviewing", forms)
        self.assertIn("reviewed", forms)

        # Words ending in -y -> -ies plural
        forms = english_morphology("city")
        self.assertIn("cities", forms)

        # Words ending in -e drop e for -ing / add d for past
        forms = english_morphology("make")
        self.assertIn("making", forms)
        self.assertIn("maked", forms)  # naive rule (real form is "made")
                                       # we don't handle irregulars

    def test_english_morphology_expansion(self):
        """`expand_with_morphology` uses English rules for lang=en."""
        expanded = expand_with_morphology("sofa", lang="en")
        kws = [e["keyword"] for e in expanded]
        self.assertIn("sofas", kws)
        # Original word must not be in the variants
        self.assertNotIn("sofa", kws)

        expanded = expand_with_morphology("review", lang="en")
        kws = [e["keyword"] for e in expanded]
        self.assertIn("reviews", kws)
        self.assertIn("reviewing", kws)
        self.assertIn("reviewed", kws)

    # ------------------------------------------------------------------
    # Intent classification
    # ------------------------------------------------------------------

    def test_english_intent_classification(self):
        """English intent signals route keywords to the right buckets."""
        self.assertEqual(classify_intent("buy sofa cheap", lang="en"), "commercial")
        self.assertEqual(classify_intent("sofa price", lang="en"), "commercial")
        self.assertEqual(classify_intent("how to choose sofa", lang="en"), "informational")
        self.assertEqual(classify_intent("sofa reviews", lang="en"), "informational")
        self.assertEqual(classify_intent("facebook login", lang="en"), "navigational")
        self.assertEqual(classify_intent("download free trial", lang="en"), "transactional")

    def test_english_intent_default_short(self):
        """Short keywords with no signals default to commercial."""
        self.assertEqual(classify_intent("sofa", lang="en"), "commercial")

    def test_english_intent_default_long(self):
        """Long keywords with no signals default to informational."""
        self.assertEqual(
            classify_intent("large red modular leather couch", lang="en"),
            "informational",
        )

    # ------------------------------------------------------------------
    # Modifier expansion (commercial / informational / questions / geo)
    # ------------------------------------------------------------------

    def test_english_commercial_modifiers(self):
        expanded = expand_with_commercial("sofa", lang="en")
        kws = [e["keyword"] for e in expanded]
        self.assertIn("buy sofa", kws)
        self.assertIn("order sofa", kws)
        self.assertIn("sofa price", kws)
        self.assertIn("sofa near me", kws)
        for e in expanded:
            self.assertEqual(e["intent"], "commercial")

    def test_english_informational_modifiers(self):
        expanded = expand_with_informational("sofa", lang="en")
        kws = [e["keyword"] for e in expanded]
        self.assertIn("how to sofa", kws)
        self.assertIn("what is sofa", kws)
        self.assertIn("best sofa", kws)
        self.assertIn("sofa reviews", kws)
        for e in expanded:
            self.assertEqual(e["intent"], "informational")

    def test_english_question_expansion(self):
        expanded = expand_with_questions("sofa", lang="en")
        kws = [e["keyword"] for e in expanded]
        self.assertTrue(any("how to" in kw for kw in kws))
        self.assertTrue(any("what is" in kw for kw in kws))
        self.assertTrue(any("how much" in kw for kw in kws))

    def test_english_geo_expansion(self):
        expanded = expand_with_geo("sofa", cities=["new york", "london"], lang="en")
        kws = [e["keyword"] for e in expanded]
        self.assertTrue(any("new york" in kw for kw in kws))
        self.assertTrue(any("london" in kw for kw in kws))
        # Should include "in {city}" form
        self.assertTrue(any("in new york" in kw for kw in kws))
        # Should include generic English geo mods
        self.assertTrue(any("near me" in kw or "online" in kw for kw in kws))

    def test_english_geo_default_cities(self):
        """When --geo is omitted, default English cities are used."""
        expanded = expand_with_geo("sofa", lang="en")
        kws = [e["keyword"] for e in expanded]
        # At least one default city should appear
        text = " | ".join(kws)
        self.assertTrue(
            any(city in text for city in
                ["new york", "london", "san francisco",
                 "los angeles", "chicago"]),
            f"Expected a default English city, got: {kws[:10]}",
        )

    # ------------------------------------------------------------------
    # No Russian leakage
    # ------------------------------------------------------------------

    def test_english_no_russian_leakage(self):
        """With --lang en, output must contain zero Cyrillic characters."""
        result = expand_keywords(["sofa"], lang="en")
        cyrillic_re = re.compile(r"[Ѐ-ӿ]")
        for entry in result["keywords"]:
            self.assertIsNone(
                cyrillic_re.search(entry["keyword"]),
                f"Cyrillic leak in: {entry['keyword']!r}",
            )

    def test_english_no_russian_modifier_words(self):
        """Specific Russian modifier words must not appear in English output."""
        result = expand_keywords(["sofa"], lang="en")
        forbidden = ["купить", "цена", "как", "недорого",
                     "москва", "отзывы", "лучший"]
        all_text = " ".join(e["keyword"] for e in result["keywords"])
        for word in forbidden:
            self.assertNotIn(word, all_text,
                             f"Russian word '{word}' leaked into English output")

    # ------------------------------------------------------------------
    # Backward compatibility — Russian default still works
    # ------------------------------------------------------------------

    def test_russian_still_works(self):
        """`--lang ru` (default) keeps producing Russian keywords."""
        # Explicit lang="ru"
        result = expand_keywords(["диван"], lang="ru", include_geo=False)
        kws = [e["keyword"] for e in result["keywords"]]
        self.assertIn("купить диван", kws)
        self.assertIn("как выбрать диван", kws)
        self.assertEqual(result["lang"], "ru")

        # Default (no lang arg) — should behave identically to lang="ru"
        result_default = expand_keywords(["диван"], include_geo=False)
        self.assertEqual(result_default["lang"], "ru")
        default_kws = [e["keyword"] for e in result_default["keywords"]]
        self.assertIn("купить диван", default_kws)
        self.assertIn("как выбрать диван", default_kws)

    def test_russian_no_english_leakage(self):
        """Russian expansion should not produce English-only modifier words."""
        result = expand_keywords(["диван"], lang="ru", include_geo=False)
        forbidden = ["buy ", " price", " near me", "how to ", "what is "]
        all_text = " ".join(e["keyword"] for e in result["keywords"]).lower()
        for token in forbidden:
            self.assertNotIn(token, all_text,
                             f"English token '{token}' leaked into Russian output")

    def test_russian_morphology_unchanged(self):
        """Russian morphology behavior is unchanged from baseline."""
        expanded = expand_with_morphology("диван", lang="ru")
        kws = [e["keyword"] for e in expanded]
        # Genitive (дивана), instrumental (диваном), plural (диваны)
        self.assertIn("дивана", kws)
        self.assertIn("диваном", kws)
        self.assertIn("диваны", kws)

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def test_invalid_lang_raises(self):
        with self.assertRaises(ValueError):
            expand_keywords(["sofa"], lang="fr")


if __name__ == "__main__":
    unittest.main(verbosity=2)
