#!/usr/bin/env bash
# Load test of the decision API (docs/perf/README.md).
#
#   scripts/load/run.sh            # all three scenarios
#   RATES=1000,2000 DURATION=5s scripts/load/run.sh memory
#
# Scenarios: memory (in-process stores), redis (a real Redis in Docker),
# paused (the same Redis frozen with `docker pause` mid-step, with the Redis
# breaker as shipped) and paused-nobreaker (REDIS_BREAKER_FAILURES=0). Results
# land in $OUT (default docs/perf/results) as JSON plus the printed tables.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DECIDE="$ROOT/services/decide"
OUT="${OUT:-$ROOT/docs/perf/results}"
RATES="${RATES:-500,1000,2000,4000,8000}"
DURATION="${DURATION:-15s}"
WARMUP="${WARMUP:-3s}"
PAUSE_RATE="${PAUSE_RATE:-2000}"
REDIS_PORT="${REDIS_PORT:-6390}"
REDIS_NAME="${REDIS_NAME:-fp-load-redis}"
REDIS_IMAGE="${REDIS_IMAGE:-redis:7-alpine}"
SCENARIOS=("$@")
[ ${#SCENARIOS[@]} -eq 0 ] && SCENARIOS=(memory redis paused paused-nobreaker)

mkdir -p "$OUT"
BIN="$(mktemp -d)/loadtest"
(cd "$DECIDE" && go build -o "$BIN" ./cmd/loadtest)

started_redis=0
cleanup() {
  if [ "$started_redis" = 1 ]; then
    docker unpause "$REDIS_NAME" >/dev/null 2>&1 || true
    docker rm -f -v "$REDIS_NAME" >/dev/null 2>&1 || true
  fi
  rm -rf "$(dirname "$BIN")"
}
trap cleanup EXIT

need_redis() {
  [ "$started_redis" = 1 ] && return
  command -v docker >/dev/null || { echo "docker is required for the redis scenarios" >&2; exit 1; }
  docker rm -f -v "$REDIS_NAME" >/dev/null 2>&1 || true
  docker run -d --name "$REDIS_NAME" -p "127.0.0.1:$REDIS_PORT:6379" "$REDIS_IMAGE" \
    redis-server --save "" --appendonly no >/dev/null
  started_redis=1
  for _ in $(seq 1 50); do
    docker exec "$REDIS_NAME" redis-cli ping 2>/dev/null | grep -q PONG && return
    sleep 0.2
  done
  echo "redis did not come up" >&2; exit 1
}

run() { # name, extra flags…
  local name="$1"; shift
  # The load average goes with the numbers: a busy laptop skews the tail.
  echo "load before: $(uptime | sed 's/.*load averages*: //')" > "$OUT/$name.md"
  (cd "$DECIDE" && "$BIN" -name "$name" -json "$OUT/$name.json" "$@") | tee -a "$OUT/$name.md"
  echo "load after: $(uptime | sed 's/.*load averages*: //')" >> "$OUT/$name.md"
}

for s in "${SCENARIOS[@]}"; do
  case "$s" in
    memory) run memory -rates "$RATES" -duration "$DURATION" -warmup "$WARMUP" ;;
    redis)
      need_redis
      docker exec "$REDIS_NAME" redis-cli flushall >/dev/null
      run redis -redis "redis://127.0.0.1:$REDIS_PORT/0" -rates "$RATES" -duration "$DURATION" -warmup "$WARMUP" ;;
    paused|paused-nobreaker)
      # A fresh container per pause run: Docker Desktop's port forwarder can
      # stay wedged after an unpause (docs/perf/README.md).
      [ "$started_redis" = 1 ] && docker rm -f -v "$REDIS_NAME" >/dev/null && started_redis=0
      need_redis
      breaker=50; [ "$s" = paused-nobreaker ] && breaker=0
      run "redis-$s" -redis "redis://127.0.0.1:$REDIS_PORT/0" -breaker "$breaker" -rates "$PAUSE_RATE" \
        -duration 30s -warmup "$WARMUP" -window 1s -pause-at 8s -resume-at 18s \
        -pause-cmd "docker pause $REDIS_NAME" -resume-cmd "docker unpause $REDIS_NAME"
      docker exec "$REDIS_NAME" redis-cli info stats | grep total_connections_received | tee -a "$OUT/redis-$s.md" ;;
    *) echo "unknown scenario $s (memory | redis | paused | paused-nobreaker)" >&2; exit 2 ;;
  esac
done
