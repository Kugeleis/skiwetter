from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from web.main import app

client = TestClient(app)
HTTP_STATUS_OK = 200

STYLESHEET_TAG = '<link rel="stylesheet" href="/static/style.css">'


def _inline_stylesheet(html: str) -> str:
    """Replace the external stylesheet link with inline CSS.

    The page is loaded via ``set_content`` (no HTTP server), so a relative
    stylesheet link would never resolve. Inlining keeps the layout test
    self-contained.

    Args:
        html: The rendered HTML page.

    Returns:
        The HTML with the stylesheet link replaced by a ``<style>`` block.
    """
    css_path = Path(__file__).parent.parent / "web" / "static" / "style.css"
    css = css_path.read_text()
    return html.replace(STYLESHEET_TAG, f"<style>{css}</style>")


def _dashboard_html() -> str:
    """Render the dashboard with representative values for both resorts."""
    weather = {
        "date": "2026-12-26",
        "temperature": "6°C",
        "weather_condition": "Sprühregen, Nebel",
        "snow_depth": "ca. 9 cm",
        "snow_type": "Nassschnee",
        "last_snowfall": "25.12.2026",
        "notes": "Loipen nur stellenweise möglich",
        "last_updated": "2026-12-26T08:00:00+01:00",
    }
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
    with patch("web.main.load_weather_data", side_effect=[weather, zinnwald]):
        response = client.get("/")
    assert response.status_code == HTTP_STATUS_OK
    return _inline_stylesheet(response.text)


def test_dashboard_uses_full_width_and_fits_mobile_viewport() -> None:
    """Both resort panels and webcam fit on a modern phone without scrolling."""
    html = _dashboard_html()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.route("https://**/*", lambda route: route.abort())
        page.set_content(html, wait_until="domcontentloaded")

        mobile_layout = page.evaluate(
            """() => {
                const bounds = selector => {
                    const rect = document.querySelector(selector).getBoundingClientRect();
                    return {top: rect.top, bottom: rect.bottom, width: rect.width};
                };
                return {
                    documentHeight: document.documentElement.scrollHeight,
                    viewportHeight: window.innerHeight,
                    viewportWidth: window.innerWidth,
                    container: bounds('.container'),
                    altenberg: bounds('.dashboard-grid > .glass-card:nth-child(1)'),
                    zinnwald: bounds('.dashboard-grid > .glass-card:nth-child(2)'),
                    webcam: bounds('.webcam-container')
                };
            }"""
        )
        assert mobile_layout["documentHeight"] <= mobile_layout["viewportHeight"]
        assert mobile_layout["container"]["width"] >= mobile_layout["viewportWidth"] - 2
        assert mobile_layout["altenberg"]["top"] < mobile_layout["webcam"]["bottom"]
        assert mobile_layout["zinnwald"]["top"] < mobile_layout["webcam"]["bottom"]
        assert page.get_by_text("Altenberg", exact=True).is_visible()
        assert page.get_by_text("Zinnwald", exact=True).is_visible()
        assert page.locator(".webcam-iframe").is_visible()

        page.set_viewport_size({"width": 1440, "height": 900})
        desktop_layout = page.evaluate(
            """() => {
                const container = document.querySelector('.container')
                    .getBoundingClientRect();
                const altenberg = document.querySelector(
                    '.dashboard-grid > .glass-card:nth-child(1)'
                ).getBoundingClientRect();
                const zinnwald = document.querySelector(
                    '.dashboard-grid > .glass-card:nth-child(2)'
                ).getBoundingClientRect();
                return {
                    containerWidth: container.width,
                    viewportWidth: window.innerWidth,
                    sameRow: Math.abs(altenberg.top - zinnwald.top) < 1,
                    noHorizontalOverflow: document.documentElement.scrollWidth <= window.innerWidth
                };
            }"""
        )
        assert desktop_layout["containerWidth"] >= desktop_layout["viewportWidth"] - 2
        assert desktop_layout["sameRow"]
        assert desktop_layout["noHorizontalOverflow"]
        browser.close()
