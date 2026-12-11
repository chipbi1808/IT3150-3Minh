# Triển khai OCR demo trên Colab

Dùng `notebooks/deploy_ocr_colab.ipynb` trong GPU runtime sạch. Notebook chỉ điều phối source; tham chiếu thực nghiệm là luồng INLINE_PROMPT_V2 cuối `Hunyoan.ipynb`. Bản thực nghiệm có cell thử cũ không chạy tuần tự đầy đủ; không dùng nó làm server notebook.

1. Bật GPU, kiểm name/compute support. Native BF16 được kiểm với `including_emulation=False`, ghi emulation riêng. T4 dùng FP16 tường minh. Không đổi model/prompt/resize/attention để vượt lỗi mà không có phép thử đối chiếu.
2. Mount Drive, clone repository, checkout branch/revision cần demo. Nếu branch chưa được người dùng công bố, local xuất `git bundle create /tmp/ocr-source.bundle feature/ocr-pipeline-colab`, upload bundle vào `/content/ocr-source.bundle`. Notebook clone remote rồi fetch bundle; không push hoặc merge remote.
3. Trong GPU runtime mới, chỉ cài overlay `requirements-colab.txt` qua `scripts.colab_dependencies`. Chọn USE_SVTR/SVTR_DEVICE/PADDLE_VERSION/PADDLE_INDEX trước cell dependencies. Installer snapshot/constraints foundation → ghi pip check trước (kể cả IPython thiếu Jedi) → dry-run phải giải quyết toàn bộ conflicts/kiểm consumers → cài resolution đã khóa → so before/after → pip check sau → imports/CUDA/Paddle kernel process mới. Không import local requirements, không thay phiên bản foundation hoặc dùng --no-deps. Runtime đã downgrade phải xóa/tạo lại, không chỉ restart kernel. Xem README phần Dependencies trên Colab.
4. Chuẩn bị Drive archives: Hunyuan mặc định `/content/drive/MyDrive/models/hunyuanocr_15.zip`, SVTR `/content/drive/MyDrive/models/svtr_viethtr.zip`. Sửa path theo Drive thực tế. ZIP phải chứa files ở root, không thêm thư mục bao ngoài. SVTR là export hiện có gồm inference.json/pdiparams, dictionary, architecture, validation/dynamic outputs và export_manifest; không dùng training checkpoint trực tiếp cho inference.
5. Helper `python -m scripts.prepare_ocr_colab_weights` kiểm ZIP path traversal, checksum cache và SVTR export contract, không ghi đè cache khác. Nếu Hunyuan chưa có archive, notebook tải Base về runtime; không commit weights/cache/archives lên Git.
6. Cấu hình `OCR_CONFIG`, model paths và `ocr.use_svtr`; lấy `OCR_API_KEY` từ Colab Secrets, không in key. Có thể thêm `NGROK_AUTHTOKEN` nếu bật tunnel. `latex_escape_repair` mặc định strict; guarded là opt-in đã có golden tests cho dollar-math xác định chắc chắn, không sửa mọi backslash.
7. Chạy smoke command nguồn trước server, để process smoke thoát và giải phóng GPU trước khi server load model:

```bash
python -m src.hunyuan_ocr.smoke \
  --config /content/ocr-server.json \
  --image /content/ocr-demo-input.image --output /content/ocr-smoke.json
```

Báo cáo chứa prompt hash, raw/fixed output, precision/native/emulation, token truncation, elapsed time, kích thước ảnh và peak VRAM. Formula separation luôn ghi `requires_human_review`: xem text/formula boxes, phân số, ma trận và hệ phương trình có bị chia mảnh không. Exit 0 chỉ xác nhận generate/parse; exit 2 là parse diagnostic và chặn server. Khi bật SVTR, notebook chạy `src.svtr.verify --device cpu|gpu:0` và yêu cầu parity đạt trước server; không hạ tolerance để vượt lỗi. Paddle candidate mới chưa coi tương thích chỉ vì pip resolve thành công. Không dùng kết quả mock để tick checkpoint model thật.

8. Chạy Uvicorn factory một worker, health polling rồi tùy chọn tunnel demo:

```bash
python -m uvicorn src.ocr_server.app:create_app --factory \
  --host 127.0.0.1 --port 8000 --workers 1
```

Không khởi động bản model thứ hai trong cùng GPU runtime. Health 200 xác nhận startup xong, chưa xác minh độ chính xác OCR. Server startup logs ở `/content/ocr-server.log` chỉ dùng chẩn đoán runtime; không có API key hoặc nội dung bài thi trong application logs mặc định.

9. POST ảnh PNG/JPEG được phép sử dụng qua multipart `image`, Bearer key, timeout client phù hợp (notebook demo 600 giây). Chỉ nhận JSON Document Construct. Base/SVTR predictions và LaTeX/order nguyên trạng; SVTR lỗi riêng region vẫn có Hunyuan/diagnostic. Busy trả 429; đợi job thật hoàn tất mới thử lại. Client timeout không hủy GPU inference. Nếu OOM/kernel treo, dừng/restart runtime; chưa có queue/deadline/supervisor nâng cao.
10. Stop tunnel/server bằng cell cuối; xóa ảnh mẫu và smoke JSON. Server tự dọn workspace ảnh/crops sau mỗi job kể cả lỗi. Không lưu ảnh bài thi lâu dài trên Colab; không lưu notebook output chứa bài thi/secret vào Git. Model cache có thể giữ.

## Evidence cần ghi khi có runtime

Ngay sau T02: model load, prompt hash, raw output, formula separation, native BF16/FP16 và peak VRAM. Ở T17: thêm before/after/constraints/dry-run/pip check/import/kernel/Paddle runtime và package/model/source revisions, hai presets Base/Base+SVTR, reading order/geometry, tiếng Việt/mixed/formula/EXIF/ảnh lớn, load-once/tuần tự/auth/upload/cleanup, timing/VRAM. Thiếu runtime thì checkpoint pending, chưa có số đo hoặc cam kết model thật.

Nguồn API đã đối chiếu: [PyTorch BF16 capability](https://docs.pytorch.org/docs/stable/generated/torch.cuda.is_bf16_supported.html), [Transformers HunYuanVL processor](https://huggingface.co/docs/transformers/model_doc/hunyuan_vl), [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/lifespan/). Tài liệu Transformers hiện khuyến nghị eager như điểm bắt đầu; implementation giữ attention mặc định của notebook đã thành công theo baseline được chấp thuận, chưa tự ép eager/SDPA.
