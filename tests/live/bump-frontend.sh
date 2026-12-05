#!/usr/bin/env bash
# Bump the asset version across backend const + frontend import queries.
# Usage: ./tests/live/bump-frontend.sh [newversion]   (default: patch +1 on last digit)
set -euo pipefail
cd "$(dirname "$0")/../.."
CUR=$(grep -m1 '^VERSION = ' custom_components/tasks/const.py | sed 's/VERSION = "\([^"]*\)"/\1/')
NEW="${1:-$(echo "$CUR" | awk -F. '{OFS="."; $NF=$NF+1; print}')}"
sed -i "s/^VERSION = \"$CUR\"/VERSION = \"$NEW\"/" custom_components/tasks/const.py
sed -i "s/\"version\": \"[0-9.]*\"/\"version\": \"$NEW\"/" custom_components/tasks/manifest.json
find custom_components/tasks/frontend -name '*.js' -exec sed -i -e "s/?v=$CUR/?v=$NEW/g" -e "s/const V = \"$CUR\"/const V = \"$NEW\"/" {} +
echo "VERSION: $CUR -> $NEW"
