from __future__ import annotations

import logging
import re
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag

from src.config import EARLIEST_DATE, REQUEST_HEADERS, REQUEST_TIMEOUT
from src.models import ArticleItem

logger = logging.getLogger(__name__)

_BOILERPLATE_RE = re.compile(
    r"(cookie|subscribe|newsletter|sign.?up|log.?in|advertisement|copyright|"
    r"all rights reserved|terms of use|privacy policy)",
    re.IGNORECASE,
)


class BaseScraper(ABC):
    """All source scrapers inherit from this class."""

    source_name: str = ""
    base_url: str = ""

    def __init__(self, earliest_date: datetime | None = None) -> None:
        self.session = requests.Session()
        self.session.headers.update(REQUEST_HEADERS)
        self.earliest_date: datetime = earliest_date or EARLIEST_DATE

    def _get(self, url: str) -> BeautifulSoup | None:
        try:
            resp = self.session.get(url, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "lxml")
        except requests.RequestException as exc:
            logger.warning("Failed to fetch %s: %s", url, exc)
            return None

    @abstractmethod
    def scrape(self) -> list[ArticleItem]:
        ...

    def _safe_text(self, element) -> str:
        return element.get_text(strip=True) if element else ""

    def _sleep(self, seconds: float = 1.5) -> None:
        time.sleep(seconds)

    def fetch_article_content(self, article: ArticleItem) -> None:
        """Fetch the detail page for *article* and populate raw_text / summary."""
        soup = self._get(article.url)
        if soup is None:
            return

        article.image_urls = self._extract_image_urls(soup, article.url)

        text = self._extract_body(soup)
        if text:
            article.raw_text = text
            if not article.summary:
                article.summary = self._first_sentences(text, n=3)

        if not article.published_date:
            article.published_date = self._extract_date(soup)

    def _extract_body(self, soup: BeautifulSoup) -> str:
        """Generic article-body extraction. Subclasses may override."""
        for selector in [
            "article",
            '[class*="article-body"]',
            '[class*="article_body"]',
            '[class*="story-body"]',
            '[class*="entry-content"]',
            '[class*="post-content"]',
            '[id="content"]',
            "main",
        ]:
            container = soup.select_one(selector)
            if container:
                return self._clean_body(container)

        paragraphs = soup.find_all("p")
        if paragraphs:
            lines = [p.get_text(strip=True) for p in paragraphs if len(p.get_text(strip=True)) > 40]
            return "\n\n".join(lines)
        return ""

    def _clean_body(self, container: Tag) -> str:
        for tag in container.find_all(["script", "style", "nav", "footer", "aside", "figure", "figcaption", "iframe", "noscript"]):
            tag.decompose()

        paragraphs = container.find_all("p")
        lines: list[str] = []
        for p in paragraphs:
            text = p.get_text(strip=True)
            if len(text) < 20:
                continue
            if _BOILERPLATE_RE.search(text):
                continue
            lines.append(text)

        return "\n\n".join(lines)

    @staticmethod
    def _first_sentences(text: str, n: int = 3) -> str:
        sentences = re.split(r'(?<=[.!?])\s+', text)
        return " ".join(sentences[:n])

    @staticmethod
    def _extract_date(soup: BeautifulSoup) -> str:
        time_el = soup.find("time", attrs={"datetime": True})
        if time_el:
            return time_el["datetime"]

        for meta_name in ["article:published_time", "datePublished", "date"]:
            meta = soup.find("meta", attrs={"property": meta_name}) or soup.find("meta", attrs={"name": meta_name})
            if meta and meta.get("content"):
                return meta["content"]
        return ""

    # ------------------------------------------------------------------
    # Date parsing & filtering
    # ------------------------------------------------------------------

    _DATE_FORMATS = [
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
        "%B %d, %Y",       # March 15, 2026
        "%b %d, %Y",       # Mar 15, 2026
        "%d %B %Y",        # 15 March 2026
        "%d %b %Y",        # 15 Mar 2026
        "%m/%d/%Y",
        "%d/%m/%Y",
    ]

    @classmethod
    def parse_date(cls, date_str: str) -> datetime | None:
        """Try to parse a date string into a timezone-aware datetime."""
        if not date_str:
            return None
        date_str = date_str.strip()
        for fmt in cls._DATE_FORMATS:
            try:
                dt = datetime.strptime(date_str, fmt)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
            except ValueError:
                continue
        return None

    def is_too_old(self, date_str: str) -> bool:
        """Return True if *date_str* represents a date earlier than earliest_date.

        If the date cannot be parsed, return False (keep the article by default).
        """
        dt = self.parse_date(date_str)
        if dt is None:
            return False
        return dt < self.earliest_date

    # ------------------------------------------------------------------
    # Image extraction
    # ------------------------------------------------------------------

    _IMAGE_CONTAINER_SELECTORS: list[str] = [
        "article",
        '[class*="article-body"]',
        '[class*="story-body"]',
        '[class*="entry-content"]',
        '[id="content"]',
        "main",
    ]

    _SKIP_URL_PATTERNS = [
        "logo", "icon", "avatar", "spinner", "loading",
        "tracking", "pixel", "ad-", "advertisement",
        "social", "share", "button", "badge", "arrow",
        "nav-", "header-logo", "footer-",
    ]

    def _extract_image_urls(self, soup: BeautifulSoup, page_url: str) -> list[str]:
        """Find article container and extract image URLs from it."""
        container = None
        for selector in self._IMAGE_CONTAINER_SELECTORS:
            container = soup.select_one(selector)
            if container:
                break
        return self._collect_image_urls(container or soup, page_url)

    def _collect_image_urls(self, scope: Tag, page_url: str) -> list[str]:
        """Walk *scope* for <img> tags and return de-duplicated, filtered URLs."""
        urls: list[str] = []
        seen: set[str] = set()

        for img in scope.find_all("img"):
            src = (
                img.get("src")
                or img.get("data-src")
                or img.get("data-lazy-src")
                or ""
            )
            if not src or src.startswith("data:"):
                continue

            url = urljoin(page_url, src)

            if url.endswith(".svg"):
                continue
            if any(p in url.lower() for p in self._SKIP_URL_PATTERNS):
                continue
            if url not in seen:
                seen.add(url)
                urls.append(url)

        return urls
