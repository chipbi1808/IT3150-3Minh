"""Create a small Vietnamese ML notes PDF used by the day-1 smoke test."""

from __future__ import annotations

from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "knowledge" / "ml_notes_sample.pdf"
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")

PAGES = [
    """Nhập môn học máy — ghi chú mẫu cho kiểm tra RAG

1. Học có giám sát và học không giám sát

Học có giám sát (supervised learning) huấn luyện mô hình trên dữ liệu đã có nhãn.
Mỗi mẫu gồm đặc trưng x và nhãn y. Mô hình học ánh xạ từ x sang y.
Ví dụ: phân loại email spam, dự đoán giá nhà, nhận dạng chữ số viết tay.

Học không giám sát (unsupervised learning) làm việc với dữ liệu không có nhãn.
Mục tiêu là khám phá cấu trúc ẩn: phân cụm, giảm chiều, phát hiện bất thường.
Ví dụ: K-means phân cụm khách hàng, PCA nén đặc trưng.

2. Hồi quy tuyến tính

Hồi quy tuyến tính dự đoán giá trị liên tục bằng tổ hợp tuyến tính:
y_hat = w^T x + b.
Hàm mất mát thường dùng là MSE, trung bình bình phương sai số giữa y_hat và y.
Tham số được cập nhật bằng gradient descent theo hướng ngược đạo hàm của MSE.
""",
    """3. Đánh giá mô hình và overfitting

Overfitting xảy ra khi mô hình khớp quá sát tập huấn luyện, kể cả nhiễu,
nên sai số train thấp nhưng sai số trên dữ liệu mới cao.
Cách giảm overfitting: thêm dữ liệu, early stopping theo tập validation,
regularization L1/L2, giảm độ phức tạp mô hình, dropout với mạng nơ-ron.

Underfitting xảy ra khi mô hình quá đơn giản, không học được quan hệ trong dữ liệu.
Tập train, validation và test phải tách biệt. Không dùng tập test để chọn siêu tham số.

4. K-láng giềng gần nhất (KNN)

KNN phân loại một mẫu mới theo nhãn đa số của K mẫu gần nhất trong không gian đặc trưng.
KNN không học tham số tường minh; chi phí nằm ở lúc suy diễn.
K nhỏ dễ nhiễu; K lớn làm biên quyết định mượt hơn nhưng có thể bỏ qua cấu trúc cục bộ.
""",
]


def main() -> None:
    if not FONT.is_file():
        raise FileNotFoundError(f"Missing font: {FONT}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    fontname = "dejavu"
    for text in PAGES:
        page = doc.new_page(width=595, height=842)
        page.insert_font(fontname=fontname, fontfile=str(FONT))
        rect = pymupdf.Rect(48, 48, 547, 794)
        page.insert_textbox(rect, text, fontname=fontname, fontsize=11, align=0)
    doc.save(OUT)
    doc.close()
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
