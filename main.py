#!/usr/bin/env python3
"""Vietnam Job Crawler - Crawl job listings from multiple Vietnamese job platforms."""

import asyncio
import sys

import click
from rich.console import Console
from rich.table import Table

from config import CrawlConfig
from crawlers import CRAWLERS, ALL_CRAWLERS
from logger import setup_logger, get_logger
from storage import JobStorage

console = Console()


async def run_crawler(platform_name: str, crawler_cls, config: CrawlConfig,
                      storage: JobStorage) -> tuple[str, int, int]:
    """Run a single crawler and save results. Returns (platform, found, new)."""
    log = get_logger(f"runner.{platform_name}")
    run_id = await storage.start_run(platform_name)

    try:
        log.info(f"Starting {platform_name} crawler")
        crawler = crawler_cls(config)
        jobs = await crawler.run()
        found = len(jobs)

        new = 0
        if jobs:
            new = await storage.save_jobs(jobs)

        await storage.end_run(run_id, config.max_pages, found, new)
        console.print(f"[bold green]✓ {platform_name}: {found} jobs found, {new} new[/bold green]")
        return platform_name, found, new

    except Exception as e:
        log.error(f"{platform_name} failed: {e}", exc_info=True)
        await storage.end_run(run_id, 0, 0, 0, status="failed", error=str(e))
        console.print(f"[bold red]✗ {platform_name} failed: {e}[/bold red]")
        return platform_name, 0, 0


@click.group(invoke_without_command=True)
@click.pass_context
@click.option("--platforms", "-p", default="", help="Comma-separated platforms (default: all)")
@click.option("--keyword", "-k", default="", help="Search keyword")
@click.option("--max-pages", "-m", default=10, help="Max pages per platform (default: 10)")
@click.option("--headless/--no-headless", default=True, help="Run browser headless")
@click.option("--export", "-e", type=click.Choice(["csv", "json", "both"]), default="both")
@click.option("--db", default="jobs.db", help="SQLite database path")
@click.option("--list-platforms", "-l", is_flag=True, help="List available platforms")
@click.option("--stats", "-s", is_flag=True, help="Show crawl statistics")
@click.option("--delay-min", default=1.0, help="Min delay between requests (seconds)")
@click.option("--delay-max", default=3.0, help="Max delay between requests (seconds)")
@click.option("--sequential", is_flag=True, help="Run crawlers sequentially (default: parallel)")
@click.option("--max-concurrent", default=3, help="Max concurrent crawlers (default: 3)")
@click.option("--with-details", is_flag=True, help="Crawl job detail pages for descriptions")
@click.option("--max-details", default=100, help="Max detail pages per platform")
@click.option("--verbose", "-v", is_flag=True, help="Verbose logging")
@click.option("--debug", is_flag=True, help="Debug logging (very verbose)")
@click.option("--proxy", multiple=True, help="Proxy URLs (can specify multiple)")
@click.option("--proxy-file", default=None, help="File with proxy URLs (one per line)")
def main(ctx,
    platforms, keyword, max_pages, headless, export, db,
    list_platforms, stats, delay_min, delay_max, sequential,
    max_concurrent, with_details, max_details, verbose, debug,
    proxy, proxy_file,
):
    """Crawl job listings from Vietnamese job platforms."""
    ctx.ensure_object(dict)
    setup_logger(verbose=verbose, debug=debug)

    # If a subcommand is invoked, skip the default crawl behavior
    if ctx.invoked_subcommand is not None:
        ctx.obj.update(dict(
            platforms=platforms, keyword=keyword, max_pages=max_pages,
            headless=headless, db=db, delay_min=delay_min, delay_max=delay_max,
            verbose=verbose, debug=debug, proxy=proxy, proxy_file=proxy_file,
        ))
        return

    if list_platforms:
        table = Table(title="Available Platforms")
        table.add_column("Name", style="cyan")
        table.add_column("Class", style="green")
        table.add_column("Type", style="yellow")
        for name, cls in ALL_CRAWLERS.items():
            from crawlers.base import APICrawler
            from crawlers import EXPERIMENTAL_CRAWLERS
            crawler_type = "API" if issubclass(cls, APICrawler) else "Browser"
            label = f"{name} *" if name in EXPERIMENTAL_CRAWLERS else name
            table.add_row(label, cls.__name__, crawler_type)
        console.print(table)
        return

    if stats:
        asyncio.run(show_stats(db))
        return

    # Load proxies
    proxy_list = list(proxy)
    if proxy_file:
        try:
            with open(proxy_file) as f:
                proxy_list.extend(line.strip() for line in f if line.strip())
        except FileNotFoundError:
            console.print(f"[red]Proxy file not found: {proxy_file}[/red]")
            sys.exit(1)

    config = CrawlConfig(
        headless=headless,
        min_delay=delay_min,
        max_delay=delay_max,
        max_pages=max_pages,
        db_path=db,
        keyword=keyword,
        with_details=with_details,
        max_details=max_details,
        verbose=verbose,
        debug=debug,
        proxy_list=proxy_list,
    )

    # Determine which platforms to crawl
    if platforms:
        selected = [p.strip().lower() for p in platforms.split(",")]
        invalid = [p for p in selected if p not in ALL_CRAWLERS]
        if invalid:
            console.print(f"[red]Unknown platforms: {', '.join(invalid)}[/red]")
            console.print(f"Available: {', '.join(ALL_CRAWLERS.keys())}")
            sys.exit(1)
    else:
        selected = list(CRAWLERS.keys())

    console.print(f"\n[bold]Vietnam Job Crawler[/bold]")
    console.print(f"Platforms: {', '.join(selected)}")
    console.print(f"Max pages: {max_pages}")
    console.print(f"Mode: {'sequential' if sequential else f'parallel (max {max_concurrent})'}")
    if keyword:
        console.print(f"Keyword: {keyword}")
    if proxy_list:
        console.print(f"Proxies: {len(proxy_list)} loaded")
    console.print()

    asyncio.run(crawl_all(selected, config, export, sequential, max_concurrent))


async def crawl_all(platforms: list[str], config: CrawlConfig,
                    export_format: str, sequential: bool, max_concurrent: int):
    """Run all selected crawlers and save results."""
    storage = JobStorage(config.db_path)
    await storage.init_db()

    if sequential:
        # Run one at a time
        results = []
        for platform_name in platforms:
            crawler_cls = ALL_CRAWLERS[platform_name]
            result = await run_crawler(platform_name, crawler_cls, config, storage)
            results.append(result)
    else:
        # Run in parallel with semaphore
        sem = asyncio.Semaphore(max_concurrent)

        async def run_with_sem(name, cls):
            async with sem:
                return await run_crawler(name, cls, config, storage)

        tasks = [
            run_with_sem(name, ALL_CRAWLERS[name])
            for name in platforms
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Handle any exceptions from gather
        clean_results = []
        for r in results:
            if isinstance(r, Exception):
                console.print(f"[bold red]Crawler error: {r}[/bold red]")
                clean_results.append(("unknown", 0, 0))
            else:
                clean_results.append(r)
        results = clean_results

    # Summary
    total_found = sum(r[1] for r in results)
    total_new = sum(r[2] for r in results)

    console.print(f"\n[bold]{'─' * 50}[/bold]")
    console.print(f"[bold green]Total: {total_found} jobs found, {total_new} new[/bold green]")

    # Show database stats
    db_stats = await storage.get_stats()
    console.print(f"Database: {db_stats['total']} total, {db_stats['active']} active")

    table = Table(title="Jobs by Platform")
    table.add_column("Platform", style="cyan")
    table.add_column("Count", style="green", justify="right")
    for platform, count in db_stats["by_platform"].items():
        table.add_row(platform, str(count))
    console.print(table)

    # Export
    if export_format in ("csv", "both"):
        path = await storage.export_csv(config.export_dir)
        if path:
            console.print(f"[green]Exported CSV: {path}[/green]")

    if export_format in ("json", "both"):
        path = await storage.export_json(config.export_dir)
        if path:
            console.print(f"[green]Exported JSON: {path}[/green]")


async def show_stats(db_path: str):
    """Show statistics from the database."""
    storage = JobStorage(db_path)
    try:
        stats = await storage.get_stats()
    except Exception:
        console.print("[red]No database found. Run a crawl first.[/red]")
        return

    console.print(f"\n[bold]Database: {db_path}[/bold]")
    console.print(f"Total jobs: {stats['total']}")
    console.print(f"Active jobs: {stats['active']}")

    if stats["by_platform"]:
        table = Table(title="Jobs by Platform")
        table.add_column("Platform", style="cyan")
        table.add_column("Count", style="green", justify="right")
        for platform, count in stats["by_platform"].items():
            table.add_row(platform, str(count))
        console.print(table)


@main.command()
@click.pass_context
@click.option("--interval", "-i", default="6h", help="Crawl interval (e.g., 6h, 30m, 1d)")
@click.option("--pages", default=5, help="Max pages per scheduled run (default: 5)")
@click.option("--platforms", "-p", default="", help="Comma-separated platforms")
def schedule(ctx, interval, pages, platforms):
    """Run crawlers on a periodic schedule."""
    from scheduler import scheduled_crawl, parse_interval

    parent = ctx.obj or {}
    interval_seconds = parse_interval(interval)

    # Build config from parent context
    proxy_list = list(parent.get("proxy", []))
    proxy_file = parent.get("proxy_file")
    if proxy_file:
        try:
            with open(proxy_file) as f:
                proxy_list.extend(line.strip() for line in f if line.strip())
        except FileNotFoundError:
            pass

    config = CrawlConfig(
        headless=parent.get("headless", True),
        min_delay=parent.get("delay_min", 1.0),
        max_delay=parent.get("delay_max", 3.0),
        max_pages=pages,
        db_path=parent.get("db", "jobs.db"),
        keyword=parent.get("keyword", ""),
        verbose=parent.get("verbose", False),
        debug=parent.get("debug", False),
        proxy_list=proxy_list,
    )

    # Determine platforms
    if platforms:
        selected = [p.strip().lower() for p in platforms.split(",")]
    elif parent.get("platforms"):
        selected = [p.strip().lower() for p in parent["platforms"].split(",")]
    else:
        selected = list(CRAWLERS.keys())

    asyncio.run(scheduled_crawl(selected, config, interval_seconds, pages))


if __name__ == "__main__":
    main()
