# ShopPulse — E-Commerce DataOps Platform

> **Contexte du projet (FR)** — Projet de *Pipeline Engineering & DataOps* : conception et
> automatisation d'un pipeline de données e-commerce (collecte, nettoyage, qualité, entrepôt
> décisionnel) avec tableaux de bord interactifs. Le projet est livré **fonctionnel mais
> volontairement non durci** : il sert de base de travail à une équipe cybersécurité qui devra
> l'auditer et le sécuriser. Voir [`SECURITY_HANDOFF.md`](./SECURITY_HANDOFF.md).

ShopPulse is a complete, runnable **Medallion Architecture** (Bronze → Silver → Gold) data
pipeline for a fictional e-commerce platform. It generates realistic multi-source data,
cleanses it with quarantine routing and quality gates, loads a star-schema warehouse, and
serves an interactive dashboard through a FastAPI backend.

This repository is the **Data Engineering handoff**: the pipeline is deliberately shipped in a
*pre-hardening* state. Security findings and a remediation backlog are documented in
[`SECURITY_HANDOFF.md`](./SECURITY_HANDOFF.md).

---

## 1. What this project demonstrates

| Capability | Implementation |
|---|---|
| Synthetic data engineering | Multi-source generator (orders CSV, web events JSONL, products/customers JSON) with controlled anomalies |
| Medallion architecture | Bronze ingestion → Silver cleansing/quarantine → Gold star schema |
| Data quality engineering | Rule-based validation, per-dataset quarantine, quality score and hard pipeline gate |
| Dimensional modeling | `dim_customers`, `dim_products`, `dim_date`, `fact_orders`, `fact_web_events` |
| Analytics engineering | SQL views for daily sales, category performance and web funnel |
| API & BI | FastAPI JSON endpoints + interactive Tailwind/Chart.js dashboard |
| Automation | Idempotent pipeline runs, scheduled watcher, Docker Compose stack |
| Testing & CI | 12 unit/integration tests, GitHub Actions pipeline smoke test |
| Security handoff | Intentional weak defaults + documented threat model and backlog |

---

## 2. Architecture

```
                       ┌──────────────────────────────────────────────┐
                       │              data/incoming (landing)         │
                       │  orders_*.csv   events_*.jsonl               │
                       │  products.json  customers.json               │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  BRONZE — raw ingestion + lineage metadata   │
                       │  _ingested_at · _source_file · _row_hash     │
                       │  data/bronze/*.csv                           │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  SILVER — cleanse · validate · deduplicate   │
                       │  referential integrity · ISO timestamps      │
                       │  data/silver/*.csv                           │
                       │  data/silver/quarantine/*.csv (+reason)      │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  QUALITY GATE — score + quarantine thresholds│
                       │  halt pipeline if score < 80 or rate > 35 %  │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  GOLD — SQLite star schema + KPI views       │
                       │  data/gold/ecommerce_dw.db                   │
                       └──────────────────────┬───────────────────────┘
                                              │
                       ┌──────────────────────▼───────────────────────┐
                       │  FastAPI  (/api/v1/*)  +  Dashboard  (/)     │
                       └──────────────────────────────────────────────┘
```

---

## 3. Repository structure

```
project_jamal/
├── config/
│   └── settings.py              # Central pydantic-settings configuration
├── src/
│   ├── data_generator/          # Synthetic multi-source data + anomaly injection
│   ├── ingestion/               # Bronze layer
│   ├── processing/              # Silver layer + quarantine routing
│   ├── quality/                 # Quality metrics and pipeline gates
│   ├── warehouse/               # Gold star schema + SQL views
│   ├── api/                     # FastAPI backend and embedded dashboard
│   └── orchestration/           # Typer CLI and pipeline runner
├── tests/                       # unittest integration suite (12 tests)
├── docs/GUIDE_SOUTENANCE.md     # French presentation & demo guide
├── docs/ARCHITECTURE_EXPLAINED.md # Architecture & how it works
├── docs/HOW_TO_USE.md           # Setup, run, API and troubleshooting guide
├── data/                        # Runtime artifacts (gitignored)
├── .github/workflows/           # CI pipeline + SecOps TODO block
├── Dockerfile                   # Pre-hardening image (see handoff)
├── docker-compose.yml           # API + scheduler stack
├── Makefile                     # Developer commands
└── SECURITY_HANDOFF.md          # Cybersecurity audit backlog
```

---

## 4. Quickstart

### Option A — Local Python

```bash
python -m pip install -r requirements.txt

# Windows: replace `make <target>` with the commands below
python -m src.orchestration.cli generate --orders 600 --events 1800
python -m src.orchestration.cli run
python -m src.orchestration.cli serve        # http://localhost:8000
```

### Option B — Docker Compose

```bash
docker compose up --build -d
# Dashboard: http://localhost:8000
# Scheduler: runs the pipeline every 60 s in a second container
docker compose down
```

### Make targets

| Command | Description |
|---|---|
| `make install` | Install Python dependencies |
| `make generate` | Generate synthetic orders + web events |
| `make run` | Run Bronze → Silver → Quality → Gold once |
| `make watch` | Run the pipeline every 30 s (Ctrl+C to stop) |
| `make serve` | Start FastAPI + dashboard on port 8000 |
| `make test` | Run the full test suite |
| `make clean` | Delete `data/` and `logs/` |
| `make docker-up` / `make docker-down` | Manage the container stack |

> The dashboard needs data to be meaningful: run `generate` then `run` first.

---

## 5. CLI reference

```bash
python -m src.orchestration.cli --help

generate  --orders INT --events INT   # synthetic data → data/incoming
run                                   # full pipeline (exit code 1 if gate halts)
watch     --interval INT              # continuous automation loop
serve     --host STR --port INT       # API + dashboard
clean                                 # wipe data/ and logs/
```

---

## 6. API reference

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Liveness probe |
| GET | `/api/v1/metrics/quality` | Quality score, per-dataset counts, gate status |
| GET | `/api/v1/analytics/daily-sales` | Revenue/orders per day |
| GET | `/api/v1/analytics/category-performance` | Revenue and units per category |
| GET | `/api/v1/analytics/web-funnel` | Event counts and unique sessions |
| POST | `/api/v1/ingest/orders` | Land an order batch into the incoming zone |
| POST | `/api/v1/pipeline/run` | Trigger a full pipeline run on demand |
| GET | `/` | Interactive BI dashboard |

Example:

```bash
curl -X POST http://localhost:8000/api/v1/ingest/orders \
  -H "Content-Type: application/json" \
  -d '[{"order_id":"ORD-API-1","customer_id":"CUST-0001","product_id":"PROD-101",
        "quantity":2,"unit_price":10.0,"total_amount":20.0}]'

curl -X POST http://localhost:8000/api/v1/pipeline/run
```

> **Security note:** these write/trigger endpoints are protected only by an optional static
> API key that is disabled by default. This is intentional and tracked as SEC-01/02/04 in the
> handoff document.

---

## 7. Warehouse model

**Star schema**

- `dim_products(product_id, title, category, price)`
- `dim_customers(customer_id, full_name, email, country, segment, created_at)`
- `dim_date(date_key, full_date, year, quarter, month, day, day_name)`
- `fact_orders(order_id, date_key, customer_id, product_id, quantity, unit_price,
  total_amount, payment_method, status, order_timestamp)`
- `fact_web_events(event_id, date_key, session_id, customer_id, event_type, product_id, url,
  device, timestamp)`

**Analytical views**

- `v_kpi_daily_sales` — daily revenue, orders, AOV, active customers
- `v_kpi_category_sales` — revenue/units by product category
- `v_kpi_web_funnel` — clickstream event counts and unique sessions

Inspect directly:

```bash
python -c "import sqlite3; c=sqlite3.connect('data/gold/ecommerce_dw.db'); print(c.execute('SELECT * FROM v_kpi_category_sales').fetchall())"
```

---

## 8. Data quality framework

Every Silver record passes deterministic rules; failures are written to
`data/silver/quarantine/quarantined_<domain>.csv` with a `rejection_reason` column.

| Domain | Rules |
|---|---|
| Products | `product_id` present · `price > 0` |
| Customers | `customer_id` present · RFC-like email regex · normalized name/email |
| Orders | `order_id` present and unique · known `customer_id` and `product_id` (referential integrity) · `total_amount > 0` · parseable ISO timestamp |
| Events | `event_id` present · parseable timestamp |

**Gate policy** (`config/settings.py`):

- Overall quality score = `100 − quarantine_rate` must be **≥ 80**
- Per-dataset quarantine rate must be **≤ 35 %**
- On failure, the run stops **before** the Gold refresh and exits with code `1`

Generation injects ~8 % malformed order records plus ~5 % invalid customer emails, so a
healthy run typically lands around 95–98 % quality. This makes the gate demonstrable without
being flaky.

> Trade-off: orders referencing quarantined customers are themselves quarantined to preserve
> star-schema integrity. A production design might instead keep the sale with an “unknown
> customer” dimension member — discussed as an extension.

---

## 9. Tests & CI

```bash
python -m unittest discover -s tests -v
```

The suite covers the generator, Bronze ingestion, Silver rules and quarantine, the quality
gate, star-schema loading, idempotency, API health, dashboard rendering, order ingestion and
the empty-data gate, the per-dataset quality threshold and concurrent analytics reads
(12 tests, ~1 s). CI (`.github/workflows/dataops-ci.yml`) runs the tests
plus a pipeline smoke run on every push/PR.

---

## 10. Automation

- `watch --interval N` re-runs the full pipeline on a fixed interval.
- The Compose stack runs the API and a separate scheduler container sharing `./data`.
- Runs are idempotent at the warehouse level: Gold is rebuilt from the current Silver
  snapshots, so repeated runs converge to the same state.
- Bronze re-reads every landing file each run (simple, deterministic; not incremental). See
  limitations.

---

## 11. Cybersecurity handoff (summary)

The platform is **functional but intentionally pre-hardening**. Documented findings include:

- Default/disabled authentication and a static shared API key
- Unauthenticated read, ingestion and pipeline-trigger endpoints (no rate limiting)
- Committed development secrets and unused admin/JWT configuration
- Plaintext PII in CSV/SQLite, no retention policy
- Root container, unpinned base image, no TLS, third-party CDN scripts without SRI/CSP
- No SAST/dependency/container scanning in CI

Full evidence, impact, remediation guidance and acceptance criteria:
[**`SECURITY_HANDOFF.md`**](./SECURITY_HANDOFF.md).

**Reading path.** Start with [**`ARCHITECTURE_EXPLAINED.md`**](./docs/ARCHITECTURE_EXPLAINED.md)
for the architecture and data flow, then use [**`HOW_TO_USE.md`**](./docs/HOW_TO_USE.md) to run,
inspect and query every layer. The full vulnerability register is in
[**`SECURITY_HANDOFF.md`**](./SECURITY_HANDOFF.md).

> Do **not** deploy this stack on a public network as-is.

---

## 12. Design decisions & limitations

| Decision | Why | Limitation |
|---|---|---|
| CSV snapshots instead of Parquet | Zero native dependencies; runs anywhere | No columnar pushdown, no schema evolution |
| SQLite warehouse | Simple, portable, inspectable | Single writer; not concurrent at scale |
| In-process watcher instead of Airflow | Keeps the deliverable self-contained | No retries, backfills, or DAG observability |
| Full re-ingestion each run | Deterministic and idempotent | Does not scale to large volumes |
| Embedded HTML dashboard | No Node build step | CDN dependency and no CSP (documented risk) |
| Intentional weak security defaults | Required for the cyber handoff | Must not reach production |

Natural extensions: incremental watermarks, SCD Type 2 customers, Parquet/DuckDB storage,
orchestrator (Airflow/Dagster/Prefect), Prometheus metrics and structured audit logging.

---

## 13. Team

Data Engineering duo project — *Pipeline Engineering & DataOps*.
Cybersecurity cohort: your mission starts in [`SECURITY_HANDOFF.md`](./SECURITY_HANDOFF.md).
