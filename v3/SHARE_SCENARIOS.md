# Phase 3D16 · additional issuance scenarios

Use the verified D15 offline cache described in NOTE_HISTORY.md and D13 batch.

    python REPO/v3/share_scenarios.py batch13.json probe12 Radar-Supply.html > supply16.json
    python -m unittest discover -s REPO/v3

The page is retrospective and has no network dependency for calculation.
SEC evidence links open externally. Use a browser supporting CSS :has for
interactive controls. A static fallback shows the initial cash case with
remaining pre-funded warrants exercised.

D14 reconciles the closing and prospectus. Common warrants are exercised
in full under one selected path. Pre-funded rights remaining at close are
either all exercised or omitted. Already issued shares (including early
exercise) are excluded from additional issuance. Floor prices and alternative
exercise are conditional. No outstanding balance, registration capacity,
tradeability, net float, or live dilution percentage follows from these cases.

D15 verifies the history of the original note. The example uses a hypothetical
USD 100000 conversion amount for a single conversion rounded up under the
verified exhibit. It does not use original principal as current principal.
It excludes holder limits, cash true-up and actual payment history.

Coverage counts only D13 accessions. An older original may be in sources.
The D13 replay yields two transactions from three filings, 22 outside scope.
NIVF additional cases including remaining pre-funded rights in display order
are 12539472, 16486840, 99381568 and 146749984. ZBAO example results are
114943 and 1000000, with actual shares unknown. Do not sum scenarios.
