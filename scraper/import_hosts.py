#!/usr/bin/env python3
"""Ausrichter (Gastgeber) je Begegnung aus den Archiv-Terminplänen „<code>wkpl.pdf“ nachtragen.

Aufruf: python3 -I scraper/import_hosts.py <archiv-verzeichnis>
Schreibt das Feld "venue" in data/seasons/<saison>.json, nur wo es noch fehlt.
"""
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "seasons"

RE_TITLE = re.compile(r"Terminplan\s+Luftpistole\s+(?:(\d)\.\s*)?Bundesliga\s+(\S+)")
RE_HOST = re.compile(r"^\s*(.+?)\s*/\s*Austragungsort", re.M)
RE_DATE = re.compile(r"^\s*(\d{2})\.(\d{2})\.(\d{4})")
GROUPS = {"nord": "nord", "süd": "sued", "sued": "sued", "ost": "ost", "west": "west",
          "südwest": "suedwest", "suedwest": "suedwest"}


def compact(s):
    s = s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    return re.sub(r"[^a-z0-9]", "", s)


def parse_plan(path):
    text = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True).stdout
    t = RE_TITLE.search(text)
    if not t:
        return None, []
    grp = GROUPS.get(t.group(2).lower())
    if not grp:
        return None, []
    slug = f"{t.group(1) or 1}-bl-{grp}"
    blocks, cur = [], None
    for line in text.splitlines():
        h = RE_HOST.match(line)
        if h:
            cur = {"host": h.group(1).strip(), "dates": set(), "lines": []}
            blocks.append(cur)
            continue
        if cur is None or line.strip().startswith("Kampfrichter"):
            continue
        d = RE_DATE.match(line)
        if d:
            cur["dates"].add(date(int(d.group(3)), int(d.group(2)), int(d.group(1))))
        if re.search(r'\d{1,2}[.:]\d{2}\s+[A-Za-zÄÖÜ0-9"]', line):
            cur["lines"].append(compact(re.split(r"\d{1,2}[.:]\d{2}\s+", line, maxsplit=1)[1]))
        elif line.strip() and cur["lines"]:
            cur["lines"][-1] += "|" + compact(line)  # umbrochener Vereinsname
    return slug, blocks


def present(line, names):
    """Teamnamen der Liga, die in der Zeile stehen (ohne solche, die nur Teil eines längeren Namens sind)."""
    found = {n for n in names if n and n in line}
    return {n for n in found if not any(n != u and n in u for u in found)}


def main(archive):
    plans = {}  # (saison, slug) -> blocks
    for p in sorted(Path(archive).rglob("*wkpl.pdf")):
        m = re.search(r"(\d{4})-(\d{4})", str(p))
        if not m:
            continue
        season = f"{m.group(1)}-{m.group(2)[2:]}"
        slug, blocks = parse_plan(p)
        if slug and blocks:
            plans[(season, slug)] = blocks
    for f in sorted(DATA.glob("*.json")):
        sd = json.loads(f.read_text(encoding="utf-8"))
        changed = found = total = 0
        for slug, lg in sd["leagues"].items():
            blocks = plans.get((sd["season"], slug))
            if not blocks:
                continue
            names = {compact(mt[k]) for md in lg["matchdays"] for mt in md["matches"] for k in ("home", "away")}
            for md in lg["matchdays"]:
                for mt in md["matches"]:
                    if mt.get("venue"):
                        continue
                    total += 1
                    hk, ak = compact(mt["home"]), compact(mt["away"])
                    best = next((b for b in blocks if any({hk, ak} <= present(ln, names) for ln in b["lines"])), None)
                    if best:
                        mt["venue"] = best["host"]
                        changed += 1
                        found += 1
        if changed:
            f.write_text(json.dumps(sd, ensure_ascii=False, indent=1), encoding="utf-8")
        if total:
            print(sd["season"], f"{found}/{total} Ausrichter zugeordnet")


if __name__ == "__main__":
    main(sys.argv[1])
