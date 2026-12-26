import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from playwright.sync_api import Page, sync_playwright

from web.main import app

client = TestClient(app)
HTTP_STATUS_OK = 200
SNOWFLAKE_COUNT = 10
MIN_SNOWFLAKE_FONT_SIZE = 16
LARGE_SNOWFLAKE_FONT_SIZE = 20
MIN_CONDITION_FONT_SIZE = 12
WEBCAM_ASPECT_RATIO = 16 / 9
ASPECT_RATIO_TOLERANCE = 0.02
MAX_CONTENT_WIDTH = 1120
CENTERING_TOLERANCE = 2

STYLESHEET_TAG = '<link rel="stylesheet" href="static/style.css">'
MILLIGRAM_STYLESHEET_TAG = (
    '<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/milligram@1.4.1/dist/milligram.min.css">'
)
MILLIGRAM_LAYOUT_CSS = """
    html { font-size: 62.5%; box-sizing: border-box; }
    *, *::before, *::after { box-sizing: inherit; }
    body { font-size: 1.6rem; line-height: 1.6; margin: 0; }
    .container { margin: 0 auto; max-width: 112rem; padding: 0 2rem; width: 100%; }
    .row { display: flex; flex-direction: column; padding: 0; width: 100%; }
    .row .column { flex: 1 1 auto; max-width: 100%; padding: 0 1rem; width: 100%; }
    .row .column-50 { flex: 0 0 50%; max-width: 50%; }
    @media (min-width: 40rem) {
        .row { flex-direction: row; margin-left: -1rem; width: calc(100% + 2rem); }
    }
"""


def _inline_stylesheet(html: str) -> str:
    """Inline dashboard styles and the Milligram grid contract.

    The page is loaded via ``set_content`` without network access, so replace
    both stylesheet links with inline CSS to keep the layout test self-contained.

    Args:
        html: The rendered HTML page.

    Returns:
        The HTML with the stylesheet link replaced by a ``<style>`` block.
    """
    css_path = Path(__file__).parent.parent / "web" / "static" / "style.css"
    css = css_path.read_text()
    html = html.replace(MILLIGRAM_STYLESHEET_TAG, f"<style>{MILLIGRAM_LAYOUT_CSS}</style>")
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
        "fetched_at": "2026-12-26T08:00:00+01:00",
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


def _assert_centered_desktop_layout(page: Page) -> None:
    """Assert the comparison table and webcam remain centered and bounded."""
    page.set_viewport_size({"width": 1440, "height": 900})
    desktop_layout = page.evaluate(
        """() => {
            const container = document.querySelector('.container').getBoundingClientRect();
            const table = document.querySelector('.conditions-table').getBoundingClientRect();
            const altenberg = document.querySelector('#altenberg-heading').getBoundingClientRect();
            const zinnwald = document.querySelector('#zinnwald-heading').getBoundingClientRect();
            return {
                containerWidth: container.width,
                viewportWidth: window.innerWidth,
                tableLeft: table.left,
                tableWidth: table.width,
                sameRow: Math.abs(altenberg.top - zinnwald.top) < 1,
                noHorizontalOverflow: document.documentElement.scrollWidth <= window.innerWidth
            };
        }"""
    )
    assert desktop_layout["containerWidth"] <= MAX_CONTENT_WIDTH
    assert desktop_layout["tableWidth"] <= MAX_CONTENT_WIDTH
    assert desktop_layout["tableLeft"] >= 0
    assert (
        abs(desktop_layout["tableLeft"] - (desktop_layout["viewportWidth"] - desktop_layout["tableWidth"]) / 2)
        < CENTERING_TOLERANCE
    )
    assert desktop_layout["sameRow"]
    assert desktop_layout["noHorizontalOverflow"]

    page.set_viewport_size({"width": 2560, "height": 1440})
    wide_layout = page.evaluate(
        """() => {
            const table = document.querySelector('.conditions-table').getBoundingClientRect();
            const webcam = document.querySelector('.webcam-iframe').getBoundingClientRect();
            return {
                viewportWidth: window.innerWidth,
                noHorizontalOverflow: document.documentElement.scrollWidth <= window.innerWidth,
                tableLeft: table.left,
                tableRight: table.right,
                tableWidth: table.width,
                webcamLeft: webcam.left,
                webcamRight: webcam.right,
                cells: [...document.querySelectorAll('.conditions-table th, .conditions-table td')]
                    .map(cell => ({
                        right: cell.getBoundingClientRect().right,
                        textFits: cell.scrollWidth <= cell.clientWidth + 1
                    }))
            };
        }"""
    )
    assert wide_layout["noHorizontalOverflow"]
    assert wide_layout["tableWidth"] <= MAX_CONTENT_WIDTH
    assert wide_layout["tableLeft"] > 0
    assert wide_layout["tableRight"] < wide_layout["viewportWidth"]
    assert wide_layout["webcamLeft"] > 0
    assert wide_layout["webcamRight"] < wide_layout["viewportWidth"]
    assert all(cell["right"] <= wide_layout["viewportWidth"] and cell["textFits"] for cell in wide_layout["cells"])


def test_dashboard_uses_full_width_and_fits_mobile_viewport() -> None:
    """Both resort panels and webcam fit on a modern phone without scrolling."""
    html = _dashboard_html()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("BROWSER_PATH"),
            headless=True,
        )
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.route("https://**/*", lambda route: route.abort())
        page.set_content(html, wait_until="domcontentloaded")

        mobile_layout = page.evaluate(
            """() => {
                const bounds = selector => {
                    const rect = document.querySelector(selector).getBoundingClientRect();
                    return {top: rect.top, bottom: rect.bottom, width: rect.width, height: rect.height};
                };
                return {
                    documentHeight: document.documentElement.scrollHeight,
                    viewportHeight: window.innerHeight,
                    viewportWidth: window.innerWidth,
                    noHorizontalOverflow: document.documentElement.scrollWidth <= window.innerWidth,
                    container: bounds('.container'),
                    altenberg: bounds('#altenberg-heading'),
                    zinnwald: bounds('#zinnwald-heading'),
                    webcam: bounds('.webcam-container'),
                    webcamIframe: bounds('.webcam-iframe')
                };
            }"""
        )
        assert mobile_layout["documentHeight"] <= mobile_layout["viewportHeight"]
        assert mobile_layout["noHorizontalOverflow"]
        assert mobile_layout["container"]["width"] >= mobile_layout["viewportWidth"] - 2
        assert mobile_layout["altenberg"]["top"] < mobile_layout["webcam"]["bottom"]
        assert mobile_layout["zinnwald"]["top"] < mobile_layout["webcam"]["bottom"]
        assert abs(mobile_layout["webcam"]["width"] - mobile_layout["webcamIframe"]["width"]) < 1
        assert page.locator("#altenberg-heading").is_visible()
        assert page.locator("#zinnwald-heading").is_visible()
        assert page.locator("#last-updated").is_visible()
        assert page.locator("#last-fetched").is_visible()
        assert page.locator(".webcam-iframe").is_visible()
        assert page.locator(".snowflake").count() == SNOWFLAKE_COUNT
        snowflake_styles = page.locator(".snowflake").evaluate_all(
            """elements => elements.map(element => {
                const style = getComputedStyle(element);
                return {
                    fontSize: parseFloat(style.fontSize),
                    left: style.left,
                    animations: style.animationName
                };
            })"""
        )
        assert min(style["fontSize"] for style in snowflake_styles) >= MIN_SNOWFLAKE_FONT_SIZE
        assert max(style["fontSize"] for style in snowflake_styles) >= LARGE_SNOWFLAKE_FONT_SIZE
        assert all(style["left"] != "auto" for style in snowflake_styles)
        assert all("snowflakes-fall" in style["animations"] for style in snowflake_styles)
        assert all("snowflakes-shake" in style["animations"] for style in snowflake_styles)
        assert (
            float(
                page.locator(".conditions-table td").first.evaluate(
                    "element => getComputedStyle(element).fontSize.replace('px', '')"
                )
            )
            >= MIN_CONDITION_FONT_SIZE
        )

        page.set_viewport_size({"width": 577, "height": 330})
        hidpi_layout = page.evaluate(
            """() => {
                const bounds = selector => {
                    const rect = document.querySelector(selector).getBoundingClientRect();
                    return {
                        top: rect.top,
                        bottom: rect.bottom,
                        width: rect.width,
                        height: rect.height,
                        right: rect.right
                    };
                };
                return {
                    viewportWidth: window.innerWidth,
                    noHorizontalOverflow: document.documentElement.scrollWidth <= window.innerWidth,
                    altenberg: bounds('#altenberg-heading'),
                    zinnwald: bounds('#zinnwald-heading'),
                    webcam: bounds('.webcam-container'),
                    iframe: bounds('.webcam-iframe'),
                    conditions: [...document.querySelectorAll('.conditions-table')]
                        .flatMap(table => [...table.rows].flatMap(row =>
                            [...row.cells].map(cell => ({
                                right: cell.getBoundingClientRect().right,
                                fontSize: parseFloat(getComputedStyle(cell).fontSize),
                                textFits: cell.scrollWidth <= cell.clientWidth + 1
                            }))
                        ))
                };
            }"""
        )
        assert hidpi_layout["noHorizontalOverflow"]
        assert abs(hidpi_layout["zinnwald"]["top"] - hidpi_layout["altenberg"]["top"]) < 1
        assert all(cell["right"] <= hidpi_layout["viewportWidth"] for cell in hidpi_layout["conditions"])
        assert all(cell["fontSize"] >= MIN_CONDITION_FONT_SIZE for cell in hidpi_layout["conditions"])
        assert all(cell["textFits"] for cell in hidpi_layout["conditions"])
        assert (
            abs(hidpi_layout["iframe"]["width"] / hidpi_layout["iframe"]["height"] - WEBCAM_ASPECT_RATIO)
            < ASPECT_RATIO_TOLERANCE
        )

        page.set_viewport_size({"width": 1154, "height": 661})
        widescreen_layout = page.evaluate(
            """() => {
                const bounds = selector => {
                    const rect = document.querySelector(selector).getBoundingClientRect();
                    return {top: rect.top, width: rect.width, height: rect.height};
                };
                return {
                    viewportWidth: window.innerWidth,
                    noHorizontalOverflow: document.documentElement.scrollWidth <= window.innerWidth,
                    altenberg: bounds('#altenberg-heading'),
                    zinnwald: bounds('#zinnwald-heading'),
                    iframe: bounds('.webcam-iframe'),
                    cells: [...document.querySelectorAll('.conditions-table td')].map(cell => ({
                        right: cell.getBoundingClientRect().right,
                        textFits: cell.scrollWidth <= cell.clientWidth + 1
                    }))
                };
            }"""
        )
        assert widescreen_layout["noHorizontalOverflow"]
        assert abs(widescreen_layout["altenberg"]["top"] - widescreen_layout["zinnwald"]["top"]) < 1
        assert all(
            cell["right"] <= widescreen_layout["viewportWidth"] and cell["textFits"]
            for cell in widescreen_layout["cells"]
        )
        assert widescreen_layout["iframe"]["width"] > widescreen_layout["viewportWidth"] * 0.9
        assert (
            abs(widescreen_layout["iframe"]["width"] / widescreen_layout["iframe"]["height"] - WEBCAM_ASPECT_RATIO)
            < ASPECT_RATIO_TOLERANCE
        )

        _assert_centered_desktop_layout(page)
        browser.close()
