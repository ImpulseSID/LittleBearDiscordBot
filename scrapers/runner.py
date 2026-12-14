"""Concurrent runner that aggregates and ranks RTX 5070 listings across all stores."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from .base import ProductListing, StoreResult
from .stores import STORES, scrape_store


@dataclass
class ScrapeSummary:
    top_listings: list[ProductListing]
    all_listings: list[ProductListing]
    store_results: list[StoreResult]


def get_store_names() -> list[str]:
    return [s.name for s in STORES]


async def fetch_all_stores(top_n: int = 5, max_concurrency: int = 4) -> ScrapeSummary:
    """Scrape all configured Indian hardware stores concurrently and return lowest N."""
    semaphore = asyncio.Semaphore(max_concurrency)

    async def _bounded_scrape(store_cfg) -> StoreResult:
        async with semaphore:
            return await scrape_store(store_cfg)

    results = await asyncio.gather(*(_bounded_scrape(s) for s in STORES))

    deduped: dict[tuple[str, str], ProductListing] = {}
    for res in results:
        for item in res.listings:
            key = (item.store, item.url)
            existing = deduped.get(key)
            if existing is None or item.price_inr < existing.price_inr:
                deduped[key] = item

    sorted_listings = sorted(deduped.values(), key=lambda x: x.price_inr)
    return ScrapeSummary(
        top_listings=sorted_listings[:top_n],
        all_listings=sorted_listings,
        store_results=list(results),
    )
