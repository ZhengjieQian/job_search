"""Wellfound (formerly AngelList) scraper.

Uses Selenium to load pages and extracts job data from __NEXT_DATA__ JSON
embedded in page source. This avoids the need for GraphQL auth.
"""

import json
import time

from src.models.job import JobListing
from src.scrapers.base import BaseScraper

WELLFOUND_ROLE_URLS = [
    "https://wellfound.com/role/r/software-engineer",
    "https://wellfound.com/role/r/frontend-engineer",
    "https://wellfound.com/role/r/backend-engineer",
    "https://wellfound.com/role/r/full-stack-engineer",
]


class WellfoundScraper(BaseScraper):
    name = "wellfound"

    def scrape(self) -> list[JobListing]:
        try:
            from selenium import webdriver
            from selenium.webdriver.chrome.options import Options
        except ImportError:
            self.logger.error("Selenium not installed. Skipping Wellfound.")
            return []

        chrome_options = Options()
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )

        all_jobs: list[JobListing] = []
        driver = None

        try:
            driver = webdriver.Chrome(options=chrome_options)
            driver.set_page_load_timeout(30)

            for url in WELLFOUND_ROLE_URLS:
                self.rate_limiter.wait()
                try:
                    jobs = self._scrape_url(driver, url)
                    all_jobs.extend(jobs)
                except Exception as e:
                    self.logger.error("Wellfound error for %s: %s", url, e)
        except Exception as e:
            self.logger.error("Failed to start Chrome for Wellfound: %s", e)
        finally:
            if driver:
                driver.quit()

        self.logger.info("Wellfound total: %d jobs collected", len(all_jobs))
        return all_jobs

    def _scrape_url(self, driver, url: str) -> list[JobListing]:
        self.logger.info("Wellfound: loading %s", url)
        driver.get(url)
        time.sleep(3)

        # Try to extract __NEXT_DATA__
        jobs = self._extract_from_next_data(driver)
        if jobs:
            return jobs

        # Fallback: parse page DOM directly
        return self._extract_from_dom(driver)

    def _extract_from_next_data(self, driver) -> list[JobListing]:
        try:
            script = driver.execute_script(
                'return document.getElementById("__NEXT_DATA__")?.textContent'
            )
            if not script:
                return []

            data = json.loads(script)
            apollo_state = (
                data.get("props", {})
                .get("pageProps", {})
                .get("apolloState", {})
                .get("data", {})
            )

            if not apollo_state:
                return []

            jobs: list[JobListing] = []

            for key, value in apollo_state.items():
                if not isinstance(value, dict):
                    continue
                # Look for job listing objects
                typename = value.get("__typename", "")
                if typename not in ("JobListingSearchResult", "JobListing", "StartupJobPosting"):
                    continue

                title = value.get("title", "")
                if not title:
                    continue

                # Filter for SWE roles
                role_title = value.get("primaryRoleTitle", "")
                combined = f"{title} {role_title}".lower()
                if not self._is_swe_role(combined):
                    continue

                if not self._is_acceptable_level(title):
                    continue

                # Get location
                location_names = value.get("locationNames", "")
                if isinstance(location_names, dict):
                    location = ", ".join(location_names.values())
                elif isinstance(location_names, list):
                    location = ", ".join(str(x) for x in location_names)
                else:
                    location = str(location_names) if location_names else ""

                # Get company name from reference if possible
                company_ref = value.get("startup", {})
                company_name = "Unknown"
                if isinstance(company_ref, dict):
                    ref_id = company_ref.get("id", company_ref.get("__ref", ""))
                    if ref_id and ref_id in apollo_state:
                        company_name = apollo_state[ref_id].get("name", "Unknown")
                    elif company_ref.get("name"):
                        company_name = company_ref["name"]

                slug = value.get("slug", "")
                compensation = value.get("compensation", "")
                remote = value.get("remote", False)
                job_id = value.get("id", key.split(":")[-1] if ":" in key else "")

                app_url = f"https://wellfound.com/jobs/{slug}" if slug else ""

                job = JobListing(
                    title=title,
                    company=company_name,
                    location=location,
                    is_remote=bool(remote) or "remote" in location.lower(),
                    application_url=app_url,
                    description=value.get("description", compensation or ""),
                    source="wellfound",
                    source_id=str(job_id),
                )
                jobs.append(job)

            self.logger.info("Wellfound: extracted %d jobs from __NEXT_DATA__", len(jobs))
            return jobs

        except Exception as e:
            self.logger.debug("Wellfound __NEXT_DATA__ extraction failed: %s", e)
            return []

    def _extract_from_dom(self, driver) -> list[JobListing]:
        """Fallback: extract job cards from the DOM directly."""
        from selenium.webdriver.common.by import By

        jobs: list[JobListing] = []

        try:
            cards = driver.find_elements(By.CSS_SELECTOR, "[data-test='StartupResult'], .styles_jobListing__TbFNH, a[href*='/jobs/']")

            for card in cards:
                try:
                    text = card.text.strip()
                    lines = [l.strip() for l in text.split("\n") if l.strip()]
                    if len(lines) < 2:
                        continue

                    href = card.get_attribute("href") or ""
                    if not href and card.tag_name != "a":
                        links = card.find_elements(By.TAG_NAME, "a")
                        for link in links:
                            h = link.get_attribute("href") or ""
                            if "/jobs/" in h:
                                href = h
                                break

                    title = lines[0]
                    company = lines[1] if len(lines) > 1 else "Unknown"
                    location = lines[2] if len(lines) > 2 else ""

                    if len(title) < 3 or len(title) > 200:
                        continue

                    combined = f"{title}".lower()
                    if not self._is_swe_role(combined):
                        continue
                    if not self._is_acceptable_level(title):
                        continue

                    job = JobListing(
                        title=title,
                        company=company,
                        location=location,
                        is_remote="remote" in location.lower(),
                        application_url=href if href.startswith("http") else f"https://wellfound.com{href}" if href else "",
                        source="wellfound",
                    )
                    jobs.append(job)
                except Exception:
                    continue

            self.logger.info("Wellfound: extracted %d jobs from DOM", len(jobs))
        except Exception as e:
            self.logger.debug("Wellfound DOM extraction failed: %s", e)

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
