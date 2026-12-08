import os, sys, tempfile
TMP = tempfile.mkdtemp()
os.environ["HOME"] = TMP
os.environ["USERPROFILE"] = TMP
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import commands as new, config as C, web_info
import system_ops as ops
# no real side effects: stub anything that would open windows or change the machine
for name in ("open_url", "web_search", "play_song_search", "media", "volume_step", "volume_set",
             "volume_mute_toggle", "lock_screen", "open_app", "close_app", "open_folder"):
    setattr(ops, name, (lambda *a, **k: (True, "")))
web_info._get_json = lambda url, timeout=8: (_ for _ in ()).throw(OSError("offline in test"))
b = new.Brain(dict(C.DEFAULTS), notify=lambda m: None)
utts = ["help", "what can you do", "hello", "good morning", "tell me a joke", "who are you", "how are you",
        "i love you", "thank you", "are you there", "goodbye", "go to sleep", "hide", "come back", "bigger", "smaller",
        "top left", "stop listening", "set volume to 40", "volume up", "volume down", "mute", "full volume",
        "next song", "previous song", "pause", "play", "play shape of you", "play jazz on youtube", "take a screenshot",
        "lock the computer", "what's my battery", "how's my computer doing", "open chrome", "open youtube",
        "open github.com", "open my documents", "show my pictures folder", "close chrome", "force close notepad",
        "search for cute cats", "google python on youtube", "what's the weather", "weather in london today",
        "will it rain tomorrow", "take a note call the bank", "read my notes", "clear my notes",
        "flip a coin", "roll a dice", "pick a number between 3 and 9", "what is 12 plus 30", "what's 9 squared",
        "set a timer for two minutes", "remind me at 9 am to take meds", "wake me up at 7", "cancel my timers",
        "what time is it", "what's the date", "say that again", "what is the mona lisa", "who is marie curie",
        "tell me about the moon", "what is a black hole", "who is my mom", "what is my name", "what is up",
        "asdfghjkl", "", "luna", "luna what time is it"]
bad = []
for u in utts:
    r = b.handle(u)
    flag = "OOPS" if r.say.startswith("Oops") else ""
    print(f"{u!r:42} -> [{r.mood:9}] {r.say[:110]} {flag}")
    if flag: bad.append(u)
print("\nexceptions caught:", bad or "none")
sys.exit(1 if bad else 0)
