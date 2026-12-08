import os
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit

import pytest
import requests
from dotenv import load_dotenv


def retry_delay(retry_after, fallback):
    if retry_after is None:
        return fallback
    try:
        return max(0, int(retry_after))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(retry_after)
        except (TypeError, ValueError, OverflowError):
            return fallback
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max(0, (retry_at - datetime.now(timezone.utc)).total_seconds())


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", help="Call the external APIs")


@pytest.fixture(scope="session")
def live(request):
    if not request.config.getoption("--live"):
        pytest.skip("External API check. Run with --live to enable it.")
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")


@pytest.fixture(scope="session")
def setting(live):
    def get(name):
        value = os.getenv(name, "").strip()
        if not value:
            pytest.skip(f"Set {name} in .env")
        return value

    return get


@pytest.fixture(scope="session")
def api_json(live):
    with requests.Session() as session:
        def call(method, url, *, retry_rate_limit=False, **kwargs):
            target = urlsplit(url)
            label = f"{method} {target.netloc}{target.path}"
            max_attempts = 3 if retry_rate_limit else 1
            for attempt in range(max_attempts):
                try:
                    response = session.request(method, url, timeout=(10, 60), **kwargs)
                except requests.RequestException as error:
                    raise RuntimeError(f"{label}: {type(error).__name__}") from None
                if response.status_code != 429 or not retry_rate_limit:
                    break
                retry_after = response.headers.get("Retry-After")
                delay = retry_delay(retry_after, fallback=5 * (attempt + 1))
                if delay > 20 or attempt == max_attempts - 1:
                    timing = f"Retry-After: {retry_after}" if retry_after else "Try again later."
                    raise RuntimeError(f"{label}: HTTP 429 (rate limited). {timing}")
                print(f"{label}: HTTP 429 (rate limited). Retrying in {delay:g}s.")
                sleep(delay)
            if not response.ok:
                raise RuntimeError(f"{label}: HTTP {response.status_code}")
            try:
                return response.json()
            except ValueError:
                raise RuntimeError(f"{label}: response was not JSON") from None

        yield call
