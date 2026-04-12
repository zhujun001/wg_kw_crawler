from __future__ import annotations

import json
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field


class Category(str, Enum):
    EQUIPMENT = "military_equipment"
    EXERCISE_DEPLOYMENT = "exercise_deployment"
    TROOP_MOVEMENT = "troop_movement"
    INTERNATIONAL_HOTSPOT = "international_hotspot"
    UNCATEGORIZED = "uncategorized"


class ImageItem(BaseModel):
    url: str
    filename: str
    local_path: str = ""
    base64_data: str = ""
    mime_type: str = "image/jpeg"
    description: str = ""


class ArticleItem(BaseModel):
    title: str
    url: str
    source: str
    summary: str = ""
    published_date: str = ""
    categories: list[Category] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    raw_text: str = ""
    image_urls: list[str] = Field(default_factory=list)
    images: list[ImageItem] = Field(default_factory=list)


class CollectionResult(BaseModel):
    collected_at: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat() + "Z"
    )
    total_articles: int = 0
    sources_summary: dict[str, int] = Field(default_factory=dict)
    articles: list[ArticleItem] = Field(default_factory=list)

    def add_article(self, article: ArticleItem) -> None:
        self.articles.append(article)
        self.total_articles = len(self.articles)
        self.sources_summary[article.source] = (
            self.sources_summary.get(article.source, 0) + 1
        )

    @staticmethod
    def load_existing_titles(output_dir: Optional[Path] = None) -> set[str]:
        """Scan all JSON files in output_dir and return a set of existing article titles."""
        if output_dir is None:
            from src.config import OUTPUT_DIR
            output_dir = OUTPUT_DIR

        titles: set[str] = set()
        if not output_dir.is_dir():
            return titles

        for json_file in output_dir.glob("*.json"):
            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
                for article in data.get("articles", []):
                    title = article.get("title", "").strip()
                    if title:
                        titles.add(title)
            except (json.JSONDecodeError, OSError):
                continue
        return titles

    def save_json(self, path: Optional[Path] = None) -> Path:
        if path is None:
            from src.config import OUTPUT_DIR

            timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            path = OUTPUT_DIR / f"military_intel_{timestamp}.json"

        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.model_dump(
            exclude={
                "articles": {
                    "__all__": {
                        "raw_text": True,
                        "image_urls": True,
                        "images": {"__all__": {"base64_data": True}},
                    }
                }
            }
        )
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path
