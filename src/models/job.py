from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, computed_field

from src.utils.dedup import compute_dedup_key


class JobListing(BaseModel):
    title: str
    company: str
    location: str
    is_remote: bool = False
    application_url: Optional[str] = None
    posting_date: Optional[date] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_currency: str = "USD"
    salary_interval: Optional[str] = None  # "yearly", "monthly", "hourly"
    description: Optional[str] = None
    requirements: Optional[str] = None
    source: str  # "indeed", "linkedin", "amazon", etc.
    source_id: Optional[str] = None
    experience_level: Optional[str] = None
    date_scraped: datetime = Field(default_factory=datetime.utcnow)

    @computed_field
    @property
    def dedup_key(self) -> str:
        return compute_dedup_key(self.title, self.company, self.location)
