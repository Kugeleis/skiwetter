from unittest.mock import mock_open, patch

from bs4 import BeautifulSoup
from bs4.element import ResultSet, Tag
from fastapi.testclient import TestClient
from httpx2._models import Response

from web.main import app

client = TestClient(app)


def test_health_endpoint_reports_application_is_running() -> None:
    """The health check responds even when weather data is unavailable."""
    with patch("web.main.load_weather_data", side_effect=AssertionError("Health check accessed weather data")):
        response = client.get("/health")

    assert response.status_code == 200  # noqa: PLR2004
    assert response.json() == {"status": "ok"}


def test_dashboard_serves_snowflake_favicon() -> None:
    """The dashboard links to an SVG favicon served by the app."""
    page = client.get("/")
    soup = BeautifulSoup(page.text, "html.parser")
    icon = soup.find("link", rel="icon")
    assert isinstance(icon, Tag)
    assert icon.get("href") == "static/snow_flake.svg"
    assert icon.get("type") == "image/svg+xml"

    response = client.get("/static/snow_flake.svg")
    assert response.status_code == 200  # noqa: PLR2004
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg " in response.content


def test_read_root_no_data():
    with patch("pathlib.Path.exists", return_value=False):
        response: Response = client.get("/")
        assert response.status_code == 200  # noqa: PLR2004
        assert "Weather data not available yet" in response.text


def test_read_root_with_data():
    mock_data = '{"date": "2025-11-22", "temperature": "-5°C", "fetched_at": "2025-11-22T12:30:00+00:00"}'
    with patch("pathlib.Path.exists", return_value=True):
        with patch("builtins.open", mock_open(read_data=mock_data)):
            with patch(
                "json.load",
                return_value={"date": "2025-11-22", "temperature": "-5°C", "fetched_at": "2025-11-22T12:30:00+00:00"},
            ):
                response = client.get("/")
                assert response.status_code == 200  # noqa: PLR2004

                # Check for the main data points
                assert "2025-11-22" in response.text
                assert "-5°C" in response.text
                assert "milligram@1.4.1/dist/milligram.min.css" in response.text

                # Check that the ISO timestamp is in the HTML
                assert "2025-11-22T12:30:00+00:00" in response.text

                # Check for the script that formats the timestamp
                assert "formatFooterDateTime(isoTimestamp)" in response.text


def test_api_data_success():
    mock_data = '{"date": "22.11.2025"}'
    with patch("pathlib.Path.exists", return_value=True):
        with patch("builtins.open", mock_open(read_data=mock_data)):
            with patch("json.load", return_value={"date": "22.11.2025"}):
                response = client.get("/api/data")
                assert response.status_code == 200  # noqa: PLR2004
                assert response.json() == {"date": "22.11.2025"}


def test_api_data_not_found():
    error_data = {"error": "Weather data not available yet. Please wait for the scraper to run."}
    with patch("web.main.load_weather_data", return_value=error_data):
        response = client.get("/api/data")
        assert response.status_code == 200  # noqa: PLR2004
        assert "Weather data not available yet" in response.json()["error"]


def test_api_zinnwald_success():
    mock_data = '{"temperature": "-5 °C", "fetched_at": "2026-12-25T19:00:00+00:00"}'
    with patch("pathlib.Path.exists", return_value=True):
        with patch("builtins.open", mock_open(read_data=mock_data)):
            with patch(
                "json.load",
                return_value={
                    "temperature": "-5 °C",
                    "fetched_at": "2026-12-25T19:00:00+00:00",
                },
            ):
                response = client.get("/api/zinnwald")

    assert response.status_code == 200  # noqa: PLR2004
    assert response.json()["temperature"] == "-5 °C"


def test_api_zinnwald_not_found():
    with patch("pathlib.Path.exists", return_value=False):
        response = client.get("/api/zinnwald")

    assert response.status_code == 404  # noqa: PLR2004
    assert "Zinnwald" in response.json()["error"] or "zinnwald" in response.json()["error"]


def test_dashboard_renders_all_zinnwald_fields_independently():
    zinnwald: dict[str, str] = {
        "date_time": "26.12.2026, 8.00",
        "weather_condition": "Sprühregen, Nebel, schwachwindig",
        "temperature": "6 °C",
        "snow_conditions": "Nassschnee",
        "snow_depth": "ca. 9 cm",
        "trail_conditions": "Skilaufen nur noch stellenweise möglich",
        "notes": "Skimagistrale Richtung Bouřňák/Stürmer mit Einschränkungen befahrbar",
        "fetched_at": "2026-12-26T07:00:00+00:00",
    }
    with patch(
        "web.main.load_weather_data",
        side_effect=[
            {"error": "Altenberg data unavailable"},
            zinnwald,
        ],
    ):
        response: Response = client.get("/")

    assert response.status_code == 200  # noqa: PLR2004
    for value in zinnwald.values():
        assert value in response.text
    assert "Schneebedingungen" in response.text
    assert "Altenberg data unavailable" in response.text


def test_dashboard_combines_both_resorts_in_one_comparison_table():
    weather = {
        "date": "2026-12-26",
        "temperature": "6°C",
        "weather_condition": "Sprühregen",
        "snow_depth": "ca. 9 cm",
        "snow_type": "Nassschnee",
        "last_snowfall": "25.12.2026",
        "notes": "Loipen nur stellenweise möglich",
        "fetched_at": "2026-12-26T08:00:00+01:00",
    }
    zinnwald = {
        "date_time": "26.12.2026, 8.00",
        "temperature": "6 °C",
        "weather_condition": "Nebel",
        "snow_depth": "ca. 9 cm",
        "snow_conditions": "Nassschnee",
        "trail_conditions": "Skilaufen stellenweise möglich",
        "notes": "Spuren vorhanden",
        "fetched_at": "2026-12-26T07:00:00+00:00",
    }
    with patch("web.main.load_weather_data", side_effect=[weather, zinnwald]):
        response: Response = client.get("/")

    assert response.status_code == 200  # noqa: PLR2004
    soup = BeautifulSoup(response.text, "html.parser")
    tables: ResultSet[Tag] = soup.select("table.conditions-table")
    assert len(tables) == 1
    table: Tag = tables[0]
    assert [header.get_text(strip=True) for header in table.select("thead th")] == [
        "Ort",
        "Altenberg",
        "Zinnwald",
    ]
    rows: dict[str, list[Tag]] = {
        row.th.get_text(strip=True): row.find_all("td") for row in table.select("tbody tr") if row.th
    }
    assert rows["Schneehöhe"][0].get_text(strip=True) == "ca. 9 cm"
    assert rows["Schneehöhe"][1].get_text(strip=True) == "ca. 9 cm"
    assert rows["Schneeart / -verhältnisse"][0].get_text(strip=True) == "Nassschnee"
    assert rows["Schneeart / -verhältnisse"][1].get_text(strip=True) == "Nassschnee"
    assert rows["Letzter Schneefall"][1].get_text(strip=True) == ""
    assert rows["Loipenbeschaffenheit"][0].get_text(strip=True) == ""
    assert rows["Anmerkungen"][0].get_text(strip=True) == "Loipen nur stellenweise möglich"
    assert rows["Anmerkungen"][1].get_text(strip=True) == "Spuren vorhanden"
    assert rows["Abgerufen am"][0].get_text(strip=True) == weather["fetched_at"]
    assert rows["Abgerufen am"][1].get_text(strip=True) == zinnwald["fetched_at"]
