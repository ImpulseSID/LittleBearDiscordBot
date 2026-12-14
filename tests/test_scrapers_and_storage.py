"""Unit tests for scrapers, GPU filtering, and SQLite storage."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scrapers.base import is_valid_rtx_5070_gpu, parse_inr_price
from scrapers.stores import (
    parse_opencart_html,
    parse_shopify_html,
    parse_shopify_suggest_json,
    parse_woocommerce_html,
)
from storage import Storage, validate_time_str


class TestPriceAndFilter(unittest.TestCase):
    def test_parse_inr_price_formats(self) -> None:
        self.assertEqual(parse_inr_price("₹62,999.00"), 62999)
        self.assertEqual(parse_inr_price("Rs. 59,490"), 59490)
        self.assertEqual(parse_inr_price("INR 64500"), 64500)
        # Sale price alongside higher MRP
        self.assertEqual(parse_inr_price("₹74,999 ₹61,999"), 61999)
        self.assertIsNone(parse_inr_price("Out of stock"))

    def test_rtx_5070_filter(self) -> None:
        self.assertTrue(is_valid_rtx_5070_gpu("MSI GeForce RTX 5070 12G Ventus 2X OC", 61999))
        self.assertTrue(is_valid_rtx_5070_gpu("ZOTAC Gaming RTX 5070 Twin Edge", 58999))
        # Reject 5070 Ti, laptops, prebuilts, accessories, and unrealistic prices
        self.assertFalse(is_valid_rtx_5070_gpu("ASUS TUF RTX 5070 Ti 16GB", 84999))
        self.assertFalse(is_valid_rtx_5070_gpu("ASUS ROG Strix RTX 5070 Gaming Laptop", 135000))
        self.assertFalse(is_valid_rtx_5070_gpu("Custom Gaming PC with RTX 5070", 125000))
        self.assertFalse(is_valid_rtx_5070_gpu("EKWB RTX 5070 Waterblock", 18000))
        self.assertFalse(is_valid_rtx_5070_gpu("RTX 5070 Cable Adapter", 1500))


class TestPlatformParsers(unittest.TestCase):
    def test_parse_woocommerce_html(self) -> None:
        html = """
        <ul class="products">
          <li class="product instock">
            <a class="woocommerce-LoopProduct-link" href="/product/rtx-5070-ventus/">
              <h2 class="woocommerce-loop-product__title">MSI RTX 5070 Ventus 2X OC 12GB</h2>
            </a>
            <span class="price"><del>₹72,000</del> <ins><span class="amount">₹61,499</span></ins></span>
          </li>
          <li class="product outofstock">
            <a class="woocommerce-LoopProduct-link" href="/product/rtx-5070-tuf/">
              <h2 class="woocommerce-loop-product__title">ASUS TUF RTX 5070 12GB</h2>
            </a>
            <span class="price"><span class="amount">₹65,000</span></span>
          </li>
          <li class="product instock">
            <a class="woocommerce-LoopProduct-link" href="/product/rtx-5070-ti/">
              <h2 class="woocommerce-loop-product__title">Gigabyte RTX 5070 Ti Eagle</h2>
            </a>
            <span class="price"><span class="amount">₹85,000</span></span>
          </li>
        </ul>
        """
        items = parse_woocommerce_html(html, "PrimeABGB", "https://www.primeabgb.com")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].price_inr, 61499)
        self.assertEqual(items[0].url, "https://www.primeabgb.com/product/rtx-5070-ventus/")

    def test_parse_opencart_html(self) -> None:
        html = """
        <div class="product-layout">
          <div class="product-thumb">
            <div class="caption">
              <h4><a href="https://mdcomputers.in/zotac-rtx-5070.html">ZOTAC RTX 5070 Solid 12GB</a></h4>
              <p class="price"><span class="price-new">₹59,999</span> <span class="price-old">₹68,000</span></p>
            </div>
          </div>
        </div>
        """
        items = parse_opencart_html(html, "MDComputers", "https://mdcomputers.in")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].price_inr, 59999)
        self.assertEqual(items[0].store, "MDComputers")

    def test_parse_shopify_suggest_json(self) -> None:
        payload = json.dumps(
            {
                "resources": {
                    "results": {
                        "products": [
                            {
                                "title": "Gigabyte RTX 5070 Windforce OC 12GB",
                                "url": "/products/gigabyte-rtx-5070?variant=123",
                                "price": "60499.00",
                                "available": True,
                            },
                            {
                                "title": "Inno3D RTX 5070 Twin X2",
                                "url": "/products/inno3d-rtx-5070",
                                "price": "57999.00",
                                "available": False,
                            },
                        ]
                    }
                }
            }
        )
        items = parse_shopify_suggest_json(payload, "EliteHubs", "https://elitehubs.com")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].price_inr, 60499)
        self.assertEqual(items[0].url, "https://elitehubs.com/products/gigabyte-rtx-5070")

    def test_parse_shopify_html(self) -> None:
        html = """
        <div class="product-card">
          <a class="product-card__title" href="/products/asus-prime-rtx-5070?ref=search">
            ASUS Prime RTX 5070 12GB
          </a>
          <span class="price-item--sale">₹63,500</span>
        </div>
        """
        items = parse_shopify_html(html, "Vishal Peripherals", "https://www.vishalperipherals.com")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].price_inr, 63500)


class TestStorage(unittest.TestCase):
    def test_time_validation(self) -> None:
        self.assertEqual(validate_time_str(" 09:05 "), "09:05")
        self.assertEqual(validate_time_str("23:59"), "23:59")
        with self.assertRaises(ValueError):
            validate_time_str("24:00")
        with self.assertRaises(ValueError):
            validate_time_str("9:00")

    def test_guild_config_and_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Storage(Path(tmp) / "test.db")
            cfg = db.get_guild_config(12345)
            self.assertIsNone(cfg.channel_id)
            cfg.channel_id = 999
            cfg.time_1 = "10:00"
            cfg.time_2 = "22:00"
            cfg.alert_price = 60000
            db.upsert_guild_config(cfg)

            loaded = db.get_guild_config(12345)
            self.assertEqual(loaded.channel_id, 999)
            self.assertEqual(loaded.time_1, "10:00")
            self.assertEqual(loaded.alert_price, 60000)

            db.mark_slot_posted(12345, 1, "2026-12-15")
            loaded2 = db.get_guild_config(12345)
            self.assertEqual(loaded2.last_posted_slot_1, "2026-12-15")

            db.record_prices(
                [
                    ("MDComputers", "ZOTAC RTX 5070", 59999, "https://mdcomputers.in/1"),
                    ("PrimeABGB", "MSI RTX 5070", 61499, "https://primeabgb.com/2"),
                ]
            )
            lowest = db.get_lowest_ever()
            self.assertIsNotNone(lowest)
            self.assertEqual(lowest.price_inr, 59999)  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()
