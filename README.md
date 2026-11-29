# Pizza Kitchen | Ordering, Billing & Sales Analytics

An end-to-end portfolio project that follows pizza orders from cart and
checkout to saved invoices, then analyzes reproducible synthetic sales
with SQL, pandas, and Streamlit.

## Key features

- Account registration, sign-in, and customer-specific carts and order history
- Size-based pricing, quantity updates, and printable invoices
- Transactional checkout with integer-paise billing and demo GST
- Reproducible synthetic data, SQL analysis, and Python EDA
- Three Streamlit dashboard tabs with global date and product filters

## Technology stack

Python 3.11, Flask, Flask-Login, SQLAlchemy, SQLite, SQL, pandas, NumPy,
Matplotlib, Jupyter, Streamlit, Plotly, HTML, and CSS.

## Project architecture

```mermaid
flowchart LR
    U["Pizza Kitchen customer"] --> F["Flask checkout and invoices"]
    F --> D[("Local SQLite")]
    G["Synthetic history generator"] --> D
    D --> Q["SQL business analysis"]
    D --> N["pandas EDA notebook"]
    D --> S["Streamlit dashboard"]
```

SQLite separates customers, pizzas, carts, orders, and order items.
Checkout stores the invoice and clears the cart in one transaction.
The analytics queries read synthetic orders only.

## Dataset overview

The deterministic seed creates **1,000 synthetic orders** across **100 fictional customers**,
with **2,502 order lines** from **1 June to 28 November 2026 (UTC)**.
The SQLite database is generated locally and excluded from Git.

## Key performance indicators

| Metric | Unfiltered synthetic results |
|---|---:|
| Orders | 1,000 |
| Customers | 100 |
| Pizzas sold | 6,256 |
| Pre-GST sales | INR 2,121,154.00 |
| GST | INR 106,057.70 |
| Total billed | INR 2,227,211.70 |
| Average order value before GST | INR 2,121.15 |
| Median order value before GST | INR 2,018.50 |
| Average basket | 6.26 pizzas |
| Repeat customer rate | 100.00% |

**Apply Filters** updates all three tabs. Product-filtered sales and order
values use matching lines. Recorded GST and billed totals are shown when
all products are selected.

## Key analytical findings

- Farmhouse led in units sold (1,711), and Pepperoni led in pre-GST sales
  (INR 558,720.00).
- Large was the most purchased size (2,163 pizzas).
- October recorded the highest pre-GST sales (INR 375,683.00). November
  covers only its first 28 days.

See the [analytical findings](analysis/phase6_findings.md),
[SQL queries](analysis/phase6.sql), and [executed EDA notebook](analysis/pizza_sales_eda.ipynb)
for statistics and reconciliation details.

## Ordering application screenshots

### Pizza menu

![Pizza Kitchen menu with product photographs and size and quantity selectors](docs/screenshots/pizza-menu.png)

Photo sources and reuse terms are listed in [Menu photo credits](docs/photo-credits.md).

### Shopping cart

![Cart with size and quantity controls, subtotal, GST, and grand total](docs/screenshots/shopping-cart.png)

### Billing invoice

The invoice uses fictional customer details.

![Saved invoice with a breakdown of the order, GST, and billed total](docs/screenshots/billing-invoice.png)

## Analytics dashboard screenshots

### Sales Overview

![Sales overview with synthetic KPIs and activity charts](docs/screenshots/sales-overview.png)

### Product Analysis

![Product Analysis with product rankings and size and category comparisons](docs/screenshots/product-analysis.png)

### Customer and Order Analysis

![Customer and Order Analysis with purchase frequency and order value charts](docs/screenshots/customer-order-analysis.png)

### Applied global filters

![Sales Overview after applying category, pizza, and size filters](docs/screenshots/global-filters.png)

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

## Testing and validation

The application suite uses isolated SQLite databases and fictional accounts
to test authentication, cart changes, checkout, invoices, and schema upgrades.
The seed validates the synthetic batch before committing. The notebook
reconciles seven metrics against SQLite.

## Analytical limitations

This project is an independent educational demonstration using synthetic transaction data. It does not represent the actual operations or sales of any commercial pizza business.

The generator does not model real preferences or seasonality. The repeat
rate reflects synthetic generation, and profitability requires cost data.
Timestamps are UTC, November is incomplete, and 5% GST is a demonstration
assumption.
