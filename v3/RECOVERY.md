# Phase 3C3 · historical statement recovery

Use Python 3.12 offline with original capture folders. Use independent, trusted input hashes. PIN is the SHA-256 of transport.encode on the three ordered SHA-256 hex strings. For FPIN use the two ordered digests of overlay.json and before.json.

```sh
python -B v3/recovery_scan.py postC.json before.json r3post/index.json "$PIN" review.json overlay.json captures/dec14 extra3 extrab
python -B v3/funding_scan.py overlay.json before.json "$FPIN" funding.json captures/dec14 extra3 extrab
python -B -m unittest discover -s v3 -v
```

Only revisit missing or older than 120-day observations. Keep the prior snapshot. An overlay row is a candidate with review_required and no current balance. It replaces a stale record as a whole to avoid mixing periods. Quarterly analysis is not backfilled. Use review.json for source links, character offsets in normalized texts, direct table scales and Companyfacts pointers under us-gaap. Inspect the actual statements, column order, continuity of the issuer and restrictions before use.

Tag matching requires a cash line and operating outflow line from the same filing. A combined XBRL tag alone is insufficient. Do not infer absence of restrictions. Table patterns are limited to specific reporting layouts and negative flows. In bilingual tables retain the local currency pair. For parallel tagged translations the 1% cash-to-outflow ratio tolerance is a screening heuristic. Never combine currencies. Retain quarantine for incomplete packages. A stale date remains stale even when filed recently.

Followups are dated text candidates, not settled net cash. Equal captured terms within a part share a list of offsets. Check identity manually. missing_later lists selected form types in the pinned submission index not in the capital sample after the anchor, or all indexed dates when there is no anchor. It is a collection queue, not evidence of a financial change. No ranking or live balance inference.
