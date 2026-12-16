"""3D2 • Reconcile a closed offering against the same class across a reverse split."""
import json
import re
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission, visible
from float_audit import count, run
from ownership import parse
from sources import document
from transport import Store, check, sha


def reconcile(before, common, pfw, issued, early, remaining, offered, fully):
    values = before, common, pfw, issued, early, remaining, offered, fully
    check(all(type(x) is int and x >= 0 for x in values), "invalid quantity")
    check(issued == common + early and remaining + early == pfw,
          "exercise reconciliation")
    check(issued + remaining == offered and before + offered == fully,
          "offering reconciliation")
    return dict(opening=before, ordinary_offered=common, pfw_offered=pfw,
                issued_at_close=issued, included_exercises=early,
                pfw_left_at_close=remaining, offering_total=offered,
                modeled_close=before + issued, modeled_full=fully)


def scenario(ledger, pre, estimate, later, ratio):
    """Counterfactual only. Does not infer exercises, rounding or current capacity."""
    check(all(type(n) is int and n > 0 for n in (pre, estimate, later, ratio))
          and ratio > 1 and abs(estimate * ratio - pre) <= ratio, "split basis")
    change = pre - ledger["modeled_close"]
    residual = ledger["pfw_left_at_close"] - change
    full = Fraction(ledger["modeled_full"], ratio)
    return dict(pre_split_reference=pre, net_change_vs_modeled_close=change,
                if_only_pfw_remaining_pre=residual if 0 <= change <= ledger["pfw_left_at_close"] else None,
                full_scenario_post_equivalent=str(float(full)),
                later_minus_full_equivalent=str(float(later - full)),
                estimate=estimate, later=later, gap=later-estimate,
                verified_gap_attribution=None, current_pfw=None, current_float=None)


def crosscheck(events, market, alerts):
    pending = {(e["symbol"], e["day"], e["ratio"]) for e in events if not e["disclosure"]}
    check(len(pending) == sum(not e["disclosure"] for e in events), "duplicate event")
    seen = set()
    for a in alerts:
        k = (a["symbol"], a["day"], a["ratio"])
        check(k in pending and market[k[0]]["cik"] == a["cik"]
              and date.fromisoformat(a["posted"]) <= date.fromisoformat(k[1])
              and re.fullmatch(r"https://www.nasdaqtrader.com/TraderNews.aspx\?id=ECA2026-\d+", a["url"])
              and a["url"] not in seen, "alert mismatch")
        pending.remove(k)
        seen.add(a["url"])
    return sorted(pending)


def extract(pattern, text):
    results = set(re.findall(pattern, text))
    check(len(results) == 1, "missing or ambiguous filing evidence")
    result = results.pop()
    return tuple(map(count, (result,) if isinstance(result, str) else result))


def read_doc(store, d, cutoff, asof):
    c, a = d["cik"], d["acc"]
    key, url = document(c, a)
    raw = store.request(key, url)
    check(c == "0001981662" and store.used[key] == d["meta"]
          and timestamp(d["accepted"]) <= timestamp(d["meta"]["received"]) <= cutoff
          and d["filed"] <= asof, "identity or time")
    [(p, body, t)] = [x for x in split_submission(raw, c, a, d["form"], d["primary"])
                      if x[0]["main"]]
    check(not p["name_conflict"], "part conflict")
    if d["form"].startswith("SCHEDULE"):
        parse(body, c, d["form"], d["filed"])
        return visible(body)
    return t


def note_terms(t):
    before, after = extract(
        r"principal balance of the Exchange Note immediately before the Proposed Offering is \$([\d,]+).{0,100}principal balance will be \$([\d,]+)", t)
    principal, price = extract(
        r"required to repurchase \$([\d,]+) of the outstanding principal of the Exchange Note for a repurchase price of \$([\d,]+)", t)
    check(before - principal == after, "note principal")
    check("beginning on the tenth Trading Day" in t
          and "including the seventieth Trading Day" in t
          and "clause (y) of Section 32(g)" in t
          and "payment in full of the agreed Waiver Legal Fee Reimbursement" in t,
          "conditional term")
    percent, = extract(r"deemed to equal (\d+)% of the lowest daily volume-weighted average price .{0,30}during the seven consecutive Trading Days", t)
    return dict(before_usd=before, required_repurchase_principal=principal,
                repurchase_price=price, pro_forma_usd=after,
                conditional_clause_y_pct=percent, low_daily_vwap_sessions=7,
                announcement_relative_sessions=[10, 70], activation=None,
                actual_conversion_shares=None)


def bridge(parent, config):
    base = run(parent)
    pending = crosscheck(base["actions"], parent["market"], config["alerts"])
    cutoff = timestamp(config["cutoff"])
    check(timestamp(parent["cutoff"]) <= cutoff, "parent capture")
    docs = dict(config["docs"])
    docs["126297"] = parent["docs"]["126297"]
    t = {k: read_doc(Store("rawD" if k == "126297" else "rawD2"), d,
                     cutoff, parent["asof"]) for k, d in docs.items()}
    prospectus = t["122441"]
    common, pfw = extract(r"([\d,]+) Class A Ordinary Shares ([\d,]+) Pre-Funded Warrants to Purchase", prospectus)
    before, = extract(r"currently issued and outstanding is ([\d,]+) and [\d,]+ as of November 19, 2026", prospectus)
    basic, fully = extract(r"Immediately After This Offering ([\d,]+) Class A Ordinary Shares \(or ([\d,]+) Class A", prospectus)
    close = extract(r"On November 20, 2026, the Company closed the Offering and issued \(i\) ([\d,]+) Class A.{0,90}including ([\d,]+) Class A Ordinary Shares issued upon the pre-closing exercise of pre-funded warrants\) and \(ii\) pre-funded warrants to purchase up to ([\d,]+) Class A.{0,105}representing an aggregate of ([\d,]+) Class A", t["122681"])
    ledger = reconcile(before, common, pfw, *close, fully)
    cited, = extract(r"based upon an aggregate of ([\d,]+) ordinary shares outstanding immediately after giving effect", t["054500"])
    check(cited == basic == before + common and "Prospectus Supplement" in t["054500"],
          "13G basis")
    excluded, = extract(r"excludes ([\d,]+) ordinary shares issuable upon the exercise of pre-funded warrants", t["054500"])
    check("9.99% Blocker" in t["054500"] and "Change of Company Name" in t["127649"], "scope")
    b = t["126297"]
    exercised, = extract(r"totaling ([\d,]+) share options at an exercise price", b)
    per, = extract(r"issued each of the Reporting Persons ([\d,]+) Class B ordinary shares, fully paid and non-assessable on December 3, 2026", b)
    n = base["NIVF"]
    check(per * len(n["direct_b"]) == exercised <= n["class_b"], "Class B")
    [split] = [x for x in base["actions"] if x["disclosure"] == "123926"]
    check(split["symbol"] == "NIVF" and split["day"] == "2026-11-30"
          and not any(x["symbol"] == "NIVF" and "2026-11-20" < x["day"] <= n["day"]
                      and x != split for x in base["actions"]), "split path")
    q = split["counts"]
    return dict(retrospective_only=True, asof=parent["asof"], sec_matches=base["matched"],
                exchange_review=config["alerts"], unresolved=pending, offering=ledger, note=note_terms(prospectus),
                holder_13g=dict(reused_prospectus_basis=cited, excluded_underlying=excluded,
                                blocker_pct="9.99", use_as_os=False),
                class_b=dict(options_issued_shares=exercised, total=n["class_b"],
                             residual=n["class_b"]-exercised, attributed_to_class_a=0),
                class_a=scenario(ledger, q["pre_reference"], q["post_approx"],
                                 n["class_a"], split["ratio"]),
                inputs=config, prior_refs=["123926", "126297"])


if __name__ == "__main__":
    raw = Path("inputD2.json").read_bytes()
    check(sha(raw) == sys.argv[1], "audit configuration")
    config = json.loads(raw)
    raw = Path("inputD.json").read_bytes()
    check(sha(raw) == config["parent"], "parent configuration")
    print(json.dumps(bridge(json.loads(raw), config), sort_keys=True, indent=2))
