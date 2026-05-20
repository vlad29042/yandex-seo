#!/usr/bin/env python3
"""End-to-end user scenario tests for Yandex SEO tools.

These tests simulate real user workflows by calling CLI scripts via subprocess,
chaining outputs between scripts, and verifying file outputs — exactly as a
real user would interact with the tools from a terminal.

All tests use mock/fixture data so no API key is required.
"""

import json
import os
import pathlib
import subprocess
import sys

import pytest

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
SCRIPTS = PROJECT_ROOT / "scripts"
FIXTURES = PROJECT_ROOT / "tests" / "fixtures"


# ---------------------------------------------------------------------------
# Scenario 1: Cluster workflow for a furniture store
# ---------------------------------------------------------------------------

class TestUserScenario_ClusterWorkflow:
    """
    User story: Valeriy wants to build an SEO cluster for his furniture store.
    He starts with a seed keyword, expands it, clusters via SERP data, and scores content.
    """

    def test_step1_expand_seed_keyword(self, tmp_path):
        """Step 1: Expand 'kupit divan' into 20+ keywords."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "купить диван", "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert len(data["keywords"]) >= 20
        # Save for potential next step
        kw_file = tmp_path / "keywords.json"
        kw_file.write_text(json.dumps(
            {"keywords": [k["keyword"] for k in data["keywords"][:15]]}
        ))
        # Verify keywords are relevant
        keywords = [k["keyword"] for k in data["keywords"]]
        assert any("диван" in kw for kw in keywords)
        assert any("купить" in kw for kw in keywords)

    def test_step2_cluster_from_fixture_serps(self, tmp_path):
        """Step 2: Cluster keywords using fixture SERP data via Python import."""
        # We call clustering via subprocess using a Python inline script
        # that loads fixtures as mock SERPs — simulating the pipeline
        # without needing an API key.
        script = f"""
import sys, json
sys.path.insert(0, '{SCRIPTS}')
from serp_cluster import run_clustering_pipeline

sofa = json.load(open('{FIXTURES / "serp_results_sofa.json"}'))
cheap = json.load(open('{FIXTURES / "serp_results_sofa_cheap.json"}'))
msk = json.load(open('{FIXTURES / "serp_results_sofa_moscow.json"}'))
borsch = json.load(open('{FIXTURES / "serp_results_borsch.json"}'))

serps = {{
    "купить диван": [r["url"] for r in sofa["results"]],
    "купить диван недорого": [r["url"] for r in cheap["results"]],
    "купить диван в москве": [r["url"] for r in msk["results"]],
    "рецепт борща": [r["url"] for r in borsch["results"]],
}}

result = run_clustering_pipeline(list(serps.keys()), serps=serps)
out = '{tmp_path / "cluster_plan.json"}'
with open(out, "w") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
print(json.dumps(result, ensure_ascii=False))
"""
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)

        # Verify cluster structure
        assert "clusters" in data
        assert len(data["clusters"]) >= 2  # sofa cluster + borsch separate

        # Sofa keywords should cluster together, borsch separate
        sofa_cluster = None
        borsch_cluster = None
        for c in data["clusters"]:
            kws = [k["keyword"] for k in c["keywords"]]
            if "купить диван" in kws:
                sofa_cluster = c
            if "рецепт борща" in kws:
                borsch_cluster = c

        assert sofa_cluster is not None, "Expected a cluster containing 'купить диван'"
        assert borsch_cluster is not None, "Expected a cluster containing 'рецепт борща'"
        assert sofa_cluster["id"] != borsch_cluster["id"], "Sofa and borsch must be in different clusters"

        # Sofa cluster should have internal links (multiple keywords)
        if len(sofa_cluster["keywords"]) > 1:
            assert len(sofa_cluster.get("internal_links", [])) > 0

        # Verify output file was created
        assert (tmp_path / "cluster_plan.json").exists()

    def test_step3_score_existing_article(self):
        """Step 3: Score the good sample article against target keyword."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "content_score.py"),
                str(FIXTURES / "sample_article_good.md"),
                "--keyword", "купить диван", "--json",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert data["total_score"] > 50  # good article should score well
        assert data["word_count"] > 500
        assert "breakdown" in data
        expected_categories = ["content", "keywords", "structure", "readability", "seo_onpage"]
        assert all(cat in data["breakdown"] for cat in expected_categories)


# ---------------------------------------------------------------------------
# Scenario 2: Cannibalization check
# ---------------------------------------------------------------------------

class TestUserScenario_CannibalizationCheck:
    """
    User story: Valeriy checks his site for keyword cannibalization.
    """

    def test_detect_cannibalization_via_cluster(self, tmp_path):
        """Full flow: load fixture SERPs with cannibalization -> detect warnings."""
        script = f"""
import sys, json
sys.path.insert(0, '{SCRIPTS}')
from serp_cluster import run_clustering_pipeline

with open('{FIXTURES / "cannibal_serps.json"}') as f:
    serps = json.load(f)
serps.pop("_description", None)

result = run_clustering_pipeline(list(serps.keys()), serps=serps, site="example.com")
print(json.dumps(result, ensure_ascii=False))
"""
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)

        # Must detect cannibalization
        warnings = data.get("cannibalization_warnings", [])
        assert len(warnings) > 0, "Expected cannibalization warnings for example.com"

        # Check severity levels exist
        severities = set()
        for w in warnings:
            if "severity" in w:
                severities.add(w["severity"])
            elif "risk" in w:
                severities.add(w["risk"])
        assert len(severities) > 0, "Expected severity/risk fields in warnings"

        # Each warning must have recommendation
        for w in warnings:
            assert "recommendation" in w
            assert len(w["recommendation"]) > 10


# ---------------------------------------------------------------------------
# Scenario 3: Full content creation cycle
# ---------------------------------------------------------------------------

class TestUserScenario_FullContentCycle:
    """
    User story: Complete cycle from seed keyword to content scoring,
    comparing good vs bad articles.
    """

    def test_full_content_creation_cycle(self):
        """Complete cycle: expand keywords, classify intents, score articles."""

        # Step 1: Expand seed
        expand_result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "купить диван", "--no-geo", "--no-morphology",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert expand_result.returncode == 0, f"stderr: {expand_result.stderr}"
        expanded = json.loads(expand_result.stdout)
        assert len(expanded["keywords"]) > 10

        # Step 2: Verify intent classification
        intents = {k["intent"] for k in expanded["keywords"]}
        assert "commercial" in intents  # "купить диван" is commercial

        # Step 3: Filter commercial keywords only
        commercial_kws = [k for k in expanded["keywords"] if k["intent"] == "commercial"]
        assert len(commercial_kws) > 5

        # Step 4: Score the good article
        score_result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "content_score.py"),
                str(FIXTURES / "sample_article_good.md"),
                "--keyword", "купить диван", "--json",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert score_result.returncode == 0, f"stderr: {score_result.stderr}"
        score_data = json.loads(score_result.stdout)

        # Step 5: Score the bad article
        bad_score_result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "content_score.py"),
                str(FIXTURES / "sample_article_bad.md"),
                "--keyword", "купить диван", "--json",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert bad_score_result.returncode == 0, f"stderr: {bad_score_result.stderr}"
        bad_data = json.loads(bad_score_result.stdout)

        # Good article MUST score higher than bad
        assert score_data["total_score"] > bad_data["total_score"], (
            f"Good article ({score_data['total_score']}) should score higher "
            f"than bad article ({bad_data['total_score']})"
        )

        # Bad article must have more issues
        assert len(bad_data["issues"]) > len(score_data["issues"])

        # Bad article must flag keyword stuffing or high density
        stuffing_issues = [
            i for i in bad_data["issues"]
            if "stuffing" in i["message"].lower() or "density" in i["message"].lower()
        ]
        assert len(stuffing_issues) > 0, (
            f"Expected keyword stuffing/density issues in bad article, got: "
            f"{[i['message'] for i in bad_data['issues']]}"
        )


# ---------------------------------------------------------------------------
# Scenario 4: SERP comparison of two keywords
# ---------------------------------------------------------------------------

class TestUserScenario_SERPComparison:
    """
    User story: Compare two keywords' SERPs to decide merge vs separate.
    """

    def test_compare_related_keywords_via_cli(self):
        """Related keywords (sofa + sofa cheap) should get 'cluster' or 'merge'."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "serp_parser.py"), "compare",
                str(FIXTURES / "serp_results_sofa.json"),
                str(FIXTURES / "serp_results_sofa_cheap.json"),
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert data["url_overlap"] >= 3
        assert data["recommendation"] in ("merge", "cluster")
        assert len(data["overlap_urls"]) > 0

    def test_compare_unrelated_keywords_via_cli(self):
        """Unrelated keywords (sofa vs borsch) should get 'separate'."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "serp_parser.py"), "compare",
                str(FIXTURES / "serp_results_sofa.json"),
                str(FIXTURES / "serp_results_borsch.json"),
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert data["url_overlap"] == 0
        assert data["recommendation"] == "separate"

    def test_compare_geo_variant_via_cli(self):
        """Geo-variant (sofa vs sofa moscow) should have moderate overlap."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "serp_parser.py"), "compare",
                str(FIXTURES / "serp_results_sofa.json"),
                str(FIXTURES / "serp_results_sofa_moscow.json"),
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert data["url_overlap"] >= 2  # some overlap expected


# ---------------------------------------------------------------------------
# Scenario 5: Keyword expansion with different parameters
# ---------------------------------------------------------------------------

class TestUserScenario_KeywordExpansion:
    """
    User story: Expand keywords with different strategies.
    """

    def test_expansion_with_geo(self):
        """Add geo modifiers for local SEO."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "доставка пиццы", "--geo", "москва", "спб",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        keywords = [k["keyword"] for k in data["keywords"]]
        assert any("москва" in kw.lower() for kw in keywords)
        assert any("спб" in kw.lower() or "петербург" in kw.lower() for kw in keywords)

    def test_expansion_commercial_only(self):
        """Filter to commercial keywords only."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "ноутбук",
                "--no-informational", "--no-questions", "--no-geo",
                "--no-morphology", "--no-longtail",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        # Should still have commercial modifiers
        keywords = [k["keyword"] for k in data["keywords"]]
        assert any("купить" in kw for kw in keywords)
        assert any("цена" in kw for kw in keywords)

    def test_multiple_seeds(self):
        """Multiple seed keywords should produce results for both."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "диван", "кресло", "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        keywords = [k["keyword"] for k in data["keywords"]]
        has_divan = any("диван" in kw for kw in keywords)
        has_kreslo = any("кресло" in kw for kw in keywords)
        assert has_divan and has_kreslo


# ---------------------------------------------------------------------------
# Scenario 6: Graceful error handling
# ---------------------------------------------------------------------------

class TestUserScenario_ErrorHandling:
    """
    User story: What happens when things go wrong --
    missing API keys, nonexistent files, empty input.
    """

    def test_search_without_api_key(self):
        """Search should return error JSON or exit with non-zero, not crash with traceback."""
        env = {k: v for k, v in os.environ.items()}
        env["YANDEX_SEARCH_API_KEY"] = ""
        env["YANDEX_FOLDER_ID"] = ""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "yandex_search.py"),
                "web", "тест", "--region", "ru",
            ],
            capture_output=True, text=True, env=env, timeout=30,
        )
        # Should output JSON error (on stdout or stderr), not a raw traceback
        output = result.stdout.strip() or result.stderr.strip()
        # Verify it's parseable JSON with an error field
        data = json.loads(output)
        assert "error" in data or "message" in data

    def test_cluster_without_api_key(self):
        """Cluster should return JSON error when no API key configured."""
        env = {k: v for k, v in os.environ.items()}
        env["YANDEX_SEARCH_API_KEY"] = ""
        env["YANDEX_FOLDER_ID"] = ""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "serp_cluster.py"),
            ],
            input='{"keywords": ["тест"]}',
            capture_output=True, text=True, env=env, timeout=30,
        )
        output = result.stdout.strip() or result.stderr.strip()
        data = json.loads(output)
        assert "error" in data or "message" in data

    def test_cannibal_without_api_key(self):
        """Cannibal check should return JSON error when no API key configured."""
        env = {k: v for k, v in os.environ.items()}
        env["YANDEX_SEARCH_API_KEY"] = ""
        env["YANDEX_FOLDER_ID"] = ""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "cannibal_check.py"),
                "--domain", "test.ru", "--keywords", "тест",
            ],
            capture_output=True, text=True, env=env, timeout=30,
        )
        output = result.stdout.strip() or result.stderr.strip()
        data = json.loads(output)
        assert "error" in data or "message" in data

    def test_content_score_nonexistent_file(self):
        """Score nonexistent file should error gracefully."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "content_score.py"),
                "/tmp/does_not_exist_12345.md", "--keyword", "тест",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode != 0
        combined = (result.stderr + result.stdout).lower()
        assert "error" in combined or "not found" in combined

    def test_expander_empty_seed(self):
        """Empty seed should still work without crashing."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "", "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        # Should not crash
        assert result.returncode == 0


# ---------------------------------------------------------------------------
# Scenario 7: Output file creation
# ---------------------------------------------------------------------------

class TestUserScenario_FileOutputs:
    """
    User story: Scripts should save results to files when --output is given.
    """

    def test_expander_saves_to_file(self, tmp_path):
        """Keyword expander writes valid JSON to --output file."""
        output_file = tmp_path / "expanded.json"
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "seo", "--output", str(output_file), "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        assert output_file.exists(), f"Output file was not created at {output_file}"
        data = json.loads(output_file.read_text())
        assert "keywords" in data
        assert len(data["keywords"]) > 5

    def test_content_score_human_readable(self):
        """Without --json flag, output should be human-readable."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "content_score.py"),
                str(FIXTURES / "sample_article_good.md"),
                "--keyword", "купить диван",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        output = result.stdout
        # Should contain score-related text, not raw JSON
        assert "Score" in output or "score" in output or "/" in output or "Grade" in output


# ---------------------------------------------------------------------------
# Scenario 8: SERP parser sub-commands
# ---------------------------------------------------------------------------

class TestUserScenario_SERPParserCommands:
    """
    User story: Analyze SERP results using different parser sub-commands.
    """

    def test_analyze_command(self):
        """Full SERP analysis via 'analyze' sub-command."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "serp_parser.py"), "analyze",
                str(FIXTURES / "serp_results_sofa.json"),
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert data["query"] == "купить диван"
        assert data["result_count"] == 10
        assert "top_domains" in data
        assert "features" in data

    def test_domains_command(self):
        """Domain frequency analysis via 'domains' sub-command."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "serp_parser.py"), "domains",
                str(FIXTURES / "serp_results_sofa.json"),
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert "domains" in data
        assert "divan.ru" in data["domains"]

    def test_features_command(self):
        """Feature detection via 'features' sub-command."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "serp_parser.py"), "features",
                str(FIXTURES / "serp_results_sofa.json"),
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert "features" in data
        features = data["features"]
        assert "features" in features  # nested features dict


# ---------------------------------------------------------------------------
# Scenario 9: Bilingual workflow — English (--lang en)
# ---------------------------------------------------------------------------

class TestUserScenario_EnglishWorkflow:
    """
    User story: Valeriy wants to build SEO content for English market.
    He uses --lang en to switch from Russian to English mode.
    Full parity expected: same features, English content/output.
    """

    def test_english_keyword_expansion(self):
        """Expand English seed keyword."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "sofa", "--lang", "en", "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert data["lang"] == "en"
        keywords = [k["keyword"] for k in data["keywords"]]
        # English modifiers present
        assert any("buy" in kw for kw in keywords), "Missing 'buy' modifier"
        assert any("best" in kw or "top" in kw for kw in keywords), "Missing best/top modifier"
        # No Russian leakage
        for kw in keywords:
            assert not any(ord(c) >= 0x0400 and ord(c) <= 0x04FF for c in kw), \
                f"Found Cyrillic in EN keyword: {kw}"

    def test_english_intent_classification(self):
        """English keywords get correct intent classification."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "buy sofa cheap", "--lang", "en", "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0
        data = json.loads(result.stdout)
        # Seed itself should be commercial
        seed_kw = next((k for k in data["keywords"] if k["keyword"] == "buy sofa cheap"), None)
        assert seed_kw is not None
        assert seed_kw["intent"] == "commercial"

    def test_english_content_scoring(self):
        """Score English article with English keyword."""
        fixture = FIXTURES / "sample_article_good_en.md"
        if not fixture.exists():
            pytest.skip("English fixture not built yet")
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "content_score.py"),
                str(fixture), "--keyword", "buy sofa", "--lang", "en", "--json",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        data = json.loads(result.stdout)
        assert data["lang"] == "en"
        assert data["total_score"] > 30
        assert "breakdown" in data
        # All categories present
        for cat in ["content", "keywords", "structure", "readability", "seo_onpage"]:
            assert cat in data["breakdown"]

    def test_russian_default_preserved(self):
        """When --lang not specified, defaults to Russian (backward compat)."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "диван", "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert data["lang"] == "ru"
        keywords = [k["keyword"] for k in data["keywords"]]
        # Russian modifiers
        assert any("купить" in kw for kw in keywords)

    def test_explicit_russian_lang_flag(self):
        """--lang ru works explicitly."""
        result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "диван", "--lang", "ru", "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert data["lang"] == "ru"

    def test_languages_dont_cross_pollinate(self):
        """EN output has no Russian, RU output has no English modifiers."""
        # EN run
        en_result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "laptop", "--lang", "en", "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        en_data = json.loads(en_result.stdout)
        en_text = " ".join(k["keyword"] for k in en_data["keywords"]).lower()
        # No Russian commercial modifiers in EN
        for ru_word in ["купить", "цена", "недорого", "как выбрать"]:
            assert ru_word not in en_text, f"Russian leaked into EN: {ru_word}"

        # RU run
        ru_result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "keyword_expander.py"),
                "--seeds", "ноутбук", "--lang", "ru", "--no-geo",
            ],
            capture_output=True, text=True, timeout=30,
        )
        ru_data = json.loads(ru_result.stdout)
        ru_text = " ".join(k["keyword"] for k in ru_data["keywords"]).lower()
        # No English commercial modifiers in RU
        for en_word in ["buy", "cheap", "best deal", "review"]:
            # word-boundary check to avoid partial matches
            import re
            if re.search(r"\b" + re.escape(en_word) + r"\b", ru_text):
                assert False, f"English leaked into RU: {en_word}"

    def test_bilingual_content_scoring_parity(self):
        """Same scoring framework works for both languages."""
        ru_result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "content_score.py"),
                str(FIXTURES / "sample_article_good.md"),
                "--keyword", "купить диван", "--lang", "ru", "--json",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert ru_result.returncode == 0
        ru_data = json.loads(ru_result.stdout)
        assert ru_data["lang"] == "ru"

        en_fixture = FIXTURES / "sample_article_good_en.md"
        if not en_fixture.exists():
            pytest.skip("English fixture not built")
        en_result = subprocess.run(
            [
                sys.executable, str(SCRIPTS / "content_score.py"),
                str(en_fixture),
                "--keyword", "buy sofa", "--lang", "en", "--json",
            ],
            capture_output=True, text=True, timeout=30,
        )
        assert en_result.returncode == 0
        en_data = json.loads(en_result.stdout)
        assert en_data["lang"] == "en"

        # Both should have same breakdown structure
        assert set(ru_data["breakdown"].keys()) == set(en_data["breakdown"].keys())
