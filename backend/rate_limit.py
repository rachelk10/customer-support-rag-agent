import os
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

import pending_store

PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "5"))
PER_DAY = int(os.getenv("DAILY_MESSAGE_LIMIT", "200"))

# Kept in memory, so it is correct only while the service runs one instance.
_recent: dict[str, deque] = defaultdict(deque)


def _client_ip(request: Request) -> str:
    # Cloud Run adds the real address last; earlier values can be faked.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def limit_messages(request: Request) -> None:
    now = time.monotonic()
    for ip in [ip for ip, times in _recent.items() if now - times[-1] > 60]:
        del _recent[ip]

    times = _recent[_client_ip(request)]
    while times and now - times[0] > 60:
        times.popleft()
    if len(times) >= PER_MINUTE:
        raise HTTPException(429, "Too many messages, try again in a minute")
    times.append(now)

    if pending_store.count_today() > PER_DAY:
        raise HTTPException(429, "Daily message limit reached")
