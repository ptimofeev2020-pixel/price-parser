import json

import pytest
from selenium.common.exceptions import TimeoutException

from scraper import browser as browser_module
from scraper.browser import (
    CARDS_PATH,
    CATEGORY_META_PATH,
    REDIRECT_PATH,
    FetchResult,
    GoldAppleBrowser,
)


class FakeDriver:
    def __init__(self, handler=None) -> None:
        self.title = "Золотое Яблоко"
        self.body = "x" * 3000
        self.handler = handler or (lambda request: (200, "{}"))
        self.cdp_calls = []
        self.batches = []
        self.opened_urls = []
        self.closed = False

    def set_script_timeout(self, seconds) -> None:
        self.script_timeout = seconds

    def execute_cdp_cmd(self, command, params) -> None:
        self.cdp_calls.append((command, params))

    def get(self, url) -> None:
        self.opened_urls.append(url)

    def execute_script(self, script):
        return self.body

    def execute_async_script(self, script, requests, concurrency, delay):
        self.batches.append((requests, concurrency, delay))
        results = []
        for request in requests:
            status, text = self.handler(request)
            results.append({"status": status, "text": text})
        return results

    def quit(self) -> None:
        self.closed = True


@pytest.fixture
def make_browser(monkeypatch):
    created = {}

    def factory(handler=None, **kwargs):
        driver = FakeDriver(handler)

        def fake_chrome(options):
            created["options"] = options
            return driver

        monkeypatch.setattr(browser_module.webdriver, "Chrome", fake_chrome)
        monkeypatch.setattr(browser_module.time, "sleep", lambda seconds: None)
        instance = GoldAppleBrowser(**kwargs)
        created["driver"] = driver
        return instance, driver

    factory.created = created
    return factory


def cards_payload(total: int, count: int, start: int = 0) -> str:
    cards = [
        {"product": {"itemId": str(start + number)}}
        for number in range(count)
    ]
    cards.append({"banner": True})
    return json.dumps({"data": {"productCount": total, "cards": cards}})


def test_init_configures_driver(make_browser) -> None:
    instance, driver = make_browser(headless=True, delay=0.2)
    arguments = make_browser.created["options"].arguments
    assert "--headless=new" in arguments
    assert "--lang=ru-RU" in arguments
    assert driver.cdp_calls[0][0] == "Page.addScriptToEvaluateOnNewDocument"
    assert instance.delay == 0.2
    assert driver.script_timeout == browser_module.SCRIPT_TIMEOUT


def test_init_without_headless(make_browser) -> None:
    make_browser()
    assert "--headless=new" not in make_browser.created["options"].arguments


def test_open_catalog_passes_check(make_browser) -> None:
    instance, driver = make_browser()
    instance.requests_done = 10
    instance.open_catalog()
    assert driver.opened_urls == [browser_module.CATALOG_URL]
    assert instance.requests_done == 0


def test_open_catalog_raises_when_check_not_passed(make_browser) -> None:
    instance, driver = make_browser(timeout=0)
    with pytest.raises(RuntimeError):
        instance.open_catalog()


def test_open_catalog_waits_while_checking(make_browser, monkeypatch) -> None:
    instance, driver = make_browser(timeout=5)
    driver.title = "Checking device..."
    moments = iter([0, 1, 2, 3, 4, 5, 6, 7])
    monkeypatch.setattr(browser_module.time, "time", lambda: next(moments))
    with pytest.raises(RuntimeError):
        instance.open_catalog()


def test_refresh_session_succeeds(make_browser) -> None:
    instance, driver = make_browser()
    instance.refresh_session()
    assert len(driver.opened_urls) == 1


def test_refresh_session_gives_up(make_browser) -> None:
    instance, driver = make_browser(timeout=0)
    with pytest.raises(RuntimeError, match="обновить сессию"):
        instance.refresh_session(attempts=2)
    assert len(driver.opened_urls) == 2


def test_close_quits_driver(make_browser) -> None:
    instance, driver = make_browser()
    instance.close()
    assert driver.closed


def test_raw_fetch_passes_city_and_delay(make_browser) -> None:
    instance, driver = make_browser(delay=0.5)
    results = instance._raw_fetch([{"path": "/a", "method": "GET"}], 3)
    requests, concurrency, delay = driver.batches[0]
    assert requests[0]["city"] == browser_module.CITY_ID
    assert concurrency == 3
    assert delay == 500
    assert results == [FetchResult(status=200, text="{}")]


def test_fetch_many_retries_failed_requests(make_browser) -> None:
    calls = {"count": 0}

    def handler(request):
        calls["count"] += 1
        if request["path"] == "/bad" and calls["count"] < 4:
            return 403, ""
        return 200, "ok"

    instance, driver = make_browser(handler, session_limit=1)
    messages = []
    results = instance._fetch_many(
        [{"path": "/good"}, {"path": "/bad"}], log=messages.append
    )
    assert [result.status for result in results] == [200, 200]
    assert any("повторная попытка" in message for message in messages)
    assert any("обновляю сессию" in message for message in messages)


def test_fetch_many_returns_empty_result_after_retries(make_browser) -> None:
    instance, driver = make_browser(lambda request: (500, ""))
    driver.title = "checking device"
    instance.timeout = 0
    messages = []
    results = instance._fetch_many(
        [{"path": "/x"}], retries=1, log=messages.append
    )
    assert results == [FetchResult(status=0, text="")]
    assert any("не удалось обновить" in message for message in messages)


def test_fetch_many_without_log(make_browser) -> None:
    instance, driver = make_browser(lambda request: (404, ""))
    results = instance._fetch_many([{"path": "/x"}], retries=1)
    assert results[0].status == 0


def test_fetch_subcategories(make_browser) -> None:
    meta = {
        "bubbles": [
            {"title": "женские ароматы", "link": "/women"},
            {"title": "без ссылки"},
            {"title": "мужские ароматы", "link": "/men"},
        ]
    }

    def handler(request):
        if request["path"] == CATEGORY_META_PATH:
            return 200, json.dumps(meta)
        if request["path"] == REDIRECT_PATH:
            if request["payload"]["url"] == "/women":
                return 200, json.dumps({"entityId": 101})
            return 200, json.dumps({})
        return 404, ""

    instance, driver = make_browser(handler)
    assert instance.fetch_subcategories() == [
        {"title": "женские ароматы", "id": "101"}
    ]


def test_fetch_subcategories_raises_on_error(make_browser) -> None:
    instance, driver = make_browser(lambda request: (403, ""))
    with pytest.raises(RuntimeError, match="категории"):
        instance.fetch_subcategories()


def test_fetch_category_cards_reads_all_pages(make_browser) -> None:
    pages = {
        1: (200, cards_payload(7, 2, 0)),
        2: (200, cards_payload(7, 2, 2)),
        3: (500, ""),
    }

    def handler(request):
        assert request["path"] == CARDS_PATH
        return pages[request["payload"]["pageNumber"]]

    instance, driver = make_browser(handler)
    batches = []
    cards = instance.fetch_category_cards(
        "101", on_batch=lambda page, total, count: batches.append(page)
    )
    assert [card["itemId"] for card in cards] == ["0", "1", "2", "3"]
    assert batches == [1, 2, 3]


def test_fetch_category_cards_respects_max_pages(make_browser) -> None:
    instance, driver = make_browser(
        lambda request: (200, cards_payload(50, 2))
    )
    cards = instance.fetch_category_cards("101", max_pages=2)
    assert len(cards) == 4


def test_fetch_category_cards_empty_category(make_browser) -> None:
    instance, driver = make_browser(lambda request: (200, cards_payload(0, 0)))
    assert instance.fetch_category_cards("101") == []


def test_fetch_category_cards_raises_on_error(make_browser) -> None:
    instance, driver = make_browser(lambda request: (403, ""))
    with pytest.raises(RuntimeError, match="товары"):
        instance.fetch_category_cards("101")


def test_fetch_details(make_browser) -> None:
    def handler(request):
        if "itemId=2" in request["path"]:
            return 404, ""
        return 200, json.dumps({"data": {"name": "аромат"}})

    instance, driver = make_browser(handler)
    saved = []
    progress = []
    results = instance.fetch_details(
        [{"itemId": 1}, {"itemId": 2}],
        on_item=lambda item, detail: saved.append(detail),
        on_batch=lambda done, total: progress.append((done, total)),
    )
    assert saved == [{"name": "аромат"}, None]
    assert progress == [(2, 2)]
    assert results[0][1] == {"name": "аромат"}


def test_parse_json_handles_bad_text() -> None:
    assert GoldAppleBrowser._parse_json(FetchResult(200, "не json")) is None
    assert GoldAppleBrowser._parse_json(FetchResult(403, "{}")) is None
    parsed = GoldAppleBrowser._parse_json(FetchResult(200, '{"a": 1}'))
    assert parsed == {"a": 1}


def test_raw_fetch_survives_script_timeout(make_browser) -> None:
    instance, driver = make_browser()

    def broken(*args):
        raise TimeoutException("script timeout")

    driver.execute_async_script = broken
    results = instance._raw_fetch([{"path": "/a"}, {"path": "/b"}], 1)
    assert results == [FetchResult(status=0, text="")] * 2
