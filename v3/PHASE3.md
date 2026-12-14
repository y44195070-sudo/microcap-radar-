# Phase 3A · SEC review engine

Python 3.12, standard library. Offline. Uses a Phase 2 capture and a separate Store of supplemental full submissions. Supply a trusted digest (SHA-256 of transport.encode([base manifest, supplemental manifest])). The supplemental manifest maps document keys to Store records. Use a new output directory for every run.

```sh
python -B -m unittest discover -s v3 -v
python -B v3/forensics.py --capture "$CAP" --extra "$EXTRA" --pin "$PIN" --cutoff "$UTC" --out "$NEW"
```

- The observation cutoff must cover every input. A capture cannot reconstruct earlier knowledge. No Outcome input, backtest, ranking, production writes or network calls.
- index.json retains all submission rows by CIK and accession. chains.json groups selected forms by CIK and single 333 number, ordered by acceptance. Drafts, unrecognized forms and cross-references require review. A notice without notice_xml is metadata only. Even a validated notice does not establish current saleability. Check hold_review and subsequent filings independently.
- parts.json uses raw submission byte ranges and SHA-256. Sequence 1 must agree with form. Name disagreement is flagged. Candidate offsets refer to normalized Unicode text in filing_text.visible. Join part index to source and sources.json for original URL, observation time and digest. HTML extraction is heuristic. Do not render raw documents.
- candidates.json contains first hits per rule per part. Historical, conditional and negated mentions can match. Cover grammar is selective. balances checks arithmetic only. Never sum across filings, stages, alternative instruments or repeated supplements.
- financial.json pointers are namespace, tag, unit, zero-based row in Companyfacts. Latest qualifying dated observations can be stale or revised. Null covers missing, conflicting or ineligible observations. Historical months assume unchanged operating cash consumption using the longest compatible 60–380 day period in the same filing, currency, taxonomy and end date. No financing or capex adjustments. Reported shares do not resolve float or class changes.
- Research only. Manual adjudication required before any downstream use. Missing signals are unknown. Do not feed review records directly to scoring.
