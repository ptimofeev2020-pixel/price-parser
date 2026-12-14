import csv
import json
from pathlib import Path

from .models import Product

CSV_HEADER = [
    "Ссылка",
    "Наименование",
    "Цена",
    "Рейтинг",
    "Описание",
    "Применение",
    "Страна-производитель",
]


def save_csv(products: list[Product], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(CSV_HEADER)
        for product in products:
            writer.writerow(product.to_row())

    return path


class CardCache:
    def __init__(
        self, path: str | Path, state_path: str | Path | None = None
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path = (
            Path(state_path)
            if state_path
            else self.path.with_name("cards_state.json")
        )

    def load_completed(self) -> set[str]:
        if not self.state_path.exists():
            return set()
        try:
            return set(json.loads(self.state_path.read_text(encoding="utf-8")))
        except (ValueError, OSError):
            return set()

    def mark_completed(self, category_id: str) -> None:
        completed = self.load_completed()
        completed.add(str(category_id))
        self.state_path.write_text(
            json.dumps(sorted(completed), ensure_ascii=False), encoding="utf-8"
        )

    def load(self) -> list[dict]:
        if not self.path.exists():
            return []
        cards = []
        with self.path.open(encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if line:
                    cards.append(json.loads(line))
        return cards

    def save(self, cards: list[dict]) -> None:
        with self.path.open("w", encoding="utf-8") as file:
            for card in cards:
                file.write(json.dumps(card, ensure_ascii=False) + "\n")

    def append(self, cards: list[dict]) -> None:
        with self.path.open("a", encoding="utf-8") as file:
            for card in cards:
                file.write(json.dumps(card, ensure_ascii=False) + "\n")


class ProgressStorage:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> list[Product]:
        if not self.path.exists():
            return []

        products: list[Product] = []
        with self.path.open(encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                fields = {
                    key: value
                    for key, value in data.items()
                    if key in Product.__dataclass_fields__
                }
                products.append(Product(**fields))
        return products

    def load_ids(self) -> set[str]:
        ids: set[str] = set()
        if not self.path.exists():
            return ids

        with self.path.open(encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                ids.add(str(data.get("item_id", "")))
        return ids

    def append(self, product: Product, item_id: str) -> None:
        data = {**product.__dict__, "item_id": item_id}
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(data, ensure_ascii=False) + "\n")
