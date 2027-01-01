"""
This script generates a static HTML page from a Jinja2 template and a JSON data file.
It's used to create a static version of the website for deployment on platforms like GitHub Pages.
"""

import json
import logging
import shutil
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader
from jinja2.environment import Template

# Configure logging
logging.basicConfig(level=logging.INFO)
logger: logging.Logger = logging.getLogger(__name__)

# --- Configuration ---
# Use absolute paths to run this script from anywhere in the project
# Get the project root directory (assuming this script is in `scripts/`)
ROOT_DIR: Path = Path(__file__).parent.parent
DATA_FILE: Path = ROOT_DIR / "data" / "weather.json"
ZINNWALD_DATA_FILE: Path = ROOT_DIR / "data" / "zinnwald_weather.json"
TEMPLATE_DIR: Path = ROOT_DIR / "web" / "templates"
TEMPLATE_NAME = "index.html"
OUTPUT_DIR: Path = ROOT_DIR / "docs"
OUTPUT_FILE: Path = OUTPUT_DIR / "index.html"
STYLESHEET_FILE: Path = ROOT_DIR / "web" / "static" / "style.css"
FAVICON_FILE: Path = ROOT_DIR / "web" / "static" / "snow_flake.svg"


def load_weather_file(path: Path, missing_message: str) -> dict[str, Any]:
    """Load one resort weather JSON file or return an error-shaped fallback."""
    try:
        if path.exists():
            with open(path, encoding="utf-8") as file:
                return json.load(file)
        logger.warning("Weather data file not found: %s", path)
        return {"error": missing_message}
    except json.JSONDecodeError as exc:
        logger.error("Failed to decode weather data in %s: %s", path, exc)
        return {"error": "Failed to decode weather data."}
    except Exception as exc:
        logger.error("Unexpected error loading %s: %s", path, exc)
        return {"error": "An unexpected error occurred."}


def generate_static_page() -> None:
    """Generate the static HTML page from the resort JSON data files."""
    weather_data = load_weather_file(DATA_FILE, "Weather data not available yet.")
    zinnwald_data = load_weather_file(
        ZINNWALD_DATA_FILE,
        "Zinnwald weather data not available yet.",
    )

    # Set up Jinja2 environment
    env = Environment(loader=FileSystemLoader(TEMPLATE_DIR))
    template: Template = env.get_template(TEMPLATE_NAME)

    # Render the template
    try:
        rendered_html = template.render(weather=weather_data, zinnwald=zinnwald_data)
        logger.info("Successfully rendered HTML template.")
    except Exception as e:
        logger.error(f"Error rendering template: {e}")
        # Create a fallback HTML in case of rendering failure
        rendered_html = f"<html><body><h1>Error rendering page</h1><p>{e}</p></body></html>"

    # 4. Write the output file
    try:
        # Ensure the output directory exists
        OUTPUT_DIR.mkdir(exist_ok=True)
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            f.write(rendered_html)
        static_dir = OUTPUT_DIR / "static"
        static_dir.mkdir(exist_ok=True)
        shutil.copyfile(STYLESHEET_FILE, static_dir / "style.css")
        shutil.copyfile(FAVICON_FILE, static_dir / "snow_flake.svg")
        logger.info(f"Static page successfully generated at: {OUTPUT_FILE}")
    except Exception as e:
        logger.error(f"Error writing to output file: {e}")


if __name__ == "__main__":
    generate_static_page()
