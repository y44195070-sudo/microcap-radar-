"""Replay independently dated listing issues. No inference of a delisting or a trade."""
from datetime import date
from pathlib import Path
import json
import sys

from contracts import timestamp
from filing_text import split_submission
from note_lab import verify, field
from sources import document
from transport import Store, check, sha

DIGEST = "05c06f37cf283502bf48956d64dfd6779a12ad4554979c47ef1724341240f9a2"
RULES = {"bid", "listed_value", "public_value", "equity"}


def review(events, cutoff):
    """Known-at time controls visibility. Keep each rule and issuer independent."""
    end = timestamp(cutoff)
    latest = {}
    seen = {}
    for row in events:
        at = timestamp(row["known"])
        if at > end:
            continue
        key = (row["cik"], row["market"], row["rule"])
        check(all(key) and row["source"] and row["rule"] in RULES, "rule")
        check(row["status"] in {"closed", "conditional", "panel_pending", "notice"}, "state")
        check(seen.setdefault((key, at), row) == row, "conflicting disclosures")
        if key in latest:
            previous = timestamp(latest[key]["known"])
            if at <= previous:
                continue
        latest[key] = row.copy()
    for row in latest.values():
        days = None
        if row["deadline"] and row["status"] != "closed":
            days = (date.fromisoformat(row["deadline"]) - end.date()).days
        row.update(days=days, split_can_change_metric_directly=row["rule"] == "bid")
    return [latest[k] for k in sorted(latest)]


def maturity(base, extended, approved, notice):
    check(date.fromisoformat(base) < date.fromisoformat(extended), "dates")
    check(all(x is None or type(x) is bool for x in (approved, notice)), "conditions")
    if approved is False or notice is True:
        return base
    return extended if approved is True and notice is False else None


def read(cfg):
    store = Store("rawD8")
    out = {}
    for k, d in cfg["docs"].items():
        key, url = document(d["cik"], d["acc"])
        raw = store.request(key, url)
        check(store.used[key] == d["meta"] and d["acc"].endswith("-"+k)
              and d["filed"] <= cfg["asof"] and timestamp(d["accepted"])
              <= timestamp(d["meta"]["received"]) <= timestamp(cfg["cutoff"]), "evidence")
        parts = split_submission(raw, d["cik"], d["acc"], d["form"], d["primary"])
        [(p, _, t)] = [x for x in parts if x[0]["main"]]
        check(p["name"] == d["part"] and not p["name_conflict"] and t, "identity")
        out[k] = t
    return out


def run(raw):
    check(sha(raw) == DIGEST, "pinned manifest")
    cfg = json.loads(raw)
    t = read(cfg)
    verify(t["128917"], ["expired on December 7, 2026", "minimum $15,000,000",
                         "5450(b)(2)(C)", "5450(b)(2)(A) by November 9, 2026",
                         "$50 million minimum market value", "remain stayed pending the Panel’s written decision",
                         "Nasdaq has closed this matter", "at or above $1.00", "5450(a)(1)"])
    verify(t["010686"], ["regained compliance with Nasdaq Listing Rule 5550(a)(2)",
                         "January 4, 2027", "5550(b)(1)", "$2,500,000", "Hearings Panel"])
    verify(t["012319"], ["Stockholders’ Equity Requirement on or before January 4, 2027",
                         "which matures on February 21, 2027"])
    verify(t["013836"], ["February 5, 2027", "obtain the Stockholder Approval and we have not received any notice from the NYSE American",
                         "May 5, 2027"])
    verify(t["013841"], ["initially mean February 5, 2027", "obtained stockholder approval",
                         "has not received notice that it is not in compliance", "May 5, 2027"])
    verify(t["121855"], ["approved by the Company’s stockholders", "November 10, 2026",
                         "thirty-for-one", "November 23, 2026"])
    verify(t["123926"], ["November 16, 2026", "without the approval of the Company’s shareholders",
                         "one (1) share for one hundred (100) shares", "November 30, 2026"])
    verify(t["113069"], ["October 12, 2026, at 10:00 p.m. Eastern Time", "approved and authorized",
                         "October 23, 2026", "began trading", "twenty (20)-for-one"])
    verify(t["115538"], ["effected a 20-for-1", "October 30, 2026", "has been adjusted accordingly"])
    reset = field(r"Event Market Price is US\$([0-9]+\.[0-9]+),", t["115538"])

    def issue(k, market, rule, code, threshold, state, deadline=None):
        d = cfg["docs"][k]
        return dict(cik=d["cik"], symbol=d["symbol"], market=market, rule=rule,
                    code=code, usd=threshold, status=state, deadline=deadline,
                    known=d["accepted"], source=k)

    cy, nx = "Nasdaq Global", "Nasdaq Capital"
    events = [
        issue("128917", cy, "bid", "5450(a)(1)", 1, "closed"),
        issue("128917", cy, "listed_value", "5450(b)(2)(A)", 50000000, "panel_pending", "2026-11-09"),
        issue("128917", cy, "public_value", "5450(b)(2)(C)", 15000000, "panel_pending", "2026-12-07"),
        issue("010686", nx, "bid", "5550(a)(2)", 1, "closed"),
        issue("010686", nx, "equity", "5550(b)(1)", 2500000, "conditional", "2027-01-04"),
        issue("012319", nx, "equity", "5550(b)(1)", 2500000, "conditional", "2027-01-04")]
    snapshot = review(events, cfg["asof"]+"T23:59:59Z")
    check(len(snapshot) == 5, "review coverage")
    due = next(x["deadline"] for x in snapshot if x["rule"] == "equity")
    debt = "2027-02-21"
    base, later = "2027-02-05", "2027-05-05"
    splits = [
        dict(symbol="CYAB", refs=["121855","128917"], approval="shareholders", vote_date="2026-11-10",
             old_per_new=30, effective_et="2026-11-23", status="announced"),
        dict(symbol="NIVF", refs=["123926"], approval="board", vote_et=None, board_date="2026-11-16",
             old_per_new=100, effective_et="2026-11-30", status="announced"),
        dict(symbol="HCAI", refs=["113069","115538"], approval="shareholders", vote_et="2026-10-12",
             old_per_new=20, effective_et="2026-10-23", status="trading_confirmed",
             reset_window_end="2026-10-30", warrant_reference_usd=reset)]
    return dict(sources=cfg, historical_only=True, issues=snapshot, disclosures=events, splits=splits,
                further_split_authority=None, required_market_price=None,
                CYAB=dict(hearing_date=None, decision=None, stayed_at_filing=True, refs=["128917"]),
                NXL=dict(note_due=debt, equity_deadline=due, refs=["010686","012319"],
                         gap_days=(date.fromisoformat(debt)-date.fromisoformat(due)).days),
                GPUS=dict(market="NYSE American", refs=["013836","013841"], initial=base,
                          if_approved_and_no_deficiency_notice=later, actual=maturity(base,later,None,None),
                          deficiency_notice=None))


if __name__ == "__main__":
    data = Path("inputD8.json").read_bytes()
    check(sys.argv[1] == DIGEST, "version")
    print(json.dumps(run(data), indent=2, sort_keys=True))
