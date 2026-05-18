"""End-to-end tests for the full Yandex SEO pipeline.

Tests the complete flow: keywords -> SERP overlap -> clustering -> brief -> scoring.
All tests use mock SERP data from fixtures (no live API calls).
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Set

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))

from serp_cluster import (
    build_overlap_matrix,
    classify_overlap,
    cluster_keywords,
    compute_overlap,
    detect_cannibalization,
    find_crosslinks,
    run_clustering_pipeline,
    _normalize_url,
)
from content_score import score_content, keyword_density


# ---------------------------------------------------------------------------
# Test 1: Full pipeline — Keyword Expansion -> Clustering -> Brief -> Article
# ---------------------------------------------------------------------------

@pytest.mark.e2e
class TestFullPipeline:

    def test_full_pipeline_with_mocks(self, all_serp_urls, good_article, sample_brief):
        """Full pipeline: seed keyword -> clusters -> brief check -> article score."""
        # 1. Start with seed keywords (simulating expansion from "купить диван")
        seed_keywords = [
            "купить диван",
            "купить диван недорого",
            "купить диван в москве",
        ]

        # 2. Build SERP data dict (pre-fetched from fixtures)
        serps = {kw: all_serp_urls[kw] for kw in seed_keywords}

        # 3. Run clustering pipeline
        result = run_clustering_pipeline(
            keywords=seed_keywords,
            serps=serps,
        )

        # 4. Verify clusters exist
        assert result["stats"]["total_keywords"] == 3
        assert result["stats"]["clusters"] >= 1

        # 5. Verify all keywords are assigned to exactly one cluster
        assigned_keywords: Set[str] = set()
        for cluster in result["clusters"]:
            for kw_entry in cluster["keywords"]:
                kw = kw_entry["keyword"]
                assert kw not in assigned_keywords, f"Keyword '{kw}' assigned to multiple clusters"
                assigned_keywords.add(kw)
        assert assigned_keywords == set(seed_keywords)

        # 6. Verify each cluster has a pillar
        for cluster in result["clusters"]:
            pillar_entries = [e for e in cluster["keywords"] if e["role"] == "pillar"]
            assert len(pillar_entries) == 1, f"Cluster {cluster['id']} has {len(pillar_entries)} pillars"

        # 7. Verify the brief has required sections
        assert "required_sections" in sample_brief
        assert len(sample_brief["required_sections"]) >= 3
        assert "target_keyword_density" in sample_brief

        # 8. Score article against brief
        score_result = score_content(
            markdown=good_article,
            keyword="купить диван",
            target_word_count=sample_brief.get("target_word_count", 1500),
            brief=sample_brief,
        )

        # 9. Good article should score reasonably well
        assert score_result["total_score"] >= 40
        assert score_result["word_count"] > 800

        # 10. Score breakdown should be complete
        assert all(cat in score_result["breakdown"]
                   for cat in ["content", "keywords", "structure", "readability", "seo_onpage"])

    def test_sofa_keywords_cluster_together(self, all_serp_urls):
        """Sofa-related keywords should end up in the same cluster."""
        sofa_keywords = ["купить диван", "купить диван недорого", "купить диван в москве"]
        serps = {kw: all_serp_urls[kw] for kw in sofa_keywords}

        result = run_clustering_pipeline(keywords=sofa_keywords, serps=serps)

        # All sofa keywords should be in a single cluster (high overlap)
        assert result["stats"]["clusters"] == 1

    def test_unrelated_keywords_separate_clusters(self, all_serp_urls):
        """Sofa and borsch keywords should end up in different clusters."""
        keywords = ["купить диван", "рецепт борща"]
        serps = {kw: all_serp_urls[kw] for kw in keywords}

        result = run_clustering_pipeline(keywords=keywords, serps=serps)

        # They should be in separate clusters
        assert result["stats"]["clusters"] == 2

    def test_pillar_is_broadest_keyword(self, all_serp_urls):
        """Pillar should be the keyword with highest average overlap."""
        sofa_keywords = ["купить диван", "купить диван недорого", "купить диван в москве"]
        serps = {kw: all_serp_urls[kw] for kw in sofa_keywords}

        result = run_clustering_pipeline(keywords=sofa_keywords, serps=serps)

        for cluster in result["clusters"]:
            pillar = cluster["pillar_keyword"]
            # Pillar should have high overlap with most keywords in cluster
            other_kws = [e["keyword"] for e in cluster["keywords"] if e["role"] == "spoke"]
            if other_kws:
                matrix = build_overlap_matrix(serps)
                pillar_overlaps = [matrix.get(pillar, {}).get(kw, 0) for kw in other_kws]
                avg_overlap = sum(pillar_overlaps) / len(pillar_overlaps)
                assert avg_overlap >= 2, f"Pillar '{pillar}' has low avg overlap: {avg_overlap}"


# ---------------------------------------------------------------------------
# Test 2: Cannibalization detection
# ---------------------------------------------------------------------------

@pytest.mark.e2e
class TestCannibalizationDetection:

    def test_site_cannibalization_detected(self, all_serp_urls):
        """Detect when multiple pages from same domain appear in top-10."""
        # Create mock SERPs where divan.ru appears multiple times
        serps = {
            "купить диван": [
                "divan.ru/category/divany",
                "divan.ru/divany-uglovye",
                "divan.ru/divany-pryamye",
                "hoff.ru/catalog/divany/",
                "ikea.com/ru/ru/cat/divany-fu003/",
            ]
        }
        matrix = build_overlap_matrix(serps)
        warnings = detect_cannibalization(serps, matrix, site="divan.ru")

        # Should detect divan.ru appearing 3 times
        site_warnings = [w for w in warnings if "keyword" in w and w.get("severity") in ("CRITICAL", "HIGH")]
        assert len(site_warnings) >= 1
        assert site_warnings[0]["severity"] == "CRITICAL"  # 3 pages = CRITICAL

    def test_severity_classification(self):
        """Verify CRITICAL vs HIGH severity based on competing page count."""
        # 3+ pages = CRITICAL
        serps_3 = {
            "тест": [
                "example.com/page1",
                "example.com/page2",
                "example.com/page3",
                "other.com/page",
            ]
        }
        matrix = build_overlap_matrix(serps_3)
        warnings = detect_cannibalization(serps_3, matrix, site="example.com")
        site_w = [w for w in warnings if w.get("severity") == "CRITICAL"]
        assert len(site_w) == 1

        # 2 pages = HIGH
        serps_2 = {
            "тест": [
                "example.com/page1",
                "example.com/page2",
                "other.com/page",
                "another.com/page",
            ]
        }
        matrix2 = build_overlap_matrix(serps_2)
        warnings2 = detect_cannibalization(serps_2, matrix2, site="example.com")
        site_w2 = [w for w in warnings2 if w.get("severity") == "HIGH"]
        assert len(site_w2) == 1

    def test_high_overlap_cannibalization_risk(self, all_serp_urls):
        """Keywords with 7+ overlap should be flagged as cannibalization risk."""
        serps = {
            "kw1": ["url1", "url2", "url3", "url4", "url5", "url6", "url7", "url8", "url9", "url10"],
            "kw2": ["url1", "url2", "url3", "url4", "url5", "url6", "url7", "url8", "other1", "other2"],
        }
        matrix = build_overlap_matrix(serps)
        warnings = detect_cannibalization(serps, matrix)

        pair_warnings = [w for w in warnings if "keywords" in w]
        assert len(pair_warnings) >= 1
        assert pair_warnings[0]["overlap"] >= 7

    def test_recommendations_are_actionable(self, all_serp_urls):
        """Cannibalization warnings should have non-empty recommendations."""
        serps = {
            "тест1": ["example.com/a", "example.com/b", "other.com/c"],
        }
        matrix = build_overlap_matrix(serps)
        warnings = detect_cannibalization(serps, matrix, site="example.com")

        for w in warnings:
            assert "recommendation" in w
            assert len(w["recommendation"]) > 20


# ---------------------------------------------------------------------------
# Test 3: Cluster plan consistency
# ---------------------------------------------------------------------------

@pytest.mark.e2e
class TestClusterPlanConsistency:

    def test_every_keyword_assigned_once(self, all_serp_urls):
        """Every keyword should be in exactly one cluster."""
        keywords = list(all_serp_urls.keys())
        result = run_clustering_pipeline(keywords=keywords, serps=all_serp_urls)

        assigned: Dict[str, int] = {}
        for cluster in result["clusters"]:
            for entry in cluster["keywords"]:
                kw = entry["keyword"]
                assert kw not in assigned, f"'{kw}' is in cluster {assigned[kw]} AND {cluster['id']}"
                assigned[kw] = cluster["id"]

        for kw in keywords:
            assert kw in assigned, f"Keyword '{kw}' not assigned to any cluster"

    def test_merge_candidates_within_same_cluster(self, all_serp_urls):
        """Merge candidates should only appear between keywords in the same cluster."""
        keywords = list(all_serp_urls.keys())
        result = run_clustering_pipeline(keywords=keywords, serps=all_serp_urls)

        for cluster in result["clusters"]:
            cluster_kws = {e["keyword"] for e in cluster["keywords"]}
            for merge in cluster["merge_candidates"]:
                for kw in merge["keywords"]:
                    assert kw in cluster_kws, \
                        f"Merge candidate '{kw}' not in cluster {cluster['id']}"

    def test_internal_links_bidirectional(self, all_serp_urls):
        """Internal links between hub and spoke should be bidirectional."""
        keywords = ["купить диван", "купить диван недорого", "купить диван в москве"]
        serps = {kw: all_serp_urls[kw] for kw in keywords}
        result = run_clustering_pipeline(keywords=keywords, serps=serps)

        for cluster in result["clusters"]:
            links = cluster["internal_links"]
            # For each hub->spoke, there should be a spoke->hub
            hub_to_spoke = {(l["from"], l["to"]) for l in links if l["type"] == "hub_to_spoke"}
            spoke_to_hub = {(l["from"], l["to"]) for l in links if l["type"] == "spoke_to_hub"}

            for frm, to in hub_to_spoke:
                assert (to, frm) in spoke_to_hub, \
                    f"Missing reverse link: {to} -> {frm}"

    def test_pillar_has_highest_breadth(self, all_serp_urls):
        """Pillar keyword should have highest average overlap within its cluster."""
        keywords = ["купить диван", "купить диван недорого", "купить диван в москве"]
        serps = {kw: all_serp_urls[kw] for kw in keywords}
        matrix = build_overlap_matrix(serps)
        result = run_clustering_pipeline(keywords=keywords, serps=serps)

        for cluster in result["clusters"]:
            if len(cluster["keywords"]) <= 1:
                continue
            pillar = cluster["pillar_keyword"]
            kw_list = [e["keyword"] for e in cluster["keywords"]]

            def avg_overlap(kw):
                others = [k for k in kw_list if k != kw]
                if not others:
                    return 0
                return sum(matrix.get(kw, {}).get(o, 0) for o in others) / len(others)

            pillar_avg = avg_overlap(pillar)
            for entry in cluster["keywords"]:
                if entry["keyword"] != pillar:
                    other_avg = avg_overlap(entry["keyword"])
                    # Pillar should have highest or equal avg overlap
                    # (allow tie — tiebreaker is keyword length)
                    assert pillar_avg >= other_avg - 0.01, \
                        f"Pillar '{pillar}' (avg={pillar_avg:.2f}) < '{entry['keyword']}' (avg={other_avg:.2f})"

    def test_no_contradictions_merge_vs_separate(self, all_serp_urls):
        """Keywords that are merge candidates should NOT be in separate clusters."""
        keywords = list(all_serp_urls.keys())
        result = run_clustering_pipeline(keywords=keywords, serps=all_serp_urls)
        matrix = result["overlap_matrix"]

        # Collect all pairs with overlap >= 7 (MERGE threshold)
        kw_to_cluster: Dict[str, int] = {}
        for cluster in result["clusters"]:
            for entry in cluster["keywords"]:
                kw_to_cluster[entry["keyword"]] = cluster["id"]

        for kw_a, neighbors in matrix.items():
            for kw_b, overlap in neighbors.items():
                if overlap >= 7:
                    cl_a = kw_to_cluster.get(kw_a)
                    cl_b = kw_to_cluster.get(kw_b)
                    if cl_a is not None and cl_b is not None:
                        assert cl_a == cl_b, \
                            f"MERGE-level keywords '{kw_a}' and '{kw_b}' (overlap={overlap}) " \
                            f"are in different clusters ({cl_a} vs {cl_b})"


# ---------------------------------------------------------------------------
# Test 4: Content quality scoring
# ---------------------------------------------------------------------------

@pytest.mark.e2e
class TestContentScoring:

    def test_good_article_high_score(self, good_article):
        """Well-written article should score >50."""
        result = score_content(good_article, "купить диван")
        assert result["total_score"] >= 50

    def test_bad_article_keyword_stuffing(self, bad_article):
        """Article with keyword stuffing should have low keyword score."""
        result = score_content(bad_article, "купить диван")
        # Keyword density should be abnormally high
        density = result["keyword_density"]["primary"]
        kw_score = result["breakdown"]["keywords"]["score"]
        # Either density is flagged or score is low
        assert density > 3.5 or kw_score < 80

    def test_bad_article_skipped_headings(self, bad_article):
        """Article with skipped headings should have low structure score."""
        result = score_content(bad_article, "купить диван")
        assert result["breakdown"]["structure"]["details"]["hierarchy_valid"] is False

    def test_bad_article_too_short(self, bad_article):
        """Short article should have low content score."""
        result = score_content(bad_article, "купить диван", target_word_count=1500)
        content_score = result["breakdown"]["content"]["score"]
        assert content_score < 60

    def test_no_keyword_in_title(self):
        """Article without keyword in H1 should lose on-page SEO points."""
        md = "# Мебель для дома\n\nКупить диван в нашем магазине. " * 20
        result = score_content(md, "ноутбук")
        assert result["breakdown"]["seo_onpage"]["details"].get("keyword_in_h1") is False

    def test_score_breakdown_sums_correctly(self, good_article):
        """Sum of earned points should equal total score."""
        result = score_content(good_article, "купить диван")
        earned_sum = sum(cat["earned"] for cat in result["breakdown"].values())
        assert abs(earned_sum - result["total_score"]) <= 2  # Allow rounding


# ---------------------------------------------------------------------------
# Test 5: SERP Overlap Matrix
# ---------------------------------------------------------------------------

@pytest.mark.e2e
class TestSERPOverlapMatrix:

    def test_overlap_symmetric(self, all_serp_urls):
        """overlap(A, B) == overlap(B, A)."""
        matrix = build_overlap_matrix(all_serp_urls)
        keywords = list(all_serp_urls.keys())
        for i, kw_a in enumerate(keywords):
            for j in range(i + 1, len(keywords)):
                kw_b = keywords[j]
                ab = matrix.get(kw_a, {}).get(kw_b, 0)
                ba = matrix.get(kw_b, {}).get(kw_a, 0)
                assert ab == ba, f"Asymmetric overlap: {kw_a}<->{kw_b}: {ab} vs {ba}"

    def test_self_overlap_is_full(self, all_serp_urls):
        """overlap(A, A) should equal the number of URLs."""
        for kw, urls in all_serp_urls.items():
            overlap = compute_overlap(urls, urls)
            assert overlap == len(urls), f"Self-overlap for '{kw}': {overlap} != {len(urls)}"

    def test_unrelated_serps_zero_overlap(self, all_serp_urls):
        """Sofa and borsch SERPs should have 0 overlap."""
        overlap = compute_overlap(
            all_serp_urls["купить диван"],
            all_serp_urls["рецепт борща"],
        )
        assert overlap == 0, f"Unexpected overlap between sofa and borsch: {overlap}"

    def test_related_serps_high_overlap(self, all_serp_urls):
        """Sofa and cheap sofa SERPs should have significant overlap."""
        overlap = compute_overlap(
            all_serp_urls["купить диван"],
            all_serp_urls["купить диван недорого"],
        )
        # Based on fixture data, ~7 URLs overlap
        assert overlap >= 5, f"Expected high overlap for related keywords, got {overlap}"

    def test_partial_overlap_correct_count(self):
        """Manually verify overlap count with known data."""
        urls_a = ["a.com/1", "b.com/2", "c.com/3", "d.com/4", "e.com/5"]
        urls_b = ["a.com/1", "b.com/2", "f.com/6", "g.com/7", "h.com/8"]
        assert compute_overlap(urls_a, urls_b) == 2

    def test_empty_serps_zero_overlap(self):
        """Empty SERP lists should have 0 overlap."""
        assert compute_overlap([], []) == 0
        assert compute_overlap(["a.com"], []) == 0
        assert compute_overlap([], ["a.com"]) == 0

    def test_classify_overlap_thresholds(self):
        """Verify overlap classification at boundary values."""
        assert classify_overlap(10) == "MERGE"
        assert classify_overlap(7) == "MERGE"
        assert classify_overlap(6) == "CLUSTER"
        assert classify_overlap(4) == "CLUSTER"
        assert classify_overlap(3) == "CROSSLINK"
        assert classify_overlap(2) == "CROSSLINK"
        assert classify_overlap(1) == "SEPARATE"
        assert classify_overlap(0) == "SEPARATE"

    def test_matrix_completeness(self, all_serp_urls):
        """Matrix should contain entries for all keyword pairs."""
        matrix = build_overlap_matrix(all_serp_urls)
        keywords = list(all_serp_urls.keys())
        for kw in keywords:
            assert kw in matrix, f"Missing matrix entry for '{kw}'"


# ---------------------------------------------------------------------------
# Bonus: Crosslinks
# ---------------------------------------------------------------------------

@pytest.mark.e2e
class TestCrosslinks:

    def test_crosslinks_between_different_clusters(self, all_serp_urls):
        """Crosslinks should only connect keywords in DIFFERENT clusters."""
        keywords = list(all_serp_urls.keys())
        result = run_clustering_pipeline(keywords=keywords, serps=all_serp_urls)

        kw_to_cluster: Dict[str, int] = {}
        for cluster in result["clusters"]:
            for entry in cluster["keywords"]:
                kw_to_cluster[entry["keyword"]] = cluster["id"]

        for cl in result["crosslinks"]:
            assert cl["from_cluster"] != cl["to_cluster"], \
                f"Crosslink within same cluster: {cl}"

    def test_crosslinks_overlap_in_range(self, all_serp_urls):
        """Crosslinks should have overlap in CROSSLINK range (2-3)."""
        keywords = list(all_serp_urls.keys())
        result = run_clustering_pipeline(keywords=keywords, serps=all_serp_urls)

        for cl in result["crosslinks"]:
            assert 2 <= cl["overlap"] <= 3, \
                f"Crosslink overlap {cl['overlap']} outside range 2-3"
