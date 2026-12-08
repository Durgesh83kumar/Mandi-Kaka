"""One readable line per step of a call, so a slow or failed call can be explained afterwards.

In the hosting logs search for "Call " plus the short id, for example "Call 4f2a9c".
Nothing a farmer says, no names and no phone numbers are ever written.
"""
import logging
from time import monotonic
from uuid import uuid4

# Warnings, because that is the level the hosting logs show.
log = logging.getLogger("kaka.trace")


def plain_reason(error):
    """A short cause that someone can act on."""
    text = f"{type(error).__name__}: {error}".lower()
    for needle, reason in (("quota", "Gemini quota used up"), ("429", "Gemini rate limit"),
                           ("api key", "Gemini key rejected"), ("permission", "Gemini permission denied"),
                           ("handshake", "could not reach Gemini"), ("timeout", "timed out"),
                           ("1011", "Gemini internal error"), ("getaddrinfo", "no network to Gemini")):
        if needle in text:
            return reason
    return f"error {type(error).__name__}"


class Trace:
    def __init__(self, channel):
        self.id = uuid4().hex[:6]
        self.channel = channel
        self.began = monotonic()
        self.marks = {}
        self.reason = None

    def seconds(self):
        return round(monotonic() - self.began, 1)

    def step(self, name, **details):
        extra = " ".join(f"{key}={value}" for key, value in details.items())
        log.warning("Call %s [%s] +%.1fs %s %s", self.id, self.channel, self.seconds(), name, extra)

    def first(self, name, **details):
        """Note something only the first time it happens, and remember when."""
        if name not in self.marks:
            self.marks[name] = self.seconds()
            self.step(name, **details)

    def end(self, reason=None):
        """Log why the call ended. The first reason given wins."""
        self.reason = self.reason or reason or "hung up"
        if "kaka first voice" not in self.marks:
            self.reason += " before Kaka spoke"
        self.step("ENDED", reason=f"'{self.reason}'", voice_after=self.marks.get("kaka first voice"),
                  heard_farmer="farmer first words" in self.marks)
        return self.reason
