# Kết quả chấm: exam_02

- Sinh viên: Trần Thị Bình (2024002)
- Tổng điểm: **8.75 / 10**

## Câu 1: 4 / 4

| Tiêu chí | Điểm | Nhận xét |
|---|---|---|
| Nêu được khái niệm học có giám sát (supervised learning): huấn luyện trên dữ liệu đã có nhãn (gồm đặc trưng x và nhãn y, học ánh xạ từ x sang y) | 1 / 1 | Nêu đúng khái niệm học có giám sát là học từ dữ liệu có nhãn. |
| Cho được một ví dụ hợp lý về học có giám sát (ví dụ: phân loại email spam, dự đoán giá nhà, nhận dạng chữ số viết tay) | 1 / 1 | Đưa ra ví dụ hợp lý về học có giám sát là phân loại email spam. |
| Nêu được khái niệm học không giám sát (unsupervised learning): làm việc với dữ liệu không có nhãn, mục tiêu khám phá cấu trúc ẩn (phân cụm, giảm chiều, phát hiện bất thường) | 1 / 1 | Nêu đúng khái niệm học không giám sát làm việc với dữ liệu không cần nhãn. |
| Cho được một ví dụ hợp lý về học không giám sát (ví dụ: K-means phân cụm khách hàng, PCA nén đặc trưng) | 1 / 1 | Đưa ra ví dụ hợp lý về học không giám sát là phân cụm. |

Bài làm ngắn gọn nhưng đã trình bày chính xác và đầy đủ các khái niệm cũng như ví dụ về học có giám sát và học không giám sát theo yêu cầu của barem.

Tài liệu tham khảo:
- ml_notes_sample.pdf, trang 1

## Câu 2: 2.5 / 3

| Tiêu chí | Điểm | Nhận xét |
|---|---|---|
| Nêu được cách hồi quy tuyến tính dự đoán giá trị liên tục bằng tổ hợp tuyến tính (y_hat = w^T x + b). | 1 / 1 | Sinh viên đã nêu được công thức tổ hợp tuyến tính y = wx + b (chấp nhận diễn giải tương đương) để dự đoán giá trị. |
| Nêu được hàm mất mát thường dùng là MSE (trung bình bình phương sai số giữa y_hat và y). | 0.5 / 1 | Sinh viên nêu được hàm mất mát là MSE nhưng chưa giải thích rõ là trung bình bình phương sai số giữa y_hat và y. |
| Nêu được cách cập nhật tham số bằng gradient descent theo hướng ngược đạo hàm của MSE. | 1 / 1 | Sinh viên nêu được cách cập nhật tham số bằng gradient descent. |

Bài làm của bạn khá tốt, đã nắm được công thức dự đoán của hồi quy tuyến tính, tên hàm mất mát (MSE) và phương pháp tối ưu gradient descent. Tuy nhiên, ở ý về hàm mất mát, bạn cần mô tả thêm định nghĩa trung bình bình phương sai số giữa giá trị dự đoán và nhãn thực tế để đạt điểm tối đa.

Tài liệu tham khảo:
- ml_notes_sample.pdf, trang 1

## Câu 3: 2.25 / 3

| Tiêu chí | Điểm | Nhận xét |
|---|---|---|
| Nêu được định nghĩa overfitting: xảy ra khi mô hình khớp quá sát tập huấn luyện, kể cả nhiễu, dẫn đến sai số train thấp nhưng sai số trên dữ liệu mới cao. | 1.5 / 1.5 | Sinh viên đã nêu được định nghĩa cơ bản về overfitting là mô hình học quá tốt trên tập train (học thuộc tập train) nhưng kém trên dữ liệu mới. |
| Nêu được hai cách giảm overfitting (ví dụ: thêm dữ liệu, early stopping, regularization L1/L2, giảm độ phức tạp mô hình, hoặc dropout). | 0.75 / 1.5 | Sinh viên nêu được 1 cách giảm overfitting là thêm dữ liệu, còn cách thứ hai không nhớ nên không đạt trọn vẹn điểm. |

Bài làm của bạn đã trả lời tốt phần định nghĩa overfitting và nêu được một cách giảm overfitting (thêm dữ liệu). Tuy nhiên, bạn còn thiếu ý thứ hai về cách giảm overfitting nên chưa đạt điểm tối đa.

Tài liệu tham khảo:
- ml_notes_sample.pdf, trang 2, mục "3. Đánh giá mô hình và overfitting"
