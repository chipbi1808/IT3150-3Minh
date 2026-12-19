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

FastAPI chỉ wrapper: lifespan load một pipeline, GET /health readiness/device, POST /ocr upload có Bearer environment key, byte/pixel/format limits và error JSON. Request body được chặn trước multipart spooling. Một worker/một lock đặt bên trong công việc inference; caller timeout không giải phóng slot sớm. Busy 429, không scheduler, queue deadlines hoặc degraded state machine. Không hủy CUDA job bằng timeout HTTP. OOM/treo cần restart runtime demo.

Colab notebook chỉ mount/cache/clone/config/start/tunnel/check. Git bundle hỗ trợ source feature chưa push; weights nằm ngoài Git. Server dependencies tách legacy MFR để không xung đột Transformers. Early GPU smoke và T17 pending cho đến khi có runtime và evidence thực.

Hai ablation presets: `base`, `base_svtr`, cùng Hunyuan baseline; chưa có benchmark metric chất lượng nếu thiếu ground truth. LLM Correction, RAG, grading và frontend thuộc giai đoạn/branch khác.
