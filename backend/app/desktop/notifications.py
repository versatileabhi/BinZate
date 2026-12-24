from __future__ import annotations

import logging
import threading
import time

logger = logging.getLogger("binzate.notifications")


class WindowsNotifications:
    def __init__(self, enabled=lambda: True):
        self.enabled = enabled
        self.last_sent: dict[tuple[str, str], float] = {}
        self.lock = threading.Lock()

    def send(self, event: str, title: str, message: str, dedupe_key: str = "") -> bool:
        if not self.enabled():
            return False
        key = event, dedupe_key
        with self.lock:
            now = time.monotonic()
            if dedupe_key and now - self.last_sent.get(key, 0) < 30:
                return False
            self.last_sent[key] = now
        try:
            from winotify import Notification
            toast = Notification(app_id="BinZate", title=title[:64], msg=message[:200], duration="short")
            toast.show()
            return True
        except Exception as exc:
            logger.warning("Windows notification unavailable: %s", type(exc).__name__)
            return False
