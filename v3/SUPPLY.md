# Phase 3B · supply checks

Run offline with Python 3.12 and the pinned first capital_review result.

```sh
python -B -m unittest discover -s v3 -v
python -B v3/supply_scan.py before.json "$PIN" new.json captures/dec14 extra3 extrab
```

Each issuer retains accession, URL, retrieval time and SHA-256. Hit locations are character offsets in normalized part text. The result is private. First matches are review candidates and may refer to prior or conditional transactions. Missing hits are unknown. No current ranking.

- balances.observe extracts narrow dated patterns. Review class, contract amendments, units and later filings independently. Reported gross proceeds differ from cash net of fees. A stated balance takes priority over rounded arithmetic. Never sum cumulative disclosures.
- A suspended facility can have a nominal balance. An exhausted or terminated contract says nothing about a replacement. No current availability is inferred.
- closing counts pre-closing exercises once. A restriction checkpoint requires a unique matching closing date in the submission. Confirm transaction identity, exceptions, waiver, extensions and calendar conventions before use. Insider sale limits and issuer issuance limits have different scopes.
- supply_state assesses one reviewed route only. Neither an effective registration nor a passed date establishes liquidity.
- conversion models a capped 85% style three-session low VWAP with supplied factor and floor. put_price implements 95% of the lesser of the prior five sessions' three lowest trade prices averaged and the completed valuation-period low. Call only with confirmed matching terms and complete point-in-time data. Neither computes current debt or legally issuable shares.
