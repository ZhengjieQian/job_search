import logging
from pathlib import Path

import pandas as pd

from src.storage.database import JobDatabase

logger = logging.getLogger(__name__)


class Exporter:
    def __init__(self, db: JobDatabase, export_dir: str = "data/exports/"):
        self.db = db
        self.export_dir = Path(export_dir)
        self.export_dir.mkdir(parents=True, exist_ok=True)

    def _get_dataframe(self) -> pd.DataFrame:
        jobs = self.db.get_all_jobs()
        if not jobs:
            logger.warning("No jobs to export")
            return pd.DataFrame()
        return pd.DataFrame(jobs)

    def to_csv(self, filename: str = "jobs.csv") -> Path:
        df = self._get_dataframe()
        path = self.export_dir / filename
        df.to_csv(path, index=False, encoding="utf-8-sig")
        logger.info("Exported %d jobs to %s", len(df), path)
        return path

    def to_json(self, filename: str = "jobs.json") -> Path:
        df = self._get_dataframe()
        path = self.export_dir / filename
        df.to_json(path, orient="records", indent=2, force_ascii=False)
        logger.info("Exported %d jobs to %s", len(df), path)
        return path

    def to_excel(self, filename: str = "jobs.xlsx") -> Path:
        df = self._get_dataframe()
        path = self.export_dir / filename
        df.to_excel(path, index=False, engine="openpyxl")
        logger.info("Exported %d jobs to %s", len(df), path)
        return path
