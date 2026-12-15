"""Retrospective market observations. No prediction, signal, or order path."""
import json
import sys
from datetime import datetime, timedelta, time
from math import isfinite
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from contracts import timestamp
from transport import check, encode, now, sha

NY = ZoneInfo("America/New_York")


def local(epoch):
    return datetime.fromtimestamp(epoch, NY)


def chart(obj, symbol):
    x, = obj["chart"]["result"]
    check(x["meta"]["symbol"] == symbol and x["meta"]["currency"] == "USD", "identity")
    q, = x["indicators"]["quote"]
    bars = {}
    for i, epoch in enumerate(x["timestamp"]):
        t = local(epoch)
        check(t not in bars, "duplicate bar")
        bars[t] = [q[k][i] for k in ("open", "high", "low", "close", "volume")]
    splits = {local(z["date"]).date().isoformat()
              for z in x.get("events", {}).get("splits", {}).values()}
    return bars, splits


def good(row):
    return (row and all(type(x) in (int, float) and isfinite(x) and x > 0 for x in row)
            and row[2] <= min(row[0], row[3]) <= max(row[0], row[3]) <= row[1])


def align(bars, other):
    result = {}
    for r in other:
        d = r["t"]
        check(d not in result, "duplicate reference")
        b = [r.get(k) for k in ("o", "h", "l", "c", "v")]
        a = bars.get(d)
        if not good(a) or not good(b):
            result[d] = None
        else:
            result[d] = a if (all(abs(a[j]/b[j]-1) <= .01 for j in range(4))
                              and abs(a[4]/b[4]-1) <= .10) else None
    return result


def pct(a, b):
    return round(100*(a/b-1), 3)


def measure(days, i, rows, splits):
    if i < 20 or i >= len(days):
        return dict(reason="window")
    block = days[i-20:i+1]
    if splits.intersection(block):
        return dict(reason="split")
    if any(not rows.get(d) for d in block):
        return dict(reason="missing_or_disagree")
    prev = rows[block[-2]][3]
    o, h, low, c, vol = rows[block[-1]]
    ratio = vol / median(rows[d][4] for d in block[:-1])
    forward = days[i+1:i+6]
    ret = None
    if len(forward) == 5 and not splits.intersection(forward) and all(rows.get(d) for d in forward):
        ret = pct(rows[forward[-1]][3], c)
    return dict(close_change=pct(c, prev), peak_change=pct(h, prev),
                open_close=pct(c, o), volume_multiple=round(ratio, 3),
                spike=h/prev >= 1.5 and ratio >= 5, next_five_close=ret)


def sensitivity(days, i, left, right, agreed, splits):
    """Separate sensitivity check. Compare historical medians, not each prior bar."""
    if i < 20 or i >= len(days):
        return None
    block = days[i-20:i+1]
    if splits.intersection(block) or not all(agreed.get(k) for k in block[-2:]):
        return None
    medians = []
    for src in (left, right):
        if not all(good(src.get(k)) for k in block):
            return None
        medians.append(median(src[k][4] for k in block[:-1]))
    if abs(medians[0]/medians[1]-1) > .1:
        return None
    hits = [src[block[-1]][1]/src[block[-2]][3] >= 1.5 and
            src[block[-1]][4] >= 5 * m for src, m in zip((left, right), medians)]
    if hits[0] != hits[1]:
        return None
    return dict(spike=hits[0], close_change=pct(left[block[-1]][3], left[block[-2]][3]),
                volume_multiple=round(left[block[-1]][4]/medians[0], 3))


def phase(t, calendar):
    d = t.date().isoformat()
    if d not in calendar:
        return "non_session"
    if t.time() < time(9, 30):
        return "before"
    return "after" if t.time() >= calendar[d] else "during"


def intraday(bars, t, daily):
    # Require all bars between the open and the last fully elapsed 5-minute interval.
    start = t.replace(hour=9, minute=30, second=0, microsecond=0)
    step = timedelta(minutes=5)
    n = (t-start)//step
    times = [start+i*step for i in range(n)]
    if not daily or not times or any(not good(bars.get(k)) for k in times):
        return None
    check(abs(bars[start][0]/daily[0]-1) <= .01, "intraday scale")
    return dict(last_completed_start=times[-1].isoformat(), count=n,
                last_completed_close=bars[times[-1]][3],
                pre_high=max(bars[k][1] for k in times), daily_high=daily[1])


def run(path, pin, root):
    raw = Path(path).read_bytes()
    check(sha(raw) == pin, "pin")
    cfg = json.loads(raw)
    cut, end = timestamp(cfg["cutoff"]), cfg["asof"]
    check(cut <= timestamp(now()), "future capture")

    def feed(name):
        src = cfg["feeds"][name]
        b = (Path(root)/name).read_bytes()
        check(sha(b) == src["sha256"] and timestamp(src["received"]) <= cut, "feed")
        return json.loads(b)

    spy, _ = chart(feed("SPY0"), "SPY")
    calendar = {k.date().isoformat(): time(16) for k in spy if k.date().isoformat() <= end}
    if "2026-11-27" in calendar:
        calendar["2026-11-27"] = time(13)
    days = sorted(calendar)
    check(days[-1] == end and len(days) == sum(k.date().isoformat() <= end for k in spy)
          and days[0] < "2026-09-01", "coverage")
    market, events = {}, []
    for c, s in cfg["ids"].items():
        if not all(s+i in cfg["feeds"] for i in ("0", "1")):
            market[c] = dict(symbol=s, reason="missing_feed", sessions={})
            continue
        bars, splits = chart(feed(s+"0"), s)
        ref = cfg["feeds"][s+"1"]["url"]
        check("/"+s+"/history?" in ref, "symbol")
        left = {k.date().isoformat(): v for k, v in bars.items()}
        check(len(left) == len(bars), "duplicate market date")
        other = feed(s+"1")["data"]
        rows = align(left, other)
        right = {r["t"]: [r[k] for k in ("o", "h", "l", "c", "v")] for r in other}

        sessions = {d: measure(days, i, rows, splits)
                    for i, d in enumerate(days) if d >= "2026-10-01"}
        for i, d in enumerate(days):
            if d not in sessions or "spike" not in sessions[d]:
                continue
            cross = measure(days, i, right, splits)
            if cross["spike"] != sessions[d]["spike"]:
                sessions[d] = dict(reason="threshold_conflict")
            else:
                sessions[d]["other_volume_multiple"] = cross["volume_multiple"]
        alternative = {d: sensitivity(days, i, left, right, rows, splits)
                       for i, d in enumerate(days) if d in sessions}
        market[c] = dict(symbol=s, sessions=sessions, sensitivity=alternative, splits=sorted(d for d in splits if d<=end))
    seen = set()
    for e in cfg["events"]:
        c, s = e["cik"], e["symbol"]
        check(cfg["ids"][c] == s and (c,e["acc"]) not in seen, "identity")
        seen.add((c,e["acc"]))
        t = timestamp(e["accepted"]).astimezone(NY)
        check(t <= timestamp(e["source"]["received"]) <= cut and e["filed"] <= end, "event")
        d = t.date().isoformat()
        timing = phase(t, calendar)
        session = next((k for k in days if k>d or (k==d and timing=="before")), None)
        prior = [k for k in days if k<d or (k==d and timing=="after")][-5:]
        data = market[c]["sessions"]
        item = dict(**e, eastern=t.isoformat(), timing=timing, first_full=session,
                    previous_spikes=[k for k in prior if data.get(k,{}).get("spike")],
                    valid_prior=sum("spike" in data.get(k,{}) for k in prior),
                    reaction=data.get(session), same_date=data.get(d),
                    sensitivity=market[c].get("sensitivity", {}).get(session))
        if timing == "during" and s+"5" in cfg["feeds"]:
            bars, _ = chart(feed(s+"5"), s)
            daily, _ = chart(feed(s+"0"), s)
            item["intraday"] = intraday(bars,t,daily.get(t.replace(hour=9,minute=30,second=0,microsecond=0)))
            if item["intraday"] and "spike" in (item["same_date"] or {}):
                y = days[days.index(d)-1]
                previous, = [v[3] for k,v in daily.items() if k.date().isoformat()==y]
                item["intraday"]["vs_previous_pct"] = pct(item["intraday"]["last_completed_close"], previous)
        events.append(item)
    paths = []
    for e in events:
        if e["kind"] != "press" or not (e["reaction"] or {}).get("spike"):
            continue
        i = days.index(e["first_full"])
        for f in events:
            if f["cik"] == e["cik"] and f["kind"] == "financing" and e["first_full"] in f["previous_spikes"]:
                paths.append([e["acc"], days[i], f["acc"]])
    pair_windows = []
    for p in cfg["pairs"]:
        t = timestamp(p["known"]).astimezone(NY)
        d = t.date().isoformat()
        check(d <= end and t <= cut, "pair date")
        session = next((k for k in days if k>d or
                        (k==d and phase(t, calendar)=="before")), None)
        for c in (p["left"], p["right"]):
            pair_windows.append(dict(pair=p, cik=c, first_full=session,
                                     reaction=market[c]["sessions"].get(session)))
    return dict(pin=pin, asof=end, market=market, events=events, paths=paths, pair_windows=pair_windows)


if __name__ == "__main__":
    sys.stdout.buffer.write(encode(run(*sys.argv[1:])))
