from datetime import datetime

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from src.models.job import JobListing
from src.scrapers.base import BaseScraper

GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards"

# Well-known tech companies on Greenhouse (add more as needed)
DEFAULT_COMPANIES = [
    "airbnb", "coinbase", "doordash", "gitlab", "instacart",
    "lyft", "pinterest", "reddit", "snap", "spotify",
    "square", "twilio", "uber", "wayfair", "wish",
    "palantir", "duolingo", "robinhood", "sofi", "affirm",
    "opendoor", "pagerduty", "okta", "elastic", "datadog",
    "confluent", "mongodb", "coupang", "toast", "marqeta",
    "rivian", "lucidmotors", "cruise", "aurora", "nuro",
    "ziprecruiter", "zapier", "canva", "wiz", "celonis",
    "deel", "miro", "contentful", "grafana", "clickup",
    "tailscale", "fly", "planetscale", "neon", "turso",
]


class GreenhouseScraper(BaseScraper):
    name = "greenhouse"

    def scrape(self) -> list[JobListing]:
        source_cfg = self.config.get("sources", {}).get("greenhouse", {})
        companies = source_cfg.get("companies", DEFAULT_COMPANIES)
        all_jobs: list[JobListing] = []

        for token in companies:
            self.rate_limiter.wait()
            try:
                jobs = self._fetch_company(token)
                all_jobs.extend(jobs)
            except Exception as e:
                self.logger.debug("Greenhouse error for '%s': %s", token, e)

        self.logger.info("Greenhouse total: %d entry-level SWE jobs from %d companies", len(all_jobs), len(companies))
        return all_jobs

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, max=5))
    def _fetch_company(self, board_token: str) -> list[JobListing]:
        url = f"{GREENHOUSE_API}/{board_token}/jobs"
        params = {"content": "true"}

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
        }

        resp = requests.get(url, params=params, headers=headers, timeout=15)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        data = resp.json()

        job_list = data.get("jobs", [])
        jobs: list[JobListing] = []

        for item in job_list:
            try:
                title = item.get("title", "")
                location_obj = item.get("location", {})
                location = location_obj.get("name", "") if isinstance(location_obj, dict) else str(location_obj)
                departments = item.get("departments", [])
                dept_names = " ".join(d.get("name", "") for d in departments)

                # Filter: only software/engineering roles
                combined = f"{title} {dept_names}".lower()
                if not self._is_swe_role(combined):
                    continue

                # Filter: reject obviously senior roles
                if not self._is_acceptable_level(title):
                    continue

                posting_date = None
                raw_date = item.get("updated_at") or item.get("first_published")
                if raw_date:
                    try:
                        posting_date = datetime.fromisoformat(raw_date).date()
                    except (ValueError, AttributeError):
                        pass

                company_name = item.get("company_name", board_token.replace("-", " ").title())
                abs_url = item.get("absolute_url", "")

                # Parse description for requirements (strip HTML)
                content = item.get("content", "")

                job = JobListing(
                    title=title,
                    company=company_name,
                    location=location,
                    is_remote="remote" in location.lower(),
                    application_url=abs_url,
                    posting_date=posting_date,
                    description=content,
                    source="greenhouse",
                    source_id=str(item.get("id", "")),
                )
                jobs.append(job)
            except Exception as e:
                self.logger.debug("Skipping Greenhouse posting: %s", e)

        if jobs:
            self.logger.info("Greenhouse [%s]: %d matching jobs", board_token, len(jobs))
        return jobs

    def _is_swe_role(self, text: str) -> bool:
        swe_keywords = [
            "software", "engineer", "developer", "sde", "frontend", "backend",
            "full stack", "fullstack", "full-stack", "platform", "infrastructure",
            "devops", "sre", "systems", "web developer", "mobile engineer",
            "ios engineer", "android engineer", "ml engineer", "data engineer",
        ]
        return any(kw in text for kw in swe_keywords)

    def _is_acceptable_level(self, title: str) -> bool:
        title_lower = title.lower()
        senior_keywords = ["senior", "staff", "principal", "director", "vp ",
                           "head of", "manager", "lead", "sr.", "sr ", "iii", " iv", " v"]
        if any(kw in title_lower for kw in senior_keywords):
            return False
        return True
