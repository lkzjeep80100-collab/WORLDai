from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    detail: str


Verifier = Callable[[dict[str, Any], Any], VerificationResult]


def always_verified(_: dict[str, Any], __: Any) -> VerificationResult:
    return VerificationResult(ok=True, detail="No additional verification required")
