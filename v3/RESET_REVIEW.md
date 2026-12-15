# Phase 3B9 · review of price adjustments
Offline Python 3.12. Use the pinned capital and split_scan files. PIN is SHA-256 of transport.encode of their ordered SHA-256 hex digests.

```sh
python -B v3/reset_review.py before.json post8.json "$PIN" new.json captures/dec14 extra3 extrab
python -B -m unittest discover -s v3 -v
```

Scope is every nonquarantined sampled filing of issuers with a previous issuance_reset hit. Seed offsets and normalized hashes must match. Context windows and rule names are review aids. Repetitions, exhibits, exceptions, examples and historical references require adjudication. Never propagate terms between security series or adjustment triggers. A floor reference can apply to a different adjustment. Deduplicate using the contract, event and split basis before calculating.

linked_review pairs a narrow ordinary warrant pattern in two primary filings by issuer and issue date. Verify series, amendments, dates and overlapping instruments manually. The scenario treats all cash exercises as if made at the final reset price, ignores fractional rounding and assumes unchanged aggregate strike consideration before exercises. Keep the reported approximate figure separate. No reconstruction of actual VWAP or daily deliveries. No current ranking, automatic balance changes or backtest.
