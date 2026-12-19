# Mô hình cơ bản: hồi quy, KNN và cây

Ghi chú về một số mô hình nhập môn. Mỗi mục đứng độc lập để phục vụ truy xuất theo section.

## Hồi quy tuyến tính

Hồi quy tuyến tính (linear regression) mô hình hóa đầu ra liên tục bằng tổ hợp tuyến tính của đặc trưng:

ŷ = wᵀ x + b

trong đó w là vector trọng số, b là hệ số chặn (bias), x là vector đặc trưng. Mô hình giả định quan hệ giữa x và y gần với một siêu phẳng.

Hồi quy tuyến tính phù hợp khi quan hệ gần tuyến tính và cần một đường cơ sở dễ giải thích. Nếu quan hệ cong mạnh thì cần đặc trưng phi tuyến hoặc mô hình khác.

## Hàm mất mát MSE

Hàm mất mát thường dùng cho hồi quy tuyến tính là MSE (mean squared error), trung bình bình phương sai số giữa dự đoán ŷ và giá trị thật y trên n mẫu:

MSE = (1/n) Σ (ŷᵢ − yᵢ)²

MSE phạt nặng các sai số lớn vì bình phương. MAE (mean absolute error) thì lấy trị tuyệt đối nên ít nhạy với ngoại lai hơn. Khi huấn luyện hồi quy, giảm MSE tương đương tìm w và b làm dự đoán sát dữ liệu huấn luyện nhất theo bình phương sai số.

## Gradient descent

Tham số của hồi quy tuyến tính được cập nhật bằng gradient descent: đi ngược hướng đạo hàm của hàm mất mát.

w ← w − η ∂L/∂w
b ← b − η ∂L/∂b

η là tốc độ học (learning rate). η quá lớn dễ phân kỳ; η quá nhỏ thì hội tụ chậm. Gradient descent theo lô dùng toàn bộ tập train mỗi bước; stochastic gradient descent cập nhật theo từng mẫu hoặc mini-batch.

Với MSE và mô hình tuyến tính, đạo hàm có dạng đóng, nên có thể giải trực tiếp bằng phương trình chuẩn. Gradient descent vẫn được dùng khi số đặc trưng lớn hoặc khi mô hình không còn tuyến tính.

## K láng giềng gần nhất

KNN (K-nearest neighbors) phân loại một mẫu mới theo nhãn đa số của K mẫu gần nhất trong không gian đặc trưng. Với hồi quy, KNN lấy trung bình giá trị của K láng giềng.

KNN không học tham số tường minh ở bước huấn luyện: toàn bộ dữ liệu train được giữ lại. Chi phí tính toán nằm ở lúc suy diễn, khi phải đo khoảng cách tới các mẫu đã lưu. Khoảng cách thường dùng là Euclid hoặc cosine; đặc trưng cần được chuẩn hóa nếu thang đo khác nhau.

## Ảnh hưởng của K trong KNN

Giá trị K điều khiển độ mượt của biên quyết định.

- K nhỏ, ví dụ K = 1, nhạy với nhiễu: một mẫu lệch cũng đổi nhãn dự đoán.
- K lớn làm biên mượt hơn, giảm phương sai, nhưng có thể bỏ qua cấu trúc cục bộ và thiên về lớp đa số.

K thường được chọn bằng tập validation, không chọn trên tập test. K lẻ hay được dùng trong phân loại hai lớp để tránh hòa phiếu.

## Cây quyết định

Cây quyết định (decision tree) chia không gian đặc trưng bằng các ngưỡng. Mỗi nút chọn một đặc trưng và một ngưỡng để giảm impurity, ví dụ Gini hoặc entropy trong phân loại, hoặc MSE trong hồi quy.

Ưu điểm: dễ giải thích, xử lý được đặc trưng hỗn hợp, không bắt buộc chuẩn hóa. Nhược điểm: cây sâu dễ overfitting, biên quyết định dạng bậc thang, nhạy với thay đổi nhỏ của dữ liệu.

Cắt tỉa (pruning), giới hạn độ sâu, và yêu cầu số mẫu tối thiểu tại lá là các cách hạn chế cây quá khớp tập train.

## Rừng ngẫu nhiên

Rừng ngẫu nhiên (random forest) huấn luyện nhiều cây quyết định rồi lấy trung bình (hồi quy) hoặc bỏ phiếu (phân loại). Mỗi cây học trên một mẫu bootstrap của tập train và chỉ xét một tập con đặc trưng tại mỗi lần chia.

Việc lấy mẫu và chọn đặc trưng ngẫu nhiên làm các cây ít tương quan hơn. Trung bình nhiều cây giảm phương sai so với một cây đơn, nên random forest thường tổng quát hóa tốt hơn cây quyết định không cắt tỉa.

Random forest khó giải thích hơn một cây, nhưng cho độ quan trọng đặc trưng (feature importance) dựa trên mức giảm impurity trung bình.
