from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

sys.path.insert(0, str(SRC))

from lifecycle import (
    CoreLifecycle,
    CoreState,
    InvalidTransition,
)


core = CoreLifecycle()

assert core.state == CoreState.SLEEP

path = [
    CoreState.LISTEN,
    CoreState.THINK,
    CoreState.PLAN,
    CoreState.ACT,
    CoreState.VERIFY,
    CoreState.REMEMBER,
    CoreState.LISTEN,
    CoreState.SLEEP,
]

for state in path:
    core.transition(state)

assert core.state == CoreState.SLEEP

print("FULL LIFECYCLE PATH: OK")


try:
    core.transition(CoreState.ACT)
except InvalidTransition:
    print("INVALID TRANSITION BLOCKED: OK")
else:
    raise RuntimeError(
        "Lifecycle accepted SLEEP -> ACT"
    )

print("LIFECYCLE: PASS")
