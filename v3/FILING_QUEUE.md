# Phase 3D13 · reviewed filing queue

Use a new local SQLite database with Python 3.11+ from the verification bundle.

    python -B replayd13/v3/reconcile.py local.db probe12 2026-12-14 2026-12-15 > inventory.json
    python -B replayd13/v3/filing_queue.py local.db 2026-12-14 2026-12-15 > batch.json
    python -B replayd13/v3/queue_ui.py batch.json > feed.html
    python -B verifyD13.py

The integration check uses lxml. Serialize inventory and analysis jobs. Each D12 scope requires all seed identities. A newer incomplete issuer check blocks its older results. Incomplete batches return exit status 2 and cannot be rendered. Processing writes a versioned queue entry per CIK, accession, digest, form and primary name. Retry one time per invocation up to three attempts. After that, investigate the stored error and release a corrected engine version. Each successful result and candidate is committed together. Candidate IDs ignore engine-only updates and are local review records. Nothing is sent externally. No scheduler or public deployment.

The timeline groups all reports per issuer and type, including simultaneous filings. /A filings are reanalyzed on their own merits. There is no automatic replacement of original amounts or general parent matching. The prior D11 journal is unchanged. Evidence spans count Python characters in normalized primary text, or decoded XML for XML forms. Document digests and normalized text digests are separate. Rules and Korean interpretations target the reviewed forms. Similar language in unrelated filings may be misleading. Do not infer event absence from unmatched text. Exhibits, beneficial ownership aggregation, final tradeability, real float, financial statement ingestion, broader amendment linkage and live delivery remain outside this replay.
