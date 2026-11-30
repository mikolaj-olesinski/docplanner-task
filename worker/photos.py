"""Download listing photos into the local photo volume.

Files live at PHOTO_DIR/<source>/<external_id>/<url_hash>.jpg. The directory is a Docker
volume, never part of the repository. Each URL's file is reused across imports.
"""

import http.client
import os
import time
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen

from web import USER_AGENT

PHOTO_DIR = Path(os.environ.get("PHOTO_DIR", "/data/photos"))
# The CDN is a different host from the portal pages, so it gets its own, shorter pause.
CDN_DELAY_SECONDS = 0.25
MAX_BYTES = 5 * 1024 * 1024


@dataclass
class Photo:
    position: int
    source_url: str
    local_path: str | None = None
    size_bytes: int | None = None


def relative_path(source, external_id, url):
    url_hash = sha256(url.encode("utf-8")).hexdigest()
    return f"{source}/{external_id}/{url_hash}.jpg"


def fetch(url):
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=20) as response:
        if not response.headers.get_content_type().startswith("image/"):
            raise ValueError(f"not an image: {response.headers.get_content_type()}")
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("image larger than 5 MiB")
    return data


def download(source, listing):
    """Return one Photo per URL. A failed download keeps the URL and leaves local_path empty."""
    photos = []
    for position, url in enumerate(listing.photo_urls):
        photo = Photo(position, url)
        path = relative_path(source, listing.external_id, url)
        target = PHOTO_DIR / path
        if not target.exists():
            try:
                data = fetch(url)
            except (OSError, http.client.HTTPException, ValueError):
                photos.append(photo)
                continue
            finally:
                time.sleep(CDN_DELAY_SECONDS)
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(".part")
            partial.write_bytes(data)
            partial.replace(target)
        photo.local_path = path
        photo.size_bytes = target.stat().st_size
        photos.append(photo)
    return photos


def without_download(listing):
    """Offline imports record the URLs only."""
    return [Photo(position, url) for position, url in enumerate(listing.photo_urls)]
