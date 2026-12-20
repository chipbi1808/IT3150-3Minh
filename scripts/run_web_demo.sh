#!/usr/bin/env bash
set -euo pipefail
web_repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
web_python=${WEB_PYTHON:-"$web_repo/.venv/bin/python"}
web_frontend=${WEB_FRONTEND_DIST:-"$web_repo/frontend/dist"}
web_env=${WEB_ENV_FILE:-"$web_repo/.env"}
if [[ ! -x "$web_python" ]]; then
  echo "Lỗi: không tìm thấy Python environment tại '$web_python'. Chạy './scripts/setup.sh' trước. Xem README.md." >&2
  exit 1
fi
if [[ ! -f "$web_frontend/index.html" ]]; then
  echo "Lỗi: chưa có frontend build tại '$web_frontend/index.html'. Chạy './scripts/setup.sh' hoặc 'npm --prefix frontend run build'. Xem README.md." >&2
  exit 1
fi
if ! command -v pdftoppm >/dev/null 2>&1 || ! command -v pdfinfo >/dev/null 2>&1; then
  echo "Lỗi: thiếu Poppler (pdftoppm/pdfinfo) trên PATH. Cài poppler-utils (Ubuntu/WSL2: sudo apt-get install poppler-utils util-linux). Xem README.md." >&2
  exit 1
fi
if [[ ! -f "$web_env" ]]; then
  echo "Cảnh báo: chưa có file cấu hình '$web_env'. Hãy sao chép '.env.example' thành '.env' và điền khóa OCR/DeepSeek (xem README.md)." >&2
fi
cd "$web_repo"
exec "$web_python" -m src.web_api --env-file "$web_env" --frontend-dist "$web_frontend" --data-dir "$web_repo/runtime-web"
