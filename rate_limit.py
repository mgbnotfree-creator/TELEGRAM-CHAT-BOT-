"""Lightweight sliding-window flood guard to protect AI API credits."""

import time
from collections import defaultdict, deque
from typing import Dict, Tuple


class FloodGuard:
    """Prevents spam bursts from draining Gemini/OpenAI/Grok API credits."""

    def __init__(
        self,
        user_cooldown_sec: float = 2.0,
        user_max_per_min: int = 12,
        group_max_per_min: int = 24,
    ):
        self.user_cooldown_sec = user_cooldown_sec
        self.user_max_per_min = user_max_per_min
        self.group_max_per_min = group_max_per_min
        self._user_last: Dict[int, float] = {}
        self._user_hits: Dict[int, deque] = defaultdict(deque)
        self._group_hits: Dict[int, deque] = defaultdict(deque)
        self._warned_until: Dict[int, float] = {}
        self._checks = 0

    def _prune(self, dq: deque, cutoff: float) -> None:
        while dq and dq[0] < cutoff:
            dq.popleft()

    def _lazy_cleanup(self, now: float) -> None:
        self._checks += 1
        if self._checks % 250 != 0:
            return
        cutoff = now - 120.0
        for d in (self._user_last, self._warned_until):
            stale = [k for k, v in d.items() if v < cutoff]
            for k in stale:
                d.pop(k, None)
        for h in (self._user_hits, self._group_hits):
            stale = [k for k, dq in h.items() if not dq or dq[-1] < cutoff]
            for k in stale:
                h.pop(k, None)

    def check(self, user_id: int, chat_id: int, is_group: bool = False, is_owner: bool = False) -> Tuple[bool, str, bool]:
        """Return (allowed, reason_key, should_notify_user)."""
        now = time.monotonic()
        self._lazy_cleanup(now)

        # Owner bypasses cooldown during setup/testing.
        if is_owner:
            return True, "", False

        cutoff = now - 60.0
        last = self._user_last.get(user_id, 0.0)
        if self.user_cooldown_sec > 0 and (now - last) < self.user_cooldown_sec:
            notify = now >= self._warned_until.get(user_id, 0.0)
            if notify:
                self._warned_until[user_id] = now + 15.0
            return False, "cooldown", notify

        u_dq = self._user_hits[user_id]
        self._prune(u_dq, cutoff)
        if len(u_dq) >= self.user_max_per_min:
            notify = now >= self._warned_until.get(user_id, 0.0)
            if notify:
                self._warned_until[user_id] = now + 20.0
            return False, "user_limit", notify

        if is_group:
            g_dq = self._group_hits[chat_id]
            self._prune(g_dq, cutoff)
            if len(g_dq) >= self.group_max_per_min:
                notify = now >= self._warned_until.get(chat_id, 0.0)
                if notify:
                    self._warned_until[chat_id] = now + 25.0
                return False, "group_limit", notify
            g_dq.append(now)

        self._user_last[user_id] = now
        u_dq.append(now)
        return True, "", False
