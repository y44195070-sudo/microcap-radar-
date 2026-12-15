# Phase 3C8 · retrospective event windows

Use Python 3.12 with America/New_York tzdata. From the evidence folder run

    sha256sum -c SHA256SUMS8
    python -B REPO/v3/event_windows.py $(cat args8) > replay8.json
    cmp local8.json replay8.json
    python -B verify8.py
    python -B -m unittest discover -s REPO/v3

The ordered sample is pinned by its file digest. Feed URLs, retrieval times,
raw hashes, SEC accession times, reviewed event types and exhibit references
are in sample8.json. For SEC raw text use sec7 in the Phase 3C7 archive.
The selected 39 events are not exhaustive. A prospectus or announcement is
a disclosure milestone. It cannot establish proceeds or actual sellability.

Scope is October 1 through December 14, 2026. Calendar proxy is SPY regular
sessions with a November 27 early close. Session assignment uses SEC acceptance,
which may lag a public release. First full session means regular open strictly
after acceptance. Prior five sessions end before that timestamp. Same-date
fields can include earlier activity. Five-session response starts at first
full session close. Keep all outcomes outside any prediction pipeline.

Use Yahoo OHLCV with Stock Analysis as a second feed. Each of 21 sessions
requires positive candles, OHLC within 1 percent and volume within 10 percent.
Exclude Yahoo split windows. Corporate actions, ticker changes, feed history
and survivorship still require further independent review. Secondary sensitivity
checks only two recent candles and both 20-day volume medians. Both feeds
must agree on the spike flag. A spike requires high at least 50 percent above
the previous close and volume at least five times the prior 20-session median.
These exploratory thresholds are uncalibrated. A path requires a selected
press exhibit, spike on its first full session and selected financing disclosure
after that session closed within the five-session lookback. Events can overlap.

The JEM intraday example uses a single 5-minute source. Include only completed
regular bars before the SEC timestamp. No transaction prices are inferred.
Network windows are descriptive, indexed to the first known shared link in
this sample. The same ticker-session may occur under multiple link types.
No ranking, deployment, causal or probability inference.
