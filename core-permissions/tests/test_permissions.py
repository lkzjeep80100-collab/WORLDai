from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from permissions import (
    ActionRequest,
    Authorization,
    PermissionDecision,
    PermissionEngine,
    RiskLevel,
)


engine = PermissionEngine()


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

auth_id = engine.grant(authorization)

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

engine.grant(payment_auth)

assert engine.evaluate(money).decision == PermissionDecision.ALLOW
print("LEVEL 3 EXPLICIT AUTHORIZATION: OK")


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

engine.grant(critical_auth)

critical = ActionRequest(
    action="destroy_infrastructure",
    risk=RiskLevel.CRITICAL,
    irreversible=True,
)

assert engine.evaluate(critical).decision == PermissionDecision.ASK
print("LEVEL 4 HUMAN INTERVENTION: OK")

print("PERMISSION ENGINE: PASS")
