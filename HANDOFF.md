# HANDOFF: Yandex SEO Plugin

> Документ для передачи проекта другому Claude'у/разработчику.
> Реальная картина: что работает, что упомянуто но не реализовано, что нужно достроить.
>
> **Текущее состояние:** core готов и протестирован (**271 passed, 8 skipped, 0 failed** из 279 тестов).
> **Не закрыто:** 4 интеграции с API Яндекса + 1 фича + 2 фикса инсталляции.
> **Важно:** все фиксы и фичи в этом документе — это **TODO для тебя**. Они ещё НЕ применены к коду.

---

## 1. Архитектура (что есть)

```
~/yandex-seo/                          ← исходники (git clone)
├── scripts/                           ← Python-скрипты, копируются в ~/.yandex-seo/scripts/
│   ├── config.py                      ✅ работает
│   ├── yandex_search.py               ✅ Yandex Search API v2 (web + AI Yazeka)
│   ├── serp_parser.py                 ✅ парсинг + сравнение SERP (overlap)
│   ├── serp_cluster.py                ✅ кластеризация по SERP-пересечению
│   ├── keyword_expander.py            ✅ расширение ключей (RU + EN морфология)
│   ├── cannibal_check.py              ✅ детекция каннибализации
│   └── content_score.py               ✅ оценка контента 0-100
├── skills/                            ← в ~/.claude/skills/ после install.sh
│   ├── yandex-seo/SKILL.md            ✅ оркестратор
│   ├── yandex-seo-cluster/SKILL.md    ✅
│   ├── yandex-seo-brief/SKILL.md      ✅
│   ├── yandex-seo-write/SKILL.md      ✅
│   ├── yandex-seo-audit/SKILL.md      ✅
│   └── yandex-seo-cannibal/SKILL.md   ✅
├── agents/                            ← в ~/.claude/agents/ после install.sh
│   ├── yseo-researcher.md             ✅
│   ├── yseo-writer.md                 ✅
│   ├── yseo-checker.md                ✅
│   └── yseo-reviewer.md               ✅
├── tests/                             ← НЕ копируются (только для разработки)
│   ├── test_yandex_search.py          70 тестов
│   ├── test_clustering.py             85 тестов
│   ├── test_content_score.py          59 тестов
│   └── e2e/
│       ├── test_full_pipeline.py      29 тестов
│       ├── test_user_scenarios.py     28 тестов (через subprocess CLI)
│       └── test_api_integration.py    8 тестов (skip без API ключа)
├── install.sh                         ⚠️ есть баг — см. секцию 4
├── README.md                          ✅
└── HANDOFF.md                         ← этот файл
```

**Билингвальность:** все скрипты и скиллы принимают `--lang ru|en` (default: ru). Русское поведение сохранено, английское добавлено с полным паритетом.

---

## 2. Команды: что заявлено vs что работает

| Команда | Dedicated SKILL.md | Реальная функциональность | Статус |
|---------|--------------------|-----------------------------|--------|
| `/yseo cluster` | ✅ есть | Полная: expand → SERP → overlap → clusters | ✅ работает |
| `/yseo brief` | ✅ есть | Полная: SERP top-10 → competitor analysis → бриф | ✅ работает |
| `/yseo write` | ✅ есть | Полная: research → write → check → review (4 агента) | ✅ работает |
| `/yseo audit` | ✅ есть | Полная: page fetch → 5 категорий → score 0-100 | ✅ работает |
| `/yseo cannibal` | ✅ есть | Полная: site SERP analysis → severity classification | ✅ работает |
| `/yseo expand` | ❌ нет | Оркестратор зовёт `keyword_expander.py` напрямую | ✅ работает |
| `/yseo serp` | ❌ нет | Оркестратор зовёт `yandex_search.py` напрямую | ✅ работает |
| `/yseo status` | ❌ нет | Оркестратор зовёт `config.py` | ✅ работает |
| **`/yseo plan`** | ❌ нет | **Только описание стратегии, без реальной генерации плана** | ⚠️ **не реализован полностью** |

---

## 3. Что НЕ реализовано (известные пропуски)

### 3.1 `/yseo plan` — частично

**Что обещано в оркестраторе** (`skills/yandex-seo/SKILL.md:170-202`):
- Phase 1: keyword research (expand 50-100 keywords)
- Phase 2: competitive analysis
- Phase 3: content plan на 3 месяца с calendar
- Phase 4: technical recommendations (включая Webmaster, Metrika, Turbo)

**Что реально:** оркестратор просто **описывает** что нужно сделать, но не имеет:
- Скрипта для генерации content calendar
- Логики приоритизации keywords по volume/competition
- Шаблона `strategy.md`
- Отдельного SKILL.md

**Что нужно сделать:**
```
1. Создать skills/yandex-seo-plan/SKILL.md
2. Создать scripts/strategy_planner.py (300-500 строк):
   - Принимает niche + cluster plan на вход
   - Генерирует content calendar (4-12 недель)
   - Приоритизация: volume signal × business_value / competition
   - Output: seo-plans/<niche-slug>/strategy.md
3. Добавить тесты в tests/test_strategy.py (15-20 тестов)
```

### 3.2 Schema.org generator — НЕТ ВОВСЕ

**Текущее состояние:**
- `yandex-seo-audit/SKILL.md:157` — проверяет НАЛИЧИЕ Schema на странице (через парсинг HTML)
- `yandex-seo-audit/SKILL.md:83` — детектит "JSON-LD or microdata"
- **Генератор не написан**

**Почему критично:** Яндекс активно использует разметку для расширенных сниппетов, FAQ, HowTo. Без неё статьи менее видимы.

**Что нужно сделать:**
```
1. Создать scripts/schema_generator.py (~400 строк):
   - Generate JSON-LD для типов:
     * Article (для блога)
     * Product (для товаров)
     * FAQPage (для FAQ секций)
     * HowTo (для пошаговых инструкций)
     * Review (для обзоров)
     * Organization (для главной)
     * LocalBusiness (для оффлайн-точек)
     * BreadcrumbList (для навигации)
   - CLI: python3 schema_generator.py article --title "..." --author "..." --date "..." --image "..."
   - Output: готовый <script type="application/ld+json">...</script>
2. Создать skills/yandex-seo-schema/SKILL.md
3. Интегрировать в yandex-seo-write (автоматически добавлять Article + FAQPage)
4. Тесты в tests/test_schema_generator.py

API ключи НЕ нужны — генерация локальная.
```

### 3.3 Яндекс.Вебмастер integration — НЕТ ВОВСЕ

**Текущее состояние:** упомянут только в audit как "проверить meta-тег верификации".

**Что есть в Yandex.Webmaster API** (`https://api.webmaster.yandex.net`):
- Поисковые запросы (клики, показы, CTR, позиции) — аналог GSC
- Индексация (внутренние, внешние страницы)
- Ошибки сайта
- Sitemap status
- robots.txt валидация
- Внешние ссылки

**Что нужно сделать:**
```
1. Создать scripts/yandex_webmaster.py (~500 строк):
   - OAuth flow для получения токена
   - Класс WebmasterClient с методами:
     * get_search_queries(host_id, date_from, date_to) → top keywords
     * get_indexing_stats(host_id)
     * get_errors(host_id)
     * get_external_links(host_id)
     * verify_site(host_id) → возвращает meta-тег
   - CLI: python3 yandex_webmaster.py queries --host example.ru --days 30
2. Создать skills/yandex-seo-webmaster/SKILL.md
3. Команды:
   /yseo webmaster queries <domain>    — топ запросы
   /yseo webmaster indexing <domain>   — статус индексации
   /yseo webmaster errors <domain>     — ошибки
4. Конфиг: добавить yandex_webmaster_oauth_token в config.json
5. Тесты с моками в tests/test_webmaster.py

Доступы от Валерия:
- OAuth token Яндекса (https://oauth.yandex.ru/authorize?response_type=token&client_id=...)
- Host ID каждого сайта (из Webmaster UI)
```

### 3.4 Яндекс.Метрика integration — НЕТ ВОВСЕ

**Текущее состояние:** упоминается как название колонки в таблицах. Никакой логики.

**Что есть в Metrika API** (`https://api-metrika.yandex.net/stat/v1/data`):
- Трафик по источникам
- Поведение (глубина, время, отказы)
- Конверсии и цели
- Геолокация пользователей
- Устройства
- Поисковые запросы (если связаны с Вебмастером)

**Что нужно сделать:**
```
1. Создать scripts/yandex_metrika.py (~500 строк):
   - OAuth flow (тот же что Вебмастер если scope подходит, иначе отдельный)
   - Класс MetrikaClient:
     * get_traffic_sources(counter_id, date_from, date_to)
     * get_top_landing_pages(counter_id, date_from, date_to)
     * get_user_behavior(counter_id, url) → bounce/time/depth
     * get_goals(counter_id)
     * get_search_phrases(counter_id) → если связан с Вебмастером
   - CLI: python3 yandex_metrika.py traffic --counter 12345678 --days 30
2. Создать skills/yandex-seo-metrika/SKILL.md
3. Команды:
   /yseo metrika traffic       — анализ источников трафика
   /yseo metrika pages         — топ landing pages
   /yseo metrika behavior <url> — поведение пользователей на странице
4. Конфиг: yandex_metrika_oauth_token + metrika_counter_ids в config.json
5. Тесты в tests/test_metrika.py

Доступы от Валерия:
- OAuth token с scope metrika:read
- Counter ID каждого сайта
```

### 3.5 Яндекс.Карты / Яндекс.Бизнес — НЕТ ВОВСЕ

**Зачем нужно:** Для оффлайн-бизнеса (мебельный магазин, кафе, салон) — критично для локального SEO.

**Что есть:**
- Yandex.Business API (для управления карточкой) — требует подключения, доступ через Yandex.Business
- Yandex.Maps Places API (для поиска организаций) — public, есть в Yandex Cloud
- Yandex Search Maps API — отдельный продукт

**Что нужно сделать:**
```
1. Создать scripts/yandex_local.py (~400 строк):
   - Класс LocalSEOClient:
     * find_business(query, region) → поиск своей карточки
     * get_reviews(business_id) → отзывы
     * get_competitors(category, region, radius) → конкуренты в радиусе
     * check_nap_consistency(name, address, phone) → проверка по разным источникам
2. Создать skills/yandex-seo-local/SKILL.md
3. Команды:
   /yseo local find <name>             — найти свою карточку
   /yseo local reviews <business_id>   — мониторинг отзывов
   /yseo local competitors <category> <city> — конкурентный анализ в районе
   /yseo local audit <business_id>     — полный аудит карточки
4. Конфиг: yandex_maps_api_key, yandex_business_token
5. Тесты в tests/test_local_seo.py

Доступы от Валерия:
- API ключ Yandex Maps (Geosuggest, Places) — бесплатно до 25k/сутки
- Yandex.Business доступ (если есть оффлайн-точки)
```

---

## 4. Проблемы инсталляции (нужны фиксы)

### 4.1 config.json в неправильном месте

**Текущее:** `~/.yandex-seo/config.json` + `~/.yandex-seo/scripts/`
**Ожидание Валерия:** `~/.claude/yandex-seo/config.json` (по стандарту Claude Code)

**Что нужно сделать:**
```bash
# В install.sh заменить:
CONFIG_DIR="${HOME}/.yandex-seo"
# На:
CONFIG_DIR="${HOME}/.claude/yandex-seo"

# Во всех skills/agents найти и заменить:
~/.yandex-seo/scripts/
# На:
~/.claude/yandex-seo/scripts/

# В scripts/config.py заменить default path:
default_config_dir = Path.home() / ".yandex-seo"
# На:
default_config_dir = Path.home() / ".claude" / "yandex-seo"

# Добавить миграцию старого config (если найден в старом месте):
old_path = Path.home() / ".yandex-seo" / "config.json"
new_path = Path.home() / ".claude" / "yandex-seo" / "config.json"
if old_path.exists() and not new_path.exists():
    new_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(old_path, new_path)
```

### 4.2 install.sh не запрашивает доступы

**Сообщение Валерия:** "У меня при установке не спросил доступы"

**Возможные причины:**
1. stdin не TTY (запуск через pipe или из IDE)
2. Скрипт нашёл уже существующий config.json и пропустил блок
3. `read -rp` без `< /dev/tty` не работает в некоторых средах

**Что нужно сделать:**
```bash
# В install.sh найти блок интерактивной конфигурации и обернуть в TTY check:

if [ -t 0 ] || [ -e /dev/tty ]; then
    # Используем /dev/tty чтобы работало даже если stdin redirected
    exec < /dev/tty
    read -rp "  Yandex Search API key: " API_KEY
    read -rp "  Yandex Cloud Folder ID: " FOLDER_ID
else
    warn "Non-interactive mode. Set credentials manually:"
    echo "  export YANDEX_SEARCH_API_KEY='...'"
    echo "  export YANDEX_FOLDER_ID='...'"
    echo "  or edit ${CONFIG_FILE}"
fi

# Добавить флаг --reconfig для повторной настройки:
if [[ "$1" == "--reconfig" ]]; then
    rm -f "$CONFIG_FILE"  # принудительно пересоздать
fi
```

---

## 5. Конкретный план работ (по приоритету)

### Срочно (без блокеров)
1. **Schema.org generator** — API ключи не нужны, можно сделать сразу (~4 часа работы)
2. **Fix config.json location** — перенос в `~/.claude/yandex-seo/` (~30 мин)
3. **Fix install.sh credentials prompt** — TTY check, --reconfig флаг (~30 мин)
4. **`/yseo plan` skill** — content calendar + strategy generator (~6 часов)

### После получения доступов от Валерия
5. **Яндекс.Вебмастер** — нужен OAuth token (~8 часов)
6. **Яндекс.Метрика** — нужен OAuth + counter ID (~8 часов)
7. **Яндекс.Карты/Бизнес** — нужен Maps API key + Business доступ (~6 часов)

### Опционально (если будет время)
8. **Editorial calendar / content repurposing** (как в claude-blog)
9. **Backlink analysis** (как в claude-seo)
10. **Drift monitoring** (SQLite baseline)
11. **PDF reports**

---

## 6. Технические детали для другого Claude

### Запуск тестов
```bash
cd ~/yandex-seo  # или где склонирован репо
pip3 install -r requirements.txt
python3 -m pytest tests/ -v
# Ожидаемо: 271 passed, 8 skipped, 0 failed
```

### Установка
```bash
cd ~/yandex-seo
chmod +x install.sh
./install.sh
# Сейчас спросит API key и folder_id (если фикс 4.2 применён)
```

### Архитектурные принципы (соблюдать)

1. **Билингвальность с паритетом**: каждая новая фича должна работать одинаково для RU и EN через флаг `--lang`
2. **Никакого hardcode**: не пихать `/root/yandex-seo/...` или `/home/user/...` в скрипты, использовать `Path.home()` и `pathlib`
3. **Скрипты автономны**: каждый скрипт работает как CLI инструмент с `--help`, выводит JSON для пайплайнов
4. **Graceful errors**: без API ключа → JSON error, не traceback
5. **Тесты обязательны**: каждая новая фича → минимум 10 unit тестов + 1-2 user scenario
6. **Russian default**: при отсутствии `--lang` → русский (для Яндекса)

### Где брать API доступы

| API | Документация | Где получить |
|-----|--------------|--------------|
| Yandex Search API v2 | https://yandex.cloud/ru/docs/search-api/ | Yandex Cloud Console |
| Яндекс.Вебмастер API | https://yandex.ru/dev/webmaster/doc/ru/ | OAuth: https://oauth.yandex.ru/ |
| Яндекс.Метрика API | https://yandex.ru/dev/metrika/ru/ | OAuth: тот же flow |
| Yandex Maps Geosuggest/Places | https://yandex.ru/maps-api/ | https://developer.tech.yandex.ru/ |
| Yandex.Business | https://yandex.ru/sprav/api/ | Yandex.Business личный кабинет |

### Файлы которые НЕЛЬЗЯ редактировать без понимания

- `scripts/yandex_search.py` — XML парсинг Яндекса с SSRF защитой
- `scripts/serp_cluster.py` — алгоритм кластеризации (connected components)
- `scripts/content_score.py` — стемминг RU + EN, Flesch
- `tests/fixtures/*.json` — мок-данные SERP, на них завязаны 100+ тестов

### Файлы безопасные для рефакторинга

- Все `skills/*/SKILL.md` — инструкции для Claude, можно дописывать
- `agents/*.md` — поведенческие правила агентов
- `README.md` — документация
- `install.sh` — установщик

---

## 7. Контекст для понимания "почему так"

**Зачем строили:** Валерий Макаров делает большие SEO-статьи на русском под Яндекс. Существующие инструменты (claude-blog, claude-seo от AgriciDaniel) — под Google. Нужен был аналог под Яндекс.

**Архитектурное решение:** взяли структуру claude-seo (skills + agents + scripts) и адаптировали под:
- Yandex Search API (вместо Google)
- Русскую морфологию (вместо английской)
- Яндекс-специфичные факторы (Turbo pages, Метрика, Вебмастер)

**Что прошло как планировалось:** core (кластеризация, антиканнибализация, генерация статей, аудит) — работает и протестирован.

**Что не успели:** интеграции с реальными API Яндекса (Вебмастер, Метрика, Карты) — потому что они требуют отдельных OAuth flows и доступов, которых не было на момент сборки.

**Билингвальность добавлена позже** по запросу Валерия (нужно для Yandex.com / международного рынка).

---

## 8. Если что-то сломалось

```bash
# Полная диагностика
python3 ~/.claude/yandex-seo/scripts/config.py   # после фикса 4.1
python3 -m pytest ~/yandex-seo/tests/ -v          # все тесты

# Тест без API
python3 ~/.claude/yandex-seo/scripts/keyword_expander.py --seeds "тест" --lang ru
python3 ~/.claude/yandex-seo/scripts/content_score.py tests/fixtures/sample_article_good.md --keyword "купить диван" --lang ru

# Тест с API (нужны env vars)
export YANDEX_SEARCH_API_KEY="..."
export YANDEX_FOLDER_ID="..."
python3 ~/.claude/yandex-seo/scripts/yandex_search.py web "купить диван" --region ru
```

---

## 9. Чеклист для следующего Claude

Перед началом работы:
- [ ] Прочитать этот файл целиком
- [ ] Прочитать `skills/yandex-seo/SKILL.md` (оркестратор)
- [ ] Запустить тесты, убедиться что 271/271 проходят
- [ ] Понять разницу между "упомянуто в SKILL.md" и "реально работает"

Перед добавлением новой фичи:
- [ ] Решить: поддерживает ли фича оба языка (--lang ru|en)?
- [ ] Написать тесты ПЕРВЫМИ (TDD)
- [ ] Проверить что нет hardcoded путей
- [ ] Добавить graceful error handling
- [ ] Обновить orchestrator SKILL.md если добавляется новая команда
- [ ] Обновить README.md
- [ ] Запустить ВЕСЬ test suite

Перед коммитом:
- [ ] `python3 -m pytest tests/` → 0 failures
- [ ] `grep -rn "/root/" scripts/ skills/ agents/` → пусто
- [ ] `grep -rn "TODO\|FIXME" scripts/ skills/` → пусто или с комментариями

---

*Последнее обновление: 2026-05-21. Версия системы: bilingual RU+EN, 271 тест.*
