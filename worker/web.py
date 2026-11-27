"""Polite HTTP access to public listing pages."""

import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# A browser-like agent: both portals serve the full page with embedded data only to browsers.
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0 Safari/537.36"
)
REQUEST_DELAY_SECONDS = 1.5
NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)
PRERENDERED_STATE = re.compile(r'window\.__PRERENDERED_STATE__\s*=\s*(".*?");', re.DOTALL)


class SourceUnavailable(Exception):
    """The source could not be read right now. The task may retry."""


_last_request = 0.0


def get(url):
    """Fetch one page, waiting between requests so one worker never bursts against a site."""
    global _last_request
    wait = _last_request + REQUEST_DELAY_SECONDS - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "pl-PL,pl;q=0.9"})
    try:
        with urlopen(request, timeout=20) as response:
            return response.read().decode("utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError) as exc:
        raise SourceUnavailable(f"{url}: {exc}") from exc
    finally:
        _last_request = time.monotonic()


def next_data(page):
    """Return the JSON that Next.js pages embed for hydration (Otodom)."""
    match = NEXT_DATA.search(page)
    if not match:
        raise SourceUnavailable("Page has no __NEXT_DATA__ payload")
    return json.loads(match.group(1))


def prerendered_state(page):
    """Return the JSON state that OLX embeds as an escaped string."""
    match = PRERENDERED_STATE.search(page)
    if not match:
        raise SourceUnavailable("Page has no __PRERENDERED_STATE__ payload")
    return json.loads(json.loads(match.group(1)))
