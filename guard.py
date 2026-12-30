"""
guard.py

Limits that keep a public FitFindr cheap and on topic: how long a message can
be, how many photos go in at once, and how many Gemini requests one visitor,
and everyone together, can make. The limits can be changed with environment
variables, so a demo and a private copy can use different ones.
"""

import math
import os
import threading
import time
from collections import defaultdict, deque


def _env_int(name: str, default: int) -> int:
    try:
        return max(int(os.environ.get(name, default)), 1)
    except ValueError:
        return default


# Longest text accepted from a visitor, in characters
MAX_CHAT_CHARS = 500
MAX_SHORT_CHARS = 200  # an occasion, or the description of an item

# Photos per upload, and pieces in one closet
MAX_PHOTOS_PER_UPLOAD = 8
MAX_CLOSET_ITEMS = 60

# Largest file Gradio accepts, for every upload
MAX_FILE_SIZE = "10mb"

# Gemini requests: per visitor in a sliding window, and for everyone per day
VISITOR_LIMIT = _env_int("FITFINDR_VISITOR_LIMIT", 30)
VISITOR_WINDOW = 10 * 60  # seconds
DAILY_LIMIT = _env_int("FITFINDR_DAILY_LIMIT", 1500)

# Messages of chat history sent back to the model each turn
MAX_HISTORY_MESSAGES = 20


class LimitError(Exception):
    """A request goes over a limit. The message is safe to show to a user."""


def check_text(text: str | None, limit: int, what: str) -> str:
    """The text, stripped, or LimitError if it is longer than limit."""
    text = (text or "").strip()
    if len(text) > limit:
        raise LimitError(f"That {what} is too long. Keep it under {limit} characters.")
    return text


def visitor_id(request) -> str:
    """
    Who is asking, for the per-visitor limit. Behind a hosting proxy the
    visitor's address is the last one in X-Forwarded-For, the one the proxy
    added; earlier entries come from the visitor and could be made up.
    """
    if request is None:
        return "local"
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[-1].strip()
    if forwarded:
        return forwarded
    client = getattr(request, "client", None)
    return getattr(client, "host", None) or "unknown"


class RateLimiter:
    """Counts Gemini requests per visitor over a sliding window, and for everyone per day."""

    def __init__(self, per_visitor: int, window: float, per_day: int, clock=time.time):
        self.per_visitor, self.window, self.per_day = per_visitor, window, per_day
        self.clock = clock
        self._recent = defaultdict(deque)
        self._day, self._today = None, 0
        self._lock = threading.Lock()

    def take(self, who: str, cost: int = 1) -> None:
        """Count cost requests for who, or raise LimitError without counting them."""
        now = self.clock()
        with self._lock:
            day = int(now // 86400)
            if day != self._day:
                self._day, self._today = day, 0
            recent = self._recent[who]
            while recent and recent[0] <= now - self.window:
                recent.popleft()

            if self._today + cost > self.per_day:
                raise LimitError("FitFindr has reached its limit for today. Please come back tomorrow.")
            if len(recent) + cost > self.per_visitor:
                wait = max(math.ceil((recent[0] + self.window - now) / 60), 1) if recent else 1
                raise LimitError(f"You're going a bit fast. Try again in about {wait} minute{'s' if wait != 1 else ''}.")

            self._today += cost
            recent.extend([now] * cost)
            # Forget visitors with nothing recent, so the table can't grow forever
            if len(self._recent) > 5000:
                for key in [k for k, q in self._recent.items() if not q or q[-1] <= now - self.window]:
                    del self._recent[key]


limiter = RateLimiter(VISITOR_LIMIT, VISITOR_WINDOW, DAILY_LIMIT)
