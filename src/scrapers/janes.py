from __future__ import annotations

import logging
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.config import SOURCES
from src.models import ArticleItem
from .base import BaseScraper

logger = logging.getLogger(__name__)


class JanesScraper(BaseScraper):
    source_name = "Janes"
    base_url = SOURCES["janes"]["base_url"]

    def scrape(self) -> list[ArticleItem]:
        articles: list[ArticleItem] = []
        seen_urls: set[str] = set()

        for section in SOURCES["janes"]["sections"]:
            url = urljoin(self.base_url, section)
            soup = self._get(url)
            if soup is None:
                continue
            articles.extend(self._parse_page(soup, seen_urls))
            self._sleep()

        logger.info("[Janes] collected %d articles", len(articles))
        return articles

    def _parse_page(
        self, soup, seen_urls: set[str]
    ) -> list[ArticleItem]:
        items: list[ArticleItem] = []

        for card in soup.find_all("a", href=True):
            href = card.get("href", "")
            if "/osint-insights/" not in href and "/defence-news/" not in href:
                continue

            url = urljoin(self.base_url, href)
            if url in seen_urls:
                continue
            seen_urls.add(url)

            title_el = card.find(["h3", "h4", "h2", "span"])
            title = self._safe_text(title_el) if title_el else self._safe_text(card)
            if not title or len(title) < 10:
                continue

            date_el = card.find("time") or card.find(
                "span", class_=lambda c: c and "date" in c.lower() if c else False
            )
            pub_date = ""
            if date_el:
                pub_date = date_el.get("datetime", "") or self._safe_text(date_el)

            if pub_date and self.is_too_old(pub_date):
                logger.debug("[Janes] skipping old article: %s (%s)", title, pub_date)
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

    _IMAGE_CONTAINER_SELECTORS = [
        '[class*="article-body"]',
        '[class*="article__body"]',
        '[class*="content-body"]',
        "article",
        "main",
    ]

    def _extract_body(self, soup: BeautifulSoup) -> str:
        """Janes may have paywalled content; extract whatever is publicly visible."""
        for selector in [
            '[class*="article-body"]',
            '[class*="article__body"]',
            '[class*="content-body"]',
            "article",
            "main",
        ]:
            container = soup.select_one(selector)
            if container:
                text = self._clean_body(container)
                if len(text) > 80:
                    return text

        return super()._extract_body(soup)
