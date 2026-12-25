import json
import os
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"]
PAGES_FILE = Path("pages.txt")
SEEN_FILE = Path("seen.json")


def load_seen():
    if not SEEN_FILE.exists():
        return set()

    try:
        data = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        return set(data) if isinstance(data, list) else set()
    except (json.JSONDecodeError, OSError) as error:
        print(f"Could not read {SEEN_FILE}: {error}")
        return set()


def save_seen(seen):
    SEEN_FILE.write_text(
        json.dumps(sorted(seen), indent=2),
        encoding="utf-8",
    )


def is_http_url(value):
    """Return True if value is a valid-looking HTTP or HTTPS URL."""
    try:
        parsed = urlparse(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


def extract_image_urls(page_url):
    if not is_http_url(page_url):
        raise ValueError(f"Invalid page URL: {page_url!r}")

    response = requests.get(
        page_url,
        headers={"User-Agent": "PersonalGalleryLinkBot/1.0"},
        timeout=20,
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    image_urls = set()

    for img in soup.select("img[src], img[data-src]"):
        raw_url = (img.get("src") or img.get("data-src") or "").strip()

        # Skip missing values and non-HTTP image sources.
        if not raw_url or raw_url.startswith(("data:", "blob:", "#")):
            continue

        image_url = urljoin(page_url, raw_url)

        if is_http_url(image_url):
            image_urls.add(image_url)
        else:
            print(f"Skipping invalid image URL {raw_url!r} on {page_url}")

    return image_urls


def post_to_discord(image_url, source_page):
    response = requests.post(
        WEBHOOK_URL,
        json={
            "embeds": [
                {
                    "title": "New image link",
                    "url": source_page,
                    "description": (
                        f"[Open image]({image_url}) · "
                        f"[Open source page]({source_page})"
                    ),
                    "image": {"url": image_url},
                }
            ]
        },
        timeout=20,
    )
    response.raise_for_status()


def main():
    if not WEBHOOK_URL.strip():
        raise RuntimeError("DISCORD_WEBHOOK_URL is empty")

    if not PAGES_FILE.exists():
        raise FileNotFoundError(f"Could not find {PAGES_FILE}")

    seen = load_seen()

    pages = [
        line.strip()
        for line in PAGES_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]

    for page_url in pages:
        if not is_http_url(page_url):
            print(f"Skipping invalid page URL: {page_url!r}")
            continue

        print(f"Processing page: {page_url}")

        try:
            image_urls = extract_image_urls(page_url)
        except (requests.RequestException, ValueError) as error:
            print(f"Could not process {page_url}: {error}")
            continue

        for image_url in sorted(image_urls):
            if image_url in seen:
                continue

            try:
                post_to_discord(image_url, page_url)
            except requests.RequestException as error:
                print(f"Could not post {image_url} to Discord: {error}")
                continue

            seen.add(image_url)
            save_seen(seen)
            time.sleep(2)


if __name__ == "__main__":
    main()
