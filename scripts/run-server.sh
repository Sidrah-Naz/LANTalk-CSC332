#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
cfg="${1:-config/example.json}"
py=python3
[ ! -x .venv/bin/python ] || py=.venv/bin/python
exec "$py" -m server.main "$cfg"
