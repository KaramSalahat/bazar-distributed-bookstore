# Bazar.com – Lab 2 System Design Document

**Distributed and Operating Systems – Fall 2026**

**Project:** Replication, Caching and Consistency

**Prepared by:** Lojain Mansour and Karam Salahat

## 1. Introduction

Lab 2 extends the multi-tier online bookstore developed in Lab 1 by introducing service replication, load balancing, frontend caching, and data consistency mechanisms.

The main objective is to improve read performance while maintaining consistent inventory and order information across multiple service replicas. The original bookstore was also extended to include seven books.

## 2. System Architecture

The system consists of five independent services communicating through REST APIs.

```text
                     Client
                        |
                  Frontend Service
                   Port: 5000
                  In-Memory Cache
                        |
              Round Robin Load Balancer
                 /                 \
         Catalog Services       Order Services
           /         \           /         \
      Catalog-1   Catalog-2   Order-1    Order-2
       Primary    Secondary   Primary   Secondary
        5001        5003       5002       5004
          |           |          |          |
       SQLite      SQLite     SQLite     SQLite
```

Each backend replica has its own SQLite database and Docker volume. Docker Compose manages service deployment, networking, and persistent storage.

| Service | Host Port | Responsibility |
|---|---:|---|
| Frontend | 5000 | Request routing and caching |
| Catalog-1 | 5001 | Primary inventory management |
| Catalog-2 | 5003 | Secondary catalog replica |
| Order-1 | 5002 | Primary purchase processing |
| Order-2 | 5004 | Secondary order replica |

## 3. Load Balancing

The frontend implements Round Robin load balancing using separate counters for catalog and order requests.

Catalog requests that cannot be served from the cache are distributed alternately between the two catalog replicas. Purchase requests are similarly distributed between the two order replicas.

Write requests received by secondary replicas are forwarded to their corresponding primary replicas. This approach distributes incoming requests while maintaining centralized write coordination.

## 4. Frontend Caching

The frontend maintains an in-memory cache for book information and search results.

When a client submits a read request:

1. The frontend checks whether the requested information exists in the cache.
2. If the information is available, it returns a cache hit.
3. Otherwise, the request is forwarded to a catalog replica.
4. Successful responses are stored in the cache for subsequent requests.

Purchase requests bypass the cache and are always forwarded to an order service.

The frontend also provides cache configuration, reset, and statistics endpoints to support performance evaluation.

## 5. Catalog Replication and Consistency

The catalog service uses primary-secondary replication. The primary replica coordinates all inventory and price modifications.

A successful catalog mutation follows these steps:

1. Notify the frontend to invalidate cached catalog information and block reads temporarily.
2. Prepare the secondary replica for the upcoming mutation.
3. Update the primary database.
4. Replicate the updated book information to the secondary database.
5. Complete the secondary replication operation.
6. Release the frontend cache restriction.

Cache invalidation occurs before database modification. This prevents previously cached information from being returned during a coordinated write.

The frontend also uses a cache generation counter to prevent outdated responses from being inserted into the cache when a concurrent mutation occurs.

## 6. Order Replication

The order service also uses primary-secondary replication.

Each purchase is associated with a unique request identifier. Order information and status changes are replicated to the secondary order database.

The purchase process includes inventory validation, stock deduction, order status updates, and replication.

The unique request identifier provides duplicate purchase protection. Repeated requests with the same identifier and purchase details return the existing completed order instead of deducting inventory again.

## 7. Concurrency Control

The primary order service uses a synchronization lock to serialize purchase processing. Catalog modifications are also protected by synchronization locks.

Before completing a purchase, the system verifies that sufficient inventory is available. Requests exceeding the available quantity are rejected.

During testing, ten concurrent purchase requests were submitted for a book containing eight available copies. Eight requests succeeded and two were rejected. Both catalog replicas reported zero remaining copies, and both order databases contained identical records.

This demonstrated correct concurrency handling without overselling under the tested workload.

## 8. Design Trade-offs and Limitations

The primary-secondary architecture simplifies write coordination and reduces conflicting updates. However, centralized write processing can become a performance bottleneck.

Synchronous replication improves consistency during successful operations but increases purchase latency because updates must be coordinated across multiple services.

Complete cache invalidation simplifies consistency management but may unnecessarily remove unaffected entries.

The current implementation does not provide automatic primary failover or durable distributed transaction recovery. A failed replication operation may require manual recovery. Therefore, consistency during arbitrary crashes and network failures is not guaranteed.

All services were tested on one physical machine using Docker containers. A multi-machine deployment may introduce additional network latency and failure conditions.

## 9. Future Improvements

Possible improvements include:

- Selective cache invalidation.
- Least Recently Used (LRU) cache replacement.
- Automatic primary failover.
- Durable replication logs and recovery mechanisms.
- Authentication for internal service endpoints.
- Deployment and testing across multiple physical machines.

## 10. Deployment and Execution

The system requires Docker, Docker Compose, and Python 3 for the benchmark scripts.

Build and start all services:

```bash
docker compose up -d --build
```

Check running containers:

```bash
docker compose ps
```

Search for books:

```bash
curl http://localhost:5000/search/distributed%20systems
```

Retrieve book information:

```bash
curl http://localhost:5000/info/1
```

Purchase a book:

```bash
curl -X POST http://localhost:5000/purchase \
-H "Content-Type: application/json" \
-d '{"request_id":"example-order-001","item_number":1,"quantity":1}'
```

View cache statistics:

```bash
curl http://localhost:5000/cache/stats
```

Run the performance benchmark:

```bash
python3 benchmarks/performance_test.py
```

Generate performance graphs (requires Matplotlib):

```bash
python3 benchmarks/generate_plots.py
```

Stop the system while preserving database volumes:

```bash
docker compose down
```

## 11. Conclusion

Lab 2 successfully extends Bazar.com with replicated backend services, Round Robin load balancing, frontend caching, and coordinated cache invalidation.

Functional testing demonstrated consistent inventory and order replication, duplicate purchase prevention, and correct concurrent purchase handling.

Performance testing showed a 75.98% reduction in average query latency with caching enabled. Detailed experimental results and performance graphs are provided in the accompanying performance report.
