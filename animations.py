"""Which sprite poses play for which assistant state.

Every pose comes from the asset sheet (assets/sprites/<state>_<n>.png):

  idle_1..5       standing / blinking / content / sleeping (zZ)
  listen_1..4     "?" bubble / sound waves / "..." thinking / scribble cloud
  work_1..5       typing / sparkles / terminal window / lying with laptop / "!!" smoke
  excited_1..3    cheering / heart hug / big cheer
  sad_1..5        sad / crying / pillow / eyes closed / face-down gloom
  surprised_1..4  "!!" / startled / wide-eyed / shocked lines
  speak_1..5      talking poses (lines, "...", wink + heart)
  other_1..5      summon circle / serious / peeking at edge / coffee / angel

Edit this file to re-map poses or change timing. Each frame is (pose, seconds).
"""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Anim:
    frames: tuple
    loop: bool = True
    motion: str = "breathe"   # see motion_values()
    glow: bool = False        # pulsing ring at her feet (used while listening)


def A(*frames, loop=True, motion="breathe", glow=False):
    return Anim(tuple(frames), loop, motion, glow)


ANIMS = {
    # ---- resting -----------------------------------------------------------
    "idle": A(("idle_1", 3.0), ("idle_3", 0.16), ("idle_1", 2.2), ("idle_2", 2.8),
              ("idle_4", 1.0), ("idle_2", 2.0), ("idle_3", 0.16)),
    "drowsy": A(("work_4", 1.0), motion="breathe_slow"),
    "sleep": A(("idle_5", 1.0), motion="breathe_slow"),
    "coffee": A(("other_4", 1.0)),
    "serious": A(("other_2", 1.0)),

    # ---- waking / listening / thinking --------------------------------------
    "summon": A(("other_1", 1.0), loop=False, motion="float"),
    "alert": A(("surprised_1", 1.0), loop=False, motion="pop"),
    "listening": A(("listen_2", 1.0), motion="breathe", glow=True),
    "confused": A(("listen_1", 1.0)),
    "thinking": A(("listen_3", 1.0)),
    "stuck": A(("listen_4", 1.0)),

    # ---- doing things --------------------------------------------------------
    "working": A(("work_1", 0.45), ("work_2", 0.45), ("work_1", 0.45), ("work_2", 0.45),
                 ("work_3", 1.3), motion="none"),
    "error": A(("work_5", 1.0), motion="shake"),

    # ---- feelings ------------------------------------------------------------
    "happy": A(("excited_1", 0.5), ("excited_3", 0.5), ("excited_2", 0.7), motion="bounce"),
    "sad": A(("sad_1", 1.4), ("sad_4", 1.4)),
    "cry": A(("sad_2", 1.0)),
    "pillow": A(("sad_3", 1.0)),
    "gloom": A(("sad_5", 1.0), motion="breathe_slow"),
    "surprised": A(("surprised_2", 0.5), ("surprised_3", 0.5), motion="shake"),
    "shocked": A(("surprised_4", 0.6), ("surprised_3", 0.6), motion="shake"),

    # ---- talking (variant picked by mood) ------------------------------------
    "speaking": A(("speak_1", 0.25), ("speak_3", 0.25), ("speak_5", 0.2), ("speak_3", 0.25),
                  ("speak_1", 0.25), ("speak_2", 0.35), ("speak_3", 0.25), ("speak_5", 0.2),
                  ("speak_4", 0.4), motion="talk"),
    "speaking_happy": A(("excited_3", 0.35), ("speak_2", 0.3), ("speak_4", 0.4),
                        ("excited_1", 0.35), ("speak_3", 0.3), motion="bounce"),
    "speaking_sad": A(("sad_1", 0.5), ("speak_5", 0.3), ("sad_4", 0.5), ("speak_5", 0.3)),
    "speaking_surprised": A(("surprised_2", 0.4), ("surprised_3", 0.3), ("speak_1", 0.3),
                            ("speak_3", 0.3), motion="talk"),
    "speaking_confused": A(("listen_1", 0.6), ("speak_1", 0.3), ("speak_3", 0.3),
                           ("speak_5", 0.25), motion="talk"),

    # ---- away / goodbye -------------------------------------------------------
    "peek": A(("other_3", 1.0), motion="none"),
    "angel": A(("other_5", 1.0), motion="float"),
}

SPEAK_FOR = {
    "neutral": "speaking",
    "happy": "speaking_happy",
    "sad": "speaking_sad",
    "error": "speaking_sad",
    "surprised": "speaking_surprised",
    "confused": "speaking_confused",
}

# Anims that count as "doing nothing" (they don't reset the sleep timer)
RESTING = ("idle", "drowsy", "sleep", "coffee")


def motion_values(kind, t):
    """Procedural wobble on top of the poses. Returns (dx, dy, sx, sy);
    dx/dy are fractions of sprite height, sx/sy scale around her feet."""
    tau = 2 * math.pi
    if kind == "breathe":
        return 0.0, 0.0, 1.0, 1.0 + 0.012 * math.sin(tau * t / 3.4)
    if kind == "breathe_slow":
        return 0.0, 0.0, 1.0, 1.0 + 0.02 * math.sin(tau * t / 5.0)
    if kind == "bounce":
        return 0.0, -0.045 * abs(math.sin(tau * t * 0.9)), 1.0, 1.0
    if kind == "float":
        return 0.0, -0.03 * (1 + math.sin(tau * t / 2.2)) / 2, 1.0, 1.0
    if kind == "talk":
        return 0.0, -0.012 * abs(math.sin(tau * t * 2.6)), 1.0, 1.0 + 0.008 * math.sin(tau * t * 2.6)
    if kind == "pop":
        k = max(0.0, 1.0 - t / 0.28)
        return 0.0, -0.03 * k, 1.0 + 0.10 * k, 1.0 + 0.10 * k
    if kind == "shake":
        decay = max(0.0, 1.0 - t / 1.4)
        return 0.018 * math.sin(tau * t * 11) * decay, 0.0, 1.0, 1.0
    return 0.0, 0.0, 1.0, 1.0
