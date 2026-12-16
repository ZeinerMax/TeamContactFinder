"""Polite site fetching: robots.txt, per-domain delay, retries, optional JS fallback."""
from __future__ import annotations

import logging
import random
import time
import urllib.robotparser
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential

from tcf.cache import Cache

logger = logging.getLogger(__name__)

MIN_USEFUL_TEXT_LENGTH = 200  # below this, plain requests likely hit a JS shell page


def _decode_response(resp) -> str:
    """Decode with the right charset. requests assumes ISO-8859-1 when the header has no
    charset, which garbles Czech letters (č, ř, ž, ě ...) on sites that rely on a <meta> tag."""
    from bs4.dammit import EncodingDetector

    ctype = resp.headers.get("content-type", "")
    header_enc = resp.encoding if "charset" in ctype.lower() else None
    detector = EncodingDetector(resp.content, known_definite_encodings=[header_enc] if header_enc else None)
    for enc in detector.encodings:
        try:
            return resp.content.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return resp.content.decode("utf-8", errors="replace")


class PoliteFetcher:
    def __init__(self, cfg: dict, cache: Cache | None = None, use_playwright: bool = False):
        crawl_cfg = cfg.get("crawl", {})
        self.user_agent = crawl_cfg.get("user_agent", "TeamContactFinderBot/0.1")
        self.timeout = crawl_cfg.get("request_timeout_seconds", 15)
        self.max_retries = crawl_cfg.get("max_retries", 3)
        self.respect_robots = crawl_cfg.get("respect_robots_txt", True)
        delay_range = crawl_cfg.get("domain_delay_seconds", [1.0, 3.0])
        self.delay_min, self.delay_max = delay_range[0], delay_range[1]
        self.use_playwright = use_playwright or crawl_cfg.get("use_playwright_fallback", False)
        self.playwright_headless = crawl_cfg.get("playwright_headless", True)

        self.cache = cache
        self._robots_cache: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._last_fetch_time: dict[str, float] = {}
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": self.user_agent})

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        domain = urlparse(url).netloc
        rp = self._robots_cache.get(domain)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            robots_url = f"{urlparse(url).scheme}://{domain}/robots.txt"
            try:
                rp.set_url(robots_url)
                rp.read()
            except Exception as exc:
                logger.debug("Could not read robots.txt for %s: %s", domain, exc)
                rp = None
            self._robots_cache[domain] = rp
        if rp is None:
            return True
        return rp.can_fetch(self.user_agent, url)

    def _wait_for_domain(self, url: str) -> None:
        domain = urlparse(url).netloc
        last = self._last_fetch_time.get(domain)
        if last is not None:
            elapsed = time.monotonic() - last
            min_delay = random.uniform(self.delay_min, self.delay_max)
            if elapsed < min_delay:
                time.sleep(min_delay - elapsed)
        self._last_fetch_time[domain] = time.monotonic()

    def fetch(self, url: str) -> tuple[str | None, int | None]:
        """Returns (html, status_code). html is None if fetch failed or was disallowed."""
        if not self.allowed(url):
            logger.info("Blocked by robots.txt: %s", url)
            return None, None

        if self.cache is not None:
            cached = self.cache.get_page(url)
            if cached is not None:
                return cached, 200

        self._wait_for_domain(url)
        try:
            html, status = self._fetch_with_retry(url)
        except Exception as exc:
            logger.warning("Failed to fetch %s: %s", url, exc)
            return None, None

        if html and self.use_playwright and not _has_useful_text(html):
            logger.info("Plain fetch looked JS-shell-only, trying Playwright: %s", url)
            rendered = self._fetch_with_playwright(url)
            if rendered:
                html, status = rendered, 200

        if html is not None and self.cache is not None:
            self.cache.set_page(url, html, status or 0)

        return html, status

    @retry(reraise=True, stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=20))
    def _fetch_with_retry(self, url: str) -> tuple[str | None, int]:
        resp = self._session.get(url, timeout=self.timeout, allow_redirects=True)
        if resp.status_code >= 500:
            raise requests.HTTPError(f"Server error {resp.status_code} for {url}")
        return _decode_response(resp), resp.status_code

    def _fetch_with_playwright(self, url: str) -> str | None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            logger.warning("Playwright not installed; skipping JS fallback for %s", url)
            return None
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.playwright_headless)
                page = browser.new_page(user_agent=self.user_agent)
                page.goto(url, timeout=self.timeout * 1000, wait_until="networkidle")
                html = page.content()
                browser.close()
                return html
        except Exception as exc:
            logger.warning("Playwright fetch failed for %s: %s", url, exc)
            return None

    def discover_links(self, html: str, base_url: str, keywords: list[str]) -> list[str]:
        """Find same-domain links whose path matches any of the given keywords."""
        soup = BeautifulSoup(html, "lxml")
        base_domain = urlparse(base_url).netloc
        matches = []
        for a in soup.find_all("a", href=True):
            href = urljoin(base_url, a["href"])
            parsed = urlparse(href)
            if parsed.netloc != base_domain:
                continue
            path_lower = unquote(parsed.path).lower()
            if any(kw.lower() in path_lower for kw in keywords):
                matches.append(href)
        return list(dict.fromkeys(matches))

    def discover_external_links(self, html: str, base_url: str) -> list[str]:
        """All external links on a page -- used to follow federation/directory pages
        to individual team sites."""
        soup = BeautifulSoup(html, "lxml")
        base_domain = urlparse(base_url).netloc
        links = []
        for a in soup.find_all("a", href=True):
            href = urljoin(base_url, a["href"])
            parsed = urlparse(href)
            if parsed.scheme not in ("http", "https"):
                continue
            if parsed.netloc and parsed.netloc != base_domain:
                links.append(href)
        return list(dict.fromkeys(links))


def _has_useful_text(html: str) -> bool:
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(strip=True)
    return len(text) >= MIN_USEFUL_TEXT_LENGTH
