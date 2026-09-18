from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from authority import AuthorizationAuthority, SignedAuthorization
from authorization_store import SignedAuthorizationStore, AuthorizationTamperError
from permissions import (
    ActionRequest,
    Authorization,
    DirectAuthorizationGrantDisabled,
    PermissionDecision,
    PermissionEngine,
    RiskLevel,
)


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    key = tmp / "authority.key"
    ledger = tmp / "authorizations.jsonl"

    authority = AuthorizationAuthority.open_or_create(key)
    store = SignedAuthorizationStore(ledger, authority=authority)
    engine = PermissionEngine(store)

    auth = Authorization(
        action="workflow.change",
        max_risk=RiskLevel.MODERATE_EXTERNAL,
        service="service-A",
        granted_by="founder",
    )

    try:
        engine.grant(auth)
    except DirectAuthorizationGrantDisabled:
        print("RAW SELF-AUTHORIZATION BLOCKED: OK")
    else:
        raise RuntimeError("raw authorization was accepted")

    signed = authority.issue(auth)
    store.install(signed)

    req = ActionRequest(
        action="workflow.change",
        risk=RiskLevel.MODERATE_EXTERNAL,
        service="service-A",
    )
    result = engine.evaluate(req)
    assert result.decision == PermissionDecision.ALLOW
    assert result.permission_basis == auth.id
    print("SIGNED AUTHORIZATION ACCEPTED: OK")

    # Reopen both authority and store to prove persistence across process restart.
    authority2 = AuthorizationAuthority.open_or_create(key)
    store2 = SignedAuthorizationStore(ledger, authority=authority2)
    engine2 = PermissionEngine(store2)
    assert engine2.evaluate(req).decision == PermissionDecision.ALLOW
    print("AUTHORIZATION PERSISTS AFTER RESTART: OK")

    # Exact material scope still applies after persistence.
    other = ActionRequest(
        action="workflow.change",
        risk=RiskLevel.MODERATE_EXTERNAL,
        service="service-B",
    )
    assert engine2.evaluate(other).decision == PermissionDecision.ASK
    print("PERSISTED SCOPE DOES NOT EXPAND: OK")

    # Revocation survives restart.
    assert engine2.revoke(auth.id) is True
    store3 = SignedAuthorizationStore(ledger, authority=authority2)
    engine3 = PermissionEngine(store3)
    assert engine3.evaluate(req).decision == PermissionDecision.ASK
    print("REVOCATION PERSISTS: OK")

    # Expired authorization is ignored.
    expired_auth = Authorization(
        action="external.sync",
        max_risk=RiskLevel.SENSITIVE,
        service="service-C",
        granted_by="founder",
    )
    expired_at = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    store3.install(authority2.issue(expired_auth, expires_at=expired_at))
    expired_req = ActionRequest(
        action="external.sync",
        risk=RiskLevel.SENSITIVE,
        service="service-C",
    )
    assert engine3.evaluate(expired_req).decision == PermissionDecision.ASK
    print("EXPIRED AUTHORIZATION IGNORED: OK")

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    key = tmp / "authority.key"
    ledger = tmp / "authorizations.jsonl"
    authority = AuthorizationAuthority.open_or_create(key)
    store = SignedAuthorizationStore(ledger, authority=authority)
    auth = Authorization(
        action="workflow.change",
        max_risk=RiskLevel.MODERATE_EXTERNAL,
        service="service-A",
    )
    store.install(authority.issue(auth))

    # Modify the signed payload without recomputing the signature.
    event = json.loads(ledger.read_text().splitlines()[0])
    event["signed"]["authorization"]["service"] = "attacker-service"
    ledger.write_text(json.dumps(event) + "\n")

    try:
        SignedAuthorizationStore(ledger, authority=authority)
    except AuthorizationTamperError:
        print("TAMPERED AUTHORIZATION REJECTED: OK")
    else:
        raise RuntimeError("tampered authorization was accepted")

print("AUTHORIZATION TRUST: PASS")
