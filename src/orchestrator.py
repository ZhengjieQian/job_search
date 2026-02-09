import logging
from typing import Any

from src.models.job import JobListing
from src.scrapers.amazon_scraper import AmazonScraper
from src.scrapers.apple_scraper import AppleScraper
from src.scrapers.base import BaseScraper
from src.scrapers.google_careers import GoogleCareersScraper
from src.scrapers.greenhouse_scraper import GreenhouseScraper
from src.scrapers.jobspy_scraper import JobSpyScraper
from src.scrapers.lever_scraper import LeverScraper
from src.scrapers.meta_scraper import MetaScraper
from src.scrapers.microsoft_scraper import MicrosoftScraper
from src.scrapers.wellfound_scraper import WellfoundScraper
from src.scrapers.yc_scraper import YCScraper
from src.storage.database import JobDatabase
from src.storage.exporter import Exporter
from src.utils.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

SCRAPER_REGISTRY: dict[str, type[BaseScraper]] = {
    "jobspy": JobSpyScraper,
    "amazon": AmazonScraper,
    "microsoft": MicrosoftScraper,
    "apple": AppleScraper,
    "google_careers": GoogleCareersScraper,
    "meta": MetaScraper,
    "lever": LeverScraper,
    "greenhouse": GreenhouseScraper,
    "yc": YCScraper,
    "wellfound": WellfoundScraper,
}


class Orchestrator:
    def __init__(self, config: dict[str, Any]):
        self.config = config
        delay = config.get("rate_limiting", {}).get("default_delay_seconds", 2.0)
        self.rate_limiter = RateLimiter(delay_seconds=delay)

        storage_cfg = config.get("storage", {})
        self.db = JobDatabase(storage_cfg.get("database_path", "data/jobs.db"))
        self.exporter = Exporter(self.db, storage_cfg.get("export_path", "data/exports/"))

    def run(self, sources: list[str] | None = None) -> None:
        sources_cfg = self.config.get("sources", {})
        enabled_sources = sources or [
            name for name, cfg in sources_cfg.items()
            if cfg.get("enabled", False)
        ]

        logger.info("Enabled sources: %s", enabled_sources)

        all_jobs: list[JobListing] = []

        for source_name in enabled_sources:
            scraper_cls = SCRAPER_REGISTRY.get(source_name)
            if not scraper_cls:
                logger.warning("Unknown source: %s", source_name)
                continue

            logger.info("--- Running %s scraper ---", source_name)
            scraper = scraper_cls(config=self.config, rate_limiter=self.rate_limiter)
            try:
                jobs = scraper.scrape()
                all_jobs.extend(jobs)
                logger.info("%s: collected %d jobs", source_name, len(jobs))
            except Exception as e:
                logger.error("%s scraper failed: %s", source_name, e)

        # Store all collected jobs (dedup via INSERT OR IGNORE on dedup_key)
        if all_jobs:
            inserted = self.db.insert_jobs(all_jobs)
            logger.info("Total collected: %d, Newly inserted: %d", len(all_jobs), inserted)
        else:
            logger.warning("No jobs collected from any source")

        # Export
        try:
            self.exporter.to_csv()
            logger.info("CSV export complete")
        except Exception as e:
            logger.error("CSV export failed: %s", e)

        # Print stats
        stats = self.db.get_stats()
        logger.info("Database stats by source:")
        for source, count in sorted(stats.items()):
            logger.info("  %s: %d", source, count)
        logger.info("  TOTAL: %d", sum(stats.values()))
