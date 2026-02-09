from datetime import date, datetime

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from src.models.job import JobListing
from src.scrapers.base import BaseScraper

MICROSOFT_API_URL = "https://gcsservices.careers.microsoft.com/search/api/v1/search"


class MicrosoftScraper(BaseScraper):
    name = "microsoft"

    def scrape(self) -> list[JobListing]:
        search_cfg = self.config.get("search", {})
        terms = search_cfg.get("terms", ["software engineer new grad"])
        all_jobs: list[JobListing] = []

        for term in terms:
            page = 1
            while True:
                self.rate_limiter.wait()
                try:
                    jobs_page, has_more = self._fetch_page(term, page)
                    all_jobs.extend(jobs_page)
                    if not has_more:
                        break
                    page += 1
                except Exception as e:
                    self.logger.error("Microsoft error for '%s' page %d: %s", term, page, e)
                    break

        self.logger.info("Microsoft total: %d jobs collected", len(all_jobs))
        return all_jobs

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, max=10))
    def _fetch_page(self, search_term: str, page: int) -> tuple[list[JobListing], bool]:
        params = {
            "q": search_term,
            "pg": page,
            "pgSz": 20,
            "o": "Relevance",
            "flt": "true",
            "exp": "Students and graduates",
            "country": "United States",
        }

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json",
        }

        resp = requests.get(MICROSOFT_API_URL, params=params, headers=headers, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        operation_result = data.get("operationResult", {})
        result = operation_result.get("result", {})
        search_result = result.get("searchResult", result)

        # Try different response structures
        job_list = (
            search_result.get("jobs", [])
            or result.get("jobs", [])
            or data.get("jobs", [])
        )
        total_jobs = (
            search_result.get("totalJobs", 0)
            or result.get("totalJobs", 0)
            or data.get("totalJobs", 0)
        )

        jobs: list[JobListing] = []

        for item in job_list:
            try:
                posting_date = None
                raw_date = item.get("postingDate", item.get("postedDate"))
                if raw_date:
                    try:
                        posting_date = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date()
                    except (ValueError, AttributeError):
                        pass

                properties = item.get("properties", item)
                title = properties.get("title", item.get("title", ""))
                location_str = properties.get("primaryLocation", item.get("location", ""))
                job_id = properties.get("jobId", item.get("jobId", item.get("id", "")))
                description = properties.get("description", item.get("description", ""))

                job = JobListing(
                    title=title,
                    company="Microsoft",
                    location=location_str,
                    is_remote="remote" in location_str.lower() if location_str else False,
                    application_url=f"https://careers.microsoft.com/us/en/job/{job_id}",
                    posting_date=posting_date,
                    description=description,
                    source="microsoft",
                    source_id=str(job_id),
                    experience_level="Students and graduates",
                )
                jobs.append(job)
            except Exception as e:
                self.logger.debug("Skipping Microsoft job: %s", e)

        has_more = page * 20 < total_jobs
        self.logger.info("Microsoft: fetched %d jobs (page=%d, total=%d)", len(jobs), page, total_jobs)
        return jobs, has_more
