# Bazar.com – Distributed Online Bookstore

**Distributed and Operating Systems – Fall 2026**

## Team Members

- Lojain Mansour
- Karam Salahat

## Project Overview

Bazar.com is a distributed multi-tier online bookstore developed using Python, Flask, SQLite, REST APIs, and Docker.

The project was implemented in two stages:

- **Lab 1:** Multi-tier bookstore architecture, catalog management, purchase processing, and concurrency control.
- **Lab 2:** Service replication, Round Robin load balancing, frontend caching, cache invalidation, and performance evaluation.

## System Features

### Lab 1

- Search books by topic.
- Retrieve book information.
- Purchase books.
- Manage inventory and prices.
- Prevent duplicate purchases.
- Handle concurrent purchase requests.

### Lab 2

- Seven available books.
- Two catalog replicas.
- Two order replicas.
- Independent SQLite databases.
- Round Robin load balancing.
- In-memory frontend caching.
- Server-push cache invalidation.
- Primary-secondary replication.
- Concurrent purchase protection.
- Performance benchmarking.
- Docker-based deployment.

## System Architecture

```text
                       Client
                          |
                  Frontend Service
                     Port 5000
                          |
                   In-Memory Cache
                          |
               Round Robin Load Balancer
                  /                  \
          Catalog Services        Order Services
            /        \              /        \
       Catalog-1  Catalog-2     Order-1    Order-2
         5001       5003          5002       5004
           |          |             |          |
        SQLite     SQLite        SQLite     SQLite
```

## Services and Ports

| Service | Port | Responsibility |
|---|---:|---|
| Frontend | 5000 | Routing and caching |
| Catalog-1 | 5001 | Primary catalog |
| Catalog-2 | 5003 | Secondary catalog |
| Order-1 | 5002 | Primary order processing |
| Order-2 | 5004 | Secondary order replica |

## Technologies

- Python 3
- Flask
- SQLite
- REST APIs
- Docker
- Docker Compose
- Matplotlib
- Git and GitHub

## Available Books

| ID | Book Title | Topic |
|---|---|---|
| 1 | How to get a good grade in DOS in 40 minutes a day. | Distributed Systems |
| 2 | RPCs for Noobs. | Distributed Systems |
| 3 | Xen and the Art of Surviving Undergraduate School. | Undergraduate School |
| 4 | Cooking for the Impatient Undergrad. | Undergraduate School |
| 5 | How to finish Project 3 on time | Distributed Systems |
| 6 | Why theory classes are so hard. | Undergraduate School |
| 7 | Spring in the Pioneer Valley | Undergraduate School |

## Installation and Execution

### Requirements

- Docker
- Docker Compose
- Git
- Python 3 for performance testing
- Matplotlib for graph generation

### Clone the Repository

```bash
git clone -b lab2 https://github.com/KaramSalahat/bazar-distributed-bookstore.git
cd bazar-distributed-bookstore
```

### Build and Start the System

```bash
docker compose up -d --build
```

### Check Running Services

```bash
docker compose ps
```

### Stop the System

```bash
docker compose down
```

Database volumes are preserved when stopping the system.

## API Examples

### Health Check

```bash
curl http://localhost:5000/health
```

### Search Books

```bash
curl http://localhost:5000/search/distributed%20systems
```

### Retrieve Book Information

```bash
curl http://localhost:5000/info/1
```

### Purchase a Book

```bash
curl -X POST http://localhost:5000/purchase \
-H "Content-Type: application/json" \
-d '{"request_id":"example-order-001","item_number":1,"quantity":1}'
```

Use a unique request ID for each new purchase.

### Update Book Price

```bash
curl -X PATCH http://localhost:5001/books/1/price \
-H "Content-Type: application/json" \
-d '{"price":65.0}'
```

### Increase Book Stock

```bash
curl -X PATCH http://localhost:5001/books/1/increment \
-H "Content-Type: application/json" \
-d '{"quantity":5}'
```

### View Cache Statistics

```bash
curl http://localhost:5000/cache/stats
```

### Disable Caching

```bash
curl -X POST http://localhost:5000/cache/config \
-H "Content-Type: application/json" \
-d '{"enabled":false}'
```

### Enable Caching

```bash
curl -X POST http://localhost:5000/cache/config \
-H "Content-Type: application/json" \
-d '{"enabled":true}'
```

### Reset Cache and Statistics

```bash
curl -X POST http://localhost:5000/cache/reset
```

## Replication and Consistency

The system uses primary-secondary replication for both catalog and order services.

Write operations are coordinated by the primary replicas. Updated information is replicated to secondary databases before successful completion is reported.

The frontend uses server-push cache invalidation before catalog modifications. Cached information is removed, and catalog reads are temporarily blocked during coordinated mutations.

Purchase operations always bypass the cache.

## Concurrency Testing

Ten simultaneous purchase requests were submitted for a book with eight available copies.

| Metric | Result |
|---|---:|
| Initial Stock | 8 |
| Concurrent Requests | 10 |
| Successful Purchases | 8 |
| Rejected Purchases | 2 |
| Final Primary Stock | 0 |
| Final Secondary Stock | 0 |
| Order Replicas Identical | Yes |
| Overselling | No |

The system successfully prevented overselling during the tested concurrent workload.

## Performance Evaluation

Performance was evaluated using 100 measured queries and 20 purchases for each cache configuration.

| Metric | Cache OFF | Cache ON |
|---|---:|---:|
| Average Query Time | 10.0493 ms | 2.4138 ms |
| Average Purchase Time | 180.1856 ms | 215.3978 ms |
| Post-write Query Time | 11.8372 ms | 13.4044 ms |
| Local Invalidation Time | 0.138240 ms | 0.180875 ms |
| Cache Hit Rate | 0% | 81.63% |

Caching reduced average query latency by **75.98%**, providing approximately **4.16 times faster query responses** under the evaluated workload.

### Query Response Time

![Query Response Time](docs/performance/query_response_time.png)

### Purchase Response Time

![Purchase Response Time](docs/performance/purchase_response_time.png)

### Cache Hit Rate

![Cache Hit Rate](docs/performance/cache_hit_rate.png)

### Run Performance Tests

```bash
python3 benchmarks/performance_test.py
```

The benchmark performs real test purchases and restores the selected book's inventory afterward. Benchmark order records remain in the databases.

### Generate Performance Graphs

```bash
python3 benchmarks/generate_plots.py
```

## Project Structure

```text
bazar-distributed-bookstore/
├── catalog-service/
│   ├── app.py
│   ├── books.json
│   ├── init_db.py
│   ├── requirements.txt
│   └── Dockerfile
├── order-service/
│   ├── app.py
│   ├── database.py
│   ├── requirements.txt
│   └── Dockerfile
├── frontend-service/
│   ├── app.py
│   ├── requirements.txt
│   └── Dockerfile
├── benchmarks/
│   ├── performance_test.py
│   └── generate_plots.py
├── docs/
│   ├── DESIGN.md
│   ├── OUTPUT.txt
│   ├── LAB2_DESIGN.md
│   ├── LAB2_OUTPUT.txt
│   └── performance/
│       ├── PERFORMANCE_REPORT.md
│       ├── benchmark_results.csv
│       ├── benchmark_results.json
│       └── Performance graphs
├── docker-compose.yml
└── README.md
```

## Documentation

### Lab 1

- [System Design](docs/DESIGN.md)
- [Test Output](docs/OUTPUT.txt)

### Lab 2

- [System Design Document](docs/LAB2_DESIGN.md)
- [Functional Test Results](docs/LAB2_OUTPUT.txt)
- [Performance Evaluation Report](docs/performance/PERFORMANCE_REPORT.md)
- [Benchmark Results CSV](docs/performance/benchmark_results.csv)
- [Benchmark Results JSON](docs/performance/benchmark_results.json)

### Performance Graphs

- [Query Response Time](docs/performance/query_response_time.png)
- [Purchase Response Time](docs/performance/purchase_response_time.png)
- [Cache Invalidation Time](docs/performance/cache_invalidation_time.png)
- [Cache Hit Rate](docs/performance/cache_hit_rate.png)
- [Post-write Query Latency](docs/performance/post_write_query_latency.png)

## Limitations and Future Improvements

The current implementation was tested using Docker containers on a single physical machine.

Automatic primary failover and durable distributed transaction recovery are not implemented. Consistency during arbitrary crashes and network failures is therefore not guaranteed.

Future improvements include selective cache invalidation, LRU cache replacement, automatic failover, durable replication logs, internal API authentication, and multi-machine deployment.

## Conclusion

Bazar.com demonstrates a distributed multi-tier bookstore architecture with replicated services, load balancing, frontend caching, and coordinated data consistency.

Functional and performance testing demonstrated successful replication, duplicate purchase prevention, concurrency control, and improved read performance under the evaluated conditions.

Developed as part of the Distributed and Operating Systems course – Fall 2026.
