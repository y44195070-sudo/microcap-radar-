"""Offline SEC submission reader. Never follows links or executes documents."""

import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import PurePosixPath

from ingest import body_check
from transport import check, sha


class Visible(HTMLParser):
    hidden = ("script", "style", "ix:header", "ix:hidden", "template", "noscript")
    breaks = (
        "p",
        "td",
        "th",
        "tr",
        "div",
        "br",
        "li",
        "hr",
        "h1",
        "h2",
        "h3",
        "table",
        "span",
    )

    def __init__(self):
        super().__init__()
        self.skip = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.skip.append(tag)
        if tag in self.breaks and tag != "span":
            self.text.append(" ")

    def handle_endtag(self, tag):
        if self.skip and tag == self.skip[-1]:
            self.skip.pop()
        if tag in self.breaks and tag != "span":
            self.text.append(" ")

    def handle_data(self, s):
        if not self.skip:
            self.text.append(s)


def visible(b):
    try:
        source = b.decode("utf-8")
    except UnicodeDecodeError:
        source = b.decode("cp1252", errors="replace")
    parser = Visible()
    parser.feed(source)
    parser.close()
    check(not parser.skip, "unclosed hidden HTML element")
    return " ".join("".join(parser.text).split())


def split_submission(raw, cik, acc, form, primary):
    count = body_check(raw, cik, acc)
    sections = list(re.finditer(rb"(?ms)^<DOCUMENT>\s*(.*?)^</DOCUMENT>", raw))
    check(len(sections) == count, "section count")
    seen = set()
    for m in sections:
        chunk = m[1]
        meta, sep, body = chunk.partition(b"<TEXT>")
        check(sep and b"</TEXT>" in body, "no text boundary")
        body = body.rsplit(b"</TEXT>", 1)[0]

        def field(k, meta=meta):
            item = re.search(rb"(?m)^<" + k + rb">([^\r\n]+)", meta)
            check(item, "missing document header")
            return item[1].decode("ascii").strip()

        kind = field(b"TYPE")
        seq = int(field(b"SEQUENCE"))
        name = field(b"FILENAME")
        check(seq > 0 and seq not in seen, "invalid sequence")
        seen.add(seq)
        is_main = seq == 1 and kind == form
        if seq == 1:
            check(is_main, "form and sequence mismatch")
        narrative = (is_main and not name.lower().endswith(".xml")) or (
            kind.startswith("EX-")
            and not kind.startswith("EX-101")
            and name.lower().endswith((".html", ".htm", ".txt"))
        )
        item = {
            "sequence": seq,
            "kind": kind,
            "name": name,
            "main": is_main,
            "sha256": sha(body),
            "offset": m.start(1) + len(meta) + len(sep),
            "size": len(body),
            "name_conflict": bool(
                is_main and primary and name != PurePosixPath(primary).name
            ),
        }
        yield item, body, visible(body) if narrative else ""
    check(1 in seen, "no sequence 1")


def effect_fields(body, cik, number):
    data = body.strip().removeprefix(b"<XML>").removesuffix(b"</XML>").strip()
    check(len(data) < 1000000 and b"<!" not in data, "unsafe EFFECT XML")
    root = ET.fromstring(data)

    def get(name):
        nodes = root.findall(".//{*}" + name)
        check(len(nodes) == 1 and nodes[0].text, "ambiguous EFFECT " + name)
        return nodes[0].text.strip()

    # Some notices identify the underlying filing with a second submissionType
    # and a parent accession instead of a form and a time of day.
    nested = root.findall("./{*}effectiveData/{*}submissionType")
    parent = None
    if nested:
        outer = root.findall("./{*}submissionType")
        check(len(outer)==len(nested)==len(root.findall("./{*}effectiveData"))==1
              and len(root.findall(".//{*}submissionType"))==2
              and outer[0].text=="EFFECT" and get("testOrLive")=="LIVE"
              and not root.findall(".//{*}form"), "ambiguous nested EFFECT")
        form = (nested[0].text or "").strip()
        parent = get("accessionNumber")
        check(form=="POS AM" and re.fullmatch(r"\d{10}-\d{2}-\d{6}",parent)
              and len(root.findall("./{*}effectiveData/{*}accessionNumber"))==1,
              "unsupported parent notice")
    else:
        check(get("submissionType")=="EFFECT" and get("testOrLive")=="LIVE", "not live")
        form = get("form")
    check(
        get("cik").zfill(10) == cik and get("fileNumber") == number, "effect identity"
    )
    from datetime import date, time

    return {
        "form": form,
        **({"parent": parent} if parent else {}),
        "effective_date": date.fromisoformat(
            get("finalEffectivenessDispDate")
        ).isoformat(),
        "stated_time": None if parent and not root.findall(".//{*}finalEffectivenessDispTime") else time.fromisoformat(
            get("finalEffectivenessDispTime")
        ).isoformat(),
    }
