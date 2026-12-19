# Line Classification

Stage `src/line_classification/` đọc một HunyuanOCR run đã hoàn tất, dùng
`hunyuan_content` của từng dòng để bổ sung `label` và `classification`. Chạy
offline, không đọc `.env`, không gọi API và không cần GPU/model weights.

## Rule version 2

Hỗ trợ `$…$`, `$$…$$`, `\(…\)`, `\[…\]`. Scanner đọc từ trái sang phải,
ưu tiên `$$` trước `$`, xử lý cặp escape để xét số backslash chẵn/lẻ.
`\$` là dollar literal, `\\(` không phải delimiter; không sửa escape trong OCR.
Delimiter được xét riêng trong từng dòng; không ghép delimiter qua dòng khác.

| Điều kiện | Label | delimiter_status |
| --- | --- | --- |
| Không có delimiter, kể cả dòng rỗng/whitespace | `text` | `absent` |
| Có vùng toán hợp lệ, bên ngoài không có chữ cái Unicode | `formula` | `valid` |
| Có vùng toán hợp lệ và có chữ cái Unicode bên ngoài | `mixed` | `valid` |
| Delimiter thiếu, sai cặp, lồng nhau hoặc vùng toán rỗng | `mixed` | `invalid` |

Không có `unknown`. Không suy luận công thức từ ký hiệu toán ngoài delimiter,
không kiểm tra cú pháp hoặc ý nghĩa LaTeX bên trong delimiter. Chữ cái được xét
bằng `str.isalpha()` (gồm tiếng Việt và các bảng chữ cái Unicode khác), chỉ trên
phần ngoài mọi vùng toán. Dấu câu, chữ số, whitespace và ký hiệu ngoài delimiter
không làm dòng thành `mixed`; nhiều vùng toán cách nhau bằng các ký tự này vẫn
là `formula`. Nhãn `(II)` có chữ cái nên vẫn là `mixed`, nhãn `1.` thì không.
Chỉ cần một delimiter lỗi thì cả dòng là `mixed`; metadata ghi lỗi đầu tiên.

| Nội dung OCR | Label |
| --- | --- |
| `x^2+2x=0` | `text` |
| `$x=1$` | `formula` |
| `$x=1$.` | `formula` |
| `1. $x=1$` | `formula` |
| `$x$, $y$` | `formula` |
| `(II) $x=1$` | `mixed` |
| `Ta có $x=1$ và $y=2$` | `mixed` |
| `$x=1` | `mixed`, cảnh báo `UNCLOSED_DELIMITER` |
| `\(x\]` | `mixed`, cảnh báo `MISMATCHED_DELIMITER` |
| `$ $` | `mixed`, cảnh báo `EMPTY_MATH_REGION` |

## Interface và metadata

```python
from src.line_classification import classify_content
from src.line_classification.pipeline import run_classification

result = classify_content("$x=1")
# {
#   "label": "mixed",
#   "classification": {
#     "method": "rule_based",
#     "rules_version": "2",
#     "delimiter_status": "invalid",
#     "reason_codes": ["UNCLOSED_DELIMITER"],
#     "warnings": ["UNCLOSED_DELIMITER"]
#   }
# }
```

Các reason code: `NO_MATH_DELIMITERS`, `EMPTY_CONTENT`, `MATH_ONLY`,
`MATH_WITH_SURROUNDING_CONTENT`, `UNCLOSED_DELIMITER`,
`UNEXPECTED_CLOSING_DELIMITER`, `MISMATCHED_DELIMITER`, `NESTED_DELIMITER`,
`EMPTY_MATH_REGION`. `warnings` rỗng khi delimiter absent/valid. Không tạo
confidence, secondary prediction, final content hoặc trạng thái verification.
Giữ các reason code hiện tại: ở rule version 2, `MATH_ONLY` nghĩa là không có
chữ cái ngoài vùng toán, `MATH_WITH_SURROUNDING_CONTENT` nghĩa là có chữ cái.
Version 1 từng xét mọi ký tự ngoài whitespace; các artifact cũ giữ nguyên
version và kết quả cũ. Chạy run mới để áp dụng rule version 2.

Mỗi dòng trong artifact mới giữ nguyên mọi trường OCR, chỉ thêm hai trường
trên. Không trim/normalize Unicode, sửa lỗi OCR, đổi bbox, reading_order hay
crop reference. Không thay đổi response contract HunyuanOCR, canonical schema
v2 hoặc artifact preprocessing/OCR. Metadata nguồn ở cấp trang có
`source_ocr` (run ID, đường dẫn/hash sidecar và status/content_status nguồn);
consumer đọc ảnh, transforms hoặc raw output qua sidecar nguồn nếu cần.

## CLI và artifact

```bash
.venv/bin/python -m src.line_classification \
  --ocr-manifest outputs/hunyuan_ocr/<ocr-run-id>/manifest.json \
  --run-id <classification-run-id>
```

`--artifact-root` mặc định `.`; manifest tương đối được hiểu từ root, manifest
và sidecar phải nằm trong root. Không truyền `--run-id` thì sinh từ UTC timestamp
và UUID. Run ID theo cùng giới hạn của OCR CLI; không ghi đè run có sẵn.

```text
outputs/line_classification/<run-id>/
  started.json
  ocr_manifest.json                # snapshot byte-for-byte manifest nguồn
  page_0001/classification.json     # source_ocr, lines, label_counts, issues
  manifest.json                    # completion, ghi cuối
  failure.json                     # chỉ khi run-level error
```

Stage kiểm version/stage và inventory manifest, hash sidecar, page/run ID,
line count, ID dòng duy nhất, reading_order và metadata bbox/crop cơ bản.
Không đọc lại raw response, ảnh hoặc crop để phân loại; hash ảnh/crop không
được kiểm lại tại stage này. Provenance nối về OCR artifact nguồn.
Manifest mới giữ đường dẫn/hash manifest nguồn, snapshot, hash từng sidecar
classification và thống kê ba nhãn ở cấp trang/run.

Giữ status và issues từ OCR: trang source failed vẫn failed, no-content không
tạo dòng giả, review_required không tự được chấp nhận. Delimiter lỗi chỉ thêm
cảnh báo trong metadata dòng, **không tự nâng status trang**. Nhãn mixed cũng
chưa đồng nghĩa với chấp nhận/unverified của giai đoạn verification tương lai.

Manifest không hợp lệ bị từ chối trước khi tạo run. Sidecar hỏng/mất, sai hash
hoặc không khớp manifest làm trang failed với `CLASSIFICATION_INPUT_ERROR`,
không tạo dự đoán cho trang đó; các trang còn lại vẫn chạy. Lỗi ghi artifact
không publish completion manifest. CLI trả `0` khi success, `2` khi có review
và không failure, `1` khi có failure hoặc input/IO error.

## Kiểm thử

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/test_line_classification.py -q
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
```

Test rule kiểm delimiter/escape, nhiều vùng toán, dấu câu/số thứ tự và lỗi
delimiter. Integration dùng preprocessing thật và mock OCR để kiểm nội dung
nguyên vẹn, source immutable, provenance/hash, batch partial failure,
no-content/review, CLI offline và output bị gián đoạn. Không đánh giá OCR
accuracy hoặc benchmark độ chính xác classification trên dữ liệu gán nhãn.
