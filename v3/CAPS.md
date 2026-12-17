# Phase 5.3 · cross-source cap screening, offline only

Run in v3 with the inputs described in UNIVERSE.md and ROLES.md.

    python -m unittest test_universe test_role_audit test_cap_audit
    python cap_audit.py sec world idx pages stocks archive > expanded.json

Use Stock Analysis https://stockanalysis.com/stocks/ and ?page=N&count=500 saved
as stocks/1 through stocks/12 for this run. Parse the embedded stock list as
JSON only. Reject duplicate tickers, mismatched totals and missing pages. Archive
is optional. Store SEC draft index HTML as archive/ACCESSION-index.htm.

Universe is a provisional USD 2B inclusive screen, not a historical backtest.
Both source price timestamps are unknown. The second listing supplements a
unique SEC symbol and normalized name match. Different class estimates use
a range and must agree on tier. Never add them together. If sources disagree
on tier, hold the company. Prior single-source classifications may still have
name collisions. Unmatched entries can include funds, preferred securities and
non-stock issuers. No claim of complete coverage of common stocks.

2026-12-16 SEC index rerun using a list retrieved Dec 17 KST. Of 1,839
unclassified issuers, 1,233 entered the candidate set and 60 exceeded the
cutoff. 546 remain unresolved and 13 previously classified issuers were held.
3,544 candidates, 1,927 above and 559 held. 158 added accessions and one
removed due to an ANDG threshold conflict. 745 Atom role matches plus one
archived DRS. 739 filed on Dec 16, six Dec 15 and one Dec 4. A filing date
is not a first-seen timestamp. Never send this backfill as live alerts.
See caps-20261216.json for counts and source checksums. No production changes.
