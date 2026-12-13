#!/bin/bash
# All offline checks: type-check, architecture tests, OCI proxy test, sidecar tests.
# Nothing here reaches Oracle: the sidecar tests run on a mock pool and block real connections.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -x tinyoraclaw-service/.venv/bin/python ]; then
    echo "missing tinyoraclaw-service/.venv: run (cd tinyoraclaw-service && uv sync --extra dev)" >&2
    exit 1
fi

npx --no-install tsc --noEmit -p tsconfig.json
npx --no-install tsc --noEmit -p tsconfig.visualizer.json
python3 -m unittest discover -s tests
python3 -m unittest discover -s oci-genai
(cd tinyoraclaw-service && .venv/bin/python -m pytest -q)
