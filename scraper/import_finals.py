"""Bundesliga-Finale Luftpistole aus den Ergebnis-PDFs einlesen.

Aufruf: python3 -I scraper/import_finals.py <saison> <pdf>
Schreibt data/finals.json (eine Saison je Schlüssel). Gelesen wird nur der Luftpistolen-Teil
(Viertel-, Halb-, Bronze- und Goldfinale mit allen Einzelduellen).
"""
import json
import re
import subprocess
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "finals.json"
ROUNDS = [("viertel", re.compile(r"Viertel\s*-?\s*FINALE|Viertelfinale", re.I)),
          ("halb", re.compile(r"Halb\s*-?\s*FINALE|Halbfinale", re.I)),
          ("bronze", re.compile(r"Bronzefinale|Platz 3 und 4", re.I)),
          ("gold", re.compile(r"Goldfinale|Platz 1 und 2", re.I))]
TEAM = re.compile(r"^\s*(\S.*?\S)\s{3,}(\d)\s*:\s*(\d)\s{3,}(\S.*?)\s*$")
DUEL = re.compile(r"^\s*(?:(?:A|EU|AS)\s+)?(\S[^\d]*?,[^\d]*?\S)\s+(\d{3})\s+(\d)\s*:\s*(\d)\s+(\d{3})\s+(?:(?:A|EU|AS)\s+)?(\S.*?)\s*$")
TOT = re.compile(r"^\s*(\d{4})\s*(?::\s*)?(\d{4})\s*$")


def parse(text):
    lines = text.splitlines()
    # Luftpistolen-Abschnitt: ab der Überschrift mit „Luftpistole“ und einem Viertelfinale danach
    start = next(i for i, l in enumerate(lines) if re.search(r"(finale|Endkampf)\s+Luftpistole", l, re.I))
    matches, rnd, cur = [], None, None
    for l in lines[start:]:
        if re.search(r"Endkampf\s*-\s*FINALE", l) and matches:
            break  # Übersichtsseite (Turnierbaum) erreicht
        if "Ergebnisse" in l or l.strip().startswith("FINALE um"):
            for key, rx in ROUNDS:
                if rx.search(l):
                    rnd = key
            continue
        m = TOT.match(l)
        if m and cur is not None:
            cur["home_total"], cur["away_total"] = int(m[1]), int(m[2])
            continue
        m = TEAM.match(l)
        if m and rnd and not re.search(r"\s\d{3}$", m[1]) and not re.match(r"\d{3}", m[4]):
            cur = {"round": rnd, "home": m[1].strip(), "away": m[4].strip(), "home_points": int(m[2]),
                   "away_points": int(m[3]), "home_total": None, "away_total": None, "duels": []}
            matches.append(cur)
            continue
        m = DUEL.match(l)
        if m and cur is not None:
            cur["duels"].append({"pos": len(cur["duels"]) + 1,
                                 "home": {"name": m[1].strip(), "total": int(m[2]), "point": int(m[3])},
                                 "away": {"name": m[6].strip(), "total": int(m[5]), "point": int(m[4])}})
    for mt in matches:  # fehlende Teamsumme aus den Einzelergebnissen
        if mt["home_total"] is None:
            mt["home_total"] = sum(d["home"]["total"] for d in mt["duels"])
            mt["away_total"] = sum(d["away"]["total"] for d in mt["duels"])
    return matches


if __name__ == "__main__":
    season, pdf = sys.argv[1], sys.argv[2]
    txt = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    ms = parse(txt)
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    data[season] = {"season": season, "matches": ms}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for m in ms:
        print(m["round"], m["home"], m["home_points"], ":", m["away_points"], m["away"], m["home_total"], m["away_total"], len(m["duels"]))
