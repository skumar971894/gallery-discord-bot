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
    if SEEN_FILE.exists():
        return set(json.loads(SEEN_FILE.read_text()))
    return set()


def save_seen(seen):
    SEEN_FILE.write_text(json.dumps(sorted(seen), indent=2))


def extract_image_urls(page_url):
    response = requests.get(
        page_url,
        headers={"User-Agent": "PersonalGalleryLinkBot/1.0"},
        timeout=20,
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    image_urls = set()

    for img in soup.select("img[src], img[data-src]"):
        raw_url = img.get("src") or img.get("data-src")
        image_url = urljoin(page_url, raw_url)

        if urlparse(image_url).scheme in {"http", "https"}:
            image_urls.add(image_url)

    return image_urls


def post_to_discord(image_url, source_page):
    response = requests.post(
        WEBHOOK_URL,
        json={
            "embeds": [{
                "title": "New image link",
                "url": source_page,
                "description": (
                    f"[Open image]({image_url}) · "
                    f"[Open source page]({source_page})"
                ),
                "image": {"url": image_url},
            }]
        },
        timeout=20,
    )
    response.raise_for_status()


def main():
    seen = load_seen()

    pages = [
        line.strip()
        for line in PAGES_FILE.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]

    for page_url in pages:
        try:
            for image_url in sorted(extract_image_urls(page_url)):
                if image_url in seen:
                    continue

                post_to_discord(image_url, page_url)
                seen.add(image_url)
                save_seen(seen)
                time.sleep(2)

        except requests.RequestException as error:
            print(f"Could not process {page_url}: {error}")


if __name__ == "__main__":
    main()
