import json
from pathlib import Path

from scraper.scraper import GoldAppleScraper
from scraper.storage import CardCache, ProgressStorage

FIXTURES = Path(__file__).parent / "fixtures"


def load_cards() -> list[dict]:
    text = (FIXTURES / "cards_page.json").read_text(encoding="utf-8")
    data = json.loads(text)
    return [card["product"] for card in data["data"]["cards"]]


def load_detail() -> dict:
    data = json.loads((FIXTURES / "detail.json").read_text(encoding="utf-8"))
    return data["data"]


class FakeBrowser:
    def __init__(self, cards: list[dict], detail: dict) -> None:
        self.cards = cards
        self.detail = detail
        self.opened = False
        self.detail_calls = 0
        self.subcategory_calls = 0

    def open_catalog(self) -> None:
        self.opened = True

    def fetch_subcategories(self, log=None) -> list[dict]:
        self.subcategory_calls += 1
        return [{"title": "женские ароматы", "id": "1000000057"}]

    def fetch_category_cards(
        self, category_id, max_pages=None, on_batch=None, log=None
    ):
        if on_batch:
            on_batch(1, 1, len(self.cards))
        return self.cards

    def fetch_details(
        self, products, concurrency=8, on_batch=None, log=None, on_item=None
    ):
        self.detail_calls += 1
        results = [(product, self.detail) for product in products]
        if on_item:
            for product, detail in results:
                on_item(product, detail)
        if on_batch:
            on_batch(len(products), len(products))
        return results


def test_scrape_collects_products(tmp_path: Path) -> None:
    cards = load_cards()
    browser = FakeBrowser(cards, load_detail())
    storage = ProgressStorage(tmp_path / "products.jsonl")
    scraper = GoldAppleScraper(browser, storage, log=lambda *args: None)

    products = scraper.scrape(max_pages=1)

    assert browser.opened
    assert len(products) == len(cards)
    assert products[0].country == "Франция"
    assert storage.load_ids() == {str(card["itemId"]) for card in cards}


class FakeBrowserNoDetails(FakeBrowser):
    def fetch_details(
        self, products, concurrency=8, on_batch=None, log=None, on_item=None
    ):
        self.detail_calls += 1
        results = [(product, None) for product in products]
        if on_item:
            for product, detail in results:
                on_item(product, detail)
        return results


def test_scrape_skips_missing_details(tmp_path: Path) -> None:
    browser = FakeBrowserNoDetails(load_cards(), load_detail())
    storage = ProgressStorage(tmp_path / "products.jsonl")
    scraper = GoldAppleScraper(browser, storage, log=lambda *args: None)

    products = scraper.scrape(max_pages=1)

    assert products == []
    assert storage.load_ids() == set()


def test_scrape_saves_cards_to_cache(tmp_path: Path) -> None:
    cards = load_cards()
    browser = FakeBrowser(cards, load_detail())
    storage = ProgressStorage(tmp_path / "products.jsonl")
    cache = CardCache(tmp_path / "cards.jsonl")
    scraper = GoldAppleScraper(
        browser, storage, log=lambda *args: None, card_cache=cache
    )

    scraper.scrape(max_pages=1)

    assert len(cache.load()) == len(cards)


def test_scrape_uses_cache_without_fetching(tmp_path: Path) -> None:
    cards = load_cards()
    browser = FakeBrowser(cards, load_detail())
    storage = ProgressStorage(tmp_path / "products.jsonl")
    cache = CardCache(tmp_path / "cards.jsonl")
    cache.save(cards)
    cache.mark_completed("1000000057")
    scraper = GoldAppleScraper(
        browser, storage, log=lambda *args: None, card_cache=cache
    )

    products = scraper.scrape(max_pages=1)

    assert browser.subcategory_calls == 1
    assert len(products) == len(cards)


def test_scrape_skips_known_products(tmp_path: Path) -> None:
    cards = load_cards()
    browser = FakeBrowser(cards, load_detail())
    storage = ProgressStorage(tmp_path / "products.jsonl")
    scraper = GoldAppleScraper(browser, storage, log=lambda *args: None)

    scraper.scrape(max_pages=1)
    first_calls = browser.detail_calls
    scraper.scrape(max_pages=1)

    assert browser.detail_calls == first_calls
