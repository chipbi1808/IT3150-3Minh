# Chạy demo frontend ↔ OCR

Bản demo có hai worktree cạnh checkout OCR ban đầu:

- `../IT3150-3Minh-web-api`: branch `feature/frontend-ocr-api`, FastAPI local.
- `../IT3150-3Minh-frontend`: branch `feature/frontend-ocr-ui`, React frontend.

Source OCR/LLM dùng lại từ branch `feature/llm-correction-local`. Không merge
root frontend vào root Python. Các thay đổi notebook ở checkout ban đầu được giữ nguyên.

## Cài từ bản clone mới

Hai branch `feature/frontend-ocr-api` và `feature/frontend-ocr-ui` phải có trên
remote trước khi người khác clone. Người duy trì công bố bằng
`git push origin feature/frontend-ocr-api feature/frontend-ocr-ui` sau khi commit.

Môi trường local được kiểm với Ubuntu/Linux, Python **3.12** và Node
**22.22.3** (yêu cầu Node >=22.12). Máy local không cần GPU; GPU chạy trên Colab.

```bash
mkdir it3150-demo
cd it3150-demo
git clone --branch feature/frontend-ocr-api https://github.com/chipbi1808/IT3150-3Minh.git IT3150-3Minh-web-api
git clone --branch feature/frontend-ocr-ui https://github.com/chipbi1808/IT3150-3Minh.git IT3150-3Minh-frontend

sudo apt-get install python3.12-venv poppler-utils util-linux

cd IT3150-3Minh-web-api
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-web.txt
cp .env.example .env

cd ../IT3150-3Minh-frontend
npm ci --ignore-scripts
npm run build
cd ../IT3150-3Minh-web-api
```

Tiếp theo, chạy notebook Colab theo mục bên dưới. Cần chuẩn bị **export SVTR
inference** tại `MyDrive/models/svtr_viethtr.zip`; file weights không nằm trong
Git. Có thể dùng cache Hunyuan tại `MyDrive/models/hunyuanocr_15.zip`, hoặc để
notebook tải HunyuanOCR Base khi chưa có cache. Cấu trúc ZIP và cách kiểm export
ở [hướng dẫn Colab](ocr_colab_deployment.md#run-all-và-gửi-ảnh-từ-local-qua-api).

Khi Colab báo **API READY**, điền URL `/ocr`, token OCR và key DeepSeek thật
vào `.env` vừa tạo. Giữ `HUNYUAN_OCR_API_TIMEOUT=600` và multipart field `image`.
Sau đó chạy từ thư mục backend:

```bash
./scripts/run_web_demo.sh
```

Mở **http://127.0.0.1:8080**. Bản clone mới bắt đầu với kỳ thi demo và chưa có
bài đã upload; tạo kỳ thi, tải rubric/tài liệu/PDF của mình để dùng cùng luồng
giao diện. Dữ liệu cũ của máy phát triển được lưu riêng trong `runtime-web/`.

## Bật server OCR trên Colab

**[Mở notebook OCR Hunyuan + SVTR GPU trong Google Colab](https://colab.research.google.com/github/chipbi1808/IT3150-3Minh/blob/feature/llm-correction-local/notebooks/ocr_colab_svtr_gpu_run_all.ipynb)**

Notebook: [`ocr_colab_svtr_gpu_run_all.ipynb`](../notebooks/ocr_colab_svtr_gpu_run_all.ipynb),
branch `feature/llm-correction-local`.

1. Chọn runtime **GPU**. Thêm `OCR_API_KEY` và `NGROK_AUTHTOKEN` trong
   **Colab Secrets**, bật quyền truy cập cho notebook.
2. Chuẩn bị weights trên Drive theo notebook, rồi chọn **Runtime → Run all**.
   Chờ dòng **API READY** và giữ phiên Colab kết nối.
3. Trong `.env` của worktree backend, đặt `HUNYUAN_OCR_API_URL` bằng URL
   HTTPS kết thúc bằng `/ocr` mà notebook in ra; `HUNYUAN_OCR_API_TOKEN`
   phải trùng giá trị `OCR_API_KEY` trên Colab. Thêm `DEEPSEEK_API_KEY` để
   chạy bước khôi phục văn bản bằng LLM trên máy local.
4. Chạy hoặc khởi động lại demo local theo mục tiếp theo. Nếu chạy lại Colab
   làm đổi tunnel URL, cập nhật `.env` và khởi động lại demo.

Chi tiết weights, Secrets và tunnel:
[hướng dẫn Colab](ocr_colab_deployment.md#run-all-và-gửi-ảnh-từ-local-qua-api).

## Chạy nhanh trên máy hiện tại

Từ checkout OCR ban đầu:

```bash
../IT3150-3Minh-web-api/scripts/run_web_demo.sh
```

Mở **http://127.0.0.1:8080**. Script dùng frontend `dist/` đã build và Python
venv ở checkout OCR hiện tại nếu backend chưa có venv riêng. Chỉ một API process
được sở hữu data directory. Không thêm `--reload` hoặc nhiều workers.

Script đọc `.env` tại root worktree `IT3150-3Minh-web-api` bằng python-dotenv,
không copy file này sang frontend. Có thể đổi `WEB_PYTHON`, `WEB_FRONTEND_DIST`, `WEB_ENV_FILE` qua
biến môi trường. Sau khi đổi URL tunnel trong `.env`, khởi động lại API local.
Secrets không đi vào biến `VITE_*`, JavaScript bundle, SQLite hoặc download.

Colab phải chạy server OCR hiện có, HTTPS tunnel còn hiệu lực và đúng key:
`HUNYUAN_OCR_API_URL`, `HUNYUAN_OCR_API_TOKEN`; correction dùng
`DEEPSEEK_API_KEY`, tùy chọn `DEEPSEEK_MODEL`. `/api/v1/health` của web chỉ báo
**config có hay chưa**, không chứng nhận Colab đã ready. Không có chế độ mock
ẩn hoặc fallback sang điểm/nội dung mẫu trong app.

## Cài lại hoặc phát triển

Python 3.10–3.12 cho requirements NumPy hiện tại; venv đã dùng kiểm chứng là Python 3.12.
Frontend yêu cầu Node >=22.12 (kiểm chứng với 22.22.3).

PDF được chuyển trang bằng Poppler (`pdfinfo`/`pdftoppm`) trong tiến trình con
có timeout; cài `poppler-utils` trên Ubuntu. Trên Linux có `prlimit`, tiến trình
còn bị giới hạn CPU, address space và dung lượng file đầu ra.

```bash
# PDF renderer (Ubuntu/Debian)
sudo apt-get install poppler-utils util-linux

# Worktree backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-web.txt

# Worktree frontend
npm ci --ignore-scripts
npm run build
```

Có thể chạy API trực tiếp trong worktree backend:

```bash
.venv/bin/python -m src.web_api \
  --env-file .env \
  --frontend-dist ../IT3150-3Minh-frontend/dist
```

Hoặc không truyền `--frontend-dist`, chạy `npm run dev` trong worktree frontend
và mở http://127.0.0.1:5173. Vite proxy `/api` về 8080; không cần CORS wildcard.
Các package install scripts bị chặn bởi `.npmrc`; lockfile là nguồn dependency.

## Luồng sử dụng

1. Tạo hoặc chọn kỳ thi. Nhập tên/môn học, thang điểm và điểm đạt.
2. Tải tài liệu tham chiếu PDF/TXT/Markdown và rubric JSON. Tài liệu tham chiếu
   được lưu theo kỳ thi và hiện trạng thái **chưa lập chỉ mục**; chưa có RAG hay
   chấm điểm trong phạm vi demo này. Rubric JSON phải có các câu/tiêu chí với
   tổng điểm khớp thang điểm kỳ thi. Có thể tải file mẫu trong giao diện.
3. Chọn nhiều PDF bài làm. Mỗi file là một sinh viên; stem file được dùng làm
   MSSV (ví dụ `20231234.pdf`), có thể sửa trước khi tạo bài. Mỗi PDF tối đa
   30 MiB/20 trang; một đợt chọn tối đa 20 file và 60 MiB. Trang được render
   theo thứ tự PDF, PDF gốc được giữ để đối chiếu. MSSV trùng trong cùng kỳ thi
   bị báo và không tự ghi đè bài hiện có.
4. Mở bài trong workspace ba cột, chọn sinh viên bên trái và trang ảnh ở giữa;
   bấm **Chạy OCR**. Khi capture đủ trang, chọn **Hiệu chỉnh văn bản**. Bước
   LLM cần `DEEPSEEK_API_KEY`; UI hiển thị tiến độ và văn bản Markdown có thể sửa.
5. Trong cột phải, xem các mục **Đoạn cần đối chiếu với ảnh**. Mỗi mục có lý do
   của LLM và nút **Xem trang N** để mở ảnh ở giữa. Đây là ghi chú trên bản LLM
   ban đầu; sửa văn bản không tự cập nhật ghi chú. Đối chiếu ảnh, lưu nháp hoặc
   **Duyệt văn bản**; đầu ra đã duyệt được lưu thành snapshot bất biến.
6. Nếu capture partial, **Tiếp tục ảnh chưa gửi** không tự gửi lại failed/unknown;
   **Gửi lại ảnh lỗi/chưa rõ** là thao tác retry explicit. Ảnh succeeded giữ nguyên.

PNG/JPEG upload cũ vẫn hoạt động. Giới hạn chung của API là 64 MiB mỗi request;
ảnh gửi OCR hiện vẫn tối đa 15 MiB và 20 triệu pixel. Tài liệu/reference file
tối đa 30 MiB mỗi file.

Workspace hiển thị Markdown sau LLM nên không gắn bbox OCR vào text đã khôi
phục. Chưa xây indexing/retrieval RAG, engine chấm, duyệt điểm hay thống kê;
upload tài liệu chỉ bảo toàn file cho bước nối sau.

## Khi có lỗi

- `OCR_NOT_CONFIGURED`: kiểm biến môi trường ở backend, không nhập key trong browser.
- Colab `/health` trả 404 hoặc OCR HTTP error: mở lại runtime/tunnel, cập nhật URL.
- `JOB_BUSY`: có job active; GET tiến độ, không mở nhiều worker để vượt lock.
- `SOURCE_INVALID`/`SOURCE_HASH_MISMATCH`: giữ run cũ, kiểm artifacts; đừng sửa hash
  hay ảnh để ép resume. Input/model khác cần run mới.
- `STALE_REVISION`: một tab/phiên bản khác đã lưu; tải lại nội dung trước khi lưu tiếp.
- Correction unknown: không tự retry. Nút **Gọi lại DeepSeek** có thể phát sinh
  phí lần nữa nếu provider đã xử lý request cũ nhưng chưa lưu được response.

Khi restart, web đối chiếu các stage đã lưu. Complete capture/restoration hợp lệ
được nhận lại offline; stage chưa rõ kết quả chờ explicit resume/retry. Chưa có
bảo đảm exactly-once ở provider. `review_required` từ DeepSeek được giữ nguyên;
con người duyệt trong artifact riêng, không sửa JSON nguồn.

## Dữ liệu và kiểm chứng

`runtime-web/` (gitignored) giữ SQLite metadata, originals, capture response bytes,
context từng attempt, PDF gốc/trang render, file rubric/tài liệu tham chiếu,
review và published `.md` + sidecar JSON. Snapshot có ID và content hash. Draft
mới không sửa snapshot cũ. Người dùng quản lý lưu trữ local; muốn dọn một demo thì
stop API và sao lưu/di chuyển cả data directory, không xóa riêng file lock khi API chạy.

```bash
# Backend (cần requirements-dev.txt cho pytest/httpx)
.venv/bin/python -m pytest tests/test_web_*.py -q
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json

# Frontend
npm test
npm run build
npm run lint
npm audit
# Chrome thật + API/Poppler/pipeline local; provider OCR/LLM giả lập, không đọc .env
npm run test:browser -- --reporter=line
```

Automated tests dùng provider giả được inject trong test, chạy HTTP localhost thật;
không gọi GPU/DeepSeek trả phí. Evidence và phần chưa kiểm ở
[frontend_ocr_validation.md](frontend_ocr_validation.md).

Kết quả kiểm thử phần kỳ thi/PDF/workspace mới ở
[exam_grading_validation.md](exam_grading_validation.md). Lệnh browser tự build
và chạy API fixture với dữ liệu tạm tại cổng 8765; cần Chrome, Poppler và venv
backend. Có thể đặt `WEB_CHROME`/`WEB_PYTHON` để đổi executable. Không dùng
thư mục dữ liệu hoặc profile Chrome đang sử dụng để chạy bộ kiểm thử này.

Tài liệu chính thức đã đối chiếu: [FastAPI multipart](https://fastapi.tiangolo.com/tutorial/request-forms-and-files/),
[Vite proxy](https://vite.dev/config/server-options#server-proxy),
[Vite migration](https://vite.dev/guide/migration),
[Vitest migration](https://vitest.dev/guide/migration/),
[react-markdown security](https://github.com/remarkjs/react-markdown#security).
