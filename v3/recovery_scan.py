"""Non-destructive recovery overlay on the reviewed liquidity snapshot."""

import json
import sys
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission
from financial_recovery import choose, direct, followups, tagged
from sources import document
from transport import Store, check, encode, now, sha


def overlay(x, choice):
    if not choice:
        return x
    if x["cash"] and x["cash"]["end"] >= choice["end"]:
        return x
    ref = {
        k: choice[k]
        for k in ("acc", "unit", "end", "filed", "part", "method", "offsets", "source")
    }
    return {
        "cik": x["cik"],
        "cash": ref | {"value": choice["cash"]},
        "operating": ref | {"start": choice["start"], "value": choice["operating"]},
        "history": choice["history"],
        "eligible": False,
        "current_cash": None,
        "quarter": None,
        "review_required": True,
    }


def run(paths, pin, roots):
    blobs = [Path(p).read_bytes() for p in paths]
    check(sha(encode([sha(b) for b in blobs])) == pin, "pin")
    base, cap, idx = map(json.loads, blobs)
    cut = timestamp(base["cutoff"])
    check(
        cut <= timestamp(now())
        and all(base[k] == cap[k] for k in ("asof", "cutoff"))
        and set(base["issuers"]) == set(cap["issuers"]),
        "scope",
    )
    stores = [Store(Path(p)) for p in roots]
    out = {}
    for s, x in base["issuers"].items():
        if x["history"] and not x["history"]["over_120d"]:
            continue
        cik = x["cik"]
        key = "facts_" + cik
        data = json.loads(
            stores[0].request(
                key, "https://data.sec.gov/api/xbrl/companyfacts/CIK" + cik + ".json"
            )
        )
        check(
            int(data["cik"]) == int(cik)
            and stores[0].used[key] == x["source"]
            and timestamp(x["source"]["received"]) <= cut,
            "facts",
        )
        rec = out[s] = {
            "candidates": [],
            "quarantine": [],
            "documents": 0,
            "prior_end": x["cash"]["end"] if x["cash"] else None,
            "facts_source": x["source"],
        }
        docs = cap["issuers"][s]["documents"]
        for acc, d in docs.items():
            if d["form"] not in ("10-Q", "10-K", "20-F", "6-K"):
                continue
            if "quarantine" in d:
                rec["quarantine"].append(
                    {"acc": acc, "reason": d["quarantine"], "source": d["source"]}
                )
                continue
            check(
                d["filed"] <= base["asof"]
                and timestamp(d["accepted"])
                <= timestamp(d["source"]["received"])
                <= cut,
                "time",
            )
            name, url = document(cik, acc)
            st = next(
                y for y in stores if (y.root / "records" / (name + ".json")).exists()
            )
            blob = st.request(name, url)
            check(st.used[name] == d["source"], "source")
            rec["documents"] += 1
            for part, _, t in split_submission(blob, cik, acc, d["form"], ""):
                if not t or (not part["main"] and d["form"] != "6-K"):
                    continue
                rows = direct(t, d["form"])
                if (
                    part["main"]
                    and d["form"] != "6-K"
                    and timestamp(d["accepted"]) <= timestamp(x["source"]["received"])
                ):
                    rows += tagged(t, data["facts"].get("us-gaap", {}), acc, d["filed"])
                for r in rows:
                    if rec["prior_end"] and r["end"] <= rec["prior_end"]:
                        continue
                    rec["candidates"].append(
                        r
                        | {
                            "acc": acc,
                            "form": d["form"],
                            "source": d["source"],
                            "filed": d["filed"],
                            "name": part["name"],
                            "part": part["sequence"],
                            "events": followups(t, r["end"], d["filed"]),
                            "text_hash": sha(t.encode()),
                            "evidence": [
                                t[max(0, i - 65) : i + 220] for i in r["offsets"]
                            ],
                        }
                    )
        pick = choose(rec["candidates"], base["asof"])
        rec["selected"] = pick
        rec["status"] = "quarantine" if rec["quarantine"] else "no_new_pair"
        if pick:
            rec["status"] = (
                "historical" if pick["history"]["over_120d"] else "recent_review"
            )
            base["issuers"][s] = overlay(x, pick)
        elif rec["candidates"]:
            rec["status"] = "conflicting"
        anchor = pick["end"] if pick else rec["prior_end"]
        rec["missing_later"] = [
            {"acc": a, "form": v["form"], "filed": v["filed"]}
            for a, v in idx[cik].items()
            if a not in docs
            and v["form"]
            in ("6-K", "10-Q", "10-K", "20-F", "8-K", "S-1", "F-1", "424B5")
            and (anchor or "1900-01-01") < v["filed"] <= base["asof"]
            and timestamp(v["accepted"]) <= cut
        ]
    base["recovery_pin"] = pin
    return {
        "asof": base["asof"],
        "cutoff": base["cutoff"],
        "pin": pin,
        "review": out,
    }, base


if __name__ == "__main__":
    result, overlay_data = run(sys.argv[1:4], sys.argv[4], sys.argv[7:])
    for p, d in zip(sys.argv[5:7], (result, overlay_data), strict=True):
        with open(p, "xb") as f:
            f.write(encode(d))
