# V3 Phase 3D14 · 계약 대조

Run the D13 replay in FILING_QUEUE.md, keeping its JSON output as batch13.json.
From the replay bundle root run

    python replayd13/v3/deal_links.py batch13.json probe12/raw Radar-Deals.html > book.json

Use v3/ instead of replayd13/v3/ in a repository checkout. Inputs are trusted local
D13 artifacts. This is an end-of-window summary. Never join its values to earlier
cards for a point-in-time study. Source links in book.json refer to accession IDs
in the input. Exhibit hashes cover the SEC TEXT body. No alert state is changed.

Only ceiling + closed and note filings are eligible. The first rule requires
issuer, unique registration, agreement day, units, price, one ordered pair,
two warrant forms and the purchase agreement. The second cross-checks the
original amount, holder, issuance date, amendment date and floor in a single
submission. It does not retrieve a prior accession or update outstanding debt.
Unrecognized eligible cases remain pending. Other forms stay outside_scope.
Neither case computes live float, current outstanding shares or actual exercise.
