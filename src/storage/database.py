import logging
import sqlite3
from pathlib import Path

from src.models.job import JobListing

logger = logging.getLogger(__name__)

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS job_listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT NOT NULL,
    is_remote INTEGER DEFAULT 0,
    application_url TEXT,
    posting_date TEXT,
    salary_min REAL,
    salary_max REAL,
    salary_currency TEXT DEFAULT 'USD',
    salary_interval TEXT,
    description TEXT,
    requirements TEXT,
    source TEXT NOT NULL,
    source_id TEXT,
    experience_level TEXT,
    date_scraped TEXT NOT NULL
);
"""


class JobDatabase:
    def __init__(self, db_path: str = "data/jobs.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(CREATE_TABLE_SQL)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def insert_job(self, job: JobListing) -> bool:
        sql = """
        INSERT OR IGNORE INTO job_listings (
            dedup_key, title, company, location, is_remote,
            application_url, posting_date,
            salary_min, salary_max, salary_currency, salary_interval,
            description, requirements,
            source, source_id, experience_level, date_scraped
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        with self._connect() as conn:
            cursor = conn.execute(sql, (
                job.dedup_key,
                job.title,
                job.company,
                job.location,
                int(job.is_remote),
                job.application_url,
                job.posting_date.isoformat() if job.posting_date else None,
                job.salary_min,
                job.salary_max,
                job.salary_currency,
                job.salary_interval,
                job.description,
                job.requirements,
                job.source,
                job.source_id,
                job.experience_level,
                job.date_scraped.isoformat(),
            ))
            inserted = cursor.rowcount > 0
            if inserted:
                logger.debug("Inserted: %s at %s", job.title, job.company)
            return inserted

    def insert_jobs(self, jobs: list[JobListing]) -> int:
        inserted = 0
        for job in jobs:
            if self.insert_job(job):
                inserted += 1
        logger.info("Inserted %d / %d jobs (rest were duplicates)", inserted, len(jobs))
        return inserted

    def get_all_jobs(self) -> list[dict]:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM job_listings ORDER BY date_scraped DESC").fetchall()
            return [dict(row) for row in rows]

    def get_stats(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT source, COUNT(*) as cnt FROM job_listings GROUP BY source"
            ).fetchall()
            return {row[0]: row[1] for row in rows}
