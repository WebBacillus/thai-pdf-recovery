#!/bin/sh
set -eu
TASK_DIRECTORY=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
uv sync --project "$TASK_DIRECTORY" --python 3.12 --locked
