"""Shared scraping primitives, HTTP client, price parser, and GPU filters."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urljoin

import aiohttp
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en-GB;q=0.9,en-US;q=0.8,en;q=0.7",
}

MIN_GPU_PRICE_INR = 35_000
MAX_GPU_PRICE_INR = 140_000

_PRICE_RE = re.compile(r"(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_RTX_5070_RE = re.compile(r"\b5070\b", re.IGNORECASE)
_TI_RE = re.compile(r"\b5070\s*ti\b", re.IGNORECASE)
_EXCLUDE_KEYWORDS = (
    "laptop",
    "notebook",
    "gaming pc",
    "desktop pc",
    "custom pc",
    "prebuilt",
    "pre-built",
    "workstation",
    "waterblock",
    "water block",
    "backplate",
    "riser",
    "cable",
    "adapter",
    "bracket",
    "gpu holder",
    "sag bracket",
    "power supply",
    "smps",
    "monitor",
    "cabinet",
    "motherboard",
)


@dataclass(frozen=True)
class ProductListing:
    store: str
    title: str
    price_inr: int
    url: str
    in_stock: bool = True


@dataclass
class StoreResult:
    store: str
    base_url: str
    listings: list[ProductListing] = field(default_factory=list)
    status: str = "ok"  # ok | empty | blocked | error
    error: Optional[str] = None


def parse_inr_price(raw_text: str) -> Optional[int]:
    """Extract an integer INR price from strings like '₹62,999.00' or 'Rs. 64,500'."""
    if not raw_text:
        return None
    # If multiple prices appear (e.g. MRP + sale price), prefer the last/lowest valid price
    matches = _PRICE_RE.findall(raw_text.replace("\xa0", " "))
    candidates: list[int] = []
    for match in matches:
        cleaned = match.replace(",", "").strip()
        if not cleaned:
            continue
        try:
            value = int(float(cleaned))
        except ValueError:
            continue
        if value > 0:
            candidates.append(value)
    if not candidates:
        return None
    # Sale price is typically the smaller positive price when MRP and sale price are both shown
    gpu_candidates = [c for c in candidates if MIN_GPU_PRICE_INR <= c <= MAX_GPU_PRICE_INR]
    if gpu_candidates:
        return min(gpu_candidates)
    return min(candidates)


def is_valid_rtx_5070_gpu(title: str, price_inr: Optional[int]) -> bool:
    """Return True only if the listing looks like an RTX 5070 desktop GPU."""
    if not title or price_inr is None:
        return False
    if not (MIN_GPU_PRICE_INR <= price_inr <= MAX_GPU_PRICE_INR):
        return False

    lower = title.lower()
    if not _RTX_5070_RE.search(lower):
        return False
    if _TI_RE.search(lower):
        return False
    if any(kw in lower for kw in _EXCLUDE_KEYWORDS):
        return False
    return True


def is_cloudflare_challenge(status_code: int, body: str) -> bool:
    """Detect common Cloudflare / WAF challenge responses."""
    if status_code in (403, 429, 503):
        lower = body[:4000].lower()
        if any(
            marker in lower
            for marker in (
                "just a moment",
                "cf-browser-verification",
                "attention required",
                "cloudflare",
                "turnstile",
                "access denied",
            )
        ):
            return True
    return False


async def fetch_text(url: str, timeout_sec: int = 18) -> tuple[int, str]:
    """Fetch a URL using curl_cffi (Chrome TLS impersonation) with aiohttp fallback."""
    try:
        from curl_cffi.requests import AsyncSession  # type: ignore

        async with AsyncSession(impersonate="chrome") as session:
            resp = await session.get(url, headers=DEFAULT_HEADERS, timeout=timeout_sec)
            return resp.status_code, resp.text
    except ImportError:
        pass
    except Exception as exc:
        logger.debug("curl_cffi failed for %s (%s); falling back to aiohttp", url, exc)

    timeout = aiohttp.ClientTimeout(total=timeout_sec)
    async with aiohttp.ClientSession(timeout=timeout, headers=DEFAULT_HEADERS) as session:
        async with session.get(url, allow_redirects=True) as resp:
            text = await resp.text(errors="replace")
            return resp.status, text


def extract_json_ld_products(
    soup: BeautifulSoup, store_name: str, base_url: str
) -> list[ProductListing]:
    """Fallback extractor for pages embedding schema.org Product JSON-LD."""
    listings: list[ProductListing] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue

        items = payload if isinstance(payload, list) else [payload]
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("@type") == "ItemList" and isinstance(item.get("itemListElement"), list):
                for el in item["itemListElement"]:
                    if isinstance(el, dict) and isinstance(el.get("item"), dict):
                        items.append(el["item"])
                continue
            if item.get("@type") != "Product":
                continue

            title = str(item.get("name", "")).strip()
            url = urljoin(base_url, str(item.get("url", "")).strip())
            offers = item.get("offers")
            if isinstance(offers, list) and offers:
                offers = offers[0]
            if not isinstance(offers, dict):
                continue

            availability = str(offers.get("availability", "")).lower()
            in_stock = "outofstock" not in availability and "soldout" not in availability
            price_val = parse_inr_price(str(offers.get("price", "")))
            if in_stock and url and is_valid_rtx_5070_gpu(title, price_val):
                listings.append(
                    ProductListing(
                        store=store_name,
                        title=title,
                        price_inr=price_val,  # type: ignore[arg-type]
                        url=url,
                        in_stock=True,
                    )
                )
    return listings
