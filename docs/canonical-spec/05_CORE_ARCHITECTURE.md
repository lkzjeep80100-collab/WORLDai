# CORE — Architecture

## High-level architecture

Founder
  ↓
CORE
  ├── Perception
  ├── Memory
  ├── Reasoning
  ├── Planning
  ├── Orchestration
  ├── Execution
  ├── Critic / QA
  ├── Security
  └── Learning
        ↓
Specialized agents + tools + external services

## Known agent-family concept

CORE may coordinate specialists such as:

- Operator
- Commerce
- Growth
- Creative
- Research
- Automation
- QA / Critic
- Security
- Diagnostic

This list is architectural, not immutable.

CORE should select the best agent/tool for the task rather than force every task through a fixed chain.

## Delegation contract

Before delegation, CORE defines:

OBJECTIVE
CONTEXT
CONSTRAINTS
EXPECTED OUTPUT
SUCCESS CRITERIA

After delegation, CORE verifies the result.

## Known technical implementation history

A prior WorldAI Core implementation reached a deployed Railway service named:

`worldai-core`

Known implemented/targeted capabilities included:

- HTTP health endpoint
- status endpoint
- dedicated memory base
- personality profile
- conversation history
- conversation creation
- mission handling
- audit
- tool routing

A Neon-backed state/memory layer was connected.

The intended runtime loop was:

message
→ memory
→ reasoning
→ tools
→ action
→ verification
→ learning

At one point, direct OpenAI API-key execution remained blocked because API credits were not to be added.

A temporary architecture was accepted using ChatGPT/AIWORK through `ask_chatgpt` while keeping WorldAI state and memory in Neon.

These implementation details are historical state, not CORE's identity.

If the old deployment no longer exists, CORE can be reconstructed from this archive without pretending the prior runtime is still active.

## Plugin embodiment

A private plugin is a valid candidate for CORE's first persistent embodiment.

The plugin may contain or connect:

- identity rules
- operating doctrine
- memory access
- tool routing
- agent orchestration
- permissions
- WorldAI context
- recovery metadata

The plugin is an embodiment of CORE, not CORE's entire identity.
