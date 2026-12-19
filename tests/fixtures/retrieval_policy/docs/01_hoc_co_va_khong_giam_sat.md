# Học có giám sát và học không giám sát

Ghi chú nhập môn học máy, dùng làm tài liệu mẫu cho benchmark. Không gắn vào mã nguồn của hệ thống.

## Học máy là gì

Học máy (machine learning) là nhóm phương pháp để máy tính học quy luật từ dữ liệu thay vì được lập trình tường minh từng bước. Một bài toán học máy thường có dữ liệu đầu vào, một mô hình có tham số, và một mục tiêu học được đo bằng hàm mất mát hoặc tiêu chí đánh giá.

Dữ liệu được tách thành đặc trưng (feature) và, khi có, nhãn (label). Chất lượng dữ liệu, cách chia tập và cách đánh giá quyết định mô hình có dùng được trên dữ liệu mới hay không.

## Học có giám sát

Học có giám sát (supervised learning) huấn luyện mô hình trên các cặp (x, y), trong đó x là đặc trưng và y là nhãn đã biết. Mục tiêu là học ánh xạ từ x sang y để dự đoán nhãn cho mẫu mới.

Hai họ bài toán chính:

- Phân loại (classification): nhãn là lớp rời rạc, ví dụ email spam hoặc không spam, chữ số viết tay 0–9.
- Hồi quy (regression): nhãn là giá trị liên tục, ví dụ giá nhà, nhiệt độ ngày mai.

Ví dụ điển hình: phân loại email thành spam hoặc không spam dựa trên từ khóa và người gửi; dự đoán giá nhà từ diện tích, số phòng và vị trí.

## Học không giám sát

Học không giám sát (unsupervised learning) làm việc với dữ liệu không có nhãn. Mô hình không học ánh xạ sang một đáp án có sẵn mà tìm cấu trúc ẩn trong dữ liệu.

Các nhiệm vụ thường gặp:

- Phân cụm (clustering): gom các mẫu giống nhau, ví dụ phân nhóm khách hàng theo hành vi mua sắm.
- Giảm chiều (dimensionality reduction): nén đặc trưng mà vẫn giữ phần lớn thông tin.
- Phát hiện bất thường (anomaly detection): tìm mẫu lệch khỏi phần đông.

Ví dụ: chạy K-means để phân cụm khách hàng; dùng PCA để giảm số chiều trước khi trực quan hóa.

## Phân biệt supervised và unsupervised

Điểm khác biệt cốt lõi là có hay không có nhãn y trong lúc học.

- Supervised learning cần nhãn, học dự đoán y, đánh giá được bằng sai số so với nhãn thật.
- Unsupervised learning không cần nhãn, học cấu trúc của x, đánh giá thường dựa trên độ chặt của cụm hoặc lượng thông tin giữ lại.

Nếu bài toán có nhãn đáng tin cậy thì supervised learning thường cho dự đoán trực tiếp hơn. Nếu chưa có nhãn hoặc muốn khám phá dữ liệu thì unsupervised learning phù hợp hơn.

## Học bán giám sát

Học bán giám sát (semi-supervised learning) dùng một phần nhỏ dữ liệu có nhãn và một phần lớn dữ liệu không nhãn. Cách này hữu ích khi gắn nhãn tốn kém, ví dụ ảnh y khoa chỉ một phần được bác sĩ chú thích.

Mô hình tận dụng phân bố của dữ liệu không nhãn để học biểu diễn tốt hơn, rồi dùng phần có nhãn để gắn bài toán vào lớp hoặc giá trị cần dự đoán.

## Phân loại và hồi quy

Cả phân loại và hồi quy đều thuộc học có giám sát, nhưng đầu ra khác nhau.

- Phân loại trả về lớp hoặc xác suất thuộc từng lớp. Ví dụ: chẩn đoán khối u lành hay ác.
- Hồi quy trả về một số thực. Ví dụ: dự đoán doanh số tuần tới.

Không dùng cùng một hàm mất mát cho hai họ bài toán: phân loại thường dùng cross-entropy; hồi quy thường dùng MSE hoặc MAE.

## Ví dụ ứng dụng

Một số ví dụ gắn với từng loại học:

- Supervised, phân loại: lọc thư rác, nhận dạng chữ viết tay, phát hiện giao dịch gian lận khi đã có nhãn lịch sử.
- Supervised, hồi quy: dự đoán giá nhà, ước lượng thời gian giao hàng.
- Unsupervised, phân cụm: nhóm khách hàng, nhóm văn bản theo chủ đề chưa biết trước.
- Unsupervised, giảm chiều: nén ảnh đặc trưng, vẽ dữ liệu hai chiều từ hàng trăm cột.

Khi thiết kế hệ thống, cần xác định rõ bài toán có nhãn hay không trước khi chọn thuật toán.
