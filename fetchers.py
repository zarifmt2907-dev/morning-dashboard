import time
from threading import Lock

import feedparser
import requests

TIMEOUT = 8            # seconds to wait before giving up on a request
CACHE_TTL = 600        # 10 minutes, in seconds

# Each city: (name, query for the weather service)
CITIES = [
    ("Dhaka", "23.8103,90.4125"),
    ("Chattogram", "22.3569,91.7832"),
    ("Saidpur", "25.7791,88.9026"),
]

# Each news source: (region, source name, RSS address)
NEWS_FEEDS = [
    ("World", "BBC", "https://feeds.bbci.co.uk/news/rss.xml"),
    ("World", "CNN", "http://rss.cnn.com/rss/edition.rss"),
    ("Bangladesh", "Prothom Alo", "https://www.prothomalo.com/feed/"),
    ("Bangladesh", "Somoy TV", "https://www.somoynews.tv/rss/"),
]
ITEMS_PER_REGION = 3   # 3 world + 3 Bangladesh = 6 headlines

_cache = {}            # key -> (time saved, value)
_lock = Lock()         # keeps the cache safe if two requests arrive at once


def _cached(key, loader):
    """Return a saved value if it is fresh. Otherwise call loader() and save the result."""
    now = time.time()
    with _lock:
        if key in _cache:
            saved_at, value = _cache[key]
            if now - saved_at < CACHE_TTL:
                return value

    value = loader()  # if this raises an error, nothing is saved

    with _lock:
        _cache[key] = (time.time(), value)
    return value


def get_weather():
    def load():
        results = []
        for name, query in CITIES:
            r = requests.get(
                f"https://wttr.in/{query}",
                params={"format": "j1"},
                headers={"User-Agent": "morning-dashboard/1.0"},
                timeout=TIMEOUT,
            )
            r.raise_for_status()
            data = r.json()
            now = data["current_condition"][0]
            today = data["weather"][0]
            results.append({
                "city": name,
                "temp": round(float(now["temp_C"])),
                "humidity": now["humidity"],
                "wind": round(float(now["windspeedKmph"])),
                "high": round(float(today["maxtempC"])),
                "low": round(float(today["mintempC"])),
            })
        return results

    return _cached("weather", load)


def get_rates():
    def load():
        r = requests.get(
            "https://api.frankfurter.dev/v2/rates",
            params={"base": "USD", "quotes": "EUR,GBP"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        rows = r.json()
        return {row["quote"]: row["rate"] for row in rows}

    return _cached("rates", load)


def get_headlines():
    def load():
        items = []
        for region in ("World", "Bangladesh"):
            region_items = []
            for feed_region, source, url in NEWS_FEEDS:
                if feed_region != region:
                    continue
                try:
                    r = requests.get(url, timeout=TIMEOUT)
                    r.raise_for_status()
                except requests.RequestException:
                    continue  # skip this source and try the next one
                feed = feedparser.parse(r.content)
                for entry in feed.entries:
                    if len(region_items) >= ITEMS_PER_REGION:
                        break
                    region_items.append({
                        "region": region,
                        "title": entry.get("title", "(no title)"),
                        "link": entry.get("link", "#"),
                        "source": source,
                    })
            items.extend(region_items)
        if not items:
            raise RuntimeError("No headlines could be loaded")
        return items

    return _cached("headlines", load)
