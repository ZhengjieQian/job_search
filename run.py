#!/usr/bin/env python3
"""CLI entry point for the SDE New Grad job scraper."""

import argparse
import logging
import sys

from src.orchestrator import Orchestrator
from src.utils.config import load_config


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SDE New Grad Job Scraper - scrape job listings from multiple sources"
    )
    parser.add_argument(
        "--config", "-c",
        default="config.yaml",
        help="Path to config file (default: config.yaml)",
    )
    parser.add_argument(
        "--sources", "-s",
        nargs="+",
        choices=["jobspy", "amazon", "microsoft", "apple", "google_careers", "meta",
                 "lever", "greenhouse", "yc", "wellfound"],
        help="Only run specific sources (default: all enabled in config)",
    )
    parser.add_argument(
        "--export", "-e",
        choices=["csv", "json", "excel", "all"],
        default="csv",
        help="Export format (default: csv)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose/debug logging",
    )

    args = parser.parse_args()
    setup_logging(args.verbose)

    logger = logging.getLogger("run")

    try:
        config = load_config(args.config)
    except FileNotFoundError as e:
        logger.error(str(e))
        sys.exit(1)

    orchestrator = Orchestrator(config)
    orchestrator.run(sources=args.sources)

    # Additional exports if requested
    if args.export in ("json", "all"):
        orchestrator.exporter.to_json()
    if args.export in ("excel", "all"):
        orchestrator.exporter.to_excel()

    logger.info("Done!")


if __name__ == "__main__":
    main()
