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
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

import config as C
import system_ops as ops
import web_info


@dataclass
class Result:
    say: str
    mood: str = "neutral"          # neutral | happy | sad | surprised | confused | error
    ui: Optional[tuple] = None     # e.g. ("quit",), ("move", "top left")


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


class Brain:
    def __init__(self, cfg, notify=None):
        self.cfg = cfg
        self.notify = notify or (lambda msg: None)      # called (from a timer thread) when a timer fires
        self.index = ops.AppIndex()
        self._timers = []
        self._lock = threading.Lock()
        self._rule_cache = None
        self._last_said = ""

    # ---------------------------------------------------------------- entry point
    def handle(self, text):
        try:
            raw = light(text)
            t = normalize(text)
            if not t:   # e.g. "thank you", "hello Luna": the filler stripper ate everything
                t = re.sub(r"\bluna\b", "", raw).strip()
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

        # -- clock (alarm before timer: "remind me at 5" is an alarm, "remind me in 5 minutes" a timer)
        add(r"\b(cancel|stop|clear|delete)\b.*\b(timers?|alarms?)\b", self.k_cancel_timer)
        add(r"\balarm\b|\bwake me\b|\bremind me at\b", self.k_alarm)
        add(r"\b(set|start|create|make)\b.*\btimer\b|\bremind me\b|\btimer for\b", self.k_timer)
        add(r"\bwhat(?:'s|s| is)? (?:the |today'?s? )?(?:date|day)\b|\btoday'?s? date\b|\bwhat day\b|^(?:the )?date$", self.k_date)
        add(r"\bwhat(?:'s|s| is)?(?: the)? (?:current )?time\b|\bwhat time\b|\bcurrent time\b|\btell me the time\b|\btime (?:is it|now)\b|^(?:the )?time$|^clock$", self.k_time)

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
        add(r"\bbattery\b", self.k_battery)
        add(r"\b(cpu|processor|memory|ram|disk space|storage space)\b|how(?:'s| is| s)? (?:my |the )?(?:computer|pc|laptop|system) (?:doing|running|performing)|\b(?:computer|system) (?:health|status)\b", self.k_system)
        add(r"^(?:open|show|go to|bring up)\s+(?:my |the )?(downloads|documents|pictures|photos|desktop|music|videos|home)(?: folder)?$", self.k_folder)
        add(r"^(?:force )?(?:close|quit|exit|kill|terminate|end|shut) (?:down )?(.+)$", self.k_close)
        add(r"^(?:open|launch|start|run|fire up|bring up|load) (?:up )?(.+)$", self.k_open)
        add(r"^(?:search|google|look up|search for|search the web for|search google for)\s+(?:for\s+)?(.+)$", self.k_search)

        # -- info, notes, maths and fun
        add(r"\bweather\b|\bforecast\b|\bwill it (?:rain|snow)\b|\bis it (?:raining|snowing)\b", self.k_weather)
        add(r"\b(?:take|make|write|add|save) (?:a |an )?note\b|^(?:note|remember) (?:that|to|about)\b", self.k_note_add)
        add(r"^(?:read|show|tell me|list|what are|what'?s|what is)\s+(?:back\s+)?(?:all\s+)?(?:my\s+)?notes?$|^my notes$", self.k_note_read)
        add(r"^(?:clear|delete|erase)\s+(?:all\s+)?(?:my\s+)?notes?$", self.k_note_clear)
        add(r"\bflip (?:a |the )?coin\b|\bcoin toss\b|\bheads or tails\b", lambda t, m, r: Result(random.choice(["Heads!", "Tails!"]), "happy"))
        add(r"\broll\b.*\b(?:die|dice|sided)\b", self.k_dice)
        add(r"\brandom number\b|\bpick (?:a |me a )?(?:random )?number\b", self.k_random_number)
        add(r"\b(?:calculate|compute|solve|work out|what(?:'s| is| s| are)?|how much is)\b.*\d|\d\s*(?:plus|minus|times|divided by|multiplied by|percent of|squared)\b", self.k_math)

        # -- chit-chat
        add(r"\b(tell me a joke|joke|make me laugh)\b", lambda t, m, r: Result(random.choice(JOKES), "happy"))
        add(r"\b(what can you do|help|what are your commands|what do you do)\b", self.k_help)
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
        return Result("I can tell the time and date, check the weather, look things up on Wikipedia, "
                      "do sums, take notes, set timers and alarms, flip a coin, check on your computer, "
                      "open apps and folders, play music, change the volume and take screenshots. "
                      "Just say Luna first!", "happy")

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
    def _schedule(self, secs, msg):
        def fire():
            self.notify(msg)
        timer = threading.Timer(secs, fire)
        timer.daemon = True
        timer.start()
        with self._lock:
            self._timers = [x for x in self._timers if x.is_alive()] + [timer]

    def k_timer(self, t, m, raw):
        secs = parse_duration(t)
        if not secs or secs <= 0:
            return Result("For how long? Try saying set a timer for five minutes.", "confused")
        label = None
        lm = re.search(r"\bto (.+)$", t) if "remind" in t else None
        if lm:
            label = lm.group(1).strip()
        msg = f"Time to {label}!" if label else f"Your {fmt_duration(secs)} timer is done!"
        self._schedule(secs, msg)
        if label:
            return Result(f"Okay, I'll remind you in {fmt_duration(secs)}.", "happy")
        return Result(f"Timer set for {fmt_duration(secs)}.", "happy")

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
        self._schedule((when - now).total_seconds(), msg)
        at = when.strftime("%I:%M %p").lstrip("0")
        day = "" if when.date() == now.date() else " tomorrow"
        if label:
            return Result(f"Okay, I'll remind you at {at}{day}.", "happy")
        return Result(f"Alarm set for {at}{day}.", "happy")

    def k_cancel_timer(self, t, m, raw):
        with self._lock:
            n = sum(1 for x in self._timers if x.is_alive())
            for x in self._timers:
                x.cancel()
            self._timers.clear()
        return Result("Cancelled your timers and alarms." if n else "You don't have any timers or alarms running.", "neutral")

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
