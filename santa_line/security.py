"""X-Twilio-Signature validation for the voice webhooks and the ConversationRelay WebSocket.

Twilio signs the exact public URL it requested. Behind ngrok or a load balancer the
app sees a different scheme/host, so we rebuild the public URL from PUBLIC_BASE_URL
(preferred) or the X-Forwarded-* headers.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping

from starlette.datastructures import URL, Headers
from twilio.request_validator import RequestValidator


def public_base(url: URL, headers: Headers, configured: str | None) -> str:
    """https://host of this request as the outside world sees it."""
    if configured:
        return configured
    proto = headers.get("x-forwarded-proto", "").split(",")[0].strip()
    host = headers.get("x-forwarded-host", "").split(",")[0].strip() or headers.get("host", "")
    if not proto:
        proto = {"ws": "http", "wss": "https"}.get(url.scheme, url.scheme)
    return f"{proto}://{host or url.netloc}"


def to_ws(base: str) -> str:
    if base.startswith("https://"):
        return "wss://" + base[len("https://") :]
    if base.startswith("http://"):
        return "ws://" + base[len("http://") :]
    return base


def public_url(url: URL, headers: Headers, configured: str | None, *, websocket: bool = False) -> str:
    base = public_base(url, headers, configured)
    if websocket:
        base = to_ws(base)
    full = base + url.path
    if url.query:
        full += "?" + url.query
    return full


def call_token(auth_token: str, call_sid: str, expires: int) -> str:
    """Per-call token for the WebSocket URL.

    Twilio's WebSocket signature covers only the URL, so on a fixed ``/ws`` URL it is
    the same for every call and a captured header could be replayed. Putting a
    per-call, expiring token in the URL makes each signature unique to one call.
    """
    message = f"{call_sid}.{expires}".encode()
    return hmac.new(auth_token.encode(), message, hashlib.sha256).hexdigest()[:32]


def call_token_valid(auth_token: str, call_sid: str, expires: str, token: str, now: float) -> bool:
    try:
        expires_at = int(expires)
    except ValueError:
        return False
    if not call_sid or expires_at < now:
        return False
    return hmac.compare_digest(call_token(auth_token, call_sid, expires_at), token)


def signature_valid(
    auth_token: str,
    url: str,
    params: Mapping[str, str],
    signature: str | None,
) -> bool:
    if not signature:
        return False
    return RequestValidator(auth_token).validate(url, dict(params), signature)
