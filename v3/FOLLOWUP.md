# Phase 3D9 · SEC follow-up replay

Run inside the evidence archive with Python 3.11+ and an English date locale.

    python -B replayd9/v3/followup.py 2026-12-14T23:59:59Z
    python -B verifyD9.py

The input digest pins ten selected submissions. The output is a historical delta review alongside D8. Do not overwrite the D8 issue table with this partial view. No scheduler or notification channel is connected. The public acceptance time filters documents. Source capture happened later, so this is unsuitable for live performance claims.

Use extract(doc, text) on normalized primary text. Each span indexes that text. Rules are high-specificity English patterns for this sample. Unsupported wording, exhibits, alternate facilities and later amendments require review. Unmatched only means no pattern fired in a document. A match never proves full document coverage.

history(rows, cutoff) separates by CIK and topic. Use only on the reviewed sample with a single Nasdaq bid episode and one identified Hawk facility per issuer. Resolve security, exchange, episode and contract IDs before expanding coverage. Same-date contradictions suppress the affected entry until a later event. Claims, unlinked conditional notes, pending hearings and authorization alone do not replace dated facts. Active means last eligible observation, not a current market status or proof that an expired deadline remains in force. Historical references are ordered by reported event date after acceptance filtering.
