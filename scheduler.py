"""Simple scheduler for periodic job crawling.

Uses asyncio for lightweight scheduling without external dependencies.
For production use, consider APScheduler or system cron.
"""

import asyncio
import signal
from datetime import datetime

from rich.console import Console

from config import CrawlConfig
from crawlers import CRAWLERS
from logger import get_logger, setup_logger
from storage import JobStorage

log = get_logger("scheduler")
console = Console()


async def scheduled_crawl(
    platforms: list[str],
    config: CrawlConfig,
    interval_seconds: int,
    max_pages_per_run: int = 5,
):
    """Run crawlers on a schedule.

    Args:
        platforms: List of platform names to crawl.
        config: Crawl configuration.
        interval_seconds: Seconds between crawl runs.
        max_pages_per_run: Override max_pages for scheduled runs (usually fewer).
    """
    storage = JobStorage(config.db_path)
    await storage.init_db()

    # Override max_pages for scheduled runs (only recent listings)
    config.max_pages = max_pages_per_run

    run_count = 0
    running = True

    def handle_stop(signum, frame):
        nonlocal running
        log.info("Received stop signal, finishing current run...")
        running = False

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    console.print(f"\n[bold]Scheduler started[/bold]")
    console.print(f"Platforms: {', '.join(platforms)}")
    console.print(f"Interval: {interval_seconds}s ({interval_seconds/3600:.1f}h)")
    console.print(f"Pages per run: {max_pages_per_run}")
    console.print(f"Press Ctrl+C to stop\n")

    while running:
        run_count += 1
        log.info(f"Starting scheduled run #{run_count} at {datetime.now().isoformat()}")

        total_found = 0
        total_new = 0

        for platform_name in platforms:
            if not running:
                break

            crawler_cls = CRAWLERS.get(platform_name)
            if not crawler_cls:
                log.warning(f"Unknown platform: {platform_name}")
                continue

            run_id = await storage.start_run(platform_name)
            try:
                crawler = crawler_cls(config)
                jobs = await crawler.run()
                found = len(jobs)
                new = await storage.save_jobs(jobs) if jobs else 0
                await storage.end_run(run_id, config.max_pages, found, new)

                total_found += found
                total_new += new
                log.info(f"  {platform_name}: {found} found, {new} new")

            except Exception as e:
                log.error(f"  {platform_name} failed: {e}")
                await storage.end_run(run_id, 0, 0, 0, "failed", str(e))

        stats = await storage.get_stats()
        log.info(
            f"Run #{run_count} complete: {total_found} found, {total_new} new. "
            f"DB total: {stats['total']}"
        )

        if not running:
            break

        log.info(f"Next run in {interval_seconds}s...")
        try:
            await asyncio.sleep(interval_seconds)
        except asyncio.CancelledError:
            break

    log.info("Scheduler stopped.")


def parse_interval(interval_str: str) -> int:
    """Parse interval string like '6h', '30m', '1d' into seconds."""
    interval_str = interval_str.strip().lower()

    if interval_str.endswith("d"):
        return int(float(interval_str[:-1]) * 86400)
    elif interval_str.endswith("h"):
        return int(float(interval_str[:-1]) * 3600)
    elif interval_str.endswith("m"):
        return int(float(interval_str[:-1]) * 60)
    elif interval_str.endswith("s"):
        return int(float(interval_str[:-1]))
    else:
        return int(interval_str)
