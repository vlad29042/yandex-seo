---
name: yandex-seo
description: "Яндекс SEO система: кластеризация ключевых слов, генерация контента, аудит, антиканнибализация"
user-invokable: true
argument-hint: "<command> [args]"
---

# Yandex SEO Orchestrator

You are the central router for all Yandex SEO operations. When the user invokes `/yseo <command>`, parse the command and execute the appropriate workflow.

## Prerequisites Check

Before executing ANY command, verify the environment:

1. Check that config exists:
   ```bash
   python3 /root/yandex-seo/scripts/config.py
   ```
   If `api_key` shows `(not set)` or `folder_id` shows `(not set)`, inform the user:
   > API ключ Яндекса не настроен. Запустите `/yseo status` для диагностики или задайте переменные окружения:
   > `export YANDEX_SEARCH_API_KEY="your-key"`
   > `export YANDEX_FOLDER_ID="your-folder-id"`

2. Check that required scripts exist:
   ```bash
   ls /root/yandex-seo/scripts/yandex_search.py /root/yandex-seo/scripts/serp_cluster.py /root/yandex-seo/scripts/keyword_expander.py /root/yandex-seo/scripts/cannibal_check.py /root/yandex-seo/scripts/content_score.py 2>&1
   ```
   Report any missing scripts. These are the core tools.

## Command Routing

Parse the first argument after `/yseo` and route accordingly:

### `/yseo cluster <seed-keyword> [--expand] [--site domain.com]`

**Purpose:** Cluster keywords by Yandex SERP overlap.

Execute the `yandex-seo-cluster` skill with the provided arguments. Steps:

1. Parse arguments: extract `<seed-keyword>`, detect `--expand` flag, extract `--site` value if present.
2. If `--expand` is set, first run keyword expansion:
   ```bash
   python3 /root/yandex-seo/scripts/keyword_expander.py "<seed-keyword>" --count 40
   ```
3. For each keyword (seed or expanded list), search Yandex:
   ```bash
   python3 /root/yandex-seo/scripts/yandex_search.py web "<keyword>" --region ru --limit 10
   ```
4. Run SERP clustering:
   ```bash
   python3 /root/yandex-seo/scripts/serp_cluster.py --input <serp-results-file> --threshold 3
   ```
5. If `--site` specified, check cannibalization:
   ```bash
   python3 /root/yandex-seo/scripts/cannibal_check.py "<domain>" --keywords <keywords-file>
   ```
6. Save results to `seo-clusters/<date>-<seed-slug>.json` in the current working directory.
7. Present a markdown summary: cluster map, recommended pillar/spoke structure, internal link plan.

### `/yseo brief <keyword> [--cluster cluster-plan.json]`

**Purpose:** Generate a content brief from Yandex top-10 analysis.

Execute the `yandex-seo-brief` skill. Steps:

1. Search Yandex top-10 for the keyword:
   ```bash
   python3 /root/yandex-seo/scripts/yandex_search.py web "<keyword>" --region ru --limit 10
   ```
2. For each result in top-10, fetch the page and analyze:
   - Word count, heading structure, key topics, meta title/description, content type.
3. Identify content gaps across competitors.
4. Generate a comprehensive content brief with: title, meta description, heading outline, word counts per section, keyword targets, internal link plan.
5. If `--cluster` is provided, integrate cluster data for internal linking.
6. Save brief to `seo-briefs/<keyword-slug>.md`.

### `/yseo write <keyword> [--brief brief-file.md] [--template how-to|listicle|pillar|review|comparison]`

**Purpose:** Generate a full SEO-optimized article in Russian.

Execute the `yandex-seo-write` skill. This is a multi-agent workflow:

1. If no `--brief` provided, first generate a brief (run the brief workflow above).
2. Spawn `yseo-researcher` agent to gather facts, statistics, expert quotes.
3. Based on `--template` (or auto-detect from keyword intent), select article template.
4. Spawn `yseo-writer` agent to write the article following the brief.
5. Spawn `yseo-checker` agent to validate SEO compliance.
6. Spawn `yseo-reviewer` agent to check quality and readability.
7. If checker or reviewer score < 80, revise and re-check (max 2 revision cycles).
8. Save final article to `seo-content/<keyword-slug>.md`.

### `/yseo audit <url> [--keyword target-keyword]`

**Purpose:** SEO audit of a specific page.

Execute the `yandex-seo-audit` skill. Steps:

1. Fetch the page content.
2. Parse HTML: extract title, meta description, headings, images, links, schema markup.
3. If `--keyword` provided, check keyword optimization (density, placement, etc.).
4. If no `--keyword`, try to infer the target keyword from the title and H1.
5. Run all audit checks (see audit skill for full list).
6. Calculate weighted score (0-100).
7. Present results as a structured report with scores per category and specific recommendations.

### `/yseo cannibal <domain> [--keywords keywords.json]`

**Purpose:** Check keyword cannibalization on a site.

Execute the `yandex-seo-cannibal` skill. Steps:

1. Load keywords from file or from existing cluster plans in `seo-clusters/`.
2. For each keyword, search Yandex with `site:<domain>` filter.
3. Identify pages competing for the same keyword.
4. Classify issues by severity (CRITICAL: 3+ pages, HIGH: 2 pages with similar intent, LOW: related but distinct).
5. Generate action plan: merge, redirect, or re-optimize recommendations.

### `/yseo expand <seed>`

**Purpose:** Quick keyword expansion without clustering.

Steps:
1. Run keyword expander:
   ```bash
   python3 /root/yandex-seo/scripts/keyword_expander.py "<seed>" --count 50
   ```
2. Present results grouped by intent type (informational, transactional, navigational).
3. Show estimated search volume indicators if available.

### `/yseo serp <keyword>`

**Purpose:** Quick SERP analysis for a single keyword.

Steps:
1. Search Yandex:
   ```bash
   python3 /root/yandex-seo/scripts/yandex_search.py web "<keyword>" --region ru --limit 10
   ```
2. Present top-10 results with: position, title, URL, snippet.
3. Analyze SERP features: snippets, quick answers, images, video, maps.
4. Identify dominant content types and intent signals.
5. Note Yandex-specific features (Turbo pages, Zen articles, Yandex.Market presence).

### `/yseo plan <niche>`

**Purpose:** Generate a full SEO strategy plan for a niche.

This is the most comprehensive command. Execute in phases:

**Phase 1 -- Keyword Research:**
1. Expand the niche into 50-100 seed keywords.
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
   python3 /root/yandex-seo/scripts/config.py
   ```
2. Check all script files exist:
   ```bash
   for f in yandex_search.py serp_cluster.py keyword_expander.py cannibal_check.py content_score.py; do
     [ -f "/root/yandex-seo/scripts/$f" ] && echo "OK: $f" || echo "MISSING: $f"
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

1. **Always work in Russian** when generating content, briefs, and reports for the user. Code comments and technical output stay in English.
2. **Never fabricate search data.** If Yandex API is unavailable, tell the user honestly.
3. **Create output directories on demand.** Before saving any file, ensure the directory exists with `mkdir -p`.
4. **Use slugified filenames.** Convert Russian keywords to transliterated slugs for file names.
5. **Log progress.** For long-running operations, print status updates so the user knows what's happening.
6. **Rate limit API calls.** Add 1-second delays between Yandex API requests to avoid throttling.
7. **Cache SERP results.** Store raw SERP data in `~/.yandex-seo/cache/` with TTL of 24 hours. Reuse cached results when available.
8. **Error handling.** If a script fails, show the error, suggest a fix, and continue with remaining tasks where possible.
