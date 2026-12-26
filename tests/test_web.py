from unittest.mock import mock_open, patch

from fastapi.testclient import TestClient

from web.main import app

client = TestClient(app)


def test_read_root_no_data():
    with patch("pathlib.Path.exists", return_value=False):
        response = client.get("/")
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
    zinnwald = {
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
        response = client.get("/")

    assert response.status_code == 200  # noqa: PLR2004
    for value in zinnwald.values():
        assert value in response.text
