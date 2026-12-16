# Phase 3D2 • Historical offering reconciliation

From the checks package run python -B replayd2/v3/supply_bridge.py $(cat argsD2).
The manifest pins the prior audit, four additional SEC filings and three
manually transcribed Nasdaq notices. Match by issuer, ticker, day and ratio.
Notice dates are announcement dates. No live Nasdaq fetch or trading signal.

The general ledger checks that early exercises appear once. The reviewed
NIVF adapter uses the November 19 opening count, November 20 close, split
estimate and December 3 ownership denominator. The difference is a comparison
of snapshots with different dates. The full scenario assumes no other activity
and ignores participant rounding. Fractional equivalents are analytical only.
The November 27 Schedule 13G reuses the prospectus basis. Its excluded warrants
are not additive. The conditional note term is one pricing component.
No actual note conversion or exemption activation is inferred.
