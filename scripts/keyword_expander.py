#!/usr/bin/env python3
"""Keyword expander for Yandex SEO.

Takes 1-3 seed keywords and generates a full expanded keyword list with:
- Synonyms and variations
- Long-tail queries
- Question-form queries (как, где, какой, сколько, почему)
- Russian morphology awareness (cases, plural forms)
- Geo-modifiers (city, region)
- Commercial modifiers (купить, заказать, цена, стоимость, недорого)
- Informational modifiers (как выбрать, рейтинг, отзывы, сравнение)
- Intent classification (commercial/informational/navigational/transactional)

Usage:
  python keyword_expander.py --seeds "диван" "кресло"
  python keyword_expander.py --seeds "купить диван" --geo "москва" "спб"
  python keyword_expander.py --seeds "диван" --output expanded.json
"""

import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------------------
# Russian morphology helpers (rule-based, no external libs)
# ---------------------------------------------------------------------------

# Common Russian noun endings and their case/plural forms
# This is a simplified morphology engine — handles the most common patterns.

# Masculine noun patterns (ending in consonant or -ь)
# Feminine noun patterns (ending in -а, -я, -ь)
# Neuter noun patterns (ending in -о, -е)

COMMERCIAL_MODIFIERS = [
    "купить",
    "заказать",
    "цена",
    "стоимость",
    "недорого",
    "дешево",
    "с доставкой",
    "в рассрочку",
    "в кредит",
    "со скидкой",
    "акция",
    "распродажа",
    "оптом",
    "в наличии",
    "каталог",
    "интернет-магазин",
]

INFORMATIONAL_MODIFIERS = [
    "как выбрать",
    "рейтинг",
    "отзывы",
    "сравнение",
    "лучшие",
    "топ",
    "обзор",
    "что лучше",
    "плюсы и минусы",
    "характеристики",
    "размеры",
    "виды",
    "какой выбрать",
    "чем отличается",
    "рекомендации",
    "советы",
    "гайд",
    "инструкция",
]

QUESTION_PREFIXES = [
    "как",
    "где",
    "какой",
    "какая",
    "какое",
    "какие",
    "сколько",
    "почему",
    "зачем",
    "когда",
    "что такое",
    "чем",
    "можно ли",
]

QUESTION_TEMPLATES = [
    "как выбрать {kw}",
    "какой {kw} лучше",
    "какие {kw} лучше",
    "где купить {kw}",
    "сколько стоит {kw}",
    "почему {kw}",
    "зачем нужен {kw}",
    "что такое {kw}",
    "чем отличается {kw}",
    "можно ли {kw}",
    "как ухаживать за {kw}",
    "как установить {kw}",
    "как собрать {kw}",
    "{kw} или",  # comparison starter
]

DEFAULT_GEO_MODIFIERS = [
    "москва",
    "спб",
    "санкт-петербург",
    "екатеринбург",
    "новосибирск",
    "казань",
    "нижний новгород",
    "краснодар",
    "ростов-на-дону",
    "самара",
]

# Common Russian word endings for basic morphological transformations
_VOWELS = set("аеёиоуыэюя")


def _generate_case_forms(word: str) -> List[str]:
    """Generate common Russian case forms for a word.

    This is a simplified rule-based approach that handles the most frequent
    noun patterns. Not a full morphological analyzer — covers ~70% of cases.
    """
    forms: Set[str] = {word}

    if not word:
        return [word]

    last = word[-1]
    stem = word[:-1] if len(word) > 1 else word

    # Masculine nouns ending in consonant
    if last not in _VOWELS and last != "ь":
        forms.add(word + "а")      # genitive
        forms.add(word + "у")      # dative
        forms.add(word + "ом")     # instrumental
        forms.add(word + "е")      # prepositional
        forms.add(word + "ы")      # nominative plural
        forms.add(word + "ов")     # genitive plural
        forms.add(word + "ам")     # dative plural
        forms.add(word + "ами")    # instrumental plural

    # Feminine nouns ending in -а
    elif last == "а":
        forms.add(stem + "ы")      # genitive / nom.plural
        forms.add(stem + "е")      # dative / prepositional
        forms.add(stem + "у")      # accusative
        forms.add(stem + "ой")     # instrumental
        forms.add(stem + "")       # genitive plural (zero ending)
        forms.add(stem + "ам")     # dative plural
        forms.add(stem + "ами")    # instrumental plural

    # Feminine nouns ending in -я
    elif last == "я":
        forms.add(stem + "и")      # genitive / nom.plural
        forms.add(stem + "е")      # dative / prepositional
        forms.add(stem + "ю")      # accusative
        forms.add(stem + "ей")     # instrumental
        forms.add(stem + "ям")     # dative plural
        forms.add(stem + "ями")    # instrumental plural

    # Neuter nouns ending in -о
    elif last == "о":
        forms.add(stem + "а")      # genitive
        forms.add(stem + "у")      # dative
        forms.add(stem + "ом")     # instrumental
        forms.add(stem + "е")      # prepositional
        forms.add(stem + "а")      # nominative plural (already added)

    # Neuter nouns ending in -е
    elif last == "е":
        forms.add(stem + "я")      # genitive
        forms.add(stem + "ю")      # dative
        forms.add(stem + "ем")     # instrumental
        forms.add(stem + "и")      # prepositional / nom.plural

    # Soft sign nouns (-ь) — could be masc or fem
    elif last == "ь":
        forms.add(stem + "я")      # genitive (masc)
        forms.add(stem + "и")      # genitive (fem) / nom.plural
        forms.add(stem + "ю")      # dative (masc)
        forms.add(stem + "ем")     # instrumental (masc)
        forms.add(stem + "е")      # prepositional
        forms.add(stem + "ей")     # genitive plural
        forms.add(stem + "ям")     # dative plural

    # Adjective-like endings: -ый, -ий, -ой (skip for nouns)

    return sorted(forms)


def _generate_plural_forms(word: str) -> List[str]:
    """Generate common plural forms."""
    plurals: Set[str] = set()
    if not word:
        return []

    last = word[-1]
    stem = word[:-1] if len(word) > 1 else word

    if last not in _VOWELS and last != "ь":
        plurals.add(word + "ы")
        plurals.add(word + "и")
    elif last == "а":
        plurals.add(stem + "ы")
        plurals.add(stem + "и")
    elif last == "я":
        plurals.add(stem + "и")
        plurals.add(stem + "ьи")
    elif last == "о":
        plurals.add(stem + "а")
    elif last == "е":
        plurals.add(stem + "я")
    elif last == "ь":
        plurals.add(stem + "и")

    return sorted(plurals)


# ---------------------------------------------------------------------------
# Intent classification
# ---------------------------------------------------------------------------

_COMMERCIAL_SIGNALS = {
    "купить", "заказать", "цена", "стоимость", "недорого", "дешево",
    "доставка", "рассрочка", "кредит", "скидка", "акция", "каталог",
    "магазин", "интернет-магазин", "оптом", "наличии", "распродажа",
    "аренда", "арендовать", "прокат",
}

_INFORMATIONAL_SIGNALS = {
    "как", "что", "почему", "зачем", "когда", "где", "чем", "какой",
    "какая", "какое", "какие", "рейтинг", "отзывы", "обзор", "сравнение",
    "лучшие", "топ", "виды", "характеристики", "размеры", "инструкция",
    "гайд", "выбрать", "советы", "рекомендации", "отличия", "плюсы",
    "минусы", "можно",
}

_NAVIGATIONAL_SIGNALS = {
    "сайт", "официальный", "вход", "личный кабинет", "регистрация",
    "контакты", "адрес", "телефон", "карта",
}

_TRANSACTIONAL_SIGNALS = {
    "скачать", "установить", "подписаться", "зарегистрироваться",
    "войти", "оформить", "оплатить", "рассчитать", "калькулятор",
    "загрузить", "активировать",
}


def classify_intent(keyword: str) -> str:
    """Classify search intent of a keyword.

    Returns one of: commercial, informational, navigational, transactional.
    """
    words = set(keyword.lower().split())

    # Score each intent
    scores = {
        "commercial": len(words & _COMMERCIAL_SIGNALS),
        "informational": len(words & _INFORMATIONAL_SIGNALS),
        "navigational": len(words & _NAVIGATIONAL_SIGNALS),
        "transactional": len(words & _TRANSACTIONAL_SIGNALS),
    }

    # Check multi-word signals
    kw_lower = keyword.lower()
    for signal in ["интернет-магазин", "с доставкой", "в рассрочку", "в кредит", "со скидкой"]:
        if signal in kw_lower:
            scores["commercial"] += 2
    for signal in ["как выбрать", "что такое", "чем отличается", "плюсы и минусы", "можно ли"]:
        if signal in kw_lower:
            scores["informational"] += 2
    for signal in ["личный кабинет", "официальный сайт"]:
        if signal in kw_lower:
            scores["navigational"] += 2

    # Transactional verbs at start of query are strong signals
    first_word = kw_lower.split()[0] if kw_lower.split() else ""
    if first_word in _TRANSACTIONAL_SIGNALS:
        scores["transactional"] += 1

    best = max(scores, key=lambda k: scores[k])
    if scores[best] == 0:
        # Default: short keywords (1-2 words) are likely commercial,
        # longer ones are likely informational
        return "commercial" if len(words) <= 2 else "informational"
    return best


# ---------------------------------------------------------------------------
# Keyword expansion
# ---------------------------------------------------------------------------

def expand_with_commercial(seed: str) -> List[Dict[str, str]]:
    """Add commercial modifiers to a seed keyword."""
    results: List[Dict[str, str]] = []
    for mod in COMMERCIAL_MODIFIERS:
        # Prepend or append based on modifier
        if mod in ("купить", "заказать"):
            kw = f"{mod} {seed}"
        elif mod in ("с доставкой", "в рассрочку", "в кредит", "со скидкой"):
            kw = f"{seed} {mod}"
        elif mod in ("цена", "стоимость"):
            kw = f"{seed} {mod}"
        elif mod in ("каталог", "интернет-магазин"):
            kw = f"{seed} {mod}"
        else:
            kw = f"{seed} {mod}"
        results.append({"keyword": kw, "intent": "commercial", "modifier_type": "commercial"})
    return results


def expand_with_informational(seed: str) -> List[Dict[str, str]]:
    """Add informational modifiers to a seed keyword."""
    results: List[Dict[str, str]] = []
    for mod in INFORMATIONAL_MODIFIERS:
        if mod in ("как выбрать", "какой выбрать", "чем отличается"):
            kw = f"{mod} {seed}"
        else:
            kw = f"{seed} {mod}"
        results.append({"keyword": kw, "intent": "informational", "modifier_type": "informational"})
    return results


def expand_with_questions(seed: str) -> List[Dict[str, str]]:
    """Generate question-form keywords."""
    results: List[Dict[str, str]] = []
    for template in QUESTION_TEMPLATES:
        kw = template.format(kw=seed)
        results.append({"keyword": kw, "intent": "informational", "modifier_type": "question"})
    return results


def expand_with_geo(seed: str, cities: Optional[List[str]] = None) -> List[Dict[str, str]]:
    """Add geo-modifiers to a seed keyword."""
    geo_list = cities if cities else DEFAULT_GEO_MODIFIERS[:5]  # top-5 by default
    results: List[Dict[str, str]] = []
    for city in geo_list:
        kw_post = f"{seed} {city}"
        kw_pre = f"{seed} в {city}" if not city.startswith("в ") else f"{seed} {city}"
        results.append({"keyword": kw_post, "intent": "commercial", "modifier_type": "geo"})
        if kw_pre != kw_post:
            results.append({"keyword": kw_pre, "intent": "commercial", "modifier_type": "geo"})
    return results


def expand_with_morphology(seed: str) -> List[Dict[str, str]]:
    """Generate morphological variations of the seed keyword.

    Applies case forms to each word in the seed and builds combinations.
    To keep output manageable, only applies to the last word (noun head).
    """
    words = seed.split()
    if not words:
        return []

    results: List[Dict[str, str]] = []

    # Apply morphology to the last word (typically the head noun)
    head = words[-1]
    prefix = " ".join(words[:-1])
    case_forms = _generate_case_forms(head)
    plural_forms = _generate_plural_forms(head)

    all_forms = set(case_forms) | set(plural_forms)
    all_forms.discard(head)  # Remove original

    for form in sorted(all_forms):
        if prefix:
            kw = f"{prefix} {form}"
        else:
            kw = form
        results.append({
            "keyword": kw,
            "intent": classify_intent(kw),
            "modifier_type": "morphological",
        })

    return results


def expand_with_longtail(seed: str) -> List[Dict[str, str]]:
    """Generate long-tail variations by combining seed with common qualifiers."""
    qualifiers = [
        "для дома", "для квартиры", "для офиса", "для дачи",
        "своими руками", "на заказ", "по размерам",
        "новый", "б/у", "бывший в употреблении",
        "маленький", "большой", "угловой", "раскладной", "модульный",
        "современный", "классический", "премиум", "эконом",
        "2024", "2025", "2026",
    ]

    results: List[Dict[str, str]] = []
    for qual in qualifiers:
        kw = f"{seed} {qual}"
        results.append({
            "keyword": kw,
            "intent": classify_intent(kw),
            "modifier_type": "longtail",
        })
    return results


def expand_keywords(
    seeds: List[str],
    geo: Optional[List[str]] = None,
    include_commercial: bool = True,
    include_informational: bool = True,
    include_questions: bool = True,
    include_geo: bool = True,
    include_morphology: bool = True,
    include_longtail: bool = True,
) -> Dict[str, Any]:
    """Expand seed keywords into a full keyword list.

    Parameters
    ----------
    seeds : list of str
        1-3 seed keywords to expand.
    geo : list of str, optional
        Custom list of cities/regions for geo-expansion.
    include_commercial : bool
        Include commercial modifier expansions.
    include_informational : bool
        Include informational modifier expansions.
    include_questions : bool
        Include question-form expansions.
    include_geo : bool
        Include geo-modifier expansions.
    include_morphology : bool
        Include morphological variations.
    include_longtail : bool
        Include long-tail variations.

    Returns
    -------
    dict
        Expanded keywords with metadata.
    """
    all_keywords: List[Dict[str, str]] = []
    seen: Set[str] = set()

    def _add(entries: List[Dict[str, str]], source_seed: str) -> None:
        for entry in entries:
            kw_norm = entry["keyword"].strip().lower()
            if kw_norm and kw_norm not in seen:
                seen.add(kw_norm)
                entry["keyword"] = kw_norm
                entry["source_seed"] = source_seed
                all_keywords.append(entry)

    for seed in seeds:
        seed_clean = seed.strip().lower()
        if not seed_clean:
            continue

        # The seed itself
        if seed_clean not in seen:
            seen.add(seed_clean)
            all_keywords.append({
                "keyword": seed_clean,
                "intent": classify_intent(seed_clean),
                "modifier_type": "seed",
                "source_seed": seed_clean,
            })

        if include_commercial:
            _add(expand_with_commercial(seed_clean), seed_clean)

        if include_informational:
            _add(expand_with_informational(seed_clean), seed_clean)

        if include_questions:
            _add(expand_with_questions(seed_clean), seed_clean)

        if include_geo:
            _add(expand_with_geo(seed_clean, geo), seed_clean)

        if include_morphology:
            _add(expand_with_morphology(seed_clean), seed_clean)

        if include_longtail:
            _add(expand_with_longtail(seed_clean), seed_clean)

    # Build stats
    intent_counts: Dict[str, int] = {}
    type_counts: Dict[str, int] = {}
    for entry in all_keywords:
        intent = entry.get("intent", "unknown")
        intent_counts[intent] = intent_counts.get(intent, 0) + 1
        mtype = entry.get("modifier_type", "unknown")
        type_counts[mtype] = type_counts.get(mtype, 0) + 1

    return {
        "seeds": seeds,
        "keywords": all_keywords,
        "stats": {
            "total": len(all_keywords),
            "by_intent": intent_counts,
            "by_type": type_counts,
        },
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Keyword expander for Yandex SEO"
    )
    parser.add_argument(
        "--seeds", "-s",
        nargs="+",
        type=str,
        required=True,
        help="1-3 seed keywords to expand",
    )
    parser.add_argument(
        "--geo", "-g",
        nargs="*",
        type=str,
        default=None,
        help="Custom geo-modifiers (cities/regions)",
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        default=None,
        help="Output JSON file (prints to stdout if omitted)",
    )
    parser.add_argument(
        "--no-commercial",
        action="store_true",
        help="Skip commercial modifier expansion",
    )
    parser.add_argument(
        "--no-informational",
        action="store_true",
        help="Skip informational modifier expansion",
    )
    parser.add_argument(
        "--no-questions",
        action="store_true",
        help="Skip question-form expansion",
    )
    parser.add_argument(
        "--no-geo",
        action="store_true",
        help="Skip geo-modifier expansion",
    )
    parser.add_argument(
        "--no-morphology",
        action="store_true",
        help="Skip morphological variations",
    )
    parser.add_argument(
        "--no-longtail",
        action="store_true",
        help="Skip long-tail variations",
    )

    args = parser.parse_args()

    if len(args.seeds) > 3:
        print("Warning: more than 3 seeds provided. Using first 3.", file=sys.stderr)
        args.seeds = args.seeds[:3]

    result = expand_keywords(
        seeds=args.seeds,
        geo=args.geo,
        include_commercial=not args.no_commercial,
        include_informational=not args.no_informational,
        include_questions=not args.no_questions,
        include_geo=not args.no_geo,
        include_morphology=not args.no_morphology,
        include_longtail=not args.no_longtail,
    )

    output_str = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output_str)
        print(f"Wrote {result['stats']['total']} keywords to {args.output}", file=sys.stderr)
    else:
        print(output_str)


if __name__ == "__main__":
    main()
