#!/usr/bin/env python3
"""Verify an exported OracleDock Studio audit bundle offline.

Usage:
  python tools/verify_audit_bundle.py path/to/audit-bundle.json

The bundle is the JSON returned by GET /api/audit/export. This script
recomputes the hash chain and verifies Ed25519 signatures without the server.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def audit_hash(ts: str, action: str, status: str, detail: str, prev_hash: str) -> str:
    payload = json.dumps(
        {"ts": ts, "action": action, "status": status, "detail": detail, "prev": prev_hash},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def policy(key_id: str, signed_from: int) -> bytes:
    return f"{signed_from}:{key_id}".encode("utf-8")


def verify(bundle: dict[str, Any]) -> dict[str, Any]:
    events = bundle.get("events", [])
    anchor = bundle.get("anchor")
    key = bundle.get("key")

    expected = anchor["hash"] if anchor else ""
    checked = legacy = signed = unsigned = unsigned_after = 0
    broken_at = reason = signature_broken_at = signature_reason = policy_error = None
    chain_valid = True
    chain_head = anchor["hash"] if anchor else None

    public_key: Ed25519PublicKey | None = None
    if key:
        try:
            loaded = serialization.load_pem_public_key(key["public_pem"].encode("ascii"))
            if isinstance(loaded, Ed25519PublicKey):
                public_key = loaded
            else:
                policy_error = "stored audit public key is not Ed25519"
        except Exception:
            policy_error = "stored audit public key is unreadable"
    else:
        policy_error = "bundle has no audit key"

    signed_from = key.get("signed_from") if key else None
    has_signed_rows = any(
        row.get("sig") is not None or row.get("key_id") is not None for row in events
    )
    if key and signed_from is not None:
        if public_key is None:
            policy_error = policy_error or "audit public key is unavailable"
        elif not key.get("policy_sig"):
            policy_error = "signing policy signature is missing"
        else:
            try:
                public_key.verify(
                    base64.b64decode(key["policy_sig"]),
                    policy(key["key_id"], int(signed_from)),
                )
            except Exception:
                policy_error = "signing policy signature is invalid"
    elif key and (key.get("policy_sig") or has_signed_rows):
        policy_error = "signing policy is incomplete"

    for row in events:
        if row.get("hash") is None:
            legacy += 1
            continue
        checked += 1

        if chain_valid:
            if row.get("prev_hash") != expected:
                chain_valid = False
                broken_at = row.get("id")
                reason = "prev_hash does not match the previous event"
            else:
                digest = audit_hash(
                    row["ts"], row["action"], row["status"], row["detail"], row["prev_hash"]
                )
                if digest != row["hash"]:
                    chain_valid = False
                    broken_at = row.get("id")
                    reason = "event content does not match its stored hash"
                else:
                    expected = row["hash"]
                    chain_head = row["hash"]

        if row.get("sig") is not None:
            if public_key is None:
                if signature_broken_at is None:
                    signature_broken_at = row.get("id")
                    signature_reason = "no public key is available to verify the signature"
            elif not key or row.get("key_id") != key.get("key_id"):
                if signature_broken_at is None:
                    signature_broken_at = row.get("id")
                    signature_reason = "signature key id does not match the stored key"
            else:
                try:
                    public_key.verify(base64.b64decode(row["sig"]), bytes.fromhex(row["hash"]))
                except (InvalidSignature, TypeError, ValueError):
                    if signature_broken_at is None:
                        signature_broken_at = row.get("id")
                        signature_reason = "event signature does not match its hash"
                else:
                    signed += 1
        elif row.get("key_id") is not None:
            if signature_broken_at is None:
                signature_broken_at = row.get("id")
                signature_reason = "signed event lost its signature"
        else:
            unsigned += 1
            if signed_from is not None and int(row["id"]) >= int(signed_from):
                unsigned_after += 1
                if signature_broken_at is None:
                    signature_broken_at = row.get("id")
                    signature_reason = "signed event lost its signature"

    signatures_valid = (
        key is not None
        and public_key is not None
        and policy_error is None
        and signature_broken_at is None
        and unsigned_after == 0
    )
    return {
        "valid": chain_valid and policy_error is None and signature_broken_at is None,
        "chain_valid": chain_valid,
        "signatures_valid": signatures_valid,
        "checked": checked,
        "legacy": legacy,
        "signed": signed,
        "unsigned": unsigned,
        "chain_head": chain_head,
        "broken_at": broken_at,
        "reason": reason,
        "signature_broken_at": signature_broken_at,
        "signature_reason": signature_reason or policy_error,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: verify_audit_bundle.py <bundle.json>", file=sys.stderr)
        return 2
    bundle = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    result = verify(bundle)
    print(json.dumps(result, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
