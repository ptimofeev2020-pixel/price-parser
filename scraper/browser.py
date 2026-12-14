import json
import math
import time
from dataclasses import dataclass

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.options import Options
from urllib3.exceptions import ReadTimeoutError

CATALOG_URL = "https://goldapple.ru/parfjumerija"
CATEGORY_ID = "1000000007"
CITY_ID = "0c5b2444-70a0-4932-980c-b4dc0d3f02b5"
REGION_ID = CITY_ID
CARDS_PATH = "/front/api/catalog/cards-list?locale=ru"
CATEGORY_META_PATH = (
    "/web/api/v3/catalog/category?locale=ru"
    f"&categoryId={CATEGORY_ID}"
)
REDIRECT_PATH = "/web/api/v3/catalog/redirect?locale=ru"
DETAIL_PATH = (
    "/front/api/catalog/product-card/base/v3?locale=ru"
    f"&cityId={CITY_ID}&regionId={REGION_ID}&itemId={{item_id}}"
)

BODY_SCRIPT = "return document.body.innerText"
SCRIPT_TIMEOUT = 300

FETCH_SCRIPT = """
(async () => {
  const done = arguments[arguments.length - 1];
  const requests = arguments[0];
  const concurrency = arguments[1];
  const delay = arguments[2];
  let index = 0;
  const results = new Array(requests.length);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  async function worker() {
    while (index < requests.length) {
      const i = index++;
      const request = requests[i];
      try {
        const headers = window.gib.getOTTHeaders({
          url: request.path, method: request.method
        });
        if (request.path.indexOf('/web/api') === 0) {
          headers['plaid-platform'] = 'web';
          headers['plaid-version'] = '1.0.0';
          headers['plaid-store-id'] = 'ru';
          headers['plaid-city-id'] = request.city;
          headers['plaid-region-id'] = request.city;
          headers['plaid-language-id'] = 'ru_RU';
        }
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 20000);
        const options = {
          method: request.method,
          credentials: 'include',
          signal: controller.signal,
          headers: Object.assign({}, headers),
        };
        if (request.payload) {
          options.headers['Content-Type'] = 'application/json';
          options.body = JSON.stringify(request.payload);
        }
        const response = await fetch(request.path, options);
        clearTimeout(timer);
        results[i] = {status: response.status, text: await response.text()};
      } catch (error) {
        results[i] = {status: 0, text: String(error)};
      }
      if (delay) await sleep(delay);
    }
  }

  await Promise.all(
    Array.from({length: Math.min(concurrency, requests.length)}, worker)
  );
  done(results);
})();
"""


@dataclass
class FetchResult:
    status: int
    text: str


class GoldAppleBrowser:
    def __init__(
        self,
        headless: bool = False,
        timeout: int = 90,
        session_limit: int = 250,
        delay: float = 0.6,
    ) -> None:
        options = Options()
        options.add_experimental_option(
            "excludeSwitches", ["enable-automation"]
        )
        options.add_experimental_option("useAutomationExtension", False)
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--window-size=1366,900")
        options.add_argument("--lang=ru-RU")
        if headless:
            options.add_argument("--headless=new")

        self.driver = webdriver.Chrome(options=options)
        self.driver.set_script_timeout(SCRIPT_TIMEOUT)
        script = (
            "Object.defineProperty(navigator,'webdriver',"
            "{get:()=>undefined})"
        )
        self.driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument", {"source": script}
        )
        self.timeout = timeout
        self.session_limit = session_limit
        self.delay = delay
        self.requests_done = 0

    def open_catalog(self) -> None:
        self.driver.get(CATALOG_URL)
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            time.sleep(1)
            title = self.driver.title.lower()
            body = self.driver.execute_script(BODY_SCRIPT) or ""
            if "checking device" not in title and len(body) > 2000:
                self.requests_done = 0
                return
        raise RuntimeError("Не удалось пройти анти-бот проверку Gold Apple")

    def refresh_session(self, attempts: int = 3) -> None:
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                self.open_catalog()
                return
            except RuntimeError as error:
                last_error = error
                time.sleep(20 * (attempt + 1))
        raise RuntimeError(f"Не удалось обновить сессию: {last_error}")

    def close(self) -> None:
        self.driver.quit()

    def _raw_fetch(
        self, requests: list[dict], concurrency: int
    ) -> list[FetchResult]:
        prepared = [
            {**request, "city": CITY_ID}
            for request in requests
        ]
        try:
            raw = self.driver.execute_async_script(
                FETCH_SCRIPT, prepared, concurrency, int(self.delay * 1000)
            )
        except (WebDriverException, ReadTimeoutError):
            return [FetchResult(status=0, text="") for _ in requests]
        return [
            FetchResult(status=item["status"], text=item["text"])
            for item in raw
        ]

    def _fetch_many(
        self,
        requests: list[dict],
        concurrency: int = 2,
        retries: int = 3,
        log=None,
    ) -> list[FetchResult]:
        results: list[FetchResult | None] = [None] * len(requests)
        pending = list(enumerate(requests))

        for attempt in range(retries + 1):
            if not pending:
                break

            failed: list[tuple[int, dict]] = []
            step = max(1, self.session_limit)
            for start in range(0, len(pending), step):
                chunk = pending[start:start + step]
                responses = self._raw_fetch(
                    [request for _, request in chunk], concurrency
                )
                self.requests_done += len(chunk)

                for (index, request), response in zip(chunk, responses):
                    if response.status == 200:
                        results[index] = response
                    else:
                        failed.append((index, request))

                if self.requests_done >= self.session_limit:
                    if log:
                        log("  обновляю сессию анти-бота...")
                    time.sleep(2)
                    self.refresh_session()

            pending = failed
            if pending and attempt < retries:
                if log:
                    log(f"  ошибок: {len(pending)}, повторная попытка...")
                time.sleep(15 * (attempt + 1))
                try:
                    self.refresh_session()
                except RuntimeError as error:
                    if log:
                        log(f"  не удалось обновить сессию: {error}")

        return [
            result or FetchResult(status=0, text="")
            for result in results
        ]

    def fetch_subcategories(self, log=None) -> list[dict]:
        result = self._fetch_many(
            [{"path": CATEGORY_META_PATH, "method": "GET"}], 1, log=log
        )[0]
        payload = self._parse_json(result)
        if not payload:
            raise RuntimeError(
                f"Не удалось получить категории: {result.status}"
            )

        bubbles = [
            bubble
            for bubble in payload.get("bubbles") or []
            if bubble.get("link")
        ]
        requests = [
            {
                "path": REDIRECT_PATH,
                "method": "POST",
                "payload": {"url": bubble["link"]},
            }
            for bubble in bubbles
        ]
        responses = self._fetch_many(requests, 1, log=log)

        subcategories = []
        for bubble, response in zip(bubbles, responses):
            data = self._parse_json(response)
            if data and data.get("entityId"):
                subcategories.append(
                    {"title": bubble["title"], "id": str(data["entityId"])}
                )
        return subcategories

    def fetch_category_cards(
        self,
        category_id: str,
        max_pages: int | None = None,
        on_batch=None,
        log=None,
    ) -> list[dict]:
        request = {
            "path": CARDS_PATH,
            "method": "POST",
            "payload": {
                "categoryId": category_id,
                "pageNumber": 1,
                "pageSize": 24,
                "filters": [],
                "mode": "dynamic",
                "cityId": CITY_ID,
                "cityDistrict": None,
                "geoPolygons": [],
                "regionId": REGION_ID,
            },
        }
        first = self._fetch_many([request], 1, log=log)[0]
        payload = self._parse_json(first)
        if payload is None:
            raise RuntimeError(f"Не удалось получить товары: {first.status}")

        data = payload["data"]
        total = data["productCount"]
        per_page = len(data["cards"]) or 20
        pages = max(1, math.ceil(total / per_page))
        if max_pages is not None:
            pages = min(pages, max_pages)

        cards = [
            card["product"]
            for card in data["cards"]
            if card.get("product")
        ]
        if on_batch:
            on_batch(1, pages, len(cards))

        for number in range(2, pages + 1):
            request["payload"]["pageNumber"] = number
            result = self._fetch_many([request], 1, log=log)[0]
            payload = self._parse_json(result)
            if payload:
                cards.extend(
                    card["product"]
                    for card in payload["data"]["cards"]
                    if card.get("product")
                )
            if on_batch:
                on_batch(number, pages, len(cards))

        return cards

    def fetch_details(
        self,
        products: list[dict],
        concurrency: int = 2,
        on_batch=None,
        log=None,
        on_item=None,
        batch_size: int = 50,
    ) -> list[tuple[dict, dict | None]]:
        results: list[tuple[dict, dict | None]] = []

        for start in range(0, len(products), batch_size):
            batch = products[start:start + batch_size]
            requests = [
                {
                    "path": DETAIL_PATH.format(item_id=item["itemId"]),
                    "method": "GET",
                }
                for item in batch
            ]
            responses = self._fetch_many(requests, concurrency, log=log)
            for item, response in zip(batch, responses):
                payload = self._parse_json(response)
                detail = payload["data"] if payload else None
                results.append((item, detail))
                if on_item:
                    on_item(item, detail)
            if on_batch:
                on_batch(min(start + batch_size, len(products)), len(products))

        return results

    @staticmethod
    def _parse_json(result: FetchResult) -> dict | None:
        if result.status != 200:
            return None
        try:
            return json.loads(result.text)
        except (ValueError, TypeError):
            return None
