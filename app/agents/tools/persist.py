import json
import os
from pathlib import Path

# Demo safety: by default, write actions (block card, new dispute, ...) only change
# the in-memory copy, so one visitor can't permanently alter the shared demo data
# on disk. Set MOCK_DB_PERSIST=true to write changes back to support-agent-data/.
PERSIST = (os.getenv("MOCK_DB_PERSIST") or "false").lower() == "true"


def save_json(path: Path, data: dict | list) -> None:
    if not PERSIST:
        return
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


# ── Per-conversation demo data ─────────────────────────────────────────────
# A hosted demo is shared by every visitor. Without isolation, one visitor who
# blocks card 4521 blocks it for everyone. Each conversation (thread_id) gets
# its own copy of the mutable stores the first time it touches them, so write
# actions stay inside that conversation. Disabled when MOCK_DB_PERSIST=true.

import copy
import threading
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar

current_session: ContextVar[str | None] = ContextVar("nexa_demo_session", default=None)
MAX_SESSIONS = 200


@contextmanager
def demo_session(thread_id: str | None):
    """Scopes mock-DB writes made inside this block to one conversation."""
    token = current_session.set(thread_id or None)
    try:
        yield
    finally:
        current_session.reset(token)


class SessionScoped:
    """Copy-on-first-touch view of a JSON store, one copy per conversation."""

    def __init__(self, base: dict):
        self.base = base
        self._copies: "OrderedDict[str, dict]" = OrderedDict()
        self._lock = threading.Lock()

    def view(self) -> dict:
        sid = current_session.get()
        if PERSIST or not sid:
            return self.base
        with self._lock:
            store = self._copies.get(sid)
            if store is None:
                store = copy.deepcopy(self.base)
                self._copies[sid] = store
                while len(self._copies) > MAX_SESSIONS:
                    self._copies.popitem(last=False)  # oldest conversation
            else:
                self._copies.move_to_end(sid)
            return store
