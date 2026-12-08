"""Helps Luna understand the same request said in different words. No Qt here.

Two steps run on a command before the command rules see it:

1. Paraphrases are rewritten into the words the rules know. "turn the volume up" becomes
   "volume up", "set a countdown" becomes "set a timer", "screen grab" becomes "screenshot".
2. Small slips in key words are corrected. "timmer" becomes "timer", "batery" becomes "battery".
   Only long, distinctive keywords are corrected, so everyday words like "time" or "whether"
   are left alone.
"""
import difflib
import re

# (pattern, replacement), applied in order to the lower-case, normalised command
PHRASES = [
    (r"\b(?:turn|crank|bump|boost|raise|increase|push|bring) (?:the |my )?(?:volume|sound|music) up\b", "volume up"),
    (r"\b(?:turn|lower|reduce|decrease|bring) (?:the |my )?(?:volume|sound|music) down\b", "volume down"),
    (r"\b(?:raise|increase|boost) (?:the |my )?(?:volume|sound|music)\b", "volume up"),
    (r"\b(?:turn|crank|bump|bring) up (?:the |my )?(?:volume|sound|music)\b", "volume up"),
    (r"\b(?:lower|reduce|decrease) (?:the |my )?(?:volume|sound|music)\b", "volume down"),
    (r"\b(?:turn|bring) down (?:the |my )?(?:volume|sound|music)\b", "volume down"),
    (r"\bmake (?:it|that|the (?:volume|music|sound)) (?:louder|loud|bigger)\b", "volume up"),
    (r"\bmake (?:it|that|the (?:volume|music|sound)) (?:quieter|softer|lower)\b", "volume down"),
    (r"\bcount ?down\b", "timer"),
    (r"\b(?:screen ?grab|screen capture|print screen|capture the screen)\b", "screenshot"),
    (r"\b(?:jot|write|note) down\b", "take a note"),
    (r"\btime her\b", "timer"),
    (r"\bhow (?:hot|cold) is it\b|\btemp\b", "weather"),
    (r"\bplay (?:the )?next (?:song|track|one)\b|\bskip (?:this |the |that )?(?:song|track|one)\b", "next song"),
    (r"\bgo back (?:to )?(?:the )?(?:last|previous) (?:song|track|one)\b", "previous song"),
    (r"\b(?:tell me|give me|say) (?:a |an |some )?(?:fun |random |cool )?(?:fact|something interesting)\b", "fun fact"),
    (r"\b(?:inspire|encourage|cheer up) me\b", "motivate me"),
    (r"\bhow much (?:charge|power|battery) (?:is )?(?:left|remaining)\b|\bcheck (?:my |the )?(?:battery|charge)\b", "battery"),
    (r"\bhow(?:'s| is) my (?:computer|pc|laptop)\b", "how's my computer doing"),
    (r"\bwhat day is (?:it|today)\b", "what's the date"),
    # "visit youtube", "take me to gmail" -> "open ...", but not "go to sleep" / "go to bed"
    (r"\b(?:go to|visit|navigate to|take me to)\s+(?!sleep\b|bed\b|work\b|school\b)", "open "),
    (r"\bopen up\b", "open"),
]

# Key words that are worth correcting. Typos are only fixed in words of five or more letters.
VOCAB = ["timer", "reminder", "reminders", "remind", "volume", "screenshot", "battery", "weather",
         "forecast", "temperature", "shopping", "pomodoro", "convert", "define", "minutes", "seconds",
         "countdown", "playlist", "folder"]
_VOCAB_SET = set(VOCAB)
_LONG_VOCAB = [w for w in VOCAB if len(w) >= 5]


def fix_word(word):
    """Correct one word to a close keyword, if it is clearly a slip of that keyword."""
    if len(word) < 5 or word in _VOCAB_SET:
        return word
    hit = difflib.get_close_matches(word, _LONG_VOCAB, n=1, cutoff=0.88)
    return hit[0] if hit else word


def canonicalize(text):
    """Rewrite paraphrases and fix small keyword slips. `text` should already be normalised."""
    t = text
    for pattern, replacement in PHRASES:
        t = re.sub(pattern, replacement, t)
    t = re.sub(r"[a-z]+", lambda m: fix_word(m.group(0)), t)
    return re.sub(r"\s+", " ", t).strip()
