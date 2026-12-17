# V3 issuer audit (dry run)

Run from v3 with the original UNIVERSE.md inputs and a directory of SEC Atom
responses named by offset, e.g. 0, 100, 200. The rolling source is
https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&start=0&count=100&output=atom
Use an identified SEC client. Save the raw bytes. Include prior-day records and
overlap windows. An Atom update timestamp need not equal the official filing date.

    python -m unittest test_universe test_role_audit
    python role_audit.py sec world idx pages > audit.json

This supersedes the single-page resolve function for staging. Check counts and
unresolved before use. Missing pages cannot prove daily completeness. Compare
the official index accession, CIK, form, filed date and exact document link.
Only supported target roles qualify. Reporting and Filed by are not target
evidence. Contradictions are quarantined. pending(audit, seen_accessions)
returns a review queue and does not persist delivery receipts or send messages.

US filing day 2026-12-16, 51 archived pages. 589 distinct candidate accessions
across 326 CIKs. All 427 ownership/multi-link checks (including 20 previously
matched) and the remaining 162 passed. 11 target entries had prior-day Atom
updates. Supplying the initial queue keys on replay returned zero new entries.
The companion JSON fingerprints the audit. The source is rolling, so later
downloads will differ. Role validation does not verify market cap or stock
type. Existing 37-symbol production refresh remains unchanged.
