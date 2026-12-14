import json
from pathlib import Path

import pytest

from scraper.parser import (
    build_product,
    clean_html,
    extract_article,
    extract_country,
    extract_description,
    extract_usage,
    find_section,
    parse_price,
    parse_rating,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def cards() -> list[dict]:
    text = (FIXTURES / "cards_page.json").read_text(encoding="utf-8")
    data = json.loads(text)
    return data["data"]["cards"]


@pytest.fixture(scope="module")
def detail() -> dict:
    data = json.loads((FIXTURES / "detail.json").read_text(encoding="utf-8"))
    return data["data"]


def test_clean_html() -> None:
    assert clean_html("<p>Привет&nbsp; <b>мир</b></p>") == "Привет мир"


def test_clean_html_empty() -> None:
    assert clean_html("") == ""


def test_find_section(detail: dict) -> None:
    content = find_section(detail, ("описание",))
    assert content.startswith("<p>")
    assert "аромат" in content.lower()


def test_find_section_missing(detail: dict) -> None:
    assert find_section(detail, ("несуществующая секция",)) == ""


def test_parse_price(cards: list[dict]) -> None:
    card = cards[0]["product"]
    assert parse_price(card) == 20250.0


def test_parse_price_regular_fallback() -> None:
    card = {"price": {"regular": {"amount": 1000, "denominator": 2}}}
    assert parse_price(card) == 500.0


def test_parse_rating(cards: list[dict]) -> None:
    card = cards[0]["product"]
    assert parse_rating(card) == 5.0


def test_parse_rating_missing() -> None:
    assert parse_rating({"reviews": {}}) is None


def test_extract_description(detail: dict) -> None:
    description = extract_description(detail)
    assert "роза" in description.lower()
    assert "<p>" not in description


def test_extract_usage(detail: dict) -> None:
    usage = extract_usage(detail)
    assert "Нанесите" in usage


def test_extract_country(detail: dict) -> None:
    assert extract_country(detail) == "Франция"


def test_extract_country_missing() -> None:
    assert extract_country({}) == ""


def test_extract_article(detail: dict) -> None:
    assert extract_article(detail) == "19000551469"


def test_extract_article_fallback() -> None:
    assert extract_article({"itemId": "12345"}) == "12345"


def test_build_product(cards: list[dict], detail: dict) -> None:
    product = build_product(cards[0]["product"], detail)

    assert product.url.startswith("https://goldapple.ru/")
    assert product.name == "La Sultane de Saba rose"
    assert product.price == 20250.0
    assert product.rating == 5.0
    assert "роза" in product.description.lower()
    assert "Нанесите" in product.usage
    assert product.country == "Франция"


def test_build_product_relative_url() -> None:
    card = {
        "itemId": "1",
        "name": "test",
        "brand": "Brand",
        "url": "/1-test",
        "price": {"actual": {"amount": 100, "denominator": 1}},
        "reviews": {"rating": 4.5},
    }
    product = build_product(card, {})
    assert product.url == "https://goldapple.ru/1-test"
    assert product.name == "Brand test"
