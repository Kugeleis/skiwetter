import json
from pathlib import Path
from unittest.mock import patch

import requests

from scraper.zinnwald_scraper import ZinnwaldScraper


def test_extract_all_zinnwald_weather_fields() -> None:
    """Extract every field shown in Zinnwald's ski-weather report."""
    scraper = ZinnwaldScraper(data_file="test_zinnwald_weather.json")
    html = """
    <html>
      <body>
        <h1>Skiwetter Zinnwald</h1>
        <table>
          <tr><td>Datum / Uhrzeit</td><td>26.12.2026, 8.00</td></tr>
          <tr><td>Wetterlage</td><td>Sprühregen, Nebel, schwachwindig</td></tr>
          <tr><td>Temperatur (in °C)</td><td>6</td></tr>
          <tr><td>Schneeverhältnisse</td><td>Nassschnee</td></tr>
          <tr><td>Schneehöhe</td><td>ca. 9 cm</td></tr>
          <tr><td>Loipenbeschaffenheit</td><td>Skilaufen nur noch stellenweise möglich</td></tr>
          <tr><td>Anmerkungen</td><td>Skimagistrale Richtung Bouřňák/Stürmer mit Einschränkungen befahrbar</td></tr>
        </table>
      </body>
    </html>
    """

    data = scraper.extract_weather_data(html)

    assert data is not None
    assert data["date_time"] == "26.12.2026, 8.00"
    assert data["weather_condition"] == "Sprühregen, Nebel, schwachwindig"
    assert data["temperature"] == "6 °C"
    assert data["snow_conditions"] == "Nassschnee"
    assert data["snow_depth"] == "ca. 9 cm"
    assert data["trail_conditions"] == "Skilaufen nur noch stellenweise möglich"
    assert data["notes"] == "Skimagistrale Richtung Bouřňák/Stürmer mit Einschränkungen befahrbar"
    assert data["source"] == ZinnwaldScraper.SOURCE_URL


def test_empty_zinnwald_table_cells_remain_empty() -> None:
    """Empty source cells must not pick up following labels or page text."""
    scraper = ZinnwaldScraper(data_file="test_zinnwald_weather.json")
    html = """
    <table>
      <tr><td><strong>Temperatur (in °C)</strong></td><td>-1</td></tr>
      <tr><td><strong>Schneeverhältnisse</strong></td><td>&lt;1 cm Neuschnee</td></tr>
      <tr><td><strong>Schneehöhe</strong></td><td></td></tr>
      <tr><td><strong>Loipenbeschaffenheit</strong></td><td></td></tr>
      <tr><td><strong>Anmerkungen</strong></td><td></td></tr>
    </table>
    <p>Weitere Informationen</p>
    """

    data = scraper.extract_weather_data(html)

    assert data is not None
    assert data["temperature"] == "-1 °C"
    assert data["snow_conditions"] == "<1 cm Neuschnee"
    assert data["snow_depth"] is None
    assert data["trail_conditions"] is None
    assert data["notes"] is None


def test_empty_inline_field_does_not_take_next_label() -> None:
    """Adjacent labels are not values when an inline field is empty."""
    scraper = ZinnwaldScraper(data_file="test_zinnwald_weather.json")
    html = "<div>Schneehöhe</div><div>Loipenbeschaffenheit</div><div>gut</div>"

    data = scraper.extract_weather_data(html)

    assert data is not None
    assert data["snow_depth"] is None
    assert data["trail_conditions"] == "gut"


def test_extract_zinnwald_inline_label_value() -> None:
    """Extract fields rendered as adjacent text rather than table cells."""
    scraper = ZinnwaldScraper(data_file="test_zinnwald_weather.json")
    html = "<div>Temperatur (in °C)</div><div>6</div><div>Schneehöhe</div><div>ca. 9 cm</div>"

    data = scraper.extract_weather_data(html)

    assert data is not None
    assert data["temperature"] == "6 °C"
    assert data["snow_depth"] == "ca. 9 cm"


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
