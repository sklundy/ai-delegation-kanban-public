# Assessing provider capabilities

The [dated model hierarchy](MODEL-RANKINGS.md) is a starting reference, not a runtime ranking or a restriction on the owner's choice. Owners can choose their coordinator and reorder preferred workers by task. The coordinator may depart from advisory rankings based on exact task evidence, time, availability and quota pacing. Explicit owner choices govern eligible routes; neither the owner preference nor the automated decision can waive evidence, permissions, verified quota or spending controls. An inferior worker that cannot meet the required quality must not receive the assignment. Tasks requiring excellence set `require_excellent` and a measurable task-specific excellent threshold in the owner-approved policy. Only fresh paired held-out cases scored against the pinned evaluator, suite and rubric can satisfy that threshold, with no unresolved critical error. A preference never lowers that requirement. If no qualifying route remains, hold or escalate rather than silently downgrade. The offline preview does not install a live preference editor or dispatch a task. 

The reference planner supports an independently authenticated, finite `OwnerPreference` for the exact task revision, scope, capability policy and provider registry. An ordered list selects the first route that passes every existing gate. A single-route list with alternatives disabled is a pin; alternatives are permitted only when the owner explicitly allows them. A paced-out preferred route waits unless the owner also allows pacing fallback. A stale, changed or unauthenticated preference is refused, not silently ignored. Without an override, routing remains adaptive. 

The planner requires a fresh, independently authenticated `PreferenceState` from the host’s anchored task ledger, including explicit confirmation that no preference is active when applicable. Omission, revocation drift and active or unreconciled claims hold routing. The optional preference-aware route broker stamps the selected route in its atomic admission and rechecks the exact state and independent quality evidence before egress. The host must supply authenticated native evidence; the reference includes a local anchored preference-state ledger (`core/owner_preferences.py`), not a live owner-authentication or provider transport. It requires an explicitly authenticated clear or set record for each exact task revision, includes preference history in the independent checkpoint, and refuses changes while an existing target claim or writeback is unreconciled. Existing older ledgers require a separately verified new generation. The registered reference permits changes only on a fresh waiting revision. A linked retry must use an independently reconciled, authorized retry transition; do not invent a revision merely to reset a counter.

## Compare like with like

Use paired, representative, independently evaluated cases. Pin the task type, model and mode, harness and tools, benchmark suite, rubric, evaluator, acceptance threshold and evidence expiry. Measure first-pass success, verified final quality, end-to-end elapsed time including review and retries, and actual usage in its native unit. Compare only matching benchmark suites; report production-job outcomes separately because task mixes differ.

Examples of useful tests:

- Extraction and classification: exact answers, schema validity and error rates.
- Engineering: passing repository tests, regression coverage and independently verified defects.
- Research: source existence, claim support and citation accuracy.
- Translation: bilingual fidelity, terminology, numeric and formatting preservation.
- Document and visual analysis: reference-page extraction and objective annotations.
- Writing: blind, independently scored task-specific rubrics.
- Red-team review: seeded defects found, missed, and false positives; critical failures prevent qualification.

## Refresh evidence without wasting allowance

`core/capability_evidence.py` accepts independently verified benchmark and job receipts for an exact registered configuration. It rejects self-grading and unmatched suites. Stale evidence is advisory only. Unknown configurations start as eligible for an explicitly authorized bounded pilot, not automatically approved for production. Independently verified critical failures remain a hold; production regressions are not concealed by a strong benchmark score.

Reassess after a model, harness, mode, evaluator, suite or rubric changes, or when actual work materially regresses. The refresh planner proposes requalification; it does not call an AI or spend credits. Do not rerun successful cases without a reason. Record end-to-end time and review burden, then prefer deterministic or qualified free workers before included capacity while respecting the [quota policy](QUOTA-PACING.md).

## Add a provider

The reference registry in `core/provider_registry.py` supports verified custom provider identifiers, including Claude, Grok and others. An adapter must establish its exact native identity, configuration, capabilities and billing mode. A new registry generation requires reconciliation and verified authority, rather than silently granting a model access. A configured name is not a working adapter. The configured finite Hermes route has been verified live; other native connections and unattended authority must be verified separately.
