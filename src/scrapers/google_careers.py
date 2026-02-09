import time
from datetime import datetime

from src.models.job import JobListing
from src.scrapers.base import BaseScraper


class GoogleCareersScraper(BaseScraper):
    name = "google_careers"

    def scrape(self) -> list[JobListing]:
        try:
            from selenium import webdriver
            from selenium.webdriver.chrome.options import Options
            from selenium.webdriver.chrome.service import Service
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.support.ui import WebDriverWait
        except ImportError:
            self.logger.error("Selenium not installed. Skipping Google Careers.")
            return []

        search_cfg = self.config.get("search", {})
        terms = search_cfg.get("terms", ["software engineer new grad"])
        all_jobs: list[JobListing] = []

        chrome_options = Options()
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )

        driver = None
        try:
            driver = webdriver.Chrome(options=chrome_options)
            driver.set_page_load_timeout(30)

            for term in terms:
                self.rate_limiter.wait()
                try:
                    jobs = self._scrape_term(driver, term)
                    all_jobs.extend(jobs)
                except Exception as e:
                    self.logger.error("Google Careers error for '%s': %s", term, e)
        except Exception as e:
            self.logger.error("Failed to start Chrome: %s", e)
        finally:
            if driver:
                driver.quit()

        self.logger.info("Google Careers total: %d jobs collected", len(all_jobs))
        return all_jobs

    def _scrape_term(self, driver, search_term: str) -> list[JobListing]:
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.webdriver.support.ui import WebDriverWait

        url = (
            f"https://www.google.com/about/careers/applications/jobs/results/"
            f"?q={search_term.replace(' ', '%20')}"
            f"&target_level=EARLY"
            f"&location=United%20States"
        )

        self.logger.info("Google Careers: loading %s", url)
        driver.get(url)
        time.sleep(3)

        jobs: list[JobListing] = []

        try:
            wait = WebDriverWait(driver, 15)
            job_cards = wait.until(
                EC.presence_of_all_elements_located((By.CSS_SELECTOR, "li.lLd3Je"))
            )
        except Exception:
            try:
                job_cards = driver.find_elements(By.CSS_SELECTOR, "[data-id]")
            except Exception:
                self.logger.warning("Google Careers: no job cards found")
                return jobs

        for card in job_cards:
            try:
                title_el = card.find_element(By.CSS_SELECTOR, "h3, .QJPWVe")
                title = title_el.text.strip()

                loc_el = card.find_element(By.CSS_SELECTOR, ".r0wTof, .pwO9Dc")
                location = loc_el.text.strip()

                link_el = card.find_element(By.CSS_SELECTOR, "a")
                href = link_el.get_attribute("href") or ""
                if href and not href.startswith("http"):
                    href = "https://www.google.com" + href

                job = JobListing(
                    title=title,
                    company="Google",
                    location=location,
                    is_remote="remote" in location.lower(),
                    application_url=href,
                    source="google_careers",
                    experience_level="EARLY",
                )
                jobs.append(job)
            except Exception as e:
                self.logger.debug("Skipping Google Careers card: %s", e)

        self.logger.info("Google Careers: found %d jobs for '%s'", len(jobs), search_term)
        return jobs
