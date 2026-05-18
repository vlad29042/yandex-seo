"""Unit tests for content_score.py — content quality scoring engine."""

import json
import sys
from pathlib import Path

import pytest

# Ensure scripts/ is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from content_score import (
    count_words,
    extract_text,
    flesch_readability_russian,
    get_headings,
    get_paragraphs,
    get_sentences,
    get_words,
    keyword_density,
    keyword_in_segment,
    russian_stem,
    score_content,
    stem_phrase,
)


# ---------------------------------------------------------------------------
# Russian stemming
# ---------------------------------------------------------------------------

class TestRussianStem:

    def test_noun_declensions(self):
        """диван/дивана/дивану/диваном/диване -> same stem."""
        stems = {russian_stem(w) for w in ["диван", "дивана", "дивану", "диваном", "диване"]}
        assert len(stems) == 1, f"Expected 1 unique stem, got {stems}"

    def test_noun_plural(self):
        """диваны/диванов -> same stem as диван."""
        base = russian_stem("диван")
        assert russian_stem("диваны") == base
        assert russian_stem("диванов") == base

    def test_short_word_unchanged(self):
        """Words <= 3 chars should not be stemmed."""
        assert russian_stem("кот") == "кот"
        assert russian_stem("да") == "да"

    def test_stem_phrase(self):
        """Phrase stemming joins stemmed words."""
        result = stem_phrase("купить диван")
        assert isinstance(result, str)
        assert len(result.split()) == 2


# ---------------------------------------------------------------------------
# Word counting
# ---------------------------------------------------------------------------

class TestWordCount:

    def test_russian_text(self):
        assert count_words("Купить диван в Москве") == 4

    def test_mixed_languages(self):
        assert count_words("Диваны IKEA стоят от 15000 рублей") == 6

    def test_empty_string(self):
        assert count_words("") == 0

    def test_only_punctuation(self):
        assert count_words("...!!! ???") == 0

    def test_hyphenated_words(self):
        """Hyphenated words like 'диван-кровать' count as one word."""
        assert count_words("диван-кровать стоит дорого") == 3


# ---------------------------------------------------------------------------
# Keyword density
# ---------------------------------------------------------------------------

class TestKeywordDensity:

    def test_single_word_keyword(self):
        text = "Диван стоит дорого. Этот диван хороший. Купите диван."
        density = keyword_density(text, "диван")
        # 3 occurrences out of ~9 words = ~33%
        assert density > 20.0

    def test_multiword_keyword(self):
        text = "Можно купить диван недорого. Если хотите купить диван, смотрите каталог."
        density = keyword_density(text, "купить диван")
        assert density > 0

    def test_morphological_matching(self):
        """Variants like дивана, диваны should count."""
        text = "Выбор дивана важен. Диваны бывают разные. Цена дивану зависит от качества."
        density = keyword_density(text, "диван")
        assert density > 0

    def test_zero_density_no_keyword(self):
        text = "Рецепт борща со свеклой и картошкой."
        density = keyword_density(text, "диван")
        assert density == 0.0

    def test_empty_text(self):
        assert keyword_density("", "диван") == 0.0

    def test_empty_keyword(self):
        assert keyword_density("Текст статьи про диваны", "") == 0.0


# ---------------------------------------------------------------------------
# Heading extraction
# ---------------------------------------------------------------------------

class TestHeadings:

    def test_heading_levels(self):
        md = "# H1\n## H2\n### H3\n#### H4"
        headings = get_headings(md)
        assert len(headings) == 4
        assert headings[0] == (1, "H1")
        assert headings[1] == (2, "H2")
        assert headings[2] == (3, "H3")
        assert headings[3] == (4, "H4")

    def test_no_headings(self):
        assert get_headings("Just plain text.") == []

    def test_heading_with_formatting(self):
        md = "## **Bold heading** text"
        headings = get_headings(md)
        assert len(headings) == 1
        assert headings[0][0] == 2

    def test_inline_hash_not_heading(self):
        """Hash inside text should not be treated as heading."""
        md = "This is C# programming"
        headings = get_headings(md)
        assert len(headings) == 0


# ---------------------------------------------------------------------------
# Heading hierarchy validation
# ---------------------------------------------------------------------------

class TestHeadingHierarchy:

    def test_valid_hierarchy(self, good_article):
        result = score_content(good_article, "купить диван")
        assert result["breakdown"]["structure"]["details"]["hierarchy_valid"] is True

    def test_skipped_heading_detected(self, bad_article):
        result = score_content(bad_article, "купить диван")
        # Bad article has H1 -> H4 skip
        assert result["breakdown"]["structure"]["details"]["hierarchy_valid"] is False
        hierarchy_issues = [i for i in result["issues"] if "H4" in i["message"] or "H3" in i["message"]]
        assert len(hierarchy_issues) > 0


# ---------------------------------------------------------------------------
# Paragraph analysis
# ---------------------------------------------------------------------------

class TestParagraphs:

    def test_paragraph_split(self):
        md = "First paragraph.\n\nSecond paragraph.\n\nThird paragraph."
        paras = get_paragraphs(md)
        assert len(paras) == 3

    def test_headings_excluded(self):
        md = "# Heading\n\nParagraph text.\n\n## Another heading\n\nMore text."
        paras = get_paragraphs(md)
        assert all(not p.startswith("#") for p in paras)

    def test_long_paragraph_flagged(self):
        long_para = " ".join(["слово"] * 200)
        md = f"# Заголовок\n\n{long_para}"
        result = score_content(md, "слово")
        assert result["paragraph_stats"]["max_words"] >= 150


# ---------------------------------------------------------------------------
# Readability
# ---------------------------------------------------------------------------

class TestReadability:

    def test_readable_text(self):
        """Simple short sentences should score high."""
        text = "Мы продаем диваны. Наши диваны качественные. Цены доступные. Доставка бесплатная. Звоните нам."
        score = flesch_readability_russian(text)
        assert score > 20

    def test_complex_text(self):
        """Very long sentences should score lower."""
        text = ("Современная мебельная индустрия предоставляет потребителям "
                "колоссальное количество разнообразнейших вариантов диванов "
                "отечественного и зарубежного производства, характеризующихся "
                "различными конструктивными особенностями, применяемыми "
                "материалами обивки и наполнителя, а также существенно "
                "отличающимися ценовыми категориями.")
        score = flesch_readability_russian(text)
        assert score < 50

    def test_empty_text(self):
        assert flesch_readability_russian("") == 0.0


# ---------------------------------------------------------------------------
# Full scoring
# ---------------------------------------------------------------------------

class TestScoring:

    def test_good_article_high_score(self, good_article):
        result = score_content(good_article, "купить диван")
        assert result["total_score"] >= 50
        assert result["word_count"] > 800

    def test_bad_article_low_score(self, bad_article):
        result = score_content(bad_article, "купить диван")
        assert result["total_score"] < 50

    def test_keyword_stuffing_detected(self, bad_article):
        result = score_content(bad_article, "купить диван")
        stuffing_issues = [i for i in result["issues"]
                          if "stuffing" in i["message"].lower() or "density" in i["message"].lower() and "exceed" in i["message"].lower()]
        # Bad article has excessive keyword repetition
        density = result["keyword_density"]["primary"]
        assert density > 3.5 or len(stuffing_issues) > 0 or result["breakdown"]["keywords"]["score"] < 80

    def test_too_short_article_flagged(self):
        md = "# Заголовок\n\nКороткий текст про диваны."
        result = score_content(md, "диван", target_word_count=1500)
        short_issues = [i for i in result["issues"] if "short" in i["message"].lower() or "below" in i["message"].lower()]
        assert len(short_issues) > 0

    def test_no_h1_flagged(self):
        md = "## Только H2\n\nТекст без H1 заголовка."
        result = score_content(md, "тест")
        h1_issues = [i for i in result["issues"] if "H1" in i["message"]]
        assert len(h1_issues) > 0

    def test_multiple_h1_flagged(self):
        md = "# Первый H1\n\nТекст.\n\n# Второй H1\n\nЕще текст."
        result = score_content(md, "тест")
        h1_issues = [i for i in result["issues"] if "Multiple H1" in i["message"]]
        assert len(h1_issues) > 0

    def test_no_faq_flagged(self):
        md = "# Заголовок\n\nТекст без раздела FAQ."
        result = score_content(md, "тест")
        faq_issues = [i for i in result["issues"] if "FAQ" in i["message"]]
        assert len(faq_issues) > 0

    def test_output_structure(self, good_article):
        result = score_content(good_article, "купить диван")
        assert "total_score" in result
        assert "breakdown" in result
        assert "issues" in result
        assert "word_count" in result
        assert "keyword_density" in result
        assert "heading_structure" in result
        assert "paragraph_stats" in result
        assert "readability_index" in result

        for cat in ["content", "keywords", "structure", "readability", "seo_onpage"]:
            assert cat in result["breakdown"]
            assert "score" in result["breakdown"][cat]
            assert "max" in result["breakdown"][cat]
            assert "earned" in result["breakdown"][cat]

    def test_total_score_bounds(self, good_article):
        result = score_content(good_article, "купить диван")
        assert 0 <= result["total_score"] <= 100

    def test_earned_within_max(self, good_article):
        result = score_content(good_article, "купить диван")
        for cat, data in result["breakdown"].items():
            assert data["earned"] <= data["max"], f"{cat}: earned {data['earned']} > max {data['max']}"


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:

    def test_empty_file(self):
        result = score_content("", "диван")
        assert result["total_score"] == 0 or result["total_score"] < 20
        assert result["word_count"] == 0

    def test_no_headings_at_all(self):
        md = "Просто текст без заголовков. Диваны хорошие. Покупайте диваны."
        result = score_content(md, "диван")
        assert result["breakdown"]["structure"]["details"]["h1_count"] == 0

    def test_huge_text(self):
        """Scoring should handle large texts without error."""
        paragraph = "Купить диван в нашем магазине очень просто и удобно для каждого покупателя. " * 50
        md = f"# Диваны\n\n{paragraph}"
        result = score_content(md, "купить диван")
        assert result["word_count"] > 500
        assert isinstance(result["total_score"], int)

    def test_only_headings(self):
        md = "# H1\n## H2\n### H3"
        result = score_content(md, "тест")
        assert result["word_count"] == 0 or result["word_count"] <= 6

    def test_keyword_not_in_text(self):
        md = "# Рецепт борща\n\nВарите борщ два часа на медленном огне со свеклой."
        result = score_content(md, "купить диван")
        assert result["keyword_density"]["primary"] == 0
