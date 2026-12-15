# Phase 3C · cash runway and funding pressure
Python 3.12, offline. PIN is SHA-256 of transport.encode of the four ordered SHA-256 hex digests. Pass the original capture first.

```sh
python -B v3/liquidity_scan.py r3post/financial.json r3post/index.json r3post/sources.json before.json "$PIN" new.json captures/dec14 extra3 extrab
python -B -m unittest discover -s v3 -v
```

Replay the Phase 3A selection from the pinned SEC Companyfacts responses. Use reported cash and equivalents as a proxy. Never add restricted cash or automatically liquidate securities. Total and restricted tags are cross-checks, not additional assets. Missing details stay incomplete. Debt tags overlap and may reflect carrying values. Do not add them to current liabilities. Review exact principal, borrower, amendments, covenants and payment dates separately. Narrative offsets and snippets are review candidates. A loan can be an asset.

Estimate cash-only runway using negative operating cash flow, inclusive days and 30.4375 days per month. Bands are below 6, 6 to below 12, and 12 or more. Flag age over 120 days as an internal review threshold. The estimated zero-cash day is the balance date plus whole days funded under unchanged burn, omitted beyond ten years. It is neither an observed date nor a current prediction. No runway for positive or zero flows. Quarterly sensitivity uses direct 80–100 day data or differences between fiscal YTD observations with the same start, currency and taxonomy. Verify restatements.

bridge uses manually reconciled net flows after the balance date and separate remaining principal due within a calendar horizon. Use unique economic IDs and one unit, after fees. Include only remaining principal after reviewed payments. No hypothetical financing, double-counted operating expenses or total liabilities. This is a horizon total, not an intra-period cash schedule. Ignore conditional warrant proceeds outside warrant_case, which assumes exercise for cash and books nothing. Assess future access, restrictions, capex, going concern, post-period financing and missing evidence before any current analysis. No ranking or historical backtest.
