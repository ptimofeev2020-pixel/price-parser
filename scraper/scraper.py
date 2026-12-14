from .browser import GoldAppleBrowser
from .models import Product
from .parser import build_product
from .storage import CardCache, ProgressStorage


class GoldAppleScraper:
    def __init__(
        self,
        browser: GoldAppleBrowser,
        storage: ProgressStorage,
        concurrency: int = 8,
        log=print,
        card_cache: CardCache | None = None,
    ) -> None:
        self.browser = browser
        self.storage = storage
        self.concurrency = concurrency
        self.log = log
        self.card_cache = card_cache

    def _fetch_all_cards(self, max_pages: int | None) -> dict[str, dict]:
        subcategories = self.browser.fetch_subcategories(log=self.log)
        self.log(f"Подкатегорий: {len(subcategories)}")

        cards_by_id: dict[str, dict] = {}
        completed = (
            self.card_cache.load_completed() if self.card_cache else set()
        )
        for number, subcategory in enumerate(subcategories, start=1):
            if subcategory["id"] in completed:
                self.log(
                    f"Список {number}/{len(subcategories)}: "
                    f"{subcategory['title']} — уже собран"
                )
                continue
            self.log(
                f"Список {number}/{len(subcategories)}: {subcategory['title']}"
            )
            cards = self.browser.fetch_category_cards(
                subcategory["id"],
                max_pages=max_pages,
                on_batch=lambda page, pages, count: self.log(
                    f"  страница {page}/{pages}, всего {count}"
                ),
                log=self.log,
            )
            for card in cards:
                cards_by_id.setdefault(str(card["itemId"]), card)
            if self.card_cache:
                self.card_cache.append(cards)
                self.card_cache.mark_completed(subcategory["id"])
            self.log(f"  уникальных товаров: {len(cards_by_id)}")
        return cards_by_id

    def scrape(self, max_pages: int | None = None) -> list[Product]:
        self.log("Открываю каталог Gold Apple...")
        self.browser.open_catalog()

        cards_by_id: dict[str, dict] = {}
        cached = self.card_cache.load() if self.card_cache else []
        if cached:
            self.log(f"В кэше карточек: {len(cached)}")
            cards_by_id = {str(card["itemId"]): card for card in cached}

        fetched = self._fetch_all_cards(max_pages)
        for item_id, card in fetched.items():
            cards_by_id.setdefault(item_id, card)

        known = self.storage.load_ids()
        new_cards = [
            card
            for item_id, card in cards_by_id.items()
            if item_id not in known
        ]
        self.log(f"Новых товаров для загрузки: {len(new_cards)}")

        if new_cards:
            self.browser.fetch_details(
                new_cards,
                concurrency=self.concurrency,
                on_batch=lambda done, total: self.log(
                    f"  детали: {done}/{total}"
                ),
                log=self.log,
                on_item=self._save_detail,
            )

        return self.storage.load()

    def _save_detail(self, card: dict, detail: dict | None) -> None:
        if not detail:
            return
        product = build_product(card, detail)
        self.storage.append(product, str(card["itemId"]))
