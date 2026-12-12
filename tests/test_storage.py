from pathlib import Path

from scraper.models import Product
from scraper.storage import CardCache, CSV_HEADER, ProgressStorage, save_csv


def make_product() -> Product:
    return Product(
        url="https://goldapple.ru/1-test",
        name="Brand test",
        price=1234.5,
        rating=4.5,
        description="Описание",
        usage="Применение",
        country="Франция",
    )


def test_save_csv(tmp_path: Path) -> None:
    path = save_csv([make_product()], tmp_path / "out.csv")
    lines = path.read_text(encoding="utf-8-sig").splitlines()

    assert lines[0] == ";".join(CSV_HEADER)
    assert "https://goldapple.ru/1-test" in lines[1]
    assert lines[1].split(";")[2:4] == ["1234,50", "4,5"]
    assert "Франция" in lines[1]


def test_progress_storage(tmp_path: Path) -> None:
    storage = ProgressStorage(tmp_path / "products.jsonl")
    assert storage.load() == []
    assert storage.load_ids() == set()

    storage.append(make_product(), "123")

    products = storage.load()
    assert len(products) == 1
    assert products[0].name == "Brand test"
    assert storage.load_ids() == {"123"}


def test_progress_storage_skips_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "products.jsonl"
    path.write_text("\n\n", encoding="utf-8")
    storage = ProgressStorage(path)

    assert storage.load() == []
    assert storage.load_ids() == set()


def test_card_cache(tmp_path: Path) -> None:
    cache = CardCache(tmp_path / "cards.jsonl")
    assert cache.load() == []
    assert cache.load_completed() == set()

    cards = [{"itemId": "1", "name": "A"}, {"itemId": "2", "name": "B"}]
    cache.save(cards)
    cache.mark_completed("1000000057")

    assert cache.load() == cards
    assert cache.load_completed() == {"1000000057"}


def test_card_cache_broken_state(tmp_path: Path) -> None:
    cache = CardCache(tmp_path / "cards.jsonl")
    cache.state_path.write_text("не json", encoding="utf-8")
    assert cache.load_completed() == set()


def test_csv_row_without_rating() -> None:
    product = make_product()
    product.rating = None
    product.price = 990.0
    assert product.to_row()[2:4] == ["990,00", ""]
