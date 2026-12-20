"""Timezone-aware UTC helpers shared by the database and application logic.

All timestamps are stored as ISO-8601 strings in UTC. Always parse them with
``parse_utc`` before comparing: lexicographic string comparison is unreliable
because ``datetime.isoformat()`` omits the fractional part when it is zero.
"""

from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(value: datetime | None = None) -> str:
    """Serialise a datetime (default: now) as a UTC ISO-8601 string."""
    value = value or utcnow()
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def parse_utc(value: str | datetime | None) -> datetime | None:
    """Parse a stored timestamp into an aware UTC datetime.

    Naive values are assumed to be UTC. Returns ``None`` when the value is
    empty or malformed, so callers can treat unparsable data as "not valid".
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip()
        if text.endswith("Z") or text.endswith("z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def is_expired(expires_at: str | datetime | None, now: datetime | None = None) -> bool:
    """True when ``expires_at`` is missing, malformed, or <= now."""
    parsed = parse_utc(expires_at)
    if parsed is None:
        return True
    return parsed <= (now or utcnow())
