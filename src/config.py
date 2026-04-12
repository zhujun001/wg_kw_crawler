import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
OUTPUT_DIR.mkdir(exist_ok=True)
IMAGES_DIR = OUTPUT_DIR / "images"
IMAGES_DIR.mkdir(exist_ok=True)

# 爬取最早时间限制 —— 早于此时间的文章将被跳过
# 支持环境变量覆盖，格式: YYYY-MM-DD（如 2026-01-01）
# 默认值: 30 天前
_earliest_env = os.getenv("EARLIEST_DATE", "")
if _earliest_env:
    EARLIEST_DATE: datetime = datetime.strptime(_earliest_env, "%Y-%m-%d").replace(tzinfo=timezone.utc)
else:
    EARLIEST_DATE = datetime.now(timezone.utc) - timedelta(days=7)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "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")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "qwen/qwen3.5-flash-02-23")
OPENROUTER_VISION_MODEL = os.getenv("OPENROUTER_VISION_MODEL", "qwen/qwen3.5-flash-02-23")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1/chat/completions"

MAX_IMAGES_PER_ARTICLE = int(os.getenv("MAX_IMAGES_PER_ARTICLE", "1"))
MIN_IMAGE_SIZE = 5000  # 5KB, skip icons/tracking pixels

REQUEST_TIMEOUT = 30
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

SOURCES = {
    "defense_news": {
        "name": "Defense News",
        "base_url": "https://www.defensenews.com",
        "sections": [
            "/air-warfare/",
            "/land/",
            "/naval/",
            "/space/",
            "/cyber/",
            "/pentagon/",
            "/global/",
        ],
    },
    "janes": {
        "name": "Janes",
        "base_url": "https://www.janes.com",
        "sections": [
            "/osint-insights/defence-and-national-security-analysis",
        ],
    },
    "global_security": {
        "name": "GlobalSecurity.org",
        "base_url": "https://www.globalsecurity.org",
        "sections": [
            "/military/library/news/daily/index.html",
            "/military/ops/iran-news-ticker.htm",
        ],
    },
}

CATEGORY_KEYWORDS = {
    "equipment": [
        "weapon", "missile", "aircraft", "ship", "tank", "drone", "UAV",
        "radar", "satellite", "laser", "fighter", "bomber", "submarine",
        "frigate", "destroyer", "carrier", "helicopter", "armor", "rifle",
        "munition", "warhead", "torpedo", "artillery", "ICBM", "hypersonic",
    ],
    "exercise_deployment": [
        "exercise", "deployment", "deploy", "maneuver", "drill", "training",
        "readiness", "mobilize", "formation", "patrol", "sortie", "fleet",
        "task force", "brigade", "battalion", "regiment", "squadron",
    ],
    "troop_movement": [
        "troops", "forces", "personnel", "soldiers", "marines", "infantry",
        "stationed", "reposition", "reinforce", "withdraw", "rotation",
        "garrison", "base", "outpost", "forward operating",
    ],
    "international_hotspot": [
        "conflict", "tension", "crisis", "war", "strike", "attack",
        "escalation", "ceasefire", "sanction", "threat", "nuclear",
        "ballistic", "provocation", "incursion", "blockade", "strait",
    ],
}
