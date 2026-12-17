# Phase 3D18 · SEC cash feed

Use Python 3.12 and the probe12 directory from Radar-Cash-Evidence.zip.

    python v3/cash_feed.py probe12 Radar-Cash.html --rebuild local.db 2026-12-14 2026-12-15 > result.json
    python -m unittest discover -s v3

The same run with --feed batch13.json instead of --rebuild and its three
arguments reads an existing D13 batch. Rebuilding reconciles all 37 issuers
and reuses the D13 queue. No alerts, scheduler or production deployment.
--fetch-missing permits SEC requests with SEC_USER_AGENT. A populated store
reuses its previous responses. Use a fresh capture directory for fresh data.
Cache time and filing date are different. Never use this retrospective view
for walk-forward predictions.

The cash panel covers only issuers in the feed. It uses the newest supported
periodic filing by acceptance in the 360-day window and refuses foreign annual
reports and amendments. Match US GAAP USD cash and operating flow by accession
and period to the issuer's SEC Companyfacts and verify amounts against the
primary tables. Negative operating flows and a recognized purchase line are
required. Ambiguous or >120-day-old results stay held. No restricted cash
is added. A missing restricted tag does not imply a zero balance.

Monthly burn uses inclusive days and 30.4375 days per month. The six-month gap
uses only operating burn. The second case also includes equipment and identified
capitalized software. Neither is a complete cash forecast. The selected 8-K,
S-1 and 424B5 primary texts and 10-Q notes supply narrow, phrase-specific
review flags. Missing documents are recorded. Gross proceeds, capacity, debt,
repayments and later operating cash flows do not adjust these historical
figures. Read the source filings before interpreting funding needs.
