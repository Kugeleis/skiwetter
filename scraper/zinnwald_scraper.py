import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from common.helpers import get_data_file_path

logger = logging.getLogger(__name__)


class ZinnwaldScraper:
    """Fetch and normalize weather data published by Zinnwald."""

    SOURCE_URL = "https://zinnwald.de/skiwetter/"
    REQUEST_TIMEOUT_SECONDS = 20
    MIN_LABEL_VALUE_CELLS = 2

    def __init__(self, data_file: Path | str | None = None) -> None:
        """Initialize the Zinnwald scraper."""
        self.data_file = Path(data_file or get_data_file_path("zinnwald_weather.json"))

    def fetch_html(self) -> str:
        """Fetch the Zinnwald ski-weather page."""
        response = requests.get(
            self.SOURCE_URL,
            headers={"User-Agent": "skiwetter-data-collector/1.0"},
            timeout=self.REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response.text

    @staticmethod
    def _clean_value(value: str | None) -> str | None:
        """Normalize whitespace and return None for empty values."""
        if value is None:
            return None
        cleaned = re.sub(r"\s+", " ", value).strip(" \t\r\n:")
        return cleaned or None

    @staticmethod
    def _normalize_label(label: str) -> str:
        """Normalize a displayed field label for matching."""
        return "".join(character for character in label.casefold() if character.isalnum())

    def extract_weather_data(self, html: str) -> dict[str, Any] | None:
        """Extract the supported weather fields from Zinnwald HTML."""
        soup = BeautifulSoup(html, "html.parser")
        for element in soup(["script", "style", "noscript"]):
            element.decompose()

        labels = {
            "date_time": {"datum/uhrzeit", "datum uhrzeit"},
            "weather_condition": {"wetterlage"},
            "temperature": {"temperatur", "temperatur (in °c)", "temperatur in °c"},
            "snow_conditions": {"schneeverhältnisse", "schneeverhaeltnisse"},
            "snow_depth": {"schneehöhe", "schneehoehe"},
            "trail_conditions": {"loipenbeschaffenheit"},
            "notes": {"anmerkungen"},
        }
        label_to_field = {self._normalize_label(alias): field for field, aliases in labels.items() for alias in aliases}
        extracted: dict[str, str | None] = dict.fromkeys(labels)
        table_fields: set[str] = set()

        for row in soup.find_all("tr"):
            cells = [
                self._clean_value(cell.get_text(" ", strip=True))
                for cell in row.find_all(["th", "td"], recursive=False)
            ]
            if len(cells) < self.MIN_LABEL_VALUE_CELLS or cells[0] is None:
                continue
            field = label_to_field.get(self._normalize_label(cells[0]))
            if field:
                table_fields.add(field)
                if cells[1]:
                    extracted[field] = cells[1]

        # Some versions of the page may render label/value pairs without table rows.
        lines = [self._clean_value(line) for line in soup.get_text("\n").splitlines()]
        lines = [line for line in lines if line]
        for index, line in enumerate(lines):
            field = label_to_field.get(self._normalize_label(line))
            if field and field not in table_fields and extracted[field] is None and index + 1 < len(lines):
                next_line = lines[index + 1]
                next_label = next_line.split(":", maxsplit=1)[0]
                if self._normalize_label(next_label) not in label_to_field:
                    extracted[field] = next_line
                continue

            if ":" in line:
                label, value = line.split(":", maxsplit=1)
                field = label_to_field.get(self._normalize_label(label))
                if field and field not in table_fields and extracted[field] is None:
                    extracted[field] = self._clean_value(value)

        temperature = extracted["temperature"]
        if temperature and re.fullmatch(r"-?\d+(?:[.,]\d+)?", temperature):
            extracted["temperature"] = f"{temperature} °C"

        if not any(extracted.values()):
            logger.error("Zinnwald page did not contain recognizable weather fields")
            return None

        data: dict[str, Any] = {
            "source": self.SOURCE_URL,
            **extracted,
            "fetched_at": datetime.now(UTC).isoformat(),
        }
        return data

    def save_data(self, data: dict[str, Any]) -> None:
        """Atomically save validated Zinnwald weather data."""
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        temporary_file = self.data_file.with_suffix(f"{self.data_file.suffix}.tmp")
        with temporary_file.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
        os.replace(temporary_file, self.data_file)
        logger.info("Zinnwald data saved successfully")

    def run(self) -> bool:
        """Fetch and save Zinnwald weather data, preserving good prior data."""
        try:
            html = self.fetch_html()
            data = self.extract_weather_data(html)
            if data is None:
                return False
            self.save_data(data)
            return True
        except requests.RequestException as exc:
            logger.warning("Could not fetch Zinnwald weather data: %s", exc)
            return False
        except Exception as exc:
            logger.exception("Unexpected Zinnwald scraper error: %s", exc)
            return False


if __name__ == "__main__":
    ZinnwaldScraper().run()
