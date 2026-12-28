#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIST_DIR="${SCRIPT_DIR}/dist"
API_BASE="${VIMIND_API_BASE:-https://api.vimind.tech}"

rm -rf "${DIST_DIR}"
mkdir -p "${DIST_DIR}/static" "${DIST_DIR}/assets"

cp -r "${SCRIPT_DIR}/static/." "${DIST_DIR}/static/"
cp -r "${SCRIPT_DIR}/assets/." "${DIST_DIR}/assets/"

python3 - "${SCRIPT_DIR}/static/index.html" "${DIST_DIR}/index.html" "${API_BASE}" <<'PY'
import json
import sys
from pathlib import Path

src, dst, api_base = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].rstrip("/")
html = src.read_text(encoding="utf-8")
needle = '<script src="/static/app.js"></script>'
if needle not in html:
    raise SystemExit(f"Missing expected app.js script tag in {src}")
injected = f"<script>window.VIMIND_API_BASE = {json.dumps(api_base)};</script>\n  {needle}"
dst.write_text(html.replace(needle, injected, 1), encoding="utf-8")
PY

echo "Built Cloudflare Pages bundle at ${DIST_DIR} (VIMIND_API_BASE=${API_BASE})"
