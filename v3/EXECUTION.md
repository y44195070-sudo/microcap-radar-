# 3C5 · Financing evidence

Extract the 3C4 and 3C5 evidence archives into one directory. Verify their
respective manifests before use. Run with the repository in REPO, Python 3.12
and English month names.

    python -B REPO/v3/execution_review.py $(cat args5) > replay5.json
    cmp replay5.json local5.json
    python -B -m unittest discover -s REPO/v3

args5 pins the ordered pair of input digests via SHA256(transport.encode(...)).
Use trusted inputs. The file review5.json is a reviewed decision record.
Automatic regex cues are first occurrences per visible part, including
conditional, historical and negated statements. Only bound review entries
produce ledger rows. Verify the issuer, accession, normalized text digest,
unique clauses, calendar mapping, legal roles and amounts before adding one.
Offsets are half-open character spans in filing_text.visible. Keep recurring
disclosures under a single issuer and transaction ID. This version accepts
one anchor per transaction and cannot merge subsequent amendments.

A placement agency mandate is distinct from a purchaser commitment.
A gross amount, a reported net figure, and a company statement of receipt
are separate measures. Receipt is not bank verification. An undated event
is known by disclosure, without assigning a settlement date.
Contract amounts, common units, prefunded instruments, warrant counts and
alternative exercise ceilings cannot be summed as currently tradable shares.
The unregistered flag covers the reviewed registered route at disclosure only.
Exemptions, updated prospectuses, sales and restrictions require separate
evidence. No positive resale determination, forecast, current balance or rank.
