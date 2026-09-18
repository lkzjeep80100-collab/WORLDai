from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-permissions" / "src",
    ROOT / "core-memory" / "src",
):
    sys.path.insert(0, str(path))

from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from identity_memory import (
    IDENTITY_WRITE_ACTION,
    IDENTITY_WRITE_SCOPE,
    IdentityMemoryAuthorizer,
)
from memory_engine import IdentityProtectionError, MemoryEngine
from permissions import Authorization, PermissionEngine, RiskLevel


def expect_blocked(engine, authorization_id):
    try:
        engine.create_record(
            domain="IDENTITY",
            layer="identity",
            title="Protected CORE identity",
            value={"change": "test"},
            source_type="founder",
            identity_authorization_id=authorization_id,
        )
    except IdentityProtectionError:
        return
    raise RuntimeError("identity write was accepted without valid proof")


with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    authority = AuthorizationAuthority.open_or_create(tmp / "authority.key")
    store = SignedAuthorizationStore(
        tmp / "authorizations.jsonl",
        authority=authority,
    )
    permissions = PermissionEngine(store)
    memory = MemoryEngine(
        identity_authorizer=IdentityMemoryAuthorizer(permissions)
    )

    expect_blocked(memory, "forged-id")
    print("FORGED IDENTITY PROOF BLOCKED: OK")

    wrong_scope = Authorization(
        action=IDENTITY_WRITE_ACTION,
        actor="CORE",
        max_risk=RiskLevel.SENSITIVE,
        permission_scope="core-memory:projects",
        granted_by="founder",
    )
    store.install(authority.issue(wrong_scope))
    expect_blocked(memory, wrong_scope.id)
    print("OUT-OF-SCOPE IDENTITY PROOF BLOCKED: OK")

    valid = Authorization(
        action=IDENTITY_WRITE_ACTION,
        actor="CORE",
        max_risk=RiskLevel.SENSITIVE,
        permission_scope=IDENTITY_WRITE_SCOPE,
        granted_by="founder",
    )
    store.install(authority.issue(valid))
    record = memory.create_record(
        domain="IDENTITY",
        layer="identity",
        title="Authorized CORE identity record",
        value={"change": "signed-proof-test"},
        source_type="founder",
        identity_authorization_id=valid.id,
    )
    assert record.domain == "IDENTITY"
    print("SIGNED IDENTITY PROOF ACCEPTED: OK")

    assert permissions.revoke(valid.id) is True
    expect_blocked(memory, valid.id)
    print("REVOKED IDENTITY PROOF BLOCKED: OK")

    expired = Authorization(
        action=IDENTITY_WRITE_ACTION,
        actor="CORE",
        max_risk=RiskLevel.SENSITIVE,
        permission_scope=IDENTITY_WRITE_SCOPE,
        granted_by="founder",
    )
    expired_at = (
        datetime.now(timezone.utc) - timedelta(seconds=1)
    ).isoformat()
    store.install(authority.issue(expired, expires_at=expired_at))
    expect_blocked(memory, expired.id)
    print("EXPIRED IDENTITY PROOF BLOCKED: OK")

print("IDENTITY MEMORY AUTHORIZATION: PASS")
