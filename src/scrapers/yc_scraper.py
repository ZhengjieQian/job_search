"""YC Work at a Startup scraper.

Strategy:
1. Fetch the list of hiring YC companies from the yc-oss community API
2. For each company, check if they have a Lever or Greenhouse job board
3. Fetch SWE entry-level jobs from those boards
"""

from datetime import datetime

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from src.models.job import JobListing
from src.scrapers.base import BaseScraper

YC_HIRING_API = "https://yc-oss.github.io/api/companies/hiring.json"
LEVER_API = "https://api.lever.co/v0/postings"
GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards"


class YCScraper(BaseScraper):
    name = "yc"

    def scrape(self) -> list[JobListing]:
        companies = self._get_hiring_companies()
        self.logger.info("YC: found %d hiring companies", len(companies))

        all_jobs: list[JobListing] = []

        for company in companies:
            self.rate_limiter.wait()
            slug = company.get("slug", "")
            name = company.get("name", slug)
            website = company.get("website", "")

            if not slug:
                continue

            # Try Lever first, then Greenhouse
            jobs = self._try_lever(slug, name)
            if not jobs:
                jobs = self._try_greenhouse(slug, name)

            all_jobs.extend(jobs)

        self.logger.info("YC total: %d entry-level SWE jobs", len(all_jobs))
        return all_jobs

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, max=10))
    def _get_hiring_companies(self) -> list[dict]:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
        }
        resp = requests.get(YC_HIRING_API, headers=headers, timeout=30)
        resp.raise_for_status()
        companies = resp.json()

        # Filter to software/tech companies in US
        filtered = []
        for c in companies:
            regions = c.get("regions", [])
            industry = (c.get("industry", "") + " " + c.get("subindustry", "")).lower()
            # Include companies in US or Remote, preferring tech companies
            us_or_remote = any(
                r in ["United States", "Remote", "America / Canada"]
                for r in regions
            )
            if us_or_remote:
                filtered.append(c)

        return filtered

    def _try_lever(self, slug: str, company_name: str) -> list[JobListing]:
        url = f"{LEVER_API}/{slug}"
        try:
            resp = requests.get(url, params={"mode": "json"}, timeout=10,
                                headers={"Accept": "application/json"})
            if resp.status_code != 200:
                return []
            data = resp.json()
            if not isinstance(data, list):
                return []
        except Exception:
            return []

        jobs: list[JobListing] = []
        for item in data:
            title = item.get("text", "")
            cats = item.get("categories", {})
            combined = f"{title} {cats.get('team', '')} {cats.get('department', '')}".lower()

            if not self._is_swe_role(combined):
                continue
            if not self._is_acceptable_level(title):
                continue

            salary = item.get("salaryRange", {}) or {}
            created_ts = item.get("createdAt")
            posting_date = datetime.fromtimestamp(created_ts / 1000).date() if created_ts else None

            jobs.append(JobListing(
                title=title,
                company=company_name,
                location=cats.get("location", ""),
                is_remote="remote" in cats.get("location", "").lower()
                         or item.get("workplaceType", "").lower() == "remote",
                application_url=item.get("hostedUrl", ""),
                posting_date=posting_date,
                salary_min=salary.get("min"),
                salary_max=salary.get("max"),
                salary_currency=salary.get("currency", "USD"),
                description=item.get("descriptionPlain", ""),
                source="yc",
                source_id=item.get("id", ""),
            ))

        if jobs:
            self.logger.info("YC/Lever [%s]: %d jobs", slug, len(jobs))
        return jobs

    def _try_greenhouse(self, slug: str, company_name: str) -> list[JobListing]:
        url = f"{GREENHOUSE_API}/{slug}/jobs"
        try:
            resp = requests.get(url, params={"content": "true"}, timeout=10,
                                headers={"Accept": "application/json"})
            if resp.status_code != 200:
                return []
            data = resp.json()
        except Exception:
            return []

        job_list = data.get("jobs", [])
        jobs: list[JobListing] = []

        for item in job_list:
            title = item.get("title", "")
            loc = item.get("location", {})
            location = loc.get("name", "") if isinstance(loc, dict) else str(loc)
            depts = " ".join(d.get("name", "") for d in item.get("departments", []))
            combined = f"{title} {depts}".lower()

            if not self._is_swe_role(combined):
                continue
            if not self._is_acceptable_level(title):
                continue

            posting_date = None
            raw_date = item.get("updated_at") or item.get("first_published")
            if raw_date:
                try:
                    posting_date = datetime.fromisoformat(raw_date).date()
                except (ValueError, AttributeError):
                    pass

            jobs.append(JobListing(
                title=title,
                company=company_name,
                location=location,
                is_remote="remote" in location.lower(),
                application_url=item.get("absolute_url", ""),
                posting_date=posting_date,
                description=item.get("content", ""),
                source="yc",
                source_id=str(item.get("id", "")),
            ))

        if jobs:
            self.logger.info("YC/Greenhouse [%s]: %d jobs", slug, len(jobs))
        return jobs

    def _is_swe_role(self, text: str) -> bool:
        swe_keywords = [
            "software", "engineer", "developer", "sde", "frontend", "backend",
            "full stack", "fullstack", "full-stack", "platform", "infrastructure",
            "devops", "sre", "systems", "web developer", "mobile",
        ]
        return any(kw in text for kw in swe_keywords)

    def _is_acceptable_level(self, title: str) -> bool:
        title_lower = title.lower()
        senior_keywords = ["senior", "staff", "principal", "director", "vp ",
                           "head of", "manager", "lead", "sr.", "sr ", "iii", " iv", " v"]
        return not any(kw in title_lower for kw in senior_keywords)
