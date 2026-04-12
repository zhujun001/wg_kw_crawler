"""
Military OSINT Data Collection Agent
=====================================
Collects military intelligence from open sources, analyzes with LLM,
and outputs structured JSON for downstream processing.
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, timezone

from rich.console import Console
from rich.logging import RichHandler
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich.table import Table

from src.config import EARLIEST_DATE, OPENROUTER_API_KEY
from src.models import CollectionResult
from src.scrapers import DefenseNewsScraper, JanesScraper, GlobalSecurityScraper
from src.scrapers.base import BaseScraper
from src.analyzer import analyze_article, classify_by_keywords
from src.image_analyzer import process_article_images

console = Console()

SCRAPERS = [
    DefenseNewsScraper,
    JanesScraper,
    GlobalSecurityScraper,
]


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        handlers=[RichHandler(console=console, rich_tracebacks=True)],
    )


def run_collection(
    use_llm: bool = True,
    max_articles: int = 0,
    earliest_date: datetime | None = None,
) -> CollectionResult:
    result = CollectionResult()
    effective_earliest = earliest_date or EARLIEST_DATE

    with Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    ) as progress:
        console.print(
            f"[dim]最早时间过滤: {effective_earliest.strftime('%Y-%m-%d')}[/dim]"
        )

        scrape_task = progress.add_task("采集数据源...", total=len(SCRAPERS))

        all_articles = []
        scraper_map: dict[str, BaseScraper] = {}
        for scraper_cls in SCRAPERS:
            scraper = scraper_cls(earliest_date=effective_earliest)
            scraper_map[scraper.source_name] = scraper
            progress.update(
                scrape_task,
                description=f"采集: {scraper.source_name}",
            )
            try:
                articles = scraper.scrape()
                all_articles.extend(articles)
            except Exception as exc:
                logging.getLogger(__name__).error(
                    "Scraper %s failed: %s", scraper.source_name, exc
                )
            progress.advance(scrape_task)

        existing_titles = CollectionResult.load_existing_titles()
        if existing_titles:
            before = len(all_articles)
            all_articles = [
                a for a in all_articles if a.title.strip() not in existing_titles
            ]
            dup_count = before - len(all_articles)
            if dup_count:
                console.print(
                    f"[yellow]去重: 跳过 {dup_count} 篇已存在的文章[/yellow]"
                )

        if max_articles > 0:
            all_articles = all_articles[:max_articles]

        fetch_task = progress.add_task(
            "获取文章正文...", total=len(all_articles)
        )
        filtered_articles = []
        skipped = 0
        for article in all_articles:
            progress.update(
                fetch_task,
                description=f"正文: {article.title[:40]}...",
            )
            scraper = scraper_map.get(article.source)
            if scraper:
                try:
                    scraper.fetch_article_content(article)
                except Exception as exc:
                    logging.getLogger(__name__).warning(
                        "Failed to fetch content for %s: %s", article.url, exc
                    )
                if article.published_date and scraper.is_too_old(article.published_date):
                    skipped += 1
                    progress.advance(fetch_task)
                    continue
                scraper._sleep(0.5)
            else:
                time.sleep(0.5)
            filtered_articles.append(article)
            progress.advance(fetch_task)

        if skipped:
            console.print(
                f"[yellow]二次过滤: 跳过 {skipped} 篇过旧文章[/yellow]"
            )
        all_articles = filtered_articles

        analyze_task = progress.add_task("LLM 分析文章...", total=len(all_articles))

        llm_available = use_llm and bool(OPENROUTER_API_KEY)
        if use_llm and not OPENROUTER_API_KEY:
            console.print(
                "[yellow]未配置 OPENROUTER_API_KEY，将使用关键词规则分类[/yellow]"
            )

        for article in all_articles:
            if llm_available:
                analyze_article(article)
                time.sleep(0.3)
            else:
                article.categories = classify_by_keywords(article)

            result.add_article(article)
            progress.advance(analyze_task)

        articles_with_images = [a for a in all_articles if a.image_urls]
        image_task = progress.add_task(
            "处理文章图片...", total=len(articles_with_images)
        )

        for article in articles_with_images:
            progress.update(
                image_task,
                description=f"图片: {article.title[:35]}...",
            )
            scraper = scraper_map.get(article.source)
            session = scraper.session if scraper else None
            article.images = process_article_images(
                article.image_urls,
                article.keywords,
                session=session,
            )
            time.sleep(0.3)
            progress.advance(image_task)

    return result


def print_summary(result: CollectionResult) -> None:
    console.print()
    console.rule("[bold green]采集结果摘要")
    console.print(f"  采集时间: {result.collected_at}")
    console.print(f"  文章总数: {result.total_articles}")
    console.print()

    src_table = Table(title="数据源统计")
    src_table.add_column("数据源", style="cyan")
    src_table.add_column("文章数", justify="right", style="green")
    for source, count in result.sources_summary.items():
        src_table.add_row(source, str(count))
    console.print(src_table)

    cat_counts: dict[str, int] = {}
    for article in result.articles:
        for cat in article.categories:
            cat_counts[cat.value] = cat_counts.get(cat.value, 0) + 1

    if cat_counts:
        console.print()
        cat_table = Table(title="分类统计")
        cat_table.add_column("分类", style="magenta")
        cat_table.add_column("数量", justify="right", style="green")
        cat_labels = {
            "military_equipment": "军事装备动态",
            "exercise_deployment": "演习部署信息",
            "troop_movement": "部队调动情报",
            "international_hotspot": "国际军事热点",
            "uncategorized": "未分类",
        }
        for cat_val, count in sorted(cat_counts.items(), key=lambda x: -x[1]):
            cat_table.add_row(cat_labels.get(cat_val, cat_val), str(count))
        console.print(cat_table)

    total_images_found = sum(len(a.image_urls) for a in result.articles)
    total_images_saved = sum(len(a.images) for a in result.articles)
    if total_images_found:
        console.print()
        img_table = Table(title="图片采集统计")
        img_table.add_column("指标", style="cyan")
        img_table.add_column("数量", justify="right", style="green")
        img_table.add_row("发现图片总数", str(total_images_found))
        img_table.add_row("军事相关（已保存）", str(total_images_saved))
        console.print(img_table)

    console.print()
    if result.articles:
        sample_table = Table(title="最新采集文章（前10条）")
        sample_table.add_column("#", style="dim", width=4)
        sample_table.add_column("来源", style="cyan", width=20)
        sample_table.add_column("标题", style="white", max_width=50)
        sample_table.add_column("分类", style="magenta", width=20)
        sample_table.add_column("图片", justify="right", style="yellow", width=6)
        for i, article in enumerate(result.articles[:10], 1):
            cats = ", ".join(
                c.value.replace("_", " ") for c in article.categories
            ) or "-"
            sample_table.add_row(
                str(i), article.source, article.title[:50], cats, str(len(article.images))
            )
        console.print(sample_table)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Military OSINT Data Collection Agent"
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="禁用 LLM 分析，仅使用关键词规则分类",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=10,
        help="最大采集文章数（0 = 不限制）",
    )
    parser.add_argument(
        "-o", "--output",
        type=str,
        default="",
        help="指定输出 JSON 文件路径",
    )
    parser.add_argument(
        "--earliest-date",
        type=str,
        default="",
        help="最早采集时间，格式 YYYY-MM-DD（如 2026-03-01），早于此日期的文章将被跳过",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="显示详细日志",
    )

    args = parser.parse_args()
    setup_logging(args.verbose)

    earliest = None
    if args.earliest_date:
        try:
            earliest = datetime.strptime(args.earliest_date, "%Y-%m-%d").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            console.print(
                f"[red]无效的日期格式: {args.earliest_date}，请使用 YYYY-MM-DD[/red]"
            )
            sys.exit(1)

    console.print("[bold]Military OSINT Data Collection Agent[/bold]")
    console.print("=" * 50)

    result = run_collection(
        use_llm=not args.no_llm,
        max_articles=args.max,
        earliest_date=earliest,
    )

    from pathlib import Path

    output_path = Path(args.output) if args.output else None
    saved = result.save_json(output_path)

    print_summary(result)
    console.print(f"\n[bold green]JSON 已保存至: {saved}[/bold green]")


if __name__ == "__main__":
    main()
