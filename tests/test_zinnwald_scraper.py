import json
from pathlib import Path
from unittest.mock import patch

import requests

from scraper.zinnwald_scraper import ZinnwaldScraper


def test_extract_zinnwald_weather_data() -> None:
    """Extract unit-bearing fields from representative Zinnwald HTML."""
    scraper = ZinnwaldScraper(data_file="test_zinnwald_weather.json")
    html = """
    <html>
      <body>
        <h1>Skiwetter Zinnwald</h1>
        <table>
          <tr><td>Temperatur</td><td>-5 °C</td></tr>
          <tr><td>Wetterlage:</td><td>leichter Schneefall</td></tr>
          <tr><td>Schneehöhe</td><td>35 cm</td></tr>
          <tr><td>Schneeart:</td><td>Pulver</td></tr>
          <tr><td>Letzter Schneefall:</td><td>24.12.2026</td></tr>
          <tr><td>Aktualisiert:</td><td>25.12.2026 12:00</td></tr>
        </table>
      </body>
    </html>
    """

    data = scraper.extract_weather_data(html)

    assert data is not None
    assert data["temperature"] == "-5 °C"
    assert data["weather_condition"] == "leichter Schneefall"
    assert data["snow_depth"] == "35 cm"
    assert data["snow_type"] == "Pulver"
    assert data["last_snowfall"] == "24.12.2026"
    assert data["observed_at"] == "25.12.2026 12:00"
    assert data["source"] == ZinnwaldScraper.SOURCE_URL


def test_extract_zinnwald_data_returns_none_for_unrecognized_page() -> None:
    """Do not produce a data record without recognizable weather fields."""
    scraper = ZinnwaldScraper(data_file="test_zinnwald_weather.json")

    assert scraper.extract_weather_data("<html><body>Zinnwald</body></html>") is None


def test_save_data_writes_json(tmp_path: Path) -> None:
    """Save Zinnwald data to its independent file."""
    data_file = tmp_path / "zinnwald_weather.json"
    scraper = ZinnwaldScraper(data_file=data_file)

    scraper.save_data({"temperature": "-5 °C", "fetched_at": "2026-12-25T19:00:00+00:00"})

    assert json.loads(data_file.read_text(encoding="utf-8"))["temperature"] == "-5 °C"


def test_fetch_failure_preserves_existing_data(tmp_path: Path) -> None:
    """A request failure must leave the last good Zinnwald file unchanged."""
    data_file = tmp_path / "zinnwald_weather.json"
    original = '{"temperature": "-4 °C"}'
    data_file.write_text(original, encoding="utf-8")
    scraper = ZinnwaldScraper(data_file=data_file)

    with patch.object(scraper, "fetch_html", side_effect=requests.ConnectionError("offline")):
        assert scraper.run() is False

    assert data_file.read_text(encoding="utf-8") == original
