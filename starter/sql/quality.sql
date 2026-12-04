-- Q01
-- accuracy: đối chứng với payments_ledger theo khóa nguồn (order_id, source_seq).
-- Thiếu dòng đối chứng cũng là vi phạm: dữ liệu chưa đối chứng được thì chưa được công bố.
SELECT e.unit_id FROM scope e
LEFT JOIN ledger l ON l.order_id = e.order_id AND l.source_seq = e.source_seq
WHERE l.order_id IS NULL
   OR l.amount_vnd IS DISTINCT FROM e.amount_vnd
-- Q02
-- consistency: đối chứng với order_status_snapshot tại đúng cùng mốc chốt.
-- Snapshot ở cutoff khác không phải đối chứng của đơn vị này.
SELECT e.unit_id FROM scope e
LEFT JOIN status_snapshot s ON s.order_id = e.order_id AND s.cutoff_utc = e.cutoff_utc
WHERE s.order_id IS NULL
   OR s.status IS DISTINCT FROM e.status
-- Q03
-- completeness: customer_id NULL hoặc chỉ gồm ký tự trắng.
-- Dùng \s để bắt cả tab và xuống dòng; trim mặc định của DuckDB chỉ bỏ dấu cách.
SELECT unit_id FROM scope
WHERE customer_id IS NULL
   OR regexp_full_match(customer_id, '\s*')
-- Q04
-- validity: kiểu gốc của amount và miền giá trị nghiệp vụ. Không kiểm currency.
-- amount_is_integer IS NOT TRUE bắt cả NULL lẫn false.
SELECT unit_id FROM scope
WHERE amount_is_integer IS NOT TRUE
   OR amount_vnd IS NULL
   OR amount_vnd < 0
   OR status IS NULL
   OR status NOT IN ('pending', 'paid', 'cancelled', 'refunded')
-- Q05
-- uniqueness: khóa nguồn xuất hiện nhiều hơn một hàng; mỗi khóa trả về một lần.
SELECT unit_id FROM scope
GROUP BY order_id, source_seq, unit_id
HAVING count(*) > 1
-- Q06
-- timeliness: ingest_ts - event_at ngoài khoảng [0 s, 300 s].
-- epoch() giữ phần giây lẻ, nên 300,5 s vẫn là vi phạm.
SELECT unit_id FROM scope
WHERE epoch(ingest_ts - event_at) < 0
   OR epoch(ingest_ts - event_at) > 300
