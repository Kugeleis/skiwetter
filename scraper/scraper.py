import io
import json
import logging
import os
import shutil
import sys
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, TextIO

import pdfplumber
from bs4 import BeautifulSoup
from pdfplumber.page import Page
from playwright.sync_api import sync_playwright
from playwright.sync_api._generated import APIResponse, Browser, BrowserContext

# Ensure the common package is importable when this script is run directly
# (e.g. `uv run scraper/scraper.py`) rather than as a module from the project root.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from common.helpers import get_data_file_path
from scraper.zinnwald_scraper import ZinnwaldScraper

# Get the data directory using the common helper function.
# This ensures consistency between local and Docker environments.
data_dir: Path = get_data_file_path().parent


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
    # The download page URL: serves Anubis bot challenge (so ctx.request works for PDF download)
    TAGES_NEWS_URL = (
        "https://www.altenberg.de/de/p/-de-p-tages-news-zum-download-47003971-/tages-news-zum-download/47003971/"
    )
    # Permanent static PDF link for "Leistungsträger" / partners — always serves the latest Tages-News
    STATIC_PDF_URL = "https://www.altenberg.de/r/91329422?page=media%2Fdownload"
    PAGE_TIMEOUT_MS = 60_000

    def __init__(self, data_file: Path | str = data_dir / "weather.json"):
        """Initialize the scraper.

        Args:
            data_file: Path to save the extracted JSON data.
        """
        self.data_file: Path | str = data_file

    def _find_pdf_links(self, html: str) -> list[str]:
        """Extracts candidate PDF download links from the Tages-News page HTML.

        The static partner link (permanent) is preferred; the date-stamped
        "Tages-News <DD.MM.YYYY>" link is kept as a fallback candidate.

        Args:
            html: The HTML source of the Tages-News download page.

        Returns:
            A list of absolute PDF URLs to try, most preferred first. Empty if none found.
        """
        soup = BeautifulSoup(html, "html.parser")
        static_links: list[str] = []
        dated_links: list[str] = []

        for a in soup.find_all("a", href=True):
            text: str = a.text.strip()
            href: str = a["href"]

            if "media%2Fdownload" not in href and "media/download" not in href and "r/" not in href:
                continue

            if not href.startswith("http"):
                href = self.BASE_URL + href

            if "Tages-News" in text and any(char.isdigit() for char in text):
                dated_links.append(href)
            elif "Tages-News" in text and any(keyword in text.lower() for keyword in ("statischer", "leistungsträger")):
                static_links.append(href)

        candidates: list[str] = []
        for link in static_links + dated_links:
            if link not in candidates:
                candidates.append(link)
        return candidates

    @staticmethod
    def _is_pdf(content_type: str, body: bytes) -> bool:
        """Checks whether a response body is a PDF document.

        Args:
            content_type: The HTTP Content-Type header value of the response.
            body: The response body bytes.

        Returns:
            True if the body looks like a PDF, False otherwise.
        """
        return body[:4] == b"%PDF" or "pdf" in content_type.lower()

    def download_pdf(self) -> io.BytesIO | None:
        """Downloads the latest Tages-News PDF.

        Opens a headless browser so the site's bot protection (Anubis) is
        solved, then downloads the PDF via the browser's session.

        Returns:
            A BytesIO object containing the PDF data, or None on failure.
        """
        try:
            logger.info(f"Downloading latest PDF from: {self.STATIC_PDF_URL}")

            with sync_playwright() as p:
                browser: Browser = p.chromium.launch(headless=True)
                try:
                    context: BrowserContext = browser.new_context()
                    page = context.new_page()
                    page.goto(self.TAGES_NEWS_URL, wait_until="networkidle", timeout=self.PAGE_TIMEOUT_MS)
                    # Defensive: if the Anubis challenge page is still shown, reload once to finish it
                    if "not a bot" in page.title().lower():
                        page.reload(wait_until="networkidle", timeout=self.PAGE_TIMEOUT_MS)

                    html: str = page.content()
                    candidates: list[str] = self._find_pdf_links(html)
                    if self.STATIC_PDF_URL and self.STATIC_PDF_URL not in candidates:
                        candidates.insert(0, self.STATIC_PDF_URL)

                    for url in candidates:
                        response: APIResponse = context.request.get(url, timeout=self.PAGE_TIMEOUT_MS)
                        body: bytes = response.body()
                        if response.ok and self._is_pdf(response.headers.get("content-type", ""), body):
                            logger.info(f"Downloaded PDF from: {url} ({len(body)} bytes)")
                            return io.BytesIO(body)
                        logger.warning(
                            f"Skipping candidate that did not return a PDF: {url} (status={response.status})"
                        )

                    logger.error("Could not download a PDF from any candidate URL.")
                    return None
                finally:
                    browser.close()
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
        pdf_file: io.BytesIO | None = self.download_pdf()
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
    ZinnwaldScraper().run()
