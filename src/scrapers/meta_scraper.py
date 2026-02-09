import asyncio
import time
from datetime import datetime

from src.models.job import JobListing
from src.scrapers.base import BaseScraper


class MetaScraper(BaseScraper):
    name = "meta"

    def scrape(self) -> list[JobListing]:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.logger.error("Playwright not installed. Skipping Meta Careers.")
            return []

        search_cfg = self.config.get("search", {})
        terms = search_cfg.get("terms", ["software engineer new grad"])
        all_jobs: list[JobListing] = []

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    )
                )
                page = context.new_page()

                for term in terms:
                    self.rate_limiter.wait()
                    try:
                        jobs = self._scrape_term(page, term)
                        all_jobs.extend(jobs)
                    except Exception as e:
                        self.logger.error("Meta error for '%s': %s", term, e)

                browser.close()
        except Exception as e:
            self.logger.error("Failed to start Playwright: %s", e)

        self.logger.info("Meta total: %d jobs collected", len(all_jobs))
        return all_jobs

    def _scrape_term(self, page, search_term: str) -> list[JobListing]:
        url = (
            f"https://www.metacareers.com/jobs?"
            f"q={search_term.replace(' ', '%20')}"
            f"&location[0]=United%20States"
            f"&is_leadership=0"
            f"&is_in_page=0"
        )

        self.logger.info("Meta: loading %s", url)
        page.goto(url, timeout=30000)
        page.wait_for_timeout(3000)

        # Scroll to load more results
        for _ in range(3):
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(1500)

        jobs: list[JobListing] = []

        # Try multiple selectors for job cards
        selectors = [
            "a[href*='/jobs/']",
            "[role='listitem']",
            ".x1i10hfl",
        ]

        cards = []
        for selector in selectors:
            cards = page.query_selector_all(selector)
            if cards:
                break

        for card in cards:
            try:
                href = card.get_attribute("href") or ""
                if "/jobs/" not in href:
                    continue
                if not href.startswith("http"):
                    href = "https://www.metacareers.com" + href

                text = card.inner_text().strip()
                lines = [l.strip() for l in text.split("\n") if l.strip()]

                if len(lines) < 1:
                    continue

                title = lines[0]
                location = lines[1] if len(lines) > 1 else ""

                # Skip non-job links
                if len(title) < 3 or len(title) > 200:
                    continue

                job = JobListing(
                    title=title,
                    company="Meta",
                    location=location,
                    is_remote="remote" in location.lower(),
                    application_url=href,
                    source="meta",
                    source_id=href.split("/")[-1] if "/" in href else None,
                )
                jobs.append(job)
            except Exception as e:
                self.logger.debug("Skipping Meta card: %s", e)

        self.logger.info("Meta: found %d jobs for '%s'", len(jobs), search_term)
        return jobs
