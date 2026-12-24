#!/usr/bin/env bash
# macOS double-clickable Terminal launcher for OpenStick Installer

# Resolve actual script directory (Terminal opens .command files in $HOME by default)
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if ! command -v uv >/dev/null 2>&1; then
    echo ""
    echo "========================================================"
    echo "[!] uv was not detected on your Mac."
    echo ""
    echo "Install uv by running this in Terminal:"
    echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
    echo ""
    echo "Then re-run this script."
    echo "========================================================"
    echo ""
    read -n 1 -s -r -p "Press any key to close this window..."
    echo ""
    exit 1
fi

# Launch installer — uv syncs dependencies and provisions Python automatically on first run
uv run main.py "$@"

# Keep terminal window open on completion
echo ""
read -n 1 -s -r -p "Press any key to close this window..."
echo ""
