from __future__ import annotations

import json
import logging

import httpx

from src.config import (
    OPENROUTER_API_KEY,
    OPENROUTER_BASE_URL,
    OPENROUTER_MODEL,
)
from src.models import ArticleItem, Category

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are a military intelligence analyst. Given a news article (title, and full text if available), \
produce a JSON object with the following fields:

- "categories": list of applicable categories from \
["military_equipment", "exercise_deployment", "troop_movement", "international_hotspot"]
- "keywords": list of 5-10 key military/geopolitical terms extracted from the text
- "summary": a detailed 3-5 sentence intelligence summary covering: \
what happened, who is involved, where, strategic implications. \
Write in English.

Return ONLY valid JSON, no markdown fences.\
"""


def _call_openrouter(prompt: str) -> dict | None:
    if not OPENROUTER_API_KEY:
        return None

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/military-osint-agent",
        "X-Title": "Military OSINT Agent",
    }
    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.1,
        "max_tokens": 512,
    }

    try:
        with httpx.Client(timeout=30) as client:
            resp = client.post(OPENROUTER_BASE_URL, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            content = content.strip().removeprefix("```json").removesuffix("```").strip()
            return json.loads(content)
    except Exception as exc:
        logger.warning("OpenRouter call failed: %s", exc)
        return None


MAX_RAW_TEXT_CHARS = 4000


def analyze_article(article: ArticleItem) -> ArticleItem:
    """Use LLM to enrich an article with categories, keywords, and summary."""
    parts = [f"Title: {article.title}"]
    if article.raw_text:
        truncated = article.raw_text[:MAX_RAW_TEXT_CHARS]
        parts.append(f"Full text:\n{truncated}")
    elif article.summary:
        parts.append(f"Summary: {article.summary}")
    else:
        parts.append("Summary: (none)")
    prompt = "\n\n".join(parts)

    result = _call_openrouter(prompt)
    if result:
        cats = result.get("categories", [])
        article.categories = [
            Category(c) for c in cats if c in Category.__members__.values()
        ]
        article.keywords = result.get("keywords", [])
        if not article.summary:
            article.summary = result.get("summary", "")
    else:
        article.categories = classify_by_keywords(article)

    return article


def classify_by_keywords(article: ArticleItem) -> list[Category]:
    """Fallback: rule-based classification when LLM is unavailable."""
    from src.config import CATEGORY_KEYWORDS

    text = f"{article.title} {article.summary}".lower()
    matched: list[Category] = []

    mapping = {
        "equipment": Category.EQUIPMENT,
        "exercise_deployment": Category.EXERCISE_DEPLOYMENT,
        "troop_movement": Category.TROOP_MOVEMENT,
        "international_hotspot": Category.INTERNATIONAL_HOTSPOT,
    }

    for key, keywords in CATEGORY_KEYWORDS.items():
        if any(kw.lower() in text for kw in keywords):
            matched.append(mapping[key])

    return matched or [Category.UNCATEGORIZED]
