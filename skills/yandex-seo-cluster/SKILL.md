---
name: yandex-seo-cluster
description: "Кластеризация ключевых слов по SERP-пересечению Яндекса (RU + EN)"
user-invokable: true
argument-hint: "<seed-keyword> [--lang ru|en] [--expand] [--site domain.com]"
---

# Yandex SEO Keyword Clustering

You perform keyword clustering based on Yandex SERP overlap. Two URLs sharing 3+ results in their top-10 means their keywords belong to the same cluster (can be served by one page).

## Input Parsing

Parse the command arguments:
- `<seed-keyword>` -- required. The starting keyword (in Russian or English).
- `--lang <ru|en>` -- optional. Language (default: ru). Determines:
  - Search region for Yandex (`--region <lang>` to `yandex_search.py`)
  - Keyword expansion language (modifiers, question forms)
  - Cluster summary report language
- `--expand` -- optional flag. If set, expand the seed into 30-50 related keywords before clustering.
- `--site <domain>` -- optional. If set, also run cannibalization check for this domain.
- `--threshold <N>` -- optional. SERP overlap threshold (default: 3). Lower = more aggressive clustering.
- `--limit <N>` -- optional. Number of SERP results to compare (default: 10).

## Step-by-Step Execution

### Step 1: Prepare Keywords

**If `--expand` is NOT set:**
- Use only the seed keyword as-is.
- If the user provided multiple comma-separated keywords, split them into a list.

**If `--expand` IS set:**
1. Run the keyword expander with the target language:
   ```bash
   python3 ~/.yandex-seo/scripts/keyword_expander.py "<seed-keyword>" --lang <lang> --count 40
   ```
2. The script outputs a JSON list of keyword objects: `[{"keyword": "...", "type": "..."}]`.
3. Parse the output. If the script fails or returns empty, fall back to manual expansion in the target language:

   **If --lang ru (default):**
   - Add common Russian modifiers: "купить", "цена", "отзывы", "лучший", "как", "что такое", "рейтинг", "сравнение", "топ", "бесплатно".
   - Add question forms: "как выбрать <keyword>", "что лучше <keyword>", "какой <keyword> выбрать".
   - Add long-tail: "<keyword> для начинающих", "<keyword> в 2026 году", "<keyword> пошаговая инструкция".

   **If --lang en:**
   - Add common English modifiers: "buy", "price", "reviews", "best", "how to", "what is", "ranking", "comparison", "top", "free".
   - Add question forms: "how to choose <keyword>", "best <keyword> for", "<keyword> vs", "which <keyword> is best".
   - Add long-tail: "<keyword> for beginners", "<keyword> in 2026", "<keyword> step by step guide".
4. Deduplicate the list. Remove exact duplicates and near-duplicates (differ only by word order).

### Step 2: Collect SERP Data

For each keyword in the list:

1. Check cache first:
   ```bash
   CACHE_FILE="$HOME/.yandex-seo/cache/serp_$(echo '<keyword>' | md5sum | cut -d' ' -f1).json"
   [ -f "$CACHE_FILE" ] && [ $(find "$CACHE_FILE" -mmin -1440 2>/dev/null | wc -l) -gt 0 ] && echo "CACHED" || echo "FETCH"
   ```

2. If not cached or expired, fetch from Yandex (region matches `--lang`):
   ```bash
   python3 ~/.yandex-seo/scripts/yandex_search.py web "<keyword>" --region <lang> --limit 10
   ```

3. Parse the SERP results. Extract for each result:
   - `url` -- the page URL (normalize: strip trailing slash, remove query params, lowercase domain)
   - `position` -- rank 1-10
   - `title` -- page title
   - `domain` -- extracted domain name

4. Add a 1-second delay between API calls to avoid rate limiting.

5. Print progress: `[N/total] Fetching SERP for: <keyword>`.

### Step 3: Build Clusters

Run the clustering algorithm (pass `--lang` so language-specific normalization rules apply):

```bash
python3 ~/.yandex-seo/scripts/serp_cluster.py --input <serp-data-file> --lang <lang> --threshold 3
```

If the script is unavailable, perform clustering manually using this algorithm:

1. **Build a URL-keyword matrix.** For each keyword, record its top-10 URLs as a set.
2. **Calculate pairwise overlap.** For every pair of keywords (A, B):
   - `overlap(A, B) = len(urls_A & urls_B)` (number of shared URLs in top-10)
3. **Cluster by threshold.** Keywords A and B belong to the same cluster if `overlap(A, B) >= threshold` (default 3).
4. **Transitive grouping.** If A clusters with B and B clusters with C, then A, B, C are all in one cluster.
5. **Name each cluster** by the keyword with the most overlap connections (the "hub" keyword). This becomes the cluster's primary keyword.
6. **Sort clusters** by size (largest first).

### Step 4: Identify Pillar/Spoke Structure

For each cluster:

1. **Pillar keyword** = the primary keyword (highest overlap connections). This is the main page topic.
2. **Spoke keywords** = all other keywords in the cluster. These can be:
   - Subtopics within the pillar page (H2/H3 sections)
   - Separate supporting articles linking to the pillar
3. **Decision rule:** If a spoke keyword's SERP is >70% different from the pillar, it should be a separate article. Otherwise, it's a section within the pillar.
4. **Cross-cluster links:** Identify clusters that share 1-2 URLs (not enough to merge, but enough to warrant interlinking).

### Step 5: Cannibalization Check (if --site is set)

```bash
python3 ~/.yandex-seo/scripts/cannibal_check.py "<domain>" --keywords <keywords-file> --lang <lang>
```

If the script is unavailable, check manually:
1. For each keyword, look at the SERP results.
2. Count how many times `<domain>` appears in the top-10 for each keyword.
3. If the same domain appears 2+ times for one keyword, that's cannibalization.
4. Severity:
   - **CRITICAL:** 3+ pages from the domain in top-10 for the same keyword.
   - **HIGH:** 2 pages from the domain, same search intent.
   - **MEDIUM:** 2 pages from the domain, slightly different intent.
   - **LOW:** Domain pages appear for different keywords in the same cluster (potential future issue).

### Step 6: Save Results

1. Create output directory:
   ```bash
   mkdir -p seo-clusters
   ```

2. Generate filename: `seo-clusters/YYYY-MM-DD-<seed-slug>.json`.

3. Save the JSON structure:
   ```json
   {
     "seed": "<seed-keyword>",
     "date": "YYYY-MM-DD",
     "total_keywords": 42,
     "total_clusters": 8,
     "threshold": 3,
     "clusters": [
       {
         "id": 1,
         "name": "Primary Keyword",
         "primary_keyword": "ключевое слово",
         "keywords": ["ключевое слово", "купить ключевое слово", ...],
         "pillar": "ключевое слово",
         "spokes_as_sections": ["купить ключевое слово"],
         "spokes_as_articles": ["ключевое слово отзывы"],
         "cross_links": [2, 5],
         "serp_overlap_avg": 5.2
       }
     ],
     "unclustered": ["keyword that didn't cluster with anything"],
     "cannibalization": null
   }
   ```

### Step 7: Present Summary

Output a human-readable markdown report in the target language.

**Russian summary (for --lang ru, default):**

```markdown
## Результаты кластеризации: <seed-keyword>

**Всего ключевых слов:** N
**Кластеров:** N
**Некластеризованных:** N

### Кластер 1: <Primary Keyword> (N ключей)
**Пиллар-страница:** <primary keyword>
**Разделы на странице:** keyword1, keyword2, keyword3
**Отдельные статьи:** keyword4, keyword5
**Связи с кластерами:** #2, #5

### Кластер 2: ...

### План внутренней перелинковки
- Кластер 1 (пиллар) <-> Кластер 2 (пиллар): через ключ "..."
- ...

### Рекомендации по приоритетам
1. **Начните с:** Кластер N -- самый большой, наибольший потенциал трафика
2. **Затем:** Кластер M -- высокий коммерческий интент
3. ...
```

If cannibalization was checked, append:

```markdown
### Каннибализация на <domain>
| Ключевое слово | Страницы | Серьезность | Рекомендация |
|---|---|---|---|
| keyword | url1, url2 | CRITICAL | Объединить в одну страницу |
```

**English summary (for --lang en):**

```markdown
## Clustering Results: <seed-keyword>

**Total Keywords:** N
**Clusters:** N
**Unclustered:** N

### Cluster 1: <Primary Keyword> (N keys)
**Pillar Page:** <primary keyword>
**On-page Sections:** keyword1, keyword2, keyword3
**Separate Articles:** keyword4, keyword5
**Cluster Links:** #2, #5

### Cluster 2: ...

### Internal Linking Plan
- Cluster 1 (pillar) <-> Cluster 2 (pillar): via key "..."
- ...

### Priority Recommendations
1. **Start with:** Cluster N -- largest, highest traffic potential
2. **Then:** Cluster M -- high commercial intent
3. ...
```

If cannibalization was checked, append:

```markdown
### Cannibalization on <domain>
| Keyword | Pages | Severity | Recommendation |
|---|---|---|---|
| keyword | url1, url2 | CRITICAL | Merge into one page |
```

## Error Handling

- **API key not set:** Stop immediately, tell user to configure via `/yseo status`.
- **API rate limit (429):** Wait 5 seconds, retry once. If still failing, save partial results and inform user.
- **Empty SERP results:** Skip the keyword, note it in the "unclustered" list with reason.
- **Script not found:** Fall back to the manual algorithm described in each step.
- **Less than 2 keywords:** Cannot cluster a single keyword. Suggest using `--expand` flag.

## Performance Notes

- For 50 keywords, expect ~50 API calls = ~1 minute with rate limiting.
- Cache is stored in `~/.yandex-seo/cache/` and lasts 24 hours.
- For large keyword sets (100+), suggest splitting into batches.
