---
name: ai-delegation-kanban
description: Coordinate bounded AI task handoffs using a verified task-board broker.
---

# Protocol

1. Owner authorizes exact scope, permission, data and billing route. Single-model use is supported by the same protocol; additional adapters optional.
2. Dispatch only through verified coordinator, exclusive expiring target writer and durable atomic grant/claim/intent/outbox. A worker cannot authorize itself.
3. Bind card, revision, scope, native conversation/dispatch and checkpoint; update board and commander with progress or Stuck cause. Do not clobber uncertain human edits.
4. Independent work can run concurrently in isolated workspaces; one writer/merge for a shared target.
5. Retry only after verified settlement, changed conditions and bounded backoff. Reconcile previous debits and outcomes before reassigning.
6. Any capable provider may propose a typed handoff. Use the same card and verified checkpoint; no raw target endpoint or inherited mode flag. No same-stage loop; revision-wide hop cap. The reference includes policy planning, not live cross-provider adapter dispatch.
7. Prefer qualifying determinism/local/no-cost work, then verified included quota with impending reset, then normalized strain. No fixed reserve, no implicit refill; real pending debit and uncertainty only. Higher mode requires exact owner approval.
8. Do not declare Done until objective acceptance, privacy, accessibility, responsive and release checks actually pass.






9. When available, use the independently installed [Hermes Delegation Advisor](https://github.com/sklundy/hermes-delegation-advisor-public/tree/4d8188eb8f59f0ad63304b011ab2eb1c9f26cba6) for a bounded recurring-work inventory and integration recommendations. It is optional: this protocol and single-provider board operation do not require it or download anything. Treat its recommendations as proposals; preserve the existing card ID, revision, consent, single-writer lease and verified migration requirements. Without the companion, retain deterministic-first routing and verify exact authority before changing any schedule. Consider offline and online Hermes routes, only if independently verified for actual headless access, data scope, tool/model cost and exact authorization; no account expansion or paid fallback. Require separate actual connector tariff, shared usage and request limits, including page/retry cost; no missing snapshot item is a verified cancellation. Recheck every action and egress.






Read MANUAL-INSTALL.md, WARNINGS.md and RELEASE-CHECKLIST.md before enabling any runtime. Keep native dispatch disabled until the required checks pass.
