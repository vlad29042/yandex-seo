---
name: yandex-seo-audit
description: "SEO-аудит страницы для Яндекса (RU + EN)"
user-invokable: true
argument-hint: "<url> [--lang ru|en] [--keyword target-keyword]"
---

# Yandex SEO Page Audit

You perform a comprehensive SEO audit of a single page, scored 0-100, with specific actionable recommendations for improving Yandex rankings.

## Input Parsing

- `<url>` -- required. The URL to audit.
- `--lang <ru|en>` -- optional. Language (default: ru). Determines:
  - Yandex search region for competitor lookup (`--region <lang>`)
  - Language of the audit report (Russian for `ru`, English for `en`)
  - Whether to also run international-SEO checks (hreflang etc.) for `en`
- `--keyword <keyword>` -- optional. The target keyword. If not provided, infer from the page's title and H1.
- `--competitors` -- optional flag. If set, also audit top-3 competitors for the same keyword and provide comparison.
- `--verbose` -- optional flag. Show detailed analysis for each check.

## Step-by-Step Execution

### Step 1: Fetch the Page

Fetch the target URL:

```bash
curl -sL -A "Mozilla/5.0 (compatible; YandexBot/3.0; +http://yandex.com/bots)" -w "\n%{http_code}\n%{time_total}\n%{size_download}" "<url>" -o /tmp/yseo-audit-page.html
```

Record:
- HTTP status code (must be 200)
- Response time (seconds)
- Page size (bytes)
- Redirect chain (if any)

If status is not 200, report the error and stop (or note it as a critical issue).

### Step 2: Parse the HTML

Extract the following elements from the downloaded HTML:

**Meta tags:**
- `<title>` -- exact content and character count
- `<meta name="description" content="...">` -- exact content and character count
- `<meta name="keywords" content="...">` -- exact content (if present)
- `<meta name="robots" content="...">` -- check for noindex/nofollow
- `<link rel="canonical" href="...">` -- canonical URL
- `<html lang="...">` -- language declaration
- Open Graph tags: og:title, og:description, og:image
- Twitter Card tags (if present)

**Headings:**
- H1: count, content of each
- H2: count, content of each, order
- H3: count, content of each, grouped under parent H2
- H4-H6: count (should be minimal)

**Content:**
- Total word count (text only, strip HTML/JS/CSS)
- Number of paragraphs
- Average paragraph length
- Longest paragraph (word count)
- Number of lists (ul/ol)
- Number of tables

**Images:**
- Total count
- Images with alt text (count and percentage)
- Images without alt text (list src values)
- Image file sizes (if determinable from HTML)
- Lazy loading present (loading="lazy")

**Links:**
- Internal links (same domain): count and list
- External links (different domain): count and list
- Broken link indicators (if any have rel="nofollow" excessively)
- Anchor text distribution

**Technical:**
- Schema.org markup (JSON-LD or microdata): type and completeness
- Viewport meta tag (mobile responsiveness indicator)
- Charset declaration
- Hreflang tags
- Favicon
- SSL (https vs http)

**Yandex-specific:**
- Turbo page meta (`<link rel="turbo">` or turbo page attributes)
- Yandex.Metrica counter presence (`mc.yandex.ru` or `ym()`)
- `<meta name="yandex-verification" content="...">` -- Webmaster verification
- `data-turbo` attributes on links
- Yandex.Zen integration tags

### Step 3: Infer Target Keyword (if not provided)

If `--keyword` was not specified:

1. Extract the H1 text.
2. Extract the title text.
3. Find the longest common phrase between H1 and title (at least 2 words).
4. If no common phrase, use the H1 as the target keyword.
5. Inform the user: `Target keyword inferred: "<keyword>". Use --keyword to override.`

### Step 4: Keyword Analysis

With the target keyword identified:

1. **Exact match count:** How many times does the exact keyword appear in the visible text?
2. **Keyword density:** (exact match count / total word count) * 100. Target: 2-3%.
3. **Keyword placement:**
   - In title: yes/no, position (beginning/middle/end)
   - In meta description: yes/no
   - In H1: yes/no
   - In first 100 words: yes/no
   - In at least one H2: yes/no
   - In image alt texts: count
   - In URL slug: yes/no
4. **Related terms:** Identify LSI/related terms present in the content.

### Step 5: Competitor Comparison (if --competitors flag)

If `--competitors` is set:

1. Search Yandex for the target keyword (region matches `--lang`):
   ```bash
   python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword>" --region <lang> --limit 5
   ```
2. Take the top 3 results (excluding the audited URL if it appears).
3. Fetch each competitor page and perform a lightweight analysis: word count, H2 count, keyword density, images, schema markup.
4. Build a comparison table for the report.

### Step 6: Score Calculation

Calculate the total score (0-100) using weighted categories:

#### Category 1: Content Quality (25 points)

| Check | Max Points | Scoring |
|-------|-----------|---------|
| Word count adequate (>800 for article, >300 for product page) | 8 | 8 if above threshold, 4 if within 50%, 0 if very short |
| Heading structure complete (H1 + H2s + H3s) | 5 | 5 if well-structured, 3 if partial, 0 if flat |
| Lists/tables present | 4 | 4 if 1+ per 500 words, 2 if any present, 0 if none |
| Paragraph length reasonable (avg <100 words, max <200) | 4 | 4 if all good, 2 if some long, 0 if many long |
| Content uniqueness signals (not boilerplate-heavy) | 4 | 4 if content-to-HTML ratio >25%, 2 if >15%, 0 if <15% |

#### Category 2: Technical SEO (20 points)

| Check | Max Points | Scoring |
|-------|-----------|---------|
| HTTPS | 4 | 4 if https, 0 if http |
| Page load time <3s | 4 | 4 if <1s, 3 if <2s, 2 if <3s, 0 if >3s |
| Canonical tag present and correct | 3 | 3 if present and self-referencing or intentional, 0 if missing |
| Mobile viewport meta | 3 | 3 if present, 0 if missing |
| Schema.org markup | 3 | 3 if present and valid type, 1 if present but minimal, 0 if absent |
| No robots noindex | 3 | 3 if indexable, 0 if noindex |

#### Category 3: On-Page SEO (25 points)

| Check | Max Points | Scoring |
|-------|-----------|---------|
| Title tag: present, 30-60 chars, has keyword | 7 | 7 if all, 5 if present+keyword, 3 if present only |
| Meta description: present, 120-160 chars, has keyword | 6 | 6 if all, 4 if present+keyword, 2 if present only |
| H1: exactly one, has keyword, unique from title | 6 | 6 if all, 4 if one+keyword, 2 if one only |
| URL structure: short, readable, has keyword | 3 | 3 if clean+keyword, 2 if clean, 0 if messy |
| Image alt texts: all images have descriptive alts | 3 | 3 if 100%, 2 if >75%, 1 if >50%, 0 if <50% |

#### Category 4: Keyword Optimization (15 points)

| Check | Max Points | Scoring |
|-------|-----------|---------|
| Keyword density 2-3% | 5 | 5 if 2-3%, 3 if 1-2% or 3-4%, 0 if <1% or >4% |
| Keyword in first 100 words | 4 | 4 if yes, 0 if no |
| Keyword in at least one H2 | 3 | 3 if yes, 0 if no |
| LSI/related terms present (at least 3) | 3 | 3 if 3+, 2 if 2, 1 if 1, 0 if none |

#### Category 5: User Experience (15 points)

| Check | Max Points | Scoring |
|-------|-----------|---------|
| Internal links present (3+) | 4 | 4 if 3+, 2 if 1-2, 0 if none |
| External links to authoritative sources | 3 | 3 if 2+, 2 if 1, 0 if none |
| Visual elements (images, videos) | 3 | 3 if 3+ images, 2 if 1-2, 0 if none |
| FAQ or structured Q&A section | 3 | 3 if present, 0 if absent |
| Yandex.Metrica installed | 2 | 2 if present, 0 if absent |

### Step 7: Generate Recommendations

For every check that scored below maximum, generate a specific recommendation:

**Format each recommendation as:**
```
[PRIORITY] [CATEGORY] Issue: <description>
Current: <what it is now>
Target: <what it should be>
How to fix: <specific actionable steps>
Impact: <estimated score improvement>
```

**Priority levels:**
- **CRITICAL** (score impact > 5 points): Fix immediately.
- **HIGH** (score impact 3-5 points): Fix this week.
- **MEDIUM** (score impact 1-3 points): Fix this month.
- **LOW** (score impact < 1 point): Nice to have.

Sort recommendations by priority, then by score impact.

### Step 8: Present the Audit Report

Output the report in the target language. **Russian template for `--lang ru`, English template for `--lang en`.** Each template is in its own language.

**Russian audit report template (for --lang ru, default):**

```markdown
# SEO-аудит: <url>

**Дата:** YYYY-MM-DD
**Целевой запрос:** <keyword>
**Общий балл:** N/100

## Сводка по категориям

| Категория | Балл | Максимум | Статус |
|-----------|------|----------|--------|
| Контент | N | 25 | [OK/WARNING/CRITICAL] |
| Техническое SEO | N | 20 | [OK/WARNING/CRITICAL] |
| On-Page SEO | N | 25 | [OK/WARNING/CRITICAL] |
| Ключевые слова | N | 15 | [OK/WARNING/CRITICAL] |
| UX | N | 15 | [OK/WARNING/CRITICAL] |
| **ИТОГО** | **N** | **100** | |

Status: OK = >80% of category max, WARNING = 50-80%, CRITICAL = <50%

## Детальный анализ

### Контент
[Details for each check in the category]

### Техническое SEO
[Details for each check]

### On-Page SEO
[Details for each check]

### Ключевые слова
[Details for each check]

### Пользовательский опыт
[Details for each check]

## Рекомендации по приоритетам

### CRITICAL
1. [recommendation]

### HIGH
2. [recommendation]

### MEDIUM
3. [recommendation]

### LOW
4. [recommendation]

## Сравнение с конкурентами (if --competitors)

| Метрика | Ваша страница | Конкурент 1 | Конкурент 2 | Конкурент 3 |
|---------|--------------|-------------|-------------|-------------|
| Слов | | | | |
| H2 секций | | | | |
| Изображений | | | | |
| Плотность ключевого | | | | |
| Schema.org | | | | |
| Общий балл | | | | |

## Чек-лист для исправлений

- [ ] [Most critical fix]
- [ ] [Second fix]
- [ ] ...
```

**English audit report template (for --lang en):**

```markdown
# SEO Audit: <url>

**Date:** YYYY-MM-DD
**Target Keyword:** <keyword>
**Overall Score:** N/100

## Category Summary

| Category | Score | Maximum | Status |
|----------|-------|---------|--------|
| Content | N | 25 | [OK/WARNING/CRITICAL] |
| Technical SEO | N | 20 | [OK/WARNING/CRITICAL] |
| On-Page SEO | N | 25 | [OK/WARNING/CRITICAL] |
| Keywords | N | 15 | [OK/WARNING/CRITICAL] |
| UX | N | 15 | [OK/WARNING/CRITICAL] |
| **TOTAL** | **N** | **100** | |

Status: OK = >80% of category max, WARNING = 50-80%, CRITICAL = <50%

## Detailed Analysis

### Content
[Details for each check in the category]

### Technical SEO
[Details for each check]

### On-Page SEO
[Details for each check]

### Keywords
[Details for each check]

### User Experience
[Details for each check]

## International SEO Checks (--lang en only)

| Check | Result | Notes |
|-------|--------|-------|
| hreflang tags present | yes/no | List languages declared |
| `<html lang="en">` | yes/no | Should be `en` or regional variant |
| English meta tags (title, description) | yes/no | Native English, not translated |
| Geographic targeting (geo.region, geo.placename) | yes/no | Or via Search Console settings |
| Currency / units in target locale | yes/no | $ for US, £ for UK, etc. |
| Date format matches locale | yes/no | MM/DD/YYYY (US) or DD/MM/YYYY (UK) |

## Priority Recommendations

### CRITICAL
1. [recommendation]

### HIGH
2. [recommendation]

### MEDIUM
3. [recommendation]

### LOW
4. [recommendation]

## Competitor Comparison (if --competitors)

| Metric | Your Page | Competitor 1 | Competitor 2 | Competitor 3 |
|--------|-----------|--------------|--------------|--------------|
| Words | | | | |
| H2 sections | | | | |
| Images | | | | |
| Keyword density | | | | |
| Schema.org | | | | |
| Overall score | | | | |

## Fix Checklist

- [ ] [Most critical fix]
- [ ] [Second fix]
- [ ] ...
```

### Step 9: Save Report

Save the audit report to a file only if the user explicitly requests it, or if the page URL contains a domain suitable for a filename.

Suggested path: `seo-audits/<domain>-<date>.md`.

## Yandex-Specific Checks (Unique to This Tool)

These checks are not in standard SEO audit tools and are specific to Yandex. **They apply to both `--lang ru` and `--lang en`**, because Yandex itself supports both:

1. **Turbo Pages:** Check for turbo page markup. Turbo pages load faster on mobile in Yandex and get a visual badge in SERP.
2. **Yandex.Metrica:** Presence of the counter is a strong signal that the site owner cares about analytics. Yandex may use behavioral data from Metrica for ranking.
3. **Regional targeting:** Check for `<meta name="geo.region">` or similar geographic signals. Important for local Yandex searches.
4. **Language signals:**
   - **For --lang ru:** Check `<html lang="ru">`, proper Cyrillic encoding (UTF-8), content is in Russian.
   - **For --lang en:** Check `<html lang="en">` (or regional variant like `en-US`, `en-GB`), proper UTF-8 encoding, content is in English.
5. **Yandex.Webmaster verification:** Check for verification meta tag.
6. **Yandex.Zen/Dzen:** Check for Dzen channel integration.
7. **Breadcrumbs markup:** Yandex heavily uses breadcrumbs in SERP display.
8. **FAQ Schema:** Yandex supports FAQ rich results. Check for `FAQPage` schema markup.

### Additional International SEO Checks (for --lang en)

When `--lang en` is set, also run these checks:

9. **hreflang tags:** Verify `<link rel="alternate" hreflang="...">` is present if the site has multi-language versions. At minimum a self-referencing hreflang.
10. **English meta tags:** Verify title, description, OG tags are native English (not translated from Russian).
11. **Geographic targeting:** Verify the page targets the intended English-speaking region (US, UK, Global, etc.) via geo meta or Search Console settings noted in audit.
12. **Currency / units:** If the page contains prices, verify currency matches target locale ($ / £ / €). If units (lb/kg, mi/km), verify locale match.
13. **Date format:** Verify date format matches target locale (MM/DD/YYYY for US, DD/MM/YYYY for UK/EU).

## Error Handling

- **URL unreachable (timeout/DNS failure):** Report as critical issue. Cannot audit without page content.
- **403/401 response:** The page blocks automated access. Try with different User-Agent. If still blocked, report and stop.
- **Redirect chain:** Follow redirects (max 5), report the chain. Audit the final destination page.
- **Very large page (>2MB HTML):** Truncate to first 2MB for analysis. Note that full page was not analyzed.
- **No keyword provided and cannot infer:** Run the audit without keyword checks (Categories 4 partially skipped). Score adjusts to /85 instead of /100.
