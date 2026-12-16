# 3D3 • Conditional conversion analysis

From the evidence package run python -B replayd3/v3/note_lab.py $(cat argsD3).
This is a retrospective review. Input records include SEC receipt and
acceptance times. Only the NIVF contract adapter is validated on these texts.
New agreements require separately reviewed definitions.

The single-notice optional conversion model uses exact rational arithmetic
before display. Gross shares round up. The cash illustration assumes gross
delivery and an applicable floor condition, before any deferral or late fees.
Do not apply it to partial delivery, a tie, or default conversions. Recompute
for a smaller notice if an ownership limit binds. Do not treat a blocker as
a lifetime issuance cap. The leak-out agreement governs sales separately.

The calendar is supplied by the caller. For dated inputs call prior_vwaps
with complete, contract-qualified session closes and a single adjusted basis.
This rejects missing observations and excludes later evidence. No live
contract VWAPs were supplied. Never substitute daily closing prices.
The six-month and split resets are different functions with different inputs.
Review the two issuance dates, all prior adjustments, multiple overlapping
split windows, applicable waivers and trading suspensions before using either.

The scenario is synthetic. Live conversion, remaining balance, deliverability,
cash settlement and attribution to the observed share-count gap remain open.
