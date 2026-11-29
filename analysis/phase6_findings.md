# Phase 6 exploratory data analysis

## Scope and method

This analysis covers the 1,000 synthetic orders generated for 1 June
through 28 November 2026 UTC. It excludes application checkouts and
uses no customer contact details. See [the dataset methodology](../README.md#phase-5-synthetic-historical-dataset)
and [the SQLite queries](phase6.sql).

Order-level amounts come from `orders`. Product volumes and amounts
come from the saved `order_items` joined to synthetic orders. This
keeps invoices with multiple lines from being counted multiple times.
Amounts are aggregated in paise and presented below in rupees (INR).
Sales before GST exclude tax. Billed amounts include it.

## Results

| Metric | Result |
|---|---:|
| Orders | 1,000 |
| Fictional customers | 100 |
| Order lines | 2,502 |
| Pizzas sold | 6,256 |
| Sales before GST | INR 2,121,154.00 |
| GST | INR 106,057.70 |
| Total billed | INR 2,227,211.70 |
| Average bill including GST | INR 2,227.21 |
| Average pizzas per order | 6.26 |

| Month (UTC) | Orders | Orders per calendar day | Sales before GST (INR) |
|---|---:|---:|---:|
| June | 168 | 5.60 | 360,696.00 |
| July | 178 | 5.74 | 365,646.00 |
| August | 145 | 4.68 | 315,908.00 |
| September | 170 | 5.67 | 354,645.00 |
| October | 171 | 5.52 | 375,683.00 |
| November through the 28th | 168 | 6.00 | 348,576.00 |

| Pizza | Category | Units | Orders containing pizza | Sales before GST (INR) |
|---|---|---:|---:|---:|
| Pepperoni | Non-Veg | 1,580 | 510 | 558,720.00 |
| Farmhouse | Veg | 1,711 | 539 | 555,719.00 |
| Chicken Fiesta | Non-Veg | 1,451 | 480 | 547,929.00 |
| Margherita | Veg | 1,514 | 515 | 458,786.00 |

Product order counts overlap because a basket can contain several pizzas.
Farmhouse led by units, while Pepperoni led by sales before GST.
Large pizzas contributed INR 946,897.00, or 44.6% of sales before GST,
and 2,163 units, or 34.6% of pizza volume. Their prices account for
the higher share of sales than volume.

July had the most orders. November had the highest daily order count
after adjusting for its 28-day coverage. October had the highest sales
before GST. The four six-hour UTC periods had 261, 267, 230, and 242
orders, respectively. All 100 customers placed multiple orders, with
5 to 18 orders per customer and an average of 10.

## Quality and interpretation

All nine SQL statements ran with SQLite opened in read-only mode.
Monthly and hour-bucket order totals, product and size volumes, and
product and size sales reconciled to the overall totals. Across all
1,000 orders, there were zero subtotal, GST, billed-total, or date
exceptions and zero foreign-key violations in the database.

The seed assigns every customer an initial purchase and samples the
remainder uniformly. The repeat-purchase rate, product differences,
and monthly variation describe this simulation. They cannot establish
retention, product preferences, seasonal demand, or actual Domino's
performance. The dataset has no cost or margin data.

## Python EDA extension

The [notebook](pizza_sales_eda.ipynb) shows the pandas calculations and
six Matplotlib charts. The seven original business queries were retained.
Two additional SQL queries compare activity by weekday and by individual
UTC hour. Wednesday had the most orders per observed weekday (6.12).
The highest hourly counts were 54 each at 00:00 and 07:00 UTC. These are
descriptive results from uniformly sampled synthetic timestamps.

| Statistic | Order value before GST (INR) | Basket size (pizzas) |
|---|---:|---:|
| Mean | 2,121.15 | 6.26 |
| Median | 2,018.50 | 6.00 |
| Minimum | 199.00 | 1.00 |
| Maximum | 6,046.00 | 15.00 |
| Sample standard deviation | 1,173.68 | 3.25 |
| First quartile (Q1) | 1,146.75 | 4.00 |
| Third quartile (Q3) | 2,972.25 | 9.00 |
| Interquartile range | 1,825.50 | 5.00 |

Two order values exceeded the upper IQR fence. Both stayed in the
analysis. No basket sizes exceeded the upper fence. The generator draws
1 to 4 lines and 1 to 4 pizzas per line uniformly, yielding an expected
2.5 * 2.5 = 6.25 pizzas per basket. With all 12 pizza-and-size options
equally likely, the average catalog price is INR 339.00 and the expected
basket value is INR 2,118.75 before GST. The observed averages are close
to those expectations. Non-Veg generated INR 1,106,649.00 before GST
and Veg generated INR 1,014,505.00.

SQL and pandas reconciled on 1,000 orders, 100 unique customers,
212,115,400 paise of pre-GST sales, 6,256 pizzas, INR 2,121.15 average
order value, 6.26 average basket size, and a 100.00% repeat rate. The
repeat rate describes orders assigned within this simulation.
