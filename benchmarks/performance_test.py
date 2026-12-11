import urllib.request
import json
import time
import statistics
import uuid
import csv
from pathlib import Path

BASE = "http://localhost:5000"
CATALOG = "http://localhost:5001"

QUERY_COUNT = 100
PURCHASE_COUNT = 20
BOOK_ID = 7

OUTPUT = Path("docs/performance")
OUTPUT.mkdir(parents=True, exist_ok=True)


def request(url, method="GET", data=None):
    payload = json.dumps(data).encode() if data is not None else None

    req = urllib.request.Request(
        url,
        data=payload,
        method=method,
        headers={"Content-Type": "application/json"}
    )

    start = time.perf_counter()

    with urllib.request.urlopen(req, timeout=120) as response:
        result = json.loads(response.read())
        headers = response.headers

    elapsed = (time.perf_counter() - start) * 1000

    return result, elapsed, headers


def set_cache(enabled):
    request(
        f"{BASE}/cache/config",
        "POST",
        {"enabled": enabled}
    )

    request(f"{BASE}/cache/reset", "POST")


def get_stock():
    result, _, _ = request(f"{CATALOG}/info/{BOOK_ID}")
    return result["stock"]


def restore_stock(target):
    current = get_stock()
    difference = target - current

    if difference == 0:
        return

    action = "increment" if difference > 0 else "decrement"

    request(
        f"{CATALOG}/books/{BOOK_ID}/{action}",
        "PATCH",
        {"quantity": abs(difference)}
    )


def benchmark(enabled):
    mode = "ON" if enabled else "OFF"

    print(f"\n=== CACHE {mode} ===")

    set_cache(enabled)

    query_times = []
    purchase_times = []
    miss_times = []

    # Warm up the same query workload in both modes.
    for book_id in range(1, 8):
        request(f"{BASE}/info/{book_id}")

    print("Running query benchmark...")

    for i in range(QUERY_COUNT):
        book_id = (i % 7) + 1

        _, elapsed, _ = request(
            f"{BASE}/info/{book_id}"
        )

        query_times.append(elapsed)

    print("Running purchase benchmark...")

    for i in range(PURCHASE_COUNT):

        # Populate the cache before each purchase.
        request(f"{BASE}/info/{BOOK_ID}")

        result, elapsed, _ = request(
            f"{BASE}/purchase",
            "POST",
            {
                "request_id": f"benchmark-{uuid.uuid4()}",
                "item_number": BOOK_ID,
                "quantity": 1
            }
        )

        if result["order"]["status"] != "completed":
            raise RuntimeError("Purchase failed")

        purchase_times.append(elapsed)

        # Measure the first query after invalidation.
        book, elapsed, headers = request(
            f"{BASE}/info/{BOOK_ID}"
        )

        expected_stock = initial_stock - i - 1

        if book["stock"] != expected_stock:
            raise RuntimeError("Stock consistency failed")

        if enabled:
            if headers.get("X-Cache") != "MISS":
                raise RuntimeError("Expected cache MISS")

        miss_times.append(elapsed)

    stats, _, _ = request(f"{BASE}/cache/stats")

    result = {
        "cache_mode": mode,
        "query_count": QUERY_COUNT,
        "purchase_count": PURCHASE_COUNT,
        "average_query_ms": round(
            statistics.mean(query_times), 4
        ),
        "average_purchase_ms": round(
            statistics.mean(purchase_times), 4
        ),
        "average_post_write_query_ms": round(
            statistics.mean(miss_times), 4
        ),
        "average_invalidation_ms": stats[
            "average_invalidation_ms"
        ],
        "cache_hits": stats["cache_hits"],
        "cache_misses": stats["cache_misses"],
        "invalidations": stats["invalidations"],
        "hit_rate_percent": stats["hit_rate_percent"]
    }

    for key, value in result.items():
        print(f"{key}: {value}")

    return result


original_stock = get_stock()
initial_stock = max(original_stock, PURCHASE_COUNT)

results = []

try:
    for enabled in [False, True]:
        restore_stock(initial_stock)
        results.append(benchmark(enabled))

finally:
    restore_stock(original_stock)
    set_cache(True)

off, on = results

improvement = (
    (off["average_query_ms"] - on["average_query_ms"])
    / off["average_query_ms"]
) * 100

summary = {
    "results": results,
    "query_latency_reduction_percent": round(improvement, 2)
}

with open(OUTPUT / "benchmark_results.json", "w") as file:
    json.dump(summary, file, indent=4)

with open(OUTPUT / "benchmark_results.csv", "w", newline="") as file:
    writer = csv.DictWriter(
        file,
        fieldnames=results[0].keys()
    )
    writer.writeheader()
    writer.writerows(results)

print("\n=== FINAL COMPARISON ===")
print(f"Query latency reduction: {improvement:.2f}%")
print("Original stock restored.")
print("Cache enabled.")
print("Results saved in docs/performance/")
