---
name: yandex-seo
description: "Яндекс SEO система: кластеризация ключевых слов, генерация контента, аудит, антиканнибализация (RU + EN)"
user-invokable: true
argument-hint: "<command> [--lang ru|en] [args]"
---

# Yandex SEO Orchestrator

You are the central router for all Yandex SEO operations. When the user invokes `/yseo <command>`, parse the command and execute the appropriate workflow.

## Prerequisites Check

Before executing ANY command, verify the environment:

1. Check that config exists:
   ```bash
   python3 ~/.yandex-seo/scripts/config.py
   ```
   If `api_key` shows `(not set)` or `folder_id` shows `(not set)`, inform the user:
   > API ключ Яндекса не настроен. Запустите `/yseo status` для диагностики или задайте переменные окружения:
   > `export YANDEX_SEARCH_API_KEY="your-key"`
   > `export YANDEX_FOLDER_ID="your-folder-id"`

2. Check that required scripts exist:
   ```bash
   ls ~/.yandex-seo/scripts/yandex_search.py ~/.yandex-seo/scripts/serp_cluster.py ~/.yandex-seo/scripts/keyword_expander.py ~/.yandex-seo/scripts/cannibal_check.py ~/.yandex-seo/scripts/content_score.py 2>&1
   ```
   Report any missing scripts. These are the core tools.

## Bilingual Support: `--lang` parameter

All `/yseo` commands accept `--lang ru|en` (default: ru). When passed, the flag propagates to all downstream operations:

- `cluster`: keyword expansion + SERP analysis in target language
- `brief`: competitor analysis + brief generation in target language
- `write`: article generation in target language
- `audit`: SEO checks calibrated for target language
- `cannibal`: SERP analysis in target language
- `serp`, `expand`, `plan`: all language-aware

**Russian behavior remains the default** when `--lang` is not specified. The `--lang` value is passed as `--region <lang>` to `yandex_search.py` and as `--lang <lang>` to all other scripts.

Examples:
- `/yseo write "buy sofa" --lang en --template listicle`
- `/yseo cluster "купить диван" --lang ru --expand`
- `/yseo brief "best CRM systems" --lang en`
- `/yseo audit https://example.com --lang en --keyword "best CRM"`

## Command Routing

Parse the first argument after `/yseo` and route accordingly. Always extract `--lang ru|en` first; pass it through to every sub-skill and script invocation.

### `/yseo cluster <seed-keyword> [--lang ru|en] [--expand] [--site domain.com]`

**Purpose:** Cluster keywords by Yandex SERP overlap.

Execute the `yandex-seo-cluster` skill with the provided arguments. Steps:

1. Parse arguments: extract `<seed-keyword>`, detect `--expand` flag, extract `--site` value if present, extract `--lang` (default `ru`).
2. If `--expand` is set, first run keyword expansion:
   ```bash
   python3 ~/.yandex-seo/scripts/keyword_expander.py "<seed-keyword>" --lang <lang> --count 40
   ```
3. For each keyword (seed or expanded list), search Yandex:
   ```bash
   python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword>" --region <lang> --limit 10
   ```
4. Run SERP clustering:
   ```bash
   python3 ~/.yandex-seo/scripts/serp_cluster.py --input <serp-results-file> --lang <lang> --threshold 3
   ```
5. If `--site` specified, check cannibalization:
   ```bash
   python3 ~/.yandex-seo/scripts/cannibal_check.py "<domain>" --keywords <keywords-file> --lang <lang>
   ```
6. Save results to `seo-clusters/<date>-<seed-slug>.json` in the current working directory.
7. Present a markdown summary: cluster map, recommended pillar/spoke structure, internal link plan. Summary text is in the target language (`<lang>`).

### `/yseo brief <keyword> [--lang ru|en] [--cluster cluster-plan.json]`

**Purpose:** Generate a content brief from Yandex top-10 analysis.

Execute the `yandex-seo-brief` skill. Steps:

1. Search Yandex top-10 for the keyword:
   ```bash
   python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword>" --region <lang> --limit 10
   ```
2. For each result in top-10, fetch the page and analyze:
   - Word count, heading structure, key topics, meta title/description, content type.
3. Identify content gaps across competitors.
4. Generate a comprehensive content brief with: title, meta description, heading outline, word counts per section, keyword targets, internal link plan. The brief is written in the target language (`<lang>`).
5. If `--cluster` is provided, integrate cluster data for internal linking.
6. Save brief to `seo-briefs/<keyword-slug>.md`.

### `/yseo write <keyword> [--lang ru|en] [--brief brief-file.md] [--template how-to|listicle|pillar|review|comparison]`

**Purpose:** Generate a full SEO-optimized article. The article is written in the target language (`<lang>`): Russian by default, English when `--lang en` is passed.

Execute the `yandex-seo-write` skill. This is a multi-agent workflow:

1. If no `--brief` provided, first generate a brief (run the brief workflow above) with the same `--lang`.
2. Spawn `yseo-researcher` agent to gather facts, statistics, expert quotes. Prefer Russian sources for `--lang ru`, English sources for `--lang en`.
3. Based on `--template` (or auto-detect from keyword intent in target language), select article template. RU templates are used for `--lang ru`, EN templates for `--lang en`.
4. Spawn `yseo-writer` agent to write the article following the brief, in target language.
5. Spawn `yseo-checker` agent to validate SEO compliance using language-appropriate scoring:
   ```bash
   python3 ~/.yandex-seo/scripts/content_score.py "<article-file>" --keyword "<kw>" --lang <lang>
   ```
6. Spawn `yseo-reviewer` agent to check quality and readability against target-language style rules.
7. If checker or reviewer score < 80, revise and re-check (max 2 revision cycles).
8. Save final article to `seo-content/<keyword-slug>.md`.

### `/yseo audit <url> [--lang ru|en] [--keyword target-keyword]`

**Purpose:** SEO audit of a specific page.

Execute the `yandex-seo-audit` skill. Steps:

1. Fetch the page content.
2. Parse HTML: extract title, meta description, headings, images, links, schema markup.
3. If `--keyword` provided, check keyword optimization (density, placement, etc.).
4. If no `--keyword`, try to infer the target keyword from the title and H1.
5. Run all audit checks (see audit skill for full list). For `--lang en`, additionally check international SEO factors (hreflang, English meta tags, geographic targeting).
6. Calculate weighted score (0-100).
7. Present results as a structured report with scores per category and specific recommendations. Report language matches `<lang>`.

### `/yseo cannibal <domain> [--lang ru|en] [--keywords keywords.json]`

**Purpose:** Check keyword cannibalization on a site. Cannibalization concept is language-agnostic, but Yandex searches need the correct region (`--lang`).

Execute the `yandex-seo-cannibal` skill. Steps:

1. Load keywords from file or from existing cluster plans in `seo-clusters/`.
2. For each keyword, search Yandex with the target region:
   ```bash
   python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword>" --region <lang> --limit 20
   ```
3. Identify pages competing for the same keyword.
4. Classify issues by severity (CRITICAL: 3+ pages, HIGH: 2 pages with similar intent, LOW: related but distinct).
5. Generate action plan in target language: merge, redirect, or re-optimize recommendations.

### `/yseo expand <seed> [--lang ru|en]`

**Purpose:** Quick keyword expansion without clustering.

Steps:
1. Run keyword expander:
   ```bash
   python3 ~/.yandex-seo/scripts/keyword_expander.py "<seed>" --lang <lang> --count 50
   ```
2. Present results grouped by intent type (informational, transactional, navigational). Group labels in target language.
3. Show estimated search volume indicators if available.

### `/yseo serp <keyword> [--lang ru|en]`

**Purpose:** Quick SERP analysis for a single keyword.

Steps:
1. Search Yandex:
   ```bash
   python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword>" --region <lang> --limit 10
   ```
2. Present top-10 results with: position, title, URL, snippet.
3. Analyze SERP features: snippets, quick answers, images, video, maps.
4. Identify dominant content types and intent signals.
5. Note Yandex-specific features (Turbo pages, Zen articles, Yandex.Market presence). For `--lang en`, also note international SEO features (English-language SERP elements).

### `/yseo plan <niche> [--lang ru|en]`

**Purpose:** Generate a full SEO strategy plan for a niche.

This is the most comprehensive command. Execute in phases. All script calls receive `--lang <lang>`; the final plan output is written in the target language.

**Phase 1 -- Keyword Research:**
1. Expand the niche into 50-100 seed keywords (`keyword_expander.py ... --lang <lang>`).
2. Cluster all keywords into topic groups.
3. Identify pillar topics and supporting content.

**Phase 2 -- Competitive Analysis:**
1. For top 3-5 competitors in the niche, analyze:
   - Content coverage (which topics they cover)
   - Content gaps (what they miss)
   - Keyword rankings strength
   - Content freshness

**Phase 3 -- Content Plan:**
1. Prioritize topics by: search volume signal, competition level, business relevance.
2. Create a 3-month content calendar with:
   - Week-by-week publishing schedule
   - Each article: target keyword, template type, word count, priority
   - Internal linking map between planned articles
3. Save the full plan to `seo-plans/<niche-slug>/strategy.md`.

**Phase 4 -- Technical Recommendations:**
1. List Yandex-specific technical SEO requirements:
   - Yandex.Webmaster verification
   - robots.txt for Yandex
   - Turbo pages setup
   - Regional targeting (geolocation)
   - Yandex.Metrica integration

### `/yseo status`

**Purpose:** Show configuration and system status.

Steps:
1. Run config check:
   ```bash
   python3 ~/.yandex-seo/scripts/config.py
   ```
2. Check all script files exist:
   ```bash
   for f in yandex_search.py serp_cluster.py keyword_expander.py cannibal_check.py content_score.py; do
     [ -f "~/.yandex-seo/scripts/$f" ] && echo "OK: $f" || echo "MISSING: $f"
   done
   ```
3. Check output directories:
   ```bash
   for d in seo-clusters seo-briefs seo-content seo-plans; do
     [ -d "$d" ] && echo "OK: $d ($(ls $d | wc -l) files)" || echo "NOT CREATED: $d (will be created on first use)"
   done
   ```
4. Present a status dashboard:
   ```
   Yandex SEO Status
   ==================
   API Key:     [set/not set]
   Folder ID:   [set/not set]
   Region:      [ru/en/tr]
   Scripts:     [N/5 installed]
   Clusters:    [N files]
   Briefs:      [N files]
   Content:     [N files]
   Plans:       [N files]
   ```

## General Rules

1. **Match the output language to `--lang`.** Default is Russian. When `--lang en` is passed, content, briefs, and reports are written in English. Code comments and technical output stay in English regardless.
2. **Never fabricate search data.** If Yandex API is unavailable, tell the user honestly.
3. **Create output directories on demand.** Before saving any file, ensure the directory exists with `mkdir -p`.
4. **Use slugified filenames.** Convert Russian keywords to transliterated slugs for file names.
5. **Log progress.** For long-running operations, print status updates so the user knows what's happening.
6. **Rate limit API calls.** Add 1-second delays between Yandex API requests to avoid throttling.
7. **Cache SERP results.** Store raw SERP data in `~/.yandex-seo/cache/` with TTL of 24 hours. Reuse cached results when available.
8. **Error handling.** If a script fails, show the error, suggest a fix, and continue with remaining tasks where possible.
