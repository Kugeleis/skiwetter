import json
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from common.helpers import get_data_file_path

# Configure logging
logging.basicConfig(level=logging.INFO)
logger: logging.Logger = logging.getLogger(__name__)

app = FastAPI(title="Ski Weather Dashboard")

# Setup templates
templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))

# Serve static files (CSS, JS)
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")

# Get data file path (works both locally and in Docker)
DATA_FILE: Path = get_data_file_path("weather.json")
ZINNWALD_DATA_FILE: Path = get_data_file_path("zinnwald_weather.json")


def load_weather_data(
    file_path: Path | str,
    missing_message: str = "Weather data not available yet. Please wait for the scraper to run.",
) -> dict[str, Any]:
    """Loads weather data from the JSON file.

    Args:
        file_path: Path to the JSON file.

    Returns:
        A dictionary containing weather data or an error message.
    """
    file_path = Path(file_path)
    if file_path.exists():
        try:
            with open(file_path) as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error reading data file: {e}")
            return {"error": "Could not load weather data."}
    else:
        return {"error": missing_message}


@app.get("/health")
async def health() -> dict[str, str]:
    """Report that the application is running."""
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request) -> HTMLResponse:
    """Renders the main dashboard page.

    Args:
        request: The incoming request.

    Returns:
        The rendered HTML page.
    """
    data: dict[str, Any] = load_weather_data(DATA_FILE)
    zinnwald_data: dict[str, Any] = load_weather_data(
        ZINNWALD_DATA_FILE,
        "Zinnwald weather data not available yet. Please wait for the scraper to run.",
    )
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"weather": data, "zinnwald": zinnwald_data},
    )


@app.get("/api/data", response_class=JSONResponse)
async def get_data() -> JSONResponse:
    """Returns the raw weather data as JSON.

    Returns:
        A JSON response containing the weather data or an error.
    """
    data: dict[str, Any] = load_weather_data(DATA_FILE)
    if "error" in data and "scraper" not in data.get("error", ""):
        # If it's a file not found error (scraper hasn't run), return 404?
        # Actually the load_weather_data returns a dict with error key.
        # Let's check if file exists logic again.
        if not DATA_FILE.exists():
            return JSONResponse(content=data, status_code=404)
        return JSONResponse(content=data, status_code=500)

    return JSONResponse(content=data)


@app.get("/api/zinnwald", response_class=JSONResponse)
async def get_zinnwald_data() -> JSONResponse:
    """Return the Zinnwald weather data as JSON."""
    data: dict[str, Any] = load_weather_data(
        ZINNWALD_DATA_FILE,
        "Zinnwald weather data not available yet. Please wait for the scraper to run.",
    )
    if "error" in data:
        if not ZINNWALD_DATA_FILE.exists():
            return JSONResponse(content=data, status_code=404)
        return JSONResponse(content=data, status_code=500)
    return JSONResponse(content=data)
