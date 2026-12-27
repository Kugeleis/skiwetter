"""Trigger a GitHub Actions workflow on a schedule and wait for its result."""

import time
from http import HTTPStatus
from logging import Logger, LoggerAdapter
from typing import cast

import httpx
from httpx._models import Response
from prefect import flow, get_run_logger
from prefect.blocks.system import Secret
from prefect.schedules import Cron

REPO = "Kugeleis/skiwetter"  # change me
WORKFLOW = "scraper.yml"  # change me: file name in .github/workflows/
REF = "main"
SECRET_BLOCK = "github-action-skiwetter"
CRON = "3 6-11 * 1-3,11,12 *"  # daily at 6:03 each hour to 11:03 in Nov-Mar
TIMEZONE = "Europe/Berlin"
POLL_SECONDS = 30


def github_client() -> httpx.Client:
    token: str = cast("Secret[str]", Secret.load(SECRET_BLOCK)).get()
    return httpx.Client(
        base_url=f"https://api.github.com/repos/{REPO}/actions/",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=30,
    )


def dispatch(gh: httpx.Client, ref: str) -> dict:
    """Start the workflow. Not retried, to avoid starting it twice."""
    response: Response = gh.post(
        f"workflows/{WORKFLOW}/dispatches",
        json={"ref": ref, "return_run_details": True},
    )
    response.raise_for_status()
    return response.json()


def wait_for_run(gh: httpx.Client, run_id: int) -> str:
    """Poll until the run is finished and return its conclusion."""
    log: Logger | LoggerAdapter[Logger] = get_run_logger()
    while True:
        try:
            response: Response = gh.get(f"runs/{run_id}")
            response.raise_for_status()
            run = response.json()
            if run["status"] == "completed":
                return run["conclusion"]
        except httpx.TransportError as exc:
            log.warning("Network problem, trying again: %s", exc)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code < HTTPStatus.INTERNAL_SERVER_ERROR:
                raise
                raise
            log.warning("GitHub error, trying again: %s", exc)
        time.sleep(POLL_SECONDS)


@flow(name="skiwetter-github-action", timeout_seconds=3600)
def run_github_action(ref: str = REF) -> None:
    log: Logger | LoggerAdapter[Logger] = get_run_logger()
    with github_client() as gh:
        run: dict = dispatch(gh, ref)
        log.info("Started %s", run["html_url"])
        conclusion: str = wait_for_run(gh, run["workflow_run_id"])

    if conclusion != "success":
        raise RuntimeError(f"GitHub Action ended with: {conclusion}")
    log.info("GitHub Action succeeded")


if __name__ == "__main__":
    run_github_action.serve(
        name="skiwetter",
        schedule=Cron(CRON, timezone=TIMEZONE),
    )
