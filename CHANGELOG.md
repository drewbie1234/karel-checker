# Changelog

## 0.1.1, 2026-12-05

- README rewritten for GitHub, with terminal and screen-fit screenshots.

## 0.1.0, 2026-12-05

First public-ready version, cleaned and generalised from a site-specific test harness.

- KAREL subset interpreter with uninitialised-variable, STRING-length and array-bound checks.
- TP subset interpreter (no motion), simulated controller, web handler and page (Node) bridge.
- Static checks: strict, semantic, TP, shared constants, text, ES3 lint.
- Screen-fit check in headless Chrome over the DevTools protocol.
- Planted-fault runner.
- Demo against ipendant-karel-panel 0.1.0: example tests, 24 fit cases, 23 planted faults.
