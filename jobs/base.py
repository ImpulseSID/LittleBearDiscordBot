"""Shared job models, relevance filters for 2027 AI/ML grads, and HTTP helpers."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Optional

from scrapers.base import fetch_text  # reuse lightweight curl_cffi + aiohttp client

_SENIOR_RE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|manager|director|architect|vp|head of|"
    r"sde[\s-]*[234]|l[456]|iii|iv|[3-9]\+?\s*years?|1[0-9]\+?\s*years?)\b",
    re.IGNORECASE,
)

_NON_TECH_RE = re.compile(
    r"\b(sales|marketing|human resources|recruiter|talent acquisition|accountant|"
    r"business development|content writer|graphic design|customer support)\b",
    re.IGNORECASE,
)

_AIML_SWE_RE = re.compile(
    r"\b(ai|ml|machine learning|deep learning|artificial intelligence|data scien\w*|"
    r"nlp|computer vision|genai|gen ai|llm|python|software engineer|software developer|"
    r"sde|backend|full[\s-]?stack|graduate engineer|trainee|associate software|"
    r"research engineer|mlops)\b",
    re.IGNORECASE,
)

_INTERN_ONLY_RE = re.compile(r"\b(intern|internship)\b", re.IGNORECASE)
_FTE_OR_PPO_RE = re.compile(
    r"\b(full[\s-]?time|fte|ppo|pre[\s-]?placement|intern[\s-]?to[\s-]?full|"
    r"conversion|permanent|new grad|fresher|2027|graduate|trainee|associate|"
    r"sde[\s-]?1|entry[\s-]?level|junior)\b",
    re.IGNORECASE,
)

_INDIA_OR_GLOBAL_RE = re.compile(
    r"\b(india|bengaluru|bangalore|hyderabad|pune|chennai|gurugram|gurgaon|noida|"
    r"mumbai|delhi|ncr|kolkata|kochi|ahmedabad|remote|anywhere|worldwide|global|apac)\b",
    re.IGNORECASE,
)

_GEO_BLOCK_RE = re.compile(
    r"\b(us only|usa only|u\.s\. only|united states only|uk only|eu only|"
    r"europe only|canada only|latam only|emea only|us citizen|green card)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class JobListing:
    source: str
    title: str
    company: str
    location: str
    job_type: str  # "Intern-to-FTE" | "Full-Time" | "2027 Intern"
    url: str
    job_key: str
    stipend_or_ctc: str = ""

    @staticmethod
    def make_key(source: str, title: str, company: str, url: str) -> str:
        raw = f"{source}|{title.lower().strip()}|{company.lower().strip()}|{url.split('?')[0]}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


@dataclass
class JobSourceResult:
    source: str
    jobs: list[JobListing] = field(default_factory=list)
    status: str = "ok"  # ok | empty | blocked | error
    error: Optional[str] = None


def infer_job_type(title: str, raw_type: str = "", description: str = "") -> str:
    combined = f"{title} {raw_type} {description}"
    if _INTERN_ONLY_RE.search(combined):
        return "Intern-to-FTE"
    return "Full-Time"


def matches_aiml_fresher_profile(
    title: str,
    location: str = "",
    raw_type: str = "",
    description: str = "",
    query: Optional[str] = None,
    allow_reputable_intern: bool = False,
) -> bool:
    """Filter for B.Tech CSE AI/ML (2027 passout) Intern-to-FTE & Full-Time roles."""
    if not title:
        return False

    text = f"{title} {raw_type} {description}"
    if "unpaid" in text.lower():
        return False
    if _SENIOR_RE.search(title) or _SENIOR_RE.search(description[:600]):
        return False
    if _NON_TECH_RE.search(title):
        return False
    if not _AIML_SWE_RE.search(text):
        return False

    # If it mentions 'intern', require PPO / Intern-to-FTE / 2027 / full-time signal
    # unless it's from a reputable direct ATS / 2027-batch board.
    if not allow_reputable_intern and _INTERN_ONLY_RE.search(text) and not _FTE_OR_PPO_RE.search(text):
        return False

    loc_text = f"{location} {description[:500]}"
    if _GEO_BLOCK_RE.search(loc_text):
        return False
    if location.strip() and not _INDIA_OR_GLOBAL_RE.search(loc_text):
        return False

    if query:
        q = query.strip().lower()
        if q and q not in f"{title} {location} {description}".lower():
            return False

    return True


__all__ = [
    "JobListing",
    "JobSourceResult",
    "fetch_text",
    "infer_job_type",
    "matches_aiml_fresher_profile",
]
