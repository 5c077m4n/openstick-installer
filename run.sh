#!/usr/bin/env bash
# OpenStick Linux Installer launcher for Linux
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if ! command -v uv >/dev/null 2>&1; then
    echo ""
    echo "========================================================"
    echo "[!] uv was not detected on your system."
    echo ""
    echo "Install uv with:"
    echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
    echo ""
    echo "Then re-run this script."
    echo "========================================================"
    echo ""
    if [ -t 0 ]; then
        read -n 1 -s -r -p "Press any key to close this window..."
        echo ""
    fi
    exit 1
fi

# If stdout is not an interactive terminal (e.g. launched via GUI file manager double-click),
# re-launch inside an available graphical terminal emulator.
if [ ! -t 0 ] || [ ! -t 1 ]; then
    for term in x-terminal-emulator gnome-terminal konsole xfce4-terminal mate-terminal alacritty kitty xterm; do
        if command -v "$term" >/dev/null 2>&1; then
            exec "$term" -e "$SCRIPT_DIR/run.sh" "$@"
        fi
    done
fi

# uv syncs dependencies and provisions Python automatically on first run
uv run main.py "$@"

if [ -t 0 ]; then
    echo ""
    read -n 1 -s -r -p "Press any key to close this window..."
    echo ""
fi
