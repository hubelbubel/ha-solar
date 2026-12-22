#!/usr/bin/env bash
# Legt alle Versionen der Testumgebung fest, auch die der mitgezogenen Bibliotheken.
# Aus requirements_test.txt (Energy Hub: requirements_ha.txt) entsteht die .lock-Datei, die CI und
# dev/setup.sh installieren. Was Home Assistant selbst festlegt, gilt auch hier. hassfest in der CI
# bekommt die neueste Version von Home Assistant: Eine ältere kennt neue Angaben im Manifest nicht.
#
# Neues Home Assistant: Version von pytest-homeassistant-custom-component ändern, dann
#   bash dev/sperren.sh
# und .txt, .lock und .github/workflows/ zusammen committen.
set -euo pipefail
cd "$(dirname "$0")/.."
export UV_CUSTOM_COMPILE_COMMAND="bash dev/sperren.sh"

quelle=requirements_test.txt
[ -f requirements_ha.txt ] && quelle=requirements_ha.txt
sperre="${quelle%.txt}.lock"

plugin=$(grep -oE '^pytest-homeassistant-custom-component==[0-9.]+' "$quelle")
ha=$(echo "$plugin" | uv pip compile -q --no-header --no-annotate --python-version 3.14.6 - | sed -n 's/^homeassistant==//p')
grenzen="https://raw.githubusercontent.com/home-assistant/core/$ha/homeassistant/package_constraints.txt"

rm -f "$sperre"
uv pip compile -q --python-version 3.14.6 "$quelle" -c "$grenzen" -o "$sperre"
hassfest=$(echo homeassistant | uv pip compile -q --no-header --no-annotate --no-deps --python-version 3.14.6 - | sed -n 's/^homeassistant==//p')
sed -i -E "s#(ghcr.io/home-assistant/hassfest:)[0-9.]+#\1$hassfest#" .github/workflows/*.yml

# Energy Hub: die Tests ohne Home Assistant laufen mit Python 3.13
if [ -f requirements_dev.txt ]; then
  rm -f requirements_dev.lock
  uv pip compile -q --python-version 3.13 requirements_dev.txt -o requirements_dev.lock
fi
echo "Festgelegt für Home Assistant $ha: $sperre (hassfest $hassfest)"
