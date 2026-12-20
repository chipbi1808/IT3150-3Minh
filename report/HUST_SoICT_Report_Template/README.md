# Mẫu báo cáo HUST / SoICT

Tải nguyên tệp ZIP lên Overleaf bằng New Project → Upload Project.
Chọn main.tex làm tài liệu chính và pdfLaTeX làm trình biên dịch.
Trên máy cá nhân, giải nén và chạy lệnh sau ba lần tại thư mục chứa main.tex
với TeX Live đầy đủ để cập nhật mục lục và tham chiếu.

    pdflatex -interaction=nonstopmode -halt-on-error main.tex

## Đổi thông tin bìa

1. Sửa metadata.tex để thay tên môn, đề tài, sinh viên, giảng viên và thời gian.
   ProjectAuthors là danh sách tác giả trong thuộc tính PDF. Để trống nội dung
   của ProjectSubtitle nếu đề tài không có phụ đề.
2. Giữ nguyên đường dẫn report_assets/logo-soict-hust-1-1.png. Tệp cover.tex
   điều khiển cỡ chữ, lề riêng của bìa và khoảng cách giữa các khối.
3. Mẫu mặc định có bốn người. Nếu làm một mình, thay toàn bộ định nghĩa
   ProjectMembers bằng dòng sau.

       \newcommand{\ProjectMembers}{\member{Full Name}{000000001}\par}

   Nhóm hai người chỉ giữ hàng đầu tiên, bỏ membergap và hàng thứ hai.
   Nhóm ba người giữ membergap và thay hàng thứ hai bằng một member căn giữa.

       \newcommand{\ProjectMembers}{%
         \memberrow{{First Name}{000000001}}{{Second Name}{000000002}}
         \membergap
         \member{Third Name}{000000003}\par}

## Viết nội dung

- Thay nội dung mẫu trong abstract.tex và từng chương. Thêm hoặc bớt chương
  bằng lệnh \input trong main.tex. Mở dấu % ở các danh mục hình, bảng và
  thuật toán nếu cần. Cập nhật trích dẫn trong references.tex.
- Mẫu dùng tiếng Anh. Với cụm từ tiếng Việt có dấu, dùng \vi{Đại học Bách khoa Hà Nội}.
  Giữ ProjectAuthors và các trường siêu dữ liệu PDF ở dạng văn bản thuần.
- Đặt ảnh trong report_assets. Ví dụ hình ở methods.tex và bảng ở results.tex.
  Dùng \&, \%, \_ cho ký tự đặc biệt. Kiểm tra lại bìa nếu tiêu đề dài nhiều dòng.
