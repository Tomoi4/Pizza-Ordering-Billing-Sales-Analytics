"""Community Cloud entry point for the synthetic-only sales dashboard."""

from contextlib import closing
import logging
import os
from pathlib import Path
from secrets import token_urlsafe
import sqlite3
import sys
from tempfile import TemporaryDirectory

import streamlit as st

# Keep project packages importable when Streamlit runs this subdirectory entry point.
PROJECT_ROOT = str(Path(__file__).resolve().parents[1])
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
from analysis import sales_dashboard


@st.cache_resource(show_spinner="Preparing the synthetic sales dataset...")
def prepare_database():
    """Build one isolated database per Streamlit process, shared across sessions."""
    # The Flask initializer requires a key when imported. No Flask server is started.
    if not os.environ.get("PIZZA_SECRET_KEY", "").strip():
        os.environ["PIZZA_SECRET_KEY"] = token_urlsafe(32)

    from fresh_dominos.app import create_app, db
    from fresh_dominos.seed_history import CUSTOMER_COUNT, ORDER_COUNT, main as seed_history

    workspace = TemporaryDirectory(prefix="pizza-cloud-")
    database = Path(workspace.name) / "hosted_sales.db"
    try:
        app = create_app(database)
        with app.app_context():
            engine = db.engine
            try:
                result = app.test_cli_runner().invoke(args=["init-db"])
                if result.exit_code != 0:
                    raise RuntimeError("Flask schema and catalog initialization failed.") from result.exception
            finally:
                engine.dispose()
        seed_history(database)
        # The seed validates lines and totals before committing. Also require a
        # synthetic-only database before exposing it to the dashboard.
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
            orders, synthetic, customers = connection.execute(
                "SELECT COUNT(*), SUM(data_source = 'synthetic'), COUNT(DISTINCT customer_id) "
                "FROM orders"
            ).fetchone()
        if (orders, synthetic, customers) != (ORDER_COUNT, ORDER_COUNT, CUSTOMER_COUNT):
            raise RuntimeError("The hosted database did not contain the expected synthetic dataset.")
    except Exception:
        workspace.cleanup()
        raise

    # Retain the directory object in the cache so its database remains available.
    return workspace


def main():
    try:
        workspace = prepare_database()
    except Exception:
        logging.getLogger(__name__).exception("Hosted synthetic database initialization failed")
        st.error("The synthetic dataset could not be prepared. Check the app logs, then reboot the app.")
        return

    sales_dashboard.main(Path(workspace.name) / "hosted_sales.db")


if __name__ == "__main__":
    main()
