
import os
import time
import threading

import requests
from flask import Flask, jsonify, request

app = Flask(__name__)

CATALOG_URLS = [
    url.strip()
    for url in os.getenv(
        "CATALOG_SERVICE_URLS",
        "http://catalog-1:5001,http://catalog-2:5001"
    ).split(",")
    if url.strip()
]

ORDER_URLS = [
    url.strip()
    for url in os.getenv(
        "ORDER_SERVICE_URLS",
        "http://order-1:5002,http://order-2:5002"
    ).split(",")
    if url.strip()
]

CACHE_ENABLED = os.getenv(
    "CACHE_ENABLED", "true"
).lower() == "true"

# Round Robin state.
catalog_index = 0
order_index = 0

BALANCE_LOCK = threading.Lock()
CACHE_LOCK = threading.RLock()

# In-memory cache and consistency state.
cache = {}
cache_generation = 0
active_mutation = None

stats = {
    "cache_hits": 0,
    "cache_misses": 0,
    "invalidations": 0,
    "invalidation_time_ms": 0.0,
    "catalog_requests": {},
    "order_requests": {}
}


# Select the next backend using Round Robin.
def next_catalog():
    global catalog_index

    with BALANCE_LOCK:
        url = CATALOG_URLS[catalog_index % len(CATALOG_URLS)]
        catalog_index += 1

        stats["catalog_requests"][url] = (
            stats["catalog_requests"].get(url, 0) + 1
        )

        return url


def next_order():
    global order_index

    with BALANCE_LOCK:
        url = ORDER_URLS[order_index % len(ORDER_URLS)]
        order_index += 1

        stats["order_requests"][url] = (
            stats["order_requests"].get(url, 0) + 1
        )

        return url


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "service": "frontend",
        "status": "ok",
        "cache_enabled": CACHE_ENABLED,
        "catalog_replicas": CATALOG_URLS,
        "order_replicas": ORDER_URLS
    }), 200


# Invalidate cached reads before a database write.
@app.route("/internal/cache/begin", methods=["POST"])
def begin_invalidation():
    global active_mutation
    global cache_generation

    started = time.perf_counter()

    data = request.get_json(silent=True) or {}
    mutation_id = data.get("mutation_id")

    if not mutation_id:
        return jsonify({
            "error": "Mutation ID required"
        }), 400

    with CACHE_LOCK:
        if active_mutation == mutation_id:
            return jsonify({
                "status": "already invalidated"
            }), 200

        if active_mutation is not None:
            return jsonify({
                "error": "Another mutation is active"
            }), 409

        active_mutation = mutation_id

        removed_entries = len(cache)

        cache.clear()
        cache_generation += 1

        elapsed = (
            time.perf_counter() - started
        ) * 1000

        stats["invalidations"] += 1
        stats["invalidation_time_ms"] += elapsed

    print(
        f"CACHE INVALIDATED: {mutation_id}, "
        f"removed={removed_entries}, "
        f"time={elapsed:.4f} ms",
        flush=True
    )

    return jsonify({
        "status": "invalidated",
        "removed_entries": removed_entries,
        "time_ms": elapsed
    }), 200


# Release the cache only after both replicas are updated.
@app.route("/internal/cache/end", methods=["POST"])
def end_invalidation():
    global active_mutation
    global cache_generation

    data = request.get_json(silent=True) or {}
    mutation_id = data.get("mutation_id")

    with CACHE_LOCK:
        if (
            active_mutation is None
            or active_mutation != mutation_id
        ):
            return jsonify({
                "error": "Mutation mismatch"
            }), 409

        cache.clear()
        cache_generation += 1
        active_mutation = None

    print(
        f"CACHE RELEASED: {mutation_id}",
        flush=True
    )

    return jsonify({
        "status": "released"
    }), 200


# Read from cache or forward the query to a catalog replica.
def cached_catalog_request(key, endpoint, params=None):

    for attempt in range(3):

        with CACHE_LOCK:
            # Never serve cached data during a database mutation.
            if active_mutation is not None:
                return jsonify({
                    "error": "Catalog update in progress"
                }), 503

            generation = cache_generation

            if CACHE_ENABLED and key in cache:
                stats["cache_hits"] += 1

                response = jsonify(cache[key])
                response.headers["X-Cache"] = "HIT"

                print(f"CACHE HIT: {key}", flush=True)

                return response, 200

            stats["cache_misses"] += 1

        catalog_url = next_catalog()

        # Do not hold the cache lock during network requests.
        try:
            backend_response = requests.get(
                f"{catalog_url}{endpoint}",
                params=params,
                timeout=30
            )

            data = backend_response.json()

        except requests.RequestException:
            return jsonify({
                "error": "Catalog service unavailable"
            }), 503

        except ValueError:
            return jsonify({
                "error": "Invalid catalog response"
            }), 502

        with CACHE_LOCK:
            # Reject stale responses received during invalidation.
            if active_mutation is not None:
                return jsonify({
                    "error": "Catalog update in progress"
                }), 503

            if generation != cache_generation:
                continue

            if backend_response.status_code == 200:
                if CACHE_ENABLED:
                    cache[key] = data

            response = jsonify(data)

            response.headers["X-Cache"] = (
                "MISS" if CACHE_ENABLED else "DISABLED"
            )

            response.headers["X-Backend"] = catalog_url

            print(
                f"CATALOG REQUEST: {catalog_url}, "
                f"key={key}",
                flush=True
            )

            return response, backend_response.status_code

    return jsonify({
        "error": "Catalog changed during query; retry"
    }), 503


@app.route("/search/<path:topic>", methods=["GET"])
def search_books(topic):
    topic = topic.strip()

    if not topic:
        return jsonify({
            "error": "Topic is required"
        }), 400

    return cached_catalog_request(
        key=f"search:{topic}",
        endpoint="/search",
        params={"topic": topic}
    )


@app.route("/info/<int:item_number>", methods=["GET"])
def book_info(item_number):
    return cached_catalog_request(
        key=f"info:{item_number}",
        endpoint=f"/info/{item_number}"
    )


# Purchase requests always go to an order replica.
# Purchase responses are never cached.
@app.route("/purchase", methods=["POST"])
def purchase_book():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "JSON body is required"
        }), 400

    order_url = next_order()

    try:
        backend_response = requests.post(
            f"{order_url}/purchase",
            json=data,
            timeout=120
        )

        response = jsonify(backend_response.json())

        response.headers["X-Backend"] = order_url
        response.headers["X-Cache"] = "BYPASS"

        print(
            f"ORDER REQUEST: {order_url}",
            flush=True
        )

        return response, backend_response.status_code

    except requests.RequestException:
        return jsonify({
            "error": "Order service unavailable or timed out",
            "request_id": data.get("request_id")
        }), 503

    except ValueError:
        return jsonify({
            "error": "Invalid order service response"
        }), 502


# Statistics for testing and performance measurements.
@app.route("/cache/stats", methods=["GET"])
def cache_stats():
    with CACHE_LOCK, BALANCE_LOCK:
        total = (
            stats["cache_hits"] +
            stats["cache_misses"]
        )

        hit_rate = (
            stats["cache_hits"] / total * 100
            if total else 0
        )

        average_invalidation = (
            stats["invalidation_time_ms"]
            / stats["invalidations"]
            if stats["invalidations"] else 0
        )

        return jsonify({
            "cache_enabled": CACHE_ENABLED,
            "cache_entries": len(cache),
            "cache_keys": list(cache.keys()),
            "cache_hits": stats["cache_hits"],
            "cache_misses": stats["cache_misses"],
            "hit_rate_percent": round(hit_rate, 2),
            "invalidations": stats["invalidations"],
            "average_invalidation_ms": round(
                average_invalidation, 6
            ),
            "mutation_active": active_mutation is not None,
            "catalog_requests": stats["catalog_requests"],
            "order_requests": stats["order_requests"]
        })


# Enable or disable caching for performance experiments.
@app.route("/cache/config", methods=["POST"])
def configure_cache():
    global CACHE_ENABLED
    global cache_generation

    data = request.get_json(silent=True) or {}
    enabled = data.get("enabled")

    if type(enabled) is not bool:
        return jsonify({
            "error": "enabled must be a boolean"
        }), 400

    with CACHE_LOCK:
        CACHE_ENABLED = enabled
        cache.clear()
        cache_generation += 1

    return jsonify({
        "cache_enabled": CACHE_ENABLED
    }), 200


# Reset cache and counters before benchmark runs.
@app.route("/cache/reset", methods=["POST"])
def reset_cache():
    global cache_generation

    with CACHE_LOCK, BALANCE_LOCK:
        if active_mutation is not None:
            return jsonify({
                "error": "Mutation in progress"
            }), 409

        cache.clear()
        cache_generation += 1

        stats["cache_hits"] = 0
        stats["cache_misses"] = 0
        stats["invalidations"] = 0
        stats["invalidation_time_ms"] = 0.0
        stats["catalog_requests"].clear()
        stats["order_requests"].clear()

    return jsonify({
        "status": "cache and statistics reset"
    }), 200


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        threaded=True
    )
