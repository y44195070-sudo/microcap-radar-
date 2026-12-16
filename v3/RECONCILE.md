# Phase 3D12 · SEC submission reconciliation

Use Python 3.11+ with the US/Eastern zoneinfo database. Offline replay from the verification bundle uses separate names for a fresh database and capture directory.

    python -B replayd12/v3/reconcile.py local.db probe12 2026-12-14 2026-12-15
    python -B verifyD12.py

For a manual online run set SEC_USER_AGENT with real project contact information, choose completed US filing dates and use a new capture directory every time. Reuse the dedicated local SQLite database.

    python -B v3/reconcile.py local.db new_capture START_DATE END_DATE --live

The existing Store spaces requests and retries temporary HTTP and transport failures up to three attempts. New live runs refuse existing capture paths. For each seed check the SEC recent submission list by CIK, symbol and venue. Only closed Eastern filing dates are eligible. Refuse overlapping historical pages and stale or regressed successful windows. An empty window is a successful list check if the identity, coverage and metadata checks pass. Index lag and omissions from SEC itself remain possible.

Verify document identity, header, acceptance, form, section count and primary file. When the list names an exhibit, require independent detail-row matches for both the main and exhibit names, types and sequences. Preserve the discrepancy and evidence. A bad body can be restored only if the replacement matches the stored digest. The database keeps successful captures on a partial failure. A request error withholds only the affected issuer's new success mark and returns process status 2. Last success is the latest required evidence receipt, scoped by CIK and requested dates. It is not a trading status or website freshness indicator.

No edits to the prior journal, prior raw snapshots or production. This is a separate inventory for downstream ingestion. No scheduler, delivery or automatic publication. Amendment categories use form labels for the reviewed cases. They do not identify the original amended instrument. Content changes at a previously validated accession are not polled if the saved body remains intact.
