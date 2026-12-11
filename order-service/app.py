
import os
import sqlite3
import threading

import requests
from flask import Flask, jsonify, request

from database import (
    initialize_database,
    create_order,
    get_order,
    claim_order,
    update_order_status,
    replicate_order,
    list_orders,
)

app = Flask(__name__)

CATALOG_SERVICE_URL = os.getenv(
    "CATALOG_SERVICE_URL",
    "http://127.0.0.1:5001"
)

REPLICA_ID = os.getenv("REPLICA_ID", "order-1")
ROLE = os.getenv("REPLICA_ROLE", "primary")
PRIMARY_URL = os.getenv("PRIMARY_URL", "")
PEER_URL = os.getenv("PEER_URL", "")

WRITE_LOCK = threading.RLock()
replication_failed = False

initialize_database()


# Synchronize the current order with the secondary.
def synchronize_order(request_id):
    global replication_failed

    try:
        order = get_order(request_id)

        if order is None:
            replication_failed = True
            return False

        if PEER_URL:
            response = requests.post(
                f"{PEER_URL}/internal/replication/order",
                json=order,
                timeout=5
            )
            response.raise_for_status()

        print(
            f"Order replicated: {request_id}, "
            f"status={order['status']}",
            flush=True
        )

        return True

    except (requests.RequestException, sqlite3.Error) as error:
        replication_failed = True

        print(
            f"Order replication failed: {error}",
            flush=True
        )

        return False


def replication_error(request_id):
    return jsonify({
        "error": "Order replication failed; recovery required",
        "request_id": request_id
    }), 503


# Receive an order from the primary replica.
@app.route("/internal/replication/order", methods=["POST"])
def receive_order():
    if ROLE != "secondary":
        return jsonify({
            "error": "Secondary only"
        }), 403

    order = request.get_json(silent=True)

    required_fields = (
        "id",
        "request_id",
        "item_number",
        "quantity",
        "unit_price",
        "total_price",
        "status",
        "created_at"
    )

    if not isinstance(order, dict) or not all(
        field in order for field in required_fields
    ):
        return jsonify({
            "error": "Invalid replication data"
        }), 400

    try:
        with WRITE_LOCK:
            replicate_order(order)

        return jsonify({
            "status": "replicated",
            "replica": REPLICA_ID
        }), 200

    except sqlite3.Error:
        return jsonify({
            "error": "Replication database error"
        }), 503


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "service": "order",
        "replica": REPLICA_ID,
        "role": ROLE,
        "status": "blocked" if replication_failed else "ok"
    }), 503 if replication_failed else 200


# Diagnostic endpoint for comparing replica databases.
@app.route("/internal/orders", methods=["GET"])
def show_orders():
    with WRITE_LOCK:
        try:
            return jsonify({
                "replica": REPLICA_ID,
                "orders": list_orders()
            })

        except sqlite3.Error:
            return jsonify({
                "error": "Order database unavailable"
            }), 503


# Finalize the order and replicate its final state.
def finalize_order(
    request_id,
    status,
    unit_price=None,
    total_price=None
):
    global replication_failed

    try:
        updated = update_order_status(
            request_id,
            status,
            unit_price,
            total_price
        )

        if not updated:
            replication_failed = True
            return False

        return synchronize_order(request_id)

    except sqlite3.Error:
        replication_failed = True
        return False


def finish_with_error(
    request_id,
    message,
    status_code,
    order_status="failed",
    unit_price=None,
    total_price=None,
    **extra
):
    if not finalize_order(
        request_id,
        order_status,
        unit_price,
        total_price
    ):
        return replication_error(request_id)

    return jsonify({
        "error": message,
        "request_id": request_id,
        **extra
    }), status_code


@app.route("/purchase", methods=["POST"])
def purchase_book():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "JSON body is required"
        }), 400

    # Forward secondary purchases to the primary.
    # Do not hold the secondary lock while forwarding.
    if ROLE == "secondary":
        try:
            response = requests.post(
                f"{PRIMARY_URL}/purchase",
                json=data,
                timeout=90
            )

            return jsonify(
                response.json()
            ), response.status_code

        except (requests.RequestException, ValueError):
            return jsonify({
                "error": "Primary unavailable or result uncertain",
                "request_id": data.get("request_id")
            }), 503

    # Serialize purchases at the primary.
    with WRITE_LOCK:
        return process_purchase(data)


def process_purchase(data):
    global replication_failed

    if replication_failed:
        return jsonify({
            "error": "Order service blocked; recovery required"
        }), 503

    request_id = data.get("request_id")
    item_number = data.get("item_number")
    quantity = data.get("quantity", 1)

    # Validate purchase data.
    if (
        not isinstance(request_id, str)
        or not request_id.strip()
        or len(request_id) > 128
    ):
        return jsonify({
            "error": "request_id must be a non-empty string (max 128 characters)"
        }), 400

    if type(item_number) is not int or item_number <= 0:
        return jsonify({
            "error": "item_number must be a positive integer"
        }), 400

    if type(quantity) is not int or quantity <= 0:
        return jsonify({
            "error": "quantity must be a positive integer"
        }), 400

    try:
        created = create_order(
            request_id,
            item_number,
            quantity
        )

        # Duplicate requests must never deduct stock again.
        if not created:
            existing = get_order(request_id)

            if existing is None:
                return jsonify({
                    "error": "Order lookup failed"
                }), 503

            if (
                existing["item_number"] != item_number
                or existing["quantity"] != quantity
            ):
                return jsonify({
                    "error": "request_id already used for different purchase data"
                }), 409

            if existing["status"] == "completed":
                if not synchronize_order(request_id):
                    return replication_error(request_id)

                return jsonify({
                    "message": "Order already completed",
                    "order": existing
                }), 200

            return jsonify({
                "message": "Order already exists; no new stock deduction attempted",
                "order": existing
            }), 202

        # Replicate the pending order.
        if not synchronize_order(request_id):
            return replication_error(request_id)

        claimed = claim_order(request_id)

        if not claimed:
            return jsonify({
                "error": "Order could not be claimed"
            }), 503

        # Replicate the processing state before deducting stock.
        if not synchronize_order(request_id):
            return replication_error(request_id)

    except sqlite3.Error:
        replication_failed = True

        return jsonify({
            "error": "Order database unavailable"
        }), 503

    # Retrieve current book information.
    try:
        response = requests.get(
            f"{CATALOG_SERVICE_URL}/info/{item_number}",
            timeout=10
        )

        if response.status_code == 404:
            return finish_with_error(
                request_id,
                "Book not found",
                404
            )

        if response.status_code != 200:
            return finish_with_error(
                request_id,
                "Catalog service error",
                502
            )

        book = response.json()

        if not isinstance(book, dict) or not all(
            key in book
            for key in ("id", "title", "price", "stock")
        ):
            return finish_with_error(
                request_id,
                "Invalid book data from catalog",
                502
            )

        if (
            type(book["id"]) is not int
            or book["id"] != item_number
            or type(book["price"]) not in (int, float)
            or type(book["stock"]) is not int
            or not (0 <= book["price"] < float("inf"))
            or book["stock"] < 0
        ):
            return finish_with_error(
                request_id,
                "Invalid book values from catalog",
                502
            )

        if book["stock"] < quantity:
            return finish_with_error(
                request_id,
                "Insufficient stock",
                409,
                available_stock=book["stock"]
            )

    except (requests.RequestException, ValueError):
        return finish_with_error(
            request_id,
            "Could not verify book information",
            503
        )

    unit_price = float(book["price"])
    total_price = round(unit_price * quantity, 2)

    # Catalog handles stock deduction, cache invalidation,
    # and synchronization of both catalog replicas.
    try:
        decrement_response = requests.patch(
            f"{CATALOG_SERVICE_URL}/books/{item_number}/decrement",
            json={"quantity": quantity},
            timeout=45
        )

    except requests.RequestException:
        return finish_with_error(
            request_id,
            "Stock deduction result is uncertain; do not retry with a new request_id",
            503,
            "uncertain",
            unit_price,
            total_price
        )

    if decrement_response.status_code == 409:
        return finish_with_error(
            request_id,
            "Insufficient stock",
            409
        )

    if decrement_response.status_code == 404:
        return finish_with_error(
            request_id,
            "Book not found",
            404
        )

    if decrement_response.status_code != 200:
        return finish_with_error(
            request_id,
            "Stock deduction result is uncertain",
            502,
            "uncertain",
            unit_price,
            total_price
        )

    # Confirm success only after both order replicas are updated.
    if not finalize_order(
        request_id,
        "completed",
        unit_price,
        total_price
    ):
        return replication_error(request_id)

    print(
        f"bought book {book['title']}",
        flush=True
    )

    return jsonify({
        "message": "Purchase completed successfully",
        "order": get_order(request_id)
    }), 201


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5002,
        threaded=True
    )
