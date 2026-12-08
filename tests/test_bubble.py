"""How long speech bubbles stay and when they get the × button. The window itself needs a screen,
so these tests check the rules, and check that the window code uses them."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bubble_rules import LONG_MS, bubble_life_ms, new_hide_time, wants_close_button  # noqa: E402

fails = []
def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        fails.append(label)

# short messages go away after about the time it takes to read them, with no ×
check(bubble_life_ms("I'm doing great, thanks for asking!") == 3500, "'How are you' reply goes away after 3.5 s")
check(wants_close_button("I'm doing great, thanks for asking!") is False, "a short reply has no ×")
check(bubble_life_ms("Timer set for 2 minutes.") < LONG_MS, "a medium reply goes away after reading it")
check(bubble_life_ms("x" * 20, heard="y" * 20) == 3500, "a short heard line plus reply is still short")

# long messages stay 1 minute 30 seconds and get the ×
check(LONG_MS == 90_000, "long messages stay 1 minute 30 seconds")
check(bubble_life_ms("x" * 101) == 90_000, "a long reply stays 1:30")
check(wants_close_button("x" * 101) is True, "a long reply gets the ×")
check(wants_close_button("b" * 30, heard="a" * 80) is True, "a long heard line plus reply gets the ×")
check(wants_close_button("hi", heard="a" * 60) is False, "two short lines together stay under the limit")
check(wants_close_button(None) is False, "no text, no ×")

# special cases
check(bubble_life_ms("hi", requested=0) == 90_000, "a 'stay until replaced' bubble is capped at 1:30")
check(bubble_life_ms("Timer set.", requested=20000) == 20000, "a question keeps its 20 s answer window")
check(bubble_life_ms("hi", requested=10**9) == 90_000, "a very long request is capped at 1:30")
check(bubble_life_ms("Listening", requested=8500) == 8500, "a short status bubble keeps its own time")

# speech finishing must never cut a bubble short (this was the early disappearing)
check(new_hide_time(-1, 1500) is None, "no timer running: leave it up")
check(new_hide_time(90_000, 1500) is None, "a bubble with lots of time left is not shortened")
check(new_hide_time(800, 1500) == 1500, "a bubble that is almost done gets 1.5 s more")

# the window code uses these rules and has the × and the fix
ov = open(os.path.join(ROOT, "overlay.py"), encoding="utf-8").read()
mn = open(os.path.join(ROOT, "main.py"), encoding="utf-8").read()
check("bubble_life_ms(reply, heard, ms)" in ov and "wants_close_button(reply, heard)" in ov, "the bubble uses the timing rule and the × rule")
check("new_hide_time(self._hide_timer.remainingTime()" in ov, "extend() never shortens a bubble")
check("class BubbleClose(QWidget)" in ov and "self.close_btn.place()" in ov, "the × button is created and placed")
check("self.bubble.show_text(shown, heard=heard, ms=ms)" in mn, "replies use the reading time, long ones 1:30")
check("ms=min(30000" not in mn and "ms=max(3500, len(res.say)" not in mn, "the old short timings are gone")

print("\nFAILED: " + str(fails) if fails else "\nALL BUBBLE CHECKS PASSED")
sys.exit(1 if fails else 0)
