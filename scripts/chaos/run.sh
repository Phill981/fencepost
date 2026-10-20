#!/usr/bin/env bash
# Chaos test (build plan §11): every SDK against a decide that is killed
# mid-request, hangs, stalls, answers garbage or resets connections; each
# must fail open within its timeout. See tests/chaos/README.md.
#
#   scripts/chaos/run.sh                     # all SDKs whose runtime is installed
#   CHAOS_SDKS=node,python scripts/chaos/run.sh
#
# Writes the per-SDK, per-mode table to $CHAOS_REPORT (default
# docs/perf/chaos-results.md). Exit code = the test's.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
export CHAOS_REPORT="${CHAOS_REPORT:-$ROOT/docs/perf/chaos-results.md}"

if command -v pnpm >/dev/null && command -v node >/dev/null; then
  (cd "$ROOT" && pnpm --filter @fencepost/node build >/dev/null)
fi
cd "$ROOT/tests/chaos"
go test -count=1 -run TestChaos -v ./... "$@"
