#!/usr/bin/env python3
"""Content quality scoring engine for Yandex SEO.

Scores an article against SEO best practices and an optional content brief.
Bilingual: supports Russian (suffix-stripping stemmer, adapted Flesch) and
English (Porter-like stemmer, standard Flesch Reading Ease).

CLI usage:
  python content_score.py article.md --keyword "купить диван"
  python content_score.py article.md --keyword "купить диван" --brief brief.json
  python content_score.py article.md --keyword "купить диван" --json
  python content_score.py article.md --keyword "buy sofa" --lang en
"""

import argparse
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Russian stemming (simple suffix-stripping)
# ---------------------------------------------------------------------------

# Common Russian noun/adjective/verb suffixes sorted by length (longest first)
_RU_SUFFIXES = [
    "ями", "ому", "ого", "ами", "ием", "ией",
    "ов", "ев", "ей", "ой", "ий", "ый", "ая", "яя", "ое", "ее",
    "ах", "ях", "ом", "ем", "ам", "ям", "ую", "юю",
    "ть", "ся", "ет", "ит", "ут", "ют", "ал", "ил", "ел",
    "ы", "и", "а", "я", "у", "ю", "о", "е", "ь",
]

# Minimum stem length after stripping
_MIN_STEM_LEN = 3


def russian_stem(word: str) -> str:
    """Simple Russian suffix-stripping stemmer.

    Not perfect, but handles common noun/adjective declensions well enough
    for keyword density calculation.
    """
    word = word.lower().strip()
    if len(word) <= _MIN_STEM_LEN:
        return word

    for suffix in _RU_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= _MIN_STEM_LEN:
            return word[: -len(suffix)]

    return word


# ---------------------------------------------------------------------------
# English stemming (simple Porter-like suffix stripping)
# ---------------------------------------------------------------------------

# Common English suffixes sorted by length (longest first) so longer matches win
_EN_SUFFIXES = [
    "ational", "fulness", "ousness", "ization",
    "ation", "ement", "ness", "ment", "able", "ible", "tion",
    "ize", "ate", "ity", "ful", "ous", "ive",
    "ing", "ed", "es", "er", "est", "ly", "s",
]


def english_stem(word: str) -> str:
    """Simple English suffix-stripping stemmer (Porter-like, simplified).

    Not perfect, but handles common forms well enough for keyword density.
    """
    word = word.lower().strip()
    if len(word) <= 3:
        return word
    for suffix in _EN_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def stem_word(word: str, lang: str = "ru") -> str:
    """Stem a single word in the given language."""
    if lang == "en":
        return english_stem(word)
    return russian_stem(word)


def stem_phrase(phrase: str, lang: str = "ru") -> str:
    """Stem each word in a phrase and return joined result."""
    if lang == "en":
        words = re.findall(r"[a-z0-9]+", phrase.lower())
        return " ".join(english_stem(w) for w in words)
    words = re.findall(r"[а-яёa-z0-9]+", phrase.lower())
    return " ".join(russian_stem(w) for w in words)


# ---------------------------------------------------------------------------
# Text extraction from Markdown
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)
_SENTENCE_SPLIT_RE = re.compile(r"[.!?]+\s+")
_WORD_RE = re.compile(r"[а-яёa-z0-9-]+", re.IGNORECASE)
_EN_WORD_RE = re.compile(r"[a-z0-9-]+", re.IGNORECASE)


def _word_re_for(lang: str) -> "re.Pattern[str]":
    """Return the appropriate word-matching pattern for the given language."""
    return _EN_WORD_RE if lang == "en" else _WORD_RE


def extract_text(markdown: str) -> str:
    """Strip Markdown formatting, return plain text."""
    text = markdown
    # Remove images
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
    # Remove links but keep text
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    # Remove bold/italic markers
    text = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", text)
    text = re.sub(r"_{1,3}([^_]+)_{1,3}", r"\1", text)
    # Remove heading markers
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    # Remove horizontal rules
    text = re.sub(r"^[\-*_]{3,}\s*$", "", text, flags=re.MULTILINE)
    # Remove table formatting
    text = re.sub(r"\|", " ", text)
    text = re.sub(r"^[\s\-:]+$", "", text, flags=re.MULTILINE)
    # Remove code blocks
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"`[^`]+`", "", text)
    # Remove list markers
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+\.\s+", "", text, flags=re.MULTILINE)
    return text


def count_words(text: str, lang: str = "ru") -> int:
    """Count words in text. For 'en' uses Latin-only regex; otherwise mixed."""
    return len(_word_re_for(lang).findall(text))


def get_words(text: str, lang: str = "ru") -> List[str]:
    """Extract all words from text as lowercase list."""
    return [w.lower() for w in _word_re_for(lang).findall(text)]


def get_sentences(text: str, lang: str = "ru") -> List[str]:
    """Split text into sentences."""
    sentences = _SENTENCE_SPLIT_RE.split(text.strip())
    return [s.strip() for s in sentences if s.strip() and count_words(s, lang) > 0]


def get_paragraphs(markdown: str) -> List[str]:
    """Split markdown into paragraphs (by double newline)."""
    raw = re.split(r"\n\s*\n", markdown)
    paras = []
    for p in raw:
        p = p.strip()
        # Skip headings, tables, empty lines
        if not p or p.startswith("#") or p.startswith("|") or re.match(r"^[\s\-:]+$", p):
            continue
        paras.append(p)
    return paras


def get_headings(markdown: str) -> List[Tuple[int, str]]:
    """Extract headings as list of (level, text) tuples."""
    return [(len(m.group(1)), m.group(2).strip()) for m in _HEADING_RE.finditer(markdown)]


# ---------------------------------------------------------------------------
# Keyword density
# ---------------------------------------------------------------------------

def keyword_density(text: str, keyword: str, lang: str = "ru") -> float:
    """Calculate keyword density as percentage of total words.

    Uses stemming to match morphological variants.
    Multi-word keywords: looks for stemmed phrase occurrences.
    """
    words = get_words(text, lang)
    total = len(words)
    if total == 0:
        return 0.0

    kw_words = [w.lower() for w in _word_re_for(lang).findall(keyword)]
    if not kw_words:
        return 0.0

    kw_stems = [stem_word(w, lang) for w in kw_words]
    text_stems = [stem_word(w, lang) for w in words]

    if len(kw_stems) == 1:
        # Single-word keyword: count stem matches
        target = kw_stems[0]
        matches = sum(1 for s in text_stems if s == target)
        return (matches / total) * 100

    # Multi-word keyword: sliding window
    n = len(kw_stems)
    matches = 0
    for i in range(len(text_stems) - n + 1):
        window = text_stems[i : i + n]
        if window == kw_stems:
            matches += 1

    # Density = (matched_phrase_count * phrase_word_count) / total_words * 100
    return (matches * n / total) * 100


# Alias for plan-spec naming consistency.
def count_keyword_density(text: str, keyword: str, lang: str = "ru") -> float:
    """Alias for keyword_density (plan-spec name)."""
    return keyword_density(text, keyword, lang)


def keyword_in_segment(text: str, keyword: str, first_n_words: int = 100, lang: str = "ru") -> bool:
    """Check if keyword appears in the first N words of text."""
    words = get_words(text, lang)
    segment = " ".join(words[:first_n_words])
    kw_stems = stem_phrase(keyword, lang)
    segment_stems = " ".join(stem_word(w, lang) for w in _word_re_for(lang).findall(segment))
    return kw_stems in segment_stems


# ---------------------------------------------------------------------------
# Readability (Flesch adapted for Russian)
# ---------------------------------------------------------------------------

def count_syllables_russian(word: str) -> int:
    """Count syllables in a Russian word (by vowel count)."""
    vowels = set("аеёиоуыэюяaeiouy")
    return max(1, sum(1 for c in word.lower() if c in vowels))


def flesch_readability_russian(text: str) -> float:
    """Adapted Flesch readability for Russian text.

    Formula: 206.835 - 1.3 * (words/sentences) - 60.1 * (syllables/words)
    Russian coefficient adjustments: slightly more tolerant of long words.

    Returns score 0-100 (higher = more readable).
    """
    sentences = get_sentences(text, "ru")
    words = get_words(text, "ru")

    if not sentences or not words:
        return 0.0

    avg_sentence_len = len(words) / len(sentences)
    total_syllables = sum(count_syllables_russian(w) for w in words)
    avg_syllables = total_syllables / len(words)

    # Adjusted coefficients for Russian
    score = 206.835 - 1.3 * avg_sentence_len - 60.1 * avg_syllables
    return max(0.0, min(100.0, score))


def _english_syllable_count(word: str) -> int:
    """Count syllables in an English word via vowel-group heuristic."""
    word = word.lower()
    count = 0
    vowels = "aeiouy"
    prev_vowel = False
    for char in word:
        is_vowel = char in vowels
        if is_vowel and not prev_vowel:
            count += 1
        prev_vowel = is_vowel
    if word.endswith("e") and count > 1:
        count -= 1
    return max(1, count)


def flesch_readability_english(text: str) -> float:
    """Standard Flesch Reading Ease for English.

    Formula: 206.835 - 1.015 * (words/sentences) - 84.6 * (syllables/words)
    Returns 0-100 (higher = easier). May exceed bounds for atypical text,
    but most natural English yields values in [0, 100].
    """
    # Use re.findall directly: the plan calls for sentence-count via punctuation
    # and word-count via \b[a-zA-Z]+\b to avoid pulling in digits/hyphens that
    # would skew syllable averages.
    sentences = len(re.findall(r"[.!?]+", text)) or 1
    words = re.findall(r"\b[a-zA-Z]+\b", text)
    word_count = len(words) or 1

    total_syllables = sum(_english_syllable_count(w) for w in words)

    return 206.835 - 1.015 * (word_count / sentences) - 84.6 * (total_syllables / word_count)


def flesch_readability(text: str, lang: str = "ru") -> float:
    """Dispatch to the right readability scorer based on language."""
    if lang == "en":
        return flesch_readability_english(text)
    return flesch_readability_russian(text)


# ---------------------------------------------------------------------------
# Scoring categories
# ---------------------------------------------------------------------------

@dataclass
class ScoreDetail:
    score: int  # 0-100 within category
    max_points: int
    earned: float
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Issue:
    severity: str  # "error", "warning", "info"
    message: str
    location: str = "overall"


def score_content(
    markdown: str,
    keyword: str,
    target_word_count: int = 1500,
    brief: Optional[Dict] = None,
    lang: str = "ru",
) -> Dict[str, Any]:
    """Score article content quality.

    Categories:
      1. Content (25 pts): word count, info density, lists/tables, FAQ
      2. Keywords (20 pts): density, placement, secondary keywords
      3. Structure (20 pts): heading hierarchy, H1, heading density, paragraphs
      4. Readability (15 pts): sentence length, variation, readability index
      5. SEO On-Page (20 pts): title, meta desc, H1 keyword, internal links

    Args:
        markdown: Article body in Markdown.
        keyword: Primary target keyword.
        target_word_count: Desired length, default 1500.
        brief: Optional content brief dict.
        lang: Article language, "ru" (default) or "en". Controls stemming,
              readability formula, FAQ heading detection, and word tokenization.

    Returns full scoring breakdown as dict (includes ``"lang"`` key).
    """
    plain = extract_text(markdown)
    word_count = count_words(plain, lang)
    words = get_words(plain, lang)
    headings = get_headings(markdown)
    paragraphs = get_paragraphs(markdown)
    sentences = get_sentences(plain, lang)
    issues: List[Issue] = []

    # ----- 1. CONTENT (25 pts) -----
    content_score = 0
    content_details: Dict[str, Any] = {}

    # Word count vs target (0-40 of category)
    if word_count == 0:
        wc_pct = 0
    elif word_count >= target_word_count:
        wc_pct = 100
    elif word_count >= target_word_count * 0.8:
        wc_pct = 80
    elif word_count >= target_word_count * 0.5:
        wc_pct = 50
    else:
        wc_pct = int((word_count / target_word_count) * 50)
    content_details["word_count_score"] = wc_pct
    content_score += int(wc_pct * 0.4)

    if word_count < target_word_count * 0.5:
        issues.append(Issue("error", f"Article too short: {word_count} words (target: {target_word_count})", "overall"))
    elif word_count < target_word_count * 0.8:
        issues.append(Issue("warning", f"Article below target: {word_count} words (target: {target_word_count})", "overall"))

    # Lists present (0-20)
    has_lists = bool(re.search(r"^\s*[-*+]\s+", markdown, re.MULTILINE)) or bool(re.search(r"^\s*\d+\.\s+", markdown, re.MULTILINE))
    list_score = 100 if has_lists else 0
    content_details["has_lists"] = has_lists
    content_score += int(list_score * 0.2)

    # Tables present (0-20)
    has_tables = "|" in markdown and re.search(r"\|.*\|.*\|", markdown) is not None
    table_score = 100 if has_tables else 0
    content_details["has_tables"] = has_tables
    content_score += int(table_score * 0.2)

    # FAQ section (0-20)
    if lang == "en":
        faq_keywords = ("faq", "frequently asked", "questions", "q&a")
    else:
        faq_keywords = ("вопрос", "faq", "чаво")
    has_faq = any(any(kw in h[1].lower() for kw in faq_keywords) for h in headings)
    faq_score = 100 if has_faq else 0
    content_details["has_faq"] = has_faq
    content_score += int(faq_score * 0.2)

    if not has_faq:
        issues.append(Issue("warning", "No FAQ section found. FAQ sections improve SEO for voice search.", "overall"))

    content_result = ScoreDetail(
        score=content_score,
        max_points=25,
        earned=round(content_score * 25 / 100, 1),
        details=content_details,
    )

    # ----- 2. KEYWORDS (20 pts) -----
    kw_score = 0
    kw_details: Dict[str, Any] = {}

    # Primary keyword density (0-40)
    primary_density = keyword_density(plain, keyword, lang)
    kw_details["primary_density"] = round(primary_density, 2)
    if 1.5 <= primary_density <= 3.5:
        density_score = 100
    elif 1.0 <= primary_density < 1.5 or 3.5 < primary_density <= 4.5:
        density_score = 70
    elif 0.5 <= primary_density < 1.0 or 4.5 < primary_density <= 6.0:
        density_score = 40
        if primary_density > 4.5:
            issues.append(Issue("warning", f"Keyword density {primary_density:.1f}% exceeds recommended 3.5%", "overall"))
    else:
        density_score = 10
        if primary_density > 6.0:
            issues.append(Issue("error", f"Keyword stuffing detected: density {primary_density:.1f}%", "overall"))
        elif primary_density < 0.5:
            issues.append(Issue("warning", f"Keyword density too low: {primary_density:.1f}%", "overall"))
    kw_score += int(density_score * 0.4)

    # Keyword in first 100 words (0-20)
    in_first_100 = keyword_in_segment(plain, keyword, 100, lang)
    kw_details["in_first_100_words"] = in_first_100
    kw_score += 20 if in_first_100 else 0

    # Keyword in last 100 words (0-15)
    last_words = " ".join(words[-100:]) if len(words) >= 100 else " ".join(words)
    in_last = keyword_in_segment(last_words, keyword, 100, lang)
    kw_details["in_last_100_words"] = in_last
    kw_score += 15 if in_last else 0

    # Secondary keywords from brief (0-25)
    secondary_densities: Dict[str, float] = {}
    if brief and "target_keyword_density" in brief:
        secondary_kws = brief["target_keyword_density"].get("secondary", [])
        found_count = 0
        for sk in secondary_kws:
            sk_kw = sk["keyword"] if isinstance(sk, dict) else sk
            d = keyword_density(plain, sk_kw, lang)
            secondary_densities[sk_kw] = round(d, 2)
            if d > 0.3:
                found_count += 1
        total_secondary = len(secondary_kws) if secondary_kws else 1
        sec_pct = (found_count / total_secondary) * 100
        kw_score += int(sec_pct * 0.25)
    else:
        # Without brief, check individual keyword words
        kw_words_set = set(w.lower() for w in _word_re_for(lang).findall(keyword))
        for w in kw_words_set:
            d = keyword_density(plain, w, lang)
            secondary_densities[w] = round(d, 2)
        kw_score += 15  # Partial credit without brief

    kw_details["secondary_densities"] = secondary_densities

    kw_result = ScoreDetail(
        score=min(100, kw_score),
        max_points=20,
        earned=round(min(100, kw_score) * 20 / 100, 1),
        details=kw_details,
    )

    # ----- 3. STRUCTURE (20 pts) -----
    struct_score = 0
    struct_details: Dict[str, Any] = {}

    # H1 present and unique (0-30)
    h1_headings = [h for h in headings if h[0] == 1]
    struct_details["h1_count"] = len(h1_headings)
    if len(h1_headings) == 1:
        struct_score += 30
    elif len(h1_headings) > 1:
        struct_score += 10
        issues.append(Issue("error", f"Multiple H1 headings found ({len(h1_headings)}). Use exactly one H1.", "headings"))
    else:
        issues.append(Issue("error", "No H1 heading found.", "headings"))

    # Heading hierarchy — no level skips (0-30)
    hierarchy_ok = True
    prev_level = 0
    for i, (level, text) in enumerate(headings):
        if prev_level > 0 and level > prev_level + 1:
            hierarchy_ok = False
            issues.append(Issue(
                "error",
                f"H{level} used without preceding H{level-1}: '{text}'",
                f"heading {i+1}",
            ))
        prev_level = level
    struct_details["hierarchy_valid"] = hierarchy_ok
    struct_score += 30 if hierarchy_ok else 5

    # Heading density: ~1 heading per 300 words (0-20)
    if word_count > 0 and len(headings) > 0:
        words_per_heading = word_count / len(headings)
        if 150 <= words_per_heading <= 400:
            heading_density_score = 100
        elif 100 <= words_per_heading < 150 or 400 < words_per_heading <= 600:
            heading_density_score = 60
        else:
            heading_density_score = 30
    else:
        heading_density_score = 0
    struct_details["words_per_heading"] = round(word_count / max(1, len(headings)), 1)
    struct_score += int(heading_density_score * 0.2)

    # Paragraph lengths (0-20)
    para_word_counts = [count_words(p, lang) for p in paragraphs]
    over_150 = sum(1 for c in para_word_counts if c > 150)
    struct_details["paragraph_count"] = len(paragraphs)
    struct_details["over_150_word_paragraphs"] = over_150
    if para_word_counts:
        struct_details["avg_paragraph_words"] = round(sum(para_word_counts) / len(para_word_counts), 1)
        struct_details["max_paragraph_words"] = max(para_word_counts)
    else:
        struct_details["avg_paragraph_words"] = 0
        struct_details["max_paragraph_words"] = 0

    if over_150 == 0:
        para_score = 100
    elif over_150 <= 2:
        para_score = 60
        issues.append(Issue("warning", f"{over_150} paragraphs exceed 150 words. Consider breaking them up.", "paragraphs"))
    else:
        para_score = 20
        issues.append(Issue("error", f"{over_150} paragraphs exceed 150 words. Text walls harm readability.", "paragraphs"))
    struct_score += int(para_score * 0.2)

    struct_result = ScoreDetail(
        score=min(100, struct_score),
        max_points=20,
        earned=round(min(100, struct_score) * 20 / 100, 1),
        details=struct_details,
    )

    # ----- 4. READABILITY (15 pts) -----
    read_score = 0
    read_details: Dict[str, Any] = {}

    # Average sentence length (0-40)
    if sentences:
        sent_lengths = [count_words(s, lang) for s in sentences]
        avg_sent_len = sum(sent_lengths) / len(sent_lengths)
        read_details["avg_sentence_words"] = round(avg_sent_len, 1)
        read_details["sentence_count"] = len(sentences)
        if 10 <= avg_sent_len <= 20:
            read_score += 40
        elif 7 <= avg_sent_len < 10 or 20 < avg_sent_len <= 25:
            read_score += 25
        else:
            read_score += 10
            if avg_sent_len > 25:
                issues.append(Issue("warning", f"Average sentence length ({avg_sent_len:.1f} words) is too high. Aim for 15-20.", "readability"))
    else:
        read_details["avg_sentence_words"] = 0
        read_details["sentence_count"] = 0

    # Sentence length variation (0-30)
    if sentences and len(sentences) > 2:
        sent_lengths = [count_words(s, lang) for s in sentences]
        std_dev = (sum((l - avg_sent_len) ** 2 for l in sent_lengths) / len(sent_lengths)) ** 0.5
        read_details["sentence_length_std"] = round(std_dev, 1)
        if std_dev >= 5:
            read_score += 30  # Good variation
        elif std_dev >= 3:
            read_score += 20
        else:
            read_score += 10
            issues.append(Issue("info", "Sentences are too uniform in length. Vary sentence structure.", "readability"))
    else:
        read_details["sentence_length_std"] = 0

    # Flesch readability (0-30)
    flesch = flesch_readability(plain, lang)
    read_details["flesch_score"] = round(flesch, 1)
    if flesch >= 60:
        read_score += 30
    elif flesch >= 40:
        read_score += 20
    elif flesch >= 20:
        read_score += 10
    else:
        read_score += 5

    read_result = ScoreDetail(
        score=min(100, read_score),
        max_points=15,
        earned=round(min(100, read_score) * 15 / 100, 1),
        details=read_details,
    )

    # ----- 5. SEO ON-PAGE (20 pts) -----
    seo_score = 0
    seo_details: Dict[str, Any] = {}

    # Title tag (H1 as proxy) — has keyword, <60 chars (0-30)
    if h1_headings:
        h1_text = h1_headings[0][1]
        seo_details["h1_text"] = h1_text
        seo_details["h1_length"] = len(h1_text)

        kw_in_h1 = keyword_in_segment(h1_text, keyword, 100, lang)
        seo_details["keyword_in_h1"] = kw_in_h1

        if kw_in_h1 and len(h1_text) <= 70:
            seo_score += 30
        elif kw_in_h1:
            seo_score += 20
            if len(h1_text) > 70:
                issues.append(Issue("warning", f"H1 is {len(h1_text)} chars (recommended <70).", "h1"))
        else:
            seo_score += 5
            issues.append(Issue("error", "Primary keyword not found in H1.", "h1"))
    else:
        seo_details["keyword_in_h1"] = False

    # Meta description proxy: first paragraph (0-20)
    if paragraphs:
        first_para = paragraphs[0]
        first_para_len = len(first_para)
        seo_details["first_paragraph_length"] = first_para_len
        has_kw_intro = keyword_in_segment(first_para, keyword, 100, lang)
        seo_details["keyword_in_intro"] = has_kw_intro
        if has_kw_intro and first_para_len <= 300:
            seo_score += 20
        elif has_kw_intro:
            seo_score += 15
        else:
            seo_score += 5
            issues.append(Issue("warning", "Primary keyword not found in the first paragraph.", "intro"))

    # Internal links (0-25)
    link_pattern = re.compile(r"\[([^\]]+)\]\(([^\)]+)\)")
    links = link_pattern.findall(markdown)
    internal_links = [(text, url) for text, url in links if not url.startswith("http")]
    external_links = [(text, url) for text, url in links if url.startswith("http")]
    seo_details["internal_link_count"] = len(internal_links)
    seo_details["external_link_count"] = len(external_links)
    if len(internal_links) >= 3:
        seo_score += 25
    elif len(internal_links) >= 1:
        seo_score += 15
    else:
        seo_score += 0
        if word_count > 500:
            issues.append(Issue("warning", "No internal links found. Add links to related pages.", "links"))

    # Images / alt texts (0-25)
    img_pattern = re.compile(r"!\[([^\]]*)\]\(([^\)]+)\)")
    images = img_pattern.findall(markdown)
    seo_details["image_count"] = len(images)
    imgs_with_alt = sum(1 for alt, _ in images if alt.strip())
    seo_details["images_with_alt"] = imgs_with_alt
    if images and imgs_with_alt == len(images):
        seo_score += 25
    elif images:
        seo_score += 15
    else:
        if word_count > 500:
            issues.append(Issue("info", "No images found. Visual content improves engagement.", "images"))

    seo_result = ScoreDetail(
        score=min(100, seo_score),
        max_points=20,
        earned=round(min(100, seo_score) * 20 / 100, 1),
        details=seo_details,
    )

    # ----- TOTAL -----
    total_earned = (
        content_result.earned
        + kw_result.earned
        + struct_result.earned
        + read_result.earned
        + seo_result.earned
    )
    total_max = 100
    total_score = round(total_earned)

    # Build heading structure summary
    heading_structure = [f"H{level}: {text}" for level, text in headings]

    # Paragraph stats
    para_stats = {
        "avg_words": struct_details.get("avg_paragraph_words", 0),
        "max_words": struct_details.get("max_paragraph_words", 0),
        "over_150": struct_details.get("over_150_word_paragraphs", 0),
    }

    return {
        "total_score": total_score,
        "lang": lang,
        "breakdown": {
            "content": {
                "score": content_result.score,
                "max": content_result.max_points,
                "earned": content_result.earned,
                "details": content_result.details,
            },
            "keywords": {
                "score": kw_result.score,
                "max": kw_result.max_points,
                "earned": kw_result.earned,
                "details": kw_result.details,
            },
            "structure": {
                "score": struct_result.score,
                "max": struct_result.max_points,
                "earned": struct_result.earned,
                "details": struct_result.details,
            },
            "readability": {
                "score": read_result.score,
                "max": read_result.max_points,
                "earned": read_result.earned,
                "details": read_result.details,
            },
            "seo_onpage": {
                "score": seo_result.score,
                "max": seo_result.max_points,
                "earned": seo_result.earned,
                "details": seo_result.details,
            },
        },
        "issues": [
            {"severity": i.severity, "message": i.message, "location": i.location}
            for i in issues
        ],
        "word_count": word_count,
        "keyword_density": {
            "primary": round(primary_density, 2),
            "secondary": secondary_densities,
        },
        "heading_structure": heading_structure,
        "paragraph_stats": para_stats,
        "readability_index": round(flesch_readability(plain, lang), 1),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Score article content for Yandex SEO quality",
    )
    parser.add_argument("article", help="Path to Markdown article file")
    parser.add_argument("--keyword", "-k", required=True, help="Primary keyword to score against")
    parser.add_argument("--brief", "-b", default=None, help="Path to JSON content brief")
    parser.add_argument("--target-words", "-w", type=int, default=1500, help="Target word count (default: 1500)")
    parser.add_argument("--lang", choices=["ru", "en"], default="ru", help="Article language (default: ru)")
    parser.add_argument("--json", action="store_true", help="Output raw JSON (default: human-readable)")

    args = parser.parse_args()

    article_path = Path(args.article)
    if not article_path.exists():
        print(f"Error: file not found: {args.article}", file=sys.stderr)
        sys.exit(1)

    markdown = article_path.read_text(encoding="utf-8")

    brief = None
    if args.brief:
        brief_path = Path(args.brief)
        if brief_path.exists():
            brief = json.loads(brief_path.read_text(encoding="utf-8"))

    result = score_content(
        markdown=markdown,
        keyword=args.keyword,
        target_word_count=args.target_words,
        brief=brief,
        lang=args.lang,
    )

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        _print_human_readable(result, args.keyword)


def _print_human_readable(result: Dict, keyword: str) -> None:
    """Pretty-print scoring results."""
    total = result["total_score"]
    grade = "A" if total >= 90 else "B" if total >= 75 else "C" if total >= 60 else "D" if total >= 40 else "F"

    print(f"\n{'='*60}")
    print(f"  CONTENT QUALITY SCORE: {total}/100 (Grade: {grade})")
    print(f"  Keyword: \"{keyword}\"")
    print(f"  Word count: {result['word_count']}")
    print(f"{'='*60}\n")

    for cat_name, cat_data in result["breakdown"].items():
        bar_len = int(cat_data["score"] / 5)
        bar = "#" * bar_len + "." * (20 - bar_len)
        print(f"  {cat_name:<12} [{bar}] {cat_data['earned']:.1f}/{cat_data['max']} pts ({cat_data['score']}%)")

    if result["issues"]:
        print(f"\n  Issues ({len(result['issues'])}):")
        for issue in result["issues"]:
            icon = "X" if issue["severity"] == "error" else "!" if issue["severity"] == "warning" else "i"
            print(f"    [{icon}] {issue['message']}")

    print()


if __name__ == "__main__":
    main()
