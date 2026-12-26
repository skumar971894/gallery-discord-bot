from io import BytesIO
from PIL import Image
import json
import os
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
BASE_DIR = Path(__file__).resolve().parent  # cron starts in another folder
PAGES_FILE = BASE_DIR / "pages.txt"
SEEN_FILE = BASE_DIR / "seen.json"
MAX_BYTES = 10 * 1024 * 1024  # Discord's default upload limit
EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
}
HEADERS = {"User-Agent": "PersonalGalleryLinkBot/1.0"}


def load_seen():
    if not SEEN_FILE.exists():
        return set()
    # A damaged file stops the run, instead of reposting everything.
    return set(json.loads(SEEN_FILE.read_text(encoding="utf-8")))


def save_seen(seen):
    temp = SEEN_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(sorted(seen), indent=2), encoding="utf-8")
    temp.replace(SEEN_FILE)


def is_http_url(value):
    try:
        parsed = urlparse(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


def largest_from_srcset(srcset):
    best_url, best_size = None, -1.0
    # Split on whitespace so that commas inside URLs survive.
    tokens = srcset.split()
    url = None
    for token in tokens:
        if url is None:
            url = token.strip(",")
            if token.endswith(","):  # entry with no size
                if best_size < 0:
                    best_url, best_size = url, 0.0
                url = None
            continue
        descriptor, _, rest = token.partition(",")
        try:
            size = float(descriptor[:-1])
        except ValueError:
            size = 0.0
        if size > best_size:
            best_url, best_size = url, size
        url = rest or None
    if url and best_size < 0:
        best_url = url
    return best_url


def extract_image_urls(page_url):
    response = requests.get(page_url, headers=HEADERS, timeout=20)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    image_urls = set()

    for img in soup.find_all("img"):
        # One URL per <img>: largest srcset, then lazy attributes, then src.
        candidates = [
            largest_from_srcset(img.get("data-srcset") or ""),
            largest_from_srcset(img.get("srcset") or ""),
        ] + [
            img.get(name)
            for name in ("data-original", "data-lazy-src", "data-src", "data-url", "src")
        ]
        for raw_url in candidates:
            raw_url = (raw_url or "").strip()
            if not raw_url or raw_url.startswith(("data:", "blob:", "#")):
                continue
            image_url = urljoin(page_url, raw_url)
            if is_http_url(image_url):
                image_urls.add(image_url)
                break

    return image_urls


def post_to_discord(image_url):
    """Return True if posted, False if this file can never be posted."""
    image = requests.get(image_url, headers=HEADERS, timeout=30)
    image.raise_for_status()

    content_type = image.headers.get("Content-Type", "").split(";")[0].strip().lower()
    if content_type not in EXTENSIONS or len(image.content) > MAX_BYTES:
        print(f"Skipping (unsupported type or too large): {image_url}")
        return False
        
    width, height = Image.open(BytesIO(image.content)).size
    if min(width, height) < 800:
        print(f"Skipping small image {width}x{height}: {image_url}")
        return False
    
    stem = Path(urlparse(image_url).path).stem[:80] or "image"
    filename = stem + EXTENSIONS[content_type]

    for _ in range(3):
        response = requests.post(
            WEBHOOK_URL,
            files={"files[0]": (filename, image.content, content_type)},
            timeout=30,
        )
        if response.status_code != 429:
            break
        time.sleep(float(response.headers.get("Retry-After", 5)))

    if not response.ok:
        # Don't use raise_for_status here: it would log the secret webhook URL.
        raise requests.RequestException(f"Discord returned {response.status_code}")
    return True


def main():
    if not WEBHOOK_URL:
        raise RuntimeError("DISCORD_WEBHOOK_URL is not set")

    seen = load_seen()
    pages = [
        line.strip()
        for line in PAGES_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    print(f"--- Run started {time.strftime('%Y-%m-%d %H:%M:%S')}")

    for page_url in pages:
        if not is_http_url(page_url):
            print(f"Skipping invalid page URL: {page_url!r}")
            continue

        try:
            image_urls = extract_image_urls(page_url)
        except requests.RequestException as error:
            print(f"Could not process {page_url}: {error}")
            continue

        print(f"{page_url}: {len(image_urls)} images found")

        for image_url in sorted(image_urls - seen):
            try:
                post_to_discord(image_url)
            except requests.RequestException as error:
                # Connection errors can include the webhook URL.
                print(f"Could not upload {image_url}: {str(error).replace(urlparse(WEBHOOK_URL).path or WEBHOOK_URL, '[webhook]')}")
                continue

            seen.add(image_url)
            save_seen(seen)
            time.sleep(2)


if __name__ == "__main__":
    main()
