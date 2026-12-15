# Bài làm

- exam_id: exam_01
- student_id: 2024001
- student_name: Nguyễn Văn An
- collection: ml101
- subject: Nhập môn học máy

## Câu 1

**Đề bài:** Phân biệt học có giám sát (supervised learning) và học không giám sát (unsupervised learning). Cho một ví dụ cho mỗi loại.

**Điểm tối đa:** 4

**Bài làm:**

Học có giám sát là học từ dữ liệu đã có nhãn. Mô hình nhận cặp (x, y) và học ánh xạ từ đặc trưng sang nhãn. Ví dụ: phân loại email thành spam hoặc không spam.

Học không giám sát dùng dữ liệu không có nhãn. Mục tiêu là tìm cấu trúc ẩn như cụm hoặc thành phần chính. Ví dụ: phân cụm khách hàng theo hành vi mua sắm bằng K-means.

## Câu 2

**Đề bài:** Hồi quy tuyến tính dự đoán giá trị như thế nào? Nêu hàm mất mát thường dùng và cách cập nhật tham số.

**Điểm tối đa:** 3

**Bài làm:**

Hồi quy tuyến tính mô hình hóa đầu ra bằng tổ hợp tuyến tính của đặc trưng: \(\hat{y} = w^\top x + b\). Hàm mất mát phổ biến là MSE, tức trung bình bình phương sai số giữa \(\hat{y}\) và \(y\). Tham số được cập nhật bằng gradient descent theo hướng ngược đạo hàm của MSE.

## Câu 3

**Đề bài:** Overfitting là gì? Nêu hai cách giảm overfitting.

**Điểm tối đa:** 3

**Bài làm:**

Overfitting xảy ra khi mô hình khớp quá sát tập huấn luyện, kể cả nhiễu, nên dự đoán kém trên dữ liệu mới. Hai cách giảm: dùng tập validation để early stopping, và thêm regularization như L2 để phạt trọng số lớn.
