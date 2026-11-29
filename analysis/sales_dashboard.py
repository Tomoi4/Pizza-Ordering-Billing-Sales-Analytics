"""Read-only sales analytics for the synthetic pizza dataset."""

from contextlib import closing
from html import escape
from pathlib import Path
import sqlite3

import pandas as pd
import plotly.express as px
import streamlit as st


DATABASE = Path(__file__).resolve().parents[1] / "fresh_dominos/instance/pizza_demo.db"
SIZES = ["Small", "Medium", "Large"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
TEAL = "#0F766E"
BLUE = "#2563EB"
INDIGO = "#6366F1"
TURQUOISE = "#14B8A6"
PRODUCT_COLORS = {
    "Margherita (Veg)": "#0D9488", "Farmhouse (Veg)": BLUE,
    "Pepperoni (Non-Veg)": "#D97706", "Chicken Fiesta (Non-Veg)": "#9333EA",
}
SIZE_COLORS = {"Small": "#99F6E4", "Medium": TURQUOISE, "Large": "#115E59"}
CATEGORY_COLORS = {"Veg": "#15803D", "Non-Veg": "#B45335"}
ALL_CATEGORIES, ALL_PIZZAS, ALL_SIZES = "All Categories", "All Pizzas", "All Sizes"
CATEGORIES = [ALL_CATEGORIES, "Veg", "Non-Veg"]
PIZZA_ORDER = ["Margherita", "Farmhouse", "Pepperoni", "Chicken Fiesta"]


def load_data(database):
    """Load two separate tables so order totals cannot repeat across line items."""
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.execute("PRAGMA query_only = ON")
        # Read both queries from the same SQLite snapshot.
        connection.execute("BEGIN")
        orders = pd.read_sql_query(
            """
            SELECT id AS order_id, customer_id, ordered_at, subtotal_paise, gst_paise, total_paise
            FROM orders WHERE data_source = 'synthetic'
            """, connection,
        )
        items = pd.read_sql_query(
            """
            SELECT i.order_id, i.pizza_name, i.pizza_category, i.size, i.quantity, i.line_total_paise
            FROM order_items i JOIN orders o ON o.id = i.order_id
            WHERE o.data_source = 'synthetic'
            """, connection,
        )
    orders["ordered_at"] = pd.to_datetime(orders["ordered_at"], utc=True)
    return orders, items


def filter_sales(orders, items, dates, category=None, variety=None, size=None):
    """Return matching line items and exactly one analytical row per order."""
    first = pd.Timestamp(dates[0], tz="UTC")
    after_last = pd.Timestamp(dates[1], tz="UTC") + pd.Timedelta(days=1)
    dated_orders = orders[orders["ordered_at"].between(first, after_last, inclusive="left")]
    matching_items = items[items["order_id"].isin(dated_orders["order_id"])]
    selections = (("pizza_category", category), ("pizza_name", variety), ("size", size))
    for column, selected in selections:
        if selected is not None:
            matching_items = matching_items[matching_items[column] == selected]

    # Group before joining: a matching order may contain multiple selected lines.
    totals = matching_items.groupby("order_id", as_index=False).agg(
        pizza_count=("quantity", "sum"), subtotal_paise=("line_total_paise", "sum")
    )
    if any(value is not None for _, value in selections):
        matching_orders = dated_orders[["order_id", "customer_id", "ordered_at"]].merge(
            totals, on="order_id", validate="one_to_one"
        )
    else:
        # Keep real invoice amounts when all products are in scope.
        matching_orders = dated_orders.merge(
            totals[["order_id", "pizza_count"]], on="order_id", how="left", validate="one_to_one"
        )
        matching_orders["pizza_count"] = matching_orders["pizza_count"].fillna(0).astype(int)
    return matching_orders, matching_items


def sales_summary(orders, items):
    order_count = len(orders)
    pizzas = int(orders["pizza_count"].sum())
    sales = int(orders["subtotal_paise"].sum())
    purchases = orders.groupby("customer_id").size()
    return {
        "orders": order_count,
        "customers": len(purchases),
        "lines": len(items),
        "pizzas": pizzas,
        "sales": sales,
        "gst": int(orders["gst_paise"].sum()) if "gst_paise" in orders else None,
        "billed": int(orders["total_paise"].sum()) if "total_paise" in orders else None,
        "average_order": sales / order_count if order_count else None,
        "average_basket": pizzas / order_count if order_count else None,
        "repeat_customers": int((purchases > 1).sum()),
        "repeat_rate": (purchases > 1).mean() if len(purchases) else None,
    }


def rupees(paise):
    return f"\u20b9{paise / 100:,.2f}" if pd.notna(paise) else "Unavailable"


def plot(fig, key, height=290, *, grid_axis=None):
    # Give the white chart surface its own readable text in either Streamlit mode.
    fig.update_layout(
        template="plotly_white", margin=dict(l=14, r=26, t=32, b=16), height=height,
        showlegend=False, paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        font=dict(family="Arial, sans-serif", size=13, color="#0F172A"),
        hoverlabel=dict(bgcolor="#1E293B", font=dict(size=13, color="#F8FAFC")),
    )
    fig.update_xaxes(automargin=True, showgrid=grid_axis == "x", gridcolor="#E2E8F0", zeroline=False)
    fig.update_yaxes(automargin=True, showgrid=grid_axis == "y", gridcolor="#E2E8F0", zeroline=False)
    st.plotly_chart(fig, theme=None, key=f"chart_{key}",
                    config={"displayModeBar": False, "scrollZoom": False})


def label_bars(fig, *, horizontal=False, money=False, font_size=12):
    """Label nonzero bars and reserve space beyond the largest bar."""
    axis = "x" if horizontal else "y"
    largest = 0
    for bar in fig.data:
        values = getattr(bar, axis)
        largest = max(largest, max(values, default=0))
        bar.update(
            text=[(f"\u20b9{value:,.2f}" if money else f"{value:,.0f}") if value else ""
                  for value in values],
            textposition="outside", textangle=0, textfont=dict(size=font_size),
            cliponaxis=False,
        )
    scale = 1.52 if horizontal else 1.28
    layout_axis = fig.update_xaxes if horizontal else fig.update_yaxes
    layout_axis(range=[0, max(1, largest * scale)], tickformat=",.0f")


def show_kpis(cards, columns=3):
    """Render numerical and text KPIs with the same sizing and wrapping."""
    tiles = "".join(
        f'<div class="bi-kpi"><p class="bi-kpi-label">{escape(label)}</p>'
        f'<p class="bi-kpi-value">{escape(str(value))}</p></div>'
        for label, value in cards
    )
    st.html(f'<div class="bi-kpis"><div class="bi-kpi-grid" style="--columns:{columns}">'
            f'{tiles}</div></div>')


def show_overview(orders, metrics, start, end, product_filtered):
    average_label = "Avg. selected-product order value" if product_filtered else "Average order value before GST"
    basket_label = "Avg. selected-product basket" if product_filtered else "Average basket size"
    basket = metrics["average_basket"]
    show_kpis((
        ("Sales before GST", rupees(metrics["sales"])),
        ("Orders", f"{metrics['orders']:,}"),
        (average_label, rupees(metrics["average_order"])),
        ("Pizzas sold", f"{metrics['pizzas']:,}"),
        ("Unique customers", f"{metrics['customers']:,}"),
        (basket_label, f"{basket:.2f} pizzas" if basket is not None else "Unavailable"),
    ))
    if product_filtered:
        st.caption(f"{metrics['lines']:,} matching order lines. Sales and averages include selected products only. "
                   "Recorded GST and billed totals are available when all products are selected.")
    else:
        st.caption(f"GST {rupees(metrics['gst'])} | Total billed {rupees(metrics['billed'])} "
                   f"| {metrics['lines']:,} order lines")
    if orders.empty:
        st.info("No synthetic orders match the applied filters.")
        return

    month_key = orders["ordered_at"].dt.strftime("%Y-%m")
    months = pd.period_range(start, end, freq="M").astype(str)
    monthly = orders.groupby(month_key)["subtotal_paise"].sum().reindex(months, fill_value=0) / 100
    st.subheader("Monthly sales")
    st.caption(f"{monthly.idxmax()} recorded the highest sales in this selection "
               f"({rupees(monthly.max() * 100)} before GST).")
    fig = px.line(x=monthly.index, y=monthly.values, markers=True,
                  labels={"x": "Month (UTC)", "y": "Sales before GST (INR)"},
                  color_discrete_sequence=[TEAL])
    fig.update_traces(marker=dict(size=9, line=dict(color="#FFFFFF", width=1)),
                      line=dict(width=3),
                      hovertemplate="%{x}<br>INR %{y:,.2f}<extra></extra>")
    if len(monthly) <= 3:
        fig.update_traces(mode="lines+markers+text", text=[f"\u20b9{amount:,.2f}" for amount in monthly],
                          textposition="top center", cliponaxis=False)
        fig.update_yaxes(range=[0, max(monthly) * 1.22])
    fig.update_xaxes(type="category", categoryorder="array", categoryarray=months.tolist())
    fig.update_yaxes(tickformat=",.0f")
    plot(fig, "monthly", grid_axis="y")
    st.caption("November 2026 includes only 1-28 November. The selected dates can also cut a month short.")

    weekday = orders["ordered_at"].dt.day_name().value_counts().reindex(WEEKDAYS, fill_value=0)
    hours = orders["ordered_at"].dt.hour.value_counts().reindex(range(24), fill_value=0)
    left, right = st.columns([1, 1.55], gap="medium")
    with left:
        st.subheader("Orders by weekday")
        fig = px.bar(x=weekday.index, y=weekday.values,
                     labels={"x": "Weekday (UTC)", "y": "Orders"}, color_discrete_sequence=[BLUE])
        fig.update_xaxes(tickangle=-30)
        fig.update_traces(hovertemplate="%{x}<br>%{y:,.0f} orders<extra></extra>")
        label_bars(fig)
        plot(fig, "weekday")
        st.caption("Totals depend on how often each weekday occurs in the selected dates.")
    with right:
        st.subheader("Orders by UTC hour")
        fig = px.bar(x=hours.index, y=hours.values,
                     labels={"x": "Hour of day (UTC)", "y": "Orders"}, color_discrete_sequence=[INDIGO])
        fig.update_xaxes(dtick=3)
        fig.update_traces(hovertemplate="%{x:02.0f}:00 UTC<br>%{y:,.0f} orders<extra></extra>")
        label_bars(fig, font_size=10)
        plot(fig, "hour")
        st.caption("Hours are UTC. Indian local time is UTC+05:30.")


def show_products(items):
    if items.empty:
        show_kpis((("Best-selling pizza by units", "Unavailable"),
                   ("Highest pre-GST sales", "Unavailable"), ("Most purchased size", "Unavailable")))
        st.info("No order lines match the applied filters.")
        return

    ranking = items.groupby(["pizza_name", "pizza_category"], as_index=False).agg(
        pizzas=("quantity", "sum"), revenue=("line_total_paise", "sum")
    )
    ranking["pizza_label"] = ranking["pizza_name"] + " (" + ranking["pizza_category"] + ")"
    size_units = items.groupby("size")["quantity"].sum().reindex(SIZES, fill_value=0)
    top_units = ranking.loc[ranking["pizzas"].idxmax()]
    top_revenue = ranking.loc[ranking["revenue"].idxmax()]
    highlights = (
        ("Best-selling pizza by units", top_units["pizza_label"]),
        ("Highest pre-GST sales", top_revenue["pizza_label"]),
        ("Most purchased size", size_units.idxmax()),
    )
    show_kpis(highlights)
    st.caption(
        f"{len(items):,} matching lines  |  {items['quantity'].sum():,} pizzas  "
        f"|  {rupees(items['line_total_paise'].sum())} before GST"
    )

    view = st.radio("Compare products by", ["Sales before GST", "Pizzas sold"], horizontal=True)
    field = "revenue" if view == "Sales before GST" else "pizzas"
    label = "Sales before GST (INR)" if field == "revenue" else "Pizzas sold"
    ranking = ranking.sort_values(field, ascending=False)
    ranking["chart_value"] = ranking[field] / 100 if field == "revenue" else ranking[field]
    denominator = ranking[field].sum()
    ranking["contribution"] = ranking[field] / denominator if denominator else 0.0
    st.subheader("Pizza ranking")
    st.caption(f"Hover for each pizza's share of {view.lower()} across all matching lines.")
    fig = px.bar(ranking, x="chart_value", y="pizza_label", orientation="h",
                 color="pizza_label", color_discrete_map=PRODUCT_COLORS,
                 category_orders={"pizza_label": ranking["pizza_label"].tolist()},
                 labels={"chart_value": label, "pizza_label": "Pizza"},
                 custom_data=["contribution"])
    amount = "INR %{x:,.2f}" if field == "revenue" else "%{x:,.0f} pizzas"
    fig.update_traces(hovertemplate=f"%{{y}}<br>{amount}<br>Share of filtered total: "
                                    "%{customdata[0]:.2%}<extra></extra>")
    label_bars(fig, horizontal=True, money=field == "revenue")
    plot(fig, "pizza_ranking", height=300)

    left, right = st.columns(2)
    with left:
        st.subheader("Pizza size distribution")
        fig = px.bar(x=size_units.index, y=size_units.values, color=size_units.index,
                     category_orders={"x": SIZES}, color_discrete_map=SIZE_COLORS,
                     labels={"x": "Size", "y": "Pizzas sold", "color": "Size"})
        fig.update_traces(hovertemplate="%{x}<br>%{y:,.0f} pizzas<extra></extra>")
        fig.update_traces(marker_line=dict(color="#115E59", width=1))
        label_bars(fig)
        plot(fig, "size")
    with right:
        st.subheader("Veg vs Non-Veg")
        category = items.groupby("pizza_category")[
            "line_total_paise" if field == "revenue" else "quantity"
        ].sum().reindex(CATEGORY_COLORS, fill_value=0)
        category_values = category / 100 if field == "revenue" else category
        fig = px.bar(x=category.index, y=category_values, color=category.index,
                     color_discrete_map=CATEGORY_COLORS, labels={"x": "Category", "y": label})
        fig.update_traces(hovertemplate="%{x}<br>INR %{y:,.2f}<extra></extra>" if field == "revenue"
                          else "%{x}<br>%{y:,.0f} pizzas<extra></extra>")
        label_bars(fig, money=field == "revenue")
        plot(fig, "category")
    st.caption("Product rankings describe simulated purchases. They cannot establish customer preferences.")


def describe(values):
    q1, q3 = values.quantile([0.25, 0.75])
    return pd.Series({
        "Mean": values.mean(), "Median": values.median(),
        "Minimum": values.min(), "Maximum": values.max(),
        "Sample standard deviation": values.std(), "First quartile (Q1)": q1,
        "Third quartile (Q3)": q3, "Interquartile range (IQR)": q3 - q1,
    })


def show_customers(orders, metrics, product_filtered):
    values = orders["subtotal_paise"]
    baskets = orders["pizza_count"]
    rate = metrics["repeat_rate"]
    show_kpis((
        ("Repeat customers", f"{metrics['repeat_customers']:,}"),
        ("Repeat customer rate", f"{rate:.2%}" if rate is not None else "Unavailable"),
    ), columns=2)
    value_label = "Selected-product spending before GST" if product_filtered else "Order value before GST"
    st.caption(f"{value_label}: average {rupees(metrics['average_order'])} "
               f"| median {rupees(values.median())}")
    st.caption("Repeat customers placed at least two matching orders in the applied scope. "
               "Purchase frequency in this synthetic dataset cannot establish loyalty.")
    if product_filtered:
        st.caption("Order values and basket sizes include only matching products, so they may represent part of an invoice.")
    if orders.empty:
        st.info("No matching orders. Averages and descriptive statistics are unavailable.")
        return

    frequency = orders.groupby("customer_id").size().value_counts().sort_index()
    frequency = frequency.reindex(range(1, int(frequency.index.max()) + 1), fill_value=0)
    st.subheader("Customer purchase frequency")
    fig = px.bar(x=frequency.index, y=frequency.values,
                 labels={"x": "Orders per customer", "y": "Customers"}, color_discrete_sequence=["#0891B2"])
    fig.update_xaxes(dtick=1)
    fig.update_traces(hovertemplate="%{x} orders per customer<br>%{y:,.0f} customers<extra></extra>")
    label_bars(fig)
    plot(fig, "frequency")

    left, right = st.columns(2)
    with left:
        st.subheader("Order value distribution")
        fig = px.histogram(x=values / 100, nbins=20, labels={"x": f"{value_label} (INR)"},
                           color_discrete_sequence=[TURQUOISE])
        fig.update_layout(bargap=0)
        fig.update_xaxes(tickformat=",.0f", hoverformat=",.2f")
        fig.update_yaxes(title="Orders", rangemode="tozero", tickformat=",.0f")
        fig.update_traces(
            marker_line=dict(color="#115E59", width=1.25),
            texttemplate="%{y:,.0f}", textposition="outside", textangle=0,
            textfont=dict(size=11), cliponaxis=False,
            hovertemplate="INR %{x}<br>%{y:,.0f} orders<extra></extra>",
        )
        plot(fig, "histogram")
    with right:
        st.subheader("Order value box plot")
        fig = px.box(x=values / 100, points="outliers", labels={"x": f"{value_label} (INR)"},
                     color_discrete_sequence=["#7C3AED"])
        fig.update_xaxes(hoverformat=",.2f")
        plot(fig, "box", grid_axis="x")

    st.header("Descriptive statistics")
    stats = pd.DataFrame({
        value_label: describe(values).map(lambda value: rupees(value) if pd.notna(value) else "-"),
        "Basket size (pizzas)": describe(baskets).map(lambda value: f"{value:.2f}" if pd.notna(value) else "-"),
    }).rename_axis("Statistic")
    st.dataframe(stats, width="stretch", height="auto",
                 column_config={"_index": st.column_config.TextColumn("Statistic")})
    st.caption(
        "Q1 and Q3 mark the 25th and 75th percentiles. The IQR is Q3 minus Q1. "
        "The box plot flags values beyond 1.5 IQRs from the box. All valid orders are included. "
        "Sample standard deviation needs at least two orders."
    )


def reset_filters():
    st.session_state["date_mode"] = "All Dates"
    st.session_state.pop("date_range", None)
    st.session_state.pop("applied_filters", None)
    st.session_state.update(category=ALL_CATEGORIES, variety=ALL_PIZZAS, size=ALL_SIZES)


def select_filter(label, options, key, format_func=str):
    # Restore the All value if this session still holds a selection from an older widget.
    if st.session_state.get(key, options[0]) not in options:
        st.session_state[key] = options[0]
    return st.selectbox(label, options, key=key, format_func=format_func)


def show_filters(items, first, last):
    # Historical line categories agree with the catalog and stay visible when dates narrow.
    pizza_categories = items.drop_duplicates("pizza_name").set_index("pizza_name")["pizza_category"]
    pizza_labels = {ALL_PIZZAS: ALL_PIZZAS, **{
        name: f"{name} ({category})" for name, category in pizza_categories.items()
    }}
    default_scope = ("All Dates", (first, last), ALL_CATEGORIES, ALL_PIZZAS, ALL_SIZES)
    applied = st.session_state.setdefault("applied_filters", default_scope)
    with st.sidebar:
        st.header("Filters")
        st.caption("Applied filters update all three tabs.")
        date_mode = select_filter("Order dates (UTC)", ["All Dates", "Custom Date Range"], "date_mode")
        dates = (first, last)
        if date_mode == "Custom Date Range":
            if st.session_state.get("date_range", dates) is None:
                st.session_state["date_range"] = dates
            dates = st.date_input("Custom dates (UTC)", (first, last), min_value=first,
                                  max_value=last, key="date_range")
        st.caption("November 2026 is incomplete (1 to 28 November).")

        category = select_filter("Category", CATEGORIES, "category")
        varieties = [ALL_PIZZAS] + [
            name for name in PIZZA_ORDER if name in pizza_categories
            and (category == ALL_CATEGORIES or pizza_categories[name] == category)
        ]
        if st.session_state.get("variety_category") != category:
            # Reapply a compatible choice when Streamlit rebuilds the list of options.
            previous = st.session_state.get("variety", ALL_PIZZAS)
            st.session_state["variety"] = previous if previous in varieties else ALL_PIZZAS
            st.session_state["variety_category"] = category
        variety = select_filter("Pizza variety", varieties, "variety", pizza_labels.get)
        size = select_filter("Pizza size", [ALL_SIZES, *SIZES], "size")
        pending = (date_mode, tuple(dates), category, variety, size)
        if st.button("Apply Filters", key="apply-filters", type="primary",
                     width="stretch", disabled=len(dates) != 2):
            applied = pending
            st.session_state["applied_filters"] = applied
        st.button("Reset Filters", key="reset-filters", on_click=reset_filters, width="stretch")
        if pending != applied:
            st.caption("Select both dates to apply this range." if len(dates) != 2
                       else "Unapplied changes. Click Apply Filters to update the dashboard.")

        date_label, applied_dates, applied_category, applied_variety, applied_size = applied
        with st.container(border=True, key="filter-summary"):
            st.markdown("**Active selections**")
            start, end = applied_dates
            st.caption(f"{date_label} | {start:%d %b %Y} to {end:%d %b %Y} UTC")
            st.caption(f"{applied_category} | {pizza_labels[applied_variety]} | {applied_size}")

    return (applied_dates, None if applied_category == ALL_CATEGORIES else applied_category,
            None if applied_variety == ALL_PIZZAS else applied_variety,
            None if applied_size == ALL_SIZES else applied_size)


def main(database=DATABASE):
    st.set_page_config(page_title="Pizza Sales Analytics", layout="wide")
    st.html("""
        <style>
            .sales-heading {
                background: #1E293B; color: #F8FAFC; border-radius: .75rem;
                border-top: .25rem solid #0F766E; padding: .9rem 1.15rem;
            }
            .sales-heading h1 { color: #fff; padding: 0; margin: 0; font-size: 2.125rem; font-weight: 700; }
            .sales-heading p { color: #E2E8F0; margin: .3rem 0 0; }
            .stMain h2 { font-size: 1.625rem; font-weight: 700; }
            .stMain h3 { font-size: 1.375rem; font-weight: 650; }
            .stMain [data-testid="stCaptionContainer"] p { color: light-dark(#64748B, #94A3B8); }
            [data-testid="stSidebar"] { background: #1E293B; }
            [data-testid="stSidebar"] :is(h2, h3, p) { color: #F8FAFC; }
            [data-testid="stSidebar"] label p { font-size: .94rem; font-weight: 600; }
            [data-testid="stSidebar"] [data-baseweb="select"] > div,
            [data-testid="stSidebar"] [data-baseweb="input"] {
                background: #334155; border-color: #64748B; color: #F8FAFC;
            }
            [data-testid="stSidebar"] [data-baseweb="select"] :is(span, input, svg),
            [data-testid="stSidebar"] [data-baseweb="input"] input { color: #F8FAFC; }
            .st-key-apply-filters button:not(:disabled) { background: #0F766E; color: #fff; border-color: #5EEAD4; }
            .st-key-apply-filters button:not(:disabled):hover { background: #115E59; color: #fff; }
            .st-key-reset-filters button { background: #334155; color: #fff; border-color: #64748B; }
            .st-key-filter-summary { background: #334155; }
            .bi-kpis { container-type: inline-size; }
            .bi-kpi-grid { display: grid; grid-template-columns: repeat(var(--columns), minmax(0, 1fr));
                           grid-auto-rows: 1fr; gap: .7rem; }
            .bi-kpi {
                display: flex; flex-direction: column; justify-content: flex-start;
                min-height: 8.375rem; padding: .85rem 1rem; border-radius: .7rem;
                background: #0F766E; color: #fff; border: 1px solid rgba(255,255,255,.24);
            }
            .bi-kpi p { color: #fff; font-weight: 700; overflow-wrap: anywhere; }
            .bi-kpi .bi-kpi-label { margin: 0 0 .35rem; font-size: 1.0625rem; line-height: 1.25; }
            .bi-kpi .bi-kpi-value { margin: 0; font-size: 2.125rem; line-height: 1.16; }
            @container (max-width: 700px) {
                .bi-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            }
            @container (max-width: 430px) {
                .bi-kpi-grid { grid-template-columns: minmax(0, 1fr); }
            }
        </style>
        <div class="sales-heading">
            <h1>Pizza Sales Analytics</h1>
            <p>Synthetic sales, product mix and customer purchasing. Amounts in INR, dates in UTC.</p>
        </div>
    """)
    try:
        orders, items = load_data(database)
    except (OSError, sqlite3.Error, pd.errors.DatabaseError):
        st.error("Could not read the demo database. Check that pizza_demo.db exists under fresh_dominos/instance.")
        return
    if orders.empty:
        st.info("The demo database contains no synthetic orders.")
        return

    first = orders["ordered_at"].min().date()
    last = orders["ordered_at"].max().date()
    dates, category, variety, size = show_filters(items, first, last)

    start, end = dates
    orders, items = filter_sales(orders, items, dates, category, variety, size)
    product_filtered = any(value is not None for value in (category, variety, size))
    metrics = sales_summary(orders, items)
    overview, products, customers = st.tabs(
        ["Sales Overview", "Product Analysis", "Customer and Order Analysis"]
    )
    with overview:
        show_overview(orders, metrics, start, end, product_filtered)
    with products:
        show_products(items)
    with customers:
        show_customers(orders, metrics, product_filtered)
    with st.expander("About the data"):
        st.write(
            "The dataset is synthetic and independent of Domino's. Monthly changes do not establish "
            "seasonality. Sales show what was billed in the simulation. Profitability requires cost data."
        )


if __name__ == "__main__":
    main()
