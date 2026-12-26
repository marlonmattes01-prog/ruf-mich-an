#!/bin/bash
# Einstellungen am Mac: im Finder in ~/ClaudeAnruf doppelt anklicken.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Bitte zuerst einrichten.command starten."
  exit 1
fi
.venv/bin/python einrichten.py
