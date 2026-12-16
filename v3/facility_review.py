"""Dated ATM and equity-line evidence. No live authorization or booking."""
from datetime import date, timedelta
from fractions import Fraction
import json
import math
from pathlib import Path
import sys

from contracts import timestamp
from filing_text import split_submission, visible
from note_lab import capacity, field, verify
from sources import document
from transport import Store, check, sha
from warrant_lab import positive, show


def usd(x):
    check(type(x) in (int, str), "USD")
    return positive(x.replace(",", "") if isinstance(x, str) else x)


def nonnegative(x):
    return Fraction(0) if type(x) is int and x == 0 else usd(x)


def room(limit, gross):
    if gross is None:
        return None
    left = usd(limit) - nonnegative(gross)
    check(left >= 0, "inconsistent gross")
    return show(left)


def shelf(public_value, used, applies):
    """Conditional arithmetic, not a legal determination of eligibility."""
    check(applies is None or type(applies) is bool, "applicability")
    if not applies or public_value is None or used is None:
        return None
    value = usd(public_value)
    check(value < 75000000, "recheck threshold and basis")
    left = max(Fraction(0), value/3 - nonnegative(used))
    return show(Fraction(math.floor(left*100), 100))


def timing(completed):
    if completed is None:
        return dict(agent_exception=None, day180=None)
    start = date.fromisoformat(completed)
    return dict(agent_exception=str(start+timedelta(days=31)), day180=str(start+timedelta(days=180)))


def availability(status, gates, limits):
    check(status in ("suspended","terminated","exhausted","active","unknown","restricted"), "status")
    check(all(v is None or type(v) is bool for v in gates.values()), "gate")
    required = {"registration","prospectus","contract","covenants","notice","other"}
    check(required == set(gates), "incomplete review")
    if status in ("suspended","terminated","exhausted","restricted") or False in gates.values():
        return "blocked_at_snapshot", "0"
    if status != "active" or None in gates.values() or not limits or None in limits:
        return "unknown", None
    v = min(map(nonnegative, limits))
    return ("conditional_ceiling" if v else "blocked_at_snapshot"), show(v)


def cooldown(delivered, previous, eligible_day_volume):
    check(type(delivered) is bool and type(previous) is int and previous > 0
          and type(eligible_day_volume) is int and eligible_day_volume >= 0, "cooldown inputs")
    return delivered and eligible_day_volume > 3*previous


def put_model(prior, volumes, closes, valuation=None, *, complete=False,
              ownership=None, registered_left=None, usd_left=None):
    """Hypothetical qualified price observations, never OHLC proxies."""
    check(len(prior) >= 3 and len(volumes) == len(closes) == 3
          and type(complete) is bool, "window")
    check(all(type(x) is int and x >= 0 for x in volumes), "volume")
    def low3(values):
        check(len(values) >= 3, "three prices")
        return sum(sorted(map(usd,values))[:3])*Fraction(95,300)
    initial = low3(prior)
    value = Fraction(sum(volumes),3)*min(map(usd,closes))
    ceiling = min(2500000,2*value)
    maximum = math.floor(ceiling/initial)
    minimum = math.ceil(25000/initial)
    capped = None
    if ownership is not None and registered_left is not None and usd_left is not None:
        check(type(registered_left) is int and registered_left >= 0, "registered shares")
        capped = min(maximum,capacity(*ownership,"4.99"),registered_left,
                     math.floor(nonnegative(usd_left)/initial))
        if capped < minimum:
            capped = 0
    contract = alternative = None
    if complete:
        check(valuation is not None, "valuation missing")
        contract = show(min(initial,low3(valuation)))
        alternative = show(min(initial,min(map(usd,valuation))*Fraction(95,100)))
    return dict(initial=show(initial), volume_ceiling_usd=show(ceiling),
                minimum_shares=minimum, maximum_before_other_limits=maximum,
                modeled_after_caps=capped, contract_price=contract,
                summary_price=alternative, actual_draw=None)


def read(cfg):
    store, texts = Store("rawD6"), {}
    for k,d in cfg["docs"].items():
        c,a = d["cik"],d["acc"]
        key,url = document(c,a)
        raw = store.request(key,url)
        check(store.used[key] == d["meta"] and a.endswith("-"+k)
              and d["filed"] <= cfg["asof"]
              and timestamp(d["accepted"]) <= timestamp(d["meta"]["received"]) <= timestamp(cfg["cutoff"]), "source")
        [(p,_,t)] = [x for x in split_submission(raw,c,a,d["form"],d["primary"])
                     if str(x[0]["sequence"]) == d["seq"]]
        check(p["name"] == d["part"] and (p["main"] or k=="105029" and p["kind"]=="EX-10.3"),"part")
        if p["name_conflict"]:
            check(k=="013243" and d["primary"]=="nexalintech_ex107.htm","quarantine")
            b = store.request("nxl_standalone",url.rsplit("/",1)[0]+"/"+p["name"])
            check(store.used["nxl_standalone"] == cfg["standalone"]
                  and timestamp(cfg["standalone"]["received"]) <= timestamp(cfg["cutoff"])
                  and visible(b) == "S-1 1 nexalintech_s1.htm S-1 "+t,"standalone conflict")
        texts[k] = t
    return texts


def audit(cfg):
    t = read(cfg)
    outputs = {}
    def record(label,refs,status,**values):
        docs = [cfg["docs"][k] for k in refs]
        check(len({d["cik"] for d in docs})==1 and all(d["symbol"]==label.split("/")[0] for d in docs),"identity")
        flags = dict.fromkeys(["registration","prospectus","contract","covenants","notice","other"])
        decision,bound = availability(status,flags,[])
        outputs[label] = dict(refs=refs,status=status,decision=decision,
                              last_filing=max(d["filed"] for d in docs),
                              snapshot_ceiling_usd=bound, live_capacity=None, **values)
    g=t["014565"]
    verify(g,["October 22, 2026, the Company announced that it had suspended",
              "The 2026 ATM Agreement has not been terminated","Spartan Capital amended the 2026 ATM Agreement"])
    limit=usd(field(r"offering to \$([\d.]+) million\. During the nine months",g))*1000000
    sold=usd(field(r"gross proceeds of approximately \$([\d.]+) million\. The 2026 ATM Agreement",g))*1000000
    record("GPUS/Class A 2026",["014565"],"suspended",amended_limit=show(limit),
           gross_approx=show(sold),unused_approx=room(show(limit),show(sold)),suspended="2026-10-22")
    pref=t["015039"]
    verify(pref,["First ATM Offering was terminated", "As of December 2, 2026"])
    record("GPUS/First common ATM",["015039"],"terminated")
    gross,left=field(r"ATM Sales Agreement for gross proceeds of \$([\d,.]+)\. Therefore, as of the date of this Supplement, we may sell shares of our Series D Preferred Stock for aggregate gross proceeds of \$([\d,.]+)\.",pref)
    record("GPUS/Series D",["015039"],"unknown",gross=show(usd(gross)),stated_unused=show(usd(left)))
    verify(t["050967"],["first quarter of 2026, leaving no remaining capacity under the Company’s ATM Agreement"])
    record("DRMA/legacy",["050967"],"exhausted")
    verify(t["008932"],["At-the-Market Issuance Sales Agreement, between the Company and Aegis Capital Corp."])
    cap=field(r"aggregate offering price of up to \$([\d,]+), in “at-the-market”",t["008624"])
    shares,net=field(r"sold ([\d,]+) shares of its common stock under the ATM Offering and received \$([\d,]+) in net proceeds",t["008624"])
    record("SBFM/Aegis",["008624","008932"],"unknown",limit=show(usd(cap)),shares=int(usd(shares)),
           net=show(usd(net)),gross=None,unused=room(cap,None),activity_through="2026-09-30")
    n=t["012319"]
    verify(n,["no availability under the ATM Program because of the limitations of General Instructions I.B.6."])
    old=field(r"86,082 shares of our common stock under the ATM Program for gross proceeds of approximately \$([\d,]+)",n)
    cap=field(r"aggregate offering price of approximately \$([\d,]+) \(the “ATM Program”",n)
    gross,net=field(r"219,593 shares of common stock under the ATM Program, generating gross proceeds of approximately \$([\d,]+) and net proceeds of approximately \$([\d,]+[0-9])",n)
    sweep=field(r"mandatory prepayment of approximately \$([\d,]+) under its unsecured",n)
    record("NXL/Maxim",["012319"],"restricted",limit_approx=show(usd(cap)),basis="I.B.6",
           gross_approx=show(usd(old)+usd(gross)),unused_approx=room(cap,show(usd(old)+usd(gross))),
           subsequent_net_approx=show(usd(net)),prepayment_approx=show(usd(sweep)),
           cash_after_sweep_approx=room(net,sweep))
    verify(t["013243"],["180 days after the completion of this offering","31st day following the completion",
                       "with the placement agent","Alumni Capital LP and sales","Purchase Agreement with GLV"])
    record("NXL/proposed covenant",["013243"],"unknown",completion=None,
           exceptions=["placement agent ATM from day 31","Alumni","GLV"],**timing(None))
    verify(t["122441"],["I.B.5 of Form F-3","one-third","below US$75,000,000"])
    value,qty,price=field(r"I.B.5 of Form F-3 is \$([\d,]+), which was calculated based on ([\d,]+) of our outstanding ordinary shares held by non-affiliates and a price of \$([\d.]+) per",t["122441"])
    check(round(usd(qty)*usd(price))==usd(value),"public float")
    record("NIVF/F-3",["122441"],"unknown",public_value=show(usd(value)),
           below_threshold=usd(value)<75000000,remaining=None)
    e=t["105029"]
    verify(e,["Maximum Commitment Amount” shall mean One Hundred Twenty-Five Million Dollars ($125,000,000.00)",
              "minimum amount not less than $25,000.00", "$2,500,000.00","200% of the Average Daily Trading Value",
              "Market Price” shall mean 95% of the average of the three (3) lowest traded prices",
              "Initial Purchase Price” shall mean 95% of the average of the three (3) lowest traded prices",
              "lesser of the (i) Initial Purchase Price or (ii) Market Price",
              "4.99% of the number of shares","exceeds 300%","three (3) Trading Days immediately following the Clearing Date",
              "effective for the resale by the Investor", "6 months from the date", "prior written consent of the Investor",
              "enter into any Variable Rate Transaction","PENNY STOCK"])
    verify(t["126463"],["and the lowest traded price of the Ordinary Shares during the Valuation Period",
                        "“Market Price” is 95% of the average of the three lowest traded prices",
                        "100,000,000 Ordinary Shares (the “ELOC Purchase Shares”)", "$125,000,000 in ELOC Purchase Shares"])
    record("VCIG/Hudson",["105029","126463"],"unknown",commitment_usd=125000000,cover_shares=100000000,
           pricing_conflict=True,drawn=None,price_floor=None,final_unit_price=None)
    return dict(sources=cfg,review=outputs,retrospective_only=True,
                synthetic_only=put_model([1]*5,[100000]*3,[1]*3,["0.4","0.6","0.8"],complete=True,
                                         ownership=(1000000,0),registered_left=100000,usd_left=125000000))


if __name__=="__main__":
    raw=Path("inputD6.json").read_bytes()
    check(sha(raw)==sys.argv[1],"digest")
    print(json.dumps(audit(json.loads(raw)),sort_keys=True,indent=2))
