# Phase 3D11 · Offline correction journal

Run from the verification bundle in Python 3.11+.

    python -B replayd11/v3/journal.py sample.db 2026-12-14T23:59:59Z
    python -B replayd11/v3/revision_ui.py sample.db > review.html
    python -B verifyD11.py

Use a fresh SQLite path for each independent historical run. For incremental runs keep the same database and advance the cutoff or repeat it. The second command also syncs that database. Candidates represent the newest observations first committed in this run. They are not a delivery queue. The append-only history and run results are retained even when candidates are empty. No network or notifications.

The two pinned manifests define 21 expected primary filings through the sample cutoff. Each run reconciles all expected accessions and validates cached bodies by hash. On a missing or corrupt source, verified captures remain staged, the run returns incomplete (exit 2) and no projection is published. Restore the verified input before retrying. A broken database, invalid manifest or ambiguous mapping requires intervention. This design cannot detect a filing absent from both manifests. Cache persistence requires the SQLite file to survive the host. No cross-runner storage is configured.

The D10 engine runs unchanged against the stored evidence in a temporary directory. Two curated DKI 6-K/A pairs check accession, issuer, date, scope, old amount and later acceptance. Other amendments need additional rules. Rebuild only reviewed fields. No inference of additional issuance or cash. Cancellation remains a last observation, not deletion. Form acceptance controls the retrospective information cutoff. This is not a record of real-time capture.

The 24-card UI keeps 22 D10 historical cases (including holds and superseded observations) and shows two reviewed corrections with links to their originals. The 16-entry latest-state projection has a different purpose. The static verification script checkD11.py needs lxml.
