"""Free lookups on the internet that need no account or API key. No Qt here.

  weather(place)     Open-Meteo (https://open-meteo.com), current conditions or tomorrow
  wiki_summary(topic) Wikipedia's short summary of an article

Each function returns (ok, text). When ok is False, text is a short reason:
  "offline" | "notfound" | "ambiguous"
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "Luna-desktop-assistant/1.0 (personal project)"
GEO_URL = "https://geocoding-api.open-meteo.com/v1/search?"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast?"
WIKI_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/"

# WMO weather codes used by Open-Meteo, in plain words for speech
WMO = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "foggy",
    51: "drizzling", 53: "drizzling", 55: "drizzling",
    56: "freezing drizzle", 57: "freezing drizzle",
    61: "raining", 63: "raining", 65: "raining heavily",
    66: "freezing rain", 67: "freezing rain",
    71: "snowing", 73: "snowing", 75: "snowing heavily", 77: "snowing",
    80: "showery", 81: "showery", 82: "very heavy showers",
    85: "snow showers", 86: "snow showers",
    95: "thunderstorming", 96: "thunderstorming with hail", 99: "thunderstorming with hail",
}


def _get_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def weather(place, tomorrow=False):
    """Current weather (or tomorrow's range) for a place name, e.g. 'London'."""
    try:
        geo = _get_json(GEO_URL + urllib.parse.urlencode(
            {"name": place, "count": 1, "language": "en", "format": "json"}))
    except Exception:
        return False, "offline"
    hits = geo.get("results") or []
    if not hits:
        return False, "notfound"
    p = hits[0]
    name = p.get("name") or place.title()

    params = {"latitude": p["latitude"], "longitude": p["longitude"], "timezone": "auto"}
    if tomorrow:
        params.update(daily="weather_code,temperature_2m_max,temperature_2m_min", forecast_days=2)
    else:
        params.update(current="temperature_2m,apparent_temperature,weather_code")
    try:
        data = _get_json(FORECAST_URL + urllib.parse.urlencode(params))
    except Exception:
        return False, "offline"

    try:
        if tomorrow:
            d = data["daily"]
            code = d["weather_code"][1]
            hi = round(d["temperature_2m_max"][1])
            lo = round(d["temperature_2m_min"][1])
            sky = WMO.get(code, "uncertain")
            return True, f"Tomorrow in {name} looks {sky}, between {lo} and {hi} degrees."
        cur = data["current"]
        temp = round(cur["temperature_2m"])
        feels = round(cur["apparent_temperature"])
        sky = WMO.get(cur.get("weather_code"))
    except (KeyError, IndexError, TypeError):
        return False, "offline"
    sky_txt = f" and {sky}" if sky else ""
    return True, f"It's {temp} degrees{sky_txt} in {name}, feels like {feels}."


def wiki_summary(topic):
    """The opening of the Wikipedia article for `topic`, shortened to a couple of sentences."""
    base = re.sub(r"\s+", " ", topic.strip())
    tries = []
    for cand in (base[:1].upper() + base[1:], base.title()):     # Wikipedia titles are case-sensitive
        if cand not in tries:
            tries.append(cand)
    for cand in tries:
        url = WIKI_URL + urllib.parse.quote(cand.replace(" ", "_"), safe="_()'")
        try:
            data = _get_json(url)
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                continue
            return False, "offline"
        except Exception:
            return False, "offline"
        if data.get("type") == "disambiguation":
            return False, "ambiguous"
        text = (data.get("extract") or "").strip()
        if text:
            return True, shorten(text)
    return False, "notfound"


def shorten(text, max_sentences=2, max_chars=260):
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = ""
    for sentence in parts[:max_sentences]:
        if out and len(out) + len(sentence) > max_chars:
            break
        out = (out + " " + sentence).strip()
    if len(out) > max_chars:
        out = out[:max_chars].rsplit(" ", 1)[0] + "..."
    return out


# ------------------------------------------------------------------ currency and dictionary
RATES_URL = "https://open.er-api.com/v6/latest/"        # no key; attribution to exchangerate-api.com
DICT_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/"   # no key
_rates_cache = {}                                        # base -> (time fetched, rates)
RATES_TTL = 3600                                         # rates update daily, so an hour is plenty


def exchange_rates(base):
    """(ok, {code: rate}) for 1 unit of `base`, e.g. 'USD'. Cached for an hour."""
    import time
    base = base.upper()
    cached = _rates_cache.get(base)
    if cached and time.monotonic() - cached[0] < RATES_TTL:
        return True, cached[1]
    try:
        data = _get_json(RATES_URL + urllib.parse.quote(base))
    except Exception:
        return False, "offline"
    rates = data.get("rates") if data.get("result") == "success" else None
    if not rates:
        return False, "offline"
    _rates_cache[base] = (time.monotonic(), rates)
    return True, rates


def define(word):
    """(ok, sentence) with the first dictionary definition of an English word."""
    try:
        data = _get_json(DICT_URL + urllib.parse.quote(word.strip().lower()))
    except urllib.error.HTTPError as ex:
        return False, "notfound" if ex.code == 404 else "offline"
    except Exception:
        return False, "offline"
    try:
        meaning = data[0]["meanings"][0]
        definition = meaning["definitions"][0]["definition"]
        part = meaning.get("partOfSpeech", "")
    except (KeyError, IndexError, TypeError):
        return False, "notfound"
    head = f"{word.strip().title()} ({part}): " if part else f"{word.strip().title()}: "
    return True, shorten(head + definition, max_sentences=1, max_chars=260)
