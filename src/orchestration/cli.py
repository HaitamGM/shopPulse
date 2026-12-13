"""DataOps Orchestration CLI and pipeline runner."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any, Dict

import typer
from rich.console import Console
from rich.table import Table

from config.settings import settings
from src.data_generator.generator import ECommerceDataGenerator
from src.ingestion.bronze import BronzeIngestionEngine
from src.processing.silver import SilverProcessor
from src.quality.quality import DataQualityEngine
from src.warehouse.gold import GoldWarehouseEngine

app = typer.Typer(
    help="ShopPulse DataOps CLI - E-Commerce pipeline engineering & automation.",
    no_args_is_help=True,
)
console = Console()


# ----------------------------------------------------------------------
# Reusable pipeline entrypoint (used by CLI and API)
# ----------------------------------------------------------------------
def run_pipeline() -> Dict[str, Any]:
    """Execute the full Medallion pipeline: Bronze -> Silver -> Quality -> Gold."""
    start_time = time.time()
    console.print("[bold magenta]Starting ShopPulse DataOps pipeline...[/bold magenta]\n")

    # 1. Bronze
    console.print("[cyan]1/4 Bronze ingestion[/cyan]")
    bronze = BronzeIngestionEngine().ingest_all()
    console.print(
        f"    products={bronze['products']}  customers={bronze['customers']}  "
        f"orders={bronze['orders']}  events={bronze['events']}"
    )

    # 2. Silver
    console.print("\n[cyan]2/4 Silver transformation & quarantine[/cyan]")
    silver = SilverProcessor().process_all()
    console.print(
        f"    valid={silver['valid_records']}  "
        f"quarantined={silver['quarantined_records']}  "
        f"quarantine_rate={silver['quarantine_rate_pct']}%"
    )

    # 3. Quality gate
    console.print("\n[cyan]3/4 Data Quality gate[/cyan]")
    dq = DataQualityEngine()
    report = dq.run_checks()

    table = Table(title="Dataset Quality")
    table.add_column("Dataset", style="bold")
    table.add_column("Valid", justify="right")
    table.add_column("Quarantined", justify="right")
    table.add_column("Quarantine %", justify="right")
    table.add_column("Status")

    for ds, m in report["dataset_metrics"].items():
        style = "green" if m["status"] == "PASS" else "red"
        table.add_row(
            ds.title(),
            str(m["valid"]),
            str(m["quarantined"]),
            f"{m['quarantine_rate_pct']}%",
            f"[{style}]{m['status']}[/{style}]",
        )
    console.print(table)
    console.print(
        f"    Quality score: [bold]{report['overall_quality_score']}[/bold]  "
        f"Gate: [bold]{report['pipeline_gate']}[/bold]"
    )

    if not dq.check_gate(report):
        console.print(
            "\n[bold red]Pipeline halted by quality gate. "
            "No Gold refresh performed.[/bold red]"
        )
        return {
            "status": "halted",
            "bronze": bronze,
            "silver": silver,
            "quality": report,
        }

    # 4. Gold
    console.print("\n[cyan]4/4 Gold warehouse refresh[/cyan]")
    gold = GoldWarehouseEngine().build_all()
    console.print(
        f"    dim_products={gold['dim_products']}  "
        f"dim_customers={gold['dim_customers']}  "
        f"fact_orders={gold['fact_orders']}  "
        f"fact_web_events={gold['fact_web_events']}"
    )

    duration = round(time.time() - start_time, 2)
    console.print(
        f"\n[bold green]Pipeline finished successfully in {duration}s.[/bold green]"
    )
    return {
        "status": "success",
        "duration_seconds": duration,
        "bronze": bronze,
        "silver": silver,
        "quality": report,
        "gold": gold,
    }


# ----------------------------------------------------------------------
# CLI commands
# ----------------------------------------------------------------------
@app.command()
def generate(
    orders: int = typer.Option(500, help="Number of synthetic orders to generate."),
    events: int = typer.Option(1500, help="Number of synthetic web events to generate."),
) -> None:
    """Generate synthetic multi-source e-commerce data into data/incoming."""
    console.print(
        f"[bold blue]Generating {orders} orders and {events} web events...[/bold blue]"
    )
    files = ECommerceDataGenerator().generate_all(order_count=orders, event_count=events)
    for name, path in files.items():
        console.print(f"  - {name:<10} -> {path}")
    console.print("[bold green]Synthetic data generated.[/bold green]")


@app.command()
def run() -> None:
    """Run the full Medallion pipeline once."""
    result = run_pipeline()
    if result["status"] == "halted":
        raise typer.Exit(code=1)


@app.command()
def watch(
    interval: int = typer.Option(
        settings.watch_interval_seconds, help="Seconds between pipeline runs."
    ),
) -> None:
    """Continuously run the pipeline on a fixed interval."""
    console.print(
        f"[bold yellow]Watcher started (every {interval}s). Press Ctrl+C to stop.[/bold yellow]"
    )
    try:
        while True:
            run_pipeline()
            console.print(f"\n[dim]Sleeping {interval}s before next run...[/dim]\n")
            time.sleep(interval)
    except KeyboardInterrupt:
        console.print("\n[bold red]Watcher stopped.[/bold red]")


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", help="Bind address."),
    port: int = typer.Option(8000, help="Bind port."),
) -> None:
    """Start the FastAPI backend and interactive dashboard."""
    import uvicorn

    console.print(
        f"[bold green]ShopPulse dashboard: http://{host}:{port}  (Ctrl+C to stop)[/bold green]"
    )
    uvicorn.run("src.api.app:app", host=host, port=port)


@app.command()
def clean() -> None:
    """Delete all generated data and logs, then recreate empty directories."""
    console.print("[bold red]Cleaning data and logs...[/bold red]")
    for folder in (settings.data_dir, settings.logs_dir):
        path = Path(folder)
        if path.exists():
            shutil.rmtree(path)
    settings.ensure_directories()
    console.print("[bold green]Workspace cleaned.[/bold green]")


if __name__ == "__main__":
    app()
