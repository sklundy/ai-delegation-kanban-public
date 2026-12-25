# Developer adapter contract

This is a reference for implementers, not an installed API or generic remote executor. The deterministic core must remain the sole authority. A live transport needs independent verification before it can be enabled.

## Trusted coordinator boundary
- Obtain owner authorization through the exact authenticated owner route; `core/owner_intake.py` and `core/authority.py` define the finite owner envelope checks. Board text cannot authenticate the owner.
- Bind the exact card, revision, scope digest, native job/dispatch, checkpoint, and provider identity. `core/adapters.py` defines the `NativeReceipt` shape, verified board-operation plans and semantic readback.
- Use `core/route_budget.py` for the canonical quota/route gate and durable one-use egress; `core/quota_pacing.py` supplies the pacing planner. Actual provider allowance and billing mode must be freshly observed, not guessed.
- A recommendation from `core/reciprocal_handoff.py` is a proposal only. Resolve capability and current eligible route in the trusted coordinator, then reconcile lease, previous effects and debits before any actual admission. Custom provider labels in onboarding are previews. The reference provider registry accepts independently verified bindings for additional providers, but native identity mapping and live transport require separately implemented and tested adapters. See [Capability assessment](CAPABILITIES.md). Obtain any active `OwnerPreference` from the authenticated owner source, not board prose or model text. The local `core/owner_preferences.py` ledger requires independent owner and current checkpoint verification and an explicit clear or set record. Initialize the optional ledger before the first anchor and task enrollment; no automatic migration of older live authority. The optional `core/preference_route.py` broker binds a verified, measured recommendation to the exact registered route, grant, task, preference generation and digest inside the same admission transaction. Every dispatch boundary rechecks anchored state and independently verified current capability-ledger digest, critical-error state and quality evidence; a plan is not dispatch authority. Its anchor includes the immutable selection stamp. An active preference must have at least 60 seconds left at admission; stale pre-ticket evidence can be refreshed while preserving the claim, but a burned permit cannot be retried. Native host adapters and physical provider execution remain unverified.

## Test a fixture, then the native adapter
1. Start with the existing deterministic unit tests in `core/`.
2. On an isolated synthetic card, verify authority, native result, exact board and commander receipt; verify a repeated/ambiguous dispatch is rejected.
3. Verify STOP before egress; if execution may have started, preserve a Stuck result until independent evidence reconciles it.
4. Verify actual included allowance and correct refusal at unknown, exhausted or higher-consumption mode without owner permission.

The included Antigravity sorter receipt is a narrow fixture, not a general provider runner. Do not turn receipt verification flags into user-controlled input; only trusted adapters may supply them. No external provider command or endpoint is installed here.

See [Manual install](MANUAL-INSTALL.md), [Protocol](PROTOCOL.md), and [Warnings](WARNINGS.md).


### Antigravity allowance readback

`core/antigravity_usage.py` reads the structured output of the installed Antigravity CLI's `agy usage --json` command. The host separately authenticates the executable digest, signed-in account, configuration, fresh invocation and receipt, and reconciles the logical quota window before using its exact reset time. A changed reset timestamp is not proof of renewal. Model aliases sharing one native bucket map to one advisory pool. The observed remaining fraction is rounded down to basis points, never called a number of credits. The readback confirms neither an exact token allowance nor a hard included-only billing stop. It cannot issue a dispatch permit, even for an urgent assignment. Percentage-only automated execution would require separately verified provider-side hard-stop evidence and measured, bounded cost estimates; an owner assertion alone cannot prove the provider setting. Missing, stale, duplicate, malformed or unknown observations hold the route. No model request or billing change is required to read allowance.



### Trello receipt readback

`core/trello_readback.py` interprets the native Trello connector's card response and complete paginated comment response. It checks the exact card and workspace, duplicate or edited markers, actor, planned fields, the original action ID, newest-first ordering, and matching card and first-comment-page snapshots before and after pagination. Each authenticated request has bounded timing, and future or stale live observations are refused. This detects common changes, not an atomic Trello snapshot. Embedded card comments are not sufficient: they may be truncated and use another author field. The host independently verifies every request and response against its authenticated connector session. Archived receipts have a separate evidence class and cannot acknowledge live work. If a write response lost its action ID, retain the uncertain event for independent reconciliation instead of accepting any comment with the same marker. A readback is not owner authorization and does not mutate Trello, spend credits, or authorize another attempt.



Hermes remains optional. If its Hermes Local Jobs connector is already installed and owner-enabled, reuse the existing text queue through Hermes Harness rather than start a new worker. Only finite authorized ordinary jobs may use the connector's native retry behavior; a standing single-attempt grant needs the separate bound-permit transport. The coordinator retains the canonical card, exact scope, local request and native job IDs and verifies the output before the board is marked complete.



### Online Hermes integrations

A local inference engine need not be offline. A trusted adapter may use a separately authorized native integration for a specific online operation, including Google Calendar, Gmail, Monday.com or Trello. Distinguish actual headless script-only execution, local inference plus connector, and an included external model plus connector. Validate actual operation and item-level data scope (including metadata, attachments and transitive destinations), actual provider/tool cost, exact manifest/configuration, and independent native receipt. Confirm live authorization, revocation, deadline and billing boundaries before every action. A successful prior read or an optional advisor recommendation is not a grant; the broker still requires the exact owner envelope, registered route, capability, quota, STOP and single-writer gates. No live generic connector adapter is shipped here. Do not connect services or grant new access based on these instructions alone.

