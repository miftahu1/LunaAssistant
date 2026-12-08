"""Turns what you said into an action + a reply. No Qt here.

Add your own skills by adding a rule to Brain._rules() (regex -> handler method).
Handlers return a Result: what Luna says, her mood (drives the animation), and an
optional UI action for the overlay ("quit", "hide", "mute", "bigger", ...).
A handler that returns None means "not me", and the next rule is tried.
"""
import ast
import json
import operator
import os
import random
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

import config as C
import system_ops as ops
import web_info
from understand import canonicalize


@dataclass
class Result:
    say: str
    mood: str = "neutral"          # neutral | happy | sad | surprised | confused | error
    ui: Optional[tuple] = None     # e.g. ("quit",), ("move", "top left")
    follow_up: bool = False        # she asked a yes/no question: listen for the answer after speaking
    show: str = ""                 # longer text for the speech bubble only (she speaks `say`)


# ------------------------------------------------------------------ text helpers
FILLER_START = re.compile(
    r"^(?:(?:hey|hi|hello|ok|okay|yo|please|luna|could you|can you|would you|will you|"
    r"i want you to|i'd like you to|i would like you to|i need you to|i want to|let's|lets|just|kindly|go ahead and)\b[\s,]*)+")
FILLER_END = re.compile(r"\b(please|for me|right now|now|thanks|thank you|luna)$")


def light(text):
    # keeps + * ( ) = ^ so maths like "5 + 3" survives
    t = text.lower().replace("\u2019", "'")
    t = re.sub(r"[^a-z0-9%'\s.:/+*()=^-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def normalize(text):
    t = light(text).replace(".", " ").replace(":", " ").replace("/", " ")
    t = re.sub(r"\s+", " ", t).strip()
    prev = None
    while prev != t:
        prev = t
        t = FILLER_START.sub("", t).strip()
        t = FILLER_END.sub("", t).strip()
    return t


UNITS = {"zero": 0, "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
         "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
         "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
        "eighty": 80, "ninety": 90}
DUR_UNIT = {"second": 1, "seconds": 1, "sec": 1, "secs": 1, "minute": 60, "minutes": 60, "min": 60,
            "mins": 60, "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600}


def num_from_words(tokens):
    if len(tokens) == 1 and re.fullmatch(r"\d+(?:\.\d+)?", tokens[0]):
        return float(tokens[0])
    total, seen = 0, False
    for tok in tokens:
        if tok in UNITS:
            total += UNITS[tok]
        elif tok in TENS:
            total += TENS[tok]
        else:
            return None
        seen = True
    return total if seen else None


def parse_duration(t):
    """'set a timer for twenty five minutes' -> 1500.0 (seconds); None if no duration."""
    toks = t.split()
    total, found = 0.0, False
    for i, tok in enumerate(toks):
        if tok not in DUR_UNIT:
            continue
        n = None
        if i >= 2 and toks[i - 2] == "half":
            n = 0.5
        else:
            for k in (2, 1):
                if i - k >= 0:
                    n = num_from_words(toks[i - k:i])
                    if n is not None:
                        break
        if n is None:
            continue
        total += n * DUR_UNIT[tok]
        found = True
    if found:
        hm = re.search(r"\b(hour|hours|minute|minutes|min|mins) and a half\b", t)
        if hm:
            total += 0.5 * DUR_UNIT[hm.group(1)]
    return total if found else None


def fmt_duration(sec):
    sec = int(round(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} hour{'s' if h != 1 else ''}")
    if m:
        parts.append(f"{m} minute{'s' if m != 1 else ''}")
    if s and not h:
        parts.append(f"{s} second{'s' if s != 1 else ''}")
    return " and ".join(parts) or "a moment"


def strip_target(s):
    s = re.sub(r"\b(the|my|app|application|program|window|windows|please)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# ------------------------------------------------------------------ maths
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def math_expression(text):
    """Turn spoken maths ('20 percent of 450', '2 to the power of 8') into Python, or None."""
    s = " " + text.lower().replace("?", " ").replace(",", "") + " "
    s = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\b", r"(\1/100)*", s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s+percent\s+of\b", r"(\1/100)*", s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*(?:%|percent)(?!\s*of)", r"(\1/100)", s)
    s = re.sub(r"\bto the power of\b|\bpower of\b|\braised to\b|\bto the power\b", "**", s)
    s = re.sub(r"\bsquared\b", "**2", s)
    s = re.sub(r"\bcubed\b", "**3", s)
    s = re.sub(r"\bmultiplied by\b|\btimes\b|\bx\b", "*", s)
    s = re.sub(r"\bdivided by\b|\bover\b", "/", s)
    s = re.sub(r"\bplus\b", "+", s)
    s = re.sub(r"\bminus\b", "-", s)
    s = re.sub(r"\bpoint\b", ".", s)
    s = s.replace("^", "**").strip()
    if not re.search(r"\d", s) or not re.fullmatch(r"[0-9+\-*/().\s]+", s):
        return None
    return s


def safe_eval(expr):
    """Evaluate plain arithmetic only (no names, no calls)."""
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            a, b = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(b) > 1000:
                raise ValueError("exponent too large")
            return _OPS[type(node.op)](a, b)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError("not allowed")
    return ev(ast.parse(expr, mode="eval"))


def fmt_number(v):
    if isinstance(v, float):
        v = round(v, 6)
        if v.is_integer():
            v = int(v)
    return f"{v:,}"


# ------------------------------------------------------------------ notes (saved in ~/.luna)
NOTES_PATH = os.path.join(C.USER_DIR, "notes.json")


def _notes_load():
    try:
        with open(NOTES_PATH, "r", encoding="utf-8") as f:
            return [str(x) for x in json.load(f) if str(x).strip()]
    except Exception:
        return []


def _notes_save(notes):
    os.makedirs(C.USER_DIR, exist_ok=True)
    tmp = NOTES_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(notes, f, ensure_ascii=False, indent=2)
    os.replace(tmp, NOTES_PATH)


JOKES = [
    "Why did the computer go to the doctor? It caught a virus.",
    "I would tell you a UDP joke, but you might not get it.",
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "There are ten kinds of people: those who understand binary, and those who don't.",
    "Why was the laptop cold? It left its Windows open.",
    "I told my computer I needed a break. Now it won't stop sending me vacation ads.",
    "What do you call a cat who loves coding? A purr-grammer.",
]
POKES = ["Hm? Did you call me?", "Hehe, that tickles.", "Need something?", "I'm right here!", "Nya~", "Yes yes, I'm awake!"]


# ------------------------------------------------------------------ helpers for the newer features
import math
SHOP_PATH = os.path.join(C.USER_DIR, "shopping.json")


def _json_load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return [str(x) for x in json.load(f) if str(x).strip()]
    except Exception:
        return []


def _json_save(path, items):
    os.makedirs(C.USER_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def join_and(items):
    items = [str(x) for x in items]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def fmt_clock(seconds):
    """873 -> '14:33'; 3723 -> '1:02:03'. Rounds up, so the last second still reads 00:01."""
    sec = max(0, int(math.ceil(seconds)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def fmt_amount(v):
    if abs(v) >= 100:
        return f"{round(v):,}"
    if abs(v) >= 1:
        return f"{round(v, 2):g}"
    return f"{round(v, 4):g}"


# length, mass and volume: factor to the base unit (metres, kilograms, litres)
UNITS = {}


def _unit(names, category, factor, display):
    for name in names:
        UNITS[name] = (category, factor, display)


_unit(["km", "kilometer", "kilometers", "kilometre", "kilometres"], "length", 1000.0, "kilometres")
_unit(["m", "meter", "meters", "metre", "metres"], "length", 1.0, "metres")
_unit(["cm", "centimeter", "centimeters", "centimetre", "centimetres"], "length", 0.01, "centimetres")
_unit(["mm", "millimeter", "millimeters", "millimetre", "millimetres"], "length", 0.001, "millimetres")
_unit(["mile", "miles", "mi"], "length", 1609.344, "miles")
_unit(["yard", "yards", "yd", "yds"], "length", 0.9144, "yards")
_unit(["foot", "feet", "ft"], "length", 0.3048, "feet")
_unit(["inch", "inches"], "length", 0.0254, "inches")
_unit(["kg", "kilo", "kilos", "kilogram", "kilograms"], "mass", 1.0, "kilograms")
_unit(["g", "gram", "grams"], "mass", 0.001, "grams")
_unit(["lb", "lbs", "pound", "pounds"], "mass", 0.45359237, "pounds")
_unit(["oz", "ounce", "ounces"], "mass", 0.028349523125, "ounces")
_unit(["l", "litre", "litres", "liter", "liters"], "volume", 1.0, "litres")
_unit(["ml", "millilitre", "millilitres", "milliliter", "milliliters"], "volume", 0.001, "millilitres")
_unit(["gallon", "gallons"], "volume", 3.785411784, "gallons")
_unit(["cup", "cups"], "volume", 0.2365882365, "cups")

TEMPS = {"celsius": ("C", "degrees Celsius"), "centigrade": ("C", "degrees Celsius"), "c": ("C", "degrees Celsius"),
         "fahrenheit": ("F", "degrees Fahrenheit"), "f": ("F", "degrees Fahrenheit"),
         "kelvin": ("K", "kelvin"), "k": ("K", "kelvin")}

CURRENCIES = {
    "dollar": "USD", "dollars": "USD", "usd": "USD", "us dollar": "USD", "us dollars": "USD",
    "euro": "EUR", "euros": "EUR", "eur": "EUR",
    "pound sterling": "GBP", "pounds sterling": "GBP", "gbp": "GBP",
    "british pound": "GBP", "british pounds": "GBP",
    "rupee": "INR", "rupees": "INR", "inr": "INR", "indian rupee": "INR", "indian rupees": "INR",
    "yen": "JPY", "jpy": "JPY", "yuan": "CNY", "cny": "CNY", "won": "KRW", "krw": "KRW",
    "aud": "AUD", "australian dollar": "AUD", "australian dollars": "AUD",
    "cad": "CAD", "canadian dollar": "CAD", "canadian dollars": "CAD",
    "chf": "CHF", "swiss franc": "CHF", "swiss francs": "CHF",
    "dirham": "AED", "dirhams": "AED", "aed": "AED",
}
CURRENCY_NAMES = {"USD": "US dollars", "EUR": "euros", "GBP": "pounds sterling", "INR": "rupees",
                  "JPY": "yen", "CNY": "yuan", "KRW": "won", "AUD": "Australian dollars",
                  "CAD": "Canadian dollars", "CHF": "Swiss francs", "AED": "dirhams"}


def _to_kelvin(x, scale):
    if scale == "C":
        return x + 273.15
    if scale == "F":
        return (x - 32) * 5 / 9 + 273.15
    return x


def _from_kelvin(k, scale):
    if scale == "C":
        return k - 273.15
    if scale == "F":
        return (k - 273.15) * 9 / 5 + 32
    return k


def convert_units(amount, a, b):
    """('currency', from_code, to_code) | ('unit', value, from_name, to_name) | None."""
    a, b = a.strip().lower(), b.strip().lower()
    ca, cb = CURRENCIES.get(a), CURRENCIES.get(b)
    if a in ("pound", "pounds") and cb:          # "10 pounds to rupees" means sterling
        ca = "GBP"
    if b in ("pound", "pounds") and ca:
        cb = "GBP"
    if ca and cb:
        return ("currency", ca, cb)
    ta, tb = TEMPS.get(a), TEMPS.get(b)
    if ta and tb:
        return ("unit", _from_kelvin(_to_kelvin(amount, ta[0]), tb[0]), ta[1], tb[1])
    ua, ub = UNITS.get(a), UNITS.get(b)
    if ua and ub and ua[0] == ub[0]:
        return ("unit", amount * ua[1] / ub[1], ua[2], ub[2])
    return None


FACTS = [
    "Honey hardly ever spoils. Archaeologists have found edible honey in ancient Egyptian tombs.",
    "Octopuses have three hearts and blue blood.",
    "A group of flamingos is called a flamboyance.",
    "Wombats make cube-shaped droppings.",
    "Bananas are berries, but strawberries are not.",
    "Sharks were around before trees existed.",
    "Venus takes longer to spin once than it takes to orbit the Sun.",
    "Your brain uses about a fifth of your body's energy, even though it is only about two percent of your weight.",
    "There are more trees on Earth than stars in the Milky Way.",
    "Bees can recognise human faces.",
]

ENCOURAGEMENTS = [
    "Small steps still move you forward.",
    "You don't have to be perfect to make progress today.",
    "Every expert was once a beginner.",
    "Take a breath. You're doing better than you think.",
    "Do one small thing now that your future self will thank you for.",
    "Done is better than perfect.",
]


HELP_SAID = ("I can do timers and alarms, music, volume, apps and websites, the weather, facts and definitions, "
             "conversions, notes, a shopping list and some fun. The full list is in my bubble!")

HELP_SHOWN = (
    "Here's what I can do:\n"
    "\u2022 Time and date: what time is it, what's the date\n"
    "\u2022 Timers and alarms: timers with a countdown above my head, alarms, reminders, focus sessions\n"
    "\u2022 Music: play or pause, next or previous song, play a song\n"
    "\u2022 Volume: volume up or down, set it to 40, mute\n"
    "\u2022 Apps and sites: open or close apps, open YouTube, ChatGPT or Gmail, search the web\n"
    "\u2022 Computer: screenshots, battery, how my computer is doing, open Downloads\n"
    "\u2022 Info: weather, who is or what is (Wikipedia), define a word, convert units and money\n"
    "\u2022 Maths: 15 times 3, 20 percent of 450\n"
    "\u2022 Lists: notes and a shopping list\n"
    "\u2022 Fun: fun facts, jokes, coin flips, dice, encouragement\n"
    "\u2022 Me: bigger, smaller, move to a corner, hide, go to sleep"
)


class Brain:
    ANSWER_WINDOW = 20             # seconds she waits for a yes or no
    YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "please", "definitely", "absolutely", "show"}
    NO = {"no", "nope", "nah", "never", "skip", "dont", "not"}
    ANSWER_WORDS = YES | NO | {"thanks", "thank", "you", "i", "do", "would", "like", "want", "it", "that", "me", "to", "go", "ahead", "of", "course"}

    def __init__(self, cfg, notify=None, ring=None, stop_ring=None, is_ringing=None):
        self.cfg = cfg
        self.notify = notify or (lambda msg: None)     # speaks a message (reminders)
        self.ring = ring or self.notify                # timers, alarms and breaks: ring until touched
        self.stop_ring = stop_ring or (lambda: None)
        self.is_ringing = is_ringing or (lambda: False)
        self.index = ops.AppIndex()
        self._timers = []
        self._lock = threading.Lock()
        self._rule_cache = None
        self._last_said = ""
        self._pending = None           # a yes/no question she asked, and when it stops waiting
        self._display = None           # the timer shown above her head: {"end": monotonic time}
        self._repeat = None            # a repeating reminder
        self._repeat_token = 0
        self._pomodoro = None          # a focus session
        self._pomo_token = 0
        self._fact_last = -1
        self._quote_last = -1

    # ---------------------------------------------------------------- entry point
    def handle(self, text):
        try:
            raw = light(text)
            t = canonicalize(normalize(text))
            if not t:   # e.g. "okay", "hello Luna": the filler stripper ate everything
                t = canonicalize(re.sub(r"\bluna\b", "", raw).strip())
            answered = self._answer_pending(raw)
            if answered is not None:
                return answered
            for pattern, fn in self._rules():
                m = re.search(pattern, t)
                if m:
                    res = fn(t, m, raw)
                    if res is not None:
                        if res.say and fn != self.k_repeat:
                            self._last_said = res.say
                        return res
            return Result("Sorry, I didn't catch what to do with that.", "confused")
        except Exception as ex:                                  # never crash the assistant
            return Result(f"Oops, something went wrong: {ex}", "error")

    def _answer_pending(self, raw):
        """If she just asked a yes or no question, answer it. Otherwise return None."""
        pending, self._pending = self._pending, None
        if not pending or time.monotonic() > pending["expires"]:
            return None
        words = re.findall(r"[a-z']+", raw)
        if not words or len(words) > 4:
            return None                                     # a new request, not an answer
        if not all(w in self.ANSWER_WORDS for w in words):
            return None                                     # "screen grab please" is a request, not a yes
        if any(w in self.NO for w in words):
            return Result("Okay, no countdown then.", "neutral")
        if any(w in self.YES for w in words):
            return self._show_countdown(pending)
        return None

    # ---------------------------------------------------------------- rule table
    def _rules(self):
        if self._rule_cache:
            return self._rule_cache
        R = []
        add = lambda pat, fn: R.append((pat, fn))

        # -- about Luna herself (checked first so "close luna" isn't "close an app")
        add(r"\b(good ?bye|bye( bye)?|see you( later| soon)?|see ya|good night|goodnight)\b", self.k_bye)
        add(r"\b(quit|exit|close|shut ?down|turn off|stop|kill)\s+(luna|yourself|the assistant|assistant)\b", self.k_bye)
        add(r"\b(stop listening|mute (the )?(mic|microphone|yourself)|turn off (the )?(mic|microphone)|go deaf|don'?t listen)\b", self.k_mute_mic)
        add(r"\b(hide|go hide|peek|go away|disappear|get out of (the )?way|hide yourself)\b", self.k_hide)
        add(r"\b(come back|come out|show yourself|show up|unhide|come here|appear|come over)\b", self.k_show)
        add(r"\b(bigger|larger|enlarge|grow|zoom in|increase your size|make yourself big)\b", lambda t, m, r: Result("Like this?", "happy", ("bigger",)))
        add(r"\b(smaller|shrink|tiny|zoom out|decrease your size|reduce your size|make yourself small)\b", lambda t, m, r: Result("Okay, a bit smaller.", "neutral", ("smaller",)))
        add(r"\b(top|bottom|upper|lower)\s*(left|right)\b", self.k_move)
        add(r"\b(go to sleep|take a nap|nap time|sleep mode|go sleep)\b", lambda t, m, r: Result("Okay... wake me if you need me...", "neutral", ("sleep",)))

        # -- clock. Order matters: cancel first, alarms before timers, repeats before one-off timers.
        add(r"\b(cancel|stop|clear|delete|turn off|end)\b.*\b(timers?|alarms?|reminders?|reminding|pomodoro|focus|countdown)\b", self.k_cancel_timer)
        add(r"\balarm\b|\bwake me\b|\bremind me at\b|\bget me up\b", self.k_alarm)
        add(r"\bremind me (?:every|each)\b|\b(?:every|each) \d+ (?:second|minute|hour)s?\b", self.k_remind_every)
        add(r"\bpomodoro\b|\bfocus (?:session|sprint|mode|timer)\b", self.k_pomodoro)
        add(r"\btimer\b|\breminder\b|\bremind me\b|\btimer for\b", self.k_timer)
        add(r"\bdate\b|\bwhat day\b|\bday is it\b|^(?:the )?date$", self.k_date)
        add(r"^(?!.*\b(?:weather|forecast|temperature|rain|snow)\b)(?=.*\btime\b)(?=.*\b(?:what|tell|know|current|check|is it|now)\b).*$|^(?:the )?time$|^clock$", self.k_time)

        # -- music & volume (before generic open/close)
        add(r"\bvolume\b.*?\b(\d{1,3})\b|\bset\b.*\b(?:to|at)\s+(\d{1,3})\b.*\b(volume|sound)\b", self.k_volume_set)
        add(r"\bvolume\b.*\b(?:to|at)\s+((?:(?:zero|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|one|two|three|four|five|six|seven|eight|nine|a hundred|one hundred|hundred)\s*)+)(?:percent)?$", self.k_volume_set_words)
        add(r"\b(full|max|maximum) volume\b", lambda t, m, r: self._vol_set(100))
        add(r"\b(volume up|turn (it |the volume |the sound |the music )?up|louder|increase (the )?volume|raise (the )?volume|volume increase|more volume)\b", lambda t, m, r: self._vol_step("up"))
        add(r"\b(volume down|turn (it |the volume |the sound |the music )?down|quieter|softer|lower (the )?volume|decrease (the )?volume|reduce (the )?volume|volume decrease|less volume)\b", lambda t, m, r: self._vol_step("down"))
        add(r"^(mute|unmute)( the)?( sound| volume| audio| computer| laptop| pc| speakers?)?$", self.k_mute_sound)
        add(r"\b(next|skip|forward)\b.*\b(song|track|music|one|this)\b|^(next|skip)( it)?$|\b(change|switch)\b.*\b(song|track|music)\b", lambda t, m, r: self._media("next", "Skipping to the next song."))
        add(r"\b(previous|last|before)\b.*\b(song|track|music|one)\b|^(previous|go back|back|rewind)$|\bgo back\b.*\b(song|track)\b|\bprevious\b", lambda t, m, r: self._media("prev", "Going back to the previous song."))
        add(r"^(pause|stop)( the)?( music| song| track| playback| playing| it| this)?$|\bpause\b", lambda t, m, r: self._media("playpause", "Paused."))
        add(r"^(play|resume|continue|unpause|start)( the)?( music| song| track| playback| playing| it)?$|\bresume\b", lambda t, m, r: self._media("playpause", "Okay, playing."))
        add(r"^play (.+)$", self.k_play)

        # -- computer
        add(r"\bscreen ?shot\b", lambda t, m, r: Result("Say cheese!", "happy", ("screenshot",)))
        add(r"\block\b.*\b(computer|pc|laptop|screen|system|device)\b|^lock( it| up)?$", self.k_lock)
        add(r"\bbattery\b|\bpower level\b|\bcharge left\b|\bhow much (?:charge|power) (?:is )?left\b", self.k_battery)
        add(r"\b(cpu|processor|memory|ram|disk space|storage space)\b|how(?:'s| is| s)? (?:my |the )?(?:computer|pc|laptop|system) (?:doing|running|performing)|\b(?:computer|system) (?:health|status)\b", self.k_system)
        add(r"^(?:open|show|go to|bring up)\s+(?:my |the )?(downloads|documents|pictures|photos|desktop|music|videos|home)(?: folder)?$", self.k_folder)
        add(r"^(?:force )?(?:close|quit|exit|kill|terminate|end|shut) (?:down )?(.+)$", self.k_close)
        add(r"^(?:open|launch|start|run|fire up|bring up|load) (?:up )?(.+)$", self.k_open)
        add(r"^(?:search|google|look up|search for|search the web for|search google for)\s+(?:for\s+)?(.+)$", self.k_search)

        # -- info, lists, maths and fun
        add(r"\bweather\b|\bforecast\b|\btemperature\b|\bwill it (?:rain|snow)\b|\bis it (?:raining|snowing|hot|cold)\b|\bumbrella\b|\bneed a jacket\b", self.k_weather)
        add(r"^(?:add|put|include) (.+?) (?:to|on|in) (?:my |the )?(?:shopping|grocery) list$", self.k_shop_add)
        add(r"^(?:remove|take|delete|cross|scratch) (.+?) (?:from|off) (?:my |the )?(?:shopping|grocery) list$", self.k_shop_remove)
        add(r"^(?:clear|empty|erase|reset|delete) (?:my |the )?(?:shopping|grocery) list$", self.k_shop_clear)
        add(r"^(?:read|show|tell me|list|what'?s on|what is on|what'?s|what is)\s+(?:on\s+)?(?:my |the )?(?:shopping|grocery) list$", self.k_shop_read)
        add(r"\b(?:take|make|write|add|save) (?:a |an )?note\b|^(?:note|remember) (?:that|to|about)\b", self.k_note_add)
        add(r"^(?:read|show|tell me|list|what are|what'?s|what is)\s+(?:back\s+)?(?:all\s+)?(?:my\s+)?notes?$|^my notes$", self.k_note_read)
        add(r"^(?:clear|delete|erase)\s+(?:all\s+)?(?:my\s+)?notes?$", self.k_note_clear)
        add(r"\bflip (?:a |the )?coin\b|\bcoin toss\b|\bheads or tails\b", lambda t, m, r: Result(random.choice(["Heads!", "Tails!"]), "happy"))
        add(r"\broll\b.*\b(?:die|dice|sided)\b", self.k_dice)
        add(r"\brandom number\b|\bpick (?:a |me a )?(?:random )?number\b", self.k_random_number)
        add(r"^(?:convert|change|how many|how much is|how much|what is|what'?s|whats)?\s*(\d+(?:\.\d+)?)\s*([a-z][a-z ]*?)\s+(?:to|in|into)\s+(?:an? |the )?([a-z][a-z ]*)$", self.k_convert)
        add(r"\b(?:calculate|compute|solve|work out|what(?:'s| is| s| are)?|how much is)\b.*\d|\d\s*(?:plus|minus|times|divided by|multiplied by|percent of|squared)\b", self.k_math)
        add(r"^define (.+)$", self.k_define)
        add(r"^(?:definition of|meaning of|what(?:'s| is) the meaning of) (.+)$", self.k_define)
        add(r"^what (?:does|do) (.+?) mean$", self.k_define)
        add(r"\bfun fact\b|\bsomething interesting\b|\brandom fact\b", self.k_fact)
        add(r"\bmotivate me\b|\binspire me\b|\bencourage me\b|\bcheer me up\b|\bmotivation\b", self.k_motivate)

        # -- chit-chat
        add(r"\b(tell me a joke|joke|make me laugh)\b", lambda t, m, r: Result(random.choice(JOKES), "happy"))
        add(r"^(?:help|help me|what can i say|what can i ask)$|\bwhat (?:all )?(?:can|could) you (?:do|help with)\b|\bwhat (?:are|r) (?:your|you) (?:commands|features|abilities|able to do|capable of)\b|\blist (?:of )?(?:all )?(?:your |the )?(?:commands|features|abilities|things)\b", self.k_help)
        add(r"\b(who are you|what is your name|what's your name|your name)\b", lambda t, m, r: Result("I'm Luna, your desktop assistant. Nice to meet you!", "happy"))
        add(r"\b(how are you|how are you doing|how's it going)\b", lambda t, m, r: Result("I'm doing great, thanks for asking!", "happy"))
        add(r"\b(i love you|love you|you're (the best|awesome|cute))\b", lambda t, m, r: Result("Aww, you're making me blush!", "happy"))
        add(r"\b(thank you|thanks|thx)\b", lambda t, m, r: Result("You're welcome!", "happy"))
        add(r"\b(are you there|can you hear me|you there)\b", lambda t, m, r: Result("Yep, I'm right here!", "happy"))
        add(r"^(hi|hello|hey|yo|good (morning|afternoon|evening))$", self.k_hello)
        add(r"^(?:say that again|repeat that|say it again|what did you say|come again)$", self.k_repeat)

        # -- "what is X" / "who is X": last, so every more specific rule gets a chance first
        add(r"^(?:what(?:'s| is| are)|who(?:'s| is| was| are)|tell me about|know about)\s+(?:the |a |an )?(.+)$", self.k_wiki)
        self._rule_cache = R
        return R

    # ---------------------------------------------------------------- new features (lists, units, words, fun)
    def k_shop_add(self, t, m, raw):
        items = [x.strip() for x in re.split(r",| and ", m.group(1)) if x.strip()]
        if not items:
            return Result("What should I add?", "confused")
        shop = _json_load(SHOP_PATH) + items
        _json_save(SHOP_PATH, shop)
        return Result(f"Added {join_and(items)} to your shopping list.", "happy")

    def k_shop_read(self, t, m, raw):
        shop = _json_load(SHOP_PATH)
        if not shop:
            return Result("Your shopping list is empty.", "neutral")
        n = len(shop)
        tail = " and more." if n > 10 else "."
        return Result(f"You need {n} thing{'s' if n != 1 else ''}: {join_and(shop[:10])}{tail}", "neutral")

    def k_shop_remove(self, t, m, raw):
        item = m.group(1).strip()
        shop = _json_load(SHOP_PATH)
        keep = [x for x in shop if x.lower() != item.lower()]
        if len(keep) == len(shop):
            return Result(f"I couldn't find {item} on your shopping list.", "confused")
        _json_save(SHOP_PATH, keep)
        return Result(f"Removed {item} from your shopping list.", "neutral")

    def k_shop_clear(self, t, m, raw):
        if not _json_load(SHOP_PATH):
            return Result("Your shopping list is already empty.", "neutral")
        _json_save(SHOP_PATH, [])
        return Result("I cleared your shopping list.", "neutral")

    def k_convert(self, t, m, raw):
        amount = float(m.group(1))
        res = convert_units(amount, m.group(2), m.group(3))
        if res is None:
            return None
        if res[0] == "currency":
            return self._convert_currency(amount, res[1], res[2])
        _, value, from_name, to_name = res
        return Result(f"{fmt_amount(amount)} {from_name} is about {fmt_amount(value)} {to_name}.", "happy")

    def _convert_currency(self, amount, frm, to):
        ok, rates = web_info.exchange_rates(frm)
        if not ok:
            return Result("I can't reach the exchange rate service right now.", "sad")
        if to not in rates:
            return Result(f"I don't have a rate for {to} yet.", "confused")
        value = amount * float(rates[to])
        return Result(f"{fmt_amount(amount)} {CURRENCY_NAMES.get(frm, frm)} is about "
                      f"{fmt_amount(value)} {CURRENCY_NAMES.get(to, to)}.", "happy")

    def k_define(self, t, m, raw):
        word = next((g for g in m.groups() if g), "").strip()
        if not word:
            return None
        if len(word.split()) > 2:
            return Result("I can look up one word or a short phrase at a time.", "confused")
        ok, text = web_info.define(word)
        if ok:
            return Result(text, "neutral")
        if text == "notfound":
            return Result(f"I couldn't find a definition for {word}.", "confused")
        return Result("I can't reach the dictionary right now.", "sad")

    def k_fact(self, t, m, raw):
        i = random.randrange(len(FACTS))
        if i == self._fact_last and len(FACTS) > 1:
            i = (i + 1) % len(FACTS)
        self._fact_last = i
        return Result(FACTS[i], "happy")

    def k_motivate(self, t, m, raw):
        i = random.randrange(len(ENCOURAGEMENTS))
        if i == self._quote_last and len(ENCOURAGEMENTS) > 1:
            i = (i + 1) % len(ENCOURAGEMENTS)
        self._quote_last = i
        return Result(ENCOURAGEMENTS[i], "happy")

    # ---------------------------------------------------------------- handlers
    def k_bye(self, t, m, raw):
        return Result("Bye bye! See you soon.", "happy", ("quit",))

    def k_mute_mic(self, t, m, raw):
        return Result("Okay, I'll stop listening. Double-click me when you need me.", "neutral", ("mute",))

    def k_hide(self, t, m, raw):
        return Result("Okay, I'll be over here.", "neutral", ("hide",))

    def k_show(self, t, m, raw):
        return Result("I'm back!", "happy", ("show",))

    def k_move(self, t, m, raw):
        corner = f"{m.group(1)} {m.group(2)}"
        return Result(f"Moving to the {corner} corner.", "neutral", ("move", corner))

    def k_hello(self, t, m, raw):
        h = datetime.now().hour
        part = "morning" if h < 12 else "afternoon" if h < 18 else "evening"
        return Result(f"Hello! Good {part}. What can I do for you?", "happy")

    def k_help(self, t, m, raw):
        return Result(HELP_SAID, "happy", show=HELP_SHOWN)

    def k_repeat(self, t, m, raw):
        return Result(self._last_said or "I haven't said anything yet.", "neutral")

    def k_time(self, t, m, raw):
        now = datetime.now()
        return Result("It's " + now.strftime("%I:%M %p").lstrip("0") + ".", "neutral")

    def k_date(self, t, m, raw):
        now = datetime.now()
        return Result("Today is " + now.strftime("%A, %B ") + str(now.day) + ".", "neutral")

    def k_battery(self, t, m, raw):
        b = ops.battery()
        if b is None:
            return Result("I can't read a battery on this computer.", "confused")
        pct, plugged = b
        return Result(f"Battery is at {pct} percent" + (" and charging." if plugged else "."),
                      "sad" if (pct < 20 and not plugged) else "neutral")

    # -- clock extras
    def _schedule(self, secs, msg, kind="timer", end=None):
        """When `secs` have passed: ring for timers and alarms, just speak for reminders."""
        def fire():
            with self._lock:
                if self._display and end is not None and self._display.get("end") == end:
                    self._display = None
            (self.ring if kind in ("timer", "alarm") else self.notify)(msg)
        timer = threading.Timer(secs, fire)
        timer.daemon = True
        timer.start()
        with self._lock:
            self._timers = [x for x in self._timers if x.is_alive()] + [timer]
        return timer

    def k_timer(self, t, m, raw):
        secs = parse_duration(t)
        if not secs or secs <= 0:
            return Result("For how long? Try saying set a timer for five minutes.", "confused")
        label = None
        lm = re.search(r"\bto (.+)$", t) if "remind" in t else None
        if lm:
            label = lm.group(1).strip()
        msg = f"Time to {label}!" if label else f"Your {fmt_duration(secs)} timer is done!"
        end = time.monotonic() + secs
        self._schedule(secs, msg, kind="timer", end=end)
        self._pending = {"end": end, "expires": time.monotonic() + self.ANSWER_WINDOW}
        ask = "Do you want me to show the countdown above my head?"
        if label:
            return Result(f"Okay, I'll remind you in {fmt_duration(secs)}. {ask}", "happy", follow_up=True)
        return Result(f"Timer set for {fmt_duration(secs)}. {ask}", "happy", follow_up=True)

    def _show_countdown(self, pending):
        if pending["end"] - time.monotonic() <= 0:
            return Result("That timer has already finished.", "neutral")
        with self._lock:
            self._display = {"end": pending["end"]}
        return Result("Okay, I'll show the countdown above my head.", "happy")

    def question_open(self):
        """True while she is waiting for a yes or no, so the tick and cross should be showing."""
        p = self._pending
        return bool(p) and time.monotonic() <= p["expires"]

    def display_text(self):
        """What the countdown above her head should read right now, or None when nothing is shown."""
        with self._lock:
            d = self._display
        if not d:
            return None
        left = d["end"] - time.monotonic()
        if left <= 0:
            with self._lock:
                self._display = None
            return None
        return fmt_clock(left)

    def k_alarm(self, t, m, raw):
        text = raw.replace(".", "")
        tm = (re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text)
              or re.search(r"\b(?:at|for) (\d{1,2})(?::(\d{2}))?()", text))
        if not tm:
            return Result("What time should I set it for? Say something like wake me up at 7 am.", "confused")
        hour, minute, ampm = int(tm.group(1)), int(tm.group(2) or 0), tm.group(3)
        if minute > 59 or hour > 23 or (ampm and not 1 <= hour <= 12):
            return Result("I didn't catch that time. Try something like 6 30 pm.", "confused")
        if ampm:
            candidates = [hour % 12 + (12 if ampm == "pm" else 0)]
        elif hour > 12 or hour == 0:
            candidates = [hour]
        else:                                   # "7" could be 7 am or 7 pm: take whichever comes next
            candidates = [hour % 12, hour % 12 + 12]
        now = datetime.now()
        targets = []
        for hh in candidates:
            when = now.replace(hour=hh, minute=minute, second=0, microsecond=0)
            if when <= now:
                when += timedelta(days=1)
            targets.append(when)
        when = min(targets)
        label = None
        lm = re.search(r"\bto (.+)$", t) if "remind" in t else None
        if lm:
            label = lm.group(1).strip()
        msg = f"Time to {label}!" if label else "Wake up! Your alarm is going off."
        self._schedule((when - now).total_seconds(), msg, kind="alarm")
        at = when.strftime("%I:%M %p").lstrip("0")
        day = "" if when.date() == now.date() else " tomorrow"
        if label:
            return Result(f"Okay, I'll remind you at {at}{day}.", "happy")
        return Result(f"Alarm set for {at}{day}.", "happy")

    def k_cancel_timer(self, t, m, raw):
        with self._lock:
            live = [x for x in self._timers if x.is_alive()]
            for x in self._timers:
                x.cancel()
            self._timers.clear()
            self._display = None
            repeat, self._repeat = self._repeat, None
            self._repeat_token += 1
            pomo, self._pomodoro = self._pomodoro, None
        if repeat and repeat.get("timer"):
            repeat["timer"].cancel()
        was_ringing = bool(self.is_ringing())
        self.stop_ring()
        parts = []
        if live:
            parts.append("timers and alarms")
        if repeat:
            parts.append("reminders")
        if pomo:
            parts.append("focus session")
        if parts:
            return Result("Cancelled your " + " and ".join(parts) + ".", "neutral")
        if was_ringing:
            return Result("Okay, I've stopped the alarm.", "neutral")
        return Result("You don't have any timers or alarms running.", "neutral")

    def k_remind_every(self, t, m, raw):
        part = re.split(r"\b(?:every|each)\b", t, maxsplit=1)[-1]
        secs = parse_duration(part)
        if not secs or secs <= 0:
            return Result("How often? Try: remind me every 30 minutes to drink water.", "confused")
        lm = re.search(r"\bto (.+)$", t)
        if not lm:
            return Result("What should I remind you about? Try: remind me every 30 minutes to stretch.", "confused")
        task = lm.group(1).strip()
        self._start_repeat(secs, f"Reminder: {task}!")
        return Result(f"Okay, I'll remind you to {task} every {fmt_duration(secs)}.", "happy")

    def _start_repeat(self, period, msg):
        with self._lock:
            if self._repeat and self._repeat.get("timer"):
                self._repeat["timer"].cancel()
            self._repeat_token += 1
            token = self._repeat_token
            self._repeat = {"period": period, "msg": msg, "token": token, "timer": None}
        self._repeat_tick(token)

    def _repeat_tick(self, token):
        with self._lock:
            r = self._repeat
            if not r or r["token"] != token:
                return
            timer = threading.Timer(r["period"], self._repeat_fire, args=(token,))
            timer.daemon = True
            r["timer"] = timer
        timer.start()

    def _repeat_fire(self, token):
        with self._lock:
            r = self._repeat
            if not r or r["token"] != token:
                return
            msg = r["msg"]
        self.notify(msg)
        self._repeat_tick(token)

    def k_pomodoro(self, t, m, raw):
        work = min(parse_duration(t) or 25 * 60, 4 * 3600)
        with self._lock:
            self._pomo_token += 1
            token = self._pomo_token
            self._pomodoro = {"work": work, "break": 5 * 60, "phase": "work", "round": 1, "token": token}
        self._pomo_schedule(work, token)
        return Result(f"Focus session started: {fmt_duration(work)} of work, then a five minute break. "
                      f"I'll let you know when it's time.", "happy")

    def _pomo_schedule(self, secs, token):
        timer = threading.Timer(secs, self._pomo_fire, args=(token,))
        timer.daemon = True
        with self._lock:
            self._timers = [x for x in self._timers if x.is_alive()] + [timer]
        timer.start()

    def _pomo_fire(self, token):
        with self._lock:
            p = self._pomodoro
            if not p or p["token"] != token:
                return
            if p["phase"] == "work":
                p["phase"] = "break"
                secs = p["break"]
                msg = "Time for a break! Stretch, drink some water and rest your eyes."
            else:
                p["phase"] = "work"
                p["round"] += 1
                secs = p["work"]
                msg = f"Break's over. Round {p['round']}: back to focus!"
        self.ring(msg)
        self._pomo_schedule(secs, token)

    # -- music/volume
    def _media(self, action, ok_msg):
        ok, msg = ops.media(action)
        return Result(ok_msg, "neutral") if ok else Result(msg or "I couldn't control the music.", "sad")

    def _vol_step(self, direction):
        ok, msg = ops.volume_step(direction)
        return Result("Volume up." if direction == "up" else "Volume down.", "neutral") if ok else Result(msg, "sad")

    def _vol_set(self, pct):
        ok, msg = ops.volume_set(pct)
        return Result(f"Volume set to {pct} percent.", "neutral") if ok else Result(msg, "sad")

    def k_volume_set(self, t, m, raw):
        n = next((g for g in m.groups() if g and g.isdigit()), None)
        if n is None:
            return None
        # "volume up 10" is a nudge, not "set to 10"
        if re.search(r"\b(up|down|increase|decrease|raise|lower|louder|quieter)\b", t) and not re.search(r"\b(to|at)\s+\d", t):
            return None
        return self._vol_set(max(0, min(100, int(n))))

    def k_volume_set_words(self, t, m, raw):
        toks = [w for w in m.group(1).split() if w not in ("a",)]
        if toks and toks[-1] == "hundred" and len(toks) <= 2:
            return self._vol_set(100)
        n = num_from_words(toks)
        return self._vol_set(max(0, min(100, int(n)))) if n is not None else None

    def k_mute_sound(self, t, m, raw):
        ok, msg = ops.volume_mute_toggle()
        return Result("Okay." if ok else msg, "neutral" if ok else "sad")

    def k_play(self, t, m, raw):
        q = m.group(1).strip()
        if q in ("music", "some music", "a song", "something", "song", "songs"):
            return self._media("playpause", "Okay, playing.")
        service = self.cfg.get("music_service", "spotify")
        sm = re.search(r"\s+(?:on|in|using|with)\s+(spotify|youtube(?: music)?)$", q)
        if sm:
            service = "youtube" if sm.group(1).startswith("youtube") else "spotify"
            q = q[:sm.start()].strip()
        ok, where = ops.play_song_search(q, service)
        if not ok:
            return Result("I couldn't open a search for that.", "sad")
        return Result(f"Searching {'Spotify' if where == 'spotify' else 'YouTube'} for {q}.", "happy")

    # -- computer extras
    def k_system(self, t, m, raw):
        st = ops.system_status()
        if st is None:
            return Result("I need the psutil package to check your computer.", "error")
        cpu, ram, disk = st
        busy = cpu > 90 or ram > 90
        text = f"Your processor is at {cpu} percent, memory at {ram} percent and disk at {disk} percent."
        if busy:
            text += " Things are running pretty hot!"
        return Result(text, "sad" if busy else "neutral")

    def k_folder(self, t, m, raw):
        name = m.group(1)
        ok, msg = ops.open_folder(name)
        if ok:
            return Result(f"Opening your {name}.", "happy")
        return Result(msg or f"I couldn't open your {name}.", "sad")

    # -- apps
    def k_open(self, t, m, raw):
        dm = re.search(r"\b([a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|co|edu|gov|app|dev|ai|in|uk|me|tv))\b", raw)
        if dm:
            ops.open_url("https://" + dm.group(1))
            return Result(f"Opening {dm.group(1)}.", "happy")
        target = strip_target(m.group(1))
        if not target:
            return None
        custom = self.cfg.get("custom_apps") or {}
        in_custom = any(k.lower() == target for k in custom)
        # Websites first (so "open youtube" opens the site), unless you registered your own app
        if not in_custom and target in ops.SITES:
            ops.open_url(ops.SITES[target])
            return Result(f"Opening {target}.", "happy")
        ok, name = ops.open_app(target, self.index, custom)
        if ok:
            return Result(f"Opening {name}.", "happy")
        if re.search(r"\.[a-z]{2,}$", target.replace(" ", "")):
            url = target.replace(" ", "")
            ops.open_url(url if url.startswith("http") else "https://" + url)
            return Result(f"Opening {url}.", "happy")
        return Result(f"I couldn't find an app called {target}.", "sad")

    def k_close(self, t, m, raw):
        force = t.startswith("force ")
        target = strip_target(m.group(1))
        if not target:
            return None
        ok, why = ops.close_app(target, force=force)
        if ok:
            return Result(f"Closed {target}.", "happy")
        msgs = {
            "notrunning": (f"I don't see {target} running.", "confused"),
            "refused": (f"I'd rather not close {target}, it could break your desktop.", "surprised"),
            "stubborn": (f"{target.title()} didn't close. It may be asking to save something. "
                         f"Say force close {target} if you're sure.", "error"),
            "unsupported": ("I need the psutil package to close apps.", "error"),
        }
        text, mood = msgs.get(why, (f"I couldn't close {target}.", "sad"))
        return Result(text, mood)

    def k_search(self, t, m, raw):
        q = m.group(1).strip()
        site = "google"
        sm = re.search(r"\s+(?:on|in)\s+(youtube|google)$", q)
        if sm:
            site, q = sm.group(1), q[:sm.start()].strip()
        ops.web_search(q, site)
        return Result(f"Searching {'YouTube' if site == 'youtube' else 'Google'} for {q}.", "happy")

    def k_lock(self, t, m, raw):
        ok, msg = ops.lock_screen()
        return Result("Locking your screen.", "neutral") if ok else Result(msg, "sad")

    # -- info
    def k_weather(self, t, m, raw):
        tomorrow = bool(re.search(r"\btomorrow\b", t))
        place = ""
        pm = re.search(r"\b(?:in|at|for)\s+(.+)$", t)
        if pm:
            place = re.sub(r"\b(today|tonight|tomorrow|now|right now|like|please|this (?:morning|afternoon|evening))\b", " ", pm.group(1))
            place = re.sub(r"\s+", " ", place).strip()
        if not place:
            place = (self.cfg.get("weather_city") or "").strip()
        if not place:
            return Result("Which city? Say something like weather in London, or set weather_city in your settings.", "confused")
        ok, text = web_info.weather(place, tomorrow=tomorrow)
        if ok:
            return Result(text, "neutral")
        if text == "notfound":
            return Result(f"I couldn't find a place called {place}.", "confused")
        return Result("I can't reach the weather service right now.", "sad")

    def k_wiki(self, t, m, raw):
        topic = m.group(1).strip()
        if len(topic) < 3 or len(topic.split()) > 6 or re.search(r"\b(you|your|yourself|me|my|i|we|our|it|this|that|up)\b", topic):
            return None
        ok, text = web_info.wiki_summary(topic)
        if ok:
            return Result(text, "neutral")
        if text == "notfound":
            return Result(f"I couldn't find anything about {topic} on Wikipedia.", "confused")
        if text == "ambiguous":
            return Result(f"{topic.title()} could mean a few things. Try being more specific.", "confused")
        return Result("I can't reach Wikipedia right now.", "sad")

    # -- notes
    def k_note_add(self, t, m, raw):
        body = re.sub(r"^.*?\b(?:note|remember)\b\s*(?:that|saying|about|to|down)?\s*", "", t, count=1).strip()
        if not body:
            return Result("What should I write down?", "confused")
        notes = _notes_load()
        notes.append(body)
        _notes_save(notes)
        return Result("Got it, I added that to your notes.", "happy")

    def k_note_read(self, t, m, raw):
        notes = _notes_load()
        if not notes:
            return Result("Your notes are empty.", "neutral")
        words = ["One", "Two", "Three", "Four", "Five"]
        shown = notes[:5]
        parts = [f"{words[i]}: {n}." for i, n in enumerate(shown)]
        head = f"You have {len(notes)} note{'s' if len(notes) != 1 else ''}. "
        tail = f" And {len(notes) - 5} more." if len(notes) > 5 else ""
        return Result(head + " ".join(parts) + tail, "neutral")

    def k_note_clear(self, t, m, raw):
        if not _notes_load():
            return Result("You don't have any notes.", "neutral")
        try:
            os.remove(NOTES_PATH)
        except FileNotFoundError:
            pass
        return Result("I cleared your notes.", "neutral")

    # -- fun
    def k_dice(self, t, m, raw):
        sm = re.search(r"(\d+)\s*-?\s*sided", t)
        sides = int(sm.group(1)) if sm else 6
        if not 2 <= sides <= 1000:
            return Result("Pick a die with between 2 and 1000 sides.", "confused")
        return Result(f"I rolled a {random.randint(1, sides)}!", "happy")

    def k_random_number(self, t, m, raw):
        rm = re.search(r"(\d+)\s+(?:and|to)\s+(\d+)", t)
        lo, hi = (int(rm.group(1)), int(rm.group(2))) if rm else (1, 100)
        if lo > hi:
            lo, hi = hi, lo
        return Result(f"Your number is {random.randint(lo, hi)}.", "happy")

    def k_math(self, t, m, raw):
        body = re.sub(r"\bluna\b", " ", raw)
        body = re.sub(r"^.*?\b(?:calculate|compute|solve|work out|what(?:'s| is| s| are)?|how much is)\b", "", body, count=1)
        body = re.sub(r"\b(?:is|equals|equal to|equal)\s*$", "", body.strip(" ?!.=")).strip()
        expr = math_expression(body)
        if expr is None:
            return None
        try:
            value = safe_eval(expr)
        except ZeroDivisionError:
            return Result("You can't divide by zero, silly!", "confused")
        except Exception:
            return None
        return Result(f"That's {fmt_number(value)}.", "happy")
