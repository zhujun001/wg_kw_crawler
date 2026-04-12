from __future__ import annotations

import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.config import SOURCES
from src.models import ArticleItem
from .base import BaseScraper

logger = logging.getLogger(__name__)

_GS_DATE_RE = re.compile(
    r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4})\b"
    r"|"
    r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4})\b",
    re.IGNORECASE,
)


class GlobalSecurityScraper(BaseScraper):
    source_name = "GlobalSecurity.org"
    base_url = SOURCES["global_security"]["base_url"]

    def scrape(self) -> list[ArticleItem]:
        articles: list[ArticleItem] = []
        seen_urls: set[str] = set()

        homepage_soup = self._get(self.base_url)
        if homepage_soup:
            articles.extend(self._parse_homepage(homepage_soup, seen_urls))

        for section in SOURCES["global_security"]["sections"]:
            self._sleep()
            url = urljoin(self.base_url, section)
            soup = self._get(url)
            if soup:
                articles.extend(self._parse_news_page(soup, seen_urls))

        logger.info("[GlobalSecurity] collected %d articles", len(articles))
        return articles

    @staticmethod
    def _find_nearby_date(element) -> str:
        """Try to find a date string near the link element (parent/sibling text)."""
        for scope in [element.parent, element.find_next_sibling(string=True)]:
            if scope is None:
                continue
            text = scope.get_text() if hasattr(scope, "get_text") else str(scope)
            m = _GS_DATE_RE.search(text)
            if m:
                return (m.group(1) or m.group(2)).strip()
        return ""

    def _parse_homepage(
        self, soup, seen_urls: set[str]
    ) -> list[ArticleItem]:
        items: list[ArticleItem] = []

        for link in soup.find_all("a", href=True):
            href = link["href"]
            if not any(
                kw in href
                for kw in ["/military/ops/", "/military/world/war/", "/wmd/"]
            ):
                continue

            url = urljoin(self.base_url, href)
            if url in seen_urls:
                continue
            seen_urls.add(url)

            title = self._safe_text(link)
            if not title or len(title) < 8:
                continue

            pub_date = self._find_nearby_date(link)
            if pub_date and self.is_too_old(pub_date):
                logger.debug("[GlobalSecurity] skipping old article: %s (%s)", title, pub_date)
                continue

            items.append(
                ArticleItem(
                    title=title,
                    url=url,
                    source=self.source_name,
                    published_date=pub_date,
                )
            )

        return items

    def _parse_news_page(
        self, soup, seen_urls: set[str]
    ) -> list[ArticleItem]:
        items: list[ArticleItem] = []

        for link in soup.find_all("a", href=True):
            href = link["href"]
            url = urljoin(self.base_url, href)
            if url in seen_urls:
                continue

            if not any(
                kw in href
                for kw in ["/military/", "/wmd/", "/intell/", "/space/"]
            ):
                continue

            title = self._safe_text(link)
            if not title or len(title) < 10:
                continue

            pub_date = self._find_nearby_date(link)
            if pub_date and self.is_too_old(pub_date):
                logger.debug("[GlobalSecurity] skipping old article: %s (%s)", title, pub_date)
                continue

            seen_urls.add(url)
            items.append(
                ArticleItem(
                    title=title,
                    url=url,
                    source=self.source_name,
                    published_date=pub_date,
                )
            )

        return items

    _IMAGE_CONTAINER_SELECTORS = [
        "#content",
        ".content",
        'td[valign="top"]',
        "main",
        "article",
    ]

    def _extract_body(self, soup: BeautifulSoup) -> str:
        """GlobalSecurity.org stores content in #content or the main table."""
        for selector in ['#content', '.content', 'td[valign="top"]']:
            container = soup.select_one(selector)
            if container:
                text = self._clean_body(container)
                if len(text) > 100:
                    return text

        return super()._extract_body(soup)
