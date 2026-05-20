---
name: yandex-seo-cannibal
description: "Проверка каннибализации ключевых слов на сайте (RU + EN)"
user-invokable: true
argument-hint: "<domain> [--lang ru|en] [--keywords keywords.json]"
---

# Yandex SEO Cannibalization Check

You detect keyword cannibalization on a website -- when multiple pages compete for the same keyword in Yandex search results, diluting each other's ranking potential.

## Input Parsing

- `<domain>` -- required. The domain to check (e.g., `example.com`).
- `--lang <ru|en>` -- optional. Language (default: ru). Determines:
  - Yandex search region (`--region <lang>`)
  - Language of the cannibalization report
  - Note: cannibalization concept itself is language-agnostic, but searches and report text follow `--lang`.
- `--keywords <file>` -- optional. Path to a JSON file containing keywords to check. Format: `["keyword1", "keyword2", ...]` or cluster plan JSON from `/yseo cluster`.
- `--depth <N>` -- optional. How many Yandex results to check per keyword (default: 20, max: 50).
- `--min-severity <critical|high|medium|low>` -- optional. Only report issues at or above this severity (default: low).

## What is Keyword Cannibalization?

Cannibalization occurs when two or more pages from the same domain rank (or try to rank) for the same keyword. This causes:
- **Split authority:** Link equity and signals divided between pages.
- **Ranking instability:** Pages alternately appear/disappear from SERP.
- **Lower CTR:** Users see multiple suboptimal results instead of one strong one.
- **Wasted crawl budget:** Yandex crawls redundant pages.

## Step-by-Step Execution

### Step 1: Prepare Keyword List

**If `--keywords` is provided:**

1. Read the file.
2. If it's a simple JSON array of strings, use as-is.
3. If it's a cluster plan JSON (from `/yseo cluster`):
   - Extract all primary keywords from each cluster.
   - Extract all spoke keywords.
   - Deduplicate.
   - Use the full list.

**If no `--keywords` provided:**

1. Check for existing cluster plans in `seo-clusters/` directory:
   ```bash
   ls seo-clusters/*.json 2>/dev/null
   ```
2. If found, ask the user which one to use or use the most recent.
3. If no cluster plans exist, ask the user for keywords (in target language).

   **For --lang ru:**
   > Не предоставлен файл ключевых слов и не найдено кластер-планов. Укажите ключевые слова одним из способов:
   > - `/yseo cannibal example.com --keywords keywords.json`
   > - Сначала запустите `/yseo cluster <seed>`, чтобы сгенерировать кластер-план
   > - Или введите ключевые слова через запятую

   **For --lang en:**
   > No keyword file provided and no cluster plans found. Please provide keywords in one of these ways:
   > - `/yseo cannibal example.com --keywords keywords.json`
   > - First run `/yseo cluster <seed>` to generate a cluster plan
   > - Or type keywords separated by commas

### Step 2: Search Yandex for Each Keyword

For each keyword in the list:

1. Search Yandex for the keyword (standard, not site-restricted; region matches `--lang`):
   ```bash
   python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword>" --region <lang> --limit 20
   ```

2. From the results, find ALL URLs belonging to `<domain>`.

3. Record for each match:
   - Keyword
   - URL from the domain
   - Position in SERP
   - Title shown in SERP
   - Snippet shown in SERP

4. Add 1-second delay between API calls.

5. Print progress: `[N/total] Checking: <keyword>`.

### Step 3: Detect Cannibalization Issues

Analyze the collected data:

**For each keyword, count how many distinct URLs from the domain appear in the top-20:**

- **0 URLs:** Domain doesn't rank for this keyword. Not a cannibalization issue. Note as "not ranking" for reference.
- **1 URL:** Normal. No cannibalization. Record the ranking position for reference.
- **2+ URLs:** Potential cannibalization. Analyze further.

**For keywords with 2+ domain URLs, determine severity:**

#### CRITICAL Severity
Conditions (ANY of these):
- 3+ pages from the domain in top-20 for the same keyword.
- 2 pages both in top-10, within 3 positions of each other.
- 2 pages with nearly identical title tags (>70% word overlap).
- Pages are alternating in SERP (historical data if available).

Impact: Severe ranking dilution. Immediate action required.

#### HIGH Severity
Conditions:
- 2 pages in top-20, same search intent (both informational, both commercial, etc.).
- 2 pages in top-20, significant content overlap (similar headings, topics).
- One page ranking in top-10, another in positions 11-20 for the same keyword.

Impact: Noticeable ranking dilution. Fix within a week.

#### MEDIUM Severity
Conditions:
- 2 pages in top-20, but different search intents (one informational, one commercial).
- 2 pages in top-20, but one is clearly subordinate (e.g., category page + product page).
- Pages in positions 15-20 (low SERP, less impact).

Impact: Moderate. Monitor and fix if either page drops.

#### LOW Severity
Conditions:
- 2 pages from the domain, but for different variations of the keyword (e.g., singular vs plural).
- Domain pages appear for related but distinct keywords within the same cluster.
- One page is a blog post, another is a landing page (different funnel stages).

Impact: Minor. Address during regular content maintenance.

### Step 4: Analyze Each Cannibalization Case

For each detected case (severity >= min-severity):

1. **Fetch both competing pages** (or all if 3+):
   ```bash
   curl -sL "<url1>" | head -c 200000
   curl -sL "<url2>" | head -c 200000
   ```

2. **Compare the pages:**
   - Title similarity (word overlap percentage)
   - H1 similarity
   - H2 topics overlap (how many H2s cover the same subtopic)
   - Content length comparison
   - Keyword density on each page
   - Internal links pointing to each page
   - Backlink signals (if determinable from content)
   - Publication/update date
   - Content quality indicators

3. **Determine the stronger page:**
   - Higher SERP position
   - More comprehensive content (word count + topic coverage)
   - Better on-page optimization (keyword placement)
   - More internal links pointing to it
   - More recent update date

4. **Generate specific recommendation** (see Step 5).

### Step 5: Generate Recommendations

For each cannibalization case, recommend ONE of these actions:

#### Action: MERGE
**When:** Both pages have unique valuable content, but neither is comprehensive enough alone.
**How:**
1. Pick the stronger URL as the canonical.
2. Take unique content from the weaker page and integrate into the stronger one.
3. Set up a 301 redirect from the weaker URL to the stronger one.
4. Update internal links to point to the surviving URL.

#### Action: REDIRECT
**When:** One page is clearly stronger and the weaker page adds no unique value.
**How:**
1. Set up a 301 redirect from the weaker URL to the stronger one.
2. Update internal links.
3. Delete or noindex the weaker page.

#### Action: RE-OPTIMIZE
**When:** Both pages have distinct value but target the same keyword accidentally.
**How:**
1. Keep both pages.
2. Re-optimize the weaker page for a different (related) keyword from the same cluster.
3. Update the weaker page's title, H1, meta description to target the new keyword.
4. Adjust internal linking to differentiate the two pages.
5. Add a cross-link between the pages with appropriate anchor text.

#### Action: CANONICAL
**When:** Pages are intentionally similar (e.g., regional variants, print version) but shouldn't both rank.
**How:**
1. Add `<link rel="canonical" href="<stronger-url>">` to the weaker page.
2. Keep both pages accessible for users.

#### Action: NOINDEX
**When:** The weaker page serves a user purpose (e.g., filtered view, tag page) but shouldn't rank.
**How:**
1. Add `<meta name="robots" content="noindex, follow">` to the weaker page.
2. Keep the page for user navigation.

### Step 6: Generate Action Plan

Create a prioritized action plan in the target language. **RU template for `--lang ru`, EN template for `--lang en`.**

**Russian action plan template (for --lang ru, default):**

```markdown
## План действий по устранению каннибализации

### Срочные (CRITICAL)
1. **Ключевое слово:** "<keyword>"
   - Страница A: <url1> (позиция N)
   - Страница B: <url2> (позиция M)
   - Действие: MERGE
   - Оставить: <url1> (более полный контент, выше в выдаче)
   - Перенести из <url2>: [specific content sections]
   - Редирект: <url2> → <url1> (301)

### Важные (HIGH)
2. ...

### Средние (MEDIUM)
3. ...

### Низкие (LOW)
4. ...
```

**English action plan template (for --lang en):**

```markdown
## Action Plan to Resolve Cannibalization

### Urgent (CRITICAL)
1. **Keyword:** "<keyword>"
   - Page A: <url1> (position N)
   - Page B: <url2> (position M)
   - Action: MERGE
   - Keep: <url1> (more comprehensive content, higher SERP position)
   - Migrate from <url2>: [specific content sections]
   - Redirect: <url2> -> <url1> (301)

### Important (HIGH)
2. ...

### Medium (MEDIUM)
3. ...

### Low (LOW)
4. ...
```

### Step 7: Present the Report

Output the report in the target language. **Russian template for `--lang ru`, English template for `--lang en`.**

**Russian report template (for --lang ru, default):**

```markdown
# Каннибализация: <domain>

**Дата:** YYYY-MM-DD
**Проверено ключевых слов:** N
**Обнаружено проблем:** N

## Сводка

| Серьезность | Количество | Рекомендуемое действие |
|-------------|-----------|----------------------|
| CRITICAL | N | Немедленно исправить |
| HIGH | N | Исправить в течение недели |
| MEDIUM | N | Исправить в течение месяца |
| LOW | N | При плановом обновлении |

## Не ранжируемые запросы

Домен не найден в топ-20 для следующих ключевых слов:
- keyword1
- keyword2
(Это не каннибализация, но указывает на необходимость создания контента.)

## Детальный анализ по проблемам

### CRITICAL

#### 1. "<keyword>" -- 3 страницы конкурируют

| URL | Позиция | Title | Контент (слов) |
|-----|---------|-------|---------------|
| <url1> | 4 | <title1> | 2500 |
| <url2> | 7 | <title2> | 1800 |
| <url3> | 15 | <title3> | 900 |

**Анализ:** <description of the overlap and problem>
**Рекомендация:** MERGE url2 и url3 в url1. 301 редиректы.
**Конкретные шаги:**
1. <step>
2. <step>
3. <step>

### HIGH
...

## План действий

[Prioritized action plan from Step 6]

## Внутренняя перелинковка после исправлений

After resolving cannibalization, update these internal links:
| Старый URL | Новый URL | Страницы со ссылкой |
|-----------|----------|-------------------|
| <old> | <new> | <pages linking to old> |
```

**English report template (for --lang en):**

```markdown
# Cannibalization: <domain>

**Date:** YYYY-MM-DD
**Keywords Checked:** N
**Issues Detected:** N

## Summary

| Severity | Count | Recommended Action |
|----------|-------|---------------------|
| CRITICAL | N | Fix immediately |
| HIGH | N | Fix within a week |
| MEDIUM | N | Fix within a month |
| LOW | N | Address during regular maintenance |

## Non-Ranking Queries

The domain does NOT appear in the top-20 for these keywords:
- keyword1
- keyword2
(Not cannibalization, but indicates a content gap to fill.)

## Detailed Issue Analysis

### CRITICAL

#### 1. "<keyword>" -- 3 pages competing

| URL | Position | Title | Content (words) |
|-----|----------|-------|------------------|
| <url1> | 4 | <title1> | 2500 |
| <url2> | 7 | <title2> | 1800 |
| <url3> | 15 | <title3> | 900 |

**Analysis:** <description of the overlap and problem>
**Recommendation:** MERGE url2 and url3 into url1. 301 redirects.
**Specific steps:**
1. <step>
2. <step>
3. <step>

### HIGH
...

## Action Plan

[Prioritized action plan from Step 6]

## Internal Linking After Fixes

After resolving cannibalization, update these internal links:
| Old URL | New URL | Pages Linking to Old |
|---------|---------|----------------------|
| <old> | <new> | <pages linking to old> |
```

### Step 8: Save Report

```bash
mkdir -p seo-audits
```

Save to `seo-audits/<domain>-cannibal-<date>.md`.

## Edge Cases

- **Large keyword list (100+):** Warn user about API call count and time. Suggest splitting into batches of 50.
- **Domain not ranking for any keyword:** Report this. Suggest running `/yseo audit` on the homepage first.
- **All keywords have single ranking:** No cannibalization. Congratulate the user and suggest running `/yseo cluster` to find new keyword opportunities.
- **Subdomains:** Treat `www.example.com` and `example.com` as the same domain. But `blog.example.com` and `shop.example.com` as different unless the user specifies otherwise.
- **Trailing slashes and URL normalization:** Normalize URLs before comparison (lowercase domain, strip trailing slash, remove tracking parameters like utm_*).

## Error Handling

- **API key not set:** Stop immediately with config guidance.
- **API rate limit:** Wait and retry. Save partial results.
- **Page fetch failure (for comparison):** Note that deep comparison was not possible for that URL pair. Still report the issue based on SERP data alone.
- **No keywords provided and no cluster plans:** Ask the user. Do not proceed without keywords.
