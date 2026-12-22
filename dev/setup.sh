#!/usr/bin/env bash
# Richtet die Entwicklungsumgebung ein: Python 3.14 mit Home Assistant, Test-Werkzeugen,
# Ruff, mypy und Playwright in .venv. Läuft beim Start jeder Claude-Code-Sitzung
# (.claude/settings.json) und ist schnell, wenn alles schon da ist.
set -euo pipefail
cd "$(dirname "$0")/.."
VENV=.venv

if ! command -v uv >/dev/null 2>&1; then
  pip install -q uv --break-system-packages >/dev/null 2>&1 || pip install -q uv
fi

if [ ! -x "$VENV/bin/python" ] || [ requirements_test.lock -nt "$VENV/.fertig" ]; then
  echo "Richte .venv ein (Python 3.14, Home Assistant, Tests) …"
  uv venv -q --allow-existing -p 3.14 "$VENV"
  uv pip install -q -p "$VENV" -r requirements_test.lock playwright==1.66.1
  touch "$VENV/.fertig"
fi

# Browser für Screenshots: vorhandenes Chrome, sonst Chromium von Playwright
if ! command -v google-chrome >/dev/null 2>&1 && ! command -v chromium >/dev/null 2>&1; then
  "$VENV/bin/playwright" install chromium >/dev/null 2>&1 || echo "Hinweis: kein Browser für Screenshots"
fi

# Die .venv für alle weiteren Befehle der Sitzung aktivieren
if [ -n "${CLAUDE_ENV_FILE:-}" ]; then
  echo "source \"$PWD/$VENV/bin/activate\"" >> "$CLAUDE_ENV_FILE"
fi
echo "Umgebung bereit: $("$VENV/bin/python" -c 'import homeassistant.const as c; print("Home Assistant", c.__version__)')"
