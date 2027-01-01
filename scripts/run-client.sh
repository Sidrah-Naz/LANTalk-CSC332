#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
if [ "$#" -gt 0 ]; then cfg="$1"; elif [ -f config/local.json ]; then cfg=config/local.json; else cfg=config/example.json; fi
py=python3
[ ! -x .venv/bin/python ] || py=.venv/bin/python
exec "$py" -m client.gui "$cfg"
