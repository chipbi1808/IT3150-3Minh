# OCR Pipeline — Base + SVTR và Colab server

```text
Image → Preprocessing → resize Hunyuan riêng → HunyuanOCR Base
      → strict/guarded JSON parser → classification/crop
          text/mixed: SVTR tùy chọn trên toàn bộ crop dòng
          formula: Hunyuan nguyên trạng, SVTR null
      → Document Construct V1 preserve_predictions → JSON
```

`src/ocr_pipeline/OCRPipeline` ghép các runner/manifest đã có, không viết lại preprocessing, classification, SVTR hoặc Construct. `LocalHunyuanOCRClient` triển khai `OCRClient`, giữ remote/mock/recording cũ. Model được load tại init và dùng lại; SVTR off không load Paddle/weights. Khởi tạo/config lỗi fail rõ. Lỗi recognition SVTR riêng region lưu null/diagnostic và giữ document với warning; upstream Hunyuan/parser lỗi thì trả PipelineError có raw diagnostic, không dựng tài liệu giả rỗng.

Baseline bắt buộc từ `notebooks/Hunyoan.ipynb`: Transformers 5.13.0, PIL backend, default attention, INLINE_PROMPT_V2 tiếng Trung, max pixels=1048576/max side=1600, max tokens=4096, no sampling, penalty 1.08, cache=True. Auto precision kiểm `is_bf16_supported(including_emulation=False)`; BF16 emulation không đủ. FP16 tường minh cho T4 được hỗ trợ. LoRA không tự load.

Preprocessing giữ ảnh chất lượng cao; ảnh nhỏ chỉ dành model Hunyuan. Bbox normalized 0–1000 quy đổi theo kích thước/frame thực và rounding floor-min/ceil-max. Mỗi trang giữ transforms ảnh gốc/preprocessing; metadata generation lưu original/inference size. Mỗi line có bbox normalized/pixel, source polygon/enclosing bbox để ánh xạ ngược khi có xoay. Crop lấy trên ảnh preprocessing, không bị hạ chất lượng theo model resize.

Strict JSON kiểm raw/decoded math, geometry, fences và token truncation. Guarded repair opt-in chỉ xử lý lỗi escaping đã có golden cases trong text dollar-math; giữ raw/fixed/events, từ chối mơ hồ. Classification dùng ba nhãn và delimiter rules hiện có, không dùng rule hai nhãn thử nghiệm của notebook. Không đoán crop text bên trong mixed từ character offsets. Kiểm nghiệm thật phân số/ma trận/hệ phương trình vẫn pending ở Colab.

Construct giữ `pages[].lines[]`, IDs/order/bbox/crop hashes, transforms/provenance/inventory, predictions riêng. Policy mới `preserve_predictions` chọn Hunyuan provisional, không tự công nhận model nào đúng. Legacy API/CLI giữ policy cũ, artifact thiếu selection_policy vẫn theo legacy. Cả schema và semantic validator kiểm policy. Không có correction, LLM, MFR/MFD/DB++ trong luồng mới; MFR legacy chỉ import khi được yêu cầu ghép benchmark.

`pipeline` metadata ở document root chứa model descriptors, config hash, stage timings và artifact lifetime. Server dọn workspace tạm sau khi lấy JSON, kể cả lỗi. Reference crop trong JSON có thể đã hết hạn và không tải ảnh được; không trả crop bytes. Raw OCR có thể chứa nội dung bài thi nên chỉ nằm trong response hoặc diagnostic opt-in, không application log mặc định. CLI giữ artifacts khi người dùng chọn; `document.json` là nguồn có cấu trúc, MD/TXT legacy chỉ để xuất bản nháp.

FastAPI parent giữ auth/upload/lock và một OCR process load-once; OCR child giữ Hunyuan và SVTR worker hiện có. Socketpair JSON có version/ID/size bound dùng codec chung, không pickle. Python API/CLI vẫn in-process. Parent không load Torch/Paddle và child không nhận API/tunnel secrets. Job deadline 480 s, startup/recovery 360 s, cleanup 5 s; timeout/crash/OOM kết thúc/reap process và SVTR đã đăng ký PID/start time trước khi tối đa một reload. Không tự retry ảnh, không nhả slot trước khi cleanup xác nhận. Cleanup/recovery fail thì unavailable; workspace có marker chỉ được dọn khi owned và process đã dừng. Driver lỗi nặng vẫn có thể cần runtime mới.

`/health.status` giữ `ready`/`not_ready`, thêm `activity=idle|busy|recovering|unavailable`, `degraded`, reason code và readiness từng model. SVTR chết vẫn giữ Hunyuan và HTTP 200/degraded nếu còn phục vụ; recovering/unavailable trả 503. Health đọc lifecycle/PID đã đăng ký, không thử inference GPU. HTTP 200 không đồng nghĩa idle. `/ocr` success giữ nguyên Construct; busy429, unavailable503, deadline504 và errors có envelope cũ. Client timeout không tự kết thúc job; unknown outcome không được retry mù.

Colab notebook chỉ mount/cache/clone/config/start/tunnel/check. Git bundle hỗ trợ source feature chưa push; weights nằm ngoài Git. Server dependencies tách legacy MFR để không xung đột Transformers. Early GPU smoke và T17 pending cho đến khi có runtime và evidence thực.

Hai ablation presets: `base`, `base_svtr`, cùng Hunyuan baseline; chưa có benchmark metric chất lượng nếu thiếu ground truth. RAG, grading và frontend chưa triển khai. Correction local bên dưới không là một preset OCR hoặc stage trong server.

## Correction local và xuất đề nhiều ảnh

```text
Các JSON Document Construct từ notebook
  + exam-input.json (document_id, page_index toàn đề, source JSON/page ID)
  → llm_correction.inputs: kiểm schema/inventory, chọn construct.selected_content
  → protection: scan math toàn trang, mở word spans, giữ ledger literal local
  → client: DeepSeek JSON edits theo span ID, giới hạn/timeouts/no retry
  → pipeline: validate edits, reconstruction, fallback batch, corrected.json
  → document_export: revalidate vùng bất biến, sort trang/dòng, một document.md
```

Module `src/llm_correction/` chạy sau khi nhận JSON, không ghi lại raw predictions,
policy hoặc export ranges Construct. Schema mới là
`schemas/corrected_document.schema.json`: giữ source refs, label, original,
content, trạng thái và warnings; không đưa metadata GPU/crop vào output gọn.
Thứ tự toàn đề do manifest khai báo, vì mỗi API request riêng có thể cùng trả
`page_index=1` và ID dòng giống nhau. Renderer chỉ cần JSON correction, không
đọc lại ảnh hoặc JSON nguồn và không import HTTP client/model runtime.

Spans chữ chỉ gồm chữ Latin Unicode và combining marks. Số, math, layout và
span mơ hồ không mở cho sửa; thay đổi chỉ được dựng từ ledger gốc. Delimiter
math lỗi giữ nguyên trang; toán không delimiter mơ hồ giữ nguyên dòng. API lỗi
hoặc edits sai rollback toàn batch; auth lỗi ngừng các batch tiếp theo. Output
không tự trở thành human-verified; guard không chứng minh mọi sửa chữ đúng nghĩa.

Helper `llm_correction.capture` dành cho notebook chỉ upload ảnh theo thứ tự
tường minh và lưu response bytes/manifest; không gọi DeepSeek trên Colab.
File output dùng writer atomic/no-overwrite chung tại `src/contracts/io.py`.
[Chi tiết sử dụng](deepseek_document.md) và
[evidence](deepseek_document_validation.md) tách kiểm chứng offline với API thật.

## Capture có thể tiếp tục

`capture_exam_run()` lưu inventory có schema version/hash/thứ tự và trạng thái từng ảnh vào `exam-progress.json`, ghi response atomic trước progress. Lỗi ảnh giữ mọi JSON thành công và tiếp tục ảnh sau; auth/disk/server không phục hồi thì block. Resume opt-in kiểm marker/input/hash/model-config identity, khóa độc quyền và nhận orphan response đã commit. Chỉ `complete` có manifest `exam-input.json`; DeepSeek/export giữ guard đủ bài. Lost response thành `unknown_outcome`, không tự gửi lại; 429/503 chỉ retry khi code xác nhận chưa nhận job, chờ có tổng budget600 s/ảnh. Capture không có đảm bảo exactly-once xuyên đứt mạng hoặc runtime Colab bị xóa.

Normalizer quét trực tiếp row.text, hỗ trợ bốn delimiter, không tra tên macro; run chẵn đã encode không đổi. JSON quote/slash/Unicode và standalone n/r/t giữ nghĩa JSON; standalone b/f, run lẻ mơ hồ, delimiter hỏng và output truncated vẫn fail. Raw và offset gốc được bảo toàn, không thay prompt/model.

Normalization có tính idempotent: fixed output chạy lại không thêm backslash/events. Event offset tính bằng ký tự trên raw gốc, gồm fence/khoảng trắng; raw/fixed/events đi qua artifacts tới Construct. Unicode JSON `\uXXXX` hợp lệ được ưu tiên kể cả khi trùng tên macro, HT/LF/CR được phép trong math. Không suy ra ý định LaTeX từ encoding mơ hồ; xem bảng quyết định trong [plan](../tasks/plan.md).
