import csv
import json
import os
from datetime import datetime

import aiosqlite

from logger import get_logger
from models import Job
from utils.salary import parse_salary
from utils.location import get_primary_city

log = get_logger("storage")


class JobStorage:
    """SQLite-based storage for crawled jobs with export capabilities."""

    def __init__(self, db_path: str = "jobs.db"):
        self.db_path = db_path

    async def init_db(self):
        """Create tables if they don't exist."""
        async with aiosqlite.connect(self.db_path) as db:
            # Enable WAL mode for better concurrent access
            await db.execute("PRAGMA journal_mode=WAL")

            await db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    location TEXT,
                    platform TEXT NOT NULL,
                    url TEXT UNIQUE NOT NULL,
                    salary TEXT,
                    description TEXT,
                    requirements TEXT,
                    benefits TEXT,
                    job_type TEXT,
                    experience TEXT,
                    posted_date TEXT,
                    tags TEXT,
                    crawled_at TEXT NOT NULL,
                    first_seen_at TEXT,
                    last_seen_at TEXT,
                    is_active INTEGER DEFAULT 1,
                    salary_min INTEGER,
                    salary_max INTEGER,
                    salary_currency TEXT,
                    city TEXT
                )
            """)
            await db.execute("CREATE INDEX IF NOT EXISTS idx_platform ON jobs(platform)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_crawled_at ON jobs(crawled_at)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_is_active ON jobs(is_active)")

            # Crawl run tracking
            await db.execute("""
                CREATE TABLE IF NOT EXISTS crawl_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    completed_at TEXT,
                    pages_crawled INTEGER DEFAULT 0,
                    jobs_found INTEGER DEFAULT 0,
                    jobs_new INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'running',
                    error_message TEXT
                )
            """)

            # Migration: add new columns to existing databases
            existing_cols = set()
            async with db.execute("PRAGMA table_info(jobs)") as cursor:
                async for row in cursor:
                    existing_cols.add(row[1])

            new_columns = {
                "requirements": "TEXT",
                "benefits": "TEXT",
                "first_seen_at": "TEXT",
                "last_seen_at": "TEXT",
                "is_active": "INTEGER DEFAULT 1",
                "salary_min": "INTEGER",
                "salary_max": "INTEGER",
                "salary_currency": "TEXT",
                "city": "TEXT",
            }
            for col, col_type in new_columns.items():
                if col not in existing_cols:
                    await db.execute(f"ALTER TABLE jobs ADD COLUMN {col} {col_type}")
                    log.info(f"Added column: {col}")

            await db.commit()

    async def save_jobs(self, jobs: list[Job]) -> int:
        """Save jobs to database. Returns count of new jobs inserted."""
        inserted = 0
        now = datetime.now().isoformat()

        async with aiosqlite.connect(self.db_path) as db:
            for job in jobs:
                try:
                    # Normalize salary
                    sal = parse_salary(job.salary or "")
                    city = get_primary_city(job.location or "")

                    cursor = await db.execute(
                        """INSERT INTO jobs
                        (title, company, location, platform, url, salary,
                         description, requirements, benefits, job_type,
                         experience, posted_date, tags, crawled_at,
                         first_seen_at, last_seen_at, is_active,
                         salary_min, salary_max, salary_currency, city)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                        ON CONFLICT(url) DO UPDATE SET
                            last_seen_at = excluded.last_seen_at,
                            is_active = 1,
                            salary = COALESCE(NULLIF(excluded.salary, ''), salary),
                            description = COALESCE(NULLIF(excluded.description, ''), description),
                            requirements = COALESCE(NULLIF(excluded.requirements, ''), requirements),
                            benefits = COALESCE(NULLIF(excluded.benefits, ''), benefits),
                            salary_min = COALESCE(excluded.salary_min, salary_min),
                            salary_max = COALESCE(excluded.salary_max, salary_max),
                            salary_currency = COALESCE(excluded.salary_currency, salary_currency),
                            city = COALESCE(NULLIF(excluded.city, ''), city)
                        """,
                        (
                            job.title, job.company, job.location, job.platform,
                            job.url, job.salary, job.description, job.requirements,
                            job.benefits, job.job_type, job.experience,
                            job.posted_date, json.dumps(job.tags, ensure_ascii=False),
                            job.crawled_at, now, now,
                            sal.min_vnd, sal.max_vnd, sal.currency, city,
                        ),
                    )
                    # rowcount is 1 for INSERT, also 1 for UPDATE with changes
                    # Use lastrowid to distinguish: it's set for INSERT, not UPDATE
                    if cursor.lastrowid and cursor.rowcount > 0:
                        inserted += 1
                except Exception as e:
                    log.warning(f"Error saving job {job.url}: {e}")
            await db.commit()

        return inserted

    async def start_run(self, platform: str) -> int:
        """Record the start of a crawl run. Returns run ID."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "INSERT INTO crawl_runs (platform, started_at) VALUES (?, ?)",
                (platform, datetime.now().isoformat()),
            )
            await db.commit()
            return cursor.lastrowid

    async def end_run(self, run_id: int, pages: int, found: int, new: int,
                      status: str = "completed", error: str = None):
        """Record the end of a crawl run."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """UPDATE crawl_runs SET completed_at = ?, pages_crawled = ?,
                   jobs_found = ?, jobs_new = ?, status = ?, error_message = ?
                   WHERE id = ?""",
                (datetime.now().isoformat(), pages, found, new, status, error, run_id),
            )
            await db.commit()

    async def get_stats(self) -> dict:
        """Get crawl statistics."""
        async with aiosqlite.connect(self.db_path) as db:
            total = await db.execute_fetchall("SELECT COUNT(*) FROM jobs")
            active = await db.execute_fetchall(
                "SELECT COUNT(*) FROM jobs WHERE is_active = 1"
            )
            by_platform = await db.execute_fetchall(
                "SELECT platform, COUNT(*) FROM jobs GROUP BY platform ORDER BY COUNT(*) DESC"
            )
            return {
                "total": total[0][0],
                "active": active[0][0],
                "by_platform": {row[0]: row[1] for row in by_platform},
            }

    async def export_csv(self, output_dir: str = "exports") -> str:
        """Export all jobs to CSV."""
        os.makedirs(output_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(output_dir, f"jobs_{timestamp}.csv")

        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM jobs WHERE is_active = 1 ORDER BY crawled_at DESC"
            )
            columns = [desc[0] for desc in cursor.description]
            rows = await cursor.fetchall()

            if not rows:
                log.warning("No jobs to export.")
                return ""

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(columns)
            writer.writerows(rows)

        log.info(f"Exported {len(rows)} jobs to CSV: {filepath}")
        return filepath

    async def export_json(self, output_dir: str = "exports") -> str:
        """Export all jobs to JSON."""
        os.makedirs(output_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(output_dir, f"jobs_{timestamp}.json")

        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM jobs WHERE is_active = 1 ORDER BY crawled_at DESC"
            )
            columns = [desc[0] for desc in cursor.description]
            rows = await cursor.fetchall()

        jobs = [dict(zip(columns, row)) for row in rows]
        # Parse tags back from JSON string
        for job in jobs:
            if isinstance(job.get("tags"), str):
                try:
                    job["tags"] = json.loads(job["tags"])
                except (json.JSONDecodeError, TypeError):
                    pass

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(jobs, f, ensure_ascii=False, indent=2)

        log.info(f"Exported {len(jobs)} jobs to JSON: {filepath}")
        return filepath
