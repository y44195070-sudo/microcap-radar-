# Phase 3B · ownership review

Python 3.12, stdlib. Use an existing Phase 2 Store containing a ticker directory. Set SEC_USER_AGENT to the project's contact before live collection. Symbols are resolved by the selected directory. Use fresh stores for a new observation. Existing cached records are immutable.

```sh
python -B -m unittest discover -s v3 -v
python -B v3/holder_review.py --symbols "$SYMBOLS" --directory "$DIR" --store "$STORE" --start "$START" --end "$END" --collect --out manifest.json
python -B v3/holder_review.py --symbols "$SYMBOLS" --directory "$DIR" --store "$STORE" --start "$START" --end "$END" --pin "$DIGEST" --cutoff "$UTC" --out reviewed.json
```

Collect prints the descriptor hash and latest capture time. Pin these independently. Replay checks every source. The end date filters filing dates. It cannot backdate the knowledge cutoff. Keep raw archives and outputs private.

Sampling uses the most recent accepted accession per family in submissions.recent, amendments included. Legacy SC forms and older submission pages are outside scope. No fallback when the newest filing has a different issuer. Check coverage before use. Distinguish the reporting entity from the issuer. Reporting names and equal counts do not establish lot identity. Shared voting or disposition power and joint or indirect reports generate review flags. The rights text scan marks candidate clauses only. Never add sequential balances or treat a right to acquire shares as issued inventory.

bounds requires independently reviewed nonoverlapping lots on a common issuer, security, date and split basis. Repeated identical lot IDs count once. Restricted and verified tradable lots bound supply. Unassigned amounts are unknown. This is not a regulatory float computation. No disclosure automatically removes shares from float. No trading eligibility, scoring or deployment.
