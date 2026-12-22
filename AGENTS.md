# AI Agent Entry Point (Protocol V2)

Hello, Agent.

> Building or modifying an SDK, app shell, or composer manifest? Read `SDK_ECOSYSTEM.md` first.

This repository is your **Single Source of Truth (SSO)**. It defines the Standard.
Your **State** (Memory) lives locally in the project's `.rokct/` folder.

## Quick Start
1.  **Read `.cursorrules`**: For high-priority rules.
2.  **Check Local State**:
    *   Does `.rokct/` exist in the project root?
    *   **NO**: Run `workflows/init_protocol.md` to install your brain.
    *   **YES**: Read `.rokct/memory.md`.

## Your Goal
Maximize productivity. Maintain your own memory. Follow the rules.

## Changing Dart in an SDK repo
Run its tests before the merge: `python3 tools/sdk_tests/ask.py <sdk> --ref <repo>=<branch>`. Read `tools/sdk_tests/README.md` first;
this repo's logs are public, so the SDK code must never show in them.

## House rules (checked on every PR)
PRs that break our standing rules are rejected (auto-merge bot and verifier). Rules and fixes: RokctAI/shared-workflows `scripts/house_rules/RULES.md`; this repo's settings: `.rokct/house-rules.json`.
