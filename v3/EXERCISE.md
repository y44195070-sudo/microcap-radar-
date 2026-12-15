# Phase 3C6 · warrant exercise and dated disclosure review

From the extracted verification package, run Python 3.12 in an English locale.

    sha256sum -c SHA256SUMS6
    python -B REPO/v3/terms_scan.py $(cat args6) > replay6.json
    cmp replay6.json terms6.json
    python -B -m unittest discover -s REPO/v3

The input digest covers the dated selection and capture metadata. Raw bytes are
checked against each source digest. This is a retrospective subset. For intraday
use, enforce availability at acceptance or later and revalidate the universe.
Do not backdate statements to the prospectus date or a 13G event date.

Only the supported 424B5 paragraph yields exercise counts. Cumulative statements
are grouped by issuer, agreement and close date. Confirm one tranche per key.
Other layouts need review. Original rights less cumulative exercises do not
reflect resets or amendments. The screen flags conflicting per-warrant language.
Repeated visible prospectus text is grouped per issuer. A matching EFFECT file
number cannot release a separate placement. 13G filer IDs refer to submitters.
Review inconsistent dates, shared ownership and omitted warrants individually.

exercise_book.replay takes adjudicated events only. Use an original source and
a unique locator for every event. Normalize to one class, basis and instrument.
One right is one cash exercise share. Report rights surrendered separately from
shares delivered. A replacement fully supersedes the old balance and supplies
its own remaining zero-option cap. Do not use a shared cap across independent
books. Start a new reviewed anchor for split changes. Verify the reference
price convention and exercise terms manually. Net fractions need explicit
rounding review. Zero-option deliveries require separately verified terms.
A cutoff confirmation and matching actual float are mandatory for a ratio.
A route decision concerns only that reviewed lot. Current sellable supply is
never inferred from a receipt, 13G change, registration or missing activity.
