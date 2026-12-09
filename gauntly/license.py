"""Offline license keys: Ed25519-signed, verified with no server.

Key format (one line, copy-paste safe):

    GNT1.<base64url(payload json)>.<base64url(ed25519 signature)>

payload: {"v":1, "tier":"pro"|"team", "exp":"YYYY-MM-DD", "iat":"YYYY-MM-DD",
          "id":"<random id>", "sub":"<optional label>"}

The signature covers a fixed domain prefix plus the exact payload bytes, so a
key cannot be edited (tier, expiry) without breaking it. Only the PUBLIC key
ships in this repo; the private signing key stays with the maintainers
(see tools/mint_license.py). Honest limit: this is an offline check on the
user's own machine, so it keeps honest users honest. It is not DRM.
"""
from __future__ import annotations

import base64
import binascii
import datetime as dt
import json
import os
from dataclasses import dataclass
from typing import Optional

PUBLIC_KEY_B64 = "wc7q1tPqDc3nEHsun8eSOSHiQrkLxhMfQ3GRd5/ALVs="

PREFIX = "GNT1"
DOMAIN = b"gauntly-license-v1\n"
TIER_RANK = {"free": 0, "pro": 1, "team": 2}
TIER_LABEL = {"free": "Free", "pro": "Pro", "team": "Team"}
EXPIRY_WARN_DAYS = 14


class LicenseError(Exception):
    """A license problem with a friendly, user-facing message."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class License:
    tier: str
    expires: dt.date
    issued: Optional[dt.date]
    key_id: str
    sub: Optional[str]

    def days_left(self, today: Optional[dt.date] = None) -> int:
        return (self.expires - (today or _today())).days


def _today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _crypto():
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        raise LicenseError("missing_dependency",
                           "License checking needs the 'cryptography' package.\n"
                           "  Fix: pip install cryptography   (free packs work without it)")
    return InvalidSignature, Ed25519PublicKey


def make_key(private_key, tier: str, expires: dt.date, issued: Optional[dt.date] = None,
             sub: Optional[str] = None) -> str:
    """Sign a key. Used by tools/mint_license.py and tests; needs the private key."""
    if tier not in ("pro", "team"):
        raise ValueError("tier must be 'pro' or 'team'")
    payload = {"v": 1, "tier": tier, "exp": expires.isoformat(),
               "iat": (issued or _today()).isoformat(), "id": binascii.hexlify(os.urandom(5)).decode()}
    if sub:
        payload["sub"] = sub
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    sig = private_key.sign(DOMAIN + body)
    return f"{PREFIX}.{_b64e(body)}.{_b64e(sig)}"


def verify_key(key: str, today: Optional[dt.date] = None, public_key_b64: Optional[str] = None) -> License:
    """Return the License or raise LicenseError. Fully offline."""
    InvalidSignature, Pub = _crypto()
    key = "".join((key or "").split())  # tolerate pasted line wraps/spaces
    if not key:
        raise LicenseError("empty", "That license key is empty.")
    parts = key.split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise LicenseError("malformed",
                           "That doesn't look like a Gauntly license key.\n"
                           f"  Keys start with {PREFIX}. and are one long line. Check for a missing "
                           "chunk when copying.")
    try:
        body, sig = _b64d(parts[1]), _b64d(parts[2])
        pub = Pub.from_public_bytes(_b64d(public_key_b64 or PUBLIC_KEY_B64))
    except (binascii.Error, ValueError):
        raise LicenseError("malformed", "That license key is damaged (it didn't decode). "
                                        "Re-copy it from your original email.")
    try:
        pub.verify(sig, DOMAIN + body)
    except InvalidSignature:
        raise LicenseError("bad_signature",
                           "This key's signature is not valid, so it was not issued by Gauntly "
                           "or it was edited after being issued.\n"
                           "  Re-copy it from your original email.")
    try:
        p = json.loads(body)
        tier = p["tier"]
        exp = dt.date.fromisoformat(p["exp"])
        issued = dt.date.fromisoformat(p["iat"]) if p.get("iat") else None
        if p.get("v") != 1 or tier not in ("pro", "team"):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise LicenseError("unsupported",
                           "This key is signed correctly but is in a format this version of Gauntly "
                           "doesn't understand.\n  Fix: pip install -U gauntly")
    lic = License(tier=tier, expires=exp, issued=issued, key_id=str(p.get("id", "")), sub=p.get("sub"))
    if lic.days_left(today) < 0:
        raise LicenseError("expired",
                           f"This {TIER_LABEL[tier]} key expired on {exp.isoformat()}.\n"
                           "  Free packs still work. Activate a renewed key with: gauntly license activate <KEY>")
    return lic


# ---- storage ---------------------------------------------------------------

def license_path() -> str:
    home = os.environ.get("GAUNTLY_HOME") or os.path.join(os.path.expanduser("~"), ".gauntly")
    return os.path.join(home, "license.key")


def save_key(key: str) -> str:
    path = license_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("".join(key.split()) + "\n")
    return path


def remove_key() -> bool:
    try:
        os.remove(license_path())
        return True
    except FileNotFoundError:
        return False


def find_key() -> tuple[Optional[str], str]:
    """(key, source). GAUNTLY_LICENSE_KEY wins over the activated file (handy for CI)."""
    env = os.environ.get("GAUNTLY_LICENSE_KEY", "").strip()
    if env:
        return env, "GAUNTLY_LICENSE_KEY"
    try:
        with open(license_path()) as f:
            k = f.read().strip()
        if k:
            return k, license_path()
    except OSError:
        pass
    return None, ""


def current_license(today: Optional[dt.date] = None, public_key_b64: Optional[str] = None) -> Optional[License]:
    """The active License, None when no key is set. Raises LicenseError if a key is set but bad."""
    key, _ = find_key()
    if key is None:
        return None
    return verify_key(key, today, public_key_b64)


def tier_allows(lic: Optional[License], required: str) -> bool:
    have = TIER_RANK[lic.tier] if lic else 0
    return have >= TIER_RANK.get(required, 0)
