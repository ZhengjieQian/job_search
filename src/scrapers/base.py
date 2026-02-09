import logging
from abc import ABC, abstractmethod

from src.models.job import JobListing
from src.utils.rate_limiter import RateLimiter

ENTRY_LEVEL_KEYWORDS = [
    "new grad", "entry level", "junior", "associate",
    "early career", "0-2 years", "sde i", "sde 1",
    "l3", "l4", "e3", "e4", "university", "graduate",
    "intern to full", "entry-level", "new graduate",
]


class BaseScraper(ABC):
    name: str = "base"

    def __init__(self, config: dict, rate_limiter: RateLimiter | None = None):
        self.config = config
        self.rate_limiter = rate_limiter or RateLimiter()
        self.logger = logging.getLogger(f"scraper.{self.name}")

    @abstractmethod
    def scrape(self) -> list[JobListing]:
        ...

    def is_entry_level(self, text: str) -> bool:
        text_lower = text.lower()
        return any(kw in text_lower for kw in ENTRY_LEVEL_KEYWORDS)
