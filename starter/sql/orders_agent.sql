-- View phục vụ agent. Projection chỉ công bố các cột được phép; số điện thoại và
-- CCCD nằm ở cột riêng của bảng customers nên không ra ngoài. Email được che còn
-- ký tự đầu và tên miền. Ghi chú giao hàng đã được harness thay span PII.
CREATE OR REPLACE VIEW serving.orders_agent AS
SELECT o.order_id, c.region, o.status AS order_status, o.amount_vnd,
       CASE WHEN c.email IS NULL THEN NULL
            ELSE left(c.email, 1) || '***@' || split_part(c.email, '@', 2) END AS masked_email,
       o.delivery_note AS delivery_note
FROM silver.orders o
JOIN customers c USING (customer_id)
