# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trên `results/quality.json` khóa `integration`: accuracy Q01 lỗi 32 trên 4054 cặp `(order_id, source_seq)` và áp `HOLD`; consistency Q02 lỗi 8 trên 2000 cặp `(order_id, cutoff_utc)` và áp `HOLD`; completeness Q03 lỗi 9 trên 4252 biên nhận và áp `QUARANTINE`; validity Q04 lỗi 27 trên 4252 và áp `QUARANTINE`; uniqueness Q05 lỗi 162 trên 4090 và áp `WARN`; timeliness Q06 lỗi 60 trên 4252, tỉ lệ đạt 98,59% vượt ngưỡng 95 nên `PASS`. Action của lô là `HOLD` vì `HOLD` xếp cao nhất trong bốn mức `PASS`, `WARN`, `QUARANTINE`, `HOLD`. Q05 dùng `WARN` theo `contracts/quality_rules.yaml:5` vì bản ghi trùng ở đây là biên nhận phát lại của giao hàng at-least-once: lần chạy tích hợp có 150 lượt phát lại và khâu khử trùng đã gộp hết, nên `results/integration.json` ghi `naive_decision` là `HOLD` còn `silver_decision` là `PUBLISH`. Đổi Q05 sang `HOLD` thì mọi lô có phát lại đều bị giữ dù đường ống đã xử lý xong, và 162 đơn vị trùng sẽ chặn 1630 hàng Gold hợp lệ. Gold so theo nhóm `(cutoff_utc, order_date_utc, region, currency)` vì Gold là bảng tổng hợp, hợp đồng công bố là tổng tiền và số hàng theo nhóm chứ không phải từng hàng, nên so nhóm bắt được sai tổng ngay cả khi số hàng khớp. Lần chạy giữ trong `results/gate.json` cho thấy O-1042 có `silver_vnd` 240000 còn `candidate_vnd` 480000, kéo nhóm `2026-12-03T02:00:00Z` lệch từ 2 hàng 460000 VND thành 3 hàng 700000 VND, nên quyết định là `HOLD` với lý do `GROUP_MISMATCH` và con trỏ Gold giữ nguyên `gold-prev`.

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Biên nhận `orders:0:816` nằm trong `results/quarantine.jsonl` với `rule_id` là `Q01` và `code` là `ACCURACY_MISMATCH`, `raw_ref` trỏ `order_events.jsonl#L817`. Dòng đó là đơn `O-00141` với `source_seq` 2, `amount_vnd` 261500, `status` là `paid`. Cùng khóa `(O-00141, 2)` trong `data/integration/payments_ledger.csv` ghi 261000 VND, lệch 500 VND. Q04 cho biên nhận này đi qua vì 261500 là số nguyên không âm và `paid` nằm trong enum của hợp đồng: validity chỉ xét hình dạng và miền giá trị bên trong một bản ghi, nên một con số sai nhưng đúng kiểu vẫn hợp lệ. Accuracy cần một nguồn bên ngoài để so, và cả 20 vi phạm Q01 của lần chạy này đều chỉ lộ ra khi đối chiếu với sổ thanh toán. Hệ thật cần một nguồn đối chứng độc lập với đường ống, ví dụ sổ kế toán hoặc hệ thống thanh toán, cùng khóa nối rõ ràng và mốc chốt sổ để biết so ở thời điểm nào.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

`results/ci/results.xml` có 3 testcase và 2 failure. Ca `minor_rename` đề xuất 1.5.0 nhưng `results/ci/summary.json` phân loại hai thay đổi `REMOVE status` và `ADD order_status` đều là `BREAKING`, nên cổng trả `BREAKING_REQUIRES_MAJOR` và bỏ qua bước fixture. Ca `major_unapproved` đề xuất 2.0.0 đúng mức nhưng registry rỗng nên cổng trả `MISSING_CONSUMER_APPROVAL`, vẫn chưa chạy fixture. Ca `major_approved` có cả ba consumer `revenue_dashboard`, `cancel_training_set` và `orders_agent` ký cho `to_version` 2.0.0 và `candidate_sha256` `b48517a4…`, nên cổng chạy migration `status` sang `order_status` trên `orders_v2.jsonl`, fixture `PASS` và lý do là `MIGRATION_VERIFIED`. Đề nghị cho lần đổi thật: phát hành 2.0.0, giữ song song hai cột 30 ngày để trùng với hạn quarantine 30 ngày ở `docs/LEGAL_NOTES.md:16`, nhờ vậy một lần phát lại hoặc đối soát bất kỳ còn đọc được cả `status` và `order_status`. Theo `contracts/ownership.yaml`, dòng RACI là: `orders_owner` giữ A, `orders_steward` và `platform_custodian` là R, `privacy_officer` cùng ba consumer là C, đúng một A. Không làm S2 nên không đối chiếu datacontract-cli.

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Trong `results/lineage/deck/events.jsonl`, run `normalize_orders` có `runId` là `7924f02e-8cad-5692-bb04-7b3993fccb16`, với `START` lúc `2026-12-03T02:00:00Z` và `COMPLETE` lúc `2026-12-03T02:00:01Z`; chỉ sự kiện `COMPLETE` mang facet `columnLineage` ánh xạ `bronze.order_events/after.status` sang `silver.orders/status`. Đường đi tới view là `source.orders/status`, `bronze.order_events/after.status`, `silver.orders/status`, rồi `serving.orders_agent/order_status`. Phạm vi deck có 6 sự kiện của ba job và đạt coverage 2/3: cạnh thiếu là `source.orders/status` sang `bronze.order_events/after.status`, vì lô này không có run `ingest_orders`. Hệ quả trong `results/lineage/deck/impact.json`: tính từ gốc `bronze.order_events/after.status` thì `silver.orders/status` và `serving.orders_agent/order_status` đều là `CONFIRMED_IMPACT`, nhưng tính từ gốc `source.orders/status` thì cả bốn nút chỉ là `POSSIBLE_IMPACT`. Kết luận được phép nói là view chắc chắn bị ảnh hưởng khi `bronze.order_events/after.status` đổi, còn một thay đổi ở hệ nguồn thì chỉ có thể, chưa chứng minh được. Để xác nhận cần đúng cặp `START` và `COMPLETE` của `ingest_orders` kèm facet `columnLineage` trên `bronze.order_events`: phạm vi full có 8 sự kiện, coverage 3/3 và mọi nút thành `CONFIRMED_IMPACT`.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

Trong `results/audit.jsonl`, `req-01` là `ALLOW` với lý do `ALLOW_REGION`: principal `agent_north` xin vùng `NORTH` đúng vùng trong registry, trả 1 hàng và `results/access.json` ghi 1 lượt SQL. Cùng principal đó ở `req-03` xin vùng `SOUTH` thì bị `DENY` với lý do `REGION_DENIED`, trả 0 hàng và 0 lượt SQL, vì PEP thoát trước khi gọi `execute` nên câu truy vấn không bao giờ chạm dữ liệu vùng khác. Trên 78 span của fixture, `results/pii.json` ghi `tp` 78, `fp` 0, `fn` 0, precision và recall đều 1.0, `errors` rỗng: lần chạy này không có ca báo nhầm hay bỏ sót. Nhãn hợp đồng là lớp chặn độc lập với detector: `contracts/customers.odcs.yaml` gắn `restricted` cho `full_name`, `email`, `phone` và `national_id`, nên projection của view không chọn bốn cột đó dù detector có bỏ sót một span trong `delivery_note`; `customer_id` là `internal` theo Nghị định 356/2025/NĐ-CP Điều 3 khoản 11 vì vẫn liên kết được với một người. Trường cần bảo vệ là họ tên, số điện thoại và số định danh theo Nghị định 356/2025/NĐ-CP Điều 3 khoản 1, 7 và 11, cùng email và `customer_id` theo khoản 11; Luật 91/2025/QH15 Điều 3 khoản 2–4 và Điều 14 khoản 1, 3 buộc xử lý đúng mục đích, bảo đảm chính xác và chỉ lưu trong thời gian phù hợp. View đáp ứng bằng cách thu còn 6 cột, lọc theo vùng của principal, che email còn ký tự đầu và tên miền, và thay span PII trong `delivery_note` bằng `[EMAIL]` hoặc `[PHONE]`; phần chưa đáp ứng là email đã che và `order_id` vẫn hỗ trợ liên kết với dữ liệu khác, như `docs/LEGAL_NOTES.md:14` nêu. Đề nghị giữ quarantine 30 ngày theo `docs/LEGAL_NOTES.md:16`, đủ cho đối soát và phát lại, xóa sớm hơn khi đã xong mục đích và ghi lý do cùng người phê duyệt cho mọi ngoại lệ lưu giữ.
