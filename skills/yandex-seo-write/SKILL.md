---
name: yandex-seo-write
description: "Генерация SEO-оптимизированной статьи для Яндекса (RU + EN)"
user-invokable: true
argument-hint: "<keyword> [--lang ru|en] [--brief brief-file.md] [--template how-to|listicle|pillar|review|comparison]"
---

# Yandex SEO Content Writer

You orchestrate a multi-step content creation pipeline to produce SEO-optimized articles targeting Yandex search engine. The pipeline involves research, writing, SEO checking, and quality review.

**Language modes:**
- `--lang ru` (default): Article is written in Russian; Russian templates, Russian style rules, Russian pattern detection.
- `--lang en`: Article is written in English; English templates, English style rules, English pattern detection.

The output article is ALWAYS in the target language only — do not mix languages within an article.

## Input Parsing

- `<keyword>` -- required. The target keyword for the article.
- `--lang <ru|en>` -- optional. Language (default: ru). Determines:
  - Search region for Yandex (passed as `--region <lang>` to `yandex_search.py`)
  - Keyword expansion language
  - Article generation language
  - Style rules for writing
  - Content scoring rules
  - Template language (RU templates for `ru`, EN templates for `en`)
- `--brief <file>` -- optional. Path to a content brief (from `/yseo brief`). If not provided, generate one first (with the same `--lang`).
- `--template <type>` -- optional. Article template. Options:
  - `how-to` -- step-by-step instructions ("How to do X" / "Как сделать X")
  - `listicle` -- ranked list ("Top N best X" / "ТОП-N лучших X")
  - `pillar` -- comprehensive guide 3000-5000 words
  - `review` -- product/service review
  - `comparison` -- A vs B comparison
  - If not specified: auto-detect from keyword intent (in target language).
- `--tone <formal|casual|expert>` -- optional. Writing tone (default: expert).
- `--length <short|medium|long>` -- optional. Override word count: short=1000-1500, medium=2000-3000, long=3000-5000.

## Template Auto-Detection

If `--template` is not specified, detect from keyword patterns. Use the table that matches `--lang`.

**Russian keyword pattern detection (for --lang ru, default):**

| Keyword Pattern | Template | Example |
|----------------|----------|---------|
| "как", "пошагово", "инструкция", "своими руками" | how-to | "как сделать сайт" |
| "топ", "лучшие", "рейтинг", "список" | listicle | "топ 10 CRM систем" |
| "обзор", "отзывы", "опыт использования" | review | "обзор iPhone 16" |
| "vs", "или", "сравнение", "что лучше" | comparison | "React или Vue что лучше" |
| "что такое", "гайд", "руководство", "полный" | pillar | "что такое SEO полный гайд" |

**English keyword pattern detection (for --lang en):**

| Keyword Pattern | Template | Example |
|----------------|----------|---------|
| "how to", "step by step", "tutorial", "guide" | how-to | "how to make a website" |
| "top", "best", "ranking", "list of" | listicle | "top 10 CRM systems" |
| "review", "hands-on", "experience with" | review | "iPhone 16 review" |
| "vs", "or", "compared to", "which is better" | comparison | "React or Vue which is better" |
| "what is", "complete guide", "ultimate guide", "everything about" | pillar | "what is SEO complete guide" |

If no pattern matches, default to `pillar` (safest general-purpose template).

## Step-by-Step Execution

### Step 1: Load or Generate Brief

**If `--brief` is provided:**
1. Read the brief file.
2. Parse: title, meta description, H1, heading outline, word count targets, keywords, internal links.
3. Validate the brief has all required sections. If incomplete, warn the user and fill gaps.

**If no brief:**
1. Generate a brief by running the yandex-seo-brief workflow for the keyword.
2. Wait for the brief to complete.
3. Load the generated brief from `seo-briefs/<keyword-slug>.md`.

### Step 2: Research Phase

Spawn the `yseo-researcher` agent (or perform research inline) with this task:

**Research brief:**
- Topic: `<keyword>`
- Find: 5-10 factual data points with source URLs
- Find: 2-3 expert quotes or authoritative statements
- Find: Recent statistics (2024-2026)
- Find: Real-world examples or case studies
- **For `--lang ru`:** Prefer Russian-language sources (.ru, .рф domains). Secondary: English sources for technical topics.
- **For `--lang en`:** Prefer English-language sources (.com, .org, .io, country TLDs). Secondary: any authoritative source.
- **NEVER fabricate any data.** If you can't find a specific statistic, note "data not found" and move on.

**Research execution:**

**For --lang ru (default):**
1. Search Yandex for: `<keyword> статистика`, `<keyword> исследование`, `<keyword> эксперт мнение`.
   ```bash
   python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword> статистика" --region ru --limit 5
   ```
2. Fetch top 3 results for each search.
3. Extract relevant facts, quotes, and data points.
4. Save research to a temporary file: `/tmp/yseo-research-<keyword-slug>.md`.

**For --lang en:**
1. Search Yandex for: `<keyword> statistics`, `<keyword> research`, `<keyword> expert opinion`.
   ```bash
   python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword> statistics" --region en --limit 5
   ```
2. Fetch top 3 results for each search.
3. Extract relevant facts, quotes, and data points.
4. Save research to a temporary file: `/tmp/yseo-research-<keyword-slug>.md`.

**Research output format (Russian, for --lang ru):**
```markdown
## Исследование: <keyword>

### Факты и статистика
1. [Факт] -- Источник: [URL]
2. [Факт] -- Источник: [URL]
...

### Экспертные мнения
1. "[Цитата]" -- [Имя эксперта], [должность] -- Источник: [URL]
...

### Примеры и кейсы
1. [Описание кейса] -- Источник: [URL]
...

### Актуальные тренды
1. [Тренд] -- [контекст]
...
```

**Research output format (English, for --lang en):**
```markdown
## Research: <keyword>

### Facts and Statistics
1. [Fact] -- Source: [URL]
2. [Fact] -- Source: [URL]
...

### Expert Opinions
1. "[Quote]" -- [Expert name], [title] -- Source: [URL]
...

### Examples and Case Studies
1. [Case description] -- Source: [URL]
...

### Current Trends
1. [Trend] -- [context]
...
```

### Step 3: Select and Apply Template

Based on `--template` (or auto-detected), apply the corresponding structure. **Use Russian templates for `--lang ru`, English templates for `--lang en`.** Each template is in its own language; do NOT translate mid-article.

## Russian Templates (for --lang ru, default)

**how-to template:**
```
# H1: Как [действие]: пошаговая инструкция [год]
Введение: зачем это нужно, что получите в итоге
## Что вам понадобится (подготовка)
## Шаг 1: [действие]
## Шаг 2: [действие]
...
## Шаг N: [действие]
## Частые ошибки и как их избежать
## FAQ
## Заключение
```

**listicle template:**
```
# H1: ТОП-N [объектов]: рейтинг [год]
Введение: критерии отбора, для кого этот рейтинг
## 1. [Название] -- [краткое описание]
### Плюсы / Минусы / Цена
## 2. [Название]
...
## Сравнительная таблица
## Как выбрать [объект]: критерии
## FAQ
## Заключение
```

**pillar template:**
```
# H1: [Тема]: полное руководство [год]
Введение: определение, значимость, для кого гайд
## Что такое [тема]
## Зачем нужен/нужна [тема]
## [Основная тема 1]
### [Подтема 1.1]
### [Подтема 1.2]
## [Основная тема 2]
### [Подтема 2.1]
...
## Пошаговый план действий
## Частые ошибки
## FAQ
## Заключение
```

**review template:**
```
# H1: [Продукт] -- обзор [год]: плюсы, минусы, стоит ли
Введение: что за продукт, почему делаем обзор
## Основные характеристики
## Опыт использования
### [Аспект 1]
### [Аспект 2]
## Плюсы
## Минусы
## Для кого подходит / не подходит
## Сравнение с аналогами
## Цена и где купить
## FAQ
## Заключение: стоит ли покупать
```

**comparison template:**
```
# H1: [A] vs [B]: что лучше в [год]
Введение: зачем сравниваем, критерии
## Краткое сравнение (таблица)
## [Критерий 1]
### [A]: ...
### [B]: ...
## [Критерий 2]
...
## Для кого лучше [A]
## Для кого лучше [B]
## FAQ
## Заключение
```

## English Templates (for --lang en)

**how-to template (EN):**
```
# H1: How to [action]: Step-by-Step Guide [year]
Introduction: why this matters, what you'll get
## What You'll Need
## Step 1: [action]
## Step 2: [action]
...
## Step N: [action]
## Common Mistakes to Avoid
## FAQ
## Conclusion
```

**listicle template (EN):**
```
# H1: Top N [objects]: Best of [year]
Introduction: selection criteria, who this is for
## 1. [Name] -- [brief description]
### Pros / Cons / Price
## 2. [Name]
...
## Comparison Table
## How to Choose [object]: Buyer's Guide
## FAQ
## Conclusion
```

**pillar template (EN):**
```
# H1: [Topic]: The Complete Guide [year]
Introduction: definition, importance, target audience
## What is [topic]
## Why [topic] Matters
## [Main Topic 1]
### [Subtopic 1.1]
### [Subtopic 1.2]
## [Main Topic 2]
...
## Step-by-Step Action Plan
## Common Mistakes
## FAQ
## Conclusion
```

**review template (EN):**
```
# H1: [Product] Review [year]: Pros, Cons, Is It Worth It?
Introduction: what this product is, why we reviewed it
## Key Features
## Hands-On Experience
### [Aspect 1]
### [Aspect 2]
## Pros
## Cons
## Who Should Buy / Skip
## Compared to Alternatives
## Pricing and Where to Buy
## FAQ
## Verdict: Should You Buy?
```

**comparison template (EN):**
```
# H1: [A] vs [B]: Which is Better in [year]
Introduction: why compare, criteria
## Quick Comparison (Table)
## [Criterion 1]
### [A]: ...
### [B]: ...
## [Criterion 2]
...
## When to Choose [A]
## When to Choose [B]
## FAQ
## Conclusion
```

### Step 4: Write the Article

Spawn the `yseo-writer` agent (or write inline) with these instructions:

**Writing rules (HARD CONSTRAINTS):**

1. **Language:** Write entirely in the target language (`--lang`).
   - **For --lang ru:** Natural Russian. No machine-translation artifacts. No канцелярит ("в рамках", "в целях", "на данный момент", "данный").
   - **For --lang en:** Natural English. No translation artifacts. Avoid filler phrases ("at the present time", "as of today", "in this article we will discuss", "it should be noted that"). Use contractions sparingly only when tone is casual.
2. **First 100 words:** Must contain the primary keyword naturally.
3. **Each H2 section:** Starts with a direct answer to the implied question in the first 1-2 sentences. Then elaboration.
4. **Paragraph length:** Maximum 150 words. Average 50-80 words. Mix short (1-2 sentences) with longer paragraphs.
5. **Sentence variety:** Mix sentence lengths: short (5-10 words) for emphasis, medium (10-18 words) for explanation, long (18-25 words) for nuance. Never exceed 30 words in one sentence.
6. **Active voice:** Use active voice in 80%+ of sentences.
   - **For --lang ru:** Avoid passive constructions like "было сделано", "рассматривается", "является".
   - **For --lang en:** Avoid passive constructions like "was made", "is being considered", "has been done". Prefer "X does Y" over "Y is done by X".
7. **Keyword density:**
   - Primary keyword: 2-3% (count occurrences, divide by total words, multiply by 100)
   - Secondary keywords: 1-1.5% each
   - LSI keywords: natural use, no specific density target
8. **Lists and tables:** At least 1 list (bulleted or numbered) or table per 500 words.
9. **Heading hierarchy:** Never skip levels. H1 > H2 > H3. No H4 unless pillar template.
10. **FAQ section:** Minimum 5 questions. Format as real user queries, not formal questions.
11. **No fabrication:** Only use facts from the research phase. If research didn't find data for a claim, omit the claim.
12. **Transitions:** Every section ends with a smooth transition to the next. No abrupt topic jumps.
13. **Engagement:**
    - Introduction: hook in the first sentence (question, surprising fact, or relatable problem)
    - Body: concrete examples, not abstract theory
    - Conclusion: summary + clear call-to-action
14. **Internal links:** Insert links from the brief's internal linking table at contextually appropriate points.

**Writing process:**
1. Read the brief outline section by section.
2. Read the research file for relevant facts and quotes.
3. Write the introduction (hook + keyword + article overview).
4. Write each H2 section following the brief's structure and word count targets.
5. Incorporate research data (facts, quotes, examples) with source attribution.
6. Write the FAQ section with keyword-rich questions and concise answers.
7. Write the conclusion with a summary and call-to-action.
8. Add meta information at the top of the file:
   ```markdown
   ---
   title: "<SEO title from brief>"
   description: "<Meta description from brief>"
   keyword: "<primary keyword>"
   date: "YYYY-MM-DD"
   template: "<template type>"
   word_count: N
   ---
   ```

### Step 5: SEO Validation

Spawn the `yseo-checker` agent (or check inline):

```bash
python3 ~/.yandex-seo/scripts/content_score.py "<article-file>" --keyword "<keyword>" --lang <lang>
```

The script applies language-specific scoring rules (different filler-word lists, different keyword-stemming logic, different "канцелярит" vs "filler-phrase" detection).

If the script is unavailable, perform manual checks:

| Check | Rule | Weight |
|-------|------|--------|
| Title has keyword | Exact or partial match in title | 10 |
| Title length | 30-60 characters | 5 |
| Meta description has keyword | Exact or partial match | 8 |
| Meta description length | 120-160 characters | 5 |
| H1 has keyword | Exact or partial match, unique from title | 10 |
| H1 count | Exactly 1 | 5 |
| Heading hierarchy | No skipped levels | 5 |
| Keyword in first 100 words | Present | 8 |
| Keyword density | 2-3% (not over 4%) | 10 |
| Word count | Within brief target (+/-10%) | 8 |
| Paragraph max length | All under 150 words | 5 |
| Lists/tables per 500 words | At least 1 | 5 |
| Image alt texts | All images have alt with keyword or LSI | 5 |
| Internal links | At least 2 | 5 |
| FAQ section | Present, 5+ questions | 6 |

**Scoring:** Sum weighted scores. Maximum = 100. Pass threshold = 80.

### Step 6: Quality Review

Spawn the `yseo-reviewer` agent (or review inline):

**Quality checks:**

1. **Factual accuracy:** Cross-check any statistical claims against the research file. Flag unverified claims.
2. **Grammar and style (language-specific):**

   **For --lang ru:**
   - No anglicisms where Russian equivalents exist (unless the English term is standard in the field)
   - Proper punctuation (em-dash, not hyphen for parenthetical; proper quotation marks « »)
   - No тавтология (word repetition in adjacent sentences, except keywords)
   - No канцелярит ("в рамках", "в целях", "на данный момент")

   **For --lang en:**
   - Avoid unnecessary jargon; explain technical terms on first use
   - Proper punctuation (em-dash "—" for parenthetical, not hyphen; curly quotes " " when possible)
   - No tautology (word repetition in adjacent sentences, except keywords)
   - No filler phrases ("at the present time", "as of today", "needless to say", "it goes without saying")
   - Avoid weasel words ("some say", "many believe") without attribution

3. **AI-detection resistance:**
   - Sentence length variance: standard deviation > 5 words (not all sentences same length)
   - No formulaic transitions:
     - **RU:** "Кроме того", "Более того", "Таким образом" -- max 2 uses each
     - **EN:** "Furthermore", "Moreover", "In addition", "Thus" -- max 2 uses each
   - Presence of specific examples, not just general statements
   - Personal/expert voice, not neutral Wikipedia style
4. **Readability:**
   - **For --lang ru:** Flesch-Kincaid adapted for Russian: target grade 8-12.
   - **For --lang en:** Flesch Reading Ease: target 50-70 (standard for general audience). Flesch-Kincaid grade level: 8-12.
   - No jargon without explanation
   - Clear logical flow between paragraphs
5. **Engagement:**
   - First sentence is a hook (question, stat, or problem statement)
   - Subheadings are informative:
     - **RU:** not generic like "Подробнее" or "Далее"
     - **EN:** not generic like "More info", "Read more", "Continued"
   - Conclusion has a specific takeaway:
     - **RU:** not just "мы рассмотрели..."
     - **EN:** not just "in this article, we discussed..."

**Scoring:** 0-100 quality score with breakdown by category.

### Step 7: Revision Cycle (if needed)

If SEO score < 80 OR quality score < 80:

1. Collect all issues from checker and reviewer.
2. Fix each issue in the article:
   - SEO issues: adjust keyword placement, fix heading hierarchy, add missing elements.
   - Quality issues: rewrite flagged sentences, add missing examples, fix grammar.
3. Re-run checker and reviewer.
4. Maximum 2 revision cycles. If still below 80 after 2 cycles, save with a warning note.

### Step 8: Save Final Article

1. Create output directory:
   ```bash
   mkdir -p seo-content
   ```

2. Save the article to `seo-content/<keyword-slug>.md`.

3. Print summary:
   ```
   Article saved: seo-content/<keyword-slug>.md
   Word count: N
   SEO score: N/100
   Quality score: N/100
   Template: <type>
   Revision cycles: N
   ```

## Quality Gates (HARD RULES -- never violate)

1. **No fabricated statistics.** Every number must come from the research phase with a traceable source.
2. **Paragraphs never exceed 150 words.** Split any paragraph that goes over.
3. **Heading hierarchy never skips levels.** H2 > H3 > H4, never H2 > H4.
4. **Primary keyword appears in the first 100 words.** Non-negotiable.
5. **At least 1 list or table per 500 words.** Readers need visual breaks.
6. **No keyword stuffing.** If density exceeds 4%, remove some instances.
7. **FAQ section has at least 5 questions.** These are high-value for Yandex featured snippets.
8. **Article meets the brief's word count target** within 10% tolerance.

## Error Handling

- **No brief available and brief generation fails:** Cannot write without a brief. Stop and inform user.
- **Research yields no results:** Write the article based on your general knowledge, but add a disclaimer that factual claims should be verified. Do NOT fabricate "research results."
- **Content score script fails:** Fall back to manual SEO checks listed in Step 5.
- **Article quality below 60 after 2 revisions:** Save with a prominent warning header. Suggest the user manually review and edit.
