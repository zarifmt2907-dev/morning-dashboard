import time
from threading import Lock

import feedparser
import requests

TIMEOUT = 8            # seconds to wait before giving up on a request
CACHE_TTL = 600        # 10 minutes, in seconds

# Each city: (name, latitude, longitude)
CITIES = [
    ("Dhaka", 23.8103, 90.4125),
    ("Chattogram", 22.3569, 91.7832),
    ("Saidpur", 25.7791, 88.9026),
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
        # One request for all three cities, instead of three separate requests.
        lats = ",".join(str(lat) for _, lat, _ in CITIES)
        lons = ",".join(str(lon) for _, _, lon in CITIES)
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lats,
                "longitude": lons,
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min",
                "timezone": "Asia/Dhaka",
                "forecast_days": 1,
            },
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        data = r.json()

        # With several cities, Open-Meteo returns a list: one entry per city, in the same order.
        results = []
        for (name, _, _), city_data in zip(CITIES, data):
            results.append({
                "city": name,
                "temp": round(city_data["current"]["temperature_2m"]),
                "humidity": city_data["current"]["relative_humidity_2m"],
                "wind": round(city_data["current"]["wind_speed_10m"]),
                "high": round(city_data["daily"]["temperature_2m_max"][0]),
                "low": round(city_data["daily"]["temperature_2m_min"][0]),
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