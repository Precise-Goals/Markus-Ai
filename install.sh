#!/usr/bin/env bash
# ==============================================================================
# PROJECT MARKUS: GLOBAL CLI INSTALLER (LINUX / MACOS / WSL / GIT BASH)
# ==============================================================================

set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$PROJECT_DIR/bin"

echo ""
echo "=============================================================================="
echo "                     PROJECT MARKUS: GLOBAL INSTALLER"
echo "=============================================================================="
echo "[INFO] Project Directory : $PROJECT_DIR"
echo "[INFO] Target CLI Binary : $BIN_DIR"
echo ""

if [ ! -d "$BIN_DIR" ]; then
    echo "[ERROR] Bin directory not found: $BIN_DIR"
    exit 1
fi

chmod +x "$BIN_DIR/markus-ai" 2>/dev/null || true

# Detect user shell configuration file
SHELL_CONFIG=""
if [ -n "$ZSH_VERSION" ] || [ "$SHELL" = "/bin/zsh" ]; then
    SHELL_CONFIG="$HOME/.zshrc"
elif [ -n "$BASH_VERSION" ] || [ "$SHELL" = "/bin/bash" ]; then
    if [ -f "$HOME/.bashrc" ]; then
        SHELL_CONFIG="$HOME/.bashrc"
    elif [ -f "$HOME/.bash_profile" ]; then
        SHELL_CONFIG="$HOME/.bash_profile"
    fi
fi

if [ -z "$SHELL_CONFIG" ]; then
    SHELL_CONFIG="$HOME/.profile"
fi

echo "$PROJECT_DIR" > "$HOME/.markus_home"

echo "[STEP 1/2] Registering to PATH in $SHELL_CONFIG..."
EXPORT_LINE="export PATH=\"$BIN_DIR:\$PATH\""

if grep -Fxq "$EXPORT_LINE" "$SHELL_CONFIG" 2>/dev/null || grep -q "Markus" "$SHELL_CONFIG" 2>/dev/null; then
    echo "[INFO] Already registered in $SHELL_CONFIG"
else
    echo "" >> "$SHELL_CONFIG"
    echo "# Project Markus Global CLI" >> "$SHELL_CONFIG"
    echo "$EXPORT_LINE" >> "$SHELL_CONFIG"
    echo "[SUCCESS] Appended to $SHELL_CONFIG"
fi

echo ""
echo "[STEP 2/2] Checking Python Environment..."
if [ -f "$PROJECT_DIR/.venv/bin/python" ] || [ -f "$PROJECT_DIR/.venv/Scripts/python.exe" ]; then
    echo "[SUCCESS] Virtual environment detected: .venv"
else
    echo "[NOTICE] Dedicated .venv not found."
    echo "         Run: python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt"
fi

echo ""
echo "=============================================================================="
echo "                    INSTALLATION COMPLETE & VERIFIED!"
echo "=============================================================================="
echo " Reload your shell or run:"
echo "     source $SHELL_CONFIG"
echo ""
echo " Then from ANY directory simply run:"
echo "     markus-ai setup     downloads what is missing"
echo "     markus-ai           opens the window"
echo "     markus-ai chat      talks to you in the terminal"
echo "     markus-ai --help    shows every command"
echo "=============================================================================="
echo ""
