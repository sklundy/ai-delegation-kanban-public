# AI Delegation Kanban


Coordinate tasks across one or several AI systems without letting any model grant itself authority. Choose the model you want to manage the work, and optionally add Hermes as a qualified worker for offline work or authorized online integrations. Local inference and online access are distinct.


**Verification:** The broker and setup logic passed native software tests on macOS, Windows and Linux. A configured coordinator completed a real managed Hermes task, including Trello and coordinator acknowledgments, STOP before inference and interrupted delivery recovery. The package is a host-integrated coordination framework: provider transports and standing permissions must be configured and verified on each installation.

## Check the installation and choose workers
Use Python 3.11 or newer. From the repository root, run one line at a time and stop at the first failed command:

```sh
python3 -B verify_package.py
cd core
python3 -B onboarding.py --provider ChatGPT --provider Gemini --coordinator ChatGPT --hermes
python3 -B -m unittest discover -q
```

On Windows use `py -3` instead of `python3`. Return to the repository root with `cd ..` when finished. These checks and worker-selection commands do not install a service, use credits, ask for credentials or send tasks. ChatGPT and Gemini are illustrative setup labels, not a claim that their generic direct execution transports are installed. Hermes is optional; a single-provider setup works with the same protocol.

## Workflow
Waiting → Started / Working → Review → Done. Paused and Stuck record a reason and notify the task's commander. Each assignment carries its board card ID, exact revision and scope, native provider job ID, checkpoint and acceptance criteria. Completion requires independent verification.

The included broker implements durable leases, authenticated envelopes, side-effect reconciliation, board and commander delivery contracts, quota pacing and reciprocal handoff recommendations. It does not install Trello credentials or enable a live provider connection.

## Judicious credit use
Deterministic tools first, then capable free local workers, then eligible included specialists. Pace against verified reset windows with no fixed quota reserve. Prefer suitable included routes nearing reset. Owner-authenticated Urgent bypasses pacing only, never verified provider limits, data, consent or quality gates. The broker does not itself provide a provider-side billing stop; unknown or unverified billing capacity holds execution. It applies to one, several or all current tasks, not future tasks. Fast, Ultra and combinations require a separate bounded warning and confirmation. Providers may propose handoffs in either direction; a verified coordinator resolves capability, reconciles prior effects and alone admits a new worker.

## Recurring-work discovery






The separate [Hermes Delegation Advisor](https://github.com/sklundy/hermes-delegation-advisor-public/tree/4d8188eb8f59f0ad63304b011ab2eb1c9f26cba6) is an optional companion for finding recurring monitors, script-only work, offline and online-worker opportunities and suitable integrations. It is not required to use this board, and the board never downloads or installs it automatically. Select the exact reviewed companion release or commit when configuring an installation; do not fetch an unreviewed moving branch automatically. The companion now distinguishes provider request charges from model credits and bounded calendar snapshots from a change feed. Any migration still requires authorized scope, shadow parity, verified rollback and a single writer.






## Choosing your workers
The [dated model hierarchy](MODEL-RANKINGS.md) gives advisory starting preferences by task. You can choose your own coordinator and preferred alternatives. Rankings are maintained as documentation independently of software releases; actual task-specific evidence determines eligibility. See [Capability assessment](CAPABILITIES.md).

## Documentation
- [Manual installation and verification](MANUAL-INSTALL.md)
- [Connect a board and configure workers](CONNECTOR-SETUP.md)
- [Delegation protocol](PROTOCOL.md)
- [Quota pacing and higher-cost modes](QUOTA-PACING.md)
- [Warnings and limits](WARNINGS.md)
- [Adapter contract](ADAPTER-CONTRACT.md)
- [Security and reporting](SECURITY.md)
- [Release checklist](RELEASE-CHECKLIST.md)
