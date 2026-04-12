from __future__ import annotations

import logging
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.config import SOURCES
from src.models import ArticleItem
from .base import BaseScraper

logger = logging.getLogger(__name__)


class DefenseNewsScraper(BaseScraper):
    source_name = "Defense News"
    base_url = SOURCES["defense_news"]["base_url"]

    def scrape(self) -> list[ArticleItem]:
        articles: list[ArticleItem] = []
        seen_urls: set[str] = set()

        soup = self._get(self.base_url)
        if soup is None:
            return articles

        articles.extend(self._parse_page(soup, seen_urls))

        for section in SOURCES["defense_news"]["sections"]:
            self._sleep()
            section_url = urljoin(self.base_url, section)
            soup = self._get(section_url)
            if soup:
                articles.extend(self._parse_page(soup, seen_urls))

        logger.info("[Defense News] collected %d articles", len(articles))
        return articles

    def _parse_page(
        self, soup, seen_urls: set[str]
    ) -> list[ArticleItem]:
        items: list[ArticleItem] = []

        for heading in soup.find_all(["h2", "h3", "h4"]):
            link = heading.find("a", href=True)
            if not link:
                continue
            url = urljoin(self.base_url, link["href"])
            if url in seen_urls or not url.startswith(self.base_url):
                continue
            if "/video/" in url:
                continue
            seen_urls.add(url)

            title = self._safe_text(link)
            if not title:
                continue

            pub_date = ""
            parent = heading.parent
            if parent:
                time_el = parent.find("time", attrs={"datetime": True})
                if time_el:
                    pub_date = time_el["datetime"]
                else:
                    date_span = parent.find(
                        "span", class_=lambda c: c and "date" in c.lower() if c else False
                    )
                    if date_span:
                        pub_date = self._safe_text(date_span)

            if pub_date and self.is_too_old(pub_date):
                logger.debug("[Defense News] skipping old article: %s (%s)", title, pub_date)
                continue

            summary = ""
            next_p = heading.find_next_sibling("p")
            if next_p:
                summary = self._safe_text(next_p)

            items.append(
                ArticleItem(
                    title=title,
                    url=url,
                    source=self.source_name,
                    summary=summary,
                    published_date=pub_date,
                )
            )

        return items

    _IMAGE_CONTAINER_SELECTORS = [
        '[class*="article-body"]',
        '[class*="story-text"]',
        "article .body",
        "article",
        "main",
    ]

    def _extract_body(self, soup: BeautifulSoup) -> str:
        """Defense News specific: article body lives inside <article> or
        elements with class containing 'article-body'."""
        for selector in [
            '[class*="article-body"]',
            '[class*="story-text"]',
            "article .body",
            "article",
        ]:
            container = soup.select_one(selector)
            if container:
                return self._clean_body(container)

        return super()._extract_body(soup)
