import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUTPUT = Path("docs/performance")

with open(OUTPUT / "benchmark_results.json") as file:
    data = json.load(file)

results = data["results"]

labels = ["Cache OFF", "Cache ON"]
colors = ["#64748b", "#2563eb"]


def create_plot(key, title, ylabel, filename, unit):

    values = [result[key] for result in results]

    fig, ax = plt.subplots(figsize=(8, 5))

    bars = ax.bar(
        labels,
        values,
        color=colors,
        width=0.5
    )

    ax.set_title(title, fontsize=15, fontweight="bold")
    ax.set_ylabel(ylabel, fontsize=12)

    ax.set_ylim(0, max(values) * 1.25)

    ax.grid(axis="y", linestyle="--", alpha=0.3)
    ax.set_axisbelow(True)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    for bar, value in zip(bars, values):
        ax.annotate(
            f"{value:.4f} {unit}",
            xy=(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height()
            ),
            xytext=(0, 8),
            textcoords="offset points",
            ha="center",
            fontsize=11,
            fontweight="bold"
        )

    fig.tight_layout()

    path = OUTPUT / filename

    fig.savefig(path, dpi=300, bbox_inches="tight")

    plt.close(fig)

    print(f"Created: {path}")


create_plot(
    "average_query_ms",
    "Average Query Response Time",
    "Response Time (ms)",
    "query_response_time.png",
    "ms"
)

create_plot(
    "average_purchase_ms",
    "Average Purchase Response Time",
    "Response Time (ms)",
    "purchase_response_time.png",
    "ms"
)

create_plot(
    "average_invalidation_ms",
    "Average Local Cache Invalidation Time",
    "Invalidation Time (ms)",
    "cache_invalidation_time.png",
    "ms"
)

create_plot(
    "hit_rate_percent",
    "Cache Hit Rate",
    "Hit Rate (%)",
    "cache_hit_rate.png",
    "%"
)

create_plot(
    "average_post_write_query_ms",
    "Post-write Query Latency",
    "Response Time (ms)",
    "post_write_query_latency.png",
    "ms"
)

print("\nAll performance graphs generated successfully.")
