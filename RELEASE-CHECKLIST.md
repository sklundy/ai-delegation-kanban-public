# Release verification checklist

- [x] Verify the source software tests on macOS, Windows and Linux. Final exact clean history and public package are checked separately.
- [ ] Verify every advertised provider adapter, quota telemetry, receipts, and board/commander delivery end to end.
- [x] Verify deterministic crash, cancellation, replay and outbox recovery; confirm the configured Hermes route completed real end-to-end receipt recovery without duplicate inference.
- [ ] Gemini red-team the code and final README, manual installation, warnings and capability claims.
- [ ] Run pinned Unslop on the actual rendered public-facing documentation and any public user interface; verify navigation, readable instructions, links, contrast, keyboard, responsive layout and truthful states. Python backend and CLI receive functional/security testing instead. Do not report an empty scanner result as 24/24.
- [ ] Scan the exact clean release for credentials, private identifiers, machine paths and commit metadata. MIT license is included.
- [ ] Obtain review of material changes, publish only verified scope, and independently verify the exact public release.
