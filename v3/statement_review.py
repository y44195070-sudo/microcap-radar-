"""Replay a reviewed choice of table, period and column against frozen text."""
import json
import re
import sys
from datetime import date
from pathlib import Path

from filing_text import split_submission
from liquidity import runway
from backfill import locate
from sources import document
from transport import Store, check, encode, sha

NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)"
CELL = re.compile(r" (?:[$£] )?(\(" + NUMBER + r" ?\)|" + NUMBER + r")(?= |$)")


def cell(t, label, column):
    matches = list(re.finditer(re.escape(label), t))
    check(len(matches) == 1 and type(column) is int and column >= 0, "ambiguous row " + label)
    pos = matches[0].end()
    for _ in range(column + 1):
        m = CELL.match(t, pos)
        check(m, "missing numeric cell")
        pos = m.end()
    raw = m[1].replace(",", "")
    value = -int(raw[1:-1]) if raw.startswith("(") else int(raw)
    return value, list(m.span(1))


def reconcile(values):
    check(set(values) in ({"cash", "opening", "closing", "change", "operating"},
                          {"cash", "opening", "closing", "change", "operating",
                           "restricted", "fx"},
                          {"cash", "opening", "closing", "change", "operating",
                           "restricted"}), "rows")
    check(values["opening"] + values["change"] + values.get("fx", 0)
          == values["closing"], "cash bridge")
    check(values["cash"] + values.get("restricted", 0) == values["closing"]
          and min(values["cash"], values["opening"], values.get("restricted", 0)) >= 0,
          "balance bridge")


def read_table(t, spec, filed, asof):
    check(sha(t.encode()) == spec["hash"] and
          all(x and x in t for x in spec["headers"]), "review binding")
    start, end = map(date.fromisoformat, (spec["start"], spec["end"]))
    check(start < end <= date.fromisoformat(filed) <= date.fromisoformat(asof), "date")
    scale = spec["scale"]
    check(type(scale) is int and scale in (1, 1000, 1000000) and
          re.fullmatch("[A-Z]{3}", spec["unit"]) and len(spec["headers"]) >= 2, "unit")
    fields, offsets = {}, {}
    if "stop" in spec:
        check(t.count(spec["stop"]) == 1, "table boundary")
        t = t[:t.index(spec["stop"])]
    for k, label in spec["labels"].items():
        n, offsets[k] = cell(t, label, spec["column"])
        fields[k] = n * scale
    reconcile(fields)
    history = runway(fields["cash"], fields["operating"], (end - start).days + 1,
                     spec["end"], asof)
    history.pop("zero_cash_day", None)
    history["basis"] = "historical_cash_only_estimate"
    return dict(values=fields, offsets=offsets, history=history, current_cash=None,
                eligible=False, reviewed_layout=spec)


def replay(report, specs, root):
    st = Store(root)
    result = {}
    for a, spec in specs.items():
        r = report["rows"][a]
        check(r["status"] == "parsed" and r["form"] == "6-K", "filing")
        k, url = locate(st, r["cik"], a)
        raw = st.request(k, url)
        check(st.used[k] == r["source"], "provenance")
        parts = list(split_submission(raw, r["cik"], a, r["form"], ""))
        (part, _, text), = [p for p in parts if p[0]["sequence"] == spec["seq"]]
        check(any(x["part"] == part and x["text_sha256"] == spec["hash"]
                  for x in r["parts"]), "part")
        result[a] = read_table(text, spec, r["filed"], report["asof"]) | dict(
            symbol=r["symbol"], filed=r["filed"], source=r["source"],
            exhibit=document(r["cik"], a)[1].rsplit("/", 1)[0] + "/" + part["name"])
    return dict(asof=report["asof"], cutoff=report["cutoff"], statements=result)


if __name__ == "__main__":
    report, specs = [json.loads(Path(p).read_bytes()) for p in sys.argv[1:3]]
    sys.stdout.buffer.write(encode(replay(report, specs, sys.argv[3])))
