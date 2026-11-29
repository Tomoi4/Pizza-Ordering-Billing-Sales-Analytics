# Pizza Ordering, Billing and Sales Analytics

An end-to-end portfolio project that follows a pizza purchase from checkout
to invoice, then analyzes reproducible synthetic orders with SQL, pandas,
and Streamlit. The business objective is to produce reliable bills and
explain sales, product mix, basket size, and repeat purchasing from
relational data.

**Stack:** Python 3.11, Flask, Flask-Login, SQLAlchemy, SQLite, SQL, pandas,
Matplotlib, Jupyter, Streamlit, Plotly, HTML, CSS, and minimal JavaScript.

## Project Evolution

This project evolved from the original Domino's Billing and Ordering
System, a Flask and SQLite application for ordering and billing. It now
covers end-to-end transactional analytics with synthetic data generation,
SQL analysis, Python exploratory data analysis, descriptive statistics,
and interactive Streamlit dashboards. It remains an independent
educational project with no affiliation with Domino's.

## Architecture

```mermaid
flowchart LR
    U["Customer browser"] --> F["Flask ordering and billing"]
    F --> D[("Local SQLite database")]
    G["Synthetic history generator"] --> D
    D --> S["SQLite business queries"]
    D --> N["pandas and Matplotlib EDA"]
    D --> V["Streamlit and Plotly dashboard"]
```

Register or sign in, choose sizes and quantities, update the cart, and
place the order. Checkout saves the order and its lines, then clears the
cart in a single transaction. Repeated checkout submissions return the
saved invoice. **My Orders** lists a customer's invoices. Passwords are
hashed, form changes use CSRF tokens, and ownership checks protect carts
and invoices.

## Database and synthetic history

| Table | Role |
|---|---|
| `user` | Customer account. One customer can have many orders. |
| `pizza` | Four catalog products and three size prices per product. |
| `cart_item` | A customer's active pizza-and-size selection. References the customer and pizza. |
| `orders` | One row per invoice, with customer ID, reference, UTC timestamp, source, subtotal, GST and billed total. |
| `order_items` | One row per pizza-and-size line. References the order and pizza and captures the historical name, category, size, quantity and price. |

Billing uses integer paise and rounds the demo 5% GST half-up once per
order. The database is created locally and excluded from version control.
It stores customer details on saved invoices, so keep databases, backups,
and individual customer invoices private.

A fixed seed assigns one purchase to each of 100 fictional customers,
then randomly assigns the remaining purchases across them. UTC dates run
from 1 June through 28 November 2026. Each order has one to four distinct
pizza-size pairs and one to four units per line, at catalog prices.
Generated profiles use reserved example.com addresses and hashed random
passwords. The dashboard selects only orders marked `synthetic`;
normal checkout orders are marked `application`.

The generator validates the batch in one transaction. Checks cover
required values, reference uniqueness, foreign keys, timestamps, billing
reconciliation, and separation from application records. Running the
generator again validates the existing batch without inserting duplicates.

## SQL, EDA, and dashboard

- [SQL analysis](analysis/phase6.sql) covers totals, product and size mix,
  month and time activity, purchase frequency, and data quality.
- [EDA notebook](analysis/pizza_sales_eda.ipynb) includes six charts and
  descriptive statistics for basket size and order value. It uses
  sample standard deviation, quartiles, and IQR, retains valid outliers,
  and reconciles seven metrics against SQL.
- **Streamlit** has Sales Overview, Product Analysis, and Customer and
  Order Analysis tabs. The category immediately narrows product options.
  **Apply Filters** applies UTC date, category, pizza and size to all tabs.
  **Reset Filters** restores the full dataset.

| KPI | Definition |
|---|---|
| Sales before GST | Invoice subtotals when all products are selected. Otherwise, matching line totals only. |
| Orders and customers | Distinct matching order IDs and their distinct customer IDs. |
| Units and average basket | Matching pizzas and matching pizzas per order. |
| Average and median order value | Mean and median pre-tax amount per matching order. Product filters measure selected-product spending, which can be part of an invoice. |
| Repeat customer rate | Share of matching customers with at least two matching orders. |
| GST and billed total | Recorded invoice amounts, shown when all products are in scope. |
| Product contribution | Share of matching sales or units, depending on the ranking selector. |

Aggregate matching lines to one row per order before calculating
order-level metrics. Joining invoice totals directly to items repeats
those totals on multi-line orders.

### Verified results

| Metric | Unfiltered synthetic dataset |
|---|---:|
| Orders | 1,000 |
| Unique customers | 100 |
| Order lines | 2,502 |
| Pizzas sold | 6,256 |
| Sales before GST | INR 2,121,154.00 |
| GST | INR 106,057.70 |
| Total billed | INR 2,227,211.70 |
| Average order value before GST | INR 2,121.15 |
| Average basket size | 6.26 pizzas |
| Median order value before GST | INR 2,018.50 |
| Repeat customer rate | 100.00% |

Farmhouse led in units (1,711), Pepperoni led in pre-GST sales
(INR 558,720.00), and Large was the most purchased size (2,163 pizzas).
October recorded the highest pre-GST sales (INR 375,683.00). November
covers only its first 28 days. See [analytical findings](analysis/phase6_findings.md).

## Run locally on Windows

Start in the clone's root directory in PowerShell. Python 3.11.8 was used
for the reference environment.

```powershell
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt -r analysis\requirements.txt
& .\.venv\Scripts\python.exe -m pip check
```

Set a session-signing key, initialize SQLite and its four catalog products,
generate the synthetic history, and start Flask. The key is assigned
without printing it. Starting with a new key invalidates old sessions.
[.env.example](.env.example) documents the environment variables.

```powershell
Remove-Item Env:PIZZA_SECURE_COOKIE -ErrorAction SilentlyContinue
$env:PIZZA_SECRET_KEY = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
& .\.venv\Scripts\python.exe -m flask --app fresh_dominos.app init-db
& .\.venv\Scripts\python.exe -m fresh_dominos.seed_history
& .\.venv\Scripts\python.exe .\fresh_dominos\app.py
```

Open <http://127.0.0.1:5000/> and use fictional contact details. Run
Streamlit separately from the same directory and open <http://127.0.0.1:8501/>.

```powershell
& .\.venv\Scripts\python.exe -m streamlit run .\analysis\sales_dashboard.py --server.address 127.0.0.1 --server.port 8501
```

### SQL, notebook and tests

Run the SQL statements against the demo database in read-only mode.

```powershell
@'
from contextlib import closing
from pathlib import Path
import sqlite3

database = Path("fresh_dominos/instance/pizza_demo.db").resolve()
sql = Path("analysis/phase6.sql").read_text(encoding="utf-8")
with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
    statement = ""
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            result = connection.execute(statement)
            print([column[0] for column in result.description])
            print(result.fetchall())
            statement = ""
'@ | & .\.venv\Scripts\python.exe -B -
```

In VS Code, open `analysis/pizza_sales_eda.ipynb` with the Python and Jupyter
extensions. Under **Select Kernel**, choose the project
`.venv\Scripts\python.exe`, then click **Run All**.

```powershell
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

The suite uses isolated SQLite databases and fictional accounts. It
covers authentication, CSRF, cart updates and isolation, rounding,
checkout rollback and retries, order history, and schema upgrades.

## Screenshots

### Pizza Ordering and Billing Application

#### Pizza menu

![Pizza menu with size and quantity selectors](docs/screenshots/pizza-menu.png)

#### Shopping cart

![Cart with size and quantity controls, subtotal, GST, and grand total](docs/screenshots/shopping-cart.png)

#### Billing invoice

The invoice uses fictional customer details.

![Saved invoice with a breakdown of the order, GST, and billed total](docs/screenshots/billing-invoice.png)

### Interactive Sales Analytics Dashboard

#### Sales Overview

![Sales overview with synthetic KPIs and activity charts](docs/screenshots/sales-overview.png)

#### Product Analysis

![Product Analysis with product rankings and size and category comparisons](docs/screenshots/product-analysis.png)

#### Customer and Order Analysis

![Customer and Order Analysis with purchase frequency and order value charts](docs/screenshots/customer-order-analysis.png)

#### Applied global filters

![Sales Overview after applying category, pizza, and size filters](docs/screenshots/global-filters.png)

## Project structure

```text
fresh_dominos/
  app.py                  Flask entry point, billing and database initialization
  seed_history.py         Synthetic history and integrity validation
  static/                 Stylesheet and form interactions
  templates/              Login, ordering, cart, invoice and order history
analysis/
  sales_dashboard.py      Streamlit entry point
  phase6.sql              Read-only analytical queries
  phase6_findings.md      Analytical findings
  pizza_sales_eda.ipynb   Executed EDA notebook
  requirements.txt        Pinned analytical dependencies
docs/screenshots/          Browser captures from the fictional demo
.streamlit/config.toml     Dashboard settings
tests/test_phase3b.py      Isolated application and migration tests
requirements.txt          Pinned Flask dependencies
```

## Limitations and skills demonstrated

This independent educational project has no affiliation with Domino's
and uses no real Domino's transactions or customers. The generator does
not model genuine preferences or seasonality. The repeat rate reflects
synthetic generation. Profitability requires cost data. Timestamps are
UTC, November is incomplete, and 5% GST is a demo billing assumption
rather than general tax guidance. New catalog entries use an emoji
placeholder. Third-party menu photos and previous local screenshots are
excluded from publication.

**Skills:** relational design, transactional integrity, SQL joins and
CTEs, reproducible synthetic data, descriptive statistics, pandas EDA,
dashboard filtering, metric reconciliation, and automated testing.
