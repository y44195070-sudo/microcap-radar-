"""Join frozen, reviewed outputs by CIK. Outcomes never enter issuer records."""
import json
import sys
from datetime import date
from pathlib import Path

from contracts import timestamp
from sources import document
from transport import check, encode, now, sha

FILES = ("seed37 index9 facts9 before post4 post6 post7 post8 post9 post3c3-base "
         "post3c3-fund statements4 local5 terms6 network7 local8 sample8").split()


def load(root, pin):
    root = Path(root)
    b = (root / "manifest.json").read_bytes()
    check(sha(b) == pin, "manifest")
    manifest = json.loads(b)
    data = {}
    for name in FILES:
        filename = name + ".json"
        raw = (root / filename).read_bytes()
        check(sha(raw) == manifest[filename], "hash " + name)
        data[name] = json.loads(raw)
    check(sha((root / "sample8.json").read_bytes()) == data["local8"]["pin"], "market pin")
    for c, m in data["facts9"].items():
        check(c.isdigit() and len(c) == 10, "CIK")
        raw = (root / (c+".json")).read_bytes()
        check(sha(raw) == m["sha256"] == manifest[c+".json"], "facts hash")
        obj = json.loads(raw)
        check(int(obj["cik"]) == int(c) and m["url"] ==
              "https://data.sec.gov/api/xbrl/companyfacts/CIK"+c+".json", "facts issuer")
        for field in ("os", "cash", "operating"):
            sym = data["network7"]["ids"][c]
            v = (data["before"]["issuers"][sym]["reported_os"] if field=="os"
                 else data["post3c3-base"]["issuers"][sym][field])
            if not v or "pointer" not in v:
                continue
            ns, tag, u, i = v["pointer"]
            check(type(i) is int and i >= 0 and u == v["unit"], "pointer")
            item = obj["facts"][ns][tag]["units"][u][i]
            check(item["accn"] == v["acc"] and item["val"] == v["value"]
                  and item["filed"] == v["filed"] and item["end"] == v["end"], "XBRL")
    return data


def seed(rows):
    ids, aliases = {}, {}
    for r in rows:
        c, s = r["cik"], r["symbol"]
        check(c not in ids and len(c) == 10 and c.isdigit() and int(c) > 0, "duplicate CIK")
        ids[c] = s
        for name in (s, r["legacy"]):
            check(name and aliases.setdefault(name, c) == c, "ambiguous alias")
    return ids, aliases


def record(book, c, a, v, layer, end, cutoff):
    src = v["source"]
    url = document(c, a)[1]
    check(src["url"] in (url, url.rsplit("/", 2)[0] + "/" + a + ".txt"), "SEC URL")
    check(v["filed"] <= end and timestamp(src["received"]) <= timestamp(cutoff), "time")
    if "accepted" in v:
        check(timestamp(v["accepted"]) <= timestamp(src["received"]), "premature")
    r = book.setdefault(a, dict(filed=v["filed"], sha256=src["sha256"], url=src["url"],
                                layers=[], quarantine=[], rules=[]))
    check((r["filed"], r["sha256"]) == (v["filed"], src["sha256"]), "source conflict")
    if "accepted" in v:
        check(r.setdefault("accepted", v["accepted"]) == v["accepted"], "acceptance conflict")
    if layer not in r["layers"]:
        r["layers"].append(layer)
    if v.get("quarantine") or v.get("status") == "quarantine":
        r["quarantine"].append(dict(layer=layer, reason=v.get("quarantine") or v.get("reason","review")))
    tags = {x.get("rule") or x.get("kind") or x.get("type") for x in v.get("hits", [])}
    r["rules"] = sorted(set(r["rules"]) | (tags - {None}))
    return r


def financial(row, c, end):
    check(row["cik"] == c and row["current_cash"] is None, "financial identity")
    if row.get("reconciliation") == "conflict" or not row["history"]:
        return None
    cash, op = row["cash"], row["operating"]
    check(all(cash[k] == op[k] for k in ("acc","unit","end","filed")), "period mismatch")
    check(op["start"] <= cash["end"] <= cash["filed"] <= end, "period")
    src = cash.get("source") or row["source"]
    return dict(acc=cash["acc"], end=cash["end"], start=op["start"], unit=cash["unit"],
                cash=cash["value"], operating=op["value"], filed=cash["filed"],
                source=src, basis="historical")


def merge_statement(old, new):
    if not old or new["end"] > old["end"]:
        return new
    if new["end"] == old["end"]:
        check(all(old[k] == new[k] for k in ("unit","cash","operating","start")), "conflict")
    return old


def join_exercise(deals, ob):
    candidates = [d for d in deals.values() if d["dates"].get("agreement") == ob["agreement"]
                  and d["dates"].get("close") == ob["closed"]]
    check(len(candidates) == 1, "lot identity")
    d = candidates[0]
    check("exercise" not in d and d["amounts"]["units"] == ob["common_original"]
          and 0 <= ob["exercised_to_date"] <= ob["common_original"]
          and ob["original_less_exercises"] == ob["common_original"] - ob["exercised_to_date"]
          and ob["asof"] <= ob["filed"] and ob["current_rights"] is None, "exercise")
    d["exercise"] = ob


def build(data):
    ids, aliases = seed(data["seed37"])
    net, terms, ledger = (data[k] for k in ("network7","terms6","local5"))
    end = net["asof"]
    check(ids == net["ids"] == data["sample8"]["ids"], "universe")
    cutoffs = {}
    for name, x in data.items():
        if name in ("index9","seed37","facts9"):
            continue
        check(x.get("asof", end) == end, "mixed asof")
        if "cutoff" in x:
            check(timestamp(x["cutoff"]) <= timestamp(now()), "future retrieval")
            cutoffs[name] = x["cutoff"]
    check(set(ids) == set(data["facts9"]), "facts coverage")
    rows = {}
    for c, s in ids.items():
        r = rows[c] = dict(symbol=s, documents={}, deals={}, flags=[], links=[],
                            current_cash=None, current_float=None, current_os=None,
                            current_sellable=None, current_dilution=None, eligible=False)
        book = r["documents"]
        for layer in ("before","post4","post8","post9","post3c3-fund"):
            if layer == "post9" and s not in data[layer]["issuers"]:
                r["flags"].append("reset_review_not_sampled")
                continue
            x = data[layer]["issuers"][s]
            check(x["eligible"] is False, "unexpected eligibility")
            for a, v in x.get("documents", x.get("evidence", {})).items():
                record(book, c, a, v, layer, end, cutoffs[layer])
        holder = data["post6"]["issuers"][s]
        check(holder["cik"] == c, "holder")
        r["float_review"] = holder["level"]
        r["registrations"] = {}
        for k, v in data["post7"]["issuers"][s]["routes"].items():
            check(k.startswith(c+"/") and v["saleable_now"] is None, "route")
            for doc in v["rows"]:
                record(book,c,doc["acc"],doc,"post7",end,cutoffs["post7"])
            r["registrations"][k] = dict(effect_sampled=v["matched_effect"],
                                          filings=[doc["acc"] for doc in v["rows"]])
        b = data["post3c3-base"]["issuers"][s]
        if b.get("reconciliation") == "conflict":
            r["flags"].append("prior_cash_conflict")
        r["financial"] = financial(b,c,end)
        os = data["before"]["issuers"][s]["reported_os"]
        r["os"] = dict(os, source=data["facts9"][c]) if os else None
        for field in ("os","financial"):
            v = r[field]
            if v:
                idx = data["index9"][c+"/"+v["acc"]]
                check(idx["filed"] == v["filed"] and v["end"] <= v["filed"] <= end,
                      "index date")
                if field in ("financial","os"):
                    check(timestamp(idx["accepted"]) <= timestamp(v["source"]["received"])
                          <= timestamp(cutoffs["post3c3-base"]), "financial time")
    for layer, docs in (("local5",ledger["rows"]),("terms6",terms["docs"]),("network7",net["docs"])):
        for key, v in docs.items():
            a = key.split("/")[-1]
            c = key.split("/")[0] if "/" in key else v["cik"]
            check(ids[c] == v["symbol"], "symbol mismatch")
            record(rows[c]["documents"],c,a,v,layer,end,cutoffs[layer])
    for a, v in data["statements4"]["statements"].items():
        c = aliases[v["symbol"]]
        l, amounts = v["reviewed_layout"], v["values"]
        check(l["start"] <= l["end"] <= v["filed"] <= end, "supplement date")
        d = rows[c]["documents"][a]
        check(d["sha256"] == v["source"]["sha256"] and not d["quarantine"]
              and d["filed"] == v["filed"], "supplement source")
        new = dict(acc=a, start=l["start"], end=l["end"], filed=v["filed"], unit=l["unit"],
                   cash=amounts["cash"], operating=amounts["operating"], source=v["source"],
                   exhibit=v["exhibit"], basis="statement_review")
        rows[c]["financial"] = merge_statement(rows[c]["financial"],new)
    for key, v in ledger["ledger"].items():
        c = key.split("/")[0]
        doc = rows[c]["documents"][v["acc"]]
        check(not doc["quarantine"] and v["current_resale"] is None and
              all(day <= doc["filed"] for day in v["dates"].values()), "deal")
        rows[c]["deals"][key] = dict(v)
    for ob in terms["latest"]:
        r = rows[ob["cik"]]
        check(not r["documents"][ob["acc"]]["quarantine"], "exercise source")
        join_exercise(r["deals"], ob)
    for a, v in terms["docs"].items():
        r = rows[v["cik"]]
        if any(p["conflicting_per_right"] for p in v["parts"].values()):
            r["flags"].append("per_right_conflict")
        if "notice" in v:
            k = v["cik"]+"/"+v["number"]
            route = r["registrations"].setdefault(k, dict(filings=[]))
            route["effect_sampled"] = True
            route["filings"] = sorted(set(route["filings"]+[a]))
    for k,v in net["docs"].items():
        c,a = k.split("/")
        if v.get("reporter",{}).get("chronology_review"):
            rows[c]["flags"].append("holder_date_review")
        if v.get("snapshot"):
            rows[c]["documents"][a]["historical_warrants"] = v["snapshot"]
    for pair in net["pairs"]:
        for c,a in zip((pair["left"],pair["right"]),pair["first_sources"],strict=True):
            d = rows[c]["documents"][a]
            check(not d["quarantine"] and timestamp(d["accepted"]) <= timestamp(pair["known"]),
                  "link")
            rows[c]["links"].append(pair)
    for c,r in rows.items():
        if r["os"]:
            a = r["os"]["acc"]
            d = r["documents"].get(a)
            if not d or d["quarantine"]:
                r["os_xbrl_only"] = r["os"]
                r["os"] = None
                r["flags"].append("os_source_review")
        f = r["financial"]
        if f:
            doc = r["documents"].get(f["acc"])
            check(not doc or not doc["quarantine"], "quarantined statement")
            if f["source"]["url"].startswith("https://data.sec.gov/"):
                check(f["source"] == data["facts9"][c], "facts provenance")
            else:
                check(doc and doc["sha256"] == f["source"]["sha256"], "financial evidence")
            f["age_days"] = (date.fromisoformat(end)-date.fromisoformat(f["end"])).days
            if f["age_days"] > 120:
                r["flags"].append("stale_cash")
        else:
            r["flags"].append("cash_unresolved")
        for d in r["documents"].values():
            if d["quarantine"]:
                d["rules"] = []
                r["flags"].append("quarantine")
        r["flags"] = sorted(set(r["flags"]))
    return dict(asof=end, aliases=aliases, cutoffs=cutoffs, issuers=rows)


def outcomes(data, audit):
    result = {c: [] for c in audit["issuers"]}
    market = data["local8"]
    for e in market["events"]:
        c = e["cik"]
        r = audit["issuers"][c]
        d = r["documents"][e["acc"]]
        check(e["symbol"] == r["symbol"] and d["accepted"] == e["accepted"]
              and not d["quarantine"] and e["source"]["sha256"] == d["sha256"]
              and e["first_full"] <= audit["asof"], "event")
        result[c].append(e)
    return result


if __name__ == "__main__":
    data = load(*sys.argv[1:3])
    audit = build(data)
    if len(sys.argv) == 4:
        c = audit["aliases"][sys.argv[3].upper()]
        audit = dict(asof=audit["asof"], cik=c, issuer=audit["issuers"][c])
    sys.stdout.buffer.write(encode(audit))
