from dataclasses import dataclass

DECIMAL_SEPARATOR = ","


@dataclass
class Product:
    url: str
    name: str
    price: float
    rating: float | None
    description: str
    usage: str
    country: str

    def to_row(self) -> list[str]:
        rating = "" if self.rating is None else f"{self.rating:g}"
        return [
            self.url,
            self.name,
            f"{self.price:.2f}".replace(".", DECIMAL_SEPARATOR),
            rating.replace(".", DECIMAL_SEPARATOR),
            self.description,
            self.usage,
            self.country,
        ]
