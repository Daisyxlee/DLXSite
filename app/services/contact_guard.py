"""Contact form anti-spam checks: honeypot, fill time, and rate limit."""
import time
from collections import defaultdict, deque
from threading import Lock

from flask import current_app, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

HONEYPOT_FIELD = "website"
TOKEN_FIELD = "form_token"
TOKEN_SALT = "contact-form"

DEFAULT_MIN_FILL_SECONDS = 3
DEFAULT_MAX_FORM_AGE_SECONDS = 2 * 60 * 60
DEFAULT_RATE_LIMIT = 5
DEFAULT_RATE_WINDOW_SECONDS = 15 * 60

_rate_lock = Lock()
_rate_hits = defaultdict(deque)


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=TOKEN_SALT)


def issue_form_token(issued_at=None):
    """Return a signed timestamp token for the contact form."""
    issued_at = time.time() if issued_at is None else issued_at
    return _serializer().dumps(issued_at)


def check_form_timing(token):
    """Validate signed form token age.

    Returns one of: ok, too_fast, invalid.
    """
    if not token:
        return "invalid"

    max_age = current_app.config.get(
        "CONTACT_MAX_FORM_AGE_SECONDS", DEFAULT_MAX_FORM_AGE_SECONDS
    )
    min_fill = current_app.config.get(
        "CONTACT_MIN_FILL_SECONDS", DEFAULT_MIN_FILL_SECONDS
    )

    try:
        issued_at = float(_serializer().loads(token, max_age=max_age))
    except (BadSignature, SignatureExpired, TypeError, ValueError):
        return "invalid"

    if (time.time() - issued_at) < min_fill:
        return "too_fast"
    return "ok"


def honeypot_triggered(form):
    """True when the hidden bot field was filled in."""
    return bool((form.get(HONEYPOT_FIELD) or "").strip())


def client_ip():
    """Best-effort client IP, honoring the first proxy hop when present."""
    forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return forwarded or request.remote_addr or "unknown"


def is_rate_limited(ip=None):
    """True when this IP has already reached the contact submit limit."""
    ip = ip or client_ip()
    limit = current_app.config.get("CONTACT_RATE_LIMIT", DEFAULT_RATE_LIMIT)
    window = current_app.config.get(
        "CONTACT_RATE_WINDOW_SECONDS", DEFAULT_RATE_WINDOW_SECONDS
    )
    now = time.time()

    with _rate_lock:
        hits = _rate_hits[ip]
        while hits and (now - hits[0]) > window:
            hits.popleft()
        return len(hits) >= limit


def record_submission(ip=None):
    """Record a contact form POST for rate limiting."""
    ip = ip or client_ip()
    with _rate_lock:
        _rate_hits[ip].append(time.time())


def reset_rate_limits():
    """Clear in-memory rate-limit state. Used by tests."""
    with _rate_lock:
        _rate_hits.clear()
