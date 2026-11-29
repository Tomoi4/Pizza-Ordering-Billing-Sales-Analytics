"""Load and validate the Phase 5 historical dataset in the existing demo database."""

from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta
import random
from secrets import token_urlsafe
import sqlite3

from werkzeug.security import generate_password_hash

from .app import DATABASE_PATH, GST_PERCENT, MAX_QUANTITY, SIZE_PRICES, gst_paise, price_to_paise

SEED = 20261129
CUSTOMER_COUNT = 100
ORDER_COUNT = 1_000
START = datetime(2026, 6, 1)
END = datetime(2026, 11, 29)  # Exclusive UTC bound.
EMAIL_PATTERN = "phase5-pizza-%@example.com"
REFERENCE_PATTERN = "SYN-2026-%"


def customer_email(number):
    return f"phase5-pizza-{number:03d}@example.com"


def order_reference(number):
    return f"SYN-2026-{number:04d}"


def catalog(connection):
    """Read all available size options and convert their stored prices to paise."""
    pizzas = connection.execute("SELECT * FROM pizza ORDER BY id").fetchall()
    if len(pizzas) != 4:
        raise ValueError("Expected the existing four-product catalog.")
    options = {}
    for pizza in pizzas:
        for size, column in SIZE_PRICES.items():
            price = price_to_paise(pizza[column])
            if not pizza["name"] or not pizza["type"] or price <= 0:
                raise ValueError("The catalog has a missing label or nonpositive price.")
            options[pizza["id"], size] = (pizza["name"], pizza["type"], price)
    return options


def preserved_records(connection):
    """Keep a private in-memory comparison of rows outside this batch."""
    return {
        table: connection.execute(sql, parameters).fetchall()
        for table, sql, parameters in (
            ("user", "SELECT * FROM user WHERE email IS NULL OR lower(trim(email)) NOT LIKE ? ORDER BY id",
             (EMAIL_PATTERN,)),
            ("orders", "SELECT * FROM orders WHERE data_source = 'application' ORDER BY id", ()),
            ("order_items", "SELECT i.* FROM order_items i JOIN orders o ON o.id = i.order_id "
                            "WHERE o.data_source = 'application' ORDER BY i.id", ()),
            ("cart_item", "SELECT * FROM cart_item ORDER BY id", ()),
            ("pizza", "SELECT * FROM pizza ORDER BY id", ()),
        )
    }


def generate(connection, options):
    rng = random.Random(SEED)
    customers = []
    for number in range(1, CUSTOMER_COUNT + 1):
        details = (
            f"Fictional Pizza Customer {number:03d}",
            customer_email(number),
            f"0000000{number:03d}",  # Deliberately outside the app's Indian mobile format.
            f"Imaginary Pizza Lane, Demo District {number:03d}",
        )
        customer_id = connection.execute(
            "INSERT INTO user (name, email, phone, address, password) VALUES (?, ?, ?, ?, ?)",
            (*details, generate_password_hash(token_urlsafe(32))),
        ).lastrowid
        customers.append((customer_id, *details))

    # Give each customer one purchase, then choose the remaining customers uniformly.
    buyers = customers + rng.choices(customers, k=ORDER_COUNT - CUSTOMER_COUNT)
    rng.shuffle(buyers)
    duration = int((END - START).total_seconds())
    for number, (customer_id, *details) in enumerate(buyers, start=1):
        purchased_at = START + timedelta(seconds=rng.randrange(duration))
        # Sample distinct pizza/size pairs to match the database uniqueness rule.
        lines = []
        for pizza_id, size in rng.sample(list(options), k=rng.randint(1, 4)):
            name, category, unit_price = options[pizza_id, size]
            quantity = rng.randint(1, 4)
            lines.append((pizza_id, name, category, size, quantity, unit_price, unit_price * quantity))

        subtotal = sum(line[-1] for line in lines)
        gst = gst_paise(subtotal)
        order_id = connection.execute(
            "INSERT INTO orders (reference, customer_id, ordered_at, subtotal_paise, gst_rate_percent, "
            "gst_paise, total_paise, data_source, customer_name, customer_email, customer_phone, "
            "customer_address) VALUES (?, ?, ?, ?, ?, ?, ?, 'synthetic', ?, ?, ?, ?)",
            (order_reference(number), customer_id, purchased_at.isoformat(sep=" ", timespec="microseconds"),
             subtotal, GST_PERCENT, gst, subtotal + gst, *details),
        ).lastrowid
        connection.executemany(
            "INSERT INTO order_items (order_id, pizza_id, pizza_name, pizza_category, size, quantity, "
            "unit_price_paise, line_total_paise) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(order_id, *line) for line in lines],
        )


def validate(connection, options, before):
    """Check the finished batch before allowing the transaction to commit."""
    customers = connection.execute(
        "SELECT * FROM user WHERE lower(trim(email)) LIKE ?", (EMAIL_PATTERN,)
    ).fetchall()
    orders = connection.execute("SELECT * FROM orders WHERE data_source = 'synthetic'").fetchall()
    items = connection.execute(
        "SELECT i.* FROM order_items i JOIN orders o ON o.id = i.order_id WHERE o.data_source = 'synthetic'"
    ).fetchall()

    totals = defaultdict(int)
    for item in items:
        totals[item["order_id"]] += item["line_total_paise"]
    customers_by_id = {customer["id"]: customer for customer in customers}
    customer_fields = ("name", "email", "phone", "address")
    order_customer_fields = tuple(f"customer_{field}" for field in customer_fields)
    dates = [datetime.fromisoformat(order["ordered_at"]) for order in orders]
    refs = {order["reference"] for order in orders}

    checks = {
        "100 fictional customer accounts with hashes": len(customers) == CUSTOMER_COUNT
        and {customer["email"] for customer in customers} == {customer_email(n) for n in range(1, CUSTOMER_COUNT + 1)}
        and all(customer["password"] and customer["password"].startswith("scrypt:") for customer in customers),
        "1,000 synthetic orders with items": len(orders) == ORDER_COUNT
        and all(order["id"] in totals for order in orders),
        "No missing required values": all(
            all(value is not None and (not isinstance(value, str) or value.strip()) for value in row)
            for row in (*customers, *orders, *items)
        ),
        "No duplicate or unexpected order references": refs == {order_reference(n) for n in range(1, ORDER_COUNT + 1)}
        and connection.execute("SELECT 1 FROM orders GROUP BY reference HAVING count(*) > 1").fetchone() is None,
        "Valid quantities, catalog snapshots, and line totals": all(
            type(item["quantity"]) is int and 1 <= item["quantity"] <= MAX_QUANTITY
            and (item["pizza_name"], item["pizza_category"], item["unit_price_paise"])
            == options.get((item["pizza_id"], item["size"]))
            and item["line_total_paise"] == item["unit_price_paise"] * item["quantity"]
            for item in items
        ),
        "SQLite integrity and foreign keys": connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        and not connection.execute("PRAGMA foreign_key_check").fetchall(),
        "Dates within 1 June through 28 November 2026 UTC": bool(dates)
        and all(START <= date < END for date in dates),
        "Subtotals equal item totals": all(order["subtotal_paise"] == totals[order["id"]] for order in orders),
        "GST rounds half-up and grand totals reconcile": all(
            order["gst_rate_percent"] == GST_PERCENT
            and order["gst_paise"] == (order["subtotal_paise"] * GST_PERCENT + 50) // 100
            and order["total_paise"] == order["subtotal_paise"] + order["gst_paise"]
            for order in orders
        ),
        "Synthetic and application-generated data stay separate": {order["customer_id"] for order in orders}
        == customers_by_id.keys()
        and all(
            tuple(order[field] for field in order_customer_fields)
            == tuple(customers_by_id[order["customer_id"]][field] for field in customer_fields)
            for order in orders
        )
        and not connection.execute(
            "SELECT 1 FROM orders o JOIN user u ON o.customer_id = u.id "
            "WHERE o.data_source = 'application' AND (lower(trim(u.email)) LIKE ? OR o.reference LIKE ?)",
            (EMAIL_PATTERN, REFERENCE_PATTERN),
        ).fetchall(),
        "Application accounts, saved invoices, catalog, and carts preserved": preserved_records(connection) == before
        and not connection.execute(
            "SELECT 1 FROM cart_item c JOIN user u ON c.user_id = u.id WHERE lower(trim(u.email)) LIKE ?",
            (EMAIL_PATTERN,),
        ).fetchall(),
    }
    failures = [name for name, passed in checks.items() if not passed]
    if failures:
        raise ValueError("Validation failed: " + "; ".join(failures))
    return list(checks), len(items), min(dates), max(dates)


def main(database_path=DATABASE_PATH):
    # mode=rw requires the existing file and prevents accidental database creation.
    with closing(sqlite3.connect(database_path.as_uri() + "?mode=rw", uri=True, timeout=15)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("PRAGMA user_version").fetchone()[0] != 2:
                raise ValueError("Use the existing schema version 2 demo database.")

            before = preserved_records(connection)
            options = catalog(connection)
            already_present = connection.execute(
                "SELECT EXISTS (SELECT 1 FROM user WHERE lower(trim(email)) LIKE ?) "
                "OR EXISTS (SELECT 1 FROM orders WHERE data_source = 'synthetic' OR reference LIKE ?)",
                (EMAIL_PATTERN, REFERENCE_PATTERN),
            ).fetchone()[0]
            if not already_present:
                generate(connection, options)
            # Partial, conflicting, or unexpected batches fail validation without being duplicated.
            checks, item_count, earliest, latest = validate(connection, options, before)
            counts = {table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                      for table in ("user", "pizza", "cart_item", "orders", "order_items")}

    print("Existing batch verified; no data inserted." if already_present else "Synthetic batch inserted.")
    for check in checks:
        print(f"PASS: {check}")
    print(f"Synthetic customers: {CUSTOMER_COUNT}; orders: {ORDER_COUNT}; order items: {item_count}")
    print(f"Actual UTC range: {earliest:%Y-%m-%d %H:%M:%S} to {latest:%Y-%m-%d %H:%M:%S}")
    print("Table totals:", counts)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, sqlite3.Error) as error:
        raise SystemExit(f"No data committed. {error}") from None
