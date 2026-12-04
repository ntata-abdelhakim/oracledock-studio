from __future__ import annotations

import json
import sqlite3

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import store


def _fresh(monkeypatch, tmp_path) -> str:
    db_path = tmp_path / "studio.db"
    monkeypatch.setattr(store, "DB_PATH", db_path)
    monkeypatch.setattr(store, "AUDIT_KEY_PATH", tmp_path / "audit_signing_key.pem")
    store.init_db()
    return str(db_path)


def test_audit_chain_verifies_and_detects_tampering(monkeypatch, tmp_path) -> None:
    db_path = _fresh(monkeypatch, tmp_path)
    store.add_audit("job.backup", "queued", "first")
    store.add_audit("job.backup", "running", "second")
    store.add_audit("job.backup", "succeeded", "third")

    proof = store.verify_audit()
    assert proof["valid"] is True
    assert proof["checked"] == 3
    assert proof["legacy"] == 0
    assert proof["broken_at"] is None
    assert proof["chain_head"]
    assert proof["signed"] == 3
    assert proof["signatures_valid"] is True
    assert proof["signed_from"] == 1
    assert proof["key_id"]

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE audit_events SET detail = 'rewritten' WHERE id = 2"
        )

    tampered = store.verify_audit()
    assert tampered["valid"] is False
    assert tampered["broken_at"] == 2
    assert "content" in tampered["reason"]


def test_tampered_signature_is_detected(monkeypatch, tmp_path) -> None:
    db_path = _fresh(monkeypatch, tmp_path)
    store.add_audit("job.backup", "succeeded", "signed")

    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE audit_events SET sig = 'AAAA' WHERE id = 1")

    proof = store.verify_audit()
    assert proof["chain_valid"] is True
    assert proof["signatures_valid"] is False
    assert proof["signature_broken_at"] == 1
    assert "signature" in (proof["signature_reason"] or "").lower()


def test_audit_detects_a_removed_event(monkeypatch, tmp_path) -> None:
    db_path = _fresh(monkeypatch, tmp_path)
    store.add_audit("job.start", "queued")
    store.add_audit("job.start", "running")
    store.add_audit("job.start", "succeeded")

    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM audit_events WHERE id = 2")

    proof = store.verify_audit()
    assert proof["valid"] is False
    assert proof["broken_at"] == 3
    assert "prev_hash" in proof["reason"]


def test_legacy_events_are_labelled_not_failed(monkeypatch, tmp_path) -> None:
    db_path = _fresh(monkeypatch, tmp_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO audit_events (ts, action, status, detail) VALUES (?, ?, ?, ?)",
            ("2026-01-01T00:00:00+00:00", "legacy.action", "succeeded", "pre-chain"),
        )
    store.add_audit("job.backup", "succeeded")

    proof = store.verify_audit()
    assert proof["valid"] is True
    assert proof["legacy"] == 1
    assert proof["checked"] == 1


def test_pruning_anchors_the_chain_and_keeps_it_valid(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "AUDIT_LIMIT", 5)
    db_path = _fresh(monkeypatch, tmp_path)
    for index in range(8):
        store.add_audit("job.backup", "succeeded", f"event {index}")

    store.init_db()  # simulate the startup retention pass

    with sqlite3.connect(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
    assert count == 5

    proof = store.verify_audit()
    assert proof["valid"] is True
    assert proof["checked"] == 5
    assert proof["anchored"] is True
    assert proof["anchor"] is not None
    assert proof["anchor"]["seq"] == 3

    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE audit_anchor SET hash = 'deadbeef' WHERE id = 1")

    broken = store.verify_audit()
    assert broken["valid"] is False
    assert broken["broken_at"] == 4


def test_audit_page_filters_and_reports_total(monkeypatch, tmp_path) -> None:
    _fresh(monkeypatch, tmp_path)
    store.add_audit("job.backup", "queued")
    store.add_audit("job.backup", "succeeded")
    store.add_audit("job.restore", "succeeded")

    page = store.audit_page(action="job.backup", limit=10)
    assert page["total"] == 2
    assert [event["status"] for event in page["events"]] == ["succeeded", "queued"]
    assert page["actions"] == ["job.backup", "job.restore"]

    page = store.audit_page(status="succeeded", limit=10, offset=1)
    assert page["total"] == 2
    assert len(page["events"]) == 1
    assert page["events"][0]["action"] == "job.backup"


def test_stripped_signature_is_detected(monkeypatch, tmp_path) -> None:
    db_path = _fresh(monkeypatch, tmp_path)
    store.add_audit("job.backup", "succeeded", "signed")
    store.add_audit("job.backup", "succeeded", "signed too")

    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE audit_events SET sig = NULL, key_id = NULL WHERE id = 1")

    proof = store.verify_audit()
    assert proof["chain_valid"] is True
    assert proof["valid"] is False
    assert proof["signature_broken_at"] == 1


def test_key_loss_preserves_old_signatures_and_flags_new_unsigned_events(
    monkeypatch, tmp_path
) -> None:
    db_path = _fresh(monkeypatch, tmp_path)
    store.add_audit("job.backup", "succeeded", "before key loss")
    key_path = tmp_path / "audit_signing_key.pem"
    key_backup = tmp_path / "key.backup"
    key_path.rename(key_backup)

    store.add_audit("job.backup", "succeeded", "after key loss")
    proof = store.verify_audit()
    assert proof["chain_valid"] is True
    assert proof["signed"] == 1
    assert proof["unsigned"] == 1
    assert proof["signing_available"] is False
    assert proof["signatures_valid"] is False
    assert proof["signed_from"] == 1

    key_backup.rename(key_path)
    restored = store.verify_audit()
    assert restored["signatures_valid"] is False
    assert restored["signing_available"] is True
    assert restored["unsigned_after_signed_from"] == 1


def test_replaced_key_file_is_not_used_for_signing(monkeypatch, tmp_path) -> None:
    _fresh(monkeypatch, tmp_path)
    store.add_audit("job.backup", "succeeded", "before replacement")

    replacement = Ed25519PrivateKey.generate()
    store.AUDIT_KEY_PATH.write_bytes(
        replacement.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    store.add_audit("job.backup", "succeeded", "after replacement")

    proof = store.verify_audit()
    assert proof["chain_valid"] is True
    assert proof["signed"] == 1
    assert proof["unsigned"] == 1
    assert proof["signing_available"] is False
    assert "does not match" in (proof["signing_error"] or "")
    assert proof["signatures_valid"] is False


def test_missing_signing_policy_is_detected(monkeypatch, tmp_path) -> None:
    db_path = _fresh(monkeypatch, tmp_path)
    store.add_audit("job.backup", "succeeded", "signed")

    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE audit_key SET signed_from = NULL, policy_sig = NULL")

    proof = store.verify_audit()
    assert proof["policy_error"] == "signing policy is incomplete"
    assert proof["signatures_valid"] is False
    assert proof["valid"] is False


def test_export_bundle_verifies_offline(monkeypatch, tmp_path) -> None:
    _fresh(monkeypatch, tmp_path)
    store.add_audit("job.backup", "queued", "one")
    store.add_audit("job.backup", "succeeded", "two")

    bundle = store.audit_export()
    assert bundle["format"] == "oracledock-audit-bundle"
    assert bundle["key"]["algorithm"] == "Ed25519"
    assert "BEGIN PUBLIC KEY" in bundle["key"]["public_pem"]
    assert "PRIVATE KEY" not in json.dumps(bundle)

    from tools.verify_audit_bundle import verify

    result = verify(bundle)
    assert result["valid"] is True
    assert result["signed"] == 2

    tampered = json.loads(json.dumps(bundle))
    tampered["events"][1]["detail"] = "edited"
    assert verify(tampered)["valid"] is False

    stripped_policy = json.loads(json.dumps(bundle))
    stripped_policy["key"]["signed_from"] = None
    stripped_policy["key"]["policy_sig"] = None
    assert verify(stripped_policy)["valid"] is False

    stripped_signature = json.loads(json.dumps(bundle))
    stripped_signature["events"][0]["sig"] = None
    stripped_signature["events"][0]["key_id"] = None
    assert verify(stripped_signature)["valid"] is False


def test_policy_signature_detects_metadata_tampering(monkeypatch, tmp_path) -> None:
    db_path = _fresh(monkeypatch, tmp_path)
    store.add_audit("job.backup", "succeeded", "signed")

    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE audit_key SET signed_from = 999")

    proof = store.verify_audit()
    assert proof["policy_error"]
    assert proof["signatures_valid"] is False
    assert proof["valid"] is False
