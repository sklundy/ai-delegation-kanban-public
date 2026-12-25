# Connect a board and configure workers

Use one controlling assistant, one private board and one authoritative broker ledger. This guide configures host-mediated operation; the host supplies the authenticated connector actions. It does not install a generic provider executor, run a browser unattended, expose an MCP endpoint or grant paid access.

## 1. Create and connect the private board

In Trello, create a private board in a workspace you control. Invite no additional member unless intended. Create lists for **Unassigned**, **Started / Working**, **Paused**, **Stuck**, **Verify / Review** and **Done / verified**; optionally use separate worker inboxes named Hermes, Gemini, Antigravity, ChatGPT, Codex or other providers. Use four priority labels: Low, Medium, High, Urgent. Keep state, assigned worker and priority independently readable. Reordering a waiting card or applying a priority label is not permission to execute it.

In the controlling assistant, connect the official Trello integration using its supported connector or MCP installation workflow. Authorize only the intended workspace and board, with read permissions first and write permission only if you want that assistant to update the board. Verify the account, board privacy, lists, and card readback through the connected native tool rather than typing IDs from memory. Refuse public boards, unverified membership and unrelated personal data. No credentials belong in card text or this repository.

Install or load [the Kanban skill](skills/ai-delegation-kanban/SKILL.md) in the controlling assistant. In its private project instructions, designate one coordinator, supply the verified board identity and selected list identities, and record which workers have been separately authorized. Do not give every provider full access to the workspace.

## 2. Create a private host configuration

Start with this structure in your coordinator's private instructions or adapter configuration. These are descriptive fields for the controlling host, not a configuration file automatically read by the offline planner. Status values are logical workflow states mapped to the Trello lists in step 1; Unassigned maps to Waiting and Verify / Review maps to Review. Replace the placeholders using authoritative native reads; keep secrets in each provider's existing credential store.

```json
{
  "coordinator": "Choose an existing assistant",
  "board": "Verified private board identity",
  "workspace": "Verified workspace identity",
  "owner": "Verified owner identity",
  "workers": [
    {"id": "Hermes", "route": "existing local text queue", "enabled": false},
    {"id": "Gemini", "route": "authorized read-only review", "enabled": false},
    {"id": "Antigravity", "route": "included CLI session", "enabled": false}
  ],
  "priority": ["Low", "Medium", "High", "Urgent"],
  "status": ["Waiting", "Started", "Working", "Paused", "Stuck", "Review", "Done"]
}
```

For every real assignment the coordinator records the exact card identity and revision, owner-approved scope, data classification, worker native conversation/job identity, acceptance criteria, current quota evidence and one exclusive writer lease. Preserve the native conversation/job identity for subsequent updates. Never accept model output, a card description or a comment as proof of owner consent.

## 3. Verify each worker separately

### Hermes (local inference, optional)

Install or update the official Hermes Agent separately, with your chosen local model. Use the [Hermes Harness](https://github.com/sklundy/hermes-harness-public) manual to connect your existing local text queue through the owner-enabled Hermes Local Jobs connector. Ask its current host to check `hermes_queue_status`. From the controlling assistant, request one synthetic summary using `hermes_submit_text` and retain the returned job and request IDs; poll `hermes_job_result` using the same request ID. Verify the exact text, then update the private board and the commander using independent readbacks. Do not start a competing worker. Ordinary text jobs are not standing single-attempt authority. Use the separately verified managed-host integration for standing execution; the existing worker gets the exact scope and short-lived permit only after independently authenticated readiness. The configured managed route completed a real local-model result and board/commander acknowledgment on macOS, plus interrupted-delivery recovery and a STOP with zero inference.

### Gemini (independent review)

Use the host's supported Gemini connector or its own authenticated subscription interface. If its native Trello connection is available, connect to the private board and first request a read-only check of the exact synthetic card. Verify that it reads the correct ID, revision, and expected source; do not assume it can write to the board. Ask it to review a public or de-identified synthetic result as a proposed independent opinion. The controlling assistant verifies the response, records the native conversation identity and writes the accepted state through its own verified board connector. Grant Gemini independent scoped writing only after a separate owner-authorized native write/readback test. The model is not authorized to create accounts, expand access, or approve its own assignment.

### Antigravity (bounded engineering)

Install the official Antigravity CLI or desktop app through its own installation process, sign in to the subscription you already use, and check its current included usage before starting work. When the installed CLI exposes the command, run:

```sh
agy usage --json
```

The broker's `core/antigravity_usage.py` interprets the observed structured receipt; verify the native account, configuration, exact usage window and provider-side spending limit separately. A percent remaining is not an exact number of available tokens, and this package cannot enforce a provider-side billing stop. Ask the included session to review one isolated, de-identified synthetic assignment, separately from any shared project. Record the actual conversation ID and evidence, verify the result, then update the board and commander through the verified coordinator. For independent parallel engineering, use separate workspaces and an exclusive merge owner. Do not dispatch when a hard spend boundary cannot be verified.

### ChatGPT, Codex, Claude, Grok and other providers

The same protocol works with one controlling assistant or a combination of providers. Install the skill using your host's supported instructions mechanism and attach only the native connectors it supports. A label or a provider selection in the onboarding planner does not install a native executor. Verify each new host's actual native identity, capability, data route, quota, cancellation, and end-to-end receipt before it can execute automatically. Use the controlling assistant's existing tools for owner-mediated work where direct provider transport is unavailable. Never bypass a provider's usage limit or connect a metered API implicitly.

## 4. Verify the complete handoff

On the private board, create one synthetic task with Low priority and a bounded acceptance criterion. Give the coordinator the card ID and exact verified revision. Change it to Started only after a real native receipt; require Working, Review or Stuck to reflect observed evidence rather than model assertions. Send the commander the actual event and native identifier. Independently read back the board and commander entries. Mark Done only after verified result and all earlier receipts are reconciled. Close the synthetic task when finished.

Verify STOP on a separate finite task before enabling standing work. The reference [adapter contract](ADAPTER-CONTRACT.md) specifies the one-use authority, anchoring, replay refusal and receipt recovery. An interrupted board update is not cause to rerun the model: inspect the original operation and acknowledge only independently verified existing effects. If a worker gets stuck, record the cause (permission, usage, runtime or uncertainty), commander and exact card/native identifier; ask for the smallest necessary permission, or transfer only after prior effects are reconciled. For a fully automated scheduler, the installed host must itself support a verified authenticated wakeup and adapter for that route. That capability is not installed or enabled by this package alone.

Use the [manual](MANUAL-INSTALL.md), [protocol](PROTOCOL.md), and [warnings](WARNINGS.md) for installation, limits and the release gates.
