# Pizza Ordering, Billing & Sales Analytics

## Project Overview

Pizza Kitchen is an end-to-end ordering, billing, and sales analytics application built using Python, Flask, SQL, Streamlit, and data analytics techniques.

The project simulates the operations of a pizza business by managing customer orders, generating invoices, storing transactional data, and transforming synthetic sales records into actionable business insights through SQL analysis, exploratory data analysis, and interactive dashboards.

---

## Business Problem

Restaurants and food businesses often manage ordering, billing, and reporting across separate systems, making it difficult to understand sales performance, customer purchasing behaviour, and product demand.

Without structured analytics, businesses may struggle to:

- Monitor sales performance
- Identify top-performing products
- Understand customer ordering patterns
- Evaluate revenue trends
- Track key business performance indicators

This project demonstrates how operational transaction data can be transformed into meaningful business insights through an integrated ordering, billing, and analytics workflow.

---

## Project Solution

The project consists of three integrated components:

### Ordering & Billing System

- Customer registration and authentication
- Pizza ordering and cart management
- Automated checkout process
- Invoice generation
- Order history tracking

### Sales Analytics

- Product performance analysis
- Revenue tracking
- Customer purchasing behaviour analysis
- Sales trend evaluation
- SQL-based KPI calculations

### Interactive Dashboard

- Sales overview reporting
- Product analysis dashboard
- Customer and order analysis
- Global date and product filters
- Interactive business reporting

---

## Dataset

This project uses a reproducible synthetic transaction dataset generated for educational and analytical purposes.

The dataset simulates customer orders, product selections, billing transactions, and sales activity across a fictional pizza business.

Dataset coverage:

- 1,000 synthetic customer orders
- 100 fictional customers
- 2,502 order-line transactions
- Sales activity spanning June 2026 to November 2026

The synthetic design enables repeatable analytics, SQL analysis, dashboard reporting, and business intelligence workflows without exposing real customer information.

---

## Key Outcomes

- Generated and analysed 1,000 synthetic customer orders.
- Processed 2,502 order-line transactions.
- Analysed sales performance across multiple pizza categories and sizes.
- Developed a complete ordering and billing workflow using Flask.
- Built interactive Streamlit dashboards for sales reporting.
- Implemented SQL-driven business analytics workflows.

---

## Key Insights

- Farmhouse was the highest-selling pizza by quantity sold.
- Pepperoni generated the highest revenue contribution.
- Large-sized pizzas were the most frequently ordered size.
- October recorded the highest monthly sales performance.
- Customer purchasing behaviour varied across product categories and order sizes.

---
## Application Screenshots

### 📊 Analytics Dashboard

#### Sales Overview

<p align="center">
  <img src="docs/screenshots/sales-overview.png" width="1000"/>
</p>

<details>
<summary><strong>View Additional Analytics Screenshots</strong></summary>

### Product Analysis

<p align="center">
  <img src="docs/screenshots/product-analysis.png" width="1000"/>
</p>

### Customer & Order Analysis

<p align="center">
  <img src="docs/screenshots/customer-order-analysis.png" width="1000"/>
</p>

### Applied Global Filters

<p align="center">
  <img src="docs/screenshots/global-filters.png" width="1000"/>
</p>

</details>

---

### 🍕 Ordering & Billing Application

<details>
<summary><strong>View Ordering Application Screenshots</strong></summary>

### Pizza Menu

<p align="center">
  <img src="docs/screenshots/pizza-menu.png" width="1000"/>
</p>

### Shopping Cart

<p align="center">
  <img src="docs/screenshots/shopping-cart.png" width="1000"/>
</p>

### Billing Invoice

<p align="center">
  <img src="docs/screenshots/billing-invoice.png" width="1000"/>
</p>

The invoice uses fictional customer information for demonstration purposes.

</details>

## Project Architecture

```mermaid
flowchart TB

A[Customer Registration & Login]

A --> B[Pizza Ordering System]

B --> C[Shopping Cart]

C --> D[Checkout & Billing]

D --> E[SQLite Database]

E --> F[SQL Analytics]

F --> G[Pandas Data Analysis]

G --> H[Streamlit Dashboard]

H --> I[Sales Insights]
H --> J[Product Analysis]
H --> K[Customer Behaviour Analysis]
```

---

## Detailed Documentation

For complete technical documentation, database design, synthetic data generation methodology, SQL analysis, exploratory data analysis, testing procedures, implementation details, and validation workflows:

📄 **[View Full Project Documentation](docs/PROJECT_REFERENCE.md)**

---
## References

- Flask Documentation: https://flask.palletsprojects.com/

- SQLAlchemy Documentation: https://docs.sqlalchemy.org/

- Streamlit Documentation: https://docs.streamlit.io/

- Pandas Documentation: https://pandas.pydata.org/docs/

- Plotly Documentation: https://plotly.com/python/

- SQLite Documentation: https://www.sqlite.org/docs.html

---

## Project Limitations

This project is an independent educational demonstration using synthetic transaction data.

The dataset does not represent the operations or sales of any real pizza business. Customer behaviour, sales trends, seasonality patterns, and revenue figures are simulated for learning and portfolio purposes.

Business profitability analysis is outside the scope of this project because operational cost data is not included in the synthetic dataset.

