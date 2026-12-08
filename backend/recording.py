"""What was said in one call, in writing, for the admin to review. Deleted after KEEP_DAYS.

No sound is kept: holding call audio was too heavy for the server.
"""
from threading import Lock
from time import monotonic

KEEP_DAYS = 7


class Transcript:
    def __init__(self):
        self.began = monotonic()
        self.lock = Lock()
        self.lines = []

    def add(self, who, words):
        if not words:
            return
        with self.lock:
            if self.lines and self.lines[-1]["who"] == who:
                self.lines[-1]["text"] += words
            else:
                self.lines.append({"who": who, "text": words, "at": round(monotonic() - self.began)})

    def copy(self):
        with self.lock:
            return [dict(line) for line in self.lines]
