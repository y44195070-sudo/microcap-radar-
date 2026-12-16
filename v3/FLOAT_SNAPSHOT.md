# Phase 3D17 · historical share-class bounds

Use the verified offline cache and inputs from SHARE_SCENARIOS.md.

    python REPO/v3/float_snapshot.py batch13.json probe12 Radar-Float.html > float17.json
    python -m unittest discover -s REPO/v3

The report is retrospective. It relies on D13 input integrity and D15's
supplemental original. Never backdate results to the share-count date.
Known is the relevant SEC publication time, not the local capture time.
Keep these snapshots out of live rankings and walk-forward features.

A class total bounds shares potentially available. Only identified issued
lots subject to explicit restrictions enter the deduction. Multiple claims
against one verified lot use the same lot ID. Distinct lots require independent
proof of disjointness. Beneficial reports, options and other share classes
do not reduce the class total. Zero as a lower bound means no proved minimum.
Only upper <= 10 million or lower > 10 million resolves a historical screen.
A modeled snapshot always remains conditional. No point estimates in this run.

NIVF uses the 11 December Class A count plus actual closing issuance assuming
no other changes. The 30-day lock-up has no verified quantity. The higher
pro forma count includes exercise of all pre-funded rights. Ratios use
incremental issuance over the modeled upper bound before each scenario.
These are not ownership dilution percentages. ISPC uses the December 9
common count and a separate resale scenario. SAIQ applies the disclosed
additional-share restriction once on December 11, not any later release.
CYAB separates the Alpha filing components. GPUS uses the record date only.

Replay expects 6 of 25 filings, 5 issuers, 6 snapshots and 19 outside scope.
Each rule is deliberately narrow. Missing or contradictory evidence must
not turn into a positive live screen.
