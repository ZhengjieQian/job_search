from datetime import date, datetime

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from src.models.job import JobListing
from src.scrapers.base import BaseScraper

AMAZON_SEARCH_URL = "https://www.amazon.jobs/en/search.json"


class AmazonScraper(BaseScraper):
    name = "amazon"

    def scrape(self) -> list[JobListing]:
        search_cfg = self.config.get("search", {})
        terms = search_cfg.get("terms", ["software development engineer new grad"])
        all_jobs: list[JobListing] = []

        for term in terms:
            offset = 0
            page_size = 100
            while True:
                self.rate_limiter.wait()
                try:
                    jobs_page, total = self._fetch_page(term, offset, page_size)
                    all_jobs.extend(jobs_page)
                    offset += page_size
                    if offset >= total:
                        break
                except Exception as e:
                    self.logger.error("Amazon error for '%s' offset %d: %s", term, offset, e)
                    break

        self.logger.info("Amazon total: %d jobs collected", len(all_jobs))
        return all_jobs

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, max=10))
    def _fetch_page(self, search_term: str, offset: int, page_size: int) -> tuple[list[JobListing], int]:
        params = {
            "radius": "24km",
            "facets[]": ["normalized_country_code", "normalized_state_name", "normalized_city_name",
                         "location", "business_category", "category", "schedule_type_id",
                         "employee_class", "normalized_location", "job_function_id", "is_manager",
                         "is_intern", "experience_level"],
            "offset": offset,
            "result_limit": page_size,
            "sort": "relevant",
            "country": "USA",
            "category[]": "Software Development",
            "base_query": search_term,
            "experience_level[]": "entry-level",
        }

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json",
        }

        resp = requests.get(AMAZON_SEARCH_URL, params=params, headers=headers, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        total = data.get("hits", 0)
        jobs: list[JobListing] = []

        for hit in data.get("jobs", []):
            try:
                posting_date = None
                raw_date = hit.get("posted_date")
                if raw_date:
                    try:
                        posting_date = datetime.strptime(raw_date, "%B %d, %Y").date()
                    except ValueError:
                        pass

                location_str = hit.get("normalized_location", hit.get("location", ""))

                job = JobListing(
                    title=hit.get("title", ""),
                    company="Amazon",
                    location=location_str,
                    is_remote="remote" in location_str.lower() if location_str else False,
                    application_url=f"https://www.amazon.jobs{hit.get('job_path', '')}",
                    posting_date=posting_date,
                    description=hit.get("description", ""),
                    requirements=hit.get("basic_qualifications", ""),
                    source="amazon",
                    source_id=hit.get("id_icims", hit.get("id", "")),
                    experience_level="entry-level",
                )
                jobs.append(job)
            except Exception as e:
                self.logger.debug("Skipping Amazon job: %s", e)

        self.logger.info("Amazon: fetched %d jobs (offset=%d, total=%d)", len(jobs), offset, total)
        return jobs, total
