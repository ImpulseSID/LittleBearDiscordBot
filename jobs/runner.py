"""Concurrent job runner that aggregates, deduplicates, and ranks reputable job matches."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Optional

from .base import JobListing, JobSourceResult
from .sources import (
    fetch_ashby,
    fetch_careersat_tech,
    fetch_greenhouse,
    fetch_lever,
    fetch_remotive,
    fetch_unstop,
    fetch_wwr,
)

SOURCE_NAMES = [
    "Greenhouse (Razorpay, BrowserStack, Postman, Groww, PhonePe, Meesho, CRED, Swiggy, Stripe, Databricks, Anthropic, Scale AI, Rubrik, GitLab, Coinbase)",
    "Lever (Sarvam AI, Krutrim, Observe.AI, Hevo Data, Sprinto, Uniphore, Yellow.ai, Plum, Jupiter, Ather Energy)",
    "Ashby (OpenAI, Cohere, Replit, ElevenLabs, Runway, Modal, Composio)",
    "Unstop (India 2027 Batch AI/ML Jobs & Internships)",
    "CareersAt.Tech (2027 Batch AI/ML & SWE Board)",
    "Remotive (Curated Remote AI/ML & SWE)",
    "WeWorkRemotely (Curated Remote Programming)",
]


@dataclass
class JobScrapeSummary:
    jobs: list[JobListing]
    source_results: list[JobSourceResult]


def get_job_source_names() -> list[str]:
    return list(SOURCE_NAMES)


async def fetch_all_jobs(
    query: Optional[str] = None, limit: int = 10
) -> JobScrapeSummary:
    """Fetch matching AI/ML & SWE Intern-to-FTE/Full-Time jobs across reputable sources."""
    results = await asyncio.gather(
        fetch_greenhouse(query=query),
        fetch_lever(query=query),
        fetch_ashby(query=query),
        fetch_unstop(query=query),
        fetch_careersat_tech(query=query),
        fetch_remotive(query=query),
        fetch_wwr(query=query),
    )

    deduped: dict[str, JobListing] = {}
    for res in results:
        for job in res.jobs:
            deduped.setdefault(job.job_key, job)

    # Prioritize India-based and direct company ATS roles first, then Intern-to-FTE
    def _sort_key(job: JobListing) -> tuple[int, int, int, str]:
        india_rank = 0 if "india" in job.location.lower() or "bengaluru" in job.location.lower() else 1
        ats_rank = 0 if job.source.startswith(("Greenhouse", "Lever", "Ashby")) else 1
        type_rank = 0 if job.job_type == "Intern-to-FTE" else 1
        return (india_rank, ats_rank, type_rank, job.title.lower())

    ranked = sorted(deduped.values(), key=_sort_key)[:limit]
    return JobScrapeSummary(jobs=ranked, source_results=list(results))
