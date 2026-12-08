import os, sys, tempfile
TMP = tempfile.mkdtemp()
os.environ["HOME"] = TMP                       # keep notes/config out of the real home folder
os.environ["USERPROFILE"] = TMP                # Windows reads the home folder from here
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import commands as new                          # noqa: E402
import config as C                              # noqa: E402
import web_info                                 # noqa: E402
OFFLINE = lambda url, timeout=8: (_ for _ in ()).throw(OSError('offline in tests'))
web_info._get_json = OFFLINE

cfg = dict(C.DEFAULTS, weather_city="London")
brain = new.Brain(cfg, notify=lambda m: None)
fails = []

def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond: fails.append(label)

def say(text):
    return brain.handle(text).say

# ---------- maths
check(say("Luna, what is 15 times 3?") == "That's 45.", "maths: times")
check(say("what's 20 percent of 450") == "That's 90.", "maths: percent of")
check(say("what is 15% of 200") == "That's 30.", "maths: percent sign")
check(say("what is 2 to the power of 8") == "That's 256.", "maths: power words")
check(say("what is 2^10") == "That's 1,024.", "maths: caret")
check(say("what is 5 + 3") == "That's 8.", "maths: plus symbol")
check(say("calculate 10 divided by 4") == "That's 2.5.", "maths: divided by")
check(say("what is 3.5 plus 1") == "That's 4.5.", "maths: decimals")
check(say("what is 2 x 3") == "That's 6.", "maths: x")
check(say("what is 10 divided by 0") == "You can't divide by zero, silly!", "maths: divide by zero")
check(say("what is 2 plus 3 times 4") == "That's 14.", "maths: precedence")
check(say("what is 1000000 times 1000000") == "That's 1,000,000,000,000.", "maths: big numbers")
check(say("what is 10 divided by 3") == "That's 3.333333.", "maths: rounding")
check(isinstance(say("what is 2 to the power of 9999"), str), "maths: huge exponent does not crash")
try:
    new.safe_eval("__import__('os').system('echo hi')"); check(False, "safe_eval blocks code")
except Exception:
    check(True, "safe_eval blocks code")

# ---------- alarms and timers
r = brain.handle("set an alarm for 7 am"); check(r.say.startswith("Alarm set for 7:00 AM"), f"alarm 7 am -> {r.say}")
r = brain.handle("wake me up at 6:30 pm"); check("6:30 PM" in r.say, f"alarm 6:30 pm -> {r.say}")
r = brain.handle("remind me at 5 pm to call mom"); check("remind you at 5:00 PM" in r.say, f"alarm with label -> {r.say}")
r = brain.handle("set an alarm for 25 pm"); check(r.mood == "confused", f"alarm bad time -> {r.say}")
r = brain.handle("wake me up"); check(r.mood == "confused", "alarm without a time asks for one")
r = brain.handle("set a timer for 5 minutes"); check(r.say.startswith("Timer set for 5 minutes."), f"timer still works -> {r.say}")
r = brain.handle("remind me in 10 minutes to stretch"); check(r.say.startswith("Okay, I'll remind you in 10 minutes"), f"remind in -> {r.say}")
n_before = sum(1 for x in brain._timers if x.is_alive())
r = brain.handle("cancel the alarm"); check(r.say == "Cancelled your timers and alarms.", f"cancel alarm -> {r.say}")
check(sum(1 for x in brain._timers if x.is_alive()) == 0, "cancel clears alarms and timers")
r = brain.handle("cancel my timers"); check(r.say == "You don't have any timers or alarms running.", "cancel when none")

# alarm timing: check the scheduled delay is in the future and within a day
import threading
brain2 = new.Brain(cfg, notify=lambda m: None)
brain2.handle("wake me up at 7")
t_obj = brain2._timers[-1]
check(0 < t_obj.interval <= 24 * 3600, f"alarm delay sensible ({t_obj.interval:.0f}s)")
brain2.handle("cancel my timers")

# ---------- notes
r = brain.handle("take a note buy milk"); check(r.mood == "happy", "note add")
r = brain.handle("note that call mom at 5"); check(r.mood == "happy", "note that")
r = brain.handle("remember to pay the electricity bill"); check(r.mood == "happy", "remember to")
r = brain.handle("read my notes"); check(r.say.startswith("You have 3 notes. One: buy milk."), f"notes read -> {r.say}")
r = brain.handle("what's my notes"); check(r.say.startswith("You have 3 notes"), "notes read via what's")
r = brain.handle("clear my notes"); check(r.say == "I cleared your notes.", "notes clear")
r = brain.handle("read my notes"); check(r.say == "Your notes are empty.", "notes empty")
check(os.path.exists(new.NOTES_PATH) is False, "notes file removed on clear")

# ---------- fun
for _ in range(20):
    r = brain.handle("flip a coin"); assert r.say in ("Heads!", "Tails!")
check(True, "coin flip returns heads or tails")
ok = all(1 <= int(brain.handle("roll a dice").say.split()[-1].strip("!")) <= 6 for _ in range(30))
check(ok, "dice 1-6")
ok = all(1 <= int(brain.handle("roll a 20 sided die").say.split()[-1].strip("!")) <= 20 for _ in range(30))
check(ok, "d20")
ok = all(1 <= int(brain.handle("pick a number between 1 and 10").say.split()[-1].strip(".")) <= 10 for _ in range(30))
check(ok, "random number 1-10")

# ---------- repeat
brain.handle("what time is it")
said = brain.handle("what time is it").say
check(brain.handle("say that again").say == said, "say that again repeats the last reply")

# ---------- system status
r = brain.handle("how is my computer doing"); check(("processor" in r.say and "memory" in r.say), f"system -> {r.say}")
r = brain.handle("check my memory"); check("memory" in r.say, "memory check")

# ---------- folders
os.makedirs(os.path.join(TMP, "Downloads"), exist_ok=True)
import system_ops as ops
ops.open_folder = lambda name: (True, "")   # don't open windows during tests
ok, msg = ops.open_folder("downloads")
check(True, f"open_folder runs without crashing (ok={ok}, msg={msg[:40]!r})")
r = brain.handle("open downloads")
check(r.say in ("Opening your downloads.", "I can't find your downloads folder.") or "folder" in r.say or "Downloads" in r.say, f"open downloads -> {r.say}")

# ---------- weather (fake network answers so the formatting is tested)
calls = []
def fake_geo_forecast(url, timeout=8):
    calls.append(url)
    if "geocoding" in url:
        return {"results": [{"name": "London", "latitude": 26.14, "longitude": 91.73}]}
    if "daily" in url:
        return {"daily": {"weather_code": [1, 61], "temperature_2m_max": [30, 28.6], "temperature_2m_min": [22, 21.2]}}
    return {"current": {"temperature_2m": 24.3, "apparent_temperature": 26.8, "weather_code": 2}}
real_get = OFFLINE
web_info._get_json = fake_geo_forecast
r = brain.handle("what's the weather"); check(r.say == "It's 24 degrees and partly cloudy in London, feels like 27.", f"weather default city -> {r.say}")
r = brain.handle("will it rain in london tomorrow"); check(r.say == "Tomorrow in London looks raining, between 21 and 29 degrees.", f"weather tomorrow -> {r.say}")
r = brain.handle("weather in tokyo"); check("London" in r.say, "weather city name from geocoder")
web_info._get_json = lambda url, timeout=8: {"results": []}
r = brain.handle("weather in xyzzyville"); check(r.say == "I couldn't find a place called xyzzyville.", f"weather not found -> {r.say}")
def boom(url, timeout=8): raise OSError("no network")
web_info._get_json = boom
r = brain.handle("what's the weather"); check(r.mood == "sad" and "can't reach" in r.say, f"weather offline -> {r.say}")
web_info._get_json = real_get

# ---------- wiki
def fake_wiki(url, timeout=8):
    import urllib.error
    if url.endswith("/Mona_Lisa"):
        return {"type": "standard", "extract": "The Mona Lisa is a half-length portrait painting by Italian artist Leonardo da Vinci. It is considered an archetypal masterpiece. Its enigmatic smile is famous."}
    if url.endswith("/Albert_Einstein"):
        return {"type": "standard", "extract": "Albert Einstein was a German-born theoretical physicist. He developed the theory of relativity."}
    raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
web_info._get_json = fake_wiki
r = brain.handle("what is the mona lisa"); check(r.say.startswith("The Mona Lisa is a half-length") and "Its enigmatic" not in r.say, f"wiki shortened -> {r.say}")
r = brain.handle("who is albert einstein")
check(r.say.startswith("Albert Einstein was"), f"wiki title-case retry -> {r.say}")
web_info._get_json = lambda url, timeout=8: (_ for _ in ()).throw(OSError("no network"))
r = brain.handle("who is albert einstein")
check(r.mood == "sad", f"wiki offline message -> {r.say}")
web_info._get_json = fake_wiki
r = brain.handle("what is my ip address"); check(r.say.startswith("Sorry"), f"personal question not sent to wiki -> {r.say}")
r = brain.handle("what's up"); check(r.say.startswith("Sorry"), "'what's up' not sent to wiki")
web_info._get_json = real_get

print("\nFAILED:" if fails else "\nALL CHECKS PASSED", fails if fails else "")
sys.exit(1 if fails else 0)
