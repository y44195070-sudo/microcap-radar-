"""Dated evidence for distinct lots. No inference of current resale eligibility."""
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from contracts import timestamp
from filing_text import effect_fields, split_submission, visible
from float_audit import closing, count
from lot_review import diluted_range
from note_lab import field, verify
from ownership import parse
from resale import reviewed_lots
from sources import document
from supply_bridge import extract
from transport import Store, check, sha


def checkpoint(effect, days):
    check(type(days) is int and days >= 0, "interval")
    return None if effect is None else (date.fromisoformat(effect) + timedelta(days=days)).isoformat()


def linked(d, e, notice, form):
    check(d["cik"] == e["cik"] and d["number"] == e["number"]
          and re.fullmatch(r"333-\d+", d["number"]) and e["form"] == "EFFECT"
          and notice["form"] == form and notice["effective_date"] == e["filed"],
          "registration mismatch")
    return dict(number=e["number"], **notice, notice_accepted=e["accepted"])


def components(total, pairs):
    check(type(total) is int and total > 0 and len(dict(pairs)) == len(pairs)
          and all(k and type(v) is int and v >= 0 for k,v in pairs)
          and sum(n for _,n in pairs) == total, "registration components")
    return dict(pairs)


def cover(t, labels, first, end):
    section = t.split(first, 1)[-1].split(end, 1)[0]
    check(first in t and end in t.split(first, 1)[1], "cover")
    total = count(field(r"Up to ([\d,]+) Ordinary Shares This prospectus relates to the resale", t))
    found = re.findall(r"\(([iv]+)\) (?:up to (?:an additional )?)?([\d,]+) Ordinary Shares", section)
    check([x for x,_ in found] == "i ii iii iv v vi vii viii".split()[:len(labels)]
          and len(found) == len(labels), "cover order")
    return total, components(total, [(k,count(v)) for k,(_,v) in zip(labels,found)])


def read(cfg):
    store = Store("rawD5")
    texts, notices, insiders = {}, {}, {}
    asof = date.fromisoformat(cfg["asof"])
    for k,d in cfg["docs"].items():
        c,a = d["cik"], d["acc"]
        key,url = document(c,a)
        raw = store.request(key,url)
        check(store.used[key] == d["meta"] and a.endswith("-"+k)
              and timestamp(d["accepted"]) <= timestamp(d["meta"]["received"]) <= timestamp(cfg["cutoff"])
              and date.fromisoformat(d["filed"]) <= asof, "source")
        [(p,b,t)] = [x for x in split_submission(raw,c,a,d["form"],d["primary"])
                     if str(x[0]["sequence"]) == d["seq"]]
        check(p["name"] == d["part"] and p["main"], "part")
        if p["name_conflict"]:
            check(k == "126448" and d["primary"] == "ea031391601ex-fee.htm", "quarantine")
            other = store.request("brnx_standalone", url.rsplit("/",1)[0]+"/"+p["name"])
            check(store.used["brnx_standalone"] == cfg["standalone"]
                  and timestamp(cfg["standalone"]["received"]) <= timestamp(cfg["cutoff"])
                  and visible(other) == "F-3 1 "+p["name"]+" REGISTRATION STATEMENT "+t,
                  "standalone conflict")
        if d["form"] == "EFFECT":
            notices[k] = effect_fields(b,c,d["number"])
        if d["form"] in ("4","SCHEDULE 13D"):
            insiders[k] = parse(b,c,d["form"],d["filed"])
            t = visible(b)
        texts[k] = t
    return texts, notices, insiders


def reviewed_sale(snapshot, issuer, lot, holder, refs, docs, issued=None,
                  remaining=None, gates=None):
    check(refs and all(docs[k]["symbol"] == issuer for k in refs)
          and len({docs[k]["cik"] for k in refs}) == 1, "issuer")
    check(issued is None or type(issued) is int and issued >= 0, "issuance")
    check(remaining is None or issued is not None and type(remaining) is int
          and 0 <= remaining <= issued, "remaining")
    flags = dict(registered=None, effective=None, transferable=None,
                 unrestricted=None, prospectus_usable=None)
    for name,value in (gates or {}).items():
        check(name in flags, "gate")
        flags[name] = value
    known = max((docs[k]["accepted"] for k in refs), key=timestamp)
    route = dict(lot=lot, basis=issuer+"/"+lot, route="reviewed_resale",
                 remaining=remaining, issued=True if issued else None, known=known,
                 source=refs, asof=snapshot, **flags)
    result = reviewed_lots([route],snapshot)
    missing = [name for name,value in flags.items() if value is None]
    if route["issued"] is None:
        missing.append("issuance")
    if remaining is None:
        missing.append("remaining")
    return dict(holder=holder, missing=missing, historical_issued=issued, refs=refs,
                reviewed_sale_quantity=result["reviewed_subset"],
                route=result["lots"][lot], current_float_pct=None)


def audit(cfg):
    t, notices, insiders = read(cfg)
    docs = cfg["docs"]
    snapshot = cfg["asof"]+"T23:59:59-05:00"

    def sale(s, name, holder, refs, issued=None, gates=None):
        return reviewed_sale(snapshot,s,name,holder,refs,docs,issued,gates=gates)

    br = linked(docs["126448"],docs["003793"],notices["003793"],"F-3")
    verify(t["126448"],["Alpha Capital Anstalt", "reflecting 200% of the maximum number",
                        "issuable upon the exercise of ordinary warrants"])
    br_total, br_parts = cover(t["126448"],["preferred","adjustment","warrant","prior_preferred"],
                               "We are registering for resale", "For purposes of this prospectus")
    v = t["126463"]
    verify(v, ["333-299190", "issued to Dune as commitment fee",
               "issued to FirstFire as a commitment fee", "may be issued and sold to Hudson"])
    vc_total, vc = cover(v, ["Hudson_ELOC","Hudson_warrant","Dune_note","FirstFire_note",
                              "Dune_warrant","FirstFire_warrant","Dune_fee","FirstFire_fee"],
                         "consist of (i".split("(")[0], "for entering into the FirstFire SPA ")
    fees = vc["Dune_fee"] + vc["FirstFire_fee"]
    nr = linked(docs["122441"],docs["003533"],notices["003533"],"F-3")
    for k in ["122441","122681"]:
        verify(t[k],[nr["number"]])
    issued,early,left,total = extract(r"closed the Offering and issued \(i\) ([\d,]+) Class A.{0,90}including ([\d,]+) Class A Ordinary Shares issued upon the pre-closing exercise of pre-funded warrants.{0,70}up to ([\d,]+) Class A.{0,110}aggregate of ([\d,]+) Class A",t["122681"])
    check(issued+left == total and early <= issued, "offering")
    anchor = closing(t["107579"],t["108089"],docs["107579"]["acc"],docs["108089"]["acc"])
    verify(t["108089"],["50% of the PIPE Registrable Shares", "ten (10) consecutive trading days",
                        "all PIPE Registrable Shares are released upon"])
    verify(t["128916"],["on December 10, 2026, Pubco authorized", "full amount of the Additional Issuance Shares"])
    [entry] = insiders["128915"]["entries"]
    verify(t["128915"],["additional ordinary shares issued", "PIPE Subscription Agreement"])
    n = int(entry["change"])
    check(entry["date"] == "2026-12-10" and entry["direction"] == "A"
          and entry["security"] == "Ordinary Shares" and entry["ownership"] == "I"
          and n == anchor["conditional_max"] == extract(r"additional ([\d,]+) shares",t["128916"])[0],
          "PIPE settlement")
    parent, direct = extract(r"Includes ([\d,]+) Ordinary Shares that are held by WISeQey Corp. and ([\d,]+) Ordinary Shares that are held by SEALSQ Corp",t["128915"])
    old, = extract(r"directly holds ([\d,]+) WISeSat Ordinary Shares",t["108089"])
    check(old+n == direct and parent+direct == int(entry["after"]), "indirect overlap")
    h = t["115538"]
    delivered, = extract(r"for cash and the Company issued ([\d,]+) Class A", h)
    pending, = extract(r"Ordinary Warrants to purchase up to approximately ([\d,]+)",h)
    verify(t["054135"],["mobile games purchase agreements","All other information"])
    verify(t["054230"],["Private Placement closed on November 25, 2026", "US$504,000"])
    verify(t["054034"],["Hong Zhifang","$1.20 per Class B"])
    b, = extract(r"agreed to purchase an aggregate of ([\d,]+) Class B ordinary shares",t["054034"])
    calendar = sorted([dict(symbol=d["symbol"],ref=k,form=d["form"],filed=d["filed"],
                            known=d["accepted"], effect=notices.get(k))
                       for k,d in docs.items()], key=lambda x:timestamp(x["known"]))
    return dict(sources=cfg, retrospective_only=True, market_total=None, calendar=calendar, cases={
        "BRNX": dict(metadata_conflict="fee exhibit indexed; standalone visible text matched", registration=br, resale_cover=br_total, components=br_parts,
                     review=sale("BRNX","underlying","Alpha",["126448","003793"], gates=dict(registered=True,effective=True))),
        "VCIG": dict(resale_cover=vc_total, components=vc, conditional_cover=vc_total-fees,
                     effect=None, review=sale("VCIG","commitment","Dune + FirstFire",["126463"],fees)),
        "NIVF": dict(primary_registration=nr, closing="2026-11-20", included_early=early,
                     potential_at_close=left, basis="before Nov 30 split",
                     review=sale("NIVF","close","offering buyers",["003533","122441","122681"],issued)),
        "SAIQ": dict(closing=anchor["day"], initial_pipe=anchor["pipe"], additional=n,
                     additional_date=entry["date"], seal_direct=direct, indirect_total=int(entry["after"]),
                     restricted_at_close=anchor["pipe"], scheduled_days_after_resale_effect=60,
                     early_release_pct=[50,100], unlock_checkpoint=checkpoint(None,60),
                     historical_addition_vs_oct1_float=diluted_range(n,anchor["span"]),
                     oct1_float_bounds=anchor["span"],
                     review=sale("SAIQ","PIPE","SEALSQ",["107579","108089","128916","128915"],anchor["pipe"]+n)),
        "HCAI": dict(approx_remaining_rights=pending,
                     review=sale("HCAI","cash","warrant holders",["115538"],delivered)),
        "DKI": dict(closing="2026-11-25", contracted_class_b=b, inferred_class_a=None,
                    review=sale("DKI","Class B","Hong Zhifang",["054034","054135","054230"]))})


if __name__ == "__main__":
    raw = Path("inputD5.json").read_bytes()
    check(sha(raw) == sys.argv[1], "digest")
    print(json.dumps(audit(json.loads(raw)),sort_keys=True,indent=2))
