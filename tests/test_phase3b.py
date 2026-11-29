from contextlib import closing
from html import unescape
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

os.environ.setdefault("PIZZA_SECRET_KEY", token_urlsafe(32))
from fresh_dominos.app import CartItem, Order, OrderItem, Pizza, User, create_app, db, gst_paise, price_to_paise


PASSWORD = "Fictional demo passphrase"
FORM = {
    "name": "  Demo Person  ",
    "email": "  DEMO@EXAMPLE.TEST  ",
    "password": PASSWORD,
    "phone": "  6000000000  ",
    "address": "  Demo address  ",
}


class FoundationTests(unittest.TestCase):
    def test_dependency_compatibility(self):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "pip", "--disable-pip-version-check", "check"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(sys.version_info[:2], (3, 11))
        self.assertNotEqual(sys.prefix, sys.base_prefix)


class ShopTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.database = Path(temp.name) / "isolated.db"
        self.app = create_app(self.database)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.initialize(self.app)

    def initialize(self, app, expected=0):
        with app.app_context():
            self.addCleanup(db.engine.dispose)
        result = app.test_cli_runner().invoke(args=["init-db"])
        self.assertEqual(result.exit_code, expected, result.output or repr(result.exception))
        return result

    def token(self, page="/login", client=None):
        html = (client or self.client).get(page).get_data(as_text=True)
        match = re.search(r'name="csrf_token" value="([^"]+)"', html)
        self.assertIsNotNone(match)
        return match.group(1)

    def register(self, data=None, client=None):
        client = client or self.client
        return client.post("/register", data={
            **(FORM if data is None else data), "csrf_token": self.token("/register", client),
        })

    def sign_in(self, client=None, email=" demo@example.test ", path="/login", password=PASSWORD):
        client = client or self.client
        return client.post(path, data={
            "email": email, "password": password, "csrf_token": self.token("/login", client),
        })

    def post_cart(self, path, data=None, client=None):
        client = client or self.client
        return client.post(path, data={**(data or {}), "csrf_token": self.token("/menu", client)})

    def add(self, quantity="2", **extra):
        return self.post_cart("/add_multiple", {"size_1": "Small", "quantity_1": quantity, **extra})

    def cart_rows(self):
        with self.app.app_context():
            return [
                (item.id, item.user_id, item.pizza_id, item.size, item.quantity)
                for item in db.session.scalars(db.select(CartItem).order_by(CartItem.id))
            ]

    def authenticated(self):
        self.assertEqual(self.register().status_code, 302)
        self.assertEqual(self.sign_in().location, "/menu")

    def test_registration_normalization_and_hash(self):
        self.assertEqual(self.register().location, "/login")
        with self.app.app_context():
            user = db.session.scalar(db.select(User))
            self.assertEqual((user.name, user.email, user.phone, user.address),
                             ("Demo Person", "demo@example.test", "6000000000", "Demo address"))
            self.assertNotEqual(user.password, PASSWORD)
            self.assertTrue(check_password_hash(user.password, PASSWORD))

    def test_invalid_registration(self):
        for data in (
            {}, {**FORM, "email": "bad"}, {**FORM, "password": "short"},
            {**FORM, "phone": "5000000000"}, {**FORM, "address": " "},
            {**FORM, "name": "n" * 101}, {**FORM, "password": "x" * 129},
        ):
            with self.subTest(fields=list(data)):
                self.assertEqual(self.register(data).status_code, 400)
        with self.app.app_context():
            self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(User)), 0)

    def test_case_variant_duplicate_and_database_index(self):
        self.assertEqual(self.register().status_code, 302)
        duplicate = self.register({**FORM, "email": "DeMo@example.TEST"})
        self.assertEqual(duplicate.status_code, 409)
        with self.app.app_context():
            db.session.add(User(email=" DEMO@EXAMPLE.TEST "))
            with self.assertRaises(IntegrityError):
                db.session.commit()
            db.session.rollback()

    def test_login_logout_and_redirect_policy(self):
        self.register()
        denied = self.sign_in(password="incorrect")
        self.assertEqual(denied.status_code, 401)
        self.assertIn("Invalid email or password", denied.get_data(as_text=True))
        old_token = self.token()
        login = self.sign_in(path="/login?next=https://example.test", email=" DEMO@EXAMPLE.TEST ")
        self.assertEqual(login.location, "/menu")
        cookie = login.headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertNotIn("; Secure", cookie)
        self.assertNotEqual(old_token, self.token("/menu"))
        self.assertEqual(self.client.get("/logout").status_code, 405)
        self.assertEqual(self.post_cart("/logout").location, "/login")
        self.assertEqual(urlsplit(self.client.get("/cart").location).path, "/login")

    def test_https_cookie_option(self):
        with patch.dict(os.environ, {"PIZZA_SECURE_COOKIE": "1"}):
            secured_app = create_app(self.database)
        response = secured_app.test_client().get("/login")
        self.assertIn("; Secure", response.headers["Set-Cookie"])

    def test_csrf_and_post_only_methods(self):
        for path in ("/register", "/login"):
            self.assertEqual(self.client.post(path).status_code, 400)
        self.authenticated()
        for path in ("/logout", "/add_multiple", "/update_item/1", "/remove_item/1", "/place_order"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 405)
                self.assertEqual(self.client.post(path, data={"csrf_token": "wrong"}).status_code, 400)
        other_token = self.token(client=self.app.test_client())
        self.assertEqual(self.client.post("/add_multiple", data={"csrf_token": other_token}).status_code, 400)

    def test_signed_out_protection(self):
        for path in ("/menu", "/cart", "/orders", "/invoice/1"):
            self.assertEqual(urlsplit(self.client.get(path).location).path, "/login")
        csrf = self.token()
        for path in ("/logout", "/add_multiple", "/update_item/1", "/remove_item/1", "/place_order"):
            response = self.client.post(path, data={"csrf_token": csrf})
            self.assertEqual(urlsplit(response.location).path, "/login")

    def test_cart_ownership(self):
        self.authenticated()
        self.add()
        item = self.cart_rows()[0]
        other = self.app.test_client()
        self.register({**FORM, "email": "other@example.test"}, other)
        self.sign_in(other, email="other@example.test")
        self.assertIn("Your cart is empty", other.get("/cart").get_data(as_text=True))
        self.assertEqual(other.get("/invoice/1").status_code, 404)
        self.assertEqual(self.post_cart(f"/update_item/{item[0]}", {"quantity": "5"}, other).status_code, 404)
        self.assertEqual(self.post_cart(f"/remove_item/{item[0]}", client=other).status_code, 404)
        self.assertEqual(self.cart_rows(), [item])

    def test_add_merge_and_ignore_submitted_price(self):
        self.authenticated()
        self.assertEqual(self.add(price_1="0.01", quantity_2="0", size_2="Medium").location, "/cart")
        self.assertEqual(self.add("1").location, "/cart")
        self.assertEqual(self.add("1", size_1="Large").location, "/cart")
        self.assertEqual([row[2:] for row in self.cart_rows()], [(1, "Small", 3), (1, "Large", 1)])
        html = self.client.get("/cart").get_data(as_text=True)
        self.assertIn("199.00", html)
        self.assertNotIn("0.01", html)

    def test_invalid_adds_are_atomic(self):
        self.authenticated()
        for extra in (
            {"quantity_1": "-1"}, {"quantity_1": "1.5"}, {"quantity_1": "11"},
            {"quantity_1": "bad"}, {"quantity_1": ""}, {"size_1": "Extra"},
            {"quantity_999": "1"}, {"size_999": "Small"},
        ):
            with self.subTest(data=extra):
                self.assertEqual(self.add(quantity_2="2", size_2="Large", **extra).location, "/menu")
                self.assertEqual(self.cart_rows(), [])
        self.add("10")
        self.assertEqual(self.post_cart("/add_multiple", {
            "quantity_2": "2", "size_2": "Large", "quantity_1": "1", "size_1": "Small",
        }).location, "/menu")
        self.assertEqual([row[2:] for row in self.cart_rows()], [(1, "Small", 10)])

    def test_update_remove_and_empty_checkout(self):
        self.authenticated()
        self.assertEqual(self.add("0").location, "/menu")
        self.assertEqual(self.post_cart("/place_order").location, "/cart")
        self.add()
        item_id = self.cart_rows()[0][0]
        for value in ("0", "11", "-1", "2.5", "bad"):
            self.post_cart(f"/update_item/{item_id}", {"quantity": value})
            self.assertEqual(self.cart_rows()[0][-1], 2)
        self.assertEqual(self.post_cart(f"/update_item/{item_id}", {"quantity": "10"}).location, "/cart")
        self.assertEqual(self.cart_rows()[0][-1], 10)
        self.assertEqual(self.post_cart(f"/remove_item/{item_id}").location, "/cart")
        self.assertEqual(self.cart_rows(), [])

    def test_saved_invoice_matches_example_cart(self):
        self.authenticated()
        self.post_cart("/add_multiple", {
            "quantity_1": "2", "size_1": "Large", "quantity_2": "1", "size_2": "Medium",
            "quantity_3": "1", "size_3": "Medium", "quantity_4": "1", "size_4": "Small",
        })
        cart = self.client.get("/cart")
        invoice = self.checkout().location
        self.assertRegex(invoice, r"^/invoice/[0-9]+$")
        for response in (cart, self.client.get(invoice)):
            self.assertEqual(response.status_code, 200)
            for amount in ("1,755.00", "87.75", "1,842.75"):
                self.assertIn(chr(8377) + amount, response.get_data(as_text=True))
        self.assertEqual(self.cart_rows(), [])

    def checkout_data(self):
        response = self.client.get("/cart")
        match = re.search(r'name="checkout_reference" value="([^"]+)"', response.get_data(as_text=True))
        self.assertIsNotNone(match)
        return {"checkout_reference": match.group(1)}

    def checkout(self):
        return self.post_cart("/place_order", self.checkout_data())

    def test_quantity_change_form_and_server_recalculation(self):
        self.authenticated()
        self.add()
        item_id = self.cart_rows()[0][0]
        html = self.client.get("/cart").get_data(as_text=True)
        self.assertIn("data-submit-on-change", html)
        self.assertIn('action="/update_item/' + str(item_id) + '"', html)
        self.assertIn("417.90", html)
        self.post_cart(f"/update_item/{item_id}", {"quantity": "3"})
        html = self.client.get("/cart").get_data(as_text=True)
        self.assertIn("626.85", html)
        with self.client.get("/static/forms.js") as js:
            self.assertEqual(js.status_code, 200)
            self.assertIn("field.form.requestSubmit()", js.get_data(as_text=True))
        for path in ("/login", "/register"):
            html = self.client.get(path).get_data(as_text=True)
            self.assertIn('type="password" id="password"', html)
            self.assertIn('data-password-toggle="password"', html)

    def test_cart_size_change_reprices_and_checks_out(self):
        self.authenticated()
        self.add("2")
        item_id = self.cart_rows()[0][0]
        path = f"/update_item/{item_id}"
        html = unescape(self.client.get("/cart").get_data(as_text=True))
        self.assertIn('value="Small" selected', html)
        for price in ("199.00", "299.00", "399.00"):
            self.assertIn(chr(8377) + price, html)
        self.assertEqual(self.client.post(path, data={"size": "Large"}).status_code, 400)
        self.post_cart(path, {"size": "Extra"})
        self.assertEqual(self.cart_rows()[0][3:], ("Small", 2))
        self.post_cart(path, {"size": "Large", "price": "0.01"})
        self.assertEqual(self.cart_rows()[0][3:], ("Large", 2))
        html = self.client.get("/cart").get_data(as_text=True)
        self.assertIn('value="Large" selected', html)
        for amount in ("798.00", "39.90", "837.90"):
            self.assertIn(chr(8377) + amount, html)
        invoice_url = self.checkout().location
        self.assertIn("837.90", self.client.get(invoice_url).get_data(as_text=True))
        with self.app.app_context():
            line = db.session.scalar(db.select(OrderItem))
            self.assertEqual((line.size, line.quantity, line.unit_price_paise, line.line_total_paise),
                             ("Large", 2, 39900, 79800))

    def test_cart_size_merge_respects_limits_and_ownership(self):
        self.authenticated()
        self.add("2")
        self.add("9", size_1="Medium")
        small, medium = self.cart_rows()
        path = f"/update_item/{small[0]}"
        other = self.app.test_client()
        self.register({**FORM, "email": "other@example.test"}, other)
        self.sign_in(other, email="other@example.test")
        self.assertEqual(self.post_cart(path, {"size": "Medium"}, other).status_code, 404)
        self.post_cart(path, {"size": "Medium"})
        self.assertEqual(self.cart_rows(), [small, medium])
        self.post_cart(f"/update_item/{medium[0]}", {"quantity": "8"})
        self.post_cart(path, {"size": "Medium"})
        self.assertEqual([row[2:] for row in self.cart_rows()], [(1, "Medium", 10)])

    def test_checkout_retry_cannot_buy_or_clear_a_new_cart(self):
        self.authenticated()
        self.add()
        data = self.checkout_data()
        invoice = self.post_cart("/place_order", data).location
        self.assertEqual(self.post_cart("/place_order", data).location, invoice)
        self.add("1", size_1="Large")
        self.assertEqual(self.post_cart("/place_order", data).location, invoice)
        self.assertEqual([row[2:] for row in self.cart_rows()], [(1, "Large", 1)])
        with self.app.app_context():
            self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(Order)), 1)

    def test_stale_checkout_form_requires_cart_review(self):
        self.authenticated()
        self.add()
        stale = self.checkout_data()
        self.add("1")
        self.assertEqual(self.post_cart("/place_order", stale).location, "/cart")
        self.assertEqual(self.cart_rows()[0][-1], 3)
        with self.app.app_context():
            self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(Order)), 0)

    def test_checkout_rolls_back_if_cart_cannot_be_cleared(self):
        self.authenticated()
        self.add()
        data = self.checkout_data()
        with self.app.app_context(), db.engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TRIGGER prevent_cart_delete BEFORE DELETE ON cart_item "
                "BEGIN SELECT RAISE(ABORT, 'Simulated failure'); END"
            )
        self.assertEqual(self.post_cart("/place_order", data).location, "/cart")
        self.assertEqual(len(self.cart_rows()), 1)
        with self.app.app_context(), db.engine.begin() as connection:
            for table in ("orders", "order_items"):
                self.assertEqual(connection.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar(), 0)
            connection.exec_driver_sql("DROP TRIGGER prevent_cart_delete")
        self.assertRegex(self.post_cart("/place_order", data).location, r"^/invoice/[0-9]+$")
        self.assertEqual(self.cart_rows(), [])

    def test_three_orders_history_and_immutable_invoice(self):
        self.authenticated()
        invoices = []
        for quantity in ("1", "2", "3"):
            self.add(quantity)
            invoices.append(self.checkout().location)
            self.assertEqual(self.cart_rows(), [])
        self.assertEqual(len(set(invoices)), 3)
        before = self.client.get(invoices[0]).get_data(as_text=True)

        with self.app.app_context():
            orders = db.session.scalars(db.select(Order).order_by(Order.id)).all()
            self.assertEqual([o.total_paise for o in orders], [20895, 41790, 62685])
            refs = [o.reference for o in orders]
            self.assertEqual({o.data_source for o in orders}, {"application"})
            self.assertEqual({o.gst_rate_percent for o in orders}, {5})
            self.assertEqual([o.items[0].quantity for o in orders], [1, 2, 3])
            self.assertEqual([o.items[0].pizza_category for o in orders], ["Veg"] * 3)
            db.session.get(Pizza, 1).small_price = 999
            db.session.get(Pizza, 1).name = "Updated catalog"
            db.session.get(User, orders[0].customer_id).address = "Updated address"
            db.session.commit()
            self.assertEqual(db.session.execute(db.text("PRAGMA integrity_check")).scalar(), "ok")
            self.assertEqual(db.session.execute(db.text("PRAGMA foreign_key_check")).all(), [])
        self.assertEqual(self.client.get(invoices[0]).get_data(as_text=True), before)
        self.assertIn("Demo address", before)
        self.assertIn("Margherita", before)

        history = unescape(self.client.get("/orders").get_data(as_text=True))
        positions = [history.index(ref) for ref in refs]
        self.assertEqual(positions, sorted(positions, reverse=True))
        for quantity, amount, url in zip((1, 2, 3), ("208.95", "417.90", "626.85"), invoices):
            self.assertRegex(history, rf'<td>{quantity}</td>\s*<td>{chr(8377)}{re.escape(amount)}</td>')
            self.assertIn('href="' + url + '"', history)

        other = self.app.test_client()
        self.register({**FORM, "email": "other@example.test"}, other)
        self.sign_in(other, email="other@example.test")
        self.assertIn("You have no orders yet", other.get("/orders").get_data(as_text=True))
        self.assertEqual(other.get(invoices[0]).status_code, 404)

    def test_version_one_upgrade_preserves_cart_and_adds_orders(self):
        self.authenticated()
        self.add()
        original = self.cart_rows()
        with self.app.app_context(), db.engine.begin() as connection:
            OrderItem.__table__.drop(connection)
            Order.__table__.drop(connection)
            connection.exec_driver_sql("PRAGMA user_version = 1")
        self.initialize(self.app)
        self.assertEqual(self.cart_rows(), original)
        self.checkout()
        with self.app.app_context():
            self.assertEqual(db.session.execute(db.text("PRAGMA user_version")).scalar(), 2)
            self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(Order)), 1)

    def test_half_up_rounding(self):
        self.assertEqual(price_to_paise("12.345"), 1235)
        self.assertEqual([gst_paise(value) for value in (0, 9, 10, 29, 30)], [0, 0, 1, 1, 2])

    def test_templates_styles_and_seed_idempotence(self):
        self.initialize(self.app)
        for path in ("/login", "/register", "/static/style.css"):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            self.assertIn("base.html", self.app.jinja_env.list_templates())
            pizzas = db.session.scalars(db.select(Pizza).order_by(Pizza.id)).all()
            self.assertEqual(
                [(p.name, p.type, p.small_price, p.medium_price, p.large_price) for p in pizzas],
                [("Margherita", "Veg", 199, 299, 399), ("Pepperoni", "Non-Veg", 249, 349, 449),
                 ("Farmhouse", "Veg", 229, 329, 429), ("Chicken Fiesta", "Non-Veg", 279, 379, 479)],
            )

    def test_sqlite_constraints_and_integrity(self):
        self.authenticated()
        self.add()
        item = self.cart_rows()[0]
        with self.app.app_context():
            self.assertEqual(db.session.execute(db.text("PRAGMA foreign_keys")).scalar(), 1)
            for pizza_id, size, quantity in ((99, "Small", 5), (1, "Invalid", 5), (1, "Large", 0),
                                             (1, "Large", 11), (1, "Large", 1.5), (1, "Small", 1)):
                db.session.add(CartItem(user_id=item[1], pizza_id=pizza_id, size=size, quantity=quantity))
                with self.assertRaises(IntegrityError):
                    db.session.commit()
                db.session.rollback()
            self.assertEqual(db.session.execute(db.text("PRAGMA integrity_check")).scalar(), "ok")
            self.assertEqual(db.session.execute(db.text("PRAGMA foreign_key_check")).all(), [])

    def legacy_database(self, quantity):
        legacy = self.database.with_name("legacy.db")
        self.initialize(create_app(legacy))
        with closing(sqlite3.connect(legacy)) as connection, connection:
            # Reconstruct the older cart schema without copying private records.
            connection.executescript("""
                DROP TABLE order_items;
                DROP TABLE orders;
                DROP TABLE cart_item;
                DROP INDEX ux_user_normalized_email;
                CREATE TABLE cart_item (
                    id INTEGER PRIMARY KEY, user_id INTEGER, pizza_id INTEGER,
                    size VARCHAR(10), quantity INTEGER
                );
                PRAGMA user_version = 0;
            """)
            connection.execute(
                "INSERT INTO user (id, email, password) VALUES (101, ?, ?)",
                ("Legacy@Example.Test", generate_password_hash(PASSWORD)),
            )
            connection.execute(
                "INSERT INTO cart_item(id,user_id,pizza_id,size,quantity) VALUES (201,101,1,'Small',?)",
                (quantity,),
            )
        return legacy

    def test_migration_preserves_valid_development_records(self):
        legacy = self.legacy_database("2")
        app = create_app(legacy)
        self.initialize(app)
        self.initialize(app)
        with app.app_context():
            self.assertEqual(db.session.execute(db.text("PRAGMA user_version")).scalar(), 2)
            self.assertEqual(db.session.get(User, 101).email, "Legacy@Example.Test")
            self.assertEqual(db.session.get(CartItem, 201).quantity, 2)
        client = app.test_client()
        self.assertEqual(self.sign_in(client, email="legacy@example.test").location, "/menu")
        self.assertIn("Margherita", client.get("/cart").get_data(as_text=True))

    def test_migration_rolls_back_invalid_records(self):
        legacy = self.legacy_database("11")
        result = self.initialize(create_app(legacy), expected=1)
        self.assertIn("rolled back", result.output)
        with closing(sqlite3.connect(legacy)) as connection, connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone(), (0,))
            self.assertEqual(connection.execute("SELECT quantity FROM cart_item WHERE id=201").fetchone(), (11,))
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_schema WHERE name='cart_item_phase3a'"
            ).fetchone())


if __name__ == "__main__":
    unittest.main()
