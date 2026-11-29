#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

export PYTHONPATH="$PWD/core-android/src:$PWD/core-orchestrator/src:$PWD/core-router/src:$PWD/core-tools/src:$PWD/core-permissions/src:$PWD/core-runtime/src:$PWD/core-memory/src:$PWD/core-memory/adapters${PYTHONPATH:+:$PYTHONPATH}"

echo "======================================"
echo " CORE ORCHESTRATION TEST SUITE"
echo "======================================"
echo

python core-orchestrator/tests/test_core_loop.py
echo
python core-orchestrator/tests/test_llm_brain_wiring.py
echo
python core-orchestrator/tests/test_llm_planner_wiring.py
echo
python core-orchestrator/tests/test_multi_step.py
echo
python core-orchestrator/tests/test_interaction_mission.py
echo
python core-orchestrator/tests/test_adaptive_interaction_mission.py
echo
python core-orchestrator/tests/test_goal_interaction_mission.py
echo
python core-orchestrator/tests/test_extended_scope_mission.py
echo
python core-orchestrator/tests/test_task_runtime.py

echo
echo "======================================"
echo " CORE ORCHESTRATION: ALL TESTS PASSED"
echo "======================================"
