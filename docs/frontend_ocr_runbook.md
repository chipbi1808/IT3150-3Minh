# Chạy demo OCR → RAG → duyệt/chốt điểm

Code tích hợp hiện ở checkout `integration/rag-grading`; nhánh đích dự kiến là
`feature/frontend-ocr-api`. Chỉ dùng hướng dẫn clone nhánh đích bên dưới sau khi
nhánh đó đã nhận bản tích hợp; xem trạng thái bàn giao trong
[rag_integration_validation.md](rag_integration_validation.md).

- `src/`, `requirements-web.txt`: backend Python ở gốc repo.
- `frontend/`: giao diện React, lockfile và test browser.
- `notebooks/ocr_colab_svtr_gpu_run_all.ipynb`: OCR GPU trên Colab, lấy source cùng branch.
- `.env` và `runtime-web/`: cấu hình riêng và dữ liệu local ở gốc repo.

## Cài từ bản clone mới

Branch phải có bản tích hợp trên remote trước khi người khác clone.

Môi trường local được kiểm với Ubuntu/Linux, Python **3.12** và Node
**22.22.3** (yêu cầu Node >=22.12). Máy local không cần GPU; GPU chạy trên Colab.

```bash
git clone --depth 1 --branch feature/frontend-ocr-api https://github.com/chipbi1808/IT3150-3Minh.git IT3150-3Minh-demo
cd IT3150-3Minh-demo
sudo apt-get install python3.12-venv poppler-utils util-linux
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-web.txt
.venv/bin/python -m pip install -r requirements-rag-local-embedding-cpu.txt
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
cp .env.example .env
```

Tiếp theo, chạy notebook Colab theo mục bên dưới. Cần chuẩn bị **export SVTR
inference** tại `MyDrive/models/svtr_viethtr.zip`; file weights không nằm trong
Git. Có thể dùng cache Hunyuan tại `MyDrive/models/hunyuanocr_15.zip`, hoặc để
notebook tải HunyuanOCR Base khi chưa có cache. Cấu trúc ZIP và cách kiểm export
ở [hướng dẫn Colab](ocr_colab_deployment.md#run-all-và-gửi-ảnh-từ-local-qua-api).

Khi Colab báo **API READY**, điền URL `/ocr`, token OCR và key DeepSeek thật
vào `.env` vừa tạo. Giữ `HUNYUAN_OCR_API_TIMEOUT=600` và multipart field `image`.
Sau đó chạy từ gốc repo:

```bash
./scripts/run_web_demo.sh
```

Mở **http://127.0.0.1:8080**. Bản clone mới bắt đầu với kỳ thi demo và chưa có
bài đã upload; tạo kỳ thi, tải rubric/tài liệu/PDF của mình để dùng cùng luồng
giao diện. Khi nâng cấp checkout hiện tại, giữ nguyên `.env` và `runtime-web/`.

## Bật server OCR trên Colab

**[Mở notebook OCR Hunyuan + SVTR GPU trong Google Colab](https://colab.research.google.com/github/chipbi1808/IT3150-3Minh/blob/feature/frontend-ocr-api/notebooks/ocr_colab_svtr_gpu_run_all.ipynb)**

Notebook: [`ocr_colab_svtr_gpu_run_all.ipynb`](../notebooks/ocr_colab_svtr_gpu_run_all.ipynb),
branch `feature/frontend-ocr-api`.

1. Chọn runtime **GPU**. Thêm `OCR_API_KEY` và `NGROK_AUTHTOKEN` trong
   **Colab Secrets**, bật quyền truy cập cho notebook.
2. Chuẩn bị weights trên Drive theo notebook, rồi chọn **Runtime → Run all**.
   Chờ dòng **API READY** và giữ phiên Colab kết nối.
3. Trong `.env` ở gốc repo, đặt `HUNYUAN_OCR_API_URL` bằng URL
   HTTPS kết thúc bằng `/ocr` mà notebook in ra; `HUNYUAN_OCR_API_TOKEN`
   phải trùng giá trị `OCR_API_KEY` trên Colab. Thêm `DEEPSEEK_API_KEY` để
   chạy bước khôi phục văn bản bằng LLM trên máy local.
4. Chạy hoặc khởi động lại demo local theo mục tiếp theo. Nếu chạy lại Colab
   làm đổi tunnel URL, cập nhật `.env` và khởi động lại demo.

Chi tiết weights, Secrets và tunnel:
[hướng dẫn Colab](ocr_colab_deployment.md#run-all-và-gửi-ảnh-từ-local-qua-api).

## Chạy nhanh trên máy hiện tại

Từ gốc repo:

```bash
./scripts/run_web_demo.sh
```

Mở **http://127.0.0.1:8080**. Script dùng `frontend/dist/` đã build và `.venv/` ở gốc repo. Chỉ một API process
được sở hữu data directory. Không thêm `--reload` hoặc nhiều workers.

Script đọc `.env` tại gốc repo bằng python-dotenv,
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

# Gốc repo
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-web.txt

# Frontend trong cùng repo
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
```

Có thể chạy API trực tiếp từ gốc repo:

```bash
.venv/bin/python -m src.web_api \
  --env-file .env \
  --frontend-dist frontend/dist
```

Hoặc không truyền `--frontend-dist`, chạy `npm --prefix frontend run dev` từ gốc repo
và mở http://127.0.0.1:5173. Vite proxy `/api` về 8080; không cần CORS wildcard.
Các package install scripts bị chặn bởi `.npmrc`; lockfile là nguồn dependency.

## Luồng sử dụng

1. Tạo hoặc chọn kỳ thi. Nhập tên/môn học, thang điểm và điểm đạt.
2. Tải tài liệu tham chiếu PDF/TXT/Markdown và rubric JSON. Rubric JSON phải có các câu/tiêu chí với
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
7. Gán các đoạn trên văn bản đã duyệt vào từng câu. Chọn bằng chuột hoặc bàn phím,
   bấm **Thêm đoạn đã chọn**, hoặc **Xác nhận không có bài làm** nếu câu bỏ trống.
   Lưu **mapping revision**; nếu dùng chung đoạn phải xác nhận overlap rõ ràng.
8. Ở trang kỳ thi, bấm **Lập chỉ mục tài liệu** và đợi knowledge snapshot ready.
   Mỗi bản index khóa source hash và cấu hình embedding. PDF scan không có lớp
   text bị báo lỗi; chuyển thành tài liệu có text hoặc Markdown trước khi upload.
9. Mở lại bài, chọn tab **Chấm bài**, bấm **Chạy grading**. Web tìm evidence theo
   từng câu, khóa rubric/mapping/snapshot rồi chấm. Câu no-answer được 0 mà không
   gọi model. Câu thiếu evidence hoặc kết quả không hợp lệ cần review. Mở citation
   để xem quote, hash, vị trí/trang và đúng phiên bản nguồn; **Về ảnh bài làm** giúp
   đối chiếu phần bài được trích. Lịch sử grading run không bị ghi đè.
10. Trong **Duyệt và chốt điểm**, giữ nguyên hoặc sửa điểm theo từng criterion.
    Sửa điểm AI phải có lý do; thiếu kết quả phải retry hoặc chấm thủ công với
    lý do. Xử lý từng issue và ghi chú đối chiếu. Tổng điểm dùng quy tắc decimal
    chính xác, tối đa 4 chữ số thập phân. Bấm **Lưu review**, rồi **Chốt điểm**;
    review draft/issue chưa xử lý/đầu vào cũ không được chốt. Điểm AI và điểm cuối
    được lưu riêng. Xem lịch sử review và chốt sau khi refresh hoặc restart.

PNG/JPEG upload cũ vẫn hoạt động. Giới hạn chung của API là 64 MiB mỗi request;
ảnh gửi OCR hiện vẫn tối đa 15 MiB và 20 triệu pixel. Tài liệu/reference file
tối đa 30 MiB mỗi file.

Workspace hiển thị Markdown sau LLM nên không gắn bbox OCR vào text đã khôi
phục. Thống kê/bảng điểm tổng hợp chưa thuộc bản tích hợp này. Đánh giá độ chính
xác điểm chưa thực hiện vì chưa có bộ điểm giảng viên; người dùng đã chọn hoàn
thiện demo kỹ thuật trước. Không dùng kết quả test provider để kết luận chất lượng.

## Cấu hình RAG và provider chấm

Cài `requirements-rag-local-embedding-cpu.txt` vào venv của web. File này bao gồm
RAG và stack embedding CPU; OCR từ Colab không cần GPU local. Mặc định
`EMBEDDING_MODEL=BAAI/bge-m3`, `EMBEDDING_DEVICE=cpu`. Lần index đầu cần tải model
Hugging Face và có đủ RAM/dung lượng. Giữ nguyên model/chunking trong một snapshot;
đổi cấu hình thì lập index và grading run mới. `requirements-rag.txt` chỉ đủ cho
backend RAG core và tests injected, chưa có embedding local.

Grading dùng DeepSeek JSON Output, `DEEPSEEK_API_KEY` và `DEEPSEEK_MODEL` từ `.env`.
Giới hạn mặc định: 10 provider attempts mỗi grading run, tối đa 2 retry với 429,
90 giây read timeout và 180 giây cho một lời gọi gồm retry; cấu hình chi tiết ở
`.env.example`. Không tự retry network/5xx có kết quả chưa rõ. Mỗi attempt và
fingerprint được lưu trước dispatch; cache không thay thế review bắt buộc.

Tạo index hoặc chấm không phát sinh khi chỉ mở trang/GET/poll. Mỗi lần gọi
grading là một thao tác chủ động. Sau khi đổi tài liệu, mapping, rubric hoặc
cấu hình, run cũ vẫn xem được nhưng stale; người chấm phải dùng đầu vào hiện hành.
Draft OCR chưa publish cũng chặn chấm/chốt mới. Thêm nguồn tham khảo không yêu
cầu gọi OCR hoặc duyệt lại văn bản không thay đổi.

## Khi có lỗi

- `OCR_NOT_CONFIGURED`: kiểm biến môi trường ở backend, không nhập key trong browser.
- Colab `/health` trả 404 hoặc OCR HTTP error: mở lại runtime/tunnel, cập nhật URL.
- `JOB_BUSY`: có job active; GET tiến độ, không mở nhiều worker để vượt lock.
- `SOURCE_INVALID`/`SOURCE_HASH_MISMATCH`: giữ run cũ, kiểm artifacts; đừng sửa hash
  hay ảnh để ép resume. Input/model khác cần run mới.
- `STALE_REVISION`: một tab/phiên bản khác đã lưu; tải lại nội dung trước khi lưu tiếp.
- Correction unknown: không tự retry. Nút **Gọi lại DeepSeek** có thể phát sinh
  phí lần nữa nếu provider đã xử lý request cũ nhưng chưa lưu được response.
- `INDEX_SOURCE_FAILED`: xem nguồn lỗi, kiểm PDF có lớp text và dung lượng. Index
  partial không được quảng bá ready; retry tạo generation mới, giữ history cũ.
- `GRADING_PROVIDER_UNKNOWN_OUTCOME`: chỉ retry câu cần thiết bằng nút **Retry câu N**;
  polling/restart không gọi lại provider. Retry có thể phát sinh thêm phí.
- `GRADING_FAILED`: kiểm key/quota/budget/context; điểm bị thiếu giữ nguyên thiếu,
  không thành 0. Có thể retry hoặc chấm thủ công có lý do ở review.
- `GRADE_REVIEW_REVISION_STALE`: cửa sổ khác đã lưu review mới. Nháp vẫn còn trên UI;
  chọn **Tải review mới nhất** và xác nhận bỏ nháp để đối chiếu rồi sửa tiếp.
- `GRADING_INPUT_STALE`/`GRADING_RESULT_STALE`: tải lại bài, kiểm snapshot/mapping/
  rubric/nguồn/cấu hình. Chỉ chốt review gắn đúng kết quả và đầu vào hiện hành.
- Nguồn lịch sử unavailable: UI không thay quote bằng phiên bản mới. Phục hồi đúng
  artifact/hash từ backup hoặc tạo run mới từ nguồn hiện hành.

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

## Sao lưu và phục hồi

Dừng API trước khi copy để SQLite, Chroma và artifact cùng một thời điểm. Sao lưu
toàn bộ `runtime-web/`, cùng thư mục cache grading được cấu hình trong `.env`
(mặc định `storage/cache/`). Cất `.env` riêng ở nơi bảo mật; không đưa secrets vào
Git. Không chỉ copy SQLite hoặc xóa Chroma khi giữ grading history.

```bash
# Sau khi dừng API; tên thư mục đích phải chưa tồn tại.
cp -a runtime-web runtime-web-backup
cp -a storage/cache grading-cache-backup
```

Phục hồi sang một thư mục mới, giữ nguyên bytes/đường dẫn tương đối; giữ cùng
phiên bản dependency, model, prompt và cấu hình. Chạy thử trên bản copy trước:

```bash
cp -a runtime-web-backup runtime-web-restored
.venv/bin/python -m src.web_api --env-file .env \
  --data-dir runtime-web-restored --frontend-dist frontend/dist
```

Kiểm bài, snapshot, citation, review/finalization history và hash trước khi dùng
bản phục hồi làm thư mục chính. Chỉ chạy một process trên mỗi data directory.
Job đang dispatch khi dừng đột ngột sẽ thành unknown/interrupted; không tự replay.
Nếu đổi model/prompt/config khi nâng cấp, finalization cũ có thể stale dù artifact
còn nguyên; giữ history và tạo run/review mới theo cấu hình hiện hành.

```bash
# Backend (cần requirements-dev.txt cho pytest/httpx)
.venv/bin/python -m pytest tests/test_web_*.py -q
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json

# Frontend
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run lint
npm --prefix frontend audit
# Chrome thật + API/Poppler/pipeline local; provider OCR/LLM giả lập, không đọc .env
npm --prefix frontend run test:browser -- --reporter=line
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
