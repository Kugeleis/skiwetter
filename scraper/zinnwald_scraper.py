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
    def _extract_labeled_value(lines: list[str], labels: tuple[str, ...]) -> str | None:
        """Find a value in the line immediately following one of the labels."""
        normalized_lines = [re.sub(r"\s+", " ", line).strip() for line in lines]
        for index, line in enumerate(normalized_lines):
            normalized_line = line.casefold()
            if any(label.casefold() in normalized_line for label in labels):
                if ":" in line:
                    inline = line.split(":", 1)[1].strip()
                    if inline:
                        return ZinnwaldScraper._clean_value(inline)
                if index + 1 < len(normalized_lines):
                    return ZinnwaldScraper._clean_value(normalized_lines[index + 1])
        return None

    @staticmethod
    def _extract_between_label(lines: list[str], pattern: str) -> str | None:
        """Extract a unit-bearing value following a label pattern."""
        text = "\n".join(lines)
        match = re.search(pattern, text, flags=re.IGNORECASE)
        return ZinnwaldScraper._clean_value(match.group(1)) if match else None

    def extract_weather_data(self, html: str) -> dict[str, Any] | None:
        """Extract the supported weather fields from Zinnwald HTML."""
        soup = BeautifulSoup(html, "html.parser")
        for element in soup(["script", "style", "noscript"]):
            element.decompose()

        lines = [line for line in soup.get_text("\n").splitlines() if line.strip()]

        temperature = self._extract_between_label(
            lines,
            r"Temperatur(?:\s*:|\s)\s*(-?\d+(?:[.,]\d+)?\s*°\s*C)",
        )
        weather_condition = self._extract_labeled_value(
            lines,
            ("Wetterlage",),
        )
        snow_depth = self._extract_between_label(
            lines,
            r"(?:Schneeh(?:ö|oe)he|Neuschnee|Schneedecke)\s*:?\s*(\d+(?:[.,]\d+)?\s*(?:cm|m))",
        )
        snow_type = self._extract_labeled_value(
            lines,
            ("Schneeart", "Schneequalität"),
        )
        last_snowfall = self._extract_labeled_value(
            lines,
            ("letzter Schneefall", "Letzter Schnee"),
        )
        observed_at = self._extract_labeled_value(
            lines,
            ("Messzeit", "Aktualisiert", "Stand"),
        )

        if not any(
            (
                temperature,
                weather_condition,
                snow_depth,
                snow_type,
                last_snowfall,
                observed_at,
            )
        ):
            logger.error("Zinnwald page did not contain recognizable weather fields")
            return None

        data: dict[str, Any] = {
            "source": self.SOURCE_URL,
            "observed_at": observed_at,
            "fetched_at": datetime.now(UTC).isoformat(),
            "temperature": temperature,
            "weather_condition": weather_condition,
            "snow_depth": snow_depth,
            "snow_type": snow_type,
            "last_snowfall": last_snowfall,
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
