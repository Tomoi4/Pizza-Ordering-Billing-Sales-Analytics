-- Phase 6. Run against pizza_demo.db in read-only mode.
-- Group dates in UTC. Monetary sums remain in paise until presentation.

-- 1. Business totals. Aggregate orders and lines separately to avoid duplicating bills.
WITH sales AS (
    SELECT id, customer_id, subtotal_paise, gst_paise, total_paise
    FROM orders WHERE data_source = 'synthetic'
), items AS (
    SELECT i.* FROM order_items i JOIN sales s ON s.id = i.order_id
)
SELECT COUNT(*) AS orders, COUNT(DISTINCT customer_id) AS customers,
       (SELECT COUNT(*) FROM items) AS order_lines,
       (SELECT SUM(quantity) FROM items) AS pizzas,
       SUM(subtotal_paise) AS sales_before_gst_paise, SUM(gst_paise) AS gst_paise,
       SUM(total_paise) AS billed_paise, ROUND(AVG(total_paise)) AS average_bill_paise,
       ROUND(AVG(subtotal_paise)) AS average_before_gst_paise
FROM sales;

-- 2. Monthly sales and daily order intensity. June through November is the
-- analysis window, with November ending on the 28th.
WITH monthly AS (
    SELECT strftime('%Y-%m', ordered_at) AS month, COUNT(*) AS orders,
           SUM(subtotal_paise) AS sales_before_gst_paise
    FROM orders WHERE data_source = 'synthetic'
    GROUP BY month
)
SELECT month, orders, sales_before_gst_paise,
       ROUND(orders * 1.0 /
           CASE WHEN month = '2026-11' THEN 28
                ELSE CAST(strftime('%d', date(month || '-01', '+1 month', '-1 day')) AS INTEGER)
           END, 2) AS orders_per_calendar_day
FROM monthly ORDER BY month;

-- 3. Product results from historical line snapshots.
SELECT i.pizza_name, i.pizza_category, SUM(i.quantity) AS pizzas,
       COUNT(DISTINCT i.order_id) AS orders_containing_product,
       SUM(i.line_total_paise) AS sales_before_gst_paise
FROM order_items i JOIN orders o ON o.id = i.order_id
WHERE o.data_source = 'synthetic'
GROUP BY i.pizza_name, i.pizza_category
ORDER BY sales_before_gst_paise DESC, i.pizza_name;

-- 4. Size and category mix.
SELECT i.size, i.pizza_category, SUM(i.quantity) AS pizzas,
       SUM(i.line_total_paise) AS sales_before_gst_paise
FROM order_items i JOIN orders o ON o.id = i.order_id
WHERE o.data_source = 'synthetic'
GROUP BY i.size, i.pizza_category
ORDER BY CASE i.size WHEN 'Small' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, i.pizza_category;

-- 5. Ordering times in UTC, using six-hour buckets.
SELECT CAST(strftime('%H', ordered_at) AS INTEGER) / 6 AS utc_six_hour_bucket,
       COUNT(*) AS orders
FROM orders WHERE data_source = 'synthetic'
GROUP BY utc_six_hour_bucket ORDER BY utc_six_hour_bucket;

-- 6. Repeat purchases and basket size.
WITH purchases AS (
    SELECT customer_id, COUNT(*) AS orders
    FROM orders WHERE data_source = 'synthetic' GROUP BY customer_id
), baskets AS (
    SELECT o.id, COUNT(i.id) AS lines, SUM(i.quantity) AS pizzas
    FROM orders o JOIN order_items i ON i.order_id = o.id
    WHERE o.data_source = 'synthetic' GROUP BY o.id
)
SELECT COUNT(*) AS customers, SUM(orders > 1) AS repeat_customers,
       MIN(orders) AS fewest_orders, MAX(orders) AS most_orders,
       ROUND(AVG(orders), 2) AS orders_per_customer,
       (SELECT ROUND(AVG(lines), 2) FROM baskets) AS lines_per_order,
       (SELECT ROUND(AVG(pizzas), 2) FROM baskets) AS pizzas_per_order
FROM purchases;

-- 7. Data quality reconciliation without exposing profile or invoice fields.
WITH line_totals AS (
    SELECT i.order_id, SUM(i.line_total_paise) AS subtotal
    FROM order_items i GROUP BY i.order_id
)
SELECT COUNT(*) AS checked_orders,
       SUM(l.order_id IS NULL OR o.subtotal_paise != l.subtotal) AS invalid_subtotals,
       SUM(o.gst_rate_percent != 5 OR o.gst_paise != (o.subtotal_paise * 5 + 50) / 100) AS invalid_gst,
       SUM(o.total_paise != o.subtotal_paise + o.gst_paise) AS invalid_bills,
       SUM(date(o.ordered_at) IS NULL OR date(o.ordered_at) NOT BETWEEN '2026-06-01' AND '2026-11-28')
           AS invalid_dates
FROM orders o LEFT JOIN line_totals l ON l.order_id = o.id
WHERE o.data_source = 'synthetic';

-- 8. Weekday activity. Divide by the number of occurrences in the observed
-- calendar window so partial weeks do not bias comparisons.
WITH RECURSIVE calendar(day) AS (
    SELECT '2026-06-01'
    UNION ALL
    SELECT date(day, '+1 day') FROM calendar WHERE day < '2026-11-28'
), daily_orders AS (
    SELECT date(ordered_at) AS day, COUNT(*) AS orders
    FROM orders WHERE data_source = 'synthetic' GROUP BY day
)
SELECT strftime('%w', c.day) AS weekday_utc_sunday_zero,
       COUNT(*) AS calendar_days, SUM(COALESCE(d.orders, 0)) AS orders,
       ROUND(AVG(COALESCE(d.orders, 0)), 2) AS orders_per_calendar_day
FROM calendar c LEFT JOIN daily_orders d ON d.day = c.day
GROUP BY weekday_utc_sunday_zero
ORDER BY (CAST(weekday_utc_sunday_zero AS INTEGER) + 6) % 7;

-- 9. Individual UTC hours complement the broader six-hour time buckets.
WITH RECURSIVE hours(hour) AS (
    SELECT 0 UNION ALL SELECT hour + 1 FROM hours WHERE hour < 23
), hourly_orders AS (
    SELECT CAST(strftime('%H', ordered_at) AS INTEGER) AS hour, COUNT(*) AS orders
    FROM orders WHERE data_source = 'synthetic' GROUP BY hour
)
SELECT h.hour AS hour_utc, COALESCE(o.orders, 0) AS orders
FROM hours h LEFT JOIN hourly_orders o ON o.hour = h.hour
ORDER BY h.hour;
