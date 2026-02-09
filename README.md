# SDE New Grad Job Scraper

A Python tool that aggregates entry-level software engineering positions from **10 sources** — covering job boards, big tech career sites, mid-size companies, and startups — into a single SQLite database with CSV/JSON/Excel export.

## Architecture

```
run.py (CLI)
  └── Orchestrator
        ├── Scrapers (10 sources)
        │     ├── JobSpy       → Indeed, LinkedIn, Glassdoor, Google Jobs
        │     ├── Amazon       → amazon.jobs JSON API
        │     ├── Microsoft    → careers.microsoft.com JSON API
        │     ├── Apple        → jobs.apple.com AJAX API
        │     ├── Google       → careers.google.com (Selenium)
        │     ├── Meta         → metacareers.com (Playwright)
        │     ├── Lever        → api.lever.co (50 mid-size companies)
        │     ├── Greenhouse   → boards-api.greenhouse.io (50 companies)
        │     ├── YC Startups  → yc-oss API + Lever/Greenhouse probing
        │     └── Wellfound    → Selenium + __NEXT_DATA__ extraction
        ├── Dedup (SHA-256 on title|company|location)
        ├── SQLite Storage (INSERT OR IGNORE)
        └── Exporter (CSV / JSON / Excel)
```

## Data Sources & Scraping Methods

### Job Boards — python-jobspy

Uses the [python-jobspy](https://github.com/Bunsly/JobSpy) library to query four job boards in a single call. This covers companies of **all sizes** listed on these platforms.

```python
scrape_jobs(site_name=["indeed", "linkedin", "glassdoor", "google"], ...)
```

Returns a pandas DataFrame, which is then converted to our Pydantic `JobListing` model.

### Big Tech — Hidden JSON APIs

Amazon, Microsoft, and Apple all expose undocumented JSON APIs behind their career sites. We call them directly with `requests`, avoiding any browser automation:

| Company | Endpoint | Key Params |
|---------|----------|------------|
| Amazon | `amazon.jobs/en/search.json` | `category[]=Software Development`, `experience_level[]=entry-level` |
| Microsoft | `gcsservices.careers.microsoft.com/search/api/v1/search` | `exp=Students and graduates` |
| Apple | `jobs.apple.com/api/role/search` | JSON filter in `searchRequestJson` param |

All three use **pagination** (offset/page) and **tenacity** retry with exponential backoff.

### Mid-Size Companies — ATS Platform APIs

Many mid-size tech companies host their job boards on **Lever** or **Greenhouse**. Both provide public, unauthenticated JSON APIs:

- **Lever**: `GET https://api.lever.co/v0/postings/{company_slug}?mode=json`
  - Supports server-side filtering by `location`, `team`, `level`, `commitment`
  - Returns salary ranges when available

- **Greenhouse**: `GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true`
  - No server-side filtering — we filter client-side by title keywords
  - Returns full HTML job descriptions

Each scraper ships with a default list of ~50 well-known tech companies (Stripe, Figma, Airbnb, GitLab, Coinbase, etc.). You can override these in `config.yaml`.

**Client-side filtering logic** (shared by Lever, Greenhouse, YC):
- Include: title or department contains SWE-related keywords (`software`, `engineer`, `developer`, `frontend`, `backend`, `fullstack`, `platform`, `infrastructure`, `devops`, `sre`, etc.)
- Exclude: title contains seniority keywords (`senior`, `staff`, `principal`, `lead`, `director`, `sr.`, `iii`, `iv`, `v`)

### Startups — YC & Wellfound

**YC Work at a Startup**: No public API exists. Our strategy:
1. Fetch the list of currently-hiring YC companies from the [yc-oss community API](https://github.com/yc-oss/api)
2. For each company, probe its Lever board (`api.lever.co/v0/postings/{slug}`), then Greenhouse (`boards-api.greenhouse.io/v1/boards/{slug}/jobs`)
3. Apply the same SWE + entry-level filters

**Wellfound (formerly AngelList)**: Protected by Cloudflare, no public API. Our strategy:
1. Load role pages via Selenium headless Chrome (`wellfound.com/role/r/software-engineer`, etc.)
2. Extract the `__NEXT_DATA__` script tag containing the Apollo GraphQL cache
3. Parse job listings from the `apolloState` JSON graph
4. Fall back to DOM scraping if `__NEXT_DATA__` is unavailable

### Dedup

Every job gets a dedup key: `SHA-256(normalize(title) | normalize(company) | normalize(location))`.

Normalization: lowercase, strip punctuation, collapse whitespace. SQLite enforces uniqueness via `UNIQUE` constraint on `dedup_key` column — duplicate inserts are silently ignored (`INSERT OR IGNORE`).

### Rate Limiting

A shared `RateLimiter` ensures a configurable delay (default 2s) between consecutive HTTP requests across all scrapers. Each scraper also uses **tenacity** for automatic retry with exponential backoff on transient failures.

## Setup

```bash
pip install -r requirements.txt

# Only needed for Google Careers (Selenium) and Wellfound:
# Chrome/Chromium must be installed on the system

# Only needed for Meta Careers (Playwright):
playwright install chromium
```

## Usage

```bash
# Run all enabled sources
python run.py

# Run specific sources only
python run.py -s amazon microsoft lever greenhouse

# Run only startup sources
python run.py -s yc wellfound

# Run only job boards (covers all company sizes)
python run.py -s jobspy

# Export as JSON and Excel in addition to CSV
python run.py -e all

# Verbose logging (shows every HTTP request)
python run.py -v
```

### CLI Options

| Flag | Description |
|------|-------------|
| `-s` / `--sources` | Space-separated list: `jobspy`, `amazon`, `microsoft`, `apple`, `google_careers`, `meta`, `lever`, `greenhouse`, `yc`, `wellfound` |
| `-e` / `--export` | `csv` (default), `json`, `excel`, or `all` |
| `-c` / `--config` | Path to config file (default: `config.yaml`) |
| `-v` / `--verbose` | Debug-level logging |

## Configuration

Edit `config.yaml` to customize:

```yaml
search:
  terms:
    - "software engineer new grad"
    - "junior software engineer"
    # Add your own search terms
  locations:
    - "United States"
    - "Remote"
  results_wanted: 100

sources:
  jobspy:
    enabled: true
    sites: ["indeed", "linkedin", "glassdoor", "google"]
  lever:
    enabled: true
    # Uncomment to override the default 50-company list:
    # companies: ["stripe", "figma", "notion"]
  greenhouse:
    enabled: true
    # companies: ["airbnb", "coinbase", "gitlab"]
  yc:
    enabled: true
  wellfound:
    enabled: true
  # ... (amazon, microsoft, apple, google_careers, meta)

rate_limiting:
  default_delay_seconds: 2.0
```

## Output

```
data/
├── jobs.db              # SQLite database
└── exports/
    ├── jobs.csv         # CSV export
    ├── jobs.json        # JSON export (with -e json or -e all)
    └── jobs.xlsx        # Excel export (with -e excel or -e all)
```

### Database Schema

```sql
SELECT source, COUNT(*) FROM job_listings GROUP BY source;
```

Each record contains: `title`, `company`, `location`, `is_remote`, `application_url`, `posting_date`, `salary_min`, `salary_max`, `salary_currency`, `salary_interval`, `description`, `requirements`, `source`, `source_id`, `experience_level`, `date_scraped`, `dedup_key`.

## Project Structure

```
├── config.yaml                  # Search parameters and source toggles
├── requirements.txt             # Python dependencies
├── run.py                       # CLI entry point
├── src/
│   ├── models/
│   │   └── job.py               # Pydantic JobListing model
│   ├── scrapers/
│   │   ├── base.py              # BaseScraper ABC + entry-level filter
│   │   ├── jobspy_scraper.py    # Indeed/LinkedIn/Glassdoor/Google Jobs
│   │   ├── amazon_scraper.py    # amazon.jobs JSON API
│   │   ├── microsoft_scraper.py # Microsoft careers JSON API
│   │   ├── apple_scraper.py     # Apple jobs AJAX API
│   │   ├── google_careers.py    # Google Careers (Selenium)
│   │   ├── meta_scraper.py      # Meta Careers (Playwright)
│   │   ├── lever_scraper.py     # Lever public API (50 companies)
│   │   ├── greenhouse_scraper.py# Greenhouse public API (50 companies)
│   │   ├── yc_scraper.py        # YC startups via Lever/Greenhouse
│   │   └── wellfound_scraper.py # Wellfound via Selenium
│   ├── storage/
│   │   ├── database.py          # SQLite with dedup insert
│   │   └── exporter.py          # CSV/JSON/Excel export
│   ├── utils/
│   │   ├── config.py            # YAML config loader
│   │   ├── dedup.py             # SHA-256 dedup key
│   │   └── rate_limiter.py      # Request rate limiter
│   └── orchestrator.py          # Runs scrapers → dedup → store → export
└── data/                        # Generated at runtime
    ├── jobs.db
    └── exports/
```
