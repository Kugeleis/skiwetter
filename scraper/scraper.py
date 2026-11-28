import io
import json
import logging
import os
import shutil
import sys
from _io import BytesIO
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, TextIO

import pdfplumber
import requests
from bs4 import BeautifulSoup
from pdfplumber.page import Page
from requests.models import Response

from common.helpers import get_data_file_path

# Get the data directory using the common helper function.
# This ensures consistency between local and Docker environments.
data_dir = get_data_file_path().parent


def setup_logging(log_file: Path | str = data_dir / "scraper.log") -> logging.Logger:
    """Configure logging with both file and console handlers.

    Sets up a rotating file handler that limits log file size to 1MB
    and keeps 1 backup file. Also configures console output for Docker compatibility.

    Args:
        log_file: Path to the log file.

    Returns:
        Configured logger instance.
    """
    # Create logger
    logger: logging.Logger = logging.getLogger(__name__)
    logger.setLevel(logging.INFO)

    # Prevent duplicate handlers if function is called multiple times
    if logger.handlers:
        return logger

    # Create formatters
    formatter: logging.Formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")

    # File handler with rotation (1MB max size, 1 backup file)
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler: RotatingFileHandler = RotatingFileHandler(
        log_path,
        maxBytes=1024 * 1024,  # 1MB
        backupCount=1,
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    # Console handler for Docker/stdout
    console_handler: logging.StreamHandler[TextIO | Any] = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)

    # Add handlers to logger
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger


# Configure logging
logger: logging.Logger = setup_logging()


class SkiWeatherScraper:
    """Scrapes ski weather data from the Altenberg website PDF."""

    BASE_URL = "https://www.altenberg.de"
    TAGES_NEWS_URL = (
        "https://www.altenberg.de/de/p/-de-p-tages-news-zum-download-47003971-/tages-news-zum-download/47003971/"
    )

    def __init__(self, data_file: Path | str = data_dir / "weather.json"):
        """Initialize the scraper.

        Args:
            data_file: Path to save the extracted JSON data.
        """
        self.data_file: Path | str = data_file

    def fetch_pdf_url(self) -> str | None:
        """Fetches the URL of the daily PDF.

        Returns:
            The absolute URL of the PDF, or None if not found.
        """
        try:
            logger.info(f"Fetching page: {self.TAGES_NEWS_URL}")
            response: Response = requests.get(self.TAGES_NEWS_URL)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, "html.parser")

            for a in soup.find_all("a", href=True):
                text: str = a.text.strip()
                href: str = a["href"]

                # Check if the link text contains "Tages-News" and a date in the format DD.MM.YYYY
                if "Tages-News" in text and any(char.isdigit() for char in text):
                    # Further check if the href contains "media/download" or "r/"
                    if "media%2Fdownload" in href or "media/download" in href or "r/" in href:
                        link: str = href
                        if not link.startswith("http"):
                            link: str = self.BASE_URL + link
                        logger.info(f"Found PDF link: {link}")
                        return link

            logger.warning("PDF link not found.")
            return None
        except Exception as e:
            logger.error(f"Error fetching PDF URL: {e}")
            return None

    def download_pdf(self, url: str) -> io.BytesIO | None:
        """Downloads the PDF from the given URL.

        Args:
            url: The URL of the PDF.

        Returns:
            A BytesIO object containing the PDF data, or None on failure.
        """
        try:
            logger.info(f"Downloading PDF from: {url}")
            response: Response = requests.get(url)
            response.raise_for_status()
            return io.BytesIO(response.content)
        except Exception as e:
            logger.error(f"Error downloading PDF: {e}")
            return None

    def _format_date_iso(self, date_str: str) -> str | None:
        """Convert date from various German formats to YYYY-MM-DD format."""
        original_date_str = date_str  # for logging

        try:
            # First, try the simple DD.MM.YYYY format
            return datetime.strptime(date_str, "%d.%m.%Y").strftime("%Y-%m-%d")
        except ValueError:
            # If it fails, try the format with weekday and month name
            try:
                # Remove weekday: "Montag, 24. November 2025" -> "24. November 2025"
                if "," in date_str:
                    date_str = date_str.split(",")[1].strip()

                parts: list[str] = date_str.replace(".", "").split()  # -> ['24', 'November', '2025']
                EXPECTED_DATE_PARTS = 3
                if len(parts) != EXPECTED_DATE_PARTS:
                    raise ValueError("Date does not have 3 parts after splitting.")

                day = parts[0]
                month_str = parts[1]
                year = parts[2]

                month_map = {
                    "Januar": "01",
                    "Februar": "02",
                    "März": "03",
                    "April": "04",
                    "Mai": "05",
                    "Juni": "06",
                    "Juli": "07",
                    "August": "08",
                    "September": "09",
                    "Oktober": "10",
                    "November": "11",
                    "Dezember": "12",
                }

                month: str | None = month_map.get(month_str)
                if not month:
                    raise ValueError(f"Unknown month name: {month_str}")

                # Reconstruct to DD.MM.YYYY and parse again
                formatted_date_str = f"{day}.{month}.{year}"
                return datetime.strptime(formatted_date_str, "%d.%m.%Y").strftime("%Y-%m-%d")

            except Exception:
                logger.warning(f"Could not parse date: {original_date_str}")
                return None

    def _extract_from_cell(self, cell: str, idx: int, row: list[str | None], data: dict[str, str | None]) -> None:  # noqa: PLR0912, PLR0915
        """Helper to extract data from a single cell."""
        if "TAGES-NEWS" in cell:
            raw_date = cell.replace("TAGES-NEWS - ", "").strip()
            iso_date = self._format_date_iso(raw_date)
            if iso_date:
                data["date"] = iso_date

        if "Temperatur" in cell:
            # Value might be in the next cell
            if idx + 1 < len(row) and row[idx + 1]:
                val: str | None = row[idx + 1]
                assert val is not None  # Type narrowing
                if "°C" in val:
                    data["temperature"] = val.strip()

            # Or in the same cell on a new line
            if data["temperature"] == "Unknown":
                lines: list[str] = cell.split("\n")
                for i, line in enumerate(lines):
                    if "Temperatur" in line and i + 1 < len(lines):
                        candidate = lines[i + 1].strip()
                        if "°C" in candidate:
                            data["temperature"] = candidate

        if "Uhrzeit:" in cell:
            if "Uhrzeit:" in cell and "Uhr" in cell.split("Uhrzeit:")[1]:
                data["update_time"] = cell.split("Uhrzeit:")[1].strip()
            elif idx + 1 < len(row) and row[idx + 1]:
                val = row[idx + 1]
                assert val is not None  # Type narrowing
                data["update_time"] = val.strip()

        if "Wetterlage:" in cell:
            if idx + 1 < len(row) and row[idx + 1]:
                val = row[idx + 1]
                assert val is not None  # Type narrowing
                data["weather_condition"] = val.strip()
            else:
                parts = cell.split("Wetterlage:")
                if len(parts) > 1:
                    data["weather_condition"] = parts[1].strip()

        if "durchschnittliche Schneehöhe" in cell:
            if idx + 1 < len(row) and row[idx + 1]:
                val = row[idx + 1]
                assert val is not None  # Type narrowing
                data["snow_depth"] = val.strip()
            else:
                lines: list[str] = cell.split("\n")
                for i, line in enumerate(lines):
                    if "durchschnittliche Schneehöhe" in line and i + 1 < len(lines):
                        data["snow_depth"] = lines[i + 1].strip()

        if "Schneeart:" in cell:
            if idx + 1 < len(row) and row[idx + 1]:
                val = row[idx + 1]
                assert val is not None  # Type narrowing
                data["snow_type"] = val.strip()
            else:
                parts: list[str] = cell.split("Schneeart:")
                if len(parts) > 1:
                    data["snow_type"] = parts[1].strip()

        if "letzter Schneefall:" in cell:
            if idx + 1 < len(row) and row[idx + 1]:
                val = row[idx + 1]
                assert val is not None  # Type narrowing
                data["last_snowfall"] = val.strip()
            else:
                parts: list[str] = cell.split("letzter Schneefall:")
                if len(parts) > 1:
                    data["last_snowfall"] = parts[1].strip()

    def extract_weather_data(self, pdf_file: io.BytesIO) -> dict[str, str | None] | None:
        """Extracts weather data from the PDF file.

        Args:
            pdf_file: The PDF file object.

        Returns:
            A dictionary containing weather data, or None on failure.
        """
        try:
            logger.info("Extracting data from PDF...")
            with pdfplumber.open(pdf_file) as pdf:
                if not pdf.pages:
                    logger.error("PDF has no pages.")
                    return None

                page: Page = pdf.pages[0]
                tables: list[list[list[str | None]]] = page.extract_tables()

                data: dict[str, str | None] = {
                    "date": "Unknown",
                    "temperature": "Unknown",
                    "weather_condition": "Unknown",
                    "snow_depth": "Unknown",
                    "snow_type": "Unknown",
                    "last_snowfall": "Unknown",
                    "update_time": "Unknown",
                    "notes": None,
                    "last_updated": "Unknown",
                }

                for table in tables:
                    for row in table:
                        for idx, cell in enumerate(row):
                            if not cell:
                                continue
                            self._extract_from_cell(cell, idx, row, data)

                # Find the bounding box of the tables to locate text below them
                if tables:
                    # Get the bounding box of the last table
                    last_table_bbox = page.find_tables()[-1].bbox
                    max_y = last_table_bbox[3]

                    # Extract words that are below the tables
                    words_below = [word["text"] for word in page.extract_words() if word["top"] > max_y]
                    if words_below:
                        notes_text = " ".join(words_below)
                        footer_keywords = ["@", "#", "urlaubsregionaltenberg"]
                        if any(keyword in notes_text for keyword in footer_keywords):
                            data["notes"] = None
                        else:
                            data["notes"] = notes_text

                logger.info(f"Extracted data: {data}")
                return data
        except Exception as e:
            logger.error(f"Error extracting data: {e}")
            return None

    def save_data(self, data: dict[str, str | None]) -> None:
        """Saves the weather data to a JSON file.

        Args:
            data: The weather data dictionary.
        """
        try:
            # Add the last_updated timestamp
            data["last_updated"] = datetime.now(UTC).isoformat()

            os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
            with open(self.data_file, "w") as f:
                json.dump(data, f, indent=2)
            logger.info("Data saved successfully.")
        except Exception as e:
            logger.error(f"Error saving data: {e}")

    def run(self) -> None:
        """Runs the scraping job."""
        logger.info("Starting scraper job...")
        pdf_url: str | None = self.fetch_pdf_url()
        if pdf_url:
            pdf_file: BytesIO | None = self.download_pdf(pdf_url)
            if pdf_file:
                data: dict[str, str | None] | None = self.extract_weather_data(pdf_file)
                if data:
                    self.save_data(data)
                    # Also copy to docs
                    docs_path = Path("docs/weather.json")
                    if not docs_path.parent.exists():
                        docs_path.parent.mkdir(parents=True)
                    shutil.copy(self.data_file, docs_path)


if __name__ == "__main__":
    scraper = SkiWeatherScraper()
    scraper.run()
