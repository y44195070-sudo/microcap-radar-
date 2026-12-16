"""Historical, section-scoped trigger classification and conditional stress tests."""
import json
import re
import sys
from pathlib import Path

from contracts import timestamp
from filing_text import split_submission
from note_lab import field, quote, verify
from reset_review import reconcile
from sources import document
from transport import Store, check, sha
from warrant_lab import positive, show


def zero_option(strike, floor, low, units, remaining=None):
    k, f, v, n = map(positive, (strike, floor, low, units))
    check(f < k, "floor review")
    if v >= k:
        return dict(available=False, raw=None, capped=None)
    price = max(f, v)
    raw = n * 2 * (k-price) / price
    check(remaining is None or type(remaining) is int and remaining >= 0, "cap")
    return dict(available=True, raw=show(raw),
                capped=None if remaining is None else show(min(raw, remaining)))


def event_reset(strike, low, *, kind, eligible, issue=None, par=None):
    """Hypothetical end of completed window. Never infer outstanding balance."""
    k, v = positive(strike), positive(low)
    check(kind in ("split", "issue") and type(eligible) is bool, "trigger")
    if not eligible:
        return dict(price=show(k), factor="1")
    if kind == "issue":
        check(issue is not None and positive(issue) < k, "qualifying issuance")
        v = min(v, positive(issue))
    else:
        check(issue is None, "mixed events")
    if par is not None:
        check(positive(par) <= k, "par")
        v = max(v, positive(par))
    price = min(k, v)
    return dict(price=show(price), factor=show(k/price) if kind == "split" else None)


def scope(text, start, end):
    check(text.count(start) == 1, "section start")
    tail = text.split(start)[1]
    check(end in tail, "section end")
    return tail.split(end, 1)[0]


def paired(t):
    split = scope(t, "b) Share Combination Event Adjustment.", "Share Combination Issuable Shares")
    verify(split, ["lowest VWAP", "five consecutive Trading Days immediately preceding",
                   "fifth Trading Day immediately following the Share Combination Event Date"])
    verify(t, ["Share Combination Issuable Shares”) shall be increased such that the aggregate Exercise Price",
               "aggregate Exercise Price on the Issuance Date for the Warrant Shares then outstanding",
               "other than Exempt Issuances"])
    section, anchor = field(r"([gh])\) Subsequent Equity Sale\..{0,4500}?fifth Trading Day immediately following the (public announcement|consummation) of such Dilutive Issuance", t)
    verify(t, ["Other than any adjustments made pursuant to Section 3(b) and Section 3("+section+")",
               "lower of the (1) Base Share Price and the (2) lowest VWAP"])
    return dict(kind="warrant", holder="warrant holder", split="low_vwap_preserve_notional",
                issue="lower_of_issue_and_low", issue_anchor=anchor,
                issue_quantity_factor=None, excludes_exempt=True,
                stated_floor=field(r"“Floor Price” means a price equal to \$([\d.]+?)(?:,| )", t),
                floor_exceptions=["3(b)", "3("+section+")"],
                par_guard="In no event shall the Exercise Price be less than the par value" in t)


def classify(t):
    markers = ("Exhibit A Form of Common Warrant", "Share Combination Issuable Shares",
               "the “SPA Notes”", "July 2026 Preferred Shares",
               "exercise price of the PIPE Warrants will be lowered",
               "“Alternate Conversion Price” means")
    check(sum(m in t for m in markers) <= 1, "mixed document requires review")
    if "Exhibit A Form of Common Warrant" in t:
        a = scope(t, "Exhibit A Form of Common Warrant", "Exhibit B Form of Pre-Funded Warrant")
        b = t.split("Exhibit B Form of Pre-Funded Warrant", 1)[1]
        verify(a, ["No additional reset or repricing shall be triggered solely",
                   "the Exercise Price minus the applicable Low Price by (ii) fifty percent (50%)",
                   "lowest daily VWAP of the Ordinary Shares during the five (5) Trading Days immediately preceding",
                   "shall not exceed the Maximum Warrant Shares"])
        verify(b, ["no additional reset or repricing shall be triggered solely"])
        check("Zero Exercise Price Option" not in b, "unexpected second series")
        return [dict(kind="common_warrant", holder="common warrant holder", split="proportional",
                     mode="zero_option", low_days=5, available_cap=None,
                     strike=field(r"under this Warrant shall be US\$([\d.]+), equal", a),
                     floor=field(r"“Floor Price” means US\$([\d.]+),", a)),
                dict(kind="prefunded", holder="prefunded holder", split="proportional",
                     mode="separate_review")]
    if "Share Combination Issuable Shares" in t:
        return [paired(t)]
    if "the “SPA Notes”" in t and "Anson Funds" in t:
        verify(t, ["Anson may, at any time, convert", "ten trading days prior to the applicable Alternate Conversion date",
                   "outstanding principal and accrued and unpaid interest"])
        return [dict(kind="secured_note", holder="Anson", mode="fixed_and_low10",
                     strike=field(r"Anson Funds at a conversion price of \$([\d.]+) per", t),
                     rate=field(r"conversion price equal to (\d+)% of the lowest daily volume weighted", t),
                     floor=None)]
    if "July 2026 Preferred Shares" in t:
        verify(t, ["anti-dilution and ratchet adjustment provisions", "preferred shares previously issued"])
        return [dict(kind="preferred", holder="July preferred holder", mode="fixed_at_issue",
                     price=field(r"fixed conversion price of \$([\d.]+) per share, or the July 2026 Preferred Shares", t)),
                dict(kind="prior_preferred", holder="prior preferred holders", mode="funding_ratchet",
                     stated_next=field(r"preferred shares previously issued pursuant to the SPA will be adjusted to \$([\d.]+)\.", t))]
    if "exercise price of the PIPE Warrants will be lowered" in t:
        verify(t, ["cannot be adjusted to a price lower than the Floor Price",
                   "if a Dilutive Issuance is below the Floor Price", "on a cashless basis",
                   "either cash or an increase to the principal amount"])
        return [dict(kind="pipe_warrant", holder="PIPE warrant holder",
                     mode="issue_floor_conditional_cash_or_debt", extra_shares=None)]
    if "“Alternate Conversion Price” means" in t:
        verify(t, ["greater of (x) the Floor Price", "sum of the VWAP of the Ordinary Shares for each of the ten (10)"])
        return [dict(kind="note", holder="note holder", mode="base_mean10_floor",
                     rate=field(r"Floor Price and \(y\) (\d+)% of the price computed", t))]
    return []


def stress(rate, nx, common):
    rows = []
    for drop in (0, 30, 50, 70, 90):
        scale = positive(100-drop)/100
        low = show(scale)
        event = event_reset(1, low, kind="split", eligible=True)
        rows.append(dict(drop_pct=drop,
            fixed_factor="1", no_event_factor="1",
            mean10=quote(10000, 1, "0.10", ["1"]*9+[low], rate=rate, method="mean", length=10),
            low10_unconstrained_equivalent=show(positive(10000)*100/(positive(nx)*scale)),
            split_window=event,
            issue_window=None if not drop else event_reset(1, low, kind="issue", eligible=True, issue=low),
            zero_per_100=zero_option(common["strike"], common["floor"],
                show(positive(common["strike"])*scale), 100)))
    return rows


def audit(cfg):
    st = Store("rawD4")
    texts, profiles = {}, {}
    cut = timestamp(cfg["cutoff"])
    for k, d in cfg["docs"].items():
        key, url = document(d["cik"], d["acc"])
        raw = st.request(key, url)
        check(st.used[key] == d["meta"] and d["filed"] <= cfg["asof"]
              and timestamp(d["accepted"]) <= timestamp(d["meta"]["received"]) <= cut
              and d["acc"].endswith("-"+k), "source")
        parts = split_submission(raw, d["cik"], d["acc"], d["form"], d["primary"])
        [(p, _, t)] = [x for x in parts if str(x[0]["sequence"]) == d["seq"]]
        check(p["name"] == d["part"] and not p["name_conflict"], "section")
        texts[k] = t
        if k not in ("113069", "115538"):
            check(d["symbol"] not in profiles, "duplicate source requires separate scope")
            profiles[d["symbol"]] = dict(ref=k, instruments=classify(t))
    check(len(profiles) == 7 and all(v["instruments"] for v in profiles.values()), "coverage")
    def first(symbol):
        return profiles[symbol]["instruments"][0]
    refs = ["100535", "113069", "115538"]
    for k in refs:
        check(cfg["docs"][k]["cik"] == "0001958399" and "September 16, 2026" in texts[k], "series")
    check(first("HCAI")["split"] == "low_vwap_preserve_notional", "warrant")
    q, p = field(r"ordinary warrants to purchase up to ([\d,]+) Class A Ordinary Shares, with an initial exercise price of US\$([\d.]+) per share, issued on September 16, 2026", texts["113069"])
    f = texts["115538"]
    issued = int(field(r"for cash and the Company issued ([\d,]+) Class A", f).replace(",", ""))
    actual = int(field(r"Ordinary Warrants to purchase up to approximately ([\d,]+)", f).replace(",", ""))
    ratio = int(field(r"effected a (\d+)-for-1 share consolidation", f))
    final = field(r"Event Market Price is US\$([\d.]+),", f)
    result = reconcile(dict(shares=q.replace(",", ""), price=p), ratio, final, issued, actual)
    result.update(refs=refs, issued_cash=issued, final_strike=final)
    return dict(sources=cfg, retrospective_only=True, profiles=profiles, hcai=result,
                synthetic_only=stress(first("NIVF")["rate"], first("NXAT")["rate"], first("DKI")),
                current_dilution=None, realized_profit=None)


if __name__ == "__main__":
    raw = Path("inputD4.json").read_bytes()
    check(sha(raw) == sys.argv[1], "digest")
    print(json.dumps(audit(json.loads(raw)), indent=2, sort_keys=True))
