from pathlib import Path

from pytest import MonkeyPatch

from scripts import generate_static_page


def test_generate_static_page_copies_stylesheet_for_relative_url(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    """The generated GitHub Pages site includes its linked stylesheet."""
    monkeypatch.setattr(generate_static_page, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(generate_static_page, "OUTPUT_FILE", tmp_path / "index.html")
    monkeypatch.setattr(generate_static_page, "DATA_FILE", tmp_path / "weather.json")
    monkeypatch.setattr(generate_static_page, "ZINNWALD_DATA_FILE", tmp_path / "zinnwald_weather.json")

    generate_static_page.generate_static_page()

    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    deployed_css = (tmp_path / "static" / "style.css").read_text(encoding="utf-8")

    assert 'href="static/style.css"' in html
    assert deployed_css == generate_static_page.STYLESHEET_FILE.read_text(encoding="utf-8")


def test_generate_static_page_includes_favicon(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    """The generated site includes its linked snowflake favicon."""
    monkeypatch.setattr(generate_static_page, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(generate_static_page, "OUTPUT_FILE", tmp_path / "index.html")
    monkeypatch.setattr(generate_static_page, "DATA_FILE", tmp_path / "weather.json")
    monkeypatch.setattr(generate_static_page, "ZINNWALD_DATA_FILE", tmp_path / "zinnwald_weather.json")

    generate_static_page.generate_static_page()

    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'rel="icon" type="image/svg+xml" href="static/snow_flake.svg"' in html
    assert (tmp_path / "static" / "snow_flake.svg").read_bytes() == (
        generate_static_page.ROOT_DIR / "web" / "static" / "snow_flake.svg"
    ).read_bytes()
