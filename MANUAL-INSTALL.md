# Install and verify AI Delegation Kanban

This package provides a tested deterministic broker and host-integrated workflow. Each assistant must connect its own authenticated provider and board adapters; installation alone does not enable unattended dispatch. Keep the checkout separate from any active task board.

## 1. Check the source package
Open a terminal in the extracted repository root (the folder containing `plugin.json`). Use Python 3.11 or newer. Run one line at a time and stop at the first nonzero exit. No AI subscription or network access is needed for these checks.

macOS or Linux:
```sh
python3 -B verify_package.py
cd core
python3 -B doctor.py
python3 -B -m unittest discover -q
```

Windows PowerShell:
```powershell
py -3 -B verify_package.py
Set-Location core
py -3 -B doctor.py
py -3 -B -m unittest discover -q
```

Expected: the layout checker reports verified documentation links, the doctor reports `native_dispatch_enabled: false`, and all supported tests pass. This does not activate any worker. Stop if a check fails. Native software tests passed on Windows and Linux, as well as macOS. Skipped cases are not a pass; a successful suite does not prove every physical host or provider. A failed or interrupted test does not authorize a model retry.

### If a check fails
- A syntax or missing-module error: check `python3 --version` or `py -3 --version`; use Python 3.11 or newer.
- Missing `plugin.json` or `core/`: return to the extracted repository root and verify the complete package.
- Failing tests or any enabled dispatch report: stop. Do not bypass checks or connect a live provider. Preserve a sanitized error message for diagnosis.

After working inside `core/`, use `cd ..` (or `Set-Location ..`) before running root-level commands.

## 2. Choose your worker setup
From `core/`, choose one provider or several, and identify the model you prefer to manage work. Repeat `--provider` as needed. The optional `--hermes` adds a local worker without installing or starting it.

```sh
python3 -B onboarding.py --provider ChatGPT --provider Gemini --coordinator ChatGPT --hermes
```

On Windows use `py -3` instead of `python3`. For a single model, supply one provider and use it as the coordinator. Custom provider labels are supported in the setup planner. A real provider needs a verified registry binding and separately tested native adapter. Use the [dated hierarchy](MODEL-RANKINGS.md) as an optional starting shortlist; choose or reorder your own preferences. The JSON output is only a proposed setup: it contains no credentials, confirmed allowance, or dispatch authority. The provider names here are planning labels, not a list of installed or verified general execution transports.

## 3. Connect verified adapters
Use your chosen host's local plugin installation flow with the verified repository, keeping `plugin.json` at the root and the skill under `skills/`. Portable hosts discover the skill there. This package does not provide a preconfigured remote MCP endpoint.

A board connector is optional for the offline core. Before connecting a real board, identify its private workspace, verify owner permissions, test an isolated card and read back card and commander updates. Each provider requires a separately authorized native adapter that proves actual quota, exact task scope, identity, and cancellation. The configured Hermes route has completed a real local-model job with board and coordinator receipts. Other providers require their own qualified transport and scope verification. Do not treat a successful setup plan as live unattended dispatch. Use the concrete [board and worker setup guide](CONNECTOR-SETUP.md), then the [adapter contract](ADAPTER-CONTRACT.md) when implementing a host-specific transport.

## 4. Keep dispatch disabled until verified
Verify the [protocol](PROTOCOL.md), [quota policy](QUOTA-PACING.md), [warnings](WARNINGS.md), and [release checklist](RELEASE-CHECKLIST.md). Never paste credentials into board text, start a paid fallback, or reconcile ambiguous work by launching a duplicate.
