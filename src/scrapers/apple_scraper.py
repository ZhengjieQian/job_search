from datetime import datetime

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from src.models.job import JobListing
from src.scrapers.base import BaseScraper

APPLE_API_URL = "https://jobs.apple.com/api/role/search"


class AppleScraper(BaseScraper):
    name = "apple"

    def scrape(self) -> list[JobListing]:
        search_cfg = self.config.get("search", {})
        terms = search_cfg.get("terms", ["software engineer new grad"])
        all_jobs: list[JobListing] = []

        for term in terms:
            page = 0
            while True:
                self.rate_limiter.wait()
                try:
                    jobs_page, has_more = self._fetch_page(term, page)
                    all_jobs.extend(jobs_page)
                    if not has_more:
                        break
                    page += 1
                except Exception as e:
                    self.logger.error("Apple error for '%s' page %d: %s", term, page, e)
                    break

        self.logger.info("Apple total: %d jobs collected", len(all_jobs))
        return all_jobs

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, max=10))
    def _fetch_page(self, search_term: str, page: int) -> tuple[list[JobListing], bool]:
        params = {
            "searchRequestJson": f'{{"query":"{search_term}","filters":{{"range":{{"standardWeeklyHours":{{"start":null,"end":null}}}},"fieldValue":{{"location":{{"country":"united-states"}}}}}},"page":{page},"locale":"en-us","sort":"relevance"}}',
        }

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json",
            "Host": "jobs.apple.com",
            "Referer": "https://jobs.apple.com/en-us/search",
        }

        resp = requests.get(APPLE_API_URL, params=params, headers=headers, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        search_results = data.get("searchResults", [])
        total_records = data.get("totalRecords", 0)

        jobs: list[JobListing] = []
        for item in search_results:
            try:
                posting_date = None
                raw_date = item.get("postingDate")
                if raw_date:
                    try:
                        posting_date = datetime.strptime(raw_date, "%b %d, %Y").date()
                    except (ValueError, AttributeError):
                        try:
                            posting_date = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date()
                        except (ValueError, AttributeError):
                            pass

                locations = item.get("locations", [])
                location_str = ", ".join(
                    loc.get("name", "") for loc in locations
                ) if locations else item.get("transformedPostingLocation", "")

                position_id = item.get("positionId", item.get("id", ""))

                job = JobListing(
                    title=item.get("postingTitle", ""),
                    company="Apple",
                    location=location_str,
                    is_remote="remote" in location_str.lower() if location_str else False,
                    application_url=f"https://jobs.apple.com/en-us/details/{position_id}",
                    posting_date=posting_date,
                    description=item.get("jobSummary", ""),
                    source="apple",
                    source_id=str(position_id),
                )
                jobs.append(job)
            except Exception as e:
                self.logger.debug("Skipping Apple job: %s", e)

        has_more = (page + 1) * 20 < total_records
        self.logger.info("Apple: fetched %d jobs (page=%d, total=%d)", len(jobs), page, total_records)
        return jobs, has_more
