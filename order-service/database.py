import os
import sqlite3
from pathlib import Path

DB_FILE = Path(os.getenv("ORDERS_DB", str(Path(__file__).resolve().parent / "orders.db")))
DB_FILE.parent.mkdir(parents=True, exist_ok=True)


def get_connection():
    connection = sqlite3.connect(DB_FILE, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL UNIQUE,
                item_number INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                unit_price REAL,
                total_price REAL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN (
                        'pending',
                        'processing',
                        'completed',
                        'failed',
                        'uncertain'
                    )),
                created_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP
            )
        """)

    print("Orders database initialized successfully!")


def create_order(request_id, item_number, quantity):
    """Create an order only if its request ID is new."""
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO orders
                (request_id, item_number, quantity, status)
            VALUES (?, ?, ?, 'pending')
            """,
            (request_id, item_number, quantity)
        )

        return cursor.rowcount == 1


def get_order(request_id):
    """Retrieve an order by its unique request ID."""
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM orders WHERE request_id = ?",
            (request_id,)
        ).fetchone()

        return dict(row) if row is not None else None


def claim_order(request_id):
    """Atomically claim a pending order."""
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE orders
            SET status = 'processing'
            WHERE request_id = ? AND status = 'pending'
            """,
            (request_id,)
        )

        return cursor.rowcount == 1


def update_order_status(
    request_id,
    status,
    unit_price=None,
    total_price=None
):
    """Finalize an order that is being processed."""
    if status not in ("completed", "failed", "uncertain"):
        raise ValueError("Invalid final order status")

    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE orders
            SET status = ?,
                unit_price = COALESCE(?, unit_price),
                total_price = COALESCE(?, total_price)
            WHERE request_id = ? AND status = 'processing'
            """,
            (status, unit_price, total_price, request_id)
        )

        return cursor.rowcount == 1


def replicate_order(order):
    """Insert or synchronize an order received from the primary."""
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO orders (
                id,
                request_id,
                item_number,
                quantity,
                unit_price,
                total_price,
                status,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(request_id) DO UPDATE SET
                item_number = excluded.item_number,
                quantity = excluded.quantity,
                unit_price = excluded.unit_price,
                total_price = excluded.total_price,
                status = excluded.status,
                created_at = excluded.created_at
            """,
            (
                order["id"],
                order["request_id"],
                order["item_number"],
                order["quantity"],
                order["unit_price"],
                order["total_price"],
                order["status"],
                order["created_at"]
            )
        )


def list_orders():
    """Return local orders for replication verification."""
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM orders ORDER BY id"
        ).fetchall()

        return [dict(row) for row in rows]


if __name__ == "__main__":
    initialize_database()

