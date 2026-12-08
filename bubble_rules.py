"""How long speech bubbles stay, and when they get a close button. No Qt here, so it can be tested.

  - Short messages go away after about the time it takes to read them, with no close button.
  - Long messages stay for 1 minute 30 seconds and get a small × in the top-right corner.
"""
LONG_OVER = 100           # more than this many characters counts as a long message
LONG_MS = 90_000          # long messages stay 1 minute 30 seconds
MIN_READ_MS = 3500        # the shortest a short message stays


def is_long(reply, heard=None):
    return len(reply or "") + len(heard or "") > LONG_OVER


def reading_ms(text):
    """How long a short message stays: about 75 ms per character, never less than 3.5 seconds."""
    return max(MIN_READ_MS, len(text or "") * 75)


def bubble_life_ms(reply, heard=None, requested=None):
    """How long a bubble stays.
    requested=None: a normal reply, so it stays as long as a long message or as long as it takes to read.
    requested=0: 'until something replaces me', capped at the long-message time.
    requested=N: a specific time, capped at the long-message time."""
    if requested is None:
        return LONG_MS if is_long(reply, heard) else reading_ms(reply or heard)
    if requested == 0:
        return LONG_MS
    return min(int(requested), LONG_MS)


def wants_close_button(reply, heard=None):
    return is_long(reply, heard)


def new_hide_time(remaining_ms, ms):
    """When a bubble is asked to stay `ms` longer: the new timer length, or None to leave it alone.
    A bubble is never shortened here. remaining_ms is -1 when no timer is running."""
    if remaining_ms < 0 or remaining_ms >= ms:
        return None
    return ms
