#!/usr/bin/env python3
"""DEV-ONLY: generate the signing keypair and mint Gauntly license keys.

The private key never lives in this repo. Keep it somewhere safe and outside
the checkout (default: ~/.gauntly-signing/ed25519_private.pem, mode 600).

  python3 tools/mint_license.py keygen             # once; prints the public key to paste into gauntly/license.py
  python3 tools/mint_license.py mint --tier pro --days 365 [--sub buyer@example.com]
  python3 tools/mint_license.py mint --tier team --expires 2027-12-31
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from gauntly.license import make_key  # noqa: E402

DEFAULT_KEY = os.path.expanduser("~/.gauntly-signing/ed25519_private.pem")


def _crypto():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return serialization, Ed25519PrivateKey


def keygen(path: str) -> int:
    serialization, Priv = _crypto()
    if os.path.exists(path):
        print(f"refusing to overwrite existing key {path}", file=sys.stderr)
        return 2
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    key = Priv.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    print(f"private key written to {path} (keep it OUT of git)")
    print("public key (paste into PUBLIC_KEY_B64 in gauntly/license.py):")
    print(base64.b64encode(raw).decode())
    return 0


def mint(path: str, tier: str, days: int, expires: str, sub: str) -> int:
    serialization, _ = _crypto()
    with open(path, "rb") as f:
        priv = serialization.load_pem_private_key(f.read(), password=None)
    today = dt.datetime.now(dt.timezone.utc).date()
    exp = dt.date.fromisoformat(expires) if expires else today + dt.timedelta(days=days)
    print(make_key(priv, tier, exp, issued=today, sub=sub or None))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--private-key", default=os.environ.get("GAUNTLY_SIGNING_KEY", DEFAULT_KEY))
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen")
    m = sub.add_parser("mint")
    m.add_argument("--tier", choices=["pro", "team"], required=True)
    g = m.add_mutually_exclusive_group()
    g.add_argument("--days", type=int, default=365)
    g.add_argument("--expires", help="YYYY-MM-DD (last valid day)")
    m.add_argument("--sub", help="optional label, e.g. buyer email")
    a = p.parse_args()
    if a.cmd == "keygen":
        return keygen(a.private_key)
    return mint(a.private_key, a.tier, a.days, a.expires, a.sub)


if __name__ == "__main__":
    sys.exit(main())
