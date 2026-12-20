#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Cách dùng: ./scripts/setup.sh [--profile rag-cpu | rubric-only]

Chuẩn bị môi trường local một lần (có thể chạy lại an toàn):
  --profile rag-cpu      (mặc định) Cài backend + RAG + embedding CPU (requirements-rag-local-embedding-cpu.txt).
  --profile rubric-only  Cài backend + chấm bài theo rubric/đáp án, không tải PyTorch/embedding (requirements-rag.txt).
  -h, --help             Hiển thị trợ giúp này.

Biến môi trường tùy chọn:
  PYTHON_BIN             Đường dẫn executable Python 3.12 (mặc định: python3.12 hoặc python3 nếu là 3.12.x).
  VENV_DIR               Thư mục virtual environment (mặc định: <repo>/.venv).

Xem chi tiết trong README.md.
EOF
}

profile="rag-cpu"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile)
      if [[ $# -lt 2 ]]; then
        echo "Lỗi: thiếu giá trị cho --profile (chọn rag-cpu hoặc rubric-only)." >&2
        exit 2
      fi
      profile="$2"
      shift 2
      ;;
    --profile=*)
      profile="${1#*=}"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Lỗi: tham số không hợp lệ: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

case "$profile" in
  rag-cpu)
    req_file="requirements-rag-local-embedding-cpu.txt"
    ;;
  rubric-only)
    req_file="requirements-rag.txt"
    ;;
  *)
    echo "Lỗi: profile không hỗ trợ '$profile'. Chỉ hỗ trợ 'rag-cpu' hoặc 'rubric-only'." >&2
    exit 2
    ;;
esac

repo_root=$(cd -- "$(dirname -- "$0")/.." && pwd)
venv_dir=${VENV_DIR:-"$repo_root/.venv"}

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "Cảnh báo: môi trường local mới được kiểm chứng trên Linux/WSL2 (hệ thống hiện tại: $(uname -s)). Xem README.md." >&2
fi

# 1. Kiểm tra Python 3.12
python_bin=""
if [[ -n "${PYTHON_BIN:-}" ]]; then
  python_bin="$PYTHON_BIN"
elif command -v python3.12 >/dev/null 2>&1; then
  python_bin=$(command -v python3.12)
elif command -v python3 >/dev/null 2>&1; then
  python_bin=$(command -v python3)
else
  echo "Lỗi: không tìm thấy Python 3.12. Cài Python 3.12 (ví dụ: sudo apt-get install python3.12 python3.12-venv) rồi chạy lại. Xem README.md." >&2
  exit 1
fi

if [[ ! -x "$python_bin" ]]; then
  echo "Lỗi: PYTHON_BIN không chạy được: $python_bin" >&2
  exit 1
fi

py_ver=$("$python_bin" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')
if ! "$python_bin" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)'; then
  echo "Lỗi: yêu cầu Python 3.12.x, nhưng tìm thấy Python $py_ver ($python_bin). Đặt PYTHON_BIN=/path/to/python3.12 hoặc cài python3.12. Xem README.md." >&2
  exit 1
fi

if ! "$python_bin" -c 'import venv, ensurepip' >/dev/null 2>&1; then
  echo "Lỗi: Python $py_ver thiếu module venv/ensurepip. Trên Ubuntu/WSL2 chạy: sudo apt-get install python3.12-venv" >&2
  exit 1
fi

# 2. Kiểm tra Node >= 22.12 và npm
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "Lỗi: thiếu Node.js (>=22.12) hoặc npm. Cài Node.js >=22.12 rồi chạy lại. Xem README.md." >&2
  exit 1
fi

node_ver=$(node -v)
if ! node -e 'const [maj, min] = process.versions.node.split(".").map(Number); process.exit(maj > 22 || (maj === 22 && min >= 12) ? 0 : 1)'; then
  echo "Lỗi: yêu cầu Node.js >= 22.12.0, nhưng tìm thấy $node_ver. Nâng cấp Node.js rồi chạy lại. Xem README.md." >&2
  exit 1
fi

# 3. Kiểm tra Poppler (pdftoppm, pdfinfo)
missing_poppler=()
for tool in pdftoppm pdfinfo; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    missing_poppler+=("$tool")
  fi
done
if [[ ${#missing_poppler[@]} -gt 0 ]]; then
  echo "Lỗi: thiếu công cụ Poppler (${missing_poppler[*]}). Trên Ubuntu/WSL2 chạy: sudo apt-get install poppler-utils util-linux. Xem README.md." >&2
  exit 1
fi

echo "==> Môi trường đạt yêu cầu: Python $py_ver, Node $node_ver, Poppler OK."
echo "==> Profile cài đặt: $profile ($req_file)"

# 4. Tạo hoặc tái sử dụng .venv
venv_python="$venv_dir/bin/python"
if [[ -x "$venv_python" ]]; then
  existing_ver=$("$venv_python" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')
  if ! "$venv_python" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)'; then
    echo "Lỗi: virtual environment hiện có tại '$venv_dir' dùng Python $existing_ver (cần 3.12.x). Hãy sao lưu/gỡ '$venv_dir' rồi chạy lại." >&2
    exit 1
  fi
  echo "==> Tái sử dụng virtual environment hiện có: $venv_dir (Python $existing_ver)"
else
  echo "==> Tạo virtual environment mới: $venv_dir"
  "$python_bin" -m venv "$venv_dir"
fi

echo "==> Cài đặt Python dependencies từ $req_file..."
"$venv_python" -m pip install -r "$repo_root/$req_file"

echo "==> Kiểm tra tính nhất quán dependency (pip check)..."
"$venv_python" -m pip check

# 5. Cài và build frontend (chặn lifecycle scripts bằng .npmrc + --ignore-scripts)
echo "==> Cài đặt và build frontend..."
npm --prefix "$repo_root/frontend" ci --ignore-scripts
npm --prefix "$repo_root/frontend" run build

# 6. Tạo .env từ .env.example nếu chưa có (không bao giờ ghi đè .env hiện có)
if [[ -f "$repo_root/.env" ]]; then
  echo "==> Giữ nguyên file cấu hình hiện có: $repo_root/.env"
else
  cp "$repo_root/.env.example" "$repo_root/.env"
  echo "==> Đã tạo $repo_root/.env từ .env.example. Hãy điền thông tin OCR và DeepSeek trước khi chạy."
fi

cat <<EOF

Hoàn tất setup (profile: $profile).
Bước tiếp theo:
  1. Cập nhật $repo_root/.env (HUNYUAN_OCR_API_URL, HUNYUAN_OCR_API_TOKEN, DEEPSEEK_API_KEY).
  2. Khởi chạy web local: ./scripts/run_web_demo.sh
  3. Mở http://127.0.0.1:8080 (xem hướng dẫn đầy đủ trong README.md).
EOF
