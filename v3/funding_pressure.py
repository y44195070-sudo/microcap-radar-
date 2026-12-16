"""Historical cash stress and alternative settlement paths, never price targets."""
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path
import json
import math
import sys

from contracts import timestamp
from exercise_book import net_delivery
from facility_review import nonnegative, usd
from filing_text import split_submission
from funding import warrant_receipt
from note_lab import field, verify
from transport import Store, check, sha
from sources import document
from warrant_lab import show


def schedule(start, end, count, installment, face, asof):
    check(type(count) is int and 0 < count <= 520 and
          usd(installment)*count == usd(face), "debt reconciliation")
    date.fromisoformat(asof)
    days = [(date.fromisoformat(start)+timedelta(weeks=i)).isoformat() for i in range(count)]
    check(days[-1] == end, "amended schedule")
    return dict(contract_dates=days, each=show(usd(installment)),
                elapsed=sum(d <= asof for d in days), paid=None, outstanding=None,
                next_after_cutoff=next((d for d in days if d > asof),None))


def stress(cash, outflow, days, topup, net, mandatory, debt, horizon, scale):
    """Top-up proceeds and principal reduction are disjoint from future debt."""
    check(type(days) is int and days>0 and type(horizon) is int and horizon>=0, "period")
    retained = nonnegative(net)-nonnegative(mandatory)
    check(retained >= 0, "net")
    funds = nonnegative(cash)+retained
    cost = usd(outflow)*horizon*usd(scale)/days
    need = max(Fraction(0), cost+nonnegative(debt)-funds)
    sweep = min(nonnegative(debt),nonnegative(topup)/5)
    return dict(scale=show(usd(scale)), days=horizon, resources_before_burn=show(funds),
                operating_outflow=show(cost), gap=show(need), modeled_sweep=show(sweep),
                gap_after_hypothetical=max_gap(cost, funds+nonnegative(topup)-sweep,
                                               nonnegative(debt)-sweep))


def max_gap(cost, funds, debt):
    return show(max(Fraction(0), cost+debt-funds))


def exercise(n, strike, ref, basis, quote_basis):
    check(basis and basis == quote_basis, "share basis")
    k,p = usd(strike),usd(ref)
    check(type(n) is int and n>0, "units")
    return dict(shares=n, strike=show(k), reference=show(p),
                positive_intrinsic=p>k, change_to_strike_pct=show(100*(k/p-1)),
                gross_if_all_paid=show(k*n), booked=0, target=None)


def threshold(previous, issuer_min, observed_min, three):
    """Caller provides three consecutive qualified VWAPs including purchase day."""
    check(len(three)==3 and usd(three[-2])==usd(previous), "window")
    floor=max(Fraction(1,10),usd(previous)*9/10,nonnegative(issuer_min))
    prices=list(map(usd,three))
    if observed_min is None or usd(observed_min)<floor:
        return None
    check(usd(observed_min)<=usd(three[-1]),"incompatible low")
    return show(min(prices)*9/10)


def read(cfg):
    store=Store("rawD7")
    out={}
    for k,d in cfg["docs"].items():
        key,url=document(d["cik"],d["acc"])
        raw=store.request(key,url)
        check(d["acc"].endswith("-"+k) and store.used[key]==d["meta"]
              and d["filed"]<=cfg["asof"] and timestamp(d["accepted"])<=timestamp(d["meta"]["received"])
              <=timestamp(cfg["cutoff"]), "evidence")
        for p,_,t in split_submission(raw,d["cik"],d["acc"],d["form"],d["primary"]):
            if p["main"] or p["name"] in ("ex4-1.htm","ex10-1.htm","ea031455301ex10-1.htm"):
                check(not p["name_conflict"] and p["name"] not in out and t, "part")
                out[p["name"]]=t
    return out


def cdt(doc, debt, w, asof):
    verify(doc,["has been advanced to the Company as of December 1, 2026",
                "The Lender has no obligation to fund the second tranche"])
    verify(debt,["Increase in Weekly Installment Payments", "December 9, 2026 through March 24, 2027",
                 "updated payment schedule", "four percent (4%) thereof ($48,000 and $32,000",
                 "and its legal fees", "no Minimum Installment Payment shall be due on December 2"])
    verify(w,["J.J. Astor & Co.", "shall be paid in full by the Holder’s issuance",
              "three (3) Business Days following the Holder’s sale", "seven (7) Business Days following the date of issuance",
              "[(A-B) (X)] by (A)", "December 1, 2026"])
    amount,face=field(r"first tranche of \$([\d,]+) \(with respect to \$([\d,]+) of the Principal Amount",doc)
    each=field(r"through March 24, 2027 shall be \$([\d,.]+) \(being",debt)
    units=int(usd(field(r"Warrant Shares: ([\d,]+) Issue Date",w)))
    k=field(r"Common Stock under this Warrant shall be \$([\d.]+),",w)
    check(usd(amount)/25==48000,"fee")
    receipt=warrant_receipt(units,k,cashless=True,by_note=True)
    return dict(refs=["055646"], holder="J.J. Astor or assigns",
                debt=schedule("2026-12-09","2027-03-24",16,each,face,asof),
                before_legal_fees=show(usd(amount)-48000), actual_net=None,
                conditional_second_tranche=field(r"second tranche of \$([\d,]+) \(with respect to \$1,080,000 of the Principal Amount\) shall be payable solely",doc),
                warrant=receipt, units=units, settlement_deadlines_business_days=[3,7],
                installment_shortfall_even_if_paid=show(usd(each)-units*usd(k)),
                hypothetical_net_shares_at_double_strike=show(net_delivery(units,k,show(usd(k)*2))),
                cashless_proceeds=0, actual_collection=None)


def nxl(t):
    verify(t,["which matures on February 21, 2027", "does not bear stated interest before an event of default",
              "lesser of 20% of the proceeds received","With the investor’s written consent",
              "outstanding balance would increase by 7.5%", "no availability under the ATM Program",
              "September 30, 2026"])
    cash=field(r"Cash and cash equivalents - end of period \$ ([\d,]+) ",t)
    burn=field(r"Net cash used in operating activities \(([\d,]+) \)",t)
    net=field(r"219,593 shares of common stock under the ATM Program, generating gross proceeds of approximately \$[\d,]+ and net proceeds of approximately \$([\d,]+[0-9])",t)
    paid,principal=field(r"mandatory prepayment of approximately \$([\d,]+) under its unsecured promissory note, reducing the outstanding principal balance to approximately \$([\d,]+)\.",t)
    start=date(2026,9,30)
    end=date(2027,2,21)
    days=(start-date(2025,12,31)).days
    def model(until,scale,balance):
        return stress(cash,burn,days,0,net,paid,show(balance),(until-start).days,scale)
    debt=usd(principal)
    return dict(refs=["012319"], cash_day=str(start), cash=cash, nine_month_outflow=burn,
                net=net,mandatory_paid=paid,principal=principal,maturity=str(end),
                maturity_stress=[model(end,x,debt) for x in ("0.75","1","1.25")],
                consent_only_extension=model(date(2027,5,21),1,debt*Fraction(1075,1000)),
                current_cash=None, actual_gap=None)


def cyab(t, agreement, shelf, notice):
    verify(t,["$50.0 million", "three (3) trading days immediately preceding",
              "declared effective by the SEC and a final prospectus"])
    verify(agreement,["Alpha Capital Anstalt","$50,000,000", "Exchange Cap",
                      "prior three Trading Days including the VWAP Purchase Date",
                      "90% of the VWAP on the Business Day", "not less than $0.10",
                      "Sale Price falls below the Threshold Price"])
    verify(notice,["no immediate effect on the listing", "pending the Panel’s written decision"])
    verify(shelf,["December 8, 2026", "cashless basis", "approximately $4.4 million"])
    ref=field(r"December 8, 2026, the last reported sale price of our Common Stock was \$ ([\d.]+) per",shelf)
    rows={}
    for name in ("Pre-Funded","Series A","Series B"):
        qty=field(r"([\d,]+) shares of Common Stock issuable upon the exercise of "+(name.lower() if name=="Pre-Funded" else name)+r" warrants",shelf)
        strike=field("The "+name+r" Warrants have an exercise price of \$([\d.]+) per",shelf)
        rows[name]=exercise(int(usd(qty)),strike,ref,"S1","S1")
    total=sum(usd(r["gross_if_all_paid"]) for r in rows.values())
    check(sum(r["shares"] for r in rows.values())==934251 and round(total/100000)==44,"cover")
    return dict(refs=["126875","128080","128917"],reference_day="2026-12-08",
                series=rows, all_paid_gross=show(total),
                positive_intrinsic_gross=show(sum(usd(r["gross_if_all_paid"]) for r in rows.values() if r["positive_intrinsic"])),
                facility_commitment=50000000, pricing_window_conflict=True, actual_draw=None,
                separate_warrant_cover=True,listing_review="pending_at_filing")


def run(cfg):
    check(cfg["asof"]=="2026-12-14","historical review only")
    expected={"012319":"0001527352","055646":"0001896212","126875":"0002032341",
              "128080":"0002032341","128917":"0002032341"}
    check({k:v["cik"] for k,v in cfg["docs"].items()}==expected,"issuer")
    t=read(cfg)
    return dict(sources=cfg, retrospective_only=True, required_share_price=None,
                CDT=cdt(t["form8-k.htm"],t["ex10-1.htm"],t["ex4-1.htm"],cfg["asof"]),
                NXL=nxl(t["nexalintechno_10q.htm"]),
                CYAB=cyab(t["ea0314553-8k_cyabra.htm"],t["ea031455301ex10-1.htm"],
                          t["ea0314006-s1_cyabra.htm"],t["ea0315245-8k_cyabra.htm"]))


if __name__=="__main__":
    raw=Path("inputD7.json").read_bytes()
    check(sha(raw)==sys.argv[1],"digest")
    print(json.dumps(run(json.loads(raw)),sort_keys=True,indent=2))
