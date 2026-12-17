# V3 Phase 4-1 · fresh SEC overlap

Python 3.11+ with Eastern time zone data. From the evidence archive root
use the local D13 batch for the first baseline and the resulting inventory
for subsequent baselines. Each destination is a new directory.

    python REPO/v3/sec_refresh.py batch13.json probe41 first
    python REPO/v3/sec_refresh.py first/inventory.json probe41b second
    python REPO/v3/sec_refresh.py batch13.json probe41b compared
    python -m unittest discover -s REPO/v3

For a fresh fetch set SEC_USER_AGENT with project contact information and run

    python REPO/v3/sec_refresh.py second/inventory.json fresh_capture fresh_result --live

Uses SEC issuer indexes, not a complete market feed. Keep the last successful
inventory as the next baseline only when the command exits zero. Failed runs
can leave diagnostic files. Never publish their contents. Each live capture
must be new. Default window starts at the later of baseline start and six days
before baseline end. No detection of late entries outside the window. Same-day
and later filing dates remain provisional relative to the earliest Eastern
index observation. A backfill means previously absent from the overlapping
closed-date comparison, without assigning a cause. Capture times do not
guarantee upstream freshness. A changed or missing filing fails the comparison.
On a changed seed set review the baseline before starting a new series.

Nested POS AM effectiveness notices retain the referenced accession and
allow missing time. They do not confirm any new issuance. No production
DB updates, job scheduling, alerts or deployment. The HTML shows inventory
changes only. Unrecognized forms still require downstream review.
