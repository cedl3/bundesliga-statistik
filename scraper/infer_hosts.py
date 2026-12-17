#!/usr/bin/env python3
"""Leitet fehlende Ausrichter (Feld "venue") der 1. Bundesliga aus dem Ablauf der Wochenenden ab.

Regel (mit Cedric abgestimmt, geprüft an Saisons mit bekanntem Ausrichter: 40 von 41 richtig):
- An einem Doppelwochenende bilden je 6 Teams eine Gruppe. Ausrichter ist das Team, das an beiden
  Tagen in der letzten Begegnung der Gruppe als Heimteam steht.
- Einzeltage: Ausrichter sind die Teams, die in der Saison sonst nie ausrichten (Ausschlussprinzip).
  Begegnungen ohne diese Teams bekommen "anderer Verein" (für beide Teams auswärts).
Schreibt nur, wo "venue" fehlt. Aufruf: python3 -I scraper/infer_hosts.py 2025-26
"""
import datetime
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from build import team_key  # noqa: E402

OTHER = "anderer Verein"


def groups(days):
    par = {}

    def f(x):
        while par.setdefault(x, x) != x:
            x = par[x]
        return x
    for md in days:
        for m in md["matches"]:
            par[f(team_key(m["home"]))] = f(team_key(m["away"]))
    g = defaultdict(set)
    for md in days:
        for m in md["matches"]:
            for s in ("home", "away"):
                g[f(team_key(m[s]))].add(team_key(m[s]))
    return list(g.values())


def main(season):
    path = ROOT / "data" / "seasons" / f"{season}.json"
    d = json.loads(path.read_text(encoding="utf-8"))
    n = 0
    for slug, lg in d["leagues"].items():
        if lg["tier"] != 1:
            continue
        mds = lg["matchdays"]
        names = {team_key(m[s]): m[s] for md in mds for m in md["matches"] for s in ("home", "away")}
        hosts, singles, i = set(), [], 0
        while i < len(mds):
            a, b = mds[i], mds[i + 1] if i + 1 < len(mds) else None
            if b and a["date"] and b["date"] and \
                    (datetime.date.fromisoformat(b["date"]) - datetime.date.fromisoformat(a["date"])).days == 1:
                for grp in groups((a, b)):
                    last = []
                    for md in (a, b):
                        ms = [m for m in md["matches"] if team_key(m["home"]) in grp]
                        ms.sort(key=lambda m: m.get("time") or "")
                        last.append(team_key(ms[-1]["home"]) if ms else None)
                    if last[0] and last[0] == last[1]:
                        hosts.add(last[0])
                        for md in (a, b):
                            for m in md["matches"]:
                                if team_key(m["home"]) in grp and not m.get("venue"):
                                    m["venue"] = names[last[0]]
                                    n += 1
                    else:
                        print(f"{slug} WK {a['day']}/{b['day']}: kein eindeutiger Ausrichter", file=sys.stderr)
                i += 2
            else:
                singles.append(a)
                i += 1
        rest = set(names) - hosts
        for md in singles:
            for m in md["matches"]:
                if m.get("venue"):
                    continue
                h = [k for k in (team_key(m["home"]), team_key(m["away"])) if k in rest]
                m["venue"] = names[h[0]] if len(h) == 1 else OTHER
                n += 1
        print(f"{slug}: Ausrichter {sorted(hosts)}; Einzeltag: {sorted(rest)}")
    path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{n} Begegnungen ergänzt")


if __name__ == "__main__":
    main(sys.argv[1])
