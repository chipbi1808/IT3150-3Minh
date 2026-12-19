#!/usr/bin/env bash
set -euo pipefail
web_repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
web_python=${WEB_PYTHON:-"$web_repo/.venv/bin/python"}
if [[ ! -x "$web_python" ]]; then
  web_python="$web_repo/../IT3150-3Minh-vlm-pipeline/.venv/bin/python"
fi
web_frontend=${WEB_FRONTEND_DIST:-"$web_repo/../IT3150-3Minh-frontend/dist"}
web_env=${WEB_ENV_FILE:-"$web_repo/../IT3150-3Minh-vlm-pipeline/.env"}
if [[ ! -x "$web_python" || ! -f "$web_frontend/index.html" ]]; then
  echo 'Cần Python environment và frontend build. Xem docs/frontend_ocr_runbook.md.' >&2
  exit 1
fi
cd "$web_repo"
exec "$web_python" -m src.web_api --env-file "$web_env" --frontend-dist "$web_frontend" --data-dir "$web_repo/runtime-web"
