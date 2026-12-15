# Phase 3B · ownership links and historical supply

Python 3.12. Run offline with independently pinned capital_review and holder_review outputs, original Store folders and cohort manifests. Use private data only.

```sh
python -B -m unittest discover -s v3 -v
python -B v3/lot_review.py config6.json "$PIN" new.json
```

Config contains cutoff (UTC), capital (relative filename), capital_sha (SHA-256), roots (Store directories), and groups with data, sha, manifest and store. All paths resolve relative to config. No live prices or Outcome data. The CLI reports sampled observations, not complete ownership histories.

- CIK links identify repeat reporters only. Name matches are unconfirmed leads. Holdings across reporting dates and classes are never summed. No inference of coordinated behavior.
- Form 4 non-derivative rows preserve XML price precision. Only P acquisitions get hypothetical lot-level gross profit or loss at half, equal and double reported price. No fees, tax, currency changes, prior lots, split or later sales. Retain footnote references. Never match a sale to a purchase based on order alone.
- Historical partial bounds require the explicit one-for-one exchange and reconciled sponsor distribution grammar. Manually confirm common closing date, mapped lot, scope, exceptions and amendments. Zero lower bound represents missing evidence. Proxy-only observations are issuer nonaffiliate or listing counts, which may repeat older disclosures. Unresolved means insufficient evidence. Apply these levels only within capital sample coverage. External ownership-only controls have no capital coverage.
- price_protection.settlement accepts separately reviewed events. Verify the subscription, authorization, actual issuance, no new consideration and unchanged share basis before calling. The original cap ratio uses only the original historical denominator. It must never be used as outstanding dilution after settlement. Price sensitivity is hypothetical gross value less original consideration, not current position P&L.
