"""Stage one checked V3 snapshot. Publication is one fast-forward git push."""
import argparse
from datetime import date,timedelta
import json
from pathlib import Path
from contracts import timestamp
from filing_queue import version
from sec_refresh import collect
from sources import seeds
from transport import Store,atomic,check,encode,sha
from update_feed import merge,page

NAMES=("inventory.json","feed.json","Radar-Update.html")


def check_pair(feed,inv):
    check(sha(encode(inv))==feed["inventory_hash"] and inv["complete"] is True
          and feed["engine"]==version() and not feed["blocked"] and not feed["failed"]
          and feed["end"]==inv["end"] and feed["observed"]==inv["last_index"],
          "mismatched feed/inventory")
    ids={(r["symbol"],r["cik"]) for r in seeds()}
    check(len(inv["issuers"])==len(ids) and {(r["symbol"],r["cik"]) for r in inv["issuers"]}==ids,
          "universe incomplete")
    history={(r["cik"],r["source"]):r["digest"] for r in feed["reports"]}
    check(len(history)==feed["queued"]==len(feed["reports"]),"duplicate history")
    reports={(r["cik"],r["source"]):r["digest"] for r in inv["reports"]}
    check(len(reports)==inv["queued"]==len(inv["reports"])==sum(r["expected"] for r in inv["issuers"])
          and all(history.get(k)==d for k,d in reports.items()),"unverified inventory")
    check(all((r["cik"],r["source"]) in reports or r["filed"]<inv["start"] for r in feed["reports"]),
          "missing overlap")


def read(root):
    inv,feed=(json.loads((root/n).read_bytes()) for n in NAMES[:2])
    check_pair(feed,inv)
    if (root/"manifest.json").exists():
        manifest=json.loads((root/"manifest.json").read_bytes())
        check(manifest["hashes"]=={n:sha((root/n).read_bytes()) for n in NAMES},"state hash mismatch")
    return feed,inv


def stage(root,capture,out,live=False):
    old,prior=read(root)
    start=max(prior["start"],(date.fromisoformat(prior["end"])-timedelta(days=6)).isoformat())
    if live:
        capture.mkdir(parents=True,exist_ok=False)
    store=Store(capture,live=live)
    inv=collect(store,prior,start)
    result=merge(old,inv,store)
    check_pair(result,inv)
    check(timestamp(result["observed"])>timestamp(old["observed"]),"non-advancing collection")
    html=page(result).encode()
    check(html.count(b"<article ")==result["queued"],"HTML count mismatch")
    payload=dict(zip(NAMES,(encode(inv),encode(result),html)))
    status=dict(observed=result["observed"],expected=len(seeds()),checked=len(inv["issuers"]),
                documents=inv["queued"],history=result["queued"],added=len(result["added"]),
                unmapped=sum(x["kind"]=="unmapped" for x in result["reports"]),
                hashes={k:sha(v) for k,v in payload.items()})
    out.mkdir(parents=True,exist_ok=False)
    for name,data in payload.items():
        atomic(out/name,data)
    atomic(out/"manifest.json",encode(status))
    read(out)
    return status


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("previous","capture","next"):
        p.add_argument(arg,type=Path)
    p.add_argument("--live",action="store_true")
    args=p.parse_args()
    print(json.dumps(stage(args.previous,args.capture,args.next,args.live),indent=2))
