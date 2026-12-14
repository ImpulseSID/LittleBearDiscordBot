"""Store definitions and platform parsers for popular Indian PC hardware retailers."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .base import (
    ProductListing,
    StoreResult,
    extract_json_ld_products,
    fetch_text,
    is_cloudflare_challenge,
    is_valid_rtx_5070_gpu,
    parse_inr_price,
)

logger = logging.getLogger(__name__)

_OUT_OF_STOCK_MARKERS = (
    "out of stock",
    "sold out",
    "currently unavailable",
    "notify me",
    "out-of-stock",
    "outofstock",
)


@dataclass(frozen=True)
class StoreConfig:
    name: str
    base_url: str
    search_url: str
    platform: str  # woocommerce | opencart | shopify
    fallback_search_url: str | None = None


STORES: list[StoreConfig] = [
    StoreConfig(
        name="MDComputers",
        base_url="https://mdcomputers.in",
        search_url="https://mdcomputers.in/index.php?route=product/search&search=RTX+5070",
        platform="opencart",
    ),
    StoreConfig(
        name="Vedant Computers",
        base_url="https://www.vedantcomputers.com",
        search_url="https://www.vedantcomputers.com/index.php?route=product/search&search=RTX%205070",
        platform="opencart",
    ),
    StoreConfig(
        name="PrimeABGB",
        base_url="https://www.primeabgb.com",
        search_url="https://www.primeabgb.com/?s=RTX+5070&post_type=product",
        platform="woocommerce",
    ),
    StoreConfig(
        name="EliteHubs",
        base_url="https://elitehubs.com",
        search_url="https://elitehubs.com/search/suggest.json?q=RTX+5070&resources[type]=product",
        fallback_search_url="https://elitehubs.com/search?q=RTX+5070&type=product",
        platform="shopify",
    ),
    StoreConfig(
        name="PCStudio",
        base_url="https://www.pcstudio.in",
        search_url="https://www.pcstudio.in/?s=RTX+5070&post_type=product",
        platform="woocommerce",
    ),
    StoreConfig(
        name="Clarion Computers",
        base_url="https://www.clarioncomputers.in",
        search_url="https://www.clarioncomputers.in/?s=RTX+5070&post_type=product",
        platform="woocommerce",
    ),
    StoreConfig(
        name="Vishal Peripherals",
        base_url="https://www.vishalperipherals.com",
        search_url="https://www.vishalperipherals.com/search/suggest.json?q=RTX+5070&resources[type]=product",
        fallback_search_url="https://www.vishalperipherals.com/search?q=RTX+5070&type=product",
        platform="shopify",
    ),
    StoreConfig(
        name="ModxComputers",
        base_url="https://modxcomputers.com",
        search_url="https://modxcomputers.com/?s=RTX+5070&post_type=product",
        platform="woocommerce",
    ),
    StoreConfig(
        name="Computech Store",
        base_url="https://computechstore.in",
        search_url="https://computechstore.in/?s=RTX+5070&post_type=product",
        platform="woocommerce",
    ),
    StoreConfig(
        name="SCL Gaming",
        base_url="https://sclgaming.in",
        search_url="https://sclgaming.in/?s=RTX+5070&post_type=product",
        platform="woocommerce",
    ),
]


def _card_is_in_stock(card: Tag) -> bool:
    classes = " ".join(card.get("class", [])).lower()
    if "outofstock" in classes or "out-of-stock" in classes or "sold-out" in classes:
        return False
    text = card.get_text(" ", strip=True).lower()
    return not any(marker in text for marker in _OUT_OF_STOCK_MARKERS)


def _extract_price_from_card(card: Tag, selectors: tuple[str, ...]) -> int | None:
    # Prefer sale/discounted price (`<ins>`) if present in WooCommerce cards
    ins_tag = card.select_one("ins .amount, ins")
    if ins_tag:
        parsed = parse_inr_price(ins_tag.get_text(" ", strip=True))
        if parsed is not None:
            return parsed

    for sel in selectors:
        el = card.select_one(sel)
        if el:
            parsed = parse_inr_price(el.get_text(" ", strip=True))
            if parsed is not None:
                return parsed
    return None


def parse_woocommerce_html(html: str, store_name: str, base_url: str) -> list[ProductListing]:
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select(
        "ul.products li.product, .products .product-grid-item, .products .wd-product, .products .product-small"
    )
    listings: list[ProductListing] = []
    for card in cards:
        if not _card_is_in_stock(card):
            continue
        title_el = card.select_one(
            ".woocommerce-loop-product__title, .wd-entities-title a, .name a, h2 a, h3 a, .product-title a"
        )
        link_el = card.select_one(
            "a.woocommerce-LoopProduct-link, .wd-entities-title a, .product-title a, h2 a, h3 a, a[href]"
        )
        if not title_el or not link_el:
            continue

        title = title_el.get_text(" ", strip=True)
        href = link_el.get("href")
        if not href:
            continue
        url = urljoin(base_url, str(href))
        price = _extract_price_from_card(
            card,
            (".price .woocommerce-Price-amount", ".price", ".woocommerce-Price-amount"),
        )
        if is_valid_rtx_5070_gpu(title, price):
            listings.append(
                ProductListing(store=store_name, title=title, price_inr=price, url=url)  # type: ignore[arg-type]
            )

    if not listings:
        listings = extract_json_ld_products(soup, store_name, base_url)
    return listings


def parse_opencart_html(html: str, store_name: str, base_url: str) -> list[ProductListing]:
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select(".product-layout")
    if not cards:
        cards = soup.select(".product-thumb, .product-item, .product-grid")
    listings: list[ProductListing] = []
    for card in cards:
        if not _card_is_in_stock(card):
            continue
        link_el = card.select_one(
            ".caption h4 a, .name a, .product-title a, h4 a, .caption a[href]"
        )
        if not link_el:
            continue
        title = link_el.get_text(" ", strip=True)
        href = link_el.get("href")
        if not href:
            continue
        url = urljoin(base_url, str(href))
        price = _extract_price_from_card(
            card,
            (".price-new", ".price", ".product-price"),
        )
        if is_valid_rtx_5070_gpu(title, price):
            listings.append(
                ProductListing(store=store_name, title=title, price_inr=price, url=url)  # type: ignore[arg-type]
            )

    if not listings:
        listings = extract_json_ld_products(soup, store_name, base_url)
    return listings


def parse_shopify_suggest_json(
    payload_text: str, store_name: str, base_url: str
) -> list[ProductListing]:
    data = json.loads(payload_text)
    products = (
        data.get("resources", {}).get("results", {}).get("products", [])
        if isinstance(data, dict)
        else []
    )
    listings: list[ProductListing] = []
    for item in products:
        if not isinstance(item, dict):
            continue
        if item.get("available") is False:
            continue
        title = str(item.get("title", "")).strip()
        raw_url = str(item.get("url", "")).strip()
        if not raw_url:
            continue
        url = urljoin(base_url, raw_url.split("?")[0])
        price = parse_inr_price(str(item.get("price", "")))
        if is_valid_rtx_5070_gpu(title, price):
            listings.append(
                ProductListing(store=store_name, title=title, price_inr=price, url=url)  # type: ignore[arg-type]
            )
    return listings


def parse_shopify_html(html: str, store_name: str, base_url: str) -> list[ProductListing]:
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select(".product-card, .grid-product, .card-wrapper, .product-item")
    listings: list[ProductListing] = []
    for card in cards:
        if not _card_is_in_stock(card):
            continue
        link_el = card.select_one(
            ".card__heading a, .product-card__title a, .grid-product__title a, a.full-unstyled-link, a[href*='/products/']"
        )
        if not link_el:
            continue
        title = link_el.get_text(" ", strip=True)
        href = link_el.get("href")
        if not href:
            continue
        url = urljoin(base_url, str(href).split("?")[0])
        price = _extract_price_from_card(
            card,
            (".price-item--sale", ".price-item--regular", ".price", ".money"),
        )
        if is_valid_rtx_5070_gpu(title, price):
            listings.append(
                ProductListing(store=store_name, title=title, price_inr=price, url=url)  # type: ignore[arg-type]
            )

    if not listings:
        listings = extract_json_ld_products(soup, store_name, base_url)
    return listings


_HTML_PARSERS: dict[str, Callable[[str, str, str], list[ProductListing]]] = {
    "woocommerce": parse_woocommerce_html,
    "opencart": parse_opencart_html,
    "shopify": parse_shopify_html,
}


async def scrape_store(store: StoreConfig) -> StoreResult:
    """Fetch and parse RTX 5070 listings from a single store."""
    try:
        status_code, body = await fetch_text(store.search_url)
        if is_cloudflare_challenge(status_code, body):
            return StoreResult(
                store=store.name,
                base_url=store.base_url,
                status="blocked",
                error=f"HTTP {status_code} (Cloudflare/WAF challenge)",
            )
        if status_code >= 400:
            return StoreResult(
                store=store.name,
                base_url=store.base_url,
                status="error",
                error=f"HTTP {status_code}",
            )

        listings: list[ProductListing] = []
        if store.platform == "shopify":
            try:
                listings = parse_shopify_suggest_json(body, store.name, store.base_url)
            except (json.JSONDecodeError, ValueError):
                listings = []

            if not listings and store.fallback_search_url:
                fb_status, fb_body = await fetch_text(store.fallback_search_url)
                if is_cloudflare_challenge(fb_status, fb_body):
                    return StoreResult(
                        store=store.name,
                        base_url=store.base_url,
                        status="blocked",
                        error=f"HTTP {fb_status} (Cloudflare/WAF challenge)",
                    )
                if fb_status < 400:
                    listings = parse_shopify_html(fb_body, store.name, store.base_url)
        else:
            parser = _HTML_PARSERS[store.platform]
            listings = parser(body, store.name, store.base_url)

        return StoreResult(
            store=store.name,
            base_url=store.base_url,
            listings=listings,
            status="ok" if listings else "empty",
        )
    except Exception as exc:
        logger.warning("Scrape failed for %s: %s", store.name, exc)
        return StoreResult(
            store=store.name,
            base_url=store.base_url,
            status="error",
            error=str(exc),
        )
