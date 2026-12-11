
import os
import sqlite3
import threading
import uuid
from pathlib import Path

import requests
from flask import Flask, jsonify, request

app = Flask(__name__)

DB_FILE = Path(os.getenv("BOOKS_DB", str(Path(__file__).resolve().parent / "books.db")))

REPLICA_ID = os.getenv("REPLICA_ID", "catalog-1")
ROLE = os.getenv("REPLICA_ROLE", "primary")
PRIMARY_URL = os.getenv("PRIMARY_URL", "")
PEER_URL = os.getenv("PEER_URL", "")
FRONTEND_URL = os.getenv("FRONTEND_URL", "")

WRITE_LOCK = threading.RLock()
REPLICATION_LOCK = threading.RLock()

pending_mutation = None
replication_failed = False


# Read books from the local replica database.
def load_books():
    with sqlite3.connect(DB_FILE, timeout=10) as connection:
        connection.row_factory = sqlite3.Row

        rows = connection.execute(
            "SELECT id, title, topic, price, stock "
            "FROM books ORDER BY id"
        ).fetchall()

        return [dict(row) for row in rows]


def get_book(item_number):
    with sqlite3.connect(DB_FILE, timeout=10) as connection:
        connection.row_factory = sqlite3.Row

        row = connection.execute(
            "SELECT * FROM books WHERE id = ?",
            (item_number,)
        ).fetchone()

        return dict(row) if row else None


# Update the local database using absolute values.
def save_book(book):
    with sqlite3.connect(DB_FILE, timeout=10) as connection:
        connection.execute(
            "UPDATE books SET price = ?, stock = ? WHERE id = ?",
            (book["price"], book["stock"], book["id"])
        )


def unavailable():
    return jsonify({
        "error": "Catalog temporarily unavailable",
        "replica": REPLICA_ID
    }), 503


@app.route("/health", methods=["GET"])
def health():
    ready = not replication_failed and pending_mutation is None

    return jsonify({
        "service": "catalog",
        "replica": REPLICA_ID,
        "role": ROLE,
        "status": "ok" if ready else "blocked"
    }), 200 if ready else 503


@app.route("/search", methods=["GET"])
def search_books():
    topic = request.args.get("topic", "").strip()

    if not topic:
        return jsonify({"error": "Topic is required"}), 400

    with WRITE_LOCK, REPLICATION_LOCK:
        if replication_failed or pending_mutation is not None:
            return unavailable()

        matching_books = [
            book for book in load_books()
            if topic.lower() in book["topic"].lower()
        ]

        return jsonify({
            "topic": topic,
            "count": len(matching_books),
            "books": matching_books
        })


@app.route("/info/<int:item_number>", methods=["GET"])
def get_book_info(item_number):
    with WRITE_LOCK, REPLICATION_LOCK:
        if replication_failed or pending_mutation is not None:
            return unavailable()

        book = get_book(item_number)

        if book is None:
            return jsonify({"error": "Book not found"}), 404

        return jsonify(book)


# Notify the frontend before and after a mutation.
def notify_frontend(action, mutation_id, item_number):
    if FRONTEND_URL:
        response = requests.post(
            f"{FRONTEND_URL}/internal/cache/{action}",
            json={
                "mutation_id": mutation_id,
                "item_number": item_number
            },
            timeout=5
        )
        response.raise_for_status()


# Send replication messages to the secondary replica.
def notify_peer(action, payload):
    if PEER_URL:
        response = requests.post(
            f"{PEER_URL}/internal/replication/{action}",
            json=payload,
            timeout=5
        )
        response.raise_for_status()


@app.route("/internal/replication/prepare", methods=["POST"])
def prepare_replication():
    global pending_mutation

    if ROLE != "secondary":
        return jsonify({"error": "Secondary only"}), 403

    data = request.get_json(silent=True) or {}
    mutation_id = data.get("mutation_id")

    if not mutation_id:
        return jsonify({"error": "Mutation ID required"}), 400

    with REPLICATION_LOCK:
        if pending_mutation not in (None, mutation_id):
            return jsonify({"error": "Replica busy"}), 409

        pending_mutation = mutation_id

    return jsonify({"status": "prepared"})


@app.route("/internal/replication/apply", methods=["POST"])
def apply_replication():
    if ROLE != "secondary":
        return jsonify({"error": "Secondary only"}), 403

    data = request.get_json(silent=True) or {}

    with REPLICATION_LOCK:
        if pending_mutation is None or (
            pending_mutation != data.get("mutation_id")
        ):
            return jsonify({"error": "Mutation not prepared"}), 409

        book = data.get("book")

        if not isinstance(book, dict):
            return jsonify({"error": "Book required"}), 400

        if get_book(book["id"]) is None:
            return jsonify({"error": "Book not found"}), 404

        save_book(book)

    return jsonify({"status": "replicated"})


@app.route("/internal/replication/finish", methods=["POST"])
def finish_replication():
    global pending_mutation

    if ROLE != "secondary":
        return jsonify({"error": "Secondary only"}), 403

    data = request.get_json(silent=True) or {}

    with REPLICATION_LOCK:
        if pending_mutation != data.get("mutation_id"):
            return jsonify({"error": "Mutation mismatch"}), 409

        pending_mutation = None

    return jsonify({"status": "finished"})


# Serialize all writes through the primary replica.
def mutate_book(item_number, operation):
    global replication_failed

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "JSON body is required"}), 400

    # Secondary forwards write requests to the primary.
    if ROLE == "secondary":
        try:
            response = requests.patch(
                f"{PRIMARY_URL}/books/{item_number}/{operation}",
                json=data,
                timeout=30
            )
            return jsonify(response.json()), response.status_code

        except (requests.RequestException, ValueError):
            return jsonify({"error": "Primary unavailable"}), 503

    if operation == "price":
        price = data.get("price")

        if (
            isinstance(price, bool)
            or not isinstance(price, (int, float))
            or not (0 <= price < float("inf"))
        ):
            return jsonify({
                "error": "Price must be a non-negative finite number"
            }), 400

    else:
        quantity = data.get("quantity")

        if type(quantity) is not int or quantity <= 0:
            return jsonify({
                "error": "Quantity must be a positive integer"
            }), 400

    with WRITE_LOCK:
        if replication_failed:
            return unavailable()

        book = get_book(item_number)

        if book is None:
            return jsonify({"error": "Book not found"}), 404

        if operation == "price":
            book["price"] = price

        elif operation == "increment":
            book["stock"] += quantity

        elif operation == "decrement":
            if book["stock"] < quantity:
                return jsonify({
                    "error": "Insufficient stock",
                    "available_stock": book["stock"]
                }), 409

            book["stock"] -= quantity

        mutation_id = str(uuid.uuid4())

        payload = {
            "mutation_id": mutation_id,
            "book": book
        }

        try:
            # Invalidate and fence the cache before any database write.
            notify_frontend("begin", mutation_id, item_number)

            # Block secondary reads during replication.
            notify_peer("prepare", payload)

            # Update both independent databases.
            save_book(book)
            notify_peer("apply", payload)

            # Release secondary reads only after synchronization.
            notify_peer("finish", payload)

            # Allow the frontend cache to refill.
            notify_frontend("end", mutation_id, item_number)

            print(
                f"Replication completed: {mutation_id}, "
                f"book={item_number}",
                flush=True
            )

        except (requests.RequestException, sqlite3.Error) as error:
            # Fail closed rather than serve potentially inconsistent data.
            replication_failed = True

            print(f"Replication failed: {error}", flush=True)

            return jsonify({
                "error": "Replication failed; recovery required",
                "mutation_id": mutation_id
            }), 503

        if operation == "price":
            return jsonify({
                "message": "Price updated successfully",
                "id": item_number,
                "price": book["price"]
            })

        return jsonify({
            "message": (
                "Stock incremented successfully"
                if operation == "increment"
                else "Stock decremented successfully"
            ),
            "id": item_number,
            "quantity": quantity,
            "stock": book["stock"]
        })


@app.route("/books/<int:item_number>/price", methods=["PATCH"])
def update_book_price(item_number):
    return mutate_book(item_number, "price")


@app.route("/books/<int:item_number>/increment", methods=["PATCH"])
def increment_book_stock(item_number):
    return mutate_book(item_number, "increment")


@app.route("/books/<int:item_number>/decrement", methods=["PATCH"])
def decrement_book_stock(item_number):
    return mutate_book(item_number, "decrement")


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5001,
        threaded=True
    )
