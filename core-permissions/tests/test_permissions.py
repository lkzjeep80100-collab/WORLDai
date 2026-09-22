from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from permissions import (
    ActionRequest,
    Authorization,
    PermissionDecision,
    PermissionEngine,
    RiskLevel,
    CORE_FINANCIAL_SERVICE,
    CORE_FINANCIAL_ACCOUNT,
)


_tmp = tempfile.TemporaryDirectory()
_tmp_path = Path(_tmp.name)
authority = AuthorizationAuthority.open_or_create(_tmp_path / "authority.key")
store = SignedAuthorizationStore(_tmp_path / "authorizations.jsonl", authority=authority)
engine = PermissionEngine(store)


# Level 0: autonomous.
read = ActionRequest(
    action="read_project_status",
    risk=RiskLevel.OBSERVATION,
)

assert engine.evaluate(read).decision == PermissionDecision.ALLOW
print("LEVEL 0 AUTONOMY: OK")


# Level 1: reversible and autonomous by default.
draft = ActionRequest(
    action="prepare_draft",
    risk=RiskLevel.REVERSIBLE,
)

assert engine.evaluate(draft).decision == PermissionDecision.ALLOW
print("LEVEL 1 AUTONOMY: OK")


# Level 2 without authorization: ask.
workflow = ActionRequest(
    action="change_workflow",
    risk=RiskLevel.MODERATE_EXTERNAL,
    service="worldai-test",
)

assert engine.evaluate(workflow).decision == PermissionDecision.ASK
print("LEVEL 2 WITHOUT SCOPE: ASK OK")


# Grant once.
authorization = Authorization(
    action="change_workflow",
    max_risk=RiskLevel.MODERATE_EXTERNAL,
    service="worldai-test",
    granted_by="founder",
)

auth_id = store.install(authority.issue(authorization))

result = engine.evaluate(workflow)

assert result.decision == PermissionDecision.ALLOW
assert result.permission_basis == auth_id

print("ASK ONCE THEN EXECUTE: OK")


# Authorization must not silently expand to another service.
expanded = ActionRequest(
    action="change_workflow",
    risk=RiskLevel.MODERATE_EXTERNAL,
    service="different-service",
)

assert engine.evaluate(expanded).decision == PermissionDecision.ASK
print("AUTHORIZATION DOES NOT EXPAND: OK")


# Sensitive action needs explicit scope.
money = ActionRequest(
    action="send_payment",
    risk=RiskLevel.SENSITIVE,
    amount="10 EUR",
    destination="merchant-A",
    account="worldai-payments",
)

assert engine.evaluate(money).decision == PermissionDecision.ASK

payment_auth = Authorization(
    action="send_payment",
    max_risk=RiskLevel.SENSITIVE,
    amount="10 EUR",
    destination="merchant-A",
    account="worldai-payments",
    granted_by="founder",
)

store.install(authority.issue(payment_auth))

assert engine.evaluate(money).decision == PermissionDecision.ALLOW
print("LEVEL 3 EXPLICIT AUTHORIZATION: OK")


paypal_request = ActionRequest(
    action="finance.paypal.send",
    risk=RiskLevel.SENSITIVE,
    amount="10 EUR",
    destination="merchant-A",
    service="paypal",
    account="loveluna8069@gmail.com",
    permission_scope="send-exact-payment",
)
paypal_authorization = Authorization(
    action="finance.paypal.send",
    max_risk=RiskLevel.SENSITIVE,
    amount="10 EUR",
    destination="merchant-A",
    service="paypal",
    account="loveluna8069@gmail.com",
    permission_scope="send-exact-payment",
    granted_by="founder",
)
store.install(authority.issue(paypal_authorization))
assert engine.evaluate(paypal_request).decision == PermissionDecision.ALLOW

outside_service = ActionRequest(
    action="finance.paypal.send",
    risk=RiskLevel.SENSITIVE,
    amount="10 EUR",
    destination="merchant-A",
    service="revolut",
    account="loveluna8069@gmail.com",
    permission_scope="send-exact-payment",
)
assert engine.evaluate(outside_service).decision == PermissionDecision.DENY

outside_account = ActionRequest(
    action="finance.paypal.send",
    risk=RiskLevel.SENSITIVE,
    amount="10 EUR",
    destination="merchant-A",
    service="paypal",
    account="another@example.com",
    permission_scope="send-exact-payment",
)
assert engine.evaluate(outside_account).decision == PermissionDecision.DENY
assert CORE_FINANCIAL_SERVICE == "paypal"
assert CORE_FINANCIAL_ACCOUNT == "loveluna8069@gmail.com"
print("FINANCIAL AUTHORITY STOPS AT PAYPAL LOVELUNA: OK")


# Change amount -> new approval.
different_amount = ActionRequest(
    action="send_payment",
    risk=RiskLevel.SENSITIVE,
    amount="20 EUR",
    destination="merchant-A",
    account="worldai-payments",
)

assert (
    engine.evaluate(different_amount).decision
    == PermissionDecision.ASK
)

print("MATERIAL CHANGE REQUIRES APPROVAL: OK")


# Critical action: human intervention even if a grant exists.
critical_auth = Authorization(
    action="destroy_infrastructure",
    max_risk=RiskLevel.CRITICAL,
    irreversible=True,
    granted_by="founder",
)

store.install(authority.issue(critical_auth))

critical = ActionRequest(
    action="destroy_infrastructure",
    risk=RiskLevel.CRITICAL,
    irreversible=True,
)

assert engine.evaluate(critical).decision == PermissionDecision.ASK
print("LEVEL 4 HUMAN INTERVENTION: OK")

print("PERMISSION ENGINE: PASS")
