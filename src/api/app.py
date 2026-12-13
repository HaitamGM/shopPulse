"""ShopPulse DataOps API & Interactive Dashboard."""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from config.settings import settings
from src.quality.quality import DataQualityEngine

logger = logging.getLogger("shoppulse.api")

app = FastAPI(
    title=settings.app_name,
    description="DataOps API exposing warehouse analytics and data quality metrics.",
    version="1.0.0",
)

settings.ensure_directories()


def get_db():
    # FastAPI may run the dependency and the sync endpoint in different
    # threadpool workers; each request owns its connection, so disabling the
    # same-thread check is safe and prevents intermittent "SQLite objects
    # created in a thread..." errors under concurrent dashboard requests.
    conn = sqlite3.connect(str(settings.gold_db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


# ----------------------------------------------------------------------
# Intentional pre-hardening auth hook (see SECURITY_HANDOFF.md)
# ----------------------------------------------------------------------
def verify_api_key(x_api_key: str | None = Header(default=None)) -> str | None:
    """Weak dev-mode API key guard left intentionally for the SecOps handoff."""
    if settings.require_ingest_auth:
        if x_api_key != settings.ingest_api_key:
            raise HTTPException(status_code=403, detail="Invalid API key")
    return x_api_key


# ----------------------------------------------------------------------
# API endpoints
# ----------------------------------------------------------------------
@app.get("/api/v1/health", tags=["ops"])
def health_check() -> Dict[str, Any]:
    return {"status": "healthy", "environment": settings.app_env}


@app.get("/api/v1/metrics/quality", tags=["quality"])
def get_quality_metrics() -> Dict[str, Any]:
    try:
        return DataQualityEngine().run_checks()
    except Exception as exc:  # pragma: no cover - defensive
        return {"error": str(exc), "message": "No data processed yet."}


@app.get("/api/v1/analytics/daily-sales", tags=["analytics"])
def get_daily_sales(db: sqlite3.Connection = Depends(get_db)) -> List[Dict[str, Any]]:
    try:
        rows = db.execute("SELECT * FROM v_kpi_daily_sales").fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        logger.warning("daily-sales query failed: %s", exc)
        return []


@app.get("/api/v1/analytics/category-performance", tags=["analytics"])
def get_category_performance(
    db: sqlite3.Connection = Depends(get_db),
) -> List[Dict[str, Any]]:
    try:
        rows = db.execute("SELECT * FROM v_kpi_category_sales").fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        logger.warning("category-performance query failed: %s", exc)
        return []


@app.get("/api/v1/analytics/web-funnel", tags=["analytics"])
def get_web_funnel(db: sqlite3.Connection = Depends(get_db)) -> List[Dict[str, Any]]:
    try:
        rows = db.execute("SELECT * FROM v_kpi_web_funnel").fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        logger.warning("web-funnel query failed: %s", exc)
        return []


# ----------------------------------------------------------------------
# Ingestion & orchestration endpoints (intentionally under-protected)
# ----------------------------------------------------------------------
class OrderPayload(BaseModel):
    """Minimal order contract accepted by the ingestion endpoint.

    NOTE (SecOps handoff): presence checks only. No length/type hardening,
    no schema versioning, no rate limiting, no authentication by default.
    """

    order_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    quantity: int = 1
    unit_price: float = 0.0
    total_amount: float = 0.0
    payment_method: str = "unknown"
    status: str = "processing"
    order_timestamp: str | None = None


@app.post("/api/v1/ingest/orders", tags=["ingestion"])
def ingest_orders(
    orders: List[OrderPayload],
    _api_key: str | None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """Land external orders into the incoming zone for the next pipeline run."""
    if not orders:
        raise HTTPException(status_code=400, detail="Empty order batch")

    stamp = datetime.now(timezone.utc)
    target = Path(settings.incoming_dir) / f"orders_api_{stamp.strftime('%Y%m%d_%H%M%S_%f')}.csv"

    rows = []
    for order in orders:
        record = order.model_dump()
        record["order_timestamp"] = record["order_timestamp"] or stamp.isoformat()
        rows.append(record)

    pd.DataFrame(rows).to_csv(target, index=False)
    return {
        "status": "accepted",
        "records": len(rows),
        "landing_file": target.name,
        "next_step": "Trigger POST /api/v1/pipeline/run or wait for the watcher.",
    }


@app.post("/api/v1/pipeline/run", tags=["orchestration"])
def trigger_pipeline(_api_key: str | None = Depends(verify_api_key)) -> Dict[str, Any]:
    """Run Bronze -> Silver -> Quality -> Gold on demand."""
    from src.orchestration.cli import run_pipeline

    return run_pipeline()


# ----------------------------------------------------------------------
# Interactive dashboard
# ----------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard() -> str:
    return DASHBOARD_HTML


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ShopPulse DataOps Dashboard</title>
<script src="https://cdn.tailwindcss.com"></script>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
  .card { background:#1f2937; border:1px solid #374151; border-radius:.75rem; padding:1.5rem; }
</style>
</head>
<body class="bg-gray-900 text-gray-100 font-sans">
<nav class="bg-gray-800 border-b border-gray-700 p-4">
  <div class="container mx-auto flex justify-between items-center">
    <h1 class="text-xl font-bold text-blue-400">ShopPulse DataOps Platform</h1>
    <div class="text-sm text-gray-400">Environment: <span class="text-green-400">Development</span></div>
  </div>
</nav>

<main class="container mx-auto p-6 space-y-6">
  <div class="grid grid-cols-1 md:grid-cols-4 gap-4">
    <div class="card"><div class="text-gray-400 text-sm">Quality Score</div>
      <div id="quality-score" class="text-3xl font-bold text-green-500">--</div></div>
    <div class="card"><div class="text-gray-400 text-sm">Total Revenue</div>
      <div id="total-revenue" class="text-3xl font-bold text-blue-500">--</div></div>
    <div class="card"><div class="text-gray-400 text-sm">Total Orders</div>
      <div id="total-orders" class="text-3xl font-bold text-purple-500">--</div></div>
    <div class="card"><div class="text-gray-400 text-sm">Quarantine Rate</div>
      <div id="quarantine-rate" class="text-3xl font-bold text-yellow-500">--</div></div>
  </div>

  <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
    <div class="card"><h2 class="text-lg font-semibold mb-4">Daily Revenue Trends</h2>
      <canvas id="salesChart"></canvas></div>
    <div class="card"><h2 class="text-lg font-semibold mb-4">Category Performance</h2>
      <canvas id="categoryChart"></canvas></div>
  </div>

  <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
    <div class="card"><h2 class="text-lg font-semibold mb-4">Web Behavior Funnel</h2>
      <canvas id="funnelChart"></canvas></div>
    <div class="card"><h2 class="text-lg font-semibold mb-4">Data Quality Audit</h2>
      <div id="quality-details" class="space-y-2"></div></div>
  </div>
</main>

<script>
async function fetchData() {
  try {
    const [quality, sales, categories, funnel] = await Promise.all([
      fetch('/api/v1/metrics/quality').then(r => r.json()),
      fetch('/api/v1/analytics/daily-sales').then(r => r.json()),
      fetch('/api/v1/analytics/category-performance').then(r => r.json()),
      fetch('/api/v1/analytics/web-funnel').then(r => r.json())
    ]);

    document.getElementById('quality-score').innerText = quality.overall_quality_score + '%';
    document.getElementById('quarantine-rate').innerText = quality.overall_quarantine_rate + '%';

    const totalRev = sales.reduce((s, d) => s + Number(d.total_revenue), 0);
    const totalOrd = sales.reduce((s, d) => s + Number(d.total_orders), 0);
    document.getElementById('total-revenue').innerText = '$' + totalRev.toLocaleString();
    document.getElementById('total-orders').innerText = totalOrd.toLocaleString();

    document.getElementById('quality-details').innerHTML =
      Object.entries(quality.dataset_metrics).map(([name, m]) => `
        <div class="flex justify-between border-b border-gray-700 pb-1">
          <span class="capitalize text-gray-400">${name}</span>
          <span>
            <span class="text-green-400">${m.valid} valid</span> /
            <span class="text-red-400">${m.quarantined} quarantined</span>
          </span>
        </div>`).join('');

    new Chart(document.getElementById('salesChart'), {
      type: 'line',
      data: { labels: sales.map(d => d.full_date),
              datasets: [{ label:'Revenue', data: sales.map(d => d.total_revenue),
                           borderColor:'#3b82f6', backgroundColor:'rgba(59,130,246,.15)', fill:true, tension:.3 }] },
      options: { plugins:{legend:{labels:{color:'#e5e7eb'}}},
                 scales:{ x:{ticks:{color:'#9ca3af'}}, y:{beginAtZero:true,ticks:{color:'#9ca3af'}} } }
    });

    new Chart(document.getElementById('categoryChart'), {
      type: 'doughnut',
      data: { labels: categories.map(d => d.category),
              datasets: [{ data: categories.map(d => d.total_revenue),
                           backgroundColor:['#3b82f6','#8b5cf6','#ec4899','#f59e0b'] }] },
      options: { plugins:{legend:{labels:{color:'#e5e7eb'}}} }
    });

    new Chart(document.getElementById('funnelChart'), {
      type: 'bar',
      data: { labels: funnel.map(d => d.event_type),
              datasets: [{ label:'Events', data: funnel.map(d => d.event_count),
                           backgroundColor:'#10b981' }] },
      options: { plugins:{legend:{labels:{color:'#e5e7eb'}}},
                 scales:{ x:{ticks:{color:'#9ca3af'}}, y:{beginAtZero:true,ticks:{color:'#9ca3af'}} } }
    });
  } catch (err) {
    console.error('Dashboard error:', err);
  }
}
fetchData();
</script>
</body>
</html>
"""
