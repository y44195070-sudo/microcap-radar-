# SEC market-wide candidate audit · 2026-12-16 daily index
Run within v3 using Python 3.11+

    python -m unittest test_universe
    python universe.py sec world idx atom > candidates.json

Use SEC company_tickers_exchange.json, CompaniesMarketCap world CSV, EDGAR daily master.20261216.idx, and optional SEC browse-edgar?action=getcurrent&count=100&output=atom in that order. Live inputs change. Hashes below describe the audited files.

Nasdaq, NYSE, CBOE and TXSE symbols grouped by CIK. Provisional USD 2B inclusive, no minimum. Positive undated estimates require unique symbol owner and name token overlap. May include funds and stale matches. Missing, conflicting or ambiguous values stay unknown. Daily index includes late records. Candidate links are not confirmed issuers. Subject metadata only covers overlapping explicit Issuer/Subject roles. Never notify from raw links. No production changes.

```json
{
  "stats": {
    "raw_rows": 4131,
    "unique_accessions": 2727,
    "issuers": 6030,
    "issuer_tiers": {
      "above": 1871,
      "candidate": 2320,
      "unknown": 1839
    },
    "linked": 1832,
    "candidate_links": 589,
    "candidate_role_check": 427,
    "remaining_role_checks": 407
  },
  "hashes": {
    "sec": "d800509a6c337c9f2359bfb23d30218dd39121993213f5a0dd1296a670b464f6",
    "caps": "5622e3f8b5ff3672806fcfa98647916d62ff57e9a3ecea8fe9149cd7f7c33d6d",
    "index": "ba982c1b4be02ee3838510232ec99267fbe2b390d79b20c3393495bd56a64ee9",
    "atom": "d4ed3a9d4ab51df8f3620a2de97b9e3e39ede0943674fde1e08ba5aae10f8e24"
  },
  "resolved_candidate_links": {
    "candidate": 20
  }
}
```
