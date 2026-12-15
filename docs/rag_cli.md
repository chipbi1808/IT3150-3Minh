# IT3150-3Minh

Hệ thống hỗ trợ chấm bài thi viết tay: OCR chuyển bài làm thành `exam.md`, phần này truy xuất tài liệu đã upload (RAG), sinh barem (rubric) và chấm từng câu bằng DeepSeek.

Tài liệu **không gắn sẵn một môn**. Người dùng tạo một bộ tài liệu (collection), upload file vào đó, rồi khi chấm chỉ truy xuất trong collection tương ứng. Giao diện hiện tại là CLI; backend web sau này gọi cùng các hàm trong `src/rag/knowledge_base.py`.

## Yêu cầu

- Python >= 3.11
- API key DeepSeek. File `.env` không commit.
- Cài `requirements-rag.txt` cho Chroma/parser; grading gọi DeepSeek qua HTTP. Nếu cần embedding local, cài riêng `requirements-rag-local-embedding-cpu.txt` trên CPU; với GPU, cài PyTorch wheel theo cấu hình máy trước rồi dùng `requirements-rag-local-embedding.txt`; model `BAAI/bge-m3` cần thêm dung lượng tải và RAM. Máy yếu có thể chọn `intfloat/multilingual-e5-small`.
- PyMuPDF/PyMuPDF4LLM có điều kiện AGPL-3.0 hoặc commercial; xem [ghi chú dependency](rag_integration_validation.md#dependency-boundary) trước khi phân phối.

Chạy lệnh từ **thư mục gốc repo**.

## Cài đặt

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-rag.txt
cp .env.example .env
```

Mở `.env` và điền `DEEPSEEK_API_KEY`.

Cài thêm gói chỉ dùng khi chạy test:

```bash
pip install -r requirements-dev.txt
```

Khi dùng local dense embeddings, cài thêm `pip install -r requirements-rag-local-embedding-cpu.txt`. Lần đầu ingest/retrieve, model embedding mới được tải về máy; test không tải model và không gọi DeepSeek. Vector store lưu trong `storage/chroma` (thư mục này không commit).

## Cấu hình `.env`

Các biến chính (đầy đủ trong `.env.example`):

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DEEPSEEK_API_KEY` | trống | Key dùng cho OCR correction và lệnh `grade`. |
| `DEEPSEEK_MODEL` | `deepseek-flash` | Model chấm, sinh rubric và OCR correction. |
| `DEEPSEEK_TEMPERATURE` | `0` | Nhiệt độ generation cho grading. |
| `DEEPSEEK_MAX_OUTPUT_TOKENS` | `8192` | Trần token đầu ra mỗi request. |
| `DEEPSEEK_MAX_RETRIES` | `2` | Số lần retry tối đa với HTTP status tạm thời; lỗi mạng không tự retry. |
| `DEEPSEEK_MIN_INTERVAL` | `0` | Thời gian tối thiểu giữa request; đặt theo rate limit của tài khoản. |
| `DEEPSEEK_MAX_CALLS` | `10` | Trần số lần thử API trong một process; cache hit không tính. |
| `DEEPSEEK_OFFLINE` | `0` | `1` = chỉ dùng phản hồi đã cache; cache miss thì báo lỗi. |
| `EMBEDDING_MODEL` | `BAAI/bge-m3` | Embedding chạy local. |
| `CHUNKING` | `heading` | Cách cắt mặc định khi tạo collection mới: `heading` hoặc `window`. |
| `TOP_K` | `5` | Số đoạn tài liệu lấy về cho mỗi câu hỏi. |
| `CHROMA_PATH` | `storage/chroma` | Chroma trên đĩa. Mỗi collection người dùng ứng với một collection Chroma. |

Phản hồi DeepSeek được cache trong `storage/cache/llm`; model là một phần của cache key nên đổi provider/model không đọc nhầm kết quả cũ. Rubric cache dùng fingerprint đầu vào; cache cũ không có fingerprint hợp lệ sẽ được tạo lại. Rubric chính thức của web không đi qua generator cache.

## Upload tài liệu

CLI là bước "upload" khi chưa có web.

Định dạng nhận: `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.html`, `.htm`, `.md`, `.markdown`, `.txt`. PDF đọc bằng `pymupdf4llm` (tắt OCR). File scan không có lớp chữ nằm ngoài phạm vi. DOCX / PPTX / XLSX / HTML đọc bằng `markitdown`.

Tên collection: chữ, số, `_` hoặc `-`, dài 1–63 ký tự, ví dụ `ml101`.

Loại tài liệu (`--doc-type`):

- `tai_lieu` (mặc định): bài giảng, giáo trình, slide.
- `dap_an`: đáp án của giảng viên.
- `rubric`: barem có sẵn. Nếu collection đã có `rubric` hoặc `dap_an` khớp câu hỏi, bộ sinh rubric giữ cách chia điểm của giảng viên.

Cùng một file (theo hash nội dung) đã có trong collection thì bị bỏ qua, không nạp trùng.

```bash
# Tạo bộ tài liệu. --chunking heading|window, mặc định lấy từ .env.
python -m src.cli kb create ml101
python -m src.cli kb create ml101 --chunking heading

# Upload file hoặc cả thư mục
python -m src.cli kb add ml101 knowledge/ml_notes_sample.pdf
python -m src.cli kb add ml101 data/benchmark/docs/
python -m src.cli kb add ml101 dap_an.pdf --doc-type dap_an

python -m src.cli kb collections
python -m src.cli kb list ml101

# Xóa một tài liệu (doc_id đủ 16 ký tự, hoặc prefix unique từ 4 ký tự)
python -m src.cli kb delete ml101 <doc_id>

# Xóa cả collection. Bắt buộc --yes.
python -m src.cli kb drop ml101 --yes
```

Xem trước parser, hoặc truy xuất thử:

```bash
python -m src.cli parse knowledge/ml_notes_sample.pdf --out /tmp/notes.md
python -m src.cli retrieve ml101 "Phân biệt supervised và unsupervised learning"
python -m src.cli retrieve ml101 "định nghĩa overfitting" --top-k 3 --full
```

Thêm `--json` vào các lệnh `kb` và `retrieve` để in JSON (tiện nối với script khác).

Hai cách cắt:

- `heading`: cắt theo tiêu đề Markdown, đoạn quá dài mới cắt tiếp theo cửa sổ token.
- `window`: bỏ qua cấu trúc, cửa sổ token cố định (`CHUNK_SIZE=512`, `CHUNK_OVERLAP=64`).

Cách cắt được lưu lúc tạo collection và không đổi sau đó. Đổi embedding thì phải tạo lại collection, vì vector cũ thuộc model cũ.

## Chấm bài

Đầu vào là `exam.md` do phần reconstruction/OCR xuất ra. Format chuẩn: `data/mock/exam_01.md`.

```markdown
# Bài làm

- exam_id: exam_01
- student_id: 2024001
- student_name: Nguyễn Văn An
- collection: ml101
- subject: Nhập môn học máy

## Câu 1

**Đề bài:** ...

**Điểm tối đa:** 4

**Bài làm:**

... phần bài làm đến heading `## ` tiếp theo ...
```

Nhãn không dấu (`De bai`, `Diem toi da`, `Bai lam`) vẫn được nhận. Collection lấy từ dòng `collection:` nếu không truyền `--collection`.

Trước khi chấm, collection phải đã có tài liệu:

```bash
python -m src.cli kb create ml101
python -m src.cli kb add ml101 data/benchmark/docs/ knowledge/ml_notes_sample.pdf
```

Một bài 3 câu, lần đầu (chưa cache) tốn khoảng 6 lần gọi DeepSeek: mỗi câu một lần sinh rubric và một lần chấm. Nâng `DEEPSEEK_MAX_CALLS` (ví dụ `20`) trong `.env` hoặc truyền `--max-calls`.

```bash
python -m src.cli grade --exam data/mock/exam_01.md --out outputs/ --max-calls 20
python -m src.cli grade --exam data/mock/exam_02.md --collection ml101 --out outputs/ --max-calls 20
```

`--max-calls` ở lệnh `grade` mặc định lấy `DEEPSEEK_MAX_CALLS`. Lần chạy lại cùng câu hỏi và cùng bài làm dùng cache, số API calls bằng 0.

Tùy chọn khác:

- `--refresh-rubric`: sinh lại rubric đã cache.
- `--offline`: chỉ dùng cache, không gọi API.
- `--top-k`: số đoạn tài liệu đưa vào prompt.

Kết quả ghi vào `outputs/<exam_id>/`:

- `grading.json`: điểm từng tiêu chí, evidence `chunk_id`, trạng thái, số lần gọi API.
- `feedback.md`: bảng điểm và nhận xét cho sinh viên.

Trạng thái: `ok`, `needs_review` (điểm vượt trần, tổng lệch, hoặc evidence không phải chunk đã truy xuất), `error` (câu đó không chấm được). Bài làm sinh viên được đặt trong thẻ `<bai_lam>`; lệnh trong bài làm không được làm theo.

Luồng chấm một câu: truy xuất top-k trong collection → lấy hoặc sinh rubric → DeepSeek JSON mode trả cấu trúc theo Pydantic schema → validator kiểm tra điểm và evidence.

`data/mock/exam_01.md` là bài đủ ý. `data/mock/exam_02.md` là bản thiếu dấu, giống lỗi OCR. Với collection `ml101` đã nạp tài liệu mẫu, lần chấm đã cache cho:

- exam_01: 10 / 10
- exam_02: 8.75 / 10

Hai bộ kết quả mẫu nằm trong `outputs/exam_01/` và `outputs/exam_02/` (`grading.json`, `feedback.md`). Bảng thí nghiệm nằm trong `outputs/eval/`.

## API cho phần web

Backend chỉ cần:

```python
from src.rag.knowledge_base import KnowledgeBase
from src.pipeline.grading_pipeline import grade_exam

kb = KnowledgeBase()
kb.create_collection("ml101")
kb.add_documents("ml101", ["bai_giang.pdf"], doc_type="tai_lieu")
kb.list_documents("ml101")
kb.retrieve("ml101", "Overfitting là gì?", top_k=5)
grade_exam("outputs/exam.md", collection="ml101", out_dir="outputs/", kb=kb)
```

## Thí nghiệm

Bộ mẫu Machine Learning chỉ dùng để đo, nằm trong `data/benchmark/`:

- 3 tài liệu Markdown tiếng Việt.
- Retrieval: 20 câu hỏi, nhãn theo section Markdown, đo `hit_rate` và `MRR` với k = 1, 3, 5.
- Grading: 30 mẫu, 10 câu × 3 mức (đủ / thiếu / sai), mỗi mẫu có điểm tham chiếu và một bản nhiễu kiểu OCR (mất dấu, dính chữ). Chỉ làm nhiễu phần bài làm.

```bash
python -m src.eval.run_experiments --retrieval
python -m src.eval.run_experiments --grading --cache-dir storage/eval --max-calls 200
python -m src.eval.run_experiments --summarize
```

`--grading` chạy 3 chế độ trên cả bản sạch và bản OCR:

- `no-rag`: không đưa tài liệu, không sinh rubric.
- `rag`: có chunk truy xuất, không sinh rubric.
- `rag-rubric`: có chunk và rubric sinh tự động.

Kết quả ghi vào `outputs/eval/`. Cấu hình grading hiện tại lấy model từ `DEEPSEEK_MODEL`; thí nghiệm lịch sử bên dưới được chạy bằng Gemini `gemini-3.5-flash-lite`, collection `eval_grade`, chunking `heading`, embedding `BAAI/bge-m3`, `top_k=5`.

## Bảng kết quả

Số dưới đây lấy từ `outputs/eval/retrieval_summary.csv` và `outputs/eval/grading_summary.csv`. Quy mô nhỏ, dùng cho báo cáo; không phải đánh giá trên nhiều môn.

### Retrieval (20 câu, LlamaIndex RetrieverEvaluator)

| Chunking | Embedding | Chunks | hit@1 | hit@3 | hit@5 | MRR@1 | MRR@3 | MRR@5 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| heading | BAAI/bge-m3 | 25 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| heading | intfloat/multilingual-e5-small | 25 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| window | BAAI/bge-m3 | 12 | 0.600 | 0.650 | 0.650 | 0.600 | 0.625 | 0.625 |
| window | intfloat/multilingual-e5-small | 12 | 0.500 | 0.650 | 0.650 | 0.500 | 0.567 | 0.567 |

Nhãn đúng gắn theo section Markdown, nên cắt theo `heading` khớp nhãn tốt hơn `window`. Với `heading`, cả bge-m3 và e5-small đều đạt hit@1 = 1 trên 20 câu này. Với `window`, bge-m3 cao hơn e5-small ở k = 1; từ k = 3 hai model bằng nhau về hit rate.

Cấu hình mặc định cho collection mới: `heading` + `BAAI/bge-m3`. Máy yếu có thể dùng e5-small; trên bộ đo này, khi đã cắt `heading`, hai embedding cho cùng kết quả retrieval.

### Grading lịch sử (30 mẫu, Gemini `gemini-3.5-flash-lite`)

Bảng này giữ nguyên evidence của lượt chạy Gemini cũ. Nó không phải kết quả của adapter DeepSeek hiện tại; cần chạy lại bộ dữ liệu và kiểm chứng quality riêng trước khi dùng để đánh giá DeepSeek.

MAE thấp hơn thì sát điểm tham chiếu hơn. `±0.5` là tỉ lệ mẫu lệch không quá 0.5 điểm. `needs_review` = 0 trên cả 6 lượt.

| Chế độ | Bản | MAE | ±0.5 | Pearson | MAE bản sạch vs OCR | ±0.5 sạch vs OCR |
|---|---|---:|---:|---:|---:|---:|
| no-rag | sạch | 0.150 | 0.933 | 0.957 | 0.167 | 0.967 |
| no-rag | OCR | 0.217 | 0.900 | 0.951 | 0.167 | 0.967 |
| rag | sạch | 0.158 | 0.967 | 0.962 | 0.100 | 1.000 |
| rag | OCR | 0.158 | 0.900 | 0.965 | 0.100 | 1.000 |
| rag-rubric | sạch | 0.200 | 0.867 | 0.947 | 0.092 | 1.000 |
| rag-rubric | OCR | 0.258 | 0.833 | 0.932 | 0.092 | 1.000 |

Trên 30 mẫu này:

- `no-rag` và `rag` sát điểm tham chiếu hơn `rag-rubric`. Rubric sinh tự động không làm MAE giảm trên bộ nhỏ này.
- `rag` ổn định nhất khi bài làm bị nhiễu OCR: MAE bản sạch và bản OCR đều 0.158, và điểm hai bản lệch nhau trung bình 0.100.
- Nhiễu OCR làm MAE tăng ở `no-rag` (0.150 → 0.217) và `rag-rubric` (0.200 → 0.258).
- Tương quan Pearson đều trên 0.93. Mọi câu đều `ok`, không bị đánh dấu `needs_review`.

Lượt gọi API trong các file tổng hợp: `no-rag` 31 calls / 30 cache hits; `rag` 67 calls / 0 cache hits; `rag-rubric` 26 calls / 35 cache hits. Cache phụ thuộc lần chạy trước, không phải chỉ số chất lượng chấm.

Chi tiết từng mẫu: `outputs/eval/grading_all.csv`.

## Test

LLM được mock, pytest không gọi DeepSeek và không tải embedding thật.

```bash
python -m pytest
```

## Cấu trúc

```
src/cli.py                 lệnh upload, retrieve, grade
src/rag/                   parser, chunking, KnowledgeBase, Chroma
src/rubric/                sinh và cache rubric
src/grading/               DeepSeek client, prompt, grader, validator
src/pipeline/              đọc exam.md và chạy chấm
src/eval/                  benchmark retrieval và grading
data/mock/                 exam.md mẫu
data/benchmark/            tài liệu ML mẫu và nhãn đo
knowledge/                 chỗ để file người dùng; có PDF smoke test
outputs/eval/              bảng CSV/JSON thí nghiệm
tests/                     pytest, LLM mock
```

## Phạm vi

- PDF scan không có lớp chữ: không đọc được trong bước này. OCR thuộc phần reconstruction.
- Collection phải tồn tại và khớp embedding trước khi `grade`.
- API key, rate limit và billing phụ thuộc cấu hình DeepSeek; giới hạn `DEEPSEEK_MAX_CALLS` trước khi chạy.
- `bge-m3` nặng trên CPU. Đổi `EMBEDDING_MODEL=intfloat/multilingual-e5-small` rồi tạo collection mới.
