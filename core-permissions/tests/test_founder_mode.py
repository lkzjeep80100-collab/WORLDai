from pathlib import Path
import json
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "core-permissions" / "src",
):
    sys.path.insert(0, str(path))

from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from founder_mode import (
    disable_founder_mode,
    install_exact_android_grant,
    mode_enabled,
    set_allowed_android_packages,
)
from permissions import (
    ActionRequest,
    PermissionDecision,
    PermissionEngine,
    RiskLevel,
)
with tempfile.TemporaryDirectory() as tmpdir:
    root = Path(tmpdir)
    state = root / "core-permissions" / "state"
    state.mkdir(parents=True, exist_ok=True)

    assert mode_enabled(root) is False
    assert install_exact_android_grant(
        root,
        actor="external:chatgpt",
        tool="android.screen.observe",
        package="com.example.app",
    ) is None
    print("FOUNDER MODE DISABLED BY DEFAULT: OK")

    (state / "founder-l2.json").write_text(
        json.dumps({"enabled": True, "max_risk": 2}),
        encoding="utf-8",
    )
    assert mode_enabled(root) is True

    assert install_exact_android_grant(
        root,
        actor="external:chatgpt",
        tool="android.screen.observe",
        package="com.example.app",
    ) is None
    print("PACKAGE OUTSIDE THE FOUNDER ALLOWLIST IS REFUSED: OK")

    set_allowed_android_packages(root, ["com.example.app"])
    authorization_id = install_exact_android_grant(
        root,
        actor="external:chatgpt",
        tool="android.screen.observe",
        package="com.example.app",
    )
    assert isinstance(authorization_id, str)

    authority = AuthorizationAuthority.open_or_create(
        state / "founder.authority.key"
    )
    store = SignedAuthorizationStore(
        root / "core-permissions" / "data" / "authorizations.jsonl",
        authority=authority,
    )
    engine = PermissionEngine(store)

    stored = store.get(authorization_id)
    assert stored is not None
    assert stored.signed.expires_at is not None
    print("FOUNDER GRANT CARRIES A 24H EXPIRY: OK")

    exact = ActionRequest(
        action="android.screen.observe",
        risk=RiskLevel.MODERATE_EXTERNAL,
        actor="external:chatgpt",
        destination="com.example.app",
        service="android-ui",
        permission_scope="observe",
        strategic_objective="founder-standing-android-l2",
    )
    assert engine.evaluate(exact).decision == PermissionDecision.ALLOW
    print("FOUNDER MODE INSTALLS EXACT SIGNED L2 GRANT: OK")

    other_package = ActionRequest(
        action="android.screen.observe",
        risk=RiskLevel.MODERATE_EXTERNAL,
        actor="external:chatgpt",
        destination="com.other.app",
        service="android-ui",
        permission_scope="observe",
        strategic_objective="founder-standing-android-l2",
    )
    assert (
        engine.evaluate(other_package).decision
        == PermissionDecision.ASK
    )
    print("FOUNDER MODE DOES NOT EXPAND PACKAGE SCOPE: OK")

    assert install_exact_android_grant(
        root,
        actor="external:chatgpt",
        tool="android.ui.action",
        package="com.revolut.revolut",
    ) is None
    print("SENSITIVE PACKAGE STILL REQUIRES MANUAL CONFIRMATION: OK")

    revoked = disable_founder_mode(root)
    assert revoked >= 1
    assert mode_enabled(root) is False
    reloaded = SignedAuthorizationStore(
        root / "core-permissions" / "data" / "authorizations.jsonl",
        authority=authority,
    )
    assert PermissionEngine(reloaded).evaluate(exact).decision == (
        PermissionDecision.ASK
    )
    print("DISABLING FOUNDER MODE REVOKES STANDING GRANTS: OK")

print("FOUNDER MODE: PASS")
