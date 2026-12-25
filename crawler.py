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

HEADERS = {"User-Agent": "PersonalGalleryLinkBot/1.0"}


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
    try:
        parsed = urlparse(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


def extract_image_urls(page_url):
    if not is_http_url(page_url):
        raise ValueError(f"Invalid page URL: {page_url!r}")

    response = requests.get(page_url, headers=HEADERS, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    image_urls = set()

    # Check common regular and lazy-loaded image attributes.
    image_attributes = (
        "src",
        "data-src",
        "data-original",
        "data-lazy-src",
        "data-url",
    )

    for img in soup.find_all("img"):
        for attribute in image_attributes:
            raw_url = (img.get(attribute) or "").strip()

            if not raw_url or raw_url.startswith(("data:", "blob:", "#")):
                continue

            image_url = urljoin(page_url, raw_url)
            if is_http_url(image_url):
                image_urls.add(image_url)

        # Some sites store multiple image URLs in srcset.
        for attribute in ("srcset", "data-srcset"):
            srcset = (img.get(attribute) or "").strip()
            for entry in srcset.split(","):
                raw_url = entry.strip().split(" ")[0]
                if not raw_url or raw_url.startswith(("data:", "blob:", "#")):
                    continue

                image_url = urljoin(page_url, raw_url)
                if is_http_url(image_url):
                    image_urls.add(image_url)

    return image_urls


def post_to_discord(image_url):
    image_response = requests.get(image_url, headers=HEADERS, timeout=30)
    image_response.raise_for_status()

    filename = Path(urlparse(image_url).path).name or "image.jpg"
    content_type = image_response.headers.get(
        "Content-Type", "application/octet-stream"
    )

    # Upload the image as an attachment, with no embed or message text.
    response = requests.post(
        WEBHOOK_URL,
        files={
            "files[0]": (
                filename,
                image_response.content,
                content_type,
            )
        },
        data={"payload_json": json.dumps({"embeds": []})},
        timeout=30,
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

        if not image_urls:
            print(f"No images found on {page_url}")
            continue

        for image_url in sorted(image_urls):
            if image_url in seen:
                continue

            try:
                post_to_discord(image_url)
            except requests.RequestException as error:
                print(f"Could not upload {image_url}: {error}")
                continue

            seen.add(image_url)
            save_seen(seen)
            time.sleep(2)


if __name__ == "__main__":
    main()
