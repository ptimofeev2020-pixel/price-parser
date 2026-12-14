import argparse
import sys

from scraper.browser import GoldAppleBrowser
from scraper.scraper import GoldAppleScraper
from scraper.storage import CardCache, ProgressStorage, save_csv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(
        encoding="utf-8", errors="replace", line_buffering=True
    )


def main() -> None:
    argument_parser = argparse.ArgumentParser(
        description="Парсер раздела «Парфюмерия» Gold Apple"
    )
    argument_parser.add_argument(
        "--pages",
        type=int,
        default=None,
        help="Сколько страниц каталога обработать (по умолчанию — все)",
    )
    argument_parser.add_argument(
        "--csv",
        default="data/goldapple_parfum.csv",
        help="Путь к итоговому CSV",
    )
    argument_parser.add_argument(
        "--data",
        default="data/products.jsonl",
        help="Файл журнала прогресса",
    )
    argument_parser.add_argument(
        "--concurrency",
        type=int,
        default=1,
        help="Параллельных запросов деталей (по умолчанию 1)",
    )
    argument_parser.add_argument(
        "--delay",
        type=float,
        default=0.7,
        help="Пауза между запросами в секундах (по умолчанию 0.7)",
    )
    argument_parser.add_argument(
        "--headless",
        action="store_true",
        help="Запустить браузер без окна",
    )
    argument_parser.add_argument(
        "--refresh-lists",
        action="store_true",
        help="Заново собрать списки, игнорируя кэш карточек",
    )
    argument_parser.add_argument(
        "--export-only",
        action="store_true",
        help="Только пересобрать CSV из журнала прогресса",
    )
    args = argument_parser.parse_args()

    storage = ProgressStorage(args.data)
    if args.export_only:
        products = storage.load()
        path = save_csv(products, args.csv)
        print(f"Экспортировано {len(products)} товаров в {path}")
        return

    card_cache = None if args.refresh_lists else CardCache("data/cards.jsonl")
    browser = GoldAppleBrowser(headless=args.headless, delay=args.delay)
    try:
        scraper = GoldAppleScraper(
            browser=browser,
            storage=storage,
            concurrency=args.concurrency,
            card_cache=card_cache,
        )
        products = scraper.scrape(max_pages=args.pages)
    finally:
        browser.close()

    path = save_csv(products, args.csv)
    print(f"\nГотово: {len(products)} товаров в {path}")


if __name__ == "__main__":
    main()
