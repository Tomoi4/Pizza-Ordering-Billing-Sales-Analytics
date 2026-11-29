from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from hmac import compare_digest
import os
from pathlib import Path
import re
from secrets import token_hex, token_urlsafe

import click
from flask import Blueprint, Flask, abort, flash, redirect, render_template, request, session, url_for
from flask.cli import with_appcontext
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event, inspect
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import check_password_hash, generate_password_hash

APP_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = APP_DIR / "instance"
DATABASE_PATH = INSTANCE_DIR / "pizza_demo.db"
SIZE_PRICES = {"Small": "small_price", "Medium": "medium_price", "Large": "large_price"}
MAX_QUANTITY = 10
GST_PERCENT = 5
EMAIL_PATTERN = re.compile(
    r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]*[a-z0-9])?",
    re.ASCII,
)
db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "shop.login"
shop = Blueprint("shop", __name__)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    email = db.Column(db.String(100), unique=True)
    password = db.Column(db.String(200))
    phone = db.Column(db.String(10))
    address = db.Column(db.String(200))
    __table_args__ = (db.Index("ux_user_normalized_email", db.func.lower(db.func.trim(email)), unique=True),)


class Pizza(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    type = db.Column(db.String(10))
    small_price = db.Column(db.Float)
    medium_price = db.Column(db.Float)
    large_price = db.Column(db.Float)
    image = db.Column(db.String(500))


class CartItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    pizza_id = db.Column(db.Integer, db.ForeignKey("pizza.id"), nullable=False)
    size = db.Column(db.String(10), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    __table_args__ = (
        db.UniqueConstraint("user_id", "pizza_id", "size"),
        db.CheckConstraint("size IN ('Small', 'Medium', 'Large')"),
        db.CheckConstraint(f"typeof(quantity) = 'integer' AND quantity BETWEEN 1 AND {MAX_QUANTITY}"),
    )


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(24), nullable=False, unique=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    ordered_at = db.Column(db.DateTime, nullable=False)
    subtotal_paise = db.Column(db.Integer, nullable=False)
    gst_rate_percent = db.Column(db.Integer, nullable=False)
    gst_paise = db.Column(db.Integer, nullable=False)
    total_paise = db.Column(db.Integer, nullable=False)
    data_source = db.Column(db.String(20), nullable=False)
    customer_name = db.Column(db.String(100), nullable=False)
    customer_email = db.Column(db.String(100), nullable=False)
    customer_phone = db.Column(db.String(10), nullable=False)
    customer_address = db.Column(db.String(200), nullable=False)
    items = db.relationship("OrderItem", order_by="OrderItem.id")

    __table_args__ = (
        db.CheckConstraint("typeof(subtotal_paise) = 'integer' AND subtotal_paise >= 0"),
        db.CheckConstraint("typeof(gst_paise) = 'integer' AND gst_paise >= 0"),
        db.CheckConstraint("typeof(total_paise) = 'integer'"),
        db.CheckConstraint("typeof(gst_rate_percent) = 'integer' AND gst_rate_percent BETWEEN 0 AND 100"),
        db.CheckConstraint("total_paise = subtotal_paise + gst_paise"),
        db.CheckConstraint("data_source IN ('application', 'synthetic')"),
    )


class OrderItem(db.Model):
    __tablename__ = "order_items"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    pizza_id = db.Column(db.Integer, db.ForeignKey("pizza.id"), nullable=False)
    pizza_name = db.Column(db.String(100), nullable=False)
    pizza_category = db.Column(db.String(10), nullable=False)
    size = db.Column(db.String(10), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price_paise = db.Column(db.Integer, nullable=False)
    line_total_paise = db.Column(db.Integer, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("order_id", "pizza_id", "size"),
        db.CheckConstraint("size IN ('Small', 'Medium', 'Large')"),
        db.CheckConstraint(f"typeof(quantity) = 'integer' AND quantity BETWEEN 1 AND {MAX_QUANTITY}"),
        db.CheckConstraint("typeof(unit_price_paise) = 'integer' AND unit_price_paise >= 0"),
        db.CheckConstraint("typeof(line_total_paise) = 'integer' AND line_total_paise = unit_price_paise * quantity"),
    )


@login_manager.user_loader
def load_user(user_id):
    if user_id.isascii() and user_id.isdecimal() and len(user_id) <= 19:
        numeric_id = int(user_id)
        if numeric_id <= 2**63 - 1:
            return db.session.get(User, numeric_id)
    return None


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = token_urlsafe(32)
    return session["csrf_token"]


@shop.before_request
def verify_csrf():
    if request.method == "POST":
        expected = session.get("csrf_token")
        submitted = request.form.get("csrf_token", "")
        if not expected or not compare_digest(expected.encode(), submitted.encode()):
            abort(400, description="This form expired or is invalid. Go back, reload the page, and try again.")


def normalized_email():
    return request.form.get("email", "").strip().lower()


def user_by_email(email):
    return db.session.scalar(db.select(User).where(db.func.lower(db.func.trim(User.email)) == email))


@shop.get("/")
def home():
    return redirect(url_for("shop.login"))


@shop.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = normalized_email()
    password = request.form.get("password", "")
    phone = request.form.get("phone", "").strip()
    address = request.form.get("address", "").strip()

    errors = []
    if not 1 <= len(name) <= 100:
        errors.append("Enter a name of 1 to 100 characters.")
    if len(email) > 100 or not EMAIL_PATTERN.fullmatch(email):
        errors.append("Enter a valid email address of up to 100 characters.")
    if not 8 <= len(password) <= 128 or not password.strip():
        errors.append("Use a password of 8 to 128 characters that is not all whitespace.")
    if not re.fullmatch(r"[6-9][0-9]{9}", phone):
        errors.append("Enter a 10-digit Indian mobile number starting with 6, 7, 8, or 9.")
    if not 1 <= len(address) <= 200:
        errors.append("Enter an address of 1 to 200 characters.")

    if errors:
        for message in errors:
            flash(message, "error")
        return render_template("register.html"), 400

    if user_by_email(email) is not None:
        flash("Email already registered. Please log in.", "error")
        return render_template("register.html"), 409

    db.session.add(User(name=name, email=email, password=generate_password_hash(password),
                        phone=phone, address=address))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("Email already registered. Please log in.", "error")
        return render_template("register.html"), 409

    flash("Account created successfully. Please log in.", "success")
    return redirect(url_for("shop.login"))


@shop.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = normalized_email()
        password = request.form.get("password", "")
        if len(email) <= 100 and 1 <= len(password) <= 128:
            user = user_by_email(email)
            if user and user.password and check_password_hash(user.password, password):
                session.clear()
                login_user(user)
                return redirect(url_for("shop.menu"))
        flash("Invalid email or password.", "error")
        return render_template("login.html"), 401

    return render_template("login.html")


@shop.post("/logout")
@login_required
def logout():
    logout_user()
    session.clear()
    return redirect(url_for("shop.login"))


MENU_PHOTOS = {
    "Margherita": "pizzas/margherita.jpg",
    "Pepperoni": "pizzas/pepperoni.jpg",
    "Farmhouse": "pizzas/farmhouse.jpg",
    "Chicken Fiesta": "pizzas/chicken-fiesta.jpg",
}


@shop.get("/menu")
@login_required
def menu():
    pizzas = db.session.scalars(db.select(Pizza).order_by(Pizza.id)).all()
    return render_template("menu.html", pizzas=pizzas, max_quantity=MAX_QUANTITY,
                           menu_photos=MENU_PHOTOS)


def parse_quantity(value, minimum):
    if re.fullmatch(r"[0-9]{1,2}", value):
        number = int(value)
        if minimum <= number <= MAX_QUANTITY:
            return number
    raise ValueError(f"Enter a whole-number quantity between {minimum} and {MAX_QUANTITY}.")


@shop.post("/add_multiple")
@login_required
def add_multiple():
    pizza_ids = {str(pizza_id): pizza_id for pizza_id in db.session.scalars(db.select(Pizza.id))}
    selected = []
    try:
        for key, values in request.form.lists():
            prefix, _, pizza_id = key.partition("_")
            if prefix not in {"size", "quantity"}:
                continue
            if pizza_id not in pizza_ids or len(values) != 1:
                raise ValueError("The menu selection contains an invalid or repeated pizza field.")
            if prefix == "size" and values[0] not in SIZE_PRICES:
                raise ValueError("Select Small, Medium, or Large.")
            if prefix == "quantity":
                quantity = parse_quantity(values[0], minimum=0)
                if quantity:
                    size = request.form.get(f"size_{pizza_id}")
                    if size not in SIZE_PRICES:
                        raise ValueError("Select Small, Medium, or Large.")
                    selected.append((pizza_ids[pizza_id], size, quantity))
        if not selected:
            flash("Choose at least one pizza to add to your cart.", "error")
            return redirect(url_for("shop.menu"))

        for pizza_id, size, quantity in selected:
            statement = insert(CartItem).values(
                user_id=current_user.id, pizza_id=pizza_id, size=size, quantity=quantity
            )
            merged_quantity = CartItem.quantity + statement.excluded.quantity
            statement = statement.on_conflict_do_update(
                index_elements=[CartItem.user_id, CartItem.pizza_id, CartItem.size],
                set_={"quantity": merged_quantity},
                where=merged_quantity <= MAX_QUANTITY,
            )
            if db.session.execute(statement).rowcount != 1:
                raise ValueError(f"A cart line can hold at most {MAX_QUANTITY} pizzas.")
        db.session.commit()
    except (ValueError, IntegrityError) as error:
        db.session.rollback()
        message = str(error) if isinstance(error, ValueError) else "The menu changed. Please try again."
        flash(message, "error")
        return redirect(url_for("shop.menu"))

    session.pop("checkout_reference", None)
    flash("Items added to cart.", "success")
    return redirect(url_for("shop.cart"))


def owned_cart_line(item_id):
    if item_id > 2**63 - 1:
        abort(404)
    return (CartItem.id == item_id, CartItem.user_id == current_user.id)


def change_cart_size(conditions, size):
    if size not in SIZE_PRICES:
        if db.session.scalar(db.select(CartItem.id).where(*conditions)) is None:
            abort(404)
        flash("Select Small, Medium, or Large.", "error")
        return redirect(url_for("shop.cart"))

    # Lock the cart before reading both lines so simultaneous updates cannot lose quantities.
    db.session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    line = db.session.scalar(db.select(CartItem).where(*conditions))
    if line is None:
        abort(404)
    if line.size == size:
        db.session.rollback()
        return redirect(url_for("shop.cart"))

    matching = db.session.scalar(db.select(CartItem).filter_by(
        user_id=line.user_id, pizza_id=line.pizza_id, size=size
    ))
    if matching is None:
        line.size = size
    elif matching.quantity + line.quantity <= MAX_QUANTITY:
        matching.quantity += line.quantity
        db.session.delete(line)
    else:
        db.session.rollback()
        flash(f"A cart line can hold at most {MAX_QUANTITY} pizzas.", "error")
        return redirect(url_for("shop.cart"))

    db.session.commit()
    session.pop("checkout_reference", None)
    flash("Size updated.", "success")
    return redirect(url_for("shop.cart"))


@shop.post("/update_item/<int:item_id>")
@login_required
def update_item(item_id):
    conditions = owned_cart_line(item_id)
    if "size" in request.form:
        return change_cart_size(conditions, request.form.get("size"))
    if db.session.scalar(db.select(CartItem.id).where(*conditions)) is None:
        abort(404)
    try:
        quantity = parse_quantity(request.form.get("quantity", ""), minimum=1)
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("shop.cart"))
    result = db.session.execute(db.update(CartItem).where(*conditions).values(quantity=quantity))
    if result.rowcount != 1:
        abort(404)
    db.session.commit()
    session.pop("checkout_reference", None)
    flash("Quantity updated.", "success")
    return redirect(url_for("shop.cart"))


@shop.post("/remove_item/<int:item_id>")
@login_required
def remove_item(item_id):
    result = db.session.execute(db.delete(CartItem).where(*owned_cart_line(item_id)))
    if result.rowcount != 1:
        abort(404)
    db.session.commit()
    session.pop("checkout_reference", None)
    flash("Item removed.", "success")
    return redirect(url_for("shop.cart"))


def price_to_paise(price):
    # The existing catalog columns store rupees. Convert once before arithmetic.
    return int((Decimal(str(price)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_paise(paise):
    rupees, remainder = divmod(paise, 100)
    return f"{rupees:,}.{remainder:02d}"


def gst_paise(subtotal):
    # Half-up rounding to the nearest paise, once on the whole subtotal.
    return (subtotal * GST_PERCENT + 50) // 100


def cart_bill():
    rows = db.session.execute(
        db.select(CartItem, Pizza).join(Pizza, CartItem.pizza_id == Pizza.id)
        .where(CartItem.user_id == current_user.id).order_by(CartItem.id)
    )
    items = []
    for line, pizza in rows:
        size_prices = {
            size: price_to_paise(getattr(pizza, column)) for size, column in SIZE_PRICES.items()
        }
        price = size_prices[line.size]
        items.append(dict(id=line.id, pizza_id=pizza.id, name=pizza.name, category=pizza.type,
                          size=line.size, size_prices=size_prices, price=price, quantity=line.quantity,
                          subtotal=price * line.quantity))
    subtotal = sum(item["subtotal"] for item in items)
    gst = gst_paise(subtotal)
    return dict(items=items, subtotal=subtotal, gst=gst, total=subtotal + gst)


@shop.get("/cart")
@login_required
def cart():
    bill = cart_bill()
    reference = None
    if bill["items"]:
        reference = session.get("checkout_reference")
        if reference is None:
            reference = f"DOM-{token_hex(10).upper()}"
            session["checkout_reference"] = reference
    return render_template("cart.html", max_quantity=MAX_QUANTITY,
                           checkout_reference=reference, **bill)


@shop.post("/place_order")
@login_required
def place_order():
    reference = request.form.get("checkout_reference", "")
    if not re.fullmatch(r"DOM-[A-F0-9]{20}", reference):
        flash("Reload your cart before checking out.", "error")
        return redirect(url_for("shop.cart"))

    customer_id = current_user.id
    try:
        # Serialize writes before reading the cart so two submissions cannot buy it twice.
        db.session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        saved_id = db.session.scalar(
            db.select(Order.id).where(Order.reference == reference, Order.customer_id == customer_id)
        )
        if saved_id is not None:
            db.session.rollback()
            return redirect(url_for("shop.invoice", order_id=saved_id))

        if reference != session.get("checkout_reference"):
            db.session.rollback()
            flash("Your cart changed. Review it before checking out.", "error")
            return redirect(url_for("shop.cart"))

        bill = cart_bill()
        if not bill["items"]:
            db.session.rollback()
            flash("Add a pizza before checking out.", "error")
            return redirect(url_for("shop.cart"))

        order = Order(
            reference=reference, customer_id=customer_id,
            ordered_at=datetime.now(timezone.utc).replace(tzinfo=None),
            subtotal_paise=bill["subtotal"], gst_rate_percent=GST_PERCENT,
            gst_paise=bill["gst"], total_paise=bill["total"], data_source="application",
            customer_name=current_user.name, customer_email=current_user.email,
            customer_phone=current_user.phone, customer_address=current_user.address,
            items=[
                OrderItem(pizza_id=item["pizza_id"], pizza_name=item["name"],
                          pizza_category=item["category"], size=item["size"],
                          quantity=item["quantity"], unit_price_paise=item["price"],
                          line_total_paise=item["subtotal"])
                for item in bill["items"]
            ],
        )
        db.session.add(order)
        db.session.flush()
        order_id = order.id
        db.session.execute(db.delete(CartItem).where(CartItem.user_id == customer_id))
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("The order could not be saved. Please try again.", "error")
        return redirect(url_for("shop.cart"))

    session.pop("checkout_reference", None)
    return redirect(url_for("shop.invoice", order_id=order_id))


@shop.get("/invoice/<int:order_id>")
@login_required
def invoice(order_id):
    if order_id > 2**63 - 1:
        abort(404)
    order = db.session.scalar(
        db.select(Order).where(Order.id == order_id, Order.customer_id == current_user.id)
    )
    if order is None:
        abort(404)
    return render_template("invoice.html", order=order)


@shop.get("/orders")
@login_required
def my_orders():
    quantity = db.func.sum(OrderItem.quantity).label("quantity")
    orders = db.session.execute(
        db.select(Order, quantity).join(OrderItem, Order.id == OrderItem.order_id)
        .where(Order.customer_id == current_user.id).group_by(Order.id)
        .order_by(Order.ordered_at.desc(), Order.id.desc())
    ).all()
    return render_template("orders.html", orders=orders)


def format_order_date(value):
    return value.strftime("%d %B %Y, %I:%M:%S %p UTC")


DEMO_PIZZAS = [
    {
        "name": "Margherita",
        "type": "Veg",
        "small_price": 199,
        "medium_price": 299,
        "large_price": 399,
    },
    {
        "name": "Pepperoni",
        "type": "Non-Veg",
        "small_price": 249,
        "medium_price": 349,
        "large_price": 449,
    },
    {
        "name": "Farmhouse",
        "type": "Veg",
        "small_price": 229,
        "medium_price": 329,
        "large_price": 429,
    },
    {
        "name": "Chicken Fiesta",
        "type": "Non-Veg",
        "small_price": 279,
        "medium_price": 379,
        "large_price": 479,
    },
]



@click.command("init-db")
@with_appcontext
def init_db():
    """Prepare the demo database and apply pending schema upgrades."""
    Path(db.engine.url.database).parent.mkdir(parents=True, exist_ok=True)
    try:
        with db.engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            version = connection.exec_driver_sql("PRAGMA user_version").scalar_one()
            if version not in (0, 1, 2):
                raise click.ClickException("Unrecognized demo database schema version.")
            if version == 0 and inspect(connection).has_table("cart_item"):
                connection.exec_driver_sql("ALTER TABLE cart_item RENAME TO cart_item_phase3a")
            db.metadata.create_all(connection)
            if version == 0:
                connection.exec_driver_sql(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ux_user_normalized_email "
                    "ON user (lower(trim(email)))"
                )
                if inspect(connection).has_table("cart_item_phase3a"):
                    connection.exec_driver_sql(
                        "INSERT INTO cart_item (id, user_id, pizza_id, size, quantity) "
                        "SELECT id, user_id, pizza_id, size, quantity FROM cart_item_phase3a"
                    )
                    connection.exec_driver_sql("DROP TABLE cart_item_phase3a")
            if version < 2:
                connection.exec_driver_sql("PRAGMA user_version = 2")

            names = set(connection.scalars(db.select(Pizza.name)))
            missing = [product for product in DEMO_PIZZAS if product["name"] not in names]
            if missing:
                connection.execute(Pizza.__table__.insert(), missing)
    except IntegrityError:
        raise click.ClickException(
            "Existing records conflict with the new email or cart rules. "
            "The upgrade was rolled back. Review a private copy before retrying."
        ) from None

    click.echo(f"Development database ready at {db.engine.url.database}")


def enable_foreign_keys(connection, _record):
    connection.execute("PRAGMA foreign_keys = ON")


def create_app(database_path=DATABASE_PATH):
    app = Flask(__name__, root_path=str(APP_DIR), instance_path=str(INSTANCE_DIR))
    secret = os.environ.get("PIZZA_SECRET_KEY", "").strip()
    if not secret:
        raise RuntimeError("Set PIZZA_SECRET_KEY before loading the app.")
    app.config.update(
        SECRET_KEY=secret,
        SQLALCHEMY_DATABASE_URI=URL.create("sqlite", database=str(database_path.resolve())),
        DEBUG=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("PIZZA_SECURE_COOKIE") == "1",
    )
    db.init_app(app)
    with app.app_context():
        event.listen(db.engine, "connect", enable_foreign_keys)
    login_manager.init_app(app)
    app.register_blueprint(shop)
    app.add_template_global(csrf_token)
    app.add_template_filter(format_paise, "money")
    app.add_template_filter(format_order_date, "order_date")
    app.add_template_filter(price_to_paise, "paise")
    app.cli.add_command(init_db)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", debug=False)
