"""Paraphrases, typo correction, wake greetings, yes/no questions and the newer features."""
import os, sys, tempfile, types
TMP = tempfile.mkdtemp()
os.environ["HOME"] = TMP
os.environ["USERPROFILE"] = TMP
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# voice.py imports PySide6 at the top; these tests don't need a real window, so stub it out
qtcore = types.ModuleType("PySide6.QtCore")
class _QObject:
    def __init__(self, *a, **k): pass
class _Signal:
    def __init__(self, *a): pass
    def emit(self, *a): pass
    def connect(self, *a): pass
class _QTimer:
    @staticmethod
    def singleShot(ms, fn): pass
qtcore.QObject, qtcore.Signal, qtcore.QTimer = _QObject, _Signal, _QTimer
pyside = types.ModuleType("PySide6"); pyside.QtCore = qtcore
sys.modules.update({"PySide6": pyside, "PySide6.QtCore": qtcore})

import config as C                      # noqa: E402
import commands as new                  # noqa: E402
import web_info                         # noqa: E402
import system_ops as ops                # noqa: E402
from understand import canonicalize, fix_word   # noqa: E402
from voice import split_wake            # noqa: E402
from commands import normalize, FACTS, ENCOURAGEMENTS  # noqa: E402

fails = []
def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        fails.append(label)

def canon(s):
    return canonicalize(normalize(s))

# ---------- paraphrases are rewritten to the words the rules know
for said, want in [
    ("turn the volume up", "volume up"), ("make it louder", "volume up"),
    ("lower the volume", "volume down"), ("make it quieter", "volume down"),
    ("set a countdown for 5 minutes", "set a timer for 5 minutes"),
    ("screen grab please", "screenshot"), ("how hot is it outside", "weather outside"),
    ("write down eggs", "take a note eggs"), ("how much charge is left", "battery"),
    ("visit youtube", "open youtube"), ("take me to gmail", "open gmail"),
    ("go to sleep", "go to sleep"), ("tell me a fun fact", "fun fact"),
    ("inspire me", "motivate me"), ("play the next song", "next song"),
]:
    check(canon(said) == want, f"paraphrase {said!r} -> {want!r} (got {canon(said)!r})")

# ---------- typo correction only for distinctive keywords
check(fix_word("timmer") == "timer", "typo: timmer -> timer")
check(fix_word("batery") == "battery", "typo: batery -> battery")
check(fix_word("weathr") == "weather", "typo: weathr -> weather")
check(fix_word("volumes") == "volume", "plural: volumes -> volume")
for w in ["time", "times", "timed", "whether", "later", "tiles", "timer"]:
    check(fix_word(w) == w, f"ordinary word {w!r} is left alone")

# ---------- wake greetings
for said, want in [("Luna", ""), ("Hey Luna", ""), ("Yo Luna", ""), ("hello Luna", ""), ("hiya Luna", ""),
                   ("hey luna what time is it", "what time is it"), ("Yo, Luna, set a timer", "set a timer"),
                   ("hi Luna open chrome", "open chrome")]:
    check(split_wake(said) == want, f"wake {said!r} -> {want!r} (got {split_wake(said)!r})")
check(split_wake("what time is it") is None, "no wake word means not for her")

# ---------- the brain, with the internet and app-opening stubbed out
calls = {"urls": [], "volume": [], "rates": 0}
web_info._get_json = lambda url, timeout=8: (_ for _ in ()).throw(OSError("offline in tests"))
ops.open_url = lambda url: calls["urls"].append(url) or (True, "")
ops.volume_step = lambda d: calls["volume"].append(d) or (True, "")
cfg = dict(C.DEFAULTS, weather_city="London")
b = new.Brain(cfg, notify=lambda m: None)

check(b.handle("turn the volume up").say == "Volume up.", "turn the volume up works")
check(calls["volume"] == ["up"], "turn the volume up changes the volume")
check(b.handle("set a countdown for 2 minutes").say.startswith("Timer set for 2 minutes."), "countdown means timer")
r = b.handle("screen grab please")
check(r.ui == ("screenshot",), "screen grab takes a screenshot")
check("can't reach" in b.handle("how hot is it outside").say, "how hot is it -> weather")
check(b.handle("open chat gpt").say == "Opening chat gpt.", "spoken 'chat gpt' is recognised")
check(calls["urls"][-1] == "https://chatgpt.com", "chat gpt opens chatgpt.com")
b.handle("open facebook")
check(calls["urls"][-1] == "https://www.facebook.com", "facebook still works")
check(b.handle("i'm not sure whether to go").say.startswith("Sorry"), "'whether' does not trigger weather")
check(b.handle("time").say.startswith("It's "), "a bare 'time' asks the time")
check("can't reach" in b.handle("what's the weather at this time").say, "weather wins over time when both are said")
check("Which city" in new.Brain(dict(C.DEFAULTS, weather_city="")).handle("what's the weather").say,
      "weather without a city asks for one")

# ---------- timer countdown question
b = new.Brain(dict(C.DEFAULTS, weather_city=""), notify=lambda m: None)
r = b.handle("set a timer for 2 minutes")
check(r.follow_up is True and "show the countdown" in r.say, "setting a timer asks about the countdown")
check(b.handle("yes please").say == "Okay, I'll show the countdown above my head.", "yes shows the countdown")
shown = b.display_text()
check(shown is not None and shown.startswith("01:5") or shown == "02:00", f"countdown reads about two minutes ({shown})")
check(b.handle("cancel my timers").say.startswith("Cancelled your timers"), "cancel works while displayed")
check(b.display_text() is None, "cancelling removes the countdown")

b.handle("set a timer for 3 minutes")
check(b.handle("no thanks").say == "Okay, no countdown then.", "no skips the countdown")
check(b.display_text() is None, "no leaves nothing on screen")

b.handle("set a timer for 4 minutes")
b._pending["expires"] = 0                       # she stopped listening for an answer
check(not b.handle("yes").say.startswith("Okay, I'll show"), "a late yes is not treated as an answer")

b.handle("set a timer for 5 minutes")
check(b.handle("what time is it").say.startswith("It's "), "a new request clears the question")
check(b.display_text() is None, "the countdown is only shown after a yes")

b.handle("set a timer for 1 second")
b._pending = None
b._pending = {"end": 0, "expires": 10**12}      # timer already over
check(b.handle("yes").say == "That timer has already finished.", "yes after the timer ended says so")

# ---------- shopping list
b = new.Brain(cfg)
check(b.handle("add eggs and milk to my shopping list").say == "Added eggs and milk to your shopping list.", "shopping: add two items")
check(b.handle("put bread on my grocery list").say.startswith("Added bread"), "shopping: add via grocery list")
check(b.handle("what's on my shopping list").say.startswith("You need 3 things: eggs, milk and bread"), "shopping: read")
check(b.handle("take milk off my shopping list").say == "Removed milk from your shopping list.", "shopping: remove")
check(b.handle("clear my shopping list").say == "I cleared your shopping list.", "shopping: clear")
check(b.handle("read my shopping list").say == "Your shopping list is empty.", "shopping: empty")

# ---------- conversions
check(b.handle("convert 5 kilometres to miles").say == "5 kilometres is about 3.11 miles.", "convert km to miles")
check(b.handle("100 fahrenheit in celsius").say == "100 degrees Fahrenheit is about 37.78 degrees Celsius.", "convert F to C")
check(b.handle("what is 10 kg in pounds").say == "10 kilograms is about 22.05 pounds.", "convert kg to pounds")
check(b.handle("convert 5 minutes to hours").say.startswith("Sorry"), "unknown units are not converted")
web_info.exchange_rates = lambda base: (True, {"INR": 83.5, "GBP": 0.75, "EUR": 0.9}) if base in ("USD", "GBP") else (False, "offline")
check(b.handle("convert 10 dollars to rupees").say == "10 US dollars is about 835 rupees.", "currency: dollars to rupees")
check(b.handle("10 pounds to rupees").say == "10 pounds sterling is about 835 rupees.", "currency: pounds means sterling here")
web_info.exchange_rates = lambda base: (False, "offline")
check("can't reach the exchange" in b.handle("convert 10 dollars to rupees").say, "currency offline is reported")

# ---------- definitions and facts
web_info.define = lambda word: (True, f"{word.title()} (noun): a happy accident.")
check(b.handle("define serendipity").say == "Serendipity (noun): a happy accident.", "define a word")
check(b.handle("what does serendipity mean").say.startswith("Serendipity"), "'what does X mean' defines")
check(b.handle("tell me a fun fact").say in FACTS, "fun fact comes from the list")
check(b.handle("motivate me").say in ENCOURAGEMENTS, "motivation comes from the list")

# ---------- the tick and cross stay up only while the question is open
b = new.Brain(dict(C.DEFAULTS, weather_city="London"), notify=lambda m: None)
b.handle("set a timer for 2 minutes")
check(b.question_open() is True, "the tick and cross are shown while she waits")
b.handle("yes")
check(b.question_open() is False, "answering closes the question")
b.handle("set a timer for 2 minutes")
b._pending["expires"] = 0
check(b.question_open() is False, "an unanswered question times out")

# ---------- "what can you do" lists what she can do
b = new.Brain(dict(C.DEFAULTS, weather_city="London"), notify=lambda m: None)
for said in ["what can you do", "what can you do?", "help", "what can I say", "list your commands", "what are your features"]:
    r = b.handle(said)
    check(r.say.startswith("I can do timers and alarms") and "\u2022" in r.show, f"help for {said!r}")
for want in ["countdown", "focus sessions", "shopping list", "convert units", "define a word", "fun facts",
             "screenshots", "Wikipedia", "volume up", "open YouTube"]:
    check(want in r.show, f"help list mentions {want!r}")
r = b.handle("help me set a timer for 5 minutes")
check(r.say.startswith("Timer set for 5 minutes"), "'help me set a timer' sets a timer, not the help list")
check(b.handle("what's the time").say.startswith("It's "), "the time still answers the time")

print("\nFAILED: " + str(fails) if fails else "\nALL UNDERSTANDING CHECKS PASSED")
sys.exit(1 if fails else 0)
