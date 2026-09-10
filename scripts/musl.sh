#!/bin/sh
# The pipeline inside Alpine. Run by CI via `docker run`, because JS actions cannot run in arm64 Alpine job containers.
set -e
apk add --no-cache build-base ca-certificates patchelf git bash python3 uv cargo-deny
uv sync --group dev --python python3
uv run python scripts/pipeline.py
