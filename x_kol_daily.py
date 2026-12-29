#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import email.utils
import hashlib
import http.client
import json
import math
import os
import re
import socket
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
KOLS_FILE = ROOT / "kols.txt"
REPORT_DIR = ROOT / "reports"
STATE_DIR = ROOT / "state"
CACHE_DIR = ROOT / "cache"
TRANSLATION_CACHE = CACHE_DIR / "translations.json"
TWEET_STORE = CACHE_DIR / "tweets.json"
SENT_STATE = CACHE_DIR / "sent.json"
MARKET_STATE = CACHE_DIR / "market.json"
US_MACRO_STATE = CACHE_DIR / "us_macro_calendar.json"
TELEGRAM_MESSAGE_LIMIT = 3900
TELEGRAM_SECTION_SEPARATOR_WIDTH = 20
TELEGRAM_SECTION_SEPARATOR = "━" * TELEGRAM_SECTION_SEPARATOR_WIDTH
TELEGRAM_VISUAL_GAP = "\u200b"
TELEGRAM_SEND_RETRIES = 3
TELEGRAM_RETRY_BASE_SECONDS = 2.0
TELEGRAM_RETRY_MAX_SECONDS = 120.0
TELEGRAM_RETRYABLE_HTTP_CODES = frozenset({429})
STABLECOIN_API_URL = "https://stablecoins.llama.fi/stablecoins?includePrices=true"
ETHEREUM_STAKING_URL = "https://www.validatorqueue.com/"
COINGECKO_PRICES_URL = (
    "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum"
    "&vs_currencies=usd&include_24hr_change=true&include_last_updated_at=true"
)
COINGECKO_MARKET_CHART_URL = (
    "https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart"
    "?vs_currency=usd&days=2"
)
COINGECKO_GLOBAL_URL = "https://api.coingecko.com/api/v3/global"
COINPAPRIKA_GLOBAL_URL = "https://api.coinpaprika.com/v1/global"
COINGECKO_DERIVATIVES_URL = "https://api.coingecko.com/api/v3/derivatives"
COIN_METRICS_ASSET_METRICS_URL = (
    "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
)
DEFILLAMA_DEX_VOLUME_URL = (
    "https://api.llama.fi/overview/dexs"
    "?excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true"
)
COINGLASS_HYPERLIQUID_LIQUIDATION_URL = (
    "https://www.coinglass.com/zh/hyperliquid-liquidation-map"
)
COINGLASS_HYPERLIQUID_LONG_SHORT_RATIO_URL = (
    "https://www.coinglass.com/zh/pro/futures/hyperliquid-long-short-ratio"
)
COINGLASS_MARKET_OVERVIEW_URL = "https://www.coinglass.com/zh"
COINGLASS_BALANCE_URL = "https://www.coinglass.com/zh/Balance"
FARSIDE_BITCOIN_ETF_FLOW_URL = "https://farside.co.uk/bitcoin-etf-flow-all-data/"
FARSIDE_ETHEREUM_ETF_FLOW_URL = "https://farside.co.uk/ethereum-etf-flow-all-data/"
US_TREASURY_DEBT_URL = (
    "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/"
    "v2/accounting/od/debt_to_penny"
    "?fields=record_date,tot_pub_debt_out_amt&sort=-record_date&format=json"
    "&page%5Bnumber%5D=1&page%5Bsize%5D=2"
)
US_TREASURY_YIELD_URL = "https://home.treasury.gov/api/rates/current.json"
US_TREASURY_YIELD_MAX_AGE_DAYS = 7
BLS_RELEASE_SCHEDULE_URL = "https://www.bls.gov/schedule/{year}/home.htm"
FOMC_CALENDAR_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
BLS_MACRO_RELEASE_FALLBACKS = {
    2026: {
        "非农": ((9, 4, 8, 30), (10, 2, 8, 30), (11, 6, 8, 30), (12, 4, 8, 30)),
        "CPI": ((9, 11, 8, 30), (10, 14, 8, 30), (11, 10, 8, 30), (12, 10, 8, 30)),
    },
    # BLS January 2027 release calendar. Times are U.S. Eastern.
    2027: {
        "非农": ((1, 8, 8, 30),),
        "CPI": ((1, 13, 8, 30),),
    },
}
US_MACRO_CALENDAR_LABELS = frozenset({"非农", "CPI", "美联储决议"})
US_MACRO_CALENDAR_DISPLAY_LABELS = {"非农": "非农/失业率"}
US_MACRO_CALENDAR_CACHE_VERSION = 3
US_MACRO_CALENDAR_CACHE_TTL_SECONDS = 24 * 60 * 60
US_MACRO_CALENDAR_FAILURE_COOLDOWN_SECONDS = 30 * 60
STRATEGY_PURCHASES_URL = "https://www.strategy.com/purchases"
STRATEGY_SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK0001050446.json"
STRATEGY_SEC_ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/1050446"
BITMINE_INVESTOR_RELATIONS_URL = "https://www.bitminetech.io/investor-relations"
BITMINE_SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK0001829311.json"
BITMINE_SEC_ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/1829311"
SEC_USER_AGENT = "x-kol-watch/1.0 (contact@example.com)"
STABLECOIN_TIMEOUT_SECONDS = 15
MARKET_HTTP_RETRIES = 2
MARKET_RETRY_BASE_SECONDS = 2.0
GLOBAL_VOLUME_MAX_MARKET_CAP_RATIO = 5.0
GLOBAL_VOLUME_MAX_AGE_SECONDS = 3600
STRATEGY_BTC_CACHE_VERSION = 2
# Migration seed for caches created before Strategy had its own record.
STRATEGY_BTC_LAST_VALID = {
    "record_date": "2026-08-31",
    "holdings_as_of": "2026-08-31",
    "verified_date": "2026-09-05",
    "holdings": 845050,
    "change": 4603,
    "average_price": 75412.0,
    "total_cost_millions": 63727.0,
}
MARKET_SNAPSHOT_RETENTION_DAYS = 8
ETH_STAKING_UNCHANGED_WARNING_SECONDS = 3 * 24 * 60 * 60
COINGLASS_PAGE_WAIT_SECONDS = 20
COINGLASS_LIVE_RETRIES = 1
SPOT_ETF_FLOW_DISPLAY_DAYS = 3
SPOT_ETF_FLOW_SUMMARY_DAYS = 5
MIN_SCROLL_ROUNDS = 3
PAGE_RENDER_ERROR = "X page did not render its main content"
X_RATE_LIMIT_ERROR = "X returned an error or rate-limit page"
X_AUTHENTICATION_REQUIRED_ERROR = "X authentication required"
X_VERIFICATION_REQUIRED_ERROR = "X verification required"
X_SCAN_STOP_ERRORS = (
    X_AUTHENTICATION_REQUIRED_ERROR,
    X_VERIFICATION_REQUIRED_ERROR,
    X_RATE_LIMIT_ERROR,
)
RECOVERABLE_X_PAGE_ERRORS = (
    PAGE_RENDER_ERROR,
    X_RATE_LIMIT_ERROR,
    X_AUTHENTICATION_REQUIRED_ERROR,
)
ACCOUNT_UNAVAILABLE_ERROR = "X account unavailable"
GLOBAL_PAGE_DEFERRED_ERROR = "X scan deferred after global page failure"
GLOBAL_PAGE_FAILURE_STREAK = 2
SEARCH_FALLBACK_TOTAL_BUDGET_SECONDS = 180.0
MAX_PLANNED_X_PAGE_LOADS_PER_RUN = 88
MAX_SEARCH_FALLBACK_SCROLLS = 2
# Keep the fast readiness polling introduced after 08-22, but require a short
# settle window so a partially mounted X page is not scraped too early.
X_PAGE_MIN_SETTLE_MS = 1200
X_SCROLL_MIN_SETTLE_MS = 250
RENAME_STATUS_CANDIDATES = 3
UNAVAILABLE_REMOVAL_DAYS = 7
UNAVAILABLE_RECHECK_INTERVAL_DAYS = 7
TRANSLATION_RETRIES = 1
TRANSLATION_HTTP_TIMEOUT_SECONDS = 12
TRANSLATION_WORKERS = 2
TRANSLATION_TOTAL_BUDGET_SECONDS = 120.0
PUBLIC_DELIVERY_TRANSLATION_BUDGET_SECONDS = 15 * 60
TRANSLATION_BATCH_PAUSE_SECONDS = 0.25
LEGACY_TRANSLATION_LIMIT = 4500
TRANSLATION_VERSION = 5
# Keep the encoded GET request below Google's practical URL limit.
TRANSLATION_CHUNK_LIMIT = 1600
CN_TZ = dt.timezone(dt.timedelta(hours=8))


class RecoveryBudgetExceeded(RuntimeError):
    pass


class XScanInterrupted(RuntimeError):
    def __init__(
        self,
        reason: str,
        results: list[dict[str, Any]],
        *,
        phase: str,
        handle: str = "",
        diagnostics: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(reason)
        self.results = list(results)
        self.handle = handle
        self.diagnostics = diagnostics or {}
        self.phase = str(self.diagnostics.get("page_health", {}).get("phase") or phase)


class RecoveryBudget:
    def __init__(self, limit_seconds: float) -> None:
        self.limit_seconds = max(0.0, float(limit_seconds))
        self.started_at_monotonic = time.monotonic()

    @property
    def spent_seconds(self) -> float:
        return min(
            self.limit_seconds,
            max(0.0, time.monotonic() - self.started_at_monotonic),
        )

    @property
    def remaining_seconds(self) -> float:
        return max(0.0, self.limit_seconds - self.spent_seconds)

    def deadline(self) -> float:
        remaining = self.remaining_seconds
        if remaining <= 0:
            raise RecoveryBudgetExceeded("X recovery budget exhausted")
        return self.started_at_monotonic + self.limit_seconds


class TelegramIPv4HTTPSConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        if self._tunnel_host:
            return super().connect()
        # Only this phase is known to precede the HTTP request. A reset while
        # writing the POST or reading its reply must not replay the message.
        for attempt in range(3):
            try:
                self._connect_ipv4()
                return
            except (ConnectionResetError, ConnectionAbortedError, ConnectionRefusedError, TimeoutError) as exc:
                if attempt == 2:
                    raise
                delay = TELEGRAM_RETRY_BASE_SECONDS * (2 ** attempt)
                print(f"[telegram-connect] {type(exc).__name__} retry={attempt+1}/2 wait={delay:g}s",
                      file=sys.stderr, flush=True)
                time.sleep(delay)

    def _connect_ipv4(self) -> None:
        addresses = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)
        last_error: OSError | None = None
        for _, _, _, _, sockaddr in addresses:
            sock = None
            try:
                sock = socket.create_connection(sockaddr, self.timeout, source_address=self.source_address)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError as exc:
                last_error = exc
                if sock is not None:
                    sock.close()
        if last_error is not None:
            raise last_error
        raise OSError(f"no IPv4 address for {self.host}")


class TelegramIPv4HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(
            TelegramIPv4HTTPSConnection,
            req,
            context=self._context,
        )


TELEGRAM_OPENER = urllib.request.build_opener(TelegramIPv4HTTPSHandler())


class NextDataParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.in_next_data = False
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script" and dict(attrs).get("id") == "__NEXT_DATA__":
            self.in_next_data = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self.in_next_data:
            self.in_next_data = False

    def handle_data(self, data: str) -> None:
        if self.in_next_data:
            self.chunks.append(data)


class HTMLTextLinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.text_parts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.current_href = ""
        self.current_link_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.current_href = str(dict(attrs).get("href") or "")
            self.current_link_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.current_href:
            link_text = " ".join("".join(self.current_link_parts).split())
            self.links.append((link_text, self.current_href))
            self.current_href = ""
            self.current_link_parts = []

    def handle_data(self, data: str) -> None:
        self.text_parts.append(data)
        if self.current_href:
            self.current_link_parts.append(data)

    def text(self) -> str:
        return " ".join("".join(self.text_parts).split())


class HTMLTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self.current_table: list[list[str]] | None = None
        self.current_row: list[str] | None = None
        self.current_cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table" and self.current_table is None:
            self.current_table = []
        elif tag == "tr" and self.current_table is not None:
            self.current_row = []
        elif tag in {"th", "td"} and self.current_row is not None:
            self.current_cell = []
        elif tag == "br" and self.current_cell is not None:
            self.current_cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"th", "td"} and self.current_cell is not None:
            if self.current_row is not None:
                self.current_row.append(" ".join("".join(self.current_cell).split()))
            self.current_cell = None
        elif tag == "tr" and self.current_row is not None:
            if self.current_table is not None and self.current_row:
                self.current_table.append(self.current_row)
            self.current_row = None
        elif tag == "table" and self.current_table is not None:
            if self.current_table:
                self.tables.append(self.current_table)
            self.current_table = None

    def handle_data(self, data: str) -> None:
        if self.current_cell is not None:
            self.current_cell.append(data)


def cn_now() -> dt.datetime:
    return dt.datetime.now(CN_TZ)


def fetch_market_json(url: str) -> Any:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "x-kol-watch"},
    )
    for attempt in range(MARKET_HTTP_RETRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=STABLECOIN_TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt >= MARKET_HTTP_RETRIES:
                raise
            retry_after = None
            if exc.headers is not None:
                raw_retry_after = exc.headers.get("Retry-After")
                try:
                    retry_after = float(raw_retry_after)
                except (TypeError, ValueError):
                    retry_after = None
            delay = max(
                retry_after or 0.0,
                MARKET_RETRY_BASE_SECONDS * (2**attempt),
            )
            print(
                f"[market-rate-limit] retry {attempt + 1}/{MARKET_HTTP_RETRIES} "
                f"after {delay:.1f}s: {urllib.parse.urlsplit(url).netloc}",
                file=sys.stderr,
            )
            time.sleep(delay)


def fetch_stablecoin_supply() -> dict[str, dict[str, float]]:
    payload = fetch_market_json(STABLECOIN_API_URL)
    assets = payload.get("peggedAssets", [])
    by_symbol = {
        str(asset.get("symbol") or "").upper(): asset
        for asset in assets
        if isinstance(asset, dict)
    }
    result: dict[str, dict[str, float]] = {}
    for symbol in ("USDT", "USDC"):
        asset = by_symbol.get(symbol, {})
        try:
            current = float(asset.get("circulating", {}).get("peggedUSD"))
            previous = float(asset.get("circulatingPrevDay", {}).get("peggedUSD"))
        except (AttributeError, TypeError, ValueError):
            continue
        if not all(math.isfinite(n) and n > 0 for n in (current, previous)):
            continue
        chain_deltas: dict[str, float] = {}
        chain_circulating = asset.get("chainCirculating", {})
        if isinstance(chain_circulating, dict):
            for chain, item in chain_circulating.items():
                if not isinstance(item, dict):
                    continue
                try:
                    chain_current = float(item.get("current", {}).get("peggedUSD"))
                    chain_previous = float(item.get("circulatingPrevDay", {}).get("peggedUSD"))
                except (AttributeError, TypeError, ValueError):
                    continue
                if math.isfinite(chain_current) and math.isfinite(chain_previous):
                    chain_deltas[str(chain)] = chain_current - chain_previous
        result[symbol] = {
            "current": current,
            "delta": current - previous,
            "chain_deltas": chain_deltas,
        }
    return result


def fetch_eth_staking_metrics() -> dict[str, Any]:
    page = fetch_market_html(ETHEREUM_STAKING_URL)
    timestamp = re.search(r"""data-last-updated=["']([\d.]+)["']""", page)
    parser = HTMLTextLinkParser()
    parser.feed(page)
    stats = re.search(
        r"Staked ETH:\s*([\d.]+)M\s*\(([\d.]+)%\)\s*APR:\s*([\d.]+)%",
        parser.text(),
    )
    if not timestamp or not stats:
        raise ValueError("missing Validator Queue network data")
    updated = float(timestamp[1])
    if not -300 <= cn_now().timestamp() - updated <= 86400:
        raise ValueError("stale or future Validator Queue data")
    millions, percent, apr = map(float, stats.groups())
    if not (0 < millions < 150 and 0 < percent <= 100 and 0 <= apr <= 100):
        raise ValueError("invalid Validator Queue data")
    return {
        "total": millions * 1e6, "percent": percent, "apr": apr,
        "source_updated_at": dt.datetime.fromtimestamp(updated, CN_TZ),
    }


def fetch_us_treasury_debt() -> dict[str, Any]:
    payload = fetch_market_json(US_TREASURY_DEBT_URL)
    rows = payload.get("data", [])
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("missing US Treasury debt records")
    current_row, previous_row = rows[:2]
    try:
        current = float(current_row["tot_pub_debt_out_amt"])
        previous = float(previous_row["tot_pub_debt_out_amt"])
        record_date = dt.date.fromisoformat(str(current_row["record_date"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("invalid US Treasury debt record") from exc
    if not math.isfinite(current) or not math.isfinite(previous) or current <= 0 or previous <= 0:
        raise ValueError("out-of-range US Treasury debt record")
    return {
        "current": current,
        "delta": current - previous,
        "record_date": record_date,
    }


def fetch_us_treasury_yields() -> dict[str, Any]:
    payload = fetch_market_json(US_TREASURY_YIELD_URL)
    if (
        not isinstance(payload, dict)
        or payload.get("render_mode") != "rates"
        or payload.get("complete") is not True
        or not isinstance(rates := payload.get("rates"), dict)
    ):
        raise ValueError("incomplete US Treasury yield feed")
    try:
        record_date = dt.date.fromisoformat(payload["effective_date"])
        yields = {
            f"{year}y": float(raw)
            for year in (2, 5, 10, 30)
            if type(raw := rates.get(f"{year}_yr")) in (str, int, float)
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("invalid US Treasury yield feed") from exc
    if not 0 <= (cn_now().date() - record_date).days <= US_TREASURY_YIELD_MAX_AGE_DAYS:
        raise ValueError("stale or future US Treasury yield date")
    if len(yields) != 4 or not all(math.isfinite(value) and 0 <= value <= 100 for value in yields.values()):
        raise ValueError("missing or invalid US Treasury yields")
    return {"record_date": record_date, **yields}


def us_eastern_release_time(release_date: dt.date, hour: int, minute: int) -> dt.datetime:
    first_march = dt.date(release_date.year, 3, 1)
    second_sunday_march = first_march + dt.timedelta(
        days=(6 - first_march.weekday()) % 7 + 7
    )
    first_november = dt.date(release_date.year, 11, 1)
    first_sunday_november = first_november + dt.timedelta(
        days=(6 - first_november.weekday()) % 7
    )
    offset_hours = -4 if second_sunday_march <= release_date < first_sunday_november else -5
    eastern = dt.timezone(dt.timedelta(hours=offset_hours))
    return dt.datetime.combine(
        release_date,
        dt.time(hour, minute),
        tzinfo=eastern,
    ).astimezone(CN_TZ)


def parse_bls_macro_schedule(page: str, now: dt.datetime) -> dict[str, dt.datetime]:
    parser = HTMLTableParser()
    parser.feed(page)
    release_names = {
        "Consumer Price Index": "CPI",
        "Employment Situation": "非农",
    }
    month_numbers = {
        name: number
        for number, name in enumerate((
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ), 1)
    }
    upcoming: dict[str, dt.datetime] = {}
    for table in parser.tables:
        for row in table:
            if len(row) < 3:
                continue
            release_name = " ".join(row[2:])
            label = next((
                short_name
                for prefix, short_name in release_names.items()
                if release_name.startswith(prefix)
            ), "")
            if not label:
                continue
            date_match = re.search(
                r"(January|February|March|April|May|June|July|August|"
                r"September|October|November|December)\s+(\d{1,2}),\s+(\d{4})",
                row[0],
            )
            time_match = re.search(r"(\d{1,2}):(\d{2})\s*(AM|PM)", row[1], re.IGNORECASE)
            if date_match is None or time_match is None:
                continue
            hour = int(time_match.group(1)) % 12
            if time_match.group(3).upper() == "PM":
                hour += 12
            release_date = dt.date(
                int(date_match.group(3)),
                month_numbers[date_match.group(1)],
                int(date_match.group(2)),
            )
            release_at = us_eastern_release_time(release_date, hour, int(time_match.group(2)))
            if release_at < now:
                continue
            existing = upcoming.get(label)
            if existing is None or release_at < existing:
                upcoming[label] = release_at
    if not upcoming:
        raise ValueError("missing upcoming BLS macro releases")
    return upcoming


def bls_macro_schedule_fallback(now: dt.datetime) -> dict[str, dt.datetime]:
    upcoming: dict[str, dt.datetime] = {}
    for year, releases in BLS_MACRO_RELEASE_FALLBACKS.items():
        for label, entries in releases.items():
            candidates = [
                us_eastern_release_time(dt.date(year, month, day), hour, minute)
                for month, day, hour, minute in entries
            ]
            next_release = min((release_at for release_at in candidates if release_at >= now), default=None)
            if next_release is not None and (label not in upcoming or next_release < upcoming[label]):
                upcoming[label] = next_release
    return upcoming


def parse_fomc_calendar(page: str, now: dt.datetime) -> dt.datetime:
    parser = HTMLTextLinkParser()
    parser.feed(page)
    text = " ".join(" ".join(parser.text_parts).split())
    month_pattern = (
        r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
    )
    month_numbers = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    upcoming: list[dt.datetime] = []
    for year in (now.year, now.year + 1):
        marker = re.search(rf"\b{year}\s+FOMC Meetings\b", text)
        if marker is None:
            continue
        next_marker = re.search(r"\b\d{4}\s+FOMC Meetings\b", text[marker.end():])
        section_end = marker.end() + next_marker.start() if next_marker else len(text)
        # The closing note announces a January meeting for the following year.
        section = text[marker.end():section_end].partition("Note:")[0]
        for match in re.finditer(
            rf"\b({month_pattern})(?:/({month_pattern}))?\s+(\d{{1,2}})-(\d{{1,2}})\b(?!,\s*\d{{4}})",
            section,
        ):
            start_month = month_numbers[match.group(1)[:3].lower()]
            end_month = month_numbers[(match.group(2) or match.group(1))[:3].lower()]
            decision_year = year + (1 if end_month < start_month else 0)
            try:
                decision_date = dt.date(decision_year, end_month, int(match.group(4)))
            except ValueError:
                continue
            decision_at = us_eastern_release_time(decision_date, 14, 0)
            if decision_at >= now:
                upcoming.append(decision_at)
    if not upcoming:
        raise ValueError("missing upcoming FOMC decision")
    return min(upcoming)


def fetch_market_html(url: str) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/140.0.0.0 Safari/537.36"
            ),
        },
    )
    with urllib.request.urlopen(request, timeout=STABLECOIN_TIMEOUT_SECONDS) as response:
        return response.read().decode("utf-8", "replace")


def future_macro_calendar(
    calendar: dict[str, dt.datetime],
    now: dt.datetime,
) -> dict[str, dt.datetime]:
    return {
        label: release_at
        for label, release_at in calendar.items()
        if label in US_MACRO_CALENDAR_LABELS
        and isinstance(release_at, dt.datetime)
        and release_at >= now
    }


def load_us_macro_calendar_cache() -> dict[str, dict[str, str]]:
    state = load_json(US_MACRO_STATE, {})
    if not isinstance(state, dict):
        return {}
    if state.get("version") in (2, US_MACRO_CALENDAR_CACHE_VERSION):
        raw_events = state.get("events", {})
    elif state.get("version") == 1 and isinstance(state.get("snapshot"), dict):
        # Legacy snapshots can mix fallbacks with official dates even on partial success.
        raw_events = {
            label: {"release_at": value}
            for label, value in state["snapshot"].items()
        }
    else:
        return {}
    if not isinstance(raw_events, dict):
        return {}
    events = {}
    now = cn_now()
    for label in US_MACRO_CALENDAR_LABELS:
        if label == "美联储决议" and state.get("version") != US_MACRO_CALENDAR_CACHE_VERSION:
            continue
        raw_event = raw_events.get(label)
        if not isinstance(raw_event, dict):
            continue
        events[label] = {
            key: parsed.astimezone(CN_TZ).isoformat(timespec="seconds")
            for key in ("release_at", "captured_at", "failed_at")
            if (parsed := parse_cache_timestamp(raw_event.get(key))) is not None
            and (key == "release_at" or parsed <= now)
        }
    return events


def save_us_macro_calendar_cache(events: dict[str, dict[str, str]]) -> None:
    save_json(US_MACRO_STATE, {
        "version": US_MACRO_CALENDAR_CACHE_VERSION,
        "events": events,
    })


def fetch_bls_macro_calendar(now: dt.datetime) -> dict[str, dt.datetime]:
    try:
        calendar = parse_bls_macro_schedule(
            fetch_market_html(BLS_RELEASE_SCHEDULE_URL.format(year=now.year)),
            now,
        )
    except ValueError:
        calendar = {}
    if {"非农", "CPI"}.issubset(calendar):
        return calendar
    try:
        next_year = parse_bls_macro_schedule(
            fetch_market_html(BLS_RELEASE_SCHEDULE_URL.format(year=now.year + 1)),
            now,
        )
    except (OSError, ValueError, TypeError):
        next_year = {}
    for label, release_at in next_year.items():
        current = calendar.get(label)
        if current is None or release_at < current:
            calendar[label] = release_at
    if not calendar:
        raise ValueError("missing upcoming BLS macro releases")
    return calendar


def fetch_us_macro_calendar(*, persist: bool = True) -> dict[str, Any]:
    now = cn_now()
    events = load_us_macro_calendar_cache()
    live: set[str] = set()

    def needs_refresh(label: str) -> bool:
        event = events.get(label, {})
        failed_at = parse_cache_timestamp(event.get("failed_at"))
        if failed_at is not None and (
            0 <= (now - failed_at).total_seconds() < US_MACRO_CALENDAR_FAILURE_COOLDOWN_SECONDS
        ):
            return False
        captured_at = parse_cache_timestamp(event.get("captured_at"))
        release_at = parse_cache_timestamp(event.get("release_at"))
        return not (
            release_at is not None and release_at >= now
            and captured_at is not None
            and 0 <= (now - captured_at).total_seconds() < US_MACRO_CALENDAR_CACHE_TTL_SECONDS
            and failed_at is None
        )

    source_labels = {"BLS": ("非农", "CPI"), "FOMC": ("美联储决议",)}
    with ThreadPoolExecutor(max_workers=2) as executor:
        jobs = {
            "BLS": lambda: fetch_bls_macro_calendar(now),
            "FOMC": lambda: {
                "美联储决议": parse_fomc_calendar(fetch_market_html(FOMC_CALENDAR_URL), now),
            },
        }
        futures = {
            source: executor.submit(jobs[source])
            for source, labels in source_labels.items()
            if any(needs_refresh(label) for label in labels)
        }
        for source, future in futures.items():
            try:
                fetched = future.result()
                fetched = future_macro_calendar(fetched, now)
            except (OSError, ValueError, TypeError, AttributeError, http.client.HTTPException) as exc:
                print(f"[us-macro-error] {source} {type(exc).__name__}: {exc}", file=sys.stderr)
                fetched = {}
            for label in source_labels[source]:
                release_at = fetched.get(label)
                if release_at is not None:
                    events[label] = {
                        "release_at": release_at.astimezone(CN_TZ).isoformat(timespec="seconds"),
                        "captured_at": now.isoformat(timespec="seconds"),
                    }
                    live.add(label)
                else:
                    events.setdefault(label, {})["failed_at"] = now.isoformat(timespec="seconds")
        if futures and persist:
            save_us_macro_calendar_cache(events)

    fallback = bls_macro_schedule_fallback(now)
    calendar: dict[str, Any] = {"_status": {}}
    for label in US_MACRO_CALENDAR_LABELS:
        event = events.get(label, {})
        release_at = parse_cache_timestamp(event.get("release_at"))
        captured_at = parse_cache_timestamp(event.get("captured_at"))
        if release_at is not None and release_at >= now:
            calendar[label] = release_at
            kind = "live" if label in live else "cache" if captured_at is not None else "unverified"
        elif label in fallback:
            calendar[label] = fallback[label]
            kind = "fallback"
        else:
            kind = "unavailable"
        calendar["_status"][label] = {
            "kind": kind,
            "captured_at": event.get("captured_at"),
            "failed": bool(event.get("failed_at")),
        }
    return calendar


def us_macro_calendar_lines(calendar: dict[str, Any]) -> list[str]:
    scheduled = sorted(
        (
            (release_at, label)
            for label, release_at in calendar.items()
            if isinstance(release_at, dt.datetime)
        ),
        key=lambda item: item[0],
    )
    lines = ["美国宏观日程"]
    statuses = calendar.get("_status", {})
    entries = []
    for release_at, label in scheduled:
        entry = (
            f"{US_MACRO_CALENDAR_DISPLAY_LABELS.get(label, label)} "
            f"{release_at.strftime('%m-%d %H:%M')}"
        )
        entries.append(entry)
    for label in ("非农", "CPI", "美联储决议"):
        if statuses.get(label, {}).get("kind") == "unavailable":
            entries.append(f"{US_MACRO_CALENDAR_DISPLAY_LABELS.get(label, label)} 暂不可用")
    lines.extend(" | ".join(entries[index:index + 2]) for index in range(0, len(entries), 2))
    return lines if entries else []


def fetch_strategy_btc() -> dict[str, Any]:
    try:
        return fetch_strategy_btc_website()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, http.client.HTTPException) as exc:
        print(f"[strategy-btc-website-error] {type(exc).__name__}: {exc}; trying SEC", file=sys.stderr)
    return fetch_strategy_btc_sec()


def fetch_strategy_btc_website() -> dict[str, Any]:
    request = urllib.request.Request(
        STRATEGY_PURCHASES_URL,
        headers={
            "Accept": "text/html,application/xhtml+xml",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140 Safari/537.36",
        },
    )
    with urllib.request.urlopen(request, timeout=STABLECOIN_TIMEOUT_SECONDS) as response:
        page = response.read().decode("utf-8", "replace")
    parser = NextDataParser()
    parser.feed(page)
    if not parser.chunks:
        raise ValueError("missing Strategy structured data")
    payload = json.loads("".join(parser.chunks))
    rows = payload.get("props", {}).get("pageProps", {}).get("bitcoinData", [])
    if not isinstance(rows, list):
        raise ValueError("invalid Strategy purchase records")
    records: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("_in_progress") is True:
            continue
        try:
            record = {
                "record_date": dt.date.fromisoformat(str(row["date_of_purchase"])),
                "holdings": int(float(row["btc_holdings"])),
                "change": int(float(row["count"])),
                "average_price": float(row["average_price"]),
                "total_cost_millions": float(row["total_acquisition_cost"]),
            }
        except (KeyError, TypeError, ValueError):
            continue
        numeric = (
            record["holdings"],
            record["change"],
            record["average_price"],
            record["total_cost_millions"],
        )
        if (
            all(math.isfinite(value) for value in numeric)
            and record["holdings"] > 0
            and record["average_price"] > 0
            and record["total_cost_millions"] > 0
        ):
            records.append(record)
    if not records:
        raise ValueError("missing complete Strategy purchase record")
    latest = max(records, key=lambda item: item["record_date"])
    latest["holdings_as_of"] = max(
        latest["record_date"],
        dt.date.fromisoformat(STRATEGY_BTC_LAST_VALID["holdings_as_of"]),
    )
    latest["verified_date"] = cn_now().date()
    return latest


def parse_strategy_btc_sec(page: str) -> dict[str, Any]:
    tables = HTMLTableParser()
    tables.feed(page)
    text_parser = HTMLTextLinkParser()
    text_parser.feed(page)
    text = text_parser.text()
    date_pattern = r"([A-Z][a-z]+\s+\d{1,2},\s+\d{4})(\*)?"
    cutoff_match = re.search(
        r"as of\s+(\d{1,2}):(\d{2})\s*(a\.m\.|p\.m\.)\s+Eastern Time",
        text,
        re.IGNORECASE,
    )
    holdings_records: list[dict[str, Any]] = []
    purchases: dict[dt.date, int] = {}
    for table in tables.tables:
        table_text = " ".join(" ".join(row) for row in table)
        for index, row in enumerate(table[:-1]):
            header = " ".join(row)
            is_holdings = "Aggregate BTC Holdings" in header
            is_purchase = re.search(r"BTC (?:Purchased|Acquired)\b", header)
            if not is_holdings and not is_purchase:
                continue
            date_match = re.search(
                rf"As of\s+{date_pattern}" if is_holdings else
                rf"During Period\s+.*?\s+to\s+{date_pattern}",
                table_text,
            )
            if date_match is None:
                continue
            source_date = dt.datetime.strptime(date_match.group(1), "%B %d, %Y").date()
            values = " ".join(table[index + 1]).replace("$", "").split()
            if len(values) not in {3, 6}:
                raise ValueError("incomplete Strategy SEC BTC table")
            try:
                if is_purchase:
                    purchases[source_date] = (
                        0 if values[0] == "-" else int(values[0].replace(",", ""))
                    )
                if is_holdings:
                    if not re.search(r"in\s+billions", header, re.IGNORECASE):
                        raise ValueError("unknown Strategy SEC cost unit")
                    holdings, total_cost, average = values[-3:]
                    record = {
                        "record_date": source_date,
                        "holdings_as_of": source_date,
                        "holdings": int(holdings.replace(",", "")),
                        "total_cost_millions": float(total_cost.replace(",", "")) * 1000,
                        "average_price": float(average.replace(",", "")),
                    }
                    if date_match.group(2) and cutoff_match:
                        hour, minute = map(int, cutoff_match.groups()[:2])
                        if not 1 <= hour <= 12 or not 0 <= minute < 60:
                            raise ValueError("invalid Strategy SEC cutoff time")
                        hour = hour % 12 + (12 if cutoff_match.group(3).lower() == "p.m." else 0)
                        local_cutoff = us_eastern_release_time(source_date, hour, minute)
                        record["holdings_as_of"] = local_cutoff.date()
                        record["holdings_as_of_time"] = local_cutoff.strftime("%H:%M")
                    holdings_records.append(record)
            except (TypeError, ValueError) as exc:
                raise ValueError("invalid Strategy SEC BTC table") from exc
    if holdings_records:
        latest = max(holdings_records, key=lambda item: item["record_date"])
        source_date = latest["record_date"]
        if source_date not in purchases:
            raise ValueError("missing Strategy SEC BTC purchase amount")
        latest["change"] = purchases[source_date]
        latest["record_date"] = latest["holdings_as_of"]
    else:
        holdings_match = re.search(r"holds approximately\s+([\d,]+)\s+bitcoin", text, re.IGNORECASE)
        cost_match = re.search(r"aggregate purchase price of \$([\d.]+)\s+billion", text, re.IGNORECASE)
        average_match = re.search(r"average purchase price of approximately \$([\d,.]+)\s+per bitcoin", text, re.IGNORECASE)
        as_of_match = re.search(rf"As of\s+{date_pattern},\s+Strategy holds", text)
        change_match = re.search(r"acquired\s+([\d,]+)\s+bitcoin", text, re.IGNORECASE)
        if not all((holdings_match, cost_match, average_match, as_of_match, change_match)):
            raise ValueError("incomplete Strategy SEC 8-K record")
        source_date = dt.datetime.strptime(as_of_match.group(1), "%B %d, %Y").date()
        latest = {
            "record_date": source_date,
            "holdings_as_of": source_date,
            "holdings": int(holdings_match.group(1).replace(",", "")),
            "total_cost_millions": float(cost_match.group(1)) * 1000,
            "average_price": float(average_match.group(1).replace(",", "")),
            "change": int(change_match.group(1).replace(",", "")),
        }
    if (
        not all(math.isfinite(latest[key]) for key in (
            "holdings", "total_cost_millions", "average_price", "change",
        ))
        or latest["holdings"] <= 0
        or latest["total_cost_millions"] <= 0
        or latest["average_price"] <= 0
        or not 0 <= latest["change"] <= latest["holdings"]
    ):
        raise ValueError("out-of-range Strategy SEC 8-K record")
    return latest


def fetch_strategy_btc_sec() -> dict[str, Any]:
    request = urllib.request.Request(
        STRATEGY_SEC_SUBMISSIONS_URL,
        headers={"Accept": "application/json", "User-Agent": SEC_USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=STABLECOIN_TIMEOUT_SECONDS) as response:
        payload = json.load(response)
    recent = payload.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    candidates: list[dict[str, str]] = []
    for index, form in enumerate(forms):
        if form != "8-K":
            continue
        try:
            filing_date = str(recent["filingDate"][index])
            accession = str(recent["accessionNumber"][index])
            document = str(recent["primaryDocument"][index])
        except (IndexError, KeyError, TypeError):
            continue
        candidates.append({
            "filing_date": filing_date,
            "accession": accession,
            "document": document,
        })
    if not candidates:
        raise ValueError("missing Strategy SEC 8-K filing")
    unverified_filings: list[str] = []
    for filing in sorted(candidates, key=lambda item: item["filing_date"], reverse=True)[:5]:
        accession_path = filing["accession"].replace("-", "")
        release_url = (
            f"{STRATEGY_SEC_ARCHIVES_URL}/{accession_path}/{filing['document']}"
        )
        document_urls = [release_url]
        record = None
        filing_incomplete = False
        for document_url in document_urls:
            request = urllib.request.Request(
                document_url,
                headers={"Accept": "text/html", "User-Agent": SEC_USER_AGENT},
            )
            try:
                with urllib.request.urlopen(request, timeout=STABLECOIN_TIMEOUT_SECONDS) as response:
                    page = response.read().decode("utf-8", "replace")
            except (OSError, http.client.HTTPException) as exc:
                if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                    raise
                filing_incomplete = True
                print(
                    f"[strategy-btc-sec-document-error] filing={filing['filing_date']} "
                    f"{type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
                continue
            parser = HTMLTextLinkParser()
            parser.feed(page)
            if re.search(r"Aggregate\s*BTC\s*Holdings|holds approximately", parser.text(), re.IGNORECASE):
                try:
                    record = parse_strategy_btc_sec(page)
                except (ValueError, TypeError) as exc:
                    filing_incomplete = True
                    print(
                        f"[strategy-btc-sec-parse-error] filing={filing['filing_date']} "
                        f"{type(exc).__name__}: {exc}",
                        file=sys.stderr,
                    )
                else:
                    break
            if document_url != release_url:
                continue
            # Some 8-Ks put the BTC table in a linked press-release exhibit.
            for label, href in parser.links:
                if not re.search(r"press\s*release", label, re.IGNORECASE):
                    continue
                attachment_url = urllib.parse.urljoin(release_url, href)
                attachment = urllib.parse.urlsplit(attachment_url)
                filing_path = urllib.parse.urlsplit(release_url).path.rsplit("/", 1)[0] + "/"
                if (
                    attachment.scheme != "https"
                    or attachment.netloc != "www.sec.gov"
                    or attachment.query or attachment.fragment
                    or not attachment.path.startswith(filing_path)
                    or not re.fullmatch(r"[^/]+\.html?", attachment.path[len(filing_path):], re.IGNORECASE)
                ):
                    continue
                if attachment_url not in document_urls:
                    document_urls.append(attachment_url)
                if len(document_urls) >= 4:
                    break
        if record is not None:
            break
        if filing_incomplete and filing["filing_date"] not in unverified_filings:
            unverified_filings.append(filing["filing_date"])
    else:
        raise ValueError("missing Strategy SEC BTC holdings in recent 8-K filings")
    previous = load_strategy_btc_cache()
    if previous and previous.get("holdings") == record["holdings"] and record["change"] == 0:
        record["record_date"] = previous["record_date"]
        record["change"] = previous["change"]
    record["verified_date"] = cn_now().date()
    record["verification_source"] = "SEC"
    record["filing_date"] = dt.date.fromisoformat(filing["filing_date"])
    if unverified_filings:
        record["unverified_filings"] = unverified_filings
    print(
        f"[strategy-btc-sec] filing={filing['filing_date']} "
        f"holdings={record['holdings']} as_of={record['holdings_as_of']}",
        file=sys.stderr,
    )
    return record


def normalize_strategy_btc_record(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}

    def parse_date(raw: Any) -> dt.date:
        if isinstance(raw, dt.datetime):
            return raw.date()
        if isinstance(raw, dt.date):
            return raw
        return dt.date.fromisoformat(str(raw))

    try:
        record = {
            "record_date": parse_date(value["record_date"]),
            "holdings_as_of": parse_date(value["holdings_as_of"]),
            "verified_date": parse_date(value["verified_date"]),
            "holdings": int(value["holdings"]),
            "change": int(value["change"]),
            "average_price": float(value["average_price"]),
            "total_cost_millions": float(value["total_cost_millions"]),
        }
    except (KeyError, TypeError, ValueError, OverflowError):
        return {}
    filing_raw = value.get("filing_date")
    if filing_raw:
        try:
            filing_date = parse_date(filing_raw)
        except (TypeError, ValueError):
            return {}
        record["filing_date"] = filing_date
    if value.get("verification_source") == "SEC":
        record["verification_source"] = "SEC"
    pending = value.get("unverified_filings")
    if isinstance(pending, list) and record.get("verification_source") == "SEC":
        dates = set()
        for raw in pending:
            try:
                date = parse_date(raw)
            except (TypeError, ValueError):
                continue
            if record.get("filing_date", record["record_date"]) <= date <= record["verified_date"]:
                dates.add(date.isoformat())
        if dates:
            record["unverified_filings"] = sorted(dates, reverse=True)
    cutoff_time = str(value.get("holdings_as_of_time") or "")
    if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", cutoff_time):
        record["holdings_as_of_time"] = cutoff_time
    numeric = (
        record["holdings"],
        record["change"],
        record["average_price"],
        record["total_cost_millions"],
    )
    if (
        not all(math.isfinite(number) for number in numeric)
        or record["holdings"] <= 0
        or record["average_price"] <= 0
        or record["total_cost_millions"] <= 0
        or record["record_date"] > record["verified_date"]
        or record["record_date"] > record["holdings_as_of"]
        or record["holdings_as_of"] > record["verified_date"]
        or (
            "filing_date" in record
            and (
                record["filing_date"] < record["record_date"]
                or record["filing_date"] > record["verified_date"]
            )
        )
    ):
        return {}
    return record


def save_strategy_btc_cache(record: dict[str, Any]) -> None:
    normalized = normalize_strategy_btc_record(record)
    if not normalized:
        raise ValueError("invalid Strategy cache record")
    state = load_json(MARKET_STATE, {"version": 1, "snapshots": {}})
    if not isinstance(state, dict):
        state = {"version": 1, "snapshots": {}}
    state["version"] = 1
    state["strategy_btc"] = {
        "version": STRATEGY_BTC_CACHE_VERSION,
        "record_date": normalized["record_date"].isoformat(),
        "holdings_as_of": normalized["holdings_as_of"].isoformat(),
        "verified_date": normalized["verified_date"].isoformat(),
        "holdings": normalized["holdings"],
        "change": normalized["change"],
        "average_price": normalized["average_price"],
        "total_cost_millions": normalized["total_cost_millions"],
    }
    for key in ("verification_source", "holdings_as_of_time", "unverified_filings"):
        if key in normalized:
            state["strategy_btc"][key] = normalized[key]
    if "filing_date" in normalized:
        state["strategy_btc"]["filing_date"] = (
            normalized["filing_date"].isoformat()
        )
    save_json(MARKET_STATE, state)


def load_strategy_btc_cache() -> dict[str, Any]:
    state = load_json(MARKET_STATE, {"version": 1, "snapshots": {}})
    if not isinstance(state, dict):
        state = {"version": 1, "snapshots": {}}
    cache = state.get("strategy_btc")
    cached_record = {}
    if isinstance(cache, dict) and cache.get("version") == STRATEGY_BTC_CACHE_VERSION:
        cached_record = normalize_strategy_btc_record(cache)
    baseline = normalize_strategy_btc_record(STRATEGY_BTC_LAST_VALID)
    if cached_record and baseline:
        return max((cached_record, baseline), key=lambda item: item["record_date"])
    return cached_record or baseline


def read_bitmine_source(url: str, user_agent: str, accept: str = "text/html") -> bytes:
    request = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=STABLECOIN_TIMEOUT_SECONDS) as response:
        return response.read()


def latest_bitmine_release() -> tuple[dt.date, str]:
    parser = HTMLTextLinkParser()
    parser.feed(read_bitmine_source(BITMINE_INVESTOR_RELATIONS_URL, "x-kol-watch").decode("utf-8", "replace"))
    releases: list[tuple[dt.date, str]] = []
    for title, href in parser.links:
        url = urllib.parse.urljoin(BITMINE_INVESTOR_RELATIONS_URL, href)
        parsed_url = urllib.parse.urlsplit(url)
        if (
            parsed_url.scheme != "https" or parsed_url.netloc != "www.prnewswire.com"
            or not re.fullmatch(r"/news-releases/bitmine-[a-z0-9-]+\.html", parsed_url.path)
            or not re.search(r"\bETH holdings\b", title, re.IGNORECASE)
        ):
            continue
        date_match = re.search(r"\b([A-Z][a-z]+ \d{1,2}, \d{4})\s*$", title)
        if not date_match:
            raise ValueError("missing date on BitMine ETH holdings announcement")
        releases.append((dt.datetime.strptime(date_match[1], "%B %d, %Y").date(), url))
    if not releases:
        raise ValueError("missing BitMine ETH holdings release")
    return max(releases, key=lambda release: release[0])


def parse_bitmine_eth_release(release_page: str, listed_date: dt.date) -> dict[str, Any]:
    release_parser = HTMLTextLinkParser()
    release_parser.feed(release_page)
    text = release_parser.text()
    holdings_match = re.search(r"crypto holdings are comprised of\s+([\d,.]+)\s*(million\s+)?ETH\b", text, re.IGNORECASE)
    change_match = re.search(r"over the past week, we acquired\s+([\d,]+)\s+ETH\b", text, re.IGNORECASE)
    supply_match = re.search(r"ETH holdings are\s+([\d.]+)% of the ETH supply", text, re.IGNORECASE)
    staked_match = re.search(r"total staked ETH stands at\s+([\d,]+)", text, re.IGNORECASE)
    as_of_match = re.search(
        r"As of\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})[^.]*crypto holdings are comprised",
        text,
    )
    disclosure_match = re.search(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+"
        r"(\d{1,2}),\s+(\d{4})\s+/PRNewswire/",
        text,
        re.IGNORECASE,
    )
    if not all((holdings_match, supply_match, staked_match, as_of_match, disclosure_match)):
        raise ValueError("incomplete BitMine ETH holdings release")
    holdings_value = float(holdings_match[1].replace(",", ""))
    if holdings_match[2]:
        holdings_value *= 1e6
    record = {
        "record_date": dt.datetime.strptime(" ".join(disclosure_match.groups()), "%b %d %Y").date(),
        "holdings_as_of": dt.datetime.strptime(as_of_match[1], "%B %d, %Y").date(),
        "holdings": int(holdings_value),
        "change": int(change_match[1].replace(",", "")) if change_match else None,
        "rounded_holdings": bool(holdings_match[2]),
        "supply_percent": float(supply_match[1]),
        "staked": int(staked_match[1].replace(",", "")),
    }
    if not (
        record["holdings_as_of"] <= record["record_date"] == listed_date <= cn_now().date()
        and (record["change"] is None or 0 <= record["change"] <= record["holdings"])
        and 0 < record["supply_percent"] <= 100
        and 0 < record["staked"] <= record["holdings"]
    ):
        raise ValueError("invalid BitMine ETH holdings release")
    return record


def fetch_bitmine_eth_sec(expected_date: dt.date | None) -> dict[str, Any]:
    payload = json.loads(read_bitmine_source(BITMINE_SEC_SUBMISSIONS_URL, SEC_USER_AGENT, "application/json"))
    if str(payload.get("cik", "")).lstrip("0") != "1829311":
        raise ValueError("unexpected BitMine SEC issuer")
    recent = payload["filings"]["recent"]
    today = cn_now().date()
    filings = []
    for index, (form, items, report_text, filed_text) in enumerate(zip(
        recent["form"], recent["items"], recent["reportDate"], recent["filingDate"], strict=True,
    )):
        if form != "8-K" or "7.01" not in {item.strip() for item in items.split(",")}:
            continue
        report_date = dt.date.fromisoformat(report_text)
        filed_date = dt.date.fromisoformat(filed_text)
        if report_date <= filed_date <= today and (
            expected_date is None or report_date == expected_date
        ):
            filings.append((report_date, filed_date, index))
    if not filings:
        raise ValueError("no matching BitMine SEC 8-K disclosure")

    report_date, _, index = max(filings)
    try:
        accession = recent["accessionNumber"][index]
        document = recent["primaryDocument"][index]
    except IndexError as exc:
        raise ValueError("incomplete BitMine SEC filing metadata") from exc
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession) or not re.fullmatch(
        r"[A-Za-z0-9_.-]+\.html?", document, re.IGNORECASE
    ):
        raise ValueError("invalid BitMine SEC filing path")
    directory = f"{BITMINE_SEC_ARCHIVES_URL}/{accession.replace('-', '')}/"
    main = directory + document
    parser = HTMLTextLinkParser()
    parser.feed(read_bitmine_source(main, SEC_USER_AGENT).decode("utf-8", "replace"))
    exhibits = set()
    for label, href in parser.links:
        if not re.search(r"\bpress\s+release\b", label, re.IGNORECASE):
            continue
        url = urllib.parse.urljoin(main, href)
        if url.startswith(directory) and re.fullmatch(
            r"[A-Za-z0-9_.-]+\.html?", url[len(directory):], re.IGNORECASE
        ) and url != main:
            exhibits.add(url)
    if len(exhibits) != 1:
        raise ValueError("missing or ambiguous BitMine SEC press release")
    page = read_bitmine_source(exhibits.pop(), SEC_USER_AGENT).decode("utf-8", "replace")
    record = parse_bitmine_eth_release(page, report_date)
    return {**record, "source": "SEC"}


def fetch_bitmine_eth() -> dict[str, Any]:
    listed_date = None
    try:
        listed_date, release_url = latest_bitmine_release()
        release_page = read_bitmine_source(release_url, "Mozilla/5.0").decode("utf-8", "replace")
        record = parse_bitmine_eth_release(release_page, listed_date)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
        stage = "listing" if listed_date is None else "release"
        print(f"[bitmine-primary-error] {stage} {type(exc).__name__}: {exc}; trying SEC", file=sys.stderr)
        record = fetch_bitmine_eth_sec(listed_date)

    # A net change is not a purchase. Compare only exact balances one week apart.
    if record["change"] is None and not record.get("rounded_holdings"):
        week = dt.timedelta(days=7)
        try:
            previous = fetch_bitmine_eth_sec(record["record_date"] - week)
            if (not previous.get("rounded_holdings")
                    and previous["holdings_as_of"] == record["holdings_as_of"] - week):
                record["weekly_delta"] = record["holdings"] - previous["holdings"]
        except (OSError, ValueError, TypeError, KeyError, AttributeError, http.client.HTTPException) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
            print(f"[bitmine-comparison-error] {type(exc).__name__}: {exc}", file=sys.stderr)
    return record


def parse_etf_flow_millions(value: str) -> float | None:
    cleaned = value.replace("\xa0", " ").strip()
    if cleaned in {"", "-", "–", "—"}:
        return None
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    if negative:
        cleaned = cleaned[1:-1]
    cleaned = re.sub(r"[$,\s]", "", cleaned)
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", cleaned):
        return None
    result = float(cleaned)
    if negative:
        result = -result
    return result if math.isfinite(result) else None


def parse_farside_etf_flow_html(page: str) -> dict[str, Any]:
    parser = HTMLTableParser()
    parser.feed(page)
    month_numbers = {
        "jan": 1,
        "feb": 2,
        "mar": 3,
        "apr": 4,
        "may": 5,
        "jun": 6,
        "jul": 7,
        "aug": 8,
        "sep": 9,
        "oct": 10,
        "nov": 11,
        "dec": 12,
    }
    for table in parser.tables:
        header_index = next((
            index
            for index, row in enumerate(table)
            if row
            and row[-1].strip().lower() == "total"
            and row[0].strip().lower() in {"", "date"}
        ), None)
        if header_index is None:
            continue
        records: list[dict[str, Any]] = []
        for row in table[header_index + 1:]:
            if len(row) < 2:
                continue
            label = row[0].strip()
            total = parse_etf_flow_millions(row[-1])
            if label.lower() == "total":
                continue
            date_match = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})", label)
            if date_match is None or total is None:
                continue
            published_fund_values = [
                parse_etf_flow_millions(value)
                for value in row[1:-1]
            ]
            if not any(value is not None for value in published_fund_values):
                continue
            has_published_flow = total != 0 or any(
                value != 0 for value in published_fund_values if value is not None
            )
            month = month_numbers.get(date_match.group(2).lower())
            if month is None:
                continue
            try:
                record_date = dt.date(
                    int(date_match.group(3)),
                    month,
                    int(date_match.group(1)),
                )
            except ValueError:
                continue
            records.append({
                "record_date": record_date.isoformat(),
                "flow_millions": total,
                "_has_published_flow": has_published_flow,
            })
        records.sort(key=lambda item: item["record_date"], reverse=True)
        while records and not records[0]["_has_published_flow"]:
            records.pop(0)
        for record in records:
            record.pop("_has_published_flow", None)
        if len(records) >= SPOT_ETF_FLOW_SUMMARY_DAYS:
            return {
                "records": records[:SPOT_ETF_FLOW_SUMMARY_DAYS],
            }
    raise ValueError("missing Farside ETF flow table")


def fetch_farside_etf_flow(url: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"Accept": "text/html", "User-Agent": "x-kol-watch"},
    )
    with urllib.request.urlopen(request, timeout=STABLECOIN_TIMEOUT_SECONDS) as response:
        page = response.read().decode("utf-8", "replace")
    return parse_farside_etf_flow_html(page)


def fetch_spot_prices() -> dict[str, dict[str, float]]:
    payload = fetch_market_json(COINGECKO_PRICES_URL)
    prices = {}
    for symbol, coin in (("BTC", "bitcoin"), ("ETH", "ethereum")):
        try:
            row = payload[coin]
            price = float(row["usd"])
            percent = float(row["usd_24h_change"])
            age = cn_now().timestamp() - float(row["last_updated_at"])
        except (TypeError, ValueError, KeyError):
            continue
        if -300 <= age <= 900 and 0 < price < math.inf and -100 < percent < math.inf:
            prices[symbol] = {"price": price, "percent": percent}
    return prices


def fetch_stablecoin_volumes() -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, float]] = {}
    for symbol, coin_id in (("USDT", "tether"), ("USDC", "usd-coin")):
        try:
            history = fetch_market_json(COINGECKO_MARKET_CHART_URL.format(coin_id=coin_id))
            points = {}
            for pair in history["total_volumes"]:
                if not isinstance(pair, list) or len(pair) != 2:
                    continue
                try:
                    timestamp, volume = map(float, pair)
                except (TypeError, ValueError):
                    continue
                if math.isfinite(timestamp) and 0 < volume < math.inf:
                    points[timestamp / 1000] = volume
            latest = max(points)
            if not -300 <= cn_now().timestamp() - latest <= GLOBAL_VOLUME_MAX_AGE_SECONDS:
                raise ValueError("stale or future volume")
            current = points[latest]
            result[symbol] = {"current": current}
            target = latest - 86400
            anchor = min(points, key=lambda t: abs(t - target))
            if abs(anchor - target) <= 1800:
                delta = current - points[anchor]
                result[symbol].update(delta=delta, percent=delta / points[anchor] * 100)
        except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException) as exc:
            print(f"[stablecoin-volume-error] {symbol}: {exc}", file=sys.stderr)
    return result


def global_spot_volume_record(
    current: Any,
    percent: Any,
    market_cap: float,
) -> dict[str, Any]:
    current, percent, market_cap = float(current), float(percent), float(market_cap)
    if (
        not math.isfinite(current) or not math.isfinite(percent)
        or not math.isfinite(market_cap) or market_cap <= 0
        or current <= 0 or current > market_cap * GLOBAL_VOLUME_MAX_MARKET_CAP_RATIO
        or percent <= -100
    ):
        raise ValueError("invalid global spot volume or 24h change")
    previous = current / (1 + percent / 100)
    if not math.isfinite(previous) or previous <= 0:
        raise ValueError("invalid previous global spot volume")
    return {
        "current": current,
        "delta": current - previous,
        "percent": percent,
        "volume_valid": True,
    }


def fetch_global_volume() -> dict[str, Any]:
    result = {
        "current": None,
        "delta": None,
        "percent": None,
        "volume_valid": False,
    }
    source_errors = (
        OSError, ValueError, TypeError, KeyError, AttributeError, http.client.HTTPException,
    )
    try:
        payload = fetch_market_json(COINGECKO_GLOBAL_URL)
        data = payload.get("data", {})
        market_cap = float(data.get("total_market_cap", {}).get("usd"))
        market_cap_percent = float(data.get("market_cap_change_percentage_24h_usd"))
        market_cap_percentage = data.get("market_cap_percentage", {})
        btc_dominance = float(market_cap_percentage.get("btc"))
        eth_dominance = float(market_cap_percentage.get("eth"))
        if not all(math.isfinite(value) for value in (
            market_cap, market_cap_percent, btc_dominance, eth_dominance,
        )):
            raise ValueError("non-finite CoinGecko global data")
        if market_cap <= 0 or not 0 <= btc_dominance <= 100 or not 0 <= eth_dominance <= 100:
            raise ValueError("out-of-range CoinGecko global data")
        result.update(
            market_cap=market_cap,
            market_cap_percent=market_cap_percent,
            btc_dominance=btc_dominance,
            eth_dominance=eth_dominance,
        )
        result.update(global_spot_volume_record(
            data.get("total_volume", {}).get("usd"),
            data.get("volume_change_percentage_24h_usd"),
            market_cap,
        ))
        result["volume_source"] = "CoinGecko"
        return result
    except source_errors as exc:
        print(
            f"[global-volume-primary-error] CoinGecko {type(exc).__name__}: {exc}; trying CoinPaprika",
            file=sys.stderr,
        )
    try:
        fallback = fetch_market_json(COINPAPRIKA_GLOBAL_URL)
        updated_at = float(fallback.get("last_updated"))
        age = cn_now().timestamp() - updated_at
        if not math.isfinite(age) or not -300 <= age <= GLOBAL_VOLUME_MAX_AGE_SECONDS:
            raise ValueError("stale or invalid CoinPaprika global timestamp")
        fallback_market_cap = float(
            result.get("market_cap") or fallback.get("market_cap_usd")
        )
        volume_record = global_spot_volume_record(
            fallback.get("volume_24h_usd"),
            fallback.get("volume_24h_change_24h"),
            fallback_market_cap,
        )
        if "market_cap" not in result:
            fallback_market_cap_change = fallback.get("market_cap_change_24h")
            try:
                fallback_market_cap_change = float(fallback_market_cap_change)
            except (TypeError, ValueError):
                fallback_market_cap_change = None
            if fallback_market_cap_change is not None and not math.isfinite(fallback_market_cap_change):
                fallback_market_cap_change = None
            fallback_btc_dominance = fallback.get("bitcoin_dominance_percentage")
            try:
                fallback_btc_dominance = float(fallback_btc_dominance)
            except (TypeError, ValueError):
                fallback_btc_dominance = None
            if fallback_btc_dominance is not None and not 0 <= fallback_btc_dominance <= 100:
                fallback_btc_dominance = None
            result.update(
                market_cap=fallback_market_cap,
                market_cap_percent=fallback_market_cap_change,
                btc_dominance=fallback_btc_dominance,
                market_source="CoinPaprika",
            )
        result.update(volume_record)
        result["volume_source"] = "CoinPaprika"
        print(
            f"[global-volume-fallback] CoinPaprika current={result['current']:.2f} "
            f"percent={result['percent']:.2f}",
            file=sys.stderr,
        )
    except source_errors as exc:
        print(f"[global-volume-fallback-error] {type(exc).__name__}: {exc}", file=sys.stderr)
    return result


def fetch_chain_activity() -> dict[str, Any]:
    query = urllib.parse.urlencode({
        "assets": "btc,eth",
        "metrics": "TxCnt",
        "frequency": "1d",
        "limit_per_asset": "8",
        "paging_from": "end",
        "ignore_forbidden_errors": "true",
        "ignore_unsupported_errors": "true",
    })
    payload = fetch_market_json(f"{COIN_METRICS_ASSET_METRICS_URL}?{query}")
    rows = payload.get("data", []) if isinstance(payload, dict) else []
    by_asset: dict[str, dict[dt.date, dict[str, float]]] = {
        asset: {} for asset in ("btc", "eth")
    }
    for row in rows:
        if not isinstance(row, dict):
            continue
        asset = str(row.get("asset") or "").lower()
        if asset not in by_asset:
            continue
        try:
            record_date = dt.date.fromisoformat(str(row.get("time") or "")[:10])
            transactions = float(row.get("TxCnt"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(transactions) or transactions <= 0:
            continue
        by_asset[asset][record_date] = {
            "transactions": transactions,
        }
    common_dates = set.intersection(*(set(records) for records in by_asset.values()))
    if len(common_dates) < 8:
        raise ValueError("missing Coin Metrics chain activity history")
    recent_dates = sorted(common_dates)[-8:]
    previous_dates = recent_dates[:-1]
    previous_date, record_date = recent_dates[-2:]
    today = dt.datetime.now(dt.timezone.utc).date()
    if not 0 <= (today - record_date).days <= 3:
        raise ValueError("stale Coin Metrics chain activity")
    return {
        "record_date": record_date,
        "assets": {
            asset: {
                **by_asset[asset][record_date],
                "percent": (
                    by_asset[asset][record_date]["transactions"]
                    / by_asset[asset][previous_date]["transactions"]
                    - 1
                ) * 100,
                "seven_day_average_percent": (
                    by_asset[asset][record_date]["transactions"]
                    / (
                        sum(
                            by_asset[asset][date]["transactions"]
                            for date in previous_dates
                        )
                        / len(previous_dates)
                    )
                    - 1
                ) * 100,
            }
            for asset in ("btc", "eth")
        },
    }


def fetch_funding_rates() -> dict[str, float]:
    payload = fetch_market_json(COINGECKO_DERIVATIVES_URL)
    rates = {}
    for market in payload:
        if not isinstance(market, dict) or market.get("exchange_id") != "binance_futures":
            continue
        symbol = market.get("symbol")
        if symbol not in ("BTCUSDT", "ETHUSDT") or market.get("contract_type") != "perpetual":
            continue
        try:
            rate = float(market["funding_rate"])
            age = cn_now().timestamp() - float(market["last_traded_at"])
        except (TypeError, ValueError, KeyError):
            continue
        if -300 <= age <= 3600 and abs(rate) <= 10:
            rates[symbol[:3]] = rate
    return rates


def fetch_derivatives_volume() -> dict[str, Any]:
    # The tickers endpoint is paginated. Aggregate reported BTC totals by exchange instead.
    rows = fetch_market_json(COINGECKO_DERIVATIVES_URL + "/exchanges?per_page=250")
    if not isinstance(rows, list) or not 0 < len(rows) < 250:
        raise ValueError("incomplete exchange list")
    totals = {}
    for key, field in (("volume", "trade_volume_24h_btc"), ("open_interest", "open_interest_btc")):
        amounts = {}
        for row in rows:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            try:
                value = float(row[field])
            except (TypeError, ValueError, KeyError):
                continue
            if 0 < value < math.inf:
                amounts[row["id"]] = value
        if not amounts:
            continue
        totals[key] = sum(amounts.values())
        totals[key + "_count"] = len(amounts)
        if key == "volume":
            totals["scope"] = hashlib.sha256(",".join(sorted(amounts)).encode()).hexdigest()[:16]
    return totals


def fetch_dex_volume() -> dict[str, float]:
    payload = fetch_market_json(DEFILLAMA_DEX_VOLUME_URL)
    current = float(payload.get("total24h"))
    previous = float(payload.get("total48hto24h"))
    if current < 0 or previous <= 0:
        raise ValueError("invalid DefiLlama DEX volume")
    delta = current - previous
    return {
        "current": current,
        "delta": delta,
        "percent": delta / previous * 100,
    }


def previous_derivatives_volume(now: dt.datetime, source: str) -> float | None:
    state = load_json(MARKET_STATE, {})
    history = state.get("derivatives_history") if isinstance(state, dict) else None
    if not isinstance(history, dict):
        return None
    target = now - dt.timedelta(hours=24)
    closest = None
    tolerance = 1800
    for stamp, row in history.items():
        if not isinstance(row, dict) or row.get("source") != source:
            continue
        captured = parse_cache_timestamp(stamp)
        if captured is None:
            continue
        gap = abs((captured - target).total_seconds())
        try:
            value = float(row["volume"])
        except (ValueError, TypeError, KeyError):
            continue
        if gap <= tolerance and 0 < value < math.inf:
            tolerance, closest = gap, value
    return closest


def save_derivatives_snapshot(now: dt.datetime, value: float, source: str) -> None:
    state = load_json(MARKET_STATE, {"version": 1, "snapshots": {}})
    if not isinstance(state, dict):
        state = {"version": 1, "snapshots": {}}
    history = state.get("derivatives_history")
    if not isinstance(history, dict):
        history = {}
    history[now.isoformat(timespec="seconds")] = {"volume": value, "source": source}
    state["derivatives_history"] = {
        stamp: row for stamp, row in history.items()
        if (at := parse_cache_timestamp(stamp)) and now - dt.timedelta(hours=48) <= at <= now
    }
    save_json(MARKET_STATE, state)


def save_eth_staking_snapshot(
    day: str, metrics: dict[str, Any], *, persist: bool = True,
) -> dict[str, Any]:
    state = load_json(MARKET_STATE, {"version": 1, "snapshots": {}})
    if not isinstance(state, dict):
        state = {"version": 1, "snapshots": {}}
    snapshots = state.get("snapshots")
    if not isinstance(snapshots, dict):
        snapshots = {}
    now = cn_now()
    values = {key: metrics[key] for key in ("total", "percent", "apr")}
    previous = state.get("eth_staking_freshness", {})
    if not isinstance(previous, dict):
        previous = {}
    unchanged_since = now
    last_changed_at = None
    has_previous = all(key in previous for key in values)
    if has_previous:
        if all(previous[key] == value for key, value in values.items()):
            observed_since = parse_cache_timestamp(previous.get("unchanged_since"))
            if observed_since is not None and observed_since <= now:
                unchanged_since = observed_since
            last_changed_at = parse_cache_timestamp(previous.get("last_changed_at"))
        else:
            last_changed_at = now
    else:
        # Recover only the matching observed run; these are not upstream update times.
        for snapshot_day in sorted(snapshots, reverse=True):
            if snapshot_day > day:
                continue
            snapshot = snapshots[snapshot_day]
            if not isinstance(snapshot, dict) or not any(
                f"eth_staking_{key}" in snapshot for key in values
            ):
                continue
            if any(snapshot.get(f"eth_staking_{key}") != value for key, value in values.items()):
                break
            observed_at = parse_cache_timestamp(snapshot.get("captured_at"))
            if observed_at is None or observed_at > now:
                break
            unchanged_since = min(unchanged_since, observed_at)
    freshness = values | {
        "unchanged_since": unchanged_since.isoformat(timespec="seconds"),
        "observed_at": now.isoformat(timespec="seconds"),
    }
    if last_changed_at is not None and unchanged_since <= last_changed_at <= now:
        freshness["last_changed_at"] = last_changed_at.isoformat(timespec="seconds")
    state["eth_staking_freshness"] = freshness
    snapshots.setdefault(day, {})
    if not isinstance(snapshots[day], dict):
        snapshots[day] = {}
    snapshots[day]["eth_staking_total"] = metrics["total"]
    snapshots[day]["eth_staking_percent"] = metrics["percent"]
    snapshots[day]["eth_staking_apr"] = metrics["apr"]
    snapshots[day]["captured_at"] = cn_now().isoformat(timespec="seconds")
    keep = sorted(snapshots)[-MARKET_SNAPSHOT_RETENTION_DAYS:]
    state["version"] = 1
    state["snapshots"] = {key: snapshots[key] for key in keep}
    if persist:
        save_json(MARKET_STATE, state)
    return freshness


def parse_cache_timestamp(value: Any) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=CN_TZ)


def fetch_spot_etf_flow_snapshot() -> dict[str, Any]:
    now = cn_now()
    snapshot: dict[str, Any] = {}
    for symbol, url in (
        ("BTC", FARSIDE_BITCOIN_ETF_FLOW_URL),
        ("ETH", FARSIDE_ETHEREUM_ETF_FLOW_URL),
    ):
        try:
            current = fetch_farside_etf_flow(url)
            spot_etf_flow_values(current)
            snapshot[symbol] = {
                "records": current["records"],
                "_captured_at": now.isoformat(timespec="seconds"),
            }
        except (OSError, ValueError, TypeError, KeyError, AttributeError, http.client.HTTPException) as exc:
            snapshot[symbol] = {}
            print(f"[spot-etf-error] {symbol} {type(exc).__name__}: {exc}", file=sys.stderr)
    return snapshot


def compact_percent(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") + "%"


def compact_usd_price(value: float) -> str:
    return f"${value:,.0f}" if value >= 100 else f"${value:,.4f}".rstrip("0").rstrip(".")


def liquidation_peak_lines(snapshot: dict[str, Any]) -> list[str]:
    longs = snapshot.get("long_levels")
    shorts = snapshot.get("short_levels")
    if not longs or not shorts:
        return []

    # Both sides share the chart scale, but compete for report slots separately.
    threshold = max(p["intensity"] for p in longs + shorts) * 0.4
    lines = []
    for side, levels in (("多头", longs), ("空头", shorts)):
        large = (p for p in levels if p["intensity"] >= threshold)
        peaks = sorted(large, key=lambda p: -p["intensity"])[:3]
        for peak in sorted(peaks, key=lambda p: abs(p["distance_percent"])):
            distance = peak["distance_percent"]
            size = peak["intensity"]
            strength = f"{size:,.0f}" if size >= 1 else f"{size:.3g}"
            lines.append(f"{side} {compact_usd_price(peak['price'])}（{distance:+.2f}%｜强度 {strength} BTC）")
    return lines


def signed_yi(value: float) -> str:
    return f"{'+' if value >= 0 else ''}{value / 1e8:.2f}亿"


def signed_etf_yi(value_millions: float) -> str:
    value = value_millions / 100
    if value > 0:
        return f"+{value:.2f}"
    if value < 0:
        return f"{value:.2f}"
    return "0.00"


def spot_etf_flow_values(asset: Any) -> tuple[list[str], float]:
    if not isinstance(asset, dict):
        raise ValueError("missing ETF asset")
    records = asset.get("records")
    if not isinstance(records, list) or len(records) < SPOT_ETF_FLOW_SUMMARY_DAYS:
        raise ValueError("incomplete ETF flow history")
    daily_parts: list[str] = []
    five_day_total = 0.0
    for index, record in enumerate(records[:SPOT_ETF_FLOW_SUMMARY_DAYS]):
        if not isinstance(record, dict):
            raise ValueError("invalid ETF flow record")
        record_date = dt.date.fromisoformat(str(record["record_date"]))
        flow = float(record["flow_millions"])
        if not math.isfinite(flow):
            raise ValueError("non-finite ETF flow")
        if index < SPOT_ETF_FLOW_DISPLAY_DAYS:
            daily_parts.append(f"{record_date.strftime('%m-%d')} {signed_etf_yi(flow)}")
        five_day_total += flow
    return daily_parts, five_day_total


def spot_etf_summary_lines(snapshot: dict[str, Any]) -> list[str]:
    lines = ["现货ETF资金流（亿美元）"]
    five_day_parts: list[str] = []
    available = False
    for symbol in ("BTC", "ETH"):
        asset = snapshot.get(symbol)
        try:
            daily_parts, five_day_total = spot_etf_flow_values(asset)
        except (ValueError, TypeError, KeyError, AttributeError):
            lines.append(f"{symbol} 暂不可用")
            five_day_parts.append(f"{symbol} 暂不可用")
            continue
        available = True
        lines.append(f"{symbol} " + " | ".join(daily_parts))
        five_day_parts.append(f"{symbol} {signed_etf_yi(five_day_total)}")
    if not available and not any(symbol in snapshot for symbol in ("BTC", "ETH")):
        return []
    lines.append("5日合计 " + " | ".join(five_day_parts))
    return lines


def chain_delta_text(delta: float, net: bool = False) -> str:
    if delta > 0:
        action = "净增" if net else "增加"
    elif delta < 0:
        action = "净减" if net else "减少"
    else:
        action = "无变化"
    return f"{action} {signed_yi(delta)}"


def visible_yi_change(value: float) -> bool:
    return f"{abs(value) / 1e8:.2f}" != "0.00"


def compact_btc_change(value: float) -> str:
    if value == 0:
        return "0枚"
    if abs(value) < 1:
        return ("+" if value > 0 else "-") + "不足1枚"
    if abs(value) >= 1e4:
        return f"{value / 1e4:+.2f}万枚"
    return f"{value:+,.0f}枚"


def is_telegram_section_separator(line: str) -> bool:
    return bool(re.fullmatch(r"━{16,}", line))


def market_summary_with_separators(lines: list[str]) -> list[str]:
    section_headings = {
        "市场现货（亿美元）",
        "市场合约（亿美元）",
        "Hyperliquid清算价（BTC）",
        "美国国债",
        "ETH 质押",
        "稳定币",
        "现货ETF资金流（亿美元）",
        "Strategy（微策略）",
        "美国宏观日程",
        "数据提示",
    }
    separated: list[str] = []
    for raw_line in lines:
        line = raw_line.replace("（CoinGecko）", "")
        if is_telegram_section_separator(line):
            continue
        if (
            line in section_headings
            or line.startswith("链上确认交易（")
            or line.startswith("Hyperliquid清算价（BTC，")
            or line.startswith("现货ETF资金流（亿美元，缓存 ")
        ) and separated:
            separated.append(TELEGRAM_SECTION_SEPARATOR)
        separated.append(line)
    return separated


def chain_activity_heading(source_date: dt.date) -> str:
    start = dt.datetime.combine(
        source_date, dt.time(), tzinfo=dt.timezone.utc,
    ).astimezone(CN_TZ)
    end = start + dt.timedelta(days=1)
    return (
        f"链上确认交易（"
        f"{start.strftime('%m-%d %H:%M')} 至 {end.strftime('%m-%d %H:%M')}）"
    )


def fetch_stablecoin_summary(*, persist: bool = True) -> str:
    # Current market sections are live-only; persisted snapshots remain only for
    # historical comparisons such as "yesterday" deltas.
    now = cn_now()
    hyperliquid_liquidation: dict[str, Any] = {}
    coinglass_market_structure: dict[str, Any] = {}
    spot_etf_flows: dict[str, Any] = {}
    etf_lines: list[str] = []
    market_errors = (
        OSError, ValueError, TypeError, KeyError, AttributeError,
        json.JSONDecodeError, http.client.HTTPException,
    )
    source_jobs = {
        "prices": (fetch_spot_prices, market_errors, "spot-prices"),
        "funding": (fetch_funding_rates, market_errors, "funding"),
        "dex_volume": (fetch_dex_volume, market_errors, "dex-volume"),
        "global_volume": (fetch_global_volume, market_errors, "global-volume"),
        "chain_activity": (
            fetch_chain_activity,
            market_errors,
            "chain-activity",
        ),
        "eth_staking_current": (fetch_eth_staking_metrics, market_errors, "eth-staking"),
        "us_treasury_debt": (fetch_us_treasury_debt, market_errors, "us-treasury-debt"),
        "us_treasury_yields": (
            fetch_us_treasury_yields,
            market_errors,
            "us-treasury-yield",
        ),
        "supply": (fetch_stablecoin_supply, market_errors, "stablecoin-supply"),
        "volumes": (fetch_stablecoin_volumes, market_errors, "stablecoin-volume"),
        "strategy_btc": (fetch_strategy_btc, market_errors, "strategy-btc"),
        "us_macro_calendar": (
            lambda: fetch_us_macro_calendar(persist=persist),
            market_errors,
            "us-macro-calendar",
        ),
        "bitmine_eth": (
            fetch_bitmine_eth,
            market_errors,
            "bitmine-eth",
        ),
    }
    fetched: dict[str, Any] = {}
    coinglass_captured_at: dt.datetime | None = None
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {
            name: executor.submit(job[0])
            for name, job in source_jobs.items()
        }
        try:
            coinglass_snapshot = fetch_coinglass_snapshot()
            if coinglass_snapshot:
                hyperliquid_liquidation = coinglass_snapshot
                coinglass_captured_at = parse_cache_timestamp(
                    coinglass_snapshot.get("_captured_at")
                )
                market_structure = coinglass_snapshot.get("market_structure")
                if isinstance(market_structure, dict):
                    coinglass_market_structure = dict(market_structure)
        except Exception as exc:
            print(
                f"[coinglass-error] {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
        try:
            spot_etf_flows = fetch_spot_etf_flow_snapshot()
            etf_lines = spot_etf_summary_lines(spot_etf_flows)
            if not etf_lines:
                raise ValueError("incomplete spot ETF flow snapshot")
        except Exception as exc:
            print(f"[spot-etf-error] {type(exc).__name__}: {exc}", file=sys.stderr)
        for name, future in futures.items():
            _, errors, label = source_jobs[name]
            try:
                fetched[name] = future.result()
            except errors as exc:
                print(f"[{label}-error] {type(exc).__name__}: {exc}", file=sys.stderr)

    dex_volume = fetched.get("dex_volume", {})
    prices = fetched.get("prices", {})
    funding = fetched.get("funding", {})
    global_volume = fetched.get("global_volume", {})
    global_volume_valid = bool(global_volume.get("volume_valid", True)) if global_volume else False
    chain_activity = fetched.get("chain_activity", {})
    strategy_btc = fetched.get("strategy_btc", {})
    if strategy_btc and persist:
        try:
            save_strategy_btc_cache(strategy_btc)
        except market_errors as exc:
            print(f"[strategy-btc-cache-error] {type(exc).__name__}: {exc}", file=sys.stderr)
    bitmine_eth = fetched.get("bitmine_eth", {})
    us_macro_calendar = fetched.get("us_macro_calendar", {})
    supply = fetched.get("supply", {})
    volumes = fetched.get("volumes", {})
    us_treasury_debt = fetched.get("us_treasury_debt", {})
    us_treasury_yields = fetched.get("us_treasury_yields", {})
    eth_staking = dict(fetched.get("eth_staking_current", {}))
    btc_price = prices.get("BTC", {}).get("price")
    volume = coinglass_market_structure.get("derivatives_volume")
    interest = coinglass_market_structure.get("open_interest")
    liquidations = coinglass_market_structure.get("liquidations")
    volume_label, interest_label = "全网成交", "持仓"
    source = "coinglass"
    exchanges = {}
    if btc_price and (not volume or not interest):
        try:
            exchanges = fetch_derivatives_volume()
        except market_errors as exc:
            print(f"[derivatives-volume-error] {type(exc).__name__}: {exc}", file=sys.stderr)
    if not volume and btc_price and exchanges.get("volume"):
        volume = exchanges["volume"] * btc_price
        volume_label = f"成交（{exchanges['volume_count']}家）"
        source = f"coingecko:{exchanges['scope']}"
    if not interest and btc_price and exchanges.get("open_interest"):
        interest = exchanges["open_interest"] * btc_price
        interest_label = f"持仓（{exchanges['open_interest_count']}家）"
    previous_derivatives = None
    volume_time = coinglass_captured_at if source == "coinglass" else cn_now()
    volume_time = volume_time or now
    try:
        if volume:
            previous_derivatives = previous_derivatives_volume(volume_time, source)
            if persist:
                save_derivatives_snapshot(volume_time, volume, source)
        if eth_staking:
            eth_staking.update(save_eth_staking_snapshot(
                now.date().isoformat(), eth_staking, persist=persist,
            ) or {})
    except market_errors as exc:
        print(f"[market-snapshot-error] {type(exc).__name__}: {exc}", file=sys.stderr)

    market_lines: list[str] = []
    spot_lines: list[str] = []
    if global_volume or coinglass_market_structure or prices:
        market_lines.append("加密市场")
        for symbol, quote in prices.items():
            price = f"{quote['price']:,.2f}".removesuffix(".00")
            market_lines.append(f"{symbol} ${price} | 24H {quote['percent']:+.2f}%")
        if global_volume.get("market_cap") is not None:
            market_cap_percent = global_volume.get("market_cap_percent")
            market_cap_change = (
                f"{market_cap_percent:+.2f}%"
                if isinstance(market_cap_percent, (int, float))
                and math.isfinite(market_cap_percent)
                else "暂不可用"
            )
            market_lines.append(
                f"总市值 {global_volume['market_cap'] / 1e12:.2f}万亿美元 | "
                f"24H {market_cap_change}"
                + (" | 来源 CoinPaprika" if global_volume.get("market_source") == "CoinPaprika" else "")
            )
        else:
            market_lines.append("总市值 暂不可用")
        if "btc_dominance" in coinglass_market_structure:
            dominance_line = (
                f"BTC占比 {coinglass_market_structure['btc_dominance']:.2f}% | "
                f"24H {coinglass_market_structure['btc_dominance_change_24h']:+.2f}%"
            )
            if global_volume.get("eth_dominance") is not None:
                dominance_line += f" | ETH占比 {global_volume['eth_dominance']:.2f}%"
            market_lines.append(dominance_line)
        elif global_volume.get("btc_dominance") is not None or global_volume.get("eth_dominance") is not None:
            dominance_parts = []
            if global_volume.get("btc_dominance") is not None:
                dominance_parts.append(f"BTC占比 {global_volume['btc_dominance']:.2f}%")
            if global_volume.get("eth_dominance") is not None:
                dominance_parts.append(f"ETH占比 {global_volume['eth_dominance']:.2f}%")
            market_lines.append(" | ".join(dominance_parts))
        if "exchange_balance" in coinglass_market_structure:
            exchange_line = f"交易所BTC {coinglass_market_structure['exchange_balance'] / 1e4:.2f}万枚"
            if coinglass_captured_at is not None:
                exchange_line += f" | 观测 {coinglass_captured_at:%m-%d %H:%M}"
            market_lines.append(exchange_line)
            changes = []
            for period in ("24h", "7d", "30d"):
                change = coinglass_market_structure.get("exchange_balance_change_" + period)
                text = compact_btc_change(change) if change is not None else "暂不可用"
                if period == "30d" and change == 0:
                    text = "0枚（待核验）"
                changes.append(f"{period.upper()} {text}")
            market_lines.append(" | ".join(changes))
        else:
            market_lines.append("交易所BTC 暂不可用")
        if global_volume_valid:
            volume_source = global_volume.get("volume_source", "CoinGecko")
            source_label = f" | 来源 {volume_source}" if volume_source != "CoinGecko" else ""
            spot_lines.append(
                f"全网 {global_volume['current'] / 1e8:.2f}亿 | "
                f"{signed_yi(global_volume['delta'])}（{global_volume['percent']:+.2f}%）"
                f"{source_label}"
            )
    if not global_volume_valid:
        spot_lines.append("全网 暂不可用")
    if dex_volume:
        spot_lines.append(
            f"DEX {dex_volume['current'] / 1e8:.2f}亿 | "
            f"{signed_yi(dex_volume['delta'])}（{dex_volume['percent']:+.2f}%）"
        )
    cex_available = False
    if global_volume_valid and dex_volume:
        cex_current = global_volume["current"] - dex_volume["current"]
        cex_delta = global_volume["delta"] - dex_volume["delta"]
        cex_previous = cex_current - cex_delta
        if cex_current >= 0 and cex_previous > 0:
            cex_available = True
            spot_lines.append(
                f"CEX估算 {cex_current / 1e8:.2f}亿 | "
                f"{signed_yi(cex_delta)}（{cex_delta / cex_previous * 100:+.2f}%）"
            )
    if not cex_available:
        spot_lines.append("CEX估算 暂不可用")
    if spot_lines:
        market_lines.extend(["市场现货（亿美元）", *spot_lines])
    if volume or interest or liquidations or funding:
        market_lines.append("市场合约（亿美元）")
        if volume:
            text = f"{volume_label} {volume / 1e8:.2f}亿"
            if previous_derivatives:
                text += f" | 24H {(volume / previous_derivatives - 1) * 100:+.2f}%"
            market_lines.append(text)
        if interest:
            market_lines.append(f"{interest_label} {interest / 1e8:.2f}亿")
        if liquidations:
            market_lines.append(f"24H爆仓 {liquidations / 1e8:.2f}亿")
        if funding:
            market_lines.append("币安永续费率 " + " | ".join(
                f"{symbol} {funding[symbol]:+.4f}%" for symbol in ("BTC", "ETH") if symbol in funding
            ))
    if chain_activity:
        assets = chain_activity["assets"]
        market_lines.extend([
            chain_activity_heading(chain_activity["record_date"]),
            f"BTC {assets['btc']['transactions'] / 1e4:.2f}万笔 | "
            f"较上一完整日 {assets['btc']['percent']:+.2f}% | "
            f"较前7日均 {assets['btc']['seven_day_average_percent']:+.2f}%",
            f"ETH {assets['eth']['transactions'] / 1e4:.2f}万笔 | "
            f"较上一完整日 {assets['eth']['percent']:+.2f}% | "
            f"较前7日均 {assets['eth']['seven_day_average_percent']:+.2f}%",
        ])
    if hyperliquid_liquidation:
        liquidation_heading = "Hyperliquid清算价（BTC）"
        peak_lines = liquidation_peak_lines(hyperliquid_liquidation)
        if peak_lines:
            captured_at = parse_cache_timestamp(hyperliquid_liquidation.get("_captured_at"))
            if captured_at is not None:
                liquidation_heading = (
                    "Hyperliquid清算价（BTC，本次观测 "
                    f"{captured_at.strftime('%m-%d %H:%M')}）"
                )
            liquidation_lines = [
                liquidation_heading,
                f"现价 {compact_usd_price(float(hyperliquid_liquidation['current_price']))}",
                *peak_lines,
            ]
        else:
            liquidation_lines = [liquidation_heading, "清算价 暂不可用"]
    else:
        liquidation_lines = ["Hyperliquid清算价（BTC）", "清算价 暂不可用"]
    ratio = hyperliquid_liquidation.get("long_short_ratio")
    if isinstance(ratio, dict):
        long_users = int(ratio["long_users"])
        short_users = int(ratio["short_users"])
        total_users = long_users + short_users
        long_percent = long_users / total_users * 100
        short_percent = short_users / total_users * 100
        ratio_value = float(ratio["ratio"])
        liquidation_lines.extend([
            f"持仓人数多空比 {ratio_value:.2f}（1天）",
            f"多单 {long_users:,}（{long_percent:.2f}%） | "
            f"空单 {short_users:,}（{short_percent:.2f}%）",
        ])
    else:
        liquidation_lines.append("持仓人数多空比（1天）暂不可用")
    market_lines.extend(liquidation_lines)
    treasury_lines: list[str] = []
    if us_treasury_debt or us_treasury_yields:
        treasury_lines.append("美国国债")
    if us_treasury_debt:
        record_date = us_treasury_debt["record_date"].strftime("%m-%d")
        treasury_lines.extend([
            f"债务总额 {us_treasury_debt['current'] / 1e12:.2f}万亿美元 | "
            f"较前值 {signed_yi(us_treasury_debt['delta'])}美元（{record_date}）",
        ])
    if us_treasury_yields:
        yield_date = us_treasury_yields["record_date"].strftime("%m-%d")
        treasury_lines.extend([
            f"收益率（截至 {yield_date}）",
            f"2年 {us_treasury_yields['2y']:.2f}% | 5年 {us_treasury_yields['5y']:.2f}%",
            f"10年 {us_treasury_yields['10y']:.2f}% | 30年 {us_treasury_yields['30y']:.2f}%",
        ])
    if eth_staking:
        staking_lines = [
            f"质押量约 {eth_staking['total'] / 1e4:.0f}万枚 | 占比 {compact_percent(eth_staking['percent'])}",
            f"APR {compact_percent(eth_staking['apr'])} | Validator Queue {eth_staking['source_updated_at']:%m-%d %H:%M}",
        ]
        unchanged_since = parse_cache_timestamp(eth_staking.get("unchanged_since"))
        if unchanged_since is not None and (
            (now - unchanged_since).total_seconds() >= ETH_STAKING_UNCHANGED_WARNING_SECONDS
        ):
            staking_lines.append(
                f"观测值自 {unchanged_since.strftime('%m-%d')} 未变 | 来源新鲜度待核验"
            )
        market_lines.extend(["ETH 质押", *staking_lines])
    stablecoin_lines: list[str] = []
    stablecoin_sections: list[str] = []
    for symbol in ("USDT", "USDC"):
        fields: list[str] = []
        chain_fields: list[str] = []
        if symbol in supply:
            item = supply[symbol]
            fields.append(f"流通 {item['current'] / 1e8:.2f}亿 | {signed_yi(item['delta'])}")
            chain_deltas = item.get("chain_deltas", {})
            if isinstance(chain_deltas, dict):
                tracked_delta = 0.0
                for label, chain in (("TRX链", "Tron"), ("ETH链", "Ethereum")):
                    if chain not in chain_deltas:
                        continue
                    delta = float(chain_deltas[chain])
                    tracked_delta += delta
                    if visible_yi_change(delta):
                        chain_fields.append(f"{label}{chain_delta_text(delta, net=True)}")
                if chain_deltas:
                    other_delta = float(item["delta"]) - tracked_delta
                    if visible_yi_change(other_delta):
                        chain_fields.append(f"其他链{chain_delta_text(other_delta, net=True)}")
            if chain_fields:
                fields.append("链上流通量变化 " + " | ".join(chain_fields))
        if symbol in volumes:
            item = volumes[symbol]
            text = f"现货成交 {item['current'] / 1e8:.2f}亿"
            if "percent" in item:
                text += f" | 24H {item['percent']:+.2f}%"
            fields.append(text)
        if fields:
            fields[0] = f"{symbol}{fields[0]}"
            if stablecoin_sections:
                stablecoin_sections.append(TELEGRAM_VISUAL_GAP)
            stablecoin_sections.extend(fields)
    if stablecoin_sections:
        stablecoin_lines.extend(["稳定币", *stablecoin_sections])
    strategy_lines: list[str] = []
    if strategy_btc:
        record_date = strategy_btc["record_date"].strftime("%m-%d")
        holdings_as_of = strategy_btc["holdings_as_of"].strftime("%m-%d")
        verified_date = strategy_btc["verified_date"].strftime("%m-%d")
        if strategy_btc.get("holdings_as_of_time"):
            holdings_as_of += f" {strategy_btc['holdings_as_of_time']}"
        sec_verification_label = "SEC记录核验" if strategy_btc.get("unverified_filings") else "SEC核验"
        verification_label = (
            sec_verification_label if strategy_btc.get("verification_source") == "SEC" else "官网核验"
        )
        filing_date = strategy_btc.get("filing_date")
        if (
            strategy_btc.get("verification_source") == "SEC"
            and isinstance(filing_date, dt.date)
        ):
            verification_label = (
                f"SEC披露 {filing_date.strftime('%m-%d')} | {sec_verification_label}"
            )
        strategy_lines.extend([
            "Strategy（微策略）",
            f"BTC持仓 {strategy_btc['holdings']:,}枚 | 持仓截至 {holdings_as_of} | {verification_label} {verified_date}",
            f"上次变化 {strategy_btc['change']:+,}枚（{record_date}）",
            f"平均成本 ${strategy_btc['average_price']:,.0f}/枚 | "
            f"累计成本 {strategy_btc['total_cost_millions'] / 100:.2f}亿美元",
        ])
        pending_filings = strategy_btc.get("unverified_filings", [])
        if pending_filings:
            dates = "、".join(dt.date.fromisoformat(value).strftime("%m-%d") for value in pending_filings)
            strategy_lines.append(f"较新SEC文件未完成核验：{dates} | 非最新持仓确认")
    else:
        strategy_lines.extend(["Strategy（微策略）", "BTC持仓 暂不可用"])
    macro_lines = us_macro_calendar_lines(us_macro_calendar)
    bitmine_lines: list[str] = []
    if bitmine_eth:
        record_date = bitmine_eth["record_date"].strftime("%m-%d")
        holdings_as_of = bitmine_eth.get("holdings_as_of", bitmine_eth["record_date"])
        if isinstance(holdings_as_of, str):
            holdings_as_of = dt.date.fromisoformat(holdings_as_of)
        if bitmine_eth.get("change") is not None:
            change_text = f"本周购入 {bitmine_eth['change']:,}枚"
        elif bitmine_eth.get("weekly_delta") is not None:
            change_text = f"较上周 {bitmine_eth['weekly_delta']:+,}枚"
        else:
            change_text = "较上周 暂不可用"
        bitmine_lines.extend([
            "BitMine（BMNR）",
            f"ETH持仓 {bitmine_eth['holdings'] / 1e4:.2f}万枚 | "
            f"持仓截至 {holdings_as_of.strftime('%m-%d')}（{record_date}披露） | "
            f"{change_text}"
            + (" | 来源 SEC" if bitmine_eth.get("source") == "SEC" else ""),
            f"供应占比 {compact_percent(bitmine_eth['supply_percent'])} | "
            f"已质押 {bitmine_eth['staked'] / 1e4:.2f}万枚",
        ])
    available = {
        "BTC行情": "BTC" in prices,
        "ETH行情": "ETH" in prices,
        "总市值": global_volume.get("market_cap") is not None,
        "总市值24H变化": global_volume.get("market_cap_percent") is not None,
        "BTC占比": (
            coinglass_market_structure.get("btc_dominance") is not None
            or global_volume.get("btc_dominance") is not None
        ),
        "ETH占比": global_volume.get("eth_dominance") is not None,
        "BTC占比24H变化": coinglass_market_structure.get("btc_dominance_change_24h") is not None,
        "交易所BTC": coinglass_market_structure.get("exchange_balance") is not None,
        "全网现货成交": global_volume_valid,
        "DEX现货成交": bool(dex_volume),
        "CEX现货估算": cex_available,
        "合约成交": bool(volume),
        "合约持仓": bool(interest),
        "24H爆仓": bool(liquidations),
        "BTC资金费率": "BTC" in funding,
        "ETH资金费率": "ETH" in funding,
        "BTC链上交易": bool(chain_activity.get("assets", {}).get("btc")),
        "ETH链上交易": bool(chain_activity.get("assets", {}).get("eth")),
        "Hyperliquid清算价": bool(
            hyperliquid_liquidation.get("current_price")
            and hyperliquid_liquidation.get("long_levels")
            and hyperliquid_liquidation.get("short_levels")
        ),
        "持仓人数多空比": isinstance(ratio, dict),
        "ETH质押": bool(eth_staking),
        "USDT流通": bool(supply.get("USDT")),
        "USDC流通": bool(supply.get("USDC")),
        "USDT现货成交": bool(volumes.get("USDT")),
        "USDC现货成交": bool(volumes.get("USDC")),
        "Strategy持仓": bool(strategy_btc),
        "BitMine持仓": bool(bitmine_eth),
        "美国国债总额": bool(us_treasury_debt),
        "美国国债收益率": bool(us_treasury_yields),
    }
    if available["交易所BTC"]:
        available["交易所BTC 30D"] = "exchange_balance_change_30d" in coinglass_market_structure
    for symbol in ("BTC", "ETH"):
        try:
            spot_etf_flow_values(spot_etf_flows.get(symbol))
            available[f"{symbol}现货ETF资金流"] = True
        except market_errors:
            available[f"{symbol}现货ETF资金流"] = False
    has_market_data = any(available.values())
    for label in ("CPI", "非农", "美联储决议"):
        available[f"{US_MACRO_CALENDAR_DISPLAY_LABELS.get(label, label)}日程"] = isinstance(
            us_macro_calendar.get(label), dt.datetime,
        )
    missing = [label for label, valid in available.items() if not valid]
    status = "failed" if not has_market_data else "partial" if missing else "complete"
    print(json.dumps({
        "market": {"status": status, "missing": missing},
    }, ensure_ascii=False), file=sys.stderr, flush=True)
    if missing and os.environ.get("GITHUB_ACTIONS") == "true":
        level = "error" if status == "failed" else "warning"
        print(f"::{level} title=市场数据缺项::{'、'.join(missing)}", file=sys.stderr, flush=True)
    if status == "failed":
        return ""
    if missing:
        treasury_lines.extend(["数据提示", "本次未取得：" + "、".join(missing)])
    return "\n".join(
        market_summary_with_separators(
            market_lines
            + stablecoin_lines
            + etf_lines
            + strategy_lines
            + bitmine_lines
            + macro_lines
            + treasury_lines
        )
    )


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def parse_kols(path: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^\d+[.)]\s*", "", line)
        parts = [p.strip() for p in line.split("|")]
        handle_match = re.search(r"@([A-Za-z0-9_]{1,32})", line)
        if not handle_match:
            continue
        handle = "@" + handle_match.group(1)
        key = handle.lower()
        if key in seen:
            continue
        seen.add(key)
        name = parts[0] if parts else handle
        note = parts[2] if len(parts) >= 3 else ""
        rows.append({"name": name, "handle": handle, "note": note})
    return rows


def canonical_handle(value: Any) -> str:
    match = re.fullmatch(r"@?([A-Za-z0-9_]{1,32})", str(value or "").strip())
    return "@" + match.group(1) if match else ""


def resolve_handle_alias(handle: str, aliases: dict[str, Any]) -> str:
    start = canonical_handle(handle)
    mapping = {
        source.lower(): target
        for key, value in aliases.items()
        if (source := canonical_handle(key)) and (target := canonical_handle(value))
    }
    current = start
    seen: set[str] = set()
    while current and current.lower() in mapping:
        key = current.lower()
        if key in seen:
            return start
        seen.add(key)
        target = mapping[key]
        if target.lower() == key:
            return current
        current = target
    return current or start


def apply_handle_aliases(kols: list[dict[str, str]]) -> list[dict[str, str]]:
    store = load_json(TWEET_STORE, {"version": 1, "tweets": {}}, strict=True)
    aliases = store.get("handle_aliases", {})
    if not isinstance(aliases, dict):
        raise RuntimeError("invalid handle_aliases in tweets.json")
    resolved: list[dict[str, str]] = []
    for kol in kols:
        row = dict(kol)
        configured = row["handle"]
        current = resolve_handle_alias(configured, aliases)
        if current.lower() != configured.lower():
            row["configured_handle"] = configured
            row["handle"] = current
        resolved.append(row)
    return resolved


def apply_unavailable_recheck_policy(
    kols: list[dict[str, str]],
    force_recheck: bool = False,
) -> list[dict[str, str]]:
    if force_recheck:
        return kols
    store = load_json(TWEET_STORE, {"version": 1, "tweets": {}}, strict=True)
    statuses = store.get("kol_status", {})
    if not isinstance(statuses, dict):
        raise RuntimeError("invalid kol_status in tweets.json")
    today = cn_now().date()
    for kol in kols:
        identity = canonical_handle(kol.get("configured_handle") or kol.get("handle"))
        status = statuses.get(identity.lower(), {}) if identity else {}
        if not isinstance(status, dict):
            continue
        if status.get("unavailable_reason") != "suspended":
            continue
        if int(status.get("unavailable_days") or 0) < UNAVAILABLE_REMOVAL_DAYS:
            continue
        next_recheck_text = str(status.get("next_recheck_date") or "")
        try:
            next_recheck_date = dt.date.fromisoformat(next_recheck_text)
        except ValueError:
            last_unavailable_text = str(status.get("last_unavailable_date") or "")
            try:
                last_unavailable_date = dt.date.fromisoformat(last_unavailable_text)
            except ValueError:
                last_unavailable_date = today
            next_recheck_date = last_unavailable_date + dt.timedelta(
                days=UNAVAILABLE_RECHECK_INTERVAL_DAYS
            )
        if today >= next_recheck_date:
            continue
        kol["auto_recheck_paused"] = True
        kol["unavailable_days"] = int(status.get("unavailable_days") or 0)
        kol["next_recheck_date"] = next_recheck_date.isoformat()
        kol["unavailable_reason"] = "suspended"
        kol["auto_action"] = "recheck_until_reactivated"
    return kols


def cookies_from_env() -> list[dict[str, Any]]:
    auth = os.environ.get("X_AUTH", "").strip()
    ct0 = os.environ.get("X_CT0", "").strip()
    if not auth or not ct0:
        raise RuntimeError("missing X_AUTH or X_CT0")
    cookies = []
    for domain in [".x.com", "x.com", ".twitter.com", "twitter.com"]:
        cookies.append({
            "name": "auth_token",
            "value": auth,
            "domain": domain,
            "path": "/",
            "httpOnly": True,
            "secure": True,
            "sameSite": "None",
        })
        cookies.append({
            "name": "ct0",
            "value": ct0,
            "domain": domain,
            "path": "/",
            "httpOnly": False,
            "secure": True,
            "sameSite": "None",
        })
    return cookies


def x_snowflake_created_at(url: str, now: dt.datetime) -> dt.datetime | None:
    try:
        parts = urllib.parse.urlsplit(url)
        if (
            parts.scheme != "https" or parts.hostname not in {"x.com", "twitter.com"}
            or parts.username or parts.password or parts.port
            or parts.query or parts.fragment
        ):
            return None
        match = re.fullmatch(r"/[A-Za-z0-9_]{1,32}/status/([1-9][0-9]{14,19})", parts.path)
        if not match:
            return None
        identifier = int(match[1])
        if identifier >= 1 << 63:
            return None
        # X Snowflake: 41 timestamp bits, then 22 worker/sequence bits.
        # https://github.com/twitter-archive/snowflake/tree/snowflake-2010
        created = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(
            milliseconds=(identifier >> 22) + 1288834974657,
        )
        return created if created <= now else None
    except (ValueError, OverflowError):
        return None


class CloudflareTweetParser(HTMLParser):
    """Parse profile timestamps from DOM or the documented X Snowflake format."""

    def __init__(self, handle: str) -> None:
        super().__init__()
        self.handle = handle
        self.articles: list[dict[str, Any]] = []
        self.current: dict[str, Any] | None = None
        self.stack: list[str] = []
        self.article_depth = 0
        self.body_depth = 0
        self.link_depth = 0
        self.button_depth = 0
        self.button_parts: list[str] = []
        self.page_title_parts: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag not in {
            "area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "param", "source", "track", "wbr",
        }:
            self.stack.append(tag)
        depth = len(self.stack)
        if tag == "article":
            self.article_depth += 1
            if self.article_depth == 1:
                self.current = {
                    "url": "", "datetime": "", "body": [], "quote_before_body": False,
                    "body_found": False, "format": "", "truncated": False,
                }
                self.articles.append(self.current)
        if self.current is None or self.article_depth != 1:
            return
        if tag == "a":
            href = str(attributes.get("href") or "")
            try:
                parts = urllib.parse.urlsplit(urllib.parse.urljoin("https://x.com", href))
                valid_origin = (
                    parts.scheme == "https" and parts.hostname in {"x.com", "twitter.com"}
                    and not parts.username and not parts.password and not parts.port
                )
            except ValueError:
                return
            match = re.fullmatch(r"/([A-Za-z0-9_]{1,32})/status/([0-9]+)", parts.path)
            if (
                not self.current["url"] and match
                and valid_origin
                and not self.body_depth
            ):
                self.current["url"] = f"https://x.com/{match[1]}/status/{match[2]}"
                self.link_depth = depth
            elif match and self.current["url"] and not self.current["body_found"]:
                self.current["quote_before_body"] = True
        if tag == "time" and self.link_depth:
            self.current["datetime"] = str(attributes.get("datetime") or "")
        classes = set(str(attributes.get("class") or "").split())
        standard_body = attributes.get("data-testid") == "tweetText"
        alternate_body = tag == "div" and {"text-primary", "whitespace-pre-wrap"} <= classes
        if (
            not self.current["body_found"] and not self.current["quote_before_body"]
            and (standard_body or alternate_body)
        ):
            self.current["body_found"] = True
            self.current["format"] = "standard" if standard_body else "alternate"
            self.body_depth = depth
        if self.body_depth and tag == "br":
            self.current["body"].append(" ")
        if self.body_depth and tag == "button":
            self.button_depth = depth
            self.button_parts = []
            if attributes.get("data-testid") == "tweet-text-show-more-link":
                self.current["truncated"] = True
        if self.body_depth and tag == "img" and attributes.get("alt"):
            self.current["body"].append(str(attributes["alt"]))

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        if tag not in self.stack:
            return
        depth = len(self.stack) - self.stack[::-1].index(tag)
        if self.button_depth >= depth and self.button_depth:
            if self.current and "".join(self.button_parts).strip().casefold() in {
                "show more", "显示更多", "顯示更多",
            }:
                self.current["truncated"] = True
            self.button_depth = 0
        if self.body_depth >= depth:
            self.body_depth = 0
        if self.link_depth >= depth:
            self.link_depth = 0
        del self.stack[depth - 1:]
        if tag == "article":
            self.article_depth = max(0, self.article_depth - 1)
            if not self.article_depth:
                self.current = None
                self.body_depth = self.link_depth = self.button_depth = 0

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.page_title_parts.append(data)
        if self.current and self.article_depth == 1 and self.body_depth:
            if self.button_depth:
                self.button_parts.append(data)
            else:
                self.current["body"].append(data)

    def snapshot(self, hours: int, now: dt.datetime) -> dict[str, Any]:
        cutoff = now - dt.timedelta(hours=hours)
        rows: dict[str, dt.datetime] = {}
        missing_times = missing_bodies = truncated = matching = 0
        recent_body_errors = recent_truncated = 0
        formats: set[str] = set()
        timestamp_sources: dict[str, int] = {}
        visible_times: list[dt.datetime] = []
        for article in self.articles:
            url = article["url"]
            if not url:
                continue
            author = urllib.parse.urlsplit(url).path.split("/")[1]
            if author.casefold() != self.handle.lstrip("@").casefold():
                continue
            matching += 1
            if article["format"]:
                formats.add(article["format"])
            text = " ".join("".join(article["body"]).split())
            missing_bodies += not bool(text)
            truncated += bool(article["truncated"])
            try:
                source = "dom_datetime"
                if article["datetime"]:
                    created = dt.datetime.fromisoformat(article["datetime"].replace("Z", "+00:00"))
                elif article["format"] == "alternate":
                    created = x_snowflake_created_at(url, now)
                    source = "x_snowflake"
                else:
                    created = None
                if created is None or created.utcoffset() is None or created > now:
                    raise ValueError("unknown or future timestamp")
            except ValueError:
                missing_times += 1
                continue
            timestamp_sources[source] = timestamp_sources.get(source, 0) + 1
            visible_times.append(created.astimezone(dt.timezone.utc))
            if created < cutoff:
                continue
            if not text:
                recent_body_errors += 1
                continue
            if article["truncated"]:
                recent_truncated += 1
                continue
            rows[url] = created.astimezone(dt.timezone.utc)
        error = ""
        title = "".join(self.page_title_parts).strip().casefold()
        if title in {"just a moment...", "attention required! | cloudflare"}:
            error = "verification_required"
        elif missing_times:
            error = "timestamp_missing"
        elif recent_truncated:
            error = "text_truncated"
        elif recent_body_errors:
            error = "body_missing"
        elif not matching:
            error = "profile_not_verified"
        in_order = all(
            left >= right
            for left, right in zip(visible_times, visible_times[1:])
        )
        newest = max(visible_times) if visible_times else None
        oldest = min(visible_times) if visible_times else None
        if error:
            coverage = "snapshot_error"
        elif not visible_times:
            coverage = "snapshot_unknown"
        elif newest >= cutoff:
            coverage = "snapshot_recent_visible"
        elif in_order:
            coverage = "snapshot_no_recent_visible"
        else:
            coverage = "snapshot_order_unknown"
        return {
            "status": "error" if error else "snapshot_ok",
            "error": error,
            "coverage": coverage,
            "page_format": "+".join(sorted(formats)) or "unknown",
            "articles": len(self.articles),
            "matching_articles": matching,
            "missing_timestamps": missing_times,
            "missing_bodies": missing_bodies,
            "truncated_tweets": truncated,
            "parsed_tweets": len(rows),
            "timestamp_sources": timestamp_sources,
            "recent_created_at_utc": [
                created.isoformat(timespec="milliseconds")
                for created in sorted(rows.values(), reverse=True)
            ],
            "visible_newest_created_at_utc": (
                newest.isoformat(timespec="milliseconds") if newest else ""
            ),
            "visible_oldest_created_at_utc": (
                oldest.isoformat(timespec="milliseconds") if oldest else ""
            ),
            "visible_order_descending": bool(visible_times) and in_order,
        }


def cloudflare_browser_account_id() -> str:
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    if not account_id:
        for path in (
            ROOT / "cloudflare-worker" / ".wrangler" / "cache" / "wrangler-account.json",
            ROOT / ".wrangler" / "cache" / "wrangler-account.json",
        ):
            if not path.exists():
                continue
            try:
                cache = json.loads(path.read_text(encoding="utf-8"))
                account = cache["account"]
                account_id = account["id"] if isinstance(account, dict) else account
            except (OSError, ValueError, KeyError, TypeError):
                raise RuntimeError("invalid Cloudflare account cache; set CLOUDFLARE_ACCOUNT_ID") from None
            break
    if not isinstance(account_id, str) or not re.fullmatch(r"[0-9a-fA-F]{32}", account_id):
        raise RuntimeError("missing or invalid CLOUDFLARE_ACCOUNT_ID")
    return account_id


def cloudflare_probe(kols: list[dict[str, str]], hours: int) -> list[dict[str, Any]]:
    if not 1 <= len(kols) <= 2 or hours <= 0:
        raise ValueError("Cloudflare probe requires 1-2 KOLs and positive hours")
    token = os.environ.get("CLOUDFLARE_BROWSER_API_TOKEN", "").strip()
    if not token:
        raise RuntimeError("missing CLOUDFLARE_BROWSER_API_TOKEN")
    account_id = cloudflare_browser_account_id()
    cookies = [cookie for cookie in cookies_from_env() if cookie["domain"] == ".x.com"]
    endpoint = (
        f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
        "/browser-rendering/content?cacheTTL=0"
    )
    results: list[dict[str, Any]] = []
    for index, kol in enumerate(kols):
        handle = canonical_handle(kol.get("handle"))
        if not handle:
            raise ValueError("invalid Cloudflare probe handle")
        if index:
            time.sleep(12)
        payload = {
            "url": f"https://x.com/{handle.lstrip('@')}",
            "cookies": cookies,
            "gotoOptions": {"waitUntil": "networkidle2", "timeout": 45000},
            "waitForTimeout": 4000,
        }
        request = urllib.request.Request(
            endpoint, data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        outcome: dict[str, Any] = {
            "handle": handle, "backend": "cloudflare_content",
            "status": "error", "coverage": "snapshot_error", "error": "",
        }
        try:
            with urllib.request.urlopen(request, timeout=75) as response:
                data = json.load(response)
                outcome["api_status"] = response.status
                browser_ms = response.headers.get("X-Browser-Ms-Used")
                try:
                    usage = float(browser_ms)
                    if math.isfinite(usage) and usage >= 0:
                        outcome["browser_ms"] = round(usage, 1)
                except (TypeError, ValueError):
                    pass
        except urllib.error.HTTPError as exc:
            outcome["api_status"] = exc.code
            outcome["error"] = "cloudflare_rate_limit" if exc.code == 429 else "cloudflare_http_error"
            try:
                if exc.code == 429:
                    try:
                        retry_after = int(exc.headers.get("Retry-After", ""))
                        if retry_after > 0:
                            outcome["retry_after_seconds"] = retry_after
                    except ValueError:
                        pass
                    try:
                        body = json.load(exc)
                        errors = body.get("errors", []) if isinstance(body, dict) else []
                        messages = " ".join(
                            str(error.get("message") or "").casefold()
                            for error in errors if isinstance(error, dict)
                        )
                        if "daily" in messages and any(word in messages for word in ("limit", "quota")):
                            outcome["error"] = "cloudflare_daily_quota"
                    except (ValueError, TypeError):
                        pass
            finally:
                exc.close()
            results.append(outcome)
            break
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            outcome["error"] = "cloudflare_request_failed"
            results.append(outcome)
            break
        if not isinstance(data, dict) or data.get("success") is not True:
            outcome["error"] = "cloudflare_api_error"
        elif not isinstance(data.get("result"), str) or not isinstance(data.get("meta"), dict):
            outcome["error"] = "cloudflare_invalid_response"
        else:
            meta = data["meta"]
            origin_headers = meta.get("headers", {})
            origin_status = meta.get("status")
            if type(origin_status) is not int or not 100 <= origin_status <= 599:
                outcome["error"] = "cloudflare_invalid_response"
                results.append(outcome)
                break
            outcome["origin_status"] = origin_status
            try:
                final_url = urllib.parse.urlsplit(str(meta.get("finalUrl") or ""))
            except ValueError:
                outcome["error"] = "cloudflare_invalid_response"
                results.append(outcome)
                break
            if isinstance(origin_headers, dict) and origin_headers.get("cf-mitigated") == "challenge":
                outcome["error"] = "verification_required"
            elif final_url.path.startswith(("/i/flow/login", "/login", "/account/access")):
                outcome["error"] = "authentication_required"
            elif final_url.path.startswith(("/i/jf/onboarding/", "/i/flow/signup")):
                outcome["error"] = "account_setup_required"
            elif meta.get("status") == 429:
                outcome["error"] = "x_rate_limit"
            elif meta.get("status") != 200:
                outcome["error"] = "x_http_error"
            elif (
                final_url.scheme != "https" or final_url.hostname not in {"x.com", "twitter.com"}
                or final_url.path.rstrip("/").casefold() != f"/{handle.lstrip('@')}".casefold()
            ):
                outcome["error"] = "profile_not_verified"
            else:
                parser = CloudflareTweetParser(handle)
                parser.feed(data["result"])
                outcome.update(parser.snapshot(hours, dt.datetime.now(dt.timezone.utc)))
        results.append(outcome)
        if outcome["status"] == "error":
            break
    return results


def route_static_assets(route: Any) -> None:
    req = route.request
    if req.resource_type in {"image", "media", "font"}:
        route.abort()
        return
    route.continue_()


EXTRACT_JS = r"""
({handle, cutoffMs, maxItems}) => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const out = [];
  const seen = new Set();
  const articleKeys = new Set();
  for (const art of Array.from(document.querySelectorAll('article'))) {
    const timeEl = art.querySelector('time');
    const datetime = timeEl ? timeEl.getAttribute('datetime') : '';
    const ms = datetime ? Date.parse(datetime) : NaN;
    const timeLink = timeEl ? timeEl.closest('a[href*="/status/"]') : null;
    let link = timeLink ? (timeLink.getAttribute('href') || '') : '';
    if (!link) {
      for (const a of Array.from(art.querySelectorAll('a[href*="/status/"]'))) {
        const href = a.getAttribute('href') || '';
        if (href.includes('/status/')) { link = href; break; }
      }
    }
    if (link.startsWith('/')) link = 'https://x.com' + link;
    const articleKey = link || datetime || clean(art.innerText || art.textContent || '').slice(0, 120);
    if (articleKey) articleKeys.add(articleKey);
    if (!Number.isFinite(ms) || ms < cutoffMs) continue;
    const textNode = art.querySelector('[data-testid="tweetText"]');
    const text = clean(textNode ? (textNode.innerText || textNode.textContent || '') : '');
    if (!text) continue;
    const externalUrls = Array.from(textNode.querySelectorAll('a[href]'))
      .map(a => a.href || '')
      .filter(href => /^https?:\/\//i.test(href) &&
        !/^https?:\/\/(?:[^/]+\.)?(?:x\.com|twitter\.com)\//i.test(href));
    const key = link || `${handle}:${datetime}:${text.slice(0, 80)}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({
      handle,
      text,
      url: link,
      external_urls: Array.from(new Set(externalUrls)),
      created_at: datetime,
      created_at_ms: ms
    });
  }
  out.sort((a, b) => b.created_at_ms - a.created_at_ms);
  return { rows: out.slice(0, maxItems), articleKeys: Array.from(articleKeys) };
}
"""

EXPAND_TWEETS_JS = r"""
() => {
  const buttons = Array.from(document.querySelectorAll(
    'article button[data-testid="tweet-text-show-more-link"]'
  )).filter(button => button.closest('article')?.querySelector('[data-testid="tweetText"]'));
  for (const button of buttons) button.click();
  return buttons.length;
}
"""

PAGE_HEALTH_JS = r"""
() => {
  const path = (location.pathname || '').toLowerCase();
  const rawText = (document.body?.innerText || '').slice(0, 5000);
  const text = rawText.toLowerCase();
  const has = values => values.some(value => text.includes(value));
  const hasMain = Boolean(document.querySelector('main, [data-testid="primaryColumn"]'));
  const hasTimeline = Boolean(document.querySelector(
    '[data-testid="primaryColumn"], article, section[aria-label*="Timeline"], section[aria-label*="时间线"]'
  ));
  const unavailableStateTexts = Array.from(document.querySelectorAll(
    '[data-testid="empty_state_header_text"], [data-testid="empty_state_body_text"]'
  )).map(node => (node.innerText || node.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase());
  const stateMatches = values => unavailableStateTexts.some(stateText =>
    values.some(value => stateText === value || stateText.startsWith(value))
  );
  const accountMissing = stateMatches([
    "this account doesn't exist", '此账号不存在'
  ]);
  const accountSuspended = stateMatches([
    'account suspended', '账号已被冻结'
  ]);
  const cloudflareChallenge = !hasTimeline && (
    Boolean(document.querySelector(
      '#challenge-form, #challenge-stage, #challenge-running, #cf-challenge-running, ' +
      'iframe[src*="challenges.cloudflare.com"]'
    )) ||
    ((has(['cloudflare']) || Boolean(document.querySelector(
      'script[src*="/cdn-cgi/challenge-platform/"]'
    ))) && has([
      'verifying you are human', 'verify you are human', 'checking your browser',
      'performing security verification', '正在进行安全验证', '验证您不是自动程序',
      '正在验证您是否是人类', '请验证您是人类'
    ]))
  );
  const verificationRequired =
    cloudflareChallenge ||
    path.includes('/account/access') ||
    path.includes('/i/flow/account-access') ||
    path.includes('/i/flow/verify') ||
    path.includes('/i/flow/challenge') ||
    Boolean(document.querySelector(
      'iframe[src*="arkoselabs"], iframe[src*="captcha"], [data-testid="ocfEnterTextTextInput"]'
    )) ||
    (!hasMain && has([
      'authenticate your account', 'verify your identity', 'confirm your identity',
      'prove you are human', 'complete the following actions', 'suspicious activity',
      '验证你的身份', '确认你的身份', '验证您的身份',
      '确认您的身份', '请完成以下操作', '可疑活动'
    ]));
  return {
    loginRequired: path.includes('/i/flow/login') || path === '/login' ||
      Boolean(document.querySelector('input[autocomplete="username"]')),
    verificationRequired,
    cloudflareChallenge,
    errorPage: Boolean(document.querySelector('[data-testid="error-detail"]')) ||
      ((!hasMain || !hasTimeline) && has([
        'rate limit exceeded', 'something went wrong', 'try reloading',
        'verify you are human', 'unusual activity', 'automated requests',
        'temporarily limited', '超过频率限制', '出错了，请尝试重新加载',
        '请验证您是人类', '异常活动', '自动请求', '暂时受到限制'
      ])),
    accountUnavailable: accountMissing || accountSuspended,
    accountUnavailableReason: accountSuspended ? 'suspended' : accountMissing ? 'missing' : '',
    hasMain,
    hasTimeline,
    path,
    title: (document.title || '').slice(0, 160),
    textSample: rawText.replace(/\s+/g, ' ').trim().slice(0, 300)
  };
}
"""

COINGLASS_LIQUIDATION_OPTION_JS = r"""
() => {
  const element = document.querySelector('.echarts-for-react');
  if (!element) return null;
  const reactKey = Object.keys(element).find(key => key.startsWith('__reactFiber$'));
  let fiber = reactKey ? element[reactKey] : null;
  let option = null;
  for (let index = 0; fiber && index < 18; index += 1, fiber = fiber.return) {
    const props = fiber.memoizedProps || {};
    if (props.option && Array.isArray(props.option.series)) {
      option = props.option;
      break;
    }
  }
  if (!option) return null;
  const prices = Array.isArray(option.xAxis) && Array.isArray(option.xAxis[0]?.data)
    ? option.xAxis[0].data
    : [];
  const currentSeries = option.series.find(series => series?.markLine?.data?.length);
  const currentIndex = Number(currentSeries?.markLine?.data?.[0]?.xAxis);
  const currentPrice = Number(prices[currentIndex]);
  const points = name => {
    const series = option.series.find(item => item?.name === name && item?.type === 'bar');
    const data = Array.isArray(series?.data) ? series.data : [];
    return data.map((raw, index) => ({
      price: Number(prices[index]),
      intensity: Number(typeof raw === 'number' ? raw : raw?.value)
    })).filter(point => Number.isFinite(point.price) && point.price > 0 &&
      Number.isFinite(point.intensity) && point.intensity > 0);
  };
  return {
    symbol: 'BTC',
    current_price: currentPrice,
    long_points: points('多单'),
    short_points: points('空单')
  };
}
"""

COINGLASS_LONG_SHORT_RATIO_JS = r"""
() => {
  const nodes = Array.from(document.querySelectorAll('*'));
  const valueFor = label => {
    const labelNode = nodes.find(node =>
      node.children.length === 0 && (node.textContent || '').trim() === label
    );
    const valueText = labelNode?.parentElement?.lastElementChild?.textContent || '';
    return Number(valueText.replace(/,/g, '').trim());
  };
  return {
    interval: 'day',
    long_users: valueFor('多单人数'),
    short_users: valueFor('空单人数'),
    ratio: valueFor('人数多空比')
  };
}
"""

COINGLASS_MARKET_STRUCTURE_JS = r"""
() => {
  const leafTexts = href => {
    const link = document.querySelector(`a.card-link[href="${href}"]`);
    if (!link) return [];
    return Array.from(link.querySelectorAll('*'))
      .filter(node => node.children.length === 0)
      .map(node => (node.textContent || '').trim())
      .filter(Boolean);
  };
  const dominance = leafTexts('/zh/pro/i/MarketCap');
  const hasLabel = dominance.some(text =>
    text.includes('BTC') && text.includes('市值占比')
  );
  const percentages = dominance.filter(text =>
    /^[+-]?\d+(?:\.\d+)?%$/.test(text.replace(/,/g, ''))
  );
  const amount = (path, label) => {
    for (const a of document.querySelectorAll(`a[href$="${path}"]`)) {
      const text = (a.textContent || '').replace(/\s/g, '');
      if (text.startsWith(label)) {
        const value = text.match(/\$[\d,.]+[万亿KMBT]?(?=[+-]|$)/);
        if (value) return value[0];
      }
    }
    return null;
  };
  return {
    dominance_change: hasLabel && percentages.length === 2 ? percentages[0] : '',
    dominance: hasLabel && percentages.length === 2 ? percentages[1] : '',
    derivatives_volume: amount('/zh/pro/futures/FuturesVolume', '24小时成交额'),
    open_interest: amount('/zh/pro/futures/Cryptofutures', '持仓'),
    liquidations: amount('/zh/liquidations', '24小时爆仓')
  };
}
"""

COINGLASS_BALANCE_TOTAL_JS = r"""
() => {
  const rows = Array.from(document.querySelectorAll('table tr'));
  const total = rows.find(row =>
    Array.from(row.querySelectorAll('td')).some(cell =>
      (cell.textContent || '').trim() === '总计'
    )
  );
  if (!total) return null;
  const cells = Array.from(total.querySelectorAll('td'))
    .map(cell => (cell.textContent || '').trim());
  if (cells.length < 5) return null;
  return {
    balance: cells[cells.length - 4],
    balance_change_24h: cells[cells.length - 3],
    balance_change_7d: cells[cells.length - 2],
    balance_change_30d: cells[cells.length - 1]
  };
}
"""

STATUS_AUTHOR_JS = r"""
statusId => {
  const statusPath = `/status/${statusId}`;
  const article = Array.from(document.querySelectorAll('article')).find(node =>
    Array.from(node.querySelectorAll('a[href*="/status/"]')).some(link =>
      (link.getAttribute('href') || '').split('?')[0].endsWith(statusPath)
    )
  );
  const userName = article?.querySelector('[data-testid="User-Name"]');
  if (!userName) return '';
  for (const link of Array.from(userName.querySelectorAll('a[href]'))) {
    const path = (link.getAttribute('href') || '').split('?')[0].replace(/\/$/, '');
    const match = path.match(/^\/([A-Za-z0-9_]{1,32})$/);
    if (match) return `@${match[1]}`;
  }
  return '';
}
"""


def record_page_health(
    diagnostics: dict[str, Any] | None,
    phase: str,
    health: dict[str, Any],
) -> None:
    if diagnostics is None:
        return
    diagnostics["page_health"] = {
        "phase": phase,
        "path": str(health.get("path") or "")[:200],
        "title": str(health.get("title") or "")[:160],
        "text_sample": str(health.get("textSample") or "")[:300],
        "login_required": bool(health.get("loginRequired")),
        "verification_required": bool(health.get("verificationRequired")),
        "cloudflare_challenge": bool(health.get("cloudflareChallenge")),
        "error_page": bool(health.get("errorPage")),
        "account_unavailable": bool(health.get("accountUnavailable")),
        "account_unavailable_reason": str(
            health.get("accountUnavailableReason") or ""
        )[:40],
        "has_main": bool(health.get("hasMain")),
    }


def recovery_timeout_ms(default_ms: int, deadline_monotonic: float | None) -> int:
    if deadline_monotonic is None:
        return default_ms
    remaining_ms = int((deadline_monotonic - time.monotonic()) * 1000)
    if remaining_ms <= 0:
        raise RecoveryBudgetExceeded("X recovery budget exhausted")
    return max(1, min(default_ms, remaining_ms))


def recovery_wait_for_timeout(
    page: Any,
    wait_ms: int,
    deadline_monotonic: float | None,
) -> None:
    bounded_ms = recovery_timeout_ms(wait_ms, deadline_monotonic)
    page.wait_for_timeout(bounded_ms)
    if bounded_ms < wait_ms:
        raise RecoveryBudgetExceeded("X recovery budget exhausted")


def navigate_x_page(
    page: Any,
    url: str | None,
    diagnostics: dict[str, Any] | None = None,
    phase: str = "page",
    deadline_monotonic: float | None = None,
) -> None:
    """Detect document challenges even when navigation itself raises."""
    challenge_status: int | None = None
    rate_limited = False

    def observe_response(response: Any) -> None:
        nonlocal challenge_status, rate_limited
        if response.request.resource_type != "document" or response.frame != page.main_frame:
            return
        if response.header_value("cf-mitigated") == "challenge":
            challenge_status = response.status
        if response.status == 429:
            rate_limited = True

    page.on("response", observe_response)
    try:
        options = {
            "wait_until": "domcontentloaded",
            "timeout": recovery_timeout_ms(45_000, deadline_monotonic),
        }
        try:
            response = page.reload(**options) if url is None else page.goto(url, **options)
        except Exception:
            if challenge_status is None and not rate_limited:
                raise
        else:
            if response is not None:
                observe_response(response)
    finally:
        page.remove_listener("response", observe_response)
    if challenge_status is not None:
        if diagnostics is not None:
            diagnostics["page_health"] = {
                "phase": phase,
                "verification_required": True,
                "cloudflare_challenge": True,
                "challenge_source": "response_header",
                "http_status": challenge_status,
            }
        raise RuntimeError(X_VERIFICATION_REQUIRED_ERROR) from None
    if rate_limited:
        if diagnostics is not None:
            diagnostics["page_health"] = {
                "phase": phase,
                "cloudflare_challenge": False,
                "error_page": True,
                "challenge_source": "response_status",
                "http_status": 429,
            }
        raise RuntimeError(X_RATE_LIMIT_ERROR) from None


def wait_for_x_page_ready(
    page: Any,
    wait_ms: int,
    deadline_monotonic: float | None,
) -> None:
    """Wait only until X exposes a usable state, up to the configured cap."""
    bounded_ms = recovery_timeout_ms(wait_ms, deadline_monotonic)
    started = time.monotonic()
    ready_at: float | None = None
    while True:
        health = page.evaluate(PAGE_HEALTH_JS)
        if any(
            health.get(key)
            for key in ("loginRequired", "verificationRequired", "errorPage", "accountUnavailable")
        ):
            return
        if health.get("hasMain"):
            if ready_at is None:
                ready_at = time.monotonic()
            settled_ms = int((time.monotonic() - ready_at) * 1000)
            if settled_ms >= min(X_PAGE_MIN_SETTLE_MS, bounded_ms):
                return
        else:
            ready_at = None
        elapsed_ms = int((time.monotonic() - started) * 1000)
        remaining_ms = bounded_ms - elapsed_ms
        if remaining_ms <= 0:
            return
        page.wait_for_timeout(min(200, remaining_ms))


def wait_for_x_scroll_content(
    page: Any,
    wait_ms: int,
    previous_article_count: int,
    deadline_monotonic: float | None,
) -> None:
    """Wait for lazy-loaded articles, returning early when the DOM advances."""
    bounded_ms = recovery_timeout_ms(wait_ms, deadline_monotonic)
    started = time.monotonic()
    min_settle_ms = min(X_SCROLL_MIN_SETTLE_MS, bounded_ms)
    while True:
        article_count = int(
            page.evaluate("() => document.querySelectorAll('article').length") or 0
        )
        elapsed_ms = int((time.monotonic() - started) * 1000)
        if article_count > previous_article_count and elapsed_ms >= min_settle_ms:
            return
        remaining_ms = bounded_ms - elapsed_ms
        if remaining_ms <= 0:
            return
        page.wait_for_timeout(min(150, remaining_ms))


def ensure_x_page_healthy(
    page: Any,
    account_page: bool = False,
    diagnostics: dict[str, Any] | None = None,
    phase: str = "page",
    deadline_monotonic: float | None = None,
) -> None:
    recovery_timeout_ms(30_000, deadline_monotonic)
    health = page.evaluate(PAGE_HEALTH_JS)
    if not health.get("hasMain") and not any(
        health.get(key)
        for key in (
            "loginRequired",
            "verificationRequired",
            "errorPage",
            "accountUnavailable",
        )
    ):
        navigate_x_page(page, None, diagnostics, phase, deadline_monotonic)
        recovery_wait_for_timeout(page, 2500, deadline_monotonic)
        health = page.evaluate(PAGE_HEALTH_JS)
    if health.get("loginRequired"):
        record_page_health(diagnostics, phase, health)
        raise RuntimeError(X_AUTHENTICATION_REQUIRED_ERROR)
    if health.get("verificationRequired"):
        record_page_health(diagnostics, phase, health)
        raise RuntimeError(X_VERIFICATION_REQUIRED_ERROR)
    if health.get("errorPage"):
        record_page_health(diagnostics, phase, health)
        raise RuntimeError(X_RATE_LIMIT_ERROR)
    if account_page and health.get("accountUnavailable"):
        record_page_health(diagnostics, phase, health)
        raise RuntimeError(ACCOUNT_UNAVAILABLE_ERROR)
    if not health.get("hasMain"):
        record_page_health(diagnostics, phase, health)
        raise RuntimeError(PAGE_RENDER_ERROR)


def new_x_context(browser: Any, cookies: list[dict[str, Any]]) -> Any:
    context = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai")
    context.route("**/*", route_static_assets)
    context.add_cookies(cookies)
    return context


def close_x_scan_resource(resource: Any, label: str) -> None:
    # Cleanup must not replace an in-flight scan error and its partial results.
    preserving_error = sys.exc_info()[0] is not None
    try:
        resource.close()
    except Exception as exc:
        if not preserving_error:
            raise
        print(
            f"[x-scan-cleanup] {label} close failed: {type(exc).__name__}",
            file=sys.stderr, flush=True,
        )


def chromium_launch_env() -> dict[str, str]:
    env = dict(os.environ)
    env["CHROME_LOG_FILE"] = os.devnull
    return env


def chromium_log_file_arg() -> str:
    return f"--log-file={os.devnull}"


def cleanup_chromium_debug_log() -> None:
    path = ROOT / "debug.log"
    try:
        path.unlink()
    except FileNotFoundError:
        return
    except OSError as exc:
        print(
            f"[chromium-log-cleanup] skipped {path.name}: {type(exc).__name__}: {exc}",
            file=sys.stderr,
            flush=True,
        )


def select_liquidation_levels(
    points: Any,
    current_price: float,
    direction: str,
) -> list[dict[str, float]]:
    levels: list[dict[str, float]] = []
    if not isinstance(points, list):
        return []
    for point in points:
        if not isinstance(point, dict):
            continue
        try:
            price = float(point.get("price"))
            intensity = float(point.get("intensity"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(price) or not math.isfinite(intensity) or price <= 0 or intensity <= 0:
            continue
        distance_percent = (price - current_price) / current_price * 100
        if direction == "long" and distance_percent >= 0:
            continue
        if direction == "short" and distance_percent <= 0:
            continue
        levels.append({
            "price": price,
            "intensity": intensity,
            "distance_percent": distance_percent,
        })
    return sorted(levels, key=lambda level: abs(level["distance_percent"]))


def normalize_hyperliquid_liquidation(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("missing CoinGlass liquidation chart data")
    try:
        current_price = float(raw.get("current_price"))
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid CoinGlass current price") from exc
    if not math.isfinite(current_price) or current_price <= 0:
        raise ValueError("out-of-range CoinGlass current price")
    long_levels = select_liquidation_levels(raw.get("long_points"), current_price, "long")
    short_levels = select_liquidation_levels(raw.get("short_points"), current_price, "short")
    if not long_levels or not short_levels:
        raise ValueError("missing CoinGlass long or short liquidation levels")
    return {
        "symbol": "BTC",
        "current_price": current_price,
        "long_levels": long_levels,
        "short_levels": short_levels,
    }


def normalize_hyperliquid_long_short_ratio(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("missing CoinGlass long-short ratio data")
    try:
        long_users = int(float(raw.get("long_users")))
        short_users = int(float(raw.get("short_users")))
        ratio = float(raw.get("ratio"))
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid CoinGlass long-short ratio data") from exc
    if long_users <= 0 or short_users <= 0 or not math.isfinite(ratio) or ratio <= 0:
        raise ValueError("out-of-range CoinGlass long-short ratio data")
    calculated_ratio = long_users / short_users
    if abs(ratio - calculated_ratio) > max(0.02, calculated_ratio * 0.02):
        raise ValueError("inconsistent CoinGlass long-short ratio data")
    return {
        "interval": "day",
        "long_users": long_users,
        "short_users": short_users,
        "ratio": ratio,
    }


def normalize_coinglass_market_structure(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict):
        raise ValueError("missing CoinGlass market structure data")

    def parse_number(value: Any, suffix: str = "") -> float:
        text = str(value).strip().replace(",", "")
        if suffix and text.endswith(suffix):
            text = text[:-len(suffix)].strip()
        return float(text)

    normalized: dict[str, float] = {}
    units = {"": 1, "万": 1e4, "亿": 1e8, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}
    for field in ("derivatives_volume", "open_interest", "liquidations"):
        match = re.fullmatch(r"\$(\d+(?:,\d{3})*(?:\.\d+)?)([万亿KMBT]?)", str(raw.get(field)))
        if match:
            amount = parse_number(match[1]) * units[match[2]]
            if 0 < amount < math.inf:
                normalized[field] = amount
    if "dominance" in raw:
        try:
            dominance = parse_number(raw.get("dominance"), "%")
            dominance_change = parse_number(raw.get("dominance_change"), "%")
        except (TypeError, ValueError):
            pass
        else:
            if math.isfinite(dominance_change) and 0 < dominance <= 100:
                normalized.update(
                    btc_dominance=dominance,
                    btc_dominance_change_24h=dominance_change,
                )
    if "balance" not in raw:
        if normalized:
            return normalized
        raise ValueError("missing CoinGlass balance and dominance data")
    try:
        balance_text = str(raw.get("balance") or "").strip()
        balance_multiplier = 1e4 if balance_text.endswith("万") else 1.0
        balance = parse_number(balance_text, "万") * balance_multiplier
        balance_change_24h = parse_number(raw.get("balance_change_24h"))
        balance_change_7d = parse_number(raw.get("balance_change_7d"))
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid CoinGlass market structure data") from exc
    balance_changes = (balance_change_24h, balance_change_7d)
    values = (balance, *balance_changes)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("non-finite CoinGlass market structure data")
    if (
        balance <= 0
        or any(abs(change) > balance for change in balance_changes)
    ):
        raise ValueError("out-of-range CoinGlass market structure data")
    normalized.update({
        "exchange_balance": balance,
        "exchange_balance_change_24h": balance_change_24h,
        "exchange_balance_change_7d": balance_change_7d,
    })
    try:
        change = parse_number(raw.get("balance_change_30d"))
    except (TypeError, ValueError):
        change = None
    if change is not None and abs(change) <= balance:
        normalized["exchange_balance_change_30d"] = change
    return normalized


def fetch_coinglass_live() -> dict[str, Any]:
    try:
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError
        from playwright.async_api import async_playwright
    except Exception as exc:
        raise RuntimeError("missing playwright for CoinGlass pages") from exc

    async def collect_snapshot() -> dict[str, Any]:
        chrome_path = os.environ.get("CHROME_PATH", "").strip() or None
        async with async_playwright() as playwright:
            launch_kwargs: dict[str, Any] = {
                "headless": True,
                "args": [
                    "--disable-gpu",
                    "--disable-logging",
                    chromium_log_file_arg(),
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
                "env": chromium_launch_env(),
            }
            if chrome_path:
                launch_kwargs["executable_path"] = chrome_path
            browser = await playwright.chromium.launch(**launch_kwargs)
            try:
                if sys.platform.startswith("win"):
                    user_agent_platform = "Windows NT 10.0; Win64; x64"
                elif sys.platform == "darwin":
                    user_agent_platform = "Macintosh; Intel Mac OS X 10_15_7"
                else:
                    user_agent_platform = "X11; Linux x86_64"
                user_agent = (
                    f"Mozilla/5.0 ({user_agent_platform}) AppleWebKit/537.36 "
                    f"(KHTML, like Gecko) Chrome/{browser.version} Safari/537.36"
                )
                context = await browser.new_context(
                    locale="zh-CN",
                    timezone_id="Asia/Shanghai",
                    user_agent=user_agent,
                    extra_http_headers={"Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
                )
                try:
                    async def route_assets(route: Any) -> None:
                        if route.request.resource_type in {"image", "media", "font"}:
                            await route.abort()
                        else:
                            await route.continue_()

                    await context.route("**/*", route_assets)

                    async def read_page(url: str, script: str, normalize: Any) -> Any:
                        page = await context.new_page()
                        try:
                            try:
                                await page.goto(
                                    url,
                                    wait_until="domcontentloaded",
                                    timeout=15_000,
                                )
                            except PlaywrightTimeoutError:
                                pass
                            deadline = time.monotonic() + COINGLASS_PAGE_WAIT_SECONDS
                            last_error: Exception | None = None
                            partial = {}
                            while time.monotonic() < deadline:
                                raw = await page.evaluate(script)
                                try:
                                    data = normalize(raw)
                                    if url != COINGLASS_MARKET_OVERVIEW_URL:
                                        return data
                                    partial.update(data)
                                    if all(k in partial for k in (
                                        "btc_dominance", "derivatives_volume", "open_interest", "liquidations",
                                    )):
                                        return partial
                                except (TypeError, ValueError, OverflowError) as exc:
                                    last_error = exc
                                await page.wait_for_timeout(500)
                            if partial:
                                return partial
                            raise ValueError(f"CoinGlass page data timeout: {last_error}")
                        finally:
                            await page.close()

                    raw_results = await asyncio.gather(
                        read_page(
                            COINGLASS_HYPERLIQUID_LIQUIDATION_URL,
                            COINGLASS_LIQUIDATION_OPTION_JS,
                            normalize_hyperliquid_liquidation,
                        ),
                        read_page(
                            COINGLASS_HYPERLIQUID_LONG_SHORT_RATIO_URL,
                            COINGLASS_LONG_SHORT_RATIO_JS,
                            normalize_hyperliquid_long_short_ratio,
                        ),
                        read_page(
                            COINGLASS_MARKET_OVERVIEW_URL,
                            COINGLASS_MARKET_STRUCTURE_JS,
                            normalize_coinglass_market_structure,
                        ),
                        read_page(
                            COINGLASS_BALANCE_URL,
                            COINGLASS_BALANCE_TOTAL_JS,
                            normalize_coinglass_market_structure,
                        ),
                        return_exceptions=True,
                    )
                    snapshot: dict[str, Any] = {}
                    errors: list[str] = []
                    for name, result in zip(
                        ("liquidation", "long_short_ratio", "market", "balance"), raw_results,
                    ):
                        if isinstance(result, BaseException):
                            errors.append(f"{name}:{type(result).__name__}: {result}")
                        elif name == "liquidation":
                            snapshot.update(result)
                        elif name == "long_short_ratio":
                            snapshot[name] = result
                        else:
                            snapshot.setdefault("market_structure", {}).update(result)
                    if not snapshot:
                        detail = ", ".join(errors) or "no usable live data"
                        raise ValueError(f"CoinGlass live snapshot unavailable: {detail}")
                    snapshot["_captured_at"] = cn_now().isoformat(timespec="seconds")
                    if errors:
                        snapshot["_partial_errors"] = errors
                    return snapshot
                finally:
                    await context.close()
            finally:
                try:
                    await browser.close()
                finally:
                    cleanup_chromium_debug_log()

    return asyncio.run(collect_snapshot())


def fetch_coinglass_snapshot() -> dict[str, Any]:
    # CoinGlass is live-only. A failed page must not turn an old snapshot into
    # a current-looking liquidation or market-structure value.
    started_at = time.monotonic()
    last_error: Exception | None = None
    for attempt in range(COINGLASS_LIVE_RETRIES + 1):
        try:
            snapshot = fetch_coinglass_live()
            print(
                f"[coinglass] live fields={','.join(sorted(key for key in snapshot if not key.startswith('_')))} "
                f"elapsed={time.monotonic() - started_at:.1f}s",
                file=sys.stderr,
            )
            for error in snapshot.get("_partial_errors", []):
                print(f"[coinglass-partial] {str(error).partition(chr(10))[0][:240]}", file=sys.stderr)
            return snapshot
        except Exception as exc:
            last_error = exc
            if attempt < COINGLASS_LIVE_RETRIES:
                print(
                    f"[coinglass-retry] attempt={attempt + 1}/{COINGLASS_LIVE_RETRIES} "
                    f"reason={type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
                time.sleep(1.0)
    exc = last_error or RuntimeError("CoinGlass live fetch failed")
    print(
        f"[coinglass-error] {type(exc).__name__}: {exc}",
        file=sys.stderr,
    )
    return {}


def scrape_handle_url(
    page: Any,
    handle: str,
    url: str,
    account_page: bool,
    cutoff_ms: int,
    limit: int,
    scrolls: int,
    page_wait_ms: int,
    scroll_wait_ms: int,
    diagnostics: dict[str, Any] | None,
    merged: dict[str, dict[str, Any]],
    deadline_monotonic: float | None = None,
) -> None:
    navigate_x_page(
        page, url, diagnostics, "profile" if account_page else "search_fallback",
        deadline_monotonic,
    )
    wait_for_x_page_ready(page, page_wait_ms, deadline_monotonic)
    ensure_x_page_healthy(
        page,
        account_page=account_page,
        diagnostics=diagnostics,
        phase="profile" if account_page else "search_fallback",
        deadline_monotonic=deadline_monotonic,
    )
    unchanged_rounds = 0
    visible_article_keys: set[str] = set()
    for round_index in range(scrolls + 1):
        recovery_timeout_ms(30_000, deadline_monotonic)
        expanded = int(page.evaluate(EXPAND_TWEETS_JS) or 0)
        if expanded:
            recovery_wait_for_timeout(page, 250, deadline_monotonic)
        payload = page.evaluate(EXTRACT_JS, {"handle": handle, "cutoffMs": cutoff_ms, "maxItems": limit * 2})
        rows = payload.get("rows", [])
        current_article_keys = {str(key) for key in payload.get("articleKeys", []) if key}
        new_article_keys = current_article_keys - visible_article_keys
        visible_article_keys.update(current_article_keys)
        for row in rows:
            key = str(row.get("url") or f"{handle}:{row.get('created_at')}:{row.get('text','')[:80]}")
            merged[key] = row
        if diagnostics is not None:
            diagnostics["scroll_rounds"] += 1
        if account_page and diagnostics is not None:
            diagnostics["profile_tweets"] = len(merged)
        if len(merged) >= limit:
            break
        if not new_article_keys:
            unchanged_rounds += 1
        else:
            unchanged_rounds = 0
        if unchanged_rounds >= 2 and round_index + 1 >= MIN_SCROLL_ROUNDS:
            if diagnostics is not None:
                diagnostics["early_stops"] += 1
            break
        if round_index >= scrolls:
            break
        page.mouse.wheel(0, 1800)
        wait_for_x_scroll_content(
            page,
            scroll_wait_ms,
            len(current_article_keys),
            deadline_monotonic,
        )


def scrape_handle(
    page: Any,
    handle: str,
    hours: int,
    limit: int,
    scrolls: int,
    page_wait_ms: int,
    scroll_wait_ms: int,
    search_fallback: bool,
    diagnostics: dict[str, Any] | None = None,
    deadline_monotonic: float | None = None,
) -> list[dict[str, Any]]:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    clean_handle = handle.lstrip("@")
    if diagnostics is not None:
        diagnostics.setdefault("profile_tweets", 0)
        diagnostics.setdefault("search_fallback_used", False)
        diagnostics.setdefault("scroll_rounds", 0)
        diagnostics.setdefault("early_stops", 0)
    cutoff_ms = int((dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).timestamp() * 1000)
    urls = [
        f"https://x.com/{urllib.parse.quote(clean_handle)}",
        "https://x.com/search?" + urllib.parse.urlencode({"q": f"from:{clean_handle}", "src": "typed_query", "f": "live"}),
    ]
    if not search_fallback:
        urls = urls[:1]
    merged: dict[str, dict[str, Any]] = {}
    for url_index, url in enumerate(urls):
        if url_index > 0 and merged:
            break
        if url_index > 0 and diagnostics is not None:
            diagnostics["search_fallback_used"] = True
        if len(merged) >= limit:
            break
        try:
            scrape_handle_url(
                page,
                handle,
                url,
                url_index == 0,
                cutoff_ms,
                limit,
                scrolls,
                page_wait_ms,
                scroll_wait_ms,
                diagnostics,
                merged,
                deadline_monotonic,
            )
        except Exception as exc:
            if (
                url_index == 0
                or str(exc) in (*X_SCAN_STOP_ERRORS, PAGE_RENDER_ERROR)
                or isinstance(exc, PlaywrightTimeoutError)
            ):
                raise
            if diagnostics is not None:
                diagnostics["search_fallback_error"] = f"{type(exc).__name__}: {exc}"
                diagnostics["search_fallback_failed"] = True
            print(
                f"[search-fallback-skip] {handle} error={type(exc).__name__}: {exc}",
                file=sys.stderr,
                flush=True,
            )
            break
    rows = sorted(merged.values(), key=lambda x: x.get("created_at_ms", 0), reverse=True)
    return rows[:limit]


def scrape_handle_search_fallback(
    page: Any,
    handle: str,
    hours: int,
    limit: int,
    scrolls: int,
    page_wait_ms: int,
    scroll_wait_ms: int,
    diagnostics: dict[str, Any],
    deadline_monotonic: float | None = None,
) -> list[dict[str, Any]]:
    clean_handle = handle.lstrip("@")
    cutoff_ms = int(
        (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).timestamp()
        * 1000
    )
    diagnostics["search_fallback_used"] = True
    merged: dict[str, dict[str, Any]] = {}
    url = "https://x.com/search?" + urllib.parse.urlencode(
        {"q": f"from:{clean_handle}", "src": "typed_query", "f": "live"}
    )
    scrape_handle_url(
        page,
        handle,
        url,
        False,
        cutoff_ms,
        limit,
        scrolls,
        page_wait_ms,
        scroll_wait_ms,
        diagnostics,
        merged,
        deadline_monotonic,
    )
    rows = sorted(
        merged.values(),
        key=lambda item: item.get("created_at_ms", 0),
        reverse=True,
    )
    return rows[:limit]


def fmt_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    minutes, sec = divmod(seconds, 60)
    if minutes:
        return f"{minutes}m{sec:02d}s"
    return f"{sec}s"


def local_cdp_url(value: str) -> str:
    try:
        endpoint = urllib.parse.urlsplit(value)
        port = endpoint.port
    except ValueError:
        raise argparse.ArgumentTypeError("invalid local Chrome CDP URL") from None
    if (
        endpoint.scheme not in {"http", "https", "ws", "wss"}
        or endpoint.hostname not in {"localhost", "127.0.0.1", "::1"}
        or endpoint.username is not None
        or endpoint.password is not None
        or endpoint.query
        or endpoint.fragment
        or port == 0
    ):
        raise argparse.ArgumentTypeError(
            "CDP must use a loopback URL without credentials or query parameters"
        )
    return value


def cloudflare_cdp_probe(
    kols: list[dict[str, str]],
    hours: int,
    limit: int,
    scrolls: int,
    page_wait_ms: int,
    scroll_wait_ms: int,
    search_fallback: bool,
    cookie_cdp_url: str | None = None,
) -> dict[str, Any]:
    if (
        not 1 <= len(kols) <= 2 or hours <= 0 or not 1 <= limit <= 8
        or not 0 <= scrolls <= 6 or not 0 <= page_wait_ms <= 6000
        or not 0 <= scroll_wait_ms <= 2000
        or any(not canonical_handle(item.get("handle")) for item in kols)
    ):
        raise ValueError("Cloudflare CDP probe exceeds its bounded scan parameters")
    if cookie_cdp_url is not None:
        cookie_cdp_url = local_cdp_url(cookie_cdp_url)
    output: dict[str, Any] = {
        "backend": "cloudflare_cdp",
        "cookie_source": "szwechat8" if cookie_cdp_url else "project_env",
        "status": "error", "error": "", "coverage": "bounded_scan", "results": [],
    }
    started = time.monotonic()
    cookies: list[dict[str, Any]] = []
    phase = "configuration"
    remote = None
    try:
        token = os.environ.get("CLOUDFLARE_BROWSER_API_TOKEN", "").strip()
        if not token:
            raise RuntimeError("missing browser token")
        account_id = cloudflare_browser_account_id()
        phase = "playwright"
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            try:
                if cookie_cdp_url:
                    phase = "local_connection"
                    local = playwright.chromium.connect_over_cdp(
                        cookie_cdp_url, no_defaults=True, timeout=15_000,
                    )
                    if not local.contexts:
                        raise RuntimeError("no local browser context")
                    context = local.contexts[0]
                    owned_page = context.new_page()
                    try:
                        phase = "profile_verification"
                        owned_page.goto(
                            "chrome://version", wait_until="domcontentloaded", timeout=10_000,
                        )
                        path = owned_page.evaluate(
                            "() => document.querySelector('#profile_path')?.textContent?.trim() || ''"
                        )
                        parts = str(path).replace("\\", "/").rstrip("/").casefold().split("/")
                        if parts[:3] != ["d:", "google缓存", "szwechat8"]:
                            raise RuntimeError("wrong profile")
                        output["source_profile_verified"] = True
                        phase = "source_cookies"
                        source_cookies = context.cookies("https://x.com")
                        for name in ("auth_token", "ct0"):
                            matching = [
                                item for item in source_cookies
                                if item.get("name") == name and item.get("domain") in {".x.com", "x.com"}
                                and item.get("path") == "/" and item.get("value")
                            ]
                            if not matching or len({item["value"] for item in matching}) != 1:
                                raise RuntimeError("missing or ambiguous source cookie")
                            cookie = matching[0]
                            expires = cookie.get("expires", -1)
                            if expires > 0 and expires <= time.time():
                                raise RuntimeError("expired source cookie")
                            cookies.append({
                                key: cookie[key]
                                for key in ("name", "value", "domain", "path", "secure", "httpOnly", "sameSite")
                            })
                    finally:
                        owned_page.close()
                else:
                    phase = "source_cookies"
                    cookies = [
                        item for item in cookies_from_env() if item["domain"] == ".x.com"
                    ]
                phase = "cloudflare_connection"
                remote = playwright.chromium.connect_over_cdp(
                    f"wss://api.cloudflare.com/client/v4/accounts/{account_id}"
                    "/browser-rendering/devtools/browser?keep_alive=10000",
                    headers={"Authorization": f"Bearer {token}"}, timeout=20_000,
                )
                if not remote.contexts:
                    raise RuntimeError("no Cloudflare browser context")
                context = remote.contexts[0]
                context.add_cookies(cookies)
                page = context.new_page()
                deadline = time.monotonic() + 90
                phase = "home"
                navigate_x_page(
                    page, "https://x.com/home", phase="cloudflare_home",
                    deadline_monotonic=deadline,
                )
                wait_for_x_page_ready(page, max(page_wait_ms, 5000), deadline)
                ensure_x_page_healthy(page, phase="cloudflare_home", deadline_monotonic=deadline)
                if urllib.parse.urlsplit(page.url).path != "/home":
                    raise RuntimeError(X_AUTHENTICATION_REQUIRED_ERROR)
                output["home_healthy"] = True
                cutoff_ms = int(
                    (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).timestamp() * 1000
                )
                for kol in kols:
                    handle = canonical_handle(kol["handle"])
                    diagnostics: dict[str, Any] = {
                        "profile_tweets": 0, "search_fallback_used": False,
                        "scroll_rounds": 0, "early_stops": 0,
                    }
                    merged: dict[str, dict[str, Any]] = {}
                    phase = "profile"
                    scrape_handle_url(
                        page, handle, f"https://x.com/{handle.lstrip('@')}", True,
                        cutoff_ms, limit, scrolls, page_wait_ms, scroll_wait_ms,
                        diagnostics, merged, deadline,
                    )
                    if search_fallback and not merged:
                        phase = "search"
                        diagnostics["search_fallback_used"] = True
                        search_url = "https://x.com/search?" + urllib.parse.urlencode({
                            "q": f"from:{handle.lstrip('@')}", "src": "typed_query", "f": "live",
                        })
                        scrape_handle_url(
                            page, handle, search_url, False,
                            cutoff_ms, limit, scrolls, page_wait_ms, scroll_wait_ms,
                            diagnostics, merged, deadline,
                        )
                        if urllib.parse.urlsplit(page.url).path != "/search":
                            raise RuntimeError(X_AUTHENTICATION_REQUIRED_ERROR)
                    tweets = sorted(
                        merged.values(), key=lambda item: item.get("created_at_ms", 0), reverse=True,
                    )[:limit]
                    output["results"].append({
                        "handle": handle, "status": "ok", "tweet_count": len(tweets),
                        "scroll_rounds": diagnostics["scroll_rounds"],
                        "search_fallback_used": diagnostics["search_fallback_used"],
                        "recent_created_at_utc": [item.get("created_at") for item in tweets],
                    })
                output["status"] = "ok"
            finally:
                if remote is not None:
                    try:
                        remote.close()
                        output["remote_closed"] = True
                    except Exception:
                        output["remote_closed"] = False
                        output["status"] = "error"
                        output["error"] = "cloudflare_close_failed"
    except Exception as exc:
        output["status"] = "error"
        output["failure_phase"] = phase
        output["error"] = {
            X_VERIFICATION_REQUIRED_ERROR: "verification_required",
            X_AUTHENTICATION_REQUIRED_ERROR: "authentication_required",
            X_RATE_LIMIT_ERROR: "x_rate_limit",
            PAGE_RENDER_ERROR: "page_render_failed",
            ACCOUNT_UNAVAILABLE_ERROR: "account_unavailable",
        }.get(str(exc), f"{phase}_failed")
    finally:
        cookies.clear()
    output["elapsed_seconds"] = round(time.monotonic() - started, 1)
    return output


def scrape_all_cdp(
    playwright: Any,
    endpoint: str,
    kols: list[dict[str, str]],
    hours: int,
    limit: int,
    scrolls: int,
    page_wait_ms: int,
    scroll_wait_ms: int,
    search_fallback: bool,
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    endpoint = local_cdp_url(endpoint)
    started = time.monotonic()
    try:
        browser = playwright.chromium.connect_over_cdp(
            endpoint, no_defaults=True, timeout=15_000,
        )
    except Exception:
        raise RuntimeError(
            "cannot connect to local Chrome; open the selected Google shortcut with CDP enabled"
        ) from None
    if not browser.contexts:
        raise RuntimeError("local Chrome has no existing browser context")
    # Use the selected profile as-is and close only the tab owned by this scan.
    page = browser.contexts[0].new_page()
    results: list[dict[str, Any]] = []
    active_phase = "home"
    active_handle = ""
    active_diagnostics: dict[str, Any] = {}
    page_failure_streak = 0
    try:
        page.goto("chrome://version", wait_until="domcontentloaded", timeout=10_000)
        profile_path = page.evaluate(
            "() => document.querySelector('#profile_path')?.textContent?.trim() || ''"
        )
        profile_parts = str(profile_path).replace("\\", "/").rstrip("/").casefold().split("/")
        if profile_parts[:3] != ["d:", "google缓存", "szwechat8"]:
            raise RuntimeError(
                "CDP is not connected to Google szwechat8; verify the Chrome profile and loopback address"
            )
        navigate_x_page(page, "https://x.com/home", active_diagnostics, phase="home")
        wait_for_x_page_ready(page, max(page_wait_ms, 5000), None)
        ensure_x_page_healthy(page, diagnostics=active_diagnostics, phase="home")
        for index, kol in enumerate(kols, 1):
            diagnostics: dict[str, Any] = {
                "profile_tweets": 0,
                "search_fallback_used": False,
                "scroll_rounds": 0,
                "early_stops": 0,
                "page_retries": 0,
                "rename_checks": 0,
                "browser_source": "local_cdp",
            }
            if kol.get("auto_recheck_paused"):
                results.append({
                    **kol, "status": "paused", "error": "", "tweets": [],
                    "diagnostics": {**diagnostics, "auto_recheck_paused": True},
                })
                continue
            active_phase = "profile"
            active_handle = kol["handle"]
            active_diagnostics = diagnostics
            try:
                tweets = scrape_handle(
                    page, kol["handle"], hours, limit, scrolls,
                    page_wait_ms, scroll_wait_ms, search_fallback, diagnostics,
                )
            except Exception as exc:
                if str(exc) in X_SCAN_STOP_ERRORS:
                    raise
                tweets, status, error = [], "error", f"{type(exc).__name__}: {exc}"
                render_failure = (
                    str(exc) == PAGE_RENDER_ERROR
                    or isinstance(exc, PlaywrightTimeoutError)
                )
                diagnostics["deferred_recovery"] = render_failure
                page_failure_streak = page_failure_streak + 1 if render_failure else 0
            else:
                status, error = "ok", ""
                page_failure_streak = 0
            results.append({
                **kol, "status": status, "error": error, "tweets": tweets,
                "diagnostics": diagnostics,
            })
            print(
                f"[scan {index}/{len(kols)}] {kol['handle']} {status} tweets={len(tweets)}",
                file=sys.stderr,
                flush=True,
            )
            if page_failure_streak >= GLOBAL_PAGE_FAILURE_STREAK:
                raise RuntimeError(GLOBAL_PAGE_DEFERRED_ERROR)
        failed_page = next((
            item for item in results
            if item.get("diagnostics", {}).get("deferred_recovery")
        ), None)
        if failed_page is not None:
            active_phase = "profile"
            active_handle = failed_page["handle"]
            active_diagnostics = failed_page["diagnostics"]
            raise RuntimeError(PAGE_RENDER_ERROR)
    except Exception as exc:
        if str(exc) in (
            *X_SCAN_STOP_ERRORS, PAGE_RENDER_ERROR, GLOBAL_PAGE_DEFERRED_ERROR,
        ):
            raise XScanInterrupted(
                str(exc), results, phase=active_phase,
                handle=active_handle, diagnostics=active_diagnostics,
            ) from None
        raise
    finally:
        close_x_scan_resource(page, "owned_tab")
    return results, {"x_total": time.monotonic() - started}


def scrape_all(
    kols: list[dict[str, str]],
    hours: int,
    limit: int,
    scrolls: int,
    headless: bool,
    page_wait_ms: int,
    scroll_wait_ms: int,
    search_fallback: bool,
    cdp_url: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright
    except Exception as exc:
        raise RuntimeError("missing playwright; run: python -m pip install playwright && python -m playwright install chromium") from exc

    if cdp_url is not None:
        with sync_playwright() as p:
            return scrape_all_cdp(
                p, cdp_url, kols, hours, limit, scrolls,
                page_wait_ms, scroll_wait_ms, search_fallback,
            )

    cookies = cookies_from_env()
    chrome_path = os.environ.get("CHROME_PATH", "").strip() or None
    results: list[dict[str, Any]] = []
    phase_timings: dict[str, float] = {}
    scan_started = time.monotonic()
    active_phase = "home"
    active_handle = ""
    active_diagnostics: dict[str, Any] = {}
    with sync_playwright() as p:
        launch_args = [
            "--disable-gpu",
            "--disable-logging",
            chromium_log_file_arg(),
            "--no-first-run",
            "--no-default-browser-check",
        ]
        launch_kwargs: dict[str, Any] = {
            "headless": headless,
            "args": launch_args,
            "env": chromium_launch_env(),
        }
        if chrome_path:
            launch_kwargs["executable_path"] = chrome_path
        browser = p.chromium.launch(**launch_kwargs)
        try:
            context = new_x_context(browser, cookies)
            try:
                page = context.new_page()
                home_diagnostics: dict[str, Any] = {}
                active_diagnostics = home_diagnostics
                try:
                    navigate_x_page(page, "https://x.com/home", home_diagnostics, "home")
                    wait_for_x_page_ready(page, max(page_wait_ms, 5000), None)
                    ensure_x_page_healthy(
                        page,
                        diagnostics=home_diagnostics,
                        phase="home",
                    )
                except Exception as exc:
                    home_shell_error = str(exc) == PAGE_RENDER_ERROR or isinstance(
                        exc,
                        PlaywrightTimeoutError,
                    )
                    if not home_shell_error:
                        raise
                    print(
                        f"[x-home-warning] {type(exc).__name__}: {exc} "
                        f"diagnostics={json.dumps(home_diagnostics, ensure_ascii=False)} "
                        "continuing=profiles",
                        file=sys.stderr,
                        flush=True,
                    )
                else:
                    print(
                        f"[x-home] url={page.url} title={page.title()[:80]}",
                        file=sys.stderr,
                        flush=True,
                    )
                total_kols = len(kols)
                planned_profile_loads = sum(
                    1 for kol in kols if not kol.get("auto_recheck_paused")
                )
                durations: list[float] = []
                profile_started = time.monotonic()
                page_failure_streak = 0
                for index, kol in enumerate(kols, 1):
                    handle = kol["handle"]
                    if kol.get("auto_recheck_paused"):
                        next_recheck_date = str(kol.get("next_recheck_date") or "")
                        print(
                            f"[scan {index}/{total_kols}] {handle} paused "
                            f"next_recheck={next_recheck_date}",
                            file=sys.stderr,
                            flush=True,
                        )
                        results.append({
                            **kol,
                            "status": "paused",
                            "error": "",
                            "tweets": [],
                            "diagnostics": {
                                "profile_tweets": 0,
                                "search_fallback_used": False,
                                "scroll_rounds": 0,
                                "early_stops": 0,
                                "page_retries": 0,
                                "rename_checks": 0,
                                "auto_recheck_paused": True,
                            },
                        })
                        continue
                    started = time.time()
                    print(f"[scan {index}/{total_kols}] {handle} start", file=sys.stderr, flush=True)
                    diagnostics: dict[str, Any] = {
                        "profile_tweets": 0,
                        "search_fallback_used": False,
                        "scroll_rounds": 0,
                        "early_stops": 0,
                        "page_retries": 0,
                        "rename_checks": 0,
                    }
                    active_phase = "profile"
                    active_handle = handle
                    active_diagnostics = diagnostics
                    rename_attempted = False
                    final_page_error = False
                    while True:
                        try:
                            tweets = scrape_handle(
                                page,
                                handle,
                                hours,
                                limit,
                                scrolls,
                                page_wait_ms,
                                scroll_wait_ms,
                                False,
                                diagnostics,
                            )
                        except Exception as exc:
                            if str(exc) in X_SCAN_STOP_ERRORS:
                                raise
                            if str(exc) == ACCOUNT_UNAVAILABLE_ERROR and not rename_attempted:
                                rename_attempted = True
                                try:
                                    renamed_handle, checked = recover_renamed_handle(
                                        page, handle, page_wait_ms, diagnostics,
                                    )
                                    diagnostics["rename_checks"] = checked
                                    if renamed_handle:
                                        record_handle_alias(handle, renamed_handle)
                                except Exception as recovery_exc:
                                    if str(recovery_exc) in X_SCAN_STOP_ERRORS:
                                        raise
                                    diagnostics["rename_error"] = f"{type(recovery_exc).__name__}: {recovery_exc}"
                                    renamed_handle = ""
                                if renamed_handle:
                                    previous_handle = handle
                                    kol.setdefault("configured_handle", previous_handle)
                                    kol["handle"] = renamed_handle
                                    handle = renamed_handle
                                    active_handle = handle
                                    diagnostics["renamed_from"] = previous_handle
                                    diagnostics["renamed_to"] = renamed_handle
                                    print(
                                        f"[account-renamed] {previous_handle} -> {renamed_handle} verified; retrying",
                                        file=sys.stderr,
                                        flush=True,
                                    )
                                    continue
                                print(
                                    f"[account-rename-unresolved] {handle} cached_statuses={diagnostics['rename_checks']}",
                                    file=sys.stderr,
                                    flush=True,
                                )
                            recoverable_page_error = str(exc) in RECOVERABLE_X_PAGE_ERRORS or isinstance(
                                exc,
                                PlaywrightTimeoutError,
                            )
                            tweets = []
                            status = "error"
                            error = f"{type(exc).__name__}: {exc}"
                            final_page_error = recoverable_page_error
                            diagnostics["deferred_recovery"] = recoverable_page_error
                            page_failure_streak = (
                                page_failure_streak + 1
                                if recoverable_page_error
                                else 0
                            )
                        else:
                            status = "ok"
                            error = ""
                            page_failure_streak = 0
                        break
                    search_fallback_error = str(
                        diagnostics.get("search_fallback_error") or ""
                    )
                    search_fallback_page_error = bool(
                        diagnostics.get("search_fallback_failed")
                        and search_fallback_error.endswith(RECOVERABLE_X_PAGE_ERRORS)
                    )
                    global_page_failure = (
                        page_failure_streak >= GLOBAL_PAGE_FAILURE_STREAK
                        or search_fallback_page_error
                    )
                    global_page_reason = (
                        "page_error"
                        if final_page_error
                        else "search_fallback_error"
                        if search_fallback_page_error
                        else ""
                    )
                    if search_fallback_page_error and status == "ok":
                        status = "error"
                        error = search_fallback_error
                        tweets = []
                        diagnostics["deferred_recovery"] = True
                    elapsed = time.time() - started
                    durations.append(elapsed)
                    avg = sum(durations) / len(durations)
                    eta = fmt_duration(avg * (total_kols - index))
                    retry_suffix = f" retries={diagnostics['page_retries']}" if diagnostics["page_retries"] else ""
                    suffix = f"{retry_suffix} error={error}" if error else retry_suffix
                    print(
                        f"[scan {index}/{total_kols}] {handle} {status} tweets={len(tweets)} {elapsed:.1f}s eta={eta}{suffix}",
                        file=sys.stderr,
                        flush=True,
                    )
                    results.append({
                        **kol,
                        "status": status,
                        "error": error,
                        "tweets": tweets,
                        "diagnostics": diagnostics,
                    })
                    if global_page_failure:
                        remaining_kols = kols[index:]
                        diagnostics["global_page_breaker_triggered"] = True
                        diagnostics["global_page_breaker_reason"] = global_page_reason
                        for pending_kol in remaining_kols:
                            if pending_kol.get("auto_recheck_paused"):
                                results.append({
                                    **pending_kol,
                                    "status": "paused",
                                    "error": "",
                                    "tweets": [],
                                    "diagnostics": {
                                        "profile_tweets": 0,
                                        "search_fallback_used": False,
                                        "scroll_rounds": 0,
                                        "early_stops": 0,
                                        "page_retries": 0,
                                        "rename_checks": 0,
                                        "auto_recheck_paused": True,
                                    },
                                })
                                continue
                            results.append({
                                **pending_kol,
                                "status": "error",
                                "error": f"RuntimeError: {GLOBAL_PAGE_DEFERRED_ERROR}",
                                "tweets": [],
                                "diagnostics": {
                                    "profile_tweets": 0,
                                    "search_fallback_used": False,
                                    "scroll_rounds": 0,
                                    "early_stops": 0,
                                    "page_retries": 0,
                                    "rename_checks": 0,
                                    "deferred_recovery": True,
                                    "global_page_deferred": True,
                                    "global_page_trigger_handle": handle,
                                    "global_page_trigger_reason": global_page_reason,
                                },
                            })
                        print(
                            f"[x-global-page-breaker] trigger={handle} "
                            f"reason={global_page_reason} "
                            f"queued={1 + len(remaining_kols)}",
                            file=sys.stderr,
                            flush=True,
                        )
                        raise RuntimeError(GLOBAL_PAGE_DEFERRED_ERROR)
                phase_timings["x_profiles"] = time.monotonic() - profile_started
                profile_page_failure = any(
                    item.get("diagnostics", {}).get("global_page_breaker_triggered")
                    for item in results
                )
                fallback_started = time.monotonic()
                if search_fallback and not profile_page_failure:
                    fallback_items = [
                        item
                        for item in results
                        if item.get("status") == "ok" and not item.get("tweets")
                    ]
                    fallback_limit = max(
                        0,
                        MAX_PLANNED_X_PAGE_LOADS_PER_RUN
                        - planned_profile_loads
                        - 1,
                    )
                    if fallback_items:
                        rotation_step = max(1, fallback_limit)
                        rotation_offset = (
                            cn_now().toordinal() * rotation_step
                        ) % len(fallback_items)
                        fallback_items = (
                            fallback_items[rotation_offset:]
                            + fallback_items[:rotation_offset]
                        )
                    selected_fallbacks = fallback_items[:fallback_limit]
                    deferred_fallbacks = fallback_items[fallback_limit:]
                    for item in deferred_fallbacks:
                        item.setdefault("diagnostics", {})[
                            "search_fallback_deferred"
                        ] = True
                    fallback_scrolls = min(scrolls, MAX_SEARCH_FALLBACK_SCROLLS)
                    print(
                        f"[search-fallback-plan] candidates={len(fallback_items)} "
                        f"selected={len(selected_fallbacks)} "
                        f"deferred={len(deferred_fallbacks)} "
                        f"page_budget={MAX_PLANNED_X_PAGE_LOADS_PER_RUN} "
                        f"scrolls={fallback_scrolls}",
                        file=sys.stderr,
                        flush=True,
                    )
                    total_fallbacks = len(selected_fallbacks)
                    fallback_budget = RecoveryBudget(
                        SEARCH_FALLBACK_TOTAL_BUDGET_SECONDS
                    )
                    for fallback_index, item in enumerate(selected_fallbacks, 1):
                        handle = str(item.get("handle") or "")
                        diagnostics = item.setdefault("diagnostics", {})
                        active_phase = "search_fallback"
                        active_handle = handle
                        active_diagnostics = diagnostics
                        if fallback_budget.remaining_seconds < 2.0:
                            for pending_item in selected_fallbacks[fallback_index - 1:]:
                                pending_item.setdefault("diagnostics", {})[
                                    "search_fallback_deferred"
                                ] = True
                            print(
                                f"[search-fallback-budget] exhausted "
                                f"remaining={total_fallbacks - fallback_index + 1}",
                                file=sys.stderr,
                                flush=True,
                            )
                            break
                        started = time.time()
                        print(
                            f"[search-fallback {fallback_index}/{total_fallbacks}] "
                            f"{handle} start",
                            file=sys.stderr,
                            flush=True,
                        )
                        try:
                            tweets = scrape_handle_search_fallback(
                                page,
                                handle,
                                hours,
                                limit,
                                fallback_scrolls,
                                page_wait_ms,
                                scroll_wait_ms,
                                diagnostics,
                                fallback_budget.deadline(),
                            )
                        except Exception as exc:
                            if str(exc) in X_SCAN_STOP_ERRORS:
                                raise
                            fallback_error = f"{type(exc).__name__}: {exc}"
                            diagnostics["search_fallback_error"] = fallback_error
                            diagnostics["search_fallback_failed"] = True
                            recoverable_page_error = (
                                str(exc) in RECOVERABLE_X_PAGE_ERRORS
                                or isinstance(exc, PlaywrightTimeoutError)
                            )
                            budget_exhausted = (
                                isinstance(exc, RecoveryBudgetExceeded)
                                or (
                                    fallback_budget.remaining_seconds < 1.0
                                    and not recoverable_page_error
                                )
                            )
                            if budget_exhausted:
                                diagnostics["search_fallback_budget_exhausted"] = True
                                for pending_item in selected_fallbacks[fallback_index:]:
                                    pending_item.setdefault("diagnostics", {})[
                                        "search_fallback_deferred"
                                    ] = True
                                print(
                                    f"[search-fallback-budget] exhausted "
                                    f"remaining={total_fallbacks - fallback_index}",
                                    file=sys.stderr,
                                    flush=True,
                                )
                                break
                            print(
                                f"[search-fallback {fallback_index}/{total_fallbacks}] "
                                f"{handle} failed {time.time() - started:.1f}s "
                                f"error={fallback_error}",
                                file=sys.stderr,
                                flush=True,
                            )
                            if recoverable_page_error:
                                diagnostics["search_fallback_breaker_triggered"] = True
                                for pending_item in selected_fallbacks[fallback_index:]:
                                    pending_item.setdefault("diagnostics", {})[
                                        "search_fallback_deferred"
                                    ] = True
                                print(
                                    f"[x-search-fallback-breaker] trigger={handle} "
                                    f"remaining={total_fallbacks - fallback_index}",
                                    file=sys.stderr,
                                    flush=True,
                                )
                                raise RuntimeError(PAGE_RENDER_ERROR) from exc
                            continue
                        item["tweets"] = tweets
                        print(
                            f"[search-fallback {fallback_index}/{total_fallbacks}] "
                            f"{handle} ok tweets={len(tweets)} "
                            f"{time.time() - started:.1f}s",
                            file=sys.stderr,
                            flush=True,
                        )
                    print(
                        f"[search-fallback-budget] "
                        f"spent={fallback_budget.spent_seconds:.1f}s "
                        f"limit={fallback_budget.limit_seconds:.0f}s",
                        file=sys.stderr,
                        flush=True,
                    )
                phase_timings["x_fallback"] = time.monotonic() - fallback_started
                failed_page = next((
                    item for item in results
                    if item.get("status") == "error"
                    and item.get("diagnostics", {}).get("deferred_recovery")
                ), None)
                if failed_page is not None:
                    active_phase = "profile"
                    active_handle = str(failed_page.get("handle") or "")
                    active_diagnostics = failed_page.get("diagnostics", {})
                    raise RuntimeError(PAGE_RENDER_ERROR)
            finally:
                close_x_scan_resource(context, "context")
        except Exception as exc:
            if str(exc) in (
                *X_SCAN_STOP_ERRORS, PAGE_RENDER_ERROR, GLOBAL_PAGE_DEFERRED_ERROR,
            ):
                raise XScanInterrupted(
                    str(exc), results, phase=active_phase,
                    handle=active_handle, diagnostics=active_diagnostics,
                ) from None
            raise
        finally:
            try:
                close_x_scan_resource(browser, "browser")
            finally:
                cleanup_chromium_debug_log()
    phase_timings["x_total"] = time.monotonic() - scan_started
    return results, phase_timings


def scan_summary(results: list[dict[str, Any]]) -> dict[str, int]:
    unavailable = sum(
        1
        for item in results
        if str(item.get("error") or "").endswith(ACCOUNT_UNAVAILABLE_ERROR)
    )
    recovery_deferred = sum(
        1
        for item in results
        if item.get("status") == "error"
        and item.get("diagnostics", {}).get("global_page_deferred")
        and not item.get("diagnostics", {}).get("recovery_attempted")
    )
    errors = sum(
        1
        for item in results
        if item.get("status") == "error"
        and not str(item.get("error") or "").endswith(ACCOUNT_UNAVAILABLE_ERROR)
        and not (
            item.get("diagnostics", {}).get("global_page_deferred")
            and not item.get("diagnostics", {}).get("recovery_attempted")
        )
    )
    paused = sum(1 for item in results if item.get("status") == "paused")
    success = sum(1 for item in results if item.get("status") == "ok")
    active = sum(1 for item in results if item.get("tweets"))
    fallback_used = sum(
        1
        for item in results
        if item.get("diagnostics", {}).get("search_fallback_used")
    )
    fallback_hits = sum(
        1
        for item in results
        if item.get("diagnostics", {}).get("search_fallback_used") and item.get("tweets")
    )
    fallback_deferred = sum(
        1
        for item in results
        if item.get("diagnostics", {}).get("search_fallback_deferred")
    )
    scroll_rounds = sum(
        int(item.get("diagnostics", {}).get("scroll_rounds") or 0)
        for item in results
    )
    early_stops = sum(
        int(item.get("diagnostics", {}).get("early_stops") or 0)
        for item in results
    )
    page_retries = sum(
        int(item.get("diagnostics", {}).get("page_retries") or 0)
        for item in results
    )
    return {
        "total": len(results),
        "success": success,
        "errors": errors,
        "paused": paused,
        "active": active,
        "no_recent": sum(
            1
            for item in results
            if item.get("status") == "ok" and not item.get("tweets")
        ),
        "fallback_used": fallback_used,
        "fallback_hits": fallback_hits,
        "fallback_deferred": fallback_deferred,
        "scroll_rounds": scroll_rounds,
        "early_stops": early_stops,
        "page_retries": page_retries,
        "fresh_context_retries": sum(
            int(item.get("diagnostics", {}).get("fresh_context_retry") or 0)
            for item in results
        ),
        "fresh_context_recovered": sum(
            1
            for item in results
            if item.get("diagnostics", {}).get("fresh_context_recovered") is True
        ),
        "renamed": sum(1 for item in results if item.get("diagnostics", {}).get("renamed_to")),
        "unavailable": unavailable,
        "recovery_deferred": recovery_deferred,
        "pending_removal": sum(1 for item in results if item.get("pending_removal")),
    }


def ensure_scan_deliverable(
    results: list[dict[str, Any]],
    summary: dict[str, int],
) -> None:
    failed_count = sum(1 for item in results if item.get("status") == "error")
    if failed_count and summary["success"] == 0:
        raise RuntimeError(
            f"X scan produced no successful KOLs ({failed_count}/{len(results)} failed); "
            "report generation and Telegram delivery were stopped"
        )


def normalize_tweet_newlines(text: str) -> str:
    # Decode only newline escapes, before URL removal can consume the next word.
    if r"\n" not in text:
        return text
    # Resolve paragraph breaks and CRLF before a label like X: can look like a drive.
    text = re.sub(r"\\{1,2}[rn]\\{1,2}n", "\n", text)
    return re.sub(
        r"(?P<path>(?<!\w)[A-Za-z]:\\\S+)|\\{1,2}n",
        lambda match: match["path"] or "\n", text,
    )


def normalize_translation_source(text: str) -> str:
    return normalize_tweet_newlines(unicodedata.normalize("NFKC", text))


def translation_signal_text(text: str) -> str:
    source = normalize_translation_source(text)
    source = re.sub(r"(?:https?://|www\.)\s*\S+", "", source, flags=re.IGNORECASE)
    source = re.sub(r"(?<!\w)@[A-Za-z0-9_]+", "", source)
    return re.sub(r"\b0x[0-9A-Fa-f]{8,}\b", "", source)


def is_mostly_english(text: str) -> bool:
    body = strip_promo_tail(text)
    # Check the entire post before removing links: Chinese can abut a URL.
    if any(not c.isascii() and c.isalpha() and not unicodedata.name(c, "").startswith("LATIN ")
           for c in normalize_translation_source(body)):
        return False
    source = translation_signal_text(body)
    if is_token_only_text(source):
        return False
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", source)
    symbols = TOKEN_ONLY_TERMS | {"apr", "apy", "etf", "usd", "usdt", "usdc", "ai", "gm"}
    phrase = len(words) >= 2 and sum(map(len, words)) >= 4
    return any(word.lower() not in symbols and (phrase or len(word) >= 3) for word in words)


def is_english_tweet(row: dict[str, Any]) -> bool:
    language = str(row.get("lang") or "").lower().split("-", 1)[0]
    return language in ("", "und", "en") and is_mostly_english(str(row.get("text") or ""))


def load_json(path: Path, default: Any, *, strict: bool = False) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        if strict:
            raise RuntimeError(f"invalid JSON state: {path.name} ({type(exc).__name__})") from exc
        return default


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def save_interrupted_x_scan(
    interruption: XScanInterrupted,
    kols: list[dict[str, str]],
    hours: int,
) -> Path:
    # Diagnostic-only output must never become a normal report or tweet cache.
    health_fields = (
        "phase", "login_required", "verification_required", "cloudflare_challenge",
        "error_page", "account_unavailable", "account_unavailable_reason",
        "has_main", "challenge_source", "http_status",
    )

    def safe_health(diagnostics: dict[str, Any]) -> dict[str, Any]:
        health = diagnostics.get("page_health", {})
        return {
            key: health[key] for key in health_fields
            if key in health and isinstance(health[key], (str, bool, int))
        }

    health = safe_health(interruption.diagnostics)
    reason = {
        X_VERIFICATION_REQUIRED_ERROR: "verification_required",
        X_AUTHENTICATION_REQUIRED_ERROR: "authentication_required",
        X_RATE_LIMIT_ERROR: "rate_limit",
        GLOBAL_PAGE_DEFERRED_ERROR: "consecutive_page_failures",
        PAGE_RENDER_ERROR: "page_render_failure",
    }.get(str(interruption), "scan_interrupted")
    if health.get("cloudflare_challenge"):
        reason = "cloudflare_challenge"
    records = [
        dict(item) for item in interruption.results
        if not item.get("diagnostics", {}).get("global_page_deferred")
    ]
    active = next((
        item for item in records
        if str(item.get("handle") or "").lower() == interruption.handle.lower()
    ), None)
    if interruption.handle and active is None:
        active = next((
            dict(row) for row in kols
            if row["handle"].lower() == interruption.handle.lower()
        ), {"handle": interruption.handle})
        active.update({"status": "interrupted", "error": reason, "tweets": []})
        records.append(active)
    elif active is not None and active.get("status") == "ok":
        active["status"] = "interrupted"
        active["error"] = reason
    results = []
    for item in records:
        row = {
            key: item[key] for key in (
                "name", "handle", "configured_handle", "status", "error",
            ) if key in item
        }
        row["tweets"] = [
            {key: tweet[key] for key in (
                "handle", "url", "text", "created_at", "created_at_ms",
            ) if key in tweet}
            for tweet in item.get("tweets", [])
        ]
        row["page_health"] = safe_health(item.get("diagnostics", {}))
        results.append(row)
    processed = {
        str(item.get("configured_handle") or item.get("handle") or "").lower()
        for item in records
    }
    unprocessed = [
        row["handle"] for row in kols
        if str(row.get("configured_handle") or row["handle"]).lower() not in processed
    ]
    now = cn_now()
    payload = {
        "version": 1,
        "complete": False,
        "created_at": now.isoformat(),
        "hours": hours,
        "stop": {
            "reason": reason,
            "phase": interruption.phase,
            "handle": interruption.handle,
            "page_health": health,
        },
        "summary": {
            "planned": len(kols),
            "success": sum(item.get("status") == "ok" for item in results),
            "failed": sum(item.get("status") in {"error", "interrupted"} for item in results),
            "paused": sum(item.get("status") == "paused" for item in results),
            "unprocessed": len(unprocessed),
        },
        "unprocessed_handles": unprocessed,
        "results": results,
    }
    secrets = [
        value for key in (
            "X_AUTH", "X_CT0", "CLOUDFLARE_BROWSER_API_TOKEN", "TELEGRAM_BOT_TOKEN",
        ) if (value := os.environ.get(key, "").strip())
    ]

    def redact(value: Any) -> Any:
        if isinstance(value, str):
            for secret in secrets:
                value = value.replace(secret, "[REDACTED]")
            return value
        if isinstance(value, list):
            return [redact(item) for item in value]
        if isinstance(value, dict):
            return {key: redact(item) for key, item in value.items()}
        return value

    payload = redact(payload)
    print(
        "[x-scan-interrupted] " + json.dumps({
            "complete": False, "stop": payload["stop"], "summary": payload["summary"],
        }, ensure_ascii=False),
        file=sys.stderr, flush=True,
    )
    path = STATE_DIR / f"x-scan-incomplete-{now.strftime('%Y%m%d-%H%M%S-%f')}.json"
    save_json(path, payload)
    print(f"[x-scan-diagnostic] {path}", file=sys.stderr, flush=True)
    return path


def cached_status_ids(handle: str, limit: int = RENAME_STATUS_CANDIDATES) -> list[str]:
    target = canonical_handle(handle).lower()
    store = load_json(TWEET_STORE, {"version": 1, "tweets": {}}, strict=True)
    tweets = store.get("tweets", {})
    if not isinstance(tweets, dict):
        raise RuntimeError("invalid tweets in tweets.json")
    records = sorted(
        (row for row in tweets.values() if isinstance(row, dict)),
        key=lambda row: int(row.get("created_at_ms") or 0),
        reverse=True,
    )
    status_ids: list[str] = []
    for row in records:
        if canonical_handle(row.get("handle")).lower() != target:
            continue
        match = re.search(
            r"https?://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,32})/status/(\d+)",
            str(row.get("url") or ""),
            flags=re.IGNORECASE,
        )
        if not match or ("@" + match.group(1)).lower() != target:
            continue
        status_id = match.group(2)
        if status_id not in status_ids:
            status_ids.append(status_id)
        if len(status_ids) >= limit:
            break
    return status_ids


def recover_renamed_handle(
    page: Any,
    handle: str,
    page_wait_ms: int,
    diagnostics: dict[str, Any] | None = None,
) -> tuple[str, int]:
    status_ids = cached_status_ids(handle)
    for status_id in status_ids:
        try:
            navigate_x_page(
                page, f"https://x.com/i/status/{status_id}",
                diagnostics, phase="rename_status",
            )
            page.wait_for_timeout(page_wait_ms)
            ensure_x_page_healthy(page, diagnostics=diagnostics, phase="rename_status")
            candidate = canonical_handle(page.evaluate(STATUS_AUTHOR_JS, status_id))
            if not candidate or candidate.lower() == handle.lower():
                continue
            navigate_x_page(
                page,
                f"https://x.com/{urllib.parse.quote(candidate.lstrip('@'))}",
                diagnostics,
                phase="rename_profile",
            )
            page.wait_for_timeout(page_wait_ms)
            ensure_x_page_healthy(
                page, account_page=True,
                diagnostics=diagnostics, phase="rename_profile",
            )
            return candidate, len(status_ids)
        except Exception as exc:
            if str(exc) in X_SCAN_STOP_ERRORS:
                raise
            continue
    return "", len(status_ids)


def record_handle_alias(old_handle: str, new_handle: str) -> None:
    old_handle = canonical_handle(old_handle)
    new_handle = canonical_handle(new_handle)
    store = load_json(TWEET_STORE, {"version": 1, "tweets": {}}, strict=True)
    aliases = store.setdefault("handle_aliases", {})
    if not isinstance(aliases, dict):
        raise RuntimeError("invalid handle_aliases in tweets.json")
    aliases[old_handle.lower()] = new_handle
    save_json(TWEET_STORE, store)


def update_kol_status(results: list[dict[str, Any]]) -> None:
    store = load_json(TWEET_STORE, {"version": 1, "tweets": {}}, strict=True)
    statuses = store.get("kol_status", {})
    if not isinstance(statuses, dict):
        raise RuntimeError("invalid kol_status in tweets.json")
    today = cn_now().date()
    changed = False
    for item in results:
        identity = canonical_handle(item.get("configured_handle") or item.get("handle"))
        if not identity:
            continue
        key = identity.lower()
        if item.get("status") == "ok":
            if key in statuses:
                statuses.pop(key)
                changed = True
            continue
        if not str(item.get("error") or "").endswith(ACCOUNT_UNAVAILABLE_ERROR):
            continue
        previous = statuses.get(key, {})
        if not isinstance(previous, dict):
            previous = {}
        unavailable_reason = str(
            item.get("diagnostics", {})
            .get("page_health", {})
            .get("account_unavailable_reason")
            or previous.get("unavailable_reason")
            or "unknown"
        )
        first_unavailable_text = str(previous.get("first_unavailable_date") or "")
        try:
            first_unavailable_date = dt.date.fromisoformat(first_unavailable_text)
        except ValueError:
            last_unavailable_text = str(previous.get("last_unavailable_date") or "")
            try:
                last_unavailable_date = dt.date.fromisoformat(last_unavailable_text)
            except ValueError:
                last_unavailable_date = today
            previous_days = max(1, int(previous.get("unavailable_days") or 1))
            first_unavailable_date = last_unavailable_date - dt.timedelta(
                days=previous_days - 1
            )
        days = max(1, (today - first_unavailable_date).days + 1)
        pending_removal = days >= UNAVAILABLE_REMOVAL_DAYS
        recheck_interval = (
            UNAVAILABLE_RECHECK_INTERVAL_DAYS
            if unavailable_reason == "suspended" and pending_removal
            else 1
        )
        next_recheck_date = today + dt.timedelta(days=recheck_interval)
        auto_action = (
            "resolve_rename_then_recheck"
            if unavailable_reason == "missing"
            else "recheck_until_reactivated"
        )
        current = {
            "handle": identity,
            "current_handle": canonical_handle(item.get("handle")),
            "unavailable_days": days,
            "first_unavailable_date": first_unavailable_date.isoformat(),
            "last_unavailable_date": today.isoformat(),
            "next_recheck_date": next_recheck_date.isoformat(),
            "pending_removal": pending_removal,
            "unavailable_reason": unavailable_reason,
            "auto_action": auto_action,
        }
        if statuses.get(key) != current:
            statuses[key] = current
            changed = True
        item["unavailable_days"] = days
        item["next_recheck_date"] = next_recheck_date.isoformat()
        item["pending_removal"] = pending_removal
        item["unavailable_reason"] = unavailable_reason
        item["auto_action"] = auto_action
    if changed:
        store["kol_status"] = statuses
        save_json(TWEET_STORE, store)


def prune_daily_outputs() -> None:
    for folder, pattern in [(REPORT_DIR, "*.md"), (STATE_DIR, "*.json")]:
        if not folder.exists():
            continue
        by_day: dict[str, list[Path]] = {}
        for path in folder.glob(pattern):
            match = re.match(r"^(\d{8})(?:-\d{6})?\.(?:md|json)$", path.name)
            if not match:
                continue
            by_day.setdefault(match.group(1), []).append(path)
        for day, paths in by_day.items():
            preferred = folder / f"{day}{Path(pattern).suffix}"
            keep = preferred if preferred in paths else max(paths, key=lambda p: p.stat().st_mtime)
            for path in paths:
                if path != keep:
                    path.unlink(missing_ok=True)


def tweet_id(tweet: dict[str, Any]) -> str:
    url = str(tweet.get("url") or "").strip()
    if "/status/" in url:
        return url.rstrip("/").split("/status/", 1)[1].split("?", 1)[0]
    seed = "|".join([
        str(tweet.get("handle") or ""),
        str(tweet.get("created_at") or ""),
        str(tweet.get("text") or "")[:160],
    ])
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def update_tweet_store(results: list[dict[str, Any]], stamp: str) -> dict[str, Any]:
    store = load_json(TWEET_STORE, {"version": 1, "tweets": {}}, strict=True)
    tweets = store.setdefault("tweets", {})
    now = dt.datetime.now().isoformat(timespec="seconds")
    added = 0
    updated = 0
    for item in results:
        for tw in item.get("tweets", []):
            tid = tweet_id(tw)
            existing = tweets.get(tid)
            tweet_text = str(tw.get("text") or "")
            existing_text = str((existing or {}).get("text") or "")
            existing_translation = (
                str((existing or {}).get("translation_zh") or "")
                if existing_text == tweet_text
                else ""
            )
            external_urls = [
                str(url).strip()
                for url in tw.get("external_urls", [])
                if str(url).strip().startswith(("http://", "https://"))
            ]
            record = {
                "id": tid,
                "handle": item.get("handle", ""),
                "name": item.get("name", ""),
                "note": item.get("note", ""),
                "created_at": tw.get("created_at", ""),
                "created_at_ms": tw.get("created_at_ms", 0),
                "text": tweet_text,
                "lang": tw.get("lang") or "",
                "translation_zh": tw.get("translation_zh") or existing_translation,
                "url": tw.get("url", ""),
                "external_urls": external_urls or list((existing or {}).get("external_urls") or []),
                "last_seen_at": now,
                "last_run": stamp,
            }
            if existing:
                record["first_seen_at"] = existing.get("first_seen_at", now)
                record["seen_count"] = int(existing.get("seen_count", 1)) + 1
                tweets[tid] = {**existing, **record}
                updated += 1
            else:
                record["first_seen_at"] = now
                record["seen_count"] = 1
                tweets[tid] = record
                added += 1
    store["updated_at"] = now
    store["total"] = len(tweets)
    store["last_run"] = stamp
    save_json(TWEET_STORE, store)
    return {"store": str(TWEET_STORE), "total": len(tweets), "added": added, "updated": updated}


def translate_tweet_store(limit: int, priority_ids: set[str] | None = None) -> dict[str, int]:
    store = load_json(TWEET_STORE, {"version": 1, "tweets": {}}, strict=True)
    tweets = store.get("tweets", {})
    priority_ids = priority_ids or set()
    rows = sorted(
        tweets.values(),
        key=lambda row: (
            str(row.get("id") or "") in priority_ids,
            row.get("created_at_ms", 0),
        ),
        reverse=True,
    )
    stats = translate_rows(rows, limit, priority_ids, persist=True)
    store["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    save_json(TWEET_STORE, store)
    return stats


def retry_after_seconds(value: Any, now: dt.datetime) -> int:
    value = str(value or "").strip()
    if value.isascii() and value.isdigit():
        return int(value) if len(value) <= 8 else 86400
    if value:
        try:
            until = email.utils.parsedate_to_datetime(value)
            return max(0, math.ceil((until - now).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            pass
    return 0


def translation_cooldown(exc: urllib.error.HTTPError, minimum: int, now: dt.datetime) -> int:
    return max(minimum, retry_after_seconds((exc.headers or {}).get("Retry-After"), now))


def usable_chinese_translation(source: str, translated: str) -> bool:
    if not re.search(r"[\u4e00-\u9fff]", translated):
        return False
    # A translated heading must not disguise a copied English sentence below it.
    for line in re.split(r"\n+|(?<=[.!?])\s+", translated):
        words = re.match(r"^[\s•*-]*([A-Za-z]+(?:[ \t]+[A-Za-z]+){5,})\b", line)
        if words and words[1].lower() in source.lower():
            return False
    return translated.strip() != source.strip() or not is_mostly_english(source)


def load_offline_translator(resources: ExitStack, deadline: float):
    try:
        from offline_translation import OfflineTranslator
        model = OfflineTranslator(deadline)
    except Exception as exc:
        print(f"[translation-offline] unavailable={type(exc).__name__}", file=sys.stderr, flush=True)
        return None
    resources.callback(model.close)
    print(f"[translation-offline] model={model.model_id}", file=sys.stderr, flush=True)
    return model


def accept_translation(item: dict[str, Any], translation: str, model_id: str | None) -> None:
    if not translation or not usable_chinese_translation(item["translation_source"], translation):
        raise ValueError("missing Chinese translation or unchanged source")
    for row in item["rows"]:
        row["translation_zh"] = translation
        row["translation_version"] = TRANSLATION_VERSION
        if model_id:
            row["translation_model"] = model_id
        else:
            row.pop("translation_model", None)
        row.pop("translation_error", None)


def recover_rejected_translations(items, model, deadline: float) -> int:
    """Best effort on already rejected items, never at the expense of pending work."""
    model.deadline = deadline
    recovered = 0
    for item in items:
        if time.monotonic() + 1 >= deadline:
            break
        try:
            translation = translate_source_to_zh(
                item["translation_source"], item["source_language"], translate_chunk=model.translate_chunk,
            )
            accept_translation(item, translation, model.model_id)
        except ValueError:
            continue
        except Exception as exc:
            print(f"[translation-repair] stopped={type(exc).__name__}", file=sys.stderr, flush=True)
            break
        recovered += len(item["rows"])
    return recovered


def translate_rows(
    rows: list[dict[str, Any]], limit: int, priority_ids: set[str], *, persist: bool,
    budget_seconds: float = TRANSLATION_TOTAL_BUDGET_SECONDS,
    checkpoint: Callable[[dt.datetime | None], None] | None = None,
    offline_fallback: bool = False, retry_at: dt.datetime | None = None, offline_only: bool = False,
) -> dict[str, int]:
    if (offline_only or offline_fallback or retry_at) and (persist or not checkpoint):
        raise ValueError("offline translation requires an isolated delivery checkpoint")
    priority_needed = sum(
        1
        for row in rows
        if str(row.get("id") or "") in priority_ids
        and translation_needed(row)
    )
    translated = 0
    skipped = 0
    failed = 0
    over_limit = 0
    selected: list[dict[str, Any]] = []
    for row in rows:
        row_id = str(row.get("id") or "")
        if not translation_needed(row):
            row.pop("translation_error", None)
            skipped += 1
            continue
        if limit > 0 and len(selected) >= limit and row_id not in priority_ids:
            over_limit += 1
            continue
        selected.append(row)

    translation_cache = load_json(TRANSLATION_CACHE, {}, strict=True) if persist else {}
    pending_by_key: dict[str, dict[str, Any]] = {}
    cache_changed = False
    for row in selected:
        key, translation_source, source_language = translation_request(
            str(row.get("text") or "")
        )
        cached = str(translation_cache.get(key) or "")
        if cached and usable_chinese_translation(translation_source, cached):
            row["translation_zh"] = cached
            row["translation_version"] = TRANSLATION_VERSION
            row.pop("translation_error", None)
            translated += 1
            continue
        pending = pending_by_key.setdefault(key, {
            "key": key,
            "translation_source": translation_source,
            "source_language": source_language,
            "rows": [],
        })
        pending["rows"].append(row)

    pending_items = list(pending_by_key.values())
    translation_budget = RecoveryBudget(budget_seconds)
    processed_items = 0
    # Google stays serial on delivery. Only local inference can fill multiple slots.
    workers = 1 if checkpoint else TRANSLATION_WORKERS
    slots = workers
    if offline_only or offline_fallback:
        from offline_translation import SLOTS
        slots = SLOTS
    pause = 1.0 if checkpoint else TRANSLATION_BATCH_PAUSE_SECONDS
    cooldowns = iter((120, 300))
    offline = None
    offline_attempted = False
    rejected = []
    queued = []
    with ExitStack() as resources, ThreadPoolExecutor(max_workers=slots) as executor:
        if pending_items and (offline_only or retry_at and retry_at > cn_now()):
            offline_attempted = True
            if (offline_only or offline_fallback) and translation_budget.remaining_seconds >= 1:
                offline = load_offline_translator(resources, translation_budget.deadline())
        while processed_items < len(pending_items):
            if not offline and (offline_only or retry_at and retry_at > cn_now()):
                break
            if translation_budget.remaining_seconds < 1.0:
                if checkpoint:
                    checkpoint(retry_at)
                break
            # Keep the local decoder fed while consuming results in roster order.
            # The small look-ahead bounds unfinished work on timeout or shutdown.
            start = processed_items + len(queued)
            batch = pending_items[start:processed_items + (slots * 2 if offline else workers)]
            retry_delay = None
            queued.extend(
                (
                    item,
                    executor.submit(
                        translate_source_to_zh,
                        str(item["translation_source"]),
                        str(item["source_language"]),
                        **({"translate_chunk": offline.translate_chunk} if offline else {}),
                    ),
                )
                for item in batch
            )
            take = 1 if offline else workers
            futures, queued = queued[:take], queued[take:]
            for item, future in futures:
                item_rows = list(item["rows"])
                try:
                    translation = future.result()
                    accept_translation(item, translation, offline.model_id if offline else None)
                except Exception as exc:
                    if checkpoint and not offline and isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                        minimum = next(cooldowns, None)
                        now = cn_now()
                        delay = translation_cooldown(exc, minimum or 600, now)
                        retry_at = now + dt.timedelta(seconds=delay)
                        checkpoint(retry_at)
                        print(f"[translation-limit] HTTP 429 wait={delay}s completed={processed_items}/{len(pending_items)}",
                              file=sys.stderr, flush=True)
                        if offline_fallback and not offline_attempted and translation_budget.remaining_seconds >= 1:
                            offline_attempted = True
                            offline = load_offline_translator(resources, translation_budget.deadline())
                        retry_delay = delay if minimum is not None else 0
                        break
                    if offline and not isinstance(exc, ValueError):
                        for _, pending in queued:
                            pending.cancel()
                        print(f"[translation-offline] stopped={type(exc).__name__}", file=sys.stderr, flush=True)
                        checkpoint(retry_at)
                        retry_delay = 0
                        break
                    failed += len(item_rows)
                    if offline_fallback and not offline and isinstance(exc, ValueError):
                        rejected.append(item)
                    detail = "offline quality check failed" if offline else str(exc)[:120]
                    for row in item_rows:
                        row["translation_error"] = f"{type(exc).__name__}: {detail}"
                    if offline_only:
                        # Only aggregate categories, never the source, actor or exception detail.
                        category = "other"
                        for kind in ("numbers", "labels", "protected", "negation", "position",
                                     "unchanged", "missing Chinese", "invalid offline", "incomplete", "unsupported"):
                            if kind in str(exc):
                                category = kind
                                break
                        print(f"[offline-check] rejected={category} rows={len(item_rows)}", file=sys.stderr)
                    else:
                        first_row = item_rows[0]
                        print(
                            f"[translation-error] id={first_row.get('id') or tweet_id(first_row)} "
                            f"handle={first_row.get('handle') or '?'} "
                            f"rows={len(item_rows)} type={type(exc).__name__} "
                            f"detail={detail}",
                            file=sys.stderr,
                            flush=True,
                        )
                else:
                    translation_cache[str(item["key"])] = translation
                    cache_changed = True
                    translated += len(item_rows)
                processed_items += 1
                if checkpoint and (processed_items % 10 == 0 or processed_items == len(pending_items)):
                    checkpoint(retry_at)
                    if offline:
                        print(f"[translation-offline] processed={processed_items}/{len(pending_items)} "
                              f"failed={failed} elapsed={translation_budget.spent_seconds:.1f}s",
                              file=sys.stderr, flush=True)
            if retry_delay is not None:
                if retry_delay and offline:
                    continue
                if not retry_delay or translation_budget.remaining_seconds < retry_delay + TRANSLATION_HTTP_TIMEOUT_SECONDS:
                    break
                time.sleep(retry_delay)
                retry_at = None
                continue
            if not offline and processed_items < len(pending_items) and translation_budget.remaining_seconds > pause:
                time.sleep(pause)
        if (rejected and processed_items == len(pending_items) and not over_limit
                and translation_budget.remaining_seconds >= 5):
            deadline = min(translation_budget.deadline(), time.monotonic() + 90)
            if not offline_attempted:
                offline = load_offline_translator(resources, deadline)
            if offline:
                recovered = recover_rejected_translations(rejected, offline, deadline)
                translated += recovered
                failed -= recovered
                if recovered:
                    checkpoint(retry_at)
                print(f"[translation-repair] recovered={recovered} failed={failed}", file=sys.stderr, flush=True)
    if cache_changed and persist:
        save_json(TRANSLATION_CACHE, translation_cache)
    deferred = over_limit + sum(
        len(item["rows"])
        for item in pending_items[processed_items:]
    )
    print(
        f"[translation-budget] spent={translation_budget.spent_seconds:.1f}s "
        f"limit={translation_budget.limit_seconds:.0f}s deferred={deferred}",
        file=sys.stderr,
        flush=True,
    )
    priority_pending = sum(
        1
        for row in rows
        if str(row.get("id") or "") in priority_ids
        and translation_needed(row)
    )
    return {
        "translated": translated,
        "skipped": skipped,
        "failed": failed,
        "deferred": deferred,
        "priority_needed": priority_needed,
        "priority_pending": priority_pending,
    }


def apply_store_translations(results: list[dict[str, Any]]) -> None:
    store = load_json(TWEET_STORE, {"version": 1, "tweets": {}}, strict=True)
    tweets = store.get("tweets", {})
    for item in results:
        for tw in item.get("tweets", []):
            record = tweets.get(tweet_id(tw))
            if record and record.get("translation_zh") and is_english_tweet(tw):
                tw["translation_zh"] = record["translation_zh"]
                if record.get("translation_version"):
                    tw["translation_version"] = record["translation_version"]


def displayed_translation(row: dict[str, Any]) -> str:
    translation = str(row.get("translation_zh") or "")
    if translation and row.get("text") and not is_english_tweet(row):
        return ""
    return translation


def translation_needed(row: dict[str, Any]) -> bool:
    if not is_english_tweet(row):
        return False
    text = str(row.get("text") or "")
    translation = str(row.get("translation_zh") or "")
    if not translation:
        return True
    if row.get("translation_model"):
        from offline_translation import MODEL_ID
        if row["translation_model"] != MODEL_ID or row.get("translation_version") != TRANSLATION_VERSION:
            return True
    source = URL_RE.sub("", normalize_translation_source(text)).strip()
    if not usable_chinese_translation(strip_promo_tail(source), translation):
        return True
    return int(row.get("translation_version") or 0) < TRANSLATION_VERSION and (
        len(source) > LEGACY_TRANSLATION_LIMIT or FINANCIAL_TOKEN.search(source) is not None
        or strip_promo_tail(source) != source.strip()
    )


def split_translation_source(text: str, limit: int = TRANSLATION_CHUNK_LIMIT) -> list[str]:
    remaining = text.strip()
    chunks: list[str] = []
    while len(remaining) > limit:
        window = remaining[:limit + 1]
        candidates = [
            match.end()
            for match in re.finditer(r"\n{2,}|\n|(?<=[.!?。！？；;])\s+", window)
            if limit // 2 <= match.end() <= limit
        ]
        split_at = max(candidates) if candidates else limit
        for marker in TRANSLATION_MARKER.finditer(remaining[:split_at + 20]):
            if marker.start() < split_at < marker.end() and marker.start():
                split_at = marker.start()
                break
        chunk = remaining[:split_at].strip()
        if not chunk:
            chunk = remaining[:limit]
            split_at = limit
        chunks.append(chunk)
        remaining = remaining[split_at:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks


def translate_chunk_to_zh(text: str, source_language: str) -> str:
    endpoints = (
        (
            "https://translate.googleapis.com/translate_a/single",
            {"client": "gtx", "sl": source_language, "tl": "zh-CN", "dt": "t"},
        ),
        (
            "https://clients5.google.com/translate_a/t",
            {"client": "dict-chrome-ex", "sl": source_language, "tl": "zh-CN"},
        ),
    )
    last_error: Exception | None = None
    for endpoint, params in endpoints:
        query = urllib.parse.urlencode({**params, "q": text})
        url = endpoint + "?" + query
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        for attempt in range(TRANSLATION_RETRIES + 1):
            try:
                with urllib.request.urlopen(
                    request,
                    timeout=TRANSLATION_HTTP_TIMEOUT_SECONDS,
                ) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                if endpoint.endswith("/single"):
                    parts = data[0] if isinstance(data, list) and data else []
                    translation = "".join(
                        part[0]
                        for part in parts
                        if isinstance(part, list) and part and part[0]
                    )
                else:
                    translation = data[0] if isinstance(data, list) and data else ""
                    # Auto-detection may return [[translated text, source language]].
                    if isinstance(translation, list) and translation:
                        translation = translation[0]
                if isinstance(translation, str) and translation.strip():
                    return translation.strip()
                raise ValueError("empty translation response")
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    exc.close()
                    raise
                last_error = exc
                if exc.code not in {400, 408, 425, 500, 502, 503, 504}:
                    break
                if attempt < TRANSLATION_RETRIES:
                    time.sleep(1 + attempt)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
                last_error = exc
                if attempt < TRANSLATION_RETRIES:
                    time.sleep(1 + attempt)
    if last_error is not None:
        raise last_error
    raise RuntimeError("translation endpoints unavailable")


PROMO_TAIL = re.compile(
    r"(?im)^[ \t]*(?:本条由\s*@[\w.]+\s*赞助[^\n]*|"
    r"thank you to [^\n]{1,100}for being a sponsor of [^\n]+|"
    r"(?:点击进入|tap in)[ \t👇↓:：!！]*|"
    r"(?:立即注册|点击注册|使用我的邀请码|加入我的付费群|use my referral code|sign up with my link)[^\n]*)\s*\Z"
)


def strip_promo_tail(text: str) -> str:
    text = re.sub(r"\s*(?:[-—]{20,}\s*#\s*Bitget|#\s*Bitget\s*来了就是\s*VIP[！!]).*$",
                  "", text, flags=re.IGNORECASE | re.DOTALL)
    return PROMO_TAIL.sub("", text.strip()).strip()


AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
FINANCIAL_TOKEN = re.compile(
    rf"(?<![\w$])(?P<quantity>[+-]?{AMOUNT})(?P<scale>[KMB]?)[ \t]+\$"
    r"(?P<coin>BTC|ETH|SOL|USDT|USDC|HYPE|UNI|ENA|ZEC|EURC|BNB|XRP|DOGE)\b"
    r"|(?:(?im:^(?P<side>longs|shorts)):[ \t]*)?"
    rf"[+-]?\$[+-]?{AMOUNT}(?:[KMBT]\b|[ \t]+(?:million|billion|trillion)\b)?"
    rf"|(?<![\w.])[+-]?{AMOUNT}(?:%|[KMBT]\b|[ \t]+USD\b)"
    r"|\$[A-Z][A-Z0-9]{1,14}\b|\b(?:Skydive|Hyperliquid|Lookonchain|Coinbase|BitMine|OpenAI)\b"
    r"|(?<![\w@])@[A-Za-z0-9_]{1,32}\b"
)
TRANSLATION_MARKER = re.compile(r"ZXQ(\d+)QXZ", re.IGNORECASE)
ALTERNATE_MARKER = re.compile(r"\[\[KOL(\d+)\]\]", re.IGNORECASE)


def financial_literal(match: re.Match[str]) -> str:
    raw = match[0]
    if match["side"]:
        side = "多头" if match["side"].lower() == "longs" else "空头"
        return f"{side}： {raw.partition(':')[2].strip()}"
    if match["quantity"] is None:
        return raw.removeprefix("$") if re.match(r"\$[A-Z]", raw) else raw
    quantity, scale, coin = match["quantity"], match["scale"], match["coin"]
    if not scale and re.fullmatch(r"(?:19|20)\d{2}", quantity):
        return f"{quantity} {coin}"
    if scale:
        value = Decimal(quantity.replace(",", "")) * {"K": 1000, "M": 10**6, "B": 10**9}[scale]
        divisor, unit = (10**8, "亿") if abs(value) >= 10**8 else (10000, "万") if abs(value) >= 10000 else (1, "")
        quantity = ("+" if quantity.startswith("+") else "") + format(value / divisor, "f")
        if "." in quantity:
            quantity = quantity.rstrip("0").rstrip(".")
        quantity += unit
    return f"{quantity}枚 {coin}"


def translation_request(text: str) -> tuple[str, str, str]:
    source = normalize_translation_source(text).strip()
    translation_source = strip_promo_tail(URL_RE.sub("", source))
    if not translation_source:
        raise ValueError("empty translation source")
    source_language = "en"
    cache_source = f"v{TRANSLATION_VERSION}\0{source_language}\0{translation_source}"
    key = hashlib.sha256(cache_source.encode("utf-8")).hexdigest()
    return key, translation_source, source_language


def retry_translation_sentences(chunk: str, source_language: str, translate_chunk: Callable[[str, str], str]) -> str:
    # Bound the extra requests and check each sentence before joining the translations.
    sentences = re.split(r"\s*\n\s*|(?<=[.!?。！？；;])\s+", chunk.strip())
    if not 2 <= len(sentences) <= 6:
        raise ValueError("translation changed protected values")
    parts = []
    for sentence in sentences:
        result = translate_chunk(sentence, source_language)
        if (not result.strip() or ALTERNATE_MARKER.search(result)
                or TRANSLATION_MARKER.findall(result) != TRANSLATION_MARKER.findall(sentence)):
            raise ValueError("translation changed protected values")
        parts.append(result)
    return "\n".join(parts)


def confirmed_phrase_order(chunk: str, first: str, second: str) -> bool:
    """Allow a modifier to move before its noun only when both marker formats agree."""
    order = TRANSLATION_MARKER.findall(second)
    first_order = TRANSLATION_MARKER.findall(first)
    seen = set(first_order)
    markers = list(TRANSLATION_MARKER.finditer(chunk))
    # Only the second translation is used. The first must corroborate every
    # moved value, even if it omitted an unrelated value elsewhere.
    if (len(order) != len(markers) or first_order != [key for key in order if key in seen]
            or ALTERNATE_MARKER.search(first) or ALTERNATE_MARKER.search(second)):
        return False
    i = 0
    while i < len(markers):
        if order[i] == markers[i][1]:
            i += 1
            continue
        # Keep a parenthesized valuation attached to its quantity, e.g. 25 ZEC ($100).
        end = i + 1
        if end < len(markers) and chunk[markers[i].end():markers[end].start()].strip() == "(":
            end += 1
        if end >= len(markers):
            return False
        moved = [m[1] for m in markers[i:end + 1]]
        if not seen.issuperset(moved) or order[i:end + 1] != moved[-1:] + moved[:-1]:
            return False
        link = chunk[markers[end - 1].end():markers[end].start()].strip(" \t")
        if not re.fullmatch(
            r"(?:\)[ \t]*)?(?:,[ \t]+an?|of|on|at(?: (?:an? )?(?:average )?price of)?"
            r"|across \d+ positions? on|on (?:my|his|her|their) (?:swing|trade|position) from)",
            link, re.IGNORECASE,
        ):
            return False
        i = end + 1
    return True


def bind_market_fields(masked: str, literals: list[str]) -> str:
    """Bind roles before translation: preserving number order alone can still reverse their meaning."""
    def bind(value: str) -> str:
        literals.append(value)
        return f"ZXQ{len(literals)-1}QXZ"

    def receipt(m: re.Match[str]) -> str:
        amount, venue = (literals[int(m[key])] for key in ("value", "venue"))
        if not amount.startswith("$") or venue not in {"Coinbase", "Hyperliquid"}:
            return m[0]
        if m["prime"] and venue != "Coinbase":
            return m[0]
        coin = m["coin"].upper()
        native = coin.endswith(":NATIVE")
        if native:
            coin = "BTC" if coin == "BITCOIN:NATIVE" else "ETH"
        source = venue + (m["prime"] or "")
        qualifier = (m["qualifier"] or "").lower()
        wording = {"another ": "an additional transfer of ", "a total of ": "transfers totaling "}
        return "received " + wording.get(qualifier, "a transfer of ") + bind(
            f"来自 {source} 的 {m['qty']}枚 {coin}（{'原生，' if native else ''}价值 {amount}）"
        )

    # Chinese moves the sender before the quantity. Bind each transfer separately.
    masked = re.sub(
        rf"\breceived (?P<qualifier>another |a total of )?(?P<qty>{AMOUNT}) "
        r"(?P<coin>BTC|ETH|bitcoin:native|ethereum:native) \(ZXQ(?P<value>\d+)QXZ\) "
        r"from ZXQ(?P<venue>\d+)QXZ(?P<prime> Prime)?(?=[.!?]?[ \t]*$)",
        receipt, masked, flags=re.I | re.M,
    )

    def position(m: re.Match[str]) -> str:
        quantity, value, venue = (literals[int(m[key])] for key in ("qty", "value", "venue"))
        if ("枚 " not in quantity or not value.startswith("$")
                or not (venue.startswith("@") or venue in {"Hyperliquid", "Coinbase"})
                or re.search(r"(?:\b(?:never|not|no)|n't)\b[^.!?\n]*$", m.string[:m.start()], re.I)):
            return m[0]
        side = "做多" if m["side"].lower() == "long" else "做空"
        return bind(f"在 {venue} {side} {quantity}（价值 {value}）")

    first_position = len(literals)
    masked = re.sub(
        r"\bwent (?P<side>long|short) (?:on )?ZXQ(?P<qty>\d+)QXZ "
        r"\(ZXQ(?P<value>\d+)QXZ\) on ZXQ(?P<venue>\d+)QXZ(?!['’]s)",
        position, masked, flags=re.I,
    )

    # A duration between price and PnL is not another financial marker.
    trade = re.fullmatch(
        r"Trader (?P<address>0x[0-9a-f]{4,40}) ZXQ(?P<position>\d+)QXZ "
        r"near the (?P<level>top|bottom) at ZXQ(?P<price>\d+)QXZ "
        r"(?P<age>\d+) (?P<unit>hour|day)s? ago and is now (?P<change>up|down) "
        r"ZXQ(?P<pnl>\d+)QXZ \(ZXQ(?P<percent>\d+)QXZ\)\.?", masked, re.I,
    )
    if trade and int(trade["position"]) >= first_position:
        entry, price, pnl, percent = (literals[int(trade[k])] for k in ("position", "price", "pnl", "percent"))
        gain = trade["change"].lower() == "up"
        if (price.startswith("$") and pnl.startswith("$") and percent.endswith("%")
                and not percent.startswith("-" if gain else "+")):
            unit = "小时" if trade["unit"].lower() == "hour" else "天"
            level = "顶部" if trade["level"].lower() == "top" else "底部"
            change = "浮盈" if gain else "浮亏"
            return bind(f"交易员 {trade['address']} 于 {trade['age']} {unit}前以接近{level}的价格 {price} "
                        f"{entry}，目前{change} {pnl}（{percent}）。")

    def bullet(m: re.Match[str]) -> str:
        if m["flow"]:
            amount = literals[int(m["amount"])]
            if not amount.startswith("$"):
                return m[0]
            asset = "比特币" if m["asset"].lower() == "bitcoin" else "以太坊"
            direction = "流入" if m["flow"].lower() == "inflows" else "流出"
            line = f"{asset}现货 ETF 新增{direction} {amount}"
        else:
            ticker, price = literals[int(m["ticker"])], literals[int(m["price"])]
            if not re.fullmatch(r"[A-Z][A-Z0-9]{1,14}", ticker) or not price.startswith("$"):
                return m[0]
            line = f"{ticker} 目前维持在约 {price}"
            if m["touch"]:
                touched = literals[int(m["touch"])]
                if not touched.startswith("$"):
                    return m[0]
                line += f"，此前曾短暂触及 {touched}"
        return m["prefix"] + bind(line)

    return re.sub(
        r"^(?P<prefix>[ \t]*[•*-][ \t]+)(?:"
        r"ZXQ(?P<amount>\d+)QXZ in fresh Spot (?P<asset>Bitcoin|Ethereum) ETF (?P<flow>inflows|outflows)"
        r"|ZXQ(?P<ticker>\d+)QXZ (?:holding|steady) (?:~|around |near )ZXQ(?P<price>\d+)QXZ"
        r"(?: after briefly (?:tapping|touching|hitting) ZXQ(?P<touch>\d+)QXZ)?"
        r")[ \t]*$", bullet, masked, flags=re.I | re.M,
    )


def translate_source_to_zh(translation_source: str, source_language: str, *,
                           translate_chunk: Callable[[str, str, list[str]], str] | None = None) -> str:
    if not is_mostly_english(translation_source):
        return translation_source
    literals = []

    def translate(text: str, language: str) -> str:
        if translate_chunk is not None:
            return translate_chunk(text, language, literals)
        return translate_chunk_to_zh(text, language)

    def protect(match: re.Match[str]) -> str:
        literals.append(financial_literal(match))
        return f"ZXQ{len(literals) - 1}QXZ"

    if TRANSLATION_MARKER.search(translation_source) or ALTERNATE_MARKER.search(translation_source):
        raise ValueError("reserved translation marker in source")
    masked = bind_market_fields(FINANCIAL_TOKEN.sub(protect, translation_source), literals)
    if marker := TRANSLATION_MARKER.fullmatch(masked):
        return literals[int(marker[1])]
    if any(value.startswith(("多头：", "空头：")) for value in literals):
        # Keep "open positions" distinct from job vacancies in a trading summary.
        masked = re.sub(r"\bopen positions\b", "open trading positions", masked, flags=re.IGNORECASE)
    parts = []
    for chunk in split_translation_source(masked):
        expected = TRANSLATION_MARKER.findall(chunk)
        translated = translate(chunk, source_language)
        valid_order = TRANSLATION_MARKER.findall(translated) == expected
        if not valid_order:
            first = translated
            # A translator can repeat a placeholder as a pronoun. Retry only the
            # affected chunk, never guessing which occurrence should be removed.
            alternate = TRANSLATION_MARKER.sub(lambda m: f"[[KOL{m[1]}]]", chunk)
            translated = translate(alternate, source_language)
            if TRANSLATION_MARKER.search(translated):
                raise ValueError("unexpected translation marker")
            translated = ALTERNATE_MARKER.sub(lambda m: f"ZXQ{m[1]}QXZ", translated)
            valid_order = (TRANSLATION_MARKER.findall(translated) == expected
                           or confirmed_phrase_order(chunk, first, translated))
        if not translated.strip() or ALTERNATE_MARKER.search(translated) or not valid_order:
            translated = retry_translation_sentences(chunk, source_language, translate)
        # Marker order alone cannot distinguish "X coins worth Y dollars"
        # from "Y dollars worth X coins". Require the value to label the money.
        for pair in re.finditer(r"ZXQ(\d+)QXZ\s+(?:worth|valued at)\s+ZXQ(\d+)QXZ", chunk, re.I):
            quantity, money = pair.groups()
            if "枚 " in literals[int(quantity)] and literals[int(money)].startswith("$"):
                if not re.search(rf"ZXQ{quantity}QXZ[^。！？\n]*?(?:值|折合|约合|相当于)[^。！？\n]*?ZXQ{money}QXZ",
                                 translated, re.I):
                    raise ValueError("unverified coin valuation")
        parts.append(TRANSLATION_MARKER.sub(lambda m: literals[int(m[1])], translated))
    return "\n\n".join(parts)


def translate_to_zh(text: str) -> str:
    if not is_mostly_english(text):
        return text
    cache = load_json(TRANSLATION_CACHE, {}, strict=True)
    key, translation_source, source_language = translation_request(text)
    if key in cache:
        return str(cache[key])
    translated = translate_source_to_zh(translation_source, source_language)
    cache[key] = translated
    save_json(TRANSLATION_CACHE, cache)
    time.sleep(0.2)
    return translated


def fmt_time(value: str) -> str:
    if not value:
        return ""
    try:
        d = dt.datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(dt.timezone(dt.timedelta(hours=8)))
        return d.strftime("%m-%d %H:%M")
    except Exception:
        return value


URL_RE = re.compile(
    r"https?://\s*\S+|www\.\S+|(?<![A-Za-z0-9@])(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}/\S+",
    re.IGNORECASE,
)


def clean_report_text(text: str) -> str:
    text = normalize_tweet_newlines(text)
    replacements = {
        "It's unwise to fade $MSTR": "不宜看空 $MSTR",
        "He's down 709K at the moment. Track this whale with Hyperbot:": "该鲸鱼目前浮亏约 70.9 万美元：",
        "Track this whale with Hyperbot:": "在 Hyperbot 追踪该鲸鱼：",
        "Address:": "地址：",
    }
    if is_mostly_english(text):
        for old, new in replacements.items():
            text = text.replace(old, new)
    text = strip_promo_tail(URL_RE.sub("", text))
    text = re.sub(r"\b(?:x\.com|twitter\.com)\s*/\s*\S+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"地址[:：]\s*\S+(?:\s*…)?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bs/\d+\S*(?:\s*…)?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:y|ss|dress|ost|announcement/detail|proposal)/\S+(?:\s*…)?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<![A-Za-z0-9])(?:[A-Za-z0-9._~-]+/)+[A-Za-z0-9._~-]+\.(?:html?|php)(?:\?\S*)?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\S+\?(?:activeTab|_dp|utm_|ref=)\S*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"感谢\s+@\w+\s+作为.*?赞助商。?", "", text)
    text = re.sub(r"\b0x[0-9a-f]{10,}(?:[.#/][\w.-]+)?(?:\s*…|\s*\.\.\.)?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[0-9a-f]{24,}(?:[.#/][\w.-]+)?(?:\s*…|\s*\.\.\.)?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[1-9A-HJ-NP-Za-km-z]{32,}(?:[.#/][\w.-]+)?(?:\s*…|\s*\.\.\.)?", "", text)
    text = re.sub(r"\s+(?=[，。！？、；：,.!?;:])", "", text)
    text = re.sub(r"(?:\s*…|\s*\.\.\.)\s*$", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def tweet_link_lines(tweet: dict[str, Any]) -> list[str]:
    stored_urls = tweet.get("external_urls")
    candidates = list(stored_urls) if isinstance(stored_urls, list) else []
    candidates.extend(re.findall(r"https?://\S+|www\.\S+", str(tweet.get("text") or ""), re.IGNORECASE))
    urls: list[str] = []
    for raw in candidates:
        url = str(raw).strip().rstrip(".,!?;:，。！？；：)]}）】")
        if url.lower().startswith("www."):
            url = "https://" + url
        try:
            host = (urllib.parse.urlsplit(url).hostname or "").lower()
        except ValueError:
            continue
        if host in {"t.co", "www.t.co"}:
            continue
        if url.startswith(("http://", "https://")) and url not in urls:
            urls.append(url)
    if tweet.get("public_source") == "FxEmbed":
        return [("原帖：" if url == tweet["url"] else "引用链接：") + url for url in urls]
    return [f"链接：{url}" for url in urls]


def trim_text(text: str, limit: int) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    head = text[:limit]
    min_pos = max(40, int(limit * 0.55))
    for mark in ["。", "！", "？", ". ", "! ", "? ", "；", ";", "，", ","]:
        pos = head.rfind(mark)
        if pos >= min_pos:
            return head[:pos + len(mark)].rstrip(" ，,。:：;；") + "..."
    return head.rstrip(" ，,。:：;；") + "..."


def compact_text(text: str, limit: int) -> str:
    text = clean_report_text(text).replace("\n", " ")
    text = re.sub(r"^\s*(刚刚消息|刚刚|BREAKING|JUST IN)\s*[:：]\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*\d+\s*/\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if limit > 0 and len(text) > limit:
        return trim_text(text, limit)
    return text


def headline_text(text: str, limit: int) -> str:
    text = compact_text(text, limit=0)
    text = re.sub(r"^(消息|新闻|快讯)\s*[:：]\s*", "", text)
    parts = re.split(r"(?<=[。！？!?])\s+|[；;]\s*", text)
    text = parts[0].strip() if parts and parts[0].strip() else text
    if limit > 0 and len(text) > limit:
        return trim_text(text, limit)
    return text


def build_report(results: list[dict[str, Any]], hours: int) -> str:
    now = cn_now().strftime("%m-%d %H:%M")
    total = sum(len(x.get("tweets", [])) for x in results)
    lines = [
        f"X KOL {hours}H | {len(results)}人 | {total}条 | {now}",
        "",
    ]
    for item in results:
        tweets = item.get("tweets", [])
        if not tweets:
            continue
        lines.append(f"## {item.get('name')} {item.get('handle')}")
        for index, tw in enumerate(tweets, 1):
            translation = displayed_translation(tw)
            body = clean_report_text(str(translation or tw.get("text") or ""))
            if translation:
                original = clean_report_text(str(tw.get("text", "")))
                if original:
                    body = f"{body}\n原文：{original}"
            when = fmt_time(str(tw.get("created_at", "")))
            lines.append("")
            lines.append(f"{index}. {when}")
            lines.append(body)
            lines.extend(tweet_link_lines(tw))
        lines.append("")
    if total == 0:
        lines.append("最近 24 小时没有抓到可读推文。")
    return "\n".join(lines).strip() + "\n"


IMPORTANT_TERMS = [
    "btc", "bitcoin", "eth", "ethereum", "sol", "hype", "mstr", "strategy",
    "etf", "fed", "fomc", "降息", "加息", "资金", "流入", "流出", "储备",
    "rate cut", "rate cuts", "rate hike", "rate hikes", "rates unchanged", "rates on hold",
    "利率不变", "利率不變", "维持利率", "維持利率", "成交量", "交易量",
    "抄底", "止盈", "回踩", "突破", "空单", "多单", "杠杆", "爆仓",
    "链上", "巨鲸", "持仓", "资金费率", "稳定币", "监管", "安全", "漏洞",
    "攻击", "洗钱", "lazarus", "drainer", "hack", "exploit", "blackrock",
    "coinbase", "whale", "钱包", "转移", "gold", "黄金", "oil", "石油",
    "伊朗", "霍尔木兹", "制裁", "openai", "ai", "模型", "cursor", "google",
]

LOW_SIGNAL_TERMS = [
    "世界杯", "阿根廷", "埃及", "就你", "朋友圈", "亏麻了", "心都要碎了",
    "不能按时完成任务", "做事方法", "马斯克说，传统媒体", "了解更多",
    "track the address", "not looking so good", "current meta",
]
HARD_LOW_SIGNAL_TERMS = [
    "下载coinbase", "做个三明治", "法律条款", "资本有风险", "交易竞赛",
    "瓜分", "抽奖", "门票", "报名成功", "活动页面", "现在申购",
    "立即开始", "交易赚币", "折价买币奖池", "观赛季", "看球",
    "女团", "德州", "竞猜区", "奖池", "赞助。有观点",
]
TOKEN_ONLY_TERMS = {
    "btc", "bitcoin", "eth", "ethereum", "sol", "hype", "mstr",
    "crypto", "比特币", "加密", "加密货币",
    "$btc", "$eth", "$sol", "$hype", "$mstr",
}
EXCLUDED_TELEGRAM_TERMS = ["slowmist", "慢雾"]
FOCUS_SOURCE_TERMS = [
    "coindesk", "coinmarketcap", "lookonchain", "spot on chain", "whale alert",
    "wublockchain", "吴说", "arkham", "nansen", "peckshield", "hyperbot",
    "ethereum foundation", "binance", "币安", "okx", "coinbase",
    "openai", "sam altman", "sundar pichai",
]
DEFAULT_FOCUS_PER_KOL = 6


def tweet_body(tweet: dict[str, Any], limit: int) -> str:
    override = str(tweet.get("_body") or "")
    if override:
        return compact_text(override, limit)
    return compact_text(str(displayed_translation(tweet) or tweet.get("text") or ""), limit)


def tweet_time_text(tweet: dict[str, Any]) -> str:
    return fmt_time(str(tweet.get("created_at", ""))).split(" ", 1)[-1]


def text_has_term(text: str, term: str) -> bool:
    blob = str(text or "").lower()
    needle = str(term or "").lower()
    if not needle:
        return False
    if re.fullmatch(r"[a-z0-9 ]+", needle):
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", blob))
    return needle in blob


def row_signal_score(row: dict[str, Any]) -> int:
    tweet = row["tweet"]
    body = tweet_body(tweet, 900)
    score = 0
    score += sum(2 for term in IMPORTANT_TERMS if text_has_term(body, term))
    score -= sum(3 for term in LOW_SIGNAL_TERMS if text_has_term(body, term))
    if len(body) < 12:
        score -= 4
    if "$" in body:
        score += 2
    if str(tweet.get("_thread_count") or ""):
        score += 2
    return score


def has_important_signal(text: str) -> bool:
    return "$" in text or any(text_has_term(text, term) for term in IMPORTANT_TERMS)


def is_focus_row(row: dict[str, Any]) -> bool:
    body = tweet_body(row["tweet"], 900)
    source = f"{row.get('name', '')} {row.get('handle', '')}".lower()
    return has_important_signal(body) or any(term in source for term in FOCUS_SOURCE_TERMS) or row_signal_score(row) > 0


def is_token_only_text(text: str) -> bool:
    token_text = re.sub(r"[#＃$＄]", "", text.strip().lower())
    token_text = re.sub(r"[，,。.!！?？；;：:、/|()\[\]【】]+", " ", token_text)
    tokens = [token for token in re.split(r"\s+", token_text) if token]
    return bool(tokens) and len(tokens) <= 5 and all(token in TOKEN_ONLY_TERMS for token in tokens)


def is_low_signal_row(row: dict[str, Any]) -> bool:
    body = tweet_body(row["tweet"], 900)
    compact = re.sub(r"\s+", " ", body).strip()
    lower = compact.lower()
    if not compact:
        return True
    if is_token_only_text(compact):
        return True
    if any(text_has_term(lower, term) for term in HARD_LOW_SIGNAL_TERMS):
        return True
    if any(text_has_term(lower, term) for term in LOW_SIGNAL_TERMS):
        return not has_important_signal(compact)
    cjk = sum("\u4e00" <= ch <= "\u9fff" for ch in compact)
    letters = sum(ch.isascii() and ch.isalpha() for ch in compact)
    if letters >= 8 and cjk == 0 and len(compact) <= 40 and not has_important_signal(compact):
        return True
    if re.fullmatch(r"\d+\s*[-.)/]\s*[A-Za-z0-9_.-]{1,20}", compact) and not has_important_signal(compact):
        return True
    if len(compact) <= 8 and not has_important_signal(compact):
        return True
    if len(compact) <= 24 and not has_important_signal(compact) and not re.search(r"\d", compact):
        return True
    return False


def is_excluded_telegram_row(row: dict[str, Any]) -> bool:
    body = tweet_body(row["tweet"], 900).lower()
    if not body or (re.search(r"\b(?:giving away|giveaway|lucky winners)\b", body)
                    and re.search(r"\b(?:to enter|retweet|repost to win)\b", body)):
        return True
    return any(text_has_term(body, term) for term in EXCLUDED_TELEGRAM_TERMS)


def telegram_row_sort_key(row: dict[str, Any]) -> tuple[int, int]:
    kol_order = int(row.get("_kol_order", 999999))
    tweet_time = int(row.get("tweet", {}).get("created_at_ms") or 0)
    return (kol_order, -tweet_time)


def telegram_rows(results: list[dict[str, Any]], per_kol: int, include_low_signal: bool) -> list[dict[str, Any]]:
    active = [x for x in results if x.get("tweets")]
    rows: list[dict[str, Any]] = []
    for kol_order, item in enumerate(active):
        tweets = item.get("tweets", [])
        name = str(item.get("name") or item.get("handle") or "").strip()
        handle = str(item.get("handle") or "").strip()
        qualified: list[dict[str, Any]] = []
        for tw in tweets:
            row = {"name": name, "handle": handle, "tweet": tw, "_kol_order": kol_order}
            if is_excluded_telegram_row(row):
                continue
            if include_low_signal or not is_low_signal_row(row):
                qualified.append(row)
        rows.extend(qualified[:per_kol] if per_kol > 0 else qualified)
    rows.sort(key=telegram_row_sort_key)
    return rows


def merge_thread_rows(rows: list[dict[str, Any]], tweet_chars: int) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    order: list[tuple[str, str]] = []
    for row in rows:
        tweet = row["tweet"]
        author_key = str(row.get("handle") or row.get("name") or "").lower()
        created_ms = int(tweet.get("created_at_ms") or 0)
        minute_key = str(created_ms // 60_000) if created_ms else str(tweet.get("created_at") or "")[:16]
        key = (author_key, minute_key)
        if key not in buckets:
            order.append(key)
            buckets[key] = []
        buckets[key].append(row)

    merged: list[dict[str, Any]] = []
    for key in order:
        group = buckets[key]
        if len(group) < 2:
            merged.extend(group)
            continue
        bodies = [tweet_body(row["tweet"], 160) for row in group if tweet_body(row["tweet"], 160)]
        raw_bodies = [
            str(row["tweet"].get("text") or row["tweet"].get("translation_zh") or "")
            for row in group
        ]
        numbered = sum(1 for body in raw_bodies if re.match(r"^\s*\d+\s*/", body))
        if numbered < 2:
            merged.extend(group)
            continue
        first = dict(group[0]["tweet"])
        parts = []
        for body in bodies[:5]:
            head = headline_text(body, max(70, tweet_chars // 2))
            if head and head not in parts:
                parts.append(head)
        first["_thread_count"] = len(group)
        first["_body"] = f"thread {len(group)}条合并：" + "；".join(parts)
        merged.append({
            "name": group[0]["name"],
            "handle": group[0].get("handle", ""),
            "tweet": first,
            "_kol_order": group[0].get("_kol_order", 999999),
        })
    merged.sort(key=telegram_row_sort_key)
    return merged


def focus_rows(rows: list[dict[str, Any]], tweet_chars: int, limit: int, per_kol: int) -> list[dict[str, Any]]:
    merged = [row for row in merge_thread_rows(rows, tweet_chars) if is_focus_row(row)]
    merged.sort(key=telegram_row_sort_key)
    if per_kol > 0:
        counts: dict[tuple[str, str], int] = {}
        capped: list[dict[str, Any]] = []
        for row in merged:
            key = (str(row.get("name") or ""), str(row.get("handle") or ""))
            if counts.get(key, 0) >= per_kol:
                continue
            counts[key] = counts.get(key, 0) + 1
            capped.append(row)
        merged = capped
    return merged[:limit] if limit > 0 else merged


def telegram_section(number: int, row: dict[str, Any], tweet_chars: int, show_name: bool = True) -> str:
    tw = row["tweet"]
    body = tweet_body(tw, tweet_chars)
    if not body:
        return ""
    public = tw.get("public_source") == "FxEmbed"
    when = fmt_time(str(tw.get("created_at", ""))) if public else tweet_time_text(tw)
    name = str(row.get("name") or row.get("handle") or "").strip() or "unknown"
    handle = str(row.get("handle") or "").strip()
    author = name
    if show_name and handle and handle not in author:
        author = f"{author} {handle}"
    if public and len(body) > 300:
        body = paragraph_text(body)
    if row.get("also_reported"):
        body += "\n同文：" + "、".join(row["also_reported"])
    if public and not show_name:
        return f"{when}  {body}"
    title = f"{number}. {author} | {when}" if show_name else f"{number}. {when}"
    return f"{title}\n{body}"


def paragraph_text(text: str) -> str:
    parts = []
    start = 0
    for stop in re.finditer(r"[。！？；]|[.!?](?=\s)", text):
        if stop.end() - start >= 135 and len(text) - stop.end() >= 50:
            parts.append(text[start:stop.end()].strip())
            start = stop.end()
    parts.append(text[start:].strip())
    return "\n".join(parts)


def telegram_kol_blocks(rows: list[dict[str, Any]], tweet_chars: int, style: str) -> list[dict[str, Any]]:
    if style not in {"digest", "list"}:
        raise ValueError(f"unsupported Telegram style: {style}")
    blocks: list[dict[str, Any]] = []
    number = 1
    if style == "digest":
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in rows:
            key = (str(row.get("name") or ""), str(row.get("handle") or ""))
            grouped.setdefault(key, []).append(row)
        for (name, handle), group in grouped.items():
            author = name or handle or "unknown"
            if handle and handle not in author:
                author = f"{author} {handle}"
            sections: list[str] = []
            for row in group:
                section = telegram_section(number, row, tweet_chars, show_name=False)
                if section:
                    sections.append(section)
                    number += 1
            if sections:
                blocks.append({"title": author, "sections": sections, "count": len(sections)})
        return blocks
    for row in rows:
        section = telegram_section(number, row, tweet_chars, show_name=True)
        if not section:
            continue
        blocks.append({"title": "", "sections": [section], "count": 1})
        number += 1
    return blocks


def block_text(title: str, sections: list[str], continued: bool = False) -> str:
    if not title:
        return "\n\n".join(sections)
    suffix = " 续" if continued else ""
    return "\n\n".join([f"## {title}{suffix}", *sections])


def pack_telegram_blocks(blocks: list[dict[str, Any]], group_size: int) -> list[list[dict[str, Any]]]:
    max_items = group_size if group_size > 0 else sum(int(block.get("count") or 0) for block in blocks)
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_count = 0
    for block in blocks:
        if not block.get("sections"):
            continue
        title = str(block["title"])
        sections = list(block["sections"])
        sent = 0
        while sent < len(sections):
            group_limit = max_items
            if current_count >= group_limit:
                groups.append(current)
                current = []
                current_count = 0
                group_limit = max_items
            room = group_limit - current_count if group_limit > 0 else len(sections) - sent
            take = min(room, len(sections) - sent)
            continued = sent > 0
            text = block_text(title, sections[sent:sent + take], continued=continued)
            current.append({"text": text, "count": take})
            current_count += take
            sent += take
    if current:
        groups.append(current)
    return groups or [[]]


def build_market_report(
    hours: int,
    stablecoin_summary: str,
    total_pages: int = 1,
    mode: str = "full",
    generated_at: str = "",
) -> str:
    mode_suffix = " 重点" if mode == "focus" else ""
    now = generated_at or cn_now().strftime("%m-%d %H:%M")
    if total_pages > 1:
        header = f"市场全景 {hours}H{mode_suffix} | 第1/{total_pages}页 | {now}"
    else:
        header = f"市场全景 {hours}H{mode_suffix} | {now}"
    lines = [header]
    if stablecoin_summary:
        lines.extend(market_summary_with_separators(stablecoin_summary.splitlines()))
    return "\n".join(lines).strip() + "\n"


def build_telegram_reports(
    results: list[dict[str, Any]],
    hours: int,
    tweet_chars: int,
    per_kol: int,
    style: str,
    group_size: int,
    mode: str = "full",
    focus_limit: int = 0,
    focus_per_kol: int = DEFAULT_FOCUS_PER_KOL,
    include_low_signal: bool = False,
    stablecoin_summary: str = "",
) -> list[str]:
    active = [x for x in results if x.get("tweets")]
    summary = scan_summary(results)
    rows = telegram_rows(active, per_kol, include_low_signal)
    if mode == "focus":
        rows = focus_rows(rows, tweet_chars, focus_limit, focus_per_kol)
    now = cn_now().strftime("%m-%d %H:%M")
    selected_kol_title = "重点KOL" if mode == "focus" else "展示KOL"
    active_kol_label = f"{len(active)}/{len(results)}"
    scan_error_count = summary["errors"]
    unavailable_kol_count = summary["unavailable"] + summary["paused"]
    renamed_handles = [
        f"{item['configured_handle']}->{item['handle']}"
        for item in results
        if item.get("configured_handle")
        and str(item.get("configured_handle")).lower() != str(item.get("handle")).lower()
    ]
    unavailable_handles = []
    for item in results:
        if not str(item.get("error") or "").endswith(ACCOUNT_UNAVAILABLE_ERROR):
            continue
        reason = str(item.get("unavailable_reason") or "")
        action = "自动查改名" if reason == "missing" else "自动复查"
        unavailable_handles.append(
            f"{str(item.get('handle') or '').strip()}"
            f"({int(item.get('unavailable_days') or 1)}/"
            f"{UNAVAILABLE_REMOVAL_DAYS}，{action})"
        )
    unavailable_line = f"不可用KOL:{'、'.join(unavailable_handles)}" if unavailable_handles else ""
    renamed_line = f"账号改名:{'、'.join(renamed_handles)}" if renamed_handles else ""
    paused_handles = []
    for item in results:
        if item.get("status") != "paused":
            continue
        next_recheck_date = str(item.get("next_recheck_date") or "")
        display_date = next_recheck_date[5:] if len(next_recheck_date) == 10 else next_recheck_date
        paused_handles.append(
            f"{str(item.get('handle') or '').strip()}（下次复查 {display_date}）"
        )
    paused_line = f"封号暂停:{'、'.join(paused_handles)}" if paused_handles else ""
    fallback_used = summary["fallback_used"]
    fallback_deferred = summary["fallback_deferred"]
    fallback_total = fallback_used + fallback_deferred
    fallback_line = ""
    if fallback_total:
        fallback_line = f"搜索回退:{fallback_used}/{fallback_total}"
        if fallback_deferred:
            fallback_line += f"（延后{fallback_deferred}）"
    page_issue_handles = [
        str(item.get("handle") or "").strip()
        for item in results
        if item.get("status") == "error"
        and not (
            item.get("diagnostics", {}).get("global_page_deferred")
            and not item.get("diagnostics", {}).get("recovery_attempted")
        )
        and (
            item.get("diagnostics", {}).get("deferred_recovery")
            or str(item.get("error") or "").endswith(RECOVERABLE_X_PAGE_ERRORS)
        )
    ]
    scan_issue_handles = [
        str(item.get("handle") or "").strip()
        for item in results
        if item.get("status") == "error"
        and not str(item.get("error") or "").endswith(ACCOUNT_UNAVAILABLE_ERROR)
        and not item.get("diagnostics", {}).get("deferred_recovery")
        and not str(item.get("error") or "").endswith(RECOVERABLE_X_PAGE_ERRORS)
    ]
    page_issue_line = f"页面异常:{'、'.join(page_issue_handles)}" if page_issue_handles else ""
    scan_issue_line = f"扫描异常:{'、'.join(scan_issue_handles)}" if scan_issue_handles else ""
    recovery_deferred_line = (
        f"恢复延后:{summary['recovery_deferred']}"
        if summary["recovery_deferred"]
        else ""
    )
    status_lines = [
        line
        for line in (
            renamed_line,
            unavailable_line,
            paused_line,
            fallback_line,
            page_issue_line,
            scan_issue_line,
            recovery_deferred_line,
        )
        if line
    ]
    status_header = " | ".join(status_lines)
    if not rows:
        empty_text = "最近 24 小时有推文，但没有内容通过当前筛选。" if active else "最近 24 小时没有抓到可读推文。"
        market_report = build_market_report(
            hours,
            stablecoin_summary,
            mode=mode,
            generated_at=now,
        )
        status_text = f"状态 | {status_header}\n\n" if status_header else ""
        return [market_report.rstrip() + f"\n\n{status_text}{empty_text}\n"]

    blocks = telegram_kol_blocks(rows, tweet_chars, style)
    display_total = sum(int(block.get("count") or 0) for block in blocks)
    display_kol_count = len({
        (str(row.get("name") or "").strip(), str(row.get("handle") or "").strip())
        for row in rows
    })
    groups = pack_telegram_blocks(blocks, group_size)
    total_pages = len(groups) + 1
    reports = [build_market_report(
        hours,
        stablecoin_summary,
        total_pages=total_pages,
        mode=mode,
        generated_at=now,
    )]
    mode_suffix = " 重点" if mode == "focus" else ""

    for page_number, group in enumerate(groups, 2):
        group_count = sum(int(part.get("count") or 0) for part in group)
        if page_number == 2:
            header = f"KOL推文 {hours}H{mode_suffix} | 第{page_number}/{total_pages}页 | {now}"
            stats_line = (
                f"KOL扫描 正常{summary['success']} | 不可用{unavailable_kol_count} | "
                f"失败{scan_error_count} | 活跃{active_kol_label} | "
                f"{selected_kol_title} {display_kol_count} | 总推文 {display_total} | 本页 {group_count}"
            )
            lines = [header, stats_line]
        else:
            header = (
                f"KOL推文 {hours}H{mode_suffix} | 第{page_number}/{total_pages}页 | "
                f"总推文 {display_total} | 本页 {group_count} | {now}"
            )
            lines = [header]
        if page_number == 2 and status_header:
            lines.append(f"状态 | {status_header}")
        for part in group:
            lines.extend(["", str(part.get("text") or "").strip()])
        reports.append("\n".join(lines).strip() + "\n")
    return reports


def build_telegram_report(
    results: list[dict[str, Any]],
    hours: int,
    tweet_chars: int,
    per_kol: int,
    style: str,
    group_size: int = 20,
    mode: str = "full",
    focus_limit: int = 0,
    focus_per_kol: int = DEFAULT_FOCUS_PER_KOL,
    include_low_signal: bool = False,
    stablecoin_summary: str = "",
) -> str:
    return "\n---\n\n".join(
        report.strip()
        for report in build_telegram_reports(
            results,
            hours,
            tweet_chars,
            per_kol,
            style,
            group_size,
            mode,
            focus_limit,
            focus_per_kol,
            include_low_signal,
            stablecoin_summary,
        )
    ) + "\n"


def cached_results(limit: int, hours: int, handles: str = "") -> list[dict[str, Any]]:
    store = load_json(TWEET_STORE, {"tweets": {}}, strict=True)
    wanted = {"@" + x.strip().lstrip("@").lower() for x in handles.split(",") if x.strip()}
    aliases = store.get("handle_aliases", {})
    if not isinstance(aliases, dict):
        raise RuntimeError("invalid handle_aliases in tweets.json")
    configured = wanted or {row["handle"].lower() for row in parse_kols(KOLS_FILE)}
    allowed: set[str] = set()
    for handle in configured:
        canonical = canonical_handle(handle)
        if not canonical:
            continue
        allowed.add(canonical.lower())
        allowed.add(resolve_handle_alias(canonical, aliases).lower())
    cutoff_ms = int((dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).timestamp() * 1000)
    rows = sorted(store.get("tweets", {}).values(), key=lambda x: x.get("created_at_ms", 0), reverse=True)
    rows_24h = []
    handles_24h = set()
    for row in rows:
        if int(row.get("created_at_ms") or 0) < cutoff_ms:
            continue
        handle = str(row.get("handle") or "")
        if handle.lower() not in allowed:
            continue
        rows_24h.append(row)
        handles_24h.add(handle.lower())
    selected = rows_24h[:limit] if limit > 0 else rows_24h
    grouped: dict[str, dict[str, Any]] = {}
    for row in selected:
        handle = str(row.get("handle") or "")
        item = grouped.setdefault(handle, {
            "name": row.get("name", ""),
            "handle": handle,
            "note": row.get("note", ""),
            "_total_24h": sum(1 for x in rows_24h if str(x.get("handle") or "").lower() == handle.lower()),
            "_global_total_24h": len(rows_24h),
            "_global_kol_24h": len(handles_24h),
            "tweets": [],
        })
        item["tweets"].append(row)
    return list(grouped.values())


def split_message(text: str, limit: int = TELEGRAM_MESSAGE_LIMIT) -> list[str]:
    continuation = "（续）\n"
    chunk_limit = limit - len(continuation)
    chunks: list[str] = []
    remaining = text.strip()
    while len(remaining) > chunk_limit:
        chunk_count = (len(remaining) + chunk_limit - 1) // chunk_limit
        target = (len(remaining) + chunk_count - 1) // chunk_count
        before = remaining.rfind("\n\n", 0, target + 1)
        after = remaining.find("\n\n", target)
        candidates = [pos for pos in (before, after) if target // 2 <= pos <= chunk_limit]
        separator_len = 2
        if not candidates:
            before = remaining.rfind("\n", 0, target + 1)
            after = remaining.find("\n", target)
            candidates = [pos for pos in (before, after) if target // 2 <= pos <= chunk_limit]
            separator_len = 1
        split_at = min(candidates, key=lambda pos: abs(pos - target)) if candidates else target
        chunks.append(remaining[:split_at])
        remaining = remaining[split_at + separator_len:] if candidates else remaining[split_at:]
    if remaining:
        chunks.append(remaining)
    return [chunk if index == 0 else continuation + chunk for index, chunk in enumerate(chunks)] or [text]


def telegram_retry_delay(attempt: int, body: str = "", headers: Any = None) -> float:
    try:
        payload = json.loads(body)
    except (TypeError, ValueError):
        payload = {}
    parameters = payload.get("parameters") if isinstance(payload, dict) else None
    now = cn_now()
    return max(
        TELEGRAM_RETRY_BASE_SECONDS * (2 ** attempt),
        retry_after_seconds((headers or {}).get("Retry-After"), now),
        retry_after_seconds(parameters.get("retry_after"), now) if isinstance(parameters, dict) else 0,
    )


def telegram_send_chunk(chunk: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")
    if token.startswith("TELEGRAM_BOT_TOKEN=") or token.startswith("@") or not re.fullmatch(r"\d+:[A-Za-z0-9_-]{20,}", token):
        raise RuntimeError("invalid TELEGRAM_BOT_TOKEN secret: put only the token value, not the bot name or TELEGRAM_BOT_TOKEN=...")
    if chat_id.startswith("TELEGRAM_CHAT_ID="):
        raise RuntimeError("invalid TELEGRAM_CHAT_ID secret: put only the chat id value, not TELEGRAM_CHAT_ID=...")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": chunk,
        "disable_web_page_preview": "true",
    }).encode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/x-www-form-urlencoded"})
    for attempt in range(TELEGRAM_SEND_RETRIES + 1):
        try:
            with TELEGRAM_OPENER.open(req, timeout=30) as resp:
                data = json.load(resp)
            break
        except urllib.error.HTTPError as exc:
            with exc:
                body = exc.read().decode("utf-8", errors="replace")
            if exc.code not in TELEGRAM_RETRYABLE_HTTP_CODES or attempt >= TELEGRAM_SEND_RETRIES:
                hint = " check TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID secrets" if exc.code in {400, 401, 403} else ""
                uncertainty = " send result is uncertain; not retrying" if exc.code in {408, 425, 500, 502, 503, 504} else ""
                raise RuntimeError(f"telegram HTTP {exc.code}:{hint}{uncertainty}") from exc
            delay = telegram_retry_delay(attempt, body, exc.headers)
            if delay > TELEGRAM_RETRY_MAX_SECONDS:
                raise RuntimeError(f"telegram HTTP 429: required wait {delay:g}s exceeds retry budget") from exc
            print(
                f"[telegram-retry] HTTP {exc.code} attempt={attempt + 1}/{TELEGRAM_SEND_RETRIES} delay={delay:.1f}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise RuntimeError(f"telegram {type(exc).__name__}; send result is uncertain; not retrying") from exc
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, dict) or data.get("ok") is not True or type(result.get("message_id")) is not int:
        raise RuntimeError("invalid Telegram receipt; send result is uncertain; not retrying")


def telegram_send(text: str) -> None:
    for chunk in split_message(text):
        telegram_send_chunk(chunk)


def telegram_report_row_count(report: str) -> int:
    for line in report.splitlines()[:3]:
        match = re.search(r"(?:本页:|本页\s+|本组:|本组\s+)(\d+)", line)
        if match:
            return int(match.group(1))
    if report.startswith("市场全景 "):
        return 0
    raise RuntimeError("Telegram report header is missing its row count")


def telegram_send_reports(reports: list[str]) -> dict[str, int]:
    rows = sum(telegram_report_row_count(report) for report in reports)
    for report in reports:
        telegram_send(report)
    return {"groups": len(reports), "rows": rows}


def telegram_report_timestamp_normalized(report: str) -> str:
    return re.sub(
        r"(?m)^([^\n]* \| )\d{2}-\d{2} \d{2}:\d{2}(?= \||$)",
        r"\1<generated-at>",
        report,
        count=1,
    )


def telegram_report_is_summary_heading(line: str) -> bool:
    return line.startswith((
        "市场 | ",
        "加密市场",
        "市场现货",
        "市场合约",
        "链上确认交易（截至 ",
        "Hyperliquid清算价",
        "美国国债",
        "ETH 质押",
        "稳定币",
        "现货ETF资金流",
        "Strategy（微策略）",
        "美国宏观日程",
        "稳定币 | ",
        "稳定币流通量 | ",
        "口径：",
    )) or line.strip() in {"USDT", "USDC"}


def telegram_report_without_market_summary(report: str) -> str:
    lines = report.splitlines()
    metadata_end = len(lines)
    for index in range(1, len(lines)):
        if not lines[index].strip():
            metadata_end = index
            break
    kept = lines[:1]
    in_summary = False
    for line in lines[1:metadata_end]:
        if is_telegram_section_separator(line):
            continue
        if telegram_report_is_summary_heading(line):
            in_summary = True
            continue
        if in_summary:
            continue
        kept.append(line)
    kept.extend(lines[metadata_end:])
    return "\n".join(kept)


def telegram_report_summary_lines(report: str) -> list[str]:
    lines = report.splitlines()
    summary: list[str] = []
    for line in lines[1:]:
        if not line.strip():
            break
        if line == "KOL 推文":
            break
        if is_telegram_section_separator(line):
            continue
        if telegram_report_is_summary_heading(line):
            summary.append(line)
        elif summary:
            summary.append(line)
    return summary


def telegram_reports_fingerprint(reports: list[str]) -> str:
    normalized: list[str] = []
    for report in reports:
        report = telegram_report_timestamp_normalized(report)
        # Market data is refreshed on every run and must not invalidate a
        # Telegram resume record created before or after that refresh.
        report = telegram_report_without_market_summary(report)
        normalized.append(report + "\n")
    payload = "\n\0\n".join(normalized).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def telegram_report_legacy_summary_line(report: str) -> str:
    summary = telegram_report_summary_lines(report)
    if not summary:
        return ""
    if len(summary) == 1 and summary[0].startswith(("市场 | ", "稳定币 | ", "稳定币流通量 | ")):
        return summary[0]

    sections: dict[str, list[str]] = {}
    section = ""
    for line in summary:
        if telegram_report_is_summary_heading(line):
            if line.startswith("加密市场"):
                section = "加密市场"
            elif line.startswith("市场现货"):
                section = "市场现货"
            elif line.startswith("市场合约"):
                section = "市场合约"
            elif line.startswith("口径："):
                section = "口径"
            else:
                section = line.strip()
            sections.setdefault(section, [])
        elif section:
            sections[section].append(line.strip())

    parts: list[str] = []
    replacements = (
        ("全网（CEX+DEX）24H成交", "全网现货24H成交（CEX+DEX）"),
        ("DEX 24H成交", "DEX现货24H成交"),
        ("CEX 24H成交（估算）", "CEX现货24H成交（估算）"),
        ("全网24H成交", "全网合约24H成交"),
    )
    parts.extend(sections.get("加密市场", []))
    for line in sections.get("市场现货", []):
        for old, new in replacements[:3]:
            line = line.replace(old, new)
        parts.append(line)
    for line in sections.get("市场合约", []):
        parts.append(line.replace("全网24H成交", "全网合约24H成交"))
    for symbol in ("USDT", "USDC"):
        fields = []
        symbol_lines = list(sections.get(symbol, []))
        symbol_lines.extend(
            line.removeprefix(symbol)
            for line in sections.get("稳定币", [])
            if line.startswith(symbol)
        )
        for line in symbol_lines:
            if not line.startswith(("流通量 ", "流通 ", "24H现货成交 ", "现货成交 ", "现货24H成交 ")):
                continue
            line = line.replace("流通量 ", "流通")
            line = line.replace("流通 ", "流通")
            line = line.replace("24H现货成交 ", "全市场现货24H成交")
            line = line.replace("现货成交 ", "全市场现货24H成交")
            line = line.replace("现货24H成交 ", "全市场现货24H成交")
            fields.append(line)
        if fields:
            parts.append(f"{symbol} " + " ".join(fields))
    if sections.get("Strategy（微策略）"):
        parts.append("Strategy（微策略） " + " ".join(sections["Strategy（微策略）"]))
    if sections.get("美国国债"):
        parts.append("美国国债 " + " ".join(sections["美国国债"]))
    return "市场 | " + " | ".join(parts) if parts else ""


def telegram_legacy_report(report: str, include_summary: bool) -> str:
    lines = report.splitlines()
    metadata_end = next((index for index, line in enumerate(lines[1:], 1) if not line.strip()), len(lines))
    header = lines[0] if lines else ""
    stats_line = next(
        (line for line in lines[1:metadata_end] if line.startswith(("KOL扫描 ", "扫描 "))),
        "",
    )
    timestamp_match = re.search(r" \| (\d{2}-\d{2} \d{2}:\d{2})(?: \|.*)?$", header)
    stats_match = re.match(
        r"(?:KOL扫描|扫描) 正常(\d+) \| 不可用(\d+) \| 失败(\d+) \| 活跃(\d+)/(\d+) \| "
        r"((?:展示KOL|重点KOL)) (\d+) \| (?:总推文|推文) (\d+) \| (?:本页|本组) (\d+)$",
        stats_line,
    )
    if timestamp_match and stats_match:
        header = (
            f"{header[:timestamp_match.start()]} | "
            f"扫描KOL:{stats_match.group(1)}/{stats_match.group(5)} | "
            f"扫描失败:{stats_match.group(3)} | "
            f"活跃KOL:{stats_match.group(4)}/{stats_match.group(5)} | "
            f"{stats_match.group(6)}:{stats_match.group(7)} | "
            f"推文:{stats_match.group(8)} | 本组:{stats_match.group(9)} | "
            f"{timestamp_match.group(1)}"
        )
    summary = []
    if include_summary:
        legacy_summary = telegram_report_legacy_summary_line(report)
        if legacy_summary:
            summary = [legacy_summary]
    statuses: list[str] = []
    for line in lines[1:metadata_end]:
        if line.startswith("状态 | "):
            statuses.extend(
                status
                for status in line.removeprefix("状态 | ").split(" | ")
                if status.startswith(("账号改名:", "不可用KOL:", "封号暂停:"))
            )
        elif line.startswith(("账号改名:", "不可用KOL:", "封号暂停:")):
            statuses.append(line)
    return "\n".join([header, *summary, *statuses, *lines[metadata_end:]]) + "\n"


def telegram_previous_market_label_report(report: str) -> str:
    lines = report.splitlines()
    if len(lines) < 2:
        return report
    header_match = re.fullmatch(
        r"市场全景 (\d+)H( 重点)? \| 第(\d+)/(\d+)页 \| (.+)",
        lines[0],
    )
    if not header_match:
        return report
    previous_mode = "重点" if header_match.group(2) else "全景"
    lines[0] = (
        f"加密市场 {header_match.group(1)}H {previous_mode} | "
        f"第{header_match.group(3)}/{header_match.group(4)}页 | {header_match.group(5)}"
    )
    suffix = "\n" if report.endswith("\n") else ""
    return "\n".join(lines) + suffix


def telegram_previous_label_report(report: str) -> str:
    report = telegram_previous_market_label_report(report)
    lines = report.splitlines()
    if len(lines) < 2:
        return report
    header_match = re.fullmatch(
        r"加密市场 (\d+)H (全景|重点) \| 第(\d+)/(\d+)页 \| (.+)",
        lines[0],
    )
    stats_match = re.fullmatch(
        r"KOL扫描 正常(\d+) \| 不可用(\d+) \| 失败(\d+) \| 活跃(\d+)/(\d+) \| "
        r"((?:展示KOL|重点KOL)) (\d+) \| 总推文 (\d+) \| 本页 (\d+)",
        lines[1],
    )
    if not header_match or not stats_match:
        return report
    previous_mode = "全量" if header_match.group(2) == "全景" else "重点"
    lines[0] = (
        f"X KOL {header_match.group(1)}H {previous_mode} | "
        f"组:{header_match.group(3)}/{header_match.group(4)} | {header_match.group(5)}"
    )
    lines[1] = (
        f"扫描 {stats_match.group(1)}/{stats_match.group(5)}"
        f"（失败{stats_match.group(3)}） | "
        f"活跃 {stats_match.group(4)}/{stats_match.group(5)} | "
        f"{stats_match.group(6)} {stats_match.group(7)} | "
        f"推文 {stats_match.group(8)} | 本组 {stats_match.group(9)}"
    )
    suffix = "\n" if report.endswith("\n") else ""
    return "\n".join(lines) + suffix


def telegram_reports_legacy_fingerprints(reports: list[str]) -> set[str]:
    fingerprints = {
        telegram_reports_fingerprint([
            telegram_previous_market_label_report(report)
            for report in reports
        ]),
        telegram_reports_fingerprint([
            telegram_previous_label_report(report)
            for report in reports
        ])
    }
    for include_summary in (True, False):
        normalized = [telegram_report_timestamp_normalized(telegram_legacy_report(report, include_summary)) for report in reports]
        payload = "\n\0\n".join(normalized).encode("utf-8")
        fingerprints.add(hashlib.sha256(payload).hexdigest())
    return fingerprints


def stablecoin_summary_from_reports(reports: list[str]) -> str:
    for report in reports[:1]:
        summary = telegram_report_summary_lines(report)
        if summary:
            return "\n".join(summary)
    return ""


def apply_stablecoin_summary(reports: list[str], summary: str) -> list[str]:
    if not reports:
        return reports
    updated = list(reports)
    lines = updated[0].splitlines()
    metadata_end = next((index for index, line in enumerate(lines[1:], 1) if not line.strip()), len(lines))
    kept = [lines[0]]
    in_summary = False
    for line in lines[1:metadata_end]:
        if is_telegram_section_separator(line):
            continue
        if telegram_report_is_summary_heading(line):
            in_summary = True
            continue
        if in_summary:
            continue
        kept.append(line)
    kept.extend(lines[metadata_end:])
    lines = kept
    if summary:
        insert_at = 1
        while insert_at < len(lines) and lines[insert_at].startswith(("KOL扫描 ", "扫描 ", "状态 | ", "账号改名:", "不可用KOL:", "封号暂停:", "搜索回退:", "扫描异常:", "页面异常:")):
            insert_at += 1
        summary_lines = market_summary_with_separators(summary.splitlines())
        summary_block = list(summary_lines)
        if telegram_report_row_count(updated[0]) > 0:
            summary_block.extend([TELEGRAM_SECTION_SEPARATOR, "KOL 推文"])
        lines[insert_at:insert_at] = summary_block
    updated[0] = "\n".join(lines).rstrip() + "\n"
    return updated


def telegram_report_chunks(reports: list[str]) -> list[dict[str, Any]]:
    physical: list[dict[str, Any]] = []
    for group_index, report in enumerate(reports):
        chunks = split_message(report)
        rows = telegram_report_row_count(report)
        for chunk_index, chunk in enumerate(chunks):
            group_last = chunk_index + 1 == len(chunks)
            physical.append({
                "text": chunk,
                "group_index": group_index,
                "group_last": group_last,
                "rows": rows if group_last else 0,
            })
    return physical


def scheduled_send_key(args: argparse.Namespace) -> str:
    override = str(getattr(args, "send_once_key", "") or "").strip()
    if not override:
        override = os.environ.get("X_KOL_SEND_ONCE_KEY", "").strip()
    if override:
        return override
    event_name = os.environ.get("GITHUB_EVENT_NAME", "").strip()
    if event_name not in {"schedule", "workflow_dispatch"}:
        return ""
    if event_name == "workflow_dispatch":
        run_id = os.environ.get("GITHUB_RUN_ID", "").strip()
        if not run_id:
            return ""
        return ":".join(["manual", run_id, f"{args.hours}h", args.telegram_mode])
    return ":".join([
        cn_now().strftime("%Y%m%d"),
        f"{args.hours}h",
        args.telegram_mode,
    ])


def market_delivery_header(text: str, collected_at: str, sending_at: dt.datetime, *, legacy: bool = False) -> str:
    header, separator, body = text.partition("\n")
    header = re.sub(r" \| \d{2}-\d{2} \d{2}:\d{2}$", "", header)
    if not legacy and collected_at == sending_at.strftime("%m-%d %H:%M"):
        return f"{header} | {collected_at}{separator}{body}"
    time_label = "原任务" if legacy else "采集"
    return (
        f"{header} | {time_label} {collected_at or '时间未知'} | "
        f"发送 {sending_at.strftime('%m-%d %H:%M')}{separator}{body}"
    )


def pending_kol_path(key: str) -> Path:
    return SENT_STATE.with_name("kol-pending-" + hashlib.sha256(key.encode()).hexdigest() + ".json")


def clear_completed_kol_state(key: str) -> None:
    pending_kol_path(key).unlink(missing_ok=True)
    recovery = SENT_STATE.with_name("kol-scan.json")
    saved = load_json(recovery, {})
    if isinstance(saved, dict) and saved.get("batch") == key:
        recovery.unlink(missing_ok=True)


def kol_snapshot_id(key: str, pages: list[str]) -> str:
    # Bind the exact pages to the original batch and destination without storing chat IDs.
    payload = json.dumps([key, os.environ.get("TELEGRAM_CHAT_ID", ""), pages], ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def resume_kol_delivery(args: argparse.Namespace, record: dict[str, Any], confirmed: str) -> None:
    key = args.send_once_key
    done = record.get("completed_chunks")
    total = record.get("total_chunks")
    if (os.environ.get("KOL_ONLY_RESEND") != "true" or args.with_market
            or not re.fullmatch(r"[0-9]{1,4}", confirmed) or type(done) is not int
            or type(total) is not int or not 0 <= done < total
            or done != record.get("completed_groups") or total != record.get("total_groups")
            or int(confirmed) not in (done, done + 1)):
        raise RuntimeError(f"incomplete delivery; last acknowledged page {done}/{total}; verify Telegram before resuming")
    pages = load_json(pending_kol_path(key), [], strict=True)
    if (not isinstance(pages, list) or len(pages) != total
            or any(not isinstance(p, str) or len(split_message(p)) != 1 for p in pages)
            or kol_snapshot_id(key, pages) != record.get("snapshot_id")
            or telegram_reports_fingerprint(pages) != record.get("fingerprint")):
        raise RuntimeError("original KOL pages unavailable or changed; refusing to resend")
    telegram_send_reports_once(pages, args, confirmed_page=int(confirmed))


def telegram_send_reports_once(reports: list[str], args: argparse.Namespace, *, confirmed_page: int | None = None) -> dict[str, int]:
    key = scheduled_send_key(args)
    market_only = bool(getattr(args, "market_only", False)) and len(reports) == 1
    collected_at = ""
    if market_only:
        header = reports[0].split("\n", 1)[0]
        match = re.search(r" \| (\d{2}-\d{2} \d{2}:\d{2})$", header)
        collected_at = match[1] if match else ""
    if not key:
        if market_only:
            reports = [market_delivery_header(reports[0], collected_at, cn_now())]
        return telegram_send_reports(reports)
    state = load_json(SENT_STATE, {"version": 2, "sent": {}}, strict=True)
    sent = state.setdefault("sent", {})
    existing = sent.get(key)
    if existing and "completed_groups" not in existing:
        print(f"scheduled send skipped: already sent key={key}")
        return {"groups": 0, "rows": 0, "skipped": 1}
    if existing and confirmed_page is None:
        stored_summary = str(existing.get("stablecoin_summary") or "")
        reports = apply_stablecoin_summary(reports, stored_summary)
    fingerprint = telegram_reports_fingerprint(reports)
    legacy_fingerprints = telegram_reports_legacy_fingerprints(reports)
    physical = telegram_report_chunks(reports)
    total_chunks = len(physical)
    record = existing or {
        "created_at": cn_now().isoformat(timespec="seconds"),
        "fingerprint": fingerprint,
        "total_groups": len(reports),
        "total_chunks": total_chunks,
        "completed_groups": 0,
        "completed_chunks": 0,
        "rows": 0,
        "completed": False,
        "stablecoin_summary": stablecoin_summary_from_reports(reports),
    }
    if market_only and not existing and collected_at:
        record["market_collected_at"] = collected_at
    if record.get("completed"):
        print(f"scheduled send skipped: already sent key={key}")
        return {"groups": 0, "rows": 0, "skipped": 1}
    if record.get("fingerprint") != fingerprint:
        if record.get("fingerprint") in legacy_fingerprints:
            record["fingerprint"] = fingerprint
        else:
            raise RuntimeError("scheduled report changed after a partial send; refusing to resend")
    if int(record.get("total_groups") or 0) != len(reports):
        raise RuntimeError("scheduled report changed after a partial send; refusing to resend")
    completed_groups = int(record.get("completed_groups") or 0)
    if completed_groups < 0 or completed_groups > len(reports):
        raise RuntimeError("invalid Telegram send progress")
    if "completed_chunks" in record:
        completed_chunks = int(record.get("completed_chunks") or 0)
    else:
        completed_chunks = sum(len(split_message(report)) for report in reports[:completed_groups])
        record["completed_chunks"] = completed_chunks
    stored_total_chunks = record.get("total_chunks")
    if stored_total_chunks is None:
        stored_total_chunks = total_chunks
        record["total_chunks"] = total_chunks
    else:
        stored_total_chunks = int(stored_total_chunks)
        if stored_total_chunks != total_chunks:
            if completed_chunks:
                raise RuntimeError("scheduled report chunk layout changed after a partial send; refusing to resend")
            record["total_chunks"] = total_chunks
    if completed_chunks < 0 or completed_chunks > total_chunks:
        raise RuntimeError("invalid Telegram chunk progress")
    derived_completed_groups = sum(
        1 for item in physical[:completed_chunks] if item["group_last"]
    )
    if derived_completed_groups != completed_groups:
        raise RuntimeError("inconsistent Telegram group and chunk progress")
    public_pages = (getattr(args, "public_kol", False) and not getattr(args, "with_market", False)
                    and key.startswith("public-kol:") and len(reports) == total_chunks)
    if public_pages:
        if existing is None:
            if confirmed_page is not None:
                raise RuntimeError("missing KOL delivery record")
            save_json(pending_kol_path(key), reports)
            record["snapshot_id"] = kol_snapshot_id(key, reports)
        elif (confirmed_page not in (completed_chunks, completed_chunks + 1)
              or record.get("snapshot_id") != kol_snapshot_id(key, reports)):
            raise RuntimeError("incomplete KOL delivery; verify original pages and progress")
        elif confirmed_page == completed_chunks + 1:
            # The last request may have reached Telegram before the connection dropped.
            record["rows"] += int(physical[completed_chunks]["rows"])
            completed_chunks += 1
            record["completed_groups"] = record["completed_chunks"] = completed_chunks
            record["updated_at"] = cn_now().isoformat(timespec="seconds")
            if completed_chunks == total_chunks:
                record["completed"] = True
                record["sent_at"] = record["updated_at"]
    elif confirmed_page is not None:
        raise RuntimeError("page confirmation requires a standalone KOL delivery")
    sent[key] = record
    state["version"] = 3
    save_json(SENT_STATE, state)

    sent_groups = 0
    sent_rows = 0
    resumed_chunks = completed_chunks
    for index in range(completed_chunks, total_chunks):
        item = physical[index]
        text = str(item["text"])
        if market_only and index == 0:
            saved_time = str(record.get("market_collected_at") or "")
            legacy = not bool(saved_time)
            if legacy:
                original = parse_cache_timestamp(record.get("created_at"))
                if original is not None:
                    saved_time = original.astimezone(CN_TZ).strftime("%m-%d %H:%M")
            # Format only the first unsent chunk so existing chunk boundaries stay intact.
            text = market_delivery_header(text, saved_time, cn_now(), legacy=legacy)
        if index > completed_chunks and getattr(args, "public_kol", False):
            time.sleep(3.2)
        try:
            telegram_send_chunk(text)
        except Exception:
            if public_pages:
                print(f"[kol-delivery] acknowledged={index}/{total_chunks} interrupted_at={index+1}", file=sys.stderr, flush=True)
            raise
        record["completed_chunks"] = index + 1
        if item["group_last"]:
            rows = int(item["rows"])
            sent_groups += 1
            sent_rows += rows
            record["completed_groups"] = int(item["group_index"]) + 1
            record["rows"] = int(record.get("rows") or 0) + rows
        record["updated_at"] = cn_now().isoformat(timespec="seconds")
        record["completed"] = index + 1 == total_chunks
        if record["completed"]:
            record["sent_at"] = record["updated_at"]
        save_json(SENT_STATE, state)
        if public_pages:
            print(f"[kol-delivery] acknowledged={index+1}/{total_chunks}", file=sys.stderr, flush=True)
    if public_pages and record["completed"]:
        clear_completed_kol_state(key)
    return {
        "groups": sent_groups,
        "rows": sent_rows,
        "resumed_from": completed_groups,
        "resumed_chunks": resumed_chunks,
    }


def public_roster(kols: list[dict[str, str]], path: Path) -> list[dict[str, str]]:
    """Keep the enabled list authoritative. IDs identify accounts, never cached content."""
    mapping = load_json(path, {}, strict=True)
    if not isinstance(mapping, dict):
        raise ValueError("invalid public account map")
    ids = {}
    for handle, uid in mapping.items():
        key = handle.lower()
        if (not re.fullmatch(r"@[a-z0-9_]{1,32}", key)
                or not isinstance(uid, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", uid)
                or key in ids or uid in ids.values()):
            raise ValueError(f"invalid or duplicate public account mapping: {handle}")
        ids[key] = uid
    return [
        dict(kol, user_id=uid) if (uid := ids.get(kol["handle"].lower())) else kol
        for kol in kols
    ]


def fetch_public_json(url: str) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "x-kol-watch/1.0 (+https://github.com/lidecpu/x_kol_watch)",
    })
    with urllib.request.urlopen(request, timeout=12) as response:
        data = json.load(response)
    if not isinstance(data, dict):
        raise ValueError("invalid public response")
    code = data.get("code")
    if isinstance(code, int) and code >= 400:
        raise urllib.error.HTTPError(url, code, "FxEmbed", {}, None)
    return data


def fetch_public_profile(handle: str) -> dict[str, Any]:
    return fetch_public_json(f"https://api.fxtwitter.com/2/profile/{handle[1:]}")


def fetch_public_page(handle: str, cursor: str) -> dict[str, Any]:
    params = {"with_replies": "1"}
    if cursor:
        params["cursor"] = cursor
    return fetch_public_json(
        f"https://api.fxtwitter.com/2/profile/{handle[1:]}/statuses?" + urllib.parse.urlencode(params)
    )


def public_post(
    row: Any, handle: str, now: dt.datetime, *, include_replies: bool = False,
) -> dict[str, Any] | None:
    if not isinstance(row, dict) or row.get("type") != "status":
        return None
    author = row.get("author")
    if not isinstance(author, dict) or str(author.get("screen_name")).lower() != handle[1:].lower():
        return None
    if row.get("reposted_by") or (row.get("replying_to") and not include_replies):
        return None
    text = row.get("text")
    stamp = row.get("created_timestamp")
    if not isinstance(text, str) or not text.strip() or not isinstance(stamp, (int, float)):
        return None
    identifier = str(row.get("id", ""))
    if not re.fullmatch(r"[1-9][0-9]{14,19}", identifier):
        return None
    url = f"https://x.com/{handle[1:]}/status/{identifier}"
    created = x_snowflake_created_at(url, now)
    if not created or not 0 <= created.timestamp() - stamp < 1:
        return None
    return {
        "handle": handle, "text": text.strip(), "url": url, "external_urls": [url], "public_source": "FxEmbed",
        "lang": str(row.get("lang") or ""),
        "created_at": created.isoformat(), "created_at_ms": round(created.timestamp() * 1000),
    }


class PublicScanCooldowns:
    """One bounded backoff schedule shared by the initial scan and both rechecks."""

    def __init__(self) -> None:
        self.delays = [90, 180, 360]
        self.short_remaining = 4

    def next_pause(self, progressed: bool) -> int:
        if len(self.delays) <= 1 and progressed and self.short_remaining:
            self.short_remaining -= 1
            return 20
        return self.delays.pop(0) if self.delays else 0


def scan_public_kols(
    kols: list[dict[str, str]], now: dt.datetime, hours: int, limit: int,
    *, previous: list[dict[str, Any]] | None = None,
    checkpoint: Callable[[list[dict[str, Any]]], None] | None = None,
    retry: bool = False,
) -> list[dict[str, Any]]:
    saved = {r["handle"]: r for r in previous or []}
    results = [
        saved.get(k["handle"], dict(name=k["name"], handle=k["handle"], status="unvisited", tweets=[]))
        for k in kols
    ]
    for kol, result in zip(kols, results):
        if result["status"] != "unvisited" and result.get("user_id") != kol.get("user_id"):
            raise ValueError("public account ID changed; start a fresh scan")
        if kol.get("user_id"):
            result["user_id"] = kol["user_id"]
    cooldowns = PublicScanCooldowns() if retry else None
    stopped = public_scan_pass(results, now, hours, limit, checkpoint, cooldowns=cooldowns)
    if stopped or not retry:
        return results
    eligible = [r for r in results if r.get("error") in PUBLIC_RETRY_ERRORS]
    if eligible:
        print(f"[public-retry] pending={len(eligible)}", file=sys.stderr, flush=True)
        time.sleep(30)
        stopped = public_scan_pass(results, now, hours, limit, checkpoint, retrying=True, cooldowns=cooldowns)
        # A profile 404 prevented even attempting the second timeline request.
        profile_misses = {
            r["handle"] for r in eligible
            if r.get("error_stage") == "profile" and r.get("error") == "http_404"
        }
        transient = {
            r["handle"] for r in eligible
            if r.get("error") in PUBLIC_TRANSIENT_ERRORS and r.get("error_stage") == "timeline_by_id"
            and r.get("user_id") and r.get("pages_read", 0) < 12
        }
        if not stopped and (profile_misses or transient):
            delay = 60 if transient else 30
            print(f"[public-retry] profile_404={len(profile_misses)} transient={len(transient)} wait={delay}s",
                  file=sys.stderr, flush=True)
            time.sleep(delay)
            public_scan_pass(results, now, hours, limit, checkpoint, retrying=True,
                             only=profile_misses | transient, cooldowns=cooldowns)
        recovered = sum(r["status"] == "ok" for r in eligible)
        print(f"[public-retry] recovered={recovered}/{len(eligible)}", file=sys.stderr, flush=True)
    return results


PUBLIC_TRANSIENT_ERRORS = {
    "http_500", "http_502", "http_503", "http_504",
    "TimeoutError", "URLError", "ConnectionResetError", "IncompleteRead", "RemoteDisconnected",
}
PUBLIC_RETRY_ERRORS = PUBLIC_TRANSIENT_ERRORS | {
    "http_404", "page_limit", "cursor_loop", "no_progress", "no_verified_original", "recovery_budget",
}


def public_delivery_blocked(results: list[dict[str, Any]]) -> bool:
    if any(r["status"] == "unvisited" or r.get("halted") for r in results):
        return True
    errors = [r["error"] for r in results if r["status"] == "error"]
    return len(errors) * 10 > len(results) or any(reason not in PUBLIC_RETRY_ERRORS for reason in errors)


def recover_public_delivery(
    results: list[dict[str, Any]], now: dt.datetime, hours: int, limit: int,
    checkpoint: Callable[[list[dict[str, Any]]], None], budget: RecoveryBudget,
) -> None:
    """Resume a blocked daily scan, never the translation or Telegram steps."""
    # Allow two more passes only while the provider is demonstrably recovering.
    recovered = 0
    for attempt, delay in enumerate((180, 420, 120, 180), 1):
        if not public_delivery_blocked(results):
            return
        if attempt > 2 and not recovered:
            return
        errors = {r["error"] for r in results if r["status"] == "error"}
        if errors - PUBLIC_RETRY_ERRORS or not errors & PUBLIC_TRANSIENT_ERRORS:
            return
        # Continue beyond the interruption first, so the same failing accounts
        # cannot starve the tail of the roster. Keep checkpoints in roster order.
        halted = next((i for i, r in enumerate(results) if r.get("halted")), None)
        start = 0 if halted is None else halted + 1
        targets = [
            r for r in results[start:] + results[:start]
            if r["status"] == "unvisited" or (
                r.get("error") in PUBLIC_TRANSIENT_ERRORS and r.get("pages_read", 0) < 12
            )
        ]
        if not targets or budget.remaining_seconds < delay + 15:
            return
        print(f"[public-recovery] pending={len(targets)} wait={delay}s", file=sys.stderr, flush=True)
        checkpoint(results)
        time.sleep(delay)
        if budget.remaining_seconds < 15:
            return
        if halted is not None:
            results[halted].pop("halted")
        public_scan_pass(targets, now, hours, limit, lambda _: checkpoint(results),
                         retrying=True, recovery_budget=budget)
        recovered = sum(r["status"] == "ok" for r in targets)
        print(f"[public-recovery] round={attempt} recovered={recovered}/{len(targets)}",
              file=sys.stderr, flush=True)


def public_scan_pass(
    results: list[dict[str, Any]], now: dt.datetime, hours: int, limit: int,
    checkpoint: Callable[[list[dict[str, Any]]], None] | None, *, retrying: bool = False,
    only: set[str] | None = None, cooldowns: PublicScanCooldowns | None = None,
    recovery_budget: RecoveryBudget | None = None,
) -> bool:
    """Return True if access restrictions or a service outage halted the pass."""
    cutoff = (now.timestamp() - hours * 3600) * 1000
    failures = 0
    transient_streak = 0
    progressed = False
    targets = [
        (index, r) for index, r in enumerate(results, 1)
        if r["status"] != "ok" and (only is None or r["handle"] in only)
        and (not retrying or r["status"] != "error" or r.get("error") in PUBLIC_RETRY_ERRORS)
    ]
    if not retrying and cooldowns is not None:
        # Resume a previous job's interruption without changing roster indices
        # or the checkpoint order. Only the current pass can set a new halt.
        for pos, (_, saved) in enumerate(targets, 1):
            if saved.get("halted") and saved.get("error") in PUBLIC_TRANSIENT_ERRORS:
                saved.pop("halted")
                targets = targets[pos:] + targets[:pos]
                break
    for index, result in targets:
        if recovery_budget is not None and recovery_budget.remaining_seconds < 15:
            return True
        handle = result["handle"]
        cursor = result.pop("next_page", "")
        cursors = {cursor} if cursor else set()
        posts = {tweet_id(p): p for p in result["tweets"]}
        seen = set()
        stalled = 0
        verified = bool(cursor and posts)
        invalid = False
        stop = False
        error = ""
        user_id = result.get("user_id")
        stage = "timeline_by_id" if user_id else "timeline"
        page_number = 0
        try:
            if not user_id and retrying and result.get("error") in ("http_404", "http_500"):
                stage = "profile"
                time.sleep(1)
                profile = fetch_public_profile(handle)
                user = profile.get("user")
                if (profile.get("code") != 200 or not isinstance(user, dict)
                        or str(user.get("screen_name")).lower() != handle[1:].lower()
                        or not re.fullmatch(r"[1-9]\d{0,19}", str(user.get("id")))):
                    error = "profile_mismatch"
                elif user.get("protected") is not False:
                    error = "protected" if user.get("protected") else "visibility_unknown"
                elif user.get("statuses") == 0:
                    error = "no_public_posts"
                else:
                    user_id = str(user["id"])
                    stage = "timeline_by_id"
            # A failed first request should not consume an entire pass of page capacity.
            result["pages_read"] = result.get("pages_read", 0) if retrying else 0
            page_budget = 12 - result["pages_read"] if retrying else 5
            for page_number in range(page_budget):
                if error:
                    break
                if recovery_budget is not None and recovery_budget.remaining_seconds < 15:
                    error = "recovery_budget"
                    break
                if index > 1 or page_number or user_id:
                    time.sleep(1)
                data = fetch_public_page(f"@id:{user_id}" if user_id else handle, cursor)
                code = data.get("code") if isinstance(data, dict) else None
                if isinstance(code, int) and code >= 400:
                    raise urllib.error.HTTPError("", code, "FxEmbed", {}, None)
                if code != 200 or not isinstance(data.get("results"), list):
                    raise ValueError("invalid timeline")
                result["pages_read"] += 1
                failures = transient_streak = 0
                page_times = []
                seen_before = len(seen)
                for row in data["results"]:
                    if not isinstance(row, dict) or row.get("type") != "status":
                        invalid = True
                        continue
                    if row.get("reposted_by"):
                        continue
                    author = row.get("author")
                    if not isinstance(author, dict) or not author.get("screen_name"):
                        invalid = True
                        continue
                    same_handle = str(author["screen_name"]).lower() == handle[1:].lower()
                    if user_id and same_handle != (str(author.get("id")) == user_id):
                        error = "identity_mismatch"
                        break
                    if not same_handle:
                        continue
                    if author.get("protected") is True:
                        error = "protected"
                        break
                    stamp = row.get("created_timestamp")
                    if isinstance(stamp, (float, int)) and stamp > now.timestamp():
                        # A resumed scan may see posts published after its fixed end time.
                        if stamp <= cn_now().timestamp():
                            continue
                        invalid = True
                        continue
                    # Replies help locate the window boundary, never include them as originals.
                    post = public_post(row, handle, now, include_replies=True)
                    if post:
                        key = tweet_id(post)
                        # Reposted conversation context can repeat across pages.
                        page_times.append(post["created_at_ms"] if key not in seen else None)
                        seen.add(key)
                        if row.get("replying_to"):
                            continue
                        verified = True
                        if key not in posts or posts[key]["text"] != post["text"]:
                            posts[key] = post
                    elif row.get("text") and not row.get("replying_to"):
                        invalid = True
                if error:
                    posts.clear()
                    break
                paging = data.get("cursor")
                if not isinstance(paging, dict) or "bottom" not in paging:
                    error = "invalid_cursor"
                    break
                cursor = paging["bottom"]
                if cursor is not None and not isinstance(cursor, str):
                    error = "invalid_cursor"
                    break
                count = sum(p["created_at_ms"] >= cutoff for p in posts.values())
                if limit and (count > limit or count == limit and cursor):
                    error = "post_limit"
                    break
                # Replies may be grouped out of order. Require three distinct, newly
                # verified items at the tail, not strictly descending timestamps.
                past_window = len(page_times) >= 3 and all(
                    t is not None and t < cutoff for t in page_times[-3:]
                )
                if not cursor or past_window:
                    # Confirm an apparently empty window after a 404 within the same page budget.
                    if (stage == "timeline_by_id" and result.get("error") == "http_404"
                            and verified and not invalid and not count):
                        stage = "confirm_empty"
                        cursor = ""
                        cursors.clear()
                        seen.clear()
                        stalled = 0
                        verified = False
                        time.sleep(2)
                        continue
                    break
                if cursor in cursors:
                    error = "cursor_loop"
                    break
                cursors.add(cursor)
                stalled = stalled + 1 if page_times and len(seen) == seen_before else 0
                if stalled >= 2:
                    error = "no_progress"
                    break
            else:
                error = "page_limit"
        except urllib.error.HTTPError as exc:
            error = f"http_{exc.code}"
            stop = exc.code in (401, 403, 429)
            failures = failures + 1 if exc.code >= 500 else 0
            exc.close()
        except (OSError, ValueError, http.client.HTTPException) as exc:
            error = type(exc).__name__
            failures += 1
        recent = sorted(
            (p for p in posts.values() if p["created_at_ms"] >= cutoff),
            key=lambda p: p["created_at_ms"], reverse=True,
        )
        result["tweets"] = recent[:limit] if limit else recent
        if cursor and error in PUBLIC_RETRY_ERRORS and error not in ("cursor_loop", "no_progress") and not invalid:
            result["next_page"] = cursor
        result.pop("error", None)
        result.pop("error_stage", None)
        if error or invalid or not verified:
            result.update(status="error", error_stage=stage,
                          error=error or ("invalid_post" if invalid else "no_verified_original"))
        else:
            result["status"] = "ok"
            progressed = True
        result.pop("halted", None)
        transient_streak = transient_streak + 1 if error in PUBLIC_TRANSIENT_ERRORS else 0
        # A pass-ending streak is handled by the next scheduled recheck. Don't
        # spend a shared cooldown when no request can follow it in this pass.
        at_end = index == targets[-1][0]
        can_cool = cooldowns is not None and transient_streak >= 3
        pause = cooldowns.next_pause(progressed) if can_cool and not at_end else 0
        recheck_tail = at_end and can_cool and only is None
        if stop or (failures >= 3 and not pause and not recheck_tail):
            result["halted"] = True
        if checkpoint:
            checkpoint(results)
        label = "public-final-recheck" if only is not None else "public-recheck" if retrying else "public-kol"
        if recovery_budget is not None:
            label = "public-recovery"
        print(f"[{label} {index}/{len(results)}] {handle} "
              f"{result.get('error', 'ok')} posts={len(result['tweets'])} stage={stage} page={page_number + 1}",
              file=sys.stderr, flush=True)
        if result.get("halted"):
            return True
        if pause:
            print(f"[public-cooldown] after={index} reason={error} wait={pause}s", file=sys.stderr, flush=True)
            time.sleep(pause)
            failures = transient_streak = 0
            progressed = False
    return False


def circled_kol_number(number: int) -> str:
    # Unicode has single circled numbers up to 50, in three separate ranges.
    for start, end, first in ((1, 20, "①"), (21, 35, "㉑"), (36, 50, "㊱")):
        if start <= number <= end:
            return chr(ord(first) + number - start)
    return "".join("⓪①②③④⑤⑥⑦⑧⑨"[int(digit)] for digit in str(number))


def telegram_units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def public_report_pages(blocks: list[dict[str, Any]], hours: int, group_size: int, *, offset: int = 0) -> list[str]:
    # Keep authors together within a page. Only a post larger than a page needs splitting.
    budget = TELEGRAM_MESSAGE_LIMIT - 80
    pages = []
    body = ""
    count = 0
    for author_number, block in enumerate(blocks, 1):
        title = block["title"]
        if title:
            title = f"{circled_kol_number(author_number)} {title}"
        for index, section in enumerate(block["sections"]):
            heading = f"{title}\n" if title and not index else ""
            if body and (telegram_units(body) + 2 + telegram_units(heading) + telegram_units(section) > budget
                         or 0 < group_size <= count):
                pages.append((body, count))
                body, count = "", 0
                if title and index:
                    heading = f"{title}（续）\n"
            count += 1
            while telegram_units(heading) + telegram_units(section) > budget:
                room = budget - telegram_units(heading)
                if room <= 0:
                    raise ValueError("KOL heading exceeds message limit")
                # Count code points that fit, excluding a trailing half-surrogate.
                prefix = section[:room].encode("utf-16-le")[:room * 2].decode("utf-16-le", errors="ignore")
                if not prefix:
                    raise ValueError("KOL heading leaves no room for content")
                split_at = prefix.rfind("\n")
                if split_at < max(1, len(prefix) // 2):
                    split_at = len(prefix)
                pages.append((heading + section[:split_at], count))
                count = 0
                section = section[split_at:].lstrip("\n")
                heading = f"{title}（续）\n" if title else "（续）\n"
            body += ("\n\n" if body else "") + heading + section
    if body:
        pages.append((body, count))
    return [
        f"KOL推文 {hours}H | 第{i + offset}/{len(pages) + offset}页 | 本页 {n}\n\n{text}"
        for i, (text, n) in enumerate(pages, 1)
    ]


def public_preview_rows(results: list[dict[str, Any]], args: argparse.Namespace) -> list[dict[str, Any]]:
    # Rank and filter on the original so a translation limit cannot change selection.
    originals = []
    for item in results:
        copies = [dict(t, translation_zh="", _source=t) for t in item["tweets"]]
        originals.append(dict(item, tweets=copies))
    rows = telegram_rows(originals, 0, args.include_low_signal)
    focus = args.telegram_mode == "focus"
    if focus:
        rows = [row for row in rows if is_focus_row(row)]
        rows.sort(key=lambda r: (-row_signal_score(r), -r["tweet"]["created_at_ms"]))
    seen_ids = set()
    seen_text = {}
    counts: dict[str, int] = {}
    selected = []
    for row in rows:
        tweet = row["tweet"]
        handle = row["handle"]
        tid = tweet_id(tweet)
        key = " ".join(strip_promo_tail(URL_RE.sub("", normalize_translation_source(tweet["text"]))).split())
        if tid in seen_ids:
            continue
        if len(key) >= 40 and key in seen_text:
            primary = seen_text[key]
            if primary["handle"] != handle and handle not in primary.get("also_reported", []):
                primary.setdefault("also_reported", []).append(handle)
            continue
        cap = args.telegram_per_kol
        if focus:
            cap = min(cap or 3, args.telegram_focus_per_kol or 3, 3)
        if cap > 0 and counts.get(handle, 0) >= cap:
            continue
        seen_ids.add(tid)
        counts[handle] = counts.get(handle, 0) + 1
        selected.append(dict(row, tweet=tweet["_source"]))
        seen_text[key] = selected[-1]
        if focus and 0 < args.telegram_focus_limit <= len(selected):
            break
    return sorted(selected, key=telegram_row_sort_key)


def public_kol_preview(kols: list[dict[str, str]], args: argparse.Namespace) -> int:
    now = cn_now()
    deliver = args.send and not args.no_send
    if deliver:
        sent = load_json(SENT_STATE, {}, strict=True).get("sent", {})
        confirmed = os.environ.get("KOL_CONFIRMED_PAGE", "").strip()
        if args.send_once_key in sent:
            if not sent[args.send_once_key].get("completed"):
                resume_kol_delivery(args, sent[args.send_once_key], confirmed)
                return 0
            clear_completed_kol_state(args.send_once_key)
            print("public KOL delivery already completed")
            return 0
        if confirmed or pending_kol_path(args.send_once_key).exists():
            raise RuntimeError("missing original delivery progress; refusing to start a new scan")
    run_id = args.resume_public or f"public-kol-{now:%Y%m%d-%H%M%S-%f}"
    state_path = STATE_DIR / f"{run_id}.json"
    # The runner restores the delivery directory, but not the local preview directory.
    recovery = SENT_STATE.with_name("kol-scan.json") if deliver and args.public_retry and not args.with_market else None
    resend_only = recovery is not None and os.environ.get("KOL_ONLY_RESEND") == "true"
    state = load_json(state_path, {}, strict=True) if args.resume_public else None
    if recovery and recovery.exists():
        saved = load_json(recovery, {}, strict=resend_only)
        if (isinstance(saved, dict) and saved.get("batch") == args.send_once_key
                and saved.get("hours") == args.hours and saved.get("limit") == args.limit
                and isinstance(saved.get("results"), list) and len(saved["results"]) == len(kols)
                and all(isinstance(r, dict) and r.get("handle") == k["handle"] and r.get("user_id") == k.get("user_id")
                        for r, k in zip(saved["results"], kols))):
            start = parse_cache_timestamp(saved.get("as_of"))
            if start and dt.timedelta(0) <= now - start <= dt.timedelta(hours=6):
                state = saved
        if state is None:
            if resend_only:
                raise RuntimeError("expired or mismatched KOL checkpoint; refusing to start a new scan")
            recovery.unlink(missing_ok=True)
    elif resend_only:
        # The only legitimate first scan in KOL-only mode follows a market-only
        # delivery. Keep the market key mapping in sync with x-kol-daily.yml.
        batch = args.send_once_key.removeprefix("public-kol:")
        market_key = batch if re.fullmatch(r"[0-9]{8}:24h:full", batch) else "public-market:" + batch
        market = sent.get(market_key, {})
        sent_at = parse_cache_timestamp(market.get("sent_at"))
        if (market.get("completed") is not True or not sent_at
                or not dt.timedelta(0) <= now - sent_at <= dt.timedelta(hours=6)):
            raise RuntimeError("missing original batch progress or recent market receipt; refusing to start a new scan")
    previous = []
    if args.resume_public or state is not None:
        if not isinstance(state, dict) or state.get("version") != 1:
            raise ValueError("missing or invalid public checkpoint")
        start = parse_cache_timestamp(state.get("as_of"))
        previous = state.get("results")
        if (not start or start > now or not isinstance(previous, list)
                or any(not isinstance(r, dict) or not isinstance(r.get("tweets"), list)
                       or r.get("status") not in ("ok", "error", "unvisited") for r in previous)
                or [r.get("handle") for r in previous] != [k["handle"] for k in kols]
                or state.get("hours") != args.hours or state.get("limit") != args.limit):
            raise ValueError("checkpoint mismatch: use the same roster, --hours and --limit")
        now = start
        if recovery:
            print(f"[public-resume] completed={sum(r['status'] == 'ok' for r in previous)}/{len(kols)}",
                  file=sys.stderr, flush=True)

    def checkpoint(results: list[dict[str, Any]], path: Path = state_path, *,
                   translating: bool = False, retry_at: dt.datetime | None = None) -> None:
        save_json(path, {
            "version": 1, "as_of": now.isoformat(), "hours": args.hours,
            "limit": args.limit, "results": results,
            **({"batch": args.send_once_key} if path == recovery else {}),
            **({"stage": "translation"} if translating else {}),
            **({"retry_at": retry_at.isoformat()} if retry_at else {}),
        })

    print(f"[public-kol] run={run_id} as_of={now.isoformat()}", file=sys.stderr, flush=True)
    offline_fallback = bool(recovery and os.environ.get("KOL_OFFLINE_FALLBACK") == "1")
    retry_at = None
    if recovery and state and state.get("stage") == "translation" and not public_delivery_blocked(previous):
        retry_at = parse_cache_timestamp(state.get("retry_at"))
        if retry_at and retry_at > cn_now() and not offline_fallback:
            print(f"[translation-limit] paused until={retry_at.isoformat()}", file=sys.stderr, flush=True)
            return 2
        print("[translation-resume] using original scan", file=sys.stderr, flush=True)
        results = previous
    else:
        scan_budget = RecoveryBudget(30 * 60)
        results = scan_public_kols(kols, now, args.hours, args.limit, previous=previous,
                                   checkpoint=checkpoint, retry=args.public_retry)
        if recovery:
            recover_public_delivery(results, now, args.hours, args.limit,
                                    lambda rows: checkpoint(rows, recovery), scan_budget)
            checkpoint(results)
    errors = {r["handle"]: r["error"] for r in results if r["status"] == "error"}
    stages = {r["handle"]: r["error_stage"] for r in results if r.get("error_stage")}
    pending = [r["handle"] for r in results if r["status"] == "unvisited"]
    inactive = [r["handle"] for r in results if r["status"] == "ok" and not r["tweets"]]
    collected = sum(len(row["tweets"]) for row in results)
    rows = public_preview_rows(results, args)
    tweets = [row["tweet"] for row in rows]
    stats = {}
    blocked = public_delivery_blocked(results) if deliver else bool(errors or pending)
    if recovery and (blocked or not tweets):
        if blocked and errors and all(reason in PUBLIC_RETRY_ERRORS for reason in errors.values()):
            checkpoint(results, recovery)
        else:
            recovery.unlink(missing_ok=True)
    if tweets and not args.no_translate and not (deliver and blocked):
        budget = PUBLIC_DELIVERY_TRANSLATION_BUDGET_SECONDS if deliver else TRANSLATION_TOTAL_BUDGET_SECONDS
        progress = None
        if recovery:
            def progress(retry_at: dt.datetime | None) -> None:
                checkpoint(results, recovery, translating=True, retry_at=retry_at)

            progress(retry_at)
        stats = translate_rows(tweets, args.translate_limit, set(), persist=False,
                               budget_seconds=budget, checkpoint=progress,
                               offline_fallback=offline_fallback, retry_at=retry_at)
        checkpoint(results)
    omitted = 0
    if deliver and stats.get("failed") and not stats["deferred"]:
        # Only omit known failures, never unfinished work or a widespread outage.
        failed = stats["failed"]
        if failed * 10 <= len(rows) and (not args.with_market or failed <= 3):
            verified = [r for r in rows if not r["tweet"].get("translation_error")]
            if len(rows) - len(verified) == failed:
                rows = verified
                omitted = failed
    checked = len(results) - len(pending)
    active = sum(bool(r["tweets"]) for r in results)
    header = [
        f"KOL 公开时间线 {args.hours}H | {'部分结果' if errors or pending or omitted else '预览'} | {now:%m-%d %H:%M}",
        f"已查 {checked}/{len(results)} | 有近期原创 {active} 人 | 收录 {collected} 条",
    ]
    if stats:
        header.append(f"本次翻译 {stats['translated']} | 待翻译 {stats['deferred']} | 失败 {stats['failed']}")
    if inactive:
        header.append("已读页面未见近期原创：" + "、".join(inactive))
    if errors:
        header.append("未确认或不完整：" + "、".join(
            f"{h} ({'资料' if stages.get(h) == 'profile' else '时间线'} {e})" for h, e in errors.items()
        ))
    if pending:
        header.append("未检查：" + "、".join(pending))
    blocks = telegram_kol_blocks(rows, args.telegram_chars, args.telegram_style)
    displayed = sum(b["count"] for b in blocks)
    displayed_authors = len({row["handle"].lower() for row in rows if tweet_body(row["tweet"], args.telegram_chars)})
    mode = "精华" if args.telegram_mode == "focus" else "完整"
    header.insert(2, f"{mode}版展示 {displayed} 条 | {displayed_authors} 位 KOL | 来源 FxEmbed")
    pages = split_message("\n".join(header))
    content = public_report_pages(blocks, args.hours, args.telegram_group_size)
    pages.extend(content)
    if not blocks:
        pages.append("本次没有通过筛选的推文。")
    report = "\n\n".join(pages) + "\n"
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"{run_id}-{args.telegram_mode}.md"
    path.write_text(report, encoding="utf-8")
    print(json.dumps({"planned": len(results), "checked": checked, "active": active,
                      "no_recent_visible": len(inactive), "errors": errors, "error_stages": stages,
                      "unvisited": pending,
                      "run_id": run_id, "tweets": collected, "displayed": displayed,
                      "translation": stats, "report": str(path)}, ensure_ascii=False))
    if args.telegram_preview:
        print(report)
    if blocked:
        return 2
    if deliver:
        if (stats.get("failed", 0) != omitted or stats.get("deferred")
                or any(translation_needed(r["tweet"]) for r in rows)):
            print("public KOL delivery stopped: translation incomplete", file=sys.stderr)
            return 2
        if not content:
            print("public KOL delivery stopped: no selected posts", file=sys.stderr)
            return 2
        status = f"{now:%m-%d %H:%M} | 已查 {checked} 人 | 展示 {displayed_authors} 人 | 共 {displayed} 条"
        if omitted:
            notice = f"翻译未通过，已跳过 {omitted} 条"
            status += "\n" + notice
            print(f"::warning title=KOL部分结果::{notice}", file=sys.stderr)
        if errors:
            status += "\n部分结果，未完整取得：" + "、".join(errors)
            print(f"::warning title=KOL部分结果::{'、'.join(errors)}", file=sys.stderr)
        if args.with_market:
            summary = fetch_stablecoin_summary()
            if not summary:
                raise RuntimeError("market overview is unavailable; combined delivery stopped")
            content = public_report_pages(blocks, args.hours, args.telegram_group_size, offset=1)
            market = build_market_report(args.hours, summary, total_pages=len(content) + 1)
            content.insert(0, market.rstrip() + "\n\nKOL " + status)
        else:
            title, body = content[0].split("\n\n", 1)
            first = f"{title}\n{status}\n\n{body}"
            if len(split_message(first)) == 1 and telegram_units(first) <= 4096:
                content[0] = first
            else:
                content = public_report_pages(blocks, args.hours, args.telegram_group_size, offset=1)
                content.insert(0, f"KOL推文 {args.hours}H | 第1/{len(content)+1}页 | 本页 0\n{status}")
        if any(len(split_message(p)) != 1 or telegram_units(p) > 4096 for p in content):
            raise ValueError("report exceeds Telegram page budget; no pages sent")
        delivery = telegram_send_reports_once(content, args)
        print(f"sent groups={delivery['groups']} rows={delivery['rows']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, default=24)
    ap.add_argument("--limit", type=int, help="max tweets per KOL; public: 0 (window), browser: 8")
    ap.add_argument("--max-kols", type=int, default=0, help="test only: scan first N KOLs")
    ap.add_argument("--handles", default="", help="comma-separated handles for testing, e.g. @OpenAI,@saylor")
    ap.add_argument("--scrolls", type=int, default=6)
    ap.add_argument("--page-wait-ms", type=int, default=2500)
    ap.add_argument("--scroll-wait-ms", type=int, default=900)
    ap.add_argument("--search-fallback", action=argparse.BooleanOptionalAction, default=True, help="try X search only when profile page has no recent tweets")
    ap.add_argument("--headed", action="store_true", help="show browser")
    ap.add_argument(
        "--cdp-url",
        type=local_cdp_url,
        help="use verified Google szwechat8 at an explicit local CDP URL; Telegram requires --send",
    )
    ap.add_argument(
        "--cloudflare-probe", action="store_true",
        help="read-only Cloudflare content probe for 1-2 explicit KOLs; never cache or send",
    )
    ap.add_argument(
        "--cloudflare-cdp-probe", action="store_true",
        help="read-only Cloudflare CDP scan for 1-2 KOLs; bounded to 90 seconds",
    )
    ap.add_argument(
        "--cookie-cdp-url", type=local_cdp_url,
        help="explicit consent to send verified szwechat8 X cookies to Cloudflare in memory",
    )
    ap.add_argument("--send", action="store_true", help="send report to Telegram")
    ap.add_argument("--no-send", action="store_true", help="do not send Telegram after a live scan")
    ap.add_argument("--market-only", action="store_true", help="build only the market overview; never scan KOLs")
    ap.add_argument("--public-kol", action="store_true", help="public timelines; delivery requires --send and --send-once-key")
    ap.add_argument("--with-market", action="store_true", help="send a single numbered market and public KOL batch")
    ap.add_argument("--public-retry", action="store_true", help="bounded backoff and targeted public timeline rechecks")
    ap.add_argument("--resume-public", help="public preview run ID; retry only incomplete or unvisited accounts")
    ap.add_argument("--send-once-key", default="", help="explicit idempotency key for Telegram sending")
    ap.add_argument("--no-translate", action="store_true")
    ap.add_argument("--translate-cache", action="store_true", help="translate missing English tweets in cache only")
    ap.add_argument(
        "--translate-limit",
        type=int,
        default=20,
        help="target translations per run; current scan is always completed even above it; 0 means no limit",
    )
    ap.add_argument("--cache-recent", type=int, default=0, help="print recent tweets from local cache, no web scan")
    ap.add_argument("--telegram-chars", type=int, help="max chars per tweet in Telegram; 0 keeps full text")
    ap.add_argument("--telegram-per-kol", type=int, help="max displayed tweets per KOL; public default 8, 0 means no limit")
    ap.add_argument("--telegram-group-size", type=int, help="max tweets per message group; 0 uses length only")
    ap.add_argument("--telegram-style", choices=["digest", "list"])
    ap.add_argument("--telegram-mode", choices=["full", "focus"], default="full", help="full or optional focus digest")
    ap.add_argument("--telegram-focus-limit", type=int, default=0, help="max tweets/thread summaries in focus mode; 0 means no limit")
    ap.add_argument("--telegram-focus-per-kol", type=int, help="max focus rows per KOL; public focus defaults to one")
    ap.add_argument("--include-low-signal", action="store_true", help="include short replies, CTA text, and low-signal tweets in Telegram output")
    ap.add_argument("--telegram-preview", action="store_true", help="print Telegram compact format")
    ap.add_argument("--dry-run", action="store_true", help="parse config only")
    args = ap.parse_args()
    if args.with_market and not (args.public_kol and args.send and not args.no_send and not args.dry_run):
        ap.error("--with-market requires --public-kol --send")
    if args.telegram_style is None:
        args.telegram_style = "digest" if args.public_kol else "list"
    if args.telegram_per_kol is None:
        args.telegram_per_kol = 8 if args.public_kol else 0
    if args.telegram_focus_per_kol is None:
        args.telegram_focus_per_kol = 1 if args.public_kol else DEFAULT_FOCUS_PER_KOL
    if args.telegram_chars is None:
        args.telegram_chars = 120 if args.public_kol and args.telegram_mode == "focus" else 0
    if args.telegram_group_size is None:
        args.telegram_group_size = 0 if args.public_kol else 20
    if args.public_retry and not args.public_kol:
        ap.error("--public-retry requires --public-kol")
    if args.limit is None:
        args.limit = 0 if args.public_kol else 8
    if args.resume_public is not None and (
        not args.public_kol or not re.fullmatch(r"public-kol-\d{8}-\d{6}-\d{6}", args.resume_public)
    ):
        ap.error("--resume-public requires --public-kol and its printed run ID")
    if args.public_kol:
        if args.send and not args.no_send:
            if (not args.send_once_key.strip() or args.no_translate or args.telegram_preview or args.resume_public
                    or args.handles or args.max_kols or args.telegram_mode != "full"
                    or not 1 <= args.telegram_per_kol <= 8 or args.telegram_chars):
                ap.error("public delivery requires a unique key, fresh full roster and translated full posts (1-8 per KOL)")
            args.send_once_key = "public-kol:" + args.send_once_key.strip()
            args.translate_limit = 0
        if (args.market_only or args.cache_recent or args.translate_cache or args.cdp_url
                or args.cloudflare_probe or args.cloudflare_cdp_probe or args.cookie_cdp_url or args.headed):
            ap.error("--public-kol cannot use market, cache or browser modes")
        if not 1 <= args.hours <= 168 or not 0 <= args.limit <= 100 or min(
            args.max_kols, args.translate_limit, args.telegram_group_size, args.telegram_per_kol,
            args.telegram_focus_per_kol, args.telegram_focus_limit, args.telegram_chars,
        ) < 0:
            ap.error("--public-kol requires --hours 1-168, --limit 0-100 and nonnegative limits")
    if args.cookie_cdp_url and not args.cloudflare_cdp_probe:
        ap.error("--cookie-cdp-url requires --cloudflare-cdp-probe")
    if args.cloudflare_probe and args.cloudflare_cdp_probe:
        ap.error("choose only one Cloudflare probe mode")
    if args.cloudflare_probe or args.cloudflare_cdp_probe:
        if args.cdp_url or args.send or args.market_only or args.cache_recent or args.translate_cache:
            ap.error("Cloudflare probes cannot be combined with other scan, cache, or send modes")
        if not args.handles.strip() and not 1 <= args.max_kols <= 2:
            ap.error("Cloudflare probes require --handles or --max-kols 1-2")
        if args.hours <= 0:
            ap.error("Cloudflare probes require positive --hours")
    if args.cloudflare_cdp_probe and (
        not 1 <= args.limit <= 8 or not 0 <= args.scrolls <= 6
        or not 0 <= args.page_wait_ms <= 6000 or not 0 <= args.scroll_wait_ms <= 2000
    ):
        ap.error("Cloudflare CDP probe requires limit 1-8, scrolls 0-6, and bounded waits")
    live_scan_send = not args.no_send and args.cdp_url is None

    if not args.public_kol:
        load_dotenv(ROOT / ".env")
    if args.market_only:
        stablecoin_summary = fetch_stablecoin_summary(persist=args.send and not args.no_send)
        if not stablecoin_summary:
            raise RuntimeError("market overview is unavailable")
        report = build_market_report(args.hours, stablecoin_summary)
        if args.telegram_preview or not args.send or args.no_send:
            print(report)
        if args.send and not args.no_send:
            stats = telegram_send_reports_once([report], args)
            print(f"sent groups={stats['groups']} rows={stats['rows']}")
        return 0
    if args.cache_recent > 0:
        results = cached_results(args.cache_recent, args.hours, args.handles)
        stablecoin_summary = (
            fetch_stablecoin_summary(persist=args.send and not args.no_send)
            if args.telegram_preview or (args.send and not args.no_send) else ""
        )
        if args.telegram_preview:
            report = build_telegram_report(
                results,
                args.hours,
                args.telegram_chars,
                args.telegram_per_kol,
                args.telegram_style,
                args.telegram_group_size,
                args.telegram_mode,
                args.telegram_focus_limit,
                args.telegram_focus_per_kol,
                args.include_low_signal,
                stablecoin_summary,
            )
            print(report)
        elif args.send:
            report = ""
        else:
            report = build_report(results, args.hours)
            print(report)
        if args.send and not args.no_send:
            reports = build_telegram_reports(
                results,
                args.hours,
                args.telegram_chars,
                args.telegram_per_kol,
                args.telegram_style,
                args.telegram_group_size,
                args.telegram_mode,
                args.telegram_focus_limit,
                args.telegram_focus_per_kol,
                args.include_low_signal,
                stablecoin_summary,
            )
            stats = telegram_send_reports_once(reports, args)
            print(f"sent groups={stats['groups']} rows={stats['rows']}")
        return 0
    if args.translate_cache:
        stats = translate_tweet_store(args.translate_limit)
        print(json.dumps({"cache": str(TWEET_STORE), **stats}, ensure_ascii=False))
        return 0

    kols = parse_kols(KOLS_FILE)
    if not args.public_kol:
        kols = apply_handle_aliases(kols)
    if args.dry_run and not args.public_kol:
        print(json.dumps({"ok": True, "kols": len(kols), "sample": kols[:5]}, ensure_ascii=False, indent=2))
        return 0
    if not kols:
        raise RuntimeError(f"no KOLs found: {KOLS_FILE}")
    if args.handles.strip():
        wanted = {"@" + x.strip().lstrip("@").lower() for x in args.handles.split(",") if x.strip()}
        if args.public_kol:
            unknown = wanted - {k["handle"].lower() for k in kols}
            if unknown:
                ap.error("unknown public KOLs: " + ", ".join(sorted(unknown)))
        kols = [
            x for x in kols
            if x["handle"].lower() in wanted
            or str(x.get("configured_handle") or "").lower() in wanted
        ]
        if not kols:
            raise RuntimeError(f"no matching handles: {args.handles}")
    if args.max_kols > 0:
        kols = kols[:args.max_kols]
    if args.public_kol:
        kols = public_roster(kols, ROOT / "public_kol_ids.json")
        pinned = sum("user_id" in row for row in kols)
        if args.dry_run:
            print(json.dumps({"ok": True, "kols": len(kols), "pinned": pinned, "source": "FxEmbed"}))
            return 0
        if args.send and not args.no_send and pinned != len(kols):
            ap.error("public delivery requires a verified ID for every account")
        print(f"[public-kol] pinned={pinned}/{len(kols)}", file=sys.stderr, flush=True)
        return public_kol_preview(kols, args)
    if args.cloudflare_probe or args.cloudflare_cdp_probe:
        if len(kols) > 2:
            ap.error("Cloudflare probes are limited to 2 KOLs")
        if args.cloudflare_cdp_probe:
            probe = cloudflare_cdp_probe(
                kols, args.hours, args.limit, args.scrolls,
                args.page_wait_ms, args.scroll_wait_ms, args.search_fallback,
                args.cookie_cdp_url,
            )
            print(json.dumps({"cloudflare_cdp_probe": probe}, ensure_ascii=False))
            return 0 if probe["status"] == "ok" else 2
        try:
            probe = cloudflare_probe(kols, args.hours)
        except (RuntimeError, ValueError) as exc:
            print(json.dumps({"cloudflare_probe_error": str(exc)}, ensure_ascii=False))
            return 2
        print(json.dumps({"cloudflare_probe": probe}, ensure_ascii=False))
        return 2 if any(item["status"] == "error" for item in probe) else 0
    kols = apply_unavailable_recheck_policy(
        kols,
        force_recheck=bool(args.handles.strip()),
    )

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    run_started = time.monotonic()
    phase_timings: dict[str, float] = {}
    phase_started = time.monotonic()
    try:
        results, x_phase_timings = scrape_all(
            kols,
            args.hours,
            args.limit,
            args.scrolls,
            headless=not args.headed,
            page_wait_ms=args.page_wait_ms,
            scroll_wait_ms=args.scroll_wait_ms,
            search_fallback=args.search_fallback,
            cdp_url=args.cdp_url,
        )
    except XScanInterrupted as exc:
        try:
            save_interrupted_x_scan(exc, kols, args.hours)
        except OSError as write_error:
            print(
                f"[x-scan-diagnostic] write failed: {type(write_error).__name__}",
                file=sys.stderr, flush=True,
            )
        raise
    phase_timings["x_scan"] = time.monotonic() - phase_started
    phase_timings.update(x_phase_timings)
    update_kol_status(results)
    summary = scan_summary(results)
    print(json.dumps({"scan": summary}, ensure_ascii=False))
    for item in results:
        if item.get("status") == "error":
            category = (
                "scan-unavailable"
                if str(item.get("error") or "").endswith(ACCOUNT_UNAVAILABLE_ERROR)
                else "scan-error"
            )
            print(
                f"[{category}] {item.get('handle', '')} {item.get('error', '')}",
                file=sys.stderr,
            )

    ensure_scan_deliverable(results, summary)

    stamp = cn_now().strftime("%Y%m%d-%H%M%S")
    day = cn_now().strftime("%Y%m%d")
    store_stats = update_tweet_store(results, stamp)
    translate_stats = {
        "translated": 0,
        "skipped": 0,
        "failed": 0,
        "deferred": 0,
        "priority_needed": 0,
        "priority_pending": 0,
    }
    phase_started = time.monotonic()
    if not args.no_translate:
        current_tweet_ids = {
            tweet_id(tw)
            for item in results
            for tw in item.get("tweets", [])
        }
        translate_stats = translate_tweet_store(args.translate_limit, current_tweet_ids)
        apply_store_translations(results)
    phase_timings["translation"] = time.monotonic() - phase_started
    save_json(STATE_DIR / f"{day}.json", {"hours": args.hours, "store": store_stats, "results": results})
    report = build_report(results, args.hours)
    report_path = REPORT_DIR / f"{day}.md"
    report_path.write_text(report, encoding="utf-8")
    prune_daily_outputs()
    print(str(report_path))
    print(json.dumps({"store": store_stats, "translate": translate_stats}, ensure_ascii=False))
    if args.send or live_scan_send:
        phase_started = time.monotonic()
        stablecoin_summary = fetch_stablecoin_summary()
        phase_timings["market"] = time.monotonic() - phase_started
        reports = build_telegram_reports(
            results,
            args.hours,
            args.telegram_chars,
            args.telegram_per_kol,
            args.telegram_style,
            args.telegram_group_size,
            args.telegram_mode,
            args.telegram_focus_limit,
            args.telegram_focus_per_kol,
            args.include_low_signal,
            stablecoin_summary,
        )
        phase_started = time.monotonic()
        stats = telegram_send_reports_once(reports, args)
        phase_timings["telegram"] = time.monotonic() - phase_started
        print(f"sent groups={stats['groups']} rows={stats['rows']}")
    phase_timings["total"] = time.monotonic() - run_started
    print(json.dumps({
        "timing_seconds": {
            key: round(value, 1)
            for key, value in phase_timings.items()
        },
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
