# Phase 3C4 · offline follow-up review

From the evidence archive root, verify SHA256SUMS before use. With this revision
checked out at REPO, use Python 3.12 and the recorded arguments.

    python -B REPO/v3/backfill.py $(cat args4) > replay.json
    cmp replay.json result4.json
    python -B REPO/v3/statement_review.py replay.json layouts4.json extraC4 > tables.json
    cmp tables.json statements4.json
    python -B -m unittest discover -s REPO/v3

The pin covers ordered input bytes (review, base, index). The archive manifest
also covers capture metadata, layouts and results. Verify against a trusted copy.
The filing-date scope is separate from the later capture cutoff. This is
retrospective review only. Keep it out of predictions, production and ranking.

Absent records remain missing. A corrupted stored response aborts replay.
A mismatched primary or incomplete submission is quarantined in full.
Comparing a separately fetched primary does not release a quarantined filing.
Offsets are half-open Unicode spans in filing_text.visible output. Mentions
include historical, conditional and negated wording and can miss other terms.
Neither a hit nor its absence establishes supply or cash received.

Each statement requires independent review of issuer, dates, denomination,
scale, balance sheet, operating cash flow and column order. Freeze these choices
in layouts4.json with the exact normalized exhibit hash. Use a common zero-based
numeric column for all rows, explicit unique labels, integer values and an
optional unique stop delimiter. Reconcile opening balance plus reported
change and any separately reported FX to ending balance, then reconcile
reported cash plus any included restricted amount to the same ending balance.
Reject incompatible layouts. Historical cash-only estimates omit securities,
subsequent financing, debt maturities and changes in operations.
