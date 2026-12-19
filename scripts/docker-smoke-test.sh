#!/usr/bin/env bash
# Smoke-test a built image: it must become healthy, run as a non-root user, and
# solve the tiny example feasibly over HTTP.
#
#   docker build -t dispatchlab .
#   scripts/docker-smoke-test.sh dispatchlab
set -euo pipefail

image=${1:-dispatchlab}
port=${PORT:-8000}
name=dispatchlab-smoke-$$
root=$(cd "$(dirname "$0")/.." && pwd)

cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --name "$name" -p "$port:8000" --health-interval 2s "$image" >/dev/null

echo "Waiting for the container to report healthy..."
for _ in $(seq 60); do
    status=$(docker inspect -f '{{.State.Health.Status}}' "$name")
    [ "$status" = healthy ] && break
    sleep 1
done
if [ "$status" != healthy ]; then
    echo "container is $status" >&2
    docker logs "$name" >&2
    exit 1
fi

uid=$(docker exec "$name" id -u)
[ "$uid" != 0 ] || { echo "container runs as root" >&2; exit 1; }

curl -fsS "http://localhost:$port/health"
echo
curl -fsS "http://localhost:$port/version"
echo

python3 - "$root/examples/tiny_problem.json" "$port" <<'PY'
import json
import sys
import urllib.request

problem = json.load(open(sys.argv[1]))
body = json.dumps({"problem": problem, "solver": "alns", "time_limit": 2}).encode()
request = urllib.request.Request(
    f"http://localhost:{sys.argv[2]}/solve",
    data=body,
    headers={"content-type": "application/json"},
)
result = json.load(urllib.request.urlopen(request, timeout=60))
report = result["report"]
print(f"solve: feasible={report['feasible']}, cost={report['cost']}")
assert report["feasible"], report["violations"]
assert result["solution"]["unassigned"] == [], result["solution"]["unassigned"]
PY

echo "Smoke test passed"
