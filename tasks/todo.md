# Checklist triển khai metadata OCR

## Lịch sử triển khai trước review

Các mục đã hoàn tất dưới đây ghi nhận deliverables đã được tạo, không chứng minh 6 lỗi trong review đã được sửa.

- [x] Thay schemas cũ bằng schema bundle thống nhất trong `schemas/`.
- [x] Thêm validator cấu trúc và liên kết đa record.
- [x] Định nghĩa ảnh, tọa độ, transform, status và errors.
- [x] Định nghĩa formula region/prediction, mask geometry và mixed reconstruction layout.
- [x] Giữ raw OCR, confidence unavailable, uncertain/failure và review revisions riêng biệt.
- [x] Thêm fixture tổng hợp cho công thức inline/display, formula-only, MFD failure, zero formula, blank và decode failure.
- [x] Xoá schema, validator, fixtures và tài liệu runtime cũ.
- [x] Thêm importer một chiều `migrate_v1` bảo toàn source và buộc review.
- [x] Cập nhật CLI, README và contract reference; bỏ hậu tố version khỏi tên file/module/API.
- [x] Chạy tests metadata và migration.

## Kế hoạch sửa lỗi sau review — đã triển khai

Theo [plan.md](plan.md). Mỗi task viết test tái hiện fail trước, sửa tối thiểu, rồi chạy lại targeted tests. Các task sửa chung validator nên làm tuần tự.

## Task 1: Đồng bộ snapshot của approval

**Description:** Sửa F1: approval phải duyệt correction cùng snapshot; helper currentness kiểm cả bundle, revision và nội dung được duyệt so với snapshot caller cung cấp. Giữ lịch sử khác snapshot hợp lệ.

**Acceptance criteria:**
- [x] Approval cùng hash current nhưng correction cha hash cũ bị từ chối; error chỉ rõ revision/snapshot.
- [x] Bundle/current hash khác cũng bị từ chối khi kiểm currentness; correction/approval/current nhất quán vẫn pass.
- [x] Raw prediction, revision history và input object không đổi; không bắt toàn bộ ancestors lịch sử phải cùng snapshot.

**Verification:**
- [x] Ghi nhận regression test fail trước fix và pass sau fix.
- [x] `.venv/bin/python -m pytest tests/test_metadata_contract.py -q` pass.

**Dependencies:** Không.

**Files likely touched:** `src/contracts/validators.py`, `tests/test_metadata_contract.py`, `docs/metadata_contract.md`.

**Estimated scope:** Medium, 3 files.

## Task 2: Kiểm điều kiện tiên quyết giữa các stage

**Description:** Sửa F2 theo matrix trong plan: không cho stage báo success khi preprocessing/MFD/masking cần thiết chưa hoàn tất. Kiểm input image thực sự, kể cả edited/masked; giữ đường zero-formula, unresolved và legacy review-required.

**Acceptance criteria:**
- [x] MFD `not_run` hoặc preprocessing failed không đi kèm downstream success/partial; role edited không bypass guard.
- [x] Có included formula phải hoàn tất masking trước text segmentation/OCR; zero-formula sau MFD success không cần mask giả.
- [x] Prediction công thức failed/uncertain vẫn giữ crop/marker unresolved; legacy records uncertain với formula stages not_run vẫn validate được.

**Verification:**
- [x] Tạo regression cho từng prerequisite, có fixture đủ config/model metadata để fail đúng dependency.
- [x] `.venv/bin/python -m pytest tests/test_metadata_contract.py tests/test_metadata_migration.py -q` pass.

**Dependencies:** Logic độc lập T1; thực hiện sau T1 để không sửa cùng file đồng thời.

**Files likely touched:** `src/contracts/validators.py`, `tests/test_metadata_contract.py`, `tests/test_metadata_migration.py`, `docs/metadata_contract.md`.

**Estimated scope:** Medium, 4 files.

## Checkpoint A: Sau Tasks 1–2

- [x] Snapshot và stage regression tests pass; dữ liệu review/history không bị mất.
- [x] Existing synthetic fixture vẫn hợp lệ, legacy không báo MFD zero giả.
- [x] Ghi commands/kết quả và review diff trước khi chuyển sang mask/layout.

## Task 3: Khoá frame và source liên kết của mask

**Description:** Sửa F6: ảnh masked phải là bản dẫn xuất cùng frame/kích thước, transform identity và cùng source với mask record.

**Acceptance criteria:**
- [x] Masked translation 100 px, rotation hoặc scaling đều bị từ chối; identity pass.
- [x] Sai source ID/revision liên kết hoặc dimensions bị từ chối; crop/padding hợp lệ vẫn pass.
- [x] Không áp identity cho ảnh normalized/edited; transform preprocessing hợp lệ không bị cấm.

**Verification:**
- [x] Regression fail trước fix và pass sau fix; test positive preprocessing transform khác identity.
- [x] `.venv/bin/python -m pytest tests/test_metadata_contract.py -q` pass.

**Dependencies:** T2.

**Files likely touched:** `src/contracts/validators.py`, `tests/test_metadata_contract.py`, `docs/metadata_contract.md`.

**Estimated scope:** Medium, 3 files.

## Task 4: Kiểm layout order và sửa test duplicate

**Description:** Sửa F3 và test gap T1. Đối chiếu thứ tự text refs khi đọc layout với line reading_order/segment order, giữ text và exactly-once formula placement. Tách test missing và duplicate thay cho nhánh điều kiện không bao giờ chạy.

**Acceptance criteria:**
- [x] Đảo text–formula–text như review hoặc đảo thứ tự lines/segments trong nhiều blocks bị từ chối; layout mixed/formula-only hợp lệ vẫn pass.
- [x] Missing/duplicate formula và segment được kiểm riêng; duplicate formula dùng item IDs khác nhau, không chỉ kích hoạt duplicate-ID guard.
- [x] Mutation đổi kiểm duplicate formula từ sorted-list sang set làm test fail; ghi giới hạn vị trí inline vì schema chưa có segment anchors, không thêm heuristic tọa độ.

**Verification:**
- [x] Ghi regression fail trước fix/pass sau fix; test duplicate coverage có thể pass ngay nếu logic exactly-once hiện tại đã đúng.
- [x] `.venv/bin/python -m pytest tests/test_metadata_contract.py -q` pass; mutation phục hồi nguyên file sau kiểm tra.

**Dependencies:** T2, T3.

**Files likely touched:** `src/contracts/validators.py`, `tests/test_metadata_contract.py`, `docs/metadata_contract.md`.

**Estimated scope:** Medium, 3 files.

## Checkpoint B: Sau Tasks 3–4

- [x] Mixed text/formula, formula-only, zero-formula và blank vẫn validate được.
- [x] Mask không đổi frame; reading order và raw text giữ nguyên.
- [x] Duplicate placement mutation bị test bắt; file sửa tạm được phục hồi.

## Task 5: Bảo toàn thứ tự legacy page/line

**Description:** Sửa F4: importer validate index/order nguồn, sort để xử lý và giữ mapping ID–index/order thay vì dùng enumerate để đánh lại thứ tự.

**Acceptance criteria:**
- [x] Với mảng `[p02(index=2), p01(index=1)]`, output giữ p01=1/p02=2; line arrays đảo cũng giữ reading_order nguồn.
- [x] Index/order thiếu, trùng, không liên tục hoặc sai kiểu bị từ chối bằng lỗi contract, không tự sửa/skip/renumber.
- [x] Source object/provenance, raw text, IDs và refs được bảo toàn; output validate được.

**Verification:**
- [x] Regression mảng pages đảo fail trước fix/pass sau fix; thêm cases nhiều trang/nhiều dòng.
- [x] `.venv/bin/python -m pytest tests/test_metadata_migration.py -q` pass.

**Dependencies:** Không phụ thuộc logic task khác; thực hiện sau Checkpoint B trong thứ tự này.

**Files likely touched:** `src/contracts/migrate_v1.py`, `tests/test_metadata_migration.py`, `docs/metadata_contract.md`.

**Estimated scope:** Medium, 3 files.

## Task 6: Giữ failure của legacy trong output hiện hành

**Description:** Sửa F5: bảo toàn lỗi ở page/stage có căn cứ, không chuyển failed thành success. Điều chỉnh migration guard trong validator cho page failed cùng review-required; không suy ra decode failure chỉ từ page failed chung.

**Acceptance criteria:**
- [x] Legacy page failed vẫn failed và review outcome required; lỗi có bằng chứng được map đúng stage, nguyên nhân chưa rõ không tự thành preprocessing success/decode failure.
- [x] Trang có decode/preprocessing failure tường minh không có downstream success; trang hợp lệ trong cùng bundle không bị bỏ, raw OCR cũ vẫn uncertain và được giữ.
- [x] Source/issues nguyên vẹn, formula stages not_run, exam_id null; blank legacy vẫn cần review, không suy ra MFD zero.

**Verification:**
- [x] Regression failed → ready/success fail trước fix và pass sau fix; cases failed chung, failed có stage, blank và mixed pages.
- [x] `.venv/bin/python -m pytest tests/test_metadata_migration.py tests/test_metadata_contract.py -q` pass.

**Dependencies:** T2 (stage/legacy semantics), T5 (mapping/order ổn định).

**Files likely touched:** `src/contracts/migrate_v1.py`, `src/contracts/validators.py`, `tests/test_metadata_migration.py`, `docs/metadata_contract.md`.

**Estimated scope:** Medium, 4 files.

## Checkpoint C: Sau Tasks 5–6

- [x] Import output validate được và giữ source/raw text/page-line order/errors.
- [x] Failed không được ghi thành success; MFD not_run không được ghi thành zero.
- [x] Cả suite contract và migration pass; không nới guard để chấp nhận kết quả sai.

## Task 7: Kiểm tích hợp và đồng bộ tài liệu

**Description:** Chạy toàn bộ regression, CLI và mutation cho các guard quan trọng; cập nhật README/contract reference để mô tả behavior đã kiểm chứng và giới hạn. Review diff không chạm phần ngoài scope.

**Acceptance criteria:**
- [x] Cả 6 findings có regression và kết quả expected; CLI contract/legacy import đúng exit code, source/input/raw prediction không đổi.
- [x] Chữ ký API, tên module/schema và schema_version giữ nguyên; docs mô tả validation chặt hơn, legacy failure/order, snapshot, layout/frame và giới hạn pixel.
- [x] Full suite và diff check pass; mutation cho snapshot/stage/mask/order/duplicate làm test liên quan fail, file được phục hồi; không dùng số test xanh thay bằng chứng invariant.

**Verification:**
- [x] `.venv/bin/python -m pytest -q`.
- [x] `.venv/bin/python -m src.contracts examples/pipeline_scenarios.json`.
- [x] Integration subprocess migration → validator CLI trong temporary directory; `git diff --check`.
- [x] Ghi commands và kết quả thực chạy; chưa có build/lint/type config riêng, không tuyên bố đã chạy.

**Dependencies:** T1–T6.

**Files likely touched:** `tests/test_metadata_contract.py`, `tests/test_metadata_migration.py`, `docs/metadata_contract.md`, `README.md` (checklist được cập nhật khi có evidence).

**Estimated scope:** Medium, 4 files ngoài task tracking.

## Checkpoint cuối

- [x] Tất cả acceptance criteria T1–T7 đạt; findings đã xử lý hoặc blocker còn lại được nêu cụ thể.
- [x] Artifacts nguồn/lịch sử còn nguyên; không đổi dependencies, không tạo schema/module có hậu tố phiên bản.
- [x] Báo Summary, Changed files, Contract impact, Verification thực chạy và Remaining risks/blockers; không tuyên bố kiểm model/pixel/authorization.

## Evidence sau triển khai — 2026-12-03

- **T1:** Hai regression snapshot đã fail trước sửa; targeted contract suite sau sửa đạt 20 tests, 12 subtests. Kiểm history nối snapshot cũ và input không đổi.
- **T2 / Checkpoint A:** Regression prerequisite và role edited đã fail trước sửa; contract + migration suite đạt 29 tests, 16 subtests. Giữ zero-formula và unresolved fixture.
- **T3:** Translation/scale/rotation và sai source mask đã fail trước sửa; contract suite đạt 27 tests, 19 subtests; preprocessing non-identity vẫn pass.
- **T4 / Checkpoint B:** Đảo inline text/multiple blocks đã fail trước sửa; contract suite đạt 31 tests, 21 subtests. Missing/duplicate formula tách riêng, duplicate dùng ID khác; mutation sorted-list → set bị bắt.
- **T5:** Regression page array đảo và invalid index/order đã fail trước sửa; migration suite đạt 8 tests, 10 subtests. Giữ source object/provenance và explicit mapping.
- **T6 / Checkpoint C:** Unknown failed page, explicit stage failure và decode failure đã fail trước sửa; contract + migration suite đạt 42 tests, 34 subtests. Source failed cùng review-required được giữ; decode failure không mất raw OCR, dùng geometry nguồn chỉ để kiểm bounds.
- **T7:** Integration subprocess import → validator CLI pass, gồm mixed pages/failed pages/order và kiểm source bytes. Invalid order không tạo output; CLI chặn destination trùng source qua cùng path, symlink và hardlink. Issue/bbox malformed trả lỗi contract.
- **Mutation thực chạy:** Tạm vô hiệu hoá từng guard snapshot parent, stage prerequisites, mask identity, layout order, duplicate formula, legacy order và legacy failure. Cả **7/7** bị test behavior bắt (pytest exit 1 với AssertionError); source được phục hồi byte-for-byte trong `finally`.
- **Kết quả cuối:** `.venv/bin/python -m pytest -q` → **51 passed, 60 subtests passed**. `.venv/bin/python -m src.contracts examples/pipeline_scenarios.json` → exit 0, 6 pages / 2 formula regions / 2 text lines. `git diff --check` sạch.
- Chỉ kiểm deterministic synthetic fixtures và contract/CLI. Chưa có model/image-pixel, backend authorization hay dịch vụ grading trong scope để kiểm; không có build/lint/type-check config riêng. Tên API và schema version giữ nguyên; không commit/push/deploy.
