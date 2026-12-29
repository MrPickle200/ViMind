#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIST_DIR="${SCRIPT_DIR}/dist"
API_BASE="${VIMIND_API_BASE:-https://api.vimind.tech}"

rm -rf "${DIST_DIR}"
mkdir -p "${DIST_DIR}/static" "${DIST_DIR}/assets" "${DIST_DIR}/admin"

cp -r "${SCRIPT_DIR}/static/." "${DIST_DIR}/static/"
cp -r "${SCRIPT_DIR}/assets/." "${DIST_DIR}/assets/"

python3 - "${SCRIPT_DIR}/static" "${DIST_DIR}" "${API_BASE}" <<'PY'
import json
import sys
from pathlib import Path

static_dir, dist_dir, api_base = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].rstrip("/")
needle = '<script src="/static/app.js"></script>'
injected = f"<script>window.VIMIND_API_BASE = {json.dumps(api_base)};</script>\n  {needle}"

for name, targets in [
    ("index.html", [dist_dir / "index.html"]),
    ("admin.html", [dist_dir / "admin.html", dist_dir / "admin" / "index.html"]),
]:
    src = static_dir / name
    html = src.read_text(encoding="utf-8")
    if needle not in html:
        raise SystemExit(f"Missing expected app.js script tag in {src}")
    rendered = html.replace(needle, injected, 1)
    for dst in targets:
        dst.write_text(rendered, encoding="utf-8")
PY

echo "Built Cloudflare Pages bundle at ${DIST_DIR} (VIMIND_API_BASE=${API_BASE})"
