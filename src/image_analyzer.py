from __future__ import annotations

import base64
import hashlib
import json
import logging
from pathlib import Path
from urllib.parse import urlparse

import httpx
import requests

from src.config import (
    IMAGES_DIR,
    MAX_IMAGES_PER_ARTICLE,
    MIN_IMAGE_SIZE,
    OPENROUTER_API_KEY,
    OPENROUTER_BASE_URL,
    OPENROUTER_VISION_MODEL,
    REQUEST_HEADERS,
    REQUEST_TIMEOUT,
)
from src.models import ImageItem

logger = logging.getLogger(__name__)

IMAGE_JUDGE_PROMPT = """\
You are a military intelligence image analyst. Determine whether this image is \
relevant to military/defense topics based on the article context.

Article keywords: {keywords}

Military-relevant images include: weapons, military vehicles, aircraft, warships, \
soldiers, military exercises, military bases, missiles, radar systems, drones, tanks, \
submarines, military personnel, defense equipment, conflict zones, military maps, \
satellite imagery of military facilities, etc.

Non-relevant images include: ads, logos, author photos, stock illustrations with no \
military content, social media icons, decorative graphics, etc.

Respond with ONLY valid JSON, no markdown fences:
{{"relevant": true or false, "description": "brief description of what the image shows"}}\
"""


def _judge_image_relevance(
    image_base64: str, mime_type: str, keywords: list[str]
) -> dict | None:
    if not OPENROUTER_API_KEY:
        return None

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/military-osint-agent",
        "X-Title": "Military OSINT Agent",
    }

    kw_text = ", ".join(keywords) if keywords else "military, defense, weapons"
    prompt = IMAGE_JUDGE_PROMPT.format(keywords=kw_text)

    payload = {
        "model": OPENROUTER_VISION_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{image_base64}",
                        },
                    },
                ],
            }
        ],
        "temperature": 0.1,
        "max_tokens": 256,
    }

    try:
        with httpx.Client(timeout=30) as client:
            resp = client.post(OPENROUTER_BASE_URL, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            content = (
                content.strip()
                .removeprefix("```json")
                .removesuffix("```")
                .strip()
            )
            return json.loads(content)
    except Exception as exc:
        logger.warning("Vision model call failed: %s", exc)
        return None


def _get_mime_type(url: str, content_type: str = "") -> str:
    if content_type:
        ct = content_type.lower()
        for keyword, mime in [
            ("jpeg", "image/jpeg"),
            ("jpg", "image/jpeg"),
            ("png", "image/png"),
            ("webp", "image/webp"),
            ("gif", "image/gif"),
        ]:
            if keyword in ct:
                return mime

    ext = Path(urlparse(url).path).suffix.lower()
    return {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(ext, "image/jpeg")


def _generate_filename(url: str, mime_type: str) -> str:
    url_hash = hashlib.md5(url.encode()).hexdigest()[:12]
    ext = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }.get(mime_type, ".jpg")
    return f"{url_hash}{ext}"


def process_article_images(
    image_urls: list[str],
    article_keywords: list[str],
    session: requests.Session | None = None,
) -> list[ImageItem]:
    """Download images, ask vision LLM for relevance, save and return matches."""
    results: list[ImageItem] = []

    if not image_urls:
        return results

    urls_to_check = image_urls[:MAX_IMAGES_PER_ARTICLE]

    sess = session or requests.Session()
    if not session:
        sess.headers.update(REQUEST_HEADERS)

    for url in urls_to_check:
        try:
            resp = sess.get(url, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()

            image_data = resp.content
            if len(image_data) < MIN_IMAGE_SIZE:
                logger.debug("Image too small (%d bytes), skipping: %s", len(image_data), url)
                continue

            content_type = resp.headers.get("Content-Type", "")
            mime_type = _get_mime_type(url, content_type)

            if "svg" in mime_type:
                continue

            img_base64 = base64.b64encode(image_data).decode("utf-8")

            judgment = _judge_image_relevance(img_base64, mime_type, article_keywords)

            if judgment and judgment.get("relevant"):
                filename = _generate_filename(url, mime_type)
                save_path = IMAGES_DIR / filename
                save_path.write_bytes(image_data)

                results.append(
                    ImageItem(
                        url=url,
                        filename=filename,
                        local_path=str(save_path),
                        base64_data=img_base64,
                        mime_type=mime_type,
                        description=judgment.get("description", ""),
                    )
                )
                logger.info("Saved relevant image: %s -> %s", url, filename)
            else:
                reason = judgment.get("description", "unknown") if judgment else "LLM unavailable"
                logger.debug("Image not relevant (%s): %s", reason, url)

        except Exception as exc:
            logger.warning("Failed to process image %s: %s", url, exc)

    return results
