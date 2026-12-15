#!/bin/sh
set -eu

PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
BACKEND_DIR="$PROJECT_ROOT/backend"
FRONTEND_DIR="$PROJECT_ROOT/frontend web"
BACKEND_PID=""

cleanup() {
  if [ -n "$BACKEND_PID" ]; then
    kill "$BACKEND_PID" 2>/dev/null || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

API_BASE=$(cd "$BACKEND_DIR" && python3 -c 'import config; host = config.HOST if config.HOST not in ("0.0.0.0", "::") else "127.0.0.1"; print(f"http://{host}:{config.PORT}")')

if ! python3 - "$API_BASE" <<'PY'
import sys
import json
import urllib.request

try:
    with urllib.request.urlopen(sys.argv[1] + "/openapi.json", timeout=1) as response:
        schema = json.load(response)
    # A responding old server is not enough: it must expose the endpoints
    # required by the current frontend build.
    sys.exit(0 if "/api/farmer/crop-recommendations" in schema.get("paths", {}) else 1)
except Exception:
    sys.exit(1)
PY
then
  echo "Starting AgroTech API at $API_BASE"
  (cd "$BACKEND_DIR" && python3 -c 'import config, uvicorn; uvicorn.run("main:app", host=config.HOST, port=config.PORT)') &
  BACKEND_PID=$!
fi

if ! python3 - "$API_BASE" <<'PY'
import sys
import time
import urllib.request

url = sys.argv[1] + "/"
deadline = time.monotonic() + 25
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen(url, timeout=1) as response:
            if response.status == 200:
                print("AgroTech API is ready")
                sys.exit(0)
    except Exception:
        time.sleep(0.5)
print("AgroTech API did not start. Check the Python packages and backend error output.", file=sys.stderr)
sys.exit(1)
PY
then
  exit 1
fi

cd "$FRONTEND_DIR"
./node_modules/.bin/vite "$@"
