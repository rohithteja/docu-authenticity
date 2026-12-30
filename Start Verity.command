#!/bin/zsh
set -e
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

server_ready() {
  curl --max-time 2 -fsS http://127.0.0.1:5055/api/metrics >/dev/null 2>&1
}

if ! server_ready; then
  if ! command -v uv >/dev/null; then
    echo "Install uv from https://docs.astral.sh/uv/getting-started/installation/ and open this launcher again."
    exit 1
  fi
  uv sync --locked
  .venv/bin/python app.py &
  server=$!
  trap 'kill "$server" 2>/dev/null || true' EXIT
  for i in {1..120}; do
    server_ready && break
    kill -0 "$server" 2>/dev/null || exit 1
    sleep 0.5
  done
  if ! server_ready; then
    echo "Startup timed out. Run uv run --locked app.py in this directory to see the log."
    exit 1
  fi
fi
open http://127.0.0.1:5055/
if [[ -n "$server" ]]; then wait "$server"; fi
