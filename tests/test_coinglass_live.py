import asyncio
import io
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

import x_kol_daily as market


LIQUIDATION = {
    "current_price": 80000,
    "long_points": [{"price": 79000, "intensity": 200}],
    "short_points": [{"price": 81000, "intensity": 100}],
}
RATIO = {"long_users": 71507, "short_users": 24211, "ratio": 2.9535}
DOMINANCE = {"dominance": "59.94%", "dominance_change": "+0.20%"}
BALANCE = {
    "balance": "2,580,736.30",
    "balance_change_24h": "0.00",
    "balance_change_7d": "-18,382.30",
    "balance_change_30d": "-24,816.84",
}


class Page:
    def __init__(self, frames):
        self.frames = frames
        self.reads = 0
        self.closed = False

    async def goto(self, url, **kwargs):
        self.url = url

    async def evaluate(self, script):
        frame = self.frames[min(self.reads, len(self.frames) - 1)]
        self.reads += 1
        if isinstance(frame, Exception):
            raise frame
        return frame

    async def wait_for_timeout(self, milliseconds):
        await asyncio.sleep(0)

    async def close(self):
        self.closed = True


class CoinGlassLiveTests(unittest.TestCase):
    def test_market_header_can_load_before_dominance(self):
        snapshot, pages = self.collect([
            [LIQUIDATION], [RATIO],
            [{"dominance": "", "derivatives_volume": "$129,705,087,114", "open_interest": "$92,280,728,185"},
             DOMINANCE | {"liquidations": "$208,098,860"}],
            [BALANCE],
        ])
        self.assertEqual(pages[2].reads, 2)
        self.assertEqual(snapshot["market_structure"]["derivatives_volume"], 129705087114)
        self.assertEqual(snapshot["market_structure"]["liquidations"], 208098860)
        self.assertEqual(snapshot["market_structure"]["btc_dominance"], 59.94)

    def test_header_amounts_and_partial_balance(self):
        structure = market.normalize_coinglass_market_structure(DOMINANCE | {
            "derivatives_volume": "$129,705,087,114", "open_interest": "$92.28B",
            "liquidations": "$2.08亿",
        })
        self.assertEqual(structure["derivatives_volume"], 129705087114)
        self.assertEqual(structure["open_interest"], 92280000000)
        self.assertEqual(structure["liquidations"], 208000000)
        for raw in ("--", None, "NaN"):
            data = market.normalize_coinglass_market_structure(BALANCE | {"balance_change_30d": raw})
            self.assertNotIn("exchange_balance_change_30d", data)
            self.assertEqual(data["exchange_balance"], 2580736.30)

    def test_partial_snapshot_logs_failed_section_without_discarding_live_fields(self):
        snapshot = {"current_price": 80000, "_partial_errors": ["long_short_ratio:ValueError: timeout"]}
        with (
            patch.object(market, "fetch_coinglass_live", return_value=snapshot) as live,
            redirect_stderr(io.StringIO()) as stderr,
        ):
            self.assertEqual(market.fetch_coinglass_snapshot()["current_price"], 80000)
        self.assertIn("long_short_ratio:ValueError: timeout", stderr.getvalue())
        live.assert_called_once()

    def collect(self, frames):
        pages = [Page(items) for items in frames]
        pending = iter(pages)

        async def new_page():
            return next(pending)

        async def noop(*args, **kwargs):
            pass

        context = SimpleNamespace(new_page=new_page, route=noop, close=noop)

        async def new_context(**kwargs):
            return context

        browser = SimpleNamespace(version="140.0", new_context=new_context, close=noop)

        async def launch(**kwargs):
            return browser

        class Playwright:
            async def __aenter__(self):
                return SimpleNamespace(chromium=SimpleNamespace(launch=launch))

            async def __aexit__(self, *args):
                pass

        with (
            patch("playwright.async_api.async_playwright", return_value=Playwright()),
            patch.object(market, "cleanup_chromium_debug_log"),
            patch.object(market, "COINGLASS_PAGE_WAIT_SECONDS", 0.05),
        ):
            snapshot = market.fetch_coinglass_live()
        self.assertTrue(all(page.closed for page in pages))
        return snapshot, pages

    def test_waits_for_complete_ratio_instead_of_accepting_first_loaded_count(self):
        snapshot, pages = self.collect([
            [LIQUIDATION],
            [{"long_users": 71507, "short_users": None, "ratio": None}, RATIO],
            [DOMINANCE],
            [BALANCE],
        ])
        self.assertEqual(snapshot["long_short_ratio"], {
            "interval": "day", "long_users": 71507, "short_users": 24211, "ratio": 2.9535,
        })
        self.assertGreaterEqual(pages[1].reads, 2)

    def test_invalid_ratio_does_not_discard_live_balance_dominance_or_liquidations(self):
        snapshot, _ = self.collect([
            [LIQUIDATION], [{"long_users": 71507}], [DOMINANCE], [BALANCE],
        ])
        self.assertEqual(snapshot["current_price"], 80000)
        self.assertEqual(snapshot["market_structure"]["btc_dominance"], 59.94)
        self.assertEqual(snapshot["market_structure"]["exchange_balance"], 2580736.30)
        self.assertNotIn("long_short_ratio", snapshot)

    def test_balance_updates_even_when_dominance_is_invalid(self):
        snapshot, _ = self.collect([
            [LIQUIDATION], [RATIO], [{"dominance": "loading"}], [BALANCE],
        ])
        self.assertEqual(snapshot["market_structure"]["exchange_balance"], 2580736.30)
        self.assertNotIn("btc_dominance", snapshot["market_structure"])

    def test_dominance_updates_even_when_balance_is_invalid(self):
        snapshot, _ = self.collect([
            [LIQUIDATION], [RATIO], [DOMINANCE], [{"balance": "loading"}],
        ])
        self.assertEqual(snapshot["market_structure"]["btc_dominance"], 59.94)
        self.assertNotIn("exchange_balance", snapshot["market_structure"])

    def test_waits_for_both_liquidation_sides(self):
        snapshot, pages = self.collect([
            [LIQUIDATION | {"short_points": []}, LIQUIDATION],
            [RATIO], [DOMINANCE], [BALANCE],
        ])
        self.assertEqual(snapshot["short_levels"][0]["price"], 81000)
        self.assertGreaterEqual(pages[0].reads, 2)


if __name__ == "__main__":
    unittest.main()
