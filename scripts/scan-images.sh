#!/usr/bin/env bash
# Container image scan: builds a repo Dockerfile and scans the image with
# Trivy (the official aquasec/trivy container; nothing is installed). Fails
# on HIGH or CRITICAL findings that have a fixed version (OS packages and the
# language dependencies inside the image). The built image is removed again
# unless KEEP_IMAGE=1. Trivy's database is cached in the Docker volume
# fencepost-trivy-cache (remove it with `docker volume rm fencepost-trivy-cache`).
#
# Usage: scripts/scan-images.sh <name>|all|list   (CI: .github/workflows/ci.yml)
# Accepted findings: scripts/trivy-ignore.txt (one id per line, with a reason).
# Images are large (the ClickHouse base alone is ~500 MB): check `df -h /` first.
set -euo pipefail

TRIVY_IMAGE="aquasec/trivy:0.57.1"
root="$(cd "$(dirname "$0")/.." && pwd)"

# name|dockerfile|context (relative to the repo root)
IMAGES="
control|apps/control/Dockerfile|.
decide|services/decide/Dockerfile|.
scorer|services/scorer/Dockerfile|services/scorer
clickhouse|infra/clickhouse/Dockerfile|infra/clickhouse
dashboard|apps/dashboard/Dockerfile|.
lab-dashboard|sim/dashboard.Dockerfile|.
lab-testbed|sim/testbed.Dockerfile|.
lab-simulator|sim/simulator/Dockerfile|sim/simulator
"

scan() {
  local name="$1" line dockerfile context tag status=0
  line="$(printf '%s\n' "$IMAGES" | grep "^$name|" || true)"
  if [[ -z "$line" ]]; then
    echo "unknown image '$name' (scripts/scan-images.sh list)" >&2
    return 2
  fi
  IFS='|' read -r _ dockerfile context <<< "$line"
  tag="fencepost-scan/$name:local"
  echo "== $name: building $dockerfile"
  DOCKER_BUILDKIT=1 docker build --quiet -t "$tag" -f "$root/$dockerfile" "$root/$context" > /dev/null
  echo "== $name: scanning"
  docker run --rm \
    -v /var/run/docker.sock:/var/run/docker.sock \
    -v fencepost-trivy-cache:/root/.cache/trivy \
    -v "$root/scripts/trivy-ignore.txt:/trivyignore:ro" \
    "$TRIVY_IMAGE" image --quiet --scanners vuln --severity HIGH,CRITICAL \
    --ignore-unfixed --ignorefile /trivyignore --exit-code 1 "$tag" || status=$?
  if [[ "${KEEP_IMAGE:-}" != "1" ]]; then
    docker image rm -f "$tag" > /dev/null
  fi
  return "$status"
}

case "${1:?image name, all or list}" in
  list) printf '%s\n' "$IMAGES" | cut -d'|' -f1 | sed '/^$/d' ;;
  all)
    failed=0
    for name in $(printf '%s\n' "$IMAGES" | cut -d'|' -f1); do
      scan "$name" || failed=1
    done
    exit "$failed"
    ;;
  *) scan "$1" ;;
esac
