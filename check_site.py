import requests

url = "https://e-hentai.org/cosplay"

try:
    r = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=15,
    )
    print("HTTP status:", r.status_code)
    print("Final URL:", r.url)
    print("Page preview:", r.text[:300].replace("\n", " "))

    if r.status_code != 200 or "text/html" not in r.headers.get("content-type", ""):
        raise SystemExit("Check failed; stop here.")
except requests.RequestException as e:
    raise SystemExit(f"Request failed; stop here: {e}")
