# Trạng thái đánh giá chất lượng grading

Ngày 15/12/2026, người dùng xác nhận **chưa có bộ điểm chuẩn** và chọn hoàn thiện
demo kỹ thuật trước. Chưa chạy đánh giá model/embedding thật hoặc gọi DeepSeek
trả phí trong lượt triển khai này. Các fake provider và HashEmbedding chỉ kiểm
contract, persistence, retry, nguồn/citation và freshness; không đo độ đúng của điểm.

| Cổng | Trạng thái | Evidence còn thiếu |
|---|---|---|
| T — kỹ thuật | Xem báo cáo integration | Backend/frontend/browser/contracts và ma trận lỗi |
| R — retrieval thật | Chưa đánh giá | Model weights và 20 positive + 5 negative holdout mới, khóa source/locator/hash trước khi chạy |
| Q — điểm model | Chưa đánh giá | 30 câu trả lời mới, rubric và điểm giảng viên; ít nhất 10 mẫu có hai người chấm và xử lý bất đồng |
| Live provider | Chưa chạy | Key/quota, dữ liệu đã khóa và ngân sách thực nghiệm |

Các ngưỡng trong mục 13.6 của kế hoạch là tiêu chí dự kiến, chưa có kết quả đạt:
hit@5 ≥ 0.90 trên positive, negative không được chấp nhận thành evidence có căn cứ;
grading MAE ≤ 0.5/10, ≥90% lệch ≤0.5/10, không mẫu lệch >1/10. Lặp độc lập ba lần
trên 10 mẫu, không cache, dao động max–min ≤0.5/10. Không đổi ngưỡng sau khi xem output.

Khi có bộ mẫu, lưu manifest và artifacts ở
`runtime-web/experiments/rag-grading/<experiment-id>/`, giữ ngoài Git. Mỗi mẫu cần
ID/split, nguồn và hash/locator, văn bản OCR đã duyệt, rubric revision/hash, điểm
giảng viên và provenance/ngày duyệt; phần đồng thuận cần cả hai điểm độc lập và
kết quả adjudication. Không dùng lại benchmark ML cũ hoặc tự tạo điểm giảng viên.

Evaluator có sẵn trên branch RAG là thí nghiệm `no-rag`, `rag`, `rag-rubric` với
benchmark cũ. Chưa nâng cấp runner official-rubric/holdout G20 trong phạm vi demo
kỹ thuật đã chọn; không dùng các metric cũ để tick G20 hoặc Q. Trước lượt đánh giá
tiếp theo cần bổ sung dry-run manifest, chuẩn hóa điểm theo từng câu về thang 10,
denominator toàn tập, coverage/lỗi/needs-review riêng, repeat không cache và audit
attempt budget. Mẫu lỗi/thiếu kết quả không thành 0 và không bị loại khỏi tỷ lệ đạt.

Trong thời gian chưa đánh giá Q, mọi điểm đều là đề xuất. Demo yêu cầu giảng viên
đối chiếu, lưu review và chốt chủ động; không tự chốt hoặc công bố đủ tin cậy cho
chấm thi chính thức. Hướng dẫn vận hành ở [frontend_ocr_runbook.md](frontend_ocr_runbook.md).
