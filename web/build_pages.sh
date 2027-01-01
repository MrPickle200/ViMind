#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIST_DIR="${SCRIPT_DIR}/dist"
API_BASE="${VIMIND_API_BASE:-https://api.vimind.tech}"

rm -rf "${DIST_DIR}"
mkdir -p "${DIST_DIR}/static" "${DIST_DIR}/assets" "${DIST_DIR}/admin"

cp -r "${SCRIPT_DIR}/static/." "${DIST_DIR}/static/"
cp -r "${SCRIPT_DIR}/assets/." "${DIST_DIR}/assets/"

cat > "${DIST_DIR}/_headers" <<'EOF'
/
  Cache-Control: no-cache
/index.html
  Cache-Control: no-cache
/admin
  Cache-Control: no-cache
/admin/
  Cache-Control: no-cache
/admin.html
  Cache-Control: no-cache
/admin/index.html
  Cache-Control: no-cache
EOF

python3 - "${SCRIPT_DIR}/static" "${DIST_DIR}" "${API_BASE}" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

static_dir, dist_dir, api_base = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].rstrip("/")


def asset_hash(filename: str) -> str:
    return hashlib.sha256((static_dir / filename).read_bytes()).hexdigest()[:10]


replacements = {
    'href="/static/styles.css"': f'href="/static/styles.css?v={asset_hash("styles.css")}"',
    '<script src="/static/admin.js"></script>': f'<script src="/static/admin.js?v={asset_hash("admin.js")}"></script>',
}
app_js_needle = '<script src="/static/app.js"></script>'
app_js_injected = (
    f"<script>window.VIMIND_API_BASE = {json.dumps(api_base)};</script>\n  "
    f'<script src="/static/app.js?v={asset_hash("app.js")}"></script>'
)

about = dist_dir / "about"
about.mkdir()
author = (static_dir / "author.html").read_text(encoding="utf-8")
author = author.replace('<script src="/static/author.js"></script>',
    f'<script>window.VIMIND_API_BASE = {json.dumps(api_base)};</script>\n'
    f'<script src="/static/author.js?v={asset_hash("author.js")}"></script>')
(about / "index.html").write_text(author, encoding="utf-8")

for name, targets in [
    ("index.html", [dist_dir / "index.html"]),
    ("admin.html", [dist_dir / "admin.html", dist_dir / "admin" / "index.html"]),
]:
    src = static_dir / name
    html = src.read_text(encoding="utf-8")
    if app_js_needle not in html:
        raise SystemExit(f"Missing expected app.js script tag in {src}")
    rendered = html.replace(app_js_needle, app_js_injected, 1)
    for old, new in replacements.items():
        rendered = rendered.replace(old, new)
    for dst in targets:
        dst.write_text(rendered, encoding="utf-8")
PY

echo "Built Cloudflare Pages bundle at ${DIST_DIR} (VIMIND_API_BASE=${API_BASE})"
