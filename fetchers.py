import time
from datetime import datetime, timedelta, timezone
from threading import Lock

import feedparser
import requests

TIMEOUT = 8            # seconds to wait before giving up on a request
CACHE_TTL = 600        # 10 minutes, in seconds
DHAKA = timezone(timedelta(hours=6))

# Some services ask visitors to say who they are.
HEADERS = {"User-Agent": "morning-dashboard/1.0 (learning project)"}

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

# Words that mark a headline as defense news (English and Bangla)
DEFENSE_WORDS = [
    "army", "military", "defence", "defense", "navy", "air force",
    "troops", "missile", "border",
    "সেনা", "সামরিক", "প্রতিরক্ষা", "নৌ", "বিমান বাহিনী",
]

# Each defense source: (region, source name, RSS address, keywords or None)
DEFENSE_FEEDS = [
    ("World", "Defense News", "https://www.defensenews.com/arc/outboundfeeds/rss/?outputType=xml", None),
    ("World", "Breaking Defense", "https://breakingdefense.com/feed/", None),
    ("Bangladesh", "Daily Star", "https://www.thedailystar.net/frontpage/rss.xml", DEFENSE_WORDS),
    ("Bangladesh", "Prothom Alo", "https://www.prothomalo.com/feed/", DEFENSE_WORDS),
]

ITEMS_PER_REGION = 3   # 3 world + 3 Bangladesh = 6 items per card

_cache = {}            # key -> (time saved, value)
_lock = Lock()         # keeps the cache safe if two requests arrive at once


def _today():
    """Return today's date in Dhaka, as a short text like 2026-12-25."""
    return datetime.now(DHAKA).strftime("%Y-%m-%d")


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
                headers=HEADERS,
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


def _aqi_label(aqi):
    """Turn the US air quality number into a plain word."""
    if aqi <= 50:
        return "Good"
    if aqi <= 100:
        return "Moderate"
    if aqi <= 150:
        return "Unhealthy for sensitive groups"
    if aqi <= 200:
        return "Unhealthy"
    if aqi <= 300:
        return "Very unhealthy"
    return "Hazardous"


def get_air_quality():
    def load():
        r = requests.get(
            "https://air-quality-api.open-meteo.com/v1/air-quality",
            params={"latitude": 23.8103, "longitude": 90.4125, "current": "us_aqi,pm2_5"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        current = r.json()["current"]
        aqi = round(current["us_aqi"])
        return {
            "aqi": aqi,
            "pm25": round(current["pm2_5"]),
            "label": _aqi_label(aqi),
        }

    return _cached("air", load)


def get_prayer_times():
    def load():
        r = requests.get(
            "https://api.aladhan.com/v1/timingsByCity",
            params={"city": "Dhaka", "country": "Bangladesh", "method": 1},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        timings = r.json()["data"]["timings"]
        prayers = [("Fajr", "Fajr"), ("Dhuhr", "Dhuhr"), ("Asr", "Asr"),
                   ("Maghrib", "Maghrib"), ("Isha", "Isha")]
        # Times look like "05:12 (+06)". We keep only "05:12".
        return [{"name": label, "time": timings[key].split(" ")[0]}
                for key, label in prayers]

    return _cached("prayer-" + _today(), load)


def get_history():
    def load():
        now = datetime.now(DHAKA)
        url = (
            "https://en.wikipedia.org/api/rest_v1/feed/onthisday/events/"
            f"{now.month:02d}/{now.day:02d}"
        )
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        events = r.json()["events"][:3]
        return [{"year": e["year"], "text": e["text"]} for e in events]

    return _cached("history-" + _today(), load)


def get_quote():
    def load():
        r = requests.get(
            "https://zenquotes.io/api/today",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        q = r.json()[0]
        return {"text": q["q"], "author": q["a"]}

    return _cached("quote-" + _today(), load)


def _collect(feed_list):
    """Read RSS feeds and return up to ITEMS_PER_REGION items per region."""
    items = []
    for region in ("World", "Bangladesh"):
        region_items = []
        for feed_region, source, url, *rest in feed_list:
            if feed_region != region:
                continue
            keywords = rest[0] if rest else None
            try:
                r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
                r.raise_for_status()
            except requests.RequestException:
                continue  # skip this source and try the next one
            feed = feedparser.parse(r.content)
            for entry in feed.entries:
                if len(region_items) >= ITEMS_PER_REGION:
                    break
                title = entry.get("title", "(no title)")
                if keywords and not any(k in title.lower() for k in keywords):
                    continue  # not defense news, skip it
                region_items.append({
                    "region": region,
                    "title": title,
                    "link": entry.get("link", "#"),
                    "source": source,
                })
        items.extend(region_items)
    return items


def get_headlines():
    def load():
        items = _collect(NEWS_FEEDS)
        if not items:
            raise RuntimeError("No headlines could be loaded")
        return items

    return _cached("headlines", load)


def get_defense():
    def load():
        items = _collect(DEFENSE_FEEDS)
        if not items:
            raise RuntimeError("No defense news could be loaded")
        return items

    return _cached("defense", load)
