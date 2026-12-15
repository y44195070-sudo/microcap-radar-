"""Compare SEC detail-page links without overriding quarantine."""

import re

from transport import check


def audit(raw, html, acc):
    check(
        "EDGAR Filing Documents for " + acc in html and acc.encode() in raw,
        "wrong submission",
    )
    declared = int(re.search(rb"PUBLIC DOCUMENT COUNT:\s*(\d+)", raw)[1])
    page = int(re.search(r'>Documents</div>\s*<div class="info">(\d+)', html)[1])
    names = re.findall(rb"(?m)^<FILENAME>([^\r\n]+)", raw)
    names = [x.decode("ascii").strip() for x in names]
    links = re.findall(
        r'<td scope="row"><a href="[^"]*/' + acc.replace("-", "") + r'/([^"/]+)"', html
    )
    links = [x for x in links if x not in (acc + ".txt", acc + ".zip")]
    check(bool(links), "no index entries")
    return {
        "declared": declared,
        "index_total": page,
        "segments": raw.count(b"<DOCUMENT>"),
        "filenames": len(names),
        "index_links": len(links),
        "missing_links": sorted(set(links) - set(names)),
        "quarantine": True,
    }
