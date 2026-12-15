# 3C7 · Repeated disclosure links

Run from the evidence archive root with this Git revision in REPO, Python 3.12
and an English locale. Verify the ordered input hashes against trusted args7.

    sha256sum -c SHA256SUMS7
    python -B REPO/v3/network_review.py $(cat args7) > replay7.json
    cmp replay7.json network7.json
    python -B verify7.py
    python -B -m unittest discover -s REPO/v3

The input is an indexed filing-date sample, including amendments. Issuer CIK
must match the Schedule XML, even if the accession appears in that company's
submissions. A link uses both the submitter CIK and normalized sole reporter
name. Multiple reporting persons are retained for review only. This is not
proof of current ownership or joint action. Separate event and filing dates.

The reviewed agent dictionary specifies exact primary-document anchors in
selected filings. Check appointment language and role before adding entries.
Names are not resolved entity IDs. Repeated references do not count as new
transactions. The contract screen is a narrow language match, not a finding
that terms or warrant balances are identical. An issuer's explicit post-event
balance already reflects exercises described for that period.

Pair features use the later of two first acceptance times within the sample.
Each feature carries source accessions. Do not treat these reconstructed links
as contemporaneous trading signals. Manual decisions and the universe are
retrospective. Require independent PIT universe, historical timestamps for
availability and separate outcomes before any analog evaluation.
