"""Reputable job board parsers and fetchers (official ATS APIs: Greenhouse, Lever, Ashby, plus Remotive & WWR)."""

from __future__ import annotations

import asyncio
import json
import logging
import xml.etree.ElementTree as ET
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scrapers.base import is_cloudflare_challenge

from .base import (
    JobListing,
    JobSourceResult,
    fetch_text,
    infer_job_type,
    matches_aiml_fresher_profile,
)

logger = logging.getLogger(__name__)

# Reputable Indian unicorns, global tech, and AI companies on Greenhouse
GREENHOUSE_COMPANIES: tuple[tuple[str, str], ...] = (
    ("Razorpay", "razorpay"),
    ("BrowserStack", "browserstack"),
    ("Postman", "postman"),
    ("Groww", "groww"),
    ("PhonePe", "phonepe"),
    ("Meesho", "meesho"),
    ("CRED", "cred"),
    ("Swiggy", "swiggy"),
    ("Stripe", "stripe"),
    ("Databricks", "databricks"),
    ("Anthropic", "anthropic"),
    ("Scale AI", "scaleai"),
    ("Rubrik", "rubrik"),
    ("GitLab", "gitlab"),
    ("Coinbase", "coinbase"),
)

# Reputable AI & Indian startups on Lever
LEVER_COMPANIES: tuple[tuple[str, str], ...] = (
    ("Sarvam AI", "sarvam"),
    ("Krutrim", "krutrim"),
    ("Observe.AI", "observeai"),
    ("Hevo Data", "hevo"),
    ("Sprinto", "sprinto"),
    ("Uniphore", "uniphore"),
    ("Yellow.ai", "yellowai"),
    ("Plum", "plumhq"),
    ("Jupiter", "jupiter"),
    ("Ather Energy", "atherenergy"),
)

# Top AI startups on Ashby
ASHBY_COMPANIES: tuple[tuple[str, str], ...] = (
    ("OpenAI", "openai"),
    ("Cohere", "cohere"),
    ("Replit", "replit"),
    ("ElevenLabs", "elevenlabs"),
    ("Runway", "runwayml"),
    ("Modal", "modal"),
    ("Composio", "composio"),
)


def parse_greenhouse_json(
    payload: str, company_name: str, query: Optional[str] = None
) -> list[JobListing]:
    data = json.loads(payload)
    jobs: list[JobListing] = []
    for item in data.get("jobs", []):
        title = str(item.get("title", "")).strip()
        loc_obj = item.get("location") or {}
        location = str(loc_obj.get("name", "India")).strip()
        url = str(item.get("absolute_url", "")).strip()
        if not url or not matches_aiml_fresher_profile(
            title, location, "full-time", "", query=query, allow_reputable_intern=True
        ):
            continue
        jobs.append(
            JobListing(
                source=f"Greenhouse ({company_name})",
                title=title,
                company=company_name,
                location=location or "India",
                job_type=infer_job_type(title, "full-time", ""),
                url=url,
                job_key=JobListing.make_key(f"Greenhouse-{company_name}", title, company_name, url),
            )
        )
    return jobs


def parse_lever_json(
    payload: str, company_name: str, query: Optional[str] = None
) -> list[JobListing]:
    items = json.loads(payload)
    if not isinstance(items, list):
        return []
    jobs: list[JobListing] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("text", "")).strip()
        cats = item.get("categories") or {}
        location = str(cats.get("location", "India")).strip()
        commitment = str(cats.get("commitment", "Full-Time")).strip()
        url = str(item.get("hostedUrl", "")).strip()
        desc = str(item.get("descriptionPlain", ""))[:600]
        if not url or not matches_aiml_fresher_profile(
            title, location, commitment, desc, query=query, allow_reputable_intern=True
        ):
            continue
        jobs.append(
            JobListing(
                source=f"Lever ({company_name})",
                title=title,
                company=company_name,
                location=location or "India",
                job_type=infer_job_type(title, commitment, desc),
                url=url,
                job_key=JobListing.make_key(f"Lever-{company_name}", title, company_name, url),
            )
        )
    return jobs


def parse_ashby_json(
    payload: str, company_name: str, query: Optional[str] = None
) -> list[JobListing]:
    data = json.loads(payload)
    jobs: list[JobListing] = []
    for item in data.get("jobs", []):
        title = str(item.get("title", "")).strip()
        location = str(item.get("location", "Remote")).strip()
        if item.get("isRemote") and "remote" not in location.lower():
            location = f"{location} (Remote)".strip()
        emp_type = str(item.get("employmentType", "FullTime")).strip()
        url = str(item.get("jobUrl", "")).strip()
        if not url or not matches_aiml_fresher_profile(
            title, location, emp_type, "", query=query, allow_reputable_intern=True
        ):
            continue
        jobs.append(
            JobListing(
                source=f"Ashby ({company_name})",
                title=title,
                company=company_name,
                location=location or "Remote",
                job_type=infer_job_type(title, emp_type, ""),
                url=url,
                job_key=JobListing.make_key(f"Ashby-{company_name}", title, company_name, url),
            )
        )
    return jobs


def parse_remotive_json(
    payload: str, query: Optional[str] = None
) -> list[JobListing]:
    data = json.loads(payload)
    jobs: list[JobListing] = []
    for item in data.get("jobs", []):
        title = str(item.get("title", "")).strip()
        company = str(item.get("company_name", "Unknown")).strip()
        location = str(item.get("candidate_required_location", "Remote")).strip()
        raw_type = str(item.get("job_type", "full_time")).replace("_", " ")
        url = str(item.get("url", "")).strip()
        desc = BeautifulSoup(str(item.get("description", "")), "lxml").get_text(" ", strip=True)[:800]

        if not url or not matches_aiml_fresher_profile(title, location, raw_type, desc, query=query):
            continue
        jobs.append(
            JobListing(
                source="Remotive",
                title=title,
                company=company,
                location=location or "Remote",
                job_type=infer_job_type(title, raw_type, desc),
                url=url,
                job_key=JobListing.make_key("Remotive", title, company, url),
            )
        )
    return jobs


def parse_wwr_rss(xml_text: str, query: Optional[str] = None) -> list[JobListing]:
    root = ET.fromstring(xml_text)
    jobs: list[JobListing] = []
    for item in root.findall("./channel/item"):
        raw_title = (item.findtext("title") or "").strip()
        url = (item.findtext("link") or "").strip()
        region = (item.findtext("region") or "Remote").strip()
        desc_html = item.findtext("description") or ""
        desc = BeautifulSoup(desc_html, "lxml").get_text(" ", strip=True)[:800]

        if ":" in raw_title:
            company, title = [part.strip() for part in raw_title.split(":", 1)]
        else:
            company, title = "Remote Co", raw_title

        if not url or not matches_aiml_fresher_profile(title, region, "full-time", desc, query=query):
            continue
        jobs.append(
            JobListing(
                source="WeWorkRemotely",
                title=title,
                company=company,
                location=region,
                job_type=infer_job_type(title, "full-time", desc),
                url=url,
                job_key=JobListing.make_key("WeWorkRemotely", title, company, url),
            )
        )
    return jobs


async def _fetch_ats_group(
    source_label: str,
    companies: tuple[tuple[str, str], ...],
    url_template: str,
    parser,
    query: Optional[str] = None,
) -> JobSourceResult:
    semaphore = asyncio.Semaphore(6)
    all_jobs: list[JobListing] = []
    success_boards = 0

    async def _one(company_name: str, slug: str) -> None:
        nonlocal success_boards
        async with semaphore:
            try:
                status, body = await fetch_text(url_template.format(slug=slug), timeout_sec=12)
                if status == 200:
                    success_boards += 1
                    all_jobs.extend(parser(body, company_name, query=query))
            except Exception as exc:
                logger.debug("%s board %s failed: %s", source_label, slug, exc)

    await asyncio.gather(*(_one(name, slug) for name, slug in companies))
    if success_boards == 0:
        return JobSourceResult(source=source_label, status="error", error="No boards reachable")
    return JobSourceResult(
        source=source_label,
        jobs=all_jobs,
        status="ok" if all_jobs else "empty",
    )


async def fetch_greenhouse(query: Optional[str] = None) -> JobSourceResult:
    return await _fetch_ats_group(
        "Greenhouse (India & Global Tech)",
        GREENHOUSE_COMPANIES,
        "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
        parse_greenhouse_json,
        query=query,
    )


async def fetch_lever(query: Optional[str] = None) -> JobSourceResult:
    return await _fetch_ats_group(
        "Lever (AI & Indian Startups)",
        LEVER_COMPANIES,
        "https://api.lever.co/v0/postings/{slug}?mode=json",
        parse_lever_json,
        query=query,
    )


async def fetch_ashby(query: Optional[str] = None) -> JobSourceResult:
    return await _fetch_ats_group(
        "Ashby (Top AI Startups)",
        ASHBY_COMPANIES,
        "https://api.ashbyhq.com/posting-api/job-board/{slug}",
        parse_ashby_json,
        query=query,
    )


async def fetch_remotive(query: Optional[str] = None) -> JobSourceResult:
    urls = (
        "https://remotive.com/api/remote-jobs?category=software-dev&limit=40",
        "https://remotive.com/api/remote-jobs?category=data&limit=40",
    )
    all_jobs: list[JobListing] = []
    try:
        for url in urls:
            status, body = await fetch_text(url)
            if status >= 400:
                return JobSourceResult(source="Remotive", status="error", error=f"HTTP {status}")
            all_jobs.extend(parse_remotive_json(body, query=query))
        return JobSourceResult(source="Remotive", jobs=all_jobs, status="ok" if all_jobs else "empty")
    except Exception as exc:
        return JobSourceResult(source="Remotive", status="error", error=str(exc))


async def fetch_wwr(query: Optional[str] = None) -> JobSourceResult:
    try:
        status, body = await fetch_text(
            "https://weworkremotely.com/categories/remote-programming-jobs.rss"
        )
        if is_cloudflare_challenge(status, body):
            return JobSourceResult(source="WeWorkRemotely", status="blocked", error=f"HTTP {status}")
        if status >= 400:
            return JobSourceResult(source="WeWorkRemotely", status="error", error=f"HTTP {status}")
        jobs = parse_wwr_rss(body, query=query)
        return JobSourceResult(source="WeWorkRemotely", jobs=jobs, status="ok" if jobs else "empty")
    except Exception as exc:
        return JobSourceResult(source="WeWorkRemotely", status="error", error=str(exc))


def parse_unstop_json(
    payload: str, query: Optional[str] = None
) -> list[JobListing]:
    data = json.loads(payload)
    items = data.get("data", {}).get("data", [])
    if not isinstance(items, list):
        return []
    jobs: list[JobListing] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        org = item.get("organisation") or {}
        company = str(org.get("name", "Company")).strip()
        loc_list = item.get("jobDetail", {}).get("locations") or []
        location = ", ".join(str(x) for x in loc_list[:2]) if loc_list else "India"
        seo_url = str(item.get("seo_url", "")).strip()
        url = urljoin("https://unstop.com/", seo_url) if seo_url else ""

        salary_obj = item.get("jobDetail", {}) or {}
        min_sal = salary_obj.get("min_salary")
        max_sal = salary_obj.get("max_salary")
        stipend = ""
        if min_sal and max_sal:
            stipend = f"₹{min_sal}–₹{max_sal}"
        elif min_sal:
            stipend = f"₹{min_sal}+"

        opp_type = str(item.get("type", "jobs")).lower()
        raw_type = "intern-to-fte 2027" if "intern" in opp_type else "full-time 2027"
        if not url or not matches_aiml_fresher_profile(
            title, location, raw_type, title, query=query, allow_reputable_intern=True
        ):
            continue
        jobs.append(
            JobListing(
                source="Unstop",
                title=title,
                company=company,
                location=location or "India",
                job_type=infer_job_type(title, raw_type, ""),
                url=url,
                job_key=JobListing.make_key("Unstop", title, company, url),
                stipend_or_ctc=stipend,
            )
        )
    return jobs


def parse_2027_board_html(
    html: str, source_name: str, base_url: str, query: Optional[str] = None
) -> list[JobListing]:
    """Generic parser for 2027-batch India tech boards like CareersAt.Tech & HireDoor."""
    soup = BeautifulSoup(html, "lxml")
    jobs: list[JobListing] = []
    for link in soup.select("a[href]"):
        href = str(link.get("href", "")).strip()
        if not href or href.startswith("#") or href.startswith("mailto:"):
            continue
        card = link.find_parent(["article", "div", "li", "tr"])
        text = (card.get_text(" ", strip=True) if card else link.get_text(" ", strip=True))[:400]
        title = link.get_text(" ", strip=True)
        if len(title) < 6 or len(title) > 120:
            continue
        if not matches_aiml_fresher_profile(
            title, "India", text, text, query=query, allow_reputable_intern=True
        ):
            continue
        url = urljoin(base_url, href)
        jobs.append(
            JobListing(
                source=source_name,
                title=title,
                company=source_name,
                location="India",
                job_type=infer_job_type(title, text, ""),
                url=url,
                job_key=JobListing.make_key(source_name, title, source_name, url),
            )
        )
    return jobs


async def fetch_unstop(query: Optional[str] = None) -> JobSourceResult:
    urls = (
        "https://unstop.com/api/public/opportunity/search-result?opportunity=jobs&per_page=25&page=1&searchTerm=AI%20ML",
        "https://unstop.com/api/public/opportunity/search-result?opportunity=internships&per_page=25&page=1&searchTerm=Machine%20Learning",
    )
    all_jobs: list[JobListing] = []
    try:
        for url in urls:
            status, body = await fetch_text(url)
            if is_cloudflare_challenge(status, body):
                return JobSourceResult(source="Unstop", status="blocked", error=f"HTTP {status}")
            if status >= 400:
                return JobSourceResult(source="Unstop", status="error", error=f"HTTP {status}")
            all_jobs.extend(parse_unstop_json(body, query=query))
        return JobSourceResult(source="Unstop", jobs=all_jobs, status="ok" if all_jobs else "empty")
    except Exception as exc:
        return JobSourceResult(source="Unstop", status="error", error=str(exc))


async def fetch_careersat_tech(query: Optional[str] = None) -> JobSourceResult:
    url = "https://careersat.tech/"
    try:
        status, body = await fetch_text(url)
        if is_cloudflare_challenge(status, body):
            return JobSourceResult(source="CareersAt.Tech", status="blocked", error=f"HTTP {status}")
        if status >= 400:
            return JobSourceResult(source="CareersAt.Tech", status="error", error=f"HTTP {status}")
        jobs = parse_2027_board_html(body, "CareersAt.Tech", url, query=query)
        return JobSourceResult(source="CareersAt.Tech", jobs=jobs, status="ok" if jobs else "empty")
    except Exception as exc:
        return JobSourceResult(source="CareersAt.Tech", status="error", error=str(exc))
