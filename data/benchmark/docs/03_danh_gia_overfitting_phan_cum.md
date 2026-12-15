# Đánh giá mô hình, overfitting và học không giám sát

Ghi chú về cách chia dữ liệu, hiện tượng khớp quá mức, regularization, K-means và PCA.

## Tập train validation test

Tập huấn luyện (train) dùng để cập nhật tham số. Tập validation dùng để chọn siêu tham số và quyết định dừng sớm. Tập kiểm tra (test) chỉ dùng một lần cuối để ước lượng hiệu năng trên dữ liệu mới.

Ba tập phải tách biệt. Không dùng tập test để chọn siêu tham số, chọn K, hay chọn epoch, vì như vậy kết quả test bị rò rỉ thông tin và không còn là ước lượng độc lập.

Nếu dữ liệu ít, dùng k-fold cross-validation trên phần train+validation, giữ test riêng. Với dữ liệu theo thời gian, không xáo trộn ngẫu nhiên mà chia theo mốc thời gian.

## Overfitting

Overfitting xảy ra khi mô hình khớp quá sát tập huấn luyện, kể cả nhiễu, nên sai số train thấp nhưng sai số trên dữ liệu mới cao. Mô hình quá phức tạp so với lượng dữ liệu là nguyên nhân thường gặp.

Dấu hiệu: khoảng cách lớn giữa điểm train và điểm validation; đường học tập cho thấy validation xấu đi trong khi train vẫn tốt lên.

## Cách giảm overfitting

Một số cách giảm overfitting:

- Thêm dữ liệu hoặc tăng cường dữ liệu (data augmentation) khi phù hợp.
- Early stopping theo tập validation: dừng khi sai số validation không cải thiện.
- Regularization L1 hoặc L2 để phạt trọng số lớn.
- Giảm độ phức tạp mô hình: cây nông hơn, ít đặc trưng hơn, mạng nhỏ hơn.
- Dropout với mạng nơ-ron: tắt ngẫu nhiên một phần nơ-ron khi huấn luyện.

Nên theo dõi cả train và validation; chỉ nhìn sai số train sẽ không phát hiện overfitting.

## Underfitting

Underfitting xảy ra khi mô hình quá đơn giản, không học được quan hệ trong dữ liệu. Sai số train đã cao và sai số validation cũng cao.

Cách xử lý: thêm đặc trưng, tăng độ phức tạp mô hình, huấn luyện lâu hơn nếu chưa hội tụ, giảm regularization quá mạnh. Underfitting và overfitting là hai phía của cùng bài toán cân bằng bias–variance.

## Regularization L1 L2

Regularization thêm một số hạng phạt vào hàm mất mát để mô hình không dựa quá mức vào trọng số lớn.

- L2 (ridge): phạt tổng bình phương trọng số. Trọng số bị co về gần 0 nhưng thường không đúng bằng 0.
- L1 (lasso): phạt tổng trị tuyệt đối trọng số. Một số trọng số có thể về đúng 0, tương đương chọn đặc trưng.

Hệ số regularization λ càng lớn thì phạt càng mạnh. λ được chọn trên tập validation. Regularization không thay thế việc tách tập test.

## Precision recall và F1

Với phân loại, accuracy chưa đủ khi lớp mất cân bằng.

- Precision = TP / (TP + FP): trong các mẫu mô hình báo dương, bao nhiêu mẫu thật sự dương.
- Recall = TP / (TP + FN): trong các mẫu dương thật, mô hình bắt được bao nhiêu.
- F1 là trung bình điều hòa của precision và recall, hữu ích khi cần cân bằng hai đại lượng.

Ngưỡng quyết định ảnh hưởng precision và recall theo hướng ngược nhau. Bài toán phát hiện bệnh thường ưu tiên recall; lọc thư rác có thể ưu tiên precision để giảm báo động giả.

## K-means

K-means phân cụm dữ liệu không nhãn thành K cụm. Mỗi cụm có một tâm (centroid). Thuật toán lặp hai bước:

1. Gán mỗi mẫu cho tâm gần nhất.
2. Cập nhật mỗi tâm bằng trung bình các mẫu thuộc cụm đó.

Dừng khi phân hoạch không đổi hoặc đạt số vòng tối đa. Kết quả phụ thuộc khởi tạo tâm; nên chạy nhiều lần hoặc dùng k-means++. K được chọn bằng elbow, silhouette, hoặc kiến thức miền.

K-means giả định cụm gần dạng cầu và nhạy với thang đo đặc trưng, nên thường chuẩn hóa trước khi chạy. Mẫu ngoại lai có thể kéo tâm lệch.

## PCA

PCA (principal component analysis) giảm chiều dữ liệu bằng các thành phần chính: các hướng có phương sai lớn nhất, đôi một trực giao. Chiếu dữ liệu xuống vài thành phần đầu giữ phần lớn phương sai với ít chiều hơn.

PCA dùng để nén đặc trưng, khử tương quan tuyến tính, và trực quan hóa hai hoặc ba chiều. PCA là phương pháp không giám sát: không dùng nhãn khi tìm thành phần chính.

Trước PCA nên chuẩn hóa đặc trưng nếu thang đo khác nhau. Số thành phần giữ lại chọn theo tỷ lệ phương sai giải thích được, hoặc theo hiệu năng bài toán phía sau trên tập validation.
