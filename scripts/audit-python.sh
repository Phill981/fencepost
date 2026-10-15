#!/usr/bin/env bash
# Dependency audit of one uv project: the locked dependency set (all extras and
# groups, the project itself excluded) checked against PyPI's advisory data.
# Usage: scripts/audit-python.sh <project dir>   (CI: .github/workflows/ci.yml)
# Accepted advisories, with the reason, live in scripts/audit-ignore.txt.
set -euo pipefail

project="${1:?project directory}"
root="$(cd "$(dirname "$0")/.." && pwd)"
req="$(mktemp)"
trap 'rm -f "$req"' EXIT

(cd "$project" && uv export --frozen --all-extras --all-groups --no-emit-project \
  --no-hashes --format requirements-txt -o "$req" > /dev/null)

ignores=()
while read -r id _; do
  [[ -z "$id" || "$id" == \#* ]] && continue
  ignores+=(--ignore-vuln "$id")
done < "$root/scripts/audit-ignore.txt"

uvx pip-audit==2.9.0 --disable-pip --no-deps --progress-spinner off \
  -r "$req" ${ignores[@]+"${ignores[@]}"}
