# Stress Testing Report — FastAPI ML App

## 1. Server Hardware Specs

| Component | Detail                                          |
|-----------|--------------------------------------------------|
| CPU       | Intel Core i5-5200U @ 2.20GHz (2 cores / 4 threads) |
| RAM       | 8 GB                                             |
| OS        | Windows 10 Home + Docker Desktop (WSL2 backend)  |
| GPU       | None (TensorFlow running on CPU)                 |

**Note:** all services (API, Redis, PostgreSQL, UI and 1–2 model instances)
ran on the same machine as the Locust load generator, plus unrelated
background containers. Results should be read as relative comparisons,
not absolute benchmarks.

## 2. Methodology

- Tool: Locust 2.45.0, web UI mode.
- Tasks: `GET /docs` (index, weight 1) and `POST /model/predict`
  uploading `dog.jpeg` (weight 3). Each simulated user logs in once
  (`on_start`) and reuses its JWT token.
- Wait time per user: 1–5 s between tasks.
- Runs of ~5–9 minutes each. Model instances scaled with
  `docker compose up -d --scale model=N`.

## 3. Results

### Run 1 — 5 users / 1 model instance (baseline)

| Endpoint | # reqs | Fails | Median | p95 | Max | req/s |
|---|---|---|---|---|---|---|
| GET /docs | 132 | 0.00% | 16 ms | 1,300 ms | 5.4 s | 0.23 |
| POST /model/predict | 405 | 0.25% | 2,500 ms | 6,500 ms | 14.4 s | 0.71 |

### Run 2 — 5 users / 2 model instances

| Endpoint | # reqs | Fails | Median | p95 | Max | req/s |
|---|---|---|---|---|---|---|
| GET /docs | 106 | 0.00% | 17 ms | 1,900 ms | 4.7 s | 0.24 |
| POST /model/predict | 318 | 0.00% | 2,100 ms | 5,100 ms | 10.8 s | 0.73 |

### Run 3 — 15 users / 2 model instances

| Endpoint | # reqs | Fails | Median | p95 | Max | req/s |
|---|---|---|---|---|---|---|
| GET /docs | 77 | 2.60% | 52 ms | 4,700 ms | 30 s | 0.32 |
| POST /model/predict | 279 | 2.87% | 3,700 ms | 8,500 ms | 30 s | 1.17 |

## 4. Analysis

**Index vs predict.** `/docs` responds in tens of milliseconds while
`/predict` takes seconds: the bottleneck is not the API itself but the
ML inference, processed sequentially by each model worker through the
Redis queue.

**Scaling from 1 to 2 instances (5 users).** Tail latencies improved
(p95 −22%, max −25%) and failures dropped to zero. Median improved only
16% and throughput stayed flat because (a) with 5 users and 1–5 s wait
times the queue rarely builds up, so the second worker only helps
during bursts, and (b) both instances share the same 2-core CPU, so
they do not deliver the capacity of two independent machines.

**Increasing load to 15 users (2 instances).** Throughput rose 60%
(0.73 → 1.17 req/s), proving both workers consume the queue in
parallel (competing-consumers pattern). However, the system saturated:
median latency +76%, responses capped at 30 s (server-side timeout),
and 2.8% failures (connection resets). Diagnosis: inference demand
exceeded the CPU-bound capacity of the two workers, the Redis queue
grew faster than it drained, and the API's 4 gunicorn workers — all
blocked polling for slow predictions — could not even serve new login
requests.

## 5. Conclusions

1. Horizontal scaling of the model service works with zero code
   changes thanks to the Redis queue decoupling, and measurably
   improves tail latency and reliability under moderate load.
2. On this hardware the system handles ~5 concurrent users well with
   2 instances; at 15 users it degrades (latency, timeouts, errors).
3. On shared hardware, scaling beyond the number of physical cores
   yields diminishing returns; real gains require deploying replicas
   on separate machines (or a GPU).
4. Recommended next steps: increase gunicorn workers / timeout tuning
   on the API, deploy model replicas on dedicated hardware, and
   implement batch processing (optional Part 3) so each worker
   processes several queued images per inference call.

## 6. Part 3 — Batch Processing Experiment

The model service was modified to process jobs in adaptive batches:
the worker blocks for the first job (`brpop`), then drains up to
`BATCH_SIZE = 8` additional queued jobs (non-blocking `rpop`) and runs
a single `model.predict()` call for the whole batch.

### Run 4 — 15 users / 2 model instances / batch mode

| Endpoint | # reqs | Fails | Median | p95 | Max | req/s |
|---|---|---|---|---|---|---|
| GET /docs | 171 | 2.34% | 940 ms | 5,300 ms | 11.5 s | 0.39 |
| POST /model/predict | 488 | 1.84% | 5,800 ms | 16,000 ms | 31.4 s | 1.13 |

### Analysis

Batching did NOT improve performance on this hardware. Throughput was
flat (1.13 vs 1.17 req/s) while median latency worsened (+57%). The
reasons: (a) batching amortizes per-call overhead, which only yields
gains when spare compute exists (e.g. GPUs); on an already saturated
2-core CPU, a batch of 8 costs roughly 8x a single inference, so total
capacity is unchanged; (b) batching adds latency by design, since each
job must wait for its whole batch to finish before its result is
published; (c) larger in-memory batches added RAM pressure on an 8 GB
machine. The only improvement was a lower failure rate (2.87% → 1.84%),
consistent with the Redis queue being drained in larger chunks.

**Takeaway:** batch processing is a hardware-dependent optimization.
It should be expected to pay off on GPU-backed deployments, but it can
degrade latency on constrained CPU hosts — measuring before and after
is essential.