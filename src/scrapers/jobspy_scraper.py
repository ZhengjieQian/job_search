import math
from datetime import date, datetime

import pandas as pd
from jobspy import scrape_jobs

from src.models.job import JobListing
from src.scrapers.base import BaseScraper


class JobSpyScraper(BaseScraper):
    name = "jobspy"

    def scrape(self) -> list[JobListing]:
        search_cfg = self.config.get("search", {})
        source_cfg = self.config.get("sources", {}).get("jobspy", {})
        sites = source_cfg.get("sites", ["indeed", "linkedin", "glassdoor", "google"])
        terms = search_cfg.get("terms", ["software engineer new grad"])
        locations = search_cfg.get("locations", ["United States"])
        results_wanted = search_cfg.get("results_wanted", 100)

        all_jobs: list[JobListing] = []

        for term in terms:
            for location in locations:
                self.rate_limiter.wait()
                self.logger.info("JobSpy: searching '%s' in '%s'", term, location)
                try:
                    df = scrape_jobs(
                        site_name=sites,
                        search_term=term,
                        location=location,
                        results_wanted=results_wanted,
                        country_indeed="USA",
                        is_remote=None,
                    )
                    jobs = self._dataframe_to_jobs(df)
                    self.logger.info("JobSpy: got %d results for '%s' in '%s'", len(jobs), term, location)
                    all_jobs.extend(jobs)
                except Exception as e:
                    self.logger.error("JobSpy error for '%s' in '%s': %s", term, location, e)

        self.logger.info("JobSpy total: %d jobs collected", len(all_jobs))
        return all_jobs

    def _dataframe_to_jobs(self, df: pd.DataFrame) -> list[JobListing]:
        jobs: list[JobListing] = []
        for _, row in df.iterrows():
            try:
                posting_date = None
                raw_date = row.get("date_posted")
                if pd.notna(raw_date):
                    if isinstance(raw_date, (date, datetime)):
                        posting_date = raw_date if isinstance(raw_date, date) else raw_date.date()
                    elif isinstance(raw_date, str):
                        posting_date = date.fromisoformat(raw_date)

                is_remote = False
                raw_remote = row.get("is_remote")
                if pd.notna(raw_remote):
                    is_remote = bool(raw_remote)

                location = str(row.get("location", "")) if pd.notna(row.get("location")) else ""
                title = str(row.get("title", "")) if pd.notna(row.get("title")) else ""
                company = str(row.get("company_name", "")) if pd.notna(row.get("company_name")) else ""

                if not title or not company:
                    continue

                job = JobListing(
                    title=title,
                    company=company,
                    location=location,
                    is_remote=is_remote,
                    application_url=str(row.get("job_url", "")) if pd.notna(row.get("job_url")) else None,
                    posting_date=posting_date,
                    salary_min=float(row["min_amount"]) if pd.notna(row.get("min_amount")) else None,
                    salary_max=float(row["max_amount"]) if pd.notna(row.get("max_amount")) else None,
                    salary_currency=str(row.get("currency", "USD")) if pd.notna(row.get("currency")) else "USD",
                    salary_interval=str(row.get("interval", "")) if pd.notna(row.get("interval")) else None,
                    description=str(row.get("description", "")) if pd.notna(row.get("description")) else None,
                    source=str(row.get("site", "jobspy")) if pd.notna(row.get("site")) else "jobspy",
                    source_id=str(row.get("id", "")) if pd.notna(row.get("id")) else None,
                )
                jobs.append(job)
            except Exception as e:
                self.logger.debug("Skipping row: %s", e)
        return jobs
