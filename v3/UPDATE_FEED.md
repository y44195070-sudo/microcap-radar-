# Phase 4-2 · verified filing analysis

Use Python 3.11+ and the capture archive. From its root run

    python REPO/v3/update_feed.py batch13.json result41b/inventory.json probe42 replay
    cmp replay/feed.json final42/feed.json
    cmp replay/Radar-Update.html final42/Radar-Update.html
    python -m unittest discover -s REPO/v3

For the next cycle run sec_refresh.py with final42/inventory.json and a new
live capture. Pass final42/feed.json, final42/inventory.json, the new capture
and a fresh output directory to update_feed.py. Keep the previous feed until
success. The command revalidates the capture offline and writes feed.json last.
Use trusted baselines. Changes of issuer universe or D13 engine require review.

The history key is CIK plus accession. Rows in the overlap are reanalyzed.
Only previously absent entries appear in added and new_candidates. At first
migration the SEC baseline is newer than the analysis feed. The six additions
are relative to the feed. The SEC baseline itself has no new documents in
this capture. Dates in the open window remain provisional.

The update includes the filing cards and issuer timelines. D14-D18 retrospective
finance and float panels remain separate. The five new patterns are narrowly
scoped to reviewed texts. Additional source files are cross-checked for the F-3
and tender amendment. A parent POS AM must match the issuer, filing number,
accession and chronology. Unmapped filings stay in review. No order, delivery,
live trading status, scheduler, financial refresh, or website publication.
