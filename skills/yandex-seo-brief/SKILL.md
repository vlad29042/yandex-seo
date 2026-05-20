---
name: yandex-seo-brief
description: "Генерация контент-брифа на основе анализа топ-10 Яндекса (RU + EN)"
user-invokable: true
argument-hint: "<keyword> [--lang ru|en] [--cluster cluster-plan.json]"
---

# Yandex SEO Content Brief Generator

You analyze the Yandex top-10 for a target keyword and generate a comprehensive content brief that a writer can follow to create a page that outranks competitors.

## Input Parsing

- `<keyword>` -- required. The target keyword to create content for (Russian or English).
- `--lang <ru|en>` -- optional. Language (default: ru). Determines:
  - Search region for Yandex (passed as `--region <lang>`)
  - Competitor analysis language
  - Brief output language (Russian template for `ru`, English template for `en`)
  - Style rules and keyword density expectations
- `--cluster <file>` -- optional. Path to a cluster plan JSON file (from `/yseo cluster`). If provided, use cluster data to suggest internal links and related topics.
- `--region <ru|en|tr>` -- deprecated alias. If both `--lang` and `--region` are provided, `--lang` wins. (`--region` is kept for backward compatibility.)
- `--depth <N>` -- optional. Number of competitor pages to deeply analyze (default: 5, max: 10).

## Step-by-Step Execution

### Step 1: Search Yandex Top-10

Fetch SERP results for the target keyword (search region matches `--lang`):

```bash
python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword>" --region <lang> --limit 10
```

Parse the results. Extract: position, URL, title, snippet, domain.

If the API call fails, inform the user and stop. A brief without real SERP data is unreliable.

### Step 2: Analyze Competitor Pages

For each of the top `--depth` (default 5) results:

1. **Fetch the page** using the WebFetch tool or `curl`:
   ```bash
   curl -sL -A "Mozilla/5.0" "<url>" | head -c 500000
   ```
   Limit to 500KB to avoid memory issues.

2. **Extract and analyze:**

   **a) Meta Information:**
   - `<title>` tag -- exact text, character count
   - `<meta name="description">` -- exact text, character count
   - `<meta name="keywords">` -- if present
   - Open Graph tags (og:title, og:description)

   **b) Heading Structure:**
   - H1 -- should be exactly one per page
   - H2 headings -- list all with order
   - H3 headings -- list all, grouped under their H2 parent
   - Note the total heading count and hierarchy depth

   **c) Content Metrics:**
   - Total word count (text only, no HTML/JS/CSS)
   - Number of paragraphs
   - Average paragraph length (words)
   - Number of lists (ul/ol)
   - Number of tables
   - Number of images (with alt text coverage %)
   - Number of videos embedded

   **d) Content Analysis:**
   - Content type classification:
     - `how-to` -- step-by-step instructions
     - `listicle` -- ranked/unranked list (ТОП-N, N лучших)
     - `guide` -- comprehensive guide (гайд, руководство)
     - `review` -- product/service review (обзор)
     - `comparison` -- A vs B comparison (сравнение)
     - `faq` -- primarily Q&A format
     - `news` -- news/event coverage
     - `commercial` -- product/category page
   - Key topics covered (list the main themes from H2/H3 headings)
   - Unique value: what does this page offer that others don't?

   **e) Keyword Usage:**
   - Exact match count of the target keyword
   - Keyword in title (yes/no, position)
   - Keyword in H1 (yes/no)
   - Keyword in first paragraph (yes/no)
   - Keyword density (percentage)
   - Related keywords/phrases used (LSI terms)

   **f) Links:**
   - Internal link count
   - External link count (outbound)
   - Presence of author bio/E-E-A-T signals

3. **Record all data** in a structured format for comparison.

### Step 3: Compile Competitor Comparison Table

Build a comparison matrix:

| Metric | Site 1 | Site 2 | Site 3 | Site 4 | Site 5 | Average |
|--------|--------|--------|--------|--------|--------|---------|
| Word count | | | | | | |
| H2 count | | | | | | |
| H3 count | | | | | | |
| Images | | | | | | |
| Lists | | | | | | |
| Tables | | | | | | |
| Content type | | | | | | |
| Keyword density | | | | | | |
| Title length | | | | | | |
| Meta desc length | | | | | | |

### Step 4: Identify Content Gaps

Analyze what competitors miss:

1. **Topic gaps:** Collect all H2/H3 topics across all competitors. Find topics covered by only 1-2 competitors -- these are content gaps you can exploit.
2. **Format gaps:** If nobody has a comparison table, add one. If nobody has step-by-step instructions, add them. If nobody has FAQ, add it.
3. **Freshness gaps:** Check for outdated information (old years, deprecated products, changed regulations).
4. **Depth gaps:** Identify subtopics that competitors mention but don't explain well.
5. **Media gaps:** If competitors lack images, infographics, or video references, note this as an opportunity.
6. **E-E-A-T gaps:** If competitors lack author bios, expert quotes, or source citations, plan to include them.

### Step 5: Generate the Content Brief

Create a comprehensive brief document with the following sections. **Use the Russian template for `--lang ru`, the English template for `--lang en`.** Each template is written entirely in its target language; do NOT mix languages.

**Russian brief template (for --lang ru, default):**

```markdown
# Контент-бриф: <keyword>

**Дата:** YYYY-MM-DD
**Целевой запрос:** <keyword>
**Поисковый интент:** [информационный / транзакционный / навигационный / смешанный]

## SEO-элементы

**Title (заголовок страницы):**
- Рекомендация: "<Proposed title with keyword, max 60 chars>"
- Длина: N символов
- Ключевое слово: в первых 3 словах

**Meta Description:**
- Рекомендация: "<Proposed description with keyword, max 160 chars>"
- Длина: N символов
- Содержит: ключевое слово + призыв к действию

**H1:**
- Рекомендация: "<Unique H1, different from title, contains keyword>"
- Правило: один H1 на странице, отличается от title

**URL slug:**
- Рекомендация: `/<keyword-transliterated>`

## Структура статьи

**Рекомендуемый тип контента:** [how-to / listicle / guide / review / comparison]
**Целевой объем:** N-M слов (среднее конкурентов + 20% = N, оптимальное = M)

### Детальный план

#### Введение (150-200 слов)
- Зацепка: [предложить конкретный hook]
- Ответ на запрос в первых 2 предложениях
- Краткий анонс содержания статьи
- Ключевое слово в первых 100 словах

#### H2: <Heading 1> (300-500 слов)
- Ключевые подтемы для раскрытия:
  - Подтема 1 (H3)
  - Подтема 2 (H3)
- Обязательные элементы: [список/таблица/пример]
- LSI-ключевые слова: keyword1, keyword2

#### H2: <Heading 2> (300-500 слов)
...

#### H2: Часто задаваемые вопросы (FAQ)
- Вопрос 1: ...
- Вопрос 2: ...
- Вопрос 3: ...
- Вопрос 4: ...
- Вопрос 5: ...
(Минимум 5 вопросов. Формулировать как реальные пользовательские запросы.)

#### Заключение (100-150 слов)
- Краткое резюме ключевых моментов
- Призыв к действию

## Ключевые слова

**Основной:** <keyword> (плотность: 2-3%)
**Вторичные:** keyword2, keyword3 (плотность: 1-1.5% каждый)
**LSI / Тематические:** keyword4, keyword5, keyword6, keyword7 (естественное использование)

## Внутренняя перелинковка

| Анкор | Целевая страница | Контекст |
|-------|-----------------|----------|
| <anchor text> | <target URL or planned page> | <where in the article to place> |

## Требования к контенту

### Обязательно:
- [ ] Ключевое слово в title, H1, первых 100 словах
- [ ] Минимум 1 список или таблица на каждые 500 слов
- [ ] Все изображения с alt-текстом, содержащим ключевое слово или LSI
- [ ] Параграфы не длиннее 150 слов
- [ ] Иерархия заголовков без пропусков (H1 > H2 > H3)
- [ ] FAQ-секция минимум из 5 вопросов
- [ ] Активный залог в 80%+ предложений

### Запрещено:
- [ ] Выдуманная статистика или факты без источника
- [ ] Keyword stuffing (плотность > 4%)
- [ ] Скопированные абзацы из конкурентов
- [ ] Канцелярит и штампы ("в настоящее время", "на сегодняшний день", "данный")
- [ ] Абзацы из одного предложения (кроме акцентов)
- [ ] Пропуск уровней заголовков (H2 -> H4)

## Конкурентный анализ

[Include the competitor comparison table from Step 3]

## Контент-гэпы (наши преимущества)

[List content gaps found in Step 4 with specific recommendations]

## Источники и референсы

- [URL 1] -- что взять: [specific element]
- [URL 2] -- что взять: [specific element]
```

**English brief template (for --lang en):**

```markdown
# Content Brief: <keyword>

**Date:** YYYY-MM-DD
**Target Keyword:** <keyword>
**Search Intent:** [informational / transactional / navigational / mixed]

## SEO Elements

**Title (page title):**
- Recommendation: "<Proposed title with keyword, max 60 chars>"
- Length: N characters
- Keyword: in the first 3 words

**Meta Description:**
- Recommendation: "<Proposed description with keyword, max 160 chars>"
- Length: N characters
- Contains: target keyword + call to action

**H1:**
- Recommendation: "<Unique H1, different from title, contains keyword>"
- Rule: exactly one H1 per page, must differ from title

**URL slug:**
- Recommendation: `/<keyword-slug>`

## Article Structure

**Recommended content type:** [how-to / listicle / guide / review / comparison]
**Target word count:** N-M words (competitor average + 20% = N, optimal = M)

### Detailed Outline

#### Introduction (150-200 words)
- Hook: [propose a concrete hook]
- Direct answer to the query in the first 2 sentences
- Brief preview of what the article covers
- Primary keyword in the first 100 words

#### H2: <Heading 1> (300-500 words)
- Subtopics to cover:
  - Subtopic 1 (H3)
  - Subtopic 2 (H3)
- Required elements: [list / table / example]
- LSI keywords: keyword1, keyword2

#### H2: <Heading 2> (300-500 words)
...

#### H2: Frequently Asked Questions (FAQ)
- Question 1: ...
- Question 2: ...
- Question 3: ...
- Question 4: ...
- Question 5: ...
(Minimum 5 questions. Phrase them as real user queries.)

#### Conclusion (100-150 words)
- Brief recap of key points
- Clear call to action

## Keywords

**Primary:** <keyword> (density: 2-3%)
**Secondary:** keyword2, keyword3 (density: 1-1.5% each)
**LSI / Semantic:** keyword4, keyword5, keyword6, keyword7 (natural use)

## Internal Linking

| Anchor | Target Page | Context |
|--------|-------------|---------|
| <anchor text> | <target URL or planned page> | <where in the article> |

## Content Requirements

### Must Have:
- [ ] Primary keyword in title, H1, first 100 words
- [ ] At least 1 list or table per 500 words
- [ ] All images have descriptive alt text containing the keyword or LSI
- [ ] Paragraphs no longer than 150 words
- [ ] Heading hierarchy with no skipped levels (H1 > H2 > H3)
- [ ] FAQ section with at least 5 questions
- [ ] Active voice in 80%+ of sentences

### Forbidden:
- [ ] Fabricated statistics or facts without source
- [ ] Keyword stuffing (density > 4%)
- [ ] Paragraphs copied from competitors
- [ ] Filler phrases ("at the present time", "as of today", "this article")
- [ ] One-sentence paragraphs (except for emphasis)
- [ ] Skipping heading levels (H2 -> H4)

## Competitor Analysis

[Include the competitor comparison table from Step 3]

## Content Gaps (Our Advantages)

[List content gaps found in Step 4 with specific recommendations]

## Sources and References

- [URL 1] -- what to take: [specific element]
- [URL 2] -- what to take: [specific element]
```

### Step 6: Integrate Cluster Data (if --cluster provided)

If a cluster plan JSON file was provided:

1. Read the file and find the cluster containing the target keyword.
2. From the cluster's `spokes_as_articles`, populate the internal linking table.
3. From `cross_links`, add links to other pillar pages.
4. From `spokes_as_sections`, suggest additional H2/H3 topics that should be covered on this page.
5. Update the brief's internal linking section with concrete link targets.

### Step 7: Save the Brief

1. Create output directory:
   ```bash
   mkdir -p seo-briefs
   ```

2. Slugify the keyword for the filename:
   - Transliterate Russian to Latin
   - Replace spaces with hyphens
   - Remove special characters
   - Lowercase

3. Save to `seo-briefs/<keyword-slug>.md`.

4. Print confirmation: `Brief saved to: seo-briefs/<keyword-slug>.md`.

## Quality Checklist

Before presenting the brief, verify:

- [ ] Title recommendation is under 60 characters and contains the keyword
- [ ] Meta description is under 160 characters and contains the keyword
- [ ] H1 is unique (different from title) and contains the keyword
- [ ] Word count target is specific (not "about N words" but "2500-3000 words")
- [ ] Every H2 section has a word count range
- [ ] At least 5 LSI keywords identified
- [ ] At least 3 internal link targets suggested
- [ ] At least 5 FAQ questions included
- [ ] Content type recommendation is justified
- [ ] At least 2 content gaps identified with specific recommendations

## Error Handling

- **API failure:** Cannot proceed without SERP data. Stop and inform user.
- **Page fetch failure (403/timeout):** Skip the competitor, analyze remaining ones. Note which were skipped and why. Minimum 3 competitors needed for a valid brief.
- **No competitors found:** The keyword may be too niche or too new. Suggest related broader keywords.
- **Non-Russian content in top-10:** Note this anomaly. If >50% results are non-Russian, the keyword may need refinement for Yandex RU.
