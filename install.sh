#!/usr/bin/env bash
#
# Yandex SEO Plugin for Claude Code — Installer
#
# Copies skills and agents to Claude Code directories,
# creates config directory, checks prerequisites.
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_SKILLS_DIR="${HOME}/.claude/skills"
CLAUDE_AGENTS_DIR="${HOME}/.claude/agents"
CONFIG_DIR="${HOME}/.yandex-seo"
CONFIG_FILE="${CONFIG_DIR}/config.json"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

info()  { echo -e "${BLUE}[INFO]${NC} $*"; }
ok()    { echo -e "${GREEN}[OK]${NC} $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
err()   { echo -e "${RED}[ERROR]${NC} $*"; }

echo ""
echo "======================================"
echo "  Yandex SEO Plugin for Claude Code"
echo "======================================"
echo ""

# -------------------------------------------------------
# 1. Check Python
# -------------------------------------------------------
info "Checking Python version..."
if command -v python3 &>/dev/null; then
    PY_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
    PY_MAJOR=$(echo "$PY_VERSION" | cut -d. -f1)
    PY_MINOR=$(echo "$PY_VERSION" | cut -d. -f2)
    if [ "$PY_MAJOR" -ge 3 ] && [ "$PY_MINOR" -ge 10 ]; then
        ok "Python ${PY_VERSION} found"
    else
        warn "Python ${PY_VERSION} found. Python 3.10+ recommended."
    fi
else
    err "Python 3 not found. Please install Python 3.10+."
    exit 1
fi

# -------------------------------------------------------
# 2. Check required Python modules
# -------------------------------------------------------
info "Checking Python dependencies..."

MISSING_MODULES=()
for mod in requests json pathlib dataclasses argparse; do
    if ! python3 -c "import ${mod}" 2>/dev/null; then
        MISSING_MODULES+=("$mod")
    fi
done

if [ ${#MISSING_MODULES[@]} -gt 0 ]; then
    warn "Missing Python modules: ${MISSING_MODULES[*]}"
    info "Installing: pip3 install ${MISSING_MODULES[*]}"
    pip3 install "${MISSING_MODULES[@]}" || {
        err "Failed to install modules. Install manually: pip3 install ${MISSING_MODULES[*]}"
        exit 1
    }
fi
ok "All Python dependencies satisfied"

# -------------------------------------------------------
# 3. Create Claude Code directories
# -------------------------------------------------------
info "Creating Claude Code directories..."

mkdir -p "${CLAUDE_SKILLS_DIR}"
mkdir -p "${CLAUDE_AGENTS_DIR}"
ok "Directories ready: ${CLAUDE_SKILLS_DIR}, ${CLAUDE_AGENTS_DIR}"

# -------------------------------------------------------
# 4. Copy skills
# -------------------------------------------------------
info "Installing skills..."

SKILL_DIRS=(
    "yandex-seo"
    "yandex-seo-cluster"
    "yandex-seo-brief"
    "yandex-seo-write"
    "yandex-seo-audit"
    "yandex-seo-cannibal"
)

for skill in "${SKILL_DIRS[@]}"; do
    SRC="${SCRIPT_DIR}/skills/${skill}"
    DST="${CLAUDE_SKILLS_DIR}/${skill}"
    if [ -d "$SRC" ]; then
        mkdir -p "$DST"
        cp -r "$SRC"/* "$DST"/
        ok "  ${skill}"
    else
        warn "  ${skill} -- source directory not found, skipping"
    fi
done

# -------------------------------------------------------
# 5. Copy agents
# -------------------------------------------------------
info "Installing agents..."

AGENT_FILES=(
    "yseo-researcher.md"
    "yseo-writer.md"
    "yseo-checker.md"
    "yseo-reviewer.md"
)

for agent in "${AGENT_FILES[@]}"; do
    SRC="${SCRIPT_DIR}/agents/${agent}"
    DST="${CLAUDE_AGENTS_DIR}/${agent}"
    if [ -f "$SRC" ]; then
        cp "$SRC" "$DST"
        ok "  ${agent}"
    else
        warn "  ${agent} -- source file not found, skipping"
    fi
done

# -------------------------------------------------------
# 6. Create config directory and copy scripts
# -------------------------------------------------------
info "Setting up configuration directory..."
mkdir -p "${CONFIG_DIR}"
mkdir -p "${CONFIG_DIR}/cache"
mkdir -p "${CONFIG_DIR}/scripts"

info "Installing scripts to ${CONFIG_DIR}/scripts..."
cp "${SCRIPT_DIR}/scripts/"*.py "${CONFIG_DIR}/scripts/"
chmod +x "${CONFIG_DIR}/scripts/"*.py 2>/dev/null || true
ok "Scripts installed and executable"

if [ -f "$CONFIG_FILE" ]; then
    ok "Config file already exists: ${CONFIG_FILE}"
    info "Current config:"
    python3 "${SCRIPT_DIR}/scripts/config.py" 2>/dev/null || cat "$CONFIG_FILE"
else
    # Interactive configuration
    echo ""
    echo "  Configure Yandex Search API credentials."
    echo "  (You can skip this and set them later via environment variables"
    echo "   or by editing ${CONFIG_FILE})"
    echo ""
    echo "  To get API credentials:"
    echo "    1. Go to https://console.yandex.cloud/"
    echo "    2. Create a folder (or use existing)"
    echo "    3. Enable 'Yandex Search API' service"
    echo "    4. Create an API key in IAM"
    echo ""

    read -rp "  Yandex Search API key (or press Enter to skip): " API_KEY
    read -rp "  Yandex Cloud Folder ID (or press Enter to skip): " FOLDER_ID

    cat > "$CONFIG_FILE" <<EOF
{
  "api_key": "${API_KEY}",
  "folder_id": "${FOLDER_ID}",
  "default_region": "ru",
  "default_limit": 10,
  "cache_dir": "${CONFIG_DIR}/cache"
}
EOF

    if [ -n "$API_KEY" ] && [ -n "$FOLDER_ID" ]; then
        ok "Config saved with credentials"
    elif [ -n "$API_KEY" ] || [ -n "$FOLDER_ID" ]; then
        warn "Config saved (partial credentials -- some features may not work)"
    else
        warn "Config saved without credentials. Set them later:"
        echo "    export YANDEX_SEARCH_API_KEY='your-key'"
        echo "    export YANDEX_FOLDER_ID='your-folder-id'"
        echo "  Or edit: ${CONFIG_FILE}"
    fi
fi

# -------------------------------------------------------
# 8. Verify installation
# -------------------------------------------------------
echo ""
info "Verifying installation..."

ALL_OK=true

for skill in "${SKILL_DIRS[@]}"; do
    if [ -f "${CLAUDE_SKILLS_DIR}/${skill}/SKILL.md" ]; then
        ok "  Skill: ${skill}"
    else
        err "  Skill: ${skill} -- MISSING"
        ALL_OK=false
    fi
done

for agent in "${AGENT_FILES[@]}"; do
    if [ -f "${CLAUDE_AGENTS_DIR}/${agent}" ]; then
        ok "  Agent: ${agent}"
    else
        err "  Agent: ${agent} -- MISSING"
        ALL_OK=false
    fi
done

REQUIRED_SCRIPTS=(
    "yandex_search.py"
    "serp_cluster.py"
    "serp_parser.py"
    "keyword_expander.py"
    "cannibal_check.py"
    "content_score.py"
    "config.py"
)
for script in "${REQUIRED_SCRIPTS[@]}"; do
    if [ -f "${CONFIG_DIR}/scripts/${script}" ]; then
        ok "  Script: ${script}"
    else
        err "  Script: ${script} -- MISSING at ${CONFIG_DIR}/scripts/"
        ALL_OK=false
    fi
done

# -------------------------------------------------------
# 9. Summary
# -------------------------------------------------------
echo ""
echo "======================================"
if $ALL_OK; then
    echo -e "  ${GREEN}Installation complete!${NC}"
else
    echo -e "  ${YELLOW}Installation completed with warnings.${NC}"
fi
echo "======================================"
echo ""
echo "  Usage in Claude Code:"
echo "    /yseo cluster \"купить диван\" --expand"
echo "    /yseo brief \"как выбрать диван\""
echo "    /yseo write \"рейтинг диванов\" --template listicle"
echo "    /yseo audit https://example.com --keyword \"диваны\""
echo "    /yseo cannibal example.com"
echo "    /yseo plan \"мебельный магазин\""
echo "    /yseo status"
echo ""
echo "  Config: ${CONFIG_FILE}"
echo "  Skills: ${CLAUDE_SKILLS_DIR}/yandex-seo*/"
echo "  Agents: ${CLAUDE_AGENTS_DIR}/yseo-*.md"
echo ""
