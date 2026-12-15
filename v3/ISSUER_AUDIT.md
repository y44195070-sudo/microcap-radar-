# Phase 3C9 · integrated retrospective audit

Use Python 3.12 from the extracted evidence directory with this revision at REPO.

    sha256sum -c SHA256SUMS9
    python -B REPO/v3/issuer_audit.py $(cat args9) > replay9.json
    cmp audit9.json replay9.json
    python -B REPO/v3/issuer_audit.py $(cat args9) MI
    PYTHONPATH=REPO/v3 python -B check9.py $(cat args9)
    python -B -m unittest discover -s REPO/v3

The ordered run arguments include a trusted manifest hash. Module outputs
have distinct retrieval cutoffs. The common filing-date ceiling is not a
point-in-time trading timestamp. Keep this output away from predictions.
Source SEC filings and lookup histories remain in earlier evidence packages.
Companyfacts pointers are replayed from raw responses in this package.

A symbol or legacy symbol selects an issuer CIK from the frozen universe.
New issuers need matching upstream inputs. Accession collapse is per issuer.
Retain distinct transactions within one accession. Only match an exercise
observation to a unique agreement, closing date and compatible original count.
Do not aggregate share quantities across bases. Historical O/S figures without
a matching unquarantined filing remain separate. Tags indicate textual leads.
No tag establishes active supply. Disclosure links are reviewed references,
not an inference of ownership, coordination or price movement.

Run outcomes() separately. It joins retrospective price observations for
display only. The mutation test removes those observations and requires an
identical issuer audit. No current float, cash, resale, dilution, prediction,
trade or score is authorized by this dataset.
