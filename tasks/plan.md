# Kế hoạch sửa lỗi metadata OCR sau review

Ngày cập nhật: 2026-12-03. Nguồn: 6 lỗi và lỗ hổng test đã tái hiện trong review của phiên làm việc này; đối chiếu [contract](../docs/metadata_contract.md), `src/contracts/validators.py`, `src/contracts/migrate_v1.py` và tests hiện hành.

Trạng thái: **đã triển khai T1–T7 sau khi người dùng yêu cầu “Do it”**. Checklist cũ vẫn được giữ trong [todo.md](todo.md); phần evidence mới ghi kết quả từng bước và kiểm chứng cuối: 51 tests, 60 subtests pass, 7/7 mutations bị bắt.

## Goal

Khắc phục sai lệch snapshot approval, điều kiện chạy stage, reading order, coordinate frame của mask và migration; bổ sung regression tests chứng minh các lỗi bị chặn đúng nguyên nhân.

## Scope / out of scope

Trong phạm vi: validator, importer một chiều, tests, tài liệu contract và README liên quan. Giữ tên file/module/API không có hậu tố phiên bản, bundle dùng `schema_version: 2`; không khôi phục runtime version 1.

Ngoài phạm vi: chạy model, xử lý pixel, grading, phân quyền backend, queue/database, đổi dependency, commit/push/deploy và refactor không phục vụ các lỗi trên. Không tạo cơ chế approval mới.

## Current behavior (baseline trước sửa)

| ID | Lỗi đã tái hiện | Kết quả hiện tại | Kết quả cần đạt |
| --- | --- | --- | --- |
| F1 / P1 | Approval snapshot mới trỏ correction snapshot cũ | Currentness helper chấp nhận | Từ chối approval lệch snapshot của nội dung được duyệt |
| F2 / P1 | MFD/masking `not_run`, OCR/reconstruction vẫn `success` | Bundle hợp lệ | Chặn chạy stage sau khi thiếu điều kiện tiên quyết |
| F3 / P1 | Đảo items `text → formula → text` | Đủ refs nên vẫn hợp lệ | Kiểm thứ tự text segments và line theo contract |
| F4 / P1 | Mảng legacy pages đảo nhưng `page_index` đúng | Importer gán index theo vị trí mảng | Giữ mapping page ID–index và thứ tự đọc nguồn |
| F5 / P1 | Legacy page `failed` | Ảnh thành `ready`, preprocessing `success` | Không biến lỗi thành thành công; giữ failure/review đúng bằng chứng |
| F6 / P2 | Masked transform dịch 100 px | Bundle vẫn hợp lệ | Masked giữ frame nguồn và transform identity |
| T1 / test gap | Test missing/duplicate chạy nhánh missing hai lần | Bỏ duplicate check vẫn xanh | Test riêng thiếu và trùng formula, dùng item IDs khác nhau |

Bằng chứng review trước khi lập plan: `.venv/bin/python -m pytest -q` đạt 26 tests và 19 subtests; mutation cho phép duplicate formula vẫn pass. Đây là baseline đã quan sát, **không phải bằng chứng sửa lỗi** và không phải kết quả mới chạy trong bước lập plan.

## Affected modules / dependencies

| Module | Trách nhiệm thay đổi | Phụ thuộc |
| --- | --- | --- |
| `src/contracts/validators.py` | Snapshot consistency, stage prerequisites, masks, layout ordering, migration guardrails | Schema/enums hiện hành; không suy ra thành công từ sự tồn tại của record |
| `src/contracts/migrate_v1.py` | Giữ index, failure status, issues và provenance | Validator phải hỗ trợ biểu diễn migrated page failed mà review vẫn required |
| `tests/test_metadata_contract.py` | Regression cho F1/F2/F3/F6 và T1 | Fixture tổng hợp hợp lệ làm base; mỗi test chỉ thay điều kiện cần kiểm |
| `tests/test_metadata_migration.py` | Regression cho F4/F5, integration importer → validator → CLI | Không cần ảnh thật; giữ nguyên source object |
| `docs/metadata_contract.md`, `README.md` | Quy tắc và giới hạn sau sửa | Chỉ mô tả behavior đã có test/bằng chứng |

Thực hiện tuần tự vì nhiều task cùng sửa validator và tests. Không cần chia agent.

```text
T1 Snapshot → T2 Stage → Checkpoint A
                         ↓
                     T3 Mask → T4 Layout/test coverage → Checkpoint B
                                                           ↓
                     T5 Legacy order → T6 Legacy failure → Checkpoint C
                                                           ↓
                     T7 Integration, mutation, docs → Checkpoint cuối
```

Đây là thứ tự triển khai, không phải tất cả đều phụ thuộc logic lẫn nhau: T1 độc lập; T3 và T6 cần T2; T4 cần T2/T3; T5 độc lập; T7 cần tất cả. Mỗi task viết test fail đúng lỗi trước, sau đó sửa tối thiểu và chạy lại test liên quan.

## Input contract

- `validate_bundle(value)` nhận bundle version 2 theo schema hiện hành, gồm records và refs đầy đủ. Nó kiểm tính nhất quán nội bộ; lịch sử cũ hợp lệ không bị xoá chỉ vì không còn current.
- `validate_revision_currentness(bundle, revision_id, current_snapshot_sha256)` nhận snapshot hiện tại từ caller. Với approval, phải đối chiếu bundle, approval và correction được approval trỏ tới; correction lịch sử không được tự coi là nội dung hiện hành.
- `migrate_v1_bundle(source)` nhận legacy bundle version 1, stage `segmentation|ocr`. ID, `page_index`, `reading_order`, trạng thái và issues phải được kiểm trước khi dùng; không sửa thứ tự sai hoặc thiếu bằng cách đánh lại số ngầm.

## Output contract

- Các hàm validate giữ return behavior hiện tại, không sửa input; vi phạm contract ném `MetadataValidationError` kèm record/stage liên quan.
- Importer trả bundle version 2 đã validate: `exam_id: null`, submission/run migration riêng, stage `review`, raw OCR `uncertain`, review outcome required và formula stages `not_run`.
- `migration.source_bundle` giữ nguyên source. Page lỗi có thể giữ `status: failed` đồng thời review outcome là `review_required`; guardrail hiện tại bắt mọi imported page phải là `review_required` cần được điều chỉnh tương ứng.
- Chưa cần đổi field, enum, chữ ký hàm hay schema version. Thắt validation sẽ từ chối những bundle trước đây pass sai; cập nhật docs nêu rõ tác động này. Nếu implementation cần thêm field để vượt giới hạn hiện tại, phải nêu thành thay đổi contract riêng trước khi mở rộng phạm vi.

## Error handling / guardrails

### Snapshot

Với approval đang được kiểm currentness:

```text
bundle.snapshot == approval.snapshot == reviewed_correction.snapshot == current_snapshot
```

Không áp điều kiện tất cả revision lịch sử phải cùng snapshot: correction mới có thể nối lịch sử cũ. `validate_bundle` kiểm approval và correction được duyệt nhất quán nội bộ; helper currentness kiểm thêm snapshot do caller cung cấp. Không sửa raw prediction hoặc lịch sử để làm approval hợp lệ.

### Stage prerequisites

| Trường hợp | Quy tắc cần kiểm |
| --- | --- |
| MFD `not_run/failed/review_required` | Không cho formula recognition, masking, segmentation, OCR hoặc reconstruction báo `success/partial` như pipeline đã xử lý được trang |
| Preprocessing chưa thành công | Không cho các stage xử lý downstream báo thành công dựa trên ảnh chưa hợp lệ |
| Có included formula regions | Text segmentation/OCR phải dùng ảnh masked đúng nguồn; masking phải hoàn tất trước khi hai stage này báo thành công |
| MFD `success`, count zero | Cho text pipeline đi tiếp trên ảnh unmasked; không bắt tạo mask giả hoặc gọi formula model để nhận zero kết quả |
| Formula recognition lỗi | Được giữ crop và prediction lỗi/uncertain; masking/text có thể tiếp tục nếu đủ điều kiện, reconstruction giữ marker `unresolved` |
| Legacy import | Cho phép records cũ tồn tại dưới `uncertain/review_required`, không cho legacy provenance trở thành ngoại lệ để báo pipeline mới thành công |

Kiểm cả trạng thái stage và input image được line tham chiếu; không chỉ chặn role `normalized` để rồi bỏ lọt role `edited/masked`. Không yêu cầu mọi stage trước đều `success`, vì sẽ phá đường hợp lệ có formula recognition thất bại nhưng nội dung được giữ bằng marker.

### Layout và mask

- Duyệt blocks theo `block_order`, items theo thứ tự mảng. Sequence text refs phải khớp line `reading_order` và thứ tự segments đã khai báo cho từng line; kiểm raw text theo thứ tự thực sự được layout sử dụng, không chỉ concat mảng segments rời.
- Kiểm exactly-once độc lập với order. Duplicate formula test phải dùng hai `item_id` khác nhau để không bị bắt bởi duplicate ID trước khi tới invariant cần kiểm.
- Schema hiện tại chưa có bbox/anchor cho từng text segment, nên không chứng minh được mọi vị trí chèn formula inline chỉ từ pixel. Bản sửa phải chặn đảo thứ tự đã tái hiện, giữ explicit formula placement/unresolved, và ghi rõ giới hạn này; không tự thêm heuristic sort tọa độ cho trang nhiều cột.
- Masked image phải cùng dimensions với source, transform từ source là identity, `source_image_id` phải khớp mask record. Không áp identity cho transform preprocessing/edited vốn được phép rotate/resize.

### Legacy order và failure

- Validate page indices là integer dương, duy nhất và liên tục; sắp theo index nguồn rồi giữ nguyên mapping ID–index. Line `reading_order` cũng phải hợp lệ, không đánh lại số để che lỗi nguồn.
- Giữ page failed và issues; xác định stage lỗi chỉ khi source có bằng chứng. Trạng thái page failed chung không đủ để kết luận ảnh decode failed. Khi nguyên nhân chưa rõ, preprocessing/relevant stage phải review-required thay vì tự ghi `success` hoặc tạo lỗi decode giả.
- Khi có lỗi decode/preprocessing tường minh, dùng trạng thái thất bại tương ứng và chặn downstream success. Không tạo dimensions/transform mới; legacy dimensions hoặc giá trị mâu thuẫn vẫn được giữ trong source provenance. Raw OCR đã có không bị bỏ dù trang cần review.
- Blank legacy chưa qua MFD phải review-required, không tự khẳng định trang không có formula. Một page lỗi không làm biến mất các page khác; input cấu trúc không hợp lệ phải báo lỗi, không âm thầm skip.

## Implementation steps

Chi tiết từng task, acceptance criteria, files và commands nằm trong [todo.md](todo.md):

1. T1 — Sửa consistency của approval snapshot (F1).
2. T2 — Sửa stage prerequisites và ngoại lệ có kiểm soát cho legacy/unresolved (F2).
3. Checkpoint A — Revision và stage tests pass; dữ liệu lịch sử vẫn giữ nguyên.
4. T3 — Khoá coordinate frame và source links của mask (F6).
5. T4 — Kiểm layout order, bổ sung test missing/duplicate thật sự (F3/T1).
6. Checkpoint B — Mixed text/formula, formula-only, zero-formula và blank vẫn hợp lệ.
7. T5 — Bảo toàn thứ tự page/line khi import (F4).
8. T6 — Bảo toàn failure và uncertainty của legacy (F5).
9. Checkpoint C — Import nguồn → validate output, giữ raw text/source/errors/order.
10. T7 — Integration/CLI, mutation checks, tài liệu và review diff.

## Tests (normal / edge / failure / integration)

| Nhóm | Normal / edge | Failure / regression |
| --- | --- | --- |
| Snapshot | Approval/correction/current cùng hash; lịch sử cũ vẫn lưu được | Parent hash khác, bundle hash khác, current hash cũ, unknown revision |
| Stage | Trang không formula; formula prediction lỗi nhưng có unresolved; legacy cần review | MFD/masking chưa chạy nhưng OCR success; ảnh edited bypass; preprocessing lỗi nhưng downstream success |
| Mask | Identity; crop/padding hợp lệ; preprocessing transform khác identity vẫn hợp lệ | Translation/scale/rotate ở masked; sai source revision, dimensions hoặc links |
| Layout | Mixed text–formula–text; nhiều lines/blocks; formula-only | Đảo segments/lines/blocks, missing/duplicate formula/segment, raw text bị mất/thêm |
| Legacy order | Pages/lines mảng đảo nhưng index/order nguồn đúng | Index/order thiếu, trùng, hổng, bool/float giả integer; không tự renumber |
| Legacy failure | Mixed valid/failed pages; OCR cũ uncertain và giữ nguyên | Failed thành success, decode failure bị che, stage lỗi bị drop, page bị bỏ khỏi output |
| Integration | Import JSON → validate → đọc lại output bằng CLI | CLI exit 1 khi invalid; source file/object và raw prediction không đổi |
| Mutation | Tạm vô hiệu hoá guard mới rồi phục hồi nguyên file | Test liên quan phải fail đúng invariant; đặc biệt mutation sorted-list → set phải bị duplicate placement test bắt |

Commands đã xác định từ README và tests và đã dùng khi triển khai:

```bash
.venv/bin/python -m pytest tests/test_metadata_contract.py -q
.venv/bin/python -m pytest tests/test_metadata_migration.py -q
.venv/bin/python -m pytest -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json
git diff --check
```

CLI migration được kiểm bằng subprocess và temporary fixtures trong tests; không đưa legacy runtime schemas trở lại. Repo chưa có cấu hình build/lint/type-check riêng nên không hứa chạy các lệnh không tồn tại.

## Acceptance criteria

- Cả 6 phản ví dụ trong review bị từ chối hoặc được import đúng ngữ nghĩa; tests missing và duplicate formula thực sự chạy hai trường hợp khác nhau.
- Fixture hiện hành và các đường hợp lệ (zero formula, unresolved formula, formula-only, lịch sử revision, legacy cần review) vẫn pass; không hạ assertions, không xoá artifact/errors để làm test xanh.
- API names/schema version giữ nguyên; thay đổi validation và giới hạn được ghi trong docs. Các regression tests fail trước fix, pass sau fix; mutation checks chứng minh guard quan trọng được kiểm.

## Checkpoint / evidence

Sau mỗi task ghi test đã chạy và kết quả vào todo; chưa thực hiện thì giữ checkbox trống. Mỗi checkpoint chỉ chốt khi các acceptance criteria liên quan đã đạt hoặc blocker được ghi cụ thể. Cuối cùng review diff, toàn suite, fixture CLI, output import và dữ liệu nguồn; báo phần nào chỉ được kiểm bằng synthetic data. Không tự biến checkpoint kỹ thuật thành yêu cầu xin phép người dùng sau mỗi task.

## Risks / limitations

| Rủi ro | Cách xử lý |
| --- | --- |
| Chặn pipeline hợp lệ khi formula recognition lỗi | Matrix stage riêng cho MFD, masking và unresolved; positive tests kèm negative tests |
| Xoá hoặc từ chối mọi revision lịch sử vì snapshot cũ | Chỉ kiểm currentness của revision được chọn và correction được duyệt; giữ lịch sử |
| Tự suy ra decode failure từ page failed | Dựa issue/stage nguồn; nguyên nhân không rõ thì review-required |
| Đánh lại index làm che dữ liệu legacy sai | Validate trước, giữ mapping ID–index/order và provenance |
| Không đủ metadata chứng minh chính xác vị trí formula inline | Kiểm order/ref có thể kiểm được và ghi giới hạn; không tuyên bố xác minh pixel |
| Test fail do guard khác, che lỗi mục tiêu | Mỗi fixture chỉ thay invariant cần thử; test duplicate dùng item IDs riêng; mutation bắt buộc |

T1–T7 đã hoàn tất và có regression/mutation evidence trong todo. Không có blocker trong scope. Giới hạn còn lại là vị trí inline formula thiếu segment anchor, kiểm pixel/model và backend authorization; không tuyên bố các phần này đã được xác minh.
