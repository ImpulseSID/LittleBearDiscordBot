"""Job alerts package for B.Tech CSE AI/ML (2027 batch) Intern-to-FTE & Full-Time roles."""

from .base import JobListing, JobSourceResult, matches_aiml_fresher_profile
from .runner import JobScrapeSummary, fetch_all_jobs, get_job_source_names

__all__ = [
    "JobListing",
    "JobScrapeSummary",
    "JobSourceResult",
    "fetch_all_jobs",
    "get_job_source_names",
    "matches_aiml_fresher_profile",
]
