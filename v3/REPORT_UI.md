# V3 · Alert report detail

Generate alertsD10.json using the D10 archive and its original cutoff, then run Python 3.11+ in UTF-8 mode.

    python -B replayui/v3/report_ui.py alertsD10.json > Radar-Reports-20261216.html

The renderer pins the complete reviewed D10 JSON. The TSV contains a unique document and instrument key, summary, facts, conditional upside, risk and interpretation for each of the 22 cases. Its notes are manually reviewed examples. The same issuer's earlier filings in this sample appear in the references tab. Dollar totals are terms of the relevant filing. Unlinked financial fields remain unknown. The renderer rejects new data until reviewed notes and identity bindings are available. No external data fetch, alerts or deployment.

Use the full card to open, × to close, and radio labels to switch panes. The optional script only handles Escape. All panels are in the portable HTML.
