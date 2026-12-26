import time
from collections import deque
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

import bot  # reuses the functions in bot.py

MAX_PAGES = 30   # pages visited per run
MAX_DEPTH = 2    # clicks away from a start page
MAX_POSTS = 50   # uploads per run
DELAY = 2        # seconds between pages
SKIP = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".zip", ".pdf", ".mp4")

robots = {}


def allowed(url):
    parts = urlparse(url)
    root = f"{parts.scheme}://{parts.netloc}"
    if root not in robots:
        parser = RobotFileParser()
        try:
            r = requests.get(root + "/robots.txt", headers=bot.HEADERS, timeout=20)
            if r.status_code >= 500 or r.status_code in (401, 403):
                parser.disallow_all = True
            else:
                parser.parse(r.text.splitlines() if r.ok else [])
        except requests.RequestException:
            parser.disallow_all = True
        robots[root] = parser
    return robots[root].can_fetch(bot.HEADERS["User-Agent"], url)


def find_links(url):
    r = requests.get(url, headers=bot.HEADERS, timeout=20)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    host = urlparse(url).netloc
    for a in soup.find_all("a", href=True):
        link = urldefrag(urljoin(url, a["href"]))[0]
        parts = urlparse(link)
        if (bot.is_http_url(link) and parts.netloc == host
                and not parts.path.lower().endswith(SKIP)):
            yield link


def main():
    if not bot.WEBHOOK_URL:
        raise RuntimeError("DISCORD_WEBHOOK_URL is not set")

    seen = bot.load_seen()
    starts = [
        line.strip()
        for line in bot.PAGES_FILE.read_text(encoding="utf-8").splitlines()
        if bot.is_http_url(line.strip())
    ]
    queue = deque((url, 0) for url in starts)
    queued = set(starts)
    visited = posted = 0

    while queue and visited < MAX_PAGES and posted < MAX_POSTS:
        page, depth = queue.popleft()
        if not allowed(page):
            print(f"Blocked by robots.txt: {page}")
            continue

        visited += 1
        print(f"Visiting: {page}")
        time.sleep(DELAY)
        try:
            images = bot.extract_image_urls(page)
            links = list(find_links(page)) if depth < MAX_DEPTH else []
        except requests.RequestException as error:
            print(f"Could not read {page}: {error}")
            continue

        for link in links:
            if link not in queued:
                queued.add(link)
                queue.append((link, depth + 1))

        for image in sorted(images - seen):
            if posted >= MAX_POSTS:
                break
            if not allowed(image):
                continue
            time.sleep(DELAY)
            try:
                sent = bot.post_to_discord(image)
            except requests.RequestException as error:
                print(f"Could not upload an image: {image} ({type(error).__name__})")
                continue
            posted += sent
            seen.add(image)
            bot.save_seen(seen)

    print(f"Done: {visited} pages, {posted} images posted")


if __name__ == "__main__":
    main()
