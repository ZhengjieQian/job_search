import hashlib
import re


def _normalize(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text


def compute_dedup_key(title: str, company: str, location: str) -> str:
    normalized = f"{_normalize(title)}|{_normalize(company)}|{_normalize(location)}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
