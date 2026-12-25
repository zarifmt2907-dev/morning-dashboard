from datetime import datetime, timedelta, timezone

from flask import Flask, render_template

from fetchers import (
    get_air_quality,
    get_defense,
    get_headlines,
    get_history,
    get_prayer_times,
    get_quote,
    get_weather,
)

app = Flask(__name__)

# Dhaka is UTC+6 all year, so we use a fixed offset.
DHAKA = timezone(timedelta(hours=6))


def get_greeting():
    now = datetime.now(DHAKA)
    minutes = now.hour * 60 + now.minute  # minutes since midnight

    if minutes <= 12 * 60:        # 00:00 to 12:00
        return "Good Morning"
    if minutes <= 16 * 60:        # 12:01 to 16:00
        return "Good Noon"
    if minutes <= 18 * 60:        # 16:01 to 18:00
        return "Good Afternoon"
    return "Good Evening"         # 18:01 to 23:59


@app.route("/")
def index():
    cards = {}
    loaders = [
        ("weather", get_weather),
        ("air", get_air_quality),
        ("prayer", get_prayer_times),
        ("quote", get_quote),
        ("headlines", get_headlines),
        ("defense", get_defense),
        ("history", get_history),
    ]
    for name, loader in loaders:
        try:
            cards[name] = {"ok": True, "data": loader()}
        except Exception as exc:  # one broken card must not break the page
            app.logger.warning("%s card failed: %s", name, exc)
            cards[name] = {
                "ok": False,
                "error": "Could not load this card right now. Try again in a few minutes.",
            }
    return render_template("index.html", cards=cards, greeting=get_greeting())


if __name__ == "__main__":
    app.run(debug=True)
