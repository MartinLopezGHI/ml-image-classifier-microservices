# Image Classifier — ML Microservices in Production

An end-to-end machine learning system that classifies images into 1,000
categories using a CNN (ResNet50), built as a set of Dockerized
microservices: a FastAPI backend, a Redis job queue, a dedicated ML
worker, PostgreSQL persistence and a Streamlit web UI.

Built as the final project for Sprint 4 of the Anyone AI
"Machine Learning Engineering" program.

## Architecture

```
User → Streamlit UI → FastAPI (JWT auth)
                          │
                 hash & store image ──► shared volume (uploads/)
                          │
                    Redis queue  ◄──── lpush job
                          │
              ML worker(s) — brpop → ResNet50 → set result
                          │
                    FastAPI polls result → response → UI
                          │
                    PostgreSQL (users & feedback)
```

- **API and model are fully decoupled** through a Redis queue
  (producer/consumer pattern), so the ML service can be scaled
  horizontally with `docker compose up -d --scale model=N` — zero code
  changes, workers compete for jobs (competing-consumers pattern).
- **Images are deduplicated** by MD5 content hash before storage:
  identical uploads are written to disk only once.
- **Auth** uses the OAuth2 password flow with JWT tokens; passwords
  are hashed with Argon2.
- **Adaptive batch processing** (optional Part 3): the worker blocks
  for the first job, then drains up to `BATCH_SIZE` queued jobs and
  runs a single model forward pass for the whole batch.

## Tech Stack

Python · FastAPI · TensorFlow (ResNet50) · Redis · PostgreSQL ·
SQLAlchemy · Streamlit · Docker & docker-compose · Locust · pytest

## Quick Start

Requirements: Docker and docker-compose.

```bash
# 1. Environment variables and shared network (one time only)
cp .env.original .env
docker network create shared_network

# 2. Build and launch all services
docker compose up --build -d

# 3. Populate the database (creates default user admin@example.com / admin)
cd api
cp .env.original .env
docker compose up --build
cd ..
```

Then open:

- **Web UI:** http://localhost:9090
- **API docs (Swagger):** http://localhost:8000/docs

Log in with `admin@example.com` / `admin`, upload an image, classify
it and send feedback about the prediction.

## Tests

18 automated tests across four levels:

| Suite | Command | Result |
|---|---|---|
| Model (unit) | `cd model && docker build -t model_test --target test .` | 1/1 ✅ |
| API (unit) | `cd api && docker build -t fastapi_test --target test .` | 9/9 ✅ |
| UI (unit) | `cd ui && docker build -t ui_test --target test .` | 6/6 ✅ |
| Integration (E2E) | `python -m pytest tests/test_integration.py` | 2/2 ✅ |

Unit tests run inside Docker via multi-stage builds (the `test` stage
runs pytest during the image build). Integration tests run from the
host against the live system.

## Load Testing & Scaling

The system was stress-tested with Locust — full methodology, hardware
specs, result tables and analysis in
[`stress_test/REPORT.md`](stress_test/REPORT.md). Highlights:

- **Baseline (5 users / 1 model instance):** median predict latency
  2.5 s, driven by sequential inference through the Redis queue.
- **Scaling to 2 instances:** tail latency improved (p95 −22%,
  max −25%) and failures dropped to 0% under moderate load; under
  heavy load (15 users) throughput rose 60%.
- **Saturation analysis:** at 15 concurrent users the system
  saturates — inference demand exceeds CPU-bound worker capacity and
  the API's gunicorn worker pool becomes a second bottleneck.
- **Batch processing experiment:** an honest negative result — on a
  2-core CPU, batching kept throughput flat while worsening median
  latency (+57%), since batching only pays off when spare compute
  exists (e.g. GPUs). A reminder that optimizations must always be
  measured.

## What I Implemented

Starting from a project skeleton, I completed:

- **`api/Dockerfile.populate`** — containerized DB bootstrap script.
- **`model/ml_service.py`** — the ML worker: Redis connection,
  ResNet50 inference pipeline (load → resize → preprocess → predict →
  decode), the job-processing loop, and the adaptive batch mode.
- **`api/app/utils.py`** — image-extension validation and MD5
  content hashing for deduplication.
- **`api/app/model/services.py`** — the Redis producer: unique job
  IDs (UUID4), `lpush` enqueueing and result polling.
- **`api/app/model/router.py`** — the `/predict` endpoint:
  validation, hashing, storage and prediction orchestration.
- **`api/app/user/router.py`** — user registration with duplicate
  e-mail checking.
- **`ui/app/image_classifier_app.py`** — the Streamlit client
  functions: login (OAuth2 form flow), predict (multipart upload) and
  feedback (JSON body).
- **`stress_test/locustfile.py`** — load tests for the index and
  predict endpoints, with per-user token reuse via `on_start`.
- **`stress_test/REPORT.md`** — the performance report.

Along the way I debugged real production-style issues: an
incompatible `postgres:latest` major-version upgrade (fixed by
pinning `postgres:16`), gunicorn worker timeouts killing long-polling
requests, cascading saturation when the model service is unavailable,
and cross-platform networking quirks (`0.0.0.0` vs `localhost` on
Windows).

## Project Structure

```
├── api/            # FastAPI service (auth, users, feedback, predict)
├── model/          # ML worker (ResNet50 + Redis consumer)
├── ui/             # Streamlit web app
├── stress_test/    # Locust load tests + performance report
├── tests/          # End-to-end integration tests
├── uploads/        # Shared volume for uploaded images
└── docker-compose.yml
```

## License / Attribution

Project skeleton and assignment by [Anyone AI](https://anyone.ai) —
implementation, load testing and performance analysis by me.
