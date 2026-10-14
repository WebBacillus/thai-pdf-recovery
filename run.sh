#!/bin/sh
set -eu
TASK_DIRECTORY=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ ! -x "$TASK_DIRECTORY/.venv/bin/python" ]; then
    echo "Run setup.sh first." >&2
    exit 2
fi
exec "$TASK_DIRECTORY/.venv/bin/python" "$TASK_DIRECTORY/pipeline.py" "$@"
