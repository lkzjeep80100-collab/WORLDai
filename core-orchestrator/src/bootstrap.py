from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from android_tools import register_android_tools
from interaction_tools import register_interaction_tools
from backend_factory import build_android_backend
from audit import AuditLog
from authority import AuthorizationAuthority
from authorization_store import SignedAuthorizationStore
from controller import AndroidUIController
from core_loop import CoreLoop
from executor import ToolExecutor
from identity_memory import IdentityMemoryAuthorizer
from llm_router import OllamaBrain, OllamaWorkflowPlanner
from local_tools import build_default_registry
from terminal_tools import register_terminal_tools
from paypal_tools import register_paypal_tools
from paypal_receipts import PayPalReceiptStore
from memory_engine import MemoryEngine
from multi_step import MultiStepLoop
from workflow_journal import WorkflowJournalStore
from workflow_tools import register_workflow_tools
from permissions import PermissionEngine
from planner import MultiStepPlanner
from router import BrainRouter
from runtime import CoreRuntime
from sqlite_adapter import SQLiteMemoryStorage


@dataclass
class CoreComponents:
    root: Path
    runtime: CoreRuntime
    registry: object
    permissions: PermissionEngine
    executor: ToolExecutor
    memory_engine: MemoryEngine
    memory_storage: SQLiteMemoryStorage
    loop: CoreLoop
    workflow: MultiStepLoop
    workflow_journal_store: WorkflowJournalStore
    android: AndroidUIController

    def close(self) -> None:
        self.memory_storage.close()


def build_components(project_root: str | Path) -> CoreComponents:
    root = Path(project_root).resolve()
    runtime = CoreRuntime(
        root / "core-runtime" / "state" / "events.jsonl"
    )
    registry = build_default_registry(root)
    register_terminal_tools(registry, root)
    paypal_receipt_store = PayPalReceiptStore(
        root / "core-tools" / "state" / "paypal-receipts"
    )
    register_paypal_tools(
        registry,
        receipt_store=paypal_receipt_store,
    )

    android = AndroidUIController(
        build_android_backend(root),
        state_dir=root / "core-android" / "state",
    )
    register_android_tools(registry, android, root)
    register_interaction_tools(registry, android, root)

    authority = AuthorizationAuthority.open_or_create(
        root / "core-permissions" / "state" / "founder.authority.key"
    )
    authorization_store = SignedAuthorizationStore(
        root / "core-permissions" / "data" / "authorizations.jsonl",
        authority=authority,
    )
    permissions = PermissionEngine(authorization_store)
    audit = AuditLog(
        root / "core-tools" / "data" / "audit.jsonl"
    )
    storage = SQLiteMemoryStorage(
        root / "core-memory" / "data" / "core-live.db"
    )
    memory_engine = MemoryEngine(
        identity_authorizer=IdentityMemoryAuthorizer(permissions)
    )

    executor = ToolExecutor(
        registry=registry,
        permissions=permissions,
        runtime=runtime,
        audit=audit,
    )
    llm_brain = None
    if os.environ.get("CORE_LLM_BRAIN", "").strip().lower() in {"1", "true", "yes", "on"}:
        llm_brain = OllamaBrain(registry)
    loop = CoreLoop(
        runtime=runtime,
        router=BrainRouter(registry),
        executor=executor,
        memory_engine=memory_engine,
        memory_storage=storage,
        llm_brain=llm_brain,
    )
    workflow_journal_store = WorkflowJournalStore(
        root / "core-orchestrator" / "state" / "workflows"
    )
    register_workflow_tools(registry, workflow_journal_store)
    llm_planner = None
    if os.environ.get("CORE_LLM_PLANNER", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        llm_planner = OllamaWorkflowPlanner(registry)
    workflow = MultiStepLoop(
        runtime=runtime,
        planner=MultiStepPlanner(registry),
        executor=executor,
        memory_engine=memory_engine,
        memory_storage=storage,
        journal_store=workflow_journal_store,
        llm_planner=llm_planner,
    )

    return CoreComponents(
        root=root,
        runtime=runtime,
        registry=registry,
        permissions=permissions,
        executor=executor,
        memory_engine=memory_engine,
        memory_storage=storage,
        loop=loop,
        workflow=workflow,
        workflow_journal_store=workflow_journal_store,
        android=android,
    )
