from datetime import datetime

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from src.models.job import JobListing
from src.scrapers.base import BaseScraper

LEVER_API = "https://api.lever.co/v0/postings"

# Well-known tech companies on Lever (add more as needed)
DEFAULT_COMPANIES = [
    "netflix", "twitch", "figma", "stripe", "cloudflare",
    "ramp", "anduril", "databricks", "rippling", "notion",
    "plaid", "airtable", "brex", "verkada", "scale",
    "discord", "snyk", "navan", "faire", "samsara",
    "cockroachlabs", "hashicorp", "retool", "webflow", "benchling",
    "gusto", "nextdoor", "vanta", "postman", "grammarly",
    "carta", "chime", "flexport", "mux", "materialize",
    "netlify", "supabase", "vercel", "linear", "onepassword",
    "render", "launchdarkly", "loom", "replit", "dbt-labs",
    "momentive", "calendly", "amplitude", "lucidchart", "docusign",
]


class LeverScraper(BaseScraper):
    name = "lever"

    def scrape(self) -> list[JobListing]:
        source_cfg = self.config.get("sources", {}).get("lever", {})
        companies = source_cfg.get("companies", DEFAULT_COMPANIES)
        all_jobs: list[JobListing] = []

        for slug in companies:
            self.rate_limiter.wait()
            try:
                jobs = self._fetch_company(slug)
                all_jobs.extend(jobs)
            except Exception as e:
                self.logger.debug("Lever error for '%s': %s", slug, e)

        self.logger.info("Lever total: %d entry-level SWE jobs from %d companies", len(all_jobs), len(companies))
        return all_jobs

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, max=5))
    def _fetch_company(self, company_slug: str) -> list[JobListing]:
        url = f"{LEVER_API}/{company_slug}"
        params = {"mode": "json"}

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
        }

        resp = requests.get(url, params=params, headers=headers, timeout=15)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        data = resp.json()

        if not isinstance(data, list):
            return []

        jobs: list[JobListing] = []
        for item in data:
            try:
                title = item.get("text", "")
                categories = item.get("categories", {})
                location = categories.get("location", "")
                team = categories.get("team", "")
                department = categories.get("department", "")
                commitment = categories.get("commitment", "")

                # Filter: only software/engineering roles
                combined = f"{title} {team} {department}".lower()
                if not self._is_swe_role(combined):
                    continue

                # Filter: prefer entry-level (but include if level is unspecified)
                if not self._is_acceptable_level(title, item):
                    continue

                created_ts = item.get("createdAt")
                posting_date = None
                if created_ts:
                    posting_date = datetime.fromtimestamp(created_ts / 1000).date()

                salary = item.get("salaryRange", {}) or {}

                job = JobListing(
                    title=title,
                    company=company_slug.replace("-", " ").title(),
                    location=location,
                    is_remote=item.get("workplaceType", "").lower() == "remote"
                             or "remote" in location.lower(),
                    application_url=item.get("hostedUrl", ""),
                    posting_date=posting_date,
                    salary_min=salary.get("min"),
                    salary_max=salary.get("max"),
                    salary_currency=salary.get("currency", "USD"),
                    salary_interval="yearly" if salary.get("interval") == "per-year" else salary.get("interval"),
                    description=item.get("descriptionPlain", ""),
                    source="lever",
                    source_id=item.get("id", ""),
                )
                jobs.append(job)
            except Exception as e:
                self.logger.debug("Skipping Lever posting: %s", e)

        if jobs:
            self.logger.info("Lever [%s]: %d matching jobs", company_slug, len(jobs))
        return jobs

    def _is_swe_role(self, text: str) -> bool:
        swe_keywords = [
            "software", "engineer", "developer", "sde", "frontend", "backend",
            "full stack", "fullstack", "full-stack", "platform", "infrastructure",
            "devops", "sre", "systems", "web developer", "mobile engineer",
            "ios engineer", "android engineer", "ml engineer", "data engineer",
        ]
        return any(kw in text for kw in swe_keywords)

    def _is_acceptable_level(self, title: str, item: dict) -> bool:
        title_lower = title.lower()
        # Reject obvious senior/staff/principal/director titles
        senior_keywords = ["senior", "staff", "principal", "director", "vp ",
                           "head of", "manager", "lead", "sr.", "sr ", "iii", " iv", " v"]
        if any(kw in title_lower for kw in senior_keywords):
            return False
        # Accept if it's explicitly entry level or has no level indicator (could be any level)
        return True
