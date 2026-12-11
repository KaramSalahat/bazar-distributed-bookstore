# Bazar.com – Lab 2 Performance Evaluation

## 1. Introduction

The purpose of this evaluation is to measure the performance of the replicated Bazar.com distributed bookstore with and without frontend caching. The evaluation also examines cache invalidation, data consistency, and the effect of replication on purchase operations.

## 2. Experimental Environment

The system was deployed using Docker Compose on Ubuntu running through WSL2. The architecture consists of five services:

- One frontend service.
- Two catalog replicas.
- Two order replicas.

The frontend uses Round Robin load balancing to distribute backend requests. Each replica maintains its own SQLite database, while the frontend maintains an in-memory cache for read operations.

## 3. Testing Methodology

Two experimental configurations were evaluated:

- Cache OFF: All catalog queries are forwarded to backend replicas.
- Cache ON: Previously requested catalog information can be retrieved directly from the frontend cache.

Both configurations used the same workload:

- 100 measured book information queries.
- 20 purchase operations.
- 20 post-purchase queries.
- Identical initial inventory conditions.
- The same hardware and software environment.

Seven initial queries were performed to warm up the system before measuring query response times.

Python's `time.perf_counter()` was used to measure elapsed response times in milliseconds. Inventory consistency was checked after every purchase.

## 4. Experimental Results

| Performance Metric | Cache OFF | Cache ON |
|---|---:|---:|
| Average Query Response Time (ms) | 10.0493 | 2.4138 |
| Average Purchase Response Time (ms) | 180.1856 | 215.3978 |
| Average Post-write Query Time (ms) | 11.8372 | 13.4044 |
| Average Local Invalidation Time (ms) | 0.138240 | 0.180875 |
| Cache Hits | 0 | 120 |
| Cache Misses | 147 | 27 |
| Cache Invalidations | 20 | 20 |
| Cache Hit Rate | 0% | 81.63% |

The complete experimental results are available in `benchmark_results.csv` and `benchmark_results.json`.

## 5. Query Performance

![Query Response Time](query_response_time.png)

Caching reduced the average query response time from 10.0493 ms to 2.4138 ms.

The percentage improvement was calculated as follows:

Query latency reduction = ((10.0493 - 2.4138) / 10.0493) × 100

Query latency reduction = 75.98%

Cached queries were approximately 4.16 times faster than queries performed without caching.

This improvement occurs because cached requests avoid unnecessary communication with backend catalog replicas and repeated database operations.

## 6. Purchase Performance

![Purchase Response Time](purchase_response_time.png)

The average purchase response time increased from 180.1856 ms without caching to 215.3978 ms with caching.

The measured increase was approximately 19.54%.

Purchase operations are never served from the cache. They require inventory validation, database updates, replication, and cache consistency coordination.

The observed difference may also be influenced by system scheduling and experimental variability. Therefore, the entire increase cannot be attributed solely to caching.

## 7. Cache Invalidation

![Cache Invalidation Time](cache_invalidation_time.png)

The system uses server-push invalidation to prevent outdated catalog information from being returned after inventory or price changes.

Before a catalog write is performed, the frontend invalidates its cached entries and temporarily blocks catalog reads during the mutation.

The average local invalidation time was:

- Cache OFF: 0.138240 ms.
- Cache ON: 0.180875 ms.

Both configurations recorded 20 invalidation operations because the consistency protocol remains active even when caching is disabled.

These measurements represent local cache invalidation processing time rather than the complete distributed consistency protocol latency.

## 8. Cache Hit Rate

![Cache Hit Rate](cache_hit_rate.png)

With caching enabled, the frontend recorded 120 cache hits and 27 cache misses.

Cache Hit Rate = (120 / 147) × 100 = 81.63%

This demonstrates that a significant portion of the experimental read workload was served without contacting the catalog replicas.

The reported statistics include warm-up queries and queries performed during the purchase benchmark.

## 9. Post-write Query Latency

![Post-write Query Latency](post_write_query_latency.png)

After each successful purchase, an additional query was performed to verify that the updated inventory was returned.

The average post-write query response times were:

- Cache OFF: 11.8372 ms.
- Cache ON: 13.4044 ms.

When caching was enabled, the first query following invalidation resulted in a cache miss and retrieved fresh information from a catalog replica.

All inventory consistency checks passed during the benchmark.

## 10. Replication and Concurrency Results

Additional functional tests were performed to evaluate replication and concurrent purchases.

| Test | Result |
|---|---|
| Catalog Replica Consistency | Passed |
| Order Replica Consistency | Passed |
| Round Robin Load Balancing | Passed |
| Cache HIT and MISS | Passed |
| Purchase Cache Invalidation | Passed |
| Price Update Replication | Passed |
| Stock Increment Replication | Passed |
| Duplicate Purchase Prevention | Passed |
| Concurrent Purchase Handling | Passed |

During the concurrency test, ten simultaneous purchase requests were submitted for a book with eight available copies.

Eight purchases succeeded, while two requests were rejected due to insufficient stock. Both catalog replicas reported a final stock of zero, and both order replicas contained identical order records.

No overselling occurred during the experiment.

## 11. Limitations

The experiments were conducted on a single physical machine using Docker containers. Performance may differ when replicas are deployed across separate physical machines.

The benchmark represents one experimental run. Additional repetitions would provide more reliable statistical comparisons.

The cache uses complete invalidation rather than selective invalidation, which may remove entries that were not affected by a particular update.

The primary-based replication architecture also introduces additional write latency and does not currently provide automatic primary failover.

The tests demonstrate consistency during successful operations under the tested conditions, rather than guaranteeing consistency under every possible crash or network failure.

## 12. Conclusion

The experimental results demonstrate that frontend caching significantly improves read performance in the Bazar.com distributed bookstore.

Caching reduced average query latency by 75.98% and achieved a cache hit rate of 81.63%.

The replication and cache invalidation mechanisms maintained consistent inventory and order information during the tested purchase, price update, stock update, and concurrent purchase operations.

Overall, the implemented architecture provides improved read performance while maintaining data consistency under the evaluated workload.
